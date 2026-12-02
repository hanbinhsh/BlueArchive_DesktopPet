import {CafeScene} from './cafe-scene';
import {cafeItem,newCafe,cell,type CafeItem,type CafeLayout} from './cafe-layout';
import {cafePresets,buildPresetLayout,matchingCafeVisitors} from './cafe-presets';
import {getFieldStage,hasTallBuildingView} from './field-stages';
import {bondRankFromPats,evaluateCafeComfort} from './cafe-comfort';
import {applyInviteToRoster,currentVisitSlot,formatCountdown,INVITE_COOLDOWN_MS,rollVisitRoster} from './cafe-visit';
import {formatVirtualClock,resolveCafeDaylight} from './ba-lighting';
import {CafeHoverPreview} from './cafe-preview';
import {filterFurnitureCatalog,type FurnitureFilters} from './catalog';
import type {CafeTimeMode,PanelState,FurnitureCatalogItem} from './shared';

const node=<T extends HTMLElement=HTMLElement>(suffix:string)=>document.getElementById('cafe'+suffix) as T;
const input=(k:string)=>node<HTMLInputElement>(k);
const select=(k:string)=>node<HTMLSelectElement>(k);
let state:PanelState, draft:CafeLayout, baseline='', selected='', scene:CafeScene|undefined, hoverPreview:CafeHoverPreview|undefined;
let past:CafeLayout[]=[], future:CafeLayout[]=[];
let command:(name:string,value?:unknown)=>Promise<boolean>;
const page=()=>document.getElementById('page-cafe')!;
const current=()=>draft.items.find(i=>i.id===selected);
const base=(id:string)=>state.furnitureCatalog.find(i=>i.id===id);
const saved=()=>state.cafes?.layouts||[];
const dirty=()=>!!draft&&JSON.stringify(draft)!==baseline;
let seenLayouts='', seenVisitors='', libraryKey='', livePreview=false, liveTimer:number|undefined, viewTimer:number|undefined, lastViewKey='', draftWasSaved=false;
const pendingSettings:{patch:Partial<PanelState['settings']>;until:number}={patch:{},until:0};
function markPendingSetting<K extends keyof PanelState['settings']>(key:K,val:PanelState['settings'][K]){
 pendingSettings.patch[key]=val;
 pendingSettings.until=Date.now()+2500;
}
function mergePendingSettings(incoming:PanelState['settings']):PanelState['settings']{
 const keys=Object.keys(pendingSettings.patch) as Array<keyof PanelState['settings']>;
 if(!keys.length)return incoming;
 if(Date.now()>=pendingSettings.until){pendingSettings.patch={};return incoming;}
 const merged={...incoming};
 for(const k of keys){
  const expected=pendingSettings.patch[k];
  if(incoming[k]===expected)delete pendingSettings.patch[k];
  else (merged as Record<string,unknown>)[k]=expected;
 }
 return merged;
}
let drag:{id:number;x:number;y:number;before:CafeLayout;start:{x:number;y:number;z:number};moved:boolean}|undefined;
let orbit:{id:number;x:number;y:number;axis:'orbit'|'x'|'y'|'z';yaw:number;pitch:number;roll:number}|undefined;
function pushLive(immediate=false){
 if(!livePreview||!draft)return;
 clearTimeout(liveTimer);
 const send=()=>{liveTimer=undefined;if(livePreview&&draft)void command('cafe-preview',structuredClone(draft));};
 if(immediate)send();else liveTimer=window.setTimeout(send,60);
}
function pushView(immediate=false){
 if(!scene||!livePreview)return;
 clearTimeout(viewTimer);
 const send=()=>{viewTimer=undefined;if(!scene||!livePreview)return;const v=scene.getView();lastViewKey=JSON.stringify(v);void command('cafe-view',v);};
 if(immediate)send();else viewTimer=window.setTimeout(send,50);
}
function stopLive(){
 clearTimeout(liveTimer);liveTimer=undefined;clearTimeout(viewTimer);viewTimer=undefined;
 if(!livePreview)return;
 livePreview=false;input('Live').checked=false;
 void command('cafe-preview',null);
}
function start(layout:CafeLayout){
 draft=structuredClone(layout);baseline=JSON.stringify(draft);draftWasSaved=saved().some(l=>l.id===draft.id);selected='';past=[];future=[];seenLayouts='';draw();
}
function savePoint(before:CafeLayout){past.push(before);if(past.length>80)past.shift();future=[];}
function edit(fn:()=>void){
 const before=structuredClone(draft);fn();if(JSON.stringify(draft)!==JSON.stringify(before))savePoint(before);draw();
}
function status(){
 node('Saved').textContent=dirty()?'有未保存修改':saved().some(l=>l.id===draft.id)?'已保存':'新布局';
 node<HTMLButtonElement>('Undo').disabled=!past.length;node<HTMLButtonElement>('Redo').disabled=!future.length;
 window.panel.dirty(dirty());
}
function notice(){node('Warnings').textContent=scene?.warnings().join('\n')||'';}
function updateList(){
 const list=saved().map(l=>[l.id,l.name]);if(!list.some(([id])=>id===draft.id))list.push([draft.id,draft.name]);
 const key=JSON.stringify(list);if(key!==seenLayouts){seenLayouts=key;select('Layouts').replaceChildren(...list.map(([id,name])=>new Option(name,id)));}
 select('Layouts').value=draft.id;node('Back').hidden=!state.cafes?.active;
 node<HTMLButtonElement>('Delete').disabled=!saved().some(l=>l.id===draft.id);
}
function library(){
 const query=input('Search').value,occupancy=select('Filter').value as FurnitureFilters['occupancy'];
 const key=JSON.stringify([query,occupancy,state.furnitureCatalog.length]);if(key===libraryKey)return;libraryKey=key;
 const entries=filterFurnitureCatalog(state.furnitureCatalog,{query,occupancy}).filter(v=>v.category!=='Interiors'&&v.category!=='Special');
 const root=node('Library'),groups=new Map<string,FurnitureCatalogItem[]>();root.replaceChildren();
 for(const item of entries){const name=item.set?.name||item.subCategoryLabel;const group=groups.get(name)||[];group.push(item);groups.set(name,group);}
 for(const [name,items] of groups){
  const group=document.createElement('details'),heading=document.createElement('summary');heading.textContent=name+' · '+items.length;group.append(heading);
  const fill=()=>{if(group.childElementCount>1||!group.open)return;
   for(const item of items){const b=document.createElement('button');b.type='button';b.textContent=item.name;b.dataset.addFurniture=item.id;
    b.onpointerenter=()=>hoverPreview?.showFurniture(item,b);
    b.onpointerleave=()=>hoverPreview?.hide();
    b.onfocus=()=>hoverPreview?.showFurniture(item,b);
    b.onblur=()=>hoverPreview?.hide();
    b.onclick=()=>edit(()=>{
     const added=cafeItem(item);draft.items.push(added);selected=added.id;
    });group.append(b);}
  };
  group.ontoggle=fill;group.open=!!query;fill();root.append(group);
 }
 if(!entries.length)root.textContent='没有匹配的家具';
}
function inspector(){
 const item=current();node('Inspector').hidden=!item;const hint=document.getElementById('cafeSelectHint');if(hint)hint.hidden=!!item;
 select('Items').replaceChildren(new Option('选择家具',''),...draft.items.map((i,index)=>new Option((index+1)+' · '+(base(i.base)?.name||i.base),i.id)));
 select('Items').value=selected;if(!item)return;
 const entry=base(item.base),variants=select('Variant');variants.replaceChildren();
 for(const e of entry?.emptyVariants||[])variants.add(new Option(e.label,'e:'+e.id));
 for(const v of entry?.variants||[]){const p=v.participants.find(p=>p.characterId===item.actor&&p.furnitureId===item.interaction)||v.participants[0];variants.add(new Option(v.label,'a:'+p.characterId+':'+p.furnitureId));}
 variants.value=item.actor?'a:'+item.actor+':'+item.interaction:'e:'+item.empty;
 if(!variants.value){variants.add(new Option('资源缺失','missing'));variants.value='missing';}
 select('Mount').value=item.mount;
 for(const [field,k] of [['X','x'],['Z','z'],['Height','height'],['Yaw','yaw']] as const)input(field).value=String(+item[k].toFixed(3));
 input('X').disabled=false;input('Z').disabled=false;
 const xText=document.getElementById('cafeXText'),zText=document.getElementById('cafeZText');
 if(xText)xText.textContent=item.mount==='left'?'贴墙偏移（格）':item.mount==='right'?'沿墙位置（格）':'横向（格）';
 if(zText)zText.textContent=item.mount==='right'?'贴墙偏移（格）':item.mount==='left'?'沿墙位置（格）':'纵向（格）';
}
function syncVisitorLibrarySelection(){
 const lib=node('VisitorLibrary');if(!lib||!draft)return;
 const invited=new Set(draft.visitors||[]);
 for(const btn of lib.querySelectorAll<HTMLButtonElement>('button[data-visitor-pick]')){
  const id=btn.dataset.visitorPick||'';
  btn.setAttribute('aria-pressed',invited.has(id)?'true':'false');
 }
}
function renderVisitorLibrary(allMatching:Set<string>){
 const lib=node('VisitorLibrary');if(!lib||!draft||!state)return;
 const query=input('VisitorSearch').value.trim().toLowerCase();
 const filter=select('VisitorFilter').value;
 const sdChars=state.characters.filter(c=>c.modelKind!=='other').sort((a,b)=>a.name.localeCompare(b.name,'zh-CN'));
 const invited=new Set(draft.visitors||[]);
 const key=JSON.stringify([query,filter,sdChars.length,[...allMatching].sort(),filter==='selected'?[...invited].sort():[]]);
 if(key===seenVisitors){syncVisitorLibrarySelection();return;}
 seenVisitors=key;
 const matchesQuery=(c:PanelState['characters'][number])=>{
  if(!query)return true;
  const hay=[c.name,c.id,c.school||'',c.club||'',...(c.aliases||[]),...(c.tags||[])].join(' ').toLowerCase();
  return hay.includes(query);
 };
 const filtered=sdChars.filter(c=>{
  if(!matchesQuery(c))return false;
  if(filter==='interactive'&&!allMatching.has(c.id))return false;
  if(filter==='selected'&&!invited.has(c.id))return false;
  return true;
 });
 lib.replaceChildren();
 if(!filtered.length){
  const empty=document.createElement('p');empty.className='cafe-hint';empty.textContent='没有匹配的学生';
  lib.append(empty);
  return;
 }
 const bonds=state.cafes?.bonds||{};
 const makeGroup=(title:string,chars:PanelState['characters'],openByDefault:boolean)=>{
  const group=document.createElement('details'),heading=document.createElement('summary');
  heading.textContent=`${title} · ${chars.length}`;
  group.append(heading);
  const fill=()=>{
   if(group.childElementCount>1||!group.open)return;
   const grid=document.createElement('div');grid.className='cafe-visitor-grid';
   for(const ch of chars){
    const b=document.createElement('button');b.type='button';b.className='cafe-visitor-btn';
    b.dataset.visitorPick=ch.id;
    b.setAttribute('aria-pressed',invited.has(ch.id)?'true':'false');
    const label=document.createElement('span');label.textContent=ch.name;b.append(label);
    if(allMatching.has(ch.id)){const badge=document.createElement('small');badge.textContent='互动';b.append(badge);}
    b.onpointerenter=()=>hoverPreview?.showCharacter(ch,b,bonds[ch.id]||0);
    b.onpointerleave=()=>hoverPreview?.hide();
    b.onfocus=()=>hoverPreview?.showCharacter(ch,b,bonds[ch.id]||0);
    b.onblur=()=>hoverPreview?.hide();
    b.onclick=()=>{
     const schedule=draft.visitSchedule||'manual';
     const unlimited=!!state.settings.cafeUnlimitedVisitors;
     if(schedule==='auto'){
      const comfort=evaluateCafeComfort(draft,state.furnitureCatalog);
      const cap=unlimited?200:Math.min(8,Math.max(comfort.visitorSlots,(draft.visitors||[]).length));
      const next=applyInviteToRoster(draft.visitors||[],ch.id,state.characters,allMatching,cap);
      const slot=currentVisitSlot();
      const prev=state.cafes?.visitStates?.[draft.id];
      const rollNonce=prev?.slotKey===slot.slotKey?(prev.rollNonce||0):0;
      const invitedAt=Date.now();
      edit(()=>{draft.visitors=next;});
      void command('cafe-visit-state',{layoutId:draft.id,slotKey:slot.slotKey,rollNonce,roster:next,invitedActor:ch.id,invitedAt});
      window.setTimeout(()=>scene?.welcomeVisitor(ch.id),450);
     }else{
      edit(()=>{
       const list=draft.visitors?[...draft.visitors]:[];
       const idx=list.indexOf(ch.id);
       if(idx>=0)list.splice(idx,1);
       else if(unlimited||list.length<8)list.push(ch.id);
       draft.visitors=list;
      });
     }
    };
    grid.append(b);
   }
   group.append(grid);
  };
  group.ontoggle=fill;
  group.open=openByDefault||!!query||!!filter;
  fill();
  lib.append(group);
 };
 if(filter!=='selected'){
  const interactiveChars=filtered.filter(c=>allMatching.has(c.id));
  if(interactiveChars.length)makeGroup('房间可互动学生',interactiveChars,true);
 }
 if(filter!=='interactive'){
  const bySchool=new Map<string,PanelState['characters']>();
  for(const ch of filtered){
   const school=ch.school||'其他';
   const arr=bySchool.get(school)||[];arr.push(ch);bySchool.set(school,arr);
  }
  const sortedSchools=[...bySchool.keys()].sort((a,b)=>a==='其他'?1:b==='其他'?-1:a.localeCompare(b,'zh-CN'));
  for(const school of sortedSchools){
   makeGroup(school,bySchool.get(school)!,filter==='selected');
  }
 }
}
function renderComfort(){
 if(!draft||!state)return;
 const summary=evaluateCafeComfort(draft,state.furnitureCatalog);
 node('RankBadge').textContent=summary.nextRank?`Rank ${summary.rank.rank}`:`Rank ${summary.rank.rank} MAX`;
 node('ComfortVal').textContent=`舒适度 ${summary.totalComfort.toLocaleString('zh-CN')}`;
 node('ComfortVal').title=summary.setBonus>0
  ?`家具基础 ${summary.baseComfort} + 套装加成 ${summary.setBonus}（共 ${summary.itemCount} 件）`
  :`家具基础 ${summary.baseComfort}（共 ${summary.itemCount} 件，凑齐同系列 ≥3 件可获套装加成）`;
 node('ComfortSlots').textContent=`来访上限 ${summary.visitorSlots} 位`;
 node('ComfortYield').textContent=summary.nextRank
  ?`距 Rank ${summary.nextRank.rank} 还差 ${(summary.nextRank.minComfort-summary.totalComfort).toLocaleString('zh-CN')} · ${summary.rank.apPerHour.toFixed(1)} AP/h`
  :`已达最高等级 · ${summary.rank.apPerHour.toFixed(1)} AP/h · ${summary.rank.creditsPerHour.toLocaleString('zh-CN')} 信用点/h`;
 node('ComfortFill').style.width=summary.progressPct+'%';
 const setsRoot=node('ComfortSets');setsRoot.replaceChildren();
 for(const s of summary.activeSets.slice(0,5)){
  const pill=document.createElement('span');
  pill.className='cafe-set-pill'+(s.bonus>0?' active':'');
  pill.textContent=s.bonus>0?`${s.name} ${s.uniqueCount}/${s.totalCount} (+${s.bonus})`:`${s.name} ${s.uniqueCount}/${s.totalCount}`;
  setsRoot.append(pill);
 }
}
function rollAutoShift(forceReroll:boolean){
 if(!draft||!state)return;
 const comfort=evaluateCafeComfort(draft,state.furnitureCatalog);
 const slot=currentVisitSlot();
 const prev=state.cafes?.visitStates?.[draft.id];
 const sameSlot=!!prev&&prev.slotKey===slot.slotKey;
 const rollNonce=forceReroll?(sameSlot?(prev!.rollNonce||0)+1:1):(sameSlot?(prev!.rollNonce||0):0);
 if(!forceReroll&&sameSlot&&prev!.roster.length){
  draft.visitors=[...prev!.roster];
  return;
 }
 const roster=rollVisitRoster({
  layout:draft,
  catalog:state.furnitureCatalog,
  characters:state.characters,
  capacity:comfort.visitorSlots,
  seedKey:`${slot.slotKey}:${draft.id}:${rollNonce}`,
  invitedActor:forceReroll?undefined:(sameSlot?prev?.invitedActor:undefined),
 });
 draft.visitors=roster;
 void command('cafe-visit-state',{
  layoutId:draft.id,
  slotKey:slot.slotKey,
  rollNonce,
  roster,
  ...(forceReroll?{}:sameSlot&&prev?.invitedActor?{invitedActor:prev.invitedActor,invitedAt:prev.invitedAt}:{}),
 });
}
function renderVisitors(){
 if(!draft||!state)return;
 const isVisit=(draft.mode||'fixed')==='visit';
 const modeNote=document.getElementById('cafeVisitorModeNote');
 if(modeNote)modeNote.hidden=isVisit;
 const schedule=draft.visitSchedule||'manual';
 const unlimited=!!state.settings.cafeUnlimitedVisitors;
 select('VisitSchedule').value=schedule;
 input('UnlimitedVisitors').checked=unlimited;
 const comfort=evaluateCafeComfort(draft,state.furnitureCatalog);
 const slot=currentVisitSlot();
 const visitState=state.cafes?.visitStates?.[draft.id];
 const shiftInfo=document.getElementById('cafeShiftInfo');
 if(shiftInfo){
  const remain=formatCountdown(slot.nextRefreshAt-Date.now());
  shiftInfo.textContent=schedule==='auto'
   ?`${slot.shiftLabel} · 下次自动换班：${slot.nextRefreshLabel}（约 ${remain} 后）· ${unlimited?'已取消人数上限':`舒适度上限 ${comfort.visitorSlots} 位`}`
   :`固定名单模式 · 当前房间舒适度 Rank ${comfort.rank.rank}（${unlimited?'已取消人数上限':`自动来访上限 ${comfort.visitorSlots} 位`}）`;
 }
 const inviteInfo=document.getElementById('cafeInviteInfo');
 if(inviteInfo){
  if(schedule==='auto'&&visitState?.invitedActor){
   const invChar=state.characters.find(c=>c.id===visitState.invitedActor);
   const cdLeft=visitState.invitedAt?(visitState.invitedAt+INVITE_COOLDOWN_MS-Date.now()):0;
   inviteInfo.textContent=`邀请券：${invChar?.name||visitState.invitedActor}`+(cdLeft>0?`（原版冷却约 ${formatCountdown(cdLeft)}，桌宠可随时重邀）`:'（可随时邀请）');
  }else if(schedule==='auto'){
   inviteInfo.textContent='邀请券：可用（点击下方任意学生立刻请她来访）';
  }else{
   inviteInfo.textContent='';
  }
 }
 const refreshBtn=node<HTMLButtonElement>('RefreshVisitBtn');
 if(refreshBtn)refreshBtn.hidden=schedule!=='auto';
 const hint=document.getElementById('cafeVisitorHint');
 if(hint){
  hint.textContent=schedule==='auto'
   ?`当前为原版定时来访模式（04:00 / 16:00 自动换班）：点击下方任意学生即使用邀请券立刻请她来访${unlimited?'（已取消上限，直接追加来访）':'，同角色不同换装不会同时出现'}。`
   :`当前为固定名单模式：未添加学生时房间保持无人；可点击「添加互动学生」或在下方列表悬停预览、点击加入／移出（${unlimited?'已取消上限，人数过多可能增加显卡占用':'最多 8 位'}）。`;
 }
 const speed=state.settings.cafeWalkSpeed??1;
 input('WalkSpeed').value=String(speed);
 node('WalkSpeedVal').textContent=speed.toFixed(1)+'×';
 const stageSpec=getFieldStage(draft.fieldStage);
 const autoExpandWrap=document.getElementById('cafeAutoExpandViewWrap');
 if(autoExpandWrap)autoExpandWrap.hidden=!hasTallBuildingView(stageSpec);
 input('AutoExpandView').checked=state.settings.cafeAutoExpandView!==false;
 const rawWrap=document.getElementById('cafeShowRawStageWrap');
 if(rawWrap){
  rawWrap.hidden=!stageSpec?.rawModel;
  rawWrap.title=stageSpec?.rawDescription||'恢复官方原版未裁切／未删墙的原始场景';
 }
 const rawChk=document.getElementById('cafeShowRawStage') as HTMLInputElement|null;
 if(rawChk)rawChk.checked=!!state.settings.cafeShowRawStage;
 const allMatchingList=matchingCafeVisitors(draft.items,state.furnitureCatalog,Infinity);
 const allMatchingSet=new Set(allMatchingList);
 const autoBtn=node<HTMLButtonElement>('AutoVisitorsBtn');
 if(autoBtn){
  const addCount=unlimited?allMatchingList.length:Math.min(8,allMatchingList.length);
  autoBtn.disabled=!allMatchingList.length;
  autoBtn.title=allMatchingList.length
   ?`将当前房间内有互动家具的学生（共 ${allMatchingList.length} 位${unlimited?'，全部加入':`，最多加入 ${addCount} 位`}）加入来访名单`
   :'当前房间内暂无带角色互动的家具（可从下方列表手动添加任意学生）';
 }
 const visitors=draft.visitors||[];
 const clearBtn=node<HTMLButtonElement>('ClearVisitorsBtn');
 if(clearBtn)clearBtn.disabled=!visitors.length;
 const countEl=document.getElementById('cafeVisitorCount');
 const cap=schedule==='auto'?comfort.visitorSlots:8;
 if(countEl){
  countEl.textContent=unlimited
   ?(schedule==='auto'?`本班来访 ${visitors.length} 位（无上限）`:`已选 ${visitors.length} 位（无上限）`)
   :(schedule==='auto'?`本班来访 ${visitors.length} / ${cap}`:`已选 ${visitors.length} / 8`);
 }
 const list=node('VisitorList');list.replaceChildren();
 const bonds=state.cafes?.bonds||{};
 if(!visitors.length){
  const empty=document.createElement('span');empty.className='cafe-visitor-chip';empty.textContent='未添加学生（房间当前无人，可点击「添加互动学生」或从下方列表添加）';
  list.append(empty);
 }else{
  const byChar=new Map(state.characters.map(c=>[c.id,c]));
  for(const id of visitors){
   const ch=byChar.get(id);
   const chip=document.createElement('span');chip.className='cafe-visitor-chip';chip.dataset.visitorId=id;
   if(ch){
    chip.onpointerenter=()=>hoverPreview?.showCharacter(ch,chip,bonds[id]||0);
    chip.onpointerleave=()=>hoverPreview?.hide();
   }
   const name=document.createElement('span');name.textContent=ch?.name||id;
   const rank=bondRankFromPats(bonds[id]||0);
   const bond=document.createElement('span');bond.className='bond';bond.textContent=`Lv.${rank.level} ♥${bonds[id]||0}`;
   const rm=document.createElement('button');rm.type='button';rm.textContent='×';rm.title='移出来访名单';
   rm.onclick=()=>{hoverPreview?.hide();edit(()=>{draft.visitors=(draft.visitors||[]).filter(v=>v!==id);});};
   chip.append(name);
   if(schedule==='auto'&&visitState?.invitedActor===id){
    const tag=document.createElement('span');tag.className='invite-tag';tag.textContent='邀';tag.title='通过邀请券来访';
    chip.append(tag);
   }
   chip.append(bond,rm);list.append(chip);
  }
 }
 renderVisitorLibrary(allMatchingSet);
}
function ensurePresets(){
 const presetSel=select('Preset');if(!presetSel)return;
 const official=cafePresets.filter(p=>p.official);
 if(presetSel.options.length!==official.length){
  const prev=presetSel.value;
  presetSel.replaceChildren(...official.map(p=>new Option(p.name,p.id)));
  if(prev&&official.some(p=>p.id===prev))presetSel.value=prev;
 }
 if(presetSel.options.length&&(presetSel.selectedIndex<0||!presetSel.value)){
  presetSel.selectedIndex=0;
 }
}
let lightClockTimer:number|undefined;
function stopLightClock(){if(lightClockTimer!==undefined){clearInterval(lightClockTimer);lightClockTimer=undefined;}}
function renderLighting(){
 if(!state)return;
 const s=state.settings;
 const lit=s.lighting!==false,sh=s.shadows!==false,useColor=s.cafeLightColor!==false;
 const mode=s.cafeTimeMode||'auto';
 const mins=s.cafeCycleMinutes??20;
 const now=new Date();
 const dl=resolveCafeDaylight(s,now);
 const clock=formatVirtualClock(dl.virtualHour);
 if(select('TimeMode').value!==mode)select('TimeMode').value=mode;
 node('CycleMinutesWrap').hidden=mode!=='cycle-custom';
 if(document.activeElement!==input('CycleMinutes'))input('CycleMinutes').value=String(mins);
 const cycleLabels:Partial<Record<CafeTimeMode,string>>={
  auto:'24h 同步',
  'cycle-1h':'1h 循环',
  'cycle-20m':'20m 循环',
  'cycle-2m':'2m 快览',
  'cycle-custom':`自定义 ${mins}m 循环`,
 };
 const cycleTag=cycleLabels[mode];
 node('TimeStatus').textContent=mode==='off'
  ?'昼夜已关闭（原版白天）'
  :mode==='manual'
   ?'手动角度'
   :cycleTag
    ?`${cycleTag} · ${dl.label} ${clock}`
    :`已锁定 · ${dl.label}`;
 const az=mode==='manual'?Math.round(s.lightAzimuth??24):dl.azimuth;
 const el=mode==='manual'?Math.round(s.lightElevation??59):dl.elevation;
 const op=Math.round(s.shadowOpacity??24);
 input('Lighting').checked=lit;
 input('Shadows').checked=sh;
 input('LightColor').checked=useColor;
 input('LightColor').disabled=!lit;
 if(document.activeElement!==input('LightAzimuth')){input('LightAzimuth').value=String(az);node('LightAzimuthVal').textContent=az+'°';}
 if(document.activeElement!==input('LightElevation')){input('LightElevation').value=String(el);node('LightElevationVal').textContent=el+'°';}
 if(document.activeElement!==input('ShadowOpacity')){input('ShadowOpacity').value=String(op);node('ShadowOpacityVal').textContent=op+'%';}
 input('LightAzimuth').disabled=!lit&&!sh;
 input('LightElevation').disabled=!lit&&!sh;
 input('ShadowOpacity').disabled=!sh;
 if(cycleTag&&!page().hidden){
  if(lightClockTimer===undefined)lightClockTimer=window.setInterval(()=>{if(!page().hidden)renderLighting();else stopLightClock();},1000);
 }else{
  stopLightClock();
 }
}
function draw(){
 ensurePresets();
 if(!scene||!draft)return;
 const isField=!!draft.fieldStage;
 const fieldBar=document.getElementById('cafeFieldBar');
 if(fieldBar)fieldBar.hidden=!isField;
 if(isField){
  const fc=select('FieldControl');
  if(fc)fc.value=draft.fieldControl||'auto';
  const fhint=document.getElementById('cafeFieldHint');
  if(fhint){
   const isHinaBed=draft.fieldStage==='field_833_zone01_stage';
   fhint.textContent=(draft.fieldControl||'auto')==='manual'
    ?(isHinaBed?'左键点地走动 · WASD/方向键移动 · 点床/沙发/书桌或按 E 互动 · 右键旋转视角':'左键点地走动 · WASD/方向键移动 · 点击场景设施或按 E 互动 · 右键旋转视角')
    :(isHinaBed?'自动巡游模式：日奈会自主漫步、去窗边沙发小憩、上床休息或查看书桌/梳妆镜':'自动巡游模式：学生会自主漫步并前往场景家具与设施互动');
  }
 }
 input('Name').value=draft.name;input('Width').value=String(draft.width);input('Depth').value=String(draft.depth);input('Snap').checked=draft.snap;
 input('Width').disabled=isField;input('Depth').disabled=isField;
 input('Live').checked=livePreview;
 select('Style').value=draft.open?'open':'room';select('Style').disabled=isField;
 input('OpenFloor').checked=draft.openFloor;document.getElementById('openFloorLabel')!.hidden=isField||!draft.open;
 select('Mode').value=draft.mode||'fixed';
 for(const [k,category,key] of [['Floor','Floor','floor'],['Wall','Wallpaper','wall'],['Background','Background','background']] as const){
  const s=select(k);if(!s.options.length)s.replaceChildren(new Option('无',''),...state.furnitureCatalog.filter(v=>v.subCategory===category).map(v=>new Option(v.name,v.id)));
  s.value=draft[key];s.disabled=isField||(key==='floor'?draft.open&&!draft.openFloor:draft.open);
 }
 const bgDisabled=isField||draft.open||!draft.background;
 const feather=draft.bgFeather??30,blur=draft.bgBlur??25;
 input('BgFeather').value=String(feather);input('BgFeather').disabled=bgDisabled;node('BgFeatherVal').textContent=feather+'%';
 input('BgBlur').value=String(blur);input('BgBlur').disabled=bgDisabled;node('BgBlurVal').textContent=blur+'%';
 updateList();renderComfort();renderVisitors();renderLighting();library();inspector();scene.setLayout(draft);scene.highlight(selected);notice();status();pushLive(true);
}
function syncStoredView(){
 if(!scene||orbit||!livePreview||!state?.cafes)return;
 const v={yaw:state.cafes.yaw||0,pitch:state.cafes.pitch||0,roll:state.cafes.roll||0};
 const key=JSON.stringify(v);if(key===lastViewKey)return;
 lastViewKey=key;scene.setView(v.yaw,v.pitch,v.roll);
}
function freshCanvas(){
 const old=node<HTMLCanvasElement>('Canvas');
 const next=document.createElement('canvas');
 next.id=old.id;next.className=old.className;
 const label=old.getAttribute('aria-label');if(label)next.setAttribute('aria-label',label);
 old.replaceWith(next);
 bindCanvas(next);
 return next;
}
function destroyScene(){
 stopLightClock();
 hoverPreview?.hide();
 if(!scene)return;
 const s=scene;scene=undefined;drag=undefined;orbit=undefined;
 s.dispose();
}
function activate(){
 if(page().hidden||!state)return;
 if(!scene){
  const canvas=freshCanvas();
  scene=new CafeScene(canvas,window.panel,state.settings,state.furnitureCatalog,true,notice);
  lastViewKey='';if(livePreview)syncStoredView();
 }
 if(!draft)start(saved().find(l=>l.id===state.cafes?.active)||saved()[0]||newCafe());else draw();
}
export function openSavedLayout(layout?:CafeLayout){
 if(!canSwitch())return;
 const target=layout||newCafe('咖啡馆 '+(saved().length+1));
 draft=structuredClone(target);baseline=JSON.stringify(draft);draftWasSaved=saved().some(l=>l.id===draft.id);selected='';past=[];future=[];seenLayouts='';
 const navBtn=document.querySelector<HTMLButtonElement>('nav [data-page="cafe"]');
 if(navBtn&&!navBtn.hasAttribute('aria-current'))navBtn.click();
 else if(scene)draw();
}
export function renderCafeEditor(value:PanelState){
 const mergedSettings=mergePendingSettings(value.settings);
 state=mergedSettings===value.settings?value:{...value,settings:mergedSettings};
 ensurePresets();
 if(draft&&draftWasSaved&&!dirty()&&!saved().some(l=>l.id===draft.id)&&saved().length){
  const fallback=saved().find(l=>l.id===state.cafes?.active)||saved()[0];
  if(fallback){draft=structuredClone(fallback);baseline=JSON.stringify(draft);draftWasSaved=true;selected='';past=[];future=[];seenLayouts='';}
 }
 if(page().hidden)return;
 if(!scene){activate();return;}scene.settings=state.settings;syncStoredView();updateList();renderComfort();renderVisitors();renderLighting();
}
async function save(){
 const snapshot=structuredClone(draft);
 if(!await command('cafe-save',snapshot))return false;
 if(draft.id===snapshot.id){baseline=JSON.stringify(snapshot);draftWasSaved=true;status();updateList();}return true;
}
function canSwitch(){return !dirty()||confirm('当前布局尚未保存，放弃这些修改？');}
export function setupCafeEditor(send:typeof command,preview?:CafeHoverPreview){
 command=send;
 ensurePresets();
 hoverPreview=preview||new CafeHoverPreview(ref=>window.panel.cafeAsset(ref),()=>state.settings);
 node('Library').addEventListener('scroll',()=>hoverPreview?.hide(),{passive:true});
 page().addEventListener('scroll',()=>hoverPreview?.hide(),{passive:true});
 (window as unknown as {cafeEditorDiagnostics?:()=>unknown}).cafeEditorDiagnostics=()=>scene?.diagnostics();
 document.addEventListener('visibilitychange',()=>scene?.pause(document.hidden));
 new MutationObserver(()=>{if(page().hidden){stopLive();destroyScene();}else activate();}).observe(page(),{attributes:true,attributeFilter:['hidden']});
 document.querySelector('nav')!.addEventListener('click',e=>{
  const dest=(e.target as HTMLElement).closest<HTMLElement>('[data-page]')?.dataset.page;
  if(dest&&dest!=='cafe'&&!page().hidden&&dirty()){
   if(!canSwitch()){e.stopImmediatePropagation();return;}start(JSON.parse(baseline));
  }
 },true);
 window.addEventListener('beforeunload',e=>{if(dirty()){e.preventDefault();e.returnValue='有未保存的布局';}});
 select('Layouts').onchange=()=>{const layout=saved().find(l=>l.id===select('Layouts').value);if(layout&&canSwitch())start(layout);else updateList();};
 node('ApplyPreset').onclick=()=>{
  ensurePresets();
  const presetId=select('Preset').value;if(!presetId||!state||!canSwitch())return;
  const preset=cafePresets.find(p=>p.id===presetId);
  const built=buildPresetLayout(presetId,state.furnitureCatalog,preset?.defaultMode||draft?.mode||'fixed');
  if(!built)return;
  start(built);
 };
 select('FieldControl').onchange=()=>edit(()=>{
  const next=select('FieldControl').value as 'auto'|'manual';
  draft.fieldControl=next;
  if(next==='manual')draft.mode='visit';
 });
 node('New').onclick=()=>{if(canSwitch())start(newCafe('咖啡馆 '+(saved().length+1)));};
 node('Copy').onclick=async()=>{if(dirty()&&!await save())return;const copy=structuredClone(draft);copy.id=crypto.randomUUID();copy.name=copy.name.slice(0,75)+' 副本';start(copy);void save();};
 node('Delete').onclick=async()=>{if(confirm('删除布局「'+draft.name+'」？')&&await command('cafe-delete',draft.id))start(saved()[0]||newCafe());};
 input('Live').onchange=()=>{livePreview=input('Live').checked;if(livePreview){pushView(true);pushLive(true);}else{clearTimeout(liveTimer);void command('cafe-preview',null);}};
 node('Save').onclick=save;node('Show').onclick=async()=>{if(await save()){livePreview=false;input('Live').checked=false;await command('cafe-show',draft.id);}};node('Back').onclick=()=>{stopLive();void command('cafe-show','');};
 node('ResetView').onclick=()=>{if(!scene)return;scene.setView(0,0,0);pushView(true);};
 node('Undo').onclick=()=>{if(past.length){future.push(draft);draft=past.pop()!;draw();}};node('Redo').onclick=()=>{if(future.length){past.push(draft);draft=future.pop()!;draw();}};
 input('Name').onchange=()=>edit(()=>{draft.name=input('Name').value.trim()||draft.name;});
 for(const [ui,k] of [['Width','width'],['Depth','depth']] as const)input(ui).onchange=()=>edit(()=>{const n=input(ui).valueAsNumber;if(Number.isFinite(n))draft[k]=Math.max(2,Math.min(64,Math.round(n)));});
 for(const [ui,k] of [['Floor','floor'],['Wall','wall'],['Background','background']] as const)select(ui).onchange=()=>edit(()=>{draft[k]=select(ui).value;});
 for(const [ui,k] of [['BgFeather','bgFeather'],['BgBlur','bgBlur']] as const){
  input(ui).oninput=()=>{
   const v=Math.max(0,Math.min(100,Math.round(input(ui).valueAsNumber||0)));
   draft[k]=v;node(ui+'Val').textContent=v+'%';scene?.setLayout(draft);pushLive(false);
  };
  input(ui).onchange=()=>edit(()=>{draft[k]=Math.max(0,Math.min(100,Math.round(input(ui).valueAsNumber||0)));});
 }
 input('Snap').onchange=()=>edit(()=>{draft.snap=input('Snap').checked;});input('OpenFloor').onchange=()=>edit(()=>{draft.openFloor=input('OpenFloor').checked;});
 select('Style').onchange=()=>edit(()=>{draft.open=select('Style').value==='open';});
 const setSettingsTab=(tab:'room'|'visitors'|'lighting')=>{
  hoverPreview?.hide();
  for(const [id,panelId,key] of [['TabRoom','PanelRoom','room'],['TabVisitors','PanelVisitors','visitors'],['TabLighting','PanelLighting','lighting']] as const){
   const active=tab===key;
   node(id).setAttribute('aria-selected',active?'true':'false');
   node(panelId).hidden=!active;
  }
 };
 node('TabRoom').onclick=()=>setSettingsTab('room');
 node('TabVisitors').onclick=()=>setSettingsTab('visitors');
 node('TabLighting').onclick=()=>setSettingsTab('lighting');
 const syncLightingPreview=(patch:Partial<PanelState['settings']>)=>{
  if(state)state={...state,settings:{...state.settings,...patch}};
  if(scene)scene.settings={...scene.settings,...patch};
  renderLighting();
 };
 select('TimeMode').onchange=()=>{
  const mode=select('TimeMode').value as CafeTimeMode;
  const dl=resolveCafeDaylight({...state.settings,cafeTimeMode:mode});
  const patch=mode==='manual'
   ?{cafeTimeMode:mode,lightAzimuth:dl.azimuth,lightElevation:dl.elevation}
   :{cafeTimeMode:mode};
  syncLightingPreview(patch);
  void command('settings',patch);
 };
 input('CycleMinutes').onchange=()=>{
  const raw=input('CycleMinutes').valueAsNumber;
  const v=Number.isFinite(raw)?Math.round(Math.max(1,Math.min(1440,raw))*10)/10:20;
  input('CycleMinutes').value=String(v);
  syncLightingPreview({cafeCycleMinutes:v});
  void command('settings',{cafeCycleMinutes:v});
 };
 input('Lighting').onchange=()=>{
  const v=input('Lighting').checked;
  syncLightingPreview({lighting:v});
  void command('settings',{lighting:v});
 };
 input('Shadows').onchange=()=>{
  const v=input('Shadows').checked;
  syncLightingPreview({shadows:v});
  void command('settings',{shadows:v});
 };
 input('LightColor').onchange=()=>{
  const v=input('LightColor').checked;
  syncLightingPreview({cafeLightColor:v});
  void command('settings',{cafeLightColor:v});
 };
 for(const [ui,key,min,max,unit] of [
  ['LightAzimuth','lightAzimuth',-180,180,'°'],
  ['LightElevation','lightElevation',15,85,'°'],
  ['ShadowOpacity','shadowOpacity',5,60,'%'],
 ] as const){
  const readVal=()=>Math.max(min,Math.min(max,Math.round(input(ui).valueAsNumber||0)));
  const isAngle=key==='lightAzimuth'||key==='lightElevation';
  input(ui).oninput=()=>{
   const v=readVal();
   node(ui+'Val').textContent=v+unit;
   syncLightingPreview(isAngle?{cafeTimeMode:'manual' as CafeTimeMode,[key]:v}:{[key]:v});
  };
  input(ui).onchange=()=>{
   const v=readVal();
   const patch:Partial<PanelState['settings']>=isAngle?{cafeTimeMode:'manual' as CafeTimeMode,[key]:v}:{[key]:v};
   syncLightingPreview(patch);
   void command('settings',patch);
  };
 }
 node('ResetLighting').onclick=()=>{
  const patch={lighting:true,shadows:true,cafeLightColor:true,cafeTimeMode:'auto' as CafeTimeMode,cafeCycleMinutes:20,lightAzimuth:24,lightElevation:59,shadowOpacity:24};
  syncLightingPreview(patch);
  void command('settings',patch);
 };
 input('UnlimitedVisitors').onchange=()=>{
  const v=input('UnlimitedVisitors').checked;
  markPendingSetting('cafeUnlimitedVisitors',v);
  if(state)state={...state,settings:{...state.settings,cafeUnlimitedVisitors:v}};
  if(scene)scene.settings={...scene.settings,cafeUnlimitedVisitors:v};
  renderVisitors();
  if(scene&&draft)scene.setLayout(draft);
  void command('settings',{cafeUnlimitedVisitors:v});
 };
 select('VisitSchedule').onchange=()=>edit(()=>{
  const next=select('VisitSchedule').value as 'auto'|'manual';
  draft.visitSchedule=next;
  if(next==='auto')rollAutoShift(false);
 });
 node('RefreshVisitBtn').onclick=()=>edit(()=>{
  draft.visitSchedule='auto';
  rollAutoShift(true);
 });
 node('VisitorLibrary').addEventListener('scroll',()=>hoverPreview?.hide(),{passive:true});
 node('EnableVisitBtn').onclick=()=>edit(()=>{
  draft.mode='visit';
  if((draft.visitSchedule||'manual')==='auto')rollAutoShift(false);
 });
 node('ClearVisitorsBtn').onclick=()=>edit(()=>{draft.visitors=[];});
 input('VisitorSearch').oninput=()=>renderVisitors();
 select('VisitorFilter').onchange=()=>renderVisitors();
 select('Mode').onchange=()=>edit(()=>{
  const next=select('Mode').value as 'fixed'|'visit';
  draft.mode=next;
  if(next==='visit'&&(draft.visitSchedule||'manual')==='auto'){
   rollAutoShift(false);
  }
 });
 node('AutoVisitorsBtn').onclick=()=>{
  const unlimited=!!state.settings.cafeUnlimitedVisitors;
  const matched=matchingCafeVisitors(draft.items,state.furnitureCatalog,unlimited?200:8);
  if(!matched.length)return;
  edit(()=>{
   const list=draft.visitors?[...draft.visitors]:[];
   for(const id of matched){
    if(!list.includes(id)&&(unlimited||list.length<8))list.push(id);
   }
   if(!unlimited&&list.length>=8){
    const matchedSet=new Set(matched);
    for(const id of matched){
     if(list.includes(id))continue;
     const idx=list.findIndex(v=>!matchedSet.has(v));
     if(idx>=0)list[idx]=id;
    }
   }
   draft.visitors=list;
  });
 };
 select('Items').onpointerenter=()=>{
  const item=current();const entry=item?base(item.base):undefined;
  if(entry)hoverPreview?.showFurniture(entry,select('Items'));
 };
 select('Items').onpointerleave=()=>hoverPreview?.hide();
 input('WalkSpeed').oninput=()=>{
  const v=Math.round(Math.max(0.4,Math.min(2.5,input('WalkSpeed').valueAsNumber||1))*10)/10;
  node('WalkSpeedVal').textContent=v.toFixed(1)+'×';
  if(scene)scene.settings={...scene.settings,cafeWalkSpeed:v};
 };
 input('WalkSpeed').onchange=()=>{
  const v=Math.round(Math.max(0.4,Math.min(2.5,input('WalkSpeed').valueAsNumber||1))*10)/10;
  node('WalkSpeedVal').textContent=v.toFixed(1)+'×';
  void command('settings',{cafeWalkSpeed:v});
 };
 input('AutoExpandView').onchange=()=>{
  const v=input('AutoExpandView').checked;
  markPendingSetting('cafeAutoExpandView',v);
  if(state)state={...state,settings:{...state.settings,cafeAutoExpandView:v}};
  if(scene){scene.settings={...scene.settings,cafeAutoExpandView:v};scene.resize();}
  void command('settings',{cafeAutoExpandView:v});
 };
 input('ShowRawStage').onchange=()=>{
  const v=input('ShowRawStage').checked;
  markPendingSetting('cafeShowRawStage',v);
  if(state)state={...state,settings:{...state.settings,cafeShowRawStage:v}};
  if(scene&&draft){scene.settings={...scene.settings,cafeShowRawStage:v};scene.setLayout(draft);scene.resize();}
  void command('settings',{cafeShowRawStage:v});
 };
 input('Search').oninput=library;select('Filter').onchange=library;
 select('Items').onchange=()=>{selected=select('Items').value;inspector();scene?.highlight(selected);};
 select('Mount').onchange=()=>edit(()=>{const i=current();if(!i)return;const next=select('Mount').value as CafeItem['mount'];i.mount=next;if(next==='left')i.x=0;else if(next==='right')i.z=0;else i.height=0;});
 select('Variant').onchange=()=>edit(()=>{const i=current();if(!i)return;const [kind,a,b]=select('Variant').value.split(':');
  if(kind==='e'){i.empty=a;i.actor='';i.interaction='';}else if(kind==='a'){i.actor=a;i.interaction=b;}});
 for(const [ui,k] of [['X','x'],['Z','z'],['Height','height'],['Yaw','yaw']] as const)input(ui).onchange=()=>edit(()=>{const i=current(),n=input(ui).valueAsNumber;if(i&&Number.isFinite(n))i[k]=n;});
 node('Rotate').onclick=()=>edit(()=>{if(current())current()!.yaw=(current()!.yaw+90)%360;});
 node('Duplicate').onclick=()=>edit(()=>{const i=current();if(!i)return;const copy={...i,id:crypto.randomUUID()};if(copy.mount==='left')copy.z++;else copy.x++;draft.items.push(copy);selected=copy.id;});
 node('Remove').onclick=()=>edit(()=>{if(!selected)return;draft.items=draft.items.filter(i=>i.id!==selected);selected='';});
 bindCanvas(node<HTMLCanvasElement>('Canvas'));
 const editorFieldKeys={up:false,down:false,left:false,right:false};
 const isTypingTarget=(t:EventTarget|null)=>t instanceof HTMLElement&&['INPUT','TEXTAREA','SELECT'].includes(t.tagName);
 const syncEditorFieldKey=(code:string,pressed:boolean)=>{
  if(page().hidden||!scene?.isFieldManual())return false;
  if(code==='KeyW'||code==='ArrowUp')editorFieldKeys.up=pressed;
  else if(code==='KeyS'||code==='ArrowDown')editorFieldKeys.down=pressed;
  else if(code==='KeyA'||code==='ArrowLeft')editorFieldKeys.left=pressed;
  else if(code==='KeyD'||code==='ArrowRight')editorFieldKeys.right=pressed;
  else return false;
  scene.setFieldKeys(editorFieldKeys);
  return true;
 };
 window.addEventListener('keydown',e=>{
  if(isTypingTarget(e.target))return;
  if(syncEditorFieldKey(e.code,true)){e.preventDefault();return;}
  if((e.code==='KeyE'||e.code==='Space')&&!page().hidden&&scene?.isFieldManual()){
   e.preventDefault();
   scene.triggerFieldInteract();
  }
 });
 window.addEventListener('keyup',e=>{if(syncEditorFieldKey(e.code,false))e.preventDefault();});
 window.addEventListener('blur',()=>{
  editorFieldKeys.up=editorFieldKeys.down=editorFieldKeys.left=editorFieldKeys.right=false;
  scene?.setFieldKeys(editorFieldKeys);
 });
}
function bindCanvas(c:HTMLCanvasElement){
 c.oncontextmenu=e=>{e.preventDefault();};
 c.addEventListener('webglcontextlost',e=>{
  e.preventDefault();
  if(!scene||scene.canvas!==c||page().hidden)return;
  const view=scene.getView();
  destroyScene();
  activate();
  scene?.setView(view.yaw,view.pitch,view.roll);
 });
 const beginOrbit=(e:PointerEvent,axis:'orbit'|'x'|'y'|'z')=>{
  if(!scene)return;const v=scene.getView();
  orbit={id:e.pointerId,x:e.clientX,y:e.clientY,axis,yaw:v.yaw,pitch:v.pitch,roll:v.roll};
  c.setPointerCapture(e.pointerId);
 };
 c.onpointerdown=e=>{
  if(!scene)return;
  if(e.button===0&&(e.shiftKey||e.ctrlKey||e.altKey)){beginOrbit(e,e.altKey?'z':e.ctrlKey?'x':'y');return;}
  if(e.button===2||e.button===1){beginOrbit(e,'orbit');return;}
  if(e.button!==0)return;
  if(scene.isFieldManual()){
   scene.fieldClick(e.clientX,e.clientY);
   return;
  }
  const id=scene.pick(e.clientX,e.clientY);
  if(id.startsWith('@visitor:')){scene.replay(id);return;}
  selected=id.startsWith('@')?'':id;inspector();scene.highlight(selected);
  const i=current();if(!i){beginOrbit(e,'orbit');return;}
  const start=scene.plane(e.clientX,e.clientY,i);if(!start)return;
  drag={id:e.pointerId,x:e.clientX,y:e.clientY,before:structuredClone(draft),start,moved:false};c.setPointerCapture(e.pointerId);
 };
 c.onpointermove=e=>{
  if(!scene)return;
  if(orbit&&e.pointerId===orbit.id){
   const dx=e.clientX-orbit.x,dy=e.clientY-orbit.y;
   const yaw=orbit.axis==='orbit'||orbit.axis==='y'?orbit.yaw+dx*.012:orbit.yaw;
   const pitch=orbit.axis==='orbit'||orbit.axis==='x'?orbit.pitch+dy*.012:orbit.pitch;
   const roll=orbit.axis==='z'?orbit.roll+dx*.012:orbit.roll;
   scene.setView(yaw,pitch,roll);pushView(false);return;
  }
  if(!drag){
   if(scene.isFieldManual()){
    const hint=scene.fieldHoverHint(e.clientX,e.clientY);
    c.title=hint;c.style.cursor=hint?'pointer':'';return;
   }
   const id=scene.pick(e.clientX,e.clientY);
   if(id.startsWith('@visitor:')){
    const actor=id.slice('@visitor:'.length);
    const charName=state.characters.find(ch=>ch.id===actor)?.name||actor;
    c.title='点击摸头：'+charName;c.style.cursor='pointer';return;
   }
   const item=draft.items.find(i=>i.id===id);
   c.title=item?(base(item.base)?.name||item.base):'';c.style.cursor='';return;
  }
  if(e.pointerId!==drag.id)return;const i=current();if(!i)return;
  const pos=scene.plane(e.clientX,e.clientY,i);if(!pos||(!drag.moved&&Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<3))return;drag.moved=true;
  const initial=drag.before.items.find(v=>v.id===i.id)!,snap=(n:number)=>draft.snap?Math.round(n):Math.round(n*100)/100;
  if(i.mount!=='left')i.x=snap(initial.x+(pos.x-drag.start.x)/cell);if(i.mount!=='right')i.z=snap(initial.z+(pos.z-drag.start.z)/cell);
  if(i.mount!=='floor')i.height=snap((initial.height+pos.y-drag.start.y)/cell)*cell;scene.setLayout(draft);pushLive(false);
 };
 const finish=()=>{
  if(orbit){orbit=undefined;pushView(true);}
  if(drag){if(drag.moved)savePoint(drag.before);drag=undefined;draw();}
 };
 c.onpointerup=finish;c.onlostpointercapture=finish;c.onpointercancel=finish;
}
