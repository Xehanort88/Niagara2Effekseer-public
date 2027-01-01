#!/usr/bin/env python3
"""Two checks of a round's look on screen, read by tools/install/final.py before a round is called final.

    python tools/ingame/lookcheck.py edge <work> [--tags a,b] [--out look.json]
    python tools/ingame/lookcheck.py footage <look config.json> [--out look.json] [--sheet sheet.jpg]

Both read captures of the run-niagara2effekseer skill (`preview.py capture`, frames as .rgba or, after `gif`, as PNG)
at --step 1. Capture at least six seeds: effects turn and time their particles at random, and two casts once called an
edge faint that four of six showed.

edge: RPG Reactor draws an effect in a square of 2 x the screen's height centred on its target; whatever reaches
further ends in a straight upright edge. The capture records each target's square (run.js `drawSquares`), so the
column is worked out, never assumed: a single target's and a group's lie elsewhere. At that column it looks for light
that stops: `halo` is the step over 30 rows together (a glow cut off), `chop` over 4 rows (a streak cut off).
CUT when a frame has a halo over 4 of 255, or a chop over 20 that is bright inside and dark outside. A capture
without `drawSquares` (made before 2026-12-19) is refused, not guessed.

footage: our effect beside the game's own video, on screen. Light ratios of a layer or of the light buffer say nothing
about what the player sees (vignette, display curve, pinpoints that clip): one effect read 95 % there while its build-up
showed 2-3.5 x too bright (2026-12-19). The config:
    {"effect": "MyEffect-r7",
     "game": [{"video": "<mp4>", "clock": [[0, 9, 2.6]], "empty": [2.2, 2.6], "origin": [205, 210], "ignore": [[x0,y0,x1,y1]]}],
     "ours": {"work": "<work folder>", "tags": "S*-MyEffect-r7-hdr", "frame0": -14, "origin": null},
     "size": 0.676, "moments": [0.4, 3.4, 0.1], "box": [-180, 285, 60, 185]}
  game.clock   [[from, to, offset], ...] in video seconds: effect second = video second - offset within the stretch.
               A video that a capture froze gets one stretch before and one after; a moment in no stretch is not
               compared with that video;
  game.empty   [from, to]: video seconds with the scene and no effect. The brightest value each point takes there is
               the backdrop, or enemies that sway read as light. The camera must stand still in it, or that value is a
               smear of the whole scene, taken off the game's light only: one skill read a third too bright
               against a pan (2027-01-01). A stretch whose picture shifts 6 px or more is refused. A camera that stood
               still there and stands elsewhere when the effect plays does the same: WARNED per moment, up to 64 px;
  game.steady  {"area": [x0, y0, x1, y1], "share": 1}: for a video whose camera never stands still (2026-11-14).
               Every frame is moved so the backdrop inside `area`, px of 640 x 360, textured and away from the effect,
               lies where it does in the middle of `empty`. `share`: how far the backdrop behind the effect moves for
               1 px of it (depth; 0.87 in one video). Only a shift is taken out, no zoom; what is left is refused or warned as
               above, and an area that cannot be followed is refused;
  origin       the effect's point on the ground, px of a 640 x 360 picture. Take it from a capture of the same cast when
               there is one (the measure's origin.screen x 640, 360): set by eye it was 13-17 rows off in both
               videos, and shafts that halve every 20 rows read 1.6 x too bright. ours: the target's place the capture records
               when null (printed; a square the engine slid is refused, older captures hold the target itself), which is the
               ground only with Align Bottom on;  ignore: boxes holding menus,
               numbers, and enemies the spell lights up;
  game.size    (default 1) when a video shows the scene at another zoom than the first;
  ours.frame0  capture frame = effect second x 60 + frame0;  size: our px per game px (install scale / game scale);
  moments      first, last, step in effect seconds;  box: left, right, down, up from the origin in game px. Keep it
               above the ground: the game's light also lights its scene.
At each moment, against every video through its own mask, for every cast: `light` (mean light added on screen), `width` and `height` (how far it
spreads). A moment is off when every video that shows it lies outside our casts on the same side, the
nearest by more than the tolerance ("tol" in the config: light 1.35, width and height 1.25), and it counts when the next
moment is off the same way too. Each video is first lined up with our casts within --max-lag frames; the lag is printed, and WARNED over 2
frames: a wrong clock reads as a wrong shape. FAIL on any counted moment. A pass means "within the spread of our
casts", never "identical"; with one or two videos a late or small difference cannot be told from chance.

A round that plays smaller than in the game (size under 0.95) gets two more readings, because the box is laid out at the
round's own size: it ends some way below the top of our picture, and what the game hangs above its screen comes to hang
inside ours. One round passed this check while its sky glow appeared in mid-air (2026-12-20).
  sky          the rows of our picture above the box, against the same rows of the video, screen to screen (no scaling):
               `light` and `width`, judged as the box is;
  SKY LAYER    from the effect file (--efk / --project, tools/effectjob/skylayers.py): a layer whose source lies above the
               game's screen and inside ours. "sky_ok": {"<layer>": "<why>"} in the config accepts one.
  screen_share {"moments": [1.3, 2.1], "why": "<which layers>"} in the config: layers drawn at the game's share of the
               screen instead of the round's size. At those moments a width or height in the box that is too large for the
               round's size is let pass while it is no larger on screen than in the video; the rows say SHARE. Light is
               judged all the same.
--out holds the verdicts with each effect file's sha256, so a later build cannot borrow them. Both checks may write the
same file. Exit 0 pass, 1 CUT or FAIL, 2 refused. numpy and Pillow; footage also needs ffmpeg.
"""
import argparse
import datetime
import fnmatch
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

