import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, existsSync, openSync, readSync, closeSync } from 'node:fs';
import path from 'node:path';
import { normalizeSettings, validateCharacter } from '../src/shared';
import { AudioPlayer, resetAudioRuntimeForTest, setExternalAudioMuted } from '../src/audio-player';
import { OtherAudioDebouncer } from '../src/audio-debounce';

test('sound and fps settings normalize with defaults and bounds', () => {
  const d = normalizeSettings({});
  assert.equal(d.soundEnabled, true);
  assert.equal(d.clickSfx, true);
  assert.equal(d.soundVolume, 80);
  assert.equal(d.voiceVolume, 90);
  assert.equal(d.bgmVolume, 70);
  assert.equal(d.pickupAudioRepeat, false);
  assert.equal(d.muteWhenOtherAudio, false);
  assert.equal(d.voiceMinInterval, 0);
  assert.equal(d.fpsLimit, 30);

  const custom = normalizeSettings({ soundEnabled: false, clickSfx: false, soundVolume: 150, voiceVolume: -10, bgmVolume: 55, muteWhenOtherAudio: true, voiceMinInterval: 45, fpsLimit: 60 });
  assert.equal(custom.soundEnabled, false);
  assert.equal(custom.clickSfx, false);
  assert.equal(custom.soundVolume, 100);
  assert.equal(custom.voiceVolume, 0);
  assert.equal(custom.bgmVolume, 55);
  assert.equal(custom.muteWhenOtherAudio, true);
  assert.equal(custom.voiceMinInterval, 45);
  assert.equal(custom.fpsLimit, 60);
  assert.equal(normalizeSettings({ voiceMinInterval: -5 }).voiceMinInterval, 0);
  assert.equal(normalizeSettings({ voiceMinInterval: 999 }).voiceMinInterval, 300);

  assert.equal(normalizeSettings({ fpsLimit: 0 }).fpsLimit, 0);
  assert.equal(normalizeSettings({ fpsLimit: 20 }).fpsLimit, 20);
  for (const fps of [60, 90, 120, 144, 160, 240]) {
    assert.equal(normalizeSettings({ fpsLimit: fps }).fpsLimit, fps);
  }
  assert.equal(normalizeSettings({ fpsLimit: 999 }).fpsLimit, 30);

  // Deprecated duplicate Midori/Momoi entries migrate seamlessly to their recentered coat costumes
  const migratedMidori = normalizeSettings({ character: 'midori_battle', favorites: ['midori_battle:interact'] });
  assert.equal(migratedMidori.character, 'midori_coat');
  assert.deepEqual(migratedMidori.favorites, ['midori_coat:interact']);
  const migratedMomoi = normalizeSettings({ character: 'momoi_battle', speedOverrides: { momoi_battle: { playback: 1.5 } } });
  assert.equal(migratedMomoi.character, 'momoi_coat');
  assert.deepEqual(migratedMomoi.speedOverrides.momoi_coat, { playback: 1.5 });

  const zero = normalizeSettings({ soundVolume: -20 });
  assert.equal(zero.soundVolume, 0);
});

test('validateCharacter validates action and furniture audio schedules', () => {
  const raw = JSON.parse(readFileSync('characters/yuzu_maid/character.json', 'utf8'));
  const valid = validateCharacter(raw);
  assert.ok(valid.audio);
  assert.ok(valid.audio.original_exs?.length >= 5);
  assert.ok(valid.audio.original_exs_cutin?.some(e => e.clip === 'SFX_CH0203_Cutin.ogg'));

  const badTraversal = structuredClone(raw);
  badTraversal.audio.interact = [{ time: 0, clip: '../secret.ogg', volume: 0.8 }];
  assert.throws(() => validateCharacter(badTraversal), /动作音效配置无效/);

  const badOrder = structuredClone(raw);
  badOrder.audio.interact = [
    { time: 1.0, clip: 'SFX_Emoticon_Motion_Shy.ogg', volume: 0.8 },
    { time: 0.5, clip: 'SFX_Emoticon_Motion_Sweat.ogg', volume: 0.8 },
  ];
  assert.throws(() => validateCharacter(badOrder), /动作音效配置无效/);

  const badAction = structuredClone(raw);
  badAction.audio['../bad'] = [{ time: 0, clip: 'SFX_CH0203_Cutin.ogg' }];
  assert.throws(() => validateCharacter(badAction), /动作音效配置无效/);
});

