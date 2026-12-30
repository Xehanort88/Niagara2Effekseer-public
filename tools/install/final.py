#!/usr/bin/env python3
"""Copy a final round out of the test project: into the draft game project and into an effects backup folder.

    python tools/install/final.py --ids 1973 1974 --game G [--folder MyEffect] [--apply]
        --look look.json [--look-accepted "<the user's words>"] [--no-footage "<why there is none>"]
        [--source "../ASSEMBLER TEST PROJECT"] [--draft "../REACTOR DRAFT PROJECT"]
        --export <backup folder>

An effect called final is installed in the draft game project and copied to <export>/<game>/<Effect>/.

--ids are the round's animations in the source project (an HDR effect and its graded twin both). From them:
  1. the files: each animation's effects/<effectName>.efkefc, the HDR sidecar beside it and the twin and companion
     the sidecar names, and every texture, model, material, curve and sound those effects reference (their saved
     UTF-16 relative paths). Refused (exit 2): a blank or unknown id, a referenced file missing, a path leaving the
     effect's folder, an HDR effect whose twin is not among --ids;
  2. the draft project: the files go to the same path under its effects/, and each animation is copied whole (name,
     scale, offsets, alignBottom, timings, sounds, flashes) into a new slot after the last, twins before HDR
     effects; an animation the draft already has for that effect is kept. Refused: a file there that differs
     (another round of the same name), an HDR effect in a project without js/reactor_hdr_overlay.js, an
     Animations.json this tool cannot rewrite exactly (one entry per line, or JSON indented by 2);
  3. the backup: <export>/<game>/<folder>/ holds the effects directly and their resources in the folders they name
     (Texture/, Materials/, Model/), and README.txt lists each effect with its ids (a README.txt this tool did not
     write is left alone). Refused: a file there that differs.
  4. the look: every effect needs a look file (tools/ingame/lookcheck.py) that holds this very file's sha256, with
     the edge check OK and, for the effect the player sees (an HDR effect, or one that is no HDR effect's twin), the
     footage check PASS. Refused otherwise: one effect was final with a build-up 2-3.5 x too bright on screen, never put
     beside its footage (2026-12-19). A CUT or FAIL the user has seen and wants anyway takes --look-accepted with
     their words; a skill with no footage takes --no-footage with the reason. A missing check takes neither. A round
     that is already in both places needs none.
  5. the kept list (tools/install/kept.py): every animation's round (the effect, its twin and companion) must be
     covered by an entry of the kept-effects baseline (--kept, default kept.py's list) or exempt there with a reason.
     Refused otherwise, unless --not-kept gives the reason: no BD2 round installed by 2026-12-21 was on the list, so
     a builder change could alter a final round unseen. An HDR sidecar whose fallback names another round's twin
     (Glow r15 playing r12 with HDR off) is refused unless --other-round-fallback gives the reason. A round that is
     already in both places needs neither.
Every file written is read back against the source. Without --apply it only prints the plan. With --apply, a failure
removes the files this run made and puts Animations.json back; Animations.json is re-read just before it is written
and the write is refused if it changed meanwhile (another session, or the editor). Each run that writes is recorded
in out/final/finals.jsonl. Standard library only.
"""
import argparse, datetime, hashlib, json, re, shutil, subprocess, sys
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kept as KP

ROOT = Path(__file__).resolve().parents[2]
EXT = ('png', 'dds', 'tga', 'jpg', 'jpeg', 'bmp', 'efkmodel', 'mqo', 'efkmat', 'efkmatd', 'efkcurve', 'efkproc', 'wav',
       'ogg')
UTF16 = re.compile(rb'(?:[\x20-\x7e]\x00){4,}')
RESOURCE = re.compile(r'\.(?:%s)$' % '|'.join(EXT), re.IGNORECASE)
README_MARK = 'Final effect copy (tools/install/final.py)'


class Refused(Exception):
    pass


def projects_dir():
    """The folder that holds the game projects beside the repository: the main checkout's parent, also from a
    worktree elsewhere (D:/n2e-*, whose own parent is D:/)."""
    r = subprocess.run(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'], cwd=str(ROOT),
                       capture_output=True, text=True)
    return Path(r.stdout.strip()).parent.parent if r.returncode == 0 and r.stdout.strip() else ROOT.parent


