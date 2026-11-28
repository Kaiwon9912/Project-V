import assert from 'node:assert/strict';
import {InteractionState} from './avatar_web/interaction-state.mjs';
const state=new InteractionState();
state.observe('thinking',1,10);
const first=state.sample(11);assert.ok(first.roll>0);assert.ok(first.yaw<0);
state.observe('thinking',1,12);assert.equal(state.since,10,'polling cannot restart phase animation');
state.observe('success',2,20);assert.ok(state.sample(20.2).strength>0);assert.equal(state.sample(25).strength,0,'success cue fades away');
state.point(100,-100);const aimed=state.sample(25);assert.ok(Math.abs(aimed.yaw)<=.16);assert.deepEqual(state.pointer,{x:1,y:-1});
assert.equal(state.friendly(30),true);assert.equal(state.friendly(30.5),false);assert.ok(state.sample(30.5).strength>0);assert.equal(state.sample(34).strength,0);
assert.deepEqual(state.sample(30.5,false),{pitch:0,yaw:0,roll:0,emotion:null,strength:0,gaze:false});
state.observe('not-supported',3,40);assert.equal(state.phase,'idle');
for(const phase of ['idle','listening','thinking','speaking','working','success','error']){
 state.observe(phase,phase,50);for(let age=0;age<10;age+=.1){const sample=state.sample(50+age);assert.ok(Math.abs(sample.pitch)<=.14&&Math.abs(sample.yaw)<=.16&&Math.abs(sample.roll)<=.1);}
}
console.log('Interaction cue phases, bounds, cooldown, fade and opt-out passed');