test('all installed character manifests validate and reference valid Ogg Vorbis files without emotion collisions', () => {
  const root = path.resolve('characters');
  const audioRoot = path.resolve('audio');
  const dirs = readdirSync(root, { withFileTypes: true }).filter(d => d.isDirectory());
  assert.ok(dirs.length >= 296);
  assert.ok(!dirs.some(d => d.name === 'midori_battle' || d.name === 'momoi_battle'), 'Duplicate Midori/Momoi battle dirs must remain removed');
  const checkedClips = new Set<string>();
  let charsWithVoice = 0;

  for (const dir of dirs) {
    const manifest = validateCharacter(JSON.parse(readFileSync(path.join(root, dir.name, 'character.json'), 'utf8')));
    let hasVoice = false;
    for (const [actionId, events] of Object.entries(manifest.audio || {})) {
      assert.ok(manifest.actions?.some(a => a.id === actionId), `${manifest.id} audio key ${actionId} missing from actions`);
      if (events.some(e => e.category === 'voice')) hasVoice = true;
      if (actionId === 'interact') {
        assert.ok(!events.some(e => e.clip === 'SFX_Emoticon_Motion_Respond.ogg'), `${manifest.id} interact must not play synthetic Respond boing`);
      }
      const sfxs = events.filter(e => (e.category || (e.loop ? 'bgm' : 'sfx')) === 'sfx');
      for (let i = 0; i < sfxs.length; i++) {
        if (!sfxs[i].clip.startsWith('SFX_Emoticon_Motion_')) continue;
        for (let k = 0; k < sfxs.length; k++) {
          if (i === k) continue;
          assert.ok(Math.abs(sfxs[i].time - sfxs[k].time) >= 0.3, `${manifest.id}/${actionId} has colliding emotion SFX ${sfxs[i].clip} & ${sfxs[k].clip}`);
        }
      }
    }
    if (hasVoice) charsWithVoice++;

    for (const f of manifest.furniture || []) {
      const fSfxs = (f.audio || []).filter(e => (e.category || (e.loop ? 'bgm' : 'sfx')) === 'sfx');
      assert.ok(!fSfxs.some(e => e.clip === 'SFX_Swing_01.ogg'), `${manifest.id}/${f.id} must not contain spurious SFX_Swing_01.ogg`);
      assert.ok(!fSfxs.some(e => e.clip === 'SFX_Emoticon_Motion_Zzz.ogg'), `${manifest.id}/${f.id} must not contain synthetic 2D-story SFX_Emoticon_Motion_Zzz.ogg`);
      for (let i = 0; i < fSfxs.length; i++) {
        if (!fSfxs[i].clip.startsWith('SFX_Emoticon_Motion_')) continue;
        for (let k = 0; k < fSfxs.length; k++) {
          if (i === k) continue;
          assert.ok(Math.abs(fSfxs[i].time - fSfxs[k].time) >= 0.3, `${manifest.id}/${f.id} has simultaneous colliding emotion SFX at ${fSfxs[i].time}`);
        }
      }
    }

    for (const events of [...Object.values(manifest.audio || {}), ...(manifest.furniture || []).map(f => f.audio || [])]) {
      for (const e of events) {
        for (const clip of [e.clip, ...(e.variants || [])]) {
          if (checkedClips.has(clip)) continue;
          const p = path.join(audioRoot, clip);
          assert.ok(existsSync(p), `Missing audio file ${clip} for ${manifest.id}`);
          const header = Buffer.alloc(4);
          const fd = openSync(p, 'r');
          try {
            readSync(fd, header, 0, 4, 0);
          } finally {
            closeSync(fd);
          }
          assert.equal(header.toString('ascii'), 'OggS', `Invalid Ogg header in ${clip}`);
          checkedClips.add(clip);
        }
      }
    }
  }
  assert.ok(charsWithVoice >= 290, `Expected >=290 characters with JP voices, got ${charsWithVoice}`);
  assert.ok(checkedClips.size >= 4000, `Expected >=4000 unique SFX/BGM/voice clips, got ${checkedClips.size}`);
});