MIN_CASTS = 6
HALO, CHOP = 4.0, 20.0                  # steps of 255 at the square's edge; m6 at 148 reads 108-159 / 190-199
TOL = {'light': 1.35, 'width': 1.25, 'height': 1.25}
FLOOR = 0.05                            # net light under this is snow, video noise or a moving backdrop
W, H = 640, 360
CLEAR = 8                               # a phase correlation's peak over its spread, below which a reading is dropped
PAN, PAN_FIT = 6, 1.5                   # px of 640 the empty scene may not shift; how much better the shift must fit
SMALLER = 0.95                          # below this share of the game's size the sky is compared too


class Refused(Exception):
    pass


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# --- captures -------------------------------------------------------------------------------------------------------

def record(work, tag):
    f = Path(work) / 'cap' / tag / 'results.jsonl'
    if not f.is_file():
        raise Refused('no capture record %s' % f)
    rec = json.loads([ln for ln in f.read_text(encoding='utf-8').splitlines() if ln.strip()][-1])
    if rec.get('status') != 'ok' or not (rec.get('capture') or {}).get('ended'):
        raise Refused('%s did not run to its end (status %s)' % (tag, rec.get('status')))
    return rec


def tags_of(work, patterns=None):
    have = sorted(d.name for d in (Path(work) / 'cap').glob('*') if d.is_dir())
    if patterns:
        have = [t for t in have if any(fnmatch.fnmatch(t, p) for p in patterns.split(','))]
    if not have:
        raise Refused('no capture in %s matches %s' % (work, patterns or '*'))
    return have


class Frames:
    """A capture's frames as float RGB 0..255, 640 x 360."""
    def __init__(self, work, tag):
        self.rec = record(work, tag)
        self.size = tuple(self.rec['capture']['size'])
        self.raw = {int(p.stem[1:]): p for p in (Path(work) / 'cap' / tag).glob('capture-*/f*.rgba')}
        self.png = {int(p.stem[1:]): p for p in (Path(work) / 'png' / tag).glob('f*.png')}
        n = max(len(self.raw), len(self.png))
        self.last = max(self.raw or self.png, default=-1)
        if n < self.last + 1 or self.last < 1:
            raise Refused('%s: %d of %d frames on disk (a cleaned capture, or --step over 1): capture it again'
                          % (tag, n, self.last + 1))

    def get(self, f):
        f = min(max(f, 0), self.last)
        if f in self.raw:
            a = np.frombuffer(self.raw[f].read_bytes(), np.uint8).reshape(self.size[1], self.size[0], 4)[..., :3]
        else:
            a = np.asarray(Image.open(self.png[f]).convert('RGB'))
        return a.astype(np.float32)


def squares(rec):
    """The drawing squares in capture pixels: [(x, y, half)]."""
    c = rec['capture']
    if not c.get('drawSquares'):
        raise Refused('%s: the capture records no drawSquares (made before 2026-12-19, or an engine without '
                      'effekseerViewportSide): capture it again' % rec.get('tag'))
    k = c['size'][0] / c['screen'][0]
    return [(s['x'] * k, s['y'] * k, s['half'] * k) for s in c['drawSquares']]


def target_place(rec):
    """Where the effect stands, capture pixels. Not the square's centre: since engine 20270101.1 the square slides to
    cover the screen, and a target at 340 of 1280 was read at 560. A record without `target` is trusted unless its square
    touches the screen's edge exactly, where the engine stops the slide."""
    sq = squares(rec)
    if len(sq) != 1:
        raise Refused('%d targets played it: give ours.origin' % len(sq))
    c = rec['capture']
    k, s = c['size'][0] / c['screen'][0], c['drawSquares'][0]
    if s.get('target'):
        return s['target']['x'] * k, s['target']['y'] * k
    if any(abs(v - e) < 0.02 for v, n in ((s['x'], c['screen'][0]), (s['y'], c['screen'][1])) for e in (s['half'], n - s['half'])):
        raise Refused('%s: the drawing square lies at the end of its slide (%g, %g) and the capture does not record the '
                      "target's own place: capture it again, or give ours.origin" % (rec.get('tag'), s['x'], s['y']))
    return sq[0][:2]


# --- edge -----------------------------------------------------------------------------------------------------------

def edge_columns(sq, width):
    """The upright edges of the squares that lie on the screen, with room to look at both sides: [(column, side)]."""
    out = set()
    for x, _, half in sq:
        for col, side in ((x + half, 1), (x - half, -1)):
            if 12 <= col <= width - 12:
                out.add((int(round(col)), side))
    return sorted(out)


def edge_steps(net, col, side):
    """(halo, chop) of one frame at an edge column: net is the light added, 2D; side 1 = the light is on the left."""
    best = [0.0, 0.0]
    for x in (col - 1, col, col + 1):
        a, b = (x - 1, x + 1) if side > 0 else (x + 1, x - 1)          # inside, outside
        inner, outer = net[:, a], net[:, b]
        # the step, less what the picture changes by anyway on either side of it
        j = inner - outer - np.abs(inner - net[:, a - 3 * side]) - np.abs(outer - net[:, b + 3 * side])
        dark = outer < 0.35 * np.maximum(inner, 1e-6)
        for i, (n, only_dark) in enumerate(((30, False), (4, True))):
            if len(j) < n:
                continue
            v = np.where(dark, j, np.minimum(j, 0)) if only_dark else j
            win = np.lib.stride_tricks.sliding_window_view(v, n)
            best[i] = max(best[i], float(np.median(win, axis=1).max()))
    return best


def edge_one(work, tag):
    fr = Frames(work, tag)
    cols = edge_columns(squares(fr.rec), fr.size[0])
    rows = int(fr.size[1] * 0.69)                                       # above the message window
    base = fr.get(0)[:rows].mean(2)
    r = {'tag': tag, 'columns': [c for c, _ in cols], 'halo': 0.0, 'chop': 0.0, 'frames_cut': 0, 'worst_frame': None}
    for f in range(1, fr.last + 1):
        net = fr.get(f)[:rows].mean(2) - base
        s = [edge_steps(net, c, side) for c, side in cols]
        if not s:
            break
        h, c = max(v[0] for v in s), max(v[1] for v in s)
        if max(h / HALO, c / CHOP) > max(r['halo'] / HALO, r['chop'] / CHOP):
            r['worst_frame'] = f
        r['halo'], r['chop'] = max(r['halo'], h), max(r['chop'], c)
        r['frames_cut'] += int(h > HALO or c > CHOP)
    r['verdict'] = 'CUT' if r['frames_cut'] else 'OK'
    return r


