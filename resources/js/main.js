import { createApp } from 'vue'
import App from './App.vue'
import Install from './Install.vue'
import './style.css'
createApp(location.pathname==='/install'?Install:App).mount('#app')
