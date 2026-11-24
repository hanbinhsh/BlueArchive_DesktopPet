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
  items: CafePresetItem[];
}

export const cafePresets: CafePreset[] = rawPresets as CafePreset[];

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
  const suggestedVisitors: string[] = [];

  for (const raw of preset.items) {
    const entry = byId.get(raw.base);
    if (!entry) continue;
    const empty = entry.emptyVariants?.find(v => v.id === raw.empty)?.id || entry.emptyVariants?.[0]?.id || '';
    let actor = '';
    let interaction = '';
    if (entry.variants.length) {
      // Collect matching characters for visit mode suggestions, and optionally populate in fixed mode.
      for (const v of entry.variants) {
        const part = v.participants[0];
        if (!part) continue;
        if (!suggestedVisitors.includes(part.characterId) && suggestedVisitors.length < 6) {
          suggestedVisitors.push(part.characterId);
        }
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
    floor: byId.has(preset.floor) ? preset.floor : 'f1',
    wall: byId.has(preset.wall) ? preset.wall : 'f2',
    background: preset.background && byId.has(preset.background) ? preset.background : '',
    snap: true,
    items,
    mode,
    visitors: mode === 'visit' ? suggestedVisitors.slice(0, 5) : [],
  };
}
