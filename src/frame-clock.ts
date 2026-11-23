/** Choose presented frames without losing the fractional refresh interval. */
export class FrameClock {
  private next = 0;
  private limit = 0;

  reset() { this.next = 0; }

  shouldRender(now: number, fpsLimit: number) {
    if (fpsLimit !== this.limit) {
      this.limit = fpsLimit;
      this.reset();
    }
    if (fpsLimit <= 0) return true;

    const interval = 1000 / fpsLimit;
    if (this.next === 0) this.next = now;
    const lateness = now - this.next;
    // Small timestamp jitter shouldn't cause a full refresh to be dropped.
    if (lateness < -0.5) return false;
    this.next += (Math.floor(Math.max(0, lateness) / interval) + 1) * interval;
    return true;
  }
}
