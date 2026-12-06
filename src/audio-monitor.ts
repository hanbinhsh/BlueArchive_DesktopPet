import { app } from 'electron';
import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process';
import path from 'node:path';
import { OtherAudioDebouncer } from './audio-debounce';

export { OtherAudioDebouncer };

export class OtherAudioMonitor {
  private child?: ChildProcessWithoutNullStreams;
  private timer?: NodeJS.Timeout;
  private inFlight = false;
  private enabled = false;
  private disposed = false;
  private readonly debouncer = new OtherAudioDebouncer(3);

  constructor(private readonly onChange: (active: boolean) => void) {}

  get active() {
    return this.debouncer.state;
  }

  setEnabled(enabled: boolean) {
    if (this.disposed) return;
    if (this.enabled === enabled) return;
    this.enabled = enabled;
    if (!enabled) {
      this.stopWorker();
      if (this.debouncer.reset()) this.onChange(false);
      return;
    }
    this.startWorker();
  }

  private helperPath() {
    return app.isPackaged
      ? path.join(process.resourcesPath, 'native', 'audio-monitor.exe')
      : path.join(app.getAppPath(), 'native', 'bin', 'audio-monitor.exe');
  }

  private ownPids(): number[] {
    const pids = new Set<number>([process.pid]);
    try {
      for (const metric of app.getAppMetrics()) {
        if (Number.isInteger(metric.pid) && metric.pid > 0) pids.add(metric.pid);
      }
    } catch {
      /* Ignore metrics lookup errors during startup/shutdown. */
    }
    return [...pids];
  }

  private startWorker() {
    if (this.disposed || !this.enabled || process.platform !== 'win32') return;
    if (!this.child) {
      try {
        const proc = spawn(this.helperPath(), [], { windowsHide: true, stdio: 'pipe' });
        this.child = proc;
        let buffer = '';
        proc.stdout.on('data', data => {
          buffer += String(data);
          const lines = buffer.split('\n');
          buffer = lines.pop()!;
          for (const raw of lines) {
            const token = raw.trim();
            if (token !== '0' && token !== '1') continue;
            this.inFlight = false;
            if (!this.enabled) continue;
            if (this.debouncer.push(token === '1')) {
              this.onChange(this.debouncer.state);
            }
          }
        });
        proc.stderr.on('data', data => console.error('音频监听：', String(data)));
        proc.stdin.on('error', () => {
          if (this.child === proc) this.restartSoon();
        });
        proc.on('error', error => {
          console.error('音频监听启动失败', error);
          if (this.child === proc) this.stopWorker();
        });
        proc.on('exit', () => {
          if (this.child === proc) {
            this.child = undefined;
            this.inFlight = false;
          }
        });
      } catch (error) {
        console.error('音频监听初始化失败', error);
        return;
      }
    }
    if (!this.timer) {
      this.timer = setInterval(() => this.poll(), 450);
    }
    this.poll();
  }

  private restartSoon() {
    this.stopWorker();
    if (this.debouncer.reset()) this.onChange(false);
  }

  private poll() {
    if (!this.enabled || this.disposed || this.inFlight) return;
    if (!this.child || this.child.killed || !this.child.stdin.writable) {
      this.startWorker();
      return;
    }
    this.inFlight = true;
    try {
      this.child.stdin.write(`check ${this.ownPids().join(',')}\n`);
    } catch {
      this.inFlight = false;
    }
  }

  private stopWorker() {
    if (this.timer) {
      clearInterval(this.timer);
      this.timer = undefined;
    }
    this.inFlight = false;
    const proc = this.child;
    this.child = undefined;
    if (proc) {
      try { proc.stdin.end('quit\n'); } catch {}
      try { proc.kill(); } catch {}
    }
  }

  dispose() {
    if (this.disposed) return;
    this.disposed = true;
    this.enabled = false;
    this.stopWorker();
    this.debouncer.reset();
  }
}
