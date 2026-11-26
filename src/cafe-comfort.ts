import comfortTableRaw from './furniture-comfort.json';
import furnitureSetsRaw from './furniture-sets.json';
import type { CafeLayout } from './cafe-layout';
import type { FurnitureCatalogItem } from './shared';

export type FurnitureRarity = 'N' | 'R' | 'SR' | 'SSR';

const comfortTable = comfortTableRaw as unknown as Record<string, [number, FurnitureRarity]>;
const furnitureSets = furnitureSetsRaw as { labels: Record<string, string>; items: Record<string, number> };

// Precompute total unique furniture count per official theme set
const setTotals = new Map<number, number>();
for (const setId of Object.values(furnitureSets.items)) {
  setTotals.set(setId, (setTotals.get(setId) || 0) + 1);
}

export function getFurnitureComfortInfo(baseId: string): { comfort: number; rarity: FurnitureRarity } {
  const hit = comfortTable[baseId];
  if (hit) return { comfort: hit[0], rarity: hit[1] };
  return { comfort: 60, rarity: 'R' };
}

export interface CafeRankInfo {
  rank: number;
  minComfort: number;
  maxComfort: number;
  visitorSlots: number;
  apPerHour: number;
  creditsPerHour: number;
}

// Modeled on official Blue Archive Cafe Rank 1..10 comfort tiers and visitor capacities.
export const CAFE_RANKS: readonly CafeRankInfo[] = [
  { rank: 1, minComfort: 0, maxComfort: 500, visitorSlots: 3, apPerHour: 6.3, creditsPerHour: 2560 },
  { rank: 2, minComfort: 500, maxComfort: 1000, visitorSlots: 3, apPerHour: 10.6, creditsPerHour: 4310 },
  { rank: 3, minComfort: 1000, maxComfort: 1500, visitorSlots: 4, apPerHour: 14.3, creditsPerHour: 6080 },
  { rank: 4, minComfort: 1500, maxComfort: 2000, visitorSlots: 4, apPerHour: 18.0, creditsPerHour: 7820 },
  { rank: 5, minComfort: 2000, maxComfort: 2500, visitorSlots: 5, apPerHour: 21.6, creditsPerHour: 9570 },
  { rank: 6, minComfort: 2500, maxComfort: 3000, visitorSlots: 5, apPerHour: 25.0, creditsPerHour: 11300 },
  { rank: 7, minComfort: 3000, maxComfort: 3500, visitorSlots: 6, apPerHour: 28.0, creditsPerHour: 13000 },
  { rank: 8, minComfort: 3500, maxComfort: 4000, visitorSlots: 7, apPerHour: 30.8, creditsPerHour: 14650 },
  { rank: 9, minComfort: 4000, maxComfort: 4500, visitorSlots: 7, apPerHour: 33.4, creditsPerHour: 16200 },
  { rank: 10, minComfort: 4500, maxComfort: 5000, visitorSlots: 8, apPerHour: 36.0, creditsPerHour: 17800 },
];

export interface CafeSetProgress {
  id: number;
  name: string;
  uniqueCount: number;
  totalCount: number;
  bonus: number;
}

export interface CafeComfortSummary {
  baseComfort: number;
  setBonus: number;
  totalComfort: number;
  rank: CafeRankInfo;
  nextRank?: CafeRankInfo;
  progressPct: number;
  visitorSlots: number;
  itemCount: number;
  activeSets: CafeSetProgress[];
}

function setBonusFor(uniqueCount: number, totalCount: number): number {
  if (uniqueCount >= 15 || (totalCount >= 4 && uniqueCount >= totalCount)) return 800;
  if (uniqueCount >= 10) return 500;
  if (uniqueCount >= 6) return 250;
  if (uniqueCount >= 3) return 100;
  return 0;
}

export function evaluateCafeComfort(
  layout: CafeLayout,
  catalog?: Map<string, FurnitureCatalogItem> | ReadonlyArray<FurnitureCatalogItem>,
): CafeComfortSummary {
  const byId = catalog
    ? (catalog instanceof Map ? catalog : new Map(catalog.map(i => [i.id, i])))
    : undefined;

  let baseComfort = 0;
  let itemCount = 0;
  const setPieces = new Map<number, Set<string>>();

  const countPiece = (baseId: string) => {
    if (!baseId) return;
    const catEntry = byId?.get(baseId);
    const info = getFurnitureComfortInfo(baseId);
    const comfort = catEntry?.comfort ?? info.comfort;
    baseComfort += comfort;
    itemCount++;
    const setId = catEntry?.set?.id ?? furnitureSets.items[baseId];
    if (setId) {
      let pieces = setPieces.get(setId);
      if (!pieces) {
        pieces = new Set<string>();
        setPieces.set(setId, pieces);
      }
      pieces.add(baseId);
    }
  };

  // Interiors: floor, wallpaper, background (only when visible in current room style)
  if (!layout.open || layout.openFloor) countPiece(layout.floor);
  if (!layout.open) {
    countPiece(layout.wall);
    countPiece(layout.background);
  }
  // Placed items
  for (const item of layout.items) {
    if (layout.open && item.mount !== 'floor') continue;
    countPiece(item.base);
  }

  let setBonus = 0;
  const activeSets: CafeSetProgress[] = [];
  for (const [setId, pieces] of setPieces) {
    const totalCount = Math.max(pieces.size, setTotals.get(setId) || pieces.size);
    const bonus = setBonusFor(pieces.size, totalCount);
    setBonus += bonus;
    if (pieces.size >= 2) {
      activeSets.push({
        id: setId,
        name: furnitureSets.labels[String(setId)] || `系列 ${setId}`,
        uniqueCount: pieces.size,
        totalCount,
        bonus,
      });
    }
  }
  activeSets.sort((a, b) => b.bonus - a.bonus || b.uniqueCount - a.uniqueCount || a.id - b.id);

  const totalComfort = baseComfort + setBonus;
  let rank = CAFE_RANKS[0];
  for (const r of CAFE_RANKS) {
    if (totalComfort >= r.minComfort) rank = r;
  }
  const nextRank = CAFE_RANKS.find(r => r.rank === rank.rank + 1);
  const progressPct = nextRank
    ? Math.max(0, Math.min(100, Math.round(((totalComfort - rank.minComfort) / (nextRank.minComfort - rank.minComfort)) * 100)))
    : 100;

  return {
    baseComfort,
    setBonus,
    totalComfort,
    rank,
    nextRank,
    progressPct,
    visitorSlots: rank.visitorSlots,
    itemCount,
    activeSets,
  };
}

export function bondRankFromPats(pats: number): { level: number; current: number; needed: number } {
  const total = Math.max(0, Math.floor(pats || 0));
  let level = 1;
  let rem = total;
  while (level < 50) {
    const need = level < 10 ? 2 : level < 20 ? 3 : level < 35 ? 4 : 5;
    if (rem < need) return { level, current: rem, needed: need };
    rem -= need;
    level++;
  }
  return { level: 50, current: 0, needed: 0 };
}
