<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { Video, VideoOff, LoaderCircle, SwitchCamera } from 'lucide-vue-next'
import { session } from './api.js'

const props = defineProps({device: Object})
const emit = defineEmits(['notify','enable','secure'])
const phase = ref('off')
const facing = ref('user')
const path = '/api/devices/'+props.device.id+'/camera/'
let current

async function send(action, token='', blob) {
  const headers={'Accept':'application/json','X-CSRF-TOKEN':session.csrf}
  if (token) headers['X-Camera-Token']=token
  if (blob) headers['Content-Type']='image/jpeg'
  const response = await fetch(path+action,{
    method:'POST',headers,body:blob,cache:'no-store',keepalive:action==='stop',
    signal: AbortSignal.timeout(action==='start'?12000:4000)
  })
  const data=await response.json().catch(()=>({}))
  if (!response.ok) throw Error(data.message || '相机连接失败，请重新开启')
  return data
}

function stop() {
  const active=current
  current=null
  phase.value='off'
  if (!active) return
  clearTimeout(active.timer)
  active.video.srcObject?.getTracks().forEach(t=>t.stop())
  active.video.srcObject=null
  if (active.token) send('stop',active.token).catch(()=>{})
}

function fail(active,e) {
  if (current!==active) return
  stop()
  const reasons={
    NotAllowedError:'浏览器未获得相机权限，请检查地址栏的网站权限',
    NotFoundError:'没有找到可用摄像头',
    NotReadableError:'摄像头被占用或无法启动',
    TimeoutError:'传输超时，已停止共享摄像头'
  }
  emit('notify',reasons[e.name] || e.message)
}

// Portrait viewport, center crop and rotate into the 90-degree Android sensor.
async function frame(active) {
  const {video,canvas,token}=active
  const begin=performance.now()
  try {
    const {videoWidth:w,videoHeight:h}=video
    if (!w || !h || video.srcObject?.getVideoTracks()[0]?.muted) throw Error('相机画面已中断')
    const scale=Math.max(480/w,640/h)
    const ctx=canvas.getContext('2d',{alpha:false})
    ctx.setTransform(0,-scale,scale,0,320-h*scale/2,240+w*scale/2)
    ctx.drawImage(video,0,0)
    const jpeg=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',0.78))
    if (active!==current) return
    if (!jpeg) throw Error('浏览器无法编码画面')
    await send('frame',token,jpeg)
    if (active!==current) return
    phase.value='on'
    // Keep just one frame in flight so slow connections cannot build a backlog.
    active.timer=setTimeout(()=>frame(active),Math.max(0,125-(performance.now()-begin)))
  } catch(e) { fail(active,e) }
}

async function start() {
  if (!window.isSecureContext) return emit('secure')
  if (!navigator.mediaDevices?.getUserMedia) return emit('notify','当前浏览器不支持摄像头')
  if (!props.device.camera) return emit('enable')
  const video=document.createElement('video')
  video.muted=true
  video.playsInline=true
  const canvas=document.createElement('canvas')
  canvas.width=640
  canvas.height=480
  const active=current={video,canvas}
  phase.value='starting'
  try {
    const stream=await navigator.mediaDevices.getUserMedia({
      video:{width:{ideal:960},height:{ideal:720},frameRate:{ideal:12,max:20},facingMode:{ideal:facing.value}},
      audio:false
    })
    if (active!==current) {stream.getTracks().forEach(t=>t.stop());return}
    const track=stream.getVideoTracks()[0]
    track.onended=()=>fail(active,Error('相机权限或连接已中断'))
    track.onmute=()=>fail(active,Error('相机已暂停，已停止共享'))
    video.srcObject=stream
    await video.play()
    if (active!==current) return
    const {token}=await send('start')
    if (active!==current) {send('stop',token).catch(()=>{});return}
    active.token=token
    frame(active)
  } catch(e) { fail(active,e) }
}
defineExpose({phase,facing,
  toggle:()=>phase.value==='off'?start():stop(),
  flip:()=>{if(phase.value==='off') facing.value=facing.value==='user'?'environment':'user'}
})
function visibility() {if(document.hidden) stop()}
onMounted(()=>{
  document.addEventListener('visibilitychange',visibility)
  window.addEventListener('pagehide',stop)
})
onBeforeUnmount(()=>{
  stop()
  document.removeEventListener('visibilitychange',visibility)
  window.removeEventListener('pagehide',stop)
})
</script>
<template>
  <div class="web-camera" :class="{sharing:phase!=='off'}">
    <button v-if="phase==='off'" title="将本机摄像头实时共享给当前安卓设备" @click="start"><Video/>共享摄像头</button>
    <button v-else @click="stop"><LoaderCircle v-if="phase==='starting'" class="spin"/><VideoOff v-else/>
      {{phase==='starting'?'取消连接':'停止共享'}}
    </button>
    <button v-if="phase==='off'" class="lens" title="选择本机前置或后置镜头" @click="facing=facing==='user'?'environment':'user'">
      <SwitchCamera/>{{facing==='user'?'前置':'后置'}}
    </button>
  </div>
</template>
