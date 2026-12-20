#!/usr/bin/env python3
"""The animation scale an effect's scale-ignoring sprites were sized for, against the scale it plays at (2026-12-19).

tools/effectjob/widths.py draws some sprites through a copy with CommonValues/ScaleEffectType NotBind, which takes no
scale from above: not its ancestors', not the animation's. The copy's own size therefore already holds install.scale / 100
x the ancestors' fixed scales. tools/effectjob/camoffset.py does the same to the quads it builds in the vertex stage. A
new animation scale given afterwards (install.py --scale, or a hand-made round) moves every other layer and leaves those
at their old size: a round built for 182 and installed at 150 drew its rising dots and impact sparks 1.21x too large,
its twin for all enemies (148 at 100) 1.48x, and nothing said so (README § Installing an effect into a game project).

    python tools/install/bakedscale.py check <effect.efkefc> --scale 150
    python tools/install/bakedscale.py check --project "../ASSEMBLER TEST PROJECT" [--ids 2281,2282]
    python tools/install/bakedscale.py rescale <effect.efkefc> --scale 150 --name <new stem> --out <spec.edit.json>
        [--include NAME,...] [--leave NAME,...]

install.py runs the check on every install and refuses a mismatch (--baked-scale-ok "<reason>" passes it). check exits 1
on a mismatch; it reads only. How each sprite's scale is read:
- a copy under its undrawn original of the same name (widths.py's spawn-turn copies and per-particle holders: one
  particle, offset 0), or under a holder `off_<name>` whose undrawn original stands beside it: the copy's size /
  the original's / the fixed scales above the original. A size camoffset.py moved into Custom Data 2 is read there;
- a bound sprite whose material builds its quad (camoffset.py, `vcoH` in the code): the factor in the material / the
  fixed scales above it;
- anything else that ignores the scale prints CANNOT TELL and is never refused: a sprite made NotBind where it stood has
  no original to compare with (widths.py on a sprite without an offset, and most pack effects, which mean it), an
  ancestor with an animated scale puts its average into the copy, a hand-edited size no longer follows the original's.

rescale writes an `edit` spec that brings the copies it can tell from the scale each was sized for to --scale. It refuses
(exit 1) while the effect holds sprites it cannot tell or cannot rewrite, until each is named: --include NAME
rescales those by the same factor, --leave NAME leaves them. A quad factor inside a material needs a rebuild with the new
install.scale. It moves sizes only: a mip bias or a pixel spacing fitted at the old size stays as it was.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for d in ('tools', 'tools/effectjob', 'tools/hlslcheck'):
    if str(ROOT / d) not in sys.path:
        sys.path.append(str(ROOT / d))
import efkdump  # noqa: E402
import efktool  # noqa: E402

TOLERANCE = 0.03        # a share of the installed scale; the copies' sizes are rounded to 4-6 decimals
INHERIT = ('Already', 'WhenCreating')
QUAD = re.compile(r'vcoH\s*=\s*customData2\.(?:xy|xx)\s*\*\s*\$F2\$\(\s*(-?[\d.eE+-]+)\s*,\s*(-?[\d.eE+-]+)\s*\)')
NUM = r'-?\d[\d.]*(?:[eE][+-]?\d+)?'
CD2 = 'RendererCommonValues/CustomData2/'


class Sprite:
    """One sprite that ignores the animation scale. sized: the scale / 100 its size was made for, or None with why.
    where: 'size' (its ScalingValues), 'custom' (Custom Data 2) or 'material' (a factor in its material)."""

    def __init__(self, path, name, sized=None, why=None, where='size'):
        self.path, self.name, self.sized, self.why, self.where = path, name, sized, why, where


def _nums(v):
    """The numbers of a dump value: a range or tuple's members, an fcurve's key values (not their times)."""
    v = (v or '').strip()
    if v.startswith('fcurve['):
        v = re.sub(r'(?<=[\[ ])%s:' % NUM, '', v)
    return [float(x) for x in re.findall(NUM, v.replace('..', ' '))]


def _range(v):
    n = _nums(v)
    return n * 2 if len(n) == 1 else n


def _size(n, custom=False):
    """(X values, Y values) of a sprite's own size, one value per range end / key in a fixed order, so that two nodes of
    one kind compare value by value; or None for a kind this does not read."""
    if custom:
        t = n.get(CD2 + 'CustomData', 'None')
        if t == 'Fixed2D':
            v = _nums(n.get(CD2 + 'Fixed'))
            return ([v[0]] * 2, [v[1]] * 2) if len(v) == 2 else None
        if t == 'Random2D':
            return tuple(_range(n.get(CD2 + 'Random/' + a)) for a in 'XY')
        if t == 'Easing2D':
            return tuple(sum((_range(n.get(CD2 + 'Easing/%s/%s' % (q, a))) for q in ('Start', 'End')), []) for a in 'XY')
        if t == 'FCurve2D':
            return tuple(_nums(n.get(CD2 + 'FCurve/' + a)) for a in 'XY')
        return None
    t, pre = n.get('ScalingValues/Type', 'Fixed'), 'ScalingValues/'
    if t == 'Fixed':
        v = _nums(n.get(pre + 'Fixed/Scale'))
        return ([v[0]] * 2, [v[1]] * 2) if len(v) == 3 else None
    if t == 'PVA':
        return tuple(_range(n.get(pre + 'PVA/Scale/' + a)) for a in 'XY')
    if t == 'SinglePVA':
        return (_range(n.get(pre + 'SinglePVA/Scale')),) * 2
    if t in ('Easing', 'SingleEasing'):
        parts = ['Start', 'End'] + (['Middle'] if n.get(pre + t + '/IsMiddleEnabled') == 'true' else [])
        return tuple(sum((_range(n.get(pre + t + '/' + q + ('/' + a if t == 'Easing' else ''))) for q in parts), [])
                     for a in 'XY')
    if t == 'FCurve':
        return tuple(_nums(n.get(pre + 'FCurve/FCurve/' + a)) for a in 'XY')
    return None


def _factor(drawn, original):
    """The one factor from original's values to drawn's, or None when no single one fits (a size edited afterwards)."""
    top = max((abs(v) for v in original), default=0.0)
    if len(drawn) != len(original) or not drawn or top < 1e-9:
        return None
    f = sum(d * o for d, o in zip(drawn, original)) / sum(o * o for o in original)
    return f if all(abs(d - f * o) <= 0.01 * abs(f) * top for d, o in zip(drawn, original)) and f > 1e-9 else None


def _chain(path):
    p = path.split('/')
    return ['/'.join(p[:i]) for i in range(1, len(p) + 1)]


def _above(nodes, path):
    """((X, Y), None): the fixed scales above `path` that reach it (a mirror's sign dropped), or (None, why)."""
    sx = sy = 1.0
    for p in _chain(path)[:-1]:
        n = nodes[p]
        if n.get('CommonValues/ScaleEffectType', 'Already') not in INHERIT:
            return None, 'it hangs under %s %s, which ignores the scale itself' % (p, n.name)
        if n.get('ScalingValues/Type', 'Fixed') != 'Fixed':
            return None, '%s %s above it has an animated scale (%s), whose average its size may hold' % (
                p, n.name, n.get('ScalingValues/Type'))
        v = _nums(n.get('ScalingValues/Fixed/Scale'))
        sx, sy = sx * abs(v[0]), sy * abs(v[1])
    return ((sx, sy), None) if min(sx, sy) > 1e-9 else (None, 'a node above it has scale 0')


def _hidden(n):
    return n.get('IsRendered', 'true') == 'false'


def _not_bound(n):
    return n.get('CommonValues/ScaleEffectType', 'Already') == 'NotBind'


def _children(nodes, path):
    return [p for p in nodes if p.startswith(path + '/') and p.count('/') == path.count('/') + 1]


def _original(nodes, path):
    """The undrawn original whose size `path` (a NotBind sprite) is a scaled copy of, or None."""
    n = nodes[path]
    if '/' not in path:
        return None
    up = path.rsplit('/', 1)[0]
    if nodes[up].name == n.name and _hidden(nodes[up]):
        # widths.py's copy: one particle at offset 0, born with its carrier. A pack's own nested nodes can share a name
        # too (15 sprites at random offsets, once)
        loc = _nums(n.get('LocationValues/Fixed/Location'))
        return up if n.get('CommonValues/MaxGeneration') == '1' and n.get('LocationValues/Type') == 'Fixed' \
            and not any(loc) else None
    if nodes[up].name == 'off_' + n.name and '/' in up:
        # the offset moved onto a holder added after its siblings, in the originals' order; the original stands beside it,
        # undrawn. Undrawn carriers of the copies above share the name but hold their copy as a child
        level = _children(nodes, up.rsplit('/', 1)[0])
        holders = [p for p in level if nodes[p].name == nodes[up].name]
        olds = [p for p in level if nodes[p].name == n.name and _hidden(nodes[p])
                and not any(nodes[c].name == n.name and _not_bound(nodes[c]) for c in _children(nodes, p))]
        if len(olds) == len(holders):
            return olds[holders.index(up)]
    return None


def _quad_factor(n, folder, cache):
    """(x, y) of camoffset.py's quad in the node's file material, or None (no such material; not on disk)."""
    f = n.get('RendererCommonValues/MaterialFile/Path', '').strip('"')
    if n.get('RendererCommonValues/Material') != 'File' or not f.lower().endswith('.efkmat'):
        return None
    f = f.replace('\\', '/').rsplit('/', 1)[-1]
    if f not in cache:
        cache[f] = None
        src = Path(folder) / 'Materials' / f
        data = src.read_bytes() if src.is_file() else b''
        if b'vcoH' in data:
            from hlslcheck import parse_efkmat
            m = QUAD.search(parse_efkmat(data)['code'])
            cache[f] = (float(m.group(1)), float(m.group(2))) if m else None
    return cache[f]


def _one(factors, above):
    """(scale / 100, None) from the X and Y factors and the scales above, or (None, why)."""
    x, y = factors[0] / above[0], factors[1] / above[1]
    if abs(x / y - 1) > TOLERANCE:
        return None, 'its width and height hold different scales (%.3g, %.3g)' % (x, y)
    return (x + y) / 2, None


def sprites(nodes, folder):
    """[Sprite] of every drawn sprite that ignores the animation scale. nodes: efkdump.read; folder: where the effect
    lies (its Materials/)."""
    out, cache = [], {}
    for p, n in nodes.items():
        if n.get('DrawingValues/Type') != 'Sprite' or _hidden(n):
            continue
        quad = _quad_factor(n, folder, cache)
        if not _not_bound(n):
            if quad:
                above, why = _above(nodes, p)
                sized, why = _one(quad, above) if above else (None, why)
                out.append(Sprite(p, n.name, sized, why, 'material'))
            elif any(_not_bound(nodes[q]) for q in _chain(p)[:-1]):
                out.append(Sprite(p, n.name, None, 'a node above it ignores the scale (NotBind)'))
            continue
        where = 'custom' if quad else 'size'
        src, sized, why = _original(nodes, p), None, None
        if src is None:
            why = 'it has no undrawn original to compare its size with'
        else:
            above, why = _above(nodes, src)
            if above and nodes[src].get('CommonValues/ScaleEffectType', 'Already') not in INHERIT:
                why = 'its original %s ignores the scale itself' % src
            elif above:
                a, b = _size(n, bool(quad)), _size(nodes[src])
                f = [_factor(*ab) for ab in zip(a, b)] if a and b else [None, None]
                if None in f:
                    why = 'its size is not its original\'s times one factor (edited afterwards, or of another kind)'
                else:
                    sized, why = _one([v * q for v, q in zip(f, quad or (1.0, 1.0))], above)
        out.append(Sprite(p, n.name, sized, why, where))
    return out


def off(found, scale):
    """The sprites sized for another scale than `scale` (per cent)."""
    return [s for s in found if s.sized is not None and abs(s.sized * 100.0 / scale - 1) > TOLERANCE]


def _groups(items, key):
    """[(key, 'name xN (paths)')] with sprites of one name and key on one line."""
    g = {}
    for s in items:
        g.setdefault((key(s), s.name), []).append(s.path)
    return [(k, '%s%s (%s%s)' % (nm, ' x%d' % len(ps) if len(ps) > 1 else '', ', '.join(ps[:3]),
                                 ', ...' if len(ps) > 3 else '')) for (k, nm), ps in g.items()]


def cannot_tell(found, limit=4):
    """One line per reason for the sprites whose scale cannot be read."""
    by = {}
    for k, text in _groups([s for s in found if s.sized is None], lambda s: s.why):
        by.setdefault(k, []).append(text)
    return ['CANNOT TELL which scale these were sized for: %s%s: %s'
            % ('; '.join(v[:limit]), ' and %d more' % (len(v) - limit) if len(v) > limit else '', k) for k, v in by.items()]


def mismatch(found, scale):
    """The lines naming every sprite sized for another scale, or []."""
    return ['  %s: sized for scale %d, played at %g: drawn x%.2f of the size it was built for'
            % (text, k, scale, k / scale) for k, text in _groups(off(found, scale), lambda s: round(s.sized * 100))]


def summary(found):
    told = sorted({round(s.sized * 100) for s in found if s.sized is not None})
    return '%d sprite(s) ignore the animation scale%s' % (
        len(found), ', sized for %s' % ' / '.join('%d' % t for t in told) if told else '')


def read(effect):
    """The sprites of a saved effect; raises efkdump.DumpError / OSError / ValueError when it cannot be read."""
    effect = Path(effect)
    return sprites(efkdump.read(efktool.for_file(effect), effect), effect.parent)


def number(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None


def check_project(project, ids=None, out=print):
    """Every animation of a project (or `ids`) against its effect; returns how many are off. Reads only."""
    from concurrent.futures import ThreadPoolExecutor
    project = Path(project)
    anims = [e for e in json.loads((project / 'data/Animations.json').read_text(encoding='utf-8-sig'))
             if e and e.get('effectName') and (ids is None or e['id'] in ids)]
    files = {}
    for e in anims:
        f = project / 'effects' / (e['effectName'] + '.efkefc')
        if f.is_file():
            files.setdefault(f, []).append(e)

    def one(f):
        try:
            return read(f)
        except (efkdump.DumpError, OSError, ValueError) as ex:
            return str(ex).splitlines()[0][:160]
    bad = told = 0
    with ThreadPoolExecutor(6) as ex:
        for (f, es), found in zip(files.items(), ex.map(one, files)):
            for e in es:
                head = '%d %s' % (e['id'], e.get('name', '')[:60])
                scale = number(e.get('scale', 100))
                if isinstance(found, str):
                    out('UNREADABLE %s: %s' % (head, found))
                    continue
                if not found or not scale:
                    continue
                wrong = mismatch(found, scale)
                told += any(s.sized is not None for s in found)
                bad += bool(wrong)
                out('%s %s at scale %g: %s' % ('BAKED SCALE' if wrong else 'OK', head, scale, summary(found)))
                for line in wrong + ['  ' + c for c in cannot_tell(found)]:
                    out(line)
    out('%d effect(s) read, %d animation(s) with sprites sized for a scale, %d at another scale' % (len(files), told, bad))
    return bad


def _scaled_op(s, n, f):
    """The `edit` op multiplying sprite s's own size by f, or raises ValueError."""
    import widths as WD         # needs numpy; the check does not
    op = {'node': s.path, 'expect': n.name}
    if s.where == 'material':
        raise ValueError('its size factor is inside its material: rebuild with the new install.scale')
    if s.where == 'custom':
        t, st = n.get(CD2 + 'CustomData'), {}
        mul = lambda k: [round(x * f, 6) for x in _range(n[k])]  # noqa: E731
        if t == 'Fixed2D':
            st[CD2 + 'Fixed'] = [round(x * f, 6) for x in _nums(n[CD2 + 'Fixed'])]
        elif t == 'Random2D':
            st = {CD2 + 'Random/' + a: mul(CD2 + 'Random/' + a) for a in 'XY'}
        elif t == 'Easing2D':
            st = {k: mul(k) for k in (CD2 + 'Easing/%s/%s' % (q, a) for q in ('Start', 'End') for a in 'XY')}
        else:
            raise ValueError('its size is a %s in Custom Data 2' % t)
        return dict(op, set=st)
    if n.get('ScalingValues/SingleEasing/IsMiddleEnabled') == 'true' and n.get('ScalingValues/Type') == 'SingleEasing':
        raise ValueError('its size is a SingleEasing with a middle')
    if n.get('ScalingValues/Type') == 'FCurve':
        if any('..' in n.get('ScalingValues/FCurve/FCurve/' + a, '') for a in 'XY'):
            raise ValueError('its size curve has random keys')
        keys = WD._fcurve_keys(n, f)
        if not keys:
            raise ValueError('its size curve is not sampled at 1')
        return dict(op, keys=keys)
    st = WD._scaled(n, f)
    if st is None:
        raise ValueError('its size is %s' % n.get('ScalingValues/Type'))
    return dict(op, set=st)


def rescale_ops(nodes, found, scale, include=(), leave=()):
    """(ops, lines, problems): `edit` ops bringing each sprite's size to `scale` (per cent)."""
    told = sorted(s.sized for s in found if s.sized is not None)
    ops, lines, problems = [], [], []
    missing = (set(include) | set(leave)) - {s.name for s in found}
    if missing:
        problems.append('no scale-ignoring sprite is called ' + ', '.join(sorted(missing)))
    for s in found:
        who = '%s %s' % (s.path, s.name)
        if s.name in leave:
            lines.append('LEFT %s: --leave' % who)
            continue
        sized = s.sized
        if sized is None:
            if s.name not in include:
                problems.append('%s: %s (--include or --leave %s)' % (who, s.why, s.name))
                continue
            if not told or told[-1] / told[0] > 1 + TOLERANCE:
                problems.append('%s: --include needs the other copies to agree on one scale (%s)' % (
                    who, ' / '.join('%d' % t for t in sorted({round(t * 100) for t in told})) or 'none can be told'))
                continue
            sized = sum(told) / len(told)
        if abs(sized * 100 / scale - 1) < 0.002:
            lines.append('KEPT %s: already sized for %g' % (who, scale))
            continue
        f = scale / 100.0 / sized
        try:
            ops.append(_scaled_op(s, nodes[s.path], f))
            lines.append('RESCALED %s x%.4f (%.4g -> %g)' % (who, f, sized * 100, scale))
        except ValueError as ex:
            problems.append('%s: %s%s' % (who, ex, '' if s.where == 'material' else ' (--leave %s)' % s.name))
    return ops, lines, problems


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
    r.add_argument('--include', default='', help='names whose scale cannot be told, rescaled by the others\' factor')
    r.add_argument('--leave', default='', help='names left at their size')
    a = ap.parse_args(argv)
    if a.cmd == 'check' and a.project:
        return 1 if check_project(a.project, {int(x) for x in a.ids.split(',')} if a.ids else None) else 0
    if not a.effect or not a.scale or a.scale <= 0:
        ap.error('give an effect and its --scale (above 0), or --project')
    effect = a.effect.resolve()
    try:
        nodes = efkdump.read(efktool.for_file(effect), effect)
    except (efkdump.DumpError, OSError, ValueError) as ex:
        print('UNREADABLE %s: %s' % (effect, ex))
        return 2
    found = sprites(nodes, effect.parent)
    if a.cmd == 'check':
        wrong = mismatch(found, a.scale)
        print('%s %s at scale %g: %s' % ('BAKED SCALE' if wrong else 'OK', effect.name, a.scale, summary(found)))
        for line in wrong + ['  ' + t for t in cannot_tell(found)]:
            print(line)
        return 1 if wrong else 0
    names = lambda t: [x.strip() for x in t.split(',') if x.strip()]  # noqa: E731
    ops, lines, problems = rescale_ops(nodes, found, a.scale, names(a.include), names(a.leave))
    print('\n'.join(lines))
    if problems:
        print('RESCALE REFUSED, no spec written:\n' + '\n'.join('  ' + p for p in problems))
        return 1
    if not ops:
        print('RESCALE: nothing to change, no spec written')
        return 0
    spec = {'//': '%s with its scale-ignoring sprites sized for animation scale %g (tools/install/bakedscale.py)'
                  % (effect.name, a.scale), 'source': str(effect), 'name': a.name, 'edits': ops}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(spec, indent=1), encoding='utf-8')
    print('RESCALE OK: %d sprite(s), spec %s' % (len(ops), a.out))
    side = effect.with_name(effect.stem + '.hdr.json')
    if side.is_file():
        print('  an HDR effect: copy %s beside the spec as %s, and rescale its twin and companion too'
              % (side.name, re.sub(r'(\.edit)?\.json$', '', a.out.name) + '.hdr.json'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
