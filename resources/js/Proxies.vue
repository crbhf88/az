<script setup>
import { computed,ref,onMounted,onUnmounted } from 'vue'
import { ClipboardPaste, Plus, X, RefreshCw, Upload, Globe2, Layers3, ShieldCheck, Pencil, Trash2, Activity, Search, LoaderCircle, ArrowLeft } from 'lucide-vue-next'
import { api } from './api'

const props=defineProps({catalog:Object,devices:Array})
const emit=defineEmits(['load','notify','devices','openDevice'])
const tab=ref('lines'), search=ref(''), editor=ref(''), draft=ref({}), busy=ref(false), error=ref('')
const groups={lines:'代理线路',pools:'代理池',logs:'运行日志'}
const labels={static:'固定代理',gateway:'动态网关',api:'API 提取'}
const formats={
  auto:'自动识别 · 可混合粘贴',
  colon:'hostname:port:username:password',
  url:'socks5://username:password@host:port',
  auth_first:'username:password@hostname:port',
  host_first:'hostname:port@username:password'
}
const samples={
  colon:'p.test:1080:user:pass',
  url:'socks5://u:p@p.test:1080',
  auth_first:'user:pass@p.test:1080',
  host_first:'p.test:1080@user:pass'
}
const inputLines=ref()
const lineCount=computed(()=>draft.value.lines?.split(/\r\n?|\n/).filter(line=>line.trim()).length||0)
async function pasteLines(){
  const target=draft.value
  error.value=''
  try {
    const text=await navigator.clipboard.readText()
    if(!text.trim()) throw Error()
    if(target===draft.value) target.lines=[target.lines.trimEnd(),text.trim()].filter(Boolean).join('\n')
  } catch {
    if(target!==draft.value) return
    inputLines.value?.focus()
    error.value='无法读取剪贴板，请在输入框中长按粘贴或按 Ctrl / ⌘ + V'
  }
}
const names={pending:'未检测',ready:'可用',failed:'检测失败'}
const filtered=computed(()=>props.catalog.proxies.filter(p =>
  [p.name,p.protocol,p.host,p.exit_ip].join(' ').toLowerCase().includes(search.value.trim().toLowerCase())))