def references(efk):
    """The resource paths an effect saved (UTF-16, relative to its folder), '/'-separated, sorted."""
    out = set()
    for m in UTF16.finditer(Path(efk).read_bytes()):
        s = m.group().decode('utf-16-le')
        if RESOURCE.search(s):
            out.add(s.replace('\\', '/'))
    return sorted(out)


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def load_animations(project):
    path = Path(project) / 'data' / 'Animations.json'
    raw = path.read_bytes()
    return path, raw, json.loads(raw.decode('utf-8'))


def gather(source, ids):
    """(effects, files, sources): effects = [{id, entry, name, file, hdr}] for the animations plus the companions
    (id None); files = {relative path under effects/: source Path}; refused with every problem at once."""
    _, _, data = load_animations(source)
    eff_dir = Path(source) / 'effects'
    problems, effects, files, owner = [], [], {}, {}
    for i in ids:
        e = data[i] if 0 < i < len(data) else None
        if not e or not e.get('effectName'):
            problems.append('animation %d is blank or not in %s' % (i, source))
            continue
        effects.append({'id': i, 'entry': e, 'name': e['effectName']})
    names = {x['name'] for x in effects}
    for x in list(effects):
        side = eff_dir / (x['name'] + '.hdr.json')
        x['hdr'] = side.is_file()
        if not x['hdr']:
            continue
        d = json.loads(side.read_text(encoding='utf-8'))
        folder = str(PurePosixPath(x['name']).parent)
        twin = x['fallback'] = d.get('fallback')
        if twin and folder + '/' + twin not in names:
            problems.append('%s is an HDR effect whose twin %s is not among --ids: give its animation too'
                            % (x['name'], twin))
        comp = d.get('companion')
        if comp and folder + '/' + comp not in names:
            effects.append({'id': None, 'entry': None, 'name': folder + '/' + comp, 'hdr': False})
            names.add(folder + '/' + comp)
    for x in effects:
        rel = x['name'] + '.efkefc'
        f = eff_dir / rel
        if not f.is_file():
            problems.append('%s is not on disk' % f)
            continue
        x['file'], x['path'] = rel, f
        folder = PurePosixPath(x['name']).parent
        files[rel], owner[rel] = f, folder
        side = eff_dir / (x['name'] + '.hdr.json')
        if side.is_file():
            files[x['name'] + '.hdr.json'], owner[x['name'] + '.hdr.json'] = side, folder
        for r in references(f):
            p = PurePosixPath(r)
            if p.is_absolute() or ':' in r or '..' in p.parts:
                problems.append('%s names %s, outside its folder' % (rel, r))
                continue
            src = eff_dir / str(folder / p)
            if not src.is_file():
                problems.append('%s names %s, which is not on disk (%s)' % (rel, r, src))
                continue
            files[str(folder / p)], owner[str(folder / p)] = src, folder
    if problems:
        raise Refused('\n  '.join(['%d problem(s):' % len(problems)] + problems))
    return effects, files, owner


def plan_copies(files, dest_of):
    """[(source, destination, 'new'|'same')], refused where a destination holds other bytes."""
    plan, clash = [], []
    for rel, src in sorted(files.items()):
        dst = dest_of(rel)
        if dst.is_file():
            if sha(dst) != sha(src):
                clash.append('%s differs from %s' % (dst, src))
            else:
                plan.append((src, dst, 'same'))
        elif dst.exists():
            clash.append('%s is not a file' % dst)
        else:
            plan.append((src, dst, 'new'))
    if clash:
        raise Refused('\n  '.join(['%d file(s) already there and different (another round of the same name?):'
                                   % len(clash)] + clash))
    return plan


