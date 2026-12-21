"""DroidDesk isolated network plumbing, endpoint validation and health probes."""
import ipaddress
import json
import re
import socket
import subprocess as sp
import time
from urllib.parse import urlsplit, urlencode
from urllib.request import urlopen

IMAGE = 'droiddesk-gateway:1'
MARK = 'io.droiddesk.network=1'
CHECK = 'https://api.ipify.org'
BACKUP = 'https://checkip.amazonaws.com/'
DOCKER = '/usr/bin/docker'


class NetworkError(Exception):
    pass


def public_ip(raw):
    ip = ipaddress.IPv4Address(raw)
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        raise NetworkError('仅支持公网 IPv4 地址')
    return str(ip)


def resolve(host):
    if not isinstance(host, str) or not re.fullmatch(r'[A-Za-z0-9.-]{1,253}', host):
        raise NetworkError('地址格式无效')
    if re.fullmatch(r'[0-9.]+', host):
        return public_ip(host)
    if host.lower().endswith(('.invalid','.localhost','.local','.internal')):
        raise NetworkError('不支持本地或保留域名')
    if '.' not in host or not re.fullmatch('[a-zA-Z]{2,63}', host.split('.')[-1]):
        raise NetworkError('请使用完整的公网域名')
    try:
        ips = {v[4][0] for v in socket.getaddrinfo(host, None, socket.AF_INET)}
        # Local fake-IP resolvers return benchmark addresses, not actual endpoints.
        if ips and all(ipaddress.ip_address(v) in ipaddress.ip_network('198.18.0.0/15') for v in ips):
            with urlopen('https://dns.google/resolve?'+urlencode({'name':host,'type':'A'}),timeout=4) as resp:
                ips = {a['data'] for a in json.loads(resp.read(65536)).get('Answer',[]) if a['type']==1}
        if ips:
            return sorted(public_ip(v) for v in ips)[0]
    except (OSError, ValueError, KeyError):
        pass
    raise NetworkError('无法解析公网域名')


def remote(p):
    port = p['port']
    if p['protocol'] not in ('http','socks5') or type(port) is not int or not 1 <= port <= 65535:
        raise ValueError
    out = {'protocol':p['protocol'],'ip':resolve(p['host']),'port':port}
    for key in ('username','password'):
        field = p.get(key) or ''
        if not isinstance(field,str) or len(field.encode())>255 or re.search(r'[\x00-\x1f\x7f]',field):
            raise ValueError
        out[key] = field
    return out


class CheckUnavailable(NetworkError):
    """The proxy connected but the exit-IP service may be unavailable."""


def check_error(code, stderr, protocol):
    # Only map known causes. Raw curl output may include host names or credentials.
    message = stderr.lower()
    if re.search(rb'(?:returned|response|error|code)[: ]+407\b', message) or b'user was rejected' in message or b'authentication failed' in message:
        return NetworkError('代理认证失败，请核对账号、密码或服务商 IP 白名单')
    if code == 97:
        if b'failed to receive socks response' in message or b'initial socks5 response' in message:
            return NetworkError('TCP 已连接，但未收到 SOCKS5 握手响应。请核对协议、端口、线路有效期和来源 IP 白名单')
        if b'no authentication method' in message or b'no acceptable' in message:
            return NetworkError('SOCKS5 不接受当前认证方式，请检查账号和密码')
        if b'cannot complete socks5 connection' in message:
            return CheckUnavailable('SOCKS5 无法连接出口检测站点')
        return NetworkError('SOCKS5 协议协商失败，请确认线路协议及授权')
    if code in (5,6):
        return NetworkError('无法解析代理或检测站点的域名')
    if code == 7:
        return NetworkError('连接代理端口失败，请检查地址、端口和服务状态')
    if code == 28:
        return CheckUnavailable('代理连接或出口检测超时')
    if code in (35,60):
        return CheckUnavailable('出口检测站点 TLS 握手或证书校验失败')
    if protocol=='http' and (b'connect tunnel' in message or b'proxy connect' in message):
        return NetworkError('HTTP 代理拒绝 CONNECT，请检查协议、端口及访问授权')
    return CheckUnavailable('代理无法完成 HTTPS 出口检测，请检查线路状态')


