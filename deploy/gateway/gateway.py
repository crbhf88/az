"""One isolated gateway. There is never a forwarding path from desk0 to eth0."""
import json
import os
import subprocess as sp
import sys
import time
from pathlib import Path

ROOT = Path('/run/desk')
PENDING = ROOT/'pending'
STATE = ROOT/'state'
CONFIG = ROOT/'config.json'


def config(p):
    remote = {'type': p['protocol'], 'tag':'upstream', 'server':p['ip'],
              'server_port':p['port'], 'username':p.get('username',''),
              'password':p.get('password','')}
    if remote['type'] == 'socks5':
        remote.update(type='socks', version='5')
        if not p.get('udp'):
            remote['network'] = 'tcp'
    rules = [{'port':53, 'action':'hijack-dns'}]
    if not p.get('udp') or p['protocol'] == 'http':
        rules.append({'network':'udp', 'action':'reject'})
    return {
        'log':{'disabled':True},
        'inbounds':[{'type':'tun','interface_name':'deskTun','address':['10.234.0.1/30'],
                     'auto_route':False,'stack':'gvisor','mtu':1500}],
        'outbounds':[remote],
        'route':{'rules':rules,'final':'upstream'},
        'dns':{'servers':[{'type':'https','tag':'secure','server':'1.1.1.1',
                           'tls':{'enabled':True,'server_name':'cloudflare-dns.com'},
                           'detour':'upstream'}], 'strategy':'ipv4_only'}
    }


def firewall():
    # No generic established/related accept: even existing flows must use the TUN.
    sp.run(['nft','-f','-'],check=True,text=True,input="""
table inet desk {
 chain output {
  type filter hook output priority 0; policy accept;
  oifname "eth0" ip daddr { 0.0.0.0/8, 10.0.0.0/8, 127.0.0.0/8, 169.254.0.0/16, 192.168.0.0/16, 100.64.0.0/10 } drop
 }
 chain input {
  type filter hook input priority 0; policy accept;
  iifname "desk0" drop
 }
 chain forward {
  type filter hook forward priority 0; policy drop;
  iifname "desk0" oifname "deskTun" ip saddr 10.233.0.2 accept
  iifname "deskTun" oifname "desk0" ip daddr 10.233.0.2 accept
 }
}
""")
    sp.run(['ip','rule','add','priority','90','iif','desk0','lookup','111'],check=True)


def publish(status, version=''):
    tmp = STATE.with_suffix('.tmp')
    tmp.write_text(json.dumps({'status':status,'version':version}))
    tmp.replace(STATE)


def wait_for_route(child):
    # The kernel exposes the TUN before sing-box brings it up (IFF_UP).
    # A failed route install must leave the firewall and supervisor running.
    flags = Path('/sys/class/net/deskTun/flags')
    for _ in range(80):
        if child.poll() is not None:
            return False
        try:
            up = int(flags.read_text(), 16) & 1
        except OSError:
            up = False
        if up and sp.run(['ip','route','replace','default','dev','deskTun','table','111']).returncode == 0:
            return True
        time.sleep(.05)
    return False


def run():
    os.umask(0o077)
    firewall()
    publish('blocked')
    child = None
    while True:
        if PENDING.exists():
            p = json.loads(PENDING.read_bytes())
            PENDING.unlink()
            if child:
                child.kill()
                child.wait()
                child = None
            version = p['version']
            expiry = p.get('expires') or 0
            publish('applying',version)
            if 'ip' not in p or (expiry and time.time() >= expiry):
                publish('blocked',version)
                continue
            # A SOCKS5 relay cannot redirect UDP to a different, internal address.
            import ipaddress
            addr = str(ipaddress.IPv4Address(p['ip']))
            sp.run(['nft','-f','-'],check=True,text=True,input=f"""
flush chain inet desk output
add rule inet desk output oifname "eth0" ip daddr != {addr} drop
""")
            CONFIG.write_text(json.dumps(config(p)))
            child = sp.Popen(['sing-box','run','-c',str(CONFIG)], stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            if wait_for_route(child):
                publish('ready',version)
            else:
                child.kill()
                child.wait()
                child = None
                publish('blocked',version)
            CONFIG.unlink(missing_ok=True)
        if child and (child.poll() is not None or (expiry and time.time() >= expiry)):
            child.kill()
            child.wait()
            child = None
            publish('blocked',version)
        time.sleep(.15)


if __name__ == '__main__':
    if sys.argv[1:] == ['apply']:
        os.umask(0o077)
        tmp = PENDING.with_suffix('.tmp')
        tmp.write_bytes(sys.stdin.buffer.read(8192))
        tmp.replace(PENDING)
    else:
        run()
