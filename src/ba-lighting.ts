import * as THREE from 'three';

export interface BaLightUniforms {
  uBaLightEnabled: { value: number };
  uBaLightDir: { value: THREE.Vector3 };
}

// World-space sun direction matching CafeScene's directional shadow light (5, 20, 11).
// Positive X and Z ensures both left (+X) and right (+Z) cafe walls face the light and receive soft drop shadows.
export const BA_SUN_DIRECTION = new THREE.Vector3(5, 20, 11).normalize();

export function createBaLightUniforms(enabled = true): BaLightUniforms {
  return {
    uBaLightEnabled: { value: enabled ? 1 : 0 },
    uBaLightDir: { value: BA_SUN_DIRECTION.clone() },
  };
}

const FACE_MAT_RE = /(?:^|[_-])(face|eye|eyes|mouth|brow|eyebrow|cheek|blush|halo|expression)(?:$|[_-])/i;

export function isFaceMaterialName(name: string): boolean {
  return FACE_MAT_RE.test(name || '');
}

export function isEligibleForBaToon(material: THREE.Material): material is THREE.MeshBasicMaterial {
  if (!(material instanceof THREE.MeshBasicMaterial)) return false;
  const ud = material.userData || {};
  if (
    ud.BA_toonLit ||
    ud.BA_smokeFx ||
    ud.BA_waterFx ||
    ud.BA_poolWater ||
    ud.BA_cafeParticle ||
    ud.BA_cafeTrail ||
    ud.BA_colourMat ||
    ud.BA_liquidReceiver ||
    ud.BA_mirrorSurface ||
    ud.BA_maskedFx ||
    ud.BA_stencil?.mode === 'mask'
  ) {
    return false;
  }
  if (material.transparent && !material.alphaTest) return false;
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
  const key = `BA-toon-v1-${opts.isCharacter ? (isFace ? 'face' : 'char') : 'furn'}`;

  material.userData.BA_toonLit = true;
  material.onBeforeCompile = (shader) => {
    shader.uniforms.uBaLightEnabled = shared.uBaLightEnabled;
    shader.uniforms.uBaLightDir = shared.uBaLightDir;
    shader.uniforms.uBaFaceFactor = { value: faceFactor };
    shader.uniforms.uBaRimStrength = { value: rimStrength };

    shader.vertexShader =
      'varying vec3 vBaViewNormal;\n' +
      shader.vertexShader.replace(
        '#include <begin_vertex>',
        `#include <begin_vertex>
#if defined( USE_ENVMAP ) || defined( USE_SKINNING )
  vBaViewNormal = normalize( transformedNormal );
#else
  vec3 baN = normal;
  #ifdef USE_INSTANCING
    baN = mat3( instanceMatrix ) * baN;
  #endif
  vBaViewNormal = normalize( normalMatrix * baN );
#endif`,
      );

    shader.fragmentShader =
      `varying vec3 vBaViewNormal;
uniform float uBaLightEnabled;
uniform vec3 uBaLightDir;
uniform float uBaFaceFactor;
uniform float uBaRimStrength;
` +
      shader.fragmentShader.replace(
        '#include <alphatest_fragment>',
        `#include <alphatest_fragment>
if ( uBaLightEnabled > 0.5 ) {
  vec3 baN = normalize( gl_FrontFacing ? vBaViewNormal : -vBaViewNormal );
  vec3 baL = normalize( ( viewMatrix * vec4( uBaLightDir, 0.0 ) ).xyz );
  float baNdl = dot( baN, baL );
  float baRamp = smoothstep( -0.20, 0.22, baNdl );
  vec3 baShadowTint = mix( vec3( 0.85, 0.88, 0.96 ), vec3( 0.95, 0.96, 0.99 ), uBaFaceFactor );
  vec3 baLitTint = vec3( 1.03, 1.02, 1.00 );
  float baFresnel = pow( 1.0 - max( 0.0, abs( baN.z ) ), 3.0 );
  float baRim = baFresnel * smoothstep( -0.05, 0.55, baNdl ) * uBaRimStrength;
  diffuseColor.rgb = diffuseColor.rgb * mix( baShadowTint, baLitTint, baRamp ) + vec3( 0.95, 0.98, 1.0 ) * baRim;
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
  if (mesh.userData.BA_auxiliary) return false;
  const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
  return mats.some((m) => {
    const ud = m.userData || {};
    if (
      ud.BA_cafeParticle ||
      ud.BA_cafeTrail ||
      ud.BA_smokeFx ||
      ud.BA_waterFx ||
      ud.BA_poolWater ||
      ud.BA_stencil ||
      ud.BA_maskedFx ||
      ud.BA_mirrorSurface
    ) {
      return false;
    }
    return !m.transparent || m.alphaTest > 0;
  });
}
