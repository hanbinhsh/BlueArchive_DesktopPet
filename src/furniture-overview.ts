import { filterFurnitureCatalog, type FurnitureFilters } from './catalog';
import type { FurnitureCatalogItem, PanelState } from './shared';

const el = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;

let state: PanelState;
let send: (name: string, value?: unknown) => Promise<boolean>;
let occupancy: NonNullable<FurnitureFilters['occupancy']> = 'all';
let lastKey = '';
let optionsKey = '';

function syncSelectOptions(select: HTMLSelectElement, values: string[], allLabel: string) {
  const prev = select.value;
  select.replaceChildren(new Option(allLabel, ''));
  for (const v of values) select.append(new Option(v, v));
  select.value = values.includes(prev) ? prev : '';
}

function syncFilterOptions(catalog: FurnitureCatalogItem[]) {
  const school = el<HTMLSelectElement>('furnitureSchool').value;
  const key = JSON.stringify([catalog.length, school]);
  if (key === optionsKey) return;
  optionsKey = key;

  const subCats = [...new Set(catalog.map(i => i.subCategoryLabel))].sort((a, b) => a.localeCompare(b, 'zh-CN'));
  const schools = [...new Set(catalog.flatMap(i => i.schools))].sort((a, b) => a.localeCompare(b, 'zh-CN'));
  const clubSource = school ? catalog.filter(i => i.schools.includes(school)) : catalog;
  const clubs = [...new Set(clubSource.flatMap(i => i.clubs))].sort((a, b) => a.localeCompare(b, 'zh-CN'));

  syncSelectOptions(el<HTMLSelectElement>('furnitureSubCategory'), subCats, '全部类型');
  syncSelectOptions(el<HTMLSelectElement>('furnitureSchool'), schools, '全部学院');
  syncSelectOptions(el<HTMLSelectElement>('furnitureClub'), clubs, '全部社团');
}

function isEmptyActive(itemId: string): boolean {
  return !!state.furniture?.standalone && state.furniture.id === '__empty__:' + itemId;
}

function isVariantActive(variant: FurnitureCatalogItem['variants'][number]): boolean {
  if (!state.furniture || state.furniture.standalone) return false;
  return variant.participants.some(
    p => p.characterId === state.settings.character && p.furnitureId === state.furniture!.id,
  );
}

function updateActiveStates() {
  const root = el('furnitureCatalogGrid');
  root.querySelectorAll<HTMLButtonElement>('[data-empty-furniture]').forEach(btn => {
    btn.setAttribute('aria-pressed', String(isEmptyActive(btn.dataset.emptyFurniture!)));
    btn.disabled = !state.ready;
  });
  root.querySelectorAll<HTMLButtonElement>('[data-variant-key]').forEach(btn => {
    const active = btn.dataset.participants
      ? btn.dataset.participants.split(',').some(pair => {
          const [cid, fid] = pair.split(':');
          return !state.furniture?.standalone && cid === state.settings.character && fid === state.furniture?.id;
        })
      : false;
    btn.setAttribute('aria-pressed', String(active));
    btn.disabled = !state.ready;
  });
}

