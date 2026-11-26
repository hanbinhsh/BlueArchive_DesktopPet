import * as T from 'three';
import { SceneView } from './scene-view';
import type { CafeRef } from './cafe-layout';
import { bondRankFromPats } from './cafe-comfort';
import type { CharacterSummary, FurnitureCatalogItem, Settings } from './shared';

const PREVIEW_W = 192;
const PREVIEW_H = 186;
const MAX_CACHE = 240;

export class CafeHoverPreview {
  private el: HTMLDivElement;
  private img: HTMLImageElement;
  private placeholder: HTMLDivElement;
  private titleEl: HTMLDivElement;
  private metaEl: HTMLDivElement;
  private cache = new Map<string, string>();
  private renderer?: T.WebGLRenderer;
  private timer?: number;
  private gen = 0;
  private renderQueue: Promise<void> = Promise.resolve();

  constructor(private fetchAsset: (ref: CafeRef) => Promise<any>, private getSettings: () => Settings) {
    this.el = document.createElement('div');
    this.el.id = 'cafeHoverPreview';
    this.el.className = 'cafe-hover-preview';
    this.el.hidden = true;
    this.el.setAttribute('aria-hidden', 'true');

    const media = document.createElement('div');
    media.className = 'cafe-hover-media';
    this.img = document.createElement('img');
    this.img.alt = '';
    this.img.hidden = true;
    this.placeholder = document.createElement('div');
    this.placeholder.className = 'cafe-hover-placeholder';
    this.placeholder.textContent = '预览加载中…';
    media.append(this.img, this.placeholder);

    this.titleEl = document.createElement('div');
    this.titleEl.className = 'cafe-hover-title';
    this.metaEl = document.createElement('div');
    this.metaEl.className = 'cafe-hover-meta';

    this.el.append(media, this.titleEl, this.metaEl);
    document.body.append(this.el);
  }

  private place(anchor: HTMLElement, isCharacter: boolean) {
    const r = anchor.getBoundingClientRect();
    const pad = 10;
    const w = isCharacter ? 176 : 186;
    const h = isCharacter ? 300 : 232;
    let left = r.right + pad;
    if (left + w > window.innerWidth - 8) left = r.left - w - pad;
    if (left < 8) left = Math.max(8, Math.min(window.innerWidth - w - 8, r.left));
    let top = r.top + (r.height - h) / 2;
    if (top + h > window.innerHeight - 8) top = window.innerHeight - h - 8;
    if (top < 8) top = 8;
    this.el.style.left = `${Math.round(left)}px`;
    this.el.style.top = `${Math.round(top)}px`;
  }

  private setImage(src: string | null, fallbackText = '暂无预览') {
    if (src) {
      this.img.onerror = () => {
        this.img.hidden = true;
        this.placeholder.textContent = fallbackText;
        this.placeholder.hidden = false;
      };
      this.img.src = src;
      this.img.hidden = false;
      this.placeholder.hidden = true;
    } else {
      this.img.hidden = true;
      this.img.removeAttribute('src');
      this.placeholder.textContent = fallbackText;
      this.placeholder.hidden = false;
    }
  }

  showCharacter(char: CharacterSummary, anchor: HTMLElement, bond?: number) {
    clearTimeout(this.timer);
    this.gen++;
    this.el.classList.add('is-character');
    this.titleEl.textContent = char.name;
    const parts = [char.school, char.club].filter(Boolean);
    if (bond !== undefined) {
      const rank = bondRankFromPats(bond);
      parts.push(`羁绊 Lv.${rank.level} (♥${bond})`);
    }
    this.metaEl.textContent = parts.join(' · ') || '来访学生';
    this.metaEl.hidden = !this.metaEl.textContent;
    this.setImage(char.thumbnail || null, '暂无立绘');
    this.place(anchor, true);
    this.el.hidden = false;
  }

