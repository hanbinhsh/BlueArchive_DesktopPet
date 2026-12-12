import * as THREE from 'three';
import type { CafeTimeMode, Settings } from './shared';

export interface BaLightUniforms {
  uBaLightEnabled: { value: number };
  uBaLightDir: { value: THREE.Vector3 };
  uBaLitTint: { value: THREE.Vector3 };
  uBaShadowTint: { value: THREE.Vector3 };
}

export const DEFAULT_LIGHT_AZIMUTH = 24;
export const DEFAULT_LIGHT_ELEVATION = 59;
export const DEFAULT_SHADOW_OPACITY = 24;

export type CafePeriod = 'morning' | 'day' | 'evening' | 'night';

export interface CafeDaylightState {
  period: CafePeriod;
  label: string;
  virtualHour: number;
  azimuth: number;
  elevation: number;
  shadowOpacity: number;
  shadowColor: number;
  litTint: [number, number, number];
  shadowTint: [number, number, number];
  bgTint: [number, number, number];
}

interface TimeKeyframe {
  hour: number;
  azimuth: number;
  elevation: number;
  shadowColor: [number, number, number];
  litTint: [number, number, number];
  shadowTint: [number, number, number];
  bgTint: [number, number, number];
}

const KEYFRAMES: TimeKeyframe[] = [
  // 00:00 Night (cozy indigo moonlit cafe, cool-blue depth)
  { hour: 0, azimuth: 12, elevation: 72, shadowColor: [24, 38, 76], litTint: [0.76, 0.82, 0.99], shadowTint: [0.56, 0.63, 0.86], bgTint: [0.30, 0.38, 0.62] },
  // 04:30 Pre-Dawn
  { hour: 4.5, azimuth: -18, elevation: 54, shadowColor: [38, 48, 92], litTint: [0.84, 0.86, 1.00], shadowTint: [0.64, 0.69, 0.90], bgTint: [0.46, 0.50, 0.74] },
  // 06:30 Morning (fresh rose-peach sunrise from left-front)
  { hour: 6.5, azimuth: -30, elevation: 34, shadowColor: [75, 86, 138], litTint: [1.10, 0.97, 0.90], shadowTint: [0.80, 0.83, 0.96], bgTint: [1.06, 0.89, 0.82] },
  // 09:30 Day start (classic bright BA cafe)
  { hour: 9.5, azimuth: 18, elevation: 56, shadowColor: [59, 88, 136], litTint: [1.03, 1.02, 1.00], shadowTint: [0.85, 0.88, 0.96], bgTint: [1.00, 1.00, 1.00] },
  // 12:30 Midday (official BA canonical)
  { hour: 12.5, azimuth: 24, elevation: 59, shadowColor: [59, 88, 136], litTint: [1.03, 1.02, 1.00], shadowTint: [0.85, 0.88, 0.96], bgTint: [1.00, 1.00, 1.00] },
  // 15:30 Late Afternoon (warming sunlight)
  { hour: 15.5, azimuth: 44, elevation: 46, shadowColor: [68, 78, 128], litTint: [1.07, 0.97, 0.88], shadowTint: [0.81, 0.82, 0.95], bgTint: [1.04, 0.91, 0.82] },
  // 17:45 Evening / Golden Hour (rich sunset amber + lavender-blue shade)
  { hour: 17.75, azimuth: 68, elevation: 28, shadowColor: [82, 58, 112], litTint: [1.15, 0.86, 0.66], shadowTint: [0.73, 0.69, 0.92], bgTint: [1.08, 0.70, 0.52] },
  // 19:45 Twilight -> Night
  { hour: 19.75, azimuth: 20, elevation: 68, shadowColor: [30, 44, 86], litTint: [0.80, 0.84, 0.99], shadowTint: [0.60, 0.65, 0.88], bgTint: [0.38, 0.44, 0.68] },
  // 24:00 Wrap back to 00:00
  { hour: 24, azimuth: 12, elevation: 72, shadowColor: [24, 38, 76], litTint: [0.76, 0.82, 0.99], shadowTint: [0.56, 0.63, 0.86], bgTint: [0.30, 0.38, 0.62] },
];

