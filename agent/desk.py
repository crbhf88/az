"""Local-only Docker adapter. Requests are restricted to managed Android devices."""
import concurrent.futures
import io
import json
import logging
import os
import re
import socketserver
import struct
import subprocess as sp
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from PIL import Image

if __package__:
    from . import network, keyboard, camera, preinstall
else:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import network, keyboard, camera, preinstall

SOCKET = '/run/droiddesk/agent.sock'
IMAGE = 'gg-redroid:13-gms-camera'
LABEL = 'io.droiddesk.managed=1'
PROFILES = {'540x960': 240, '720x1280': 320, '1080x1920': 480}
KEYS = {'home': '3', 'back': '4', 'recent': '187', 'enter': '66',
        'delete': '67', 'forwardDelete':'112', 'tab':'61', 'space':'62',
        'left':'21', 'right':'22', 'up':'19', 'down':'20', 'lineStart':'122',
        'lineEnd':'123', 'pageUp':'92', 'pageDown':'93', 'power': '26', 'wake': '224', 'volumeUp': '24', 'volumeDown': '25'}
MUTEX = threading.Lock()
STREAMS = threading.BoundedSemaphore(4)
LIMIT_FILE = Path('/var/lib/droiddesk-resources/limits.json')
CORES = len(os.sched_getaffinity(0))
DEFAULTS = {'max_running': int(os.environ.get('MAX_RUNNING', '2')),
            'cpus': min(3, CORES), 'memory_mib': 2400, 'min_available_mib': 1100}


class Problem(RuntimeError):
    pass


def docker(*args, timeout=12):
    result = sp.run(['/usr/bin/docker', *args], capture_output=True, timeout=timeout)
    if result.returncode:
        logging.error('Docker %s: %s', args[0], result.stderr[:400])
        raise Problem('容器操作失败，请检查设备状态或服务日志')
    return result.stdout.decode(errors='replace').strip()


def device_name(uid):
    if not isinstance(uid, str) or not re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', uid):
        raise ValueError
    return 'gg-' + uid


def containers():
    lines = docker('ps', '-a', '--filter', 'label='+LABEL, '--format', '{{.Names}} {{.State}}')
    return dict(line.split() for line in lines.splitlines())


def memory_mb():
    return int(re.search(r'MemAvailable:\s+(\d+)', Path('/proc/meminfo').read_text())[1]) // 1024


def total_mb():
    return int(re.search(r'MemTotal:\s+(\d+)', Path('/proc/meminfo').read_text())[1]) // 1024


def validate_limits(values):
    total = total_mb()
    bounds = {'max_running': (1, 100), 'cpus': (1, CORES),
              'memory_mib': (1024, total), 'min_available_mib': (512, total)}
    if not isinstance(values, dict) or values.keys() != bounds.keys():
        raise ValueError
    for k, (low, high) in bounds.items():
        if type(values[k]) is not int or not low <= values[k] <= high:
            raise Problem(f'资源设置超出范围，请输入 {low} 到 {high} 之间的整数')
    return values


def limits():
    try:
        return validate_limits(json.loads(LIMIT_FILE.read_text()))
    except FileNotFoundError:
        return DEFAULTS
    except (ValueError, Problem) as exc:
        raise Problem('主机配置无效，请管理员重新保存资源设置') from exc


def resources(*, values=None):
    with MUTEX:
        active = list(containers().values()).count('running')
        if values is not None:
            validate_limits(values)
            tmp = LIMIT_FILE.with_suffix('.tmp')
            tmp.write_text(json.dumps(values))
            tmp.replace(LIMIT_FILE)
        warning = ''
        try:
            current = limits()
        except Problem as exc:
            current, warning = DEFAULTS, str(exc)
        return {'limits': current, 'warning': warning, 'active': active, 'cores': CORES,
                'memory': memory_mb(), 'total_mib': total_mb()}