  showFurniture(item: FurnitureCatalogItem, anchor: HTMLElement) {
    const parts: string[] = [];
    if (item.rarity) parts.push(item.rarity);
    if (item.comfort) parts.push(`舒适度 +${item.comfort}`);
    if (item.set?.name) parts.push(item.set.name);
    else if (item.subCategoryLabel) parts.push(item.subCategoryLabel);
    if (item.variants.length) {
      const names = [...new Set(item.variants.flatMap(v => v.participants.map(p => p.characterName.split(' · ')[0])))];
      parts.push('互动：' + names.slice(0, 3).join(' / ') + (names.length > 3 ? '…' : ''));
    }
    let ref: CafeRef | undefined;
    let key = 'furn:' + item.id;
    if (item.emptyVariants?.length) {
      ref = { empty: item.emptyVariants[0].id };
      key = 'empty:' + item.emptyVariants[0].id;
    } else if (item.variants.length) {
      const p = item.variants[0].participants[0];
      if (p) {
        ref = { actor: p.characterId, interaction: p.furnitureId };
        key = `inter:${p.characterId}:${p.furnitureId}`;
      }
    }
    this.showAsset({ key, title: item.name, meta: parts.join(' · '), ref }, anchor);
  }

  showAsset(opts: { key: string; title: string; meta?: string; ref?: CafeRef }, anchor: HTMLElement) {
    clearTimeout(this.timer);
    const token = ++this.gen;
    this.el.classList.remove('is-character');
    this.titleEl.textContent = opts.title;
    this.metaEl.textContent = opts.meta || '';
    this.metaEl.hidden = !this.metaEl.textContent;
    this.place(anchor, false);
    this.el.hidden = false;

    const cached = this.cache.get(opts.key);
    if (cached) {
      this.cache.delete(opts.key);
      this.cache.set(opts.key, cached);
      this.setImage(cached);
      return;
    }

    if (!opts.ref) {
      this.setImage(null, '暂无预览');
      return;
    }

    const ref = opts.ref;
    this.setImage(null, '生成预览…');
    this.timer = window.setTimeout(() => {
      if (this.gen !== token) return;
      this.renderQueue = this.renderQueue.then(() => this.renderAsset(opts.key, ref, token)).catch(() => {});
    }, 100);
  }

  private ensureRenderer() {
    if (this.renderer) return this.renderer;
    const canvas = document.createElement('canvas');
    canvas.width = PREVIEW_W;
    canvas.height = PREVIEW_H;
    this.renderer = new T.WebGLRenderer({
      canvas,
      alpha: true,
      antialias: true,
      stencil: true,
      preserveDrawingBuffer: true,
      powerPreference: 'low-power',
    });
    this.renderer.setClearColor(0, 0);
    this.renderer.setPixelRatio(1);
    this.renderer.setSize(PREVIEW_W, PREVIEW_H, false);
    return this.renderer;
  }

  private async renderAsset(cacheKey: string, ref: CafeRef, token: number) {
    if (this.cache.has(cacheKey)) {
      if (this.gen === token) this.setImage(this.cache.get(cacheKey)!);
      return;
    }
    if (this.gen !== token) return;
    let view: SceneView | undefined;
    try {
      const payload = await this.fetchAsset(ref);
      if (this.gen !== token) return;
      const baseSettings = this.getSettings();
      const s: Settings = {
        ...baseSettings,
        character: payload.character.id,
        size: PREVIEW_W,
        viewportManual: false,
        soundEnabled: false,
        yaw: 0,
        pitch: 0,
        roll: 0,
      };
      view = await SceneView.create(payload, s);
      if (this.gen !== token) return;
      view.resize(PREVIEW_W, PREVIEW_W);
      view.update(0, s, { x: 0, y: 0 }, 0, false);
      const renderer = this.ensureRenderer();
      renderer.clear();
      view.render(renderer);
      const dataUrl = renderer.domElement.toDataURL('image/png');
      if (this.cache.size >= MAX_CACHE) {
        const oldest = this.cache.keys().next().value;
        if (oldest) this.cache.delete(oldest);
      }
      this.cache.set(cacheKey, dataUrl);
      if (this.gen === token) this.setImage(dataUrl);
    } catch {
      if (this.gen === token) this.setImage(null, '预览不可用');
    } finally {
      view?.dispose();
    }
  }

  hide() {
    clearTimeout(this.timer);
    this.gen++;
    this.el.hidden = true;
  }

  releaseGpu() {
    this.hide();
    if (this.renderer) {
      this.renderer.dispose();
      this.renderer.forceContextLoss();
      this.renderer = undefined;
    }
  }
}