def request_curl(options, limit=65536, protocol=None):
    if any(any(c in value for c in ('\x00','\r')) for _,value in options):
        raise NetworkError('参数格式无效')
    # Pass secrets only on stdin. Do not follow redirects or inherit proxies.
    cfg = ''.join(k+' = '+json.dumps(v,ensure_ascii=False)+'\n' for k,v in options)
    result = sp.run(['/usr/bin/curl','-q','-fsS','--proxy','', '--globoff','--proto','=http,https',
                     '--max-time','8','--max-filesize',str(limit),'--config','-'],
                    input=cfg.encode(),capture_output=True,timeout=10)
    if result.returncode or not result.stdout or len(result.stdout)>limit:
        if protocol:
            raise check_error(result.returncode,result.stderr,protocol)
        raise NetworkError('请求失败，请检查地址、授权、端口或超时设置')
    return result.stdout.decode('utf-8')


def fetch(p):
    url = p['url']
    u = urlsplit(url)
    if u.scheme not in ('http','https') or u.username is not None or not u.hostname or u.fragment or             re.search(r'[\s\\\x00-\x1f]',url) or p['method'] not in ('GET','POST') or (p.get('headers')!=[] and not isinstance(p.get('headers'),dict)):
        raise NetworkError('仅允许完整的 HTTP(S) 提取地址')
    port = u.port or (443 if u.scheme=='https' else 80)
    if port not in (80,443,8080,8443) or u.netloc.lower() not in (u.hostname, f'{u.hostname}:{port}'):
        raise NetworkError('提取地址端口只允许 80、443、8080、8443')
    ip = resolve(u.hostname)
    opts = [('resolve',f'{u.hostname}:{port}:{ip}'), ('url',url), ('request',p['method'])]
    for k,v in (p['headers'] or {}).items():
        if not re.fullmatch('[a-zA-Z0-9_-]{1,80}',k) or k.lower() in (
                'host','connection','transfer-encoding','content-length','proxy-authorization') or re.search(r'[\r\n\x00]',v):
            raise NetworkError('请求头无效')
        opts.append(('header',k+': '+v))
    if p['method']=='POST':
        opts.append(('data-raw',p.get('body') or ''))
    return {'response':request_curl(opts)}


def udp_associate(proxy):
    """Check RFC 1928 UDP ASSOCIATE support. Keep the relay on the vetted server IP."""
    try:
        with socket.create_connection((proxy['ip'],proxy['port']),timeout=3) as conn:
            conn.settimeout(2)
            with conn.makefile('rb') as reader:
                user, password = (proxy[k].encode() for k in ('username','password'))
                conn.sendall(bytes([5,1,2 if user else 0]))
                answer=reader.read(2)
                if answer==bytes([5,2]) and user:
                    conn.sendall(bytes([1,len(user)])+user+bytes([len(password)])+password)
                    if reader.read(2)!=bytes([1,0]):
                        return False
                elif answer!=bytes([5,0]) or user:
                    return False
                conn.sendall(bytes([5,3,0,1])+bytes(6))
                if reader.read(4)!=bytes([5,0,0,1]):
                    return False
                relay=socket.inet_ntoa(reader.read(4))
                return relay in ('0.0.0.0',proxy['ip']) and int.from_bytes(reader.read(2),'big')>0
    except (OSError,ValueError):
        return False


def probe(p):
    begin = time.monotonic()
    proxy = remote(p)
    scheme = 'http' if proxy['protocol']=='http' else 'socks5h'
    opts = [('proxy',f"{scheme}://{proxy['ip']}:{proxy['port']}"),('noproxy','')]
    if proxy['username']:
        opts.append(('proxy-user',proxy['username']+':'+proxy['password']))
    for url in (CHECK, BACKUP):
        try:
            value = request_curl(opts+[('url',url)],128,proxy['protocol']).strip()
            try:
                ip = public_ip(value)
            except (ValueError,NetworkError):
                raise CheckUnavailable('检测站点未返回有效公网 IPv4 地址') from None
            break
        except CheckUnavailable:
            if url == BACKUP:
                raise
    return {'exit_ip':ip, 'latency':round((time.monotonic()-begin)*1000),
            'udp_supported':proxy['protocol']=='socks5' and udp_associate(proxy)}