def animations_text(raw_bytes, data, new_entries):
    """The new Animations.json text with new_entries appended, in the file's own format, or Refused."""
    raw = raw_bytes.decode('utf-8')
    nl = '\r\n' if '\r\n' in raw else '\n'
    out_data = data + new_entries
    lines = raw.split(nl)
    if len(lines) > 2 and lines[1].strip() == 'null,' and lines[2].startswith('{'):      # one entry per line
        body = raw.rstrip('\r\n')
        if not body.endswith('}' + nl + ']'):
            raise Refused('Animations.json does not end with one entry per line; not touching it')
        add = ''.join(',' + nl + json.dumps(e, ensure_ascii=False, separators=(',', ':')) for e in new_entries)
        out = body[:-len(nl + ']')] + add + nl + ']' + raw[len(body):]
    else:
        def dump(d):
            return json.dumps(d, indent=2, ensure_ascii=False).replace('\n', nl)
        old = dump(data)
        if not raw.startswith(old) or raw[len(old):].strip():
            raise Refused('Animations.json is neither one entry per line nor JSON indented by 2 that this tool '
                          'reproduces exactly; not touching it')
        out = dump(out_data) + raw[len(old):]
    if json.loads(out) != out_data:
        raise Refused('appending would change existing entries; not writing')
    return out


def readme(folder, game, rows, date):
    w = max(len(r[0]) for r in rows) + 2
    lines = ['%s: %s %s, %s' % (README_MARK, game, folder, date), '',
             'Each .efkefc is byte-identical to the file installed in the test and draft projects (ids below).',
             'Its textures, materials and models sit beside it in the folders it names.',
             '"-hdr" effects are for the game\'s HDR overlay: they need the .hdr.json beside them, the graded twin it',
             'names and its companion. The editor plays them as ordinary effects, so judge their light in the game.', '']
    for f, test_id, draft_id, kind in rows:
        ids = 'no animation' if test_id is None else 'test %d, draft %d' % (test_id, draft_id)
        lines.append('  %s %s %s' % ((f + ' ').ljust(w, '.'), ids, kind))
    return '\n'.join(lines) + '\n'


def look_problems(effects, looks, accepted, no_footage):
    """(problems, lines): what the look files lack for the effects the animations play, and one line per effect."""
    have = {}
    for f in looks or []:
        for k, v in json.loads(Path(f).read_text(encoding='utf-8')).get('effects', {}).items():
            have.setdefault(k, {}).update(v)
    twins = {str(PurePosixPath(x['name']).parent) + '/' + (x.get('fallback') or '') for x in effects if x['hdr']}
    problems, lines = [], []
    for x in effects:
        if x['id'] is None:
            continue
        e = have.get(sha(x['path']), {})
        parts = ['edge'] + ([] if x['name'] in twins else ['footage'])
        said = []
        for part in parts:
            v = (e.get(part) or {}).get('verdict')
            said.append('%s %s' % (part, v or 'not checked'))
            if v in ('OK', 'PASS'):
                continue
            if v in ('CUT', 'FAIL'):
                if not accepted:
                    problems.append('%s: %s %s: fix it, or --look-accepted with the user\'s words' % (x['name'], part, v))
            elif part == 'footage' and v is None and no_footage:
                said[-1] = 'footage: none (%s)' % no_footage
            else:
                problems.append('%s: no %s check of this file (%s): tools/ingame/lookcheck.py %s --out <look.json>'
                                % (x['name'], part, v or 'not checked', part))
        lines.append('%s: %s' % (x['name'], ', '.join(said)))
    return problems, lines


def kept_problems(source, effects, kept_file, not_kept, other_ok):
    """(problems, lines): the rounds no kept entry covers and the HDR fallbacks that name another round."""
    problems, lines = [], []
    for x in effects:
        if x['id'] is None:
            continue
        st, d = KP.check_round(source, x['name'], kept_file)
        if st == 'COVERED':
            lines.append('%s: covered by kept entry %s' % (x['name'], ', '.join(d)))
        elif st == 'EXEMPT':
            lines.append('%s: not covered, exempt: %s' % (x['name'], d))
        else:
            why = 'no kept list %s' % d if st == 'NO KEPT LIST' else 'no kept entry covers %s' % ', '.join(d)
            lines.append('%s: %s' % (x['name'], why))
            if not not_kept:
                problems.append('%s: %s: add the round to the kept list (README \u00a7 Kept-effects baseline), or '
                                '--not-kept with the reason' % (x['name'], why))
        if x['hdr'] and x.get('fallback'):
            other = KP.other_round(x['name'], x['fallback'])
            if other:
                lines.append('%s: fallback %s is another round (%s)' % (x['name'], x['fallback'], ', '.join(other)))
                if not other_ok:
                    problems.append('%s: HDR fallback %s is another round\'s twin (%s): install this round\'s own '
                                    'twin, or --other-round-fallback with the reason' % (x['name'], x['fallback'],
                                                                                         ', '.join(other)))
    return problems, lines