def effect_key(tag):
    """The tag without its seed: S11-MyEffect-r7-hdr -> MyEffect-r7-hdr."""
    head, _, rest = tag.partition('-')
    return rest if head[:1] == 'S' and head[1:].isdigit() and rest else tag


def run_edge(a):
    rows, by = [], {}
    for t in tags_of(a.work, a.tags):
        r = edge_one(a.work, t)
        rows.append(r)
        by.setdefault(effect_key(t), []).append(r)
    print('EDGE %s' % a.work)
    for r in rows:
        print('  %-28s column %-9s halo %5.1f  chop %5.1f  frames cut %3d  %s%s'
              % (r['tag'], ','.join(map(str, r['columns'])) or 'off screen', r['halo'], r['chop'], r['frames_cut'],
                 r['verdict'], '' if r['verdict'] == 'OK' else ' (worst f%03d)' % r['worst_frame']))
    out, bad = {}, False
    for k, v in by.items():
        verdict = 'CUT' if any(r['verdict'] == 'CUT' for r in v) else ('OK' if len(v) >= MIN_CASTS else 'TOO FEW CASTS')
        bad |= verdict != 'OK'
        out[k] = {'verdict': verdict, 'casts': len(v), 'halo': round(max(r['halo'] for r in v), 1),
                  'chop': round(max(r['chop'] for r in v), 1),
                  'columns': sorted({c for r in v for c in r['columns']})}
        print('EDGE %s: %s over %d cast(s)%s' % (k, verdict, len(v), ', needs %d' % MIN_CASTS if verdict.startswith('TOO') else ''))
    if a.out:
        write_out(a.out, 'edge', out, a.work, a.efk, a.project)
    return 1 if bad else 0


# --- footage --------------------------------------------------------------------------------------------------------

def net_light(a, base):
    """The light added on screen, 0..1 of what the backdrop left free, noise floor off."""
    a, base = a / 255.0, base / 255.0
    n = np.clip((a - base) / np.maximum(1 - base, 0.05), 0, 1)
    return np.where(n.max(2, keepdims=True) > FLOOR, n, 0)


def window(box, origin, k, size=(W, H)):
    """The part of the box (game px from the origin) that this picture shows."""
    l, r, d, u = box
    return [max(l, -origin[0] / k), min(r, (size[0] - origin[0]) / k),
            max(d, (origin[1] - size[1]) / k), min(u, origin[1] / k)]


def crop(a, origin, k, box):
    """The box of a 640 x 360 picture on a grid of one game pixel."""
    l, r, d, u = box
    im = [Image.fromarray(a[..., c].astype(np.float32)) for c in range(3)]
    src = (max(0.0, origin[0] + l * k), max(0.0, origin[1] - u * k), min(float(W), origin[0] + r * k), min(float(H), origin[1] - d * k))
    return np.stack([np.asarray(c.resize((int(round(r - l)), int(round(u - d))), Image.BOX, box=src)) for c in im], 2)


def shown(g, box):
    """The compared area of a 640 x 360 game picture, its ignored boxes out."""
    (x, y), k, m = g['origin'], g.get('size', 1.0), np.zeros((H, W), bool)
    m[max(0, int(y - box[3] * k)):max(0, int(y - box[2] * k)), max(0, int(x + box[0] * k)):max(0, int(x + box[1] * k))] = True
    for x0, y0, x1, y1 in g.get('ignore') or []:
        m[max(0, int(y0)):int(math.ceil(y1)), max(0, int(x0)):int(math.ceil(x1))] = False
    return m


def shift(a, b, mask, rx=24, ry=10):
    """(px of 640 by which picture b lies off a, how many times smaller that makes their difference). a, b: half size, grey."""
    h, w = a.shape
    ys, xs = np.nonzero(mask[ry:h - ry, rx:w - rx])
    if len(ys) < 64:
        return 0.0, 1.0
    at = (ys + ry) * w + xs + rx
    if len(at) > 4000:                                               # enough points; every n-th would skip whole columns
        at = np.random.default_rng(0).choice(at, 4000, replace=False)
    p, b = a.ravel()[at], b.ravel()
    off = {(dx, dy): float(np.abs(p - b[at + dy * w + dx]).mean()) for dy in range(-ry, ry + 1) for dx in range(-rx, rx + 1)}
    dx, dy = min(off, key=lambda d: (off[d], abs(d[0]) + abs(d[1])))
    return 2 * math.hypot(dx, dy), off[0, 0] / max(off[dx, dy], 1e-3)


