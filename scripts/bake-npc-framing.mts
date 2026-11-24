import { readFileSync, readdirSync, writeFileSync } from 'node:fs';
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { fitViewport, visiblePoseBounds, type ClipFraming } from '../src/framing';
import { HaloFollower } from '../src/halo';
import type { Character } from '../src/shared';

const loader = new GLTFLoader();
loader.register(() => ({ name: 'framing-no-textures', loadTexture: async () => new THREE.Texture() }));
const result: Record<string, Record<string, ClipFraming>> = {};
const [part, count] = (process.argv[2] || '0/1').split('/').map(Number);
if (!Number.isInteger(part) || !Number.isInteger(count) || part < 0 || part >= count) throw new Error('Expected part index/count');

const filter = new RegExp(process.env.BA_NPC_FRAMING_FILTER || '^npc_');
const folders = readdirSync('characters', {withFileTypes:true}).filter(entry => entry.isDirectory() && filter.test(entry.name)).map(entry=>entry.name);
for (const folder of folders.filter((_, i) => i % count === part)) {
  const dir = `characters/${folder}`;
  const manifest = JSON.parse(readFileSync(`${dir}/character.json`, 'utf8')) as Character;
  const buffer = readFileSync(`${dir}/${manifest.model}`);
  const gltf = await loader.parseAsync(new Uint8Array(buffer).buffer, '');
  const data = gltf.parser.json.scenes[0].extras;
  const visibility = data?.BA_pet_visibility || { defaults: {}, clips: {} };
  type Track = { node: number; keys: [number, boolean][] };
  const ids = new Set(Object.keys(visibility.defaults).map(Number));
  for (const tracks of Object.values(visibility.clips) as Track[][]) for (const track of tracks) ids.add(track.node);
  const nodes = new Map<number, THREE.Object3D>();
  for (const id of ids) nodes.set(id, await gltf.parser.getDependency('node', id));
  const root = new THREE.Group(); root.add(gltf.scene);
  const halos = await Promise.all([data?.BA_halo_follow, ...(data?.BA_halo_follow_extra || [])].filter(Boolean).map(async spec =>
    new HaloFollower(await gltf.parser.getDependency('node', spec.node), await gltf.parser.getDependency('node', spec.target), spec, root)));
  const clips = new Map(gltf.animations.map(clip => [clip.name, clip]));
  const mixer = new THREE.AnimationMixer(gltf.scene);
  const idle = clips.get(manifest.animations.idle)!;
  const idleTracks: Track[] = visibility.clips[idle.name] || [];

  gltf.scene.traverse(object => {
    const mesh = object as THREE.Mesh;
    if (!mesh.isMesh) return;
    const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
    if (materials.every(m => m.userData.BA_cafeParticle || m.userData.BA_cafeTrail)) mesh.userData.BA_auxiliary = true;
  });
  function pose(clip: THREE.AnimationClip, time: number) {
    mixer.setTime(time);
    for (const [id, node] of nodes) node.visible = visibility.defaults[id] ?? true;
    for (const tracks of [idleTracks, visibility.clips[clip.name] || []] as Track[][]) for (const track of tracks) {
      let value = track.keys[0]?.[1];
      for (const [at, visible] of track.keys) { if (at > time + 1e-6) break; value = visible; }
      if (value !== undefined) nodes.get(track.node)!.visible = value;
    }
    root.updateMatrixWorld(true);
  }
  function play(clip: THREE.AnimationClip) {
    mixer.stopAllAction();
    const action = mixer.clipAction(clip).reset().setLoop(THREE.LoopOnce, 1);
    action.clampWhenFinished = true;
    action.play();
    return action;
  }

  play(idle);
  pose(idle, 0);
  const seed = visiblePoseBounds(gltf.scene, manifest.framing?.minExtent || 0, false);
  const scale = 2 / (seed.max.y - seed.min.y) * manifest.scale;
  if (!Number.isFinite(scale) || scale <= 0) throw new Error(`${folder}: invalid idle bounds`);
  const center = seed.getCenter(new THREE.Vector3());
  gltf.scene.scale.multiplyScalar(scale);
  gltf.scene.position.set(-center.x * scale, -seed.min.y * scale - 1, -center.z * scale);
  root.position.y = 1;
  root.rotation.y = manifest.yaw;

  const frames: Record<string, ClipFraming> = {};
  for (const clip of new Set([idle, clips.get(manifest.animations.interact), ...(manifest.actions || []).map(a => clips.get(a.clip))])) {
    if (!clip) continue;
    const action = play(clip);
    const envelope = new THREE.Box3();
    const poses: THREE.Box3[] = [];
    const samples = Math.max(12, Math.min(36, Math.ceil(clip.duration * 12)));
    for (let i = 0; i <= samples; i++) {
      action.paused = false;
      pose(clip, clip.duration * i / samples);
      for (const halo of halos) halo.update(1);
      const bounds = visiblePoseBounds(root, .003, false);
      poses.push(bounds); envelope.union(bounds);
    }
    const frame = fitViewport(envelope);
    if (frame[0] < 1 || frame[1] !== 0 || frame[2] !== 1) {
      // For long entrances or falls, frame neighboring poses rather than
      // zooming out to include the whole path at once.
      const local = poses.map((pose, i) => fitViewport(pose.clone().union(poses[i-1]||pose).union(poses[i+1]||pose)));
      const zooms = local.map(v => v[0]).sort((a,b) => a-b);
      frames[clip.name] = frame[0] < .35 && frame[0] < zooms[Math.floor(zooms.length/2)] * .65 ? local : frame;
    }
  }
  if (Object.keys(frames).length) result[manifest.id] = frames;
  console.log(folder, Object.keys(frames).length);
}
writeFileSync(process.argv[3] || 'src/npc-framing.json', '{\n' +
  Object.entries(result).map(([id, frames]) => `  ${JSON.stringify(id)}: ${JSON.stringify(frames)}`).join(',\n') + '\n}\n');
