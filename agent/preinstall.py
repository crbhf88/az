"""Install approved Android apps and place home icons once per data volume."""
from contextlib import ExitStack
from dataclasses import dataclass
import hashlib
import logging
import os
from pathlib import Path
import re
import subprocess as sp
import threading
import time

ROOT = Path('/opt/droiddesk/apps')
GMAIL_DIGEST = '658cad6c66ffcd1964d7791ff455d12dfa19d6472750ce454356717e9f6ef766'


@dataclass(frozen=True)
class App:
    key: str
    label: str
    package: str
    files: tuple[tuple[str, str], ...]

    def ready(self):
        return all((ROOT / path).is_file() for path, _ in self.files)


GMAIL = App('gmail', 'Gmail', 'com.google.android.gm', (('gmail.apk', GMAIL_DIGEST),))
CLAUDE = App('claude', 'Claude', 'com.anthropic.claude', (
    ('claude/base.apk', '62ab17b92577a91cd4a597950338dbcea9ea8510eea91acc0a1f0d99c53682db'),
    ('claude/config.arm64_v8a.apk', '91f27f884aad960632b963cc2e307cb389498a07e6595c9ac458ea9396d9e77f'),
    ('claude/config.xxhdpi.apk', 'aa66bb6dc20965dd467f66a24f1927c77617b6923371d1f34c8a24a149920730'),
    ('claude/config.zh.apk', '90ad38edb96896826c82aeba3104268d6c42cb2d4806ec5c041153ab8b3e002f'),
))
CHATGPT = App('chatgpt', 'ChatGPT', 'com.openai.chatgpt', (
    ('chatgpt/base.apk', '99dd40bbf3f0f30f9ac0d40a4e8870c70c2599e0dcdd837cb48e67d3e15c6ac0'),
    ('chatgpt/config.arm64_v8a.apk', '8526de12520178643f33809d1127c2c8fe926146b13cf68ccdf89f61169e2e5a'),
    ('chatgpt/config.xxhdpi.apk', '974f203009be68461c85cc7fc3b5e52c7c4de16c9ebdf543585b6b2d3761c2ad'),
    ('chatgpt/config.zh.apk', '65dcbe60a8415c6bb563a6a8d2ea81e3182612240195416f91234e527faaa7a2'),
))
DEFAULTS = (GMAIL, CLAUDE, CHATGPT)
LOCK = threading.Lock()
STATES = {}
SLOT = threading.Semaphore(1)


class AppError(Exception):
    pass


def shell(name, *args, timeout=8, source=sp.DEVNULL):
    proc = sp.run(['/usr/bin/docker', 'exec', *(['-i'] if source != sp.DEVNULL else []),
                   name, '/system/bin/sh', '-c', 'exec "$@"', 'preinstall', *args],
                  stdin=source, stdout=sp.PIPE, stderr=sp.PIPE, timeout=timeout, check=True)
    return proc.stdout.decode(errors='replace').strip()


def available(name):
    return (shell(name, 'getprop', 'sys.boot_completed') == '1' and
            shell(name, 'service', 'check', 'package').endswith('package: found'))


def installed(name, app):
    return 'package:'+app.package in shell(name, 'pm','list','packages','--user','0',app.package).splitlines()


def status(name, enabled, app=GMAIL):
    if enabled:
        return 'installed'
    with LOCK:
        return STATES.get((name, app.key), 'missing' if app.ready() else 'unavailable')


