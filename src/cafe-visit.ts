import { characterGroup } from './library';
import { matchingCafeVisitors } from './cafe-presets';
import type { CafeLayout } from './cafe-layout';
import type { CharacterSummary, FurnitureCatalogItem } from './shared';

export interface VisitSlotInfo {
  slotKey: string;
  shiftLabel: string;
  nextRefreshAt: number;
  nextRefreshLabel: string;
}

// Official Blue Archive Cafe refreshes visitors twice daily at 04:00 and 16:00 local time.
export const INVITE_COOLDOWN_MS = 20 * 60 * 60 * 1000;

function pad2(n: number): string {
  return String(n).padStart(2, '0');
}

function dateStamp(d: Date): string {
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

export function currentVisitSlot(now = new Date()): VisitSlotInfo {
  const hour = now.getHours();
  if (hour >= 4 && hour < 16) {
    const next = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 16, 0, 0, 0);
    return {
      slotKey: `${dateStamp(now)}-04`,
      shiftLabel: '早班 (04:00)',
      nextRefreshAt: next.getTime(),
      nextRefreshLabel: '16:00',
    };
  }
  if (hour >= 16) {
    const next = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 4, 0, 0, 0);
    return {
      slotKey: `${dateStamp(now)}-16`,
      shiftLabel: '晚班 (16:00)',
      nextRefreshAt: next.getTime(),
      nextRefreshLabel: '次日 04:00',
    };
  }
  // 00:00 ~ 03:59 belongs to previous day's 16:00 shift
  const prev = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
  const next = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 4, 0, 0, 0);
  return {
    slotKey: `${dateStamp(prev)}-16`,
    shiftLabel: '晚班 (16:00)',
    nextRefreshAt: next.getTime(),
    nextRefreshLabel: '04:00',
  };
}

export function formatCountdown(ms: number): string {
  const totalMin = Math.max(1, Math.ceil(ms / 60000));
  const h = Math.floor(totalMin / 60);
  const m = totalMin % 60;
  return h > 0 ? `${h} 小时 ${m} 分` : `${m} 分钟`;
}

// Fast deterministic PRNG (Mulberry32) seeded from string
function hashSeed(text: string): number {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function makeRng(seedText: string): () => number {
  let a = hashSeed(seedText) || 1;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function shuffleWith<T>(arr: T[], rng: () => number): T[] {
  const copy = [...arr];
  for (let i = copy.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

export interface RollVisitOptions {
  layout: CafeLayout;
  catalog: Map<string, FurnitureCatalogItem> | ReadonlyArray<FurnitureCatalogItem>;
  characters: ReadonlyArray<CharacterSummary>;
  capacity: number;
  seedKey: string;
  invitedActor?: string;
}

/**
 * Generates an official-style Blue Archive Cafe visitor roster for a shift:
 * - Invited student (via Invitation Ticket) is guaranteed to appear.
 * - No duplicate identities (different costumes of the same student cannot visit simultaneously).
 * - Students with matching interactive furniture in the room have strongly boosted visit odds.
 * - Remaining slots up to `capacity` (3..8 from Cafe Comfort Rank) are filled with random recruitable SD students.
 */
export function rollVisitRoster(opts: RollVisitOptions): string[] {
  const cap = Math.max(1, Math.min(8, Math.round(opts.capacity)));
  const rng = makeRng(opts.seedKey);
  const byId = new Map(opts.characters.map(c => [c.id, c]));
  const sdPool = opts.characters.filter(c => c.modelKind !== 'other' && c.recruitable !== false);

  const chosen: string[] = [];
  const usedGroups = new Set<string>();

  const identityOf = (id: string): string => {
    const ch = byId.get(id);
    return ch ? characterGroup(ch.name) : id;
  };

  const tryAdd = (id: string): boolean => {
    if (!id || chosen.length >= cap || chosen.includes(id)) return false;
    const ch = byId.get(id);
    if (ch && ch.modelKind === 'other') return false;
    const grp = identityOf(id);
    if (usedGroups.has(grp)) return false;
    chosen.push(id);
    usedGroups.add(grp);
    return true;
  };

  // 1. Invitation Ticket student always comes first
  if (opts.invitedActor && byId.has(opts.invitedActor)) {
    tryAdd(opts.invitedActor);
  }

  // 2. Furniture-attracted interactive students (strongly prioritized like official BA)
  const matchedAll = matchingCafeVisitors(opts.layout.items, opts.catalog, 32);
  const matchedShuffled = shuffleWith(matchedAll, rng);
  // Reserve ~1-2 slots for surprise random guests when room has >= 5 slots and plenty of students exist,
  // unless furniture already needs fewer slots.
  const furnitureQuota = cap >= 5 && sdPool.length > cap ? Math.max(2, Math.ceil(cap * 0.72)) : cap;
  for (const id of matchedShuffled) {
    if (chosen.length >= furnitureQuota) break;
    tryAdd(id);
  }

  // 3. Fill remaining slots from recruitable SD roster
  const randomCandidates = shuffleWith(sdPool.map(c => c.id), rng);
  for (const id of randomCandidates) {
    if (chosen.length >= cap) break;
    tryAdd(id);
  }

  // 4. If still under capacity (e.g. tiny roster), fall back to remaining matched actors
  for (const id of matchedShuffled) {
    if (chosen.length >= cap) break;
    tryAdd(id);
  }

  return chosen;
}

/**
 * Applies an Invitation Ticket onto an existing visitor list:
 * - Replaces any other costume of the same student identity.
 * - If already full (cap), replaces the last non-furniture visitor (or last visitor).
 */
export function applyInviteToRoster(
  current: ReadonlyArray<string>,
  invitedActor: string,
  characters: ReadonlyArray<CharacterSummary>,
  matchingSet: ReadonlySet<string>,
  cap = 8,
): string[] {
  const byId = new Map(characters.map(c => [c.id, c]));
  const invitedChar = byId.get(invitedActor);
  const invitedGroup = invitedChar ? characterGroup(invitedChar.name) : invitedActor;
  const list = current.filter(id => {
    if (id === invitedActor) return false;
    const ch = byId.get(id);
    return (ch ? characterGroup(ch.name) : id) !== invitedGroup;
  });
  if (list.length >= cap) {
    let dropIdx = -1;
    for (let i = list.length - 1; i >= 0; i--) {
      if (!matchingSet.has(list[i])) {
        dropIdx = i;
        break;
      }
    }
    list.splice(dropIdx >= 0 ? dropIdx : list.length - 1, 1);
  }
  list.unshift(invitedActor);
  return list.slice(0, cap);
}
