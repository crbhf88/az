<script setup>
import { ref, reactive, computed } from 'vue'
import { Check, ChevronLeft, ChevronRight, LoaderCircle, ShieldCheck, RefreshCw, CircleAlert } from 'lucide-vue-next'
const steps=['欢迎使用','环境检查','MySQL 数据库','Redis 缓存','管理员账号','站点与目录','安装完成']
const step=ref(0), busy=ref(false), error=ref(''), ticket=ref(''), checks=ref({})
const usingHttp=location.protocol==='http:'
const settings=reactive({db_host:'127.0.0.1',db_port:'3306',database:'gg',db_user:'gg',db_password:'',
  redis_host:'127.0.0.1',redis_port:'6379',redis_password:'',admin:'admin',password:'',confirm:'',
  site:'DroidDesk',directory:'默认目录',url:location.origin})
const fields={
  2:[['db_host','数据库地址'],['db_port','端口'],['database','空数据库名称'],['db_user','数据库账号'],['db_password','数据库密码','password']],
  3:[['redis_host','Redis 地址'],['redis_port','端口'],['redis_password','Redis 密码（选填）','password']],
  4:[['admin','管理员账号'],['password','密码（至少 12 位）','password'],['confirm','确认密码','password']],
  5:[['site','网站名称'],['url','访问地址','url'],['directory','首个一级目录']]
}
const ready=computed(()=>Object.values(checks.value).length>0 && Object.values(checks.value).every(Boolean))
const next=computed(()=>['开始检查',ready.value?'下一步':'重新检查','测试并继续','测试并继续','下一步','确认安装','进入登录页'][step.value])
async function request(method,body={}){
  const res=await fetch('/api/install/'+method,{method:'POST',cache:'no-store',headers:{
    'Content-Type':'application/json','Accept':'application/json','X-Install-Token':ticket.value},body:JSON.stringify(body)})
  const json=await res.json().catch(()=>({}))
  if(!res.ok||(!json.checks&&!json.ok)) throw Error(json.message||'安装服务无响应，请检查服务器日志')
  return json
}
async function go(){
  if(busy.value)return
  busy.value=true
  error.value=''
  try {
    if(step.value===6){location.replace('/');return}
    if(!step.value || step.value===1&&!ready.value){
      checks.value=(await request('check')).checks
      step.value=1;return
    }
    if(step.value===2||step.value===3){
      const body=Object.fromEntries(fields[step.value].map(([key])=>[key,settings[key]]))
      await request(step.value===2?'mysql':'redis',body)
    }
    if(step.value===4 && (settings.password.length<12||settings.password!==settings.confirm)) throw Error('请填写至少 12 位的密码并确保两次输入一致')
    if(step.value===5){
      await request('finish',settings)
      for(const k of ['password','confirm','db_password','redis_password']) settings[k]=''
      ticket.value=''
    }
    step.value++
  }catch(e){error.value=e.message}finally{busy.value=false}
}
</script>
<template>
  <main class="wizard">
    <div class="setup-body">
      <section class="setup-nav">
        <div class="brand"><img src="/logo.svg" alt="">DroidDesk</div>
        <ol><li v-for="(title,i) in steps" :key="i" :class="{current:i===step,done:i<step}">
          <b><Check v-if="i<step" :size="15"/><template v-else>{{i+1}}</template></b>{{title}}
        </li></ol>
      </section>
      <form @submit.prevent="go" class="setup-form">
        <small>首次安装 · 第 {{step+1}} 步，共 {{steps.length}} 步</small>
        <h1>{{steps[step]}}</h1>
        <template v-if="!step">
          <p>让这台服务器成为你的安卓设备工作台。向导会检查环境、初始化空数据库，并创建首个管理员和设备目录。</p>
          <p v-if="usingHttp" class="http-warning">当前使用 HTTP，安装口令、数据库和管理员密码会明文传输。请仅在可信内网继续，公网安装请使用 HTTPS。</p>
          <label>一次性安装口令<input autocomplete="off" required type="password" v-model.trim="ticket" placeholder="输入部署时生成的口令"></label>
          <p>口令有效期 30 分钟，仅最新一次生成的口令有效。请在当前站点的项目根目录执行</p>
          <code>sudo -u www php deploy/prepare-install.php</code>
        </template>
        <template v-else-if="step===1">
          <div class="setup-check" v-for="(ok,title) in checks" :key="title">{{title}}
            <span :class="{error:!ok}"><Check v-if="ok" :size="16"/><CircleAlert v-else :size="16"/>{{ok?'通过':'待处理'}}</span>
          </div>
          <p v-if="!ready">请先补齐未通过的扩展或服务，随后重新检查。</p>
        </template>
        <template v-else-if="step<6">
          <p v-if="step===2">使用已创建的空库，账号需要建表和读写权限。</p>
          <p v-if="step===3">Redis 用于会话、任务队列和设备操作锁。</p>
          <p v-if="step===4">管理员可以管理全部用户、目录和设备。</p>
          <p v-if="step===5">完成后将锁定安装入口。请确认网站地址与实际访问地址一致。</p>
          <label v-for="[key,title,type] in fields[step]" :key="key">{{title}}
            <input v-model="settings[key]" :type="type||'text'" :required="!['redis_password','db_password'].includes(key)" :autocomplete="type==='password'?'new-password':'off'">
          </label>
        </template>
        <template v-else><ShieldCheck :size="52" color="#087e69"/><p>「{{settings.site}}」已初始化。使用账号 {{settings.admin}} 登录，随后可以在「系统管理」中添加用户和分配目录。</p></template>
        <p class="error" role="alert" v-if="error">{{error}}</p>
        <div class="footer">
          <button v-if="step && step!==6" type="button" class="outline" @click="step--;error=''" :disabled="busy"><ChevronLeft/>上一步</button>
          <button class="primary" :disabled="busy">{{next}}<LoaderCircle v-if="busy" class="spin"/><RefreshCw v-else-if="step===1 && !ready"/><ChevronRight v-else/></button>
        </div>
      </form>
    </div>
  </main>
