'use strict'
const $=id=>document.getElementById(id)
function node(tag,text,cls=''){const n=document.createElement(tag);n.textContent=text;n.className=cls;return n}
let s={},busy=false,depth='10 秒',key=''
const tierLabels={economy:'节省',balanced:'均衡',deep:'深度'}
const tierInfo={
 economy:'一组 3 次。复杂问题每次可写约 500 字。Flash 自己提方案、找漏洞、改方案，不调用 Pro。',
 balanced:'一组 3 次。复杂问题每次可写约 800 字。Pro 与 Flash 先各自独立盲答，再匿名交叉质疑 1 次。',
 deep:'一组 5 次。复杂问题每次可写约 1200 字。两位各自回答，再交叉讨论 3 次。'
}
$('tier').onchange=()=>{
 const tier=$('tier').value||'balanced'
 const rest=tier==='deep'?3:tier==='economy'?2:1
 refreshTeam()
 $('tierHint').textContent=tierInfo[tier]+'手动模式首轮后等你，再开 '+rest+' 轮可完成一组。搜索和材料检查另计。'
}
function warn(msg){if(document.querySelector('dialog[open]')){alert(msg);return}$('toast').hidden=false;$('toast').textContent=msg;setTimeout(()=>$('toast').hidden=true,3500)}
async function request(op,extra={}){
 const res=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-Council':document.querySelector('meta[name=council]').content},body:JSON.stringify({op,sid:s.sid,version:s.version,revision:s.revision,...extra})})
 if(res.headers.get('X-Council-Version')!=='1.0'){
  $('state').textContent='这是旧版服务。请打开新版智囊团。'
  const link=node('a','前往新版 ↗')
  link.href='http://127.0.0.1:18774/'
  $('state').append(link)
  throw Error('当前服务版本不匹配')
 }
 const data=await res.json()
 if(res.status===403)throw Error('本机服务已更新，请先复制议题，再刷新页面')
 if(!res.ok)throw Error(data.error||'服务不可用，请刷新')
 return data
}
function profile(name){
 const key=name.toLowerCase()
 if(name==='我')return ['我','主持人','me','我']
 if(name==='秘书'||name.includes('复核'))return ['✦','整理与复核','secretary',name]
 if(key==='codex')return ['C','ChatGPT 登录','secretary','Codex']
 if(key.includes('neon'))return ['N','Google 订阅','gem','Gemini Neon']
 if(key.includes('gemini'))return ['G','独立判断','gem','Gemini']
 if(key.includes('flash'))return ['F','发散与整合','flash','DeepSeek Flash']
 if(key.includes('pro'))return ['P','评审与质疑','pro','DeepSeek Pro']
 return [name.slice(-1),'历史成员','legacy',name]
}
function dismissRail(){
 if(typeof matchMedia==='function'&&matchMedia('(max-width:1000px)').matches)
  document.body.classList.remove('toggleRail')
}
function choose(name){
 dismissRail()
 if(!s.active||s.recovering)return
 $('name').value=name
 $('roster').close()
 $('text').focus()
 updateComposer()
}
let tracked=null
function openViews(name){
 dismissRail()
 $('roster').close()
 tracked={name,sid:s.sid}
 drawViews()
 $('views').showModal()
 $('views').scrollTop=0
}
function drawViews(){
 if(!tracked)return
 const {name,sid}=tracked
 if(s.sid!==sid||!s.names.includes(name)){
  $('views').close()
  tracked=null
  return
 }
 const points=s.log.filter(m=>m.kind==='观点'&&m.name===name)
 const latest=points.filter(m=>m.version===s.version).at(-1)
 $('viewTitle').textContent=profile(name)[3]+' · 观点追踪'
 $('viewCount').textContent='当前议题 v'+s.version+' · 本场共 '+points.length+' 条公开观点'
 const box=$('viewCurrent'), history=$('viewHistory')
 box.replaceChildren()
 history.replaceChildren()
 if(latest){
  const link=node('button','查看原话 #'+latest.id)
  link.onclick=()=>showSource(latest.id,latest.text)
  box.append(node('h3','最近的观点'),node('p',latest.text))
  for(const [label,text] of [['理由',latest.reason_simple||latest.basis],['仍有疑问',latest.doubt],['下一步',latest.action]]){
   if(text)box.append(node('h3',label),node('p',text))
  }
  box.append(link)
 }else{
  box.append(node('p','当前议题还没有这位成员的公开观点。'))
 }
 $('viewHistoryTitle').hidden=!points.length
 for(const m of points.slice().reverse()){
  const button=node('button','','viewItem')
  const stage=m.stage||m.phase||'发言'
  button.append(node('small','议题 v'+m.version+' · '+stage+' · #'+m.id),node('span',m.text))
  if(m.change)button.append(node('small',m.change))
  if(m.parents?.length)button.append(node('small','回应 '+m.parents.map(id=>'#'+id).join('、')))
  button.onclick=()=>showSource(m.id,m.text)
  history.append(button)
 }
 $('viewCall').hidden=!s.active||s.recovering
}
$('closeViews').onclick=()=>$('views').close()
$('views').onclose=()=>{tracked=null}
$('viewCall').onclick=()=>{
 if(!tracked)return
 const name=tracked.name
 $('views').close()
 choose(name)
}
function buildRoster(){
 const list=s.sid?s.names:[]
 $('memberTitle').textContent='参与讨论 · '+(list.length+1)+'　点头像看观点'
 for(const id of ['members','mobileList']){
  const box=$(id)
  box.replaceChildren()
  for(const name of [...list,'我']){
   const [initial,job,kind,title]=profile(name)
   const row=node('button','','member '+kind)
   row.disabled=name==='我'||!s.active||s.recovering
   row.title=row.disabled?title:'点名 '+title
   const label=node('span','')
   label.append(node('b',title),node('small',job))
   const line=node('div','','memberLine '+kind)
   const avatar=node(name==='我'?'span':'button',initial,'avatar')
   if(name!=='我'){
    avatar.title='查看 '+title+' 的观点追踪'
    avatar.setAttribute('aria-label',avatar.title)
    avatar.onclick=()=>openViews(name)
   }
   row.append(label)
   row.onclick=()=>choose(name)
   line.append(avatar,row)
   box.append(line)
  }
 }
}
function updateComposer(){
 const waiting=s.phase==='等你继续'&&!s.recovering
 $('next').hidden=!waiting
 $('send').hidden=waiting
 $('next').textContent=$('text').value.trim()?'发送并继续':$('name').value?'点名继续':'继续讨论'
 $('send').textContent=s.paused?'加入队列':$('name').value?'点名':'插话'
 $('turn').disabled=!$('text').value.trim()
}
function memo(usage=false){
 if(!$('memo').open)$('memo').showModal()
 $('usage').open=usage
 $('memo').scrollTop=0
}
$('notes').onclick=$('openNotes').onclick=()=>memo()
$('expenses').onclick=()=>memo(true)
$('closeMemo').onclick=()=>$('memo').close()
$('mobileMembers').onclick=()=>$('roster').showModal()
$('closeRoster').onclick=()=>$('roster').close()
$('text').oninput=updateComposer
$('text').onkeydown=e=>{
 if(e.key==='Enter'&&!e.isComposing&&(e.ctrlKey||e.metaKey)){
  e.preventDefault()
  if($('text').value.trim())($('next').hidden?$('send'):$('next')).click()
 }
}
$('latest').onclick=()=>{$('messages').scrollTop=$('messages').scrollHeight;$('latest').hidden=true}
$('messages').onscroll=()=>{
 const m=$('messages')
 $('latest').hidden=m.scrollHeight-m.scrollTop-m.clientHeight<90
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
  $('views').close()
  $('memo').close()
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
    b.onclick=()=>{$('memo').close();location.hash='m'+m.id;$('m'+m.id).scrollIntoView({block:'center'})}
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
 $('topic').textContent=s.topic||'新会议'
 $('topic').title=s.topic||''
 $('welcome').hidden=!!s.sid
 for(const id of ['meetingInfo','openNotes','mobileMembers','state'])$(id).hidden=!s.sid
 const stamp=JSON.stringify([s.sid,s.active])
 if(stamp!==recentStamp){recentStamp=stamp;refreshRecent(stamp)}
 $('messages').hidden=!s.sid
 $('brief').textContent=s.report['10 秒']?.[0]?.[2]||(s.active?'等成员提交后，重点会出现在这里。':'发言要点与分歧会随讨论更新。')
 $('state').textContent=[s.paused?'已暂停':s.researching?'正在检索公开资料':s.phase,s.version?'议题 v'+s.version:'',s.phase==='独立判断'?s.ready.length+'/'+(s.opening||s.names.length)+' 已提交，暂不公开':'',s.pending?'待处理 '+s.pending:'',s.reason].filter(Boolean).join(' · ')
 const b=s.budget
 $('modeLabel').textContent=!s.sid?'仅本机保存':b?(tierLabels[b.tier]||'正式讨论')+' · '+s.names.join(' / '):'旧版演练记录'
 $('stats').textContent='已用次数 '+s.calls+' / '+s.limit+'　'+(s.active?(s.left==null?'会议不限时':'剩余 '+s.left+' 秒'):'')+(b?'　剩余预算 ¥'+((b.cap-b.reserved)/1e6).toFixed(4)+' / '+(b.cap/1e6).toFixed(2):'　费用 ¥0')
 if(s.names.includes('Gemini Neon'))$('stats').textContent+=' · 现金仅计 DeepSeek，Neon 使用订阅'
 if(s.names.includes('Codex'))$('stats').textContent+=' · Codex 用量另计'
 if(b&&s.phase!=='独立判断')$('stats').textContent+='　已知用量估算 ¥'+(b.rows.reduce((sum,r)=>sum+(r.estimated||0),0)/1e6).toFixed(5)
 $('expenses').hidden=!b
 $('memoStats').textContent=$('stats').textContent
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
   for(const r of rows)ledger.append(node('p',r.model+' · '+r.status+' · '+(r.subscription?(r.model==='Codex'?'ChatGPT 用量另计':'Google 订阅额度'):r.input==null?(r.estimated==null?'扣费未知':'¥'+r.estimated/1e6):r.input+' 入 / '+r.output+' 出')))
   ledger.append(node('small','预留是为本次请求留出的预算，不代表实际花费。实际扣款看服务商账单。'))
  }
 }
 $('notice').hidden=!s.warning&&!s.recovering
 $('notice').textContent=s.warning||(s.recovering?'上次会议中断了。已找回公开发言，选择继续或结束并保存。':'')
 $('pause').textContent=s.recovering?'恢复会议':s.paused?'继续':'暂停'
 $('end').disabled=$('pause').disabled=$('compose').hidden=!s.active
 $('compose').hidden=!s.active||s.recovering
 $('storm').checked=!!s.storm
 $('ideaHint').textContent=s.storm?'下一次发言任务：'+s.nextIdea+'。'+(b?.tier&&s.followups===0?'再开 '+(b.tier==='deep'?3:b.tier==='economy'?2:1)+' 轮可完成一组。':''):'开启后，从下一次讨论发言开始碰撞想法。'
 const waiting=s.phase==='等你继续'&&!s.recovering
 $('roundBar').hidden=!waiting
 $('pause').hidden=waiting||!s.active
 $('end').hidden=!s.active
 const maxRounds=Math.min(10,s.limit-s.calls)
 if(waiting){
  for(const option of Array.from($('roundCount').options))option.disabled=Number(option.value)>maxRounds
  if(Number($('roundCount').value)>maxRounds)$('roundCount').value='1'
 }
 $('stats').textContent=s.sid?$('stats').textContent:'还没有发起会议'
 $('memoStats').textContent=$('stats').textContent
 $('followup').disabled=s.active
 $('new').disabled=s.active;$('export').disabled=!s.sid
 $('path').textContent=s.saved?'已保存至 reports/'+s.saved:''
 if($('name').dataset.session!==s.sid+s.names.join('/')){
  $('name').dataset.session=s.sid+s.names.join('/')
  $('name').options.length=1
  for(const n of s.names)$('name').add(new Option(profile(n)[3],n))
 }
 updateComposer()
 const rosterKey=[s.sid,s.names.join('/'),s.active,s.recovering].join('/')
 if($('members').dataset.key!==rosterKey){
  $('members').dataset.key=rosterKey
  buildRoster()
 }
 const next=[s.sid,s.version,s.log.length,s.phase].join('/')
 if(key===next)return
 if($('views').open)drawViews()
 const box=$('messages'),follow=box.scrollHeight-box.scrollTop-box.clientHeight<90||!key
 const expanded=new Set(Array.from(box.querySelectorAll?.('details[open]')||[]).map(d=>d.id))
 const oldScroll=box.scrollTop
 key=next;box.replaceChildren()
 for(const m of s.log){
  if(m.kind==='议题'&&m.version===1&&m.text===s.question)continue
  const a=node('article','',m.name==='我'?'mine':m.kind==='复核'?'check':m.kind==='成员变更'?'change':'');a.id='m'+m.id
  const [initial,,kind,display]=profile(m.name)
  a.dataset.initial=initial
  a.classList.toggle(kind,true)
  a.append(node('small',display+'　·　'+(m.stage||m.kind)+'　#'+m.id),node('p',[m.text,m.basis?.replace(/^【模型推断 · 未核实】/,''),m.change].filter(Boolean).join('\n')))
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
   b.onclick=()=>{memo(true);$('evidence'+ref)?.scrollIntoView({block:'center'})}
   a.append(b)
  }
  if(m.doubt||m.action){
   const more=node('details','')
   more.id='more'+m.id
   more.open=expanded.has(more.id)
   more.append(node('summary','疑问和下一步'))
   if(m.doubt)more.append(node('p','还没弄清楚 · '+m.doubt))
   if(m.action)more.append(node('p','下一步可以试试 · '+m.action))
   a.append(more)
  }
  box.append(a)
 }
 box.scrollTop=follow?box.scrollHeight:oldScroll
 box.onscroll()
 report()
}
function consentCodex(){
 return confirm('Codex 会把本场讨论内容发送给 OpenAI，使用本机 ChatGPT 登录。套餐用尽可能自动消耗已有积分，围桌的人民币预算管不到这部分。\n\n我已确认账号没有可用的额外积分，且已关闭自动充值。若不确定，请取消并选择三人组。')
}
async function act(op,extra={}){
 if(busy)return
 busy=true
 $('start').disabled=$('next').disabled=$('send').disabled=true
 try{
  if(op==='start'&&extra.mode==='live'){
   $('start').textContent='正在计算本机报价…'
   if(extra.pair==='quad'){
    if(!consentCodex())return
    extra.codexConsent=true
   }
   const quote=await request('quote',extra)
   if(!$('setup').open||$('mode').value!==extra.pair)return
   const sub=quote.subscription
   if((extra.pair==='trio'&&sub!==true)||(extra.pair==='quad'&&(!sub||!quote.models.includes('Codex'))))throw Error('服务版本已变化，请复制议题后刷新页面')
   const details=sub?'Gemini Neon 仅用 Google 订阅，禁用额外积分及付费 API。不预查余额。若 Neon 额度不足，同轮已发出的 DeepSeek 请求仍可能收费。':'不切换供应商。'
   const message=['确认启动正式讨论？',quote.models.join(' ＋ '),tierInfo[quote.tier]||'首轮分别回答。',extra.storm?'头脑风暴已开启，按所选节奏和轮数讨论。':'常规讨论。',details+(extra.codexConsent?' Codex 使用 ChatGPT，用量不含在人民币预算内。':''),quote.audit?'有材料时增加一次 Flash 证据复核，计入预算。':'未启用额外复核。',quote.query?'检索一次：'+quote.query+'。节选加入后按实际长度追加预留。':'不检索网页。','DeepSeek 首轮预留约 ¥'+(quote.first/1e6).toFixed(4)+'，本场上限 ¥'+(quote.cap/1e6).toFixed(2),'最多 '+extra.limit+' 次请求，会议不限时。','将发送本次原问、议题、'+quote.sources+' 条材料、公开讨论和插话。','成功返回完整用量后释放多余预留，失败时保留预留。费用以供应商账单为准。暂停不撤回已发送的请求。'].join('\n')
   if(!confirm(message))return
   Object.assign(extra,{token:quote.token,expires:quote.expires,confirm:true})
  }
  s=await request(op,extra)
  if(op==='next'||op==='start')$('roundCount').value='1'
  if(op==='start'){$('draft').value='';$('setup').close();depth='10 秒';$('usage').open=false;$('choice').value='';$('text').value='';key=''}
  if(op==='end')$('ending').close()
  if(['next','input','turn','start'].includes(op)){$('text').value='';$('name').value='';$('send').textContent='插话'}
  draw()
 }catch(e){warn(e.message)}finally{busy=false;$('start').disabled=$('next').disabled=$('send').disabled=false;if($('setup').open)refreshTeam()}
}
let polling=false
async function poll(){
 if(busy||polling)return
 polling=true
 try{
  const before=s,data=await request('state')
  if(!busy&&before===s){s=data;draw()}
 }catch{$('state').hidden=false;if(!$('state').querySelector('a'))$('state').textContent='本机服务断开，正在重连'}finally{polling=false}
}
$('question').oninput=()=>{
 const q=$('question').value
 $('clarify').textContent=q.includes('收藏')&&!/自用|商业|付费|留存/.test(q)?'自用还是做给别人？这会影响成功标准。尚未验证的前提是平台分散导致找不到。':'若目标和成功标准已明确，可直接跳过补充。'
}
$('question').oninput()
// 成员中心只接收公开声明，始终由服务端复核开会资格。
let agyBusy=false
async function useAntigravity(ask){
 if(agyBusy)return
 const question=$('agyQuestion').value.trim()
 if(ask&&!question){$('agyQuestion').focus();return}
 const msg=ask?'只把输入框里的问题和回答格式发给 Google Antigravity。会消耗当前登录账号的 Gemini 订阅额度，关闭额外积分，不转用 API。继续吗？':'向 Google 查询当前 Antigravity 账号的 Gemini 剩余额度？不会发出模型请求。'
 if(!confirm(msg))return
 agyBusy=true
 $('agyUsage').disabled=$('agySend').disabled=$('agyQuestion').disabled=true
 $('agyStatus').textContent=ask?'正在请教 Gemini Neon，关闭窗口不会取消已发送的问题…':'正在核对登录和额度…'
 if(ask)$('agyAnswer').replaceChildren()
 try{
  const data=await request(ask?'agy_ask':'agy_usage',ask?{confirm:true,question}:{confirm:true})
  if(!ask){
   $('agyStatus').textContent='Gemini 剩余额度 · 本周 '+(100*data.week).toFixed(2)+'% · 5 小时 '+(100*data.hours).toFixed(2)+'%'
   return
  }
  $('agyStatus').textContent='Gemini Neon 已回复 · 此次问答未写入会议记录'
  for(const [key,label] of [['text','回答'],['basis','理由'],['doubt','还有疑问'],['action','下一步']]){
   $('agyAnswer').append(node('h3',label),node('p',data[key]))
  }
 }catch(e){$('agyStatus').textContent=e.message}
 finally{
  agyBusy=false
  $('agyUsage').disabled=$('agySend').disabled=$('agyQuestion').disabled=false
 }
}
$('agySend').onclick=()=>useAntigravity(true)
$('agyUsage').onclick=()=>useAntigravity(false)
$('openAgy').onclick=()=>$('agyPanel').showModal()
$('closeAgy').onclick=()=>$('agyPanel').close()

