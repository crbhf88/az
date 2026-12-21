<script setup>
import { computed, onMounted, ref } from 'vue'
import { Cpu, MemoryStick, MonitorSmartphone, RefreshCw } from 'lucide-vue-next'
import { api } from './api.js'

const props=defineProps({host:Object})
const emit=defineEmits(['notify','updated'])
const info=ref(null), form=ref({}), busy=ref(false), error=ref('')
const active=computed(()=>props.host?.active ?? info.value.active)
const available=computed(()=>props.host?.memory ?? info.value.memory)
const dirty=computed(()=>info.value && (info.value.warning || Object.keys(form.value).some(k=>form.value[k]!==info.value.limits[k])))
const gib=mib=>(mib/1024).toFixed(1)
const fields=computed(()=>[
  ['max_running','同时运行上限','台',1,100,'所有账号共用，启动中的设备也计入。普通用户还受个人配额限制。'],
  ['min_available_mib','开机所需可用内存','MiB',512,info.value.total_mib,'开机前检查可用内存。低于门槛时暂停开机，仍可创建设备。'],
  ['cpus','单台 CPU 上限','核',1,info.value.cores,'限制单台设备可使用的 CPU 时间，各设备共享主机 CPU。'],
  ['memory_mib','单台内存上限','MiB',1024,info.value.total_mib,'内存按需使用。上限过低可能导致应用退出或设备启动失败。'],
])
function reset(){
  form.value={...info.value.limits}
  error.value=''
}
async function request(save=false){
  if(busy.value) return
  busy.value=true
  error.value=''
  try{
    info.value=await api('admin/resources',save?'PUT':'GET',save?form.value:undefined)
    reset()
    if(save){
      emit('notify','主机资源设置已保存')
      emit('updated')
    }
  }catch(e){error.value=e.message}finally{busy.value=false}
}
onMounted(()=>request())
</script>
<template>
  <form class="resources" @submit.prevent="request(true)">
    <div class="row">
      <h2>主机资源</h2>
      <button type="button" class="icon" title="刷新主机设置" :disabled="busy || (dirty && !info.warning)" @click="request()"><RefreshCw/></button>
    </div>
    <template v-if="info">
      <div class="metrics">
        <div><small><MonitorSmartphone/>正在运行</small><strong>{{active}} / {{host?.limit || info.limits.max_running}} 台</strong></div>
        <div><small><MemoryStick/>可用 / 总内存</small><strong>{{gib(available)}} / {{gib(info.total_mib)}} GiB</strong></div>
        <div><small><Cpu/>主机 CPU</small><strong>{{info.cores}} 核</strong></div>
      </div>
      <p class="caution" v-if="info.warning">{{info.warning}}。下方显示主机默认值。</p>
      <div class="limits">
        <label v-for="[key,title,unit,min,max,hint] in fields" :key="key">
          {{title}}
          <span class="field">
            <input type="number" :aria-label="title" :name="key" required :min="min" :max="max" step="1"
              inputmode="numeric" :disabled="busy" v-model.number="form[key]">{{unit}}
          </span>
          <small>{{min}}–{{max}} {{unit}}。{{hint}}</small>
        </label>
      </div>
      <p>保存后不影响运行中的设备。单台 CPU 和内存上限在新建容器或关机后再开机时生效，直接重启不会更新。</p>
      <p v-if="form.max_running<=active || form.min_available_mib>available" class="caution">
        {{form.max_running<=active?'当前运行数已达到所设上限。':'当前可用内存低于所设门槛。'}}新设备将保持关机，资源充足后需手动启动。
      </p>
      <p v-if="form.max_running*form.memory_mib+form.min_available_mib>info.total_mib" class="caution">
        若 {{form.max_running}} 台设备都用满内存，共需 {{gib(form.max_running*form.memory_mib)}} GiB，主机可能内存不足。请为系统和其他服务留出空间。
      </p>
    </template>
    <p v-else-if="busy">正在读取主机资源…</p>
    <p v-if="error" class="error" role="alert">{{error}}</p>
    <div class="footer" v-if="info">
      <button class="outline" type="button" :disabled="busy || !dirty" @click="reset">撤销修改</button>
      <button class="primary" :disabled="busy || !dirty">{{busy?'处理中…':'保存设置'}}</button>
    </div>
  </form>
</template>
<style scoped>
.resources{max-width:960px;margin:auto;padding:26px 32px;font-variant-numeric:tabular-nums}
.metrics,.limits{display:grid;gap:18px 28px;margin:20px 0 24px}
.metrics{grid-template-columns:1fr 1.4fr 1fr;background:#f5f7fa;border-radius:14px;padding:18px 20px}
.metrics small{display:flex;align-items:center;gap:6px}
.metrics svg{width:16px;height:16px;color:var(--accent)}
.metrics strong{display:block;font-size:21px;font-weight:600;margin-top:5px;letter-spacing:-.4px}
.limits{grid-template-columns:repeat(2,minmax(0,1fr))}
label{margin:0}
.field{color:var(--muted)}
input{font-size:16px;height:100%}
label small{display:block;font-weight:400;margin-top:7px;line-height:1.65}
p{font-size:13px;line-height:1.65;margin-top:10px}
.caution{background:#fff6e3;color:#86500d;padding:10px 14px;border-radius:10px}
button:disabled{cursor:default}
@media(max-width:740px){
  .resources{padding:16px}
  .metrics{padding:14px;grid-template-columns:1fr 1fr;gap:12px}
  .metrics div:nth-child(2){grid-column:1/-1;grid-row:2}
  .metrics strong{font-size:18px}
  .limits{grid-template-columns:1fr}
  .footer button{padding:0 12px;min-height:44px}
}
</style>