</template>
<style scoped>
.wizard{display:grid;min-height:100dvh;place-items:center;padding:24px;background:radial-gradient(ellipse at 0 0,#d1f0ea,transparent 55%),#eff4f5}
.setup-body{display:grid;grid-template-columns:260px 1fr;width:min(880px,100%);background:white;border-radius:22px;box-shadow:0 20px 80px #092c361a;overflow:hidden}
.setup-nav{padding:40px 30px;background:linear-gradient(145deg,#173943,#10232e);color:white}
ol{list-style:none;padding:0;margin:42px 0 0;display:grid;gap:22px}
li,b,.setup-check,.setup-check span{display:flex;align-items:center;gap:11px}
li{color:#b4c9ce}
b{width:28px;height:28px;justify-content:center;border-radius:50%;border:1px solid #ffffff40;font-size:12px}
.current{color:#fff;font-weight:650}.current b{background:#80efca;color:#073b33}
.done b{color:#80efca;border-color:#80efca}
.setup-form{min-height:560px;padding:42px 52px;display:flex;flex-direction:column;gap:14px;min-width:0}
.setup-form h1{font-size:26px;margin:0}.setup-form small{color:var(--accent)}
label{margin:0}p{line-height:1.8}.footer{margin-top:auto;padding-top:12px}
code{display:block;padding:12px;background:#f0f5f6;border-radius:8px;overflow-wrap:anywhere}
.http-warning{padding:10px 12px;border-radius:8px;background:#fff5dc;color:#784508}
.setup-check{justify-content:space-between;border-bottom:1px solid #edf2f3;padding-bottom:6px}
.setup-check span{color:var(--accent);font-size:13px;gap:5px;flex:none}
@media(max-width:720px){.wizard{padding:10px}.setup-body{grid-template-columns:1fr}.setup-form{padding:24px;min-height:480px}.setup-nav{padding:20px 24px}ol{display:none}.setup-form h1{font-size:23px}}
</style>
