import {ref,onMounted,onUnmounted} from 'vue'

// Keep the phone interface when the device rotates or the soft keyboard opens.
export function usePhone(){
  const media = matchMedia('(max-width:740px), (max-height:520px) and (max-width:1024px) and (orientation:landscape)')
  const phone = ref(media.matches)
  const change = () => { phone.value = media.matches }
  onMounted(()=>media.addEventListener('change',change))
  onUnmounted(()=>media.removeEventListener('change',change))
  return phone
}
