import type { AudioCategory, AudioEvent, Settings } from './shared';

let sharedCtx: AudioContext | undefined;
const sharedBuffers = new Map<string, Promise<AudioBuffer | null>>();
const sharedResolved = new Map<string, AudioBuffer>();

function categoryOf(ev: AudioEvent): AudioCategory {
  return ev.category || (ev.loop ? 'bgm' : 'sfx');
}

export class AudioPlayer {
  private master?: GainNode;
  private buses?: Record<AudioCategory, GainNode>;
  private active = new Map<number, { source: AudioBufferSourceNode; gain: GainNode; loop: boolean; category: AudioCategory }>();
  private events: AudioEvent[] = [];
  private resolvedClips: string[] = [];
  private lastVariant = new Map<string, string>();
  private fired = new Set<number>();
  private pending = new Set<number>();
  private generation = 0;
  private enabled = true;
  private volume = 80;
  private voiceVolume = 90;
  private bgmVolume = 70;
  private lastClips: string[] = [];

  constructor(private loader?: (clip: string) => Promise<ArrayBuffer | null>) {}

  private context(): AudioContext | undefined {
    if (typeof AudioContext === 'undefined') return undefined;
    if (!sharedCtx || sharedCtx.state === 'closed') {
      sharedCtx = new AudioContext();
    }
    if (!this.master || !this.buses) {
      this.master = sharedCtx.createGain();
      this.master.gain.value = this.enabled ? 1 : 0;
      this.master.connect(sharedCtx.destination);
      const makeBus = (vol: number) => {
        const g = sharedCtx!.createGain();
        g.gain.value = Math.max(0, Math.min(1, vol / 100));
        g.connect(this.master!);
        return g;
      };
      this.buses = {
        sfx: makeBus(this.volume),
        voice: makeBus(this.voiceVolume),
        bgm: makeBus(this.bgmVolume),
      };
    }
    if (sharedCtx.state === 'suspended') void sharedCtx.resume().catch(() => {});
    return sharedCtx;
  }

  private categoryVolume(cat: AudioCategory): number {
    if (cat === 'voice') return this.voiceVolume;
    if (cat === 'bgm') return this.bgmVolume;
    return this.volume;
  }

  private pickClip(ev: AudioEvent): string {
    const list = ev.variants && ev.variants.length > 0 ? ev.variants : [ev.clip];
    if (list.length === 1) return list[0];
    const key = list.join('|');
    const prev = this.lastVariant.get(key);
    const pool = prev && list.length > 1 ? list.filter(c => c !== prev) : list;
    const chosen = pool[Math.floor(Math.random() * pool.length)] || list[0];
    this.lastVariant.set(key, chosen);
    return chosen;
  }

  private ensureBuffer(clip: string): Promise<AudioBuffer | null> {
    const cached = sharedResolved.get(clip);
    if (cached) return Promise.resolve(cached);
    let p = sharedBuffers.get(clip);
    if (!p) {
      p = (async () => {
        if (!this.loader) return null;
        try {
          const raw = await this.loader(clip);
          if (!raw || raw.byteLength === 0) return null;
          const ctx = this.context();
          if (!ctx) return null;
          const copy = raw.slice(0);
          const buf = await ctx.decodeAudioData(copy);
          sharedResolved.set(clip, buf);
          return buf;
        } catch {
          sharedBuffers.delete(clip);
          return null;
        }
      })();
      sharedBuffers.set(clip, p);
    }
    return p;
  }

  private stopCategory(cat: AudioCategory) {
    for (const [idx, entry] of [...this.active.entries()]) {
      if (entry.category === cat) {
        try { entry.source.stop(); entry.source.disconnect(); entry.gain.disconnect(); } catch {}
        this.active.delete(idx);
      }
    }
  }

  syncSettings(s: Settings) {
    this.enabled = s.soundEnabled !== false;
    this.volume = Number.isFinite(s.soundVolume) ? Math.max(0, Math.min(100, s.soundVolume)) : 80;
    this.voiceVolume = Number.isFinite(s.voiceVolume) ? Math.max(0, Math.min(100, s.voiceVolume)) : 90;
    this.bgmVolume = Number.isFinite(s.bgmVolume) ? Math.max(0, Math.min(100, s.bgmVolume)) : 70;
    if (this.master && this.buses && sharedCtx) {
      const now = sharedCtx.currentTime;
      this.master.gain.setValueAtTime(this.enabled ? 1 : 0, now);
      this.buses.sfx.gain.setValueAtTime(this.volume / 100, now);
      this.buses.voice.gain.setValueAtTime(this.voiceVolume / 100, now);
      this.buses.bgm.gain.setValueAtTime(this.bgmVolume / 100, now);
    }
    if (!this.enabled) {
      this.stopActive();
    } else {
      if (this.volume <= 0) this.stopCategory('sfx');
      if (this.voiceVolume <= 0) this.stopCategory('voice');
      if (this.bgmVolume <= 0) this.stopCategory('bgm');
    }
  }

