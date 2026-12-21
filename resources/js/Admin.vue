<script setup>
import { ref, computed, onMounted } from 'vue'
import HostSettings from './HostSettings.vue'
import { Plus, Server, Users, Folder, Trash2, Pencil, RefreshCw, Search, X, ClipboardList, KeyRound } from 'lucide-vue-next'
import { api, session } from './api.js'
const props=defineProps({host:Object,initialTab:{type:String,default:'users'}})
const emit=defineEmits(['notify','updated'])
const users=ref([]), dirs=ref([]), logs=ref([]), tab=ref(props.initialTab), query=ref(''), editor=ref(''), f=ref({}), busy=ref(false), error=ref('')
const titles={user:'创建账号',edit:'修改账号',password:'重置密码',dir:'新建一级目录',rename:'重命名目录',members:'分配用户',remove:'删除目录'}
const tabs=[['users','用户管理',Users],['dirs','目录管理',Folder],['resources','主机资源',Server],['logs','操作日志',ClipboardList]]
const rows=computed(()=>({users:users.value,dirs:dirs.value,logs:logs.value})[tab.value].filter(x=>
  [x.name,x.action,x.target,x.actor].some(v=>v?.toLowerCase().includes(query.value.toLowerCase()))))
async function load(){
  try{
    const [u,d,l]=await Promise.all(['users','directories','logs'].map(k=>api('admin/'+k)))
    users.value=u.users; dirs.value=d.directories; logs.value=l.logs
  }catch(e){emit('notify',e.message)}
}
function open(kind,obj={}){
  error.value=''
  f.value={name:'',role:'user',enabled:true,max_running:1,...obj,password:'',members:[...(obj.members||[])]}
  editor.value=kind
}
async function save(){
  if(busy.value) return
  const v=f.value, kind=editor.value
  const account={enabled:v.enabled,role:v.role,max_running:v.max_running}
  const path='admin/directories/'+v.id
  const [url,method,body]={
    user:['admin/users','POST',{...account,name:v.name,password:v.password}],
    edit:['admin/users/'+v.id,'PATCH',account],
    password:['admin/users/'+v.id,'PATCH',{password:v.password}],
    dir:['admin/directories','POST',{name:v.name}],
    rename:[path,'PATCH',{name:v.name}],
    remove:[path,'DELETE'],
    members:[path+'/users','PUT',{members:v.members}],
  }[kind]
  busy.value=true
  try {
    await api(url,method,body)
    emit('notify',titles[kind]+'成功')
    editor.value=''; f.value={}; query.value=''
    await load()
    emit('updated')
  }catch(e){error.value=e.message}finally{busy.value=false}
}
onMounted(load)
</script>
<template>
  <main class="proxy-page admin">
    <div class="proxy-title">
      <div><h1>系统管理</h1><p>管理账号、一级目录、主机资源和访问权限</p></div>
      <button v-if="tab==='users'||tab==='dirs'" class="primary" @click="open(tab==='users'?'user':'dir')"><Plus/>{{tab==='users'?'创建账号':'新建一级目录'}}</button>
    </div>
    <section class="proxy-table" :class="{'resource-page':tab==='resources'}">
      <div class="proxy-tabs">
        <div class="segments">
          <button v-for="[id,name,icon] in tabs" :key="id" :class="{chosen:tab===id}" @click="tab=id;query=''"><component :is="icon"/>{{name}}</button>
        </div>
        <div v-if="tab!=='resources'" class="field search"><Search/><input type="search" v-model.trim="query" placeholder="搜索当前列表"></div>
        <button v-if="tab!=='resources'" class="icon" @click="load" title="刷新"><RefreshCw/></button>
      </div>
      <div class="host-summary" v-if="tab==='users' && host">
        <span>主机运行中 <strong>{{host.active}} / {{host.limit}} 台</strong></span>
        <button class="textlink" @click="tab='resources';query=''"><Server/>调整主机上限</button>
      </div>
      <HostSettings v-if="tab==='resources'" :host="host" @notify="emit('notify',$event)" @updated="load();emit('updated')"/>
      <div v-else class="table-scroll">
        <table v-if="tab==='users'"><thead><tr><th>账号</th><th>角色</th><th>授权目录</th><th>设备数</th><th>个人运行上限</th><th>状态</th><th>操作</th></tr></thead>
          <tbody><tr v-for="u in rows" :key="u.id">
            <td><strong>{{u.name}}</strong> {{u.id===session.id?'（我）':''}}</td>
            <td>{{u.role==='admin'?'管理员':'普通用户'}}</td>
            <td>{{u.role==='admin'?'全部目录':dirs.filter(d=>d.members.includes(u.id)).map(d=>d.name).join('、')||'未分配'}}</td>
            <td>{{u.devices_count}}</td><td>{{u.role==='admin'?'随主机上限':u.max_running+' 台'}}</td>
            <td><span :class="['status',u.enabled?'running':'stopped']">{{u.enabled?'正常':'已停用'}}</span></td>
            <td><div class="actions"><button class="textlink" @click="open('edit',u)"><Pencil/>编辑</button>
            <button class="textlink" v-if="u.id!==session.id" @click="open('password',u)"><KeyRound/>重置密码</button></div></td>
          </tr></tbody>
        </table>
        <table v-else-if="tab==='dirs'"><thead><tr><th>一级目录</th><th>设备数</th><th>普通用户</th><th>操作</th></tr></thead>
          <tbody><tr v-for="d in rows" :key="d.id">
            <td><strong>{{d.name}}</strong></td><td>{{d.count}}</td>
            <td>{{users.filter(u=>u.role==='user' && d.members.includes(u.id)).map(u=>u.name).join('、')||'未分配'}}</td>
            <td><div class="actions">
              <button class="textlink" @click="open('members',d)"><Users/>分配用户</button>
              <button class="icon" title="重命名" @click="open('rename',d)"><Pencil/></button>
              <button class="icon danger" title="删除目录" @click="open('remove',d)"><Trash2/></button>
            </div></td>
          </tr></tbody>
        </table>
        <table v-else><thead><tr><th>时间</th><th>操作者</th><th>操作</th><th>对象</th><th>结果</th></tr></thead>
          <tbody><tr v-for="l in rows" :key="l.id"><td>{{l.created_at}}</td><td>{{l.actor}}</td><td>{{l.action}}</td><td>{{l.target}}</td><td :class="{error:l.result==='失败'}">{{l.result}}</td></tr></tbody>
        </table>
        <p class="empty-note" v-if="!rows.length">暂无记录</p>
      </div>
    </section>
    <div class="backdrop" v-if="editor" @click.self="!busy && (editor='')" @keydown.esc="!busy && (editor='')">
      <form class="dialog" @submit.prevent="save">
        <div class="row"><h2>{{titles[editor]}}</h2><button class="icon" type="button" :disabled="busy" @click="editor=''"><X/></button></div>
        <label v-if="editor==='user'">账号<input required maxlength="64" v-model.trim="f.name" autocomplete="off" placeholder="英文、数字、点、下划线或连字符"></label>
        <label v-else-if="['dir','rename'].includes(editor)">目录名<input required maxlength="64" v-model.trim="f.name"></label>
        <p v-else-if="editor==='remove'">确认删除「{{f.name}}」？目录内存在设备时无法删除。</p>
        <p v-else>{{f.name}}</p>
        <label v-if="['user','password'].includes(editor)">新密码<input type="password" autocomplete="new-password" required minlength="12" maxlength="72" v-model="f.password" placeholder="至少 12 位"></label>
        <template v-if="['user','edit'].includes(editor)">
          <label>角色<select v-model="f.role" :disabled="f.id===session.id"><option value="user">普通用户</option><option value="admin">管理员</option></select></label>
          <label v-if="f.role==='user'">个人运行上限（台）<input v-model.number="f.max_running" type="number" min="1" max="100" required></label>
          <p v-if="host">当前主机最多同时运行 {{host.limit}} 台，所有账号共用。可在「主机资源」中调整。</p>
          <label class="tick"><input type="checkbox" v-model="f.enabled" :disabled="f.id===session.id">允许登录</label>
          <p v-if="editor==='user' && f.role==='user'">创建后，请在「目录管理」中为账号分配目录。</p>
        </template>
        <template v-if="editor==='members'">
          <p>管理员可以访问全部目录。所选普通用户仅能查看自己的设备。</p>
          <div class="member-list"><label class="tick" v-for="u in users.filter(x=>x.role==='user')" :key="u.id"><input type="checkbox" :value="u.id" v-model="f.members">{{u.name}}</label></div>
          <p v-if="!users.some(x=>x.role==='user')">请先创建普通用户。</p>
        </template>
        <p class="error" v-if="error">{{error}}</p>
        <div class="footer"><button class="outline" type="button" @click="editor=''" :disabled="busy">取消</button><button class="primary" :disabled="busy">{{editor==='remove'?'确认删除':'保存'}}</button></div>
      </form>
    </div>
  </main>
</template>
