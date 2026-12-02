/**
 * In-DOM custom dropdown enhancer for all native `<select>` elements in the panel.
 *
 * Why: On Windows Electron with an active WebGL `<canvas>` (e.g. the Cafe 3D preview),
 * Chromium's native Win32 popup HWND (`InternalPopupMenu`) can fail to composite its
 * first frame and render as a completely blank dark box. Rendering the dropdown menu
 * inside the same DOM compositor layer eliminates that bug permanently while preserving
 * native `<select>` DOM properties (`.value`, `.options`, `change` events) for every
 * existing handler and automated test.
 */

interface ActiveMenu {
  select: HTMLSelectElement;
  menu: HTMLDivElement;
  list: HTMLDivElement;
  search?: HTMLInputElement;
  options: Array<{ index: number; value: string; label: string; disabled: boolean }>;
  filtered: Array<{ index: number; value: string; label: string; disabled: boolean }>;
  highlightPos: number;
  cleanup: () => void;
}

let active: ActiveMenu | null = null;
let installed = false;

function closeMenu(restoreFocus = false) {
  if (!active) return;
  const cur = active;
  active = null;
  cur.cleanup();
  cur.select.removeAttribute('data-custom-open');
  cur.menu.remove();
  if (restoreFocus && cur.select.isConnected && !cur.select.disabled) {
    cur.select.focus({ preventScroll: true });
  }
}

function positionMenu(select: HTMLSelectElement, menu: HTMLDivElement) {
  const rect = select.getBoundingClientRect();
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const minW = Math.max(140, Math.round(rect.width));
  const maxW = Math.min(480, Math.max(minW, vw - 16));
  menu.style.minWidth = `${minW}px`;
  menu.style.maxWidth = `${maxW}px`;

  const spaceBelow = vh - rect.bottom - 10;
  const spaceAbove = rect.top - 10;
  const openUp = spaceBelow < 210 && spaceAbove > spaceBelow;
  const availH = Math.max(120, Math.min(360, Math.floor(openUp ? spaceAbove : spaceBelow)));
  menu.style.maxHeight = `${availH}px`;

  const menuRect = menu.getBoundingClientRect();
  const w = Math.min(maxW, Math.max(minW, menuRect.width || minW));
  let left = rect.left;
  if (left + w > vw - 8) left = Math.max(8, vw - w - 8);
  menu.style.left = `${Math.round(left)}px`;

  if (openUp) {
    menu.style.top = '';
    menu.style.bottom = `${Math.round(vh - rect.top + 4)}px`;
  } else {
    menu.style.bottom = '';
    menu.style.top = `${Math.round(rect.bottom + 4)}px`;
  }
}

function commitSelection(select: HTMLSelectElement, value: string) {
  const prev = select.value;
  select.value = value;
  closeMenu(true);
  if (select.value !== prev) {
    select.dispatchEvent(new Event('input', { bubbles: true }));
    select.dispatchEvent(new Event('change', { bubbles: true }));
  }
}

function renderList(state: ActiveMenu) {
  const { list, select } = state;
  const q = state.search ? state.search.value.trim().toLowerCase() : '';
  state.filtered = q
    ? state.options.filter(o => o.label.toLowerCase().includes(q) || o.value.toLowerCase().includes(q))
    : state.options;

  list.replaceChildren();
  if (!state.filtered.length) {
    const empty = document.createElement('div');
    empty.className = 'custom-select-empty';
    empty.textContent = '无匹配项';
    list.append(empty);
    state.highlightPos = -1;
    return;
  }

  const currentIdx = select.selectedIndex;
  if (state.highlightPos < 0 || state.highlightPos >= state.filtered.length) {
    const selPos = state.filtered.findIndex(o => o.index === currentIdx);
    state.highlightPos = selPos >= 0 ? selPos : 0;
  }

  let selectedEl: HTMLElement | null = null;
  state.filtered.forEach((opt, pos) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'custom-select-option';
    btn.role = 'option';
    btn.textContent = opt.label;
    btn.disabled = opt.disabled;
    const isSel = opt.index === currentIdx;
    btn.setAttribute('aria-selected', isSel ? 'true' : 'false');
    if (pos === state.highlightPos) btn.classList.add('is-active');
    btn.onpointerenter = () => {
      if (state.highlightPos === pos) return;
      list.children[state.highlightPos]?.classList.remove('is-active');
      state.highlightPos = pos;
      btn.classList.add('is-active');
    };
    btn.onmousedown = e => {
      // Prevent blur/focus race before click commits
      e.preventDefault();
    };
    btn.onclick = () => {
      if (!opt.disabled) commitSelection(select, opt.value);
    };
    if (isSel) selectedEl = btn;
    list.append(btn);
  });

  if (selectedEl && !q) {
    (selectedEl as HTMLElement).scrollIntoView({ block: 'nearest' });
  }
}

