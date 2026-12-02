import type { Character, Furniture, FurnitureCatalogItem } from './shared';

export interface CafeItem {
  id: string; base: string; empty: string; actor: string; interaction: string;
  x: number; z: number; height: number; yaw: number; mount: 'floor' | 'left' | 'right';
}
export interface MultiCastMember {
  actor: string;
  action: string;
  endAction?: string;
  x: number;
  z?: number;
  yaw?: number;
}
export interface CafeLayout {
  id: string; name: string; width: number; depth: number; open: boolean; openFloor: boolean;
  floor: string; wall: string; background: string; snap: boolean; items: CafeItem[];
  mode?: 'fixed' | 'visit'; visitors?: string[];
  visitSchedule?: 'auto' | 'manual';
  bgFeather?: number; bgBlur?: number;
  fieldStage?: string;
  fieldControl?: 'auto' | 'manual';
  multiCast?: MultiCastMember[];
}
export interface CafeVisitState {
  slotKey: string;
  rollNonce: number;
  roster: string[];
  invitedActor?: string;
  invitedAt?: number;
}
export interface CafeStore {
  version: 1; layouts: CafeLayout[]; active: string;
  size: number; position: {x:number;y:number}|null;
  yaw?: number; pitch?: number; roll?: number;
  bonds?: Record<string, number>;
  visitStates?: Record<string, CafeVisitState>;
}
export type CafeView = { yaw: number; pitch: number; roll: number };
export type CafeRef = {empty:string} | {actor:string; interaction:string} | {character:string};
export type CafePayload = {character:Character; furniture?:Furniture; model:ArrayBuffer};
export interface CafeApi {
  cafeAsset(ref:CafeRef):Promise<CafePayload>;
  cafePat(actor:string):Promise<number>;
}
export const cell = 0.6;
export const newCafe = (name='我的咖啡馆'):CafeLayout => ({
  id:crypto.randomUUID(), name, width:10, depth:8, open:false, openFloor:true,
  floor:'f1',wall:'f2',background:'',snap:true,items:[],mode:'fixed',visitors:[],bgFeather:30,bgBlur:25,
});
export function blankCafeStore():CafeStore {return {version:1,layouts:[],active:'',size:440,position:null,yaw:0,pitch:0,roll:0,bonds:{},visitStates:{}}; }
const identifier = (s:unknown, optional=false):s is string => typeof s==='string' && ((optional&&!s)||/^[a-zA-Z0-9_-]{1,120}$/.test(s));
const bounded = (v:unknown,min:number,max:number) => typeof v==='number' && Number.isFinite(v) && v>=min && v<=max;
export function validateCafe(layout:CafeLayout):CafeLayout {
  if (!layout || !identifier(layout.id) || typeof layout.name!=='string' || !layout.name.trim() || layout.name.length>80 ||
    ![layout.width,layout.depth].every(n=>Number.isInteger(n)&&bounded(n,2,64)) ||
    ![layout.open,layout.openFloor,layout.snap].every(b=>typeof b==='boolean') ||
    ![layout.floor,layout.wall,layout.background].every(id=>identifier(id,true)) || !Array.isArray(layout.items)) throw Error('咖啡馆布局格式无效');
  if (layout.mode !== undefined && layout.mode !== 'fixed' && layout.mode !== 'visit') throw Error('咖啡馆互动模式无效');
  if (layout.visitSchedule !== undefined && layout.visitSchedule !== 'auto' && layout.visitSchedule !== 'manual') throw Error('咖啡馆来访排班模式无效');
  if (layout.visitors !== undefined && (!Array.isArray(layout.visitors) || layout.visitors.length > 200 || layout.visitors.some(v => !identifier(v)))) throw Error('来访学生列表无效');
  if (layout.bgFeather !== undefined && !bounded(layout.bgFeather, 0, 100)) throw Error('背景羽化参数无效');
  if (layout.bgBlur !== undefined && !bounded(layout.bgBlur, 0, 100)) throw Error('背景模糊参数无效');
  if (layout.fieldStage !== undefined && !identifier(layout.fieldStage, true)) throw Error('探索场景标识无效');
  if (layout.fieldControl !== undefined && layout.fieldControl !== 'auto' && layout.fieldControl !== 'manual') throw Error('探索操控模式无效');
  if (layout.multiCast !== undefined) {
    if (!Array.isArray(layout.multiCast) || layout.multiCast.length < 1 || layout.multiCast.length > 8) throw Error('多人动作阵容无效');
    for (const m of layout.multiCast) {
      if (!m || !identifier(m.actor) || !identifier(m.action) || !identifier(m.endAction ?? '', true) ||
        !bounded(m.x, -20, 20) || (m.z !== undefined && !bounded(m.z, -20, 20)) || (m.yaw !== undefined && !bounded(m.yaw, -360, 360))) {
        throw Error('多人动作角色参数无效');
      }
    }
  }
  const ids=new Set<string>();
  for(const i of layout.items){
    if(!i || !identifier(i.id) || ids.has(i.id) || !identifier(i.base) || ![i.empty,i.actor,i.interaction].every(id=>identifier(id,true)) ||
      Boolean(i.actor)!==Boolean(i.interaction) || !['floor','left','right'].includes(i.mount) ||
      ![i.x,i.z,i.height,i.yaw].every(n=>bounded(n,-10000,10000))) throw Error('家具摆放数据无效');
    ids.add(i.id);
  }
  return layout;
}
export function cafeItem(base:FurnitureCatalogItem):CafeItem {
  const empty = base.emptyVariants?.[0]?.id || '';
  const part = !empty && base.variants[0]?.participants[0];
  return {id:crypto.randomUUID(),base:base.id,empty,actor:part?part.characterId:'',interaction:part?part.furnitureId:'',
    x:0,z:0,height:base.subCategory==='WallDecoration'?2.1:0,yaw:0,mount:base.subCategory==='WallDecoration'?'left':'floor'};
}
