#!/usr/bin/env python3
"""Particle pushes that ignore the animation scale (2026-12-31).

An Effekseer Gravity field (LocalForceField Type Gravity) is added to the particle's place in the world after the effect's
own scale (Effekseer.Instance.cpp), so at animation scale 150 a push written as 70 cm/s2 plays as 47, at 348 as 20, while
speeds, sizes and PVA accelerations all grow with the scale. The builders write the field at the source's strength and do
not know the scale. One effect's dots (scale 150) and another's smoke and stars (348) rose too little,
and nothing said so. Drag is a share of the speed and needs no change.

    python tools/install/pushscale.py check <effect.efkefc> --scale 150
    python tools/install/pushscale.py check --project "../ASSEMBLER TEST PROJECT" [--ids 2075,2076]
    python tools/install/pushscale.py rescale <effect.efkefc> --scale 150 --name <new stem> --out <spec.edit.json>

install.py prints the same lines as a WARNING, never a refusal: the file does not say whether its values were already
written for the scale, and an effect tuned by eye at its scale is right as it is. check reads only; it exits 1 when a push
plays at another strength than written, and names each push with how far it carries a particle over its longest life, as
written and as played (in effect units at scale 100; a builder's unit is 40 cm at its usual 0.025). rescale writes an `edit`
spec with every Gravity value x scale / 100: run it once, on values written for scale 100 (twin and companion too).

The values are read from the file's own editor data, exactly: `dump` rounds a vector to three decimals, and these pushes are
around 0.0002.
"""
import argparse
import json
import struct
import sys
import zlib
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / 'tools/install') not in sys.path:
    sys.path.append(str(ROOT / 'tools/install'))
import bakedscale  # noqa: E402

TOLERANCE = bakedscale.TOLERANCE
GRAVITY = '8'           # LocationAbsValues.cs LocalForceFieldType
ERRORS = (OSError, ValueError, KeyError, struct.error, zlib.error)


class Push:
    """One Gravity field: the node's path (as `edit` and `dump` give it) and name, the field's number, its three values, and the node's longest life in frames."""

    def __init__(self, path, name, field, value, life):
        self.path, self.name, self.field, self.value, self.life = path, name, field, value, life

    def carry(self):
        """How far the push carries a particle over its life, effect units, as written."""
        return 0.5 * sum(v * v for v in self.value) ** 0.5 * self.life ** 2


def project(effect):
    """The editor project an .efkefc carries (its EDIT chunk; EfkEfc.cs EfkEfcXml.Decompress), as an element tree."""
    b, i = Path(effect).read_bytes(), 8
    if b[:4] != b'EFKE':
        raise ValueError('%s is no .efkefc' % effect)
    while b[i:i + 4] != b'EDIT':
        i += 8 + struct.unpack_from('<I', b, i + 4)[0]
    d, at = zlib.decompress(b[i + 8:i + 8 + struct.unpack_from('<I', b, i + 4)[0]]), 0

    def take(fmt, size):
        nonlocal at
        at += size
        return struct.unpack_from(fmt, d, at - size)[0]

    def table():
        nonlocal at
        out = {}
        for _ in range(take('<h', 2)):
            n = take('<h', 2)
            at += n
            text = d[at - n:at].decode('utf-8')
            out[take('<h', 2)] = text
        return out
    keys, values = table(), table()

    def fill(e):
        for _ in range(take('<h', 2)):
            c = ET.SubElement(e, keys[take('<h', 2)])
            if take('<i', 4) > 0:
                c.text = values[take('<h', 2)]
            if take('<i', 4) > 0:
                fill(c)
    doc = ET.Element('doc')
    fill(doc)
    return doc.find('EffekseerProject')


def _life(node):
    """The node's longest life in frames (default 100; only what differs from the default is stored)."""
    e = node.find('CommonValues/Life')
    return max(float(e.findtext(k) or 0) for k in ('Center', 'Max')) or 100.0 if e is not None else 100.0


def read(effect):
    """The effect's Gravity fields, of undrawn nodes too: those carry what hangs under them."""
    out = []

    def walk(node, path):
        for i, n in enumerate(node.findall('Children/Node')):
            p = '%s/%d' % (path, i) if path else str(i)
            for k in (1, 2, 3, 4):
                f = n.find('LocationAbsValues/LocalForceField%d' % k)
                if f is not None and f.findtext('Type') == GRAVITY:
                    out.append(Push(p, n.findtext('Name') or 'Node', k,
                                    [float(f.findtext('Gravity/Gravity/' + a) or 0) for a in 'XYZ'], _life(n)))
            walk(n, p)
    walk(project(effect).find('Root'), '')
    return out


