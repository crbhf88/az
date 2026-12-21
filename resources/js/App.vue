<script setup>
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import { Settings2, ChevronsUpDown, Mail, Menu, Ellipsis, Video, VideoOff, SwitchCamera, LayoutGrid, ArrowRight, Smartphone, Plus, Search, ChevronDown, Power, RotateCw, Pencil, Trash2, X, Check, Eye, EyeOff,
  Camera, Maximize, Minimize, Volume1, Volume2, Keyboard, Store, LoaderCircle, LogOut, KeyRound, ArrowLeft,
  Circle, Square, RefreshCw, LockKeyhole, UserRound, MonitorSmartphone, Sun, CheckCircle2, AlertCircle, Server } from 'lucide-vue-next'
import Wall from './Wall.vue'
import Admin from './Admin.vue'
import Proxies from './Proxies.vue'
import { Globe2, ShieldCheck, ArrowRightLeft } from 'lucide-vue-next'
import WebCamera from './WebCamera.vue'
import Screen from './Screen.vue'
import { api, init, session } from './api.js'

import { usePhone } from './phone'
const phone=usePhone(), drawer=ref(false), more=ref(false), camera=ref(), typing=ref(false)
const viewport=ref({})
function resize(){
  const v=window.visualViewport
  viewport.value = v && v.scale===1 ? {height:v.height+'px',top:v.offsetTop+'px'} : {}
}
onMounted(()=>{
  resize()
  window.visualViewport?.addEventListener('resize',resize)
  window.visualViewport?.addEventListener('scroll',resize)
})
onUnmounted(()=>{
  window.visualViewport?.removeEventListener('resize',resize)
  window.visualViewport?.removeEventListener('scroll',resize)
})
function closePanels(){drawer.value=more.value=menu.value=false}
const secureUrl = 'https://' + window.location.hostname + '/'
const catalog=ref({proxies:[],pools:[],logs:[]}), managing=ref('')
const navigation=computed(()=>[
  {id:'',name:'设备管理',icon:MonitorSmartphone},
  {id:'wall',name:'多屏控制',icon:LayoutGrid},
  {id:'proxy',name:'代理管理',icon:Globe2},
  ...(session.role==='admin'?[{id:'admin',name:'系统管理',icon:Settings2}]:[])
])
const dirs=ref([]), folder=ref(''), maxRunning=ref(null)
const editableDirs=ref([])
const adminTab=ref('users')
function view(page,tab='users'){
  if(page==='admin') adminTab.value=tab
  closePanels()
  modal.value=''; expanded.value=false; managing.value=page
  if(!page) refresh()
}
function expandDevice(id){ folder.value=''; query.value=''; selected.value=id; view('') }
function wallDialog(id,type){ selected.value=id;open(type) }
const networkState={ready:'出口已验证',failed:'检测失败',pending:'等待检测',stopped:'已关机',direct:'直连'}
async function loadCatalog() {
  const owner=session.name
  if (!owner) return
  try {
    const data=await api('proxies')
    if (owner===session.name) catalog.value=data
  } catch(e) { notify(e.message) }
}
function showDevices(name) {
  if (name) selected.value=devices.value.find(d=>d.mine && d.name===name)?.id
  folder.value='';query.value=''
  view('')
}
function showProxies() {
  view('proxy')
}
const login = ref(''), password = ref(''), reveal = ref(false)
const busy = ref(false), error = ref(''), offline = ref(''), toast = ref('')
const devices = ref([]), selected = ref(''), host = ref(null), query = ref('')
const menu = ref(false), modal = ref(''), form = ref({}), screen = ref(), expanded = ref(false)
const active = computed(() => devices.value.find(d => d.id === selected.value))
const list = computed(() => devices.value.filter(d => (!folder.value || d.directory_id===folder.value) && d.name.toLowerCase().includes(query.value.trim().toLowerCase())))
const online = computed(() => active.value?.state === 'running')
const stateMap = { running:'运行中', stopped:'已关机', booting:'启动中', error:'异常' }
const routeName=computed(()=>{
  const n=active.value?.network
  if (!n?.route) return '直连'
  const line=catalog.value.proxies.find(p=>p.id===(n.current_id||n.proxy_id))
  const pool=catalog.value.pools.find(p=>p.id===n.pool_id)
  return [pool?.name,line?.name,line?.protocol.toUpperCase()].filter(Boolean).join(' · ') || '独立代理'
})
async function networkAction(action) {
  const d=active.value
  if (!d || busy.value) return
  busy.value=true
  try {
    const n=await api('devices/'+d.id+'/'+action,'POST')
    notify(n.exit_ip?'检测出口 '+n.exit_ip+' · '+n.latency+' ms':n.message||networkState[n.status])
    await refresh()
    await loadCatalog()
  } catch(e) { notify(e.message) } finally { busy.value=false }
}
watch([phone,selected,online,managing,()=>session.name],()=>{
  closePanels()
  typing.value=false
  expanded.value=false
})
const gmailLabel=computed(()=>({
  installed:'打开 Gmail', unavailable:'未配置 Gmail', installing:'正在安装', failed:'重试安装', disabled:'Gmail 已停用'
})[active.value?.gmail] || '安装 Gmail')
const gmailBusy=computed(()=>busy.value || ['unavailable','installing','disabled'].includes(active.value?.gmail))
async function gmail(){
  const d=active.value
  if(!online.value || gmailBusy.value) return
  more.value=false
  busy.value=true
  const launch=d.gmail==='installed'
  try{
    const result=await api('devices/'+d.id+'/gmail/'+(launch?'open':'install'),'POST')
    if(!launch){
      notify(result.gmail==='installed'?'Gmail 已安装':'Gmail 正在后台安装')
      await refresh()
    }
  }catch(e){notify(e.message)}finally{busy.value=false}
}
function useTool(key){
  closePanels()
  if(key==='save')screen.value?.save()
  else if(key==='text')open('text')
  else input({key})
}
const titles = {secure:'需要安全访问',camera:'启用安卓摄像头',network:'设备代理',create:'添加设备',edit:'编辑设备',delete:'删除设备',password:'修改密码',text:'发送文本',stop:'关闭设备',restart:'重启设备'}
const tools = [
  ['wake','唤醒屏幕',Sun],['power','电源键',Power],['volumeUp','音量加',Volume2],
  ['volumeDown','音量减',Volume1],['text','发送文本',Keyboard],['store','打开 Google Play',Store],['save','保存截图',Camera]
]
let poll, notice, sequence = 0
function notify(text) {
  toast.value = text
  clearTimeout(notice)
  notice = setTimeout(() => toast.value='', 3500)
}
async function refresh() {
  if (!session.name || document.hidden) return
  const id = ++sequence
  try {
    const data = await api('devices')
    if (id !== sequence || !session.name) return
    devices.value = data.devices
    dirs.value = data.directories
    if(folder.value && !dirs.value.some(d=>d.id===folder.value)) folder.value=''
    maxRunning.value=data.max_running
    host.value = data.host
    offline.value = ''
    if (!active.value || (folder.value && active.value.directory_id!==folder.value)) selected.value = list.value[0]?.id || ''
  } catch (e) { if (id === sequence) offline.value = e.message }
}
watch(() => session.name, name => {
  clearInterval(poll)
  modal.value = ''
  expanded.value = false
  menu.value = false
  if (name) {
    loadCatalog()
    refresh()
    poll = setInterval(() => { if (!busy.value) refresh() }, 5000)
  } else {
    sequence++
    managing.value=''; folder.value=''; dirs.value=[]
    catalog.value={proxies:[],pools:[],logs:[]}
    devices.value = []
    host.value = null
    selected.value = query.value = offline.value = toast.value = ''
  }
})
function escape(e) {
  if (e.key === 'Escape' && !busy.value) {
    if (modal.value) modal.value = ''
    else if (more.value||drawer.value) closePanels()
    else if (menu.value) menu.value = false
    else expanded.value = false
  }
}
onMounted(async () => {
  document.addEventListener('visibilitychange', refresh)
  document.addEventListener('keydown',escape)
  try { await init() } catch { session.ready=true; error.value='服务连接失败，请刷新后重试' }
})
onUnmounted(() => {
  clearInterval(poll)
  document.removeEventListener('keydown',escape)
  document.removeEventListener('visibilitychange',refresh)
})
async function signIn() {
  busy.value=true
  error.value=''
  try {
    if (!session.csrf) await init()
    session.name = (await api('login','POST',{name:login.value,password:password.value})).name
    password.value = ''
    reveal.value = false
  } catch (e) { error.value=e.message } finally { busy.value=false }
}
async function signOut() {
  try { await api('logout','POST'); session.name=''; error.value='' }
  catch (e) { notify(e.message) }
}
async function open(type) {
  closePanels()
  menu.value = false
  error.value = ''
  const d = active.value
  if (['create','network','edit'].includes(type)) loadCatalog()
  editableDirs.value=dirs.value
  if(type==='edit' && !d.mine){
    try{
      const {directories}=await api('admin/directories')
      if(d.id!==active.value?.id) return
      editableDirs.value=directories.filter(dir=>d.owner.role==='admin'||dir.members.includes(d.owner.id))
    }catch(e){notify(e.message);return}
  }
  form.value = {id:d?.id,auto_start:type==='create'?true:undefined,directory_id:type==='create'?(folder.value||dirs.value[0]?.id):d?.directory_id,route:type==='create'?'':(d?.network?.route||''), name:type==='edit'?d.name:'',resolution:type==='edit'?d.resolution:'720x1280'}
  modal.value = type
}
// Preserve tap, text and key order even when the on-device keyboard is starting.
const pending = []
let sending = false
watch([selected,online,managing,()=>session.name], () => { pending.length = 0 })
async function input(data) {
  if (!online.value || managing.value) return
  const id = active.value.id
  const last = pending.at(-1)
  if (data.key === 'text' && last?.id === id && last.data.key === 'text' &&
      Array.from(last.data.text + data.text).length <= 1024) {
    last.data.text += data.text
    return
  }
  pending.push({id,data})
  if (sending) return
  sending = true
  try {
    while (pending.length) {
      const next = pending.shift()
      if (next.id === active.value?.id && online.value)
        await api('devices/'+next.id+'/input','POST',next.data)
    }
  } catch (e) {
    pending.length = 0
    notify(e.message)
  } finally { sending = false }
}
async function submit(type = modal.value) {
  if (busy.value || type==='secure') return
  const f = form.value
  let creationNotice=''
  const changed = active.value?.mine && ['network','edit'].includes(type) && f.route!==(active.value?.network?.route||'')
  if (changed && !confirm(!f.route?'解除代理后设备将恢复直连，确认继续？':active.value.network.route?'切换会中断当前网络连接，确认继续？':'首次绑定将重建设备容器并保留应用数据，运行中的设备会重启。确认继续？')) return
  busy.value = true
  error.value = ''
  const target = 'devices/'+(type==='start'?selected.value:f.id)
  try {
    if (type==='password') {
      await api('password','POST',{current:f.current,password:f.password})
    } else if (type==='text') {
      await api(target+'/input','POST',{key:'text',text:f.text})
    } else if (type==='camera') {
      await api(target+'/enable-camera','POST')
    } else if (type==='network') {
      if (changed) await api(target+'/proxy','PUT',{route:f.route})
    } else if (type==='create' || type==='edit') {
      const res = await api(type==='create'?'devices':target,type==='create'?'POST':'PATCH',
        { name:f.name.trim(),auto_start:f.auto_start,resolution:f.resolution,route:f.route,directory_id:f.directory_id })
      if (changed) await api(target+'/proxy','PUT',{route:f.route})
      query.value=''
      if(folder.value) folder.value=f.directory_id
      if (type==='create') {
        selected.value=res.id
        if (res.started===false) creationNotice='设备已创建，保持关机'+(res.reason?'。'+res.reason:'')
      }
    } else if (type==='delete') {
      await api(target,'DELETE')
    } else await api(target+'/'+type,'POST')
    modal.value=''
    form.value={}
    notify(creationNotice || ({camera:'设备正在重启，启动后请再次点击共享摄像头',network:'网络配置已保存',create:'设备已创建，正在启动',edit:'设备信息已保存',delete:'设备已删除',password:'密码已修改',text:'文本已发送',start:'正在启动',stop:'设备已关机',restart:'正在重启'})[type])
  } catch (e) {
    if (e.message.startsWith('设备已保存')) { modal.value='';query.value='' }
    if (modal.value) error.value=e.message
    else notify(e.message)
  } finally {
    await refresh()
    busy.value=false
  }
}
</script>

