#!/usr/bin/env python3
"""final.py against throwaway projects: a final round (twin, HDR, companion) copied into a draft project and a
backup folder, byte for byte, its animations copied whole in the draft's own file format; a rerun changes nothing;
every refusal writes nothing; a failure part way through leaves nothing behind.

    python tools/install/test_final.py --work out/tests/install-final
"""
import argparse, io, json, shutil, struct, sys
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'install'))
import final as F  # noqa: E402

fails = 0


def check(name, ok, detail=''):
    global fails
    fails += not ok
    print('%s %s%s' % ('ok  ' if ok else 'FAIL', name, '' if ok else '  ' + ascii(str(detail)[:600])))


def efk(path, refs, salt=b''):
    """A stand-in .efkefc: a header and the resource paths it names, saved as UTF-16 with a length before each."""
    body = b'SKFE' + struct.pack('<i', 1810) + salt
    for r in refs:
        s = r.encode('utf-16-le') + b'\0\0'
        body += struct.pack('<i', len(s) // 2) + s
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)


def entry(i, name, effect, **kw):
    e = {'id': i, 'displayType': 0, 'effectName': effect, 'flashTimings': [], 'name': name, 'offsetX': 0, 'offsetY': 0,
         'rotation': {'x': 0, 'y': 0, 'z': 0}, 'scale': 75, 'soundTimings': [{'frame': 3, 'se': {'name': 'Boom'}}],
         'speed': 100, 'timings': [], 'alignBottom': True}
    e.update(kw)
    return e


def write_anims(project, entries, indented):
    data = [None] + entries
    if indented:
        text = json.dumps(data, indent=2, ensure_ascii=False) + '\n'
    else:
        text = '[\r\n' + ',\r\n'.join(json.dumps(e, ensure_ascii=False, separators=(',', ':')) for e in data) + '\r\n]'
    (project / 'data').mkdir(parents=True, exist_ok=True)
    (project / 'data' / 'Animations.json').write_bytes(text.encode('utf-8'))


def setup(work, draft_indented=True, overlay=True):
    if work.exists():
        shutil.rmtree(work)
    src, draft, export = work / 'Test', work / 'Draft', work / 'F'
    d = src / 'effects' / 'Edited' / 'G' / 'Fx' / 'r1'
    efk(d / 'Fx-r2-ldr.efkefc', ['Texture/glow.png', 'Model/ring.efkmodel'])
    efk(d / 'Fx-r2-hdr.efkefc', ['Texture/glow.png', 'Materials/m.efkmat'], b'h')
    efk(d / 'Fx-r2-companion.efkefc', ['Materials/zero.efkmat'], b'c')
    (d / 'Fx-r2-hdr.hdr.json').write_text(json.dumps({'version': 1, 'fallback': 'Fx-r2-ldr',
                                                      'companion': 'Fx-r2-companion'}), encoding='utf-8')
    for rel, b in (('Texture/glow.png', b'png1'), ('Model/ring.efkmodel', b'mdl'), ('Materials/m.efkmat', b'mat'),
                   ('Materials/zero.efkmat', b'zero'), ('Texture/unused-r1.png', b'old round')):
        (d / rel).parent.mkdir(parents=True, exist_ok=True)
        (d / rel).write_bytes(b)
    efk(src / 'effects' / 'Edited' / 'G' / 'Other.efkefc', ['Texture/nothere.png'])
    write_anims(src, [entry(1, 'Stock', 'HitPhysical'),
                      entry(2, 'Edited: Fx r2', 'Edited/G/Fx/r1/Fx-r2-ldr'),
                      entry(3, 'Edited: Fx r2', 'Edited/G/Fx/r1/Fx-r2-hdr', scale=60),
                      entry(4, 'Edited: Other', 'Edited/G/Other'),
                      {'id': 5, 'name': '', 'effectName': ''}], indented=False)
    write_anims(draft, [entry(1, 'Hit Physical', 'HitPhysical', name_jp='ヒット')], indented=draft_indented)
    if overlay:
        (draft / 'js').mkdir(parents=True)
        (draft / 'js' / 'reactor_hdr_overlay.js').write_text('//', encoding='utf-8')
    export.mkdir()
    return src, draft, export


def final(work, src, draft, export, *extra, ids=(2, 3)):
    out = io.StringIO()
    with redirect_stdout(out):
        code = F.main(['--ids', *map(str, ids), '--game', 'G', '--source', str(src), '--draft', str(draft),
                       '--export', str(export), '--record', str(work / 'finals.jsonl'), *extra])
    return code, out.getvalue()