def install_files(name, app):
    # Keep the verified file handles open until PackageInstaller has consumed them.
    with ExitStack() as stack:
        parts = []
        for relative, digest in app.files:
            src = stack.enter_context((ROOT / relative).open('rb'))
            if hashlib.file_digest(src, 'sha256').hexdigest() != digest:
                raise AppError('安装包校验失败')
            src.seek(0)
            parts.append((Path(relative).name, src, os.fstat(src.fileno()).st_size))
        if len(parts) == 1:
            _, src, size = parts[0]
            result = shell(name,'cmd','package','install','--user','0','-S',str(size),
                           timeout=150, source=src)
            if 'Success' not in result:
                raise AppError('包管理器未完成安装')
            return

        # All splits must commit together. Never leave a partially written session.
        created = shell(name, 'cmd', 'package', 'install-create', '--user', '0',
                        '-S', str(sum(part[2] for part in parts)))
        match = re.fullmatch(r'Success: created install session \[(\d+)\]', created)
        if not match:
            raise AppError('无法创建分包安装会话')
        session = match[1]
        committed = False
        try:
            for filename, src, size in parts:
                result = shell(name, 'cmd', 'package', 'install-write', '-S', str(size),
                               session, filename, '-', timeout=150, source=src)
                if not result.startswith('Success'):
                    raise AppError('安装分包写入失败')
            if shell(name,'cmd','package','install-commit',session,timeout=150) != 'Success':
                raise AppError('提交分包安装失败')
            committed = True
        finally:
            if not committed:
                try:
                    shell(name, 'cmd', 'package', 'install-abandon', session)
                except (sp.SubprocessError, OSError):
                    logging.warning('Failed to close %s session on %s',app.label,name)


def install(name, manual, app=GMAIL):
    marker = '/data/local/droiddesk/' + app.key + '-installed'
    marked = shell(name, 'sh','-c',f'if [ -f {marker} ]; then echo yes; fi') == 'yes'
    if marked and not manual:
        return 'missing'
    if not installed(name, app):
        if not app.ready():
            return 'unavailable'
        install_files(name, app)
        if not installed(name, app):
            raise AppError('包管理器未完成安装')
    if not marked:
        shell(name, 'sh','-c', f'mkdir -p /data/local/droiddesk && touch {marker}')
    return 'installed'


def launcher_activity(name, app=GMAIL):
    activity = shell(name, 'cmd', 'package', 'resolve-activity', '--brief', '--user', '0',
                     '-a','android.intent.action.MAIN','-c','android.intent.category.LAUNCHER',
                     '-p',app.package).splitlines()
    if not activity or not re.fullmatch(re.escape(app.package) + r'/[A-Za-z0-9_.$]+', activity[-1]):
        raise AppError(app.label+' 未启用或没有启动入口')
    return activity[-1]


# docker exec does not inherit Android init's class path. Use the device's own
# framework for the Launcher3 content provider, without editing its database.
CONTENT = r"""
export ANDROID_ROOT=/system ANDROID_DATA=/data ANDROID_ART_ROOT=/apex/com.android.art
export ANDROID_TZDATA_ROOT=/apex/com.android.tzdata ANDROID_I18N_ROOT=/apex/com.android.i18n
export ANDROID_RUNTIME_ROOT=/apex/com.android.runtime
export BOOTCLASSPATH="$(tr '\0' '\n' < /proc/$(pidof system_server)/environ | sed -n 's/^BOOTCLASSPATH=//p')"
[ -n "$BOOTCLASSPATH" ] || exit 1
exec content "$@"
"""
FAVORITES = 'content://com.android.launcher3.settings/favorites'