test('AudioPlayer schedules events, exposes 3 independent volume buses, preserves looping BGM, and respects mute', () => {
  const player = new AudioPlayer();
  const s = normalizeSettings({ soundEnabled: true, soundVolume: 75, voiceVolume: 65, bgmVolume: 40 });
  player.begin(
    [
      { time: 0, clip: 'Hina_Piano_40sec.ogg', volume: 0.85, loop: true, category: 'bgm' },
      { time: 0.1, clip: 'voice/airi_cafe_act_1.ogg', variants: ['voice/airi_cafe_act_1.ogg', 'voice/airi_cafe_act_2.ogg'], volume: 0.95, category: 'voice' },
      { time: 0.5, clip: 'SFX_Emoticon_Motion_Music.ogg', volume: 0.7, category: 'sfx' },
    ],
    s
  );
  assert.equal(player.diagnostics().scheduled, 3);
  assert.equal(player.diagnostics().volume, 75);
  assert.equal(player.diagnostics().voiceVolume, 65);
  assert.equal(player.diagnostics().bgmVolume, 40);
  assert.equal(player.diagnostics().fired, 0);

  player.update(0.2, 1, false, s);
  assert.equal(player.diagnostics().fired, 2);

  player.update(0.6, 1, false, s);
  assert.equal(player.diagnostics().fired, 3);

  // On animation loop, non-looping events reset while looping BGM stays fired
  player.onLoop();
  assert.equal(player.diagnostics().fired, 1);

  player.stop();
  assert.equal(player.diagnostics().fired, 0);
  player.dispose();
});

test('AudioPlayer lets active JP voice finish after action hold/idle while stopping on mute or new voice', async () => {
  const stopped: string[] = [];
  let seq = 0;
  class FakeGain {
    gain = { value: 1, setValueAtTime(v: number) { this.value = v; } };
    connect() {}
    disconnect() {}
  }
  class FakeSource {
    id = `src-${++seq}`;
    buffer: any = null;
    loop = false;
    playbackRate = { value: 1 };
    onended: (() => void) | null = null;
    connect() {}
    disconnect() {}
    start() {}
    stop() { stopped.push(this.id); }
  }
  let ctxRef: FakeAudioContext | undefined;
  class FakeAudioContext {
    state = 'running';
    currentTime = 0;
    destination = {};
    constructor() { ctxRef = this; }
    createGain() { return new FakeGain(); }
    createBufferSource() { return new FakeSource(); }
    async decodeAudioData() { return { duration: 4.0 }; }
    async resume() {}
  }
  const prevCtx = (globalThis as any).AudioContext;
  (globalThis as any).AudioContext = FakeAudioContext;
  try {
    const player = new AudioPlayer(async () => new ArrayBuffer(16));
    const s = normalizeSettings({ soundEnabled: true, soundVolume: 80, voiceVolume: 90, bgmVolume: 70 });
    player.begin([
      { time: 0, clip: 'SFX_Common_Cloth_01.ogg', volume: 0.7, category: 'sfx' },
      { time: 0.05, clip: 'voice/ch0195_cafe_monolog_1.ogg', volume: 0.95, category: 'voice' },
    ], s);
    player.update(0.1, 1, false, s);
    await new Promise(r => setTimeout(r, 20));
    assert.equal(player.diagnostics().voicePlaying, true);
    assert.equal(player.diagnostics().playing, 2);

    // Action finishes -> hold() calls stop(false), then idle calls begin(undefined, s)
    player.stop(false);
    player.begin(undefined, s);
    assert.equal(player.diagnostics().voicePlaying, true, 'Voice must keep playing after action ends and returns to idle');
    assert.equal(player.diagnostics().playing, 1, 'SFX stops on hold/idle while voice continues');
    assert.equal(stopped.length, 1, 'Only SFX source should be stopped');

    // Triggering a new voice replaces the old voice cleanly without overlap
    player.begin([{ time: 0.05, clip: 'voice/ch0195_cafe_monolog_2.ogg', volume: 0.95, category: 'voice' }], s);
    player.update(0.1, 1, false, s);
    await new Promise(r => setTimeout(r, 20));
    assert.equal(stopped.length, 2, 'Previous voice stops when new voice begins');
    assert.equal(player.diagnostics().voicePlaying, true);

    // Muting voiceVolume=0 immediately stops active voice
    player.syncSettings(normalizeSettings({ soundEnabled: true, voiceVolume: 0 }));
    assert.equal(player.diagnostics().voicePlaying, false);
    assert.equal(stopped.length, 3);
    player.dispose();
  } finally {
    if (ctxRef) ctxRef.state = 'closed';
    if (prevCtx === undefined) delete (globalThis as any).AudioContext;
    else (globalThis as any).AudioContext = prevCtx;
    resetAudioRuntimeForTest();
  }
});

