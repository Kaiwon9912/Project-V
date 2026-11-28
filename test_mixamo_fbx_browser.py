"""Mixamo FBX → VRMA (avatar_web/mixamo-vrma.mjs) in Edge headless with the sample VRM.

A synthetic Mixamo rig (ASCII FBX, ``mixamorig:`` names, a rotated armature, bones with non-zero
rest rotations) is converted in the page. Checks: the VRMA loads back with three-vrm-animation;
every retargeted bone turns in the world exactly as the FBX bone does (VRM 1.0, normalized bones);
horizontal root motion is removed but the hips still drop; the idle picker and the
"FBX → VRMA cho hành động" picker accept .fbx and save real VRMA files.
Run: .\\env\\Scripts\\python.exe test_mixamo_fbx_browser.py
"""
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from avatar_3d import AvatarServer, SWAY_DEFAULTS, converted_motion_name
from avatar_actions import ActionSettings, validate_motion

TICKS = 46186158000  # FBX time units per second

# name, parent, rest translation (cm), rest rotation (deg, XYZ)
RIG = [
    ('Armature', None, (0, 0, 0), (0, 20, 0)),
    ('mixamorig:Hips', 'Armature', (0, 100, 0), (10, 5, 0)),
    ('mixamorig:Spine', 'mixamorig:Hips', (0, 10, 0), (0, 0, 15)),
    ('mixamorig:Spine1', 'mixamorig:Spine', (0, 12, 0), (5, 0, 0)),
    ('mixamorig:Spine2', 'mixamorig:Spine1', (0, 12, 0), (0, 0, 0)),
    ('mixamorig:Neck', 'mixamorig:Spine2', (0, 15, 0), (-8, 0, 0)),
    ('mixamorig:Head', 'mixamorig:Neck', (0, 10, 0), (0, 0, 0)),
    ('mixamorig:LeftShoulder', 'mixamorig:Spine2', (5, 12, 0), (0, 0, -80)),
    ('mixamorig:LeftArm', 'mixamorig:LeftShoulder', (0, 12, 0), (0, 0, -10)),
    ('mixamorig:LeftForeArm', 'mixamorig:LeftArm', (0, 25, 0), (0, 0, 0)),
    ('mixamorig:LeftHand', 'mixamorig:LeftForeArm', (0, 25, 0), (0, 0, 0)),
    ('mixamorig:RightShoulder', 'mixamorig:Spine2', (-5, 12, 0), (0, 0, 80)),
    ('mixamorig:RightArm', 'mixamorig:RightShoulder', (0, 12, 0), (0, 0, 10)),
    ('mixamorig:LeftUpLeg', 'mixamorig:Hips', (9, -5, 0), (0, 0, 180)),
    ('mixamorig:LeftLeg', 'mixamorig:LeftUpLeg', (0, 42, 0), (0, 0, 0)),
]
# name, property, axis → three keys at 0, 0.5, 1 s (offsets from the rest value)
CURVES = [
    ('mixamorig:Hips', 'R', 'Y', (0, 15, 30)),
    ('mixamorig:Hips', 'T', 'Y', (0, -5, -10)),
    ('mixamorig:Hips', 'T', 'Z', (0, 25, 50)),
    ('mixamorig:Spine', 'R', 'X', (0, 10, 20)),
    ('mixamorig:LeftArm', 'R', 'Z', (0, 30, 60)),
    ('mixamorig:LeftArm', 'R', 'X', (0, -15, 25)),
    ('mixamorig:LeftForeArm', 'R', 'X', (0, 20, 40)),
    ('mixamorig:RightArm', 'R', 'Y', (0, -20, -45)),
    ('mixamorig:LeftLeg', 'R', 'X', (0, 25, 50)),
]


