import type { PanelApi, PanelState } from './shared';

const tabs = ['action', 'interaction', 'voice'] as const;
type DetailTab = typeof tabs[number];
const el = <T extends HTMLElement = HTMLElement>(id: string) => document.getElementById(id) as T;
const tabButton = (tab: DetailTab) => el<HTMLButtonElement>('detail-tab-' + tab);
let api: PanelApi;
let state: PanelState;
let context: AudioContext | undefined;
let source: AudioBufferSourceNode | undefined;
let playback = 0;
let currentKey = '';
let activeTab: DetailTab = 'action';

function showVoiceCount() {
  const count = state?.voices?.length ?? 0;
  el('voiceStatus').textContent = count ? `${count} 条本地语音` : '这个外观暂无可试听的语音。';
}

function stopVoice() {
  playback++;
  source?.stop();
  source = undefined;
  showVoiceCount();
}

async function playVoice(clip: string, label: string) {
  stopVoice();
  const request = playback;
  try {
    context ??= new AudioContext();
    await context.resume();
    const bytes = await api.voice(clip);
    if (!bytes) throw new Error('找不到本地语音');
    const buffer = await context.decodeAudioData(bytes);
    if (request !== playback) return;
    const gain = context.createGain();
    gain.gain.value = state.settings.voiceVolume / 100;
    const playing = context.createBufferSource();
    playing.buffer = buffer;
    playing.connect(gain).connect(context.destination);
    playing.onended = () => {
      playing.disconnect();
      gain.disconnect();
      if (source === playing) {
        source = undefined;
        showVoiceCount();
      }
    };
    source = playing;
    playing.start();
    el('voiceStatus').textContent = `正在试听 ${label}`;
  } catch (error) {
    if (request === playback) el('voiceStatus').textContent = `播放失败：${String(error)}`;
  }
}

function selectTab(id: DetailTab) {
  activeTab = id;
  for (const tab of tabs) {
    const selected = tab === id;
    const button = tabButton(tab);
    button.setAttribute('aria-selected', String(selected));
    button.tabIndex = selected ? 0 : -1;
    el('detail-panel-' + tab).hidden = !selected;
  }
  if (id !== 'voice') stopVoice();
}

export function setupCharacterDetails(panel: PanelApi) {
  api = panel;
  for (const id of tabs) {
    const tab = tabButton(id);
    tab.addEventListener('click', () => selectTab(id));
    tab.addEventListener('keydown', event => {
      const key = event.key;
      if (!['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(key)) return;
      event.preventDefault();
      const enabled = tabs.filter(tab => !tabButton(tab).disabled);
      const index = enabled.indexOf(id);
      const next = key === 'Home' ? 0 : key === 'End' ? enabled.length - 1
        : (index + (key === 'ArrowRight' ? 1 : -1) + enabled.length) % enabled.length;
      selectTab(enabled[next]);
      tabButton(enabled[next]).focus();
    });
  }
  el('stopVoice').onclick = stopVoice;
  selectTab('action');
}

export function renderCharacterDetails(value: PanelState) {
  state = value;
  const list = value.voices || [];
  const focus = document.activeElement;
  const activeButton = tabButton(activeTab);
  tabButton('action').disabled = !value.character?.actions?.length;
  tabButton('voice').disabled = !list.length;
  if (activeButton.disabled) {
    const moveFocus = focus === activeButton || el('detail-panel-' + activeTab).contains(focus);
    selectTab(tabButton('action').disabled ? 'interaction' : 'action');
    if (moveFocus) tabButton(activeTab).focus({ preventScroll: true });
  }
  const key = JSON.stringify([value.character?.id, list]);
  if (key === currentKey) return;
  currentKey = key;
  stopVoice();
  const fragment = document.createDocumentFragment();
  for (const voice of list) {
    const row = document.createElement('div');
    row.className = 'action';
    const button = document.createElement('button');
    button.className = 'play';
    button.textContent = `▷  ${voice.label}`;
    button.onclick = () => { void playVoice(voice.clip, voice.label); };
    row.append(button);
    fragment.append(row);
  }
  el('voiceList').replaceChildren(fragment);
}