test('pickupAudioRepeat controls once vs repeat and short pickup loops wait for active voice to finish', async () => {
  const sources: any[] = [];
  class FakeGain {
    gain = { value: 1, setValueAtTime(v: number) { this.value = v; } };
    connect() {}
    disconnect() {}
  }
  class FakeSource {
    buffer: any = null;
    loop = false;
    playbackRate = { value: 1 };
    onended: (() => void) | null = null;
    connect() {}
    disconnect() {}
    start() { sources.push(this); }
    stop() {}
  }
  let ctxRef: FakeAudioContext | undefined;
  class FakeAudioContext {
    state = 'running';
    currentTime = 0;
    destination = {};
    constructor() { ctxRef = this; }
    createGain() { return new FakeGain(); }
    createBufferSource() { return new FakeSource(); }
    async decodeAudioData() { return { duration: 2.5 }; }
    async resume() {}
  }
  const prevCtx = (globalThis as any).AudioContext;
  (globalThis as any).AudioContext = FakeAudioContext;
  try {
    const events = [
      { time: 0, clip: 'SFX_Common_Cloth_01.ogg', volume: 0.7, category: 'sfx' as const },
      { time: 0.05, clip: 'voice/zunko_formation_select.ogg', volume: 0.95, category: 'voice' as const },
    ];
    const player = new AudioPlayer(async () => new ArrayBuffer(16));
    const onceSettings = normalizeSettings({ soundEnabled: true, pickupAudioRepeat: false });
    assert.equal(onceSettings.pickupAudioRepeat, false);

    // Mode 1: once (default) -> onLoop never re-triggers pickup audio
    player.begin(events, onceSettings, 'pickup');
    player.update(0.1, 1, false, onceSettings);
    await new Promise(r => setTimeout(r, 20));
    assert.equal(sources.length, 2);
    sources[0].onended?.();
    sources[1].onended?.();
    player.onLoop();
    player.update(0.1, 1, false, onceSettings);
    await new Promise(r => setTimeout(r, 20));
    assert.equal(sources.length, 2, 'pickupAudioRepeat=false must not repeat on loop');

    // Mode 2: repeat -> short 0.667s loop must wait until active voice ends before repeating
    const repeatSettings = normalizeSettings({ soundEnabled: true, pickupAudioRepeat: true });
    assert.equal(repeatSettings.pickupAudioRepeat, true);
    player.begin(events, repeatSettings, 'pickup');
    player.update(0.1, 1, false, repeatSettings);
    await new Promise(r => setTimeout(r, 20));
    assert.equal(sources.length, 4);
    // SFX finished, voice STILL playing -> next loop must NOT cut off or re-fire!
    sources[2].onended?.();
    player.onLoop();
    player.update(0.1, 1, false, repeatSettings);
    await new Promise(r => setTimeout(r, 20));
    assert.equal(sources.length, 4, 'Short pickup loop must wait for active voice to finish');
    // Voice finishes -> next animation loop cleanly re-triggers!
    sources[3].onended?.();
    player.onLoop();
    player.update(0.1, 1, false, repeatSettings);
    await new Promise(r => setTimeout(r, 20));
    assert.equal(sources.length, 6, 'Next animation loop after voice finishes should re-trigger');
    player.dispose();
  } finally {
    if (ctxRef) ctxRef.state = 'closed';
    if (prevCtx === undefined) delete (globalThis as any).AudioContext;
    else (globalThis as any).AudioContext = prevCtx;
    resetAudioRuntimeForTest();
  }
});

