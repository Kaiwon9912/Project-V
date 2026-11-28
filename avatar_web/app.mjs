import { InteractionState } from './interaction-state.mjs';
import { IdleCycle } from './idle-cycle.mjs';
import { Sway, SWAY_DEFAULTS } from './sway.mjs';
import { createVRMAnimationClip, VRMAnimationLoaderPlugin, VRMLookAtQuaternionProxy } from '@pixiv/three-vrm-animation';
import * as THREE from 'three/webgpu';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { VRMLoaderPlugin, MToonMaterialLoaderPlugin, VRMUtils } from '@pixiv/three-vrm';
import { MToonNodeMaterial } from '@pixiv/three-vrm/nodes';
const $=id=>document.getElementById(id), token=location.hash.slice(1);
const liveRequested=new URLSearchParams(location.search).get('panel')==='live';
const interaction=new InteractionState(), reducedReactionMotion=matchMedia('(prefers-reduced-motion: reduce)');
const reactionToggle=document.createElement('label');reactionToggle.className='toggle-row';reactionToggle.innerHTML='<span>Phản ứng tự nhiên theo hội thoại</span><input id="reactions" type="checkbox" checked>';
$('motion').closest('label').insertAdjacentElement('afterend',reactionToggle);
const reactionHelp=document.createElement('p');reactionHelp.className='hint';reactionHelp.textContent='Nhìn theo con trỏ, phản ứng nhẹ khi nghe/suy nghĩ và chạm hai lần để chào. Có thể tắt; tôn trọng chế độ giảm chuyển động.';reactionToggle.insertAdjacentElement('afterend',reactionHelp);
let viewPrefsLoaded=false,viewSaveTimer=null;
let initialReady=false, firstPaint=true, captureRequested=false, cameraPreset='full';
let focusMode=false, menuHidden=false, controlsTimer=null, toastTimer=null;
function stored(key,fallback){try{const value=JSON.parse(localStorage.getItem('linh-studio-'+key));return value===null?fallback:value;}catch{return fallback;}}
function persist(key,value){
 try{localStorage.setItem('linh-studio-'+key,JSON.stringify(value));}catch{}
 if(!viewPrefsLoaded||!token)return;
 clearTimeout(viewSaveTimer);viewSaveTimer=setTimeout(async()=>{try{const response=await fetch('/api/view-settings',{method:'POST',headers:{'X-Avatar-Token':token,'Content-Type':'application/json'},body:JSON.stringify({focusMode,menuHidden,camera:cameraPreset})});if(!response.ok)toast('Chưa lưu được góc nhìn trên máy.');}catch{toast('Mất kết nối; góc nhìn chưa được lưu.');}},200);
}
function toast(message){$('toast').textContent=message;$('toast').classList.add('visible');clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').classList.remove('visible'),3000);}
function loading(message,progress=.1){$('loadingOverlay').hidden=false;$('loadingOverlay').classList.remove('failed');$('loadingMessage').textContent=message;$('loadingProgress').style.width=Math.round(progress*100)+'%';}
function hideLoading(){if(!$('loadingOverlay').classList.contains('failed'))$('loadingOverlay').hidden=true;}
function wakeControls(){if(!focusMode)return;document.body.classList.add('controls-awake');clearTimeout(controlsTimer);controlsTimer=setTimeout(()=>document.body.classList.remove('controls-awake'),2300);}
function setMenu(hidden){menuHidden=hidden;$('controlPanel').inert=hidden||focusMode;$('controlPanel').setAttribute('aria-hidden',String(hidden||focusMode));document.body.classList.toggle('menu-hidden',hidden);document.body.classList.toggle('settings-view',!hidden);$('avatarTab').setAttribute('aria-pressed',String(hidden));$('toggleMenu').setAttribute('aria-pressed',String(!hidden));$('toggleMenu').setAttribute('aria-expanded',String(!hidden));persist('menuHidden',hidden);}
function setFocus(value){focusMode=value;$('controlPanel').inert=value||menuHidden;$('controlPanel').setAttribute('aria-hidden',String(value||menuHidden));document.body.classList.toggle('focus-mode',value);$('focusMode').setAttribute('aria-pressed',String(value));persist('focusMode',value);if(value)wakeControls();else document.body.classList.remove('controls-awake');}
async function toggleFullscreen(){try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}catch{toast('Trình duyệt không cho phép toàn màn hình. Bạn vẫn có thể dùng chế độ chỉ hiện nhân vật.');}}
function updateFullscreen(){const enabled=!!document.fullscreenElement;$('fullscreen').setAttribute('aria-label',enabled?'Thoát toàn màn hình':'Bật toàn màn hình');$('fullscreen').setAttribute('aria-pressed',String(enabled));}
$('toggleMenu').onclick=()=>setMenu(false);
$('avatarTab').onclick=()=>setMenu(true);
$('focusMode').onclick=()=>setFocus(!focusMode);
$('showUI').onclick=()=>setFocus(false);
$('fullscreen').onclick=toggleFullscreen;
$('retryViewer').onclick=()=>location.reload();
$('capture').onclick=()=>{if(!vrm){toast('Hãy chọn nhân vật trước khi lưu ảnh.');return;}captureRequested=true;$('capture').disabled=true;};
document.addEventListener('fullscreenchange',updateFullscreen);updateFullscreen();
document.addEventListener('pointermove',wakeControls,{passive:true});
document.addEventListener('keydown',event=>{
 if(!initialReady){if(event.key==='Escape')setFocus(false);return;}
 const target=event.target;if(event.ctrlKey||event.metaKey||event.altKey||target?.isContentEditable||['INPUT','TEXTAREA','SELECT'].includes(target?.tagName))return;
 if(event.key==='Escape'){setFocus(false);return;}
 if(event.key.toLowerCase()==='h'){event.preventDefault();setFocus(!focusMode);}
 else if(event.key.toLowerCase()==='f'){event.preventDefault();toggleFullscreen();}
 else if(event.key==='1'){event.preventDefault();setCameraPreset('full');}
 else if(event.key==='2'){event.preventDefault();setCameraPreset('portrait');}
});
setMenu(!liveRequested);setFocus(!liveRequested&&stored('focusMode',false)===true);
cameraPreset=stored('camera','full')==='portrait'?'portrait':'full';
loading('Khởi tạo trình xem 3D…',.06);
// M10: the stage (captured by LIVE Studio/OBS) renders at 30 FPS and pixel ratio 1 to leave the GPU
// to the LLM and TTS; the studio keeps the screen's rate. ?fps=60&pr=2 on stage.html overrides it.
const stageMode=document.body.classList.contains('stage-mode'), pageQuery=new URLSearchParams(location.search);
const queryNumber=(key,low,high)=>{const value=Number(pageQuery.get(key));return Number.isFinite(value)&&value>=low&&value<=high?value:null;};
const frameCap=queryNumber('fps',10,240)??(stageMode?30:0), frameInterval=frameCap?1000/frameCap:0;
const pixelRatio=queryNumber('pr',.5,3)??(stageMode?1:Math.min(devicePixelRatio,2));
const renderer=new THREE.WebGPURenderer({antialias:true});
renderer.setPixelRatio(pixelRatio); renderer.setSize(innerWidth,innerHeight);
document.body.prepend(renderer.domElement);
try {await renderer.init();loading('Chuẩn bị ánh sáng và không gian…',.24);} catch(error){$('loadingOverlay').classList.add('failed');$('retryViewer').hidden=false;$('loadingTitle').textContent='Chưa mở được không gian 3D';$('loadingMessage').textContent='Không khởi tạo được GPU/WebGL. Hãy thử Edge/Chrome và bật tăng tốc phần cứng. '+error;$('error').textContent=String(error);throw error;}
$('backend').textContent=renderer.backend.isWebGPUBackend?'WebGPU':'WebGL fallback';
const scene=new THREE.Scene();
function setTheme(name){
 const backgrounds={light:'#e8eef5',warm:'#ede7dc',dark:'#0a101d',contrast:'#000000'};
 if(!(name in backgrounds))name='light';
 document.documentElement.dataset.theme=name;document.documentElement.style.colorScheme=['light','warm'].includes(name)?'light':'dark';
 scene.background=new THREE.Color(backgrounds[name]);$('themeSelect').value=name;
}
$('themeSelect').onchange=async()=>{const name=$('themeSelect').value;try{const response=await fetch('/api/appearance',{method:'POST',headers:{'X-Avatar-Token':token,'Content-Type':'application/json'},body:JSON.stringify({theme:name})});if(!response.ok)throw Error('Không lưu được theme');setTheme(name);}catch(error){toast(String(error));}};
try{setTheme((await(await fetch('/api/appearance')).json()).theme);}catch{setTheme('light');}

