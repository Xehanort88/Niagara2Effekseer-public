"""Tests for lookcheck.py on synthetic pictures (no browser; the video case needs ffmpeg).
usage: python tools/ingame/test_lookcheck.py --work out/tests/ingame-lookcheck"""
import argparse
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lookcheck as L  # noqa: E402

FAILS = []
W, H = 640, 360
BACK = np.array([30, 36, 44], np.float32)


def check(name, cond, detail=''):
    print(('ok   ' if cond else 'FAIL ') + name + ('' if cond else '  ' + str(detail)[:600]))
    if not cond:
        FAILS.append(name)


def call(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = L.main([str(a) for a in argv])
    return code, out.getvalue()


def add(net):
    """The backdrop with a net display light 0..1 added (the share of what the backdrop left free)."""
    b = np.broadcast_to(BACK, (H, W, 3)) / 255
    return np.clip(255 * (b + (1 - b) * net[..., None]), 0, 255)


def glow(cx, cy, sx, sy, top):
    y, x = np.mgrid[0:H, 0:W]
    return top * np.exp(-((x - cx) / sx) ** 2 - ((y - cy) / sy) ** 2)


def cut_at(net, col):
    n = net.copy()
    n[:, int(col):] = 0
    return n


def write_cast(work, tag, frames, target=(412, 416), squares=True, status='ok', png=False):
    """frames: {n: net light}; the rest are the plain backdrop. target: game px of a 1280 x 720 screen."""
    cap = work / 'cap' / tag / 'capture-1'
    cap.mkdir(parents=True, exist_ok=True)
    last = max(frames) + 1
    for n in range(last + 1):
        a = add(frames.get(n, np.zeros((H, W)))).astype(np.uint8)
        if png:
            d = work / 'png' / tag
            d.mkdir(parents=True, exist_ok=True)
            Image.fromarray(a).save(d / ('f%03d.png' % n))
        else:
            (cap / ('f%03d.rgba' % n)).write_bytes(np.dstack([a, np.full((H, W), 255, np.uint8)]).tobytes())
    c = {'frames': last, 'ended': True, 'size': [W, H], 'step': 1}
    if squares:
        c.update(drawSquares=[{'x': target[0], 'y': target[1], 'half': 720}], screen=[1280, 720])
    (cap.parent / 'results.jsonl').write_text(json.dumps({'tag': tag, 'status': status, 'capture': c}) + '\n', encoding='utf-8')


def edge_tests(work):
    noise = np.random.default_rng(1).normal(0, 0.004, (H, W))
    wide = glow(400, 120, 260, 90, 0.5)
    cases = {                                                       # a group's target: column 566; a single one's: 530
        'whole': ((412, 416), {2: wide + noise}, 'OK'),
        'cutgroup': ((412, 416), {2: cut_at(wide, 566)}, 'CUT'),
        'cutsingle': ((340, 416), {2: cut_at(wide, 530)}, 'CUT'),
        'elsewhere': ((412, 416), {2: cut_at(wide, 530)}, 'OK'),    # a shape's own edge, not the square's
    }
    streak = np.zeros((H, W))
    for x in range(380, 640):
        y = int(60 + (x - 380) * 0.25)
        streak[y:y + 6, x] = 0.9
    cases['streak'] = ((412, 416), {2: streak}, 'OK')               # a slanted streak crossing the column whole
    cases['chopped'] = ((412, 416), {2: cut_at(streak, 566)}, 'CUT')
    for k, (target, frames, _) in cases.items():
        for s in range(6):
            write_cast(work / 'edge', 'S%d-%s' % (s, k), frames, target, png=s == 5)
    code, out = call('edge', work / 'edge', '--out', work / 'edge.json', *sum((['--efk', efk(work, k)] for k in cases), []))
    look = json.loads((work / 'edge.json').read_text(encoding='utf-8'))['effects']
    for k, (target, _, want) in cases.items():
        e = look[L.sha(efk(work, k))]['edge']
        check('edge: %s is %s at column %d' % (k, want, target[0] // 2 + 360), e['verdict'] == want
              and e['columns'] == [target[0] // 2 + 360], e)
    check('edge: any cut exits 1', code == 1, out)
    code, out = call('edge', work / 'edge', '--tags', '*-whole')
    check('edge: a whole effect exits 0', code == 0, out)
    code, out = call('edge', work / 'edge', '--tags', 'S0-whole,S1-whole')
    check('edge: two casts are not enough', code == 1 and 'TOO FEW CASTS' in out, out)
    write_cast(work / 'old', 'S1-x', {2: wide}, squares=False)
    code, out = call('edge', work / 'old')
    check('edge: a capture without drawSquares is refused', code == 2 and 'drawSquares' in out, out)
    write_cast(work / 'gone', 'S1-x', {2: wide})
    (work / 'gone/cap/S1-x/capture-1/f001.rgba').unlink()
    code, out = call('edge', work / 'gone')
    check('edge: a capture with frames missing is refused', code == 2 and 'capture it again' in out, out)
    write_cast(work / 'bad', 'S1-x', {2: wide}, status='fail')
    code, out = call('edge', work / 'bad')
    check('edge: a failed capture is refused', code == 2 and 'did not run' in out, out)
    f = efk(work, 'whole')
    os.utime(f, (time.time() + 1000,) * 2)
    code, out = call('edge', work / 'edge', '--tags', '*-whole', '--out', work / 'late.json', '--efk', f)
    check('edge: an effect saved after its capture gets no verdict', code == 2 and 'saved after capture' in out
          and not (work / 'late.json').exists(), out)
    code, out = call('edge', work / 'edge', '--tags', '*-whole', '--out', work / 'late.json')
    check('edge: --out without the effect file is refused', code == 2 and '--efk' in out, out)


def efk(work, name):
    f = work / (name + '.efkefc')
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b'SKFE' + name.encode())
        os.utime(f, (1e9, 1e9))
    return f


def judge_tests():
    t = np.arange(6) * 0.1
    six = lambda v: v if isinstance(v, list) else [v] * 6
    ours = {'light': [[0.1] * 6, [0.12] * 6], 'width': [[100] * 6, [110] * 6], 'height': [[80] * 6] * 2}
    dark = {m: [[0.0] * 6] * 2 for m in ours}
    game = lambda l, w=105, h=80: {'light': six(l), 'width': six(w), 'height': six(h)}
    run = lambda *g, o=ours: L.judge(t, [{'ours': o, 'game': x} for x in g], L.TOL)
    kinds = lambda f: {x['metric'] for x in f}
    check('judge: inside our spread nothing is off', run(game(0.11))[1] == [])
    check('judge: 1.3 x off in light stays within tolerance', run(game(0.077))[1] == [])
    f = run(game(0.04))[1]
    check('judge: 2.5 x too bright counts at every moment', len(f) == 6 and kinds(f) == {'light'} and f[0]['gap'] > 2, f)
    check('judge: one moment alone does not count', run(game([0.11, 0.11, 0.04, 0.11, 0.11, 0.11]))[1] == [])
    f = run(game(0.11, w=60))[1]
    check('judge: too wide counts as width', kinds(f) == {'width'} and f[0]['gap'] > 1.25, f)
    f = run(game(0.11, h=160))[1]
    check('judge: too short counts as height, below 1', kinds(f) == {'height'} and f[0]['gap'] < 0.8, f)
    f = run(game(0.0, 0, 0))[1]
    check('judge: light the game does not have counts as light only', kinds(f) == {'light'}, f)
    check('judge: dark on both sides is no fault', run(game(0.0, 0, 0), o=dark)[1] == [])
    check('judge: one video inside our spread is enough', run(game(0.04), game(0.11))[1] == [])
    check('judge: videos on both sides of ours are no fault', run(game(0.04), game(0.3))[1] == [])
    f = run(game(0.04), game(0.06))[1]
    check('judge: off against both videos counts by the nearer one', len(f) == 6 and 1.6 < f[0]['gap'] < 1.75, f)
    r, f = run(game([0.04, 0.04, None, None, 0.11, 0.11]))
    sh = lambda q, g, k=0.5: L.judge(t, [{'ours': ours, 'game': g}], L.TOL, share=(k, lambda x: x <= q))
    r2, f2 = sh(9, game(0.11, w=60))
    check('judge: a declared layer at the screen share is let pass and marked', f2 == [] and r2[0]['width'].get('share'), f2)
    check('judge: ... only at its moments', len(sh(0.15, game(0.11, w=60))[1]) == 4)
    check('judge: ... not when larger on screen than the video', len(sh(9, game(0.11, w=40))[1]) == 6)
    check('judge: ... and never for light or for too narrow', len(sh(9, game(0.04))[1]) == 6 and len(sh(9, game(0.11, w=200))[1]) == 6)
    check('judge: a moment no video shows is not judged', [x['t'] for x in f] == [0, 0.1] and r[2]['light']['videos'][0]['game'] is None, f)
    check('span: an even band reads its own width, and a little far light moves it a little', abs(L.span(np.r_[np.zeros(50), np.ones(60), np.zeros(90)]) - 60) < 1
          and L.span(np.r_[np.zeros(50), np.ones(60), np.zeros(50), np.full(10, 0.1), np.zeros(30)]) < 85)


def lag_tests():
    o = np.concatenate([np.full(30, 0.01), np.linspace(0.01, 0.3, 20), np.linspace(0.3, 0.02, 60), np.full(30, 0.02)])
    ahead = np.concatenate([o[3:], np.full(3, o[-1])])               # what ours shows at i this one shows at i - 3
    check('lag: a video three frames ahead reads +3', L.lag_of(ahead, o, 12) == 3, L.lag_of(ahead, o, 12))
    check('lag: a video twice as bright is not late', L.lag_of(2 * o, o, 12) == 0)
    gone = ahead.copy()
    gone[60:80] = np.nan
    check('lag: a stretch without footage is left out', L.lag_of(gone, o, 12) == 3)
    c = [[0, 10.0, 9.0], [12.0, 20, 10.0]]
    check('clock: a frozen stretch holds no moment', [L.video_second(c, t) for t in (0.5, 1.5, 2.5)] == [9.5, None, 12.5])


def footage_tests(work):
    """A synthetic game video: a pillar at (200, 200) that swells and fades; ours at (206, 208), half the size."""
    lum = lambda t: 0.35 * np.exp(-((t - 0.6) / 0.25) ** 2)
    fr = work / 'vid'
    fr.mkdir(parents=True)
    for n in range(100):                                             # effect second = video second - 0.4; three frames ahead
        Image.fromarray(add(glow(200, 130, 30, 40, lum((n + 3) / 60 - 0.4))).astype(np.uint8)).save(fr / ('%03d.png' % n))
    mp4 = work / 'game.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-framerate', '60', '-i', str(fr / '%03d.png'), '-crf', '8',
                    '-pix_fmt', 'yuv420p', str(mp4)], check=True)
    rng = np.random.default_rng(5)
    builds = {'good': (1.0, 15.0, 20.0), 'bright': (2.4, 15.0, 20.0), 'wide': (1.0, 27.0, 20.0), 'late': (1.0, 15.0, 20.0)}
    for k, (m, sx, sy) in builds.items():
        for s in range(6):
            j = 1 + rng.uniform(-0.08, 0.08)
            fs = {n: np.clip(glow(206, 208 - 35, sx, sy, m * j * lum((n + 4 - (20 if k == 'late' else 0)) / 60)), 0, 1) for n in range(1, 76)}
            write_cast(work / 'ours', 'S%d-%s' % (s, k), fs)
    cfg = lambda k, **kw: dict({'effect': k, 'size': 0.5, 'moments': [0.3, 0.9, 0.1], 'box': [-120, 120, 0, 150],
        'game': [{'video': str(mp4), 'clock': [[0, 9, 0.4]], 'empty': [0.0, 0.05], 'origin': [200, 200]}],
        'ours': {'work': str(work / 'ours'), 'tags': 'S*-' + k, 'frame0': -4}}, **kw)

    def run(k, *extra, **kw):
        f = work / ('%s.config.json' % k)
        f.write_text(json.dumps(cfg(k, **kw)), encoding='utf-8')
        return call('footage', f, *extra)

    code, out = run('good')
    check('footage: the same shape at half the size passes, and the lag is found', code == 0 and '+3 frame(s) ahead' in out
          and 'WARNING' in out, out)
    code, out = run('bright', '--out', work / 'look.json', '--efk', efk(work, 'bright'), '--sheet', work / 'sheet.jpg')
    check('footage: 2.4 x the light fails on light', code == 1 and 'OFF: light' in out, out)
    e = json.loads((work / 'look.json').read_text(encoding='utf-8'))['effects'][L.sha(efk(work, 'bright'))]
    check('footage: the look file holds the verdict, the faults and the video', e['footage']['verdict'] == 'FAIL'
          and e['footage']['faults'] and e['footage']['videos'][0]['sha256'] == L.sha(mp4), e)
    check('footage: the sheet is written', (work / 'sheet.jpg').is_file())
    code, out = run('wide', tol={'light': 4})
    check('footage: 1.8 x the width fails on width', code == 1 and 'OFF: width' in out and 'OFF: height' not in out, out)
    code, out = run('late')
    check('footage: a clock past the search limit is said, not hidden', 'search limit' in out, out)
    # the sky: our picture above the box against the same rows of the video; the pillar alone leaves both dark
    code, out = run('good')
    check('footage: a smaller round reads the sky, dark on both sides is no fault', 'the top 133 rows' in out and 'SKY OFF' not in out, out)
    for s in range(6):
        fs = {n: np.clip(glow(206, 208 - 35, 15.0, 20.0, lum((n + 4) / 60)) + glow(206, 40, 40, 30, lum((n + 4) / 60)), 0, 1) for n in range(1, 76)}
        write_cast(work / 'ours', 'S%d-sky' % s, fs)
    code, out = run('sky')
    check('footage: a light of ours above the box fails on the sky alone', code == 1 and 'SKY OFF: light' in out and '  OFF:' not in out, out)
    code, out = run('sky', size=1.0)
    check('footage: at the game\'s size the sky is not read', 'the sky:' not in out, out)
    code, out = run('good', screen_share={'moments': [0, 1]})
    check('footage: screen_share without a reason is refused', code == 2 and 'why' in out, out)
    code, out = run('good', ours={'work': str(work / 'ours'), 'tags': 'S0-good,S1-good', 'frame0': -4})
    check('footage: two casts are refused', code == 2 and 'needs 6' in out, out)
    code, out = run('good', ours={'work': str(work / 'ours'), 'tags': '*', 'frame0': -4})
    check('footage: tags of several effects are refused', code == 2 and 'several effects' in out, out)
    code, out = run('good', game=[{'video': str(work / 'none.mp4'), 'clock': [[0, 9, 0]], 'empty': [0, 1], 'origin': [1, 1]}])
    check('footage: a missing video is refused', code == 2 and 'no video' in out, out)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--work', required=True, type=Path)
    work = p.parse_args().work.resolve()
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    edge_tests(work)
    judge_tests()
    lag_tests()
    if shutil.which('ffmpeg'):
        footage_tests(work / 'f')
    else:
        print('SKIP: footage cases, no ffmpeg on PATH')
    print('%d failure(s)' % len(FAILS))
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