test('OtherAudioDebouncer attacks immediately and releases after consecutive silent polls', () => {
  const debouncer = new OtherAudioDebouncer(3);
  assert.equal(debouncer.state, false);
  assert.equal(debouncer.push(false), false);
  // Immediate attack
  assert.equal(debouncer.push(true), true);
  assert.equal(debouncer.state, true);
  assert.equal(debouncer.push(true), false);
  // Brief silence pauses must not release early
  assert.equal(debouncer.push(false), false);
  assert.equal(debouncer.push(false), false);
  assert.equal(debouncer.state, true);
  // Sound resumes -> streak resets
  assert.equal(debouncer.push(true), false);
  assert.equal(debouncer.push(false), false);
  assert.equal(debouncer.push(false), false);
  assert.equal(debouncer.state, true);
  // 3rd consecutive silent poll releases
  assert.equal(debouncer.push(false), true);
  assert.equal(debouncer.state, false);
  // Reset clears active state immediately
  assert.equal(debouncer.push(true), true);
  assert.equal(debouncer.reset(), true);
  assert.equal(debouncer.state, false);
  assert.equal(debouncer.reset(), false);
});

test('AudioPlayer enforces voiceMinInterval across players without blocking SFX/BGM', async () => {
  let nowMs = 10_000;
  resetAudioRuntimeForTest(() => nowMs);
  const started: { clip: string; stopped: boolean }[] = [];
  class FakeGain {
    gain = { value: 1, setValueAtTime(v: number) { this.value = v; } };
    connect() {}
    disconnect() {}
  }
  class FakeSource {
    buffer: any = null;
    loop = false;
    playbackRate = { value: 1 };
    onended: (() => void) | null = null;
    entry?: { clip: string; stopped: boolean };
    connect() {}
    disconnect() {}
    start() {
      this.entry = { clip: this.buffer?.clip || '', stopped: false };
      started.push(this.entry);
    }
    stop() { if (this.entry) this.entry.stopped = true; }
  }
  let ctxRef: FakeAudioContext | undefined;
  class FakeAudioContext {
    state = 'running';
    currentTime = 0;
    destination = {};
    constructor() { ctxRef = this; }
    createGain() { return new FakeGain(); }
    createBufferSource() { return new FakeSource(); }
    async decodeAudioData(raw: ArrayBuffer) {
      return { duration: 2.0, clip: new TextDecoder().decode(new Uint8Array(raw)) };
    }
    async resume() {}
  }
  const prevCtx = (globalThis as any).AudioContext;
  (globalThis as any).AudioContext = FakeAudioContext;
  try {
    const loader = async (clip: string) => new TextEncoder().encode(clip).buffer as ArrayBuffer;
    const p1 = new AudioPlayer(loader);
    const p2 = new AudioPlayer(loader);
    const s = normalizeSettings({ soundEnabled: true, voiceMinInterval: 15 });

    // First voice + SFX both play immediately
    p1.begin([
      { time: 0, clip: 'SFX_Test_01.ogg', category: 'sfx' },
      { time: 0.05, clip: 'voice/test_v1.ogg', category: 'voice' },
    ], s, 'interact');
    p1.update(0.1, 1, false, s);
    await new Promise(r => setTimeout(r, 20));
    assert.deepEqual(started.map(x => x.clip), ['SFX_Test_01.ogg', 'voice/test_v1.ogg']);

    // 5 seconds later (< 15s): voice on another player is skipped, SFX still plays
    nowMs += 5_000;
    p2.begin([
      { time: 0, clip: 'SFX_Test_02.ogg', category: 'sfx' },
      { time: 0.05, clip: 'voice/test_v2.ogg', category: 'voice' },
    ], s, 'interact');
    p2.update(0.1, 1, false, s);
    await new Promise(r => setTimeout(r, 20));
    assert.deepEqual(started.map(x => x.clip), ['SFX_Test_01.ogg', 'voice/test_v1.ogg', 'SFX_Test_02.ogg']);

    // 10 more seconds later (total 15s >= 15s): voice plays again!
    nowMs += 10_000;
    p2.begin([{ time: 0, clip: 'voice/test_v3.ogg', category: 'voice' }], s, 'interact');
    p2.update(0.05, 1, false, s);
    await new Promise(r => setTimeout(r, 20));
    assert.deepEqual(started.map(x => x.clip), ['SFX_Test_01.ogg', 'voice/test_v1.ogg', 'SFX_Test_02.ogg', 'voice/test_v3.ogg']);

    p1.dispose();
    p2.dispose();
  } finally {
    if (ctxRef) ctxRef.state = 'closed';
    if (prevCtx === undefined) delete (globalThis as any).AudioContext;
    else (globalThis as any).AudioContext = prevCtx;
    resetAudioRuntimeForTest();
  }
});