def camera_move(frames, seconds, mask):
    """What moves the whole picture over these frames, in words, or None. A shift counts when the picture lies PAN px off
    and fits PAN_FIT times better there: snow, a swaying enemy or a glow change the picture without shifting it."""
    q = [f.mean(2).reshape(H // 2, 2, W // 2, 2).mean((1, 3)) for f in frames]
    m = mask[::2, ::2]
    moved = lambda i, j: (lambda s: s[0] if s[0] >= PAN and s[1] >= PAN_FIT else 0)(shift(q[i], q[j], m))
    steps = [(moved(i, i + 1), seconds[i + 1]) for i in range(len(q) - 1)]
    fast = [s for s in steps if s[0]]
    if fast:
        return 'up to %.0f px of 640 in 1/30 s, last at %.2f s' % (max(fast)[0], fast[-1][1])
    slow = moved(0, -1) if len(q) > 2 else 0
    return '%.0f px of 640 from its first picture to its last' % slow if slow else None


def grey(a, half=False):
    g = a.mean(2)
    return g.reshape(H // 2, 2, W // 2, 2).mean((1, 3)) if half else g


def place_of(p, b, x0, y0, rx, ry):
    """(correlation, dx, dy): where within rx, ry of its place x0, y0 the patch p fits picture b best. Brightness and
    contrast are left free, so an effect that lights the patch does not move it."""
    h, w = p.shape
    q = np.lib.stride_tricks.sliding_window_view(b[y0 - ry:y0 + h + ry, x0 - rx:x0 + w + rx], (h, w))[:, :, ::2]
    q = q.reshape(q.shape[0] * q.shape[1], -1).astype(np.float32)
    q -= q.mean(1, keepdims=True)
    p = p[::2].ravel() - p[::2].mean()
    c = (q @ p.astype(np.float32)) / (np.linalg.norm(p) * np.linalg.norm(q, axis=1) + 1e-3)
    n = int(c.argmax())
    return float(c[n]), n % (2 * rx + 1) - rx, n // (2 * rx + 1) - ry


def phase_shift(a, b):
    """(dx, dy, how clear): how far b's picture lies off a's, two cuts of the same place, by phase correlation of their
    gradients: a change of light does not move it. Below a pixel from the peak's neighbours."""
    h, w = a.shape
    win = np.hanning(h)[:, None] * np.hanning(w)[None]
    f = [np.fft.fft2((np.gradient(x)[0] + 1j * np.gradient(x)[1]) * win) for x in (b.astype(float), a.astype(float))]
    q = f[0] * np.conj(f[1])
    c = np.fft.ifft2(q / (np.abs(q) ** 0.7 + 1e-6)).real
    y, x = np.unravel_index(c.argmax(), c.shape)
    def top(l, r):
        d = l + r - 2 * c[y, x]
        return 0.0 if d >= -1e-12 else 0.5 * (l - r) / d
    return ((x + w // 2) % w - w // 2 + top(c[y, x - 1], c[y, (x + 1) % w]), (y + h // 2) % h - h // 2 + top(c[y - 1, x], c[(y + 1) % h, x]),
            float(c.max() / (c.std() + 1e-12)))


def sway(rd, g, seconds):
    """{frame: (dx, dy)} of game.steady's area against the middle of `empty`, and the line that says so. Read at every third
    frame, doubtful readings dropped, a running median over the rest: a flash spoils single readings."""
    name, (x0, y0, x1, y1) = Path(g['video']).name, [int(round(v)) for v in g['steady']['area']]
    cut = lambda a: a[y0:y1, x0:x1]
    mid = int(round(sum(g['empty']) * 30))
    a = rd(mid / 60)
    ref = cut(grey(a))
    if min(ref.shape) < 24 or ref.std() < 3:
        raise Refused('%s: nothing to follow in steady.area %s: it needs texture, and 24 px each way' % (name, g['steady']['area']))
    lo, hi = int(min(seconds) * 60) - 12, int(max(seconds) * 60) + 15
    at, got = [], []
    for n in range(max(lo, 0), hi, 3):
        b = rd(n / 60)
        dx, dy, clear = phase_shift(ref, cut(grey(b)))
        if clear >= CLEAR:
            at.append(n)
            got.append((dx, dy))
    need = sorted({int(round(t * 60)) for t in seconds})
    gap = max((min(abs(n - k) for k in at) for n in need), default=0) if at else 10 ** 6
    if gap > 20:
        raise Refused('%s: steady.area %s cannot be followed%s: give an area the effect does not cover'
                      % (name, g['steady']['area'], '' if gap == 10 ** 6 else ', %.2f s from the nearest good reading' % (gap / 60)))
    got = np.array(got)
    pad = np.pad(got, ((4, 4), (0, 0)), 'edge')
    med = np.array([np.median(pad[i:i + 9], 0) for i in range(len(got))])
    lost = float((np.abs(got - med).max(1) > 2.5).mean())            # a covered area still gives clear peaks, but anywhere
    if lost > 0.2:
        raise Refused('%s: steady.area %s cannot be followed, %.0f %% of its readings disagree with their neighbours: give an '
                      'area the effect does not cover' % (name, g['steady']['area'], 100 * lost))
    k = float(g['steady'].get('share', 1))
    move = {n: (k * np.interp(n, at, med[:, 0]), k * np.interp(n, at, med[:, 1])) for n in range(max(lo, 0), hi)}
    m = np.array([move[n] for n in need if n in move])
    return move, '%s: steadied, the backdrop moved %+.1f..%+.1f px across, %+.1f..%+.1f down (%d of %d readings, %.0f %% off the curve)' % (
        name, m[:, 0].min(), m[:, 0].max(), m[:, 1].min(), m[:, 1].max(), len(at), len(range(max(lo, 0), hi, 3)), 100 * lost)


def moved(a, dx, dy):
    """Picture a with what lies dx, dy off brought back; the edge is repeated."""
    for ax, d in ((1, dx), (0, dy)):
        x = np.clip(np.arange(a.shape[ax]) + d, 0, a.shape[ax] - 1)
        i = np.floor(x).astype(int)
        f = (x - i).reshape((1, -1, 1) if ax else (-1, 1, 1)).astype(np.float32)
        a = a.take(i, ax) * (1 - f) + a.take(np.minimum(i + 1, a.shape[ax] - 1), ax) * f
    return a


def stands_off(a, b, mask):
    """px of 640 by which b's backdrop lies off a's, or 0; over 64 across or 20 down is not seen. Read in tiles: those an effect covers fit nowhere and drop out,
    menus stay put, so two tiles must agree and be a third of those that read."""
    a, b, m, got = grey(a, True), grey(b, True), mask[::2, ::2], []
    for y in range(10, H // 2 - 49, 30):
        for x in range(32, W // 2 - 79, 32):
            t = np.s_[y:y + 40, x:x + 48]
            if m[t].mean() > 0.9 and a[t].std() > 4:
                c, dx, dy = place_of(a[t], b, x, y, 32, 10)
                if c >= 0.85:
                    got.append((2 * dx, 2 * dy))
    far = [v for v in got if math.hypot(*v) >= PAN]
    if len(far) < 2 or 3 * len(far) < len(got):
        return 0
    mid = np.median(far, 0)
    near = [v for v in far if math.hypot(v[0] - mid[0], v[1] - mid[1]) <= 4]
    return math.hypot(*mid) if len(near) >= 2 and 2 * len(near) >= len(far) else 0


def span(v):
    """The width of an even band with v's spread. Not the width holding a share of the light: that jumped from 189 to 321
    px within 0.3 s of the same video when a little light passed beyond a masked enemy."""
    t = float(v.sum())
    if t <= 0:
        return 0.0
    x = np.arange(len(v))
    mid = float((v * x).sum() / t)
    return float(np.sqrt(12 * (v * (x - mid) ** 2).sum() / t))


def metrics(n, mask):
    g = n.mean(2) * mask
    return {'light': float(g.sum() / max(mask.sum(), 1)), 'width': span(g.sum(0)), 'height': span(g.sum(1))}


def video_frames(path, folder):
    if not shutil.which('ffmpeg'):
        raise Refused('footage needs ffmpeg on PATH')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(path), '-vf', 'fps=60,scale=%d:%d' % (W, H),
                    str(Path(folder) / '%05d.png')], check=True)
    return sorted(Path(folder).glob('*.png'))


def video_second(clock, t):
    """The video second of effect second t, or None when no stretch of footage holds it."""
    for start, end, off in clock:
        if start <= t + off <= end:
            return t + off
    return None


def lag_of(game, ours, max_lag):
    """The frames by which a video runs ahead of our casts: the shift whose light curves fit best, a constant factor
    left free (that is a light fault, not a lag). On the light itself, not its logarithm: the burst is what dates a
    video, while its faint start is mostly the scene. game may hold NaN where there is no footage."""
    best = None
    i = np.arange(max_lag, len(ours) - max_lag)
    for s in range(-max_lag, max_lag + 1):
        g, o = game[i - s], ours[i]
        ok = ~np.isnan(g)
        if ok.sum() < 20:
            continue
        g, o = g[ok], o[ok]
        e = float(np.mean((g - o * (g @ o) / max(o @ o, 1e-9)) ** 2))
        if best is None or e < best[0] - 1e-12 or (abs(e - best[0]) <= 1e-12 and abs(s) < abs(best[1])):
            best = (e, s)
    if best is None:
        raise Refused('under 20 frames of footage inside the moments')
    return best[1]


def gap(ours, game):
    """1 when the two sets overlap, else how far apart their nearest ends are: > 1 ours is larger, < 1 smaller."""
    lo, hi, glo, ghi = min(ours), max(ours), min(game), max(game)
    eps = 1e-3
    if lo > ghi:
        return (lo + eps) / (ghi + eps)
    if hi < glo:
        return (hi + eps) / (glo + eps)
    return 1.0


def judge(times, sides, tol, dim=0.02, share=None, metrics_=None):
    """sides: one per video, {'ours': {metric: [[value at each moment] per cast]}, 'game': {metric: [value or None]}},
    ours measured through that video's own mask. Rows per moment, and the faults that count. A moment is off when it is
    off the same way against every video that shows it; its gap is the smallest of theirs. share: (size, moment -> bool): at
    those moments a shape too large for the round's size but no larger on screen than the video's is let pass."""
    rows = []
    nan = lambda v: v is None or v != v
    for i, t in enumerate(times):
        row = {'t': round(float(t), 3)}
        for m in metrics_ or TOL:
            gaps, said = [], []
            for sd in sides:
                o = [c[i] for c in sd['ours'][m]]
                g = sd['game'][m][i]
                g = None if nan(g) else g
                said.append({'ours': [round(min(o), 4), round(float(np.median(o)), 4), round(max(o), 4)],
                             'game': None if g is None else round(g, 4)})
                gl = sd['game']['light'][i]
                if g is None or nan(gl):
                    continue
                ol = max(c[i] for c in sd['ours']['light'])
                # dark on both sides, or a shape with light on one side only: nothing to compare
                gaps.append(1.0 if (max(ol, gl) if m == 'light' else min(ol, gl)) <= dim else gap(o, [g]))
            q = 1.0
            if gaps and (min(gaps) > 1 or max(gaps) < 1):
                q = min(gaps, key=lambda v: abs(math.log(v)))
            row[m] = {'videos': said, 'gap': round(q, 3), 'off': 1 if q > tol[m] else -1 if q < 1 / tol[m] else 0}
            if share and m != 'light' and row[m]['off'] == 1 and share[1](float(t)) and q * share[0] <= 1:
                row[m].update(off=0, share=True)
        rows.append(row)
    faults = []
    for m in metrics_ or TOL:
        for i, r in enumerate(rows):
            s = r[m]['off']
            if s and any(0 <= j < len(rows) and rows[j][m]['off'] == s for j in (i - 1, i + 1)):
                faults.append({'t': r['t'], 'metric': m, 'gap': r[m]['gap']})
    return rows, faults


def load_config(path):
    c = json.loads(Path(path).read_text(encoding='utf-8'))
    need = [k for k in ('effect', 'game', 'ours', 'size', 'moments', 'box') if k not in c]
    if need:
        raise Refused('%s lacks %s' % (path, ', '.join(need)))
    for g in c['game']:
        miss = [k for k in ('video', 'clock', 'empty', 'origin') if k not in g]
        if miss:
            raise Refused('a game video lacks %s' % ', '.join(miss))
        if any(len(x) != 3 for x in g['clock']) or len(g['empty']) != 2:
            raise Refused('clock stretches are [from, to, offset], empty is [from, to]')
        if g.get('steady') and len(g['steady'].get('area') or []) != 4:
            raise Refused('steady needs "area": [x0, y0, x1, y1]')
        if not Path(g['video']).is_file():
            raise Refused('no video %s' % g['video'])
    if not c['game']:
        raise Refused('no game video given')
    sh = c.get('screen_share')
    if sh and (len(sh.get('moments') or []) != 2 or not str(sh.get('why') or '').strip()):
        raise Refused('screen_share needs "moments": [from, to] and "why"')
    if not all(str(v or '').strip() for v in (c.get('sky_ok') or {}).values()):
        raise Refused('sky_ok: a layer without a reason')
    return c


def sky_layers(c, key, origin, k, efks, project):
    """([lines], [names of layers not accepted]) of the effect file: what the game hangs above its screen and ours shows."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'effectjob'))
    try:
        import skylayers as S
    except ImportError as e:
        return ['sky layers not read: %s is not in this checkout' % (e.name or 'tools/effectjob/skylayers.py')], []
    f = effect_file(c['ours']['work'], key, efks, project)
    scale = animation_scale(key, project)
    if scale is None:
        scale = c['ours'].get('scale')
    if scale is None:
        return ['sky layers not read: give ours.scale, the animation scale of the captures, in percent'], []
    feet = max(g['origin'][1] / g.get('size', 1.0) for g in c['game'])
    ok = c.get('sky_ok') or {}
    found, blind = S.find(S.read(f), f.parent, float(scale), k, feet, origin[1], ok)
    out = S.lines(found, float(scale), k, feet, origin[1], ok)
    if blind:
        out.append('sky layers: cannot tell ' + ', '.join('%s (%s)' % b for b in blind))
    return out, [x[0] for x in found if not x[3]]


def animation_scale(key, project):
    if not (project and key.startswith('anim') and key[4:].isdigit()):
        return None
    data = json.loads((Path(project) / 'data' / 'Animations.json').read_text(encoding='utf-8'))
    e = data[int(key[4:])] if int(key[4:]) < len(data) else None
    return (e or {}).get('scale', 100)


def run_footage(a):
    c = load_config(a.config)
    o = c['ours']
    tags = tags_of(o['work'], o['tags'])
    if len({effect_key(t) for t in tags}) != 1:
        raise Refused('ours.tags matches several effects: %s' % ', '.join(sorted({effect_key(t) for t in tags})))
    if len(tags) < MIN_CASTS:
        raise Refused('%d cast(s) of ours, needs %d: one cast is one random draw' % (len(tags), MIN_CASTS))
    casts = [Frames(o['work'], t) for t in tags]
    k, (t0, t1, dt) = float(c['size']), c['moments']
    times = np.arange(int(round((t1 - t0) / dt)) + 1) * dt + t0
    origin = o.get('origin')
    if not origin:
        origin = target_place(casts[0].rec)
    q = casts[0].rec['capture'].get('drawSquares') or [{}]
    at_ours = 'ours %.0f, %.0f of 640 x 360: %s' % (origin[0], origin[1], 'given by the config' if o.get('origin') else
        "the target's own place, as captured" if q[0].get('target') else 'an older capture, its square stands on the target')
    box = window(c['box'], origin, k)
    for g in c['game']:
        box = window(box, g['origin'], g.get('size', 1.0))
    if box[1] - box[0] < 40 or box[3] - box[2] < 40:
        raise Refused('the box the two pictures share is only %d x %d game px' % (box[1] - box[0], box[3] - box[2]))
    grid = (int(round(box[3] - box[2])), int(round(box[1] - box[0])))
    masks = []
    for g in c['game']:
        mask, q = np.ones(grid, np.float32), g.get('size', 1.0)
        for x0, y0, x1, y1 in g.get('ignore') or []:
            l, r = (x0 - g['origin'][0]) / q - box[0], (x1 - g['origin'][0]) / q - box[0]
            top, bot = box[3] - (g['origin'][1] - y0) / q, box[3] - (g['origin'][1] - y1) / q
            mask[max(0, int(top)):max(0, int(math.ceil(bot))), max(0, int(l)):max(0, int(math.ceil(r)))] = 0
        if mask.mean() < 0.4:
            raise Refused('%s: the ignored boxes cover over 60 %% of the compared area' % Path(g['video']).name)
        masks.append(mask)
    # the rows of our picture above the box, and the same rows of the video, unscaled
    top = int(origin[1] - box[3] * k) if k < SMALLER else 0
    sky, sky_masks = None, []
    if top >= 20:
        l = max([c['box'][0], -origin[0]] + [-g['origin'][0] for g in c['game']])
        q = min([c['box'][1], W - origin[0]] + [W - g['origin'][0] for g in c['game']])
        sky = lambda a, x: a[:top, int(round(x + l)):int(round(x + l)) + int(q - l)]
        for g in c['game']:
            mask = np.ones((H, W), np.float32)
            for x0, y0, x1, y1 in g.get('ignore') or []:
                mask[max(0, int(y0)):int(math.ceil(y1)), max(0, int(x0)):int(math.ceil(x1))] = 0
            sky_masks.append(sky(mask, g['origin'][0]))
    frame_of = lambda t: int(round(t * 60 + o['frame0']))
    if frame_of(times[0]) < 0 or frame_of(times[-1]) > casts[0].last:
        raise Refused('moments %.2f..%.2f s lie outside our frames 0..%d' % (times[0], times[-1], casts[0].last))
    pad = a.max_lag
    curve_t = np.arange(int(round(t0 * 60)) - pad, int(round(t1 * 60)) + pad + 1) / 60.0
    base = [f.get(0) for f in casts]
    look = lambda i, t: net_light(casts[i].get(frame_of(t)), base[i])
    ours_net = lambda i, t: crop(look(i, t), origin, k, box)
    ours = [[ours_net(i, t) for t in times] for i in range(len(casts))]
    # our light at every frame, from three casts, to line each video up with
    curve = [[ours_net(i, t) for t in curve_t] for i in range(min(3, len(casts)))]
    ours_sky = [[sky(look(i, t), origin[0]) for t in times] for i in range(len(casts))] if sky else []
    sides, sky_sides, info, warn, sheet, steadied = [], [], [], [], [], []
    with tempfile.TemporaryDirectory(prefix='lookcheck-') as tmp:
        for n, g in enumerate(c['game']):
            mask, d = masks[n], Path(tmp) / str(n)
            d.mkdir()
            fs = video_frames(g['video'], d)
            rd = lambda s: np.asarray(Image.open(fs[min(max(int(round(s * 60)), 0), len(fs) - 1)]).convert('RGB')).astype(np.float32)
            es = np.arange(g['empty'][0], g['empty'][1], 1 / 30)
            on = [t for t in times if video_second(g['clock'], t) is not None]
            area = shown(g, box)
            if g.get('steady'):
                raw = rd
                track, said = sway(raw, g, list(es) + [video_second(g['clock'], t) for t in curve_t if video_second(g['clock'], t) is not None])
                steadied.append(said)
                rd = lambda s, raw=raw, track=track: moved(raw(s), *track[min(max(int(round(s * 60)), min(track)), max(track))])
            still = [rd(s) for s in es]
            said_pan = camera_move(still, es, area)
            if said_pan:
                raise Refused('%s: the camera moves in the empty stretch %g-%g s (%s%s). Its brightest value is then a smear '
                              "of the scene, taken off the game's light: give a stretch where the picture stands still, or game.steady"
                              % (Path(g['video']).name, g['empty'][0], g['empty'][1], said_pan, ', steadied' if g.get('steady') else ''))
            # steadied, menus move and the scene stands: only the compared area counts then
            whole = area if g.get('steady') else shown(dict(g, origin=[0, H], size=1.0), (0, W, 0, H))
            # one moment alone is a flash, not a camera
            off = [(t, stands_off(still[len(still) // 2], rd(video_second(g['clock'], t)), whole)) for t in on]
            off = [v for i, v in enumerate(off) if v[1] and (len(off) == 1 or any(off[j][1] for j in (i - 1, i + 1) if 0 <= j < len(off)))]
            if off:
                warn.append('%s: the camera stands elsewhere than in the empty stretch, up to %.0f px of 640, at %s s: the scene itself '
                            'reads as light there%s' % (Path(g['video']).name, max(v[1] for v in off), ', '.join('%.2f' % v[0] for v in off),
                                                        '' if g.get('steady') else ' (a stretch nearer to them, or game.steady)'))
            gb = np.max(still, 0)
            at = lambda t: rd(video_second(g['clock'], t))
            none = dict.fromkeys(TOL, float('nan'))
            gm = lambda t: none if video_second(g['clock'], t) is None else metrics(
                crop(net_light(at(t), gb), g['origin'], g.get('size', 1.0), box), mask)
            ref = np.mean([[metrics(a, mask)['light'] for a in q] for q in curve], 0)
            lag = lag_of(np.array([gm(t)['light'] for t in curve_t]), ref, pad)
            ms = [gm(t - lag / 60.0) for t in times]
            om = [[metrics(a, mask) for a in q] for q in ours]
            sides.append({'ours': {m: [[x[m] for x in q] for q in om] for m in TOL}, 'game': {m: [x[m] for x in ms] for m in TOL}})
            if sky:
                sm = [none if video_second(g['clock'], t - lag / 60.0) is None else
                      metrics(sky(net_light(at(t - lag / 60.0), gb), g['origin'][0]), sky_masks[n]) for t in times]
                so = [[metrics(a, sky_masks[n]) for a in q_] for q_ in ours_sky]
                sky_sides.append({'ours': {m: [[x[m] for x in q_] for q_ in so] for m in TOL}, 'game': {m: [x[m] for x in sm] for m in TOL}})
            info.append({'video': str(g['video']), 'sha256': sha(g['video']), 'ahead_frames': lag})
            if abs(lag) > 2:
                warn.append('%s runs %d frame(s) %s our clock: check clock and frame0 before reading the shapes'
                            % (Path(g['video']).name, abs(lag), 'ahead of' if lag > 0 else 'behind'))
            if abs(lag) == pad:
                warn.append('%s fits best at the search limit of %d frames: its clock is wrong' % (Path(g['video']).name, pad))
            sheet.append((Path(g['video']).stem, mask, [None if video_second(g['clock'], t - lag / 60.0) is None else
                                                  crop(at(t - lag / 60.0), g['origin'], g.get('size', 1.0), box) for t in times]))
    tol = dict(TOL, **(c.get('tol') or {}))
    sh = c.get('screen_share')
    rows, faults = judge(times, sides, tol, share=sh and (k, lambda t: sh['moments'][0] - 1e-6 <= t <= sh['moments'][1] + 1e-6))
    sky_rows, sky_faults = judge(times, sky_sides, tol, metrics_=('light', 'width')) if sky else ([], [])
    key = effect_key(tags[0])
    said, hung = sky_layers(c, key, origin, k, a.efk, a.project) if k < SMALLER and (a.efk or a.project) else ([], [])
    verdict = 'FAIL' if faults or sky_faults or hung else 'PASS'
    print('FOOTAGE %s: %d cast(s) against %d video(s), box %s game px' % (c['effect'], len(casts), len(c['game']), [round(v) for v in box]))
    print('  ' + at_ours)
    for v in steadied:
        print('  ' + v)
    for v in info:
        print('  %s: %+d frame(s) ahead of ours' % (Path(v['video']).name, v['ahead_frames']))
    print('  per video: the game (ours, lowest-highest cast); then how far apart they are, + ours more, - ours less')
    mark = {0: ' ', 1: '+', -1: '-'}
    for r in rows:
        cell = lambda m, k, f: ' '.join('%*s (%s-%s)' % (f + 2, '  ?' if v['game'] is None else '%.*f' % (0 if k == 1 else 1, k * v['game']),
                                        '%.*f' % (0 if k == 1 else 1, k * v['ours'][0]), '%.*f' % (0 if k == 1 else 1, k * v['ours'][2]))
                                        for v in r[m]['videos']) + '  x%.2f%s' % (r[m]['gap'], ' SHARE' if r[m].get('share') else mark[r[m]['off']])
        print('  %4.2f s  light %% %s | width %s | height %s' % (r['t'], cell('light', 100, 2), cell('width', 1, 1), cell('height', 1, 1)))
    if sky:
        print('  the sky: the top %d rows of 360, screen to screen' % top)
        for r in sky_rows:
            print('  %4.2f s  light %% %s | width %s' % (r['t'], cell('light', 100, 2), cell('width', 1, 1)))
    for v in warn:
        print('  WARNING: ' + v)
    for v in said:
        print('  ' + v)
    for m in TOL:
        fs = [f for f in faults if f['metric'] == m]
        if fs:
            print('  OFF: %s at %s s' % (m, ', '.join('%.2f (x%.2f)' % (f['t'], f['gap']) for f in fs)))
    for m in ('light', 'width'):
        fs = [f for f in sky_faults if f['metric'] == m]
        if fs:
            print('  SKY OFF: %s at %s s' % (m, ', '.join('%.2f (x%.2f)' % (f['t'], f['gap']) for f in fs)))
    print('FOOTAGE %s: %s' % (c['effect'], verdict))
    if a.sheet:
        make_sheet(a.sheet, times, sheet, [(tags[i], masks[0], [crop(casts[i].get(frame_of(t)), origin, k, box) for t in times])
                                           for i in range(min(3, len(casts)))])
    if a.out:
        write_out(a.out, 'footage', {key: {
            'verdict': verdict, 'casts': len(casts), 'videos': info, 'faults': faults, 'warnings': warn, 'rows': rows,
            'sky': {'top_rows': top, 'rows': sky_rows, 'faults': sky_faults, 'layers': said} if sky or said else None,
            'screen_share': sh, 'config': str(Path(a.config)), 'tol': tol}}, o['work'], a.efk, a.project)
    return 1 if verdict == 'FAIL' else 0


def make_sheet(path, times, game, ours, cols=9):
    pick = np.unique(np.linspace(0, len(times) - 1, min(cols, len(times))).round().astype(int))
    h, w = ours[0][2][0].shape[:2]
    s = Image.new('RGB', ((len(game) + len(ours)) * (w + 4), len(pick) * (h + 4)))
    d = ImageDraw.Draw(s)
    for r, i in enumerate(pick):
        for c, (name, mask, pics) in enumerate(game + ours):
            if pics[i] is None:
                continue
            s.paste(Image.fromarray(np.clip(np.where(mask[..., None] > 0, pics[i], 60), 0, 255).astype(np.uint8)), (c * (w + 4), r * (h + 4)))
            d.text((c * (w + 4) + 4, r * (h + 4) + 4), '%s %.2f s' % (name[:34], times[i]), fill=(255, 255, 0))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    s.save(path, quality=88)


# --- the look file -------------------------------------------------------------------------------------------------

def effect_file(work, key, efks, project):
    """The .efkefc a capture played: for a capture of --ids (key anim<N>) the file project's animation N names, else the
    --efk of that name. Refused when it was saved after the capture: that capture shows another build."""
    f = next((Path(x) for x in efks or [] if Path(x).stem == key), None)
    if f is None and key.startswith('anim') and key[4:].isdigit() and project:
        data = json.loads((Path(project) / 'data' / 'Animations.json').read_text(encoding='utf-8'))
        e = data[int(key[4:])] if int(key[4:]) < len(data) else None
        f = Path(project) / 'effects' / ((e or {}).get('effectName', '') + '.efkefc')
    if f is None or not f.is_file():
        raise Refused('%s: which file did it play? give --efk <file> (a capture of --efk) or --project (of --ids)' % key)
    for r in (Path(work) / 'cap').glob('*/results.jsonl'):
        if effect_key(r.parent.name) == key and r.stat().st_mtime < f.stat().st_mtime:
            raise Refused('%s was saved after capture %s: capture it again' % (f, r.parent.name))
    return f


def write_out(path, part, results, work, efks, project):
    """Merge one check's results into the look file, keyed by the effect file's sha256."""
    p = Path(path)
    d = json.loads(p.read_text(encoding='utf-8')) if p.is_file() else {'version': 1, 'effects': {}}
    for key, r in results.items():
        f = effect_file(work, key, efks, project)
        e = d['effects'].setdefault(sha(f), {'file': f.name})
        e[part] = dict(r, date=datetime.datetime.now().isoformat(timespec='seconds'))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    print('written: %s' % p)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest='cmd', required=True)
    e = sp.add_parser('edge', help="does the engine's drawing square cut the effect off?")
    e.add_argument('work', help='the folder preview.py capture --work wrote')
    e.add_argument('--tags', help='comma list of capture tags or patterns (default: all)')
    f = sp.add_parser('footage', help="our casts beside the game's video")
    f.add_argument('config')
    f.add_argument('--sheet', help='also write the two sides as a contact sheet')
    f.add_argument('--max-lag', type=int, default=12, help='frames a video may be shifted to fit our clock (default 12)')
    for q in (e, f):
        q.add_argument('--out', help='look file to write or add to, for tools/install/final.py')
        q.add_argument('--efk', action='append', help='the .efkefc captured (repeatable), for --out')
        q.add_argument('--project', help='the game project captured with --ids, for --out')
    a = p.parse_args(argv)
    try:
        return run_edge(a) if a.cmd == 'edge' else run_footage(a)
    except Refused as x:
        print('LOOK REFUSED: %s' % x)
        return 2


if __name__ == '__main__':
    sys.exit(main())
