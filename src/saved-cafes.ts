import { evaluateCafeComfort } from './cafe-comfort';
import type { CafeLayout } from './cafe-layout';
import type { PanelState } from './shared';

const el = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;

let state: PanelState;
let send: (name: string, value?: unknown) => Promise<boolean>;
let openLayoutInEditor: (layout?: CafeLayout) => void;
const selectedIds = new Set<string>();
let renderKey = '';

function savedLayouts(): CafeLayout[] {
  return state?.cafes?.layouts || [];
}

function filteredLayouts(): CafeLayout[] {
  const query = el<HTMLInputElement>('savedCafesSearch').value.trim().toLowerCase();
  const filter = el<HTMLSelectElement>('savedCafesFilter').value;
  return savedLayouts().filter((l) => {
    if (filter === 'room' && l.fieldStage) return false;
    if (filter === 'field' && !l.fieldStage) return false;
    if (filter === 'visit' && (l.mode || 'fixed') !== 'visit') return false;
    if (filter === 'fixed' && (l.mode || 'fixed') !== 'fixed') return false;
    if (query) {
      const hay = `${l.name} ${l.fieldStage || ''} ${l.mode || 'fixed'} ${l.open ? '开放式' : '完整房间'}`.toLowerCase();
      if (!hay.includes(query)) return false;
    }
    return true;
  });
}

function syncBatchBar() {
  const existing = new Set(savedLayouts().map((l) => l.id));
  for (const id of [...selectedIds]) {
    if (!existing.has(id)) selectedIds.delete(id);
  }
  const visible = filteredLayouts();
  const count = selectedIds.size;
  el('savedCafesCount').textContent = `共 ${savedLayouts().length} 个布局`;
  el('savedCafesSelectedCount').textContent = count > 0 ? `已选 ${count} 项` : '未选择';
  el<HTMLButtonElement>('savedCafesSelectAll').disabled = !visible.length;
  el<HTMLButtonElement>('savedCafesInvertSelect').disabled = !visible.length;
  el<HTMLButtonElement>('savedCafesClearSelect').disabled = count === 0;
  el<HTMLButtonElement>('savedCafesBatchCopy').disabled = count === 0;
  el<HTMLButtonElement>('savedCafesBatchVisit').disabled = count === 0;
  el<HTMLButtonElement>('savedCafesBatchFixed').disabled = count === 0;
  el<HTMLButtonElement>('savedCafesBatchDelete').disabled = count === 0;
  const root = el('savedCafesList');
  for (const card of root.querySelectorAll<HTMLElement>('.saved-cafe-card')) {
    const id = card.dataset.cafeId || '';
    const checked = selectedIds.has(id);
    card.classList.toggle('is-selected', checked);
    const cb = card.querySelector<HTMLInputElement>('input[data-select-cafe]');
    if (cb) cb.checked = checked;
  }
}

