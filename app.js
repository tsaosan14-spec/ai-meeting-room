'use strict'
const $=id=>document.getElementById(id)
function node(tag,text,cls=''){const n=document.createElement(tag);n.textContent=text;n.className=cls;return n}
let s={},busy=false,depth='10 秒',key='',first=true
const tierLabels={economy:'节省',balanced:'均衡',deep:'深度'}
const tierInfo={
 economy:'一组 3 次。Flash 自己提方案、找漏洞、改方案，不调用 Pro。',
 balanced:'一组 3 次。Flash 提方案，Pro 挑漏洞，Flash 给出改法。',
 deep:'一组 5 次。两位各自回答，再交叉讨论 3 次。'
}
$('tier').onchange=()=>{
 const tier=$('tier').value||'balanced'
 $('tierHint').textContent=tierInfo[tier]+'手动模式首轮后等你，再开 '+(tier==='deep'?3:2)+' 轮可完成一组。搜索和材料检查另计。'
}
function warn(msg){if(document.querySelector('dialog[open]')){alert(msg);return}$('toast').hidden=false;$('toast').textContent=msg;setTimeout(()=>$('toast').hidden=true,3500)}
async function request(op,extra={}){
 const res=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Council':document.querySelector('meta[name=council]').content},body:JSON.stringify({op,sid:s.sid,version:s.version,revision:s.revision,...extra})})
 if(res.headers.get('X-Council-Version')!=='1.0'){
  $('state').textContent='这是旧版服务。请打开新版智囊团。'
  const link=node('a','前往新版 ↗')
  link.href='http://127.0.0.1:18772/'
  $('state').append(link)
  throw Error('当前服务版本不匹配')
 }
 const data=await res.json()
 if(!res.ok)throw Error(data.error||'服务不可用，请刷新')
 return data
}
function showSource(id,excerpt){
 const m=s.log.find(entry=>entry.id===id)
 if(!m)return warn('这条发言已更新，请重新选择')
 const session=s.sid
 $('speakerTitle').textContent=m.name+' · 第 '+id+' 条发言 · 议题 v'+m.version
 const box=$('sourceFields')
 box.replaceChildren()
 let selected=null
 for(const [label,value] of [['原话',m.text],['理由',m.reason_simple||m.basis],['还没弄清楚',m.doubt],['下一步可以试试',m.action],['观点变化',m.change]]){
  if(!value)continue
  const p=node('p',value)
  if(value===excerpt){p.className='selectedQuote';selected=p}
  box.append(node('b',label),p)
 }
 $('locate').onclick=()=>{
  $('sourceDialog').close()
  if(session!==s.sid||!$('m'+id))return warn('当前会议已切换')
  const detail=$('more'+id)
  if(detail)detail.open=true
  location.hash='m'+id
  $('m'+id).scrollIntoView({block:'center'})
 }
 $('sourceDialog').showModal()
 $('sourceDialog').scrollTop=0
 selected?.scrollIntoView({block:'nearest'})
}
$('closeSource').onclick=()=>$('sourceDialog').close()
function report(){
 const box=$('report'),entries=s.report[depth]
 box.replaceChildren()
 for(const b of document.querySelectorAll('nav button')){
  const selected=depth===b.dataset.depth
  b.classList.toggle('on',selected)
  b.setAttribute('aria-pressed',String(selected))
 }
 $('guide').textContent={
  '10 秒':'先看一条值得考虑的建议。其他人可能有不同看法。',
  '1 分钟':'看看每个人为什么这么想，还有哪些问题没弄清楚。',
  '5 分钟':'点一条发言回到聊天记录，看看它引用了哪些资料。'
 }[depth]
 if(!entries.length){box.append(node('p',s.phase==='独立判断'?'大家正在分别思考，等回答收齐后，我会把重点写在这里。':'还没有人发言。开始讨论后，这里会自动更新。'));return}
 for(const [id,title,txt] of entries){
  const b=node('button',depth==='10 秒'?txt:'#'+id+'　'+txt)
  const speaker=s.log.find(m=>m.id===id)?.name
  const heading=node('b',title)
  if(speaker)heading.append(node('small',speaker+' · #'+id,'speaker'))
  b.title='查看第 '+id+' 条发言'
  b.onclick=()=>showSource(id,txt)
  box.append(heading,b)
 }
 if(depth==='5 分钟'&&s.evidence.length){
  box.append(node('b','来源 → 关联观点'))
  for(const e of s.evidence){
   const related=s.log.filter(m=>m.version===s.version&&m.refs?.includes(e.id))
   const card=node('div','','audit')
   card.append(node('b',e.id+' · '+(e.title||e.origin||'主持人材料')),node('p',e.text))
   for(const m of related){
    const b=node('button','#'+m.id+' '+m.name+' · '+(m.quotes?.[e.id]?'匹配原文「'+m.quotes[e.id]+'」':'未提供匹配摘录'))
    b.onclick=()=>{location.hash='m'+m.id;$('m'+m.id).scrollIntoView({block:'center'})}
    card.append(b)
   }
   if(!related.length)card.append(node('small','本版暂无关联观点'))
   box.append(card)
  }
 }
 box.append(node('small',depth==='10 秒'?'点重点查看发言人的完整原话。':'资料里有这句话，也不一定能证明整件事。'))
}
function draw(){
 if(!s.active&&$('ending').open)$('ending').close()
 $('topic').textContent=s.topic||'准备讨论'
 $('state').textContent=[s.paused?'已暂停':s.researching?'正在检索公开资料':s.phase,s.version?'议题 v'+s.version:'',s.phase==='独立判断'?s.ready.length+'/'+(s.opening||s.names.length)+' 已提交，暂不公开':'',s.pending?'待处理 '+s.pending:'',s.reason].filter(Boolean).join(' · ')
 const b=s.budget
 $('modeLabel').textContent=b?(tierLabels[b.tier]||'正式讨论')+' · '+s.names.join(' / '):'离线演练 · 预设样例 · 零费用'
 $('stats').textContent='已用次数 '+s.calls+' / '+s.limit+'　'+(s.active?'剩余 '+s.left+' 秒':'')+(b?'　预留 ¥'+(b.reserved/1e6).toFixed(4)+' / '+(b.cap/1e6).toFixed(2):'　费用 ¥0')
 if(b&&s.phase!=='独立判断')$('stats').textContent+='　已知估算 ¥'+(b.rows.reduce((sum,r)=>sum+(r.estimated||0),0)/1e6).toFixed(5)
 $('usage').hidden=!b
 $('diagnostic').hidden=true
 if(b){
  const failure=b.rows.find(r=>r.status.includes('地区限制')||r.status.includes('503')||r.status.includes('额度限制'))
  $('diagnostic').hidden=!failure
  if(failure)$('diagnostic').textContent=failure.model+' · '+failure.status+'。'+(b.fallback&&s.log.some(m=>m.kind==='成员变更')?'DeepSeek V4 Pro 已补位，本场由同厂双模型参与。':failure.status.includes('地区限制')?'请在服务支持的地区使用，或新建 DeepSeek 双模型讨论。':'可稍后再试或选择其他可用组合。')
  const rows=b.rows,items=s.evidence.map(e=>{
   const p=node('p',e.id+' · '+(e.origin||'主持人提供')+'　'+e.text)
   p.id='evidence'+e.id
   if(e.url&&e.url.startsWith('https://')){
    const a=node('a',e.title+' ↗');a.href=e.url;a.target='_blank';a.rel='noopener noreferrer'
    p.append(node('br',''),a,node('small',e.retrieved))
   }
   return p
  })
  const ledger=$('ledger')
  const signature=JSON.stringify([s.sid,rows,s.evidence])
  if(ledger.dataset.version!==signature){
   ledger.dataset.version=signature
   ledger.replaceChildren(node('small','这里能看到 AI 参考了什么、每次回答大概花了多少钱。'),...items)
   const estimate=rows.reduce((sum,r)=>sum+(r.estimated||0),0)
   ledger.append(node('b',s.phase==='独立判断'?'独立判断结束后显示用量':'已知用量估算 ¥'+(estimate/1e6).toFixed(5)))
   for(const r of rows)ledger.append(node('p',r.model+' · '+r.status+' · '+(r.input==null?(r.estimated==null?'扣费未知':'¥'+r.estimated/1e6):r.input+' 入 / '+r.output+' 出')))
   ledger.append(node('small','预留是为本次请求留出的预算，不代表实际花费。实际扣款看服务商账单。'))
  }
 }
 $('notice').hidden=!s.warning&&!s.recovering
 $('notice').textContent=s.warning||(s.recovering?'上次会议中断了。已找回公开发言，选择继续或结束并保存。':'')
 $('pause').textContent=s.recovering?'恢复会议':s.paused?'继续':'暂停'
 $('end').disabled=$('pause').disabled=$('compose').hidden=!s.active
 $('compose').hidden=!s.active||s.recovering
 $('storm').checked=!!s.storm
 $('ideaHint').textContent=s.storm?'下一次发言任务：'+s.nextIdea+'。'+(b?.tier&&s.followups===0?'再开 '+(s.opening===1?2:3)+' 轮可完成一组。':''):'开启后，从下一次讨论发言开始碰撞想法。'
 const waiting=s.phase==='等你继续'&&!s.recovering
 $('roundBar').hidden=!waiting
 $('pause').hidden=waiting
 $('roundCount').max=Math.min(10,s.limit-s.calls)
 $('followup').disabled=s.active
 $('new').disabled=s.active;$('export').disabled=!s.sid
 $('path').textContent=s.saved?'已保存至 reports/'+s.saved:''
 if($('name').dataset.session!==s.sid+s.names.join('/')){
  $('name').dataset.session=s.sid+s.names.join('/')
  $('name').options.length=1
  for(const n of s.names)$('name').add(new Option(n,n))
 }
 const next=[s.sid,s.version,s.log.length,s.phase].join('/')
 if(key===next)return
 const box=$('messages'),follow=box.scrollHeight-box.scrollTop-box.clientHeight<90||!key
 key=next;box.replaceChildren()
 for(const m of s.log){
  if(m.kind==='议题'&&m.version===1&&m.text===s.question)continue
  const a=node('article','',m.name==='我'?'mine':m.kind==='复核'?'check':m.kind==='成员变更'?'change':'');a.id='m'+m.id
  a.append(node('small','#'+m.id+'　'+m.name+' · '+m.kind+' · v'+m.version),node('p',[m.text,m.basis,m.change].filter(Boolean).join('\n')))
  if(m.stage){
   a.classList.toggle('idea',true)
   const line=node('div',m.stage+' · 参考发言 ','ideaLink')
   for(const id of m.parents){
    const button=node('button','#'+id)
    button.onclick=()=>{location.hash='m'+id;$('m'+id)?.scrollIntoView({block:'center'})}
    line.append(button)
   }
   a.append(line)
  }
  if(m.claim){
   const go=node('button','定位被复核的观点 ↗')
   go.onclick=()=>{location.hash='m'+m.claim;$('m'+m.claim).scrollIntoView({block:'center'})}
   a.append(go)
  }
  for(const ref of m.refs||[]){
   const b=node('button',ref+(m.quotes?.[ref]?' · 原文匹配':' · 待核查'))
   b.onclick=()=>{$('usage').open=true;$('evidence'+ref)?.scrollIntoView({block:'center'})}
   a.append(b)
  }
  if(m.doubt||m.action){
   const more=node('details','')
   more.id='more'+m.id
   more.append(node('summary','疑问和下一步'))
   if(m.doubt)more.append(node('p','还没弄清楚 · '+m.doubt))
   if(m.action)more.append(node('p','下一步可以试试 · '+m.action))
   a.append(more)
  }
  box.append(a)
 }
 if(follow)box.scrollTop=box.scrollHeight
 report()
}
async function act(op,extra={}){
 if(busy)return
 busy=true
 try{
  if(op==='start'&&extra.mode==='live'){
   const quote=await request('quote',extra)
   const message=['确认启动正式讨论？',quote.models.join(' ＋ '),tierInfo[quote.tier]||'首轮分别回答。',extra.storm?'头脑风暴已开启，按所选节奏和轮数讨论。':'常规讨论。',quote.fallback?'允许 Gemini 首轮失败时由 DeepSeek V4 Pro 补位。':'不切换供应商。',quote.audit?'有材料时增加一次 Flash 证据复核，计入预算。':'未启用额外复核。',quote.query?'检索一次：'+quote.query+'。节选加入后按实际长度追加预留。':'不检索网页。','首轮基础预留约 ¥'+(quote.first/1e6).toFixed(4)+'，本场上限 ¥'+(quote.cap/1e6).toFixed(2),'最多 '+extra.limit+' 次请求，'+extra.seconds+' 秒。','将发送本次原问、议题、'+quote.sources+' 条材料、公开讨论和插话。','本地估算不保证供应商账单金额。暂停不撤回已发送的请求。'].join('\n')
   if(!confirm(message))return
   Object.assign(extra,{token:quote.token,expires:quote.expires,confirm:true})
  }
  s=await request(op,extra)
  if(op==='next'||op==='start')$('roundCount').value='1'
  if(op==='start'){$('setup').close();$('choice').value='';$('text').value='';key=''}
  if(op==='end')$('ending').close()
  if(['next','input','turn','start'].includes(op)){$('text').value='';$('name').value='';$('send').textContent='插话'}
  draw()
 }catch(e){warn(e.message)}finally{busy=false}
}
let polling=false
async function poll(){
 if(busy||polling)return
 polling=true
 try{
  const before=s,data=await request('state')
  if(!busy&&before===s){s=data;draw();if(first&&!s.sid&&!s.warning)$('setup').showModal();first=false}
 }catch{if(!$('state').querySelector('a'))$('state').textContent='本机服务断开，正在重连'}finally{polling=false}
}
$('question').oninput=()=>{
 const q=$('question').value
 $('clarify').textContent=q.includes('收藏')&&!/自用|商业|付费|留存/.test(q)?'自用还是做给别人？这会影响成功标准。尚未验证的前提是平台分散导致找不到。':'若目标和成功标准已明确，可直接跳过补充。'
}
$('question').oninput()
$('mode').onchange=()=>{
 $('tierBox').hidden=$('mode').value!=='deepseek'
 $('tier').onchange()
 const live=$('mode').value!=='demo'
 $('fallbackOption').hidden=$('mode').value!=='mixed'
 if($('fallbackOption').hidden)$('fallback').checked=false
 $('demoNote').hidden=live;$('liveOptions').hidden=!live
 $('start').textContent=live?'预估并确认':'开始离线演练'
}
$('new').onclick=()=>{$('tier').value='balanced';$('initialStorm').checked=false;$('audit').checked=false;$('mode').value='demo';$('mode').onchange();$('sources').value='';$('query').value='';$('focus').value='';$('setup').showModal()}
$('cancel').onclick=()=>$('setup').close()
$('start').onclick=()=>act('start',{tier:$('mode').value==='deepseek'?($('tier').value||'balanced'):null,storm:!!$('initialStorm').checked,pace:$('pace').value||'manual',mode:$('mode').value==='demo'?'demo':'live',pair:$('mode').value,fallback:$('mode').value==='mixed'&&$('fallback').checked,audit:$('mode').value!=='demo'&&$('audit').checked,query:$('mode').value==='demo'?'':$('query').value,fen:Math.round(+ $('money').value*100),sources:$('mode').value==='demo'?'':$('sources').value,text:$('question').value,topic:$('focus').value,limit:+$('limit').value,seconds:+$('seconds').value})
$('storm').onchange=async()=>{
 const enabled=$('storm').checked
 $('storm').disabled=true
 try{await act('storm',{enabled})}finally{
  $('storm').checked=!!s.storm
  $('storm').disabled=false
 }
}
$('pause').onclick=()=>{
 if(!s.recovering)return act(s.paused?'resume':'pause')
 const details=s.budget?[
  '会把议题、材料、插话和已公开的讨论发给 '+s.names.join('、')+'。',
  '剩余预算 ¥'+((s.budget.cap-s.budget.reserved)/1e6).toFixed(4)+'，中断前的请求可能已扣费。',
  s.budget.audit?'仍允许 Flash 检查资料。':'',
  s.budget.fallback?'仍允许 DeepSeek Pro 补位。':''
 ]:['离线演练，不会产生费用。']
 if(confirm(['继续上次的会议吗？',...details,
   s.phase==='独立判断'?'未公开的回答无法找回，会重新请每个人独立回答。':'从已公开的讨论继续，不会重复搜索。',
   '剩余 '+(s.limit-s.calls)+' 次，'+s.left+' 秒。'].filter(Boolean).join('\n')))return act('recover',{confirm:true})
}
$('end').onclick=()=>$('ending').showModal()
$('confirm').onclick=()=>act('end',{text:$('choice').value})
$('back').onclick=()=>$('ending').close()
$('name').onchange=()=>$('send').textContent=$('name').value?'点名':'插话'
$('send').onclick=()=>{
 if(!$('text').value.trim())return warn('先写下你想补充的内容')
 return act('input',{name:$('name').value,text:$('text').value})
}
$('next').onclick=()=>{
 const rounds=Number($('roundCount').value)
 if(!Number.isInteger(rounds)||rounds<1||rounds>Math.min(10,s.limit-s.calls))return warn('请选择 1 到 '+Math.min(10,s.limit-s.calls)+' 轮')
 return act('next',{rounds,name:$('name').value,text:$('text').value.trim()})
}
$('turn').onclick=()=>{
 if(!$('text').value.trim())return warn('请先在输入框写下完整的新议题和新证据')
 if(s.calls+(s.opening||s.names.length)>s.limit)return warn('剩余次数不足以复评')
 if(confirm('将输入内容作为新版议题，停止旧轮次并重新独立判断？'))act('turn',{text:$('text').value})
}
for(const b of document.querySelectorAll('nav button'))b.onclick=()=>{depth=b.dataset.depth;report()}
$('export').onclick=async()=>{
 try{
 const data=await request('export'),a=node('a','')
 a.href=URL.createObjectURL(new Blob([data.markdown],{type:'text/markdown;charset=utf-8'}))
 a.download='围桌-'+s.sid+'.md';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)
 }catch(e){warn(e.message)}
}
let records=[],selectedId='',selectedTitle=''
$('filter').oninput=()=>{
 const items=records.filter(x=>x.title.toLowerCase().includes($('filter').value.trim().toLowerCase()))
 $('archives').replaceChildren(...items.map(x=>{
  const b=node('button',x.date+'　'+x.title)
  b.onclick=async()=>{try{
   selectedId=x.id;selectedTitle=x.title
   $('followup').hidden=true
   const result=await request('read',{id:x.id})
   if(selectedId!==x.id)return
   $('record').textContent=result.markdown
   $('followup').hidden=false
  }catch(e){warn(e.message)}}
  return b
 }))
 if(!items.length)$('archives').textContent='暂无匹配记录'
}
$('history').onclick=async()=>{
 try{
  records=(await request('history')).items
  $('followup').hidden=true;$('filter').value='';$('record').textContent='';$('filter').oninput();$('archive').showModal()
 }catch(e){warn(e.message)}
}
$('followup').onclick=()=>{
 if(s.active)return warn('请先结束当前会议')
 const raw=$('record').textContent
 const brief=raw.split(/\n## (?:看重点|10 秒)\s*\n/)[1]?.split('\n## ')[0]?.trim()||''
 const topic=raw.split('\n## 当前议题')[1]?.trim().split('\n\n')[0]||selectedTitle
 $('archive').close()
 $('new').onclick()
 $('pace').value='manual'
 $('question').value=(topic+'\n\n上次讨论的重点（可编辑）\n'+brief).slice(0,4000)
 $('question').oninput()
 $('focus').placeholder='补充新条件或追问，留空继续上次的话题'
}
$('closeHistory').onclick=()=>$('archive').close()
poll();setInterval(poll,500)
