"""Tests for the preview skill's backdrop check and runner time limit (no browser).
usage: python tools/ingame/test_preview_backdrop.py"""
import csv
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('preview', ROOT / '.claude/skills/run-niagara2effekseer/preview.py')
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)
FAILS = []
W, H = 64, 36


def check(name, cond, detail=''):
    print(('ok   ' if cond else 'FAIL ') + name + ('' if cond else '  ' + str(detail)[:400]))
    if not cond:
        FAILS.append(name)


# ASSEMBLER TEST PROJECT as captured (out/edits/preview-backdrop-check-20261114): good backdrop ~36 over the upper
# 70 %, sceneMean [26.1, 29.7, 41]; a lost one leaves sceneMean [7.9, 6.3, 10.8] and an upper frame of mean ~3.7.
GOOD, LOST_BLACK, LOST_DIM = [30, 36, 44], [0, 0, 0], [4, 3, 4]      # LOST_DIM: dark but no pure-black pixel
GOOD_SCENE, LOST_SCENE = [26.1, 29.7, 41], [7.9, 6.3, 10.8]
PROJECT = 'D:/x/ASSEMBLER TEST PROJECT'


def write_capture(out, lost, status='ok', frames=3, back=None, scene=None):
    """A run.js result: frames with or without the backdrop; the effect covers part of frames between the first and last.
    frames=1: a one-frame capture (an --efk copy with every node hidden, the 'empty' reference of debug captures)."""
    d = out / 'capture-1'
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob('f*.rgba'): f.unlink()
    back = back or (LOST_BLACK if lost else GOOD)
    frame = bytearray(bytes(back + [255]) * (W * H))
    (d / 'f000.rgba').write_bytes(frame)
    if frames > 1:
        busy = bytearray(frame)
        for y in range(H // 4):                      # a bright effect over part of the frame
            for x in range(W):
                busy[(y * W + x) * 4:(y * W + x) * 4 + 3] = bytes([250, 200, 100])
        for n in range(1, frames - 1): (d / ('f%03d.rgba' % n)).write_bytes(busy)
        (d / ('f%03d.rgba' % (frames - 1))).write_bytes(frame)
    rec = {'status': status, 'capture': {'frames': frames, 'ended': True, 'size': [W, H]}, 'failures': [], 'warnings': [],
           'sceneMean': scene if scene is not None else (LOST_SCENE if lost else GOOD_SCENE)}
    (out / 'results.jsonl').write_text(json.dumps(rec) + '\n', encoding='utf-8')


def run(tmp, script, frames=3, project=PROJECT, **kw):
    """run_capture with run.js replaced: each call takes the next (lost, returncode) from script; lost may also be a
    dict of write_capture arguments."""
    calls = []

    def fake(cmd, log, timeout):
        lost, code = script[len(calls)]
        calls.append(cmd)
        opt = lost if isinstance(lost, dict) else {'lost': lost}
        write_capture(Path(cmd[cmd.index('--out') + 1]), **dict({'frames': frames}, **opt))
        return code

    args = NS(work=str(tmp), project=project, port=9000, step=1, capture_seconds=4, **kw)
    with patch.object(P, 'run_capture_process', fake), patch.object(P, 'free_port', lambda p: p):
        return P.run_capture(args, 't', 1, '', []), len(calls)


# Either exit normally or keep both processes alive well beyond preview's 3 s limit. The fixture itself
# has a short limit so even a regression cannot leave a hanging test process behind.
RUNNER_FIXTURE = """
import json, os, subprocess, sys, time
from pathlib import Path

mode = sys.argv[1]
out = Path(sys.argv[sys.argv.index('--out') + 1])
out.mkdir(parents=True, exist_ok=True)
print('fixture stdout', flush=True)
print('fixture stderr', file=sys.stderr, flush=True)
if mode != 'normal':
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(12)'])
    (out / 'pids.json').write_text(json.dumps([os.getpid(), child.pid]), encoding='utf-8')
if mode != 'no-record':
    with (out / 'results.jsonl').open('a', encoding='utf-8') as log:
        log.write(json.dumps({'tag': 'capture-1', 'status': 'ok', 'capture': {'frames': 3, 'ended': True}}) + '\\n')
if mode != 'normal':
    time.sleep(12)
"""


def pid_running(pid):
    if os.name == 'nt':
        result = subprocess.check_output(['tasklist', '/FI', 'PID eq %d' % pid, '/FO', 'CSV', '/NH'], text=True)
        return any(len(row) > 1 and row[1] == str(pid) for row in csv.reader(result.splitlines()))
    # A killed orphan may briefly remain as a zombie until its new parent reaps it.
    result = subprocess.run(['ps', '-p', str(pid), '-o', 'stat='], capture_output=True, text=True)
    return any(not state.startswith('Z') for state in result.stdout.split())


def timeout_case(work, mode):
    project = work / 'fixture-project'
    (project / 'data').mkdir(parents=True)
    (project / 'data/Animations.json').write_text('[]', encoding='utf-8')
    out = work / 'cap/anim1'
    if mode == 'no-record':
        # A previous result for this same job must not count as this invocation's result.
        write_capture(out, False)
    command = [sys.executable, '-c', RUNNER_FIXTURE, mode]
    argv = ['preview.py', 'capture', '--work', str(work), '--project', str(project), '--ids', '1',
            '--run-timeout', '3']
    output = io.StringIO()
    start = time.monotonic()
    with patch.object(P, 'RUN_JS', command), patch.object(sys, 'argv', argv), redirect_stdout(output):
        try:
            P.main()
        except SystemExit as e:
            code = e.code
    run_elapsed = time.monotonic() - start
    output = output.getvalue()
    expected = {
        'record': (0, 'RUN.JS DID NOT EXIT after 3 s'),
        'no-record': (1, 'RUN.JS TIMEOUT after 3 s, no result'),
        'normal': (0, ''),
    }[mode]
    summary = [line.strip() for line in output.splitlines() if line.strip().startswith('anim1 ')]
    for line in summary:
        print('       ' + line)
    check(mode + ': runner verdict', code == expected[0]
          and [line.split(maxsplit=1)[1] for line in summary if 'RUN.JS ' in line] == ([expected[1]] if expected[1] else [])
          and (code != 0 or any('exit 0  status ok  frames 3  ended True' in line for line in summary)), output)
    log = (work / 'scratch/capture-anim1.log').read_text(encoding='utf-8')
    check(mode + ': stdout and stderr retained in the capture log',
          'fixture stdout' in log and 'fixture stderr' in log, log)
    if mode != 'normal':
        check(mode + ': timeout returned before the fixture could exit on its own', run_elapsed < 10, run_elapsed)
        pids = json.loads((out / 'pids.json').read_text(encoding='utf-8'))
        deadline = time.monotonic() + 2
        alive = [pid for pid in pids if pid_running(pid)]
        while alive and time.monotonic() < deadline:
            time.sleep(.05)
            alive = [pid for pid in alive if pid_running(pid)]
        check(mode + ': runner PID and child PID exited', not alive, alive)
    elapsed = time.monotonic() - start
    check(mode + ': check finished in under 20 s', elapsed < 20, elapsed)


def main():
    lost = P.backdrop_lost
    with tempfile.TemporaryDirectory() as td:
        t = Path(td)
        write_capture(t / 'ok', False)
        write_capture(t / 'bad', True)
        check('healthy backdrop is not flagged', not lost(t / 'ok', project=PROJECT))
        check('black backdrop is flagged', lost(t / 'bad', project=PROJECT))
        check('no frames, healthy record: nothing to flag', not lost(t / 'empty', {'sceneMean': GOOD_SCENE}, project=PROJECT))
        (t / 'bigger').mkdir()
        write_capture(t / 'bigger', False)
        rec = json.loads((t / 'bigger/results.jsonl').read_text(encoding='utf-8'))
        check('a frame of another size is skipped, not crashed on',
              not lost(t / 'bigger', {'capture': {'size': [10, 10]}, 'sceneMean': GOOD_SCENE}, project=PROJECT), rec)

        # The two 2026-11-14 misses: a one-frame empty reference and a full capture, both 'status ok'.
        for n in (1, 334):
            write_capture(t / ('g%d' % n), False, frames=n)
            check('%d-frame capture, good backdrop: not flagged' % n, not lost(t / ('g%d' % n), project=PROJECT))
            write_capture(t / ('d%d' % n), True, frames=n, back=LOST_DIM)
            check('%d-frame capture, dim lost backdrop (no pure black): flagged' % n, lost(t / ('d%d' % n), project=PROJECT))
            write_capture(t / ('s%d' % n), True, frames=n, back=GOOD)
            check('%d-frame capture, lost sceneMean but bright f000: flagged' % n,
                  'scene mean' in (lost(t / ('s%d' % n), project=PROJECT) or ''))
            write_capture(t / ('n%d' % n), True, frames=n, back=LOST_DIM, scene=[])
            check('%d-frame capture, no sceneMean: f000 floor alone flags it' % n, lost(t / ('n%d' % n), project=PROJECT))
        write_capture(t / 'u', True, frames=1, back=LOST_DIM, scene=LOST_SCENE)
        check('a project without a reference: absolute f000 floor', lost(t / 'u', project='D:/x/OTHER') is not None)
        write_capture(t / 'v', False, frames=1, back=[12, 14, 16], scene=[12, 14, 16])
        check('a project without a reference: a dim real backdrop passes', lost(t / 'v', project='D:/x/OTHER') is None)
        check('--backdrop-floor overrides the f000 floor',
              lost(t / 'v', project='D:/x/OTHER', floor=20) is not None and lost(t / 'g1', project=PROJECT, floor=2) is None)
        write_capture(t / 'deliberate_bg', True, frames=3, back=LOST_BLACK, scene=LOST_SCENE)
        rec_bg = json.loads((t / 'deliberate_bg/results.jsonl').read_text(encoding='utf-8'))
        rec_bg['backdrop'] = str(t / 'ice.png')
        check('deliberate backdrop record is not flagged even when black',
              lost(t / 'deliberate_bg', rec=rec_bg, project=PROJECT) is None)
        rec_ov = json.loads((t / 'd1/results.jsonl').read_text(encoding='utf-8'))
        rec_ov['servedOverrides'] = ['/img/pictures/N2E_BG.png']
        check('served N2E_BG override is not flagged even when dim',
              lost(t / 'd1', rec=rec_ov, project=PROJECT) is None)

        check('good first take: one run, exit 0', run(t / 'a', [(False, 0)]) == (0, 1))
        check('lost then good: retaken, exit 0', run(t / 'b', [(True, 0), (False, 0)]) == (0, 2))
        check('lost on every take: exit 1 after the retakes', run(t / 'c', [(True, 0)] * 3) == (1, 3))
        check('retakes 0: one run, exit 1', run(t / 'd', [(True, 0)], retakes=0) == (1, 1))
        check('black backdrop allowed: no retake, exit 0', run(t / 'e', [(True, 0)], black_backdrop_ok=True) == (0, 1))
        check('deliberate --backdrop with black frames: no retake, exit 0',
              run(t / 'e_bg', [(True, 0)], backdrop=str(t / 'ice.png')) == (0, 1))
        check('a failed run is not retaken', run(t / 'f', [(False, 1)]) == (1, 1))
        dim = {'lost': True, 'back': LOST_DIM}
        check('one-frame capture, dim lost then good: retaken, exit 0', run(t / 'g', [(dim, 0), (False, 0)], frames=1) == (0, 2))
        check('one-frame capture, lost on every take: exit 1', run(t / 'h', [(dim, 0)] * 3, frames=1) == (1, 3))
        check('one-frame capture, good: one run, exit 0', run(t / 'i', [(False, 0)], frames=1) == (0, 1))
        for mode in ('record', 'no-record', 'normal'):
            timeout_case(t / mode, mode)
        # cmd_capture pass-through and missing-file refusal
        bg_proj = t / 'bg-proj'
        (bg_proj / 'data').mkdir(parents=True)
        (bg_proj / 'data/Animations.json').write_text('[]', encoding='utf-8')
        bg_img = t / 'ice.png'
        bg_img.write_bytes(b'PNG')
        seen_cmds = []

        def fake_capture_all(a, one, extra):
            seen_cmds.append(list(extra))
            return 0

        with patch.object(P, 'capture_all', fake_capture_all), patch.object(sys, 'argv', [
            'preview.py', 'capture', '--work', str(t / 'wbg'), '--project', str(bg_proj),
            '--ids', '1', '--backdrop', str(bg_img), '--backdrop-clean',
        ]):
            try:
                P.main()
            except SystemExit as e:
                bg_code = e.code
        check('cmd_capture passes --backdrop and --backdrop-clean',
              bg_code == 0 and seen_cmds == [['--troop', '1', '--backdrop', str(bg_img.resolve()), '--backdrop-clean']],
              seen_cmds)
        with patch.object(sys, 'argv', [
            'preview.py', 'capture', '--work', str(t / 'wbg2'), '--project', str(bg_proj),
            '--ids', '1', '--backdrop', str(t / 'missing.png'),
        ]):
            try:
                P.main()
                miss_code = 0
            except SystemExit as e:
                miss_code = e.code
        check('cmd_capture exits 2 when --backdrop image is missing', miss_code == 2, miss_code)
        clean_case(t / 'clean')
        readers_case(t / 'readers')
        align_case(t / 'align')
    h = subprocess.run([sys.executable, str(ROOT / '.claude/skills/run-niagara2effekseer/preview.py'), 'capture', '--help'],
                       capture_output=True, text=True)
    check('capture --help builds (argparse checks every help string)',
          h.returncode == 0 and '--backdrop-floor' in h.stdout
          and '--backdrop IMAGE' in h.stdout and '--backdrop-clean' in h.stdout
          and '--run-timeout SECONDS' in h.stdout and '--align-bottom {true,false}' in h.stdout and '600 + 3 x --capture-seconds' in ' '.join(h.stdout.split()),
          h.stderr[-300:])
    print('%d failure(s)' % len(FAILS))
    return 1 if FAILS else 0


def align_case(t):
    """--efk sets alignBottom like scale (default false), whatever the borrowed id has; a NOTE names a borrowed id
    installed with the other value (2026-12-06: it kept the borrowed record's, out/edits/toolfix-bpboost-20261206)."""
    proj = t / 'proj'
    (proj / 'data').mkdir(parents=True)
    (proj / 'data' / 'Animations.json').write_text(json.dumps(
        [None, {'id': 1, 'effectName': 'A', 'alignBottom': False}, {'id': 2, 'effectName': 'B', 'alignBottom': True}]),
        encoding='utf-8')
    efk = t / 'X.efkefc'
    efk.write_bytes(b'x')
    for want, kw in (('false', {}), ('true', {'align_bottom': 'true'}), ('false', {'align_bottom': 'false'})):
        seen = []
        a = NS(efk=[str(efk)], id=None, project=proj, scale=84, display_type=0, offset_x=0, offset_y=0, tag_prefix='',
               prepare='', ids=None, align_bottom=kw.get('align_bottom', 'false'))
        out = io.StringIO()
        with patch.object(P, 'run_capture', lambda args, tag, anim, prep, extra: seen.append((anim, prep)) or 0),                 redirect_stdout(out):
            P.capture_all(a, 'ONE;', [])
        prep = seen[0][1] if seen else ''
        check('--efk %s: the repointed animation 2 gets A.alignBottom = %s' % (kw or 'default', want),
              seen and seen[0][0] == 2 and ('A.alignBottom = %s;' % want) in prep and 'alignBottom %s)' % want in out.getvalue(),
              (seen, out.getvalue()))
        check('--efk %s: a NOTE when the borrowed id is installed with the other value' % (kw or 'default'),
              ('NOTE: animation 2 is installed with alignBottom true' in out.getvalue()) == (want == 'false'), out.getvalue())


def clean_case(t):
    """clean refuses a --work with no cap/ or png/ (the cap/ folder itself was given: it deleted nothing and said
    'deleted 0 raw file(s)'), and on the folder holding cap/ deletes the light frames."""
    def clean(work):
        err = io.StringIO()
        with patch.object(sys, 'stderr', err), redirect_stdout(io.StringIO()):
            try:
                P.cmd_clean(NS(work=str(work), force=True, keep_frames=True))
                code = 0
            except SystemExit as e:
                code = e.code
        return code, err.getvalue()
    task = t / 'task'
    cap = task / 'cap' / 'Ruin-iso' / 'capture-1336'
    cap.mkdir(parents=True)
    (cap / 'f001.rgba').write_bytes(b'\0' * 16)
    (cap / 'lf001.f32').write_bytes(b'\0' * 16)
    code, err = clean(task / 'cap')
    check('clean refuses the cap/ folder itself and names the folder holding it',
          code == 1 and 'is a cap/ folder' in err and str(task) in err and (cap / 'lf001.f32').exists(), (code, err))
    (t / 'empty').mkdir(parents=True)
    code, err = clean(t / 'empty')
    check('clean refuses a folder with no cap/ or png/', code == 1 and 'no cap/ or png/' in err, (code, err))
    code, err = clean(task)
    check('clean on the folder holding cap/ deletes the light frames, keeps a frame with no PNG',
          code == 0 and not (cap / 'lf001.f32').exists() and (cap / 'f001.rgba').exists(), (code, err))


def readers_case(t):
    """clean's other-readers check names the task folder under out/edits, not the work folder's last name: clean
    refused a task's view/ folder on six scripts holding `--view-pitch` and counted the task's own
    scratch/ beside view/ (2026-12-06)."""
    edits = t / 'out' / 'edits'
    def script(task, name, text):
        d = edits / task / 'scratch'
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_text(text, encoding='utf-8')
    work = edits / 'warp-20261206' / 'view'
    (work / 'cap').mkdir(parents=True)
    script('ts-rounds', 'kit.sh', 'python build.py --view-pitch -7\n')
    script('warp-20261206', 'probe.py', "W = 'out/edits/warp-20261206/view'\n")
    got = [p.name for p in P.clean_readers(work, edits)]
    check('a word equal to the work folder name (--view-pitch) and the task own scratch/ are no readers',
          got == [], got)
    script('other-task', 'reuse.py', "src = 'out/edits/warp-20261206/view/png'\n")
    script('third-task', 'base.sh', 'T=out/edits/warp-20261206; ls $T/view\n')
    got = sorted(p.name for p in P.clean_readers(work, edits))
    check('another task script naming the task folder is a reader, with or without the subfolder',
          got == ['base.sh', 'reuse.py'], got)
    got = [p.name for p in P.clean_readers(edits / 'warp-20261206', edits)]
    check('the task folder itself as --work: the same readers', sorted(got) == ['base.sh', 'reuse.py'], got)
    outside = t / 'elsewhere' / 'caps'
    outside.mkdir(parents=True)
    script('fourth-task', 'x.py', "p = 'D:/elsewhere/caps'\n")
    got = [p.name for p in P.clean_readers(outside, edits)]
    check('a work folder outside out/edits keeps the name match', got == ['x.py'], got)


if __name__ == '__main__':
    sys.exit(main())
