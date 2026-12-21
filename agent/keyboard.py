"""Send committed browser text to the focused Android editor. Never log a payload."""
import hashlib
from pathlib import Path
import re
import subprocess
import threading

APK = Path(__file__).with_name('keyboard.apk')
PACKAGE = 'io.droiddesk.keyboard'
IME = PACKAGE + '/.DeskInput'
LOCKS = [threading.Lock() for _ in range(32)]


class InputError(Exception):
    pass


def validate(text):
    if not isinstance(text, str) or not 1 <= len(text) <= 1024 or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', text):
        raise InputError('文本长度应为 1 到 1024 个字符，不能包含控制字符')
    return text.replace('\r\n', '\n').replace('\r', '\n')


def run(name, *args, payload=None, timeout=8):
    cmd = ['/usr/bin/docker', 'exec']
    if payload is not None:
        cmd.append('-i')
    result = subprocess.run(cmd+[name, *args], input=payload, capture_output=True, timeout=timeout)
    if result.returncode:
        raise InputError('安卓输入失败，请点选可编辑的输入框后重试')
    return result.stdout.decode(errors='replace').strip()


def shell(name, command, *args, payload=None):
    # Commands are constant. User text only crosses stdin.
    return run(name, '/system/bin/sh', '-c', command, 'desk', *args, payload=payload)


def installed(name, digest):
    return shell(name, """
        apk=$(cmd package path io.droiddesk.keyboard | head -n 1)
        path=${apk#package:}
        if [ -f "$path" ]; then
            sha256sum "$path" | cut -d' ' -f1
        fi
    """) == digest


def commit(name, text):
    text = validate(text)
    with LOCKS[hash(name) % len(LOCKS)]:
        if text.isascii() and not any(c in text for c in ('\n','\t','%')):
            # Android's native input command treats literal %s as a space.
            value = text.replace(' ', '%s').encode()
            shell(name, 'IFS= read -r value; cmd input text "$value"', payload=value+b'\n')
            return
        if not APK.is_file():
            raise InputError('未安装中文输入组件，请检查 keyboard.apk')
        data=APK.read_bytes()
        digest=hashlib.sha256(data).hexdigest()
        if not installed(name,digest):
            result=run(name,'/system/bin/cmd','package','install','-r','-S',str(len(data)),payload=data,timeout=14)
            if 'Success' not in result or not installed(name,digest):
                raise InputError('安装安卓中文输入组件失败，请检查签名或应用安装权限')
        result = shell(name, r"""
            set -e
            ime=io.droiddesk.keyboard/.DeskInput
            old=$(settings get secure default_input_method)
            [ -n "$old" ] && [ "$old" != null ] || exit 1
            enabled=$(ime list -s | grep -Fx "$ime" || true)
            restore() {
                if [ "$old" != "$ime" ]; then
                    ime set "$old" >/dev/null
                    if [ -z "$enabled" ]; then ime disable "$ime" >/dev/null; fi
                fi
            }
            apk=$(cmd package path io.droiddesk.keyboard | head -n 1)
            pkguid=$(cmd package list packages -U io.droiddesk.keyboard | sed -n 's/^package:io\.droiddesk\.keyboard uid://p')
            [ -n "$pkguid" ] || exit 1
            trap restore EXIT
            if [ -z "$enabled" ]; then ime enable "$ime" >/dev/null; fi
            if [ "$old" != "$ime" ]; then ime set "$ime" >/dev/null; fi
            # docker exec lacks the ART environment Android normally gives adb shell.
            for item in $(tr '\0' '\n' </proc/$(pidof system_server)/environ | grep -E '^(BOOTCLASSPATH|ANDROID_([A-Z0-9_]*ROOT|DATA|STORAGE|ASSETS)|DEX2OATBOOTCLASSPATH|PATH)='); do
                export "$item"
            done
            CLASSPATH="${apk#package:}" app_process /system/bin io.droiddesk.keyboard.Client "$pkguid"
        """,payload=text.encode('utf-8'))
        if result != 'COMMITTED':
            raise InputError('安卓未确认接收文字，请检查输入框焦点')