def update_stopped(name, config):
    # Keep the container and /data intact. Never lower the limit of a live process.
    current = docker('inspect', '-f', '{{.HostConfig.Memory}} {{.HostConfig.NanoCpus}}', name)
    memory, cpus = config['memory_mib'], config['cpus']
    if current != f'{memory * 1024**2} {cpus * 10**9}':
        docker('update', '--memory', f'{memory}m', '--memory-swap', f'{memory * 2}m',
               '--cpus', str(cpus), name)


def provision(name, profile, isolated=False):
    config = limits()
    dpi = PROFILES[profile]
    w, h = profile.split('x')
    volume = name + '-data'
    docker('volume', 'create', '--label', LABEL, volume)
    docker('create', '--name', name, '--label', LABEL, '--privileged',
           '--network', 'container:'+name+'-ns' if isolated else 'droiddesk', '--memory', str(config['memory_mib'])+'m',
           '--cpus', str(config['cpus']),
           '--mount', f'type=volume,source={volume},target=/data,volume-nocopy',
           IMAGE, 'androidboot.use_memfd=1', 'androidboot.redroid_gpu_mode=guest',
           f'androidboot.redroid_width={w}', f'androidboot.redroid_height={h}',
           f'androidboot.redroid_dpi={dpi}', 'ro.setupwizard.mode=DISABLED',
           'ro.product.locale=zh-CN', 'ro.lmk.use_minfree_levels=true',
           'ro.lmk.psi_partial_stall_ms=700', 'ro.lmk.psi_complete_stall_ms=700')


def isolated_container(name):
    return docker('inspect','-f','{{.HostConfig.NetworkMode}}',name).startswith('container:')


def lifecycle(action, name, profile, isolated=False):
    if profile not in PROFILES:
        raise ValueError
    with MUTEX:
        states = containers()
        state = states.get(name)
        running = state == 'running'
        if action == 'enable-camera':
            if not running or isolated_container(name) != isolated:
                raise Problem('设备未运行或网络正在变更，请稍后重试')
            docker('image','inspect','--format','{{.Id}}',IMAGE)
            if docker('inspect','-f','{{.Config.Image}}',name)==IMAGE:
                raise Problem('相机服务还未就绪，请稍后重试或重启设备')
            camera.end(name)
            if isolated:
                network.setup(name)
            # Retain the original container until the replacement starts.
            previous=name+'-previous'
            docker('rename',name,previous)
            try:
                docker('stop','-t','4',previous)
                provision(name,profile,isolated)
                docker('start',name)
            except Exception:
                if name in containers():
                    docker('rm','-f',name)
                docker('rename',previous,name)
                docker('start',name)
                raise
            docker('rm',previous)
            return {'ok':True,'running':True}
        if action in ('delete','stop','restart','bind'):
            camera.end(name)
        if action in ('delete','stop','resize'):
            if action == 'resize' and running:
                raise Problem('请先关机再修改分辨率')
            if running:
                docker('stop','-t','4',name)
            if state and (action != 'stop' or isolated_container(name)):
                docker('rm', name)
            network.cleanup(name)
            if action == 'delete':
                volume = name + '-data'
                volumes = docker('volume','ls','-q','--filter','label='+LABEL).splitlines()
                if volume in volumes:
                    docker('volume','rm',volume)
            elif action == 'resize' and not isolated:
                provision(name, profile)
            return {'ok':True}
        if action not in ('start','restart','create','bind'):
            raise ValueError
        if not running and action != 'bind':
            config = limits()
            reason = None
            if list(states.values()).count('running') >= config['max_running']:
                reason = f"已达主机同时运行上限（{config['max_running']} 台）"
            elif memory_mb() < config['min_available_mib']:
                reason = f"主机可用内存低于开机门槛（{config['min_available_mib']} MiB）"
            if reason:
                if action == 'create':
                    return {'ok': True, 'running': False, 'reason': reason}
                raise Problem(reason + '，请先关闭其他设备或调整主机资源设置')
        # A stopped isolated device has no helper containers. Its volume is retained.
        if state and (isolated_container(name) != isolated or (isolated and not running)):
            if running:
                docker('stop','-t','4',name)
            docker('rm',name)
            state = None
        if not isolated:
            network.cleanup(name)
        if action == 'bind' and not running:
            return {'ok':True,'running':False}
        if isolated:
            network.setup(name)
        if not state:
            provision(name,profile,isolated)
        elif not running:
            update_stopped(name, config)
        if not state or not running:
            docker('start',name)
        elif action == 'restart':
            docker('restart','-t','4',name)
        elif action == 'bind' and isolated:
            network.apply(name,None,'reset')
        return {'ok':True,'running':True}


