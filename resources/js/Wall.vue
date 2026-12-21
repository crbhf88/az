<script setup>
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { ArrowLeft, Circle, Square, Play, Power, RotateCw, Camera, Maximize, ChevronLeft, ChevronRight, Search, MonitorSmartphone } from 'lucide-vue-next'
import Screen from './Screen.vue'
import WebCamera from './WebCamera.vue'
import { usePhone } from './phone'
import { api,session } from './api'
const phone=usePhone(), filtersOpen=ref(false)
const props=defineProps({devices:Array,dirs:Array,host:Object})
const emit=defineEmits(['notify','refresh','expand','dialog'])
const folder=ref(''),owner=ref(''),query=ref(''),status=ref(''),columns=ref(0),page=ref(0)
const checked=ref([]),focus=ref(''),results=ref({}),progress=ref(''),busy=ref(false)
const screens=new Map(), queues=new Map(), visible=ref(new Set())
watch(phone,()=>columns.value=0)
const states={running:'运行中',booting:'启动中',stopped:'已关机',error:'异常'}
const actions={start:'启动',stop:'关机',restart:'重启'}
const owners=computed(()=>[...new Set(props.devices.map(d=>d.owner.name))])
const filtered=computed(()=>props.devices.filter(d=>
  (!folder.value||d.directory_id===folder.value) && (!owner.value||d.owner.name===owner.value) &&
  (!status.value||d.state===status.value) && d.name.toLowerCase().includes(query.value.toLowerCase())))
