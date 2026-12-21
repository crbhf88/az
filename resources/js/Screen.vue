<script setup>
import { ref, onUnmounted, onMounted, watch } from 'vue'
import { LoaderCircle, WifiOff } from 'lucide-vue-next'
const props = defineProps({ device: Object, preview:Boolean, mobile:Boolean })
const emit = defineEmits(['input','notify','typing'])
const canvas = ref()
const state = ref('connecting')
const keyboard = ref()
const focused = ref(false)
const keys = new Map(Object.entries({
  Enter:'enter', Backspace:'delete', Delete:'forwardDelete', Tab:'tab',
  ArrowRight:'right', ArrowLeft:'left', ArrowDown:'down', ArrowUp:'up',
  Home:'lineStart', End:'lineEnd', PageUp:'pageUp', PageDown:'pageDown'
}))
let composing = false, buffer = '', timer, commitTimer, maxDelay
function flush() {
  clearTimeout(timer)
  clearTimeout(maxDelay)
  if (buffer && !closed && state.value === 'live') emit('input',{key:'text',text:buffer})
  buffer = ''
}
function append(value) {
  if (!focused.value || !value || composing) return
  if (value.length > 2048 || Array.from(value).length > 1024) {
    emit('notify','一次最多粘贴 1024 个字符，请分段粘贴')
    return
  }
  if (Array.from(buffer + value).length > 1024) flush()
  if (!buffer) maxDelay = setTimeout(flush, 260)
  buffer += value
  clearTimeout(timer)
  timer = setTimeout(flush, 90)
}
function collect() {
  if (composing || !keyboard.value) return
  const value = keyboard.value.value
  keyboard.value.value = ''
  append(value)
}
function composed() {
  composing = false
  // Some browsers send the final input event after compositionend.
  clearTimeout(commitTimer)
  commitTimer = setTimeout(collect,0)
}
function blur() {
  clearTimeout(commitTimer)
  if (!composing) collect()
  flush()
  focused.value = composing = false
  if (keyboard.value) keyboard.value.value = ''
}
function toggleKeyboard(){
  const el=keyboard.value
  if(!el || el.disabled) return
  if(focused.value) el.blur()
  else el.focus({preventScroll:true})
}
watch(focused,on=>emit('typing',on))
watch(()=>props.mobile,()=>keyboard.value?.blur())
function beforeInput(e){
  if (!props.mobile || e.isComposing || composing) return
  const key = {deleteContentBackward:'delete',deleteContentForward:'forwardDelete',insertLineBreak:'enter',insertParagraph:'enter'}[e.inputType]
  if(key && e.cancelable) {
    e.preventDefault()
    collect()
    flush()
    emit('input',{key})
  }
}
function keydown(e) {
  if (state.value !== 'live') return
  if (composing || e.isComposing || e.keyCode === 229) {
    e.stopPropagation()
    return
  }
  if (e.key === 'Escape') {
    e.preventDefault()
    e.stopPropagation()
    keyboard.value.blur()
    return
  }
  if (e.altKey) return
  const key = e.ctrlKey || e.metaKey ? (e.key.toLowerCase()==='a' ? 'selectAll' : null) : keys.get(e.key)
  if (!key) return
  e.preventDefault()
  collect()
  flush()
  emit('input',{key})
}
watch(()=>props.preview,()=>{
  clearTimeout(retry)
  controller?.abort()
  stream()
})
let controller, closed = false, retry, renewal, down