def home_cell(layout, rows, cols):
    occupied = set()
    if layout != 'No result found.':
        for line in layout.splitlines():
            match = re.fullmatch(r'Row: \d+ cellX=(\d+), cellY=(\d+), spanX=(\d+), spanY=(\d+)', line)
            if not match:
                raise AppError('无法识别桌面布局')
            x,y,w,h = map(int,match.groups())
            occupied.update((i,j) for i in range(x,min(cols,x+w)) for j in range(y,min(rows,y+h)))
    # Launcher3 reserves row zero for search. Prefer the space beside Play Store.
    for y in reversed(range(1,rows)):
        for x in sorted(range(cols),key=lambda i:abs(i-cols//2)):
            if (x,y) not in occupied:
                return x,y
    return None


def add_home_icon(name, app=GMAIL):
    def content(*args):
        return shell(name,'sh','-c',CONTENT,'launcher',*args)

    def existing():
        return content('query','--uri',FAVORITES,'--projection','_id',
                       '--where',f"intent LIKE '%component={app.package}/%'")

    activity = launcher_activity(name, app)
    grid = content('query','--uri','content://com.android.launcher3.grid_control/list_options')
    match = re.search(r'rows=(\d+), cols=(\d+), [^\n]*is_default=true', grid)
    if not match:
        raise AppError('无法识别桌面网格')
    rows,cols = map(int,match.groups())
    if not (2 <= rows <= 12 and 2 <= cols <= 12):
        raise AppError('不支持的桌面尺寸')
    prior = existing()
    if prior.startswith('Row:'):
        return
    if prior != 'No result found.':
        raise AppError('无法检查桌面图标')
    layout = content('query','--uri',FAVORITES,'--projection','cellX:cellY:spanX:spanY',
                     '--where','container=-100 AND screen=0')
    cell = home_cell(layout,rows,cols)
    if cell is None:
        logging.info('No free home cell for %s on %s',app.label,name)
        return
    intent = ('#Intent;action=android.intent.action.MAIN;category=android.intent.category.LAUNCHER;'
              f'launchFlags=0x10200000;package={app.package};component={activity};end')
    fields = ['title:s:'+app.label,'intent:s:'+intent,'itemType:i:0','container:i:-100','screen:i:0',
              f'cellX:i:{cell[0]}',f'cellY:i:{cell[1]}','spanX:i:1','spanY:i:1','profileId:i:0']
    content('insert','--uri',FAVORITES,*(arg for field in fields for arg in ('--bind',field)))
    if not existing().startswith('Row:'):
        raise AppError('桌面未添加应用图标')


def worker(name, manual, app=GMAIL):
    result = 'failed'
    try:
        for _ in range(60):
            try:
                if available(name):
                    break
            except (sp.SubprocessError, OSError):
                pass
            time.sleep(3)
        else:
            return
        for delay in (0, 10, 30):
            time.sleep(delay)
            try:
                with SLOT:
                    result = install(name, manual, app)
                    if result == 'installed':
                        # Finish placing this app before another install reloads Launcher3.
                        for pause in (0, 5, 15):
                            time.sleep(pause)
                            try:
                                add_home_icon(name, app)
                                break
                            except (AppError, sp.SubprocessError, OSError) as exc:
                                if pause == 15:
                                    logging.warning('%s installed but home icon unavailable on %s: %s',
                                                    app.label,name,type(exc).__name__)
                return
            except (sp.SubprocessError, OSError):
                logging.warning('%s install interrupted on %s',app.label,name)
    except AppError as exc:
        logging.error('%s %s: %s',app.label,name,exc)
    finally:
        with LOCK:
            if result in ('installed', 'missing'):
                STATES.pop((name,app.key), None)  # The enabled package list remains authoritative.
            else:
                STATES[name,app.key] = result


def schedule(name, manual=False, app=GMAIL):
    with LOCK:
        if STATES.get((name,app.key)) == 'installing':
            return 'installing'
        if not app.ready():
            return 'unavailable'
        STATES[name,app.key] = 'installing'
    threading.Thread(target=worker, args=(name,manual,app), daemon=True).start()
    return 'installing'


def schedule_defaults(name):
    for app in DEFAULTS:
        schedule(name, app=app)


def startup(inventory):
    for _ in range(10):
        try:
            for name, state in inventory().items():
                if state == 'running' and re.fullmatch(r'gg-[0-9a-f-]{36}', name):
                    schedule_defaults(name)
            return
        except (sp.SubprocessError, OSError, RuntimeError):
            time.sleep(5)


def handle_gmail(name, action):
    if action == 'gmail-install':
        if installed(name, GMAIL):
            return {'gmail':'installed'}
        state = schedule(name, manual=True)
        if state == 'unavailable':
            raise AppError('主机尚未配置 Gmail 安装包')
        return {'gmail':state}
    if not installed(name, GMAIL):
        raise AppError('请先安装 Gmail')
    activity = launcher_activity(name)
    result = shell(name,'am','start','-W','--user','0','-a','android.intent.action.MAIN',
                   '-c','android.intent.category.LAUNCHER','-n',activity,timeout=15)
    if 'Status: ok' not in result:
        raise AppError('Gmail 未启用或无法启动')
    return {'ok':True}
