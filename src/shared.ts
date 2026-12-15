import {normalizeMenu,type MenuConfig} from './menu-config';
import type {CafeApi as importCafeApi} from './cafe-layout';
import {characterGroup,type ActionSort} from './library';
import { normalizeProfile, speed, type ActionProfile, type SpeedOverride, type PlaybackRequest, type PlaybackStatus } from './activities';
export type Point = { x: number; y: number };
export type Rect = Point & { width: number; height: number };
export type MouthEvent = { time: number; tile: number; flipped?: boolean; reset?: boolean };
export type AudioCategory = 'sfx' | 'voice' | 'bgm';
export type AudioEvent = { time: number; clip: string; volume?: number; loop?: boolean; category?: AudioCategory; variants?: string[] };
export interface VoiceEntry { clip: string; label: string; }
export interface Furniture { id: string; name: string; model: string; clip: string; duration: number; yaw?: number; note?: string; mouthEvents: MouthEvent[]; audio?: AudioEvent[]; sceneId?: string; standalone?: boolean; sourceTimeline?: string; sourceGroup?: string; clickAction?: string; clickVideo?: boolean; }
export type ModelKind = 'sd' | 'other';
export interface CharacterSummary { id: string; name: string; aliases?: string[]; thumbnail: string | null; school?: string; club?: string; tags?: string[]; modelKind?: ModelKind; recruitable?: boolean; }
export interface FurnitureParticipantVariant {
  key: string;
  characterId: string;
  characterName: string;
  furnitureId: string;
  label: string;
  note?: string;
  multi: boolean;
  partySize: number;
  participants: { characterId: string; characterName: string; furnitureId: string }[];
  schools: string[];
  clubs: string[];
}
export interface FurnitureCatalogItem {
  id: string;
  name: string;
  category: string;
  subCategory: string;
  subCategoryLabel: string;
  hasEmpty: boolean;
  schools: string[];
  clubs: string[];
  tags: string[];
  variants: FurnitureParticipantVariant[];
  emptyVariants?: { id: string; label: string }[];
  set?: { id: number; name: string };
  comfort?: number;
  rarity?: 'N' | 'R' | 'SR' | 'SSR';
}
export type CafeTimeMode = 'off' | 'auto' | 'cycle-1h' | 'cycle-20m' | 'cycle-2m' | 'cycle-custom' | 'morning' | 'day' | 'evening' | 'night' | 'manual';
export type OutlineStyle = 'official' | 'wiki';
export interface Settings {
  furnitureOutline: boolean; furnitureOutlineWidth: number;
  outlineStyle: OutlineStyle;
  lighting: boolean; shadows: boolean; cafeLightColor: boolean; cafeTimeMode: CafeTimeMode; cafeCycleMinutes: number; lightAzimuth: number; lightElevation: number; shadowOpacity: number;
  cafeUnlimitedVisitors: boolean;
  furnitureClickMode: 'replay' | 'interact';
  rememberLastScene: boolean; lastFurniture: string;
  version: 2; theme: 'system' | 'light' | 'dark'; allowOffscreen: boolean; emptyAreaClickThrough: boolean; wheelPassThrough: boolean; outline: boolean; outlineWidth: number; soundEnabled: boolean; clickSfx: boolean; soundVolume: number; voiceVolume: number; bgmVolume: number; pickupAudioRepeat: boolean; muteWhenOtherAudio: boolean; voiceMinInterval: number; fpsLimit: number; startupEnabled: boolean; startupPath: string; displayLayout: string;
  playbackSpeed: number; transitionSpeed: number; smoothTransition: boolean; speedOverrides: Record<string, SpeedOverride>; profiles: Record<string, ActionProfile>;
  character: string; position: Point | null; size: number; viewportManual: boolean; viewportSize: number; modelScale: number; yaw: number; pitch: number; roll: number; contextMenu: MenuConfig; alwaysOnTop: boolean;
  eyeFollow: boolean; randomIdle: boolean; randomInterval: number; roaming: boolean; roamRadius: number; roamSpeed: number; cafeWalkSpeed: number; cafeAutoExpandView: boolean; cafeShowRawStage: boolean; favorites: string[]; favoriteCharacters: string[]; actionSort: ActionSort;
}
export interface Character {
  id: string; name: string; aliases?: string[]; model: string;
  modelKind?: ModelKind;
  source: { url: string; description: string };
  scale: number; yaw: number;
  framing?: { minExtent?: number; actions?: Record<string, { zoom: number; centerY: number }> };
  note?: string;
  animations: { idle: string; interact: string };
  actions?: { id: string; label: string; clip: string; category?: string; sourceName?: string }[];
  audio?: Record<string, AudioEvent[]>;
  idleBlink?: { action: string; interval: number };
  furniture?: Furniture[];
  mouth?: { material: string; defaultTile: number; columns?: number; rows?: number; baseUV?: [number,number]; events: Record<string, MouthEvent[]> };
}
export const defaults: Settings = { version:2,theme:'system',allowOffscreen:false,emptyAreaClickThrough:true,wheelPassThrough:false,outline:false,outlineStyle:'official',outlineWidth:38,furnitureOutline:false,furnitureOutlineWidth:38,lighting:true,shadows:true,cafeLightColor:true,cafeTimeMode:'auto',cafeCycleMinutes:20,lightAzimuth:24,lightElevation:59,shadowOpacity:24,cafeUnlimitedVisitors:false,furnitureClickMode:'replay',rememberLastScene:true,lastFurniture:'',soundEnabled:true,clickSfx:true,soundVolume:80,voiceVolume:90,bgmVolume:70,pickupAudioRepeat:false,muteWhenOtherAudio:false,voiceMinInterval:0,fpsLimit:30,startupEnabled:false,startupPath:'',displayLayout:'',playbackSpeed:1,transitionSpeed:1,smoothTransition:true,speedOverrides:{},profiles:{},character: '', position: null, size: 280, viewportManual: false, viewportSize: 420, modelScale: 100, yaw: 0, pitch: 0, roll:0, contextMenu:normalizeMenu(null), alwaysOnTop: true, eyeFollow: false, randomIdle: false, randomInterval: 30, roaming: false, roamRadius: 160, roamSpeed: 35, cafeWalkSpeed: 1, cafeAutoExpandView: true, cafeShowRawStage: false, favorites: [],favoriteCharacters:[],actionSort:'category' };
export const clampSize = (n: number) => Math.round(Math.max(160, Math.min(480, n)));
export const clampViewportSize = (n: number) => Math.round(Math.max(200, Math.min(900, n)));
export const clampModelScale = (n: number) => Math.round(Math.max(40, Math.min(200, n)));
export function viewportBounds(s: Pick<Settings, 'size' | 'viewportManual' | 'viewportSize' | 'modelScale'>) {
  const viewportBase = s.viewportManual ? clampViewportSize(s.viewportSize) : clampSize(s.size);
  const modelSize = s.viewportManual ? Math.max(40, Math.round(clampSize(s.size) * clampModelScale(s.modelScale) / 100)) : viewportBase;
  return { viewportBase, modelSize, width: Math.round(viewportBase * 1.5), height: Math.round(viewportBase * 1.45) };
}
export function cafeWindowSize(cafeSize: number, s: Pick<Settings, 'size' | 'viewportManual' | 'viewportSize' | 'modelScale'>) {
  if (s.viewportManual) {
    const { width, height } = viewportBounds(s);
    return { width, height };
  }
  const h = Math.min(1000, Math.max(180, Math.round(cafeSize)));
  return { width: Math.round(h * 1.5), height: h };
}
export function cafeViewportScale(s: Pick<Settings, 'size' | 'viewportManual' | 'viewportSize' | 'modelScale'>) {
  if (!s.viewportManual) return 1;
  const { viewportBase, modelSize } = viewportBounds(s);
  return Math.max(0.35, Math.min(6, viewportBase / Math.max(40, modelSize)));
}
const validFps = (value: unknown) => typeof value === 'number' && [0, 20, 30, 60, 90, 120, 144, 160, 240].includes(value) ? value : 30;
const VALID_CAFE_TIME_MODES = new Set<CafeTimeMode>(['off', 'auto', 'cycle-1h', 'cycle-20m', 'cycle-2m', 'cycle-custom', 'morning', 'day', 'evening', 'night', 'manual']);
const validCafeTimeMode = (value: unknown): CafeTimeMode =>
  typeof value === 'string' && VALID_CAFE_TIME_MODES.has(value as CafeTimeMode) ? (value as CafeTimeMode) : 'auto';