test('AudioPlayer mutes and restores audio when other apps play and muteWhenOtherAudio is enabled', async () => {
  resetAudioRuntimeForTest();
  const gains: any[] = [];
  const started: { clip: string; stopped: boolean }[] = [];
  class FakeGain {
    gain = { value: 1, setValueAtTime(v: number) { this.value = v; } };
    constructor() { gains.push(this); }
    connect() {}
    disconnect() {}
  }
  class FakeSource {
    buffer: any = null;
    loop = false;
    playbackRate = { value: 1 };
    onended: (() => void) | null = null;
    entry?: { clip: string; stopped: boolean };
    connect() {}
    disconnect() {}
    start() {
      this.entry = { clip: this.buffer?.clip || '', stopped: false };
      started.push(this.entry);
    }
    stop() { if (this.entry) this.entry.stopped = true; }
  }
  let ctxRef: FakeAudioContext | undefined;
  class FakeAudioContext {
    state = 'running';
    currentTime = 0;
    destination = {};
    constructor() { ctxRef = this; }
    createGain() { return new FakeGain(); }
    createBufferSource() { return new FakeSource(); }
    async decodeAudioData(raw: ArrayBuffer) {
      return { duration: 3.0, clip: new TextDecoder().decode(new Uint8Array(raw)) };
    }
    async resume() {}
  }
  const prevCtx = (globalThis as any).AudioContext;
  (globalThis as any).AudioContext = FakeAudioContext;
  try {
    const loader = async (clip: string) => new TextEncoder().encode(clip).buffer as ArrayBuffer;
    const player = new AudioPlayer(loader);
    const s = normalizeSettings({ soundEnabled: true, muteWhenOtherAudio: true });

    player.begin([{ time: 0, clip: 'BGM_Test_Loop.ogg', loop: true, category: 'bgm' }], s, 'furniture');
    player.update(0.05, 1, false, s);
    await new Promise(r => setTimeout(r, 20));
    assert.equal(started.length, 1);
    assert.equal(started[0].stopped, false);
    assert.equal(player.diagnostics().otherAudioMuted, false);

    // Other app starts playing -> immediately stops active audio and sets master gain to 0
    setExternalAudioMuted(true);
    assert.equal(started[0].stopped, true);
    assert.equal(gains[0].gain.value, 0);
    assert.equal(player.diagnostics().otherAudioMuted, true);
    assert.equal(player.diagnostics().enabled, true);

    // While externally muted, update must NOT restart the loop
    player.update(0.2, 1, false, s);
    await new Promise(r => setTimeout(r, 20));
    assert.equal(started.length, 1);

    // Other app stops playing -> master gain restores and loop resumes automatically
    setExternalAudioMuted(false);
    assert.equal(gains[0].gain.value, 1);
    assert.equal(player.diagnostics().otherAudioMuted, false);
    player.update(0.3, 1, false, s);
    await new Promise(r => setTimeout(r, 20));
    assert.equal(started.length, 2);

    // When muteWhenOtherAudio is false, external audio does NOT mute the player
    const sOff = normalizeSettings({ soundEnabled: true, muteWhenOtherAudio: false });
    player.syncSettings(sOff);
    setExternalAudioMuted(true);
    assert.equal(player.diagnostics().otherAudioMuted, false);
    assert.equal(gains[0].gain.value, 1);

    player.dispose();
  } finally {
    if (ctxRef) ctxRef.state = 'closed';
    if (prevCtx === undefined) delete (globalThis as any).AudioContext;
    else (globalThis as any).AudioContext = prevCtx;
    resetAudioRuntimeForTest();
  }
});

