// 用最小页面替身验证界面事件与数据流。不连接供应商，不读取本机报告。
const fs=require('node:fs')
const path=require('node:path')
const assert=require('node:assert/strict')
const files=name=>fs.readFileSync(path.join(__dirname,name),'utf8')
const html=files('index.html'),script=files('app.js')
const elements={}
function element(){
 return {setAttribute(k,v){this[k]=v},classList:{toggle(){}},dataset:{},options:[],children:[],open:false,value:'',
  append(...kids){this.children.push(...kids)},replaceChildren(...kids){this.children=kids},
  showModal(){this.open=true},close(){this.open=false},scrollIntoView(){this.viewed=true},
  add(option){this.options.push(option)},querySelector(){return null}}
}
for(const [,id] of html.matchAll(/id="(\w+)"/g))elements[id]=element()
const tabs=[...html.matchAll(/<button data-depth="([^"]+)">([^<]+)/g)].map(([,depth,textContent])=>({...element(),dataset:{depth},textContent,setAttribute(k,v){this[k]=v}}))
const document={createElement:element,getElementById:id=>elements[id],
 querySelectorAll:()=>tabs,querySelector:s=>s.includes('meta')?{content:'mock'}:null}
const location={}
let requests=[],accepted=false,markup='<img src=x onerror=alert(1)>'
const m={id:1,version:1,name:'参与者',kind:'观点',doubt:'为什么会这样？',action:'先试一天',text:markup,refs:['E1'],quotes:{E1:'引用内容'}}
const sample={sid:'sample',version:1,phase:'已结束',question:'样例',topic:'样例',names:['参与者'],
 log:[m],report:Object.fromEntries(tabs.map(t=>[t.dataset.depth,[[1,'依据',markup]]])),
 budget:{rows:[],cap:200000,reserved:10000},evidence:[{id:'E1',text:'引用内容'}],limit:10,calls:3}
const directoryMock={items:['甲','乙','丙','Codex'].map((name,i)=>({
 id:name,name,label:name,model:name,client:'http-api',permissions:{},enabled:true,usable:true,isolated_session:true
})),combinations:{economy:['甲'],balanced:['甲','乙'],deep:['甲','乙'],trio:['甲','乙','丙'],quad:['甲','乙','丙','Codex']},backup:'乙'}
async function fetch(url,params){
 assert.equal(url,'/api')
 const req=JSON.parse(params.body)
 requests.push(req)
 const out={directory:directoryMock,save_directory:directoryMock,quote:{models:['甲','乙'],first:70000,cap:100000,expires:1,token:'nonce'},
  history:{items:[{id:'1',date:'日期',title:'样例'}]},read:{markdown:markup}}
 return {ok:true,headers:{get:()=> '1.0'},json:async()=>out[req.op]||sample}
}
const run=new Function('document','location','Option','fetch','setInterval','confirm','alert',
 script+'\nreturn {draw,request,report}')
