import { contextBridge, ipcRenderer } from 'electron';
import type { PetApi } from './shared';
const api: PetApi = {
  cafeAsset:ref=>ipcRenderer.invoke('cafe:asset',ref),
  cafePat:actor=>ipcRenderer.invoke('cafe:pat',actor),
  onCafeLayout:cb=>{ipcRenderer.on('cafe:layout',(_e,layout)=>cb(layout));},
  onCafeView:cb=>{ipcRenderer.on('cafe:view',(_e,view)=>cb(view));},
  cafeAudio:(actor,clip)=>ipcRenderer.invoke('cafe:audio',actor,clip),
  cafeInit:()=>ipcRenderer.invoke('cafe:init'),
  asset:id=>ipcRenderer.invoke('pet:asset',id),
  audio:clip=>ipcRenderer.invoke('pet:audio',clip),
  onPlayback:cb=>{ipcRenderer.on('pet:playback',(_e,value)=>cb(value));},
  playbackEvent:(token,status,error)=>ipcRenderer.send('pet:playback-event',token,status,error),
  durations:values=>ipcRenderer.send('pet:durations',values),
  activity: id => ipcRenderer.send('pet:activity', id),
  touch: () => ipcRenderer.send('pet:touch'),
  furnitureClick: id => ipcRenderer.send('pet:furniture-click', id),
  onRoam: cb => { ipcRenderer.on('pet:roam', (_e, direction) => cb(direction)); },
  init: () => ipcRenderer.invoke('pet:init'),
  hit: value => ipcRenderer.send('pet:hit', value),
  drag: active => ipcRenderer.send('pet:drag', active),
  resize: size => ipcRenderer.send('pet:resize', size),
  rotate: (yaw, pitch, roll) => ipcRenderer.send('pet:rotate', yaw, pitch, roll),
  menu: () => ipcRenderer.send('pet:menu'),
  report: error => ipcRenderer.send('pet:error', error),
  onVisibility: cb => { ipcRenderer.on('pet:visibility', (_e, value) => cb(value)); },
  onSettings: cb => { ipcRenderer.on('pet:settings', (_e, value) => cb(value)); },
  onOtherAudio: cb => { ipcRenderer.on('pet:other-audio', (_e, value) => cb(Boolean(value))); },
  onCursor: cb => { ipcRenderer.on('pet:cursor', (_e, value) => cb(value)); },
  onAction: cb => { ipcRenderer.on('pet:action', (_e, value) => cb(value)); }
};
contextBridge.exposeInMainWorld('pet', api);