const migratedCharacter = (id: string) => id === 'midori_battle' ? 'midori_coat' : id === 'momoi_battle' ? 'momoi_coat' : id;
export function normalizeSettings(raw: Partial<Settings>): Settings {
  const profiles: Record<string,ActionProfile>={}, speedOverrides: Record<string,SpeedOverride>={};
  for(const [rawKey,v] of Object.entries(raw.profiles||{})) if(/^[a-z0-9_-]+$/.test(rawKey)){const key=migratedCharacter(rawKey);if(key!==rawKey&&profiles[key])continue;try{profiles[key]=normalizeProfile(v);}catch{/* Preserve valid independent profiles. */}}
  for(const [rawKey,v] of Object.entries(raw.speedOverrides||{})) if(/^[a-z0-9_-]+$/.test(rawKey)&&v&&typeof v==='object'){const key=migratedCharacter(rawKey);if(key!==rawKey&&speedOverrides[key])continue;speedOverrides[key]={...(v.playback!==undefined?{playback:speed(v.playback)}:{}),...(v.transition!==undefined?{transition:speed(v.transition)}:{})};}
  return {
    version:2,theme:raw.theme==='light'||raw.theme==='dark'?raw.theme:'system',allowOffscreen:raw.allowOffscreen===true,emptyAreaClickThrough:raw.emptyAreaClickThrough!==false,wheelPassThrough:raw.wheelPassThrough===true,outline:raw.outline===true,outlineStyle:raw.outlineStyle==='wiki'?'wiki':'official',outlineWidth:typeof raw.outlineWidth==='number'&&Number.isFinite(raw.outlineWidth)?Math.max(0,Math.min(400,Math.round(raw.outlineWidth))):38,furnitureOutline:typeof raw.furnitureOutline==='boolean'?raw.furnitureOutline:raw.outline===true,furnitureOutlineWidth:bounded(raw.furnitureOutlineWidth,0,400,bounded(raw.outlineWidth,0,400,38)),lighting:typeof raw.lighting==='boolean'?raw.lighting:true,shadows:typeof raw.shadows==='boolean'?raw.shadows:true,cafeLightColor:typeof raw.cafeLightColor==='boolean'?raw.cafeLightColor:true,cafeTimeMode:validCafeTimeMode(raw.cafeTimeMode),cafeCycleMinutes:typeof raw.cafeCycleMinutes==='number'&&Number.isFinite(raw.cafeCycleMinutes)?Math.round(Math.max(1,Math.min(1440,raw.cafeCycleMinutes))*10)/10:20,lightAzimuth:bounded(raw.lightAzimuth,-180,180,24),lightElevation:bounded(raw.lightElevation,15,85,59),shadowOpacity:bounded(raw.shadowOpacity,5,60,24),cafeUnlimitedVisitors:raw.cafeUnlimitedVisitors===true,soundEnabled:typeof raw.soundEnabled==='boolean'?raw.soundEnabled:true,clickSfx:typeof raw.clickSfx==='boolean'?raw.clickSfx:true,soundVolume:bounded(raw.soundVolume,0,100,80),voiceVolume:bounded(raw.voiceVolume,0,100,90),bgmVolume:bounded(raw.bgmVolume,0,100,70),pickupAudioRepeat:raw.pickupAudioRepeat===true,muteWhenOtherAudio:raw.muteWhenOtherAudio===true,voiceMinInterval:bounded(raw.voiceMinInterval,0,300,0),fpsLimit:validFps(raw.fpsLimit),startupEnabled:raw.startupEnabled===true,startupPath:typeof raw.startupPath==='string'?raw.startupPath:'',displayLayout:typeof raw.displayLayout==='string'?raw.displayLayout:'',playbackSpeed:speed(raw.playbackSpeed),transitionSpeed:speed(raw.transitionSpeed),smoothTransition:raw.smoothTransition!==false,profiles,speedOverrides,
    furnitureClickMode: raw.furnitureClickMode === 'interact' ? 'interact' : 'replay',
    rememberLastScene: typeof raw.rememberLastScene === 'boolean' ? raw.rememberLastScene : true,
    lastFurniture: typeof raw.lastFurniture === 'string' && /^(?:__empty__:)?[a-z0-9_-]{1,120}$/i.test(raw.lastFurniture) ? raw.lastFurniture : '',
    character: typeof raw.character === 'string' ? migratedCharacter(raw.character) : '',
    position: raw.position && Number.isFinite(raw.position.x) && Number.isFinite(raw.position.y) ? raw.position : null,
    size: Number.isFinite(raw.size) ? clampSize(raw.size!) : defaults.size,
    viewportManual: raw.viewportManual === true,
    viewportSize: Number.isFinite(raw.viewportSize) ? clampViewportSize(raw.viewportSize!) : defaults.viewportSize,
    modelScale: Number.isFinite(raw.modelScale) ? clampModelScale(raw.modelScale!) : defaults.modelScale,
    yaw: Number.isFinite(raw.yaw) ? raw.yaw! : 0,
    pitch: Number.isFinite(raw.pitch) ? raw.pitch! : 0,
    roll: Number.isFinite(raw.roll) ? raw.roll! : 0, contextMenu:normalizeMenu(raw.contextMenu),
    alwaysOnTop: typeof raw.alwaysOnTop === 'boolean' ? raw.alwaysOnTop : true,
    eyeFollow: raw.eyeFollow === true,
    randomIdle: raw.randomIdle === true, randomInterval: bounded(raw.randomInterval, 15, 120, 30),
    roaming: raw.roaming === true, roamRadius: bounded(raw.roamRadius, 40, 4000, 160), roamSpeed: bounded(raw.roamSpeed, 10, 140, 35),
    cafeWalkSpeed: typeof raw.cafeWalkSpeed === 'number' && Number.isFinite(raw.cafeWalkSpeed) ? Math.round(Math.max(0.4, Math.min(2.5, raw.cafeWalkSpeed)) * 10) / 10 : 1,
    cafeAutoExpandView: raw.cafeAutoExpandView !== false,
    cafeShowRawStage: raw.cafeShowRawStage === true,
    actionSort:raw.actionSort==='name'||raw.actionSort==='source'?raw.actionSort:'category',
    favoriteCharacters:Array.isArray(raw.favoriteCharacters)?[...new Set(raw.favoriteCharacters.filter((v):v is string=>typeof v==='string'&&v.trim().length>0&&v.length<=80&&!/[\x00-\x1f]/.test(v)).map(v=>characterGroup(v.trim())).filter(Boolean))].slice(0,200):[],
    favorites: Array.isArray(raw.favorites) ? [...new Set(raw.favorites.filter(v => typeof v === 'string' && /^[a-z0-9_-]+:[a-z0-9_-]+$/.test(v)).map(v => { const [c, a] = v.split(':'); return `${migratedCharacter(c)}:${a}`; }))].slice(0, 200) : []
  };
}
function bounded(value: unknown, min: number, max: number, fallback: number) { return typeof value === 'number' && Number.isFinite(value) ? Math.round(Math.max(min, Math.min(max, value))) : fallback; }
export function roamLimits(anchor: number, radius: number, area: Rect, width: number) {
  const min = Math.max(area.x, anchor - radius);
  const max = Math.min(area.x + Math.max(0, area.width - width), anchor + radius);
  return { min, max: Math.max(min, max) };
}
export function fitWindow(position: Point | null, width: number, height: number, areas: Rect[]): Point {
  const area = (position && areas.find(a => position.x + width / 2 >= a.x && position.x + width / 2 <= a.x + a.width && position.y + height / 2 >= a.y && position.y + height / 2 <= a.y + a.height)) || areas[0];
  const p = position || { x: area.x + area.width - width - 24, y: area.y + area.height - height - 24 };
  return { x: Math.round(Math.max(area.x, Math.min(p.x, area.x + Math.max(0, area.width - width)))), y: Math.round(Math.max(area.y, Math.min(p.y, area.y + Math.max(0, area.height - height)))) };
}
export function validateCharacter(value: unknown): Character {
  const c = value as Character;
  if (!c || typeof c.id !== 'string' || !/^[a-z0-9_-]+$/.test(c.id) || typeof c.name !== 'string' || !c.name || typeof c.model !== 'string' || !/^[\w.-]+\.glb$/i.test(c.model) || typeof c.source?.url !== 'string' || !c.source.url || typeof c.source.description !== 'string' || !c.source.description || !(c.scale > 0 && Number.isFinite(c.scale)) || !Number.isFinite(c.yaw) || typeof c.animations?.idle !== 'string' || !c.animations.idle || typeof c.animations.interact !== 'string' || !c.animations.interact || c.animations.idle === c.animations.interact) throw new Error('角色包描述不完整或格式错误');
  if (c.note !== undefined && (typeof c.note !== 'string' || c.note.length > 500)) throw new Error('角色说明无效');
  if (c.modelKind !== undefined && c.modelKind !== 'sd' && c.modelKind !== 'other') throw new Error('角色模型类型无效');
  if (c.aliases !== undefined && (!Array.isArray(c.aliases) || c.aliases.length > 20 || c.aliases.some(a => typeof a !== 'string' || !a.trim() || a.length > 60))) throw new Error('角色别名无效');
  if (c.framing !== undefined) {
    if (!c.framing || typeof c.framing !== 'object') throw new Error('角色取景配置无效');
    const { minExtent, actions } = c.framing;
    if (minExtent !== undefined && (!Number.isFinite(minExtent) || minExtent < 0 || minExtent > .01)) throw new Error('角色取景阈值无效');
    if (actions !== undefined && (!actions || typeof actions !== 'object' || Array.isArray(actions) || Object.entries(actions).some(([id, v]) => !c.actions?.some(a => a.id === id) || !v || !Number.isFinite(v.zoom) || v.zoom < .25 || v.zoom > 1 || !Number.isFinite(v.centerY) || Math.abs(v.centerY) > 5))) throw new Error('动作取景配置无效');
  }
  if (c.actions !== undefined && (!Array.isArray(c.actions) || c.actions.length > 512 || c.actions.some(a => !a || !/^[a-z0-9_-]+$/.test(a.id) || typeof a.label !== 'string' || !a.label || typeof a.clip !== 'string' || !a.clip || (a.category !== undefined && !['常用','编队与胜利','战斗','技能','移动','剧情'].includes(a.category)) || (a.sourceName !== undefined && (typeof a.sourceName !== 'string' || a.sourceName.length > 200))) || new Set(c.actions.map(a => a.id)).size !== c.actions.length)) throw new Error('动作菜单描述无效');
  if (c.actions?.some(a => (a.id === 'idle' || a.id === 'interact') && a.clip !== c.animations[a.id])) throw new Error('基础动作映射不一致');
  if (c.idleBlink && (!c.actions?.some(a => a.id === c.idleBlink!.action && a.id !== 'idle') || !Number.isFinite(c.idleBlink.interval) || c.idleBlink.interval < 1 || c.idleBlink.interval > 120)) throw new Error('待机眨眼配置无效');
  if (c.mouth) {
    if(c.mouth.baseUV!==undefined&&(!Array.isArray(c.mouth.baseUV)||c.mouth.baseUV.length!==2||c.mouth.baseUV.some(v=>!Number.isFinite(v)||v<0||v>=1)))throw new Error('口型默认偏移无效');
    for (const dimension of [c.mouth.columns, c.mouth.rows]) if (dimension !== undefined && (!Number.isInteger(dimension) || dimension < 1 || dimension > 8)) throw new Error('口型图集尺寸无效');
    if (typeof c.mouth.material !== 'string' || !c.mouth.material || !validMouthTile(c.mouth.defaultTile) || !c.mouth.events || typeof c.mouth.events !== 'object' || Array.isArray(c.mouth.events)) throw new Error('口型描述无效');
    for (const events of Object.values(c.mouth.events)) {
      if(Array.isArray(events)&&events.some(e=>e?.reset!==undefined&&typeof e.reset!=='boolean'))throw new Error('口型重置事件无效');
      if (!Array.isArray(events) || events.some((e, i) => !e || !Number.isFinite(e.time) || e.time < 0 || !validMouthTile(e.tile) || (e.flipped !== undefined && typeof e.flipped !== 'boolean') || (i > 0 && e.time < events[i - 1].time))) throw new Error('口型事件无效');
    }
  }
  if (c.furniture !== undefined && (!Array.isArray(c.furniture) || c.furniture.length > 30 || new Set(c.furniture.map(f => f.id)).size !== c.furniture.length || c.furniture.some(f => !f || !/^[a-z0-9_-]+$/.test(f.id) || !/^[\w-]+\.glb$/.test(f.model) || !f.name || !f.clip || !Number.isFinite(f.duration) || f.duration <= 0 || !Array.isArray(f.mouthEvents) || f.mouthEvents.some(e => !Number.isFinite(e.time) || e.time < 0 || !validMouthTile(e.tile)) || (f.audio !== undefined && !validAudioEvents(f.audio))))) throw new Error('家具互动配置无效');
  if (c.furniture?.some(f => f.yaw !== undefined && !Number.isFinite(f.yaw))) throw new Error('家具视角无效');
  if (c.furniture?.some(f => f.clickAction !== undefined && (
    typeof f.clickAction !== 'string' || !f.sourceTimeline || !c.furniture!.some(target =>
      target.id === f.clickAction && target.id !== f.id && !target.clickAction && target.sourceTimeline === f.sourceTimeline)
  ))) throw new Error('家具点击互动配置无效');
  if (c.audio !== undefined && (!c.audio || typeof c.audio !== 'object' || Array.isArray(c.audio) || Object.entries(c.audio).some(([id, evs]) => !/^[a-z0-9_-]+$/.test(id) || !validAudioEvents(evs)))) throw new Error('动作音效配置无效');
  return c;
}
function validAudioClip(clip: unknown): clip is string {
  return typeof clip === 'string' && /^(?:voice\/)?[a-z0-9_ .-]+\.(?:ogg|wav)$/i.test(clip) && !clip.includes('..');
}
function validAudioEvents(events: unknown): events is AudioEvent[] {
  return Array.isArray(events) && events.length <= 128 && events.every((e, i) => !!e && typeof e === 'object' && Number.isFinite(e.time) && e.time >= 0 && validAudioClip(e.clip) && (e.volume === undefined || (Number.isFinite(e.volume) && e.volume > 0 && e.volume <= 2)) && (e.loop === undefined || typeof e.loop === 'boolean') && (e.category === undefined || e.category === 'sfx' || e.category === 'voice' || e.category === 'bgm') && (e.variants === undefined || (Array.isArray(e.variants) && e.variants.length > 0 && e.variants.length <= 16 && e.variants.every(validAudioClip))) && (i === 0 || e.time >= events[i - 1].time));
}
export function validMouthTile(tile: number): boolean { return Number.isInteger(tile) && tile >= 0 && Math.floor(tile / 100) < 8 && tile % 100 < 8; }
export function mouthTileAt(events: { time: number; tile: number }[], time: number, fallback: number): number {
  return mouthStateAt(events, time, fallback).tile;
}
export function mouthStateAt(events: MouthEvent[], time: number, fallback: number, looped = false) {
  const last=looped?events.at(-1):undefined;
  let state = { tile: last?.tile??fallback, flipped: last?.flipped===true };
  for (const event of events) { if (event.time > time) break; state = { tile: event.tile, flipped: event.flipped === true }; }
  return state;
}
export function mouthOffset(tile: number, base: number, columns = 8, rows = 8, flipped = false): { x: number; y: number } {
  return { x: (flipped ? tile % 100 + base % 100 + 1 : tile % 100 - base % 100) / columns, y: (Math.floor(base / 100) - Math.floor(tile / 100)) / rows };
}
// Original prefabs can use fractional tile origins (e.g. .12 rather than .125).
// Their default/reset UV stays exact; explicit SetMouthTile uses the atlas grid.
export function mouthTransform(spec:NonNullable<Character['mouth']>,events:MouthEvent[],time:number,looped=false){
 const state=mouthStateAt(events,time,spec.defaultTile,looped),cols=spec.columns??8,rows=spec.rows??8;
 if(!spec.baseUV)return {...state,...mouthOffset(state.tile,spec.defaultTile,cols,rows,state.flipped)};
 let event=looped?events.at(-1):undefined;for(const e of events){if(e.time>time)break;event=e;}
 if(!event||event.reset)return {tile:spec.defaultTile,flipped:false,x:0,y:0};
 const [u,v]=spec.baseUV;
 return {...state,x:state.flipped?(state.tile%100+1)/cols+u:state.tile%100/cols-u,y:v-Math.floor(state.tile/100)/rows};
}
export interface PetApi extends importCafeApi {
  onCafeLayout(cb:(layout:import('./cafe-layout').CafeLayout)=>void):void;
  onCafeView(cb:(view:import('./cafe-layout').CafeView)=>void):void;
  cafeAudio(actor:string,clip:string):Promise<ArrayBuffer|null>;
  cafeInit():Promise<{layout:import('./cafe-layout').CafeLayout; view:import('./cafe-layout').CafeView; catalog:FurnitureCatalogItem[];settings:Settings;otherAudioMuted?:boolean}>;
  asset(furnitureId?: string): Promise<{character:Character;furniture?:Furniture;model:ArrayBuffer}>;
  audio(clip: string): Promise<ArrayBuffer | null>;
  onPlayback(cb:(request:PlaybackRequest)=>void):void;
  playbackEvent(token:number,status:'ready'|'gap'|'done'|'error',error?:string):void;
  durations(values:Record<string,number>):void;
  init(): Promise<{ settings: Settings; character: Character | null; furniture?: Furniture; error?: string; otherAudioMuted?: boolean }>;
  hit(value: boolean): void;
  drag(active: boolean): void;
  resize(size: number): void;
  rotate(yaw: number, pitch?: number, roll?: number): void;
  menu(): void;
  activity(id: string): void;
  touch(): void;
  furnitureClick(id: string): void;
  onRoam(cb: (direction: number) => void): void;
  report(error: string): void;
  onVisibility(cb: (visible: boolean) => void): void;
  onSettings(cb: (settings: Settings) => void): void;
  onOtherAudio(cb: (muted: boolean) => void): void;
  onCursor(cb: (position: Point) => void): void;
  onAction(cb: (id: string) => void): void;
}

export interface PanelState { cafes?:import('./cafe-layout').CafeStore; ready: boolean; settings: Settings; otherAudioMuted?: boolean; characters: CharacterSummary[]; furnitureCatalog: FurnitureCatalogItem[]; character: Character | null; voices?: VoiceEntry[]; furniture?: Furniture; error?: string; playback?:PlaybackStatus; durations:Record<string,number>; startup:{enabled:boolean;registered:boolean;available:boolean}; range?:{radius:number;actual:number}; }
export type PanelCatalog = Pick<PanelState, 'characters' | 'furnitureCatalog'>;
export type PanelUpdate = Omit<PanelState, keyof PanelCatalog>;
export interface PanelApi<State = PanelState> extends importCafeApi {
  dirty(value:boolean):void;
  state(): Promise<State>;
  voice(clip:string):Promise<ArrayBuffer|null>;
  characterActions(actor:string):Promise<NonNullable<Character['actions']>>;
  command(command:string, value?:unknown):Promise<State>;
  onState(cb:(value:State)=>void):void;
}
export interface PanelBridge extends PanelApi<PanelUpdate> { catalog():Promise<PanelCatalog>; }