def route_network(name, data):
    with MUTEX:
        if containers().get(name) != 'running':
            return {'status':'stopped'}
        if not isolated_container(name):
            return {'status':'direct'}
        if data['action']=='network-apply':
            network.setup(name)
            return network.apply(name,data.get('endpoint'),data['version'],data.get('expires'))
    return network.check(name)


def status(name, state):
    if state != 'running':
        return {'state': 'stopped' if state in ('created', 'exited', None) else 'error', 'gmail':'unknown'}
    try:
        packages = docker('exec', name, '/system/bin/sh', '-c',
                          'if [ "$(getprop sys.boot_completed)" = 1 ]; then pm list packages -e; pm list packages -d com.google.android.gm | grep -Fxq package:com.google.android.gm && echo gmail-disabled; getprop init.svc.desk-camera; fi',
                          timeout=4).splitlines()
    except (Problem, sp.TimeoutExpired):
        return {'state': 'booting','gmail':'unknown'}
    if not packages:
        return {'state':'booting','gmail':'unknown'}
    required = {'package:com.google.android.gms', 'package:com.google.android.gsf',
                'package:com.android.vending'}
    return {'state': 'running', 'gms': required.issubset(packages),
            'gmail': 'disabled' if 'gmail-disabled' in packages else preinstall.status(name, 'package:'+preinstall.GMAIL.package in packages), 'camera': 'running' in packages}


def overview(ids):
    if not isinstance(ids, list) or len(ids) > 100:
        raise ValueError
    states = containers()
    try:
        limit = limits()['max_running']
    except Problem:
        limit = 0  # Allow listing and stopping while new starts are blocked.
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {uid: pool.submit(status, name, states.get(name))
                for uid in ids for name in [device_name(uid)]}
        return {'states': {uid: job.result() for uid, job in jobs.items()},
                'memory': memory_mb(), 'limit': limit, 'streams': 4,
                'active': list(states.values()).count('running')}


def input_args(data):
    key = data.get('key')
    if key in KEYS:
        return ['keyevent', KEYS[key]]
    if key == 'selectAll':
        return ['keycombination','113','29']
    if key not in ('tap', 'swipe'):
        raise ValueError
    coords = ['x', 'y'] if key == 'tap' else ['x', 'y', 'endX', 'endY', 'duration']
    if any(type(data[k]) is not int or not 0 <= data[k] <= 3000 for k in coords):
        raise ValueError
    return [key, *[str(data[k]) for k in coords]]


def control(name, data):
    if containers().get(name) != 'running':
        raise Problem('设备未运行')
    if data.get('key') == 'text':
        keyboard.commit(name,data.get('text'))
    elif data.get('key') == 'store':
        docker('exec', name, '/system/bin/am', 'start', '-a', 'android.intent.action.MAIN',
               '-c', 'android.intent.category.LAUNCHER', '-p', 'com.android.vending')
    else:
        docker('exec', name, '/system/bin/cmd', 'input', *input_args(data))
    return {'ok': True}