function moveHighlight(state: ActiveMenu, delta: number) {
  if (!state.filtered.length) return;
  let next = state.highlightPos;
  for (let i = 0; i < state.filtered.length; i++) {
    next = (next + delta + state.filtered.length) % state.filtered.length;
    if (!state.filtered[next].disabled) break;
  }
  const prevEl = state.list.children[state.highlightPos] as HTMLElement | undefined;
  prevEl?.classList.remove('is-active');
  state.highlightPos = next;
  const nextEl = state.list.children[next] as HTMLElement | undefined;
  if (nextEl) {
    nextEl.classList.add('is-active');
    nextEl.scrollIntoView({ block: 'nearest' });
  }
}

function openMenu(select: HTMLSelectElement) {
  if (select.disabled || select.multiple || select.size > 1) return;
  if (active?.select === select) {
    closeMenu(true);
    return;
  }
  closeMenu(false);

  const options = Array.from(select.options).map((o, index) => ({
    index,
    value: o.value,
    label: o.textContent || o.label || o.value,
    disabled: o.disabled,
  }));
  if (!options.length) return;

  const menu = document.createElement('div');
  menu.className = 'custom-select-menu';
  menu.setAttribute('role', 'listbox');
  const ariaLabel = select.getAttribute('aria-label');
  if (ariaLabel) menu.setAttribute('aria-label', ariaLabel);

  let search: HTMLInputElement | undefined;
  if (options.length >= 12) {
    const searchWrap = document.createElement('div');
    searchWrap.className = 'custom-select-search-wrap';
    search = document.createElement('input');
    search.type = 'search';
    search.className = 'custom-select-search';
    search.placeholder = '输入关键字快速筛选…';
    search.setAttribute('aria-label', '筛选下拉选项');
    searchWrap.append(search);
    menu.append(searchWrap);
  }

  const list = document.createElement('div');
  list.className = 'custom-select-list';
  menu.append(list);

  document.body.append(menu);
  select.setAttribute('data-custom-open', 'true');

  const onDocDown = (e: Event) => {
    const t = e.target as Node | null;
    if (!t) return;
    if (menu.contains(t) || select.contains(t)) return;
    closeMenu(false);
  };
  const onDocScroll = (e: Event) => {
    const t = e.target as Node | null;
    if (t && menu.contains(t)) return;
    if (active) positionMenu(active.select, active.menu);
  };
  const onResize = () => {
    if (active) positionMenu(active.select, active.menu);
  };
  const onWindowBlur = () => closeMenu(false);
  const onKeyDown = (e: KeyboardEvent) => {
    if (!active) return;
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      closeMenu(true);
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      moveHighlight(active, 1);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      moveHighlight(active, -1);
    } else if (e.key === 'Home' && document.activeElement !== active.search) {
      e.preventDefault();
      active.highlightPos = -1;
      moveHighlight(active, 1);
    } else if (e.key === 'End' && document.activeElement !== active.search) {
      e.preventDefault();
      active.highlightPos = 0;
      moveHighlight(active, -1);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const chosen = active.filtered[active.highlightPos];
      if (chosen && !chosen.disabled) commitSelection(active.select, chosen.value);
    } else if (e.key === 'Tab') {
      closeMenu(false);
    }
  };

  document.addEventListener('pointerdown', onDocDown, true);
  window.addEventListener('scroll', onDocScroll, true);
  window.addEventListener('resize', onResize);
  window.addEventListener('blur', onWindowBlur);
  window.addEventListener('keydown', onKeyDown, true);

  const state: ActiveMenu = {
    select,
    menu,
    list,
    search,
    options,
    filtered: options,
    highlightPos: -1,
    cleanup: () => {
      document.removeEventListener('pointerdown', onDocDown, true);
      window.removeEventListener('scroll', onDocScroll, true);
      window.removeEventListener('resize', onResize);
      window.removeEventListener('blur', onWindowBlur);
      window.removeEventListener('keydown', onKeyDown, true);
    },
  };
  active = state;

  if (search) {
    search.oninput = () => {
      state.highlightPos = 0;
      renderList(state);
    };
  }

  renderList(state);
  positionMenu(select, menu);

  if (search) {
    search.focus({ preventScroll: true });
  } else {
    select.focus({ preventScroll: true });
  }
}

export function setupCustomSelects() {
  if (installed) return;
  installed = true;

  document.addEventListener('mousedown', e => {
    if (e.button !== 0) return;
    const t = e.target;
    if (!(t instanceof HTMLSelectElement)) return;
    if (t.disabled || t.multiple || t.size > 1) return;
    e.preventDefault();
    openMenu(t);
  }, true);

  document.addEventListener('keydown', e => {
    const t = e.target;
    if (!(t instanceof HTMLSelectElement)) return;
    if (t.disabled || t.multiple || t.size > 1) return;
    if (active) return;
    if (e.key === ' ' || e.key === 'Enter' || e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      openMenu(t);
    }
  }, true);
}