export function renderFurnitureOverview(value: PanelState) {
  state = value;
  const catalog = state.furnitureCatalog || [];
  syncFilterOptions(catalog);

  el<HTMLButtonElement>('overviewCloseFurniture').disabled = !state.furniture || (!state.ready && !state.error);
  el('furnitureActiveStatus').textContent = state.furniture
    ? `当前正在展示：${state.furniture.name}（拖动可移动场景，单击重播）`
    : '浏览全部已适配的咖啡厅家具与探索场景，可选择无人状态、单人或多人同步互动。';

  const query = el<HTMLInputElement>('furnitureSearch').value.trim();
  const subCategory = el<HTMLSelectElement>('furnitureSubCategory').value;
  const school = el<HTMLSelectElement>('furnitureSchool').value;
  const club = el<HTMLSelectElement>('furnitureClub').value;

  const hasFilters = Boolean(query || occupancy !== 'all' || subCategory || school || club);
  el('resetFurnitureFilters').hidden = !hasFilters;

  for (const [id, mode] of [
    ['furnOccAll', 'all'],
    ['furnOccEmpty', 'empty'],
    ['furnOccSolo', 'solo'],
    ['furnOccMulti', 'multi'],
  ] as const) {
    el(id).setAttribute('aria-pressed', String(occupancy === mode));
  }

  const key = JSON.stringify([catalog.length, query, occupancy, subCategory, school, club]);
  if (key === lastKey) {
    updateActiveStates();
    return;
  }
  lastKey = key;

  const filtered = filterFurnitureCatalog(catalog, { query, occupancy, subCategory, school, club });
  const totalVariants = filtered.reduce((n, i) => n + i.variants.length + (i.hasEmpty ? 1 : 0), 0);
  el('furnitureCatalogCount').textContent = `显示 ${filtered.length} / ${catalog.length} 件家具 · ${totalVariants} 种展示`;

  const root = el('furnitureCatalogGrid');
  const frag = document.createDocumentFragment();
  for (const item of filtered) {
    const card = document.createElement('article');
    card.className = 'furn-card';
    card.dataset.furnitureBase = item.id;

    const head = document.createElement('div');
    head.className = 'furn-card-head';
    const title = document.createElement('h3');
    title.textContent = item.name;
    const badges = document.createElement('div');
    badges.className = 'furn-badges';
    const catBadge = document.createElement('span');
    catBadge.className = 'furn-badge';
    catBadge.textContent = item.subCategoryLabel;
    badges.append(catBadge);
    if (item.variants.some(v => v.partySize >= 3)) {
      const b = document.createElement('span');
      b.className = 'furn-badge multi';
      b.textContent = '三人互动';
      badges.append(b);
    } else if (item.variants.some(v => v.multi)) {
      const b = document.createElement('span');
      b.className = 'furn-badge multi';
      b.textContent = '双人互动';
      badges.append(b);
    }
    head.append(title, badges);
    card.append(head);

    if (item.schools.length || item.clubs.length) {
      const meta = document.createElement('div');
      meta.className = 'furn-meta';
      const parts: string[] = [];
      if (item.schools.length) parts.push(item.schools.join(' / '));
      if (item.clubs.length) parts.push(item.clubs.join(' / '));
      meta.textContent = parts.join(' · ');
      card.append(meta);
    }

    const chips = document.createElement('div');
    chips.className = 'furn-chips';

    if (item.hasEmpty) {
      const emptyBtn = document.createElement('button');
      emptyBtn.className = 'furn-chip empty-chip';
      emptyBtn.dataset.emptyFurniture = item.id;
      emptyBtn.textContent = '无人状态';
      emptyBtn.setAttribute('aria-pressed', String(isEmptyActive(item.id)));
      emptyBtn.disabled = !state.ready;
      emptyBtn.onclick = () => {
        el('notice').textContent = `正在展示无人家具：${item.name}`;
        void send('furniture-empty', item.id);
      };
      chips.append(emptyBtn);
    }

    for (const v of item.variants) {
      const btn = document.createElement('button');
      btn.className = 'furn-chip ' + (v.multi ? 'multi-chip' : 'solo-chip');
      btn.dataset.variantKey = v.key;
      btn.dataset.participants = v.participants.map(p => `${p.characterId}:${p.furnitureId}`).join(',');
      btn.textContent = v.label;
      if (v.note) btn.title = v.note;
      btn.setAttribute('aria-pressed', String(isVariantActive(v)));
      btn.disabled = !state.ready;
      btn.onclick = () => {
        const currentMatch = v.participants.find(p => p.characterId === state.settings.character);
        const chosen = currentMatch || v.participants[0];
        el('notice').textContent = `正在打开：${item.name}（${v.label}）`;
        void send('furniture-open', { characterId: chosen.characterId, furnitureId: chosen.furnitureId });
      };
      chips.append(btn);
    }

    card.append(chips);
    frag.append(card);
  }

  root.replaceChildren(frag);
  if (!filtered.length) {
    const empty = document.createElement('p');
    empty.className = 'furn-empty';
    empty.textContent = '没有匹配的家具，请调整搜索关键词或筛选条件。';
    root.append(empty);
  }
}

export function setupFurnitureOverview(command: typeof send) {
  send = command;
  el('overviewCloseFurniture').onclick = () => { void send('furniture', ''); };
  el('furnitureSearch').addEventListener('input', () => { if (state) renderFurnitureOverview(state); });
  el('furnitureSubCategory').addEventListener('change', () => { if (state) renderFurnitureOverview(state); });
  el('furnitureSchool').addEventListener('change', () => { optionsKey = ''; if (state) renderFurnitureOverview(state); });
  el('furnitureClub').addEventListener('change', () => { if (state) renderFurnitureOverview(state); });
  for (const [id, mode] of [
    ['furnOccAll', 'all'],
    ['furnOccEmpty', 'empty'],
    ['furnOccSolo', 'solo'],
    ['furnOccMulti', 'multi'],
  ] as const) {
    el(id).onclick = () => { occupancy = mode; if (state) renderFurnitureOverview(state); };
  }
  el('resetFurnitureFilters').onclick = () => {
    el<HTMLInputElement>('furnitureSearch').value = '';
    el<HTMLSelectElement>('furnitureSubCategory').value = '';
    el<HTMLSelectElement>('furnitureSchool').value = '';
    el<HTMLSelectElement>('furnitureClub').value = '';
    occupancy = 'all';
    optionsKey = '';
    if (state) renderFurnitureOverview(state);
  };
}