def mixamo_fbx():
    """A small ASCII FBX 7.4 with a Mixamo-named rig and a 1 s 'mixamo.com' take."""
    ids = {name: 1000 + i for i, (name, *_rest) in enumerate(RIG)}
    rest = {name: (t, r) for name, _p, t, r in RIG}
    objects, links = [], []
    for name, parent, (tx, ty, tz), (rx, ry, rz) in RIG:
        kind = 'Null' if parent is None else 'LimbNode'
        objects.append(f'''\tModel: {ids[name]}, "Model::{name}", "{kind}" {{
\t\tVersion: 232
\t\tProperties70:  {{
\t\t\tP: "Lcl Translation", "Lcl Translation", "", "A",{tx},{ty},{tz}
\t\t\tP: "Lcl Rotation", "Lcl Rotation", "", "A",{rx},{ry},{rz}
\t\t}}
\t}}''')
        links.append(f'\tC: "OO",{ids[name]},{ids[parent] if parent else 0}')
    objects.append('\tAnimationStack: 9000, "AnimStack::mixamo.com", "" {\n\t\tProperties70:  {\n'
                   f'\t\t\tP: "LocalStop", "KTime", "Time", "",{TICKS}\n\t\t}}\n\t}}')
    objects.append('\tAnimationLayer: 9001, "AnimLayer::BaseLayer", "" {\n\t}')
    links.append('\tC: "OO",9001,9000')
    # Like Mixamo, every animated property is baked on all three axes.
    groups = {}
    for name, prop, axis, offsets in CURVES:
        groups.setdefault((name, prop), {})[axis] = offsets
    for g, ((name, prop), axes) in enumerate(groups.items()):
        node = 9100 + g
        base = rest[name][0 if prop == 'T' else 1]
        objects.append(f'''\tAnimationCurveNode: {node}, "AnimCurveNode::{prop}", "" {{
\t\tProperties70:  {{
\t\t\tP: "d|X", "Number", "", "A",{base[0]}
\t\t\tP: "d|Y", "Number", "", "A",{base[1]}
\t\t\tP: "d|Z", "Number", "", "A",{base[2]}
\t\t}}
\t}}''')
        links.append(f'\tC: "OO",{node},9001')
        links.append(f'\tC: "OP",{node},{ids[name]}, "Lcl {"Translation" if prop == "T" else "Rotation"}"')
        for a, axis in enumerate('XYZ'):
            offsets = axes.get(axis, (0, 0, 0))
            curve = 9500 + g * 3 + a
            objects.append(f'''\tAnimationCurve: {curve}, "AnimCurve::", "" {{
\t\tDefault: {base[a]}
\t\tKeyVer: 4008
\t\tKeyTime: *3 {{
\t\t\ta: 0,{TICKS // 2},{TICKS}
\t\t}}
\t\tKeyValueFloat: *3 {{
\t\t\ta: {",".join(str(base[a] + o) for o in offsets)}
\t\t}}
\t}}''')
            links.append(f'\tC: "OP",{curve},{node}, "d|{axis}"')
    return ('; FBX 7.4.0 project file\n'
            'FBXHeaderExtension:  {\n\tFBXHeaderVersion: 1003\n\tFBXVersion: 7400\n}\n'
            'GlobalSettings:  {\n\tVersion: 1000\n\tProperties70:  {\n'
            '\t\tP: "UpAxis", "int", "Integer", "",1\n\t\tP: "UnitScaleFactor", "double", "Number", "",1\n\t}\n}\n'
            'Objects:  {\n' + '\n'.join(objects) + '\n}\n'
            'Connections:  {\n' + '\n'.join(links) + '\n}\n')


PAIRS = [('mixamorigHips', 'hips'), ('mixamorigSpine', 'spine'), ('mixamorigSpine1', 'chest'),
         ('mixamorigLeftArm', 'leftUpperArm'), ('mixamorigLeftForeArm', 'leftLowerArm'),
         ('mixamorigRightArm', 'rightUpperArm'), ('mixamorigLeftLeg', 'leftLowerLeg')]

CHECK = '''async ([text, pairs]) => {
 const THREE = await import('three');
 const { FBXLoader } = await import('three/addons/loaders/FBXLoader.js');
 const { GLTFLoader } = await import('three/addons/loaders/GLTFLoader.js');
 const { VRMLoaderPlugin, MToonMaterialLoaderPlugin } = await import('@pixiv/three-vrm');
 const { MToonNodeMaterial } = await import('@pixiv/three-vrm/nodes');
 const { VRMAnimationLoaderPlugin, createVRMAnimationClip } = await import('@pixiv/three-vrm-animation');
 const { fbxToVrma } = await import('/mixamo-vrma.mjs');
 const buffer = new TextEncoder().encode(text).buffer;
 const out = fbxToVrma(buffer, { name: 'Test' });
 const motionLoader = new GLTFLoader(); motionLoader.register(p => new VRMAnimationLoaderPlugin(p));
 const motion = (await motionLoader.parseAsync(out.data.slice(0), '')).userData.vrmAnimations[0];
 const vrmLoader = new GLTFLoader();
 vrmLoader.register(p => new VRMLoaderPlugin(p, { mtoonMaterialPlugin: new MToonMaterialLoaderPlugin(p, { materialType: MToonNodeMaterial }) }));
 const vrm = (await vrmLoader.parseAsync(await (await fetch('/models/sample.vrm')).arrayBuffer(), '')).userData.vrm;
 const asset = new FBXLoader().parse(buffer, ''); asset.updateMatrixWorld(true);
 const rest = Object.fromEntries(pairs.map(([fbx]) => [fbx, asset.getObjectByName(fbx).getWorldQuaternion(new THREE.Quaternion())]));
 const fbxMixer = new THREE.AnimationMixer(asset); fbxMixer.clipAction(asset.animations[0]).play();
 const vrmMixer = new THREE.AnimationMixer(vrm.scene); vrmMixer.clipAction(createVRMAnimationClip(motion, vrm)).play();
 const worst = {}, hips = [];
 for (const t of [0, .25, .5, .8, .999]) {
  fbxMixer.setTime(t); vrmMixer.setTime(t); asset.updateMatrixWorld(true); vrm.scene.updateMatrixWorld(true);
  for (const [fbx, bone] of pairs) {
   const turn = asset.getObjectByName(fbx).getWorldQuaternion(new THREE.Quaternion()).multiply(rest[fbx].clone().invert());
   const node = vrm.humanoid.getNormalizedBoneNode(bone);
   const angle = turn.angleTo(node.getWorldQuaternion(new THREE.Quaternion()));
   worst[bone] = Math.max(worst[bone] || 0, angle);
  }
  hips.push(vrm.humanoid.getNormalizedBoneNode('hips').position.toArray());
 }
 return { worst, hips, duration: motion.duration, bones: out.bones, rotations: motion.humanoidTracks.rotation.size,
          restHips: motion.restHipsPosition.toArray(), bytes: out.data.byteLength };
}'''


