import rawPresets from './cafe-presets.json';
import type { CafeItem, CafeLayout } from './cafe-layout';
import type { FurnitureCatalogItem } from './shared';

export interface CafePresetItem {
  base: string;
  empty: string;
  mount: 'floor' | 'left' | 'right';
  x: number;
  z: number;
  height: number;
  yaw: number;
}

export interface CafePreset {
  id: string;
  name: string;
  official: boolean;
  width: number;
  depth: number;
  floor: string;
  wall: string;
  background: string;
  fieldStage?: string;
  fieldControl?: 'auto' | 'manual';
  defaultMode?: 'fixed' | 'visit';
  defaultVisitors?: string[];
  items: CafePresetItem[];
}

export const cafePresets: CafePreset[] = rawPresets as CafePreset[];

// Collect matching interactive students for a room's furniture items up to `limit`.
// Pass 1 covers the primary variant of each distinct furniture base first so later
// items (like f4106 龟背竹白色花盆 -> tsukuyo) are not crowded out by earlier multi-variant items;
// Pass 2 fills remaining slots with alternate variants' participants.
export function matchingCafeVisitors(
  items: ReadonlyArray<{ base: string }>,
  catalog: Map<string, FurnitureCatalogItem> | ReadonlyArray<FurnitureCatalogItem>,
  limit = 8,
): string[] {
  const byId = catalog instanceof Map ? catalog : new Map(catalog.map(i => [i.id, i]));
  const distinctBases: FurnitureCatalogItem[] = [];
  const seenBase = new Set<string>();
  for (const item of items) {
    if (seenBase.has(item.base)) continue;
    seenBase.add(item.base);
    const entry = byId.get(item.base);
    if (entry?.variants.length) distinctBases.push(entry);
  }
  const chosen: string[] = [];
  const push = (id: string) => {
    if (id && !chosen.includes(id) && chosen.length < limit) chosen.push(id);
  };
  for (const entry of distinctBases) {
    for (const p of entry.variants[0]?.participants || []) push(p.characterId);
    if (chosen.length >= limit) return chosen;
  }
  for (const entry of distinctBases) {
    for (const v of entry.variants.slice(1)) {
      for (const p of v.participants) push(p.characterId);
      if (chosen.length >= limit) return chosen;
    }
  }
  return chosen;
}

export function buildPresetLayout(
  presetId: string,
  catalog: FurnitureCatalogItem[],
  mode: 'fixed' | 'visit' = 'fixed',
): CafeLayout | undefined {
  const preset = cafePresets.find(p => p.id === presetId);
  if (!preset) return undefined;
  const byId = new Map(catalog.map(i => [i.id, i]));
  const usedActors = new Set<string>();
  const items: CafeItem[] = [];

  for (const raw of preset.items) {
    const entry = byId.get(raw.base);
    if (!entry) continue;
    const empty = entry.emptyVariants?.find(v => v.id === raw.empty)?.id || entry.emptyVariants?.[0]?.id || '';
    let actor = '';
    let interaction = '';
    if (entry.variants.length) {
      for (const v of entry.variants) {
        const part = v.participants[0];
        if (!part) continue;
        if (mode === 'fixed' && !actor && usedActors.size < 6 && !usedActors.has(part.characterId)) {
          actor = part.characterId;
          interaction = part.furnitureId;
          usedActors.add(part.characterId);
          break;
        }
      }
    }
    if (!empty && !actor) {
      const part = entry.variants[0]?.participants[0];
      if (!part) continue;
      actor = part.characterId;
      interaction = part.furnitureId;
    }
    items.push({
      id: crypto.randomUUID(),
      base: raw.base,
      empty,
      actor: mode === 'visit' && empty ? '' : actor,
      interaction: mode === 'visit' && empty ? '' : interaction,
      mount: raw.mount,
      x: raw.x,
      z: raw.z,
      height: raw.height,
      yaw: raw.yaw,
    });
  }

  return {
    id: crypto.randomUUID(),
    name: preset.name.slice(0, 80),
    width: preset.width,
    depth: preset.depth,
    open: false,
    openFloor: true,
    floor: preset.fieldStage ? '' : (byId.has(preset.floor) ? preset.floor : 'f1'),
    wall: preset.fieldStage ? '' : (byId.has(preset.wall) ? preset.wall : 'f2'),
    background: preset.fieldStage ? '' : (preset.background && byId.has(preset.background) ? preset.background : ''),
    snap: !preset.fieldStage,
    items,
    mode,
    visitors: mode === 'visit'
      ? (preset.defaultVisitors?.length ? [...preset.defaultVisitors] : matchingCafeVisitors(items, byId, 8))
      : [],
    ...(preset.fieldStage ? { fieldStage: preset.fieldStage, fieldControl: preset.fieldControl || 'auto' } : {}),
  };
}
