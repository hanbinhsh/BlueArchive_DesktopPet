import catalogMetaRaw from './catalog-meta.json';
import furnitureSets from './furniture-sets.json';
import npcIdentities from './npc-identities.json';
import { getFurnitureComfortInfo } from './cafe-comfort';
import { characterGroup } from './library';
import type { CharacterSummary, Furniture, FurnitureCatalogItem, FurnitureParticipantVariant, ModelKind } from './shared';

export interface CharacterMeta {
  school: string;
  club: string;
  tags: string[];
}

export interface EmptyFurnitureRecord {
  id: string;
  name: string;
  category: string;
  subCategory: string;
  subCategoryLabel: string;
  model: string;
  clip: string;
  duration: number;
  yaw: number;
  sourceTimeline?: string;
  baseId?: string;
  variantLabel?: string;
  video?: string;
}

export interface CostumeFurnitureSource {
  directory: string;
  name: string;
  furniture: Furniture[];
}

const catalogMeta = catalogMetaRaw as Record<string, CharacterMeta>;
const characterVariants: Record<string, {base:string}> = npcIdentities;

const nonRecruitableCostumes = new Set([
  'aris_battle_carrier', 'aris_battle_light', 'asuka', 'hina_pajamas', 'kei_carrier', 'kei_combat_story', 'kei_story',
  'midori_coat', 'momoi_coat', 'natsu_band_relax', 'np0283', 'plana', 'shiroko_terror_story',
  'toki_armor', 'toki_battle_story', 'toki_combat', 'yukino',
]);

export function isRecruitableCharacter(id: string): boolean {
  const base = characterVariants[id]?.base || id;
  return !base.startsWith('npc_') && !nonRecruitableCostumes.has(base);
}

export function characterMeta(id: string): CharacterMeta {
  const known = catalogMeta[id];
  if (known) return known;
  const variant = catalogMeta[characterVariants[id]?.base];
  if (variant) return { ...variant, tags: ['NPC'] };
  if (id.startsWith('npc_')) return { school: '其他', club: '非可招募角色', tags: ['NPC'] };
  return { school: '其他', club: '无所属 / 其他', tags: ['原版'] };
}

export function baseFurnitureId(id: string): string {
  if (id.startsWith('bedroom_bed_')) return 'bedroom_bed';
  if (id.startsWith('bedroom_windowsofa_')) return 'bedroom_windowsofa';
  if (id.startsWith('field_')) {
    return id.replace(/_(?:start|ing|end)$/i, '');
  }
  const multiMatch = id.match(/^([a-z0-9]+)_multi\d+$/i);
  if (multiMatch) return multiMatch[1];
  const numericSuffix = id.match(/^(.+)_\d+$/);
  if (numericSuffix) return numericSuffix[1];
  return id;
}

function cleanBaseName(name: string): string {
  return name
    .replace(/（(?:双人|三人|多人|无人)）.*$/, '')
    .replace(/\s*·\s*(?:动作\s*\d+|坐卧|安睡|翻身|坐姿|起身|休息|坐下|归放|阅览|取书|关闭|查看|打开|告别|抚摸|靠近|下来|弹跳|坐上|结束|发言|上前|演奏|互动|启动|离席|休憩|就座|离开|操作)$/, '')
    .trim() || name;
}

function detectPartySize(f: Furniture): number {
  const multiMatch = f.id.match(/_multi(\d+)$/i);
  if (multiMatch) return Math.max(2, Number(multiMatch[1]));
  if (f.name.includes('（三人）') || f.name.includes('(三人)')) return 3;
  if (f.name.includes('（双人）') || f.name.includes('(双人)')) return 2;
  if (f.name.includes('（多人）') || f.name.includes('(多人)')) {
    const note = f.note || '';
    const m = note.match(/与([^同步]+)同步互动/);
    if (m) return m[1].split('、').length + 1;
    return 3;
  }
  if (f.note && f.note.includes('同步互动')) {
    const m = f.note.match(/与([^同步·]+)/);
    if (m) return m[1].split('、').filter(s => s.trim()).length + 1;
    return 2;
  }
  return 1;
}

function shortCharName(fullName: string): string {
  return fullName.replace(/\s*·\s*原版(?:（NPC）)?$/, '').trim();
}

