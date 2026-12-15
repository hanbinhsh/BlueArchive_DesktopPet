import { filterFurnitureCatalog, type FurnitureFilters } from './catalog';
import type { FurnitureCatalogItem, PanelState } from './shared';
import { setupFilterDisclosure } from './filter-disclosure';
import type { CafeHoverPreview } from './cafe-preview';

const el = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;

let state: PanelState;
let send: (name: string, value?: unknown) => Promise<boolean>;
let hoverPreview: CafeHoverPreview | undefined;
let occupancy: NonNullable<FurnitureFilters['occupancy']> = 'all';
let lastKey = '';
let lastSelection = '';
let optionsKey = '';
const setExpansion = new Map<string, boolean>();

const occupancyTabs = [
  ['furnOccAll', 'all'],
  ['furnOccEmpty', 'empty'],
  ['furnOccEmptyOnly', 'empty-only'],
  ['furnOccInteractive', 'interactive'],
  ['furnOccSolo', 'solo'],
  ['furnOccMulti', 'multi'],
] as const;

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
  el<HTMLButtonElement>('locateFurniture').disabled = !state.furniture;
  const clickLabel = state.settings.furnitureClickMode === 'interact'
    ? state.furniture?.clickVideo ? '单击播放视频' : state.furniture?.clickAction ? '单击触发互动' : '单击重播'
    : '单击重播';
  el('furnitureActiveStatus').textContent = state.furniture
    ? state.playback ? state.furniture.name : `当前正在展示：${state.furniture.name}（拖动可移动场景，${clickLabel}）`
    : '浏览全部已适配的咖啡厅家具与探索场景，可选择无人状态、单人或多人同步互动。';

  const query = el<HTMLInputElement>('furnitureSearch').value.trim();
  const subCategory = el<HTMLSelectElement>('furnitureSubCategory').value;
  const school = el<HTMLSelectElement>('furnitureSchool').value;
  const club = el<HTMLSelectElement>('furnitureClub').value;

  const hasFilters = Boolean(query || occupancy !== 'all' || subCategory || school || club);
  el('resetFurnitureFilters').hidden = !hasFilters;
  el('toggleFurnitureFilters').classList.toggle('filtered', hasFilters);

  for (const [id, mode] of occupancyTabs) {
    el(id).setAttribute('aria-pressed', String(occupancy === mode));
  }

  const key = JSON.stringify([catalog.length, query, occupancy, subCategory, school, club]);
  const selection = JSON.stringify([state.ready, state.settings.character, state.furniture?.id, state.furniture?.standalone]);
  if (key === lastKey) {
    if (lastSelection !== selection) updateActiveStates();
    lastSelection = selection;
    return;
  }
  lastSelection = selection;
  lastKey = key;

  const filtered = filterFurnitureCatalog(catalog, { query, occupancy, subCategory, school, club });
  const totalVariants = filtered.reduce((n, i) => n + i.variants.length + (i.emptyVariants?.length || 0), 0);
  el('furnitureCatalogCount').textContent = `显示 ${filtered.length} / ${catalog.length} 件家具 · ${totalVariants} 种展示`;

  const root = el('furnitureCatalogGrid');
  const sections = [
    { title: '有角色互动', series: document.createDocumentFragment(), ungrouped: document.createDocumentFragment() },
    { title: '仅无人展示', series: document.createDocumentFragment(), ungrouped: document.createDocumentFragment() },
  ];
  const sets = new Map<string, { grid: HTMLElement; count: HTMLElement }>();
  for (const item of filtered) {
    const index = item.variants.length > 0 ? 0 : 1;
    const { series, ungrouped } = sections[index];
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
    head.onpointerenter = () => hoverPreview?.showFurniture(item, card);
    head.onpointerleave = () => hoverPreview?.hide();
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

    for (const display of item.emptyVariants || []) {
      const emptyBtn = document.createElement('button');
      emptyBtn.className = 'furn-chip empty-chip';
      emptyBtn.dataset.emptyFurniture = display.id;
      emptyBtn.textContent = display.label;
      emptyBtn.setAttribute('aria-pressed', String(isEmptyActive(display.id)));
      emptyBtn.disabled = !state.ready;
      const showEmpty = () => hoverPreview?.showAsset({
        key: 'empty:' + display.id,
        title: item.name,
        meta: display.label,
        ref: { empty: display.id },
      }, emptyBtn);
      emptyBtn.onpointerenter = showEmpty;
      emptyBtn.onpointerleave = () => hoverPreview?.hide();
      emptyBtn.onfocus = showEmpty;
      emptyBtn.onblur = () => hoverPreview?.hide();
      emptyBtn.onclick = () => {
        el('notice').textContent = `正在展示无人家具：${item.name}`;
        void send('furniture-empty', display.id);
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
      const pickParticipant = () => v.participants.find(p => p.characterId === state.settings.character) || v.participants[0];
      const showVariant = () => {
        const chosen = pickParticipant();
        if (!chosen) return;
        hoverPreview?.showAsset({
          key: `inter:${chosen.characterId}:${chosen.furnitureId}`,
          title: item.name,
          meta: v.label,
          ref: { actor: chosen.characterId, interaction: chosen.furnitureId },
        }, btn);
      };
      btn.onpointerenter = showVariant;
      btn.onpointerleave = () => hoverPreview?.hide();
      btn.onfocus = showVariant;
      btn.onblur = () => hoverPreview?.hide();
      btn.onclick = () => {
        const chosen = pickParticipant();
        el('notice').textContent = `正在打开：${item.name}（${v.label}）`;
        void send('furniture-open', { characterId: chosen.characterId, furnitureId: chosen.furnitureId });
      };
      chips.append(btn);
    }

    card.append(chips);
    if (!item.set) {
      ungrouped.append(card);
      continue;
    }
    const { id, name } = item.set;
    const setKey = `${index}:${id}`;
    let set = sets.get(setKey);
    if (!set) {
      const details = document.createElement('details');
      details.className = 'furniture-set';
      details.open = setExpansion.get(setKey) ?? !!query;
      const summary = document.createElement('summary');
      const title = document.createElement('span');
      title.textContent = name;
      const count = document.createElement('span');
      count.className = 'tag';
      summary.append(title, count);
      summary.addEventListener('click', () => setExpansion.set(setKey, !details.open));
      const grid = document.createElement('div');
      grid.className = 'furniture-grid';
      details.append(summary, grid);
      set = { grid, count };
      sets.set(setKey, set);
      series.append(details);
    }
    set.grid.append(card);
  }
  for (const { grid, count } of sets.values()) count.textContent = `${grid.childElementCount} 件`;

  root.replaceChildren();
  const populated = sections.filter(({ series, ungrouped }) => series.childElementCount || ungrouped.childElementCount);
  for (const { title, series, ungrouped } of populated) {
    if (populated.length > 1) {
      const heading = document.createElement('h2');
      heading.className = 'catalog-section-heading';
      heading.textContent = title;
      root.append(heading);
    }
    root.append(series, ungrouped);
  }
  if (!filtered.length) {
    const empty = document.createElement('p');
    empty.className = 'furn-empty';
    empty.textContent = '没有匹配的家具，请调整搜索关键词或筛选条件。';
    root.append(empty);
  }
}

