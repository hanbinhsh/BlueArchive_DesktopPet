import type {Character} from './shared';
import npcIdentities from './npc-identities.json';
export type ActionSort='category'|'name'|'source';
type Action=NonNullable<Character['actions']>[number];
const collator=new Intl.Collator('zh-CN',{numeric:true,sensitivity:'base'});
const categories=['常用','剧情','编队与胜利','移动','战斗','技能'];
// Keep independently exported models from the same family in one roster row.
const modelFamilies: [RegExp, string][] = [
 [/^Kether Decagram /, 'Kether Decagram'], [/^Lore KuneKune /, 'Lore KuneKune'],
 [/^EN00(?:05|10|11|14|15|22|23) /, ''],
 [/^(?:Binah |比纳(?= · |$))/i, '比纳'], [/^(?:Chesed |切赛德(?= · |$))/i, '切赛德'],
 [/^(?:Hieronymus |希罗尼穆斯(?= · |$))/i, '希罗尼穆斯'], [/^(?:Hod |霍德(?= · |$))/i, '霍德'],
 [/^(?:Kuro |黑(?= · |$))/i, '黑'], [/^(?:Shiro |白(?= · |$))/i, '白'],
 [/^(?:Perorozilla |佩洛洛斯拉(?= · |$))/i, '佩洛洛斯拉'],
 [/^Kaitenfx Mk0(?: |$)/i, 'KaitenFX Mk0'], [/^Kaitenranger /i, 'Kaitenranger'],
 [/^Labor Decagram /, 'Labor Decagram'], [/^Droid Decagram /, 'Droid Decagram'],
 [/^TechSoldier Decagram /i, 'TechSoldier Decagram'], [/^RG Sweeper Decagram /i, 'RG Sweeper Decagram'],
 [/^Sweeper Decagram /, 'Sweeper Decagram'], [/^Sweeper Unarmed /, 'Sweeper Unarmed'],
 [/^UnnamedGuardian /i, 'UnnamedGuardian'], [/^Trident Odysseia /, 'Trident Odysseia'],
 [/^AMAS Millenium /i, 'AMAS Millenium'], [/^Terror Nun Yustina /, 'Terror Nun Yustina'],
 [/^BGNPC SportsFesta /i, 'BGNPC SportsFesta'], [/^Droid Helmet(?=Boss\b| )/i, 'Droid Helmet'],
 [/^Droid Yoheki /i, 'Droid Yoheki'], [/^HOD GuardTower /i, 'HOD GuardTower'],
 [/^Attendant(?:Boss)? Highlander /i, 'Attendant Highlander'],
 [/^SchoolGirl(?:Boss)?\d* Sukeban(?:Swim)? /i, 'SchoolGirl Sukeban'],
 [/^DroidThin Hippie /i, 'DroidThin Hippie'], [/^Cook GenbuStore /i, 'Cook GenbuStore'],
 [/^PrefectBrigade Wildhunt /i, 'PrefectBrigade Wildhunt'], [/^Soldier Helmet /i, 'Soldier Helmet'],
 [/^Soldier OnsenDev /i, 'Soldier OnsenDev'], [/^Soldier RedWinterYoheki /i, 'Soldier RedWinterYoheki'],
];
export function characterFamily(name:string):string|undefined {
 for (const [pattern, title] of modelFamilies) {
  const match=pattern.exec(name);
  if (match) return title||match[0].trim();
 }
}
const oldNames = new Map(Object.values(npcIdentities).flatMap(entry=>'previous' in entry?[[entry.previous,entry.name] as const]:[]));
export const characterGroup=(name:string)=>characterFamily(name)??(oldNames.get(name)||name).split(/[·（(]/)[0].trim();
export function characterVariantLabel(name:string):string {
 const family=modelFamilies.find(([pattern])=>pattern.test(name));
 const suffix=family?name.replace(family[0],''):name.slice(characterGroup(name).length);
 return suffix.replace(/^\s*·?\s*/, '')||(family?'原版':name);
}
// Keep start/loop/end together, then use natural numeric ordering for variants.
export function compareActionNames(a:string,b:string){
 const phase=(v:string)=>{const m=v.match(/(?:^| · )(开始|持续|结束)(?= · |$)/);return {base:v.replace(/(?:^| · )(开始|持续|结束)(?= · |$)/g,''),rank:m?['开始','持续','结束'].indexOf(m[1]):-1};};
 const x=phase(a),y=phase(b);return collator.compare(x.base,y.base)||x.rank-y.rank||collator.compare(a,b);
}
export function sortActions(actions:readonly Action[],favorites:ReadonlySet<string>,mode:ActionSort):Action[]{
 return [...actions].sort((a,b)=>{
  const starred=Number(favorites.has(b.id))-Number(favorites.has(a.id));if(starred)return starred;
  if(mode==='source')return 0;
  if(mode==='name')return collator.compare(a.label,b.label)||collator.compare(a.id,b.id);
  const category=(a.category||'常用'),other=(b.category||'常用');
  const rank=(name:string)=>{const i=categories.indexOf(name);return i<0?categories.length:i;};
  const delta=rank(category)-rank(other)||collator.compare(category,other);if(delta)return delta;
  if(category==='常用'){const common=(id:string)=>{const i=['idle','interact','pickup','walk'].indexOf(id);return i<0?4:i;};const d=common(a.id)-common(b.id);if(d)return d;}
  return compareActionNames(a.label,b.label)||collator.compare(a.id,b.id);
 });
}