const PERIOD_HOURS: Record<CafePeriod, number> = {
  morning: 6.5,
  day: 12.5,
  evening: 17.75,
  night: 22.0,
};

export const CAFE_PERIOD_LABELS: Record<CafePeriod, string> = {
  morning: '清晨',
  day: '白天',
  evening: '黄昏',
  night: '夜晚',
};

export function cafePeriodFromHour(hour: number): CafePeriod {
  const h = ((hour % 24) + 24) % 24;
  if (h >= 5 && h < 9) return 'morning';
  if (h >= 9 && h < 16) return 'day';
  if (h >= 16 && h < 19.5) return 'evening';
  return 'night';
}

function lerp3(a: [number, number, number], b: [number, number, number], t: number): [number, number, number] {
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
}

export function sampleDaylightAtHour(hour: number, shadowOpacityPct = DEFAULT_SHADOW_OPACITY): CafeDaylightState {
  const h = ((hour % 24) + 24) % 24;
  let a = KEYFRAMES[0];
  let b = KEYFRAMES[KEYFRAMES.length - 1];
  for (let i = 0; i < KEYFRAMES.length - 1; i++) {
    if (h >= KEYFRAMES[i].hour && h <= KEYFRAMES[i + 1].hour) {
      a = KEYFRAMES[i];
      b = KEYFRAMES[i + 1];
      break;
    }
  }
  const span = Math.max(0.001, b.hour - a.hour);
  const rawT = Math.max(0, Math.min(1, (h - a.hour) / span));
  const t = rawT * rawT * (3 - 2 * rawT); // smoothstep
  const sc = lerp3(a.shadowColor, b.shadowColor, t);
  const shadowColor = ((Math.round(sc[0]) & 255) << 16) | ((Math.round(sc[1]) & 255) << 8) | (Math.round(sc[2]) & 255);
  const period = cafePeriodFromHour(h);
  return {
    period,
    label: CAFE_PERIOD_LABELS[period],
    virtualHour: h,
    azimuth: Math.round(a.azimuth + (b.azimuth - a.azimuth) * t),
    elevation: Math.round(a.elevation + (b.elevation - a.elevation) * t),
    shadowOpacity: Math.max(0.05, Math.min(0.6, shadowOpacityPct / 100)),
    shadowColor,
    litTint: lerp3(a.litTint, b.litTint, t),
    shadowTint: lerp3(a.shadowTint, b.shadowTint, t),
    bgTint: lerp3(a.bgTint, b.bgTint, t),
  };
}

const CYCLE_DURATION_MS: Partial<Record<CafeTimeMode, number>> = {
  'cycle-1h': 60 * 60 * 1000,
  'cycle-20m': 20 * 60 * 1000,
  'cycle-2m': 2 * 60 * 1000,
};

export function formatVirtualClock(virtualHour: number): string {
  const hNorm = ((virtualHour % 24) + 24) % 24;
  const totalMin = Math.floor(hNorm * 60);
  const hh = Math.floor(totalMin / 60) % 24;
  const mm = totalMin % 60;
  return `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`;
}

