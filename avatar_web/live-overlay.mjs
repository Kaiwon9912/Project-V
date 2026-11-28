import {createSongStrip} from './song-strip.mjs';
import {createLeaderboard} from './leaderboard.mjs';
const songStrip=createSongStrip();
document.body.append(songStrip.element);
const topViewers=createLeaderboard();
document.body.append(topViewers.element);
const gamePanel=document.getElementById('overlayGame');
const board=document.getElementById('overlayBoard');
const score=document.getElementById('overlayScore');
const vote=document.getElementById('overlayVote');
const subtitle=document.getElementById('overlaySubtitle');
const directions={UP:'U ↑',DOWN:'D ↓',LEFT:'L ←',RIGHT:'R →'};
let boardKey='';

function render(text,game){
 const spoken=typeof text==='string'?text:'';
 if(subtitle.textContent!==spoken)subtitle.textContent=spoken;
 subtitle.hidden=!spoken;
 const active=Array.isArray(game?.board)&&game.board.length===4&&['running','paused','finished'].includes(game.status);
 gamePanel.hidden=!active;
 if(!active)return;
 const key=JSON.stringify(game.board);
 if(key!==boardKey){
  boardKey=key;
  board.replaceChildren(...game.board.flat().map(tile=>{
   const cell=document.createElement('span');
   cell.dataset.tile=tile;
   cell.textContent=tile||'';
   return cell;
  }));
 }
 score.textContent=`Điểm ${game.score}`+(game.status==='finished'?' · Kết thúc':game.status==='paused'?' · Tạm dừng':'');
 vote.hidden=!game.vote;
 if(game.vote){
  const tally=game.vote.tally||{};
  const options=(game.legal_actions||Object.keys(tally)).map(move=>`${directions[move]} ${tally[move]??0}`);
  const remaining=Math.max(0,Math.ceil(game.vote.remaining_s||0));
  vote.textContent=`Bình chọn · ${remaining}s · ${options.join(' · ')}`;
 }
}

async function poll(){
 try{
  const response=await fetch('/api/live/overlay',{cache:'no-store',signal:AbortSignal.timeout(1200)});
  if(!response.ok)throw Error('Overlay unavailable');
  const {subtitle:text,game,songs,leaderboard}=await response.json();
  render(text,game);
  songStrip.render(songs);
  topViewers.render(leaderboard);
 }catch{
  render('',null);
  songStrip.render(null);
  topViewers.render(null);
 }
 setTimeout(poll,150);
}
poll();
