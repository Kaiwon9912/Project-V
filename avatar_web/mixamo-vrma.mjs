// Mixamo FBX → VRMA, in the browser. The rest of the app (server, LIVE actions, idle library)
// keeps handling VRMA only: an FBX clip is converted to a real .vrma file at pick time.
//
// Each humanoid rotation is retargeted the way three-vrm's Mixamo example does it:
//   normalized = parentRestWorld · local · restWorld⁻¹
// and written onto a skeleton whose rest rotations are all identity, so the VRMA loader reads the
// values back unchanged. The hips translation is stored in world space (metres); horizontal root
// motion is removed by default so a walk cycle stays in place on stage.
import * as THREE from 'three';
import { FBXLoader } from 'three/addons/loaders/FBXLoader.js';

const SIDES = { Left: 'left', Right: 'right' };
export const MIXAMO_BONES = (() => {
  const map = { Hips: 'hips', Spine: 'spine', Spine1: 'chest', Spine2: 'upperChest', Neck: 'neck', Head: 'head' };
  for (const [side, vrm] of Object.entries(SIDES)) {
    Object.assign(map, {
      [side + 'Shoulder']: vrm + 'Shoulder', [side + 'Arm']: vrm + 'UpperArm', [side + 'ForeArm']: vrm + 'LowerArm', [side + 'Hand']: vrm + 'Hand',
      [side + 'UpLeg']: vrm + 'UpperLeg', [side + 'Leg']: vrm + 'LowerLeg', [side + 'Foot']: vrm + 'Foot', [side + 'ToeBase']: vrm + 'Toes',
      [side + 'HandThumb1']: vrm + 'ThumbMetacarpal', [side + 'HandThumb2']: vrm + 'ThumbProximal', [side + 'HandThumb3']: vrm + 'ThumbDistal',
    });
    for (const [finger, name] of [['Index', 'Index'], ['Middle', 'Middle'], ['Ring', 'Ring'], ['Pinky', 'Little']])
      for (const [n, part] of [[1, 'Proximal'], [2, 'Intermediate'], [3, 'Distal']]) map[side + 'Hand' + finger + n] = vrm + name + part;
  }
  return map;
})();

export const isFbxFile = name => /\.fbx$/i.test(name || '');
export const clipName = name => String(name || '').replace(/\.(vrma|fbx)$/i, '');
// mixamorig:Hips, mixamorig1:Hips, mixamorigHips (three strips ':'), or a bare Hips.
const boneKey = name => String(name || '').replace(/^mixamorig\d*[:_]?/i, '');

function pickClip(animations) {
  if (!animations?.length) return null;
  return animations.find(clip => clip.name === 'mixamo.com')
    || animations.reduce((best, clip) => (clip.tracks.length > best.tracks.length ? clip : best));
}

