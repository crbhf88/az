"""Provision a verified private APK once per data volume, independently of the UI."""
import hashlib
import logging
from pathlib import Path
import re
import subprocess as sp
import threading
import time

APK = Path('/opt/droiddesk/apps/gmail.apk')
DIGEST = '658cad6c66ffcd1964d7791ff455d12dfa19d6472750ce454356717e9f6ef766'
PACKAGE = 'com.google.android.gm'
MARKER = '/data/local/droiddesk/gmail-installed'
LOCK = threading.Lock()
STATES = {}
SLOT = threading.Semaphore(1)


class GmailError(Exception):
    pass


def shell(name, *args, timeout=8, source=sp.DEVNULL):
    proc = sp.run(['/usr/bin/docker', 'exec', *(['-i'] if source != sp.DEVNULL else []),
                   name, '/system/bin/sh', '-c', 'exec "$@"', 'gmail', *args],
                  stdin=source, stdout=sp.PIPE, stderr=sp.PIPE, timeout=timeout, check=True)
    return proc.stdout.decode(errors='replace').strip()


def available(name):
    return (shell(name, 'getprop', 'sys.boot_completed') == '1' and
            shell(name, 'service', 'check', 'package').endswith('package: found'))


def installed(name):
    return 'package:'+PACKAGE in shell(name, 'pm','list','packages','--user','0',PACKAGE).splitlines()


def status(name, enabled):
    if enabled:
        return 'installed'
    with LOCK:
        return STATES.get(name, 'missing' if APK.is_file() else 'unavailable')


def install(name, manual):
    marked = shell(name, 'sh','-c',f'if [ -f {MARKER} ]; then echo yes; fi') == 'yes'
    if marked and not manual:
        return 'missing'
    if not installed(name):
        if not APK.is_file():
            return 'unavailable'
        with APK.open('rb') as src:
            digest = hashlib.file_digest(src, 'sha256').hexdigest()
            if digest != DIGEST:
                raise GmailError('安装包校验失败')
            src.seek(0)
            result = shell(name,'cmd','package','install','--user','0','-S',str(APK.stat().st_size),
                           timeout=150, source=src)
            if 'Success' not in result or not installed(name):
                raise GmailError('包管理器未完成安装')
    if not marked:
        shell(name, 'sh','-c', f'mkdir -p /data/local/droiddesk && touch {MARKER}')
    return 'installed'


def launcher_activity(name):
    activity = shell(name, 'cmd', 'package', 'resolve-activity', '--brief', '--user', '0',
                     '-a','android.intent.action.MAIN','-c','android.intent.category.LAUNCHER',
                     '-p',PACKAGE).splitlines()
    if not activity or not re.fullmatch(re.escape(PACKAGE) + r'/[A-Za-z0-9_.$]+', activity[-1]):
        raise GmailError('Gmail 未启用或没有启动入口')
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
                raise GmailError('无法识别桌面布局')
            x,y,w,h = map(int,match.groups())
            occupied.update((i,j) for i in range(x,min(cols,x+w)) for j in range(y,min(rows,y+h)))
    # Launcher3 reserves row zero for search. Prefer the space beside Play Store.
    for y in reversed(range(1,rows)):
        for x in sorted(range(cols),key=lambda i:abs(i-cols//2)):
            if (x,y) not in occupied:
                return x,y
    return None


def add_home_icon(name):
    def content(*args):
        return shell(name,'sh','-c',CONTENT,'launcher',*args)

    def existing():
        return content('query','--uri',FAVORITES,'--projection','_id',
                       '--where',f"intent LIKE '%component={PACKAGE}/%'")

    activity = launcher_activity(name)
    grid = content('query','--uri','content://com.android.launcher3.grid_control/list_options')
    match = re.search(r'rows=(\d+), cols=(\d+), [^\n]*is_default=true', grid)
    if not match:
        raise GmailError('无法识别桌面网格')
    rows,cols = map(int,match.groups())
    if not (2 <= rows <= 12 and 2 <= cols <= 12):
        raise GmailError('不支持的桌面尺寸')
    prior = existing()
    if prior.startswith('Row:'):
        return
    if prior != 'No result found.':
        raise GmailError('无法检查 Gmail 图标')
    layout = content('query','--uri',FAVORITES,'--projection','cellX:cellY:spanX:spanY',
                     '--where','container=-100 AND screen=0')
    cell = home_cell(layout,rows,cols)
    if cell is None:
        logging.info('No free home cell for Gmail on %s',name)
        return
    intent = ('#Intent;action=android.intent.action.MAIN;category=android.intent.category.LAUNCHER;'
              f'launchFlags=0x10200000;package={PACKAGE};component={activity};end')
    fields = ['title:s:Gmail','intent:s:'+intent,'itemType:i:0','container:i:-100','screen:i:0',
              f'cellX:i:{cell[0]}',f'cellY:i:{cell[1]}','spanX:i:1','spanY:i:1','profileId:i:0']
    content('insert','--uri',FAVORITES,*(arg for field in fields for arg in ('--bind',field)))
    if not existing().startswith('Row:'):
        raise GmailError('桌面未添加 Gmail 图标')


def worker(name, manual):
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
                    result = install(name, manual)
                if result == 'installed':
                    # A newly created home screen may still be initializing.
                    for pause in (0, 5, 15):
                        time.sleep(pause)
                        try:
                            add_home_icon(name)
                            break
                        except (GmailError, sp.SubprocessError, OSError):
                            if pause == 15:
                                logging.warning('Gmail installed but home icon unavailable on %s',name)
                return
            except (sp.SubprocessError, OSError):
                logging.warning('Gmail install interrupted on %s', name)
    except GmailError as exc:
        logging.error('Gmail %s: %s', name, exc)
    finally:
        with LOCK:
            if result in ('installed', 'missing'):
                STATES.pop(name, None)  # The enabled package list remains authoritative.
            else:
                STATES[name] = result


def schedule(name, manual=False):
    with LOCK:
        if STATES.get(name) == 'installing':
            return 'installing'
        if not APK.is_file():
            return 'unavailable'
        STATES[name] = 'installing'
    threading.Thread(target=worker, args=(name,manual), daemon=True).start()
    return 'installing'


def startup(inventory):
    for _ in range(10):
        try:
            for name, state in inventory().items():
                if state == 'running' and re.fullmatch(r'gg-[0-9a-f-]{36}', name):
                    schedule(name)
            return
        except (sp.SubprocessError, OSError, RuntimeError):
            time.sleep(5)


def handle(name, action):
    if action == 'gmail-install':
        if installed(name):
            return {'gmail':'installed'}
        state = schedule(name, manual=True)
        if state == 'unavailable':
            raise GmailError('主机尚未配置 Gmail 安装包')
        return {'gmail':state}
    if not installed(name):
        raise GmailError('请先安装 Gmail')
    activity = launcher_activity(name)
    result = shell(name,'am','start','-W','--user','0','-a','android.intent.action.MAIN',
                   '-c','android.intent.category.LAUNCHER','-n',activity,timeout=15)
    if 'Status: ok' not in result:
        raise GmailError('Gmail 未启用或无法启动')
    return {'ok':True}