run(document,location,function(){},fetch,()=>{},()=>accepted,()=>{throw Error('意外错误')})
setImmediate(async()=>{
 const e=elements
 assert.equal(e.recent.children[0].textContent,'样例')
 await e.recent.children[0].onclick()
 assert.equal(e.record.textContent,markup)
 e.closeHistory.onclick()
 e.draft.value='测试草稿'
 e.draft.onkeydown({key:'Enter',preventDefault(){}})
 assert(e.setup.open)
 assert.equal(e.question.value,'测试草稿')
 e.cancel.onclick()
 assert.equal(e.members.children.length,2)
 const countBefore=requests.length
 e.members.children[0].children[0].onclick()
 assert(e.views.open)
 assert.equal(e.viewHistory.children.length,1)
 assert.equal(e.viewCurrent.children[1].textContent,markup)
 assert.equal(requests.length,countBefore)
 e.viewHistory.children[0].onclick()
 assert(e.sourceDialog.open)
 e.closeSource.onclick()
 e.closeViews.onclick()
 assert(!e.views.open)
 assert(!script.includes('正在核对 Google 额度'))
 assert.equal(e.brief.textContent,markup)
 assert.equal(e.topic.textContent,'样例')
 assert.equal(e.messages.children[0].children[1].textContent,markup)
 assert.deepEqual(tabs.map(t=>t.textContent),['看重点','听理由','查原话'])
 assert.equal(tabs[0]['aria-pressed'],'true')
 assert.equal(e.report.children[1].textContent,markup)
 assert.equal(e.report.children[0].children[0].textContent,'参与者 · #1')
 for(const [title,value] of [['还没弄清楚',m.doubt],['下一步可以试试',m.action]]){
  sample.report['10 秒']=[[1,title,value]]
  tabs[0].onclick()
  e.report.children[1].onclick()
  assert(e.sourceDialog.open)
  assert(e.speakerTitle.textContent.includes('参与者'))
  assert(e.sourceFields.children.some(p=>p.className==='selectedQuote'&&p.textContent===value))
  elements.m1=e.messages.children[0]
  elements.more1=elements.m1.children.at(-1)
  e.locate.onclick()
  assert(!e.sourceDialog.open&&elements.m1.viewed&&elements.more1.open)
 }
 tabs[1].onclick()
 assert(e.guide.textContent.includes('为什么'))
 tabs[2].onclick()
 assert(e.report.children.some(n=>n.textContent==='来源 → 关联观点'))
 e.messages.children[0].children[2].onclick()
 assert(e.usage.open&&e.memo.open)
 e.closeMemo.onclick()
 assert(!e.memo.open)
 await e.history.onclick()
 assert(e.archive.open)
 await e.archives.children[0].onclick()
 assert.equal(e.record.textContent,markup)
 e.closeHistory.onclick()
 await e.new.onclick()
 assert(e.setup.open)
 assert.equal(e.teamSelection.children.length,2)
 e.mode.value='trio';e.mode.onchange()
 assert.equal(e.teamSelection.children.length,3)
 assert(e.teamHint.textContent.includes('Google'))
 e.mode.value='quad';e.mode.onchange()
 assert.equal(e.teamSelection.children.length,4)
 assert(e.teamHint.textContent.includes('ChatGPT'))
 const beforeCodex=requests.length
 await e.start.onclick()
 assert.equal(requests.length,beforeCodex)
 assert(!html.includes('value="mixed"'))
 e.mode.value='deepseek';e.mode.onchange()
 assert.equal(e.mode.value,'deepseek')
 assert(!html.includes('tryDemo')&&!html.includes('value="demo"'))
 assert(!requests.some(r=>r.op==='start'))
 await e.manageTeam.onclick()
 assert(e.center.open)
 e.openAgy.onclick()
 assert(e.agyPanel.open)
 const beforeCancel=requests.length
 await e.agyUsage.onclick()
 assert.equal(requests.length,beforeCancel)
 e.closeAgy.onclick()
 assert(!e.agyPanel.open)
 e.directoryRows.children[1].children[2].checked=false
 await e.saveDirectory.onclick()
 assert.deepEqual(requests.at(-1).disabled,['甲'])
 assert(!e.center.open)
 e.mode.value='deepseek';e.mode.onchange()
 assert.equal(e.tier.value,'balanced')
 assert.equal(e.tierBox.hidden,false)
 e.tier.value='economy';e.tier.onchange()
 assert(e.tierHint.textContent.includes('不调用 Pro'))
 e.tier.value='balanced';e.tier.onchange()
 e.question.value='测试';e.money.value='0.10';e.limit.value='4'
 await e.start.onclick()
 assert.equal(requests.at(-1).op,'quote')
 assert.equal(requests.at(-1).seconds,null)
 assert(!html.includes('id="seconds"'))
 assert.equal(requests.at(-1).tier,'balanced')
 accepted=true
 await e.start.onclick()
 assert.equal(requests.at(-1).token,'nonce')
 assert.equal(requests.at(-1).confirm,true)
 assert(!e.setup.open)
 assert.equal(requests.at(-1).pace,'manual')
 e.storm.checked=true
 await e.storm.onchange()
 assert.equal(requests.at(-1).op,'storm')
 assert.equal(requests.at(-1).enabled,true)
 e.roundCount.value='2';e.text.value='补充一个条件'
 e.text.oninput()
 assert.equal(e.next.textContent,'发送并继续')
 await e.next.onclick()
 assert.equal(requests.at(-1).rounds,2)
 assert.equal(requests.at(-1).text,'补充一个条件')
 console.log('界面替身测试通过')
})
