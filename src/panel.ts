import {openSavedLayout,renderCafeEditor,setupCafeEditor} from './cafe-editor';
import {setupCustomSelects} from './custom-select';
import {renderMultiActions,setupMultiActions} from './multi-actions';
import {renderSavedCafes,setupSavedCafes} from './saved-cafes';
import {CafeHoverPreview} from './cafe-preview';
import {setupViewSettings,renderViewSettings} from './view-settings';
import {characterFamily,characterGroup,characterVariantLabel,sortActions,compareActionNames} from './library';
import {filterCharacters,groupCharacterRoster} from './catalog';
import {setupFurnitureOverview,renderFurnitureOverview} from './furniture-overview';
import {setupFilterDisclosure} from './filter-disclosure';
import {renderCharacterDetails,setupCharacterDetails} from './character-detail-tabs';
import type { ModelKind, PanelApi, PanelBridge, PanelState, PanelUpdate } from './shared';
import {setupSettings,renderSettings,leaveEditor} from './settings-panel';
declare global { interface Window { panel: PanelApi; panelBridge: PanelBridge; } }
let state: PanelState;
let rosterKey = '';
let selectedCharacter = '';
let furnitureKey = '';
let rosterFilterOptionsKey = '';
let actionsKey = '';
let onlyFavoriteCharacters=false;
// The installed catalog is fixed for the lifetime of the app. Keep it on
// the page side of the context bridge so slider events only clone changes.
const bridge = window.panelBridge;
const catalog = bridge.catalog();
const complete = async (update: PanelUpdate): Promise<PanelState> => ({...await catalog, ...update});
const api: PanelApi = {
  ...bridge,
  state: () => bridge.state().then(complete),
  command: (name, value) => bridge.command(name, value).then(complete),
  onState: cb => bridge.onState(update => { void complete(update).then(cb); }),
};
Object.defineProperty(window, 'panel', {value: Object.freeze(api)});
const el = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
function missingPreview() {
  const element = document.createElement('span');
  element.className = 'missing';
  element.textContent = '暂无预览';
  return element;
}
let commandSeq = 0;
let latestAppliedSeq = 0;
async function command(name: string, value?: unknown) {
  if(name==='select'&&!leaveEditor())return false;
  const seq = ++commandSeq;
  try {
    const res = await api.command(name, value);
    if (seq >= latestAppliedSeq) {
      latestAppliedSeq = seq;
      render(res);
    }
    return true;
  }
  catch (e) { el('error').textContent = `操作失败：${String(e)}`;return false; }
}
function render(value: PanelState) {
  const positions=[...document.querySelectorAll<HTMLElement>('.page, #wardrobe')].map(e=>[e,e.scrollTop] as const);
  const aside = document.querySelector('aside')!;
  const scrollTop = aside.scrollTop;
  const pageX = window.scrollX, pageY = window.scrollY;
  state = value;
  el('current').textContent = state.cafes?.layouts.find(l=>l.id===state.cafes?.active)?.name || state.character?.name || '角色未加载';
  el('characterNote').textContent = state.character?.note || '';
  el('error').textContent = state.error || '';
  for (const key of ['eyeFollow', 'randomIdle', 'roaming'] as const) el<HTMLInputElement>(key).checked = state.settings[key];
  for (const key of ['randomInterval', 'roamRadius', 'roamSpeed'] as const) {
    const select = el<HTMLSelectElement>(key), v = String(state.settings[key]);
    if (!Array.from(select.options).some(o => o.value === v)) select.add(new Option(v, v));
    select.value = v;
  }
  el('walkHint').textContent = state.character?.actions?.some(a => a.id === 'walk') ? '使用原版走路动画。' : '此角色没有可用的原版走路动画，将原地停留。';
  el<HTMLButtonElement>('testRandom').disabled = !state.ready;
  el<HTMLButtonElement>('testWalk').disabled = !state.ready || !state.character?.actions?.some(a=>a.id==='walk');
  el<HTMLSelectElement>('actionSort').value=state.settings.actionSort;
  renderCafeEditor(state); renderSavedCafes(state); renderMultiActions(state); renderRoster(); renderActions(); renderFurniture(); renderCharacterDetails(state); renderFurnitureOverview(state); renderSettings(state);renderViewSettings(state);
  // State replies and broadcasts can both render after one command. Preserve
  // the current viewport on each update, including favorite reordering.
  if (aside.scrollTop !== scrollTop) aside.scrollTop = scrollTop;
  if (window.scrollX !== pageX || window.scrollY !== pageY) window.scrollTo(pageX, pageY);
  for(const [e,top]of positions)if(e.scrollTop!==top)e.scrollTop=top;
}
function syncRosterFilterOptions() {
  const school = el<HTMLSelectElement>('filterSchool').value;
  const key = JSON.stringify([state.characters.length, school]);
  if (key === rosterFilterOptionsKey) return;
  rosterFilterOptionsKey = key;
  const schools = [...new Set(state.characters.map(c => c.school).filter((v): v is string => !!v))].sort((a, b) => a.localeCompare(b, 'zh-CN'));
  const clubSource = school ? state.characters.filter(c => c.school === school) : state.characters;
  const clubs = [...new Set(clubSource.map(c => c.club).filter((v): v is string => !!v))].sort((a, b) => a.localeCompare(b, 'zh-CN'));
  const tags = [...new Set(state.characters.flatMap(c => c.tags || []))].sort((a, b) => a.localeCompare(b, 'zh-CN'));
  const fill = (select: HTMLSelectElement, vals: string[], allLabel: string) => {
    const prev = select.value;
    select.replaceChildren(new Option(allLabel, ''));
    for (const v of vals) select.append(new Option(v, v));
    select.value = vals.includes(prev) ? prev : '';
  };
  fill(el<HTMLSelectElement>('filterSchool'), schools, '全部学院');
  fill(el<HTMLSelectElement>('filterClub'), clubs, '全部社团');
  fill(el<HTMLSelectElement>('filterTag'), tags, '全部标签');
}
function renderRoster() {
  syncRosterFilterOptions();
  const root = el('roster');
  const query = el<HTMLInputElement>('search').value.trim();
  const school = el<HTMLSelectElement>('filterSchool').value;
  const club = el<HTMLSelectElement>('filterClub').value;
  const tag = el<HTMLSelectElement>('filterTag').value;
  const modelKind = el<HTMLSelectElement>('filterModelKind').value as ModelKind | '';
  const recruitment = el<HTMLSelectElement>('filterRecruitment').value;
  el('resetCharacterFilters').hidden = !(query || school || club || tag || modelKind || recruitment || onlyFavoriteCharacters);
  el('toggleCharacterFilters').classList.toggle('filtered', !el('resetCharacterFilters').hidden);
  const key = JSON.stringify([query, school, club, tag, modelKind, recruitment, state.settings.favoriteCharacters,onlyFavoriteCharacters]);
  if (key === rosterKey) {
    if (selectedCharacter === state.settings.character) return;
    root.querySelector('[data-character][aria-pressed="true"]')?.setAttribute('aria-pressed','false');
    selectedCharacter = state.settings.character;
    root.querySelector(`[data-character="${CSS.escape(selectedCharacter)}"]`)?.setAttribute('aria-pressed','true');
    return;
  }
  selectedCharacter = state.settings.character;
  rosterKey = key; root.replaceChildren();
  el('allCharacters').setAttribute('aria-pressed',String(!onlyFavoriteCharacters));el('favoriteCharacters').setAttribute('aria-pressed',String(onlyFavoriteCharacters));
  el('favoriteCharacters').textContent=`角色收藏夹 · ${state.settings.favoriteCharacters.length}`;
  const filtered = filterCharacters(state.characters, {
    query, school, club, tag, modelKind: modelKind || undefined,
    recruitable: recruitment ? recruitment === 'recruitable' : undefined,
    onlyFavorites: onlyFavoriteCharacters,
    favoriteGroups: state.settings.favoriteCharacters,
    groupOf: characterGroup,
  });
  const groups = groupCharacterRoster(state.characters, filtered);
  let currentSection = '';
  for (const { name, section, items } of groups) {
    if (section !== currentSection) {
      currentSection = section;
      const title = document.createElement('h2');
      title.className = 'catalog-section-heading';
      title.textContent = section;
      root.append(title);
    }
    const family = characterFamily(items[0].name);
    if (family) items.sort((a,b)=>a.name.localeCompare(b.name,'en',{numeric:true}));
    const titleWrap = document.createElement('div'); titleWrap.className = 'roster-title-wrap';
    const heading = document.createElement('h3'); heading.textContent = name;
    titleWrap.append(heading);
    const metaParts = [items[0].school, items[0].club].filter(Boolean);
    if (metaParts.length) {
      const meta = document.createElement('span'); meta.className = 'roster-meta'; meta.textContent = metaParts.join(' · ');
      titleWrap.append(meta);
    }
    const header=document.createElement('div');header.className='roster-heading';
    const star=document.createElement('button');star.className='star';star.dataset.characterFavorite=items[0].id;const favorite=state.settings.favoriteCharacters.includes(name);drawStar(star);star.setAttribute('aria-label',`${favorite?'取消收藏':'收藏角色'}${name}`);star.setAttribute('aria-pressed',String(favorite));star.onclick=()=>{void command('favorite-character',items[0].id);};header.append(titleWrap,star);root.append(header);
    const grid = document.createElement('div'); grid.className = family ? 'grid model-family' : 'grid'; root.append(grid);
    for (const item of items) {
      const button = document.createElement('button'); button.className = 'card'; button.dataset.character = item.id;
      button.setAttribute('aria-pressed', String(item.id === state.settings.character)); button.setAttribute('aria-label', item.name);
      if (item.thumbnail) {
        const image = document.createElement('img');
        image.loading = 'lazy';
        image.decoding = 'async';
        image.alt = '';
        image.addEventListener('error', () => image.replaceWith(missingPreview()), {once:true});
        image.src = item.thumbnail;
        button.append(image);
      }
      else button.append(missingPreview());
      const label = document.createElement('span'); label.textContent = characterVariantLabel(item.name); button.append(label);
      button.onclick = () => { el('notice').textContent = `正在切换至 ${item.name}`; void command('select', item.id); }; grid.append(button);
    }
  }
  el('count').textContent=`${groups.length} 位角色 · ${filtered.length} 套服装`;
  if (!groups.length) root.textContent = onlyFavoriteCharacters?'收藏夹中没有匹配的角色。点击角色名称旁的 ☆，即可收藏她的全部服装。':'没有找到匹配的角色或服装，请调整搜索或筛选。';
}
function renderActions() {
  const root = el('actions');
  const only = el<HTMLInputElement>('onlyFavorites').checked;
  const category = el<HTMLSelectElement>('actionCategory').value;
  const query = el<HTMLInputElement>('actionSearch').value.trim().toLowerCase();
  const actions = [...(state.character?.actions || [])];
  const key = JSON.stringify([state.settings.character, actions, state.settings.favorites, state.settings.actionSort, only, category, query]);
  if (key === actionsKey) {
    root.querySelectorAll<HTMLButtonElement>('[data-action]').forEach(button => { button.disabled = !state.ready; });
    return;
  }
  actionsKey = key;
  const content = document.createDocumentFragment();
  const favorite = (id: string) => state.settings.favorites.includes(`${state.settings.character}:${id}`);
  const sorted=sortActions(actions,new Set(actions.filter(a=>favorite(a.id)).map(a=>a.id)),state.settings.actionSort);
  for (const action of sorted) {
    if (only && !favorite(action.id)) continue;
    if (category && (action.category || '常用') !== category) continue;
    if (query && !`${action.label} ${action.sourceName || ''}`.toLowerCase().includes(query)) continue;
    const row = document.createElement('div'); row.className = 'action';
    const play = document.createElement('button'); play.className = 'play'; play.dataset.action = action.id; play.textContent = `▷  ${action.label}`; play.disabled = !state.ready;
    if (action.sourceName) play.title = action.sourceName;
    play.onclick = () => { el('notice').textContent = `正在桌宠上试播：${action.label}`; void command('action', action.id); };
    const star = document.createElement('button'); star.className = 'star'; star.dataset.favorite = action.id;
    drawStar(star); star.setAttribute('aria-label', `收藏${action.label}`); star.setAttribute('aria-pressed', String(favorite(action.id)));
    star.onclick = () => { void command('favorite', action.id); }; row.append(play, star); content.append(row);
  }
  root.replaceChildren(content);
  el('actionCount').textContent = `显示 ${root.children.length} / ${actions.length} 个动作`;
  if (!root.children.length) root.textContent = '没有匹配的动作，请调整分类、搜索或收藏筛选。';
}
function renderFurniture() {
  const key = JSON.stringify([state.settings.character, state.settings.actionSort, state.ready, state.error,
    state.furniture?.id, state.furniture?.name, state.character?.furniture?.map(item=>[item.id,item.name,item.note])]);
  if (key === furnitureKey) return;
  furnitureKey = key;
  const root = el('furniture');
  const content = document.createDocumentFragment();
  el('furnitureHint').textContent = state.furniture ? `正在播放：${state.furniture.name}。拖动移动整组场景，单击从头播放。自动活动暂停。` : state.character?.furniture?.length ? '选择家具，循环播放对应的原版互动动作。' : '当前服装暂无已适配的家具互动。';
  const actor = state.settings.character;
  const charName = state.character?.name || '';
  for (const item of [...(state.character?.furniture || [])].sort((a,b)=>state.settings.actionSort==='source'?0:compareActionNames(a.name,b.name))) {
    const row = document.createElement('div'); row.className = 'action';
    const button = document.createElement('button'); button.className = 'play'; button.dataset.furniture = item.id; button.textContent = item.name;
    button.disabled = !state.ready; button.setAttribute('aria-pressed', String(state.furniture?.id === item.id));
    const showPreview = () => hoverPreview.showAsset({
      key: `inter:${actor}:${item.id}`,
      title: item.name,
      meta: charName,
      ref: { actor, interaction: item.id },
    }, button);
    button.onpointerenter = showPreview;
    button.onpointerleave = () => hoverPreview.hide();
    button.onfocus = showPreview;
    button.onblur = () => hoverPreview.hide();
    button.onclick = () => { void command('furniture', item.id); }; row.append(button); content.append(row);
    if (item.note) { const note = document.createElement('p'); note.textContent = item.note; content.append(note); }
  }
  root.replaceChildren(content);
  el<HTMLButtonElement>('closeFurniture').disabled = !state.furniture || (!state.ready && !state.error);
}
el('closeFurniture').onclick = () => { void command('furniture', ''); };
el('locateCharacter').onclick = () => {
  if (!state?.settings?.character) return;
  const selector = `[data-character="${CSS.escape(state.settings.character)}"]`;
  let card = el('roster').querySelector<HTMLButtonElement>(selector);
  if (!card) {
    clearCharacterFilters();
    onlyFavoriteCharacters = false;
    renderRoster();
    card = el('roster').querySelector<HTMLButtonElement>(selector);
  }
  if (!card) return;
  const wardrobe = el('wardrobe');
  const head = wardrobe.querySelector<HTMLElement>('.wardrobe-head');
  const headH = head ? head.getBoundingClientRect().height : 0;
  const wr = wardrobe.getBoundingClientRect();
  const cr = card.getBoundingClientRect();
  const target = wardrobe.scrollTop + (cr.top - wr.top) - headH - (wr.height - headH - cr.height) / 2;
  wardrobe.scrollTop = Math.max(0, target);
  card.classList.remove('locate-flash');
  void card.offsetWidth;
  card.classList.add('locate-flash');
  card.focus({ preventScroll: true });
};
el('search').addEventListener('input', renderRoster);
el('filterSchool').addEventListener('change', () => { rosterFilterOptionsKey = ''; renderRoster(); });
el('filterClub').addEventListener('change', renderRoster);
el('filterTag').addEventListener('change', renderRoster);
el('filterModelKind').addEventListener('change', renderRoster);
el('filterRecruitment').addEventListener('change', renderRoster);
setupFilterDisclosure('toggleCharacterFilters');
function clearCharacterFilters() {
  el<HTMLInputElement>('search').value = '';
  el<HTMLSelectElement>('filterSchool').value = '';
  el<HTMLSelectElement>('filterClub').value = '';
  el<HTMLSelectElement>('filterTag').value = '';
  el<HTMLSelectElement>('filterModelKind').value = '';
  el<HTMLSelectElement>('filterRecruitment').value = '';
  onlyFavoriteCharacters = false;
  rosterFilterOptionsKey = '';
}
el('resetCharacterFilters').onclick = () => {
  clearCharacterFilters();
  renderRoster();
};
el('allCharacters').onclick=()=>{onlyFavoriteCharacters=false;renderRoster();};
el('favoriteCharacters').onclick=()=>{onlyFavoriteCharacters=true;renderRoster();};
el('actionSort').onchange=()=>{void command('settings',{actionSort:el<HTMLSelectElement>('actionSort').value});};
el('onlyFavorites').addEventListener('change', renderActions);
el('actionCategory').addEventListener('change', renderActions);
el('actionSearch').addEventListener('input', renderActions);
el('recover').onclick = () => { void command('recover'); };
for (const key of ['eyeFollow', 'randomIdle', 'randomInterval', 'roaming', 'roamRadius', 'roamSpeed']) {
  el(key).addEventListener('change', () => { void command('settings', {
    eyeFollow: el<HTMLInputElement>('eyeFollow').checked, randomIdle: el<HTMLInputElement>('randomIdle').checked, randomInterval: Number(el<HTMLSelectElement>('randomInterval').value),
    roaming: el<HTMLInputElement>('roaming').checked, roamRadius: Number(el<HTMLSelectElement>('roamRadius').value), roamSpeed: Number(el<HTMLSelectElement>('roamSpeed').value)
  }); });
}
for (const [button, action, label] of [['testRandom','test-random','随机动作'],['testWalk','test-walk','走动'],['stopTest','stop-test','停止']] as const) {
 el(button).onclick = () => { el('notice').textContent = `测试：${label}`; void command(action); };
}
const hoverPreview = new CafeHoverPreview(ref => api.cafeAsset(ref), () => state.settings);
document.querySelector('aside')?.addEventListener('scroll', () => hoverPreview.hide(), { passive: true });
document.querySelector('nav')?.addEventListener('click', () => hoverPreview.hide());
document.addEventListener('visibilitychange', () => { if (document.hidden) hoverPreview.hide(); });
setupSettings(command,value=>api.dirty(value));
setupViewSettings(command);
setupFurnitureOverview(command, hoverPreview);
setupCharacterDetails(api);
setupCafeEditor(command, hoverPreview);
setupMultiActions(command, hoverPreview);
setupSavedCafes(command, openSavedLayout);
setupCustomSelects();
api.onState(render);
void api.state().then(render).catch(e => { el('error').textContent = String(e); });

function drawStar(button:HTMLButtonElement){const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d','M12 3 14.8 8.8 21.2 9.7 16.6 14.2 17.7 20.6 12 17.6 6.3 20.6 7.4 14.2 2.8 9.7 9.2 8.8Z');svg.append(path);button.append(svg);}