def names(found):
    n = {}
    for x in found:
        n[x.name] = n.get(x.name, 0) + 1
    out = [k + (' x%d' % v if v > 1 else '') for k, v in n.items()]
    return ', '.join(out[:8]) + (' and %d more' % (len(out) - 8) if len(out) > 8 else '')


def carries(found, scale):
    """One line per differing push: the way over the longest life, written and played."""
    seen = {}
    for x in found:
        c = x.carry()
        seen.setdefault((x.name, round(c, 3)), []).append(x)
    return ['  %s%s: %.3g units over %d frames written, %.3g played' % (
        n, ' x%d' % len(v) if len(v) > 1 else '', c, v[0].life, c * 100 / scale) for (n, c), v in seen.items()]


def mismatch(found, scale):
    """The line saying what plays at another strength at this scale (per cent), or None."""
    if not found or abs(scale / 100 - 1) <= TOLERANCE:
        return None
    return ('PUSH SCALE: %d node(s) hold a Gravity field, which ignores the animation scale: at %g it plays at %.0f %% of the '
            'strength written, unless the values were written x%g for it (%s)'
            % (len(found), scale, 1e4 / scale, round(scale / 100, 2), names(found)))


def check_project(project, ids=None):
    rows = json.loads((Path(project) / 'data/Animations.json').read_text(encoding='utf-8'))
    seen, bad, n = {}, 0, 0
    for e in rows:
        if not e or not e.get('effectName') or (ids and e['id'] not in ids):
            continue
        scale = bakedscale.number(e.get('scale', 100)) or 100
        f = Path(project) / 'effects' / (e['effectName'] + '.efkefc')
        if abs(scale / 100 - 1) <= TOLERANCE or not f.is_file():
            continue
        if f not in seen:
            try:
                seen[f] = read(f)
            except ERRORS as ex:
                print('animation %d %s: CANNOT TELL, unreadable: %s' % (e['id'], e['effectName'], (str(ex).splitlines() or [''])[0][:160]))
                seen[f] = []
        n += 1
        line = mismatch(seen[f], scale)
        if line:
            bad += 1
            print('animation %d %s: %s' % (e['id'], e['effectName'], line))
            print('\n'.join(carries(seen[f], scale)))
    print('PUSH SCALE: %d animation(s) away from scale 100 read, %d with a push that plays at another strength' % (n, bad))
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('check')
    c.add_argument('effect', nargs='?', type=Path)
    c.add_argument('--scale', type=float, help='the animation scale (per cent) the effect plays at')
    c.add_argument('--project', type=Path)
    c.add_argument('--ids', help='only these animations, comma-separated')
    r = sub.add_parser('rescale')
    r.add_argument('effect', type=Path)
    r.add_argument('--scale', type=float, required=True)
    r.add_argument('--name', required=True, help='the new effect\'s name, in the spec')
    r.add_argument('--out', type=Path, required=True, help='the edit spec to write')
    a = ap.parse_args(argv)
    if a.cmd == 'check' and a.project:
        return 1 if check_project(a.project, {int(x) for x in a.ids.split(',')} if a.ids else None) else 0
    if not a.effect or not a.scale or a.scale <= 0:
        ap.error('give an effect and its --scale (above 0), or --project')
    try:
        found = read(a.effect)
    except ERRORS as ex:
        print('UNREADABLE %s: %s' % (a.effect, ex))
        return 2
    if a.cmd == 'rescale':
        if not found:
            print('RESCALE: no Gravity field, no spec written')
            return 0
        ops = {}
        for x in found:
            ops.setdefault(x.path, (x.name, {}))[1]['LocationAbsValues/LocalForceField%d/Gravity/Gravity' % x.field] = [
                round(v * a.scale / 100, 7) for v in x.value]
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps({'//': '%s with its pushes x%g for animation scale %g (tools/install/pushscale.py)'
                                           % (a.effect.name, a.scale / 100, a.scale), 'source': str(a.effect.resolve()), 'name': a.name,
                                     'edits': [{'node': p, 'expect': n, 'set': s} for p, (n, s) in ops.items()]}, indent=1),
                         encoding='utf-8')
        print('RESCALE OK: %d push(es) x%g, spec %s' % (len(found), a.scale / 100, a.out))
        return 0
    line = mismatch(found, a.scale)
    print(line or 'OK %s at scale %g: %d node(s) with a Gravity field' % (a.effect.name, a.scale, len(found)))
    if line:
        print('\n'.join(carries(found, a.scale)))
    return 1 if line else 0


if __name__ == '__main__':
    sys.exit(main())
