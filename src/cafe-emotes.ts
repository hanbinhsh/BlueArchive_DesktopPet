import * as T from 'three';

export type CafeEmoteKind =
  | 'heart'
  | 'note'
  | 'sparkle'
  | 'exclamation'
  | 'question'
  | 'dots'
  | 'sweat'
  | 'sleep'
  | 'chat'
  | 'happy';

const emoteCache = new Map<CafeEmoteKind, T.CanvasTexture>();

function drawBubbleFrame(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
  accent: 'blue' | 'pink' | 'gold',
) {
  const cx = x + w / 2;
  ctx.save();
  ctx.shadowColor = 'rgba(20, 42, 72, 0.24)';
  ctx.shadowBlur = 10;
  ctx.shadowOffsetY = 4;
  ctx.fillStyle = accent === 'pink' ? '#fff5f9' : accent === 'gold' ? '#fffbeb' : '#ffffff';
  ctx.strokeStyle = accent === 'pink' ? '#f46ca0' : accent === 'gold' ? '#f59e0b' : '#4fa8db';
  ctx.lineWidth = 6;
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.lineTo(x + w - r, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + r);
  ctx.lineTo(x + w, y + h - r);
  ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  ctx.lineTo(cx + 15, y + h);
  ctx.lineTo(cx, y + h + 22);
  ctx.lineTo(cx - 15, y + h);
  ctx.lineTo(x + r, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - r);
  ctx.lineTo(x, y + r);
  ctx.quadraticCurveTo(x, y, x + r, y);
  ctx.closePath();
  ctx.fill();
  ctx.restore();
  ctx.stroke();
}

function drawHeartShape(ctx: CanvasRenderingContext2D, cx: number, cy: number, s: number, color: string) {
  ctx.save();
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.moveTo(cx, cy + s * 0.72);
  ctx.bezierCurveTo(cx - s * 1.1, cy + s * 0.08, cx - s * 1.0, cy - s * 0.82, cx - s * 0.42, cy - s * 0.82);
  ctx.bezierCurveTo(cx - s * 0.12, cy - s * 0.82, cx, cy - s * 0.52, cx, cy - s * 0.36);
  ctx.bezierCurveTo(cx, cy - s * 0.52, cx + s * 0.12, cy - s * 0.82, cx + s * 0.42, cy - s * 0.82);
  ctx.bezierCurveTo(cx + s * 1.0, cy - s * 0.82, cx + s * 1.1, cy + s * 0.08, cx, cy + s * 0.72);
  ctx.closePath();
  ctx.fill();
  ctx.restore();
}

function drawFourPointStar(ctx: CanvasRenderingContext2D, cx: number, cy: number, r: number, color: string) {
  ctx.save();
  ctx.fillStyle = color;
  ctx.beginPath();
  for (let i = 0; i < 8; i++) {
    const a = (i * Math.PI) / 4;
    const rad = i % 2 === 0 ? r : r * 0.34;
    const px = cx + Math.cos(a) * rad;
    const py = cy + Math.sin(a) * rad;
    if (i === 0) ctx.moveTo(px, py);
    else ctx.lineTo(px, py);
  }
  ctx.closePath();
  ctx.fill();
  ctx.restore();
}