function resetFurnitureFilters() {
  el<HTMLInputElement>('furnitureSearch').value = '';
  el<HTMLSelectElement>('furnitureSubCategory').value = '';
  el<HTMLSelectElement>('furnitureSchool').value = '';
  el<HTMLSelectElement>('furnitureClub').value = '';
  occupancy = 'all';
  optionsKey = '';
  renderFurnitureOverview(state);
}

function locateFurniture() {
  if (!state.furniture) return;
  const selector = '.furn-chip[aria-pressed="true"]';
  const root = el('furnitureCatalogGrid');
  let chip = root.querySelector<HTMLButtonElement>(selector);
  if (!chip) {
    resetFurnitureFilters();
    chip = root.querySelector<HTMLButtonElement>(selector);
  }
  if (!chip) return;
  const details = chip.closest('details');
  if (details) details.open = true;
  chip.scrollIntoView({ block: 'center' });
  chip.classList.remove('locate-flash');
  void chip.offsetWidth;
  chip.classList.add('locate-flash');
  chip.focus({ preventScroll: true });
}

export function setupFurnitureOverview(command: typeof send, preview?: CafeHoverPreview) {
  send = command;
  hoverPreview = preview;
  el('page-furniture').addEventListener('scroll', () => hoverPreview?.hide(), { passive: true });
  setupFilterDisclosure('toggleFurnitureFilters');
  el('locateFurniture').onclick = locateFurniture;
  el('overviewCloseFurniture').onclick = () => { void send('furniture', ''); };
  el('furnitureSearch').addEventListener('input', () => { if (state) renderFurnitureOverview(state); });
  el('furnitureSubCategory').addEventListener('change', () => { if (state) renderFurnitureOverview(state); });
  el('furnitureSchool').addEventListener('change', () => { optionsKey = ''; if (state) renderFurnitureOverview(state); });
  el('furnitureClub').addEventListener('change', () => { if (state) renderFurnitureOverview(state); });
  for (const [id, mode] of occupancyTabs) {
    el(id).onclick = () => { occupancy = mode; if (state) renderFurnitureOverview(state); };
  }
  el('resetFurnitureFilters').onclick = () => { if (state) resetFurnitureFilters(); };
}
