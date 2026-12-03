import {CafeScene} from './cafe-scene';
import type {CafeHoverPreview} from './cafe-preview';
import type {CafeLayout,CafePayload,CafeRef,MultiCastMember} from './cafe-layout';
import type {Character,PanelState} from './shared';
type CharacterAction=NonNullable<Character['actions']>[number];

export interface MultiActionPreset {
 id:string;
 title:string;
 subtitle:string;
 category:'duo'|'squad';
 spacing:number;
 members:Array<{
  actor:string;
  action:string;
  endAction?:string;
  /** Optional relative slot index (e.g. -1, 0, 0, +1). Defaults to uniform i - (n - 1) / 2. */
  slot?:number;
  dz?:number;
  yaw?:number;
 }>;
}

// Verified left-to-right order & official Blue Archive Victory Formation spacing:
// - 0.75m standard slot-separated pairs/squads (end_bip.x & face.x same sign -> +X left, -X right)
// - 0.92m 4-piece band stage (sweets-band-4)
// - 0.00m shared-origin pairs (end_bip.x & face.x opposite sign -> -X left, +X right: erika-kirara,
//   iroha-ibuki-swimsuit, racing-duo) and shared-vehicle Tea Party car (teaparty-swimsuit-3).
export const MULTI_ACTION_PRESETS:MultiActionPreset[]=[
 {
  id:'maid-twins',
  title:'小绿 · 女仆 & 小桃 · 女仆',
  subtitle:'游戏开发部双子女仆胜利联动',
  category:'duo',
  spacing:0.75,
  members:[
   {actor:'midori_maid',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
   {actor:'momoi_maid',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
  ],
 },
 {
  id:'highlander-twins',
  title:'光 & 望（海兰德双子）',
  subtitle:'铁道学院双子胜利联动',
  category:'duo',
  spacing:0.75,
  members:[
   {actor:'hikari',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
   {actor:'nozomi',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
  ],
 },
 {
  id:'aris-kei-01',
  title:'爱丽丝 · 原版 & 凯伊（联动 ①）',
  subtitle:'原版爱丽丝与凯伊双人胜利联动',
  category:'duo',
  spacing:0.75,
  members:[
   {actor:'aris',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
   {actor:'kei',action:'original_victory_start_interaction_02',endAction:'original_victory_end_interaction_02'},
  ],
 },
 {
  id:'aris-battle-kei-02',
  title:'爱丽丝 · 临战 & 凯伊（联动 ②）',
  subtitle:'临战爱丽丝抱起凯伊双人胜利联动',
  category:'duo',
  spacing:0.75,
  members:[
   {actor:'aris_battle',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
   {actor:'kei',action:'original_victory_start_interaction_01',endAction:'original_victory_end_interaction_01'},
  ],
 },
 {
  id:'double-shiroko',
  title:'白子 · 原版 & 白子 · Terror',
  subtitle:'双白子同步胜利联动',
  category:'duo',
  spacing:0.75,
  members:[
   {actor:'shiroko',action:'original_victory_start_interaction_01',endAction:'original_victory_end_interaction_01'},
   {actor:'shiroko_terror',action:'original_victory_start_interaction_01',endAction:'original_victory_end_interaction_01'},
  ],
 },
 {
  id:'gehenna-dress',
  title:'日奈 · 礼服 & 亚子 · 礼服',
  subtitle:'风纪委员会晚宴礼服双人胜利联动',
  category:'duo',
  spacing:0.75,
  members:[
   {actor:'hina_dress',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
   {actor:'ako_dress',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
  ],
 },
 {
  id:'racing-duo',
  title:'梓 · 赛车服 & 日富美 · 赛车服',
  subtitle:'补习部赛车服双人胜利联动',
  category:'duo',
  spacing:0.0,
  members:[
   {actor:'azusa_racing',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:-0.5},
   {actor:'hifumi_racing',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:0.5},
  ],
 },
 {
  id:'iroha-ibuki-swimsuit',
  title:'伊吹 · 泳装 & 伊吕波 · 泳装',
  subtitle:'万魔殿泳装双人分冰棍胜利联动',
  category:'duo',
  spacing:0.0,
  members:[
   {actor:'ibuki_swimsuit',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:-0.5},
   {actor:'iroha_swimsuit',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:0.5},
  ],
 },
 {
  id:'magical-duo',
  title:'玲纱 · 魔法少女 & 铃美 · 魔法少女',
  subtitle:'圣三一自警团魔法少女双人胜利联动',
  category:'duo',
  spacing:0.0,
  members:[
   {actor:'reisa_magical',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:-0.5},
   {actor:'suzumi_magical',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:0.5},
  ],
 },
 {
  id:'erika-kirara',
  title:'绮良 & 绘梨香（回家部）',
  subtitle:'格黑娜回家部双人挽手胜利联动',
  category:'duo',
  spacing:0.0,
  members:[
   {actor:'kirara',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:-0.5},
   {actor:'erika',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:0.5},
  ],
 },
 {
  id:'neru-seia',
  title:'妮露 · 制服 & 圣娅 · 原版',
  subtitle:'千禧年博览会双人胜利联动',
  category:'duo',
  spacing:0.75,
  members:[
   {actor:'neru_uniform',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
   {actor:'seia',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
  ],
 },
 {
  id:'toki-rio-battle',
  title:'时 · 临战 & 莉音 · 临战',
  subtitle:'千禧年临战双人胜利联动',
  category:'duo',
  spacing:0.75,
  members:[
   {actor:'toki_battle',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
   {actor:'rio_battle',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
  ],
 },
 {
  id:'himari-eimi-battle',
  title:'日鞠 · 临战 & 艾米 · 临战',
  subtitle:'超现象特务部浮空摩托双人胜利联动',
  category:'duo',
  spacing:0.0,
  members:[
   {actor:'himari_battle',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:0},
   {actor:'eimi_battle',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:0},
  ],
 },
 {
  id:'sweets-band-4',
  title:'放学后甜点部 · 乐队 4 人',
  subtitle:'夏 · 和纱 · 爱理 · 好美 乐队同步胜利联动',
  category:'squad',
  spacing:0.92,
  members:[
   {actor:'natsu_band',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
   {actor:'kazusa_band',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
   {actor:'airi_band',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
   {actor:'yoshimi_band',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
  ],
 },
 {
  id:'arius-swimsuit-4',
  title:'阿里乌斯小队 · 泳装 4 人',
  subtitle:'纱织 · 美咲 · 亚津子 · 日和 泳装同步胜利联动',
  category:'squad',
  spacing:0.62,
  members:[
   {actor:'saori_swimsuit',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:-1},
   {actor:'misaki_swimsuit',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:0},
   {actor:'atsuko_swimsuit',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:1},
   {actor:'hiyori_swimsuit',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:1},
  ],
 },
 {
  id:'teaparty-swimsuit-3',
  title:'茶话会 · 泳装 3 人',
  subtitle:'圣娅 · 渚 · 未花 同乘沙滩车胜利联动',
  category:'squad',
  spacing:0.86,
  members:[
   {actor:'seia_swimsuit',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:0},
   {actor:'nagisa_swimsuit',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:0},
   {actor:'mika_swimsuit',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:1,dz:0.20},
  ],
 },
 {
  id:'trinity-idol-3',
  title:'圣三一偶像 · 3 人组',
  subtitle:'美祢 · 玛丽 · 樱子 偶像舞台同步胜利联动',
  category:'squad',
  spacing:0.75,
  members:[
   {actor:'mine_idol',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
   {actor:'mari_idol',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
   {actor:'sakurako_idol',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
  ],
 },
 {
  id:'millennium-battle-4',
  title:'千禧年武装小队 · 4 人',
  subtitle:'时 · 日鞠 & 艾米 · 莉音 临战武装同步胜利联动',
  category:'squad',
  spacing:0.75,
  members:[
   {actor:'toki_battle',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:-1},
   {actor:'himari_battle',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:0},
   {actor:'eimi_battle',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:0},
   {actor:'rio_battle',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction',slot:1},
  ],
 },
];

type CustomSlot={actor:string;action:string;endAction:string};

const el=<T extends HTMLElement=HTMLElement>(id:string)=>document.getElementById(id) as T;
let state:PanelState|undefined;
let send:(name:string,value?:unknown)=>Promise<boolean>=async()=>false;
let hoverPreview:CafeHoverPreview|undefined;
let scene:CafeScene|undefined;
let activePresetId=MULTI_ACTION_PRESETS[0].id;
let activeFilter:'all'|'official'|'furniture'|'custom'='all';
let spacing=0.75;
let currentLayout:CafeLayout|undefined;
let activeMembers:Array<{actor:string;action:string;endAction?:string;slot?:number;dz?:number;yaw?:number}>=[];
let presetsKey='';
let furnitureKey='';
let customKey='';
const actionCache=new Map<string,CharacterAction[]>();
const actionLoading=new Set<string>();
const assetCache=new Map<string,Promise<CafePayload>>();
const customSlots:CustomSlot[]=[
 {actor:'midori_maid',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
 {actor:'momoi_maid',action:'original_victory_start_interaction',endAction:'original_victory_end_interaction'},
];

function cachedCafeAsset(ref:CafeRef):Promise<CafePayload> {
 if('character' in ref){
  const key=ref.character;
  const hit=assetCache.get(key);
  if(hit){
   assetCache.delete(key);
   assetCache.set(key,hit);
   return hit;
  }
  const p=window.panel.cafeAsset(ref).catch(err=>{assetCache.delete(key);throw err;});
  assetCache.set(key,p);
  if(assetCache.size>14){
   const oldest=assetCache.keys().next().value;
   if(oldest!==undefined)assetCache.delete(oldest);
  }
  return p;
 }
 return window.panel.cafeAsset(ref);
}

export function buildMultiActionLayout(
 title:string,
 members:Array<{actor:string;action:string;endAction?:string;slot?:number;dz?:number;yaw?:number}>,
 gap=0.75,
):CafeLayout {
 const n=Math.max(1,members.length);
 const step=Math.max(0.0,Math.min(2.0,gap));
 const cast:MultiCastMember[]=members.map((m,i)=>{
  const posIdx=m.slot!==undefined?m.slot:(i-(n-1)/2);
  return {
   actor:m.actor,
   action:m.action,
   ...(m.endAction?{endAction:m.endAction}:{}),
   x:Number((posIdx*step).toFixed(3)),
   z:m.dz??0,
   yaw:m.yaw??0,
  };
 });
 return {
  id:'multi_stage',
  name:title.slice(0,80)||'多人动作展示',
  width:8,
  depth:6,
  open:true,
  openFloor:false,
  floor:'',
  wall:'',
  background:'',
  snap:false,
  items:[],
  mode:'fixed',
  visitors:[],
  multiCast:cast,
 };
}

function pageVisible():boolean {
 const page=document.getElementById('page-multi-actions');
 return !!page && !page.hidden;
}

function ensureScene():CafeScene|undefined {
 if(!state||!pageVisible())return undefined;
 if(!scene){
  const canvas=el<HTMLCanvasElement>('multiCanvas');
  scene=new CafeScene(
   canvas,
   {cafeAsset:cachedCafeAsset,cafePat:async()=>0},
   state.settings,
   state.furnitureCatalog,
   false,
   ()=>{},
  );
  wireCanvasDrag(canvas);
  if(currentLayout)scene.setLayout(currentLayout);
 }
 return scene;
}

function wireCanvasDrag(canvas:HTMLCanvasElement){
 let drag:{id:number;x:number;y:number;moved:boolean;axis:'x'|'y'|'z';yaw:number;pitch:number;roll:number}|undefined;
 canvas.onpointerdown=e=>{
  if(e.button!==0&&e.button!==2)return;
  if(!scene)return;
  const v=scene.getView();
  drag={id:e.pointerId,x:e.clientX,y:e.clientY,moved:false,axis:e.altKey?'z':e.ctrlKey?'x':'y',yaw:v.yaw,pitch:v.pitch,roll:v.roll};
  canvas.setPointerCapture(e.pointerId);
 };
 canvas.onpointermove=e=>{
  if(!drag||!scene)return;
  const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
  if(!drag.moved&&Math.hypot(dx,dy)>=4)drag.moved=true;
  if(!drag.moved)return;
  const yaw=drag.axis==='y'?drag.yaw+dx*.012:drag.yaw;
  const pitch=drag.axis==='x'?drag.pitch+dy*.012:drag.pitch;
  const roll=drag.axis==='z'?drag.roll+dx*.012:drag.roll;
  scene.setView(yaw,pitch,roll);
 };
 const end=(click:boolean)=>{
  if(!drag)return;
  const last=drag;drag=undefined;
  if(canvas.hasPointerCapture(last.id))canvas.releasePointerCapture(last.id);
  if(click&&!last.moved)scene?.replayMultiCast();
 };
 canvas.onpointerup=()=>end(true);
 canvas.onpointercancel=()=>end(false);
 canvas.oncontextmenu=e=>e.preventDefault();
}

function selectPreset(preset:MultiActionPreset,showOnDesktop=false){
 activePresetId=preset.id;
 spacing=preset.spacing;
 activeMembers=preset.members.map(m=>({...m}));
 el<HTMLInputElement>('multiSpacing').value=String(spacing);
 el('multiSpacingVal').textContent=spacing.toFixed(2)+'m';
 currentLayout=buildMultiActionLayout(preset.title,activeMembers,spacing);
 el('multiStageTitle').textContent=preset.title;
 el('multiStageMeta').textContent=`${preset.subtitle} · ${preset.members.length} 位角色同步`;
 const sc=ensureScene();
 if(sc)sc.setLayout(currentLayout);
 updatePresetSelection();
 if(showOnDesktop)void showCurrentOnDesktop();
}

function updatePresetSelection(){
 const grid=document.getElementById('multiPresetGrid');
 if(!grid)return;
 grid.querySelectorAll<HTMLElement>('[data-multi-preset]').forEach(card=>{
  card.setAttribute('aria-pressed',String(card.dataset.multiPreset===activePresetId));
 });
}

function applySpacing(){
 if(!currentLayout||!activeMembers.length)return;
 const next=buildMultiActionLayout(currentLayout.name,activeMembers,spacing);
 currentLayout=next;
 // Fast in-place transform update in CafeScene (ZERO GLB reload!)
 scene?.setLayout(next);
}

async function showCurrentOnDesktop(){
 if(!currentLayout)return;
 el('notice').textContent=`正在桌面同屏播放：${currentLayout.name}`;
 await send('cafe-preview',currentLayout);
}

async function loadCharacterActions(actor:string){
 if(!actor||actionCache.has(actor)||actionLoading.has(actor))return;
 actionLoading.add(actor);
 try{
  const acts=window.panel.characterActions
   ? await window.panel.characterActions(actor)
   : ((await cachedCafeAsset({character:actor})).character.actions||[]);
  actionCache.set(actor,acts);
 }catch{
  actionCache.set(actor,[]);
 }finally{
  actionLoading.delete(actor);
  customKey='';
  if(pageVisible())renderCustomBuilder();
 }
}

function buildCustomLayout():CafeLayout {
 const names=new Map((state?.characters||[]).map(c=>[c.id,c.name]));
 activeMembers=customSlots
  .filter(s=>!!s.actor)
  .map(s=>({
   actor:s.actor,
   action:s.action||'idle',
   ...(s.endAction?{endAction:s.endAction}:{}),
  }));
 const title='自由组合 · '+activeMembers.map(m=>names.get(m.actor)||m.actor).join(' & ');
 return buildMultiActionLayout(title,activeMembers,spacing);
}

function previewCustomCombo(showOnDesktop=false){
 activePresetId='';
 currentLayout=buildCustomLayout();
 el('multiStageTitle').textContent=currentLayout.name;
 el('multiStageMeta').textContent=`自由编排 · ${currentLayout.multiCast?.length||0} 位角色同屏播放`;
 const sc=ensureScene();
 if(sc)sc.setLayout(currentLayout);
 updatePresetSelection();
 if(showOnDesktop)void showCurrentOnDesktop();
}

function renderPresets(){
 if(!state)return;
 const query=el<HTMLInputElement>('multiSearch').value.trim().toLowerCase();
 const installed=new Map(state.characters.map(c=>[c.id,c]));
 const available=MULTI_ACTION_PRESETS.filter(p=>p.members.every(m=>installed.has(m.actor)));
 const filtered=available.filter(p=>{
  if(!query)return true;
  const hay=[p.title,p.subtitle,...p.members.map(m=>installed.get(m.actor)?.name||m.actor)].join(' ').toLowerCase();
  return hay.includes(query);
 });
 const key=JSON.stringify([filtered.map(p=>p.id),activePresetId]);
 if(key===presetsKey)return;
 presetsKey=key;
 const root=el('multiPresetGrid');
 const frag=document.createDocumentFragment();
 for(const preset of filtered){
  const card=document.createElement('div');
  card.className='multi-card';
  card.dataset.multiPreset=preset.id;
  card.setAttribute('aria-pressed',String(preset.id===activePresetId));

  const thumbs=document.createElement('div');
  thumbs.className='multi-thumbs';
  for(const m of preset.members){
   const ch=installed.get(m.actor);
   if(ch?.thumbnail){
    const img=document.createElement('img');
    img.src=ch.thumbnail;
    img.alt=ch.name;
    img.title=ch.name;
    img.loading='lazy';
    img.decoding='async';
    thumbs.append(img);
   }
  }

  const head=document.createElement('div');
  head.className='multi-card-head';
  const title=document.createElement('strong');
  title.textContent=preset.title;
  const badge=document.createElement('span');
  badge.className='furn-badge multi';
  badge.textContent=`${preset.members.length}人联动`;
  head.append(title,badge);

  const sub=document.createElement('div');
  sub.className='furn-meta';
  sub.textContent=preset.subtitle;

  const actions=document.createElement('div');
  actions.className='multi-card-actions';
  const prevBtn=document.createElement('button');
  prevBtn.type='button';
  prevBtn.textContent='▷ 预览';
  prevBtn.onclick=e=>{e.stopPropagation();selectPreset(preset,false);};
  const deskBtn=document.createElement('button');
  deskBtn.type='button';
  deskBtn.className='primary';
  deskBtn.textContent='桌面同屏';
  deskBtn.onclick=e=>{e.stopPropagation();selectPreset(preset,true);};
  actions.append(prevBtn,deskBtn);

  card.onclick=()=>selectPreset(preset,false);
  card.append(thumbs,head,sub,actions);
  frag.append(card);
 }
 if(!filtered.length){
  const empty=document.createElement('div');
  empty.className='furn-empty';
  empty.textContent='没有匹配的官方多人联动动作，请调整搜索关键字。';
  frag.append(empty);
 }
 root.replaceChildren(frag);
}

function renderMultiFurniture(){
 if(!state)return;
 const query=el<HTMLInputElement>('multiSearch').value.trim().toLowerCase();
 const items=state.furnitureCatalog.filter(item=>item.variants.some(v=>v.multi||v.participants.length>=2));
 const rows:Array<{item:typeof items[number];variant:typeof items[number]['variants'][number]}>=[];
 for(const item of items){
  for(const variant of item.variants){
   if(!variant.multi&&variant.participants.length<2)continue;
   const hay=[item.name,item.set?.name||'',variant.label,...variant.participants.map(p=>p.characterName)].join(' ').toLowerCase();
   if(query&&!hay.includes(query))continue;
   rows.push({item,variant});
  }
 }
 const key=JSON.stringify(rows.map(r=>r.item.id+':'+r.variant.key));
 if(key===furnitureKey)return;
 furnitureKey=key;
 const root=el('multiFurnitureGrid');
 const frag=document.createDocumentFragment();
 for(const {item,variant} of rows){
  const card=document.createElement('div');
  card.className='furn-card';
  const head=document.createElement('div');
  head.className='furn-card-head';
  const h3=document.createElement('h3');
  h3.textContent=item.name;
  const badge=document.createElement('span');
  badge.className='furn-badge multi';
  badge.textContent=`${Math.max(variant.partySize||0,variant.participants.length)}人家具`;
  head.append(h3,badge);
  const meta=document.createElement('div');
  meta.className='furn-meta';
  meta.textContent=`${variant.participants.map(p=>p.characterName).join(' · ')}${item.set?.name?' · '+item.set.name:''}`;
  const chips=document.createElement('div');
  chips.className='furn-chips';
  const first=variant.participants[0];
  const playBtn=document.createElement('button');
  playBtn.type='button';
  playBtn.className='furn-chip multi-chip';
  playBtn.textContent=`▷ 桌面播放：${variant.label}`;
  playBtn.onclick=()=>{
   el('notice').textContent=`正在桌面播放多人家具：${item.name}`;
   void send('furniture-open',{characterId:first.characterId,furnitureId:first.furnitureId});
  };
  if(hoverPreview){
   const show=()=>hoverPreview!.showAsset({
    key:`multi-furn:${first.characterId}:${first.furnitureId}`,
    title:item.name,
    meta:variant.label,
    ref:{actor:first.characterId,interaction:first.furnitureId},
   },playBtn);
   playBtn.onpointerenter=show;
   playBtn.onpointerleave=()=>hoverPreview?.hide();
  }
  chips.append(playBtn);
  card.append(head,meta,chips);
  frag.append(card);
 }
 if(!rows.length){
  const empty=document.createElement('div');
  empty.className='furn-empty';
  empty.textContent='没有匹配的多人家具互动。';
  frag.append(empty);
 }
 root.replaceChildren(frag);
}

function renderCustomBuilder(){
 if(!state)return;
 const chars=state.characters;
 const validIds=new Set(chars.map(c=>c.id));
 for(const slot of customSlots){
  if(!validIds.has(slot.actor)&&chars.length)slot.actor=chars[0].id;
  if(slot.actor&&!actionCache.has(slot.actor))void loadCharacterActions(slot.actor);
 }
 const key=JSON.stringify([chars.length,customSlots.map(s=>[s.actor,s.action,s.endAction,actionCache.get(s.actor)?.length??-1])]);
 if(key===customKey)return;
 customKey=key;
 const root=el('multiCustomSlots');
 const frag=document.createDocumentFragment();
 customSlots.forEach((slot,idx)=>{
  const row=document.createElement('div');
  row.className='multi-slot-row';
  const num=document.createElement('span');
  num.className='step-number';
  num.textContent=String(idx+1);

  const charSel=document.createElement('select');
  charSel.setAttribute('aria-label',`第 ${idx+1} 位角色`);
  const cFrag=document.createDocumentFragment();
  for(const c of chars)cFrag.append(new Option(c.name,c.id));
  charSel.append(cFrag);
  charSel.value=slot.actor;
  charSel.onchange=()=>{
   slot.actor=charSel.value;
   const cached=actionCache.get(slot.actor);
   if(cached?.length){
    const prefer=cached.find(a=>a.id.includes('victory_start_interaction'))||cached.find(a=>a.id.includes('victory_start'))||cached[0];
    slot.action=prefer.id;
    const end=cached.find(a=>a.id===prefer.id.replace('_start','_end'));
    slot.endAction=end?end.id:'';
   }else{
    slot.action='idle';
    slot.endAction='';
    void loadCharacterActions(slot.actor);
   }
   customKey='';
   renderCustomBuilder();
  };

  const actSel=document.createElement('select');
  actSel.setAttribute('aria-label',`第 ${idx+1} 位角色动作`);
  const acts=actionCache.get(slot.actor);
  if(!acts){
   actSel.append(new Option('正在读取动作列表…',slot.action||'idle'));
  }else if(!acts.length){
   actSel.append(new Option('待机 (idle)','idle'));
  }else{
   const aFrag=document.createDocumentFragment();
   for(const a of acts)aFrag.append(new Option(`${a.label}${a.category?' · '+a.category:''}`,a.id));
   actSel.append(aFrag);
   if(!acts.some(a=>a.id===slot.action))slot.action=acts[0].id;
  }
  actSel.value=slot.action;
  actSel.onchange=()=>{
   slot.action=actSel.value;
   const endMatch=acts?.find(a=>a.id===slot.action.replace('_start','_end'));
   slot.endAction=endMatch&&endMatch.id!==slot.action?endMatch.id:'';
  };

  const rm=document.createElement('button');
  rm.type='button';
  rm.textContent='移除';
  rm.disabled=customSlots.length<=2;
  rm.onclick=()=>{
   if(customSlots.length<=2)return;
   customSlots.splice(idx,1);
   customKey='';
   renderCustomBuilder();
  };

  row.append(num,charSel,actSel,rm);
  frag.append(row);
 });
 root.replaceChildren(frag);
 el<HTMLButtonElement>('multiAddSlot').disabled=customSlots.length>=4;
}

function syncFilterVisibility(){
 for(const btn of document.querySelectorAll<HTMLButtonElement>('#multiFilterTabs [data-multi-filter]')){
  btn.setAttribute('aria-pressed',String(btn.dataset.multiFilter===activeFilter));
 }
 el('multiSectionPresets').hidden=activeFilter==='furniture'||activeFilter==='custom';
 el('multiSectionCustom').hidden=activeFilter==='official'||activeFilter==='furniture';
 el('multiSectionFurniture').hidden=activeFilter==='official'||activeFilter==='custom';
}

export function setupMultiActions(command:typeof send,preview:CafeHoverPreview){
 send=command;
 hoverPreview=preview;
 el('multiReplay').onclick=()=>scene?.replayMultiCast();
 el('multiResetView').onclick=()=>scene?.setView(0,0,0);
 el('multiShowDesktop').onclick=()=>void showCurrentOnDesktop();
 el('multiBackPet').onclick=()=>void send('cafe-show','');
 const sp=el<HTMLInputElement>('multiSpacing');
 sp.value=String(spacing);
 el('multiSpacingVal').textContent=spacing.toFixed(2)+'m';
 sp.oninput=()=>{
  spacing=Number(sp.value);
  el('multiSpacingVal').textContent=spacing.toFixed(2)+'m';
  applySpacing();
 };
 el('multiSearch').addEventListener('input',()=>{renderPresets();renderMultiFurniture();});
 for(const btn of document.querySelectorAll<HTMLButtonElement>('#multiFilterTabs [data-multi-filter]')){
  btn.onclick=()=>{
   activeFilter=(btn.dataset.multiFilter as typeof activeFilter)||'all';
   syncFilterVisibility();
  };
 }
 el('multiAddSlot').onclick=()=>{
  if(customSlots.length>=4||!state?.characters.length)return;
  const used=new Set(customSlots.map(s=>s.actor));
  const nextChar=state.characters.find(c=>!used.has(c.id))||state.characters[0];
  customSlots.push({actor:nextChar.id,action:'idle',endAction:''});
  customKey='';
  renderCustomBuilder();
 };
 el('multiPreviewCustom').onclick=()=>previewCustomCombo(false);
 el('multiDesktopCustom').onclick=()=>previewCustomCombo(true);

 const page=el('page-multi-actions');
 new MutationObserver(()=>{
  const visible=pageVisible();
  if(visible){
   // Paint tab UI immediately first, then hydrate WebGL & secondary lists on next frame so switching tabs never freezes!
   renderPresets();
   requestAnimationFrame(()=>{
    if(!pageVisible())return;
    if(!currentLayout&&state){
     const installed=new Set(state.characters.map(c=>c.id));
     const first=MULTI_ACTION_PRESETS.find(p=>p.members.every(m=>installed.has(m.actor)));
     if(first)selectPreset(first,false);
    }
    const sc=ensureScene();
    if(sc){sc.pause(false);sc.resize();}
    renderMultiFurniture();
    renderCustomBuilder();
   });
  }else{
   scene?.pause(true);
  }
 }).observe(page,{attributes:true,attributeFilter:['hidden']});
 window.addEventListener('pagehide',()=>scene?.dispose());
 syncFilterVisibility();
}

export function renderMultiActions(value:PanelState){
 state=value;
 if(scene)scene.settings=value.settings;
 const installed=new Set(value.characters.map(c=>c.id));
 const presetCount=MULTI_ACTION_PRESETS.filter(p=>p.members.every(m=>installed.has(m.actor))).length;
 const furnCount=value.furnitureCatalog.reduce((n,item)=>n+item.variants.filter(v=>v.multi||v.participants.length>=2).length,0);
 el('multiActionsCount').textContent=`${presetCount} 组联动动作 · ${furnCount} 组多人家具`;
 if(pageVisible()){
  if(!currentLayout){
   const first=MULTI_ACTION_PRESETS.find(p=>p.members.every(m=>installed.has(m.actor)));
   if(first)selectPreset(first,false);
  }
  renderPresets();
  renderMultiFurniture();
  renderCustomBuilder();
 }
}