export function resolveCafeDaylight(
  s: Pick<Settings, 'cafeTimeMode' | 'lightAzimuth' | 'lightElevation' | 'shadowOpacity'> &
    Partial<Pick<Settings, 'cafeLightColor' | 'cafeCycleMinutes'>>,
  now = new Date(),
): CafeDaylightState {
  const mode: CafeTimeMode = s.cafeTimeMode || 'auto';
  const op = s.shadowOpacity ?? DEFAULT_SHADOW_OPACITY;
  const useColor = s.cafeLightColor !== false;
  const neutralTint = (st: CafeDaylightState): CafeDaylightState =>
    useColor
      ? st
      : {
          ...st,
          shadowColor: 0x3b5888,
          litTint: [1.03, 1.02, 1.00],
          shadowTint: [0.85, 0.88, 0.96],
          bgTint: [1.0, 1.0, 1.0],
        };
  if (mode === 'off') {
    return {
      period: 'day',
      label: '已关闭',
      virtualHour: 12.5,
      azimuth: DEFAULT_LIGHT_AZIMUTH,
      elevation: DEFAULT_LIGHT_ELEVATION,
      shadowOpacity: Math.max(0.05, Math.min(0.6, op / 100)),
      shadowColor: 0x3b5888,
      litTint: [1.03, 1.02, 1.00],
      shadowTint: [0.85, 0.88, 0.96],
      bgTint: [1.0, 1.0, 1.0],
    };
  }
  if (mode === 'manual') {
    return {
      period: 'day',
      label: '自定义',
      virtualHour: 12.5,
      azimuth: s.lightAzimuth ?? DEFAULT_LIGHT_AZIMUTH,
      elevation: s.lightElevation ?? DEFAULT_LIGHT_ELEVATION,
      shadowOpacity: Math.max(0.05, Math.min(0.6, op / 100)),
      shadowColor: 0x3b5888,
      litTint: [1.03, 1.02, 1.00],
      shadowTint: [0.85, 0.88, 0.96],
      bgTint: [1.0, 1.0, 1.0],
    };
  }
  const customMin = Math.max(1, Math.min(1440, Number.isFinite(s.cafeCycleMinutes) ? s.cafeCycleMinutes! : 20));
  const cycleMs = mode === 'cycle-custom' ? customMin * 60 * 1000 : CYCLE_DURATION_MS[mode];
  const hour = cycleMs
    ? (((now.getTime() % cycleMs) + cycleMs) % cycleMs) / cycleMs * 24
    : mode === 'auto'
      ? now.getHours() + now.getMinutes() / 60 + now.getSeconds() / 3600
      : PERIOD_HOURS[mode as CafePeriod];
  return neutralTint(sampleDaylightAtHour(hour, op));
}

export function lightDirectionFromAngles(
  azimuthDeg = DEFAULT_LIGHT_AZIMUTH,
  elevationDeg = DEFAULT_LIGHT_ELEVATION,
  out = new THREE.Vector3(),
): THREE.Vector3 {
  const az = THREE.MathUtils.degToRad(Number.isFinite(azimuthDeg) ? azimuthDeg : DEFAULT_LIGHT_AZIMUTH);
  const el = THREE.MathUtils.degToRad(
    Math.max(10, Math.min(89, Number.isFinite(elevationDeg) ? elevationDeg : DEFAULT_LIGHT_ELEVATION)),
  );
  const c = Math.cos(el);
  return out.set(Math.sin(az) * c, Math.sin(el), Math.cos(az) * c).normalize();
}

export const BA_SUN_DIRECTION = lightDirectionFromAngles(DEFAULT_LIGHT_AZIMUTH, DEFAULT_LIGHT_ELEVATION);

export function createBaLightUniforms(
  enabled = true,
  azimuthDeg = DEFAULT_LIGHT_AZIMUTH,
  elevationDeg = DEFAULT_LIGHT_ELEVATION,
): BaLightUniforms {
  return {
    uBaLightEnabled: { value: enabled ? 1 : 0 },
    uBaLightDir: { value: lightDirectionFromAngles(azimuthDeg, elevationDeg) },
    uBaLitTint: { value: new THREE.Vector3(1.03, 1.02, 1.0) },
    uBaShadowTint: { value: new THREE.Vector3(0.85, 0.88, 0.96) },
  };
}

const FACE_MAT_RE = /(?:^|[_-])(face|eye|eyes|mouth|brow|eyebrow|cheek|blush|expression)(?:$|[_-])/i;
const HALO_NAME_RE = /halo/i;

export function isFaceMaterialName(name: string): boolean {
  return FACE_MAT_RE.test(name || '');
}

export function isHaloName(name: string): boolean {
  return HALO_NAME_RE.test(name || '');
}

export function isHaloObject(obj: THREE.Object3D | null): boolean {
  for (let n: THREE.Object3D | null = obj; n; n = n.parent) {
    if (isHaloName(n.name)) return true;
  }
  return false;
}

export type FieldLightingPreset = 'night' | 'dim' | 'evening' | 'day';