test('click pop SFX UI_Bubble.ogg exists and AudioPlayer.playOneShot survives immediate begin() while respecting mute', async () => {
  const bubblePath = path.resolve('audio/UI_Bubble.ogg');
  assert.ok(existsSync(bubblePath), 'audio/UI_Bubble.ogg must exist');
  const hdr = readFileSync(bubblePath).subarray(0, 4).toString('ascii');
  assert.equal(hdr, 'OggS', 'audio/UI_Bubble.ogg must be valid Ogg Vorbis');

  resetAudioRuntimeForTest();
  const started: Array<{ clip: string; stopped: boolean }> = [];
  class FakeGain { gain = { value: 1, setValueAtTime(v: number) { this.value = v; } }; connect() {} disconnect() {} }
  class FakeSource {
    buffer: any;
    onended?: () => void;
    entry?: { clip: string; stopped: boolean };
    connect() {}
    disconnect() {}
    start() {
      this.entry = { clip: this.buffer?.clip || '', stopped: false };
      started.push(this.entry);
    }
    stop() { if (this.entry) this.entry.stopped = true; }
  }
  let ctxRef: FakeAudioContext | undefined;
  class FakeAudioContext {
    state = 'running';
    currentTime = 0;
    destination = {};
    constructor() { ctxRef = this; }
    createGain() { return new FakeGain(); }
    createBufferSource() { return new FakeSource(); }
    async decodeAudioData(raw: ArrayBuffer) {
      return { duration: 0.073, clip: new TextDecoder().decode(new Uint8Array(raw)) };
    }
    async resume() {}
  }
  const prevCtx = (globalThis as any).AudioContext;
  (globalThis as any).AudioContext = FakeAudioContext;
  try {
    const loader = async (clip: string) => new TextEncoder().encode(clip).buffer as ArrayBuffer;
    const player = new AudioPlayer(loader);
    const sOn = normalizeSettings({ soundEnabled: true, clickSfx: true, soundVolume: 80 });
    player.playOneShot('UI_Bubble.ogg', sOn);
    // Calling begin() right after playOneShot (as clicking a character triggers interact) must NOT cut off the pop
    player.begin([], sOn, 'interact');
    await new Promise(r => setTimeout(r, 20));
    assert.equal(started.length, 1);
    assert.equal(started[0].clip, 'UI_Bubble.ogg');
    assert.equal(started[0].stopped, false);
    assert.ok(player.diagnostics().lastClips.includes('UI_Bubble.ogg'));

    // Muted or zero SFX volume suppresses playOneShot
    player.playOneShot('UI_Bubble.ogg', normalizeSettings({ soundEnabled: false, clickSfx: true }));
    player.playOneShot('UI_Bubble.ogg', normalizeSettings({ soundEnabled: true, clickSfx: true, soundVolume: 0 }));
    setExternalAudioMuted(true);
    player.playOneShot('UI_Bubble.ogg', normalizeSettings({ soundEnabled: true, clickSfx: true, muteWhenOtherAudio: true }));
    await new Promise(r => setTimeout(r, 20));
    assert.equal(started.length, 1);
    player.dispose();
  } finally {
    if (ctxRef) ctxRef.state = 'closed';
    if (prevCtx === undefined) delete (globalThis as any).AudioContext;
    else (globalThis as any).AudioContext = prevCtx;
    resetAudioRuntimeForTest();
  }
});
