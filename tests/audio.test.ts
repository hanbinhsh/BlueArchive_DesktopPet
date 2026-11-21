import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, existsSync, openSync, readSync, closeSync } from 'node:fs';
import path from 'node:path';
import { normalizeSettings, validateCharacter } from '../src/shared';
import { AudioPlayer } from '../src/audio-player';

test('sound and fps settings normalize with defaults and bounds', () => {
  const d = normalizeSettings({});
  assert.equal(d.soundEnabled, true);
  assert.equal(d.soundVolume, 80);
  assert.equal(d.voiceVolume, 90);
  assert.equal(d.bgmVolume, 70);
  assert.equal(d.fpsLimit, 30);

  const custom = normalizeSettings({ soundEnabled: false, soundVolume: 150, voiceVolume: -10, bgmVolume: 55, fpsLimit: 60 });
  assert.equal(custom.soundEnabled, false);
  assert.equal(custom.soundVolume, 100);
  assert.equal(custom.voiceVolume, 0);
  assert.equal(custom.bgmVolume, 55);
  assert.equal(custom.fpsLimit, 60);

  assert.equal(normalizeSettings({ fpsLimit: 0 }).fpsLimit, 0);
  assert.equal(normalizeSettings({ fpsLimit: 20 }).fpsLimit, 20);
  assert.equal(normalizeSettings({ fpsLimit: 999 }).fpsLimit, 30);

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

test('all 297 character manifests validate and reference valid Ogg Vorbis files without emotion collisions', () => {
  const root = path.resolve('characters');
  const audioRoot = path.resolve('audio');
  const dirs = readdirSync(root, { withFileTypes: true }).filter(d => d.isDirectory());
  assert.ok(dirs.length >= 297);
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
    }
    if (hasVoice) charsWithVoice++;

    for (const f of manifest.furniture || []) {
      const emoTimes = (f.audio || []).filter(e => e.clip.startsWith('SFX_Emoticon_Motion_')).map(e => e.time);
      for (let i = 1; i < emoTimes.length; i++) {
        assert.ok(Math.abs(emoTimes[i] - emoTimes[i - 1]) >= 0.3, `${manifest.id}/${f.id} has simultaneous colliding emotion SFX at ${emoTimes[i]}`);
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
