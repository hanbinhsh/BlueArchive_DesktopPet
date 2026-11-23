import assert from 'node:assert/strict';
import test from 'node:test';
import { FrameClock } from '../src/frame-clock';

test('frame caps retain the requested average on non-divisible refresh rates', () => {
  for (const [refresh, limit] of [[144, 60], [144, 90], [144, 120], [60, 20], [60, 30], [60, 60]]) {
    const clock = new FrameClock();
    let frames = 0;
    for (let i = 0; i < refresh * 10; i++) {
      const time = 300 + i * 1000 / refresh + Math.sin(i * .31) * .45;
      if (clock.shouldRender(time, limit)) frames++;
    }
    assert.ok(Math.abs(frames - limit * 10) <= 1, `${refresh} Hz / ${limit} FPS: ${frames} frames`);
  }
});

test('a long stall or reset renders once without replaying missed frames', () => {
  const clock = new FrameClock();
  assert.equal(clock.shouldRender(100, 30), true);
  assert.equal(clock.shouldRender(116, 30), false);
  assert.equal(clock.shouldRender(5100, 30), true);
  assert.equal(clock.shouldRender(5101, 30), false);
  clock.reset();
  assert.equal(clock.shouldRender(5102, 30), true);
  assert.equal(clock.shouldRender(5103, 0), true);
});