function partnerNames(note?: string): string[] {
  return note?.match(/与([^同步]+?)同步互动/)?.[1].split('、').map(name=>shortCharName(name.trim()))||[];
}

export function buildFurnitureCatalog(
  costumes: CostumeFurnitureSource[],
  emptyEntries: EmptyFurnitureRecord[],
): FurnitureCatalogItem[] {
  const emptyMap = new Map(emptyEntries.filter(e => !e.baseId).map(e => [e.id, e]));
  const emptyVariants = new Map<string, { id: string; label: string }[]>();
  for (const e of emptyEntries) {
    const id = e.baseId || e.id;
    const entries = emptyVariants.get(id) || [];
    entries.push({ id: e.id, label: e.variantLabel || '无人状态' });
    emptyVariants.set(id, entries);
  }
  const items = new Map<string, {
    id: string;
    name: string;
    category: string;
    subCategory: string;
    subCategoryLabel: string;
    hasEmpty: boolean;
    schools: Set<string>;
    clubs: Set<string>;
    rawVariants: {
      characterId: string;
      characterName: string;
      furnitureId: string;
      name: string;
      note?: string;
      partySize: number;
      sourceGroup?: string;
      duration: number;
      school: string;
      club: string;
    }[];
  }>();

  for (const e of emptyMap.values()) {
    items.set(e.id, {
      id: e.id,
      name: e.name,
      category: e.category,
      subCategory: e.subCategory,
      subCategoryLabel: e.subCategoryLabel,
      hasEmpty: true,
      schools: new Set(),
      clubs: new Set(),
      rawVariants: [],
    });
  }

  for (const costume of costumes) {
    const meta = characterMeta(costume.directory);
    for (const f of costume.furniture) {
      const base = baseFurnitureId(f.id);
      const isSpecial = base.startsWith('bedroom_') || base.startsWith('field_');
      let entry = items.get(base);
      if (!entry) {
        const empty = emptyMap.get(base);
        entry = {
          id: base,
          name: empty?.name || cleanBaseName(f.name),
          category: empty?.category || (isSpecial ? 'Special' : 'Furnitures'),
          subCategory: empty?.subCategory || (isSpecial ? 'Special' : 'Prop'),
          subCategoryLabel: empty?.subCategoryLabel || (isSpecial ? '探索与卧室' : '摆件'),
          hasEmpty: !!empty,
          schools: new Set(),
          clubs: new Set(),
          rawVariants: [],
        };
        items.set(base, entry);
      }
      entry.schools.add(meta.school);
      entry.clubs.add(meta.club);
      entry.rawVariants.push({
        characterId: costume.directory,
        characterName: shortCharName(costume.name),
        furnitureId: f.id,
        name: f.name,
        note: f.note,
        partySize: detectPartySize(f),
        sourceGroup: f.sourceGroup,
        duration: f.duration,
        school: meta.school,
        club: meta.club,
      });
    }
  }

  const result: FurnitureCatalogItem[] = [];
  const sets = furnitureSets as { labels: Record<string, string>; items: Record<string, number> };
  for (const entry of items.values()) {
    const variants: FurnitureParticipantVariant[] = [];
    const multiBuckets = new Map<string, typeof entry.rawVariants>();
    const soloList: typeof entry.rawVariants = [];
    const matchingGroups = new Map<string, Set<string>>();
    const sceneKey = (v: typeof entry.rawVariants[number]) => {
      const team = [...new Set([v.characterName, ...partnerNames(v.note)])].sort();
      return JSON.stringify([v.name, v.partySize, v.duration, team]);
    };
    for (const variant of entry.rawVariants) {
      if (variant.partySize < 2 || !variant.sourceGroup) continue;
      const key = sceneKey(variant);
      const groups = matchingGroups.get(key) || new Set<string>();
      groups.add(variant.sourceGroup);
      matchingGroups.set(key, groups);
    }

    for (const v of entry.rawVariants) {
      if (v.partySize >= 2) {
        const key = sceneKey(v);
        const matches = matchingGroups.get(key);
        const source = v.sourceGroup || (matches?.size === 1 ? [...matches][0] : undefined);
        const bucketKey = source ? JSON.stringify([v.partySize,source,v.name]) : key;
        const list = multiBuckets.get(bucketKey) || [];
        list.push(v);
        multiBuckets.set(bucketKey, list);
      } else {
        soloList.push(v);
      }
    }

    for (const [bkey, rawGroup] of multiBuckets) {
      const seenChars = new Set<string>();
      const group = rawGroup.filter(g => {
        if (seenChars.has(g.characterId)) return false;
        seenChars.add(g.characterId);
        return true;
      });
      group.sort((a, b) => a.characterName.localeCompare(b.characterName, 'zh-CN'));
      const first = group[0];
      const partySize = Math.max(first.partySize, group.length);
      const actionSuffix = first.name.match(/动作\s*\d+/)?.[0] || first.name.split(' · ').slice(1).join(' · ').replace(/（(?:双人|三人|多人)）.*$/, '').trim();
      const displayNames = [...new Set(group.flatMap(v=>[v.characterName, ...partnerNames(v.note)]))].sort((a,b)=>a.localeCompare(b,'zh-CN'));
      const names = displayNames.join(' / ');
      const prefix = partySize >= 3 ? `${partySize}人` : '双人';
      variants.push({
        key: `multi:${entry.id}:${bkey}`,
        characterId: first.characterId,
        characterName: names,
        furnitureId: first.furnitureId,
        label: `${prefix} · ${names}${actionSuffix ? `（${actionSuffix}）` : ''}`,
        note: first.note,
        multi: true,
        partySize,
        participants: group.map(g => ({
          characterId: g.characterId,
          characterName: g.characterName,
          furnitureId: g.furnitureId,
        })),
        schools: [...new Set(group.map(g => g.school))],
        clubs: [...new Set(group.map(g => g.club))],
      });
    }

    soloList.sort((a, b) => a.characterName.localeCompare(b.characterName, 'zh-CN') || a.name.localeCompare(b.name, 'zh-CN'));
    for (const v of soloList) {
      const actionPart = v.name.includes('·') ? v.name.split('·').slice(1).join('·').trim() : '';
      variants.push({
        key: `solo:${v.characterId}:${v.furnitureId}`,
        characterId: v.characterId,
        characterName: v.characterName,
        furnitureId: v.furnitureId,
        label: actionPart ? `${v.characterName} · ${actionPart}` : v.characterName,
        note: v.note,
        multi: false,
        partySize: 1,
        participants: [{ characterId: v.characterId, characterName: v.characterName, furnitureId: v.furnitureId }],
        schools: [v.school],
        clubs: [v.club],
      });
    }

    const tags: string[] = [entry.subCategoryLabel];
    if (entry.hasEmpty) tags.push('无人可用');
    if (variants.some(v => !v.multi)) tags.push('单人互动');
    if (variants.some(v => v.multi)) tags.push('多人互动');
    if (variants.some(v => v.partySize >= 3)) tags.push('三人互动');

    const setId = entry.subCategory === 'Trophy' ? 126 : sets.items[entry.id];
    const comfortInfo = getFurnitureComfortInfo(entry.id);
    result.push({
      id: entry.id,
      name: entry.name,
      category: entry.category,
      subCategory: entry.subCategory,
      subCategoryLabel: entry.subCategoryLabel,
      hasEmpty: entry.hasEmpty,
      schools: [...entry.schools].sort((a, b) => a.localeCompare(b, 'zh-CN')),
      clubs: [...entry.clubs].sort((a, b) => a.localeCompare(b, 'zh-CN')),
      tags,
      variants,
      emptyVariants: emptyVariants.get(entry.id),
      comfort: comfortInfo.comfort,
      rarity: comfortInfo.rarity,
      ...(setId ? { set: { id: setId, name: sets.labels[setId] } } : {}),
    });
  }

  result.sort((a, b) => {
    const am = a.variants.some(v => v.multi) ? 0 : 1;
    const bm = b.variants.some(v => v.multi) ? 0 : 1;
    if (am !== bm) return am - bm;
    return a.name.localeCompare(b.name, 'zh-CN');
  });
  return result;
}