const size=computed(()=>props.host?.streams||4)
const pages=computed(()=>Math.max(1,Math.ceil(filtered.value.length/size.value)))
const shown=computed(()=>filtered.value.slice(page.value*size.value,(page.value+1)*size.value))
const all=computed(()=>shown.value.length>0 && shown.value.every(d=>checked.value.includes(d.id)))
watch(pages,n=>page.value=Math.min(page.value,n-1))
watch([folder,owner,status,query],()=>{page.value=0; checked.value=[]})
watch(()=>shown.value.map(d=>d.id).join(','),()=>{
  if(!shown.value.some(d=>d.id===focus.value)) focus.value=shown.value.find(d=>d.state==='running')?.id||''
  checked.value=checked.value.filter(id=>props.devices.some(d=>d.id===id))
},{immediate:true})
function selectPage(){
  const ids=shown.value.map(d=>d.id)
  checked.value=all.value?checked.value.filter(id=>!ids.includes(id)):[...new Set([...checked.value,...ids])]
}
let disposed=false
const observer=new IntersectionObserver(items=>{
  for(const entry of items){
    const id=entry.target.dataset.device
    if(entry.isIntersecting) visible.value.add(id)
    else visible.value.delete(id)
  }
})
const vViewport={mounted(el){observer.observe(el)},unmounted(el){observer.unobserve(el);visible.value.delete(el.dataset.device)}}
onBeforeUnmount(()=>{disposed=true;observer.disconnect();queues.clear()})
async function input(id,data){
  if(!screens.get(id)) return
  if(queues.has(id)){ queues.get(id).push(data);return }
  const q=[data]
  queues.set(id,q)
  try{
    while(q.length && !disposed && screens.get(id)){
      await api('devices/'+id+'/input','POST',q.shift())
    }
  }catch(e){emit('notify',e.message)}finally{queues.delete(id)}
}
async function batch(action,ids=[...checked.value]){
  if(!ids.length||busy.value) return
  ids=[...ids]
  if(action!=='start'&&!confirm('确认'+actions[action]+'所选 '+ids.length+' 台设备？运行中的应用会中断。')) return
  const account=session.id
  busy.value=true; results.value={}
  let failed=0,done=0
  for(const id of ids){
    if(!session.name || session.id!==account) break
    progress.value=actions[action]+'中 · '+(done+1)+' / '+ids.length
    try{
      const res=await api('devices/batch','POST',{action,ids:[id]})
      const result=res.results[0]
      if(!result.ok) throw Error(result.message)
      results.value[id]={text:actions[action]+'指令已完成'}
    }catch(e){
      results.value[id]={text:e.message,error:true};failed++
    }
    done++
  }
  progress.value='成功 '+(done-failed)+' 台 · 失败 '+failed+' 台'
  checked.value=ids.filter(id=>results.value[id]?.error)
  busy.value=false
  emit('refresh')
}
</script>
<template>
  <main class="wall">
    <div class="proxy-title">
      <div><h1>多屏控制</h1><p>运行 {{host?.active||0}} / {{host?.limit||0}} 台 · 每页最多 {{size}} 路画面 · {{phone?'点击进入单屏':'点击画面独立输入'}}</p></div>
      <div class="layout-switch"><button v-if="phone" :class="{chosen:filtersOpen || folder || owner || query || status}" @click="filtersOpen=!filtersOpen">筛选</button><button v-for="k in (phone?[1,2]:[0,2,3,4])" :class="{chosen:(columns||(phone?1:0))===k}" :key="k" @click="columns=k">{{k?k+' 列':'自适应'}}</button></div>
    </div>
    <section class="wall-controls">
      <div class="filters" v-show="!phone||filtersOpen">
        <select aria-label="按目录筛选" v-model="folder"><option value="">全部目录</option><option v-for="d in dirs" :key="d.id" :value="d.id">{{d.name}}</option></select>
        <select v-if="session.role==='admin'" aria-label="按用户筛选" v-model="owner"><option value="">全部用户</option><option v-for="u in owners" :key="u">{{u}}</option></select>
        <select aria-label="按状态筛选" v-model="status"><option value="">全部状态</option><option v-for="(v,k) in states" :key="k" :value="k">{{v}}</option></select>
        <div class="field search"><Search/><input type="search" v-model.trim="query" placeholder="搜索设备"></div>
      </div>
      <div class="batch">
        <label class="tick"><input type="checkbox" :checked="all" @change="selectPage" :disabled="busy">本页全选</label>
        <span>已选 {{checked.length}}</span>
        <button class="outline" v-for="[k,icon] in [['start',Play],['stop',Power],['restart',RotateCw]]" :key="k" :disabled="!checked.length||busy" @click="batch(k)"><component :is="icon"/>批量{{actions[k]}}</button>
        <small aria-live="polite">{{progress}}</small>
        <div class="pager" v-if="pages>1"><button class="icon" :disabled="!page" @click="page--"><ChevronLeft/></button>{{page+1}} / {{pages}}<button class="icon" :disabled="page>=pages-1" @click="page++"><ChevronRight/></button></div>
      </div>
    </section>
    <div class="wall-grid" :style="{'--cols':columns||(phone?1:Math.min(shown.length,3))||1}">
      <section v-for="d in shown" :key="d.id" class="tile" :class="{selected:focus===d.id}" :data-device="d.id" v-viewport @pointerdown="focus=d.id">
        <div class="tile-title">
          <input type="checkbox" v-model="checked" :disabled="busy" :value="d.id" :aria-label="'选择 '+d.name">
          <div><strong>{{d.name}}</strong><small>{{dirs.find(x=>x.id===d.directory_id)?.name}} · {{d.owner.name}}</small></div>
          <span :class="['status',d.state]">{{states[d.state]}}</span>
          <button class="icon" :disabled="busy" title="放大到单屏" @click="emit('expand',d.id)"><Maximize/></button>
        </div>
        <div class="stage">
          <button v-if="phone&&d.state==='running'" class="enter-screen" :aria-label="'进入 '+d.name" @click="emit('expand',d.id)"></button>
          <template v-if="d.state==='running' && visible.has(d.id)">
            <Screen :ref="el=>el?screens.set(d.id,el):screens.delete(d.id)" :device="d" :preview="phone||focus!==d.id" @input="input(d.id,$event)" @notify="emit('notify',$event)"/>
            <WebCamera v-if="!phone&&focus===d.id" :device="d" @notify="emit('notify',$event)" @enable="emit('dialog',d.id,'camera')" @secure="emit('dialog',d.id,'secure')"/>
          </template>
          <div v-else class="placeholder"><MonitorSmartphone :size="38"/><p>{{states[d.state]}}</p>
            <button v-if="d.state==='stopped'" class="primary" :disabled="busy" @click="batch('start',[d.id])"><Play/>启动</button>
          </div>
        </div>
        <div v-if="!phone" class="tile-actions">
          <button class="icon" v-for="[k,icon,label] in [['back',ArrowLeft,'返回'],['home',Circle,'主页'],['recent',Square,'最近任务'],['save',Camera,'截图']]" :key="k" :disabled="d.state!=='running'" :title="label" @click="k==='save'?screens.get(d.id)?.save():input(d.id,{key:k})"><component :is="icon"/></button>
        </div>
        <p v-if="results[d.id]" class="result" :class="{error:results[d.id].error}">{{results[d.id].text}}</p>
      </section>
    </div>
    <p class="empty-note" v-if="!shown.length">没有符合条件的设备</p>
  </main>
</template>