const sessionMinutes=computed(()=>{
  const address=draft.value.provider?.url
  if(!address) return 0
  try {
    const url=new URL(address)
    const minutes=Number(url.searchParams.get('time'))
    return url.hostname==='white.1024proxy.com' && url.pathname==='/white/api' &&
      Number.isInteger(minutes) && minutes>=1 && minutes<=120 ? minutes : 0
  } catch { return 0 }
})
let timer
onMounted(()=>{emit('load'); timer=setInterval(()=>{if(!document.hidden && !busy.value) emit('load')},15000)})
onUnmounted(()=>clearInterval(timer))
function open(type,item={}) {
  error.value=''
  editor.value=type
  draft.value={name:'',kind:'static',format:'auto',lines:'',protocol:'http',udp:false,interval_minutes:0,
    ...item, members:[...(item.members||[])],provider:{method:'GET',ttl:300,url:'',mapping:'',headers:'',body:''}}
}
function close() {
  if (busy.value) return
  draft.value={}
  editor.value=''
}
async function run(action) {
  if(busy.value) return
  busy.value=true
  error.value=''
  try {
    const note=await action()
    emit('notify',note)
    editor.value=''
    draft.value={}
  } catch(e) {
    if(editor.value) error.value=e.message
    else emit('notify',e.message)
  } finally {
    busy.value=false
    emit('load')
  }
}
function test(p) {
  run(async()=>{
    const result=await api(p.provider_id?'proxy-providers/'+p.provider_id+'/fetch':'proxies/'+p.id+'/test','POST')
    return '出口 '+result.exit_ip+' · '+result.latency+' ms'+(p.protocol==='socks5'?(result.udp_supported?' · 支持 UDP 关联':' · UDP 未确认'):'')+(result.expires?' · 有效至 '+new Date(result.expires*1000).toLocaleTimeString():'')
  })
}
function submit() {
  const f=draft.value
  run(async()=>{
    const isPool=['pool','deletePool'].includes(editor.value)
    const path=(isPool?'proxy-pools':'proxies')+(f.id?'/'+f.id:'')
    if(editor.value.startsWith('delete')) {
      await api(path,'DELETE')
      return '已删除'
    }
    if(editor.value==='import') {
      const result=await api('proxies/import','POST',{protocol:f.protocol,format:f.format,lines:f.lines})
      tab.value='lines'
      search.value=''
      return '成功导入 '+result.count+' 条代理'
    }
    const data=isPool?{name:f.name,members:f.members,interval_minutes:f.interval_minutes}:{
      name:f.name,protocol:f.protocol,kind:f.kind,username:f.username,password:f.password,clear_auth:f.clear_auth,
      host:f.host,port:f.port,udp:f.udp,provider:f.kind==='api'?f.provider:undefined
    }
    await api(path,f.id?'PATCH':'POST',data)
    return isPool?'代理池已保存':'代理线路已保存'
  })
}
</script>
<template>
  <main class="proxy-page">
    <div class="proxy-title">
      <div><h1>代理管理</h1><p>按设备分配网络出口，已绑定的设备始终启用断线保护。</p></div>
      <div class="actions">
        <button class="outline" @click="open('import')"><Upload/>批量导入</button>
        <button class="primary" @click="open(tab==='pools'?'pool':'line')"><Plus/>{{tab==='pools'?'创建代理池':'添加代理'}}</button>
      </div>
    </div>
    <section class="proxy-table">
      <div class="proxy-tabs">
        <div class="segments">
          <button v-for="(label,key) in groups" :key="key" :class="{chosen:tab===key}" @click="tab=key">{{label}}
            <small v-if="key!=='logs'">{{key==='lines'?catalog.proxies.length:catalog.pools.length}}</small>
          </button>
        </div>
        <div v-if="tab==='lines'" class="field search"><Search/><input v-model="search" placeholder="名称、协议或 IP" type="search"></div>
        <button class="icon" title="刷新" @click="emit('load')"><RefreshCw :class="{spin:busy}"/></button>
      </div>
      <div v-if="tab==='lines' && filtered.length" class="table-scroll lines">
        <table>
          <thead><tr><th>线路名称</th><th>协议</th><th>最近检测出口</th><th>延迟</th><th>关联设备</th><th>状态</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="p in filtered" :key="p.id">
              <td><strong>{{p.name}}</strong><small>{{labels[p.kind]}} {{p.host?' · '+p.host+':'+p.port:''}}</small></td>
              <td>{{p.protocol.toUpperCase()}}<small v-if="p.auth">账号认证</small></td>
              <td>{{p.exit_ip||'—'}}</td><td>{{p.latency!=null?p.latency+' ms':'—'}}</td>
              <td><button v-for="d in p.devices" :key="d.name" class="textlink" @click="emit('openDevice',d.name)">{{d.name}}</button>{{p.devices.length?'':'—'}}</td>
              <td><span :class="['status',{running:p.status==='ready',error:p.status==='failed'}]">{{names[p.status]}}</span><small v-if="p.last_error" class="reason">{{p.last_error}}</small></td>
              <td><div class="actions"><button class="textlink" :disabled="busy" @click="test(p)"><Activity/>{{p.provider_id?'提取测试':'测试'}}</button>
              <button class="icon" :disabled="busy" title="编辑线路" @click="open('line',p)"><Pencil/></button>
              <button class="icon danger" :disabled="busy" title="删除线路" @click="open('delete',p)"><Trash2/></button></div></td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-else-if="tab==='pools' && catalog.pools.length" class="table-scroll">
        <table><thead><tr><th>代理池</th><th>线路顺序</th><th>轮换策略</th><th>关联设备</th><th>操作</th></tr></thead>
          <tbody><tr v-for="g in catalog.pools" :key="g.id">
            <td><strong>{{g.name}}</strong></td>
            <td>{{g.members.map(id=>catalog.proxies.find(p=>p.id===id)?.name).join(' → ')}}</td>
            <td>{{g.interval_minutes?'每 '+g.interval_minutes+' 分钟':'保持出口，故障切换'}}</td>
            <td>{{g.devices.join('、')||'—'}}</td>
            <td><div class="actions"><button class="icon" title="编辑代理池" @click="open('pool',g)"><Pencil/></button>
              <button class="icon danger" title="删除代理池" @click="open('deletePool',g)"><Trash2/></button></div></td>
          </tr></tbody>
        </table>
      </div>
      <div v-else-if="tab==='logs' && catalog.logs.length" class="table-scroll">
        <table><thead><tr><th>时间</th><th>设备</th><th>事件</th></tr></thead>
          <tbody><tr v-for="log in catalog.logs" :key="log.id">
            <td>{{new Date(log.created_at.replace(' ','T')+'Z').toLocaleString()}}</td>
            <td>{{devices.find(d=>d.id===log.device_id)?.name || (log.device_id?'已删除':'—')}}</td><td>{{log.message}}</td>
          </tr></tbody>
        </table>
      </div>
      <div v-else class="placeholder proxy-empty">
        <component :is="tab==='pools'?Layers3:tab==='logs'?Activity:Globe2" :size="42"/>
        <h2>{{tab==='lines' && search?'未找到匹配线路':'暂无'+groups[tab]}}</h2>
        <p>{{tab==='lines'?'支持 HTTP、SOCKS5、动态网关和 API 提取。':tab==='pools'?'按顺序选择线路，设置轮换间隔或故障切换。':'检测和切换结果将在这里显示。'}}</p>
      </div>
    </section>
    <div class="proxy-note"><ShieldCheck/><p>绑定后，无法代理的流量会被阻断。请在可信网络使用，代理凭据提交后不再回显。</p>
      <button class="textlink" @click="emit('devices')"><ArrowLeft/>返回设备</button></div>
    <div v-if="editor" class="backdrop" @click.self="close">
      <form class="dialog proxy-editor" :class="{importing:editor==='import'}" @keydown.esc="close" @submit.prevent="submit" role="dialog" aria-modal="true" autocomplete="off">
        <div class="row"><h2>{{editor.startsWith('delete')?'确认删除':editor==='import'?'批量导入':(draft.id?'编辑':'添加')+(editor==='pool'?'代理池':'代理')}}</h2>
          <button class="icon" type="button" aria-label="关闭" @click="close"><X/></button></div>
        <template v-if="editor==='line'">
          <label>线路名称<input required maxlength="64" v-model.trim="draft.name" placeholder="例如 东京 01"></label>
          <div class="two">
            <label>接入方式<select v-model="draft.kind" :disabled="!!draft.id"><option v-for="(label,key) in labels" :key="key" :value="key">{{label}}</option></select></label>
            <label>协议<select v-model="draft.protocol"><option value="http">HTTP</option><option value="socks5">SOCKS5</option></select></label>
          </div>
          <div v-if="draft.kind!=='api'" class="two address">
            <label>公网 IP 或域名<input required v-model.trim="draft.host" placeholder="proxy.example.com"></label>
            <label>端口<input type="number" min="1" max="65535" required v-model.number="draft.port" placeholder="1080"></label>
          </div>
          <template v-else>
            <label>提取 API 地址<input type="url" :required="!draft.id" v-model.trim="draft.provider.url" :placeholder="draft.id?'留空保留整套提取配置':'https://example.com/api?count=1'"></label>
            <template v-if="!draft.id || draft.provider.url">
              <div class="two">
                <label>请求方式<select v-model="draft.provider.method"><option>GET</option><option>POST</option></select></label>
                <label>默认有效期（秒）<input type="number" min="15" max="604800" v-model.number="draft.provider.ttl" required></label>
              </div>
              <small v-if="sessionMinutes">1024proxy 会话为 {{sessionMinutes}} 分钟。请在服务商白名单中添加部署本站的服务器出口 IP。<button v-if="draft.provider.ttl!==sessionMinutes*60" type="button" class="textlink" @click="draft.provider.ttl=sessionMinutes*60">将有效期设为 {{sessionMinutes*60}} 秒</button></small>
              <label>请求头（JSON，可选）<input v-model="draft.provider.headers" placeholder='{"Authorization":"Bearer …"}'></label>
              <label v-if="draft.provider.method==='POST'">请求正文<textarea rows="2" v-model="draft.provider.body" placeholder="按服务商要求填写参数"></textarea></label>
              <label>JSON 字段映射（可选）<textarea rows="2" v-model="draft.provider.mapping" placeholder='{"host":"data.0.ip","port":"data.0.port","ttl":"data.0.ttl"}'></textarea></label>
              <small>文本取首行，JSON 自动识别首条 host 或 ip 和 port。自定义映射可指定 username、password、ttl 或 expires（秒级时间戳）。</small>
            </template>
          </template>
          <div class="two">
            <label>代理账号<input v-model="draft.username" :disabled="draft.clear_auth" :placeholder="draft.id?'留空保留原值':'可选'"></label>
            <label>代理密码<input v-model="draft.password" type="password" autocomplete="new-password" :disabled="draft.clear_auth" :placeholder="draft.id?'留空保留原值':'可选'"></label>
          </div>
          <small v-if="draft.kind!=='static'">可使用 {session} 和 {device} 作为会话和设备标识，具体格式取决于服务商。</small>
          <label v-if="draft.id" class="check"><input type="checkbox" v-model="draft.clear_auth">清除已保存的代理账号密码</label>
          <label v-if="draft.protocol==='socks5'" class="check"><input type="checkbox" v-model="draft.udp">允许 SOCKS5 UDP 转发（需服务商支持）</label>
        </template>
        <template v-else-if="editor==='import'">
          <div class="import-config">
            <label>导入格式<select v-model="draft.format" @change="error=''"><option v-for="(name,key) in formats" :key="key" :value="key">{{name}}</option></select></label>
            <label>默认协议<select v-model="draft.protocol"><option value="http">HTTP</option><option value="socks5">SOCKS5</option></select></label>
          </div>
          <small>优先使用地址中的协议，未注明时使用默认协议。</small>
          <div class="row paste-row">
            <label for="proxy-lines">代理列表</label>
            <button type="button" class="textlink" @click="pasteLines" :disabled="busy"><ClipboardPaste/>从剪贴板粘贴</button>
          </div>
          <textarea id="proxy-lines" ref="inputLines" required rows="7" v-model="draft.lines" :spellcheck="false"
            autocorrect="off" autocapitalize="none" autocomplete="off"
            :placeholder="samples[draft.format] || Object.values(samples).join('\n')" @input="error=''"></textarea>
          <div class="row import-info">
            <small>每行一条，空行自动忽略</small>
            <small :class="{error:lineCount>200}" aria-live="polite">{{lineCount}} / 200 条</small>
          </div>
        </template>
        <template v-else-if="editor==='pool'">
          <label>代理池名称<input required maxlength="64" v-model.trim="draft.name"></label>
          <label>轮换间隔（分钟）<input type="number" min="0" max="43200" v-model.number="draft.interval_minutes" required></label>
          <small>填 0 优先保持当前线路，连续三次检测失败时切换。动态代理到期前会续取。</small>
          <label>按使用顺序勾选线路</label>
          <p v-if="!catalog.proxies.length">请先添加代理线路。</p>
          <label class="check" v-for="p in catalog.proxies" :key="p.id">
            <input type="checkbox" :value="p.id" v-model="draft.members">{{p.name}}
            <small v-if="draft.members.includes(p.id)">第 {{draft.members.indexOf(p.id)+1}} 顺位</small>
          </label>
        </template>
        <p v-else>确认删除「{{draft.name}}」？已关联设备或代理池的线路需先解除关联。</p>
        <p class="error" v-if="error">{{error}}</p>
        <div class="footer"><button type="button" class="outline" :disabled="busy" @click="close">取消</button>
          <button :class="['primary',{destructive:editor.startsWith('delete')}]" :disabled="busy || (editor==='pool' && !draft.members.length) || (editor==='import' && (!lineCount || lineCount>200))">
            <LoaderCircle v-if="busy" class="spin"/>{{editor.startsWith('delete')?'确认删除':editor==='import'?'导入':'保存'}}</button></div>
      </form>
    </div>
  </main>
</template>