/** Converts a Mixamo FBX (ArrayBuffer) to VRMA bytes. Throws a Vietnamese message on bad input. */
export function fbxToVrma(buffer, { inPlace = true, name = 'Mixamo' } = {}) {
  let asset;
  try { asset = new FBXLoader().parse(buffer, ''); }
  catch (error) { throw Error('Không đọc được FBX: ' + (error?.message || error)); }
  asset.updateMatrixWorld(true);
  const bones = new Map(); // vrm bone name → FBX object
  asset.traverse(object => {
    const vrm = MIXAMO_BONES[boneKey(object.name)];
    if (vrm && (!bones.has(vrm) || (object.isBone && !bones.get(vrm).isBone))) bones.set(vrm, object);
  });
  const hips = bones.get('hips');
  if (!hips) throw Error('FBX không có xương kiểu Mixamo (thiếu Hips). Hãy tải animation từ Mixamo.');
  const clip = pickClip(asset.animations);
  if (!clip) throw Error('FBX không có animation. Trên Mixamo hãy chọn một chuyển động rồi Download (FBX).');

  const hipsWorld = hips.getWorldPosition(new THREE.Vector3());
  // Mixamo works in centimetres; an armature scaled to metres puts the hips near 1.
  const unit = hipsWorld.y > 5 ? .01 : 1;
  const byObject = new Map([...bones].map(([vrm, object]) => [object, vrm]));
  const rotations = new Map(), translations = new Map();
  let start = Infinity, end = 0;
  const rest = new THREE.Quaternion(), parentRest = new THREE.Quaternion(), q = new THREE.Quaternion();
  for (const track of clip.tracks) {
    const parsed = THREE.PropertyBinding.parseTrackName(track.name);
    const object = asset.getObjectByName(parsed.nodeName);
    const vrm = object && byObject.get(object);
    if (!vrm || !track.times.length) continue;
    // FBXLoader emits a placeholder ([0],[0]) when a rotation lacks one of its X/Y/Z curves.
    if (parsed.propertyName === 'quaternion' && track.values.length === track.times.length * 4 && !rotations.has(vrm)) {
      object.getWorldQuaternion(rest).invert();
      if (object.parent) object.parent.getWorldQuaternion(parentRest); else parentRest.identity();
      const values = new Float32Array(track.values.length);
      let px = 0, py = 0, pz = 0, pw = 1;
      for (let i = 0; i < values.length; i += 4) {
        q.fromArray(track.values, i).premultiply(parentRest).multiply(rest).normalize();
        if (i && q.x * px + q.y * py + q.z * pz + q.w * pw < 0) q.set(-q.x, -q.y, -q.z, -q.w); // keep one hemisphere
        q.toArray(values, i); px = q.x; py = q.y; pz = q.z; pw = q.w;
      }
      rotations.set(vrm, { times: Float32Array.from(track.times), values });
    } else if (parsed.propertyName === 'position' && vrm === 'hips' && track.values.length === track.times.length * 3 && !translations.has(vrm)) {
      const matrix = object.parent ? object.parent.matrixWorld : new THREE.Matrix4();
      const v = new THREE.Vector3(), values = new Float32Array(track.values.length);
      for (let i = 0; i < values.length; i += 3) v.fromArray(track.values, i).applyMatrix4(matrix).multiplyScalar(unit).toArray(values, i);
      translations.set(vrm, { times: Float32Array.from(track.times), values });
    } else continue;
    start = Math.min(start, track.times[0]); end = Math.max(end, track.times[track.times.length - 1]);
  }
  if (rotations.size < 5) throw Error('FBX có quá ít xương Mixamo được tạo chuyển động (' + rotations.size + ').');
  for (const track of [...rotations.values(), ...translations.values()])
    for (let i = 0; i < track.times.length; i++) track.times[i] -= start;
  const hipsMove = translations.get('hips');
  if (inPlace && hipsMove && hipsMove.times.length > 1) {
    // Remove the drift from the first to the last frame on the floor plane (walk/run cycles).
    const { times, values } = hipsMove, n = times.length, span = times[n - 1] || 1;
    const dx = values[(n - 1) * 3] - values[0], dz = values[(n - 1) * 3 + 2] - values[2];
    for (let i = 0; i < n; i++) { const k = times[i] / span; values[i * 3] -= dx * k; values[i * 3 + 2] -= dz * k; }
  }
  return { data: writeVrma({ bones, hips, unit, rotations, translations, name }), duration: end - start, bones: rotations.size };
}