<template>
  <div v-if="!session.ready" class="loading"><LoaderCircle class="spin"/></div>
  <main v-else-if="!session.name" class="login">
    <section class="hero">
      <div class="brand"><img src="/logo.svg" alt="">{{session.site}}</div>
      <div class="art">
        <div class="orbit"/><div class="orbit inner"/>
        <div class="phone base"></div><div class="phone mid"></div>
        <div class="phone glass">
          <svg width="121" viewBox="0 0 120 76" fill="#68f1c5">
            <path d="M6 70a54 54 0 0 1 108 0Z"/>
            <path d="M17 5l17 25M103 5 86 30" stroke="#68f1c5" stroke-width="5" stroke-linecap="round"/>
            <g fill="#10524e"><circle cx="34" cy="49" r="5"/><circle cx="86" cy="49" r="5"/></g>
          </svg>
        </div>
      </div>
      <div class="caption"><small>ANDROID &nbsp; / &nbsp; WORKSPACE</small><h1>安卓设备工作台</h1></div>
    </section>
    <section class="signin">
      <form @submit.prevent="signIn">
        <div class="brand"><img src="/logo.svg" alt="">{{session.site}}</div>
        <h1>登录控制台</h1>
        <p>使用管理账号访问你的安卓设备</p>
        <label>账号<div class="field"><UserRound/><input required v-model.trim="login" autocomplete="username" placeholder="请输入账号" maxlength="64"></div></label>
        <label>密码<div class="field"><LockKeyhole/><input required v-model="password" :type="reveal?'text':'password'" autocomplete="current-password" placeholder="请输入密码">
          <button type="button" :aria-label="reveal?'隐藏密码':'显示密码'" @click="reveal=!reveal"><EyeOff v-if="reveal"/><Eye v-else/></button></div></label>
        <p class="error" v-if="error">{{error}}</p>
        <button class="primary" :disabled="busy">登录 <LoaderCircle v-if="busy" class="spin"/><ArrowRight v-else/></button>
      </form>
    </section>
  </main>
  <div v-else class="desk" :class="{handset:phone,'phone-desk':phone&&!managing}" :style="phone&&!managing?viewport:null" @click="menu=false">
    <div v-if="phone && managing" class="mobile-nav">
      <button aria-label="打开导航" :aria-expanded="drawer" @click="drawer=true"><Menu/></button>
      <div class="brand"><img src="/logo.svg" alt=""/>{{session.site}}</div>
    </div>
    <div v-if="phone && managing && drawer" class="nav-shade" @click="closePanels"></div>
    <header v-if="!phone || (managing && drawer)" class="sidebar">
      <div class="brand"><img src="/logo.svg" alt=""/><span>{{session.site}}</span>
        <button v-if="phone" class="icon" aria-label="关闭导航" @click="closePanels"><X/></button>
      </div>
      <nav aria-label="主导航">
        <button v-for="item in navigation" :key="item.id" :aria-label="item.name" :title="item.name"
          :aria-current="managing===item.id?'page':null" @click="item.id?view(item.id):showDevices()">
          <component :is="item.icon"/><span>{{item.name}}</span>
        </button>
      </nav>
      <div class="account">
        <button @click.stop="menu=!menu" :disabled="busy" :aria-expanded="menu" aria-label="账户菜单">
          <b>{{session.name[0].toUpperCase()}}</b>
          <span class="account-name">{{session.name}}<small>{{session.role==='admin'?'管理员':'普通用户'}}</small></span>
          <ChevronsUpDown :size="15"/>
        </button>
        <div v-if="menu" class="dropdown">
          <button @click="open('password')"><KeyRound/>修改密码</button>
          <button @click="signOut"><LogOut/>退出登录</button>
        </div>
      </div>
    </header>
    <div v-if="offline" class="warn">{{offline}}<button @click="refresh">重试</button></div>
    <Wall v-if="managing==='wall'" :devices="devices" :dirs="dirs" :host="host" @notify="notify" @refresh="refresh" @expand="expandDevice" @dialog="wallDialog"/>
    <Admin :initial-tab="adminTab" :host="host" v-else-if="managing==='admin' && session.role==='admin'" @notify="notify" @updated="refresh"/>
    <Proxies v-else-if="managing==='proxy'" :catalog="catalog" :devices="devices" @load="loadCatalog" @notify="notify" @devices="showDevices()" @openDevice="showDevices"/>
    <main v-else class="workspace">
      <div v-if="phone&&!expanded" class="phone-head">
        <button aria-label="切换设备" @click="drawer=true"><Menu/></button>
        <button class="phone-name" @click="drawer=true"><strong>{{active?.name||'设备列表'}}</strong><ChevronDown :size="15"/></button>
        <span v-if="active" :class="['status',active.state]">{{stateMap[active.state]}}</span>
        <button aria-label="多屏控制" @click="view('wall')"><LayoutGrid/></button>
        <button v-if="active" aria-label="全屏" @click="expanded=true"><Maximize/></button>
      </div>
      <div v-if="phone&&drawer" class="phone-shade" @click="closePanels"></div>
      <aside v-show="!phone||drawer" :role="phone?'dialog':null" aria-label="设备列表">
        <div class="drawer-head" v-if="phone"><img src="/logo.svg" alt=""/><b>{{session.site}}</b><button aria-label="关闭设备列表" @click="closePanels"><X/></button></div>
        <div class="row"><h2>{{session.role==='admin'?'全部设备':'我的设备'}} <span class="count">{{list.length}}</span></h2>
          <button class="icon" title="刷新" @click="refresh"><RefreshCw/></button></div>
        <select class="folder-filter" aria-label="设备目录" v-model="folder" @change="query='';selected=devices.find(d=>!folder||d.directory_id===folder)?.id||''">
          <option value="">全部目录</option><option v-for="dir in dirs" :key="dir.id" :value="dir.id">{{dir.name}}</option>
        </select>
        <div class="field search"><Search/><input v-model="query" type="search" placeholder="搜索设备"></div>
        <button class="primary" :disabled="!dirs.length" @click="open('create')"><Plus/>添加设备</button>
        <div class="list">
          <button v-for="d in list" :key="d.id" :class="['device', {chosen:d.id===selected}]" @click="selected=d.id;drawer=false">
            <span class="symbol"><Smartphone :size="22"/></span>
            <span class="metadata"><strong>{{d.name}}</strong><small>{{dirs.find(x=>x.id===d.directory_id)?.name}} · {{d.owner.name}}</small></span>
            <span :class="['status', d.state]">{{stateMap[d.state]}}</span>
          </button>
          <p v-if="!list.length">{{query?'未找到匹配设备':host?'暂无设备':'正在获取设备…'}}</p>
        </div>
        <div class="host" v-if="host"><div class="row"><span><Server/>主机资源</span><span>{{host.active}} / {{host.limit}} 台运行</span></div>
          <div class="meter"><i :style="{width:Math.min(100,100*host.active/Math.max(1,host.limit))+'%'}"></i></div>
          <div class="row">
            <small>可用内存 {{(host.memory/1024).toFixed(1)}} GiB <span v-if="maxRunning">个人上限 {{maxRunning}} 台</span></small>
            <button v-if="session.role==='admin'" class="textlink" @click="view('admin','resources')">调整主机上限</button>
          </div>
        </div>
        <div v-if="phone" class="drawer-links">
          <button v-for="item in navigation.slice(1)" :key="item.id" @click="view(item.id)"><component :is="item.icon"/>{{item.name}}</button>
          <button @click="open('password')"><KeyRound/>修改密码</button><button @click="signOut"><LogOut/>退出登录</button>
        </div>
      </aside>
      <section v-if="active" :class="['panel',{expanded}]">
        <div class="panelhead">
          <div class="summary"><div class="name"><h2>{{active.name}}</h2><span :class="['status',active.state]">{{stateMap[active.state]}}</span></div>
            <small>Android 13 <em>·</em> {{active.resolution.replace('x',' × ')}} <em>·</em>
              <span :class="{enabled:active.gms}">{{online?active.gms?'Google 服务已启用':'Google 服务异常':'Google 服务待检测'}}</span>
            </small>
          </div>
          <div class="actions">
            <button class="outline" :disabled="busy" @click="open('edit')" title="编辑设备"><Pencil/><span>编辑</span></button>
            <button class="outline" v-if="online || active.state==='booting'" :disabled="busy" @click="open('restart')" title="重启设备"><RotateCw/><span>重启</span></button>
            <button class="outline" v-if="online || active.state==='booting'" :disabled="busy" @click="open('stop')" title="关闭设备"><Power/><span>关机</span></button>
            <button class="outline danger" @click="open('delete')" :disabled="busy" title="删除设备"><Trash2/></button>
          </div>
        </div>
        <div class="network-bar">
          <button class="textlink" @click="open('network')" title="设置设备代理"><Globe2/>{{routeName}}<ChevronDown/></button>
          <template v-if="active.network?.route">
            <span class="protected"><ShieldCheck/>禁止直连</span>
            <span :class="{error:active.network.status==='failed'}" :title="active.network.message">
              {{active.network.exit_ip?active.network.exit_ip+' · '+active.network.latency+' ms':networkState[active.network.status]}}
            </span>
            <small v-if="active.network.expires">到期 {{new Date(active.network.expires*1000).toLocaleString()}}</small>
            <button class="textlink" :disabled="busy || !online" @click="networkAction('network/test')">检测出口</button>
            <button class="textlink" :disabled="busy || !online" @click="networkAction('proxy/rotate')"><ArrowRightLeft/>切换线路</button>
          </template>
          <button v-else-if="active.mine" class="textlink" @click="open('network')">绑定代理</button>
        </div>
        <div class="stage">
          <button class="expand" :title="expanded?'退出全屏':'全屏'" @click="expanded=!expanded"><Minimize v-if="expanded"/><Maximize v-else/></button>
          <template v-if="online">
            <Screen ref="screen" :mobile="phone" @typing="typing=$event" :key="active.id" :device="active" @input="input" @notify="notify"/>
            <WebCamera ref="camera" :key="'camera-'+active.id" :device="active" @notify="notify" @enable="open('camera')" @secure="open('secure')"/>
            <div class="tools">
              <button v-for="[key,label,icon] in tools" :key="key" :title="label" :aria-label="label"
                @click="useTool(key)"><component :is="icon"/></button>
              <button :aria-label="gmailLabel" :title="gmailLabel" :disabled="gmailBusy" @click="gmail"><Mail/></button>
            </div>
            <div class="navkeys">
              <button title="返回" @click="input({key:'back'})"><ArrowLeft/></button>
              <button title="主屏幕" @click="input({key:'home'})"><Circle/></button>
              <button title="最近任务" @click="input({key:'recent'})"><Square/></button>
            </div>
          </template>
          <div v-else-if="active.state==='booting'" class="placeholder"><LoaderCircle class="spin" :size="35"/><h3>正在启动 Android</h3><p>首次启动需要一些时间，画面会自动连接</p></div>
          <div v-else class="placeholder"><Smartphone :size="42"/><h3>{{active.state==='stopped'?'设备已关机':'设备状态异常'}}</h3>
            <template v-if="host && host.active>=host.limit">
              <p>主机已运行 {{host.active}} 台，上限 {{host.limit}} 台</p>
              <button v-if="session.role==='admin'" class="outline" @click="view('admin','resources')"><Settings2/>调整主机上限</button>
            </template>
            <button :disabled="busy" class="primary" @click="submit('start')"><Power/>启动设备</button></div>
        </div>
        <div v-if="phone" class="phone-dock">
          <button aria-label="返回" :disabled="!online" @click="input({key:'back'})"><ArrowLeft/></button>
          <button aria-label="主屏幕" :disabled="!online" @click="input({key:'home'})"><Circle/></button>
          <button aria-label="最近任务" :disabled="!online" @click="input({key:'recent'})"><Square/></button>
          <button aria-label="手机键盘" :aria-pressed="typing" :disabled="!online" @pointerdown.prevent @click="screen?.toggleKeyboard()"><Keyboard/></button>
          <button aria-label="更多工具" :class="{recording:camera?.phase!=='off'&&online&&camera}" @click="more=true"><Ellipsis/></button>
          <button v-if="expanded" aria-label="退出全屏" @click="expanded=false"><Minimize/></button>
        </div>
      </section>
      <section v-else class="panel placeholder"><MonitorSmartphone :size="48"/><h2>{{offline?'控制服务未连接':host?(dirs.length?'当前目录暂无设备':'请联系管理员分配目录'):'正在加载'}}</h2>
        <button v-if="host && dirs.length" class="primary" @click="open('create')"><Plus/>添加设备</button></section>
      <div v-if="phone&&more&&active" class="phone-shade sheet-wrap" @click.self="closePanels">
        <section class="phone-sheet" role="dialog" aria-label="更多工具">
          <div class="row"><strong>{{active.name}}</strong><button aria-label="关闭工具" @click="closePanels"><X/></button></div>
          <small>Android 13 · {{active.resolution}} · {{active.gms?'Google 服务已启用':'Google 服务待检测'}}</small>
          <div class="sheet-tools" v-if="online">
            <button @click="gmail" :disabled="gmailBusy"><Mail/>{{gmailLabel}}</button>
            <button @click="more=false;camera?.toggle()"><Video v-if="camera?.phase==='off'"/><VideoOff v-else/>{{camera?.phase==='off'?'共享摄像头':'停止共享'}}</button>
            <button @click="camera?.flip()" :disabled="camera?.phase!=='off'"><SwitchCamera/>{{camera?.facing==='user'?'前置镜头':'后置镜头'}}</button>
            <button v-for="[key,label,icon] in tools" :key="key" @click="useTool(key)"><component :is="icon"/>{{key==='store'?'Google Play':label}}</button>
          </div>
          <div class="network-bar">
            <button @click="open('network')"><Globe2/>{{routeName}}<ChevronDown/></button>
            <template v-if="active.network?.route">
              <span class="protected"><ShieldCheck/>禁止直连</span>
              <span>{{active.network.exit_ip||networkState[active.network.status]}}</span>
              <button :disabled="busy||!online" @click="networkAction('network/test')">检测出口</button>
              <button :disabled="busy||!online" @click="networkAction('proxy/rotate')">切换线路</button>
            </template>
          </div>
          <div class="sheet-actions">
            <button @click="open('edit')"><Pencil/>编辑</button>
            <template v-if="online||active.state==='booting'">
              <button @click="open('restart')"><RotateCw/>重启</button><button @click="open('stop')"><Power/>关机</button>
            </template>
            <button class="danger" @click="open('delete')"><Trash2/>删除</button>
          </div>
        </section>
      </div>
    </main>
    <div class="backdrop" v-if="modal" @click.self="!busy && (modal='')">
      <form class="dialog" @submit.prevent="submit()" role="dialog" aria-modal="true">
        <div class="row"><h2>{{titles[modal]}}</h2><button class="icon" type="button" @click="modal=''" :disabled="busy"><X/></button></div>
        <template v-if="['create','edit'].includes(modal)">
          <label>一级目录<select required v-model="form.directory_id" :disabled="modal==='edit' && session.role!=='admin'">
            <option v-for="dir in editableDirs" :key="dir.id" :value="dir.id">{{dir.name}}</option>
          </select></label>
          <label>设备名称<input required v-model="form.name" maxlength="48" placeholder="例如 Pixel 02"></label>
          <label>显示分辨率<select v-model="form.resolution" :disabled="modal==='edit' && active?.state!=='stopped'">
            <option v-for="r in ['540x960','720x1280','1080x1920']" :key="r" :value="r">{{r.replace('x',' × ')}}</option>
          </select></label>
          <p v-if="modal==='edit'">修改分辨率前请先关机，设备数据会保留。</p>
          <template v-else>
            <label class="tick auto-start"><input type="checkbox" v-model="form.auto_start">创建后尝试开机</label>
            <p v-if="form.auto_start && host && host.active>=host.limit">主机运行名额已满（{{host.active}} / {{host.limit}} 台），设备将保存为关机状态。<template v-if="session.role==='admin'">可在「系统管理 → 主机资源」调整上限。</template></p>
            <p v-else>Android 13 · 已集成 Google Play 服务。{{form.auto_start?'达到配额或内存不足时仅创建。':'稍后可手动开机。'}}</p>
          </template>
        </template>
        <template v-else-if="modal==='network'">
          <p>{{active?.name}} · 当前{{routeName}}<br>{{active?.network?.message}}</p>
        </template>
        <template v-else-if="modal==='password'">
          <label>当前密码<input type="password" autocomplete="current-password" required v-model="form.current"></label>
          <label>新密码<input type="password" autocomplete="new-password" required minlength="12" v-model="form.password" placeholder="至少 12 个字符"></label>
        </template>
        <label v-else-if="modal==='text'">先点选安卓输入框，再发送文本
          <textarea class="send-text" v-model="form.text" rows="4" required maxlength="1024" autocomplete="off" placeholder="支持中文、英文和多行文本，也可点击画面直接打字"/>
        </label>
        <template v-else-if="modal==='secure'">
          <p>普通局域网 HTTP 页面无法调用浏览器摄像头。在服务器本机打开本机入口，其他电脑或手机请使用受信任的 HTTPS 证书。</p>
          <div class="camera-links"><a href="http://127.0.0.1:9080/">本机入口</a><a :href="secureUrl">局域网 HTTPS</a></div>
        </template>
        <p v-else-if="modal==='camera'">「{{active?.name}}」需要更换为带相机服务的镜像并重启。将保留应用数据和代理绑定，当前操作会中断。重启后再次点击共享摄像头，浏览器授权后安卓应用即可使用画面。</p>
        <p v-else-if="modal==='delete'">确定删除「{{active?.name}}」？设备和全部应用数据将永久删除，此操作无法撤销。</p>
        <p v-else>确定{{modal==='stop'?'关闭':'重启'}}「{{active?.name}}」？当前操作将中断。</p>
        <template v-if="modal==='create'||(['network','edit'].includes(modal)&&active?.mine)">
          <label>网络出口<select v-model="form.route">
            <option value="">直连（不使用代理）</option>
            <optgroup v-if="catalog.proxies.length" label="独立线路">
              <option v-for="p in catalog.proxies" :key="p.id" :value="'proxy:'+p.id">{{p.name}} · {{p.protocol.toUpperCase()}}</option>
            </optgroup>
            <optgroup v-if="catalog.pools.length" label="代理池">
              <option v-for="g in catalog.pools" :key="g.id" :value="'pool:'+g.id">{{g.name}} · {{g.members.length}} 条</option>
            </optgroup>
          </select></label>
          <p v-if="form.route">自动启用断线保护。代理不可用时禁止直接联网，网页控制仍可使用。</p>
          <button class="textlink" type="button" style="margin-top:12px" @click="showProxies">前往代理管理 <ArrowRight/></button>
        </template>
        <p v-if="error" class="error">{{error}}</p>
        <div class="footer" v-if="modal!=='secure'"><button type="button" class="outline" :disabled="busy" @click="modal=''">取消</button>
          <button :class="['primary',{destructive:modal==='delete'}]" :disabled="busy"><LoaderCircle v-if="busy" class="spin"/><Check v-else/>
          {{modal==='camera'?'重启并启用':modal==='create'?(form.auto_start?'创建设备':'仅创建'):modal==='delete'?'确认删除':'确定'}}</button></div>
      </form>
    </div>
    <div class="toast" role="status" v-if="toast"><AlertCircle v-if="toast.includes('失败')"/><CheckCircle2 v-else/>{{toast}}</div>
  </div>
</template>
