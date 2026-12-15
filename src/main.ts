import {blankCafeStore,validateCafe,type CafeLayout,type CafeRef,type CafeStore,type CafeView} from './cafe-layout';
import {evaluateCafeComfort} from './cafe-comfort';
import {currentVisitSlot,rollVisitRoster} from './cafe-visit';
import {PopupMenu} from './popup-menu';
import {characterGroup} from './library';
import {buildFurnitureCatalog,characterMeta,isRecruitableCharacter,type EmptyFurnitureRecord} from './catalog';
import { app, BrowserWindow, ipcMain, Menu, Tray, nativeImage, screen, powerMonitor, dialog, net, protocol, type MenuItemConstructorOptions } from 'electron';
import { randomUUID } from 'node:crypto';
import { readFileSync, writeFileSync, renameSync, mkdirSync, readdirSync, appendFileSync,copyFileSync,existsSync } from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { checkModelFile, readModelFile } from './model-file';
import {defaultProfile,normalizeProfile,pickEntry,stepError,type ActionEntry,type PlaybackStatus,type PlaybackRequest} from './activities';
import {startupStatus,setStartup,relocateStartup,startupAppId} from './startup';
import {RangeEditor} from './range-editor';
import {installWheelForwarding} from './wheel-forwarder';
import {OtherAudioMonitor} from './audio-monitor';
import { defaults, normalizeSettings, clampSize, viewportBounds, cafeWindowSize, fitWindow, roamLimits, validateCharacter, type Settings, type Character, type Point, type PanelCatalog, type PanelUpdate, type Furniture, type FurnitureCatalogItem } from './shared';

