#!/usr/bin/env python3
"""Install an effect built by an `edit` spec into a game project, with an animation entry.

    python tools/install/install.py --project "../ASSEMBLER TEST PROJECT" --spec out/edits/<task>/X.edit.json \
        --dest Edited/<Folder>/X --name "Edited: X" [--replace] [--ingame] [--port 8798]

Steps, each of which stops the install on failure:
  0. refuse (exit 2) if the spec names a file that is not on disk (its source effect, add.file, a texture, model or
     material), listing each: a spec written by a post-step builds on the intermediate effect that step read;
  1. build the spec into a staging folder (--work, default out/install/<name>) and require VERIFY OK;
  2. `lint --strict --catalogue` the staged build;
  2b. refuse a staged material with a known trap (tools/hlslcheck/traps.py: integer literals GLSL ES refuses, the
     port's facing test on a depth-squashed normal);
  2c. check each resource the staged build wrote against the folder it goes into. The resource copier never
     overwrites a different file of the same name; it saves this build's under a hash suffix (<stem>_<6 hex>). When
     no other effect in that folder reads the same-named file, it is a stale copy: refuse, naming it. When another
     effect reads it (variants sharing one folder), stage again beside copies of those files (and their renamed
     siblings) with `edit --shared-folder`, so the staged build makes the copier's exact choices; refuse if that build
     would rewrite a file another effect reads; lint and traps run on that build;
  2d. refuse (exit 2) when sprites that ignore the animation scale (tools/effectjob/widths.py's copies, camoffset.py's
     quads: the scale is inside their size) were sized for another scale than the one this install plays at (--scale,
     else the animation's own, else 100), in this effect or in the twin and companion its sidecar names; more than 3 %
     off counts. tools/install/bakedscale.py reads them and can rescale them; --baked-scale-ok "<reason>" installs
     anyway. Sprites whose scale cannot be told are listed and do not stop it. With --no-animation and no --scale
     nothing is refused: the HDR install that names the companion checks it;
  3. refuse if <project>/effects/<dest>.efkefc exists, unless --replace;
  4. build the spec straight into the project (resources are copied beside it, one shared Texture/ per folder)
     and require it to be byte-identical to the staged build, and every file already there that it writes to hold
     what it held (the effect itself and its sidecar on --replace aside). Steps 4, 4b and 5 are one: if any of them
     fails, the files this run created are removed and the ones it overwrote restored from a backup in --work, so a
     failed install leaves the project as it was;
  5. add the animation to data/Animations.json, or with --replace keep the entry that already plays this effect,
     or with --id N point existing animation N at this effect (moving an effect to another folder: its name,
     sounds, flashes and timings stay; the old file is left for you to delete).
     The file is re-read just before writing and the write is refused if it changed since it was read (another
     session may be editing it); the file's own line format (one entry per line, CRLF or LF) is kept;
  4b. HDR effects (RPG Reactor 0.99.2+): the sidecar `<spec name>.hdr.json` beside the spec (or --hdr FILE), which
     every effect whose leaf ends in -hdr must have (the engine fails it closed without one), is checked against the
     engine's contract (version 1, gradeInput hdr, a grade declaring tmOut, six bloom sizes/tints) before anything is
     built, its fallback twin must already be installed and not be HDR itself (--hdr-fallback NAME renames it), and it
     is written beside the installed .efkefc; a sidecar left over from an earlier HDR install of the same name stops a
     non-HDR reinstall. A fallback that names another round's twin is refused (exit 2): Glow r15's sidecar fell
     back to r12's graded twin, so with HDR off the game played the older round (2026-12-21). A fallback holding a
     round token (a name part with a digit: r12, m9, g1026) that the HDR effect's name lacks is another round's
     (tools/install/kept.py other_round); --other-round-fallback "<reason>" installs it anyway, printing the reason;
  6. with --ingame, play it twice in a real battle with tools/ingame/run.js and report freeze, frames, ended:
     once as an uncovered cast (not preloaded) and, when the project has js/plugins/ReactorEffectPreload.js, once with
     the id preloaded (run.js --preload-id), the first-cast freeze a player sees with the plugin covering it.
     --endless: the effect loops by design (an aura held while a state lasts): run.js --endless --max-frames 600, so
     not ending is no failure (ending is a warning) and every other check stands.
After the install, a round no kept entry covers (tools/install/kept.py: the effect, and for an HDR effect the twin and
companion its sidecar names, compared by no entry of the kept list, --kept) gets a WARNING: put its manifest on the
kept list (new-round skill) or list it in kept-exempt.json with the reason. A warning only: a new round is installed
before its entry is added; final.py refuses an uncovered round.
Standard library only. Prints the animation id.
"""
import argparse, glob, hashlib, json, re, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / 'tools') not in sys.path:
    sys.path.append(str(ROOT / 'tools'))   # efktool
import efktool  # noqa: E402
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parent))   # bakedscale, when imported from elsewhere
import bakedscale  # noqa: E402
import pushscale  # noqa: E402
import kept as KP  # noqa: E402


_undo = None     # set while files are going into the project (ProjectWrite.undo): a failure puts them back first


