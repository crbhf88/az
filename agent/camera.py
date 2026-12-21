"""Private camera stream per Android container. No frame or token logging."""
import base64
import io
import os
import secrets
import select
import struct
import subprocess as sp
import threading
import time
from PIL import Image

LOCK = threading.RLock()
LIVE = {}
TIMEOUT = 3.0
DOCKER = '/usr/bin/docker'


class CameraError(Exception):
    pass


def clean_frame(encoded):
    if not isinstance(encoded,str) or not 1 <= len(encoded) <= 349528:
        raise CameraError('画面过大')
    try:
        raw = base64.b64decode(encoded,validate=True)
        with Image.open(io.BytesIO(raw),formats=['JPEG']) as im:
            if im.size!=(640,480) or im.mode!='RGB':
                raise CameraError('仅接受 640×480 彩色 JPEG')
            buf=io.BytesIO()
            im.save(buf,'JPEG',quality=83,subsampling=2)
            data=buf.getvalue()
            if len(data)>262144:
                raise CameraError('相机帧过大')
            return data
    except (ValueError,OSError,Image.DecompressionBombError):
        raise CameraError('无效的相机画面') from None


def end(name):
    with LOCK:
        session=LIVE.pop(name,None)
    if session:
        proc=session['proc']
        proc.stdin.close()
        try:
            proc.wait(timeout=0.5)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()


def reap(name,token):
    while True:
        with LOCK:
            session=LIVE.get(name)
            if not session or session['token']!=token:
                return
            remaining=session['expires']-time.monotonic()
            if remaining<=0:
                end(name)
                return
        time.sleep(remaining)


def begin(name):
    with LOCK:
        if name in LIVE:
            raise CameraError('该设备正在共享摄像头，请先关闭原页面的共享')
        token=secrets.token_hex(24)
        proc=sp.Popen([DOCKER,'exec','-i',name,'/system/bin/desk-camera','--feed'],
                      stdin=sp.PIPE,stdout=sp.DEVNULL,stderr=sp.DEVNULL,bufsize=0)
        os.set_blocking(proc.stdin.fileno(),False)
        LIVE[name]={'token':token,'expires':time.monotonic()+TIMEOUT,'proc':proc}
        threading.Thread(target=reap,args=(name,token),daemon=True).start()
        return {'token':token}


def handle(name,data):
    action=data['action']
    if action=='camera-start':
        return begin(name)
    frame=clean_frame(data.get('image')) if action=='camera-frame' else None
    with LOCK:
        session=LIVE.get(name)
        if not session or data.get('token')!=session['token']:
            if action=='camera-stop':
                return {'ok':True}
            raise CameraError('相机连接已结束，请重新开启')
        if action=='camera-stop':
            end(name)
            return {'ok':True}
        fd=session['proc'].stdin.fileno()
        payload=memoryview(struct.pack('<I',len(frame))+frame)
        deadline=time.monotonic()+0.75
        try:
            while payload:
                delay=deadline-time.monotonic()
                if delay<=0 or not select.select([],[fd],[],delay)[1]:
                    raise TimeoutError
                payload=payload[os.write(fd,payload):]
        except OSError:
            end(name)
            raise CameraError('安卓相机未响应，请重启该设备后再试') from None
        session['expires']=time.monotonic()+TIMEOUT
        return {'ok':True}