def snapshot(*roots):
    return {str(p): p.read_bytes() for r in roots for p in sorted(Path(r).rglob('*')) if p.is_file()}


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--work', required=True, type=Path)
    work = p.parse_args().work.resolve()

    src, draft, export = setup(work / 'a')
    before = snapshot(src, draft, export)
    code, out = final(work / 'a', src, draft, export)
    check('final: a dry run plans and writes nothing', code == 0 and 'FINAL PLAN G Fx' in out
          and snapshot(src, draft, export) == before, out)
    check('final: the companion the sidecar names comes along without an animation',
          'Fx-r2-companion: no animation' in out, out)
    code, out = final(work / 'a', src, draft, export, '--apply')
    check('final: --apply ends FINAL OK', code == 0 and 'FINAL OK G Fx' in out, out)
    s = src / 'effects/Edited/G/Fx/r1'
    want = ['Fx-r2-ldr.efkefc', 'Fx-r2-hdr.efkefc', 'Fx-r2-hdr.hdr.json', 'Fx-r2-companion.efkefc',
            'Texture/glow.png', 'Model/ring.efkmodel', 'Materials/m.efkmat', 'Materials/zero.efkmat']
    dd, de = draft / 'effects/Edited/G/Fx/r1', export / 'G' / 'Fx'
    check('final: the draft gets every file the round uses, byte for byte, at the same path',
          all((dd / f).read_bytes() == (s / f).read_bytes() for f in want), sorted(map(str, dd.rglob('*'))))
    check('final: the backup gets them in <game>/<folder>/, effects directly',
          all((de / f).read_bytes() == (s / f).read_bytes() for f in want), sorted(map(str, de.rglob('*'))))
    check('final: a file of an older round that no effect of this one names stays behind',
          not (dd / 'Texture/unused-r1.png').exists() and not (de / 'Texture/unused-r1.png').exists())
    raw = (draft / 'data/Animations.json').read_text(encoding='utf-8')
    data = json.loads(raw)
    srcd = json.loads((src / 'data/Animations.json').read_text(encoding='utf-8'))
    check('final: the twin gets the first new slot, then the HDR effect, each copied whole',
          len(data) == 4 and data[2] == dict(srcd[2], id=2) and data[3] == dict(srcd[3], id=3), data[2:])
    check('final: the draft keeps its indented format (and its own entries untouched)',
          raw == json.dumps(data, indent=2, ensure_ascii=False) + '\n' and data[1]['name_jp'] == 'ヒット', raw[:200])
    readme = (de / 'README.txt').read_text(encoding='utf-8')
    check('final: README.txt lists each effect with its test and draft ids',
          readme.startswith(F.README_MARK) and 'test 2, draft 2' in readme and 'test 3, draft 3' in readme
          and 'no animation' in readme, readme)
    rec = [json.loads(l) for l in (work / 'a/finals.jsonl').read_text(encoding='utf-8').splitlines()]
    check('final: the run is recorded', len(rec) == 1 and rec[0]['ids'] == {'2': 2, '3': 3}, rec)
    after = snapshot(draft, export)
    code, out = final(work / 'a', src, draft, export, '--apply')
    check('final: a second run adds nothing and keeps the draft ids',
          code == 0 and 'already there: kept' in out and snapshot(draft, export) == after, out)

    # refusals: nothing written
    src, draft, export = setup(work / 'b')
    (draft / 'effects/Edited/G/Fx/r1/Texture').mkdir(parents=True)
    (draft / 'effects/Edited/G/Fx/r1/Texture/glow.png').write_bytes(b'another round')
    before = snapshot(src, draft, export)
    code, out = final(work / 'b', src, draft, export, '--apply')
    check('final: a different file of the same name in the draft is refused, nothing written',
          code == 2 and 'already there and different' in out and snapshot(src, draft, export) == before, out)
    src, draft, export = setup(work / 'c')
    before = snapshot(src, draft, export)
    code, out = final(work / 'c', src, draft, export, '--apply', ids=(3,))
    check('final: an HDR effect without its twin among --ids is refused',
          code == 2 and 'twin Fx-r2-ldr is not among --ids' in out and snapshot(src, draft, export) == before, out)
    code, out = final(work / 'c', src, draft, export, '--apply', ids=(4, 5, 99))
    check('final: a missing resource, a blank slot and an unknown id are all named',
          code == 2 and 'nothere.png' in out and 'animation 5 is blank' in out and 'animation 99' in out, out)
    src, draft, export = setup(work / 'd', overlay=False)
    code, out = final(work / 'd', src, draft, export, '--apply')
    check('final: HDR effects into a project without the HDR overlay are refused',
          code == 2 and 'reactor_hdr_overlay.js' in out, out)
    src, draft, export = setup(work / 'e')
    (draft / 'data/Animations.json').write_bytes(b'[null,{"id":1,"effectName":"HitPhysical","name":"Hit"}]')
    before = snapshot(src, draft, export)
    code, out = final(work / 'e', src, draft, export, '--apply')
    check('final: an Animations.json it cannot reproduce is refused', code == 2 and 'not touching it' in out
          and snapshot(src, draft, export) == before, out)

    # one entry per line is kept as such
    src, draft, export = setup(work / 'f', draft_indented=False)
    code, out = final(work / 'f', src, draft, export, '--apply')
    raw = (draft / 'data/Animations.json').read_bytes().decode('utf-8')
    check('final: a one-entry-per-line Animations.json gets one line per new entry',
          code == 0 and raw.count('\r\n') == 5 and raw.splitlines()[3].startswith('{"id":2,'), raw)

    # a failure part way through: the backup cannot be written, so the draft files go again
    src, draft, export = setup(work / 'g')
    (export / 'G').mkdir()
    (export / 'G' / 'Fx').write_bytes(b'a file where the folder goes')
    before = snapshot(src, draft, export)
    try:
        code, out = final(work / 'g', src, draft, export, '--apply')
        undone = False
    except OSError:
        undone = True
    check('final: a failure part way through leaves the draft as it was',
          undone and snapshot(src, draft, export) == before
          and not (draft / 'effects').exists(), sorted(map(str, draft.rglob('*'))))

    print('%d failure(s)' % fails)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
