import {CafeScene} from './cafe-scene';
import {setExternalAudioMuted} from './audio-player';

const api=window.pet,canvas=document.querySelector('canvas')!,message=document.getElementById('message')!;
let room:CafeScene|undefined,hit='',visible=true;
let gesture:{id:number;x:number;y:number;clientX:number;clientY:number;target:string;dragging:boolean;rotate:boolean;axis:'x'|'y'|'z';yaw:number;pitch:number;roll:number}|undefined;
const fieldKeys={up:false,down:false,left:false,right:false};
function syncFieldKey(code:string,pressed:boolean){
 if(!room?.isFieldManual())return false;
 if(code==='KeyW'||code==='ArrowUp'){fieldKeys.up=pressed;}
 else if(code==='KeyS'||code==='ArrowDown'){fieldKeys.down=pressed;}
 else if(code==='KeyA'||code==='ArrowLeft'){fieldKeys.left=pressed;}
 else if(code==='KeyD'||code==='ArrowRight'){fieldKeys.right=pressed;}
 else return false;
 room.setFieldKeys(fieldKeys);
 return true;
}
window.addEventListener('keydown',e=>{
 if(syncFieldKey(e.code,true)){e.preventDefault();return;}
 if((e.code==='KeyE'||e.code==='Space')&&room?.isFieldManual()){
  e.preventDefault();
  room.triggerFieldInteract();
 }
});
window.addEventListener('keyup',e=>{if(syncFieldKey(e.code,false))e.preventDefault();});
window.addEventListener('blur',()=>{
 fieldKeys.up=fieldKeys.down=fieldKeys.left=fieldKeys.right=false;
 room?.setFieldKeys(fieldKeys);
});
function locate(x:number,y:number){
 if(!room||gesture||!visible)return;
 const found=room.pick(x,y);if(Boolean(found)!==Boolean(hit))api.hit(!!found);hit=found;
}
function finish(click:boolean){
 if(!gesture)return;const last=gesture;gesture=undefined;
 if(canvas.hasPointerCapture(last.id))canvas.releasePointerCapture(last.id);
 if(last.dragging&&!last.rotate)api.drag(false);
 else if(click&&!last.dragging){
  if(room?.isFieldManual())room.fieldClick(last.clientX,last.clientY);
  else room?.replay(last.target);
 }
}
canvas.onpointerdown=e=>{
 if(e.button!==0)return;locate(e.clientX,e.clientY);if(!hit||!room)return;
 const v=room.getView();
 gesture={id:e.pointerId,x:e.screenX,y:e.screenY,clientX:e.clientX,clientY:e.clientY,target:hit,dragging:false,rotate:e.shiftKey||e.ctrlKey||e.altKey,axis:e.altKey?'z':e.ctrlKey?'x':'y',yaw:v.yaw,pitch:v.pitch,roll:v.roll};
 canvas.setPointerCapture(e.pointerId);
};
canvas.onpointermove=e=>{
 if(!gesture){locate(e.clientX,e.clientY);return;}
 const dx=e.screenX-gesture.x,dy=e.screenY-gesture.y;
 if(!gesture.dragging&&Math.hypot(dx,dy)>=4){gesture.dragging=true;if(!gesture.rotate)api.drag(true);}
 if(gesture.rotate&&gesture.dragging&&room){
  const yaw=gesture.axis==='y'?gesture.yaw+dx*.012:gesture.yaw;
  const pitch=gesture.axis==='x'?gesture.pitch+dy*.012:gesture.pitch;
  const roll=gesture.axis==='z'?gesture.roll+dx*.012:gesture.roll;
  room.setView(yaw,pitch,roll);api.rotate(yaw,pitch,roll);
 }
};
canvas.onpointerup=()=>finish(true);canvas.onpointercancel=()=>finish(false);canvas.onlostpointercapture=()=>finish(false);window.onblur=()=>finish(false);
window.oncontextmenu=e=>{e.preventDefault();finish(false);api.menu();};
let wheelTarget=0,wheelRaf=0,wheelResetTimer=0;
canvas.addEventListener('wheel',e=>{
 if(!room||room.settings.wheelPassThrough||!hit)return;
 e.preventDefault();
 if(room.settings.viewportManual){
  const base=wheelTarget||room.settings.size;
  wheelTarget=Math.min(480,Math.max(160,Math.round(base-Math.sign(e.deltaY)*20)));
 }else{
  const base=wheelTarget||innerHeight;
  wheelTarget=Math.min(1000,Math.max(180,Math.round(base-Math.sign(e.deltaY)*24)));
 }
 clearTimeout(wheelResetTimer);
 wheelResetTimer=window.setTimeout(()=>{wheelTarget=0;},160);
 if(!wheelRaf){
  wheelRaf=requestAnimationFrame(()=>{
   wheelRaf=0;
   if(wheelTarget)api.resize(wheelTarget);
  });
 }
},{passive:false});
api.onCafeLayout(layout=>{room?.setLayout(layout);});
api.onCafeView(view=>{room?.setView(view.yaw,view.pitch,view.roll);});
api.onCursor(p=>locate(p.x,p.y));api.onSettings(s=>{if(!room)return;const prev=room.settings;room.settings=s;if(prev.viewportManual!==s.viewportManual||prev.viewportSize!==s.viewportSize||prev.modelScale!==s.modelScale||prev.size!==s.size)room.resize();});
api.onOtherAudio(muted=>{setExternalAudioMuted(muted);});
api.onVisibility(v=>{visible=v;room?.pause(!v);if(!v)finish(false);});
async function start(){
 const {layout,view,catalog,settings,otherAudioMuted}=await api.cafeInit();setExternalAudioMuted(otherAudioMuted===true);room=new CafeScene(canvas,api,settings,catalog,false,()=>{
  const failures=room?.diagnostics().units.filter(u=>u.warning).map(u=>u.warning)||[];
  message.textContent=failures.join('\n');message.hidden=!failures.length;
 },(actor,clip)=>api.cafeAudio(actor,clip));
 room.setView(view.yaw,view.pitch,view.roll);room.setLayout(layout);room.pause(!visible);message.hidden=true;api.hit(false);api.activity('idle');
 Object.defineProperty(window,'petDiagnostics',{configurable:true,get:()=>({...room?.diagnostics(),hit})});
}
void start().catch(e=>{message.textContent=String(e);message.hidden=false;api.report(String(e));});
window.addEventListener('pagehide',()=>{room?.dispose();});
