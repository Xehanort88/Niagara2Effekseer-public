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


def write_cast(work, tag, frames, target=(412, 416), squares=True, status='ok', png=False, slid=None):
    """frames: {n: net light}; the rest are the plain backdrop. target: game px of a 1280 x 720 screen. slid: the square's
    centre where the engine slid it; such a record names the target's own place too, unless target is None."""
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
        q = {'x': (slid or target)[0], 'y': (slid or target)[1], 'half': 720}
        if slid and target:
            q['target'] = {'x': target[0], 'y': target[1]}
        c.update(drawSquares=[q], screen=[1280, 720])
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


def place_tests():
    rec = lambda *q: {'tag': 'S1-x', 'capture': {'size': [640, 360], 'screen': [1280, 720], 'drawSquares': list(q)}}

    def place(*q):
        try:
            return L.target_place(rec(*q))
        except L.Refused as e:
            return str(e)
    sq = lambda x, **kw: dict({'x': x, 'y': 416, 'half': 720}, **kw)
    check("place: a slid square's target is read at its own place", place(sq(560, target={'x': 340, 'y': 416})) == (170, 208))
    check('place: an older record at the target is read as before', place(sq(340)) == (170, 208))
    check('place: a square at the end of its slide without a target is refused', 'ours.origin' in place(sq(560)) and 'ours.origin' in place(sq(720)), place(sq(560)))
    check('place: two targets are refused', '2 targets' in place(sq(340), sq(400)))
    check("place: the edge test keeps the square's own columns", L.squares(rec(sq(560, target={'x': 340, 'y': 416}))) == [(280, 208, 360)])


def texture():
    """A scene with something to shift: blocks of light and dark, 760 x 360."""
    n = np.random.default_rng(3).uniform(20, 120, (30, 64))
    return np.repeat(np.repeat(n, 12, 0), 12, 1)[:, :760]


def pan_tests():
    t, rng, m = texture(), np.random.default_rng(4), np.ones((H, W), bool)
    view = lambda x: np.repeat(t[:, int(x):int(x) + W, None], 3, 2).astype(np.float32)
    secs = np.arange(8) / 30
    move = lambda fs, mask=m: L.camera_move(fs, secs, mask)
    said = move([view(x) for x in (0, 12, 24, 36, 48, 48, 48, 48)])
    check('pan: a camera that swings and then stands is found, with its last move', said and '12 px' in said and '0.13 s' in said, said)
    said = move([view(x) for x in range(0, 16, 2)])
    check('pan: a slow drift is found from first to last', said and '14 px' in said, said)
    check('pan: a still scene passes', move([view(20)] * 8) is None)
    check('pan: 2 px of camera shake pass', move([view(20 + 2 * (i % 2)) for i in range(8)]) is None)

    def with_(f):
        return [f(i, view(20).copy()) for i in range(8)]

    def snow(i, a):
        for _ in range(900):
            y, x = rng.integers(0, H - 4), rng.integers(0, W - 4)
            a[y:y + 3, x:x + 3] = 235
        return a

    def enemy(i, a):
        x = 200 + 10 * i
        a[120:220, x:x + 70] = 200
        return a
    check('pan: snow passes', move(with_(snow)) is None, move(with_(snow)))
    check('pan: an enemy that walks passes', move(with_(enemy)) is None, move(with_(enemy)))
    check('pan: a glow that swells passes', move(with_(lambda i, a: a + 20 * i)) is None)
    half = m.copy()
    half[:, :400] = False
    left = [np.concatenate([view(12 * i)[:, :390], view(20)[:, 390:]], 1) for i in range(8)]
    check('pan: what moves inside an ignored box does not count', move(left, half) is None and move(left) is not None)


