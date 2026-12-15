import { contextBridge, ipcRenderer } from 'electron';
import type { PanelBridge } from './shared';
const api: PanelBridge = {
  catalog: () => ipcRenderer.invoke('panel:catalog'),
  cafeAsset:ref=>ipcRenderer.invoke('cafe:asset',ref),
  cafePat:actor=>ipcRenderer.invoke('cafe:pat',actor),
  dirty:value=>ipcRenderer.send('panel:dirty',value),
  state: () => ipcRenderer.invoke('panel:state'),
  voice: clip => ipcRenderer.invoke('panel:voice', clip),
  characterActions: actor => ipcRenderer.invoke('panel:character-actions', actor),
  command: (command, value) => ipcRenderer.invoke('panel:command', command, value),
  onState: cb => { ipcRenderer.on('panel:state', (_e, state) => cb(state)); }
};
contextBridge.exposeInMainWorld('panelBridge', api);
