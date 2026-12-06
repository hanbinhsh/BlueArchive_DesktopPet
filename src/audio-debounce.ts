export class OtherAudioDebouncer {
  private active = false;
  private silentStreak = 0;

  constructor(private readonly releasePolls = 3) {}

  get state() {
    return this.active;
  }

  /** Feed a raw poll sample. Attack is immediate; release waits for consecutive silent polls. */
  push(playing: boolean): boolean {
    if (playing) {
      this.silentStreak = 0;
      if (!this.active) {
        this.active = true;
        return true;
      }
      return false;
    }
    if (!this.active) return false;
    this.silentStreak++;
    if (this.silentStreak >= this.releasePolls) {
      this.active = false;
      this.silentStreak = 0;
      return true;
    }
    return false;
  }

  reset(): boolean {
    this.silentStreak = 0;
    if (!this.active) return false;
    this.active = false;
    return true;
  }
}