export interface BaLightOverride {
  azimuth: number;
  elevation: number;
  litTint: [number, number, number];
  shadowTint: [number, number, number];
  shadowColor: number;
}

export function resolveFieldLightingOverride(preset?: FieldLightingPreset): BaLightOverride | undefined {
  if (preset === 'night') {
    return {
      azimuth: 12,
      elevation: 68,
      litTint: [0.64, 0.72, 0.94],
      shadowTint: [0.44, 0.52, 0.78],
      shadowColor: 0x162246,
    };
  }
  if (preset === 'dim') {
    return {
      azimuth: 18,
      elevation: 64,
      litTint: [0.78, 0.83, 0.95],
      shadowTint: [0.58, 0.64, 0.82],
      shadowColor: 0x223055,
    };
  }
  if (preset === 'evening') {
    return {
      azimuth: 64,
      elevation: 30,
      litTint: [1.08, 0.84, 0.68],
      shadowTint: [0.70, 0.66, 0.88],
      shadowColor: 0x4c386a,
    };
  }
  return undefined;
}

export function isEligibleForBaToon(material: THREE.Material): material is THREE.MeshBasicMaterial {
  if (!(material instanceof THREE.MeshBasicMaterial)) return false;
  if (isHaloName(material.name)) return false;
  const ud = material.userData || {};
  if (
    ud.BA_toonLit ||
    ud.BA_smokeFx ||
    ud.BA_waterFx ||
    ud.BA_poolWater ||
    ud.BA_harborWater ||
    ud.BA_cafeParticle ||
    ud.BA_cafeTrail ||
    ud.BA_colourMat ||
    ud.BA_colourMaterial ||
    ud.BA_terrorMaterial ||
    ud.BA_liquidReceiver ||
    ud.BA_mirrorSurface ||
    ud.BA_fieldOutline ||
    ud.BA_fieldBackdrop ||
    ud.BA_fieldEmissive ||
    ud.BA_fieldLightmap ||
    ud.BA_additive ||
    ud.BA_maskedFx ||
    ud.BA_stencil?.mode === 'mask'
  ) {
    return false;
  }
  // The original transparent hair pass shades the blended fringe. Leaving
  // it unlit makes the edge of the overlay visible against the opaque hair.
  if (material.transparent && !material.alphaTest && ud.BA_sourceShader !== 'MX/C-Hair-Transparent') return false;
  return true;
}