def run(a):
    source, draft = Path(a.source), Path(a.draft)
    effects, files, owner = gather(source, a.ids)
    folder = a.folder or Path(effects[0]['name']).name.split('-')[0]
    export = Path(a.export) / a.game / folder
    if any(x['hdr'] for x in effects) and not (draft / 'js' / 'reactor_hdr_overlay.js').is_file():
        raise Refused('%s has no js/reactor_hdr_overlay.js: its engine cannot play the HDR effects' % draft)
    # the backup holds each effect directly: its resources keep their own paths below it
    flat = {}
    for rel, src in files.items():
        sub = str(PurePosixPath(rel).relative_to(owner[rel]))
        if sub in flat and sha(flat[sub]) != sha(src):
            raise Refused('two effects of this round name %s with different contents: they cannot share %s'
                          % (sub, export))
        flat[sub] = src
    draft_plan = plan_copies(files, lambda rel: draft / 'effects' / rel)
    export_plan = plan_copies(flat, lambda rel: export / rel)
    anim_path, raw, data = load_animations(draft)
    have = {e['effectName']: e['id'] for e in data if e and e.get('effectName')}
    new, ids = [], {}
    for x in sorted((x for x in effects if x['id'] is not None), key=lambda x: (x['hdr'], x['id'])):
        if x['name'] in have:
            ids[x['id']] = have[x['name']]
            continue
        e = dict(x['entry'])
        e['id'] = len(data) + len(new)
        new.append(e)
        ids[x['id']] = e['id']
    text = animations_text(raw, data, new) if new else None
    print('FINAL PLAN %s %s: %d effect(s), %d file(s)' % (a.game, folder, len(effects), len(files)))
    for x in effects:
        if x['id'] is None:
            print('  %s: no animation (companion)' % x['name'])
        else:
            print('  %s: test %d -> draft %d%s' % (x['name'], x['id'], ids[x['id']],
                                                   '' if x['name'] not in have else ' (already there: kept)'))
    for label, plan in (('draft %s' % (draft / 'effects'), draft_plan), ('backup %s' % export, export_plan)):
        print('  %s: %d new, %d already there' % (label, sum(k == 'new' for *_, k in plan),
                                                  sum(k == 'same' for *_, k in plan)))
    rows = [(Path(x['file']).name, x['id'], ids.get(x['id']),
             'HDR' if x['hdr'] else ('companion' if x['id'] is None else 'twin / ordinary')) for x in effects]
    written = bool(new) or any(k == 'new' for *_, k in draft_plan + export_plan)
    problems, look = look_problems(effects, a.look, a.look_accepted, a.no_footage)
    for ln in look:
        print('  look: ' + ln)
    if a.look_accepted:
        print('  look accepted by the user: "%s"' % a.look_accepted)
    kp, kl = kept_problems(source, effects, a.kept, a.not_kept, a.other_round_fallback)
    for ln in kl:
        print('  kept: ' + ln)
    if a.not_kept:
        print('  not on the kept list: "%s"' % a.not_kept)
    if a.other_round_fallback:
        print('  other-round fallback: "%s"' % a.other_round_fallback)
    if (problems or kp) and written:
        if a.apply:
            raise Refused('\n  '.join((['the look is not checked:'] + problems if problems else []) +
                                       (['the round is not kept:'] + kp if kp else [])))
        print('  --apply would be REFUSED:\n    ' + '\n    '.join(problems + kp))
    rm = export / 'README.txt'
    write_readme = not rm.is_file() or rm.read_text(encoding='utf-8', errors='replace').startswith(README_MARK)
    if not write_readme:
        print('  %s was not written by this tool: left as is' % rm)
    if not a.apply:
        print('dry run: --apply writes these')
        return 0
    made, made_dirs, old_readme = [], [], rm.read_bytes() if rm.is_file() else None
    try:
        for src, dst, k in draft_plan + export_plan:
            if k == 'new':
                d = dst.parent
                missing = []
                while not d.exists():
                    missing.append(d)
                    d = d.parent
                dst.parent.mkdir(parents=True, exist_ok=True)
                made_dirs.extend(reversed(missing))
                shutil.copy2(src, dst)
                made.append(dst)
            if sha(dst) != sha(src):
                raise Refused('%s does not read back as %s' % (dst, src))
        if write_readme:
            rm.parent.mkdir(parents=True, exist_ok=True)
            rm.write_text(readme(folder, a.game, rows, datetime.date.today().isoformat()), encoding='utf-8')
        if text is not None:
            if anim_path.read_bytes() != raw:
                raise Refused('%s changed while this ran (another session, or the editor); rerun' % anim_path)
            anim_path.write_bytes(text.encode('utf-8'))
    except BaseException:
        for f in made:
            if f.is_file():
                f.unlink()
        for d in sorted(made_dirs, key=lambda d: len(d.parts), reverse=True):
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
        if write_readme:
            if old_readme is None and rm.is_file():
                rm.unlink()
            elif old_readme is not None:
                rm.write_bytes(old_readme)
        print('FINAL UNDONE: %d new file(s) removed, Animations.json untouched' % len(made))
        raise
    rec = {'date': datetime.datetime.now().isoformat(timespec='seconds'), 'game': a.game, 'folder': folder,
           'source': str(source.resolve()), 'draft': str(draft.resolve()), 'export': str(export),
           'ids': {str(k): v for k, v in ids.items()}, 'files': sorted(files),
           'look': look, 'look_accepted': a.look_accepted, 'no_footage': a.no_footage, 'kept': kl,
           'not_kept': a.not_kept, 'other_round_fallback': a.other_round_fallback}
    log = Path(a.record)
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('a', encoding='utf-8') as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + '\n')
    print('FINAL OK %s %s: draft ids %s, %d file(s) new in the draft, %d in the backup %s' % (
        a.game, folder, ' '.join('%d->%d' % kv for kv in sorted(ids.items())),
        sum(k == 'new' for *_, k in draft_plan), sum(k == 'new' for *_, k in export_plan), export))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--ids', type=int, nargs='+', required=True, help="the round's animations in the source project")
    p.add_argument('--game', required=True, help='backup folder for the game (a short name)')
    p.add_argument('--folder', help="the effect's backup folder (default: its first effect's name up to the first -)")
    p.add_argument('--source', help='the test project (default: ASSEMBLER TEST PROJECT beside the repository)')
    p.add_argument('--draft', help='the draft project (default: REACTOR DRAFT PROJECT beside the repository)')
    p.add_argument('--export', required=True, help='the effects backup folder')
    p.add_argument('--record', default=str(ROOT / 'out' / 'final' / 'finals.jsonl'))
    p.add_argument('--look', action='append', metavar='FILE', help='look file of tools/ingame/lookcheck.py --out (repeatable)')
    p.add_argument('--look-accepted', metavar='WORDS', help="the user's words taking a CUT or FAIL they have seen")
    p.add_argument('--no-footage', metavar='WHY', help='why no footage check exists (no video of this skill)')
    p.add_argument('--kept', default=str(KP.KEPT), help='the kept-effects list (default: %(default)s)')
    p.add_argument('--not-kept', metavar='WHY', help='why this round goes final with no kept entry (two words or more)')
    p.add_argument('--other-round-fallback', metavar='WHY',
                   help="why an HDR effect's sidecar may fall back to another round's twin (two words or more)")
    p.add_argument('--apply', action='store_true')
    a = p.parse_args(argv)
    for flag, v in (('--not-kept', a.not_kept), ('--other-round-fallback', a.other_round_fallback)):
        if v is not None and len(v.split()) < 2:
            p.error('%s needs a reason of two words or more' % flag)
    a.source = a.source or str(projects_dir() / 'ASSEMBLER TEST PROJECT')
    a.draft = a.draft or str(projects_dir() / 'REACTOR DRAFT PROJECT')
    try:
        return run(a)
    except Refused as e:
        print('FINAL REFUSED: %s' % e)
        return 2


if __name__ == '__main__':
    sys.exit(main())