  begin(events: AudioEvent[] | undefined, s: Settings) {
    this.generation++;
    this.stopActive();
    this.events = events ? [...events] : [];
    this.resolvedClips = this.events.map(ev => this.pickClip(ev));
    this.fired.clear();
    this.pending.clear();
    this.syncSettings(s);
    if (this.enabled) {
      for (let i = 0; i < this.events.length; i++) {
        const cat = categoryOf(this.events[i]);
        if (this.categoryVolume(cat) > 0) void this.ensureBuffer(this.resolvedClips[i]);
      }
    }
  }

  onLoop() {
    for (let i = 0; i < this.events.length; i++) {
      const ev = this.events[i];
      if (ev && !ev.loop) {
        this.fired.delete(i);
        if (ev.variants && ev.variants.length > 1) {
          this.resolvedClips[i] = this.pickClip(ev);
          if (this.enabled && this.categoryVolume(categoryOf(ev)) > 0) {
            void this.ensureBuffer(this.resolvedClips[i]);
          }
        }
      }
    }
  }

  update(time: number, rate: number, paused: boolean, s: Settings) {
    this.syncSettings(s);
    if (paused || !this.events.length) return;
    for (let i = 0; i < this.events.length; i++) {
      const ev = this.events[i];
      if (!ev) continue;
      const cat = categoryOf(ev);
      const canPlay = this.enabled && this.categoryVolume(cat) > 0;
      const clip = this.resolvedClips[i] || ev.clip;
      if (this.fired.has(i)) {
        if (ev.loop && canPlay && !this.active.has(i) && !this.pending.has(i)) {
          this.trigger(i, ev, clip, cat, 0, 1);
        }
        continue;
      }
      if (time + 1e-4 >= ev.time) {
        this.fired.add(i);
        if (!canPlay) continue;
        const late = Math.max(0, time - ev.time);
        if (ev.loop || late <= 0.45) {
          this.trigger(i, ev, clip, cat, ev.loop ? 0 : late, ev.loop || cat === 'voice' ? 1 : rate);
        }
      }
    }
  }

  private trigger(index: number, ev: AudioEvent, clip: string, category: AudioCategory, offset: number, rate: number) {
    const gen = this.generation;
    const playBuffer = (buf: AudioBuffer) => {
      if (gen !== this.generation || !this.enabled || this.categoryVolume(category) <= 0) return;
      const ctx = this.context();
      const bus = this.buses?.[category];
      if (!ctx || !bus) return;
      if (category === 'voice') this.stopCategory('voice');
      const prev = this.active.get(index);
      if (prev) {
        try { prev.source.stop(); prev.source.disconnect(); prev.gain.disconnect(); } catch {}
        this.active.delete(index);
      }
      if (!ev.loop && offset >= buf.duration) return;
      const source = ctx.createBufferSource();
      source.buffer = buf;
      source.loop = ev.loop === true;
      source.playbackRate.value = ev.loop || category === 'voice' ? 1 : Math.max(0.5, Math.min(2, Number.isFinite(rate) && rate > 0 ? rate : 1));
      const gain = ctx.createGain();
      gain.gain.value = Math.max(0.05, Math.min(2, ev.volume ?? 1));
      source.connect(gain);
      gain.connect(bus);
      const entry = { source, gain, loop: ev.loop === true, category };
      this.active.set(index, entry);
      this.lastClips.push(clip);
      if (this.lastClips.length > 12) this.lastClips.shift();
      source.onended = () => {
        if (this.active.get(index) === entry) this.active.delete(index);
        try { source.disconnect(); gain.disconnect(); } catch {}
      };
      try {
        source.start(0, ev.loop ? offset % Math.max(0.01, buf.duration) : Math.max(0, offset));
      } catch {
        this.active.delete(index);
      }
    };

    const cached = sharedResolved.get(clip);
    if (cached) {
      playBuffer(cached);
    } else {
      this.pending.add(index);
      const startedAt = performance.now();
      void this.ensureBuffer(clip).then(buf => {
        if (gen !== this.generation) return;
        this.pending.delete(index);
        if (!buf) return;
        const waited = (performance.now() - startedAt) / 1000;
        if (!ev.loop && offset + waited > 0.65 && offset + waited >= buf.duration) return;
        playBuffer(buf);
      });
    }
  }

  stopActive() {
    for (const { source, gain } of this.active.values()) {
      try { source.stop(); source.disconnect(); gain.disconnect(); } catch {}
    }
    this.active.clear();
    this.pending.clear();
  }

  stop() {
    this.generation++;
    this.stopActive();
    this.fired.clear();
  }

  diagnostics() {
    return {
      enabled: this.enabled,
      volume: this.volume,
      voiceVolume: this.voiceVolume,
      bgmVolume: this.bgmVolume,
      scheduled: this.events.length,
      fired: this.fired.size,
      playing: this.active.size,
      loadedBuffers: sharedResolved.size,
      lastClips: [...this.lastClips]
    };
  }

  dispose() {
    this.stop();
    if (this.buses) {
      for (const b of Object.values(this.buses)) {
        try { b.disconnect(); } catch {}
      }
      this.buses = undefined;
    }
    if (this.master) {
      try { this.master.disconnect(); } catch {}
      this.master = undefined;
    }
  }
}