function renderEmoteCanvas(kind: CafeEmoteKind): HTMLCanvasElement {
  const canvas = document.createElement('canvas');
  canvas.width = 192;
  canvas.height = 176;
  const ctx = canvas.getContext('2d')!;
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  const accent: 'blue' | 'pink' | 'gold' =
    kind === 'heart' || kind === 'happy'
      ? 'pink'
      : kind === 'sparkle' || kind === 'exclamation'
        ? 'gold'
        : 'blue';

  drawBubbleFrame(ctx, 20, 14, 152, 118, 34, accent);

  const cx = 96;
  const cy = 73;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  switch (kind) {
    case 'heart': {
      drawHeartShape(ctx, cx, cy + 4, 34, '#ff5c93');
      // Soft glossy highlight
      ctx.fillStyle = 'rgba(255,255,255,0.55)';
      ctx.beginPath();
      ctx.ellipse(cx - 13, cy - 11, 7, 4, -0.5, 0, Math.PI * 2);
      ctx.fill();
      break;
    }
    case 'note': {
      ctx.strokeStyle = '#2ea3e6';
      ctx.fillStyle = '#2ea3e6';
      ctx.lineWidth = 8;
      // Double eighth note (♪♫)
      ctx.beginPath();
      ctx.moveTo(cx - 14, cy + 20);
      ctx.lineTo(cx - 14, cy - 22);
      ctx.lineTo(cx + 22, cy - 30);
      ctx.lineTo(cx + 22, cy + 12);
      ctx.stroke();
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.moveTo(cx - 14, cy - 10);
      ctx.lineTo(cx + 22, cy - 18);
      ctx.stroke();
      ctx.beginPath();
      ctx.ellipse(cx - 22, cy + 21, 12, 9, -0.35, 0, Math.PI * 2);
      ctx.fill();
      ctx.beginPath();
      ctx.ellipse(cx + 14, cy + 13, 12, 9, -0.35, 0, Math.PI * 2);
      ctx.fill();
      break;
    }
    case 'sparkle': {
      drawFourPointStar(ctx, cx - 6, cy, 34, '#f59e0b');
      drawFourPointStar(ctx, cx + 26, cy - 22, 15, '#fbbf24');
      drawFourPointStar(ctx, cx + 24, cy + 22, 11, '#fcd34d');
      break;
    }
    case 'exclamation': {
      ctx.fillStyle = '#f97316';
      // Tapered bold '!'
      ctx.beginPath();
      ctx.moveTo(cx - 10, cy - 34);
      ctx.lineTo(cx + 10, cy - 34);
      ctx.lineTo(cx + 6, cy + 10);
      ctx.lineTo(cx - 6, cy + 10);
      ctx.closePath();
      ctx.fill();
      ctx.beginPath();
      ctx.arc(cx, cy + 26, 9, 0, Math.PI * 2);
      ctx.fill();
      break;
    }
    case 'question': {
      ctx.strokeStyle = '#2596dc';
      ctx.lineWidth = 11;
      ctx.beginPath();
      ctx.arc(cx, cy - 16, 17, Math.PI * 1.05, Math.PI * 0.22);
      ctx.quadraticCurveTo(cx + 10, cy + 4, cx, cy + 11);
      ctx.stroke();
      ctx.fillStyle = '#2596dc';
      ctx.beginPath();
      ctx.arc(cx, cy + 27, 8, 0, Math.PI * 2);
      ctx.fill();
      break;
    }
    case 'dots': {
      ctx.fillStyle = '#47769c';
      for (const dx of [-28, 0, 28]) {
        ctx.beginPath();
        ctx.arc(cx + dx, cy, 9.5, 0, Math.PI * 2);
        ctx.fill();
      }
      break;
    }
    case 'sweat': {
      ctx.fillStyle = '#38bdf8';
      ctx.beginPath();
      ctx.moveTo(cx, cy - 36);
      ctx.bezierCurveTo(cx + 28, cy - 2, cx + 28, cy + 32, cx, cy + 32);
      ctx.bezierCurveTo(cx - 28, cy + 32, cx - 28, cy - 2, cx, cy - 36);
      ctx.closePath();
      ctx.fill();
      ctx.fillStyle = 'rgba(255,255,255,0.7)';
      ctx.beginPath();
      ctx.ellipse(cx - 8, cy + 8, 5, 10, -0.25, 0, Math.PI * 2);
      ctx.fill();
      break;
    }
    case 'sleep': {
      ctx.fillStyle = '#6366f1';
      ctx.font = '800 42px "Segoe UI", sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText('Z', cx - 18, cy + 10);
      ctx.font = '800 30px "Segoe UI", sans-serif';
      ctx.fillStyle = '#818cf8';
      ctx.fillText('z', cx + 10, cy - 4);
      ctx.font = '800 22px "Segoe UI", sans-serif';
      ctx.fillStyle = '#a5b4fc';
      ctx.fillText('z', cx + 28, cy - 20);
      break;
    }
    case 'chat': {
      // Three lively conversation bars + tiny heart accent
      ctx.fillStyle = '#3898d8';
      ctx.beginPath();
      ctx.roundRect(cx - 32, cy - 20, 44, 11, 5.5);
      ctx.roundRect(cx - 32, cy - 2, 62, 11, 5.5);
      ctx.roundRect(cx - 32, cy + 16, 36, 11, 5.5);
      ctx.fill();
      drawHeartShape(ctx, cx + 24, cy - 14, 11, '#ff6ea1');
      break;
    }
    case 'happy': {
      // Joyful curved eyes + rosy cheeks
      ctx.strokeStyle = '#e04f82';
      ctx.lineWidth = 7.5;
      ctx.beginPath();
      ctx.arc(cx - 20, cy + 2, 12, Math.PI * 1.15, Math.PI * 1.85);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(cx + 20, cy + 2, 12, Math.PI * 1.15, Math.PI * 1.85);
      ctx.stroke();
      ctx.fillStyle = 'rgba(255, 118, 165, 0.55)';
      ctx.beginPath();
      ctx.ellipse(cx - 28, cy + 14, 9, 5.5, 0, 0, Math.PI * 2);
      ctx.ellipse(cx + 28, cy + 14, 9, 5.5, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = '#e04f82';
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.arc(cx, cy + 12, 9, Math.PI * 0.15, Math.PI * 0.85);
      ctx.stroke();
      break;
    }
  }

  return canvas;
}

export function getCafeEmoteTexture(kind: CafeEmoteKind): T.CanvasTexture {
  let tex = emoteCache.get(kind);
  if (!tex) {
    tex = new T.CanvasTexture(renderEmoteCanvas(kind));
    tex.colorSpace = T.SRGBColorSpace;
    tex.needsUpdate = true;
    emoteCache.set(kind, tex);
  }
  return tex;
}

export function drawSpeechBubbleTexture(text: string, accent: 'blue' | 'pink' | 'gold' = 'blue'): T.CanvasTexture {
  const font = '600 30px "Microsoft YaHei", "Segoe UI", sans-serif';
  const probe = document.createElement('canvas').getContext('2d')!;
  probe.font = font;

  // Wrap cleanly onto 2 lines when text is long so glyphs NEVER get horizontally squished!
  const maxLinePx = 440;
  const lines: string[] = [];
  if (probe.measureText(text).width <= maxLinePx) {
    lines.push(text);
  } else {
    let cur = '';
    for (const ch of text) {
      if (cur && probe.measureText(cur + ch).width > maxLinePx) {
        lines.push(cur);
        cur = ch;
      } else {
        cur += ch;
      }
    }
    if (cur) lines.push(cur);
    if (lines.length > 2) {
      lines[1] = lines.slice(1).join('');
      lines.length = 2;
    }
  }

  const maxMeasured = Math.max(...lines.map(l => probe.measureText(l).width));
  const padX = 32;
  const boxW = Math.max(180, Math.ceil(maxMeasured + padX * 2));
  const lineH = 38;
  const boxH = lines.length > 1 ? 30 + lineH * lines.length : 80;

  const canvas = document.createElement('canvas');
  canvas.width = boxW + 24;
  canvas.height = boxH + 54;
  const ctx = canvas.getContext('2d')!;
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  const x = 12;
  const y = 14;
  drawBubbleFrame(ctx, x, y, boxW, boxH, 24, accent);

  ctx.font = font;
  ctx.fillStyle = accent === 'pink' ? '#b8255f' : accent === 'gold' ? '#9a5b00' : '#1f364d';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  if (lines.length === 1) {
    ctx.fillText(lines[0], canvas.width / 2, y + boxH / 2 + 1);
  } else {
    const startY = y + boxH / 2 - (lineH * (lines.length - 1)) / 2 + 1;
    lines.forEach((ln, idx) => ctx.fillText(ln, canvas.width / 2, startY + idx * lineH));
  }

  const tex = new T.CanvasTexture(canvas);
  tex.colorSpace = T.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}