def read_frame(pipe, preview=False):
    header = pipe.read(16)
    if len(header) != 16:
        raise EOFError
    w, h, fmt, _ = struct.unpack('<IIII', header)
    if not (0 < w <= 2160 and 0 < h <= 2160 and fmt in (1, 2)):
        raise EOFError
    raw = pipe.read(w*h*4)
    if len(raw) != w*h*4:
        raise EOFError
    frame = Image.frombytes('RGB', (w, h), raw, 'raw', 'RGBX')
    buf = io.BytesIO()
    if preview:
        frame.thumbnail((420,740), Image.Resampling.BILINEAR)
    frame.save(buf, 'JPEG', quality=65 if preview else 78)
    return buf.getvalue()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, code=200):
        payload = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        try:
            n = int(self.headers.get('Content-Length', 0))
            if self.path != '/rpc' or not 0 < n <= 370000:
                raise ValueError
            data = json.loads(self.rfile.read(n))
            action = data['action']
            if action == 'diagnostics':
                images = set(docker('image','ls','--format','{{.Repository}}:{{.Tag}}').splitlines())
                result = {'agent':True,'docker':True,'binder':any(
                    line.split()[-1:] == ['binder'] for line in Path('/proc/filesystems').read_text().splitlines()),
                          'android':IMAGE in images,'gateway':network.IMAGE in images}
            elif action == 'resource-get':
                result = resources()
            elif action == 'resource-set':
                if not isinstance(data['limits'], dict):
                    raise ValueError
                result = resources(values=data['limits'])
            elif action == 'list':
                result = overview(data['ids'])
            elif action == 'input':
                result = control(device_name(data['id']), data)
            elif action in ('camera-start','camera-stop','camera-frame'):
                name = device_name(data['id'])
                if action == 'camera-start' and not status(name, containers().get(name)).get('camera'):
                    raise Problem('请重启此设备以启用安卓相机服务')
                result = camera.handle(name,data)
            elif action in ('gmail-install','gmail-open'):
                name = device_name(data['id'])
                if containers().get(name) != 'running' or not preinstall.available(name):
                    raise Problem('设备尚未启动完成')
                result=preinstall.handle_gmail(name, action)
            elif action == 'proxy-fetch':
                result = network.fetch(data['source'])
            elif action == 'proxy-test':
                result = network.probe(data['endpoint'])
            elif action in ('network-apply','network-check'):
                result = route_network(device_name(data['id']),data)
            else:
                name = device_name(data['id'])
                result = lifecycle(action, name, data['resolution'],data.get('isolated') is True)
                if result.get('running'):
                    preinstall.schedule_defaults(name)
            self.reply(result)
        except (KeyError, ValueError, TypeError):
            self.reply({'message': '操作参数无效'}, 422)
        except (Problem, network.NetworkError, keyboard.InputError, camera.CameraError, preinstall.AppError) as exc:
            self.reply({'message': str(exc)}, 409)
        except (sp.SubprocessError, OSError):
            self.reply({'message': '容器服务响应超时，请刷新设备列表'}, 503)

    def do_GET(self):
        try:
            preview = self.path.startswith('/preview/')
            if not preview and not self.path.startswith('/stream/'):
                raise ValueError
            name = device_name(self.path.split('/',2)[2])
            if containers().get(name) != 'running':
                raise ValueError
        except (ValueError, Problem, sp.TimeoutExpired):
            return self.reply({}, 404)
        if not STREAMS.acquire(blocking=False):
            return self.reply({}, 429)
        try:
            self.send_response(200)
            self.send_header('Content-Type', 'application/octet-stream')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            # Finite capture loop keeps sessions bounded even after a client disconnect.
            command = 'while read -t 8 request; do screencap || break; done'
            with sp.Popen(['/usr/bin/docker', 'exec', '-i', name, '/system/bin/sh', '-c', command],
                          stdin=sp.PIPE, stdout=sp.PIPE) as proc:
                timer = threading.Timer(30, proc.kill)
                timer.start()
                try:
                    for _ in range(450):
                        proc.stdin.write(b'frame\n')
                        proc.stdin.flush()
                        jpeg = read_frame(proc.stdout,preview)
                        self.wfile.write(struct.pack('>I', len(jpeg)) + jpeg)
                        time.sleep(0.45 if preview else 0.09)
                finally:
                    timer.cancel()
                    proc.kill()
        except (EOFError, OSError):
            pass
        finally:
            STREAMS.release()


if __name__ == '__main__':
    Path(SOCKET).unlink(missing_ok=True)
    with socketserver.ThreadingUnixStreamServer(SOCKET, Handler) as server:
        os.chmod(SOCKET, 0o660)
        threading.Thread(target=preinstall.startup, args=(containers,), daemon=True).start()
        server.serve_forever()