let directory=null, switches=[], directoryRequest=0
const disabledIds=data=>data.items.filter(i=>!i.enabled).map(i=>i.id)
function renderCenter(data){
 switches=[]
 $('directoryRows').replaceChildren()
 $('directoryRows').append(node('h3','正式讨论 · 连接未验证'))
 for(const m of data.items){
   const row=node('label','','directoryRow')
   const info=node('span','')
   const cost=m.client==='codex-cli'?'套餐优先，积分另计':m.client==='acp-stdio'?'仅套餐额度':{free:'免费',metered:'按量计费'}[m.pricing]||'费用未知'
   const source=m.client==='codex-cli'?'ChatGPT 登录':m.client==='acp-stdio'?'Antigravity':(m.provider==='google'?'Google':'DeepSeek')+' API'
   const permissions=Object.entries(m.permissions).filter(([,on])=>on).map(([key])=>({files:'读文件',terminal:'终端',network:'联网',write:'写入'}[key]||key))
   info.append(node('b',m.label),node('small',[source,m.model,cost].join(' · ')),
      node('small',[m.isolated_session?'独立会话':'无法隔离，已禁用',permissions.join('、')||'仅讨论',m.cancellable?'支持取消':'发出后可能扣费'].join(' · ')))
   const input=node('input','')
   input.type='checkbox';input.setAttribute('role','switch')
   input.checked=m.enabled;input.disabled=!m.isolated_session
   switches.push({input,id:m.id})
   row.append(node('span',profile(m.model)[0],'directoryAvatar'),info,input)
   $('directoryRows').append(row)
 }
 $('directoryMsg').textContent=data.warning||'只影响新会议。启用不会连接模型或产生费用。'
}
function refreshTeam(){
 if(!directory)return
 const mode=$('mode').value
 const byName=new Map(directory.items.map(m=>[m.name,m]))
 const disabled=names=>names.filter(n=>!byName.get(n)?.usable)
 const groups=directory.combinations
 const options=Array.from($('tier').options)
 for(const o of options)o.disabled=disabled(groups[o.value]).length>0
 for(const o of Array.from($('mode').options)){
  if(o.value==='quad')o.disabled=!groups.quad||disabled(groups.quad).length>0
  if(o.value==='trio')o.disabled=disabled(groups.trio).length>0
  if(o.value==='deepseek')o.disabled=options.every(x=>x.disabled)
 }
 const target=$('teamSelection')
 target.replaceChildren()
 let reason=''
 const names=groups[mode==='deepseek'?$('tier').value:mode]||[]
 for(const n of names)target.append(node('span',byName.get(n).label,'participant'))
 const blocked=disabled(names)
 if(blocked.length)reason='请在成员中心启用 '+blocked.map(n=>byName.get(n).label).join('、')+'，或改选其他组合。'
 $('teamHint').textContent=reason||(mode==='quad'?'四位成员先各自独立回答，之后可点名质疑。Codex 使用本机 ChatGPT 登录，额度用尽可能消耗已有积分，不受本场人民币上限约束。':mode==='trio'?'三人先独立回答，复杂问题每人可写约 1200 字。Neon 仅用 Google 订阅额度，超额停止。DeepSeek 按量收费，预算在「搜索、材料与复核」中设置。':'成员随组合和档位确定，确认报价后才会调用。')
 $('start').textContent='预估并确认'
 $('start').disabled=!!reason
}
async function loadDirectory(center){
 const id=++directoryRequest
 if(!center)directory=null
 if(center){
  dismissRail()
  $('directoryRows').replaceChildren()
  $('directoryMsg').textContent='正在读取本机设置…'
  $('saveDirectory').disabled=true
  $('center').showModal()
 }else{
  $('teamSelection').replaceChildren()
  $('teamHint').textContent='正在读取成员…'
  $('start').disabled=true
 }
 try{
  const data=await request('directory')
  if(id!==directoryRequest)return
  directory=data
  if(center){renderCenter(data);$('saveDirectory').disabled=false
   if($('setup').open)refreshTeam()
  }
  else refreshTeam()
 }catch(e){
  if(id===directoryRequest)$(center?'directoryMsg':'teamHint').textContent=e.message
 }
}
$('codexCheck').onclick=async()=>{
 $('codexCheck').disabled=true
 $('codexState').textContent='正在检查本机登录…'
 try{
  const result=await request('codex_status')
  $('codexState').textContent=result.ready?'已用 ChatGPT 登录 · 未核实积分和额度':'未确认登录'
 }catch(e){$('codexState').textContent=e.message}
 finally{$('codexCheck').disabled=false}
}
$('openDirectory').onclick=$('manageTeam').onclick=()=>loadDirectory(true)
$('closeDirectory').onclick=()=>$('center').close()
$('saveDirectory').onclick=async()=>{
 $('saveDirectory').disabled=true
 try{
  const disabled=switches.filter(x=>!x.input.checked).map(x=>x.id)
  directory=await request('save_directory',{disabled,previous:disabledIds(directory)})
  $('center').close()
  if($('setup').open)refreshTeam()
  else warn('成员偏好已保存，将从新会议生效')
 }catch(e){$('directoryMsg').textContent=e.message}
 finally{$('saveDirectory').disabled=false}
}