export function attachBaToonLighting(
  material: THREE.Material,
  opts: { isCharacter: boolean; isFace?: boolean },
  shared: BaLightUniforms,
): boolean {
  if (!isEligibleForBaToon(material)) return false;
  const isFace = opts.isFace ?? (opts.isCharacter && isFaceMaterialName(material.name));
  const faceFactor = isFace ? 1.0 : opts.isCharacter ? 0.0 : 0.25;
  const rimStrength = isFace ? 0.02 : opts.isCharacter ? 0.09 : 0.02;
  const key = `BA-toon-v3-${opts.isCharacter ? (isFace ? 'face' : 'char') : 'furn'}`;

  material.userData.BA_toonLit = true;
  material.onBeforeCompile = (shader) => {
    shader.uniforms.uBaLightEnabled = shared.uBaLightEnabled;
    shader.uniforms.uBaLightDir = shared.uBaLightDir;
    shader.uniforms.uBaLitTint = shared.uBaLitTint;
    shader.uniforms.uBaShadowTint = shared.uBaShadowTint;
    shader.uniforms.uBaFaceFactor = { value: faceFactor };
    shader.uniforms.uBaRimStrength = { value: rimStrength };

    shader.vertexShader =
      'varying vec3 vBaViewNormal;\n' +
      shader.vertexShader.replace(
        '#include <begin_vertex>',
        `#include <begin_vertex>
#if defined( USE_ENVMAP ) || defined( USE_SKINNING )
  vec3 baVN = transformedNormal;
#else
  vec3 baN = normal;
  #ifdef USE_INSTANCING
    baN = mat3( instanceMatrix ) * baN;
  #endif
  vec3 baVN = normalMatrix * baN;
#endif
float baVNLen = length( baVN );
vBaViewNormal = baVNLen > 1e-4 ? baVN / baVNLen : vec3( 0.0 );`,
      );

    shader.fragmentShader =
      `varying vec3 vBaViewNormal;
uniform float uBaLightEnabled;
uniform vec3 uBaLightDir;
uniform vec3 uBaLitTint;
uniform vec3 uBaShadowTint;
uniform float uBaFaceFactor;
uniform float uBaRimStrength;
` +
      shader.fragmentShader.replace(
        '#include <alphatest_fragment>',
        `#include <alphatest_fragment>
float baNLen = length( vBaViewNormal );
if ( uBaLightEnabled > 0.5 && baNLen > 0.5 ) {
  vec3 baN = ( gl_FrontFacing ? vBaViewNormal : -vBaViewNormal ) / baNLen;
  vec3 baL = normalize( ( viewMatrix * vec4( uBaLightDir, 0.0 ) ).xyz );
  float baNdl = dot( baN, baL );
  float baRamp = smoothstep( -0.20, 0.22, baNdl );
  vec3 baShadow = mix( uBaShadowTint, vec3( 0.95, 0.96, 0.99 ), uBaFaceFactor );
  vec3 baLit = mix( uBaLitTint, mix( vec3( 1.0 ), uBaLitTint, 0.45 ), uBaFaceFactor );
  float baFresnel = pow( 1.0 - max( 0.0, abs( baN.z ) ), 3.0 );
  float baRim = baFresnel * smoothstep( -0.05, 0.55, baNdl ) * uBaRimStrength;
  diffuseColor.rgb = diffuseColor.rgb * mix( baShadow, baLit, baRamp ) + uBaLitTint * baRim;
}`,
      );
  };
  material.customProgramCacheKey = () => key;
  material.needsUpdate = true;
  return true;
}

let contactShadowTex: THREE.CanvasTexture | undefined;

function getContactShadowTexture(): THREE.CanvasTexture | undefined {
  if (typeof document === 'undefined') return undefined;
  if (contactShadowTex) return contactShadowTex;
  const canvas = document.createElement('canvas');
  canvas.width = 64;
  canvas.height = 64;
  const ctx = canvas.getContext('2d');
  if (!ctx) return undefined;
  const g = ctx.createRadialGradient(32, 32, 3, 32, 32, 30);
  g.addColorStop(0, 'rgba(46, 74, 120, 0.34)');
  g.addColorStop(0.55, 'rgba(46, 74, 120, 0.18)');
  g.addColorStop(1, 'rgba(46, 74, 120, 0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 64, 64);
  contactShadowTex = new THREE.CanvasTexture(canvas);
  contactShadowTex.needsUpdate = true;
  return contactShadowTex;
}

export function createContactShadowMesh(radius = 0.28, opacity = 0.85): THREE.Mesh | undefined {
  const map = getContactShadowTexture();
  if (!map) return undefined;
  const geo = new THREE.CircleGeometry(radius, 24);
  geo.rotateX(-Math.PI / 2);
  const mat = new THREE.MeshBasicMaterial({
    map,
    transparent: true,
    opacity,
    depthWrite: false,
    polygonOffset: true,
    polygonOffsetFactor: -1,
    polygonOffsetUnits: -1,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.position.y = 0.005;
  mesh.renderOrder = 2;
  mesh.userData.BA_auxiliary = true;
  return mesh;
}

export function isShadowCasterMesh(mesh: THREE.Mesh): boolean {
  if (mesh.userData.BA_auxiliary || isHaloObject(mesh)) return false;
  const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
  return mats.some((m) => {
    if (isHaloName(m.name)) return false;
    const ud = m.userData || {};
    if (
      ud.BA_cafeParticle ||
      ud.BA_cafeTrail ||
      ud.BA_smokeFx ||
      ud.BA_waterFx ||
      ud.BA_poolWater ||
      ud.BA_harborWater ||
      ud.BA_stencil ||
      ud.BA_maskedFx ||
      ud.BA_mirrorSurface
    ) {
      return false;
    }
    return !m.transparent || m.alphaTest > 0;
  });
}