export interface CharacterFilters {
  query?: string;
  school?: string;
  club?: string;
  tag?: string;
  modelKind?: ModelKind;
  recruitable?: boolean;
  onlyFavorites?: boolean;
  favoriteGroups?: string[];
  groupOf: (name: string) => string;
}

export function filterCharacters(characters: CharacterSummary[], f: CharacterFilters): CharacterSummary[] {
  const q = (f.query || '').trim().toLowerCase();
  const favSet = f.onlyFavorites ? new Set(f.favoriteGroups || []) : null;
  return characters.filter(c => {
    if (favSet && !favSet.has(f.groupOf(c.name))) return false;
    if (f.school && c.school !== f.school) return false;
    if (f.club && c.club !== f.club) return false;
    if (f.tag && !(c.tags || []).includes(f.tag)) return false;
    if (f.modelKind && (c.modelKind ?? 'sd') !== f.modelKind) return false;
    if (f.recruitable !== undefined && (c.recruitable ?? isRecruitableCharacter(c.id)) !== f.recruitable) return false;
    if (q) {
      const hay = [c.name, f.groupOf(c.name), c.id, c.school || '', c.club || '', ...(c.aliases || []), ...(c.tags || [])].join(' ').toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

const rosterSections = ['可招募角色', '其他角色', '其他'] as const;
const nonSdCharacters = new Set(['plana', 'npc_arona', 'npc_beatrice_gematria', 'npc_battle_npc_np0185']);
const rosterNames = new Intl.Collator('zh-CN', { numeric: true });

export function groupCharacterRoster(characters: CharacterSummary[], visible: CharacterSummary[]) {
  const groups = new Map<string, { name: string; rank: number; school: string; items: CharacterSummary[] }>();
  const visibleIds = new Set(visible.map(c => c.id));
  for (const c of characters) {
    const name = characterGroup(c.name);
    const recruitable = c.recruitable ?? isRecruitableCharacter(c.id);
    const isCharacter = (c.modelKind ?? 'sd') === 'sd' || nonSdCharacters.has(c.id);
    const rank = recruitable ? 0 : isCharacter ? 1 : 2;
    const school = c.school === '其他' ? '' : c.school || '';
    let group = groups.get(name);
    if (!group) {
      group = { name, rank, school, items: [] };
      groups.set(name, group);
    } else if (rank < group.rank || (rank === group.rank && !group.school)) {
      group.rank = rank;
      group.school = school;
    }
    if (visibleIds.has(c.id)) group.items.push(c);
  }

  return [...groups.values()]
    .filter(group => group.items.length > 0)
    .sort((a, b) =>
      a.rank - b.rank ||
      (a.rank === 0 && (Number(!a.school) - Number(!b.school) || rosterNames.compare(a.school, b.school))) ||
      rosterNames.compare(a.name, b.name),
    )
    .map(({ name, rank, items }) => ({ name, section: rosterSections[rank], items }));
}

export interface FurnitureFilters {
  query?: string;
  occupancy?: 'all' | 'empty' | 'empty-only' | 'interactive' | 'solo' | 'multi';
  subCategory?: string;
  school?: string;
  club?: string;
}

export function filterFurnitureCatalog(items: FurnitureCatalogItem[], f: FurnitureFilters): FurnitureCatalogItem[] {
  const q = (f.query || '').trim().toLowerCase();
  return items.filter(item => {
    if (f.occupancy === 'empty' && !item.hasEmpty) return false;
    if (f.occupancy === 'empty-only' && (!item.hasEmpty || item.variants.length > 0)) return false;
    if (f.occupancy === 'interactive' && !item.variants.length) return false;
    if (f.occupancy === 'solo' && !item.variants.some(v => !v.multi)) return false;
    if (f.occupancy === 'multi' && !item.variants.some(v => v.multi)) return false;
    if (f.subCategory && item.subCategoryLabel !== f.subCategory) return false;
    if (f.school && !item.schools.includes(f.school)) return false;
    if (f.club && !item.clubs.includes(f.club)) return false;
    if (q) {
      const hay = [
        item.id,
        item.name,
        item.subCategoryLabel,
        item.set?.name || '',
        ...item.schools,
        ...item.clubs,
        ...item.tags,
        ...item.variants.map(v => `${v.characterName} ${v.label}`),
      ].join(' ').toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}