def steady_tests():
    t = texture()
    def view(x, lit=1.0):                                            # the scene moved by x px, below a pixel too
        i = int(np.floor(x)); f = x - i
        return np.repeat((lit * (t[:, i:i + W] * (1 - f) + t[:, i + 1:i + 1 + W] * f))[:, :, None], 3, 2).astype(np.float32)
    dx, dy, clear = L.phase_shift(view(40)[90:150, 0:135, 0], view(46)[90:150, 0:135, 0])
    check('steady: a shift is read, at the edge of the picture too', abs(dx + 6) < 0.2 and abs(dy) < 0.2 and clear > L.CLEAR, (dx, dy, clear))
    dx = L.phase_shift(view(40)[90:150, 0:135, 0], view(43.5, 0.5)[90:150, 0:135, 0])[0]
    check('steady: half a pixel, and through a change of light', abs(dx + 3.5) < 0.3, dx)
    x_at = lambda s: 50 + 8 * np.sin(s * 2.5)
    g = {'video': 'v.mp4', 'empty': [0.0, 0.5], 'steady': {'area': [0, 90, 135, 150]}}
    rd = lambda s: view(x_at(s)) + (200 if 1.0 < s < 1.15 else 0)    # a flash on the way
    secs = list(np.arange(0, 2.5, 0.1))
    move, said = L.sway(rd, g, secs)
    left = [np.abs(L.moved(rd(s), *move[int(round(s * 60))]) - view(x_at(0.25)))[:, 20:-20].mean() for s in secs if not 1 < s < 1.15]
    raw = [np.abs(rd(s) - view(x_at(0.25)))[:, 20:-20].mean() for s in secs if not 1 < s < 1.15]
    check('steady: a swaying video stands still after it', max(left) < 0.25 * max(raw), (max(left), max(raw), said))
    half = L.sway(rd, dict(g, steady={'area': [0, 90, 135, 150], 'share': 0.5}), secs)[0]
    check('steady: share takes out that part of it', abs(half[60][0] - 0.5 * move[60][0]) < 1e-6)
    rng = np.random.default_rng(8)

    def why(f, **kw):
        try:
            return L.sway(f, dict(g, **kw), secs)[1]
        except L.Refused as e:
            return str(e)
    check('steady: a flat area is refused', 'texture' in why(lambda s: np.full((H, W, 3), 40, np.float32)))
    cover = lambda s: view(50) if s < 0.5 else view(rng.uniform(0, 110))
    check('steady: an area the effect covers is refused', 'cannot be followed' in why(cover), why(cover))
    full = np.ones((H, W), bool)
    check('steady: a camera that stands elsewhere at a moment is found', 10 < L.stands_off(view(50), view(62), full) < 14)
    check('steady: ... one 50 px off too', 48 < L.stands_off(view(20), view(70), full) < 52)
    check('steady: ... not one that stands where it stood', L.stands_off(view(50), view(50) + 30, full) == 0)
    menu = view(62)
    menu[:120, 200:440] = view(50)[:120, 200:440]
    check('steady: ... menus that stay put do not hide it', L.stands_off(view(50), menu, full) > 10)
    fire = view(50)
    fire[100:260, 200:440] = rng.uniform(0, 255, (160, 240, 1))
    check('steady: ... an effect over a still scene is not one', L.stands_off(view(50), fire, full) == 0)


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
    # the square slid to 560 while the effect stands at 412: read at its own place, the same casts pass
    for s in range(6):
        src = work / 'ours/cap' / ('S%d-good' % s)
        for k, t in (('slid', [412, 416]), ('blind', None)):
            d = work / 'ours/cap' / ('S%d-%s' % (s, k))
            shutil.copytree(src, d)
            q = json.loads((d / 'results.jsonl').read_text(encoding='utf-8'))
            q['capture']['drawSquares'][0].update({'x': 560}, **({'target': {'x': t[0], 'y': t[1]}} if t else {}))
            (d / 'results.jsonl').write_text(json.dumps(q) + '\n', encoding='utf-8')
    plain, slid = run('good')[1], run('slid')
    tail = lambda out: [v for v in out.splitlines() if not v.startswith('  ours ')]
    check('footage: a slid square does not move our origin', slid[0] == 0 and tail(slid[1].replace('slid', 'good')) == tail(plain), slid[1])
    code, out = run('blind')
    check('footage: a slid square without the target is refused', code == 2 and 'ours.origin' in out, out)
    ours = lambda k: {'work': str(work / 'ours'), 'tags': 'S*-' + k, 'frame0': -4, 'origin': [206, 208]}
    check('footage: ... and read when the origin is given', run('blind', ours=ours('blind'))[0] == 0)
    tex, pan = np.repeat(texture()[:, :, None], 3, 2), work / 'pan'
    pan.mkdir()
    for n in range(100):                                             # the camera swings for 0.33 s, then the same pillar
        x, g = max(0, 100 - 5 * n), glow(200, 130, 30, 40, lum((n + 3) / 60 - 0.4) if n > 20 else 0)[..., None]
        b = tex[:, x:x + W] / 255
        Image.fromarray((255 * (b + (1 - b) * g)).astype(np.uint8)).save(pan / ('%03d.png' % n))
    mp4p = work / 'pan.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-framerate', '60', '-i', str(pan / '%03d.png'), '-crf', '8', '-pix_fmt', 'yuv420p', str(mp4p)], check=True)
    vid = lambda e: [{'video': str(mp4p), 'clock': [[0.34, 9, 0.4]], 'empty': e, 'origin': [200, 200]}]
    code, out = run('good', game=vid([0.0, 0.34]))
    check('footage: an empty stretch with a moving camera is refused', code == 2 and 'camera moves' in out and '10 px' in out, out)
    code, out = run('good', game=[dict(vid([0.0, 0.34])[0], steady={'area': [420, 20, 620, 200]})])
    check('footage: ... and judged once steadied', code in (0, 1) and 'steadied, the backdrop moved' in out and 'FOOTAGE good:' in out, out)
    code, out = run('good', game=vid([0.2, 0.23]))
    check('footage: a camera that moved on after a still stretch is warned of', 'the camera stands elsewhere' in out, out)
    code, out = run('good', game=vid([0.34, 0.37]))
    check('footage: our place and where it is from are printed', "an older capture, its square stands on the target" in out, out)
    check('footage: a still camera is not warned of', 'stands elsewhere' not in out, out)
    check('footage: the same video against its still stretch is judged', code in (0, 1) and 'FOOTAGE good:' in out, out)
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
    place_tests()
    pan_tests()
    steady_tests()
    if shutil.which('ffmpeg'):
        footage_tests(work / 'f')
    else:
        print('SKIP: footage cases, no ffmpeg on PATH')
    print('%d failure(s)' % len(FAILS))
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
