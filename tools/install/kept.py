#!/usr/bin/env python3
"""Which installed rounds the kept-effects baseline covers, and an HDR fallback that names another round.

    python tools/install/kept.py uncovered [--project P] [--under Edited/BD2] [--ids 2296 2297] [--kept K]
    python tools/install/kept.py fallbacks [--project P] [--under Edited/]

Two faults this guards (2026-12-21): none of the eleven BD2 rounds installed in the test project was on the kept list
(their builds were task-folder scripts and hand post-steps, so a builder change could alter them unseen), and
Glow r15's HDR sidecar fell back to the older round r12's graded twin, so with HDR off the game played r12.

`uncovered` reads the project's Animations.json. Each animation under --under (default Edited/) plays an effect, and
an HDR effect's sidecar adds the graded twin (`fallback`) and the companion it names: these files are the round. A
file is COVERED when a kept entry compares it (tools/effectjob/baseline.py): a manifest entry's install dest per
variant and the companion beside it (`<final name without -hdr>-companion`), a chain entry's `outputs` dests. Guard
entries (a manifest without install) cover nothing installed. A round no entry covers may be listed with its reason
in kept-exempt.json beside the kept list: [{"effects": ["Edited/MyGlow/*", ...], "reason": "..."}] (fnmatch
patterns on the effect name). One line per animation: COVERED / EXEMPT (reason) / UNCOVERED (the files no entry
covers); exit 1 when any is UNCOVERED. install.py warns on an uncovered round, final.py refuses one.

`fallbacks` lists every installed HDR sidecar whose fallback names another round (other_round): exit 1 when any.
A round token is a name part, split at '-', that holds a digit (r15, m9, g1026c2, t15, Glow1). The fallback is
another round's when it holds a token the HDR effect's name lacks: Glow-r15-hdr's Glow-r12 (r12). A twin
named without a round (X-graded, X-ldr) passes; so does a fallback with fewer tokens (Glow1-r6sh for
Glow1-r6sh-t15-hdr, the same round with a tilt added to the HDR effect only). install.py and final.py refuse such a
fallback unless --other-round-fallback gives the reason.
Standard library only.
"""
import argparse, fnmatch, json, sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
KEPT = ROOT / 'out' / 'edits' / 'kept-baseline-20261125' / 'kept.json'
EXEMPT_NAME = 'kept-exempt.json'


def repo_path(p):
    q = Path(str(p))
    return q if q.is_absolute() else ROOT / q


def _norm(name):
    name = str(name).replace('\\', '/').strip('/')
    return name[:-len('.efkefc')] if name.lower().endswith('.efkefc') else name


def _under(name, under):
    """name lies in the folder `under` (whole folder names: Edited/BD2 is not Edited/MyGlow)."""
    u = _norm(under)
    return not u or _norm(name) == u or _norm(name).startswith(u + '/')


def round_tokens(name):
    """The name parts (split at '-') of an effect's leaf that hold a digit."""
    leaf = _norm(name).rsplit('/', 1)[-1]
    return {p for p in leaf.split('-') if any(c.isdigit() for c in p)}


def other_round(hdr_name, fallback):
    """The fallback's round tokens the HDR effect's name lacks, sorted ([] when it is this round's twin)."""
    return sorted(round_tokens(fallback) - round_tokens(hdr_name))


def beside(effect, name):
    """A sidecar's fallback or companion name as an effect name under effects/: a name with '/' is from effects/,
    else it sits in the effect's own folder (install.py's rule)."""
    name = _norm(name)
    if '/' in name:
        return name
    parent = str(PurePosixPath(_norm(effect)).parent)
    return name if parent in ('', '.') else parent + '/' + name


def _within(project, path):
    """`path` (an installed .efkefc) as an effect name under <project>/effects/, or None for another project."""
    try:
        return _norm(Path(path).resolve().relative_to((Path(project) / 'effects').resolve()).as_posix())
    except ValueError:
        return None


def covered(kept_file, project):
    """{effect name under effects/: kept entry name} for every installed file a kept entry of kept_file compares,
    in `project` (a project the manifests do not install into is covered by none)."""
    out = {}
    for e in json.loads(Path(kept_file).read_text(encoding='utf-8')):
        if e.get('chain'):
            c = json.loads(repo_path(e['chain']).read_text(encoding='utf-8'))
            if not c.get('project') or Path(repo_path(c['project'])).resolve() != Path(project).resolve():
                continue
            for o in c.get('outputs') or []:
                out.setdefault(_norm(o['dest']), e['name'])
            continue
        try:
            m = json.loads(repo_path(e['manifest']).read_text(encoding='utf-8'))
        except (OSError, ValueError, KeyError):
            continue
        ins = m.get('install') or {}
        if not ins.get('project') or not ins.get('dest'):
            continue                   # a guard: its reference is the manifest's own build
        nb = sum(len(s.get('builds') or []) for s in m.get('systems') or [])
        for v in e.get('variants') or list(m.get('variants') or {'main': {}}):
            dest = _within(project, repo_path(ins['project']) / 'effects' /
                           (ins['dest'].replace('{variant}', v).strip('/\\') + '.efkefc'))
            if dest is None:
                continue
            out.setdefault(dest, e['name'])
            final = ((m.get('combine') or {}).get('name') or '').replace('{variant}', v) if (
                nb > 1 or (m.get('combine') or {}).get('name')) else m['systems'][0]['builds'][0]['name']
            if final:
                out.setdefault(beside(dest, final.removesuffix('-hdr') + '-companion'), e['name'])
    return out


