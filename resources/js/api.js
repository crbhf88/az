import { reactive } from 'vue'

export const session = reactive({ name: '', role:'', id:null, site:'DroidDesk', csrf: '', ready: false })
export async function api(path, method='GET', data) {
  const res = await fetch('/api/'+path, {
    method, headers: { 'Content-Type':'application/json', Accept:'application/json', 'X-CSRF-TOKEN':session.csrf },
    body: data ? JSON.stringify(data) : undefined,
    cache:'no-store',
  })
  const obj = await res.json().catch(() => ({}))
  if (res.status === 419 || (res.status === 401 && path !== 'login')) {
    session.name = ''
    if (path !== 'session') await init()
    throw Error('登录状态已过期，请重新登录')
  }
  if (!res.ok) {
    if (res.status === 429) throw Error('操作过于频繁，请稍后重试')
    throw Error(obj.message || '请求失败，请检查服务状态')
  }
  if (obj.install) { location.replace('/install'); return obj }
  if (obj.csrf) session.csrf = obj.csrf
  if (path==='session' || path==='login') {
    Object.assign(session,obj)
    document.title=session.site+' · 安卓控制台'
  }
  return obj
}
export async function init() {
  const result = await api('session')
  session.name = result.name
  session.ready = true
}
