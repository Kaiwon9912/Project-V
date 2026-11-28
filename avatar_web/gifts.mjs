const $=id=>document.getElementById(id),token=location.hash.slice(1);
const defaultRule={enabled:true,mode:'template',template:'Cảm ơn {viewer} đã tặng {count} {gift} nhé!',ai_prompt:'Cảm ơn người tặng tự nhiên, vui vẻ trong 1–2 câu.',action_id:'',emotion:'happy',min_count:1,min_diamonds:0,cooldown:0,duration:3};
let settings=null,actions=[],dirty=false,working=false,historyKey='',catalogKey='',actionsKey='';
function tell(message,error=false){$('feedback').textContent=message;$('feedback').classList.toggle('error',error);}
function changed() {dirty=true;$('dirty').textContent='Có thay đổi chưa lưu';document.querySelectorAll('#rules .gift-rule').forEach((card,i)=>{const rule=settings.rules[i];if(rule)card.querySelector('summary').textContent=(rule.name||'Loại quà')+' · ID '+rule.gift_id;});}
function el(tag,text){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n;}
async function api(path,data){const r=await fetch(path,{method:data?'POST':'GET',headers:{'X-Avatar-Token':token,'Content-Type':'application/json'},...(data?{body:JSON.stringify(data)}:{}),cache:'no-store'});let v;try{v=await r.json();}catch{throw Error('Chưa kết nối được ứng dụng.');}if(!r.ok)throw Error(v.error||'Yêu cầu không thành công.');return v;}
async function task(fn){if(working)return;working=true;try{await fn();}catch(e){tell(e.message,true);}finally{working=false;}}
function field(label,value,onchange,type='text',opts={}){const wrap=el('label',label),input=el(type==='textarea'?'textarea':'input');if(type==='textarea')input.rows=3;else input.type=type;input.setAttribute('aria-label',label);if(type==='checkbox'){input.checked=value;wrap.className='check';}else input.value=value;Object.assign(input,opts);input.oninput=()=>{onchange(type==='checkbox'?input.checked:type==='number'?Number(input.value):input.value);changed();};wrap.append(input);return wrap;}
function select(label,value,choices,onchange){const wrap=el('label',label),input=el('select');input.setAttribute('aria-label',label);for(const [key,name]of choices){const opt=el('option',name);opt.value=key;input.append(opt);}input.value=value;input.onchange=()=>{onchange(input.value);changed();};wrap.append(input);return wrap;}
function makeRule(rule,isDefault,index){
 const card=el('details');card.className='gift-rule';card.open=true;card.append(el('summary',isDefault?'Mặc định · quà chưa có cấu hình riêng':(rule.name||'Loại quà')+' · ID '+rule.gift_id));
 if(!isDefault){const row=el('div');row.className='rule-id';row.append(field('Gift ID',rule.gift_id,v=>rule.gift_id=v,'number',{min:1}),field('Tên gợi nhớ',rule.name,v=>rule.name=v,'text',{maxLength:100}));card.append(row);}
 card.append(field('Bật quy tắc này',rule.enabled,v=>rule.enabled=v,'checkbox'));
 card.append(select('Cách phản hồi',rule.mode,[['template','Đọc lời cảm ơn mẫu'],['ai','AI cảm ơn tự nhiên'],['silent','Chỉ biểu cảm / động tác, không nói']],v=>rule.mode=v));
 card.append(field('Lời cảm ơn mẫu',rule.template,v=>rule.template=v,'textarea',{maxLength:800}));const hint=el('p','Biến: {viewer} tên người tặng · {gift} tên quà · {count} tổng số lượng · {gift_id} ID · {diamonds} tổng metadata');hint.className='hint';card.append(hint);
 card.append(field('Chỉ dẫn khi dùng AI',rule.ai_prompt,v=>rule.ai_prompt=v,'textarea',{maxLength:800}));
 const grid=el('div');grid.className='form-grid';
 const choices=[['','Không dùng VRMA · chỉ biểu cảm'],...actions.map(a=>[a.id,a.name])];if(rule.action_id&&!actions.some(a=>a.id===rule.action_id))choices.push([rule.action_id,'Hành động không còn khả dụng']);
 grid.append(select('Hành động Avatar',rule.action_id,choices,v=>rule.action_id=v),select('Biểu cảm',rule.emotion,[['neutral','Trung tính'],['happy','Vui vẻ'],['relaxed','Thư giãn'],['surprised','Ngạc nhiên'],['sad','Buồn'],['angry','Giận']],v=>rule.emotion=v),
 field('Số lượng tối thiểu',rule.min_count,v=>rule.min_count=v,'number',{min:1,max:1000000}),field('Tổng Diamond metadata tối thiểu',rule.min_diamonds,v=>rule.min_diamonds=v,'number',{min:0}),
 field('Nghỉ cùng người / cùng quà (giây)',rule.cooldown,v=>rule.cooldown=v,'number',{min:0,max:600,step:.5}),field('Thời gian chỉ động tác (giây)',rule.duration,v=>rule.duration=v,'number',{min:1,max:30,step:.5}));card.append(grid);
 if(!isDefault){const remove=el('button','Xóa cấu hình riêng');remove.className='danger';remove.onclick=()=>{settings.rules.splice(index,1);changed();renderRules();};card.append(remove);}
 return card;
}
function renderRules(){$('defaultRule').replaceChildren(makeRule(settings.default,true));$('rules').replaceChildren(...settings.rules.map((r,i)=>makeRule(r,false,i)));}
function addRule(gift={}){const key=gift.gift_id||1;if(settings.rules.some(r=>r.gift_id===key)){tell('Gift ID này đã có cấu hình riêng; chỉnh trong danh sách.',true);return;}settings.rules.push({...structuredClone(settings.default),gift_id:key,name:gift.name||''});changed();renderRules();$('rules').lastElementChild.scrollIntoView({block:'center'});}
$('addRule').onclick=()=>{let id=1;while(settings.rules.some(r=>r.gift_id===id))id++;addRule({gift_id:id});};
$('enabled').onchange=()=>{settings.enabled=$('enabled').checked;changed();};
$('save').onclick=()=>task(async()=>{settings.enabled=$('enabled').checked;await api('/api/gifts',{action:'save',settings});dirty=false;$('dirty').textContent='Đã lưu';tell('Đã lưu tương tác. Cấu hình áp dụng cho quà nhận sau khi lưu.');});
$('saveTop').onclick=()=>$('save').click();
function testGift(){return {gift_id:Number($('testId').value),name:$('testName').value,viewer:$('testViewer').value,count:Number($('testCount').value),diamonds:Number($('testDiamonds').value),combo:$('testCombo').checked};}
$('testGift').onclick=()=>task(async()=>{await api('/api/gifts',{action:'test',gift:testGift()});tell('Đã gửi quà GIẢ LẬP. Không có quà thật hoặc giao dịch TikTok.');await pollOnce();});
$('testComment').onclick=()=>task(async()=>{await api('/api/simulator',{action:'inject',name:$('testViewer').value,comment:'Đã gửi tặng '+$('testName').value,count:1});tell('Đã gửi dưới dạng BÌNH LUẬN. Không được tăng số quà hoặc kích hoạt quy tắc quà.');});
$('stopTest').onclick=()=>task(async()=>{await api('/api/simulator',{action:'stop'});tell('Đã dừng giả lập.');await pollOnce();});
$('openAvatar').onclick=()=>window.open('/#'+token,'linh-avatar');
$('openActions').onclick=()=>task(async()=>{await api('/api/open-actions',{});tell('Cửa sổ hành động VRMA mở trong ứng dụng desktop.');});
const states={queued:'Chờ tương tác',reading:'Đang tương tác',replied:'Đã tương tác',interrupted:'Đã ngắt',skipped:'Đã bỏ qua',ignored:'Không đạt điều kiện / đã tắt',visible:'Đã nhận'};
async function pollOnce(){
 const data=await api('/api/gifts');const changedActions=JSON.stringify(data.actions)!==actionsKey;actionsKey=JSON.stringify(data.actions);actions=data.actions||actions;
 if(settings&&changedActions)renderRules();
 if(!settings){settings=structuredClone(data.settings);$('enabled').checked=settings.enabled;renderRules();}
 const catalog=JSON.stringify(data.catalog);if(catalog!==catalogKey){catalogKey=catalog;$('catalog').replaceChildren(...data.catalog.map(gift=>{const control=el('button',gift.name+' · ID '+gift.gift_id+' · '+gift.diamonds+' metadata/quà');control.onclick=()=>{addRule(gift);$('testId').value=gift.gift_id;$('testName').value=gift.name;$('testDiamonds').value=gift.diamonds;};return control;}));}
 $('counts').textContent=data.total_count+' quà trong các sự kiện đã nhận · '+data.pending+' lượt chờ · '+data.skipped+' bỏ qua';
 $('streaks').textContent=data.streaks.map(s=>s.viewer+' đang nối combo '+s.gift+' × '+s.count+' (chưa kích hoạt)').join(' · ');
 const key=JSON.stringify(data.events.map(({age,...row})=>row));if(key!==historyKey){historyKey=key;$('giftHistory').replaceChildren(...[...data.events].reverse().map(row=>{const li=el('li'),badge=el('span',row.verified?'GiftEvent từ TikTok':'QUÀ GIẢ LẬP');badge.className='event-tag'+(row.verified?'':' fake');li.append(badge,el('strong',row.viewer+' · '+row.gift.count+' × '+row.gift.name),el('small','ID '+row.gift.gift_id+' · '+(states[row.state]||row.state)));return li;}));}
}
async function poll(){try{await pollOnce();}catch(e){tell(e.message,true);}setTimeout(poll,1000);}
async function init(){try{await pollOnce();tell('Mỗi quà có thể cấu hình riêng. Không xác nhận quà từ nội dung comment.');}catch(e){tell(e.message,true);}setTimeout(poll,1000);}
init();
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});