function writeVrma({ bones, hips, unit, rotations, translations, name }) {
  // Skeleton: mapped bones only, parented to their nearest mapped ancestor, identity rotations.
  const order = [];
  hips.traverse(object => { const vrm = [...bones].find(([, o]) => o === object)?.[0]; if (vrm) order.push([vrm, object]); });
  for (const [vrm, object] of bones) if (!order.some(([v]) => v === vrm)) order.push([vrm, object]); // outside the hips subtree
  const index = new Map(order.map(([vrm], i) => [vrm, i]));
  const world = object => object.getWorldPosition(new THREE.Vector3()).multiplyScalar(unit);
  const nodes = order.map(([vrm]) => ({ name: vrm, children: [] }));
  const roots = [];
  order.forEach(([vrm, object], i) => {
    let parent = vrm === 'hips' ? null : object.parent;
    while (parent && !order.some(([, o]) => o === parent)) parent = parent.parent;
    const parentIndex = parent ? order.findIndex(([, o]) => o === parent) : -1;
    const position = world(object);
    if (parentIndex >= 0) { position.sub(world(parent)); nodes[parentIndex].children.push(i); } else roots.push(i);
    nodes[i].translation = position.toArray().map(v => Math.round(v * 1e6) / 1e6);
  });
  for (const node of nodes) if (!node.children.length) delete node.children;

  const chunks = [], accessors = [], bufferViews = [], samplers = [], channels = [], timeCache = [];
  let byteLength = 0;
  const addAccessor = (array, type, minmax) => {
    bufferViews.push({ buffer: 0, byteOffset: byteLength, byteLength: array.byteLength });
    chunks.push(array); byteLength += array.byteLength; // Float32 data keeps 4-byte alignment
    const accessor = { bufferView: bufferViews.length - 1, componentType: 5126, count: array.length / (type === 'SCALAR' ? 1 : type === 'VEC3' ? 3 : 4), type };
    if (minmax) { accessor.min = [array[0]]; accessor.max = [array[array.length - 1]]; }
    accessors.push(accessor); return accessors.length - 1;
  };
  const timeAccessor = times => {
    const hit = timeCache.find(([t]) => t.length === times.length && t.every((v, i) => v === times[i]));
    if (hit) return hit[1];
    const id = addAccessor(times, 'SCALAR', true); timeCache.push([times, id]); return id;
  };
  const addChannel = (vrm, path, track, type) => {
    samplers.push({ input: timeAccessor(track.times), output: addAccessor(track.values, type), interpolation: 'LINEAR' });
    channels.push({ sampler: samplers.length - 1, target: { node: index.get(vrm), path } });
  };
  for (const [vrm, track] of translations) addChannel(vrm, 'translation', track, 'VEC3');
  for (const [vrm, track] of rotations) addChannel(vrm, 'rotation', track, 'VEC4');
  const humanBones = Object.fromEntries(order.map(([vrm], i) => [vrm, { node: i }]));
  const json = {
    asset: { version: '2.0', generator: 'Linh Studio · Mixamo FBX → VRMA' },
    extensionsUsed: ['VRMC_vrm_animation'],
    extensions: { VRMC_vrm_animation: { specVersion: '1.0', humanoid: { humanBones } } },
    scene: 0, scenes: [{ nodes: roots }], nodes,
    animations: [{ name: String(name).slice(0, 60), channels, samplers }],
    accessors, bufferViews, buffers: [{ byteLength }],
  };
  const text = new TextEncoder().encode(JSON.stringify(json));
  const jsonLength = Math.ceil(text.length / 4) * 4, binLength = Math.ceil(byteLength / 4) * 4;
  const out = new ArrayBuffer(12 + 8 + jsonLength + 8 + binLength), view = new DataView(out), bytes = new Uint8Array(out);
  view.setUint32(0, 0x46546c67, true); view.setUint32(4, 2, true); view.setUint32(8, out.byteLength, true);
  view.setUint32(12, jsonLength, true); view.setUint32(16, 0x4e4f534a, true);
  bytes.fill(0x20, 20, 20 + jsonLength); bytes.set(text, 20);
  let offset = 20 + jsonLength;
  view.setUint32(offset, binLength, true); view.setUint32(offset + 4, 0x004e4942, true); offset += 8;
  for (const array of chunks) { bytes.set(new Uint8Array(array.buffer, array.byteOffset, array.byteLength), offset); offset += array.byteLength; }
  return out;
}
