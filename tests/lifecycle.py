"""Run against a test account. Only deletes the new instance created by this test."""
import getpass
import json
import os
import uuid
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, Request

base = os.environ.get('DESK_URL','http://127.0.0.1').rstrip('/')
user = os.environ.get('DESK_USER','admin')
password = os.environ.get('DESK_PASSWORD') or getpass.getpass('DroidDesk password: ')
client = build_opener(HTTPCookieProcessor())
token = ''

def request(method, path, data=None, expected=200):
    global token
    req = Request(base+'/api/'+path, method=method,
                  headers={'Content-Type':'application/json','Accept':'application/json','X-CSRF-TOKEN':token},
                  data=json.dumps(data).encode() if data else None)
    try:
        response = client.open(req, timeout=45)
    except HTTPError as exc:
        response = exc
    print(method, path, response.status, flush=True)
    assert response.status == expected, response.read()[:200]
    obj = json.load(response)
    token = obj.get('csrf',token)
    return obj

request('GET','devices',expected=401)
request('GET','session')
request('POST','login',{'name':user,'password':password})
data = {'name':'check-'+uuid.uuid4().hex[:10], 'resolution':'540x960'}
request('POST','devices',dict(data,resolution='1x1'),422)
device = request('POST','devices',data,201)
path = 'devices/'+device['id']
try:
    request('POST','devices',data,422)
    edit = dict(data,resolution='720x1280',name=data['name']+'-edit')
    request('PATCH',path,edit,409)
    request('POST',path+'/stop')
    request('PATCH',path,edit)
    record = next(d for d in request('GET','devices')['devices'] if d['id']==device['id'])
    assert record['state']=='stopped' and record['resolution']==edit['resolution'] and record['name']==edit['name']
    request('POST',path+'/start')
    request('POST',path+'/restart')
finally:
    request('DELETE',path)
request('GET',path+'/stream',expected=404)
request('POST','logout')
request('GET','devices',expected=401)
print('OK')