$('mode').onchange=()=>{
 $('tierBox').hidden=$('mode').value!=='deepseek'
 $('tier').onchange()
}
$('sidebar').onclick=()=>document.body.classList.toggle('toggleRail')
$('shade').onclick=$('sidebar').onclick
for(const id of ['example1','example2'])$(id).onclick=()=>{
 $('draft').value=$(id).textContent
 $('draft').focus()
}
$('create').onclick=()=>{
 $('new').onclick()
 $('question').value=$('draft').value
 $('question').oninput()
}
$('draft').onkeydown=e=>{
 if(!e.isComposing&&e.key==='Enter'&&!e.shiftKey){e.preventDefault();$('create').onclick()}
}
$('new').onclick=()=>{
 dismissRail()
 $('question').value=''
 $('question').oninput()
 $('pace').value='manual'
 $('research').open=$('limits').open=false
 $('focus').placeholder='留空按原问讨论'
 $('tier').value='balanced';$('initialStorm').checked=false;$('audit').checked=false;$('mode').value='deepseek';$('mode').onchange();$('sources').value='';$('query').value='';$('focus').value='';$('setup').showModal();$('question').focus?.();return loadDirectory(false)}
$('cancel').onclick=()=>$('setup').close()
$('start').onclick=()=>{
 if(!$('question').value.trim())return warn('请先写下要讨论的问题')
 return act('start',{tier:$('mode').value==='deepseek'?($('tier').value||'balanced'):null,storm:!!$('initialStorm').checked,pace:$('pace').value||'manual',mode:'live',pair:$('mode').value,audit:$('audit').checked,query:$('query').value,fen:Math.round(+ $('money').value*100),sources:$('sources').value,text:$('question').value,topic:$('focus').value,limit:+$('limit').value,seconds:null})
}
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
 const codexConsent=s.names.includes('Codex')
 if(codexConsent&&!consentCodex())return
 const details=s.budget?[
  '会把议题、材料、插话和已公开的讨论发给 '+s.names.join('、')+'。',
  '剩余预算 ¥'+((s.budget.cap-s.budget.reserved)/1e6).toFixed(4)+'，中断前的请求可能已扣费。',
  s.budget.audit?'仍允许 Flash 检查资料。':'',
  s.names.includes('Gemini Neon')?'Neon 仅用 Google 订阅额度，DeepSeek 继续按量计费。':''
 ]:['离线演练，不会产生费用。']
 if(confirm(['继续上次的会议吗？',...details,
   s.phase==='独立判断'?'未公开的回答无法找回，会重新请每个人独立回答。':'从已公开的讨论继续，不会重复搜索。',
   '剩余 '+(s.limit-s.calls)+' 次，'+(s.left==null?'会议不限时。':s.left+' 秒。')].filter(Boolean).join('\n')))return act('recover',{confirm:true,codexConsent})
}
$('end').onclick=()=>$('ending').showModal()
$('confirm').onclick=()=>act('end',{text:$('choice').value})
$('back').onclick=()=>$('ending').close()
$('name').onchange=updateComposer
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
let recentStamp=''
async function refreshRecent(stamp){
 try{
  const {items}=await request('history')
  if(stamp!==recentStamp)return
  $('recent').replaceChildren(...items.slice(0,6).map(x=>{
   const b=node('button',x.title)
   b.dataset.date=x.date.slice(5)
   b.title=x.title+' · '+x.date
   b.onclick=async()=>{
    await $('history').onclick()
    if(!$('archive').open)return
    const index=records.findIndex(r=>r.id===x.id)
    if(index>=0)await $('archives').children[index].onclick()
   }
   return b
  }))
  if(!items.length)$('recent').textContent='还没有已归档的会议'
 }catch{$('recent').textContent='暂时无法加载'}
}
let records=[],selectedId='',selectedTitle=''
function splitSections(raw){
 const sections={},lines=raw.replace(/^【模型推断 · 未核实】/gm,'').split(/\r?\n/)
 let head=[],current=null
 for(const line of lines){
  const m=line.match(/^## (.+)$/)
  if(m){current=m[1].trim();sections[current]=sections[current]||[];continue}
  if(current===null)head.push(line)
  else sections[current].push(line)
 }
 return {head:head.join('\n').trim(),sections}
}
function renderArchive(raw,metaItem){
 const view=$('archiveView')
 view.replaceChildren()
 if(!raw){
  $('archiveBar').hidden=true
  view.append(node('p','在左侧选择一场会议，这里会直接显示重点和问答记录。','archiveEmpty'))
  return
 }
 const {head,sections}=splitSections(raw)
 const headLines=head.split('\n').map(l=>l.trim()).filter(Boolean)
 const modeText=(headLines[0]||'').replace(/^#\s*/,'')
 const topicLines=(sections['当前议题']||[]).map(l=>l.trim()).filter(Boolean)
 const titleText=topicLines[0]||metaItem?.title||selectedTitle||'历史会议'
 const statusText=topicLines[1]||''
 const costLine=(sections['材料与出处（摘录与结论需分别复核）']||[]).map(l=>l.trim()).find(l=>l.includes('已知用量估算'))||''
 $('archiveTitle').textContent=titleText
 $('archiveMeta').textContent=[metaItem?.date,modeText,costLine,statusText].filter(Boolean).join(' · ')
 $('archiveBar').hidden=false

 // 1) 第一块：看重点卡片（结论与未共识分歧一眼可见）
 const briefRaw=(sections['看重点']||sections['10 秒']||[]).join('\n').trim()
 if(briefRaw){
  const box=node('section','','archiveCard')
  box.append(node('h3','看重点'))
  for(const block of briefRaw.split(/\n{2,}/)){
   const text=block.trim()
   if(!text)continue
   const m=text.match(/^\[(\d+)\]\s+([^\u3000\n]+)\u3000([\s\S]+)$/)
   if(m){
    const row=node('div','','briefRow'+(m[2].includes('未共识')||m[2].includes('质疑')?' dissent':''))
    const label=node('b',m[2])
    label.append(node('small','#'+m[1],'briefRef'))
    row.append(label,node('p',m[3].trim()))
    box.append(row)
   }else{
    box.append(node('p',text))
   }
  }
  view.append(box)
 }

 // 2) 第二块：还原为聊天室样式的完整问答记录
 const logLines=sections['公开记录']||[]
 const items=[]
 let cur=null
 for(const line of logLines){
  const m=line.match(/^### \[(\d+)\]\s+v(\d+)\s*·\s*(.+?)\s*·\s*(.+)$/)
  if(m){
   if(cur)items.push(cur)
   cur={id:m[1],version:m[2],name:m[3].trim(),kind:m[4].trim(),parts:[]}
  }else if(cur){
   cur.parts.push(line)
  }
 }
 if(cur)items.push(cur)
 if(items.length){
  const chatBox=node('section','','archiveChat')
  chatBox.append(node('h3','问答记录'))
  let firstQuestion=''
  for(const item of items){
   const blocks=item.parts.join('\n').trim().split(/\n{2,}/).map(s=>s.trim()).filter(Boolean)
   if(item.kind==='原始问题'&&!firstQuestion)firstQuestion=blocks[0]||''
   if(item.kind==='议题'&&item.version==='1'&&blocks[0]===firstQuestion)continue
   const [initial,,kindCls,displayName]=profile(item.name)
   const art=node('article','',item.name==='我'?'mine':item.kind==='复核'?'check':item.kind==='成员变更'?'change':'')
   art.classList.toggle(kindCls,true)
   art.dataset.initial=initial
   art.append(node('small',displayName+' · '+item.kind+'  #'+item.id))
   if(blocks[0])art.append(node('p',blocks[0]))
   if(blocks.length>1){
    const extra=node('div','','archiveExtra')
    for(const part of blocks.slice(1))extra.append(node('p',part))
    art.append(extra)
   }
   chatBox.append(art)
  }
  view.append(chatBox)
 }else if(!briefRaw){
  view.append(node('pre',raw,'archiveRaw'))
 }

 // 3) 第三块：折叠收纳材料、用量与原始 Markdown，不挡阅读主视线
 const extraParts=[]
 for(const key of ['材料与出处（摘录与结论需分别复核）','用量记录']){
  const body=(sections[key]||[]).join('\n').trim()
  if(body)extraParts.push([key,body])
 }
 const fold=node('details','','archiveFold')
 fold.append(node('summary','查看材料、花费明细与 Markdown 原文'))
 for(const [label,body] of extraParts){
  fold.append(node('b',label),node('p',body,'archiveRaw'))
 }
 fold.append(node('b','Markdown 原文'),node('pre',raw,'archiveRaw'))
 view.append(fold)
 view.scrollTop=0
}
function syncArchiveActive(){
 for(const btn of $('archives').children)btn.classList.toggle('active',btn.dataset.id===selectedId)
}
$('filter').oninput=()=>{
 const items=records.filter(x=>x.title.toLowerCase().includes($('filter').value.trim().toLowerCase()))
 $('archives').replaceChildren(...items.map(x=>{
  const b=node('button',x.title)
  b.dataset.id=x.id
  b.dataset.date=x.date
  b.classList.toggle('active',x.id===selectedId)
  b.onclick=async()=>{try{
   selectedId=x.id;selectedTitle=x.title
   syncArchiveActive()
   $('followup').hidden=true
   const result=await request('read',{id:x.id})
   if(selectedId!==x.id)return
   $('record').textContent=result.markdown
   renderArchive(result.markdown,x)
   $('followup').hidden=false
  }catch(e){warn(e.message)}}
  return b
 }))
 if(!items.length)$('archives').textContent='暂无匹配记录'
}
$('history').onclick=async()=>{
 dismissRail()
 try{
  records=(await request('history')).items
  selectedId='';selectedTitle=''
  $('followup').hidden=true;$('filter').value='';$('record').textContent='';renderArchive('',null);$('filter').oninput();$('archive').showModal()
  if(records.length&&$('archives').children[0])await $('archives').children[0].onclick()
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
