const $=id=>document.getElementById(id),token=location.hash.slice(1);
const defaults={speed:1,start_delay:0,repeat:1,repeat_gap:10,jitter:0,seed:42,auto_reply:true,read_comment:true,reply_interval:5,queue_limit:30,ttl:180,user_cooldown:0,overflow:'drop_oldest'};
let draft=null,currentId=null,dirty=false,jsonEdited=false,tab='users',lastLive=null,previewKey='',working=false;
function tell(message,error=false){$('feedback').textContent=message;$('feedback').classList.toggle('error',error);}
async function api(path,body){
 const response=await fetch(path,{method:body===undefined?'GET':'POST',headers:{'X-Avatar-Token':token,'Content-Type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)}),cache:'no-store'});
 let data;try{data=await response.json();}catch{throw Error('Không kết nối được ứng dụng. Mở lại bảng giả lập từ Avatar.');}
 if(!response.ok)throw Error(data.error||'Chưa thực hiện được thao tác.');return data;
}
const act=(action,extra={})=>api('/api/simulator',{action,...extra});
async function task(fn){if(working)return;working=true;try{await fn();}catch(error){tell(error.message,true);}finally{working=false;}}
function summary(){if(!draft)return;try{const enabled=draft.events.filter(e=>e.enabled),count=enabled.reduce((n,e)=>n+Number(e.count),0),end=Math.max(0,...enabled.map(e=>timeValue(e.at)+(Number(e.count)-1)*Number(e.spacing))),repeat=Number(document.querySelector('[data-opt=repeat]').value)||1;$('scenarioSummary').textContent=`${draft.users.length} người xem · ${enabled.length} mốc bật · ${count} comment/lượt · ${count*repeat} comment kể cả lặp · mốc cuối ${clock(end)}`;}catch{$('scenarioSummary').textContent='Hoàn thiện mốc thời gian để xem tổng số comment.';}}
function mark(value=true){dirty=value;summary();$('dirty').textContent=value?'Có thay đổi chưa lưu':'Đã lưu';$('dirty').classList.toggle('unsaved',value);}
function guard(){return !dirty||confirm('Biểu mẫu có thay đổi chưa lưu. Bỏ thay đổi để mở kịch bản khác?');}
function node(tag,content){const result=document.createElement(tag);if(content!==undefined)result.textContent=content;return result;}
function button(label,fn,cls=''){const result=node('button',label);result.className=cls;result.onclick=fn;return result;}
function field(label,value,change,{type='text',min,max,step,maxLength}={}){
 const wrap=node('label',label),input=document.createElement(type==='textarea'?'textarea':'input');
 if(type!=='textarea')input.type=type;else input.rows=3;
 if(type==='checkbox')input.checked=value;else input.value=value;
 if(min!==undefined)input.min=min;if(max!==undefined)input.max=max;if(step!==undefined)input.step=step;if(maxLength)input.maxLength=maxLength;
 input.oninput=()=>{change(type==='checkbox'?input.checked:type==='number'?Number(input.value):input.value);mark();};
 wrap.append(input);return wrap;
}
function timeValue(value){const parts=String(value).trim().split(':');if(parts.length>3)throw Error('Mốc thời gian cần là giây, mm:ss hoặc hh:mm:ss.');const result=parts.reduce((n,p)=>n*60+Number(p),0);if(parts.some(p=>!p.trim()||!Number.isFinite(Number(p)))||!Number.isFinite(result))throw Error('Mốc thời gian chưa hợp lệ.');return result;}
function clock(value){if(value===null)return '—';value=Math.max(0,Number(value)||0);const hours=Math.floor(value/3600),minutes=Math.floor(value%3600/60),seconds=(value%60).toFixed(value%1?1:0).padStart(2,'0');return (hours?hours+':'+String(minutes).padStart(2,'0'):String(minutes).padStart(2,'0'))+':'+seconds;}
function sync(){
 if(!draft)throw Error('Chưa có kịch bản.');if(jsonEdited)throw Error('Bấm “Áp JSON vào biểu mẫu” trước khi lưu hoặc chạy.');
 draft.name=$('name').value.trim();draft.description=$('description').value;
 for(const input of document.querySelectorAll('[data-opt]'))draft.options[input.dataset.opt]=input.type==='checkbox'?input.checked:input.tagName==='SELECT'?input.value:Number(input.value);
 return {...draft,events:draft.events.map(e=>({...e,at:timeValue(e.at)}))};
}
function loadDraft(data,id=null,unsaved=false){
 draft=structuredClone(data);currentId=id;draft.options={...defaults,...draft.options};
 draft.users=draft.users.map(u=>({...u,comments:u.comments||[]}));jsonEdited=false;
 $('name').value=draft.name;$('description').value=draft.description||'';$('editorTitle').textContent=draft.name;
 for(const input of document.querySelectorAll('[data-opt]')){const value=draft.options[input.dataset.opt];if(input.type==='checkbox')input.checked=value;else input.value=value;}
 renderUsers();renderEvents();$('json').value=JSON.stringify(draft,null,2);mark(unsaved);$('delete').disabled=!id;
}
async function library(){
 const rows=await api('/api/scenarios');$('scriptCount').textContent=rows.length;
 $('scripts').replaceChildren(...rows.map(row=>{const control=button('',()=>task(async()=>{if(!guard())return;loadDraft(await api('/api/scenarios?id='+row.id),row.id);await library();tell('Đã mở kịch bản.');}),'script'+(row.id===currentId?' selected':''));control.append(node('strong',row.name),node('small',`${row.users} người · ${row.comments} bình luận`));return control;}));return rows;
}
function renderUsers(){
 $('users').replaceChildren(...draft.users.map((user,index)=>{
  const card=node('article');card.className='user-card';const meta=node('div');meta.className='user-meta';
  meta.append(field('ID người dùng',user.id,v=>user.id=v,{maxLength:40}),field('Tên hiển thị',user.name,v=>user.name=v,{maxLength:60}));
  const bank=field('Kho bình luận · mỗi dòng một câu',user.comments.join('\n'),v=>user.comments=v.split('\n').filter(x=>x.trim()),{type:'textarea'});
  const tools=node('div');tools.className='card-tools';tools.append(node('small','Người xem '+(index+1)),button('Đưa lên timeline',()=>{draft.events.push({at:lastTime()+5,user:user.id,comments:user.comments.length?[...user.comments]:['Xin chào!'],count:Math.max(1,user.comments.length),spacing:2,enabled:true});mark();showTab('timeline');}),button('Xóa người',()=>{if(draft.users.length===1){tell('Cần ít nhất một người xem.',true);return;}if(!confirm('Xóa người này? Các mốc của họ sẽ chuyển sang người ngẫu nhiên.'))return;draft.users.splice(index,1);for(const e of draft.events)if(e.user===user.id)e.user='*';mark();renderUsers();}));
  card.append(meta,bank,tools);return card;
 }));
}
function lastTime(){return Math.max(0,...draft.events.map(e=>{try{return timeValue(e.at);}catch{return 0;}}));}
function renderEvents(){
 $('events').replaceChildren(...draft.events.map((event,index)=>{
  const card=node('article');card.className='event-card';const meta=node('div');meta.className='event-meta';
  const at=field('Mốc · giây / mm:ss',event.at,v=>event.at=v);
  const user=node('label','Người gửi'),select=node('select');
  for(const entry of [{id:'*',name:'Ngẫu nhiên trong danh sách'},...draft.users]){const option=node('option',entry.name);option.value=entry.id;select.append(option);}
  select.value=event.user;select.onchange=()=>{event.user=select.value;mark();};user.append(select);
  meta.append(at,user,field('Số lượng',event.count,v=>event.count=v,{type:'number',min:1,max:100}),field('Giãn cách · giây',event.spacing,v=>event.spacing=v,{type:'number',min:0,max:600,step:.1}));
  const content=field('Nội dung · mỗi dòng một bình luận',event.comments.join('\n'),v=>event.comments=v.split('\n').filter(x=>x.trim()),{type:'textarea'});
  const tools=node('div');tools.className='card-tools';const enabled=field('Bật mốc '+(index+1),event.enabled,v=>event.enabled=v,{type:'checkbox'});enabled.className='check';
  const actions=node('div');actions.className='button-row';
  actions.append(button('Kho câu người gửi',()=>{const bank=draft.users.find(u=>u.id===event.user)?.comments;if(!bank?.length){tell('Người này chưa có kho câu. Điền ở tab Người xem.',true);return;}event.comments=[...bank];mark();renderEvents();}),button('Nhân đôi',()=>{draft.events.splice(index+1,0,{...structuredClone(event),at:timeValue(event.at)+1});mark();renderEvents();}),button('Xóa mốc',()=>{draft.events.splice(index,1);mark();renderEvents();}));
  tools.append(enabled,actions);card.append(meta,content,tools);return card;
 }));
}
function showTab(next){
 if(jsonEdited&&next!=='json'){tell('Áp JSON trước khi chuyển tab.',true);return;}
 if(next==='json'){$('json').value=JSON.stringify(sync(),null,2);jsonEdited=false;}
 if(next==='timeline')renderEvents();
 tab=next;for(const control of document.querySelectorAll('[data-tab]'))control.setAttribute('aria-pressed',String(control.dataset.tab===next));
 for(const section of document.querySelectorAll('.tab'))section.hidden=section.id!=='tab-'+next;
}
for(const control of document.querySelectorAll('[data-tab]'))control.onclick=()=>{try{showTab(control.dataset.tab);}catch(e){tell(e.message,true);}};
for(const input of [$('name'),$('description'),...document.querySelectorAll('[data-opt]')])input.addEventListener('input',()=>mark());
$('json').oninput=()=>{jsonEdited=true;mark();};
$('applyJson').onclick=()=>task(async()=>{const result=await act('validate',{scenario:JSON.parse($('json').value)});loadDraft(result.scenario,currentId,true);tell('Đã áp JSON vào biểu mẫu. Bấm Lưu để giữ lại.');});
$('addUser').onclick=()=>{draft.users.push({id:'user_'+Date.now().toString(36),name:'Người xem '+(draft.users.length+1),comments:['Xin chào bạn!']});mark();renderUsers();};
$('addEvent').onclick=()=>{draft.events.push({at:lastTime()+5,user:'*',comments:['Xin chào! Mình là {name}.'],count:1,spacing:0,enabled:true});mark();renderEvents();};
$('sortEvents').onclick=()=>{try{draft.events.sort((a,b)=>timeValue(a.at)-timeValue(b.at));mark();renderEvents();}catch(e){tell(e.message,true);}};
$('new').onclick=()=>{if(!guard())return;loadDraft({version:1,name:'Kịch bản mới',description:'',options:{...defaults},users:[{id:'viewer1',name:'Minh An',comments:['Xin chào!','Bạn giới thiệu về mình nhé.']}],events:[{at:0,user:'viewer1',comments:['Xin chào!'],count:1,spacing:0,enabled:true}]},null,true);library().catch(e=>tell(e.message,true));};
async function save(copy=false){const result=await act('save',{scenario:sync(),...(copy?{}:{id:currentId})});loadDraft(result.scenario,result.scenario.id);await library();tell(copy?'Đã lưu thành kịch bản riêng.':'Đã lưu kịch bản JSON trong thư viện.');}
$('save').onclick=()=>task(()=>save());$('copy').onclick=()=>task(()=>save(true));
$('delete').onclick=()=>task(async()=>{if(!currentId||!confirm('Xóa kịch bản đã lưu này?'))return;await act('delete',{id:currentId});currentId=null;mark();const rows=await library();if(rows.length)loadDraft(await api('/api/scenarios?id='+rows[0].id),rows[0].id);else $('new').click();tell('Đã xóa kịch bản.');});
$('import').onclick=()=>{if(guard())$('importFile').click();};
$('importFile').onchange=()=>task(async()=>{const file=$('importFile').files[0];if(!file)return;if(file.size>512*1024)throw Error('File JSON tối đa 512 KB.');const result=await act('validate',{scenario:JSON.parse(await file.text())});loadDraft(result.scenario,null,true);await library();$('importFile').value='';tell('Đã nhập JSON vào biểu mẫu. Bấm Lưu để thêm vào thư viện.');});
$('export').onclick=()=>task(async()=>{const result=await act('validate',{scenario:sync()});const url=URL.createObjectURL(new Blob([JSON.stringify(result.scenario,null,2)],{type:'application/json'}));const link=node('a');link.href=url;link.download=result.scenario.name.replace(/[\\/:*?"<>|]/g,'_')+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);tell('Đã xuất kịch bản JSON.');});
$('start').onclick=()=>task(async()=>{await act('start',{scenario:sync()});tell('Đang phát kịch bản trên biểu mẫu.');await pollOnce();});
for(const action of ['pause','resume','step','stop'])$(action).onclick=()=>task(async()=>{await act(action);tell(({pause:'Đã tạm dừng lịch và hàng đợi.',resume:'Đã tiếp tục kịch bản.',step:'Đã phát nhóm bình luận ở mốc kế tiếp.',stop:'Đã dừng giả lập và hủy hàng đợi.'})[action]);await pollOnce();});
$('clearQueue').onclick=()=>task(async()=>{await act('clear');tell('Đã xóa hàng đợi AI.');await pollOnce();});
$('inject').onclick=()=>task(async()=>{await act('inject',{name:$('manualName').value,comment:$('manualComment').value,count:Number($('manualCount').value)});tell('Đã gửi bình luận giả vào ứng dụng.');await pollOnce();});
$('avatar').onclick=()=>window.open('/#'+token,'linh-avatar');
const labels={visible:'Chưa chọn',queued:'Chờ AI',reading:'AI đang trả lời',replied:'Đã trả lời',interrupted:'Đã ngắt',skipped:'Đã bỏ qua',error:'Chưa trả lời được'};
async function pollOnce(){
 const live=await api('/api/live');lastLive=live;const sim=live.simulation||{},real=live.source!=='simulation'&&['connecting','connected'].includes(live.status);
 $('ready').textContent=live.ready?'AI sẵn sàng':'Đang chờ model · vẫn xem được giả lập';
 $('phase').textContent=({idle:'Chưa chạy',manual:'Gửi thử thủ công',running:'Đang chạy',paused:'Đã tạm dừng',finished:'Đã phát hết · AI xử lý phần còn lại',stopped:'Đã dừng'})[sim.phase]||'Chưa chạy';
 $('time').textContent=clock(sim.elapsed)+' / '+clock(sim.duration);$('progress').max=Math.max(1,sim.total||1);$('progress').value=sim.emitted||0;
 $('emitted').textContent=(sim.emitted||0)+' / '+(sim.total||0);$('queued').textContent=live.source==='simulation'?live.pending:0;$('skipped').textContent=live.source==='simulation'?live.skipped:0;
 $('sourceInfo').textContent=real?'TikTok thật đang kết nối. Ngắt trong Avatar trước khi giả lập.':live.source==='simulation'?live.message+(sim.name?' · '+sim.name:''):'Giả lập chưa bắt đầu; không cần kết nối @TikTok.';
 $('start').disabled=real||['running','paused'].includes(sim.phase);$('pause').disabled=sim.phase!=='running';$('resume').disabled=sim.phase!=='paused';$('step').disabled=sim.phase!=='paused';$('stop').disabled=live.source!=='simulation'||live.status!=='connected';$('inject').disabled=real;
 const comments=live.source==='simulation'?live.comments:[],key=JSON.stringify(comments);
 if(key!==previewKey){previewKey=key;const list=$('preview'),bottom=list.scrollHeight-list.scrollTop-list.clientHeight<40;list.replaceChildren(...comments.map(row=>{const li=node('li');li.append(node('strong',row.viewer),node('p',row.comment),node('small',labels[row.state]||row.state));if(['visible','skipped'].includes(row.state)&&live.status==='connected')li.append(button('Trả lời',()=>task(async()=>{await api('/api/live',{action:'reply',id:row.id});await pollOnce();})));return li;}));if(bottom)list.scrollTop=list.scrollHeight;}
}
async function poll(){try{await pollOnce();}catch(e){$('ready').textContent='Mất kết nối ứng dụng';}setTimeout(poll,750);}
async function init(){try{const rows=await library();if(rows.length){loadDraft(await api('/api/scenarios?id='+rows[0].id),rows[0].id);await library();}else $('new').click();await pollOnce();}catch(e){tell(e.message,true);}poll();}
window.addEventListener('beforeunload',event=>{if(dirty){event.preventDefault();event.returnValue='';}});
init();
