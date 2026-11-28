// Small deterministic cues layered over the relaxed pose; never trigger tools/VRMA.
export const PHASES=['idle','listening','thinking','speaking','working','success','error'];
const clamp=(value,limit)=>Math.max(-limit,Math.min(limit,value));
export class InteractionState {
 constructor(){this.phase='idle';this.sequence=null;this.since=0;this.friendlyAt=-Infinity;this.pointer={x:0,y:0};}
 observe(phase,sequence,now){
  const next=PHASES.includes(phase)?phase:'idle';
  if(next!==this.phase||sequence!==this.sequence){this.phase=next;this.sequence=sequence;this.since=now;}
 }
 point(x,y){this.pointer={x:clamp(x,1),y:clamp(y,1)};}
 friendly(now){if(now-this.friendlyAt<2)return false;this.friendlyAt=now;return true;}
 sample(now,enabled=true){
  if(!enabled)return {pitch:0,yaw:0,roll:0,emotion:null,strength:0,gaze:false};
  const age=Math.max(0,now-this.since),greeting=Math.max(0,1-(now-this.friendlyAt)/1.8);
  let pitch=0,yaw=this.pointer.x*.085,roll=0,emotion=null,strength=0;
  if(this.phase==='listening'){pitch=.035+.025*Math.sin(age*2);roll=this.pointer.x*.018;}
  else if(this.phase==='thinking'){yaw=-.08+Math.sin(age*.65)*.025;pitch=-.035;roll=.045;}
  else if(this.phase==='speaking'){pitch=Math.sin(age*2.3)*.025;}
  else if(this.phase==='working'){pitch=-.025;roll=.018;}
  else if(this.phase==='success'&&age<1.8){pitch=Math.sin(age*8)*.06*Math.exp(-age*1.7);emotion='happy';strength=.24*Math.max(0,1-age/1.8);}
  else if(this.phase==='error'&&age<2){roll=.055*Math.max(0,1-age/2);emotion='sad';strength=.12*Math.max(0,1-age/2);}
  if(greeting>0){pitch+=Math.sin((now-this.friendlyAt)*7)*.045*greeting;emotion='happy';strength=Math.max(strength,.3*greeting);}
  return {pitch:clamp(pitch,.14),yaw:clamp(yaw,.16),roll:clamp(roll,.1),emotion,strength,gaze:true};
 }
}
