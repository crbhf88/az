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
    activity = shell(name, 'cmd', 'package', 'resolve-activity', '--brief', '--user', '0',
                     '-a','android.intent.action.MAIN','-c','android.intent.category.LAUNCHER',
                     '-p',PACKAGE).splitlines()
    if not activity or not activity[-1].startswith(PACKAGE + '/'):
        raise GmailError('Gmail 未启用或没有启动入口')
    result = shell(name,'am','start','-W','--user','0','-a','android.intent.action.MAIN',
                   '-c','android.intent.category.LAUNCHER','-n',activity[-1],timeout=15)
    if 'Status: ok' not in result:
        raise GmailError('Gmail 未启用或无法启动')
    return {'ok':True}
