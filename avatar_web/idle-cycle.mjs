// An idle is a one-shot separated by a full rest interval, plus blend time.
export class IdleCycle {
 constructor(interval=10,blend=.5){this.interval=interval;this.blend=blend;this.reset(0);this.last=null;}
 reset(now){this.phase='rest';this.key=null;this.due=now+this.blend+this.interval;}
 update(now,busy,keys,finished=false,random=Math.random){
  if(busy){this.reset(now);return null;}
  if(this.phase==='idle'){
   if(finished||!keys.includes(this.key))this.reset(now);
   else return this.key;
  }
  if(keys.length&&now>=this.due){
   const candidates=keys.filter(key=>key!==this.last);
   const choices=candidates.length?candidates:keys;
   this.key=choices[Math.min(choices.length-1,Math.floor(random()*choices.length))];
   this.last=this.key;this.phase='idle';return this.key;
  }
  return null;
 }
}