def cli(*args, data=None, timeout=12, allow=False):
    proc = sp.run([DOCKER,*args], input=data,capture_output=True,timeout=timeout)
    if proc.returncode:
        if allow:
            return ''
        raise NetworkError('代理网关操作失败，请检查容器和网络服务')
    return proc.stdout.decode().strip()


def helpers(name):
    return name+'-ns',name+'-gw'


def inventory():
    rows = cli('ps','-a','--filter','label='+MARK,'--format','{{.Names}} {{.State}}')
    return dict(row.split() for row in rows.splitlines())


def cleanup(name):
    records = inventory()
    for helper in reversed(helpers(name)):
        if helper in records:
            cli('rm','-f',helper)


def state(gw):
    value = cli('exec',gw,'cat','/run/desk/state',allow=True)
    return json.loads(value) if value else {}


def setup(name):
    ns,gw = helpers(name)
    records = inventory()
    if records.get(ns) != 'running':
        cleanup(name)
        cli('run','-d','--pull=never','--label',MARK,'--name',ns,'--network','none',
            '--sysctl','net.ipv6.conf.all.disable_ipv6=1',IMAGE,'sleep','infinity')
        cli('exec',ns,'sh','-c','echo nameserver 1.1.1.1 >/etc/resolv.conf')
    if records.get(ns) == "running" and records.get(gw) == 'running' and state(gw) and cli('exec',gw,'ip','link','show','desk0',allow=True):
        return
    if gw in inventory():
        cli('rm','-f',gw)
    cli('run','-d','--pull=never','--label',MARK,'--name',gw,'--network','bridge',
        '--sysctl','net.ipv4.ip_forward=1','--sysctl','net.ipv6.conf.all.disable_ipv6=1',
        '--cap-add','NET_ADMIN','--device','/dev/net/tun','--memory','128m','--cpus','1',
        '--tmpfs','/run/desk:rw,noexec,nosuid,nodev,size=1m,mode=0700',IMAGE)
    for _ in range(12):
        if state(gw):
            break
        time.sleep(.15)
    else:
        raise NetworkError('网关防火墙未就绪，已阻止设备联网')
    # Only a disposable helper has permission to enter the anchor namespace.
    cli('run','--rm','--pull=never','--network','container:'+gw,'--pid','container:'+ns,
        '--cap-add','NET_ADMIN','--cap-add','SYS_ADMIN',IMAGE,'sh','/link.sh')


def apply(name, endpoint, version, expires=0):
    ns,gw = helpers(name)
    data = {'version':version,'expires':expires}
    if endpoint:
        data.update(remote(endpoint))
        data['udp'] = bool(endpoint.get('udp')) and data['protocol']=='socks5' and udp_associate(data)
    cli('exec','-i',gw,'python3','-B','/gateway.py','apply', data=json.dumps(data).encode())
    for _ in range(30):
        time.sleep(.15)
        result = state(gw)
        if result.get('version') == version and result.get('status') != 'applying':
            if not endpoint or result['status']=='ready':
                return result
            break
    raise NetworkError('网关线路未就绪，已断网保护')


def check(name):
    ns,gw = helpers(name)
    snapshot = state(gw)
    if snapshot.get('status') != 'ready':
        return {'status':'blocked'}
    start = time.monotonic()
    for url in (CHECK, BACKUP):
        result = cli('exec',ns,'curl','-q','-fsS4','--max-time','5','--max-filesize','128',url,allow=True)
        try:
            ip = public_ip(result)
        except (ValueError,NetworkError):
            continue
        return {**snapshot,'exit_ip':ip,'latency':round((time.monotonic()-start)*1000)}
    return {**snapshot,'status':'failed'}