const camera=new THREE.PerspectiveCamera(32,innerWidth/innerHeight,.01,100);
const controls=new OrbitControls(camera,renderer.domElement); controls.enableDamping=true;
const keyLight=new THREE.DirectionalLight(0xffffff,Math.PI);keyLight.position.set(1,2,3);scene.add(keyLight);
scene.add(new THREE.HemisphereLight(0xbadfff,0x556077,2));
const gazeTarget=new THREE.Object3D();scene.add(gazeTarget);let originalLookAtTarget=null;
const reactionAngles={pitch:0,yaw:0,roll:0},reactionEuler=new THREE.Euler(),reactionQuaternion=new THREE.Quaternion();
const grid=new THREE.GridHelper(10,20,0x36577c,0x1c2d43);scene.add(grid);
const idleCycle=new IdleCycle();let finishedIdle=false,baseRestClip=null;
// Talking sway: added after the mixer each frame, undone before the next mixer update so bones a
// clip does not animate never accumulate the offset.
const sway=new Sway(),swayBase=new Map(),swayApplied=new Set(),swayEuler=new THREE.Euler(),swayQuaternion=new THREE.Quaternion();
function swaySettings(){return {enabled:$('sway').checked,strength:Number($('swayStrength').value),speed:Number($('swaySpeed').value),idle:Number($('swayIdle').value)};}
function showSway(){const s=sway.configure(swaySettings());$('swayValues').textContent=s.enabled?`Cường độ ${Math.round(s.strength*100)}% · nhịp ×${s.speed.toFixed(2)} · lúc nghỉ ${Math.round(s.idle*100)}%`:'Đang tắt';for(const id of ['swayStrength','swaySpeed','swayIdle'])$(id).disabled=!s.enabled;}
for(const id of ['sway','swayStrength','swaySpeed','swayIdle'])$(id).addEventListener('input',showSway);
showSway();
function restoreSway(){for(const node of swayApplied)node.quaternion.copy(swayBase.get(node));swayApplied.clear();}
function applySway(dt){
 const talking=level>.008||interaction.phase==='speaking';
 const blocked=!!gesture||gestureLoading||gestureQueue.length>0||idleCycle.phase==='idle';
 sway.update(dt,{talking,blocked,voice:mouth,reduced:reducedReactionMotion.matches});
 for(const [bone,angle] of Object.entries(sway.pose())){
  const node=vrm.humanoid?.getNormalizedBoneNode(bone);if(!node)continue;
  let base=swayBase.get(node);if(!base){base=new THREE.Quaternion();swayBase.set(node,base);}
  base.copy(node.quaternion);swayApplied.add(node);
  swayEuler.set(angle.pitch,angle.yaw,angle.roll);swayQuaternion.setFromEuler(swayEuler);node.quaternion.multiply(swayQuaternion);
 }
}
const baseMood='neutral';
let autoEmotion='neutral',speechEnd=null,lipLevel=0,idleKey='rest';const lipFrames=[],faceWeights={};
let gesture=null,gestureUntil=0,gestureEmotion=null,eventEpoch=null,lastSequence=null,gestureLoading=false;
const gestureQueue=[],gestureCache=new Map();
let mixer=null,actions={},motionData={},activeAction=null;
let vrm=null,height=1.7,baseY=0,mouth=0,level=0,connected=false,busy=false;
const loader=new GLTFLoader();loader.register(parser=>new VRMLoaderPlugin(parser,{mtoonMaterialPlugin:new MToonMaterialLoaderPlugin(parser,{materialType:MToonNodeMaterial})}));
const motionLoader=new GLTFLoader();motionLoader.register(parser=>new VRMAnimationLoaderPlugin(parser));
function bindMotions(){
 if(!vrm)return;swayApplied.clear();swayBase.clear();gesture=null;gestureEmotion=null;gestureQueue.length=0;gestureCache.clear();if(mixer)mixer.stopAllAction();mixer=new THREE.AnimationMixer(vrm.scene);actions={};activeAction=null;
 const oldProxy=vrm.scene.getObjectByName('lookAtQuaternionProxy');if(oldProxy)vrm.scene.remove(oldProxy);
 if(vrm.lookAt){const proxy=new VRMLookAtQuaternionProxy(vrm.lookAt);proxy.name='lookAtQuaternionProxy';vrm.scene.add(proxy);}
 for(const [key,data] of Object.entries(motionData)){
  actions[key]=mixer.clipAction(createVRMAnimationClip(data,vrm));
  if(key.startsWith('idle:')){actions[key].setLoop(THREE.LoopOnce,1);actions[key].clampWhenFinished=true;}
 }
 if(!actions.rest&&baseRestClip)actions.rest=mixer.clipAction(baseRestClip);
 idleCycle.interval=Number($('idleInterval').value);idleCycle.reset(performance.now()/1000);finishedIdle=false;idleKey='rest';
 mixer.addEventListener('finished',event=>{if(event.action===actions[idleCycle.key])finishedIdle=true;});
}
async function loadMotion(data,key,name){
 const gltf=await motionLoader.parseAsync(data,'');const motion=gltf.userData.vrmAnimations?.[0];if(!motion)throw Error('Không có animation VRMA');motionData[key]=motion;bindMotions();$('motionInfo').textContent=(key==='talk'?'Lúc nói: ':'Lúc nghỉ: ')+name;
}
// Mixamo FBX clips are converted to VRMA in the browser (mixamo-vrma.mjs, loaded on first use),
// so the server and every player below keep handling VRMA only.
const clipName=name=>name.replace(/\.(vrma|fbx)$/i,''), isFbx=name=>/\.fbx$/i.test(name);let mixamoModule=null;
async function motionBytes(file){
 if(file.size>50*1024*1024)throw Error('File animation tối đa 50 MB');
 const data=await file.arrayBuffer();if(!isFbx(file.name))return data;
 mixamoModule??=import('./mixamo-vrma.mjs');const {fbxToVrma}=await mixamoModule;
 return fbxToVrma(data,{name:clipName(file.name)}).data;
}
for(const [id,key] of [['talkClip','talk']])$(id).onchange=async e=>{try{const file=e.target.files[0];if(!file)return;await loadMotion(await motionBytes(file),key,file.name);}catch(error){$('error').textContent=String(error);}};
async function requestSettings(path,body,type='application/json'){
 const response=await fetch(path,{method:'POST',headers:{'X-Avatar-Token':token,'Content-Type':type},body});const result=await response.json();if(!response.ok)throw Error(result.error||'Không lưu được');return result;
}
async function refreshIdleLibrary(){
 const response=await fetch('/api/animation-settings');const config=await response.json();
 for(const key of Object.keys(motionData))if(key.startsWith('idle:'))delete motionData[key];
 $('idleList').replaceChildren();
 for(const row of config.idles){const response=await fetch('/idle/'+row.id+'.vrma');if(!response.ok)continue;const gltf=await motionLoader.parseAsync(await response.arrayBuffer(),'');const motion=gltf.userData.vrmAnimations?.[0];if(motion){motionData['idle:'+row.id]=motion;$('idleList').add(new Option(row.name,row.id));}}
 delete motionData.rest;
 if(config.rest){const response=await fetch('/rest/'+config.rest.id+'.vrma');if(!response.ok)throw Error('Không đọc được VRMA thả lỏng');const gltf=await motionLoader.parseAsync(await response.arrayBuffer(),'');motionData.rest=gltf.userData.vrmAnimations?.[0];$('restInfo').textContent='Thả lỏng: '+config.rest.name;}else $('restInfo').textContent='Thả lỏng mặc định (không dùng VRMA)';
 bindMotions();
 return config.preferences;
}
$('idleClip').onchange=async e=>{try{for(const file of e.target.files){await requestSettings('/api/idle?name='+encodeURIComponent(clipName(file.name)),await motionBytes(file),'application/octet-stream');}await refreshIdleLibrary();$('animationFeedback').textContent='Đã lưu thư viện idle trên máy.';}catch(error){$('animationFeedback').textContent=String(error);}};
$('restClip').onchange=async e=>{try{const file=e.target.files[0];if(!file)return;await requestSettings('/api/rest?name='+encodeURIComponent(clipName(file.name)),await motionBytes(file),'application/octet-stream');await refreshIdleLibrary();}catch(error){$('animationFeedback').textContent=String(error);}};
$('clearRest').onclick=async()=>{try{await requestSettings('/api/rest-clear','{}');$('restClip').value='';await refreshIdleLibrary();}catch(error){$('animationFeedback').textContent=String(error);}};
$('removeIdle').onclick=async()=>{try{if(!$('idleList').value)return;await requestSettings('/api/idle-delete',JSON.stringify({id:$('idleList').value}));await refreshIdleLibrary();}catch(error){$('animationFeedback').textContent=String(error);}};
$('saveAnimation').onclick=async()=>{try{await requestSettings('/api/animation-settings',JSON.stringify({idle_interval:Number($('idleInterval').value),lip_delay:Number($('lipDelay').value),lip_gate:Number($('lipGate').value),lip_smoothing:Number($('lipSmoothing').value),gain:Number($('gain').value),reactions:$('reactions').checked,sway:$('sway').checked,sway_strength:Number($('swayStrength').value),sway_speed:Number($('swaySpeed').value),sway_idle:Number($('swayIdle').value)}));idleCycle.interval=Number($('idleInterval').value);idleCycle.reset(performance.now()/1000);$('animationFeedback').textContent='Đã lưu cho lần mở sau.';}catch(error){$('animationFeedback').textContent=String(error);}};
let gestureGeneration=0;
function cancelGestures(){
 interaction.friendlyAt=-Infinity;
 gestureGeneration++;
 autoEmotion='neutral';$('emotionText').textContent=baseMood;gestureQueue.length=0;if(gesture)gesture.fadeOut(.2);gesture=null;gestureEmotion=null;gestureUntil=0;
 $('actionStatus').textContent='Đã ngắt động tác';
}
async function nextGesture(){
 if(gesture||gestureLoading||!vrm||!mixer||!gestureQueue.length)return;
 const event=gestureQueue.shift();if(Date.now()/1000-event.time>15)return;
 const epoch=eventEpoch, generation=gestureGeneration, model=vrm, boundMixer=mixer;gestureLoading=true;
 try{
 let motion=gestureCache.get(event.id+'-'+event.version);
 if(!motion){const response=await fetch(event.url||'/action/'+event.id+'.vrma',{cache:'no-store'});if(!response.ok)throw Error('Clip không còn khả dụng');const gltf=await motionLoader.parseAsync(await response.arrayBuffer(),'');motion=gltf.userData.vrmAnimations?.[0];if(!motion)throw Error('Clip không có VRMA');gestureCache.set(event.id+'-'+event.version,motion);}
 if(epoch!==eventEpoch||generation!==gestureGeneration||model!==vrm||boundMixer!==mixer)return;
 const clip=createVRMAnimationClip(motion,vrm);
 gesture=mixer.clipAction(clip);const loopSeconds=Math.min(1200,Math.max(0,Number(event.loop)||0));if(loopSeconds){gesture.setLoop(THREE.LoopRepeat,Infinity);gesture.clampWhenFinished=false;}else{gesture.setLoop(THREE.LoopOnce,1);gesture.clampWhenFinished=true;}
 gesture.reset().setEffectiveWeight(1).play();if(activeAction)gesture.crossFadeFrom(activeAction,.25,false);else gesture.fadeIn(.25);
 activeAction=gesture;gestureEmotion=event.emotion;gestureUntil=performance.now()+(loopSeconds?loopSeconds:Math.min(30,clip.duration/Math.max(.2,Number($('motionSpeed').value))))*1000; // a song gift loops its clip for the whole song
 $('actionStatus').textContent='Đang thực hiện: '+event.name;
 }catch(error){$('actionStatus').textContent='Không chạy được động tác: '+error;}finally{gestureLoading=false;}
}
$('fbxConvert').onchange=async e=>{
 const files=[...e.target.files];if(!files.length)return;$('fbxConvertInfo').textContent='Đang chuyển '+files.length+' file FBX…';
 try{let saved=0,folder='';for(const file of files){const result=await requestSettings('/api/converted-motion?name='+encodeURIComponent(clipName(file.name)),await motionBytes(file),'application/octet-stream');saved++;folder=result.folder;}
  $('fbxConvertInfo').textContent='Đã lưu '+saved+' VRMA vào '+folder+'. Mở “Hành động AI → VRMA” để chọn.';}
 catch(error){$('fbxConvertInfo').textContent=String(error);}finally{e.target.value='';}
};
$('actionSettings').onclick=async()=>{try{const response=await fetch('/api/open-actions',{method:'POST',headers:{'X-Avatar-Token':token}});if(!response.ok)throw Error('Hãy mở Avatar từ ứng dụng');$('actionStatus').textContent='Đã yêu cầu mở cài đặt trong ứng dụng';}catch(error){$('error').textContent=String(error);}};
function frame(){
 if(cameraPreset==='portrait'){camera.position.set(0,height*.88,height*.85);controls.target.set(0,height*.85,0);}
 else {camera.position.set(0,height*.8,height*2.1);controls.target.set(0,height*.55,0);}
 controls.update();
 $('cameraFull').classList.toggle('selected',cameraPreset==='full');$('cameraPortrait').classList.toggle('selected',cameraPreset==='portrait');
 $('cameraFull').setAttribute('aria-pressed',String(cameraPreset==='full'));$('cameraPortrait').setAttribute('aria-pressed',String(cameraPreset==='portrait'));
}
function setCameraPreset(value){cameraPreset=value;persist('camera',value);frame();}
$('cameraFull').onclick=()=>setCameraPreset('full');$('cameraPortrait').onclick=()=>setCameraPreset('portrait');
frame();
function validateContainer(data){
 const view=new DataView(data);if(data.byteLength<20||view.getUint32(0,true)!==0x46546c67)throw Error('Tệp không phải GLB/VRM hợp lệ');
 const n=view.getUint32(12,true);if(n>data.byteLength-20)throw Error('GLB bị lỗi');
 const doc=JSON.parse(new TextDecoder().decode(new Uint8Array(data,20,n)));
 if(!doc.extensions?.VRM&&!doc.extensions?.VRMC_vrm)throw Error('Tệp không có dữ liệu VRM');
 for(const item of [...(doc.buffers||[]),...(doc.images||[])])if(item.uri&&!item.uri.startsWith('data:'))throw Error('Cần VRM đã nhúng texture/buffer, không dùng tệp bên ngoài');
}
async function load(data,name,save=false){
 if(busy)return;busy=true;loading('Đang nạp nhân vật và chất liệu…',.45);$('error').textContent='';$('modelName').textContent='Đang nạp…';let gltf;
 try{
 validateContainer(data);gltf=await loader.parseAsync(data,'');const next=gltf.userData.vrm;loading('Chuẩn bị xương và chuyển động…',.66);
 if(!next)throw Error('Không tìm thấy nhân vật VRM');
 VRMUtils.removeUnnecessaryVertices(gltf.scene);VRMUtils.combineSkeletons(gltf.scene);VRMUtils.rotateVRM0(next);
 next.scene.traverse(obj=>{obj.frustumCulled=false;});
 // Relax the T-pose using normalized humanoid bones (same API for VRM0/VRM1).
 const human=next.humanoid;
 for(const [bone,angle] of [['leftUpperArm',-1.15],['rightUpperArm',1.15]]){const node=human?.getNormalizedBoneNode(bone);if(node)node.rotation.z=angle;}
 const restTracks=[];
 for(const {node} of Object.values(next.humanoid.normalizedHumanBones)){
  if(!node)continue;const q=node.quaternion.toArray(),p=node.position.toArray();
  restTracks.push(new THREE.QuaternionKeyframeTrack(node.uuid+'.quaternion',[0,1],[...q,...q]));
  restTracks.push(new THREE.VectorKeyframeTrack(node.uuid+'.position',[0,1],[...p,...p]));
 }
 baseRestClip=new THREE.AnimationClip('Relaxed baseline',1,restTracks);
 const box=new THREE.Box3().setFromObject(next.scene);height=Math.max(.5,box.max.y-box.min.y);baseY=next.scene.position.y;
 if(vrm){scene.remove(vrm.scene);VRMUtils.deepDispose(vrm.scene);}vrm=next;originalLookAtTarget=vrm.lookAt?.target||null;scene.add(vrm.scene);bindMotions();frame();
 $('empty').hidden=true;$('modelName').textContent=name;
 if(save){const response=await fetch('/api/model',{method:'POST',headers:{'X-Avatar-Token':token,'Content-Type':'application/octet-stream'},body:data});const result=await response.json();if(!response.ok)throw Error('Đã mở, nhưng chưa lưu: '+result.error);}
 }catch(error){if(gltf?.userData.vrm!==vrm&&gltf)VRMUtils.deepDispose(gltf.scene);$('error').textContent=String(error);$('modelName').textContent=vrm?'Đang giữ model hiện tại':'Chưa nạp được model';}
 finally{busy=false;if(initialReady)hideLoading();}
}
async function choose(file){if(!file)return;if(!file.name.toLowerCase().endsWith('.vrm')||file.size>100*1024*1024){$('error').textContent='Chọn tệp .vrm tối đa 100 MB';return;}await load(await file.arrayBuffer(),file.name,true);}
$('file').onchange=e=>choose(e.target.files[0]);
window.addEventListener('dragover',e=>e.preventDefault());window.addEventListener('drop',e=>{e.preventDefault();choose(e.dataTransfer.files[0]);});
$('reset').onclick=()=>setCameraPreset('full');
$('stop').onclick=async()=>{try{const r=await fetch('/api/stop',{method:'POST',headers:{'X-Avatar-Token':token}});if(!r.ok)throw Error('Mở avatar bằng nút trong app để điều khiển');level=0;}catch(e){$('error').textContent=String(e);}};
for(const id of ['gain','idle','grid']){const element=$(id);try{const saved=JSON.parse(localStorage.getItem('linh-vrm-'+id));if(saved!==null){if(element.type==='checkbox')element.checked=saved;else element.value=saved;}}catch{}element.addEventListener('change',()=>localStorage.setItem('linh-vrm-'+id,JSON.stringify(element.type==='checkbox'?element.checked:element.value)));}
async function poll(){try{const response=await fetch('/api/state',{cache:'no-store'});if(!response.ok)throw Error();const state=await response.json();showSpeechComment(state.speech_comment,state.speech_comment_fade);if(state.theme&&document.documentElement.dataset.theme!==state.theme)setTheme(state.theme);interaction.observe(state.phase||'idle',state.phase_seq||0,performance.now()/1000);level=state.audio;lipFrames.push({due:performance.now()+Number($('lipDelay').value),level});if(lipFrames.length>40)lipFrames.shift();connected=true;$('connectionDot').classList.add('online');$('status').textContent=state.status;
 if(lastSequence===null){lastSequence=state.sequence;eventEpoch=state.epoch;}
 if(eventEpoch!==state.epoch){cancelGestures();gestureCache.clear();eventEpoch=state.epoch;}
 for(const event of state.events||[]){if(event.seq>lastSequence){lastSequence=event.seq;cancelGestures();autoEmotion=event.emotion||'neutral';$('emotionText').textContent=autoEmotion;if(event.id)gestureQueue.push(event);}}
if(speechEnd!==null&&speechEnd!==state.speech_end&&lastSequence<=state.speech_end_sequence){cancelGestures();$('actionStatus').textContent='Hết thoại • Thả lỏng';}speechEnd=state.speech_end;$('emotionText').textContent=autoEmotion==='neutral'?baseMood:autoEmotion;
}catch{showSpeechComment(null);level=0;lipLevel=0;lipFrames.length=0;connected=false;interaction.observe('idle',null,performance.now()/1000);$('connectionDot').classList.remove('online');cancelGestures();$('status').textContent='Mất kết nối ứng dụng • Mở lại Avatar 3D từ app';}setTimeout(poll,50);}
const commentCard = $('speechComment');
const commentPosition = $('speechCommentPosition');
const commentPositionKey = 'avatar.speechCommentPosition';
try {
 const saved = localStorage.getItem(commentPositionKey);
 if (['left', 'right', 'bottom'].includes(saved)) commentPosition.value = saved;
} catch {}
commentCard.dataset.position = commentPosition.value;
commentPosition.onchange = () => {
 commentCard.dataset.position = commentPosition.value;
 try { localStorage.setItem(commentPositionKey, commentPosition.value); } catch {}
};
// The bubble shows the comment being answered for the whole spoken turn. It fades out over the
// last 2 s of the turn, and a new comment never replaces it before that fade has finished.
const FADE_MS = 2000;
let visibleComment = '', fadeEnds = 0, pendingTimer = null, wantedComment = '';
function showSpeechComment(rows, fade = false) {
 const signature = rows?.length ? JSON.stringify(rows) : '';
 const now = performance.now();
 if (fade && signature && signature === visibleComment && !commentCard.classList.contains('fading')) {
  commentCard.classList.add('fading');
  fadeEnds = now + FADE_MS;
 }
 if (signature === wantedComment) return;
 wantedComment = signature;
 clearTimeout(pendingTimer);
 if (!signature) {
  if (!commentCard.classList.contains('fading')) fadeEnds = now + 400;
  renderSpeechComment(null, '');
  return;
 }
 const wait = visibleComment ? Math.max(400, fadeEnds - now) : Math.max(0, fadeEnds - now);
 if (visibleComment && !commentCard.classList.contains('fading')) {
  renderSpeechComment(null, '');
  fadeEnds = now + 400;
 }
 if (wait > 0) pendingTimer = setTimeout(() => renderSpeechComment(rows, signature), wait);
 else renderSpeechComment(rows, signature);
}
function renderSpeechComment(rows, signature) {
 commentCard.classList.remove('fading');
 if (!signature) {
  commentCard.classList.remove('visible');
  commentCard.setAttribute('aria-hidden', 'true');
  visibleComment = '';
  return;
 }
 visibleComment = signature;
 {
  commentCard.replaceChildren(...rows.map(row => {
   const item = document.createElement('div');
   const name = document.createElement('strong');
   const message = document.createElement('p');
   name.textContent = row.viewer;
   message.textContent = row.text;
   item.append(name, message);
   return item;
  }));
 }
 void commentCard.offsetWidth;  // restart the entry transition
 commentCard.classList.add('visible');
 commentCard.setAttribute('aria-hidden', 'false');
}
poll();
try{const info=await(await fetch('/api/model-info')).json();if(info.exists){const response=await fetch('/model.vrm');if(response.ok)await load(await response.arrayBuffer(),'Nhân vật đã lưu');}else{const response=await fetch('/models/sample.vrm');await load(await response.arrayBuffer(),'Model mẫu pixiv');}}catch(error){$('error').textContent=String(error);}
loading('Nạp thư viện chuyển động đã lưu…',.82);
try{const prefs=await refreshIdleLibrary();for(const [id,key] of [['idleInterval','idle_interval'],['lipDelay','lip_delay'],['lipGate','lip_gate'],['lipSmoothing','lip_smoothing'],['gain','gain']])$(id).value=prefs[key];$('reactions').checked=prefs.reactions!==false;$('sway').checked=prefs.sway!==false;for(const [id,key,fallback] of [['swayStrength','sway_strength',SWAY_DEFAULTS.strength],['swaySpeed','sway_speed',SWAY_DEFAULTS.speed],['swayIdle','sway_idle',SWAY_DEFAULTS.idle]])$(id).value=prefs[key]??fallback;showSway();idleCycle.interval=Number($('idleInterval').value);idleCycle.reset(performance.now()/1000);}catch(error){$('animationFeedback').textContent=String(error);}
try{const response=await fetch('/api/view-settings');if(response.ok){const preferences=await response.json();setFocus(!liveRequested&&preferences.focusMode===true);setCameraPreset(preferences.camera==='portrait'?'portrait':'full');}}catch{}viewPrefsLoaded=true;
if(liveRequested)location.replace('/control.html'+location.hash);
loading('Hoàn tất không gian của bạn…',.96);
let previous=performance.now(),elapsed=0,nextFrame=0,framesDrawn=0;
renderer.setAnimationLoop(()=>{const now=performance.now();
 // Frame cap: skip a display refresh until the next slot (2 ms early, so 60 Hz gives an even 30).
 if(frameInterval&&!firstPaint){if(now<nextFrame-2)return;nextFrame=nextFrame+frameInterval<now?now+frameInterval:nextFrame+frameInterval;}
 framesDrawn++;
 const dt=Math.min((now-previous)/1000,.1);previous=now;elapsed+=dt;controls.update();grid.visible=$('grid').checked&&!focusMode;
 while(lipFrames.length&&lipFrames[0].due<=now)lipLevel=lipFrames.shift().level;
 if(vrm){
 if(gesture&&now>=gestureUntil){gesture.fadeOut(.3);gesture=null;gestureEmotion=null;$('actionStatus').textContent='Đã hoàn tất động tác';}
 nextGesture();
 const phaseBusy=$('reactions').checked&&['listening','thinking','speaking','working'].includes(interaction.phase);
 const busyMotion=phaseBusy||level>.008||!!gesture||gestureLoading||gestureQueue.length>0;
 const selectedIdle=idleCycle.update(now/1000,busyMotion||!$('motion').checked,Object.keys(actions).filter(key=>key.startsWith('idle:')),finishedIdle);finishedIdle=false;
 idleKey=selectedIdle||'rest';
 restoreSway();
 if(mixer){const action=gesture||($('motion').checked&&level>.008?(actions.talk||actions.rest):(actions[idleKey]||actions.rest));
 if(action){mixer.timeScale=Number($('motionSpeed').value);if(activeAction!==action){action.reset().setEffectiveWeight(1).play();if(activeAction)action.crossFadeFrom(activeAction,.5,false);activeAction=action;}mixer.update(dt);}}
 mouth=THREE.MathUtils.damp(mouth,Math.min(1,Math.max(0,lipLevel-Number($('lipGate').value))*Number($('gain').value)),Number($('lipSmoothing').value),dt);
 applySway(dt);
 const reaction=interaction.sample(now/1000,$('reactions').checked&&!reducedReactionMotion.matches);
 const manager=vrm.expressionManager;
 if(manager){manager.setValue('aa',mouth);const blink=$('idle').checked?Math.max(0,1-Math.abs((elapsed%4.3)-.12)/.10):0;manager.setValue('blink',blink);for(const expression of ['happy','relaxed','sad','angry','surprised']){faceWeights[expression]=THREE.MathUtils.damp(faceWeights[expression]||0,(autoEmotion==='neutral'?baseMood:autoEmotion)===expression ? .6 : (autoEmotion==='neutral'&&baseMood==='neutral'&&reaction.emotion===expression ? reaction.strength : 0),5,dt);manager.setValue(expression,faceWeights[expression]);}}
 vrm.scene.position.y=baseY+($('idle').checked?Math.sin(elapsed*1.6)*height*.003:0);
 const canReact=!gesture&&idleCycle.phase==='rest'&&activeAction===actions.rest;
 const head=vrm.humanoid?.getNormalizedBoneNode('head');
 for(const axis of ['pitch','yaw','roll'])reactionAngles[axis]=THREE.MathUtils.damp(reactionAngles[axis],canReact?reaction[axis]:0,5,dt);
 if(head&&canReact){reactionEuler.set(reactionAngles.pitch,reactionAngles.yaw,reactionAngles.roll);reactionQuaternion.setFromEuler(reactionEuler);head.quaternion.multiply(reactionQuaternion);}
 if(vrm.lookAt){
  if(canReact&&reaction.gaze){gazeTarget.position.copy(camera.position);gazeTarget.position.x+=interaction.pointer.x*height*.14;gazeTarget.position.y+=interaction.pointer.y*height*.10;vrm.lookAt.target=gazeTarget;}
  else vrm.lookAt.target=originalLookAtTarget;
 }
 vrm.update(dt);}
 renderer.render(scene,camera);
 if(firstPaint){firstPaint=false;initialReady=true;hideLoading();wakeControls();}
 if(captureRequested){captureRequested=false;try{renderer.domElement.toBlob(blob=>{
  $('capture').disabled=false;if(!blob){toast('Không lưu được ảnh từ trình duyệt này.');return;}
  const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download='linh-avatar-'+new Date().toISOString().replace(/[:.]/g,'-')+'.png';link.click();setTimeout(()=>URL.revokeObjectURL(url),30000);toast('Đã lưu ảnh nhân vật.');
 },'image/png');}catch{ $('capture').disabled=false;toast('Trình duyệt chưa hỗ trợ lưu ảnh ở chế độ render này.');}}
});
let lastTouch=null,touchDown=null;
function friendlyReaction(){if(!initialReady||!$('reactions').checked||reducedReactionMotion.matches)return;if(interaction.friendly(performance.now()/1000))toast('Mình đang ở đây.');}
renderer.domElement.addEventListener('dblclick',event=>{event.preventDefault();friendlyReaction();});
renderer.domElement.addEventListener('pointermove',event=>interaction.point((event.clientX/innerWidth-.5)*2,-(event.clientY/innerHeight-.5)*2),{passive:true});
renderer.domElement.addEventListener('pointerleave',()=>interaction.point(0,0));
renderer.domElement.addEventListener('pointerdown',event=>{if(event.pointerType==='touch')touchDown={x:event.clientX,y:event.clientY,id:event.pointerId};},{passive:true});
renderer.domElement.addEventListener('pointerup',event=>{if(event.pointerType!=='touch'||!touchDown||touchDown.id!==event.pointerId)return;const smallMove=Math.hypot(event.clientX-touchDown.x,event.clientY-touchDown.y)<12;touchDown=null;if(!smallMove){lastTouch=null;return;}const now=performance.now();if(lastTouch&&now-lastTouch.time<360&&Math.hypot(event.clientX-lastTouch.x,event.clientY-lastTouch.y)<30){friendlyReaction();lastTouch=null;}else lastTouch={time:now,x:event.clientX,y:event.clientY};},{passive:true});
window.addEventListener('resize',()=>{camera.aspect=innerWidth/innerHeight;camera.updateProjectionMatrix();renderer.setSize(innerWidth,innerHeight);});
// Expose minimal diagnostics for automated smoke checks, not runtime control.
window.avatarDiagnostics=()=>({frameCap,pixelRatio:renderer.getPixelRatio(),framesDrawn,loaded:!!vrm,backend:$('backend').textContent,connected,mouth,motion:!!activeAction,gesture:!!gesture,gestureQueue:gestureQueue.length,emotion:autoEmotion==='neutral'?baseMood:autoEmotion,idle:idleKey,rest:idleCycle.phase==='rest',idlePhase:idleCycle.phase,focusMode,menuHidden,camera:cameraPreset,ready:initialReady,phase:interaction.phase,reactions:$('reactions').checked,sway:sway.weight,swayEnabled:sway.settings.enabled,swayRoll:sway.pose().spine?.roll||0,reactionAngles:{...reactionAngles},friendly:$('reactions').checked&&performance.now()/1000-interaction.friendlyAt<1.8});