def fail(msg, code=1):
    global _undo
    if _undo is not None:
        undo, _undo = _undo, None
        msg += '\n' + undo()
    print('INSTALL FAIL: ' + msg, flush=True)
    sys.exit(code)


RENAMED = r'_[0-9A-Fa-f]{6}'     # the resource copier's suffix for a same-named different file already there


def renamed_siblings(path):
    """Copies the resource copier saved beside `path` under its suffix, any extension (a model's .efkmodel and its
    authored mesh share one)."""
    stem = re.escape(path.stem)
    return sorted(p for p in path.parent.glob(glob.escape(path.stem) + '_*')
                  if p.is_file() and re.fullmatch(stem + RENAMED + r'\.[^.]+', p.name, re.IGNORECASE))


def readers(folder, rel, skip):
    """The effects in `folder` (not `skip`) whose saved resource paths name `rel` (Texture/Glow.png), under any
    extension (a model is saved under its authored spelling). Effects store them as UTF-16 relative paths."""
    needle = (rel.rsplit('.', 1)[0] + '.').lower().encode('utf-16-le')
    return sorted(e.name for e in folder.glob('*.efkefc') if e.resolve() != skip and needle in e.read_bytes().lower())


def staged_files(folder, effect):
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file() and p != effect)


class ProjectWrite:
    """Everything steps 3 and 4 write into the project, put back as it was when the install stops: the files the
    staged build says the install writes (the effect, its sidecar, its resources) are backed up when they exist, and
    any new file in the folders it writes into that is one of those, or a renamed copy of one, is removed."""

    def __init__(self, paths, backup):
        self.paths = sorted({Path(p) for p in paths})
        self.folders = sorted({p.parent for p in self.paths})
        self.backup = backup
        self.saved, self.before, self.made = {}, {}, []

    def begin(self):
        self.backup.mkdir(parents=True)
        for i, p in enumerate(self.paths):
            if p.is_file():
                self.saved[p] = self.backup / ('%04d_%s' % (i, p.name))
                shutil.copy2(p, self.saved[p])
        for d in self.folders:
            self.before[d] = {f.name.lower() for f in d.iterdir()} if d.is_dir() else set()
            while not d.exists() and d not in self.made:
                self.made.append(d)
                d = d.parent
        self.made.sort(key=lambda d: len(d.parts), reverse=True)

    def ours(self, f):
        """A file this run may have created: one of its paths, or a copy the copier renamed from one."""
        names = {p.name.lower() for p in self.paths if p.parent == f.parent}
        return f.name.lower() in names or any(re.fullmatch(re.escape(Path(n).stem) + RENAMED + r'\.[^.]+', f.name, re.IGNORECASE)
                                              for n in names)

    def changed(self, allowed=()):
        """Files that were there before and no longer hold what they held, other than `allowed`."""
        return [p for p, c in self.saved.items() if p not in allowed and (not p.is_file() or p.read_bytes() != c.read_bytes())]

    def undo(self):
        removed, restored, left = [], [], []
        for d in self.folders:
            if not d.is_dir():
                continue
            for f in d.iterdir():
                if f.is_file() and f.name.lower() not in self.before[d] and f not in self.saved:
                    (removed if self.ours(f) else left).append(f)
        for f in removed:
            f.unlink()
        for p, c in self.saved.items():
            if not p.is_file() or p.read_bytes() != c.read_bytes():
                shutil.copy2(c, p)
                restored.append(p)
        for d in self.made:
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
        msg = 'nothing of this install is left in the project: %d new file(s) removed, %d restored from %s' % (
            len(removed), len(restored), self.backup)
        if left:
            msg += '\n  new files this install did not write were left alone: ' + ', '.join(str(f) for f in left)
        return msg


def run(args, **kw):
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, encoding='utf-8', errors='replace', **kw)


RESOURCE_EXT = ('.png', '.dds', '.tga', '.efkmodel', '.efkmat', '.efkmatd', '.efkcurve', '.wav', '.ogg')


