import * as THREE from 'three';

type TextureSlot = { index: number; st: number[] };
type ColourMaterial = {
  lite: boolean;
  maskTexture: TextureSlot;
  patternATexture: TextureSlot;
  patternBTexture: TextureSlot;
  rim: number[];
  glow: number[];
  view: number[];
  shadow: number[];
  tint: number[];
  warp: number;
};
type TerrorMaterial = { maskTexture: TextureSlot; noiseTexture?: TextureSlot; glow: number[]; fx: number[]; speed: number };

export async function attachColourMaterial(material: THREE.MeshBasicMaterial, parser: { getDependency(type: 'texture', index: number): Promise<THREE.Texture> }, textures: Set<THREE.Texture>) {
  const source = material.userData.BA_colourMaterial as ColourMaterial | undefined;
  const terror = material.userData.BA_terrorMaterial as TerrorMaterial | undefined;
  if ((!source && !terror) || !material.map) return;
  const texture = async (slot: TextureSlot, colorSpace: string) => {
    const map = (await parser.getDependency('texture', slot.index)).clone();
    map.colorSpace = colorSpace;
    map.needsUpdate = true;
    textures.add(map);
    return map;
  };
  const time = { value: 0 };
  const v4 = (v: number[]) => new THREE.Vector4().fromArray(v);
  if (terror) {
    const [mask, noise] = await Promise.all([texture(terror.maskTexture, THREE.NoColorSpace), terror.noiseTexture&&texture(terror.noiseTexture, THREE.NoColorSpace)]);
    material.onBeforeCompile = shader => {
      Object.assign(shader.uniforms, {
        terrorTime: time, terrorSpeed: { value: terror.speed }, terrorMask: { value: mask }, terrorNoise: { value: noise },
        terrorNoiseST: { value: v4(terror.noiseTexture?.st||[1,1,0,0]) }, terrorGlow: { value: v4(terror.glow) }, terrorTint: { value: v4(terror.fx) },
      });
      shader.fragmentShader = `uniform float terrorTime, terrorSpeed;
        uniform sampler2D terrorMask, terrorNoise;
        uniform vec4 terrorNoiseST, terrorGlow, terrorTint;
        ${shader.fragmentShader}`.replace('#include <map_fragment>', `#include <map_fragment>
          vec3 masks = texture2D(terrorMask, vMapUv).rgb;
          diffuseColor.rgb += masks.b * terrorGlow.rgb * terrorGlow.a;
          ${noise?`vec2 flow = vMapUv * terrorNoiseST.xy + terrorNoiseST.zw + vec2(0., terrorTime * terrorSpeed);
            diffuseColor.rgb += masks.r * terrorTint.rgb * terrorTint.a * texture2D(terrorNoise, flow).r * .5;`:''}`);
    };
    material.customProgramCacheKey = () => noise?'BA:C-Terror:Noise':'BA:C-Terror:Glow';
    return (seconds: number) => { time.value = seconds; };
  }
  if (!source) return;
  const [mask, patternA, patternB] = await Promise.all([
    texture(source.maskTexture, THREE.NoColorSpace), texture(source.patternATexture, THREE.SRGBColorSpace), texture(source.patternBTexture, THREE.SRGBColorSpace),
  ]);
  material.onBeforeCompile = shader => {
    Object.assign(shader.uniforms, {
      colourTime: time, colourMask: { value: mask }, patternA: { value: patternA }, patternB: { value: patternB },
      patternAST: { value: v4(source.patternATexture.st) }, patternBST: { value: v4(source.patternBTexture.st) },
      colourRim: { value: v4(source.rim) }, colourGlow: { value: v4(source.glow) }, colourView: { value: v4(source.view) },
      colourShadow: { value: v4(source.shadow) }, colourTint: { value: v4(source.tint) }, patternWarp: { value: source.warp },
    });
    shader.vertexShader = `varying vec2 colourScreen; varying vec3 colourNormal; varying vec3 colourViewPos;\n${shader.vertexShader}`
      .replace('#include <project_vertex>', `#include <project_vertex>
        vec4 colourOrigin=projectionMatrix*modelViewMatrix*vec4(0.,0.,0.,1.);
        colourScreen=(gl_Position.xy-.5*colourOrigin.xy)/gl_Position.w;
        colourScreen.y*=projectionMatrix[0][0]/projectionMatrix[1][1];
        colourViewPos=-mvPosition.xyz;
        #if defined(USE_ENVMAP) || defined(USE_SKINNING)
          colourNormal=transformedNormal;
        #else
          colourNormal=normalMatrix*normal;
        #endif`);
    shader.fragmentShader = `varying vec2 colourScreen; varying vec3 colourNormal; varying vec3 colourViewPos;
      uniform float colourTime, patternWarp;
      uniform sampler2D colourMask, patternA, patternB;
      uniform vec4 patternAST, patternBST, colourRim, colourGlow, colourView, colourShadow, colourTint;
      ${shader.fragmentShader}`.replace('#include <map_fragment>', `
        vec4 base=texture2D(map,vMapUv), channels=texture2D(colourMask,vMapUv);
        vec3 N=normalize(colourNormal), V=normalize(colourViewPos), L=normalize(vec3(-.35,.8,.45));
        float ndl=clamp(dot(N,L),0.,1.), ndv=clamp(dot(N,V),0.,1.);
        float rim=(1.-ndv)*(1.-ndv), wave=sin(colourTime/8.);
        vec2 coords=colourScreen;
        ${source.lite ? 'coords.y+=.006*wave;' : `coords*=1.+rim*patternWarp;
        coords.y+=cos(10.*coords.x+.5*colourTime)*(.5+.3*wave)*.02;`}
        vec2 uvA=(coords-vec2(.11*colourTime,0.))*patternAST.xy+patternAST.zw;
        vec2 uvB=(coords-vec2(.10*colourTime,0.))*patternBST.xy+patternBST.zw;
        vec3 a=texture2D(patternA,vec2(uvA.x,1.-uvA.y)).rgb;
        vec3 b=texture2D(patternB,vec2(uvB.x,1.-uvB.y)).rgb;
        vec3 pattern=a*clamp(2.*channels.r-1.,0.,1.)+b*clamp(1.-2.*channels.r,0.,1.);
        float edge=clamp((1.-ndv)*colourRim.x-colourRim.y,0.,1.)*colourRim.z;
        float level=${source.lite ? '.4' : 'clamp(4.*ndl+.25,0.,1.)*.4+.3'};
        float shade=clamp((colourView.x-ndl-.77*ndv)*10.,0.,1.);
        float viewLight=pow(clamp(dot(N,normalize(V+L*colourView.y)),0.,1.),max(1.,colourView.z))*colourView.w;
        vec3 lighting=mix(vec3(1.),colourShadow.rgb,${source.lite ? '1.' : 'shade'})+colourShadow.rgb*(edge*level+${source.lite ? '0.' : 'viewLight'});
        lighting=mix(vec3(1.),lighting,channels.g);
        float brightness=1.+clamp(2.*channels.a-1.,0.,1.)*colourRim.w;
        diffuseColor=vec4(base.rgb*mix(pattern,vec3(1.),base.a)*lighting*brightness*colourTint.rgb+channels.b*colourGlow.rgb*colourGlow.a,1.);`);
  };
  material.customProgramCacheKey = () => source.lite ? 'BA:C-Colour-Lite' : 'BA:C-Colour';
  return (seconds: number) => { time.value = seconds; };
}