function renderList(force = false) {
  if (!state) return;
  const visible = filteredLayouts();
  const activeId = state.cafes?.active || '';
  const key = JSON.stringify([
    activeId,
    visible.map((l) => [l.id, l.name, l.width, l.depth, l.mode, l.open, l.fieldStage || '', l.items.length, (l.visitors || []).length]),
    state.furnitureCatalog.length,
  ]);
  if (!force && key === renderKey) {
    syncBatchBar();
    return;
  }
  renderKey = key;
  const root = el('savedCafesList');
  const frag = document.createDocumentFragment();
  if (!savedLayouts().length) {
    const empty = document.createElement('div');
    empty.className = 'saved-cafes-empty';
    const msg = document.createElement('p');
    msg.textContent = '还没有保存的自定义咖啡馆布局。前往“自定义咖啡馆”新建或套用样板间并点击保存后，即可在这里统一管理。';
    const goBtn = document.createElement('button');
    goBtn.type = 'button';
    goBtn.className = 'primary';
    goBtn.textContent = '去创建第一个咖啡馆';
    goBtn.onclick = () => openLayoutInEditor();
    empty.append(msg, goBtn);
    root.replaceChildren(empty);
    syncBatchBar();
    return;
  }
  if (!visible.length) {
    const empty = document.createElement('div');
    empty.className = 'saved-cafes-empty';
    empty.textContent = '没有匹配的已保存咖啡馆，请调整搜索关键词或筛选条件。';
    root.replaceChildren(empty);
    syncBatchBar();
    return;
  }

  for (const layout of visible) {
    const isActive = layout.id === activeId;
    const isSelected = selectedIds.has(layout.id);
    const card = document.createElement('article');
    card.className = 'saved-cafe-card' + (isActive ? ' is-active' : '') + (isSelected ? ' is-selected' : '');
    card.dataset.cafeId = layout.id;

    const head = document.createElement('div');
    head.className = 'saved-cafe-head';

    const checkWrap = document.createElement('label');
    checkWrap.className = 'saved-cafe-check';
    const cb = document.createElement('input');
    cb.type = 'checkbox';
    cb.dataset.selectCafe = layout.id;
    cb.checked = isSelected;
    cb.setAttribute('aria-label', `选择 ${layout.name}`);
    cb.onchange = () => {
      if (cb.checked) selectedIds.add(layout.id);
      else selectedIds.delete(layout.id);
      syncBatchBar();
    };
    const title = document.createElement('strong');
    title.className = 'saved-cafe-title';
    title.textContent = layout.name;
    checkWrap.append(cb, title);

    const badges = document.createElement('div');
    badges.className = 'saved-cafe-badges';
    if (isActive) {
      const b = document.createElement('span');
      b.className = 'saved-cafe-badge active';
      b.textContent = '桌面展示中';
      badges.append(b);
    }
    const typeBadge = document.createElement('span');
    typeBadge.className = 'saved-cafe-badge';
    typeBadge.textContent = layout.fieldStage ? '探索场景' : layout.open ? '开放式' : '完整房间';
    badges.append(typeBadge);
    const modeBadge = document.createElement('span');
    modeBadge.className = 'saved-cafe-badge';
    modeBadge.textContent = (layout.mode || 'fixed') === 'visit' ? '自由来访' : '固定展示';
    badges.append(modeBadge);

    head.append(checkWrap, badges);

    const meta = document.createElement('div');
    meta.className = 'saved-cafe-meta';
    const parts: string[] = [];
    if (!layout.fieldStage) {
      parts.push(`${layout.width} × ${layout.depth} 格`);
      const comfort = evaluateCafeComfort(layout, state.furnitureCatalog);
      parts.push(`舒适度 ${comfort.totalComfort.toLocaleString('zh-CN')} (Rank ${comfort.rank.rank})`);
    }
    parts.push(`${layout.items.length} 件家具`);
    if ((layout.mode || 'fixed') === 'visit') {
      parts.push(`${(layout.visitors || []).length} 位学生`);
    }
    meta.textContent = parts.join(' · ');

    const actions = document.createElement('div');
    actions.className = 'saved-cafe-actions';

    const editBtn = document.createElement('button');
    editBtn.type = 'button';
    editBtn.dataset.editCafe = layout.id;
    editBtn.textContent = '编辑';
    editBtn.onclick = (e) => {
      e.stopPropagation();
      openLayoutInEditor(layout);
    };

    const showBtn = document.createElement('button');
    showBtn.type = 'button';
    showBtn.dataset.showCafe = layout.id;
    if (!isActive) showBtn.className = 'primary';
    showBtn.textContent = isActive ? '退出桌面展示' : '在桌面展示';
    showBtn.onclick = (e) => {
      e.stopPropagation();
      void send('cafe-show', isActive ? '' : layout.id);
    };

    const copyBtn = document.createElement('button');
    copyBtn.type = 'button';
    copyBtn.dataset.copyCafe = layout.id;
    copyBtn.textContent = '复制';
    copyBtn.onclick = (e) => {
      e.stopPropagation();
      void send('cafe-duplicate-many', [layout.id]);
    };

    const delBtn = document.createElement('button');
    delBtn.type = 'button';
    delBtn.className = 'danger-btn';
    delBtn.dataset.deleteCafe = layout.id;
    delBtn.textContent = '删除';
    delBtn.onclick = (e) => {
      e.stopPropagation();
      if (confirm(`确认删除布局「${layout.name}」？`)) {
        selectedIds.delete(layout.id);
        void send('cafe-delete', layout.id);
      }
    };

    actions.append(editBtn, showBtn, copyBtn, delBtn);

    card.onclick = (e) => {
      const target = e.target as HTMLElement;
      if (target.closest('button, input, label')) return;
      if (selectedIds.has(layout.id)) selectedIds.delete(layout.id);
      else selectedIds.add(layout.id);
      syncBatchBar();
    };

    card.append(head, meta, actions);
    frag.append(card);
  }
  root.replaceChildren(frag);
  syncBatchBar();
}

export function renderSavedCafes(value: PanelState) {
  state = value;
  renderList(false);
}

export function setupSavedCafes(
  command: typeof send,
  onOpenLayout: (layout?: CafeLayout) => void,
) {
  send = command;
  openLayoutInEditor = onOpenLayout;

  el('savedCafesNew').onclick = () => openLayoutInEditor();
  el<HTMLInputElement>('savedCafesSearch').addEventListener('input', () => renderList(true));
  el<HTMLSelectElement>('savedCafesFilter').addEventListener('change', () => renderList(true));

  el('savedCafesSelectAll').onclick = () => {
    for (const l of filteredLayouts()) selectedIds.add(l.id);
    syncBatchBar();
  };
  el('savedCafesInvertSelect').onclick = () => {
    for (const l of filteredLayouts()) {
      if (selectedIds.has(l.id)) selectedIds.delete(l.id);
      else selectedIds.add(l.id);
    }
    syncBatchBar();
  };
  el('savedCafesClearSelect').onclick = () => {
    selectedIds.clear();
    syncBatchBar();
  };

  el('savedCafesBatchCopy').onclick = async () => {
    const ids = [...selectedIds];
    if (!ids.length) return;
    if (await send('cafe-duplicate-many', ids)) {
      selectedIds.clear();
      syncBatchBar();
    }
  };
  el('savedCafesBatchVisit').onclick = async () => {
    const ids = [...selectedIds];
    if (!ids.length) return;
    await send('cafe-mode-many', { ids, mode: 'visit' });
  };
  el('savedCafesBatchFixed').onclick = async () => {
    const ids = [...selectedIds];
    if (!ids.length) return;
    await send('cafe-mode-many', { ids, mode: 'fixed' });
  };
  el('savedCafesBatchDelete').onclick = async () => {
    const ids = [...selectedIds];
    if (!ids.length) return;
    if (!confirm(`确认删除已选中的 ${ids.length} 个咖啡馆布局？此操作不可撤销。`)) return;
    if (await send('cafe-delete-many', ids)) {
      selectedIds.clear();
      syncBatchBar();
    }
  };
}
