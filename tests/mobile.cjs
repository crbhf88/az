// Run from the project root after building. All HTTP responses are local fixtures.
const {chromium}=require('playwright')
const assert=require('node:assert/strict')
;(async()=>{
const browser=await chromium.launch({args:['--disable-dev-shm-usage','--disable-gpu']})
try{
const p=await browser.newPage({isMobile:true,hasTouch:true,viewport:{width:390,height:844}})
const errors=[],events=[]
p.on('pageerror',e=>errors.push(e.message))
p.setDefaultTimeout(7000)
const image=Buffer.from(await p.evaluate(()=>{
const c=document.createElement('canvas');c.width=720;c.height=1280;const g=c.getContext('2d')
let grad=g.createLinearGradient(0,0,720,1280);grad.addColorStop(0,'#7575c2');grad.addColorStop(1,'#2a1b6e');g.fillStyle=grad;g.fillRect(0,0,720,1280)
g.fillStyle='white';g.font='48px sans-serif';g.fillText("Android 13",180,550);return c.toDataURL('image/jpeg').split(',')[1]}),'base64')
const size=Buffer.alloc(4); size.writeUInt32BE(image.length)
const list=[1,2].map(i=>({id:'test'+i,directory_id:1,name:'设备 '+i,owner:{name:'admin'},mine:true,resolution:'720x1280',state:'running',network:{},gms:true,camera:true,gmail:'installed'}))
await p.route('http://desk.test/**',r=>{
 const req=r.request(),url=new URL(req.url()),path=url.pathname
 if(!path.startsWith('/api/')) return r.fulfill({path:process.cwd()+'/public'+(path==='/'?'/index.html':path)})
 if(path==='/api/session') return r.fulfill({json:{name:'admin',id:1,role:'admin',site:'DroidDesk'}})
 if(path==='/api/devices')return r.fulfill({json:{devices:list,host:{limit:2,streams:4,active:2,memory:3000},directories:[{name:'默认目录',id:1}]}})
 if(path==='/api/proxies')return r.fulfill({json:{proxies:[],pools:[],logs:[]}})
 if(path.endsWith('/stream'))return r.fulfill({body:Buffer.concat([size,image])})
 events.push([path,req.postData()]);return r.fulfill({json:{ok:true}})
})
await p.goto('http://desk.test/')
await p.waitForSelector('canvas')
await p.waitForTimeout(450)
const btn=s=>p.getByRole('button',{name:s,exact:true}).first()
for(let [width,height] of [[360,800],[390,844],[430,932],[844,390],[390,430],[320,568]]){
 await p.setViewportSize({width,height}); await p.waitForTimeout(160)
 const m=await p.locator('canvas').first().boundingBox()
 const buttons=await p.locator('.phone-dock button').evaluateAll(bs=>bs.map(b=>b.getBoundingClientRect().height))
 console.log('Mobile layout OK',width,height)
 assert(m.x>=0&&m.y>=0&&m.x+m.width<=width+.5&&m.y+m.height<=height+.5)
 assert(Math.abs(m.width/m.height-9/16)<.005)
 assert(Math.min(...buttons)>=44)
 assert(await p.evaluate(()=>document.documentElement.scrollWidth===innerWidth))

}
await p.setViewportSize({width:390,height:844});await p.waitForTimeout(200)
await p.locator('canvas').tap()
assert(!await p.locator('textarea.keyboard-sink').evaluate(el=>el===document.activeElement))
await btn('手机键盘').tap()
await p.keyboard.insertText('你好，Android'); await p.waitForTimeout(200)
await btn('手机键盘').tap()
await btn('更多工具').tap()
await p.locator('.phone-sheet').waitFor()
await btn('打开 Gmail').tap()
await btn('切换设备').tap()
await p.locator('aside').waitFor()
const dialog=p.locator('form.dialog')
for(const scheme of ['light','dark']){
 await p.emulateMedia({colorScheme:scheme})
 await p.locator('aside').getByRole('button',{name:'添加设备'}).tap()
 await dialog.locator('input').fill('测试设备 01')
 const ratios=await dialog.evaluate(form=>{
   const luminance=rgb=>{
     const channels=rgb.match(/\d+/g).slice(0,3).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4)
     return .2126*channels[0]+.7152*channels[1]+.0722*channels[2]
   }
   function contrast(el,pseudo){
     const style=getComputedStyle(el,pseudo)
     const bg=getComputedStyle(el).backgroundColor
     const foreground=luminance(style.color)
     const background=luminance(bg==='rgba(0, 0, 0, 0)'?getComputedStyle(form).backgroundColor:bg)
     return (Math.max(foreground,background)+.05)/(Math.min(foreground,background)+.05)
   }
   return [...Array.from(form.querySelectorAll('h2,label,input,select,p,button'),el=>contrast(el)),
     contrast(form.querySelector('input'),'::placeholder')]
 })
 assert(Math.min(...ratios)>=4.5,scheme+' dialog contrast: '+ratios.join(','))
 await btn('取消').tap()
 await btn('切换设备').tap()
}
await p.locator('aside .device').last().tap()
await btn('全屏').tap();await btn('退出全屏').tap()
await btn('多屏控制').tap()
await btn('2 列').tap()
await p.waitForSelector('.tile canvas')
assert(await p.evaluate(()=>innerWidth===document.documentElement.scrollWidth))
await p.locator('.enter-screen').first().tap()
await p.waitForSelector('.phone-head')
await p.setViewportSize({width:1280,height:820})
await p.waitForTimeout(400)
await p.locator('.panelhead').waitFor()
await btn('代理管理').click()
await btn('添加代理').click()
await dialog.locator('select').first().selectOption('api')
await p.setViewportSize({width:390,height:844})
const address=dialog.locator('input[type=url]')
await address.fill('https://other.example/white/api?time=10')
assert.equal(await dialog.getByText(/1024proxy/).count(),0)
await address.fill('https://white.1024proxy.com/white/api?time=10&type=json')
await btn('将有效期设为 600 秒').click()
assert.equal(await dialog.locator('input[type=number]').inputValue(),'600')
assert(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1))
await btn('取消').click()
assert.deepEqual(errors,[])
assert(events.some(x=>x[0].includes('/gmail/open')))
assert(events.some(x=>x[1]?.includes('你好')))
assert(events.some(x=>x[1]?.includes('tap') && JSON.parse(x[1]).x===360 && JSON.parse(x[1]).y===640))
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exit(1)})