def exemptions(kept_file):
    """[(pattern, reason)] from kept-exempt.json beside the kept list ([] when there is none)."""
    f = Path(kept_file).with_name(EXEMPT_NAME)
    if not f.is_file():
        return []
    rows = []
    for r in json.loads(f.read_text(encoding='utf-8')):
        reason = (r.get('reason') or '').strip()
        if len(reason.split()) < 2:
            raise ValueError('%s: every exemption needs a reason in words: %r' % (f, r))
        rows += [(_norm(p), reason) for p in r.get('effects') or []]
    return rows


def exempt_reason(name, rows):
    for pat, why in rows:
        if fnmatch.fnmatchcase(_norm(name), pat):
            return why
    return None


def round_files(project, effect):
    """[(effect name, role)] of the round an animation plays: the effect, and for an HDR effect the twin and
    companion its sidecar names."""
    effect = _norm(effect)
    files = [(effect, 'effect')]
    side = Path(project) / 'effects' / (effect + '.hdr.json')
    if side.is_file():
        try:
            d = json.loads(side.read_text(encoding='utf-8'))
        except ValueError:
            d = {}
        if d.get('fallback'):
            files.append((beside(effect, d['fallback']), 'twin'))
        if d.get('companion'):
            files.append((beside(effect, d['companion']), 'companion'))
    return files


def animations(project):
    data = json.loads((Path(project) / 'data' / 'Animations.json').read_text(encoding='utf-8'))
    return [e for e in data if e and e.get('effectName')]


def check_round(project, effect, kept_file=KEPT, cover=None, rows=None):
    """(status, detail) for the round `effect` plays: ('COVERED', entry names), ('EXEMPT', reason),
    ('UNCOVERED', [names no entry covers]) or ('NO KEPT LIST', path)."""
    if not Path(kept_file).is_file():
        return 'NO KEPT LIST', str(kept_file)
    cover = covered(kept_file, project) if cover is None else cover
    rows = exemptions(kept_file) if rows is None else rows
    files = [f for f, _ in round_files(project, effect)]
    missing = [f for f in files if f not in cover]
    if not missing:
        return 'COVERED', sorted({cover[f] for f in files})
    why = [exempt_reason(f, rows) for f in missing]
    if all(why):
        return 'EXEMPT', '; '.join(sorted(set(why)))
    return 'UNCOVERED', [f for f, w in zip(missing, why) if not w]


def uncovered_lines(project, kept_file=KEPT, under='Edited/', ids=None):
    """(lines, counts) for `uncovered`."""
    cover, rows = covered(kept_file, project), exemptions(kept_file)
    lines, counts = [], {'COVERED': 0, 'EXEMPT': 0, 'UNCOVERED': 0}
    for e in animations(project):
        if ids and e['id'] not in ids:
            continue
        if not ids and not _under(e['effectName'], under):
            continue
        st, d = check_round(project, e['effectName'], kept_file, cover, rows)
        counts[st] += 1
        detail = ', '.join(d) if st == 'COVERED' else d if st == 'EXEMPT' else 'no kept entry for %s' % ', '.join(d)
        lines.append('%s %d %s: %s' % (st, e['id'], _norm(e['effectName']), detail))
    return lines, counts


def fallback_lines(project, under='Edited/'):
    """['STAND-IN <hdr effect>: fallback <name> is another round (<tokens>)'] for every installed sidecar under."""
    out = []
    eff = Path(project) / 'effects'
    for side in sorted(eff.rglob('*.hdr.json')):
        name = _norm(side.relative_to(eff).as_posix()[:-len('.hdr.json')])
        if not _under(name, under):
            continue
        try:
            fb = json.loads(side.read_text(encoding='utf-8')).get('fallback') or ''
        except ValueError:
            continue
        toks = other_round(name, fb)
        if toks:
            out.append('STAND-IN %s: fallback %s is another round (%s)' % (name, fb, ', '.join(toks)))
    return out


def default_project():
    import subprocess
    r = subprocess.run(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'], cwd=str(ROOT),
                       capture_output=True, text=True)
    base = Path(r.stdout.strip()).parent.parent if r.returncode == 0 and r.stdout.strip() else ROOT.parent
    return base / 'ASSEMBLER TEST PROJECT'


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('command', choices=('uncovered', 'fallbacks'))
    p.add_argument('--project', type=Path, help='the game project (default: ASSEMBLER TEST PROJECT beside the repository)')
    p.add_argument('--kept', type=Path, default=KEPT, help='the kept list (default %(default)s)')
    p.add_argument('--under', default='Edited/', help='effect names starting with this (default %(default)s)')
    p.add_argument('--ids', type=int, nargs='+', help='uncovered: only these animations')
    a = p.parse_args(argv)
    project = a.project or default_project()
    if a.command == 'fallbacks':
        lines = fallback_lines(project, a.under)
        for l in lines:
            print(l)
        print('FALLBACKS %s: %d HDR effect(s) under %s fall back to another round' % (
            'CLEAN' if not lines else 'STAND-IN', len(lines), a.under))
        return 1 if lines else 0
    if not a.kept.is_file():
        print('NO KEPT LIST: %s' % a.kept)
        return 2
    lines, n = uncovered_lines(project, a.kept, a.under, set(a.ids or ()))
    for l in lines:
        print(l)
    scope = 'ids ' + ' '.join(map(str, sorted(a.ids))) if a.ids else 'under ' + a.under
    print('KEPT COVERAGE %s: %d round(s) covered, %d exempt, %d uncovered (%s; %s)' % (
        'CLEAN' if not n['UNCOVERED'] else 'GAPS', n['COVERED'], n['EXEMPT'], n['UNCOVERED'], scope, a.kept))
    return 1 if n['UNCOVERED'] else 0


if __name__ == '__main__':
    sys.exit(main())
