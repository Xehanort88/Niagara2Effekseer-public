#!/usr/bin/env python3
"""install.py against a throwaway project: new install, refused reinstall, --replace keeps the id, existing
entries and line format untouched, a stale same-named texture in the project caught, nothing left in the project
but the effect and its Texture/. Needs a built Niagara2Efk.dll (--tool).

    python tools/install/test_install.py --work out/tests/install [--tool <Niagara2Efk.dll>]
"""
import argparse, json, shutil, struct, subprocess, sys, zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def png(path, value):
    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))
    path.parent.mkdir(parents=True, exist_ok=True)
    px = bytes([value, value, value, 255])
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 2, 2, 8, 6, 0, 0, 0)) +
                     chunk(b'IDAT', zlib.compress((b'\0' + px * 2) * 2)) + chunk(b'IEND', b''))


def require(cond, msg):
    if not cond:
        raise AssertionError(msg)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--work', required=True, type=Path)
    p.add_argument('--tool', type=Path, default=ROOT / 'src/Niagara2Efk1803/bin/Release/net9.0/Niagara2Efk.dll')
    a = p.parse_args()
    work = a.work.resolve()
    if work.exists():
        shutil.rmtree(work)
    project = work / 'Project'
    (project / 'effects').mkdir(parents=True)
    (project / 'data').mkdir()
    anims = '[\r\nnull,\r\n{"id":1,"effectName":"HitPhysical","name":"Hit"},\r\n{"id":2,"effectName":"Other","name":"Other"}\r\n]'
    (project / 'data/Animations.json').write_bytes(anims.encode('utf-8'))
    src = work / 'src'
    src.mkdir()
    subprocess.run(['dotnet', str(a.tool), 'blank', str(src / 'blank.efkefc')], check=True, capture_output=True)
    png(src / 'tex/Glow.png', 255)
    spec = src / 'T.edit.json'
    spec.write_text(json.dumps({'source': 'blank.efkefc', 'edits': [{'node': '0', 'set': {'RendererCommonValues/ColorTexture': 'tex/Glow.png'}}]}))

    def install(*extra, code=0):
        r = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec', str(spec),
                            '--dest', 'Edited/Test/T', '--name', 'Test T', '--tool', str(a.tool), '--work', str(work / 'stage'), *extra],
                           capture_output=True, text=True)
        require(r.returncode == code, 'exit %d, expected %d:\n%s%s' % (r.returncode, code, r.stdout, r.stderr))
        return r.stdout

    passed = 0
    out = install()
    require('INSTALL OK: Edited/Test/T as animation 3' in out, out)
    raw = (project / 'data/Animations.json').read_bytes().decode('utf-8')
    data = json.loads(raw)
    require(raw.startswith(anims[:-3]) and raw.count('\r\n') == 5 and data[3]['effectName'] == 'Edited/Test/T', raw)
    require(sorted(p.name for p in (project / 'effects/Edited/Test').iterdir()) == ['T.efkefc', 'Texture'], 'stray files in the project')
    passed += 1; print('PASS new install, id 3, format kept, no stray files')

    out = install(code=1)
    require('exists; pass --replace' in out, out)
    passed += 1; print('PASS reinstall refused without --replace')

    out = install('--replace')
    require('animation 3 already plays Edited/Test/T: kept' in out and json.loads((project / 'data/Animations.json').read_text()) == data, out)
    passed += 1; print('PASS --replace keeps the animation')

    r = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec', str(spec),
                        '--dest', 'Edited/Moved/T', '--id', '3', '--tool', str(a.tool), '--work', str(work / 'stage')],
                       capture_output=True, text=True)
    moved = json.loads((project / 'data/Animations.json').read_text())
    require(r.returncode == 0 and 'animation 3 now plays Edited/Moved/T (was Edited/Test/T)' in r.stdout
            and moved[3] == dict(data[3], effectName='Edited/Moved/T') and moved[:3] == data[:3]
            and (project / 'effects/Edited/Moved/T.efkefc').exists(), r.stdout + r.stderr)
    passed += 1; print('PASS --id moves an animation to the new effect, nothing else changes')
    r = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec', str(spec),
                        '--dest', 'Edited/Moved/T', '--id', '2', '--replace', '--tool', str(a.tool), '--work', str(work / 'stage')],
                       capture_output=True, text=True)
    require(r.returncode == 1 and 'animation 3 already plays Edited/Moved/T' in r.stdout, r.stdout + r.stderr)
    passed += 1; print('PASS --id refuses a second animation on the same effect')

    before_display = json.loads((project / 'data/Animations.json').read_text())
    r = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec', str(spec),
                        '--dest', 'Edited/Group/T', '--name', 'Group T', '--display-type', '1', '--tool', str(a.tool),
                        '--work', str(work / 'stage-group')], capture_output=True, text=True)
    group = json.loads((project / 'data/Animations.json').read_text())
    require(r.returncode == 0 and group[:-1] == before_display and group[-1]['displayType'] == 1
            and before_display[3]['displayType'] == 0, r.stdout + r.stderr)
    passed += 1; print('PASS --display-type 1 adds a group animation; default 0 and other entries unchanged')
    r = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec', str(spec),
                        '--dest', 'Edited/Group/T', '--id', str(group[-1]['id']), '--replace', '--display-type', '2',
                        '--tool', str(a.tool), '--work', str(work / 'stage-group')], capture_output=True, text=True)
    changed = json.loads((project / 'data/Animations.json').read_text())
    require(r.returncode == 0 and changed[:-1] == group[:-1] and changed[-1] == dict(group[-1], displayType=2), r.stdout + r.stderr)
    passed += 1; print('PASS explicit --display-type on --replace --id changes only the selected animation')
    r = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec', str(spec),
                        '--dest', 'Edited/Group/T', '--id', str(group[-1]['id']), '--replace', '--offset-y', '130',
                        '--tool', str(a.tool), '--work', str(work / 'stage-group')], capture_output=True, text=True)
    shifted = json.loads((project / 'data/Animations.json').read_text())
    require(r.returncode == 0 and shifted[:-1] == changed[:-1] and shifted[-1] == dict(changed[-1], offsetY=130), r.stdout + r.stderr)
    passed += 1; print('PASS --offset-y on --replace --id sets offsetY on that animation only, displayType kept')
    r = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec', str(spec),
                        '--dest', 'Edited/Screen/T', '--name', 'Screen T', '--display-type', '2', '--offset-x', '-8',
                        '--offset-y', '130', '--tool', str(a.tool), '--work', str(work / 'stage-screen')],
                       capture_output=True, text=True)
    added = json.loads((project / 'data/Animations.json').read_text())
    require(r.returncode == 0 and added[:-1] == shifted and added[-1]['displayType'] == 2 and added[-1]['offsetX'] == -8
            and added[-1]['offsetY'] == 130, r.stdout + r.stderr)
    passed += 1; print('PASS --offset-x / --offset-y on a new animation; other entries unchanged')
    r = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec', str(spec),
                        '--dest', 'Edited/Screen/T', '--id', str(added[-1]['id']), '--replace', '--scale', '53',
                        '--tool', str(a.tool), '--work', str(work / 'stage-screen')], capture_output=True, text=True)
    scaled = json.loads((project / 'data/Animations.json').read_text())
    require(r.returncode == 0 and scaled[:-1] == added[:-1] and scaled[-1] == dict(added[-1], scale=53), r.stdout + r.stderr)
    passed += 1; print('PASS --scale on --replace --id sets that animation\'s scale only')
    # --align-bottom (2026-11-28): Align Bottom stands the effect on the target's feet, where OT2's effects stand; kept
    # when omitted, set and cleared on that animation only
    r = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec', str(spec),
                        '--dest', 'Edited/Screen/T', '--id', str(added[-1]['id']), '--replace', '--align-bottom', 'true',
                        '--tool', str(a.tool), '--work', str(work / 'stage-screen')], capture_output=True, text=True)
    footed = json.loads((project / 'data/Animations.json').read_text())
    r2 = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec', str(spec),
                         '--dest', 'Edited/Screen/T', '--id', str(added[-1]['id']), '--replace', '--scale', '60',
                         '--tool', str(a.tool), '--work', str(work / 'stage-screen')], capture_output=True, text=True)
    kept = json.loads((project / 'data/Animations.json').read_text())
    r3 = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec', str(spec),
                         '--dest', 'Edited/Screen/T', '--id', str(added[-1]['id']), '--replace', '--align-bottom', 'false',
                         '--tool', str(a.tool), '--work', str(work / 'stage-screen')], capture_output=True, text=True)
    middle = json.loads((project / 'data/Animations.json').read_text())
    require(r.returncode == 0 and footed[:-1] == scaled[:-1] and footed[-1] == dict(scaled[-1], alignBottom=True)
            and r2.returncode == 0 and kept[-1] == dict(footed[-1], scale=60)
            and r3.returncode == 0 and middle[:-1] == scaled[:-1] and middle[-1] == dict(kept[-1], alignBottom=False),
            r.stdout + r.stderr + r2.stdout + r2.stderr + r3.stdout + r3.stderr)
    passed += 1; print('PASS --align-bottom true / false sets Align Bottom on that animation only, kept when omitted')

    def tree():
        return {p.relative_to(project).as_posix(): p.read_bytes() for p in sorted(project.rglob('*')) if p.is_file()}

    png(src / 'tex/Glow.png', 64)          # regenerated under the same name: the project's copy is now stale
    before_tree = tree()
    out = install('--replace', code=1)
    # until 2026-12-06 this failed VERIFY at step 3, after T.efkefc was overwritten and Glow_<hash>.png left beside it
    require('a different Glow.png is already in the project and no other effect in' in out and 'nothing was installed' in out
            and tree() == before_tree, out)
    passed += 1; print('PASS stale same-named texture in the project caught before anything is written')

    # 2026-12-06: a same-named different texture that another effect in the folder reads is that effect's, so the
    # copier's hash-suffixed copy is right (variants sharing one folder): staged again with edit --shared-folder
    tdir = project / 'effects/Edited/Test'

    def put_test(name, spec_path, *extra, code=0):
        r = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec',
                            str(spec_path), '--dest', 'Edited/Test/' + name, '--tool', str(a.tool), '--work',
                            str(work / 'stage-shared'), *extra], capture_output=True, text=True)
        require(r.returncode == code, 'exit %d, expected %d:\n%s%s' % (r.returncode, code, r.stdout, r.stderr))
        return r.stdout

    t_before, glow_before = (tdir / 'T.efkefc').read_bytes(), (tdir / 'Texture/Glow.png').read_bytes()
    uspec = src / 'U.edit.json'
    uspec.write_text(spec.read_text())
    out = put_test('U', uspec, '--name', 'Test U')
    renamed = sorted(p.name for p in (tdir / 'Texture').iterdir() if p.name.startswith('Glow_'))
    require(len(renamed) == 1 and (tdir / 'Texture' / renamed[0]).read_bytes() == (src / 'tex/Glow.png').read_bytes()
            and (tdir / 'Texture/Glow.png').read_bytes() == glow_before and (tdir / 'T.efkefc').read_bytes() == t_before
            and 'Texture/Glow.png differs from the one T.efkefc reads' in out and 'SHARED: a different Glow.png' in out
            and 'INSTALL OK: Edited/Test/U as animation' in out, out)
    passed += 1; print('PASS a texture another effect in the folder reads is kept; this one installs hash-suffixed')

    png(src / 'tex/Glow.png', 32)          # rebuilt from the same path: the copier picks U's renamed name again
    vspec = src / 'V.edit.json'
    vspec.write_text(spec.read_text())
    before_tree = tree()
    out = put_test('V', vspec, '--name', 'Test V', code=1)
    require('this build would rewrite' in out and renamed[0] in out and 'U.efkefc' in out and 'nothing was installed' in out
            and tree() == before_tree, out)
    passed += 1; print('PASS a build that would rewrite another effect\'s renamed copy is refused, project unchanged')

    out = put_test('U', uspec, '--replace', '--name', 'Test U')
    require((tdir / 'Texture' / renamed[0]).read_bytes() == (src / 'tex/Glow.png').read_bytes()
            and 'is rewritten (no other effect reads it)' in out and (tdir / 'Texture/Glow.png').read_bytes() == glow_before
            and (tdir / 'T.efkefc').read_bytes() == t_before and 'INSTALL OK' in out, out)
    passed += 1; print('PASS --replace may rewrite a renamed copy only the replaced effect reads')

    # a failure after the effect reached the project (here step 5: --id names no animation) takes back what this run
    # wrote: new files removed, overwritten ones restored (until 2026-12-06 they stayed)
    png(src / 'tex/Extra.png', 200)
    wspec = src / 'W.edit.json'
    wspec.write_text(json.dumps({'source': 'blank.efkefc', 'edits': [{'node': '0', 'set': {
        'RendererCommonValues/ColorTexture': 'tex/Extra.png'}}]}))
    before_tree = tree()
    out = put_test('W', wspec, '--id', '999', code=1)
    require('animation 999 does not exist' in out and 'nothing of this install is left in the project: 2 new file(s) removed, '
            '0 restored' in out and tree() == before_tree, out)
    png(src / 'tex/Glow.png', 16)
    out = put_test('U', uspec, '--replace', '--id', '999', code=1)
    require('animation 999 does not exist' in out and '0 new file(s) removed, 1 restored' in out and tree() == before_tree, out)
    passed += 1; print('PASS a failure after step 3 removes the new files and restores the overwritten ones')
    before = (project / 'data/Animations.json').read_bytes()
    gone = src / 'G.edit.json'
    gone.write_text(json.dumps({'source': 'deleted-intermediate.efkefc', 'edits': [
        {'node': '0', 'set': {'RendererCommonValues/ColorTexture': 'tex/Missing.png'}}]}))
    r = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec', str(gone),
                        '--dest', 'Edited/Test/G', '--name', 'Test G', '--tool', str(a.tool), '--work', str(work / 'stage-g')],
                       capture_output=True, text=True)
    require(r.returncode == 2 and 'source effect deleted-intermediate.efkefc' in r.stdout and 'resource tex/Missing.png' in r.stdout
            and not (project / 'effects/Edited/Test/G.efkefc').exists() and (project / 'data/Animations.json').read_bytes() == before,
            'exit %d\n%s%s' % (r.returncode, r.stdout, r.stderr))
    passed += 1; print('PASS a spec whose source effect or resources are gone is refused, each missing file named')

    # 2b: a material with a known trap (an integer literal GLSL ES refuses) is refused before anything reaches the project
    sys.path.insert(0, str(ROOT / 'tools/hlslcheck'))
    from test_hlslcheck import efkmat
    tail = ('$F3$ worldPositionOffset = $F3$(0.0,0.0,0.0);\n$F3$ baseColor = $F3$(0.0,0.0,0.0);\n$F1$ metallic = 0.0;\n'
            '$F1$ roughness = 1.0;\n$F1$ ambientOcclusion = 1.0;\n$F1$ opacityMask = 1.0;\n$F1$ refraction = 1.0;\n')
    for nm, factor, want in (('Trap', '223', 1), ('Fine', '223.0', 0)):
        (src / 'mat').mkdir(exist_ok=True)
        (src / 'mat' / (nm + '.efkmat')).write_bytes(efkmat('$F3$ emissive = vcolor.xyz * %s;\n$F1$ opacity = vcolor.w;\n' % factor,
                                                             textures=(), uniforms=(), cd=(0, 0)))
        ms = src / ('M%s.edit.json' % nm)
        ms.write_text(json.dumps({'source': 'blank.efkefc', 'edits': [{'node': '0', 'set': {
            'RendererCommonValues/Material': 'File', 'RendererCommonValues/MaterialFile/Path': 'mat/%s.efkmat' % nm}}]}))
        before = (project / 'data/Animations.json').read_bytes()
        r = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec', str(ms),
                            '--dest', 'Edited/Mat/' + nm, '--name', 'Mat ' + nm, '--tool', str(a.tool), '--work', str(work / ('stage-' + nm))],
                           capture_output=True, text=True)
        if want:
            require(r.returncode == 1 and 'known trap' in r.stdout and 'int-literal' in r.stdout
                    and not (project / 'effects/Edited/Mat' / (nm + '.efkefc')).exists()
                    and (project / 'data/Animations.json').read_bytes() == before, 'exit %d\n%s%s' % (r.returncode, r.stdout, r.stderr))
        else:
            require(r.returncode == 0 and 'TRAPS: 1 material(s), 0 with a trap' in r.stdout, 'exit %d\n%s%s' % (r.returncode, r.stdout, r.stderr))
    passed += 1; print('PASS a material with a known trap (vcolor.xyz * 223) is refused before install; 223.0 installs')

    hdr_dir = project / 'effects/Edited/HDR'

    def put(dest, spec_path, *extra, code=0, name=None):
        args = ['--name', name or dest] if '--id' not in extra else []
        r = subprocess.run([sys.executable, str(ROOT / 'tools/install/install.py'), '--project', str(project), '--spec',
                            str(spec_path), '--dest', dest, *args, '--tool', str(a.tool), '--work', str(work / 'stage-hdr'),
                            *extra], capture_output=True, text=True)
        require(r.returncode == code, 'exit %d, expected %d:\n%s%s' % (r.returncode, code, r.stdout, r.stderr))
        return r.stdout

    hspec = src / 'T-hdr.edit.json'
    hspec.write_text(spec.read_text())
    before = (project / 'data/Animations.json').read_bytes()
    out = put('Edited/HDR/T-hdr', hspec, code=2)
    require('fails it closed without its sidecar' in out and not hdr_dir.exists()
            and (project / 'data/Animations.json').read_bytes() == before, out)
    passed += 1; print('PASS an -hdr effect without its sidecar is refused before anything is built')

    good = {'version': 1, 'gradeInput': 'hdr', 'grade': 'vec3 tmOut = hdr / (hdr + vec3(1.0));',
            'bloom': {'intensity': 0.675, 'sizes': [0.3, 1, 2, 10, 30, 64], 'tints': [0.3465, 0.138, 0.1176, 0.066, 0.066, 0.061],
                      'radiusScale': 2.4}, 'fallback': 'T-ldr'}
    side = src / 'T-hdr.hdr.json'
    side.write_text(json.dumps(good))
    out = put('Edited/HDR/T-hdr', hspec, code=2)
    require('fallback twin' in out and 'is not installed' in out and not hdr_dir.exists(), out)
    passed += 1; print('PASS an HDR install whose graded twin is not installed is refused')

    side.write_text(json.dumps(dict(good, version=2, bloom=dict(good['bloom'], sizes=[1, 2, 3]))))
    out = put('Edited/HDR/T-hdr', hspec, code=2)
    require('version must be 1' in out and 'bloom.sizes must be six positive numbers' in out and not hdr_dir.exists(), out)
    passed += 1; print('PASS a sidecar breaking the engine contract is refused, each problem named')

    lspec = src / 'T-ldr.edit.json'
    lspec.write_text(spec.read_text())
    put('Edited/HDR/T-ldr', lspec)
    side.write_text(json.dumps(dict(good, fallback='Wrong')))
    out = put('Edited/HDR/T-hdr', hspec, '--hdr-fallback', 'T-ldr')
    written = json.loads((hdr_dir / 'T-hdr.hdr.json').read_text(encoding='utf-8'))
    require('HDR sidecar written' in out and written == good and (hdr_dir / 'T-hdr.efkefc').exists()
            and not (hdr_dir / 'T-ldr.hdr.json').exists(), out)
    passed += 1; print('PASS an HDR install writes the checked sidecar beside it; --hdr-fallback names the twin')

    keyed = dict(good, bloom=dict(good['bloom'], intensityKeys=[[0, 1.374], [66.36, 2.0], [147.28, 0.122]]))
    side.write_text(json.dumps(dict(keyed, bloom=dict(keyed['bloom'], intensityKeys=[[5, 1], [2, 2]]))))
    out = put('Edited/HDR/T-hdr', hspec, '--replace', code=2)
    require('bloom.intensityKeys must be' in out, out)
    side.write_text(json.dumps(keyed))
    (project / 'js').mkdir(exist_ok=True)
    (project / 'js/reactor_main.js').write_text('globalThis.RPG_REACTOR_RUNTIME_REVISION = "20261031.1";\n')
    out = put('Edited/HDR/T-hdr', hspec, '--replace', code=2)
    require('runtime 20261031.1 ignores' in out, out)
    (project / 'js/reactor_main.js').write_text('globalThis.RPG_REACTOR_RUNTIME_REVISION = "20261031.2";\n')
    put('Edited/HDR/T-hdr', hspec, '--replace')
    require(json.loads((hdr_dir / 'T-hdr.hdr.json').read_text(encoding='utf-8')) == keyed, 'keyed sidecar not written as given')
    (project / 'js/reactor_main.js').unlink()
    side.write_text(json.dumps(good))
    put('Edited/HDR/T-hdr', hspec, '--replace')
    passed += 1; print('PASS bloom.intensityKeys are checked, and refused on a runtime older than 20261031.2')

    side.write_text(json.dumps(dict(good, bloom=dict(good['bloom'], downsample='medium'))))
    out = put('Edited/HDR/T-hdr', hspec, '--replace', code=2)
    require('bloom.downsample must be "low" or "high"' in out, out)
    high = dict(good, bloom=dict(good['bloom'], downsample='high'))
    side.write_text(json.dumps(high))
    (project / 'js/reactor_main.js').write_text('globalThis.RPG_REACTOR_RUNTIME_REVISION = "20261203.1";\n')
    out = put('Edited/HDR/T-hdr', hspec, '--replace')
    require('WARNING: runtime 20261203.1' in out and 'ignores bloom.downsample' in out, out)
    (project / 'js/reactor_main.js').write_text('globalThis.RPG_REACTOR_RUNTIME_REVISION = "20261203.2";\n')
    out = put('Edited/HDR/T-hdr', hspec, '--replace')
    require('ignores bloom.downsample' not in out
            and json.loads((hdr_dir / 'T-hdr.hdr.json').read_text(encoding='utf-8')) == high, out)
    (project / 'js/reactor_main.js').unlink()
    side.write_text(json.dumps(good))
    put('Edited/HDR/T-hdr', hspec, '--replace')
    passed += 1; print('PASS bloom.downsample is "low" or "high"; "high" warns on a runtime older than 20261203.2')

    out = put('Edited/HDR/T-hdr', hspec, '--replace', '--hdr-fallback', 'T-hdr', code=2)
    require('names this effect itself' in out, out)
    side.write_text(json.dumps(dict(good, fallback='T-hdr2')))
    (hdr_dir / 'T-hdr2.efkefc').write_bytes((hdr_dir / 'T-hdr.efkefc').read_bytes())
    (hdr_dir / 'T-hdr2.hdr.json').write_text(json.dumps(good))
    out = put('Edited/HDR/T-hdr', hspec, '--replace', code=2)
    require('has its own sidecar' in out, out)
    passed += 1; print('PASS a fallback that is the effect itself or another HDR effect is refused')

    # another round's twin as the fallback: Glow r15's sidecar fell back to r12's (2026-12-21)
    rdir = project / 'effects/Edited/RR'      # its own folder: the retire tests below scan Edited/HDR for orphans
    rdir.mkdir()
    for leaf in ('R-r1-graded', 'R-r2-graded'):
        (rdir / (leaf + '.efkefc')).write_bytes((hdr_dir / 'T-ldr.efkefc').read_bytes())
    rspec, rside = src / 'R-r2-hdr.edit.json', src / 'R-r2-hdr.hdr.json'
    rspec.write_text(spec.read_text())
    rside.write_text(json.dumps(dict(good, fallback='R-r1-graded')))
    before = (project / 'data/Animations.json').read_bytes()
    out = put('Edited/RR/R-r2-hdr', rspec, code=2)
    require("another round's twin (r1: not in R-r2-hdr)" in out and not (rdir / 'R-r2-hdr.efkefc').exists()
            and (project / 'data/Animations.json').read_bytes() == before, out)
    out = put('Edited/RR/R-r2-hdr', rspec, '--other-round-fallback', 'yes', code=2)
    require('needs a reason in words' in out and not (rdir / 'R-r2-hdr.efkefc').exists(), out)
    out = put('Edited/RR/R-r2-hdr', rspec, '--other-round-fallback', 'the user keeps the r1 twin')
    require('installed anyway: the user keeps the r1 twin' in out and (rdir / 'R-r2-hdr.efkefc').exists(), out)
    out = put('Edited/RR/R-r2-hdr', rspec, '--replace', '--hdr-fallback', 'R-r2-graded')
    require('another round' not in out and json.loads((rdir / 'R-r2-hdr.hdr.json').read_text())['fallback'] == 'R-r2-graded', out)
    passed += 1; print("PASS an HDR fallback naming another round's twin is refused; --other-round-fallback with a reason installs it")

    # the kept list: a warning when no kept entry covers the round, none when one does, the reason of an exemption
    klist = work / 'kept' / 'kept.json'
    klist.parent.mkdir()
    out = put('Edited/RR/R-r2-hdr', rspec, '--replace', '--hdr-fallback', 'R-r2-graded', '--kept', str(klist))
    require('WARNING: KEPT LIST %s not found' % klist in out and 'INSTALL OK' in out, out)
    man = work / 'kept' / 'r2.json'
    man.write_text(json.dumps({'systems': [{'id': 'R', 'builds': [{'name': 'R'}]}], 'combine': {'name': 'R-r2-{variant}'},
                               'variants': {'hdr': {}}, 'install': {'project': str(project), 'dest': 'Edited/RR/R-r2-{variant}'}}))
    klist.write_text(json.dumps([{'name': 'r2', 'manifest': str(man)}]))
    out = put('Edited/RR/R-r2-hdr', rspec, '--replace', '--hdr-fallback', 'R-r2-graded', '--kept', str(klist))
    require('WARNING: KEPT LIST: no kept entry covers Edited/RR/R-r2-graded,' in out and 'INSTALL OK' in out, out)
    man.write_text(json.dumps(dict(json.loads(man.read_text()), variants={'graded': {}, 'hdr': {}})))
    out = put('Edited/RR/R-r2-hdr', rspec, '--replace', '--hdr-fallback', 'R-r2-graded', '--kept', str(klist))
    require('KEPT LIST' not in out and 'INSTALL OK' in out, out)
    klist.write_text('[]')
    (klist.parent / 'kept-exempt.json').write_text(json.dumps([{'effects': ['Edited/RR/R-*'], 'reason': 'a test round'}]))
    out = put('Edited/RR/R-r2-hdr', rspec, '--replace', '--hdr-fallback', 'R-r2-graded', '--kept', str(klist))
    require('kept list: not covered, exempt: a test round' in out and 'WARNING' not in out, out)
    passed += 1; print('PASS install warns on a round no kept entry covers (twin included), not on a covered or exempt one')

    # kept.py's own commands: `uncovered` per animation, whole folder names; `fallbacks` per installed sidecar
    kp = lambda *x: subprocess.run([sys.executable, str(ROOT / 'tools/install/kept.py'), *x, '--project', str(project)],
                                   capture_output=True, text=True)
    r = kp('uncovered', '--kept', str(klist), '--under', 'Edited/RR')
    require(r.returncode == 0 and 'EXEMPT' in r.stdout and 'R-r2-hdr: a test round' in r.stdout, r.stdout + r.stderr)
    (klist.parent / 'kept-exempt.json').unlink()
    r = kp('uncovered', '--kept', str(klist), '--under', 'Edited/RR')
    require(r.returncode == 1 and 'UNCOVERED' in r.stdout and 'Edited/RR/R-r2-graded' in r.stdout, r.stdout + r.stderr)
    r = kp('uncovered', '--kept', str(klist), '--under', 'Edited/R')
    require(r.returncode == 0 and 'Edited/RR' not in r.stdout, r.stdout + r.stderr)
    r = kp('fallbacks', '--under', 'Edited/RR')
    require(r.returncode == 0 and 'STAND-IN' not in r.stdout, r.stdout + r.stderr)
    rs = rdir / 'R-r2-hdr.hdr.json'
    keep = rs.read_bytes()
    rs.write_text(json.dumps(dict(json.loads(keep), fallback='R-r1-graded')))
    r = kp('fallbacks', '--under', 'Edited/RR')
    rs.write_bytes(keep)
    require(r.returncode == 1 and 'STAND-IN Edited/RR/R-r2-hdr: fallback R-r1-graded is another round (r1)' in r.stdout,
            r.stdout + r.stderr)
    passed += 1; print('PASS kept.py uncovered lists each animation (exit 1 on a gap, --under by whole folder), fallbacks each stand-in')

    side.write_text(json.dumps(good))
    put('Edited/HDR/Glow', lspec, '--hdr', str(side))
    out = put('Edited/HDR/Glow', lspec, '--replace', code=2)
    require('is left from an HDR install of this name' in out, out)
    passed += 1; print('PASS a non-HDR reinstall over a leftover sidecar is refused')

    # retire.py: blank the slots in place, move the effect (and its HDR sidecar) out, refuse ids the database uses, undo
    def retire(*extra, code=0):
        r = subprocess.run([sys.executable, str(ROOT / 'tools/install/retire.py'), '--project', str(project), *extra],
                           capture_output=True, text=True)
        require(r.returncode == code, 'retire exit %d, expected %d:\n%s%s' % (r.returncode, code, r.stdout, r.stderr))
        return r.stdout
    anim_file = project / 'data/Animations.json'
    before = anim_file.read_bytes()
    ids = {e['effectName']: e['id'] for e in json.loads(before) if e}
    moved_id, hdr_id = ids['Edited/Moved/T'], ids['Edited/HDR/T-hdr']
    archive = work / 'retired'
    (project / 'data/Skills.json').write_text(json.dumps([None, {'id': 1, 'name': 'Bolt', 'animationId': ids['Other']}]))
    (project / 'data/Troops.json').write_text(json.dumps([None, {'id': 1, 'pages': [{'list': [
        {'code': 337, 'indent': 0, 'parameters': [0, ids['HitPhysical'], False]}]}]}]))
    out = retire('--ids', str(ids['Other']), '%d,%d' % (ids['HitPhysical'], moved_id), code=2)
    require('skill 1 Bolt' in out and 'Troops.json (command 337)' in out and anim_file.read_bytes() == before, out)
    passed += 1; print('PASS retire refuses animations a skill or a battle event uses, naming each')
    # plugin data names animations too: ActionSequences.json (Reactor's battle sequences) under animationId keys,
    # nested in step lists; ASSEMBLER TEST PROJECT's held 13 installed ids retire.py did not see (2026-12-08)
    seq = project / 'data/ActionSequences.json'
    seq.write_text(json.dumps([None, {'id': 1, 'name': 'Summon', 'steps': [{'type': 'animation', 'animationId': moved_id},
                                                                         {'type': 'wait', 'animationId': True}]}]))
    out = retire('--ids', str(moved_id), code=2)
    require('ActionSequences.json (animationId)' in out and anim_file.read_bytes() == before, out)
    seq.write_text('[null, {"id": 1,')
    out = retire('--ids', str(moved_id), code=2)
    require('cannot read' in out and 'ActionSequences.json' in out and anim_file.read_bytes() == before, out)
    seq.unlink()
    passed += 1; print('PASS retire refuses animations any data file names (ActionSequences.json), and an unreadable one')
    out = retire('--ids', str(moved_id), str(hdr_id), '--archive', str(archive))
    require('DRY RUN' in out and anim_file.read_bytes() == before and (hdr_dir / 'T-hdr.efkefc').exists()
            and not archive.exists(), out)
    passed += 1; print('PASS retire without --apply changes nothing')
    (hdr_dir / 'Old.efkefc').write_bytes(b'an earlier round installed without an animation')
    out = retire('--ids', str(moved_id), str(hdr_id), '--archive', str(archive), '--orphans', 'Edited/HDR', '--apply')
    raw = anim_file.read_bytes().decode('utf-8')
    after = json.loads(raw)
    old = json.loads(before)
    blank = {'name': '', 'flashTimings': [], 'soundTimings': [], 'effectName': '', 'displayType': 0, 'offsetX': 0,
             'offsetY': 0, 'rotation': {'x': 0, 'y': 0, 'z': 0}, 'scale': 100, 'speed': 100}
    require('RETIRE OK' in out and len(after) == len(old) and after[moved_id] == dict(blank, id=moved_id)
            and after[hdr_id] == dict(blank, id=hdr_id)
            and all(after[i] == old[i] for i in range(len(old)) if i not in (moved_id, hdr_id))
            and raw.count('\r\n') == before.decode('utf-8').count('\r\n')
            and not (project / 'effects/Edited/Moved/T.efkefc').exists() and not (hdr_dir / 'T-hdr.efkefc').exists()
            and not (hdr_dir / 'T-hdr.hdr.json').exists() and (hdr_dir / 'T-ldr.efkefc').exists()
            and (archive / 'effects/Edited/HDR/T-hdr.hdr.json').exists() and (archive / 'effects/Edited/HDR/Old.efkefc').exists()
            and not (hdr_dir / 'Old.efkefc').exists() and (hdr_dir / 'Glow.efkefc').exists()
            and (project / 'effects/Edited/HDR/Texture').is_dir(), out)
    passed += 1; print('PASS retire blanks the slots in place, moves the effect, its sidecar and unplayed effects out, keeps shared resources')
    out = retire('--restore', str(archive / 'retired.json'), '--apply')
    require('RESTORE OK' in out and anim_file.read_bytes() == before and (hdr_dir / 'T-hdr.hdr.json').exists()
            and (hdr_dir / 'Old.efkefc').exists()
            and (project / 'effects/Edited/Moved/T.efkefc').exists(), out)
    passed += 1; print('PASS --restore puts entries and files back byte for byte')
    # REACTOR DRAFT PROJECT's Animations.json is JSON indented by 2 (LF): retiring two draft animations passed the
    # dry run, then --apply refused it after writing retired.json (2026-12-09)
    line_bytes = anim_file.read_bytes()
    entries = json.loads(line_bytes)
    indent2 = json.dumps(entries, indent=2, ensure_ascii=False).encode('utf-8')
    anim_file.write_bytes(indent2)
    archive_i2 = work / 'retired-indent2'
    out = retire('--ids', str(moved_id), '--archive', str(archive_i2), '--apply')
    after = anim_file.read_bytes()
    require('RETIRE OK' in out and after == json.dumps([dict(blank, id=moved_id) if i == moved_id else e
                                                         for i, e in enumerate(entries)], indent=2,
                                                        ensure_ascii=False).encode('utf-8')
            and b'\r\n' not in after and not (project / 'effects/Edited/Moved/T.efkefc').exists(), out)
    out = retire('--restore', str(archive_i2 / 'retired.json'), '--apply')
    require('RESTORE OK' in out and anim_file.read_bytes() == indent2
            and (project / 'effects/Edited/Moved/T.efkefc').exists(), out)
    indent4 = json.dumps(entries, indent=4).encode('utf-8')
    anim_file.write_bytes(indent4)
    archive_i4 = work / 'retired-indent4'
    out = retire('--ids', str(moved_id), '--archive', str(archive_i4), code=2)
    require('neither one entry per line nor JSON indented by 2' in out and 'DRY RUN' not in out
            and anim_file.read_bytes() == indent4 and not archive_i4.exists(), out)
    out = retire('--ids', str(moved_id), '--archive', str(archive_i4), '--apply', code=2)
    require(anim_file.read_bytes() == indent4 and not archive_i4.exists()
            and (project / 'effects/Edited/Moved/T.efkefc').exists(), out)
    anim_file.write_bytes(line_bytes)
    passed += 1; print('PASS retire/restore keep an indent-2 Animations.json; another format is refused in the dry run, nothing written')
    before = anim_file.read_bytes()
    r = subprocess.run([sys.executable,str(ROOT/'tools/install/install.py'),'--project',str(project),'--spec',str(lspec),
        '--dest','Edited/HDR/Body','--no-animation','--tool',str(a.tool),'--work',str(work/'stage-body')],capture_output=True,text=True)
    require(r.returncode==0 and anim_file.read_bytes()==before,r.stdout+r.stderr)
    passed += 1; print('PASS --no-animation installs without changing Animations.json bytes')
    r = subprocess.run([sys.executable,str(ROOT/'tools/install/install.py'),'--project',str(project),'--spec',str(lspec),
        '--dest','Edited/HDR/Body2','--name','Body2','--endless','--tool',str(a.tool),'--work',str(work/'stage-body2')],capture_output=True,text=True)
    require(r.returncode==2 and '--endless needs --ingame' in r.stdout+r.stderr and anim_file.read_bytes()==before
            and not (project/'effects/Edited/HDR/Body2.efkefc').exists(),r.stdout+r.stderr)
    sys.path.insert(0,str(ROOT/'tools/install')); import install as I
    plain=[str(x) for x in I.ingame_argv(project,work,7,8999,['--preload-id'])]
    loop=[str(x) for x in I.ingame_argv(project,work,7,8999,['--preload-id'],endless=True)]
    require('--endless' not in plain and '--max-frames' not in plain and loop[:len(plain)]==plain
            and loop[len(plain):]==['--endless','--max-frames','600'],(plain,loop))
    passed += 1; print('PASS --endless passes run.js --endless --max-frames 600, and needs --ingame')
    for fields in [{'companion':''},{'companion':None},{'companion':'Body.efkefc'},{'companion':'T-ldr'},{'companionOccludes':1},
                   {'companion':'T-hdr'},{'companion':'Missing'},{'companion':'T-hdr2'}]:
        side.write_text(json.dumps(dict(good,**fields)))
        out=put('Edited/HDR/T-hdr',hspec,'--replace',code=2)
        require('companion' in out,out)
    passed += 1; print('PASS invalid, self, twin, missing and HDR companions refused')
    side.write_text(json.dumps(dict(good,companion='Body')))
    put('Edited/HDR/T-hdr',hspec,'--replace')
    archive2=work/'retired-companion'
    retire('--ids',str(hdr_id),'--archive',str(archive2),'--apply')
    require(not (hdr_dir/'Body.efkefc').exists(),'companion was not retired')
    retire('--restore',str(archive2/'retired.json'),'--apply')
    require((hdr_dir/'Body.efkefc').exists(),'companion was not restored')
    passed += 1; print('PASS retire/restore includes the companion')
    (hdr_dir/'Shared.hdr.json').write_text(json.dumps(dict(good,companion='Body')))
    archive3=work/'retired-shared'
    retire('--ids',str(hdr_id),'--archive',str(archive3),'--apply')
    require((hdr_dir/'Body.efkefc').exists(),'a companion used by another sidecar must stay')
    retire('--restore',str(archive3/'retired.json'),'--apply')
    (hdr_dir/'Shared.hdr.json').unlink()
    entries=json.loads(anim_file.read_text());entries.append(dict(entries[hdr_id],id=len(entries),name='Body animation',effectName='Edited/HDR/Body'))
    anim_file.write_bytes(('[\r\n'+',\r\n'.join(json.dumps(e,separators=(',',':'))for e in entries)+'\r\n]').encode())
    archive4=work/'retired-shared-animation'
    retire('--ids',str(hdr_id),'--archive',str(archive4),'--apply')
    require((hdr_dir/'Body.efkefc').exists(),'a companion used by another animation must stay')
    retire('--restore',str(archive4/'retired.json'),'--apply')
    passed+=1;print('PASS sidecar and animation references protect a shared companion')
    # a fallback twin's own animation can be retired, but its file stays while a remaining HDR effect names it
    twin_id=[e['id'] for e in json.loads(anim_file.read_text()) if e and e.get('effectName')=='Edited/HDR/T-ldr'][0]
    archive5=work/'retired-twin'
    r=subprocess.run([sys.executable,str(ROOT/'tools/install/retire.py'),'--project',str(project),'--ids',str(twin_id),
                      '--archive',str(archive5),'--apply'],capture_output=True,text=True)
    require(r.returncode==0 and (hdr_dir/'T-ldr.efkefc').exists() and 'names it as its fallback' in r.stdout
            and json.loads(anim_file.read_text())[twin_id]['effectName']=='',r.stdout+r.stderr)
    retire('--restore',str(archive5/'retired.json'),'--apply')
    passed+=1;print('PASS retiring a fallback twin\'s animation keeps its file while the HDR effect that names it stays')
    # an orphan moved in the same run protects nothing: its sidecar named a retiring animation's file (a split
    # round's) and a companion with no animation (another round's); both stayed behind on 2026-12-08
    (hdr_dir/'Lone.efkefc').write_bytes(b'a twin whose animation is retired')
    (hdr_dir/'Lost-hdr.efkefc').write_bytes(b'an HDR round installed without an animation')
    (hdr_dir/'Lost-companion.efkefc').write_bytes(b'its companion')
    (hdr_dir/'Lost-hdr.hdr.json').write_text(json.dumps(dict(good,fallback='Lone',companion='Lost-companion')))
    entries=json.loads(anim_file.read_text());lone_id=len(entries)
    entries.append(dict(entries[hdr_id],id=lone_id,name='Lone twin',effectName='Edited/HDR/Lone'))
    anim_file.write_bytes(('[\r\n'+',\r\n'.join(json.dumps(e,separators=(',',':'))for e in entries)+'\r\n]').encode())
    staying=['T-hdr.efkefc','T-hdr.hdr.json','T-ldr.efkefc','Body.efkefc','Glow.efkefc']
    lost=['Lone.efkefc','Lost-hdr.efkefc','Lost-hdr.hdr.json','Lost-companion.efkefc']
    archive6=work/'retired-orphan-sidecar'
    out=retire('--ids',str(lone_id),'--orphans','Edited/HDR','--archive',str(archive6),'--apply')
    require(all(not (hdr_dir/f).exists() and (archive6/'effects/Edited/HDR'/f).exists() for f in lost)
            and all((hdr_dir/f).exists() for f in staying) and 'names it as its fallback' not in out,out)
    retire('--restore',str(archive6/'retired.json'),'--apply')
    require(all((hdr_dir/f).exists() for f in lost+staying),'restore did not put the orphan round back')
    # with --orphans, a retired round's own companion is listed with its round, not as an orphan
    entries=json.loads(anim_file.read_text());lost_id=len(entries)
    entries.append(dict(entries[hdr_id],id=lost_id,name='Lost round',effectName='Edited/HDR/Lost-hdr'))
    anim_file.write_bytes(('[\r\n'+',\r\n'.join(json.dumps(e,separators=(',',':'))for e in entries)+'\r\n]').encode())
    out=retire('--ids',str(lost_id),'--orphans','Edited/HDR','--archive',str(work/'retired-label'))
    require('no animation plays Edited/HDR/Lost-companion' not in out
            and any(l.strip().startswith(str(lost_id)) and 'Lost-companion.efkefc' in l for l in out.splitlines()),out)
    for f in lost: (hdr_dir/f).unlink()
    passed+=1;print('PASS an orphan moved in the same run protects nothing: its fallback and companion move with it')
    print('RESULT: %d passed, 0 failed' % passed)


if __name__ == '__main__':
    try:
        main()
    except AssertionError as e:
        print('FAIL ' + str(e)); print('RESULT: failed'); sys.exit(1)