def missing_inputs(spec):
    """Files the spec builds on that are not on disk: its source effect, effects it copies nodes from (add.file) and
    the resources its values name, each looked up as written, beside the spec, then from the working directory.
    The edit tool only says it failed; a spec written by a post-step (an OT2 study effect's light.py) builds on the
    intermediate effect that step read, and a build script that deleted it left `edit ... exit 1` and nothing else."""
    try:
        d = json.loads(spec.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as e:
        return [('spec', str(spec), 'unreadable: %s' % e)]
    found = lambda f: any(Path(x).exists() for x in (f, spec.parent / f, Path.cwd() / f))
    out = []
    src = d.get('source')
    if isinstance(src, str) and src.lower().endswith('.efkefc') and not found(src):
        out.append(('source effect', src, 'the effect this spec edits'))
    for e in d.get('edits') or []:
        if not isinstance(e, dict):
            continue
        add = e.get('add')
        if isinstance(add, dict) and isinstance(add.get('file'), str) and not found(add['file']):
            out.append(('node source', add['file'], 'nodes are copied from it (add.file)'))
        for k, v in (e.get('set') or {}).items():
            if isinstance(v, str) and v.lower().endswith(RESOURCE_EXT) and not found(v):
                out.append(('resource', v, k))
    return out


def spec_tool(spec):
    """The tool build for a spec without --tool: the one that wrote its source effect (a 1.70-format build installs as
    1.70, a 1.8 one as 1.8); the default build when the source cannot be read (the missing-input check reports it)."""
    try:
        src = json.loads(Path(spec).read_text(encoding='utf-8-sig'))['source']
        beside = (Path(spec).parent / src).resolve()       # looked up as missing_inputs does
        return efktool.for_file(beside if beside.is_file() else Path(src).resolve())
    except (OSError, ValueError, KeyError, TypeError):
        return efktool.DEFAULT


def build(tool, spec, out, shared=False):
    """edit spec -> out; shared: the output folder's resources are other effects' too (edit --shared-folder)."""
    r = run(['dotnet', tool, 'edit', spec, out] + (['--shared-folder'] if shared else []))
    verify = [l for l in r.stdout.splitlines() if l.startswith('VERIFY')]
    if r.returncode != 0 or not verify or not verify[-1].startswith('VERIFY OK'):
        fail('edit %s -> %s exit %d\n%s\n%s' % (spec, out, r.returncode, r.stdout[-1500:], r.stderr[-1500:]))
    for line in r.stdout.splitlines():
        if line.startswith('WARNING') or line.startswith('SHARED'):
            print('  ' + line)
    return verify[-1]


def check_staged(a, effect):
    """Steps 2 and 2b on a staged build: lint --strict and the material traps."""
    lint_args = ['dotnet', a.tool, 'lint', effect, '--strict']
    if a.catalogue.exists():
        lint_args += ['--catalogue', a.catalogue]
    r = run(lint_args)
    summary = [l for l in r.stdout.splitlines() if l.startswith('LINT')]
    print('  ' + (summary[-1] if summary else r.stdout.strip()[-200:]))
    if r.returncode != 0:
        fail('lint exit %d\n%s' % (r.returncode, r.stdout[-1500:]))
    print('2b. material traps (tools/hlslcheck/traps.py)')
    mats = sorted(effect.parent.rglob('*.efkmat'))
    r = run([sys.executable, ROOT / 'tools/hlslcheck/traps.py'] + mats) if mats else None
    print('  ' + ((r.stdout.strip().splitlines() or [''])[-1] if r else 'no file materials'))
    if r is not None and r.returncode != 0:
        fail('a material has a known trap (it compiles but draws wrong in the game):\n%s' % r.stdout[-1500:])


def played_scales(anim_path, effect_name, anim_id, scale, no_animation):
    """[(which animation, scale per cent)] this install leaves the effect playing at."""
    if no_animation:
        return [('--scale', scale)] if scale else []
    entries = [e for e in json.loads(anim_path.read_text(encoding='utf-8')) if e]
    own = lambda e: bakedscale.number(e.get('scale', 100)) or 100  # noqa: E731
    if anim_id is not None:
        return [('animation %d' % e['id'], scale or own(e)) for e in entries if e.get('id') == anim_id]
    playing = [e for e in entries if e.get('effectName') == effect_name]
    if not playing:
        return [('the new animation', scale or 100)]
    # --scale goes to the first entry that plays it (add_animation); any other keeps its own
    return [('animation %d' % e['id'], (scale if i == 0 else None) or own(e)) for i, e in enumerate(playing)]


def check_baked_scale(effects, played, reason):
    """Step 2d. effects: [(label, file)], the staged build first, then the installed twin and companion."""
    print('2d. sprites that ignore the animation scale')
    wrong = []
    for label, f in effects:
        try:
            found = bakedscale.read(f)
        except (bakedscale.efkdump.DumpError, OSError, ValueError) as ex:
            print('  %s: CANNOT TELL, unreadable: %s' % (label, (str(ex).splitlines() or [''])[0][:200]))
            continue
        print('  %s: %s' % (label, bakedscale.summary(found)))
        for line in bakedscale.cannot_tell(found):
            print('    ' + line)
        if found and not played:
            print('    no animation is installed with it, so there is no scale to compare with (pass --scale to check it '
                  'here); the install of the HDR effect that names it checks it')
        for who, scale in played:
            lines = bakedscale.mismatch(found, scale)
            if lines:
                wrong.append('%s, %s:\n%s' % (label, who, '\n'.join(lines)))
    if not wrong:
        if reason:
            print('  --baked-scale-ok not needed: nothing is sized for another scale')
        return
    if reason:
        print('  BAKED SCALE ACCEPTED: %s\n%s' % (reason, '\n'.join(wrong)))
        return
    fail('sprites that ignore the animation scale were sized for another one than this install plays at; nothing was '
         'installed.\n%s\nFix one of: install at the scale they were sized for (--scale); rebuild with install.scale set to '
         'the new one; bring them to it with `python tools/install/bakedscale.py rescale <effect.efkefc> --scale <new> '
         '--name <stem> --out <spec.edit.json>` (twin and companion too) and install that spec. If the size is meant, pass '
         '--baked-scale-ok "<reason>".' % '\n'.join(wrong), 2)


def warn_push_scale(effects, played):
    """After step 2d: a WARNING for pushes that play at another strength at this scale (pushscale.py), never a refusal."""
    for label, f in effects:
        try:
            found = pushscale.read(f)
        except pushscale.ERRORS:
            continue                    # step 2d said so
        for who, scale in played:
            line = pushscale.mismatch(found, scale)
            if line:
                print('  WARNING: %s, %s: %s' % (label, who, line))


def add_animation(anim_path, effect_name, name, replace, display_type=None, offsets=None):
    raw_bytes = anim_path.read_bytes()
    raw = raw_bytes.decode('utf-8')
    data = json.loads(raw)
    existing = [e for e in data if e and e.get('effectName') == effect_name]
    if existing:
        if not replace:
            fail('animation %d already plays %s; pass --replace to reinstall over it' % (existing[0]['id'], effect_name))
        if display_type is not None or offsets is not None:
            return repoint_animation(anim_path, existing[0]['id'], effect_name, display_type, offsets)
        print('  animation %d already plays %s: kept' % (existing[0]['id'], effect_name))
        return existing[0]['id']
    nl = '\r\n' if '\r\n' in raw else '\n'
    body = raw.rstrip('\r\n')
    if not body.endswith('}' + nl + ']'):
        fail('%s does not end with one entry per line; not touching it' % anim_path)
    new_id = len(data)
    entry = {'id': new_id, 'displayType': 0 if display_type is None else display_type, 'effectName': effect_name, 'flashTimings': [], 'name': name,
             'offsetX': 0, 'offsetY': 0, 'rotation': {'x': 0, 'y': 0, 'z': 0}, 'scale': 100, 'soundTimings': [],
             'speed': 100, 'timings': []}
    entry.update(offsets or {})
    out = body[:-len(nl + ']')] + ',' + nl + json.dumps(entry, ensure_ascii=False, separators=(',', ':')) + nl + ']' + raw[len(body):]
    check = json.loads(out)
    if check[:len(data)] != data or check[new_id]['id'] != new_id:
        fail('appending would change existing entries; not writing')
    if hashlib.sha256(anim_path.read_bytes()).digest() != hashlib.sha256(raw_bytes).digest():
        fail('%s changed while this install was running (another session?); rerun' % anim_path)
    anim_path.write_bytes(out.encode('utf-8'))
    print('  animation %d added: %s' % (new_id, name))
    return new_id


def repoint_animation(anim_path, anim_id, effect_name, display_type=None, offsets=None):
    raw_bytes = anim_path.read_bytes()
    raw = raw_bytes.decode('utf-8')
    data = json.loads(raw)
    if not (0 < anim_id < len(data)) or not data[anim_id]:
        fail('animation %d does not exist' % anim_id)
    other = [e['id'] for e in data if e and e.get('effectName') == effect_name and e['id'] != anim_id]
    if other:
        fail('animation %d already plays %s' % (other[0], effect_name))
    old = data[anim_id].get('effectName')
    if old == effect_name and (display_type is None or data[anim_id].get('displayType') == display_type) and \
            all(data[anim_id].get(k) == v for k, v in (offsets or {}).items()):
        print('  animation %d already plays %s: kept' % (anim_id, effect_name))
        return anim_id
    nl = '\r\n' if '\r\n' in raw else '\n'
    lines = raw.split(nl)
    new = dict(data[anim_id], effectName=effect_name)
    if display_type is not None:
        new['displayType'] = display_type
    new.update(offsets or {})
    hits = [k for k, line in enumerate(lines) if re.match(r'\{"id":%d,' % anim_id, line)]
    if len(hits) != 1:
        fail('%s does not hold animation %d on one line; not touching it' % (anim_path, anim_id))
    k = hits[0]
    lines[k] = json.dumps(new, ensure_ascii=False, separators=(',', ':')) + (',' if lines[k].endswith(',') else '')
    out = nl.join(lines)
    check = json.loads(out)
    if len(check) != len(data) or any(e != (new if i == anim_id else data[i]) for i, e in enumerate(check)):
        fail('repointing would change other entries; not writing')
    if hashlib.sha256(anim_path.read_bytes()).digest() != hashlib.sha256(raw_bytes).digest():
        fail('%s changed while this install was running (another session?); rerun' % anim_path)
    anim_path.write_bytes(out.encode('utf-8'))
    print('  animation %d now plays %s (was %s)' % (anim_id, effect_name, old))
    return anim_id


def hdr_sidecar(path, fallback):
    """The engine's sidecar contract (docs/HDR-EFFECT-OVERLAY.md in the Reactor source): returns the checked dict."""
    try:
        side = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as ex:
        fail('HDR sidecar %s unreadable: %s' % (path, ex), 2)
    if fallback:
        side['fallback'] = fallback
    bad = []
    if side.get('version') != 1:
        bad.append('version must be 1')
    if side.get('gradeInput') != 'hdr':
        bad.append('gradeInput must be "hdr"')
    if not isinstance(side.get('grade'), str) or 'tmOut' not in side['grade']:
        bad.append('grade must be GLSL that declares vec3 tmOut')
    b = side.get('bloom', {})
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float('inf')
    if not isinstance(b, dict):
        bad.append('bloom must be an object')
    else:
        if not (num(b.get('intensity', 0)) and b.get('intensity', 0) >= 0):
            bad.append('bloom.intensity must be a number >= 0')
        if not (num(b.get('radiusScale', 1)) and b.get('radiusScale', 1) > 0):
            bad.append('bloom.radiusScale must be a number > 0')
        if 'downsample' in b and b['downsample'] not in ('low', 'high'):
            bad.append('bloom.downsample must be "low" or "high"')
        if 'threshold' in b and not num(b['threshold']):
            bad.append('bloom.threshold must be a finite number')
        if 'intensityKeys' in b:
            k = b['intensityKeys']
            if not (isinstance(k, list) and k and all(isinstance(x, list) and len(x) == 2 and num(x[0]) and num(x[1]) and x[1] >= 0
                                                       and (i == 0 or x[0] > k[i - 1][0]) for i, x in enumerate(k))):
                bad.append('bloom.intensityKeys must be [[frame, intensity >= 0], ...], at least one, frames increasing')
        for k, ok in (('sizes', lambda v: v > 0), ('tints', lambda v: v >= 0)):
            v = b.get(k)
            if v is not None and not (isinstance(v, list) and len(v) == 6 and all(num(x) and ok(x) for x in v)):
                bad.append('bloom.%s must be six %s numbers' % (k, 'positive' if k == 'sizes' else 'nonnegative'))
    if 'gradeB' in side or 'gradeKeys' in side:
        k = side.get('gradeKeys')
        if not isinstance(side.get('gradeB'), str) or 'tmOut' not in side['gradeB']:
            bad.append('gradeB must be GLSL that declares vec3 tmOut, with gradeKeys')
        if not (isinstance(k, list) and k and all(isinstance(x, list) and len(x) == 2 and num(x[0]) and num(x[1]) and 0 <= x[1] <= 1
                                                   and (i == 0 or x[0] > k[i - 1][0]) for i, x in enumerate(k))):
            bad.append('gradeKeys must be [[frame, weight 0..1], ...], at least one, frames increasing, with gradeB')
    if 'companion' in side:
        cp = side['companion']
        if not isinstance(cp, str) or not cp.strip() or cp.lower().endswith('.efkefc') or cp == side.get('fallback'):
            bad.append('companion must name a different ordinary effect without .efkefc')
    if 'companionOccludes' in side and not isinstance(side['companionOccludes'], bool):
        bad.append('companionOccludes must be a boolean')
    fb = side.get('fallback')
    if not isinstance(fb, str) or not fb.strip() or fb.lower().endswith('.efkefc'):
        bad.append('fallback must name the graded twin, without .efkefc')
    if bad:
        fail('HDR sidecar %s breaks the engine contract:\n%s' % (path, '\n'.join('  ' + x for x in bad)), 2)
    return side


def main():
    global _undo
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--project', required=True, type=Path)
    p.add_argument('--spec', required=True, type=Path)
    p.add_argument('--dest', required=True, help='effect name under effects/, no extension, e.g. Edited/Procedural/WireCrystal')
    p.add_argument('--name', help='animation name shown in the database (a new animation)')
    p.add_argument('--id', type=int, help='point this existing animation at the effect instead of adding one')
    p.add_argument('--replace', action='store_true', help='reinstall over an existing effect (keeps its animation)')
    p.add_argument('--display-type', type=int, choices=(0, 1, 2),
                   help='0: each target (default for new animations); 1: target group; 2: screen. Existing entries are kept when omitted.')
    p.add_argument('--offset-x', type=int, help="the animation's offsetX (screen px); kept when omitted (0 for new animations)")
    p.add_argument('--offset-y', type=int, help="the animation's offsetY (screen px, + is down); kept when omitted (0 for new "
                   'animations). Glow r7: displayType 2, offsetY 130 puts its dome on the ground mid-frame')
    p.add_argument('--align-bottom', choices=('true', 'false'),
                   help="the animation's Align Bottom: true plays it on the target's feet, false on its middle (the "
                        "engine's default); kept when omitted. OT2 and BD2 effects stand on the feet (origin on the "
                        "ground, README § Building a Cascade effect)")
    p.add_argument('--scale', type=int, help="the animation's scale (%%); kept when omitted (100 for new animations). OT2: "
                   "ot2measure.py game prints the one that draws the game's screen share")
    p.add_argument('--baked-scale-ok', metavar='REASON', help='install although sprites that ignore the animation scale '
                   'were sized for another one (step 2d), with why; the reason is printed')
    p.add_argument('--tool', type=Path, help='Niagara2Efk.dll (default: the build that wrote the spec\'s source effect, '
                   'so the install keeps its format: tools/efktool.py)')
    p.add_argument('--catalogue', type=Path, default=ROOT / 'out/catalogue.json')
    p.add_argument('--work', type=Path, help='staging folder (default out/install/<effect name>)')
    p.add_argument('--ingame', action='store_true', help='play it in a real battle afterwards (tools/ingame/run.js)')
    p.add_argument('--endless', action='store_true',
                   help='with --ingame: the effect loops by design, so not ending in battle is no failure '
                        '(run.js --endless, 600 game frames a play)')
    p.add_argument('--port', type=int, default=8798)
    p.add_argument('--hdr', type=Path, help='HDR sidecar to install beside the effect (default: <spec name>.hdr.json beside the spec)')
    p.add_argument('--hdr-fallback', help="name of the installed graded twin, written into the sidecar's fallback")
    p.add_argument('--no-animation', action='store_true', help='install and lint effect/resources without changing Animations.json')
    p.add_argument('--other-round-fallback', metavar='REASON',
                   help="install an HDR effect whose sidecar fallback names another round's twin (step 4b), with why")
    p.add_argument('--kept', type=Path, default=KP.KEPT, help='the kept list the round is checked against (default %(default)s)')
    a = p.parse_args()
    if a.no_animation and (a.name is not None or a.id is not None or a.ingame): fail('--no-animation cannot be combined with --name, --id or --ingame', 2)
    if a.endless and not a.ingame: fail('--endless needs --ingame', 2)
    if not a.no_animation and (a.id is None) == (a.name is None):
        fail('pass --name (a new animation) or --id (an existing one)', 2)

    if a.baked_scale_ok is not None and len(a.baked_scale_ok.split()) < 2:
        fail('--baked-scale-ok needs a reason in words', 2)
    if a.other_round_fallback is not None and len(a.other_round_fallback.split()) < 2:
        fail('--other-round-fallback needs a reason in words', 2)
    if a.scale is not None and a.scale <= 0:
        fail('--scale must be above 0', 2)

    project, spec = a.project.resolve(), a.spec.resolve()
    if a.tool is None:
        a.tool = spec_tool(spec)
    dest = a.dest.replace('\\', '/').strip('/')
    if dest.lower().endswith('.efkefc'):
        dest = dest[:-7]
    target = project / 'effects' / (dest + '.efkefc')
    anim_path = project / 'data' / 'Animations.json'
    for f in (spec, a.tool, anim_path):
        if not f.exists():
            fail('missing ' + str(f), 2)
    gone = missing_inputs(spec)
    if gone:
        fail('the spec names files that are not on disk, so it cannot be built:\n%s\nRebuild or restore them first. A spec '
             'written by a post-step (one that adds to an already built effect) builds on the effect that step read: '
             'keep that intermediate beside the final build.' % '\n'.join('  %s %s (%s)' % g for g in gone), 2)
    if target.exists() and not a.replace:
        fail('%s exists; pass --replace to reinstall over it' % target)

    side_src = a.hdr.resolve() if a.hdr else spec.with_name(re.sub(r'(\.edit)?\.json$', '', spec.name) + '.hdr.json')
    if a.hdr and not side_src.is_file():
        fail('missing ' + str(side_src), 2)
    side_dst = target.with_name(target.stem + '.hdr.json')
    side, partners = None, []
    if side_src.is_file():
        side = hdr_sidecar(side_src, a.hdr_fallback)
        fb = side['fallback']
        twin = project / 'effects' / (fb + '.efkefc') if '/' in fb else target.with_name(fb + '.efkefc')
        if twin.resolve() == target.resolve():
            fail('HDR sidecar fallback %r names this effect itself; it must be the graded twin' % fb, 2)
        if not twin.is_file():
            fail('HDR fallback twin %s is not installed: install order: twin, companion, then the HDR effect (or pass --hdr-fallback)' % twin, 2)
        if twin.with_name(twin.stem + '.hdr.json').exists():
            fail('HDR fallback twin %s has its own sidecar: the fallback must be a normally graded effect' % twin, 2)
        other = KP.other_round(dest, fb)
        if other and a.other_round_fallback is None:
            fail('HDR sidecar fallback %r is another round\'s twin (%s: not in %s): with HDR off the game would play '
                 'that round (Glow r15 fell back to r12). Build and install this round\'s own graded twin and name '
                 'it (--hdr-fallback), or pass --other-round-fallback "<reason>"' % (fb, ', '.join(other), Path(dest).name), 2)
        if other:
            print('  fallback %s is another round (%s), installed anyway: %s' % (fb, ', '.join(other), a.other_round_fallback))
        partners.append(('its twin ' + twin.stem, twin))
        if side.get('companion'):
            cp = side['companion']
            companion = project / 'effects' / (cp + '.efkefc') if '/' in cp else target.with_name(cp + '.efkefc')
            if companion.resolve() in (target.resolve(), twin.resolve()) or not companion.is_file() or companion.with_suffix('.hdr.json').exists():
                fail('HDR companion %s must be a separate installed ordinary effect without a sidecar; install order: twin, companion, then the HDR effect' % companion, 2)
            partners.append(('its companion ' + companion.stem, companion))
        if 'intensityKeys' in side.get('bloom', {}):
            # runtimes before 20261031.2 accept the sidecar and play bloom.intensity, the keys silently ignored
            m = re.search(r'RPG_REACTOR_RUNTIME_REVISION = "([0-9.]+)"', (project / 'js/reactor_main.js').read_text(encoding='utf-8'))                 if (project / 'js/reactor_main.js').is_file() else None
            if not m:
                print('  WARNING: runtime revision of %s unknown; bloom.intensityKeys need 20261031.2 or later' % project)
            elif tuple(int(x) for x in m.group(1).split('.')) < (20261031, 2):
                fail('HDR sidecar keys its bloom intensity (bloom.intensityKeys), which runtime %s ignores (it plays bloom.intensity); '
                     'update the project runtime to 20261031.2 or later first' % m.group(1), 2)
        if 'gradeB' in side:
            # runtimes before 20261108.1 accept the sidecar and play `grade`: a look difference, not a failure
            m = re.search(r'RPG_REACTOR_RUNTIME_REVISION = "([0-9.]+)"', (project / 'js/reactor_main.js').read_text(encoding='utf-8')) if (project / 'js/reactor_main.js').is_file() else None
            if not m or tuple(int(x) for x in m.group(1).split('.')) < (20261108, 1):
                print('  WARNING: runtime %s of %s plays only the sidecar\'s first grade; gradeB + gradeKeys need 20261108.1 or later'
                      % (m.group(1) if m else 'unknown', project))
        if side.get('bloom', {}).get('downsample') == 'high':
            # runtimes before 20261203.2 ignore the key and threshold raw pixels: a look difference, not a failure
            m = re.search(r'RPG_REACTOR_RUNTIME_REVISION = "([0-9.]+)"', (project / 'js/reactor_main.js').read_text(encoding='utf-8')) if (project / 'js/reactor_main.js').is_file() else None
            if not m or tuple(int(x) for x in m.group(1).split('.')) < (20261203, 2):
                print('  WARNING: runtime %s of %s ignores bloom.downsample "high" (thin bright light blooms wider than in the game); '
                      'it needs 20261203.2 or later' % (m.group(1) if m else 'unknown', project))
        print('0. HDR sidecar %s (fallback %s)' % (side_src.name, fb))
    elif Path(dest).name.lower().endswith('-hdr'):
        fail('%s is an -hdr effect but %s is missing: the engine fails it closed without its sidecar (pass --hdr FILE)'
             % (dest, side_src), 2)
    elif side_dst.exists():
        fail('%s is left from an HDR install of this name; this build has no sidecar, so the engine would play it as HDR. '
             'Remove it or pass --hdr' % side_dst, 2)

    leaf = Path(dest).name
    work = (a.work or ROOT / 'out/install' / leaf).resolve()
    if work == target.parent or project in work.parents:
        fail('--work must be outside the project', 2)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    staged = work / (leaf + '.efkefc')
    print('1. staging build')
    print('  ' + build(a.tool, spec, staged)[:110])
    print('2. lint --strict')
    check_staged(a, staged)

    # 2c. The resource copier never overwrites a different file of the same name; it saves this build's under a hash
    # suffix. Right when another effect in the folder reads that file (variants sharing one folder, AGENTS.md); a
    # stale copy when none does (2026-12-06: a Unity builder round into its effect's shared Edited/ folder failed
    # VERIFY on the rename and left 36 files in the project).
    dest_dir = target.parent
    rels = staged_files(work, staged)
    clash = [r for r in rels if (dest_dir / r).is_file() and (dest_dir / r).read_bytes() != (work / r).read_bytes()]
    print('2c. resources against %s' % dest_dir)
    users = {r: readers(dest_dir, r, target.resolve()) for r in clash}
    stale = [r for r in clash if not users[r]]
    if stale:
        fail('a different %s is already in the project and no other effect in %s reads it: a stale copy (from an '
             'earlier install of this effect?). Delete it, or give the new file its own name, and rerun; nothing was '
             'installed.\n%s' % (Path(stale[0]).name, dest_dir, '\n'.join('  %s' % (dest_dir / r) for r in stale)))
    allowed = set()
    if clash:
        mirror = work / 'shared-folder'
        seeds = {}
        for r in clash:
            print('  %s differs from the one %s read%s: the copier saves this build\'s under a hash suffix'
                  % (r, ', '.join(users[r]), 's' if len(users[r]) == 1 else ''))
            for f in [dest_dir / r] + renamed_siblings(dest_dir / r):
                rel = f.relative_to(dest_dir).as_posix()
                if rel not in seeds:
                    (mirror / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, mirror / rel)
                    seeds[rel] = f.read_bytes()
        # staged again beside copies of those files, so the staged build makes the copier's exact choices
        staged = mirror / (leaf + '.efkefc')
        print('  staged again as the shared folder saves it (edit --shared-folder)')
        print('  ' + build(a.tool, spec, staged, shared=True)[:110])
        for rel, data in seeds.items():
            if (mirror / rel).read_bytes() != data:
                who = readers(dest_dir, rel, target.resolve())
                if who:
                    fail('this build would rewrite %s, which %s read%s: the copier names a renamed copy after its source '
                         'path, so a changed resource rebuilt from the same path lands on the earlier copy. Give the '
                         'resource a new name or path, or install into another folder; nothing was installed.'
                         % (dest_dir / rel, ', '.join(who), 's' if len(who) == 1 else ''))
                allowed.add(dest_dir / rel)
                print('  %s is rewritten (no other effect reads it)' % rel)
        print('2. lint --strict (the shared-folder build)')
        check_staged(a, staged)
        rels = staged_files(mirror, staged)
    new = [r for r in rels if not (dest_dir / r).exists()]
    print('  %d resource file(s): %d new, %d already in the project' % (len(rels), len(new), len(rels) - len(new)))
    check_baked_scale([(leaf, staged)] + partners, played_scales(anim_path, dest, a.id, a.scale, a.no_animation),
                      a.baked_scale_ok)
    warn_push_scale([(leaf, staged)] + partners, played_scales(anim_path, dest, a.id, a.scale, a.no_animation))

    # 3 and 4 as one: a failure from here on leaves the project as it was (ProjectWrite)
    print('3. install into ' + str(target))
    write = ProjectWrite([target, side_dst] + [dest_dir / r for r in rels], work / 'backup')
    write.begin()
    _undo = write.undo
    try:
        print('  ' + build(a.tool, spec, target, shared=bool(clash))[:110])
        if target.read_bytes() != staged.read_bytes():
            fail('installed file differs from the staged build')
        print('  identical to the staged build')
        touched = write.changed(allowed | {target, side_dst})
        if touched:
            fail('the build changed files that were already in the project:\n%s' % '\n'.join('  %s' % p for p in touched))
        if side is not None:
            side_dst.write_text(json.dumps(side, indent=2) + '\n', encoding='utf-8')
            print('  HDR sidecar written: ' + str(side_dst))

        if a.no_animation:
            _undo = None
            kept_warning(project, dest, a.kept)
            print('INSTALL OK: %s (no animation; Animations.json unchanged)' % dest)
            return
        print('4. animation')
        offsets = {k: v for k, v in (('offsetX', a.offset_x), ('offsetY', a.offset_y), ('scale', a.scale),
                                     ('alignBottom', None if a.align_bottom is None else a.align_bottom == 'true'))
                   if v is not None} or None
        anim_id = (repoint_animation(anim_path, a.id, dest, a.display_type, offsets) if a.id is not None
                   else add_animation(anim_path, dest, a.name, a.replace, a.display_type, offsets))
        _undo = None
    except BaseException:
        if _undo is not None:      # not a fail(): an exception or an interrupt
            undo, _undo = _undo, None
            print('INSTALL STOPPED: ' + undo(), flush=True)
        raise

    if a.ingame:
        print('5. in-game run')
        cases = [('not preloaded (uncovered cast)', [])]
        if (project / 'js/plugins/ReactorEffectPreload.js').is_file():
            cases.append(('preloaded (ReactorEffectPreload)', ['--preload-id']))
        else:
            print('  (no js/plugins/ReactorEffectPreload.js in the project: preloaded case not measured)')
        for label, extra in cases:
            print('  ' + label + ':')
            r = run(ingame_argv(project, work, anim_id, a.port, extra, a.endless), cwd=ROOT)
            for line in r.stdout.splitlines():
                if line.startswith('time-') or line.startswith('INGAME'):
                    print('    ' + re.sub(r'\s+', ' ', line))
            if r.returncode != 0:
                fail('in-game run exit %d' % r.returncode)
    kept_warning(project, dest, a.kept)
    print('INSTALL OK: %s as animation %d' % (dest, anim_id))


def kept_warning(project, dest, kept_file):
    """A WARNING when no kept entry covers the round just installed (kept.py check_round); never a refusal."""
    try:
        st, d = KP.check_round(project, dest, kept_file)
    except (OSError, ValueError, KeyError) as ex:
        print('  WARNING: KEPT LIST unreadable (%s): %s' % (kept_file, ex))
        return
    if st == 'NO KEPT LIST':
        print('  WARNING: KEPT LIST %s not found: the kept-effects baseline cannot cover this round' % d)
    elif st == 'UNCOVERED':
        print('  WARNING: KEPT LIST: no kept entry covers %s, so a tool change can alter this round unseen. Add its '
              'manifest to %s (new-round skill), or list it in %s with the reason (tools/install/kept.py)'
              % (', '.join(d), kept_file, Path(kept_file).with_name(KP.EXEMPT_NAME)))
    elif st == 'EXEMPT':
        print('  kept list: not covered, exempt: %s' % d)


def ingame_argv(project, work, anim_id, port, extra=(), endless=False):
    """tools/ingame/run.js's command for the in-game check: two plays of the animation. endless: the effect loops by
    design, so run.js takes not ending as its due (--endless) and 600 game frames a play are enough to see it play
    (an aura read INSTALL FAIL on every install for not ending, 2026-12-12)."""
    return (['node', ROOT / 'tools/ingame/run.js', '--project', project, '--out', work / 'ingame', '--ids', anim_id,
             '--repeat', 2, '--port', port] + list(extra) + (['--endless', '--max-frames', 600] if endless else []))


if __name__ == '__main__':
    main()