async function stream() {
  if (closed || document.hidden) return
  const conn = controller = new AbortController()
  let received = false
  try {
    const response = await fetch('/api/devices/'+props.device.id+'/stream'+(props.preview?'?preview=1':''), {signal:conn.signal, cache:'no-store'})
    if (!response.ok) throw Error()
    const reader = response.body.getReader()
    let chunk = new Uint8Array(), offset = 0
    // Network chunks may split both the size prefix and the JPEG.
    async function take(size) {
      const bytes = new Uint8Array(size)
      let pos = 0
      while (pos < size) {
        if (offset === chunk.length) {
          const { done, value } = await reader.read()
          if (done) throw Error()
          chunk = value
          offset = 0
        }
        const count = Math.min(size-pos, chunk.length-offset)
        bytes.set(chunk.subarray(offset, offset+count), pos)
        pos += count
        offset += count
      }
      return bytes
    }
    while (!conn.signal.aborted) {
      const size = new DataView((await take(4)).buffer).getUint32(0)
      if (!size || size > 8388608) throw Error()
      const bytes = await take(size)
      const bitmap = await createImageBitmap(new Blob([bytes],{type:'image/jpeg'}))
      const el = canvas.value
      if (!el || conn.signal.aborted) { bitmap.close(); break }
      if (el.width !== bitmap.width || el.height !== bitmap.height) {
        el.width = bitmap.width
        el.height = bitmap.height
        el.style.setProperty('--screen-ratio', String(el.width/el.height))
      }
      el.getContext('2d').drawImage(bitmap,0,0)
      bitmap.close()
      if (!received) {
        clearTimeout(renewal)
        received = true
        state.value = 'live'
      }
    }
  } catch {
    if (!closed && !conn.signal.aborted) {
      // The agent periodically ends a healthy stream to refresh authorization.
      clearTimeout(renewal)
      if (received) renewal = setTimeout(disconnect, 900)
      else disconnect()
      retry = setTimeout(stream, received ? 150 : 2200)
    }
  } finally { conn.abort() }
}
function disconnect() {
  state.value = 'offline'
  down = null
  keyboard.value?.blur()
}
function visibility() {
  clearTimeout(renewal)
  state.value = 'connecting'
  down = null
  clearTimeout(retry)
  controller?.abort()
  keyboard.value?.blur()
  if (!document.hidden) stream()
}
function point(e) {
  const el = canvas.value, box = el.getBoundingClientRect()
  const scale = (v, total, pixels) => Math.max(0, Math.min(pixels-1, Math.floor(v*pixels/total)))
  let [width,height]=props.device.resolution.split('x').map(Number)
  if(el.width>el.height) [width,height]=[height,width]
  return { x:scale(e.clientX-box.left,box.width,width), y:scale(e.clientY-box.top,box.height,height) }
}
function press(e) {
  if (e.button !== 0 || !e.isPrimary || state.value !== 'live') return
  if(props.mobile) e.preventDefault()
  flush()
  canvas.value.setPointerCapture(e.pointerId)
  down = { ...point(e), width:canvas.value.clientWidth,height:canvas.value.clientHeight,t:performance.now(), id:e.pointerId }
}
function release(e) {
  if (!down || down.id !== e.pointerId) return
  const { x, y, t, width, height } = down
  down = null
  if (state.value !== 'live') return
  if(canvas.value.clientWidth!==width || canvas.value.clientHeight!==height) return
  if(!props.mobile) keyboard.value.focus({preventScroll:true})
  const end = point(e)
  const duration = Math.min(2500, Math.max(70, Math.round(performance.now()-t)))
  emit('input', Math.hypot(end.x-x,end.y-y)<12 && duration<450 ?
    { key:'tap', x,y } : { key:'swipe',x,y,endX:end.x,endY:end.y,duration })
}
function save() {
  if (state.value !== 'live') return
  const a = document.createElement('a')
  a.download = props.device.name+'-'+Date.now()+'.png'
  a.href = canvas.value.toDataURL()
  a.click()
}
defineExpose({save,toggleKeyboard})
onMounted(() => { document.addEventListener('visibilitychange',visibility); stream() })
onUnmounted(() => {
  closed = true
  clearTimeout(renewal)
  clearTimeout(maxDelay)
  clearTimeout(timer)
  clearTimeout(commitTimer)
  clearTimeout(retry)
  controller?.abort()
  document.removeEventListener('visibilitychange',visibility)
})
</script>
<template>
  <div class="live"><i/> LIVE <span>{{ focused ? '键盘已连接 · Esc 退出' : '点击画面后可打字' }}</span></div>
  <textarea ref="keyboard" class="keyboard-sink" aria-label="向安卓输入文字" tabindex="-1" :inputmode="mobile?'text':'none'" @beforeinput="beforeInput"
    autocomplete="off" autocapitalize="off" spellcheck="false" :disabled="state!=='live'"
    @focus="focused=true" @blur="blur" @keydown="keydown" @input="!$event.isComposing && collect()"
    @paste.prevent="append($event.clipboardData.getData('text/plain'))"
    @compositionstart="composing=true" @compositionend="composed"/>
  <canvas ref="canvas" width="720" height="1280" aria-label="安卓实时画面" @contextmenu.prevent
    @pointerdown="press" @pointerup="release" @pointercancel="down=null" />
  <div v-if="state!=='live'" class="connection">
    <WifiOff v-if="state==='offline'" :size="16"/><LoaderCircle v-else class="spin" :size="16"/>
    {{ state==='offline' ? '画面中断，正在重连' : '正在连接' }}
  </div>
</template>