def test_converted_motion_name():
    assert converted_motion_name('Hip Hop Dancing') == 'Hip Hop Dancing'
    assert converted_motion_name('../a/b:c') == 'a_b_c'
    assert converted_motion_name('Vẫy tay') == 'Vẫy tay'
    assert converted_motion_name('CON') == '_CON'
    assert converted_motion_name('...') == 'Mixamo'


def run():
    from playwright.sync_api import sync_playwright
    test_converted_motion_name()
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        folder = Path(folder)
        fbx = folder / 'Waving Test.fbx'
        fbx.write_text(mixamo_fbx(), encoding='utf-8')
        broken = folder / 'Broken.fbx'
        broken.write_bytes(b'not an fbx at all')
        settings = ActionSettings(folder / 'actions')
        ui = SimpleNamespace(emit=Mock(), action_settings=settings)
        server = AvatarServer(ui)
        server.model = folder / 'avatar.vrm'
        server.idles = ActionSettings(folder / 'idles')
        server.rest = ActionSettings(folder / 'rest')
        server.converted = folder / 'converted'
        server.preference_path = folder / 'preferences.json'
        server.view_path = folder / 'view.json'
        server.view_settings = dict(focusMode=False, menuHidden=False, camera='full')
        server.preferences = dict(idle_interval=600., lip_delay=0., lip_gate=.003, lip_smoothing=25., gain=5.,
                                  reactions=True, **SWAY_DEFAULTS)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
                                            headless=True, args=['--enable-unsafe-webgpu', '--use-angle=swiftshader', '--enable-webgl'])
                page = browser.new_page(viewport={'width': 1280, 'height': 900})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.http.server_port}/#{server.token}')
                page.wait_for_function('window.avatarDiagnostics && avatarDiagnostics().ready', timeout=90000)
                page.wait_for_function('avatarDiagnostics().loaded', timeout=60000)

                result = page.evaluate(CHECK, [fbx.read_text(encoding='utf-8'), PAIRS])
                print('retarget', result)
                assert result['bones'] == result['rotations'] == 6, result  # chest (Spine1) has no curve
                assert abs(result['duration'] - 1) < 1e-3, result
                assert abs(result['restHips'][1] - 1) < .01, result  # 100 cm → 1 m
                for bone, angle in result['worst'].items():
                    assert angle < .01, (bone, angle)  # radians
                start, middle, end = result['hips'][0], result['hips'][2], result['hips'][-1]
                assert abs(end[0] - start[0]) < 1e-3 and abs(end[2] - start[2]) < 1e-3, result['hips']  # in place
                assert end[1] < start[1] - .05, result['hips']  # the hips still drop 10 cm (scaled)
                assert abs(middle[2] - start[2]) < 1e-3, result['hips']  # straight walk: no drift mid-way either

                # The idle picker takes the FBX directly and stores a VRMA.
                page.locator('#toggleMenu').click()
                page.locator('#idleClip').set_input_files(str(fbx))
                page.wait_for_function("document.querySelectorAll('#idleList option').length===1", timeout=20000)
                rows = server.idles.snapshot()
                assert [r['name'] for r in rows] == ['Waving Test'], rows
                validate_motion((server.idles.root / rows[0]['file']).read_bytes())

                # FBX → VRMA for actions: saved under data/converted-motions for the action dialog.
                page.locator('#fbxConvert').set_input_files(str(fbx))
                page.wait_for_function("document.querySelector('#fbxConvertInfo').textContent.startsWith('Đã lưu 1')", timeout=20000)
                target = server.converted / 'Waving Test.vrma'
                validate_motion(target.read_bytes())
                action = settings.put('Vẫy tay FBX', str(target), 'happy')
                assert settings.file(action['id'])

                # A broken FBX gives a readable error and stores nothing.
                page.locator('#idleClip').set_input_files(str(broken))
                page.wait_for_function("document.querySelector('#animationFeedback').textContent.includes('FBX')", timeout=20000)
                assert len(server.idles.snapshot()) == 1
                print('feedback:', page.locator('#animationFeedback').text_content())
                assert not errors, errors
                browser.close()
        finally:
            server.close()
    print('mixamo fbx browser ok')


if __name__ == '__main__':
    run()