const isolatedData=process.env.BA_TEST_DATA?path.resolve(process.env.BA_TEST_DATA):!app.isPackaged?path.join(app.getAppPath(),'.dev-profile'):undefined;
if(isolatedData){mkdirSync(isolatedData,{recursive:true});app.setPath('userData',isolatedData);}
protocol.registerSchemesAsPrivileged([{scheme:'ba-thumbnail',privileges:{standard:true,secure:true}}]);
let win: BrowserWindow;
let tray: Tray;
let settings: Settings = normalizeSettings({});
let configPath: string;
let cafes=blankCafeStore();
let liveCafe:CafeLayout|null=null;
let cafePath='';
let savedCafeJson='';
const activeCafe=()=>liveCafe||cafes.layouts.find(l=>l.id===cafes.active);
const inCafeMode=()=>Boolean(liveCafe||cafes.active);
const cafeView=():CafeView=>({yaw:cafes.yaw||0,pitch:cafes.pitch||0,roll:cafes.roll||0});
const windowPrefs=()=>inCafeMode()?cafes:settings;
function writeCafes(next:CafeStore){
 const json=JSON.stringify(next);if(json===savedCafeJson)return;
 writeFileSync(cafePath+'.tmp',json);renameSync(cafePath+'.tmp',cafePath);savedCafeJson=json;
}
function loadDesktopPage(cafe:boolean){
 pauseAutomatic();cancelPlayback(false);rangeEditor?.close();furniture=undefined;dragOrigin=null;failed=false;loadError=undefined;
 hit=true;activity='loading';recover();applyHit();
 void win.loadFile(path.join(__dirname,cafe?'cafe-desktop.html':'index.html')).catch(e=>{if(!String(e).includes('ERR_ABORTED'))console.error(e);});
 setVisible(true);refreshMenu();updatePanel();
}
function setCafeView(yaw:number,pitch:number,roll:number){
 if(!Number.isFinite(yaw)||!Number.isFinite(pitch)||!Number.isFinite(roll))return;
 cafes={...cafes,yaw,pitch,roll};
 persist();
 if(inCafeMode()&&windowAlive())win.webContents.send('cafe:view',cafeView());
 updatePanel();
}
function setLiveCafe(input:CafeLayout|null){
 if(!input){
  if(!liveCafe)return;
  liveCafe=null;
  if(cafes.active&&!failed&&windowAlive()){win.webContents.send('cafe:layout',activeCafe());refreshMenu();updatePanel();}
  else loadDesktopPage(Boolean(cafes.active));
  return;
 }
 const validated=validateCafe(input);
 const alreadyCafe=inCafeMode();
 liveCafe=validated;
 if(alreadyCafe&&!failed&&windowAlive()){win.webContents.send('cafe:layout',liveCafe);win.webContents.send('cafe:view',cafeView());setVisible(true);refreshMenu();updatePanel();return;}
 loadDesktopPage(true);
}
function cafeMode(id:string){
 if(id&&!cafes.layouts.some(l=>l.id===id))throw Error('布局不存在');
 const alreadyCafe=inCafeMode();
 liveCafe=null;
 const next={...cafes,active:id};writeCafes(next);cafes=next;
 if(id&&alreadyCafe&&!failed&&windowAlive()){win.webContents.send('cafe:layout',activeCafe());win.webContents.send('cafe:view',cafeView());setVisible(true);updatePanel();refreshMenu();return;}
 loadDesktopPage(Boolean(id));
}
const charModelCache=new Map<string,{character:Character;model:ArrayBuffer}>();
async function cafeAsset(ref:CafeRef){
 if(!ref||typeof ref!=='object')throw Error('无效家具');
 if('character' in ref){
  if(!costumeDirectories.has(ref.character))throw Error('缺少角色 '+String(ref.character));
  const hit=charModelCache.get(ref.character);
  if(hit){
   charModelCache.delete(ref.character);
   charModelCache.set(ref.character,hit);
   return hit;
  }
  const manifest=validateCharacter(JSON.parse(readFileSync(path.join(characterRootPath(),ref.character,'character.json'),'utf8')));
  const entry={character:manifest,model:await readModelFile(path.join(characterRootPath(),ref.character,manifest.model))};
  charModelCache.set(ref.character,entry);
  if(charModelCache.size>10){
   const oldest=charModelCache.keys().next().value;
   if(oldest!==undefined)charModelCache.delete(oldest);
  }
  return entry;
 }
 if('empty' in ref){if(!emptyFurnitureMap.has(ref.empty))throw Error('缺少无人家具 '+String(ref.empty));return asset('__empty__:'+ref.empty);}
 if(!costumeDirectories.has(ref.actor))throw Error('缺少角色 '+String(ref.actor));
 const manifest=validateCharacter(JSON.parse(readFileSync(path.join(characterRootPath(),ref.actor,'character.json'),'utf8')));
 const item=manifest.furniture?.find(f=>f.id===ref.interaction);
 if(!item)throw Error('缺少家具互动 '+String(ref.interaction));
 return {character:manifest,furniture:item,model:await readModelFile(path.join(characterRootPath(),ref.actor,item.model))};
}
function saveLayout(input:CafeLayout){
 const l=validateCafe(input),old=cafes.layouts.find(v=>v.id===l.id);
 const catalog=new Map(furnitureCatalogCache.map(v=>[v.id,v]));
 for(const [field,type] of [['floor','Floor'],['wall','Wallpaper'],['background','Background'],['fieldStage','FieldStage']] as const)
  if(l[field]&&l[field]!==old?.[field]&&catalog.get(l[field])?.subCategory!==type)throw Error('房间装饰不存在');
 for(const i of l.items){
  const prev=old?.items.find(v=>v.id===i.id),entry=catalog.get(i.base);
  if(prev?.base===i.base&&prev.empty===i.empty&&prev.actor===i.actor&&prev.interaction===i.interaction)continue;
  if(!entry||entry.category==='Interiors'||(i.empty&&!entry.emptyVariants?.some(v=>v.id===i.empty))||
   (i.actor&&!entry.variants.some(v=>v.participants.some(p=>p.characterId===i.actor&&p.furnitureId===i.interaction)))||(!i.empty&&!i.actor))throw Error('家具或角色互动不属于当前目录');
 }
 const next={...cafes,layouts:old?cafes.layouts.map(v=>v.id===l.id?l:v):[...cafes.layouts,l]};
 writeCafes(next);cafes=next;if(cafes.active===l.id)cafeMode(l.id);
}
let saveTimer: NodeJS.Timeout | undefined;
let dragOrigin: { mouse: Point; window: Point } | null = null;
let hit = true;
let ignoringMouse: boolean | undefined;
let failed = false;
let character: Character | null = null;
let furniture: Furniture | undefined;
let loadError: string | undefined;
let costumes: (Pick<Character, 'name' | 'aliases' | 'modelKind'> & { directory: string; furniture: Furniture[] })[] = [];
const costumeDirectories = new Set<string>();
let emptyFurnitureList: EmptyFurnitureRecord[] = [];
let emptyFurnitureMap = new Map<string, EmptyFurnitureRecord>();
let furnitureCatalogCache: FurnitureCatalogItem[] = [];
let panel: BrowserWindow | null = null;
let furnitureVideo: BrowserWindow | null = null;
let playingFurnitureVideo: string | undefined;
let activity = 'loading';
let menuOpen = false;
let nextRandom = 0, nextWalk = 0, suspended = false;
let walk: { x: number; y: number; destination: number; direction: number; testing?: boolean; delay?: number } | null = null;
let anchor: Point | null = null;
let motionLast = Date.now();
let playbackToken=0,sequence:{entry:ActionEntry;index:number;returnFurnitureId?:string}|undefined,playback:PlaybackStatus|undefined;
let durations:Record<string,number>={},lastRandom:Record<string,string>={};
let rangeEditor:RangeEditor;
let popupMenu:PopupMenu;
let audioMonitor:OtherAudioMonitor|undefined;
let otherAudioMuted=false;
let quitting=false,cleanedUp=false,editorDirty=false;
let ticker:NodeJS.Timeout|undefined,metricsTimer:NodeJS.Timeout|undefined;
app.setAppUserModelId(startupAppId);
const windowAlive=()=>!!win&&!win.isDestroyed()&&!win.webContents.isDestroyed();
const isOtherAudioMuting=()=>settings.soundEnabled&&settings.muteWhenOtherAudio&&otherAudioMuted;
function applyExternalAudioMute(notifyPanel=true){
 const muted=isOtherAudioMuting();
 if(!quitting&&windowAlive()){
  win.webContents.setAudioMuted(muted);
  win.webContents.send('pet:other-audio',muted);
 }
 if(furnitureVideo&&!furnitureVideo.isDestroyed()){
  furnitureVideo.webContents.setAudioMuted(!settings.soundEnabled||settings.bgmVolume===0||muted);
 }
 if(notifyPanel)updatePanel();
}
function syncAudioMonitor(){
 audioMonitor?.setEnabled(!quitting&&!suspended&&settings.soundEnabled&&settings.muteWhenOtherAudio);
}
function cleanup(){
 if(cleanedUp)return;cleanedUp=true;
 clearInterval(ticker);clearInterval(metricsTimer);clearTimeout(saveTimer);
 audioMonitor?.dispose();
 if(windowAlive()){const b=win.getBounds();windowPrefs().position={x:b.x,y:b.y};}
 walk=null;dragOrigin=null;sequence=undefined;rangeEditor?.close();popupMenu?.close();
 if(configPath)saveNow();if(tray&&!tray.isDestroyed())tray.destroy();
}
const displayLayout=()=>JSON.stringify(screen.getAllDisplays().map(d=>({id:d.id,bounds:d.bounds,workArea:d.workArea,scale:d.scaleFactor})).sort((a,b)=>a.id-b.id));
const onscreen=()=>screen.getAllDisplays().some(d=>{const b=win.getBounds(),a=d.workArea;return b.x+b.width>a.x&&b.x<a.x+a.width&&b.y+b.height>a.y&&b.y<a.y+a.height;});
function profile(){return settings.profiles[settings.character] ||= defaultProfile(character!);}
function characterRootPath() {
 return process.env.BA_CHARACTERS || (app.isPackaged ? path.join(process.resourcesPath, 'characters') : path.join(app.getAppPath(), 'characters'));
}
function furnitureRootPath() {
 return process.env.BA_FURNITURE || (app.isPackaged ? path.join(process.resourcesPath, 'furniture') : path.join(app.getAppPath(), 'furniture'));
}
function loadEmptyFurniture() {
 emptyFurnitureList = []; emptyFurnitureMap = new Map();
 try {
  const root = furnitureRootPath();
  const catalogPath = path.join(root, 'catalog.json');
  if (!existsSync(catalogPath)) return;
  const parsed = JSON.parse(readFileSync(catalogPath, 'utf8'));
  if (!Array.isArray(parsed)) return;
  for (const item of parsed) {
   if (item && typeof item.id === 'string' && typeof item.model === 'string' && /^[\w-]+\.glb$/i.test(item.model)) {
    const file = path.join(root, 'models', item.model);
    if (!existsSync(file) && !existsSync(file + '.gz')) continue;
    emptyFurnitureList.push(item as EmptyFurnitureRecord);
    emptyFurnitureMap.set(item.id, item as EmptyFurnitureRecord);
   }
  }
 } catch { /* Empty furniture catalog is optional if not installed. */ }
}
function standaloneFurnitureOf(entry: EmptyFurnitureRecord): Furniture {
 return { id: '__empty__:' + entry.id, name: `${entry.name}（${entry.variantLabel || '无人'}）`, model: '__empty__/' + entry.model, clip: entry.clip, duration: entry.duration, yaw: entry.yaw, mouthEvents: [], standalone: true, sourceTimeline: entry.sourceTimeline, clickVideo: !!furnitureVideoPath(entry) };
}
function furnitureVideoPath(entry: EmptyFurnitureRecord) {
 if (!entry.video || !/^f\d+\.mp4$/.test(entry.video) || entry.video !== entry.id + '.mp4') return undefined;
 const file = path.join(furnitureRootPath(), 'media', entry.video);
 return existsSync(file) ? file : undefined;
}
function openFurnitureVideo(entry: EmptyFurnitureRecord) {
 const file = furnitureVideoPath(entry);
 if (!file) return;
 if (!furnitureVideo || furnitureVideo.isDestroyed()) {
  furnitureVideo = new BrowserWindow({width:960,height:580,minWidth:400,minHeight:260,backgroundColor:'#10151c',
   autoHideMenuBar:true,title:entry.name,webPreferences:{contextIsolation:true,nodeIntegration:false,sandbox:true,autoplayPolicy:'no-user-gesture-required'}});
  furnitureVideo.setMenu(null);
  furnitureVideo.webContents.setWindowOpenHandler(() => ({action:'deny'}));
  furnitureVideo.webContents.on('will-navigate', event => event.preventDefault());
  furnitureVideo.on('page-title-updated', event => event.preventDefault());
  furnitureVideo.on('closed', () => { furnitureVideo = null; playingFurnitureVideo = undefined; });
 }
 furnitureVideo.setTitle(entry.name);
 furnitureVideo.webContents.setAudioMuted(!settings.soundEnabled || settings.bgmVolume === 0 || isOtherAudioMuting());
 furnitureVideo.show();
 const player = furnitureVideo, url = pathToFileURL(file).href;
 if (playingFurnitureVideo === url) return;
 playingFurnitureVideo = url;
 void player.loadFile(path.join(__dirname,'furniture-video.html'), {query:{video:url, volume:String(settings.bgmVolume)}}).catch(error => {
  if (!quitting && !player.isDestroyed() && !String(error).includes('ERR_ABORTED')) {
   player.close();
   loadError = '无法读取本地家具视频。';
   console.error(error);
   updatePanel();
  }
 });
}
async function asset(furnitureId?:string){
 const selected = character;
 if(!selected)throw Error('角色未加载');
 if(furnitureId?.startsWith('__empty__:')){
  const baseId=furnitureId.slice('__empty__:'.length);
  const entry=emptyFurnitureMap.get(baseId);
  if(!entry)throw Error('无人家具不存在');
  const model = await readModelFile(path.join(furnitureRootPath(),'models',entry.model));
  return {character:selected,furniture:standaloneFurnitureOf(entry),model};
 }
 const f=furnitureId?selected.furniture?.find(f=>f.id===furnitureId):undefined;if(furnitureId&&!f)throw Error('家具不存在');
 const model = await readModelFile(path.join(characterRootPath(),settings.character,f?.model||selected.model));
 return {character:selected,furniture:f,model};
}
function audioAsset(clip:string,actor=settings.character):ArrayBuffer|null{
 if(typeof clip!=='string'||!/^(?:voice\/)?[a-z0-9_ .-]+\.(?:ogg|wav)$/i.test(clip)||clip.includes('..'))return null;
 const charRoot=process.env.BA_CHARACTERS||(app.isPackaged?path.join(process.resourcesPath,'characters'):path.join(app.getAppPath(),'characters'));
 const audioRoot=process.env.BA_AUDIO||(app.isPackaged?path.join(process.resourcesPath,'audio'):path.join(app.getAppPath(),'audio'));
 for(const p of [actor?path.join(charRoot,actor,'audio',clip):'',path.join(audioRoot,clip)]){
  if(p&&existsSync(p)){try{const b=readFileSync(p);return b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength) as ArrayBuffer;}catch{}}
 }
 return null;
}
let voiceCache: { character: Character | null; entries: import('./shared').VoiceEntry[] } | undefined;
function currentVoices() {
 if (voiceCache && voiceCache.character === character) return voiceCache.entries;
 const clips = new Set<string>();
 const schedules = [...Object.values(character?.audio || {}), ...(character?.furniture || []).map(f => f.audio || [])];
 for (const events of schedules) for (const event of events) {
  for (const clip of [event.clip, ...(event.variants || [])]) if (clip.startsWith('voice/')) clips.add(clip);
 }
 const roots = [process.env.BA_AUDIO || (app.isPackaged ? path.join(process.resourcesPath,'audio') : path.join(app.getAppPath(),'audio')),
  path.join(characterRootPath(),settings.character,'audio')];
 const prefixes = new Set<string>();
 for (const clip of clips) {
  const prefix = clip.match(/^voice\/(.+?)_(?:battle|cafe|formation|exskill|growup|lobby|commonskill|title|memorial)(?:_|\.)/i)?.[1];
  if (prefix) prefixes.add(prefix);
 }
 for (const match of character?.source.description.matchAll(/\bCH\d{4}\b/gi) || []) prefixes.add(match[0].toLowerCase());
 if (prefixes.size) for (const root of roots) {
  const directory = path.join(root,'voice');
  if (!existsSync(directory)) continue;
  for (const file of readdirSync(directory)) {
   if (/^[\w-]+\.(ogg|wav)$/i.test(file) && [...prefixes].some(prefix => file.toLowerCase().startsWith(prefix.toLowerCase()+'_'))) clips.add('voice/'+file);
  }
 }
 const entries = [...clips].sort().map(clip => ({ clip, label: path.basename(clip, path.extname(clip)) }));
 voiceCache = { character, entries };
 return entries;
}
function cancelPlayback(restore=true){playbackToken++;sequence=undefined;playback=undefined;if(restore){furniture=undefined;if(settings.lastFurniture){settings.lastFurniture='';persist();}activity='pending';win.webContents.send('pet:playback',{token:playbackToken} satisfies PlaybackRequest);}deferAutomatic();updatePanel();}
function nextStep(){
 if(!sequence)return;const step=sequence.entry.steps[sequence.index];
 if(!step){if(sequence.returnFurnitureId)switchFurniture(sequence.returnFurnitureId);else cancelPlayback();return;}
 const token=++playbackToken;furniture=step.kind==='furniture'?character?.furniture?.find(f=>f.id===step.id):undefined;
 playback={token,entry:sequence.entry.name,index:sequence.index,total:sequence.entry.steps.length,phase:'loading'};
 win.webContents.send('pet:playback',{token,step,next:sequence.entry.steps[sequence.index+1]} satisfies PlaybackRequest);updatePanel();refreshMenu();
}
function playEntry(entry:ActionEntry,returnFurnitureId?:string){if(!character||entry.steps.some(s=>stepError(s,character!)))throw Error('组合包含不可用动作');pauseAutomatic();cancelPlayback(false);sequence={entry:structuredClone(entry),index:0,returnFurnitureId};loadError=undefined;setVisible(true);nextStep();}
function randomEntry(){const e=pickEntry(profile(),character!,lastRandom[settings.character]);if(!e)throw Error('启用的动作组中没有可用条目');lastRandom[settings.character]=e.id;playEntry(e);}
function deferAutomatic() { nextRandom = Date.now() + settings.randomInterval * 1000 * (0.8 + Math.random() * 0.4); nextWalk = Date.now() + 8000 + Math.random() * 12000; }
function stopWalk() {
  if (!walk) return;
  walk = null;
  if(!windowAlive())return;
  const bounds = win.getBounds(); settings.position = { x: bounds.x, y: bounds.y }; persist();
  win.webContents.send('pet:roam', 0);
}
function pauseAutomatic() { stopWalk(); deferAutomatic(); }
function panelState(): PanelUpdate {
  return { cafes, ready: activity !== 'loading' && !failed, settings, otherAudioMuted: isOtherAudioMuting(), character, voices: currentVoices(), furniture, error: loadError,playback,durations,startup:startupStatus(),range:rangeEditor?.active?{radius:rangeEditor.radius,actual:rangeEditor.actual}:undefined };
}
function panelCatalog(): PanelCatalog {
  return { furnitureCatalog: furnitureCatalogCache, characters: costumes.map(c => {
    const thumbnail = `ba-thumbnail://character/${encodeURIComponent(c.directory)}`;
    const meta = characterMeta(c.directory);
    return { id: c.directory, name: c.name, ...(c.aliases?.length ? { aliases: c.aliases } : {}), modelKind: c.modelKind, school: meta.school, club: meta.club, tags: meta.tags, thumbnail };
  }) };
}
function updatePanel() { if (!quitting && panel && !panel.isDestroyed()&&!panel.webContents.isDestroyed()) panel.webContents.send('panel:state', panelState()); }
function openPanel() {
  pauseAutomatic();
  if (panel && !panel.isDestroyed()) { panel.show(); panel.focus(); return; }
  panel = new BrowserWindow({ width: 1200, height: 820, minWidth: 820, minHeight: 600, title: '蔚蓝档案 · 桌宠设置', backgroundColor: '#eff5fa', autoHideMenuBar: true, webPreferences: { preload: path.join(__dirname, 'panel-preload.cjs'), contextIsolation: true, nodeIntegration: false, sandbox: true } });
  panel.webContents.on('will-prevent-unload',event=>{if(quitting||dialog.showMessageBoxSync(panel!,{type:'question',buttons:['继续编辑','放弃修改'],defaultId:0,cancelId:0,message:'当前编辑内容尚未保存，是否放弃修改？'})===1){editorDirty=false;event.preventDefault();}});
  panel.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  panel.webContents.on('before-input-event',(event,input)=>{if(input.type==='keyDown'&&input.key==='Escape'&&rangeEditor?.active){event.preventDefault();rangeEditor.close();}});
  panel.webContents.on('will-navigate', e => e.preventDefault());
  panel.on('closed', () => { panel = null; editorDirty=false; if(liveCafe&&!liveCafe.multiCast?.length)setLiveCafe(null); deferAutomatic(); });
  void panel.loadFile(path.join(__dirname, 'panel.html'));
}
function actionMenu(): MenuItemConstructorOptions[] {
  const groups = new Map<string, MenuItemConstructorOptions[]>();
  for (const action of character?.actions || []) {
    const group = action.category || '常用';
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group)!.push({ label: action.label, id: `action-${action.id}`, click: () => triggerAction(action.id) });
  }
  return [...(groups.get('常用') || []), ...Array.from(groups).filter(([name]) => name !== '常用').map(([label, submenu]) => ({label, submenu}))];
}
function triggerAction(id: string) {playEntry({id:'manual',name:character?.actions?.find(a=>a.id===id)?.label||id,steps:[{kind:'action',id,mode:'count',value:1,gap:0}]});}
function switchFurniture(id?: string) {
  const selected = id ? character?.furniture?.find(f => f.id === id) : undefined;
  if (!character || (id && !selected) || (activity === 'loading' && !failed)) return;
  pauseAutomatic();cancelPlayback(false);furniture=selected;settings.lastFurniture=selected?selected.id:'';persist();loadError=undefined;failed=false;setVisible(true);
  win.webContents.send('pet:playback',{token:playbackToken,step:selected?{kind:'furniture',id:selected.id,mode:'count',value:1,gap:0}:undefined,continuous:!!selected} satisfies PlaybackRequest);updatePanel();refreshMenu();return;
}
function switchEmptyFurniture(baseId: string) {
  const entry = emptyFurnitureMap.get(baseId);
  if (!character || !entry || (activity === 'loading' && !failed)) return;
  const wasCafe = inCafeMode();
  if (wasCafe) {
    liveCafe = null;
    const next = { ...cafes, active: '' };
    writeCafes(next);
    cafes = next;
  }
  const selected = standaloneFurnitureOf(entry);
  pauseAutomatic();cancelPlayback(false);furniture=selected;settings.lastFurniture=selected.id;loadError=undefined;failed=false;
  if (wasCafe) {
    dragOrigin = null; hit = true; activity = 'loading'; recover(); applyHit(); persist();
    void win.loadFile(path.join(__dirname, 'index.html')).catch(e => { if (!String(e).includes('ERR_ABORTED')) console.error(e); });
  } else {
    persist();
    win.webContents.send('pet:playback',{token:playbackToken,step:{kind:'furniture',id:selected.id,mode:'count',value:1,gap:0},continuous:true} satisfies PlaybackRequest);
  }
  setVisible(true);updatePanel();refreshMenu();
}
function automaticTick() {
  if(quitting||!windowAlive())return;
  if (inCafeMode()||furniture||sequence||rangeEditor?.active) return;
  const now = Date.now(), dt = Math.min((now - motionLast) / 1000, 0.1); motionLast = now;
  if (suspended || failed || !win.isVisible() || (panel?.isVisible() && !walk?.testing) || menuOpen || dragOrigin || hit || activity === 'loading') { if (walk) pauseAutomatic(); return; }
  if (walk) {
    if (!settings.roaming && !walk.testing) { pauseAutomatic(); return; }
    if (walk.delay && walk.delay > 0) {
      walk.delay = Math.max(0, walk.delay - dt);
      return;
    }
    walk.x += walk.direction * settings.roamSpeed * dt;
    const finished = walk.direction > 0 ? walk.x >= walk.destination : walk.x <= walk.destination;
    if (finished) walk.x = walk.destination;
    win.setBounds({ x: Math.round(walk.x), y: walk.y, ...sizeOf() }, false);
    if (finished) { stopWalk(); nextWalk = now + 8000 + Math.random() * 12000; }
    return;
  }
  if (activity !== 'idle') return;
  if (settings.randomIdle && now >= nextRandom) {
    nextRandom = now + settings.randomInterval * 1000 * (0.8 + Math.random() * 0.4);
    try{randomEntry();}catch{/* An empty enabled pool stays idle. */}
    return;
  }
  if (settings.roaming && onscreen() && now >= nextWalk && character?.actions?.some(a => a.id === 'walk')) {
    const bounds = win.getBounds(); anchor ||= { x: bounds.x, y: bounds.y };
    const area = screen.getDisplayMatching(bounds).workArea;
    const limits = roamLimits(anchor.x, settings.roamRadius, area, sizeOf().width);
    const destination = Math.round(limits.min + Math.random() * (limits.max - limits.min));
    nextWalk = now + 8000 + Math.random() * 12000;
    if (Math.abs(destination - bounds.x) < 24) return;
    walk = { x: bounds.x, y: bounds.y, destination, direction: destination > bounds.x ? 1 : -1, delay: 0.26 };
    win.webContents.send('pet:roam', walk.direction);
  }
}
const sizeOf = () => { if(inCafeMode())return cafeWindowSize(cafes.size, settings); const { width, height } = viewportBounds(settings); return { width, height }; };
function persist() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveNow, 250);
}
function saveNow() {
  try { if(cafePath)writeCafes(cafes);mkdirSync(path.dirname(configPath), { recursive: true }); writeFileSync(configPath + '.tmp', JSON.stringify(settings, null, 2)); renameSync(configPath + '.tmp', configPath); }
  catch (error) { console.error('Settings save failed', error); }
}
function recover(reset = false,force=false) {
  if(quitting||!windowAlive())return;
  pauseAutomatic(); anchor = null;
  const size = sizeOf();
  const layout=displayLayout();force ||= !!settings.displayLayout&&settings.displayLayout!==layout;settings.displayLayout=layout;
  const prefs=windowPrefs();prefs.position = settings.allowOffscreen&&!reset&&!force&&prefs.position?prefs.position:fitWindow(reset ? null : prefs.position, size.width, size.height, screen.getAllDisplays().map(d => d.workArea));
  win.setBounds({ ...prefs.position, ...size });
  persist();
}
function broadcast() { if(quitting||!windowAlive())return;win.webContents.send('pet:settings', settings); updatePanel(); }
let menuTimer: NodeJS.Timeout | undefined;
function scheduleMenuRefresh() {
  clearTimeout(menuTimer);
  menuTimer = setTimeout(() => { menuTimer = undefined; refreshMenu(); updatePanel(); }, 160);
}
function changeSize(size: number) {
  if (!Number.isFinite(size)) return;
  pauseAutomatic();
  if (inCafeMode() && !settings.viewportManual) {
    const next = Math.min(1000, Math.max(180, Math.round(size)));
    if (next === cafes.size) return;
    const prevSize = sizeOf();
    cafes.size = next;
    const nextSize = sizeOf();
    if (cafes.position) {
      cafes.position = {
        x: Math.round(cafes.position.x + (prevSize.width - nextSize.width) / 2),
        y: Math.round(cafes.position.y + (prevSize.height - nextSize.height) / 2),
      };
    }
    recover();
    scheduleMenuRefresh();
    return;
  }
  const next = clampSize(size);
  if (next === settings.size) return;
  const prevSize = sizeOf();
  settings.size = next;
  const nextSize = sizeOf();
  if (windowAlive() && (nextSize.width !== prevSize.width || nextSize.height !== prevSize.height)) {
    const b = win.getBounds();
    windowPrefs().position = {
      x: Math.round(b.x + (prevSize.width - nextSize.width) / 2),
      y: Math.round(b.y + (prevSize.height - nextSize.height) / 2),
    };
  }
  recover();
  broadcast();
  refreshMenu();
}
function applyHit(force=false) {
  const ignore = settings.emptyAreaClickThrough && !(hit || failed || dragOrigin);
  if (!win.isDestroyed() && (force||ignoringMouse !== ignore)) {
    win.setIgnoreMouseEvents(ignore, { forward: true });
    ignoringMouse = ignore;
  }
}
function setVisible(visible: boolean) {
  if(quitting||!windowAlive())return;
  if (!visible) pauseAutomatic();
  if (visible) { win.showInactive(); win.setAlwaysOnTop(settings.alwaysOnTop, 'screen-saver'); }
  else { dragOrigin = null; win.hide(); }
  win.webContents.send('pet:visibility', visible); refreshMenu();
}
function resetOrientation(){
 pauseAutomatic();
 if(inCafeMode()){setCafeView(0,0,0);return;}
 settings.yaw=0;settings.pitch=0;settings.roll=0;persist();broadcast();
}
function setFieldControlMode(mode: 'auto' | 'manual') {
 const cur = activeCafe();
 if (!cur || !cur.fieldStage) return;
 const updated: CafeLayout = { ...cur, mode: mode === 'manual' ? 'visit' : cur.mode, fieldControl: mode };
 if (liveCafe && liveCafe.id === cur.id) {
  liveCafe = updated;
 } else {
  const next = { ...cafes, layouts: cafes.layouts.map(l => (l.id === cur.id ? updated : l)) };
  writeCafes(next);
  cafes = next;
 }
 if (windowAlive()) win.webContents.send('cafe:layout', updated);
 refreshMenu();
 updatePanel();
}
function refreshMenu() {
  if(quitting||!windowAlive())return Menu.buildFromTemplate([]);
  const favoriteActions=character?.actions?.filter(a=>settings.favorites.includes(settings.character+':'+a.id))||[];
  const menu = Menu.buildFromTemplate([
    { label: activeCafe()?.name || (character ? `蔚蓝档案 · ${character.name}` : '蔚蓝档案桌宠'), enabled: false },
    { type: 'separator' },
    { id: 'open-panel', label: '角色与动作面板…', click: openPanel },
    { id: 'costumes', label: '角色／服装', submenu: costumes.map(costume => ({ id: `costume-${costume.directory}`, label: costume.name, type: 'radio' as const, checked: costume.directory === settings.character, click: () => switchCostume(costume.directory) })) },
    {id:'favorite-actions',label:'常用动作',enabled:!inCafeMode()&&!!character&&!failed,submenu:favoriteActions.length?favoriteActions.map(a=>({id:'favorite-'+a.id,label:a.label,enabled:activity!=='loading',click:()=>triggerAction(a.id)})):[{label:'在动作面板点击星号添加',enabled:false}]},
    { id: 'actions', label: '动作', enabled: !inCafeMode() && !!character && !failed, submenu: actionMenu() },
    { id: 'furniture', label: '家具互动', enabled: !inCafeMode() && !!character, submenu: [...(character?.furniture || []).map(f => ({ id: `furniture-${f.id}`, label: f.name, type: 'radio' as const, checked: furniture?.id === f.id, enabled: activity !== 'loading', click: () => switchFurniture(f.id) })), { label: '收起家具，恢复桌宠', id: 'furniture-close', enabled: !!furniture && (activity !== 'loading' || failed), click: () => switchFurniture() }] },
    { id:'visibility', label: win.isVisible() ? '隐藏桌宠' : '显示桌宠', click: () => setVisible(!win.isVisible()) },
    { id: 'always-on-top', label: '始终置顶', type: 'checkbox', checked: settings.alwaysOnTop, click: item => { settings.alwaysOnTop = item.checked; win.setAlwaysOnTop(item.checked, 'screen-saver'); persist(); broadcast(); } },
    { id: 'size', label: inCafeMode()?'咖啡馆大小':'角色大小', submenu: (inCafeMode()?[320,440,560,720]:[200,280,360,440]).map(size => ({ label: `${size} 像素`, type: 'radio' as const, checked: (inCafeMode()?cafes.size:settings.size) === size, click: () => changeSize(size) })) },
    { id:'orientation', label:'XYZ 旋转', submenu:[
      ...(['pitch','yaw','roll'] as const).flatMap((axis,index)=>[-1,1].map(sign=>({id:`rotate-${axis}-${sign}`,label:`${['X · 俯仰','Y · 水平','Z · 侧倾'][index]} ${sign>0?'+':'−'}15°`,click:()=>{pauseAutomatic();if(inCafeMode()){const v=cafeView();v[axis]+=sign*Math.PI/12;setCafeView(v.yaw,v.pitch,v.roll);}else{settings[axis]+=sign*Math.PI/12;persist();broadcast();}}}))),
      {id:'view-reset',label:'恢复角度',click:resetOrientation}
    ]},
    { id:'recover', label:'找回桌宠', click:()=>{recover(true);setVisible(true);} },
    { id: 'help', label: '操作说明', click: () => { void dialog.showMessageBox(win, { title: '蔚蓝档案桌宠', message: '左键拖动：移动桌宠\n单击：互动动作\n滚轮：调整大小\nShift＋拖动：水平旋转\nCtrl＋上下拖动：X 轴旋转\nAlt＋左右拖动：Z 轴旋转\n三轴可连续旋转多圈\n右键：菜单\n\n空白区域鼠标穿透。系统托盘可找回、隐藏或退出。', type: 'info' }); } },
    { type: 'separator' },
    ...(inCafeMode()&&activeCafe()?.fieldStage?[{
      id:'field-control',
      label:'探索操控模式',
      submenu:[
        {id:'field-control-auto',label:'自动巡游互动',type:'radio' as const,checked:(activeCafe()?.fieldControl||'auto')==='auto',click:()=>setFieldControlMode('auto')},
        {id:'field-control-manual',label:'手动探索操控（点地 / WASD / E）',type:'radio' as const,checked:activeCafe()?.fieldControl==='manual',click:()=>setFieldControlMode('manual')},
      ],
    }]:[]),
    ...(inCafeMode()?[{id:'return-pet',label:'返回角色桌宠',click:()=>cafeMode('')}]:[]),
    { id: 'quit', label: '退出', click: () => app.quit() }
  ]);
  menu.on('menu-will-show', () => { pauseAutomatic(); menuOpen = true; });
  menu.on('menu-will-close', () => { menuOpen = false; deferAutomatic(); });
  tray.setContextMenu(menu);
  return menu;
}
function switchCostume(directory: string, initialFurnitureId?: string) {
  if (!costumes.some(c => c.directory === directory)) return;
  const wasCafe = inCafeMode();
  if (!wasCafe && directory === settings.character && !failed && !initialFurnitureId) return;
  if (!wasCafe && directory === settings.character && !failed && initialFurnitureId) {
    switchFurniture(initialFurnitureId);
    return;
  }
  if (wasCafe) {
    liveCafe = null;
    const next = { ...cafes, active: '' };
    writeCafes(next);
    cafes = next;
  }
  pauseAutomatic();
  cancelPlayback(false);rangeEditor?.close();durations={};
  const previousActivity = activity; activity = 'loading';
  const previous = { character, loadError, failed, directory: settings.character };
  loadCharacter(directory);
  if (failed) {
    const message = loadError || '服装加载失败';
    ({ character, loadError, failed } = previous); settings.character = previous.directory;
    activity = previousActivity; updatePanel();
    refreshMenu(); void dialog.showMessageBox(win, { type: 'error', message }); return;
  }
  furniture = initialFurnitureId ? character?.furniture?.find(f => f.id === initialFurnitureId) : undefined;
  settings.lastFurniture = furniture ? furniture.id : '';
  dragOrigin = null; hit = true; if (wasCafe) recover(); applyHit(); persist();
  // Reload releases the old WebGL context; when leaving cafe mode, load index.html directly so cafe-desktop.html never reloads with empty cafes.active.
  if (wasCafe) {
    void win.loadFile(path.join(__dirname, 'index.html')).catch(e => { if (!String(e).includes('ERR_ABORTED')) console.error(e); });
  } else {
    win.webContents.reload();
  }
  setVisible(true); refreshMenu(); updatePanel();
}
function loadCharacter(requested?: string) {
  character = null; loadError = undefined; failed = false;
  const root = characterRootPath();
  const errors: string[] = [];
  try {
    if (!requested) {
      costumes = [];
      costumeDirectories.clear();
      for (const dir of readdirSync(root, { withFileTypes: true })) {
        if (!dir.isDirectory()) continue;
        try {
          const candidate = validateCharacter(JSON.parse(readFileSync(path.join(root, dir.name, 'character.json'), 'utf8')));
          costumes.push({ directory: dir.name, name: candidate.name, aliases: candidate.aliases, modelKind: candidate.modelKind, furniture: candidate.furniture || [] });
          costumeDirectories.add(dir.name);
        } catch (error) { errors.push(`${dir.name}: ${String(error)}`); }
      }
      furnitureCatalogCache = buildFurnitureCatalog(costumes, emptyFurnitureList);
    }
    const dirs = requested ? [requested] : [...costumeDirectories].sort((a, b) =>
      Number(b === settings.character) - Number(a === settings.character) || a.localeCompare(b));
    for (const dir of dirs) {
      try {
        const candidate = validateCharacter(JSON.parse(readFileSync(path.join(root, dir, 'character.json'), 'utf8')));
        checkModelFile(path.join(root, dir, candidate.model));
        character = candidate;
        settings.character = dir;profile();return;
      } catch (e) { errors.push(`${dir}: ${String(e)}`); }
    }
  } catch (e) { errors.push(String(e)); }
  loadError = errors.length ? `角色加载失败：\n${errors.join('\n')}` : '尚未安装已验证的原版角色包。\n请将角色包放入 characters 目录后重新启动。';
  failed = true;
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on('second-instance', () => { if (windowAlive()) { recover(); setVisible(true); } });
  app.whenReady().then(() => {
    configPath = path.join(app.getPath('userData'), 'settings.json');
    try { const raw=JSON.parse(readFileSync(configPath,'utf8'));if(raw.version!==2&&!existsSync(configPath+'.v1.bak'))copyFileSync(configPath,configPath+'.v1.bak');settings=normalizeSettings(raw); } catch { /* First launch or damaged config. */ }
    try{relocateStartup(settings);}catch(error){console.error('启动项路径更新失败',error);}
    cafePath=path.join(app.getPath('userData'),'cafes.json');
    if(existsSync(cafePath))try{
     const raw=JSON.parse(readFileSync(cafePath,'utf8'));if(raw.version!==1||!Array.isArray(raw.layouts))throw Error('布局文件格式无效');
     cafes.layouts=raw.layouts.map(validateCafe);cafes.active=cafes.layouts.some(l=>l.id===raw.active)?raw.active:'';
     if(Number.isFinite(raw.size))cafes.size=Math.min(1000,Math.max(180,raw.size));
     if(Number.isFinite(raw.position?.x)&&Number.isFinite(raw.position?.y))cafes.position=raw.position;
     if(Number.isFinite(raw.yaw))cafes.yaw=raw.yaw;
     if(Number.isFinite(raw.pitch))cafes.pitch=raw.pitch;
     if(Number.isFinite(raw.roll))cafes.roll=raw.roll;
     if(raw.bonds&&typeof raw.bonds==='object'){
      const bonds:Record<string,number>={};
      for(const [k,v] of Object.entries(raw.bonds))if(/^[a-z0-9_-]{1,80}$/.test(k)&&typeof v==='number'&&Number.isFinite(v)&&v>=0)bonds[k]=Math.floor(v);
      cafes.bonds=bonds;
     }
     if(raw.visitStates&&typeof raw.visitStates==='object'){
      const states:Record<string,{slotKey:string;rollNonce:number;roster:string[];invitedActor?:string;invitedAt?:number}>={};
      for(const [k,v] of Object.entries(raw.visitStates)){
       if(!/^[a-zA-Z0-9_-]{1,120}$/.test(k)||!v||typeof v!=='object')continue;
       const st=v as Record<string,unknown>;
       if(typeof st.slotKey!=='string'||!Array.isArray(st.roster))continue;
       const roster=st.roster.filter((id):id is string=>typeof id==='string'&&/^[a-z0-9_-]{1,80}$/.test(id)).slice(0,200);
       states[k]={
        slotKey:st.slotKey.slice(0,32),
        rollNonce:typeof st.rollNonce==='number'&&Number.isFinite(st.rollNonce)?Math.max(0,Math.floor(st.rollNonce)):0,
        roster,
        ...(typeof st.invitedActor==='string'&&/^[a-z0-9_-]{1,80}$/.test(st.invitedActor)?{invitedActor:st.invitedActor}:{}),
        ...(typeof st.invitedAt==='number'&&Number.isFinite(st.invitedAt)&&st.invitedAt>0?{invitedAt:Math.floor(st.invitedAt)}:{}),
       };
      }
      cafes.visitStates=states;
     }
    }catch(err){copyFileSync(cafePath,cafePath+'.bak');cafes=blankCafeStore();console.error(err);}
    loadEmptyFurniture();
    loadCharacter();
    if (!settings.rememberLastScene) {
      cafes.active = '';
      furniture = undefined;
    } else if (!cafes.active && settings.lastFurniture) {
      if (settings.lastFurniture.startsWith('__empty__:')) {
        const entry = emptyFurnitureMap.get(settings.lastFurniture.slice('__empty__:'.length));
        if (entry) furniture = standaloneFurnitureOf(entry);
      } else {
        furniture = character?.furniture?.find(f => f.id === settings.lastFurniture);
      }
    }
    protocol.handle('ba-thumbnail', request => {
      const url = new URL(request.url);
      const directory = decodeURIComponent(url.pathname.slice(1));
      if (url.hostname !== 'character' || !costumeDirectories.has(directory)) return new Response(null, {status:404});
      const file = path.join(characterRootPath(), directory, 'thumbnail.png');
      return net.fetch(pathToFileURL(file).href).catch(() => new Response(null, {status:404}));
    });
    win = new BrowserWindow({ ...sizeOf(), frame: false, transparent: true, resizable: false, maximizable: false, hasShadow: false, skipTaskbar: true, alwaysOnTop: settings.alwaysOnTop, show: false, backgroundColor: '#00000000', webPreferences: { preload: path.join(__dirname, 'preload.cjs'), contextIsolation: true, nodeIntegration: false, sandbox: true, backgroundThrottling: true } });
    installWheelForwarding(win,()=>settings.wheelPassThrough&&!dragOrigin,()=>{if(windowAlive())applyHit(true);});
    audioMonitor = new OtherAudioMonitor(active => { otherAudioMuted = active; applyExternalAudioMute(true); });
    syncAudioMonitor();
    win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
    win.webContents.on('will-navigate', event => event.preventDefault());
    const pixels = Buffer.alloc(24 * 24 * 4);
    for (let y = 0; y < 24; y++) for (let x = 0; x < 24; x++) { const i = (y * 24 + x) * 4; const r = Math.hypot(x - 11.5, y - 11.5); pixels[i] = 240; pixels[i+1] = 180; pixels[i+2] = 50; pixels[i+3] = r > 6 && r < 10 ? 255 : 0; }
    tray = new Tray(nativeImage.createFromBitmap(pixels, { width: 24, height: 24, scaleFactor: 1 }));
    tray.setToolTip('蔚蓝档案桌宠'); tray.on('double-click', () => setVisible(!win.isVisible()));
    popupMenu=new PopupMenu(open=>{menuOpen=open;if(open)pauseAutomatic();else if(!quitting)deferAutomatic();});
    rangeEditor=new RangeEditor(()=>win.getBounds(),()=>updatePanel(),radius=>{settings.roamRadius=radius;persist();broadcast();});
    refreshMenu(); recover();
    // Only the app's main frame may invoke the bridge.
    const trusted = (event: Electron.IpcMainEvent | Electron.IpcMainInvokeEvent) => !quitting&&windowAlive()&&event.sender === win.webContents && event.senderFrame === win.webContents.mainFrame;
    deferAutomatic();
    const panelTrusted = (e: Electron.IpcMainInvokeEvent|Electron.IpcMainEvent) => !quitting&&!!panel&&!panel.isDestroyed() && e.sender === panel.webContents && e.senderFrame === panel.webContents.mainFrame;
    ipcMain.handle('cafe:asset',(e,ref)=>{if(!panelTrusted(e)&&!(trusted(e)&&inCafeMode()))throw Error('Invalid sender');return cafeAsset(ref);});
    ipcMain.handle('cafe:pat',(e,actor)=>{
     if((!panelTrusted(e)&&!(trusted(e)&&inCafeMode()))||typeof actor!=='string'||!costumeDirectories.has(actor))return 0;
     const nextBonds={...(cafes.bonds||{}),[actor]:(cafes.bonds?.[actor]||0)+1};
     cafes={...cafes,bonds:nextBonds};persist();updatePanel();return nextBonds[actor];
    });
    ipcMain.handle('cafe:init',e=>{if(!trusted(e)||!activeCafe())throw Error('布局未启用');return {layout:activeCafe(),view:cafeView(),catalog:furnitureCatalogCache,settings,otherAudioMuted:isOtherAudioMuting()};});
    ipcMain.handle('cafe:audio',(e,actor,clip)=>{if(!trusted(e)||!costumeDirectories.has(actor))return null;const cur=activeCafe();if(!cur)return null;if(cur.mode!=='visit'&&!cur.items.some(i=>i.actor===actor)&&!cur.multiCast?.some(m=>m.actor===actor))return null;return audioAsset(clip,actor);});
    ipcMain.on('panel:dirty',(e,value)=>{if(panelTrusted(e)&&typeof value==='boolean')editorDirty=value;});
    ipcMain.handle('panel:catalog', e => { if (!panelTrusted(e)) throw new Error('Invalid sender'); return panelCatalog(); });
    ipcMain.handle('panel:state', e => { if (!panelTrusted(e)) throw new Error('Invalid sender'); return panelState(); });
    ipcMain.handle('panel:voice', (e, clip: unknown) => {
      if (!panelTrusted(e) || typeof clip !== 'string' || !currentVoices().some(voice=>voice.clip===clip)) throw new Error('语音不可用');
      return audioAsset(clip);
    });
    ipcMain.handle('panel:character-actions', (e, actor: unknown) => {
      if (!panelTrusted(e) || typeof actor !== 'string' || !costumeDirectories.has(actor)) return [];
      try {
        const manifest = validateCharacter(JSON.parse(readFileSync(path.join(characterRootPath(), actor, 'character.json'), 'utf8')));
        return manifest.actions || [];
      } catch {
        return [];
      }
    });
    ipcMain.handle('panel:command', (e, command, value) => {
      if (!panelTrusted(e)) throw new Error('Invalid sender');
      if(command==='cafe-save')saveLayout(value as CafeLayout);
      else if(command==='cafe-visit-state'&&value&&typeof value==='object'){
       const v=value as {layoutId?:unknown;slotKey?:unknown;rollNonce?:unknown;roster?:unknown;invitedActor?:unknown;invitedAt?:unknown};
       if(typeof v.layoutId==='string'&&/^[a-zA-Z0-9_-]{1,120}$/.test(v.layoutId)&&typeof v.slotKey==='string'&&Array.isArray(v.roster)){
        const roster=v.roster.filter((id):id is string=>typeof id==='string'&&costumeDirectories.has(id)).slice(0,200);
        const entry={
         slotKey:v.slotKey.slice(0,32),
         rollNonce:typeof v.rollNonce==='number'&&Number.isFinite(v.rollNonce)?Math.max(0,Math.floor(v.rollNonce)):0,
         roster,
         ...(typeof v.invitedActor==='string'&&costumeDirectories.has(v.invitedActor)?{invitedActor:v.invitedActor}:{}),
         ...(typeof v.invitedAt==='number'&&Number.isFinite(v.invitedAt)&&v.invitedAt>0?{invitedAt:Math.floor(v.invitedAt)}:{}),
        };
        const nextStates={...(cafes.visitStates||{}),[v.layoutId]:entry};
        cafes={...cafes,visitStates:nextStates};
        const idx=cafes.layouts.findIndex(l=>l.id===v.layoutId);
        if(idx>=0&&cafes.layouts[idx].visitSchedule==='auto'){
         const updated={...cafes.layouts[idx],visitors:roster};
         const layouts=cafes.layouts.map((l,i)=>i===idx?updated:l);
         cafes={...cafes,layouts};
         if(cafes.active===v.layoutId&&windowAlive())win.webContents.send('pet:cafe-layout',updated);
        }
        persist();
       }
      }
      else if(command==='cafe-show'&&typeof value==='string')cafeMode(value);
      else if(command==='cafe-preview')setLiveCafe(value?value as CafeLayout:null);
      else if(command==='cafe-view'&&value&&typeof value==='object'){const v=value as Partial<CafeView>;setCafeView(Number(v.yaw??0),Number(v.pitch??0),Number(v.roll??0));}
      else if(command==='cafe-delete'&&typeof value==='string'){
       if(value===cafes.active)cafeMode('');
       const nextStates={...(cafes.visitStates||{})};delete nextStates[value];
       const next={...cafes,layouts:cafes.layouts.filter(v=>v.id!==value),visitStates:nextStates};writeCafes(next);cafes=next;
      }
      else if(command==='cafe-delete-many'&&Array.isArray(value)){
       const drop=new Set(value.filter((v):v is string=>typeof v==='string'&&v.length>0));
       if(drop.size){
        if(cafes.active&&drop.has(cafes.active))cafeMode('');
        const nextStates={...(cafes.visitStates||{})};
        for(const id of drop)delete nextStates[id];
        const next={...cafes,layouts:cafes.layouts.filter(v=>!drop.has(v.id)),visitStates:nextStates};
        writeCafes(next);cafes=next;
       }
      }
      else if(command==='cafe-duplicate-many'&&Array.isArray(value)){
       const pick=new Set(value.filter((v):v is string=>typeof v==='string'&&v.length>0));
       const copies:CafeLayout[]=[];
       for(const layout of cafes.layouts){
        if(!pick.has(layout.id))continue;
        const cloned=structuredClone(layout);
        cloned.id=randomUUID();
        cloned.name=cloned.name.slice(0,75)+' 副本';
        copies.push(validateCafe(cloned));
       }
       if(copies.length){
        const next={...cafes,layouts:[...cafes.layouts,...copies]};
        writeCafes(next);cafes=next;
       }
      }
      else if(command==='cafe-mode-many'&&value&&typeof value==='object'){
       const v=value as {ids?:unknown;mode?:unknown};
       const nextMode=v.mode==='visit'?'visit':v.mode==='fixed'?'fixed':'';
       const pick=new Set(Array.isArray(v.ids)?v.ids.filter((id):id is string=>typeof id==='string'&&id.length>0):[]);
       if(nextMode&&pick.size){
        const layouts=cafes.layouts.map(l=>pick.has(l.id)?validateCafe({...l,mode:nextMode}):l);
        const next={...cafes,layouts};
        writeCafes(next);cafes=next;
        if(cafes.active&&pick.has(cafes.active)&&windowAlive()){
         const updated=layouts.find(l=>l.id===cafes.active);
         if(updated)win.webContents.send('pet:cafe-layout',updated);
        }
       }
      }
      else if(inCafeMode()&&['action','furniture','preview','test-walk','test-random','range-open'].includes(command))throw Error('请先返回角色桌宠');
      else if (command === 'select' && typeof value === 'string') switchCostume(value);
      else if (command === 'furniture' && typeof value === 'string') switchFurniture(value || undefined);
      else if (command === 'furniture-empty' && typeof value === 'string') switchEmptyFurniture(value);
      else if (command === 'furniture-open' && value && typeof value === 'object' && typeof (value as { characterId?: unknown }).characterId === 'string' && typeof (value as { furnitureId?: unknown }).furnitureId === 'string') {
        const { characterId, furnitureId } = value as { characterId: string; furnitureId: string };
        switchCostume(characterId, furnitureId);
      }
      else if (command === 'action' && typeof value === 'string' && activity !== 'loading' && character?.actions?.some(a => a.id === value)) triggerAction(value);
      else if (command === 'favorite' && typeof value === 'string' && character?.actions?.some(a => a.id === value)) {
        const key = settings.character + ':' + value; settings.favorites = settings.favorites.includes(key) ? settings.favorites.filter(k => k !== key) : [...settings.favorites, key]; persist();
      } else if(command==='favorite-character'&&typeof value==='string'&&costumes.some(c=>c.directory===value)){
        const name=characterGroup(costumes.find(c=>c.directory===value)!.name);settings.favoriteCharacters=settings.favoriteCharacters.includes(name)?settings.favoriteCharacters.filter(n=>n!==name):[...settings.favoriteCharacters,name];persist();
      } else if (command === 'settings' && value && typeof value === 'object') {
        pauseAutomatic();
        const patch:Record<string,unknown>={};for(const key of ['yaw','pitch','roll','contextMenu','actionSort','eyeFollow','randomIdle','randomInterval','roaming','roamRadius','roamSpeed','cafeWalkSpeed','cafeAutoExpandView','cafeShowRawStage','theme','emptyAreaClickThrough','wheelPassThrough','outline','outlineStyle','outlineWidth','furnitureOutline','furnitureOutlineWidth','lighting','shadows','cafeLightColor','cafeTimeMode','cafeCycleMinutes','lightAzimuth','lightElevation','shadowOpacity','cafeUnlimitedVisitors','furnitureClickMode','rememberLastScene','soundEnabled','clickSfx','soundVolume','voiceVolume','bgmVolume','pickupAudioRepeat','muteWhenOtherAudio','voiceMinInterval','fpsLimit','allowOffscreen','playbackSpeed','transitionSpeed','smoothTransition','speedOverrides','size','viewportManual','viewportSize','modelScale','alwaysOnTop'])if(Object.hasOwn(value,key))patch[key]=value[key];
        const oldWin=sizeOf(),oldOffscreen=settings.allowOffscreen;settings=normalizeSettings({...settings,...patch});
        if(inCafeMode()&&!settings.viewportManual&&Object.hasOwn(patch,'size')){
          cafes.size=Math.min(1000,Math.max(180,Math.round(settings.size*1.45)));
        }
        const newWin=sizeOf();
        if(newWin.width!==oldWin.width||newWin.height!==oldWin.height){
          if(windowAlive()){const b=win.getBounds();windowPrefs().position={x:Math.round(b.x+(oldWin.width-newWin.width)/2),y:Math.round(b.y+(oldWin.height-newWin.height)/2)};}
          recover();
        }else if(oldOffscreen!==settings.allowOffscreen)recover();
        if (Object.hasOwn(patch, 'emptyAreaClickThrough')) applyHit();
        syncAudioMonitor();
        applyExternalAudioMute(false);
        if (Object.hasOwn(patch, 'alwaysOnTop')) win.setAlwaysOnTop(settings.alwaysOnTop,'screen-saver');
        persist();deferAutomatic();broadcast();
        const menuKeys=['alwaysOnTop','outline','furnitureOutline','eyeFollow','randomIdle','roaming','soundEnabled','allowOffscreen','wheelPassThrough','contextMenu','theme','rememberLastScene','furnitureClickMode'];
        if (menuKeys.some(k=>Object.hasOwn(patch,k))) refreshMenu();
        return panelState();
      } else if(command==='profile-save'){
        settings.profiles[settings.character]=normalizeProfile(value);persist();
      } else if(command==='preview'){
        const entry=normalizeProfile({entries:[value],groups:[]}).entries[0];playEntry(entry);
      } else if(command==='startup'&&typeof value==='boolean'){
        setStartup(value,settings);saveNow();
      } else if(command==='range-open'){
        if(!onscreen())throw Error('请先找回桌宠，再调整走动范围');pauseAutomatic();rangeEditor.open(settings.roamRadius);
      } else if(command==='range-cancel'){rangeEditor.close();
      } else if (command === 'test-random' && activity !== 'loading' && !failed) {
        randomEntry();
      } else if (command === 'test-walk' && activity !== 'loading' && !failed && !furniture) {
        if(!onscreen())throw Error('屏幕外暂停自动走动，请先找回桌宠');cancelPlayback(false);rangeEditor.close();
        if (!character?.actions?.some(a => a.id === 'walk')) throw new Error('此角色没有原版走路动画');
        pauseAutomatic(); setVisible(true);
        const bounds = win.getBounds(), area = screen.getDisplayMatching(bounds).workArea;
        anchor ||= { x: bounds.x, y: bounds.y };
        const limits = roamLimits(anchor.x, settings.roamRadius, area, sizeOf().width);
        const direction = limits.max - bounds.x >= bounds.x - limits.min ? 1 : -1;
        const destination = Math.round(direction > 0 ? Math.min(limits.max, bounds.x+80) : Math.max(limits.min, bounds.x-80));
        if (Math.abs(destination-bounds.x) < 8) throw new Error('当前位置空间不足，请先移动角色或调小角色大小');
        walk = {x:bounds.x,y:bounds.y,destination,direction,testing:true,delay:0.26}; win.webContents.send('pet:roam',direction);
      } else if (command === 'stop-test') { pauseAutomatic();cancelPlayback();
      } else if(command==='reset-orientation'){resetOrientation();
      } else if (command === 'recover') { recover(true); setVisible(true); }
      updatePanel(); return panelState();
    });
    ipcMain.on('pet:activity', (e, id) => { if (trusted(e) && typeof id === 'string' && (['idle','manual','sequence'].includes(id) || character?.actions?.some(a => a.id === id))) {if(id==='manual')cancelPlayback(false);const wasLoading = activity === 'loading'; activity = id; if (wasLoading) { updatePanel(); refreshMenu(); } } });
    ipcMain.handle('pet:asset',(e,id)=>{if(!trusted(e)||(id!==undefined&&typeof id!=='string'))throw Error('Invalid sender or asset');return asset(id);});
    ipcMain.handle('pet:audio',(e,clip)=>{if(!trusted(e)||typeof clip!=='string')throw Error('Invalid sender or audio');return audioAsset(clip);});
    ipcMain.on('pet:durations',(e,values)=>{if(!trusted(e)||!values||typeof values!=='object')return;for(const [key,v] of Object.entries(values).slice(0,600))if(/^(action|furniture):[a-z0-9_-]+$/.test(key)&&typeof v==='number'&&Number.isFinite(v)&&v>0)durations[key]=v;updatePanel();});
    ipcMain.on('pet:playback-event',(e,token,event,error)=>{
      if(!trusted(e)||token!==playbackToken)return;
      if(event==='error'){const restore=!!furniture||!!sequence;loadError=`动作加载失败：${String(error).slice(0,1000)}`;cancelPlayback(restore);if(!restore)failed=true;updatePanel();return;}
      if(event==='ready'){activity=sequence?'sequence':'idle';if(!sequence&&!furniture)deferAutomatic();if(playback)playback.phase='playing';updatePanel();refreshMenu();}
      if(event==='gap'&&playback){playback.phase='gap';updatePanel();}
      if(event==='done'&&sequence){sequence.index++;nextStep();}
    });
    ipcMain.on('pet:touch', e => { if (trusted(e)) pauseAutomatic(); });
    ipcMain.on('pet:furniture-click', (e, id) => {
      if (!trusted(e) || sequence || activity === 'loading' || settings.furnitureClickMode !== 'interact' || !furniture || furniture.id !== id) return;
      if (furniture.clickVideo) {
        const entry = emptyFurnitureMap.get(furniture.id.slice('__empty__:'.length));
        if (entry) openFurnitureVideo(entry);
        return;
      }
      const action = character?.furniture?.find(entry => entry.id === furniture?.clickAction);
      if (action) playEntry({id:'furniture-click',name:action.name,steps:[{kind:'furniture',id:action.id,mode:'count',value:1,gap:0}]}, furniture.id);
    });
    ipcMain.handle('pet:init', e => { if (!trusted(e)) throw new Error('Invalid sender'); return { settings, character, furniture, error: loadError, otherAudioMuted: isOtherAudioMuting() }; });
    let sentCursor: Point | undefined;
    ipcMain.on('pet:hit', (e, value) => {
      if (!trusted(e) || typeof value !== 'boolean') return;
      hit = value;
      if (hit) pauseAutomatic();
      else sentCursor = undefined; // Restore the last point after a native mouseleave.
      applyHit();
    });
    ipcMain.on('pet:drag', (e, active) => {
      if (!trusted(e) || typeof active !== 'boolean') return;
      pauseAutomatic(); anchor = null;
      if(active&&!furniture&&!inCafeMode())cancelPlayback(false);
      dragOrigin = active ? { mouse: screen.getCursorScreenPoint(), window: { x: win.getBounds().x, y: win.getBounds().y } } : null;
      if (!active) { windowPrefs().position = { x: win.getBounds().x, y: win.getBounds().y }; recover(); }
      applyHit();
    });
    ipcMain.on('pet:resize', (e, value) => { if (trusted(e) && typeof value === 'number') changeSize(value); });
    ipcMain.on('pet:rotate',(e,yaw,pitch,roll)=>{if(trusted(e)&&Number.isFinite(yaw)&&(pitch===undefined||Number.isFinite(pitch))&&(roll===undefined||Number.isFinite(roll))){if(inCafeMode()){cafes={...cafes,yaw,pitch:pitch!==undefined?pitch:(cafes.pitch||0),roll:roll!==undefined?roll:(cafes.roll||0)};}else{settings.yaw=yaw;if(pitch!==undefined)settings.pitch=pitch;if(roll!==undefined)settings.roll=roll;}persist();updatePanel();}});
    ipcMain.on('pet:menu',e=>{if(trusted(e)&&!quitting)popupMenu.open(win,refreshMenu(),activeCafe()?.name||character?.name||'桌宠菜单',settings.theme,settings.contextMenu);});
    ipcMain.on('pet:error', (e, value) => { if (trusted(e) && typeof value === 'string') { failed = true; loadError = value.slice(0, 3000); pauseAutomatic(); applyHit(); updatePanel(); refreshMenu(); console.error(loadError); } });
    let cursorWasInside = false;
    // The renderer normalizes points against the current window dimensions.
    const resendCursor = () => { sentCursor = undefined; };
    win.webContents.on('did-finish-load', resendCursor);
    win.on('show', resendCursor);
    win.on('resize', resendCursor);
    let tick = 0;
    const checkAutoVisitShift = () => {
      if (!inCafeMode() || liveCafe) return;
      const idx = cafes.layouts.findIndex(l => l.id === cafes.active);
      if (idx < 0) return;
      const cur = cafes.layouts[idx];
      if (cur.mode !== 'visit' || cur.visitSchedule !== 'auto') return;
      const slot = currentVisitSlot();
      const prevState = cafes.visitStates?.[cur.id];
      if (prevState && prevState.slotKey === slot.slotKey && prevState.roster.length) return;
      const comfort = evaluateCafeComfort(cur, furnitureCatalogCache);
      const summaries = costumes.map(c => ({
        id: c.directory,
        name: c.name,
        thumbnail: null,
        modelKind: c.modelKind,
        recruitable: isRecruitableCharacter(c.directory),
      }));
      const roster = rollVisitRoster({
        layout: cur,
        catalog: furnitureCatalogCache,
        characters: summaries,
        capacity: comfort.visitorSlots,
        seedKey: `${slot.slotKey}:${cur.id}:0`,
      });
      const updated = { ...cur, visitors: roster };
      cafes = {
        ...cafes,
        layouts: cafes.layouts.map((l, i) => (i === idx ? updated : l)),
        visitStates: { ...(cafes.visitStates || {}), [cur.id]: { slotKey: slot.slotKey, rollNonce: 0, roster } },
      };
      persist();
      if (windowAlive()) win.webContents.send('pet:cafe-layout', updated);
      updatePanel();
    };
    checkAutoVisitShift();
    ticker = setInterval(() => {
      if(quitting||!windowAlive())return;
      automaticTick();
      if (tick % 3750 === 0) checkAutoVisitShift();
      if (dragOrigin) {
        sentCursor = undefined;
        const cursor = screen.getCursorScreenPoint();
        const x = Math.round(dragOrigin.window.x + cursor.x - dragOrigin.mouse.x);
        const y = Math.round(dragOrigin.window.y + cursor.y - dragOrigin.mouse.y);
        const current = win.getBounds();
        // setPosition internally round-trips the current native size. At
        // fractional Windows DPI this can accumulate a pixel on every move,
        // stretching the transparent canvas even with resizable:false.
        const size = sizeOf();
        if (current.x !== x || current.y !== y || Math.abs(current.width - size.width) > 1 || Math.abs(current.height - size.height) > 1) win.setBounds({ x, y, ...size }, false);
      } else if (++tick % 2 === 0 && win.isVisible()) {
        // Some Windows compositors do not forward movement into an ignored
        // window. Poll only our rectangle to reliably restore character input.
        const cursor = screen.getCursorScreenPoint();
        const bounds = win.getBounds();
        const x = cursor.x - bounds.x, y = cursor.y - bounds.y;
        const inside = x >= 0 && y >= 0 && x < bounds.width && y < bounds.height;
        // The pet retests its last pointer on each presented pose. The cafe
        // relies on polling while inside, even when only the visitors move.
        const cafe = inCafeMode();
        if (inside || cursorWasInside || (!cafe && settings.eyeFollow)) {
          if (cafe || inside !== cursorWasInside || sentCursor?.x !== x || sentCursor.y !== y) {
            sentCursor = { x, y };
            win.webContents.send('pet:cursor', sentCursor);
          }
        } else sentCursor = undefined;
        cursorWasInside = inside;
      }
    }, 16);
    win.on('blur', () => { if (!quitting&&windowAlive()&&dragOrigin) { dragOrigin = null; windowPrefs().position = { x: win.getBounds().x, y: win.getBounds().y }; recover(); applyHit(); } });
    screen.on('display-added', () => {rangeEditor.close();recover(false,true);});
    screen.on('display-removed', () => {rangeEditor.close();recover(false,true);});
    screen.on('display-metrics-changed', () => {rangeEditor.close();recover(false,true);});
    powerMonitor.on('suspend', () => { if(quitting||!windowAlive())return;suspended = true; syncAudioMonitor(); pauseAutomatic();win.webContents.send('pet:visibility',false); });
    powerMonitor.on('resume', () => { if(quitting||!windowAlive())return;suspended = false; syncAudioMonitor(); recover(); win.webContents.send('pet:visibility', win.isVisible()); });
    win.once('ready-to-show', () => setVisible(true));
    win.webContents.on('render-process-gone', (_event, details) => { if(quitting||!windowAlive())return;failed = true; console.error('Renderer stopped', details); void dialog.showMessageBox({ type: 'error', message: '桌宠渲染进程已停止，请退出后重新启动。系统托盘仍可退出。' }); });
    void win.loadFile(path.join(__dirname, cafes.active?'cafe-desktop.html':'index.html'));
    win.on('close',event=>{if(!quitting){event.preventDefault();app.quit();}});
    win.on('closed',()=>{quitting=true;cleanup();if(panel&&!panel.isDestroyed())panel.destroy();app.quit();});
    app.on('before-quit',event=>{if(quitting)return;if(editorDirty&&panel&&!panel.isDestroyed()&&dialog.showMessageBoxSync(panel,{type:'question',buttons:['继续编辑','放弃修改并退出'],defaultId:0,cancelId:0,message:'当前编辑内容尚未保存，是否放弃修改并退出？'})===0){event.preventDefault();return;}quitting=true;cleanup();});
    app.on('will-quit',cleanup);
    if (process.env.BA_METRICS) {
      const file = path.resolve(process.env.BA_METRICS);
      metricsTimer = setInterval(() => { appendFileSync(file, JSON.stringify({ time: new Date().toISOString(), processes: app.getAppMetrics() }) + '\n'); }, 10000);
      app.on('will-quit',()=>clearInterval(metricsTimer));
    }
  }).catch(error => { console.error(error); app.quit(); });
}
