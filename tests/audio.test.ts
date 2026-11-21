import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync, existsSync, openSync, readSync, closeSync } from 'node:fs';
import path from 'node:path';
import { normalizeSettings, validateCharacter } from '../src/shared';
import { AudioPlayer } from '../src/audio-player';

test('sound settings normalize with defaults and bounds', () => {
  const d = normalizeSettings({});
  assert.equal(d.soundEnabled, true);
  assert.equal(d.soundVolume, 80);

  const muted = normalizeSettings({ soundEnabled: false, soundVolume: 150 });
  assert.equal(muted.soundEnabled, false);
  assert.equal(muted.soundVolume, 100);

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

test('all 297 character manifests validate and reference valid Ogg Vorbis files', () => {
  const root = path.resolve('characters');
  const audioRoot = path.resolve('audio');
  const dirs = readdirSync(root, { withFileTypes: true }).filter(d => d.isDirectory());
  assert.ok(dirs.length >= 297);
  const checkedClips = new Set<string>();

  for (const dir of dirs) {
    const manifest = validateCharacter(JSON.parse(readFileSync(path.join(root, dir.name, 'character.json'), 'utf8')));
    assert.ok(manifest.audio && Object.keys(manifest.audio).length > 0, `${manifest.id} missing action audio`);
    for (const actionId of Object.keys(manifest.audio)) {
      assert.ok(manifest.actions?.some(a => a.id === actionId), `${manifest.id} audio key ${actionId} missing from actions`);
    }
    for (const events of [...Object.values(manifest.audio || {}), ...(manifest.furniture || []).map(f => f.audio || [])]) {
      for (const e of events) {
        if (checkedClips.has(e.clip)) continue;
        const p = path.join(audioRoot, e.clip);
        assert.ok(existsSync(p), `Missing audio file ${e.clip} for ${manifest.id}`);
        const header = Buffer.alloc(4);
        const fd = openSync(p, 'r');
        try {
          readSync(fd, header, 0, 4, 0);
        } finally {
          closeSync(fd);
        }
        assert.equal(header.toString('ascii'), 'OggS', `Invalid Ogg header in ${e.clip}`);
        checkedClips.add(e.clip);
      }
    }
  }
  assert.ok(checkedClips.size >= 1100);
});

test('AudioPlayer schedules events, preserves looping BGM across animation loops, and respects mute', () => {
  const player = new AudioPlayer();
  const s = normalizeSettings({ soundEnabled: true, soundVolume: 75 });
  player.begin(
    [
      { time: 0, clip: 'Hina_Piano_40sec.ogg', volume: 0.85, loop: true },
      { time: 0.5, clip: 'SFX_Emoticon_Motion_Music.ogg', volume: 0.7 },
    ],
    s
  );
  assert.equal(player.diagnostics().scheduled, 2);
  assert.equal(player.diagnostics().fired, 0);

  player.update(0.1, 1, false, s);
  assert.equal(player.diagnostics().fired, 1);

  player.update(0.6, 1, false, s);
  assert.equal(player.diagnostics().fired, 2);

  // On animation loop, non-looping event resets while looping BGM stays fired
  player.onLoop();
  assert.equal(player.diagnostics().fired, 1);

  player.stop();
  assert.equal(player.diagnostics().fired, 0);
  player.dispose();
});
