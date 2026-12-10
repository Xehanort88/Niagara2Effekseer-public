"""Replay one captured particle draw's pixel shader per fragment, from an rdcdigest store alone (read-only).

The digest keeps each draw's post-VS vertices, index buffer, constant buffers, textures, sampler / raster / depth states
and the scene depth the shader reads. replay() rasterises the draw and runs its DXBC (the op set UE4 particle shaders
use; anything else raises ReplayError) on every fragment, twice over the same fragments:
  - 'scene': with the captured scene depth and the draw's depth test: what the game drew. Its sum is the draw's own
    light as the digest measured it (bd2measure checks that before using 'whole');
  - 'whole': with the depth texture far everywhere and no depth test: the layer with nothing of the scene in front of
    it and no soft fade on scene depth, as an RPG Reactor overlay draws it (no floor, no enemy body).
A fragment's own light is o0.rgb for additive (One Add One) and opaque (One Add Zero, or blending off) draws,
o0.a x o0.rgb for alpha draws (SrcAlpha Add InvSrcAlpha); other blends raise ReplayError. An alpha draw's light is its
fragments blended per pixel over black in draw order (since 2026-12-08; they were summed, which over-reads where its
instances overlap: an OT2 study skill's cylinder 1.4-3.1x), as ot2measure's own light reads the game's (net + a dst).
Samplers that filter anisotropically are sampled so (sample_aniso, 2026-12-08), and `sincos` runs.
Ported from a
study's scratch script (psemu.py), which reproduced one BD2 effect's 54 additive draws within 0.984-1.025 and 6 alpha draws within 0.994-1.047; changes:
both passes share one rasterisation, a 1 x 1 texture reads its stored texel (psemu gave 1), sample_l takes a
per-fragment level, the viewport's offset is applied.

  python tools/rdcdigest/psreplay.py --store <rdcdigest store> CAPTURE:EID [...]
"""
import argparse
import json
import math
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ddsio  # noqa: E402
import rdcdigest as R  # noqa: E402

CHUNK = 250000              # fragments shaded at once
MAXFRAG = 3000000           # a draw with more fragments is shaded on every k-th one (an alpha draw: on every k-th
                            # pixel, all its fragments), its sums scaled by k
LANE = 'xyzw'
OWN = {'One Add One': 'rgb', 'One Add Zero': 'rgb', 'SrcAlpha Add InvSrcAlpha': 'alpha'}


class ReplayError(Exception):
    """The draw cannot be replayed (an op, blend, texture kind or input the replay does not cover)."""


def srgb_to_linear(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(np.float32)


def _rgba(dds, k):
    """Mip k of a DDS as float (h, w, 4), D3D's defaults for missing channels."""
    if dds.bc:
        im = ddsio.to_image(dds, k)
        a = np.asarray(im).astype(np.float32) / 255.0
        h, w = a.shape[:2]
        out = np.zeros((h, w, 4), np.float32)
        out[..., 3] = 1.0
        if im.mode == 'L':
            out[..., 0] = a
        elif im.mode == 'LA':
            out[..., 0], out[..., 1] = a[..., 0], a[..., 1]
        elif im.mode == 'RGB':
            out[..., :3] = a
        else:
            out[...] = a
        if 'BC5' in dds.format:        # Pillow gives BC5 as RGB with B = 0; D3D gives (R, G, 0, 1)
            out[..., 2], out[..., 3] = 0.0, 1.0
        return out
    ch = ddsio.decode_raw(dds, k)
    any_ = next(iter(ch.values()))
    h, w = any_.shape[-2:]
    out = np.zeros((h, w, 4), np.float32)
    out[..., 3] = 1.0
    for i, c in enumerate('RGBA'):
        if c in ch:
            out[..., i] = np.asarray(ch[c], np.float32).reshape(h, w)
    return out


class Tex:
    """A bound 2D texture as float RGBA mips [(h, w, 4)], in the view's mip range, sRGB views decoded to linear."""

    def __init__(self, store, srv):
        p = os.path.join(store, 'blobs', 'textures', srv['hash'] + '.dds')
        if not os.path.isfile(p):
            raise ReplayError('texture %s (%s) not stored' % (srv.get('name'), srv['hash'][:8]))
        dds = ddsio.read_dds(open(p, 'rb').read())
        srgb = 'SRGB' in (srv.get('view_format') or '')
        first = srv.get('first_mip') or 0
        n = min(dds.mips - first, srv.get('num_mips') or dds.mips)
        self.mips = []
        for k in range(first, first + max(1, n)):
            out = _rgba(dds, k)
            if srgb:
                out[..., :3] = srgb_to_linear(out[..., :3])
            self.mips.append(out)


def address(c, n, mode):
    if mode == 'Wrap':
        return np.mod(c, n)
    if mode == 'Mirror':
        c = np.mod(c, 2 * n)
        return np.where(c >= n, 2 * n - 1 - c, c)
    return np.clip(c, 0, n - 1)        # ClampEdge / Border taken as clamp


def bilinear(img, u, v, au, av, point=False):
    h, w = img.shape[:2]
    x, y = u * w - 0.5, v * h - 0.5
    if point:
        xi = address(np.floor(x + 0.5).astype(np.int64), w, au)
        yi = address(np.floor(y + 0.5).astype(np.int64), h, av)
        return img[yi, xi]
    x0, y0 = np.floor(x), np.floor(y)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]
    x0, y0 = x0.astype(np.int64), y0.astype(np.int64)
    xa, xb = address(x0, w, au), address(x0 + 1, w, au)
    ya, yb = address(y0, h, av), address(y0 + 1, h, av)
    return (img[ya, xa] * (1 - fx) + img[ya, xb] * fx) * (1 - fy) + (img[yb, xa] * (1 - fx) + img[yb, xb] * fx) * fy


def sample2d(t, u, v, lod, st):
    """Trilinear (or point) sample of Tex t at (u, v) with a per-fragment level; st: the sampler state."""
    au, av = st.get('addressU', 'Wrap'), st.get('addressV', 'Wrap')
    f = st.get('filter') or {}
    point = f.get('minify') == 'Point' and f.get('magnify') == 'Point'
    nm = len(t.mips)
    lod = np.clip(lod + float(st.get('mipBias') or 0.0), 0, nm - 1)
    if f.get('mip') == 'Point':
        lod = np.floor(lod + 0.5)
    l0 = np.floor(lod).astype(np.int64)
    fr = (lod - l0)[..., None]
    out = np.zeros(u.shape + (4,), np.float32)
    for k in np.unique(l0):
        sel = l0 == k
        a = bilinear(t.mips[k], u[sel], v[sel], au, av, point)
        if k + 1 < nm:
            b = bilinear(t.mips[k + 1], u[sel], v[sel], au, av, point)
            a = a * (1 - fr[sel]) + b * fr[sel]
        out[sel] = a
    return out


def aniso_max(st):
    """The sampler's maxAnisotropy when it filters anisotropically (minify or mip Anisotropic), else 0."""
    f = st.get('filter') or {}
    if 'Anisotropic' not in (f.get('minify'), f.get('mip')):
        return 0.0
    return float(st.get('maxAnisotropy') or 0)


def sample_aniso(t, u, v, derivs, amax, bias, st):
    """Anisotropic sample (2026-12-08): the footprint's axes Px = |d(u,v)/dx|, Py = |d(u,v)/dy| in texels of level 0;
    N = min(ceil(Pmax / Pmin), amax) trilinear taps spread evenly along the major axis, each at the level
    log2(Pmax / min(Pmax / Pmin, amax)), averaged: the D3D / EXT_texture_filter_anisotropic model. An isotropic sample at
    Pmax's level blurs a ring seen at a grazing angle; OT2 particle shaders read their shape texture through an
    Anisotropic x8 sampler, and a study skill's floor circle replayed 0.61-0.97 of the game's own light that way, 0.98-1.03
    with this. u, v hold the fragments and their x / y
    neighbours (3 N); derivs (du_x, dv_x, du_y, dv_y) are per fragment (N); bias a sample_b bias per fragment or None."""
    du_x, dv_x, du_y, dv_y = derivs
    N = du_x.shape[0]
    h0, w0 = t.mips[0].shape[:2]
    px_, py_ = np.hypot(du_x, dv_x), np.hypot(du_y, dv_y)
    rho, lo = np.maximum(px_, py_), np.maximum(np.minimum(px_, py_), 1e-8)
    ratio = np.minimum(rho / lo, amax)
    taps = np.clip(np.ceil(ratio - 1e-6), 1, amax).astype(np.int64)
    lod1 = np.log2(np.maximum(rho / ratio, 1e-8))
    if bias is not None:
        lod1 = lod1 + bias
    maj = px_ >= py_
    au, av = np.where(maj, du_x, du_y) / w0, np.where(maj, dv_x, dv_y) / h0     # the major axis in UV
    T3 = lambda x: np.concatenate([x, x, x])                                    # noqa: E731
    lod, n3, au3, av3 = T3(lod1), T3(taps), T3(au), T3(av)
    lin = dict(st, filter=dict(st.get('filter') or {}, minify='Linear', magnify='Linear', mip='Linear'))
    acc = np.zeros((3 * N, 4), np.float32)
    for k in range(int(taps.max()) if N else 0):
        sel = n3 > k
        o = (k + 0.5) / n3[sel] - 0.5
        acc[sel] += sample2d(t, u[sel] + o * au3[sel], v[sel] + o * av3[sel], lod[sel], lin)
    return acc / n3[:, None]


# ------------------------------------------------------------------------------------------------ DXBC
def parse_asm(text):
    """[(op, [operands])] from a disassembly's numbered instruction lines."""
    prog = []
    for line in text.splitlines():
        mm = re.match(r'\s*\d+:\s+(\S+)\s*(.*)$', line)
        if not mm:
            continue
        op, rest = mm.group(1), mm.group(2)
        ops, depth, cur = [], 0, ''
        for ch in rest:
            if ch in '([':
                depth += 1
            elif ch in ')]':
                depth -= 1
            if ch == ',' and depth == 0:
                ops.append(cur.strip())
                cur = ''
            else:
                cur += ch
        if cur.strip():
            ops.append(cur.strip())
        prog.append((op, ops))
    return prog


def lit(s):
    vals = [x.strip() for x in s[s.index('(') + 1:s.rindex(')')].split(',')]
    out = []
    for x in vals:
        if x.lower().startswith(('0x', '-0x')):
            out.append(np.array(int(x, 16) & 0xFFFFFFFF, np.uint32).view(np.float32).item())
        else:
            out.append(float(x))
    return out * 4 if len(out) == 1 else out


class Machine:
    """Runs a parsed programme on n lanes at once. inputs: {(v register, lane): array}; cbs: {register: (rows, 4)};
    sample_fn(kind, t slot, s slot, coords, extra) -> (n, 4)."""

    def __init__(self, n, inputs, cbs, sample_fn):
        self.n, self.inp, self.cbs, self.sample_fn = n, inputs, cbs, sample_fn
        self.reg = {}

    def src(self, s):
        neg = s.startswith('-')
        if neg:
            s = s[1:]
        ab = s.startswith('abs(')
        if ab:
            s = s[4:-1]
        if s.startswith('l('):
            out = [np.full(self.n, x, np.float32) for x in lit(s)]
        else:
            mm = re.fullmatch(r'(cb\d+\[\d+\]|[rvo]\d+)\.?([xyzw]*)', s)
            if not mm:
                raise ReplayError('operand %s not replayed' % s)
            base, sw = mm.groups()
            sw = sw or 'xyzw'
            if len(sw) == 1:
                sw = sw * 4
            if base.startswith('cb'):
                b, i = (int(x) for x in re.fullmatch(r'cb(\d+)\[(\d+)\]', base).groups())
                rows = self.cbs.get(b)
                if rows is None or i >= len(rows):
                    raise ReplayError('cb%d[%d] not in the digest' % (b, i))
                out = [np.full(self.n, rows[i][LANE.index(c)], np.float32) for c in sw]
            elif base.startswith('v'):
                try:
                    out = [self.inp[(int(base[1:]), c)] for c in sw]
                except KeyError:
                    raise ReplayError('input %s.%s not in the post-VS data' % (base, sw)) from None
            else:
                out = [self.reg.get((base, c), np.zeros(self.n, np.float32)) for c in sw]
        if ab:
            out = [np.abs(x) for x in out]
        if neg:
            out = [-x for x in out]
        return out

    def dst(self, d, vals, sat=False):
        mm = re.fullmatch(r'([ro]\d+)\.([xyzw]+)', d)
        if not mm:
            raise ReplayError('destination %s not replayed' % d)
        base, mask = mm.groups()
        for c in mask:
            v = vals[LANE.index(c)]
            if sat:
                v = np.clip(v, 0.0, 1.0)
            self.reg[(base, c)] = v.astype(np.float32)

    def run(self, prog):
        skip = []
        i = 0
        while i < len(prog):
            op, ops = prog[i]
            i += 1
            if op in ('if_nz', 'if_z'):
                c = self.src(ops[0])[0].view(np.uint32) != 0
                if skip and not all(s[0] for s in skip):
                    skip.append((False, True))
                    continue
                if not (c.all() or (~c).all()):
                    raise ReplayError('a branch that differs per fragment')
                t = bool(c[0]) if op == 'if_nz' else not bool(c[0])
                skip.append((t, False))
                continue
            if op == 'else':
                t, _ = skip.pop()
                skip.append((not t and all(s[0] for s in skip), True))
                continue
            if op == 'endif':
                skip.pop()
                continue
            if skip and not all(s[0] for s in skip):
                continue
            if op == 'ret':
                break
            sat = op.endswith('_sat')
            base = op[:-4] if sat else op
            if base.startswith('sample'):
                mm = re.match(r'(sample\w*)\((\w+)\)', base)
                if not mm or mm.group(2) != 'texture2d':
                    raise ReplayError('%s not replayed (2D texture samples only)' % base)
                kind = mm.group(1)
                coords = self.src(ops[1])
                tm = re.fullmatch(r't(\d+)\.([xyzw]+)', ops[2])
                slot, swz = int(tm.group(1)), tm.group(2)
                samp = int(ops[3][1:])
                extra = self.src(ops[4])[0] if len(ops) > 4 else None
                texel = self.sample_fn(kind, slot, samp, coords, extra)
                self.dst(ops[0], [texel[:, LANE.index(c)] for c in swz], sat)
                continue
            if base == 'sincos':                                  # sincos dst_sin, dst_cos, src (either dst null)
                x = self.src(ops[2])
                with np.errstate(all='ignore'):
                    if ops[0] != 'null':
                        self.dst(ops[0], [np.sin(v) for v in x], sat)
                    if ops[1] != 'null':
                        self.dst(ops[1], [np.cos(v) for v in x], sat)
                continue
            a = self.src(ops[1]) if len(ops) > 1 else None
            b = self.src(ops[2]) if len(ops) > 2 else None
            c = self.src(ops[3]) if len(ops) > 3 else None
            U = lambda x: x.view(np.uint32)                       # noqa: E731
            F = lambda x: x.view(np.float32)                      # noqa: E731
            msk = lambda x: np.where(x, np.uint32(0xFFFFFFFF), np.uint32(0)).view(np.float32)  # noqa: E731
            with np.errstate(all='ignore'):
                if base == 'mov':
                    v = a
                elif base == 'add':
                    v = [x + y for x, y in zip(a, b)]
                elif base == 'mul':
                    v = [x * y for x, y in zip(a, b)]
                elif base == 'mad':
                    v = [x * y + z for x, y, z in zip(a, b, c)]
                elif base == 'div':
                    v = [x / y for x, y in zip(a, b)]
                elif base == 'min':
                    v = [np.minimum(x, y) for x, y in zip(a, b)]
                elif base == 'max':
                    v = [np.maximum(x, y) for x, y in zip(a, b)]
                elif base in ('dp2', 'dp3', 'dp4'):
                    s = sum(a[j] * b[j] for j in range(int(base[-1])))
                    v = [s] * 4
                elif base == 'sqrt':
                    v = [np.sqrt(x) for x in a]
                elif base == 'rsq':
                    v = [1.0 / np.sqrt(x) for x in a]
                elif base == 'log':
                    v = [np.log2(x) for x in a]
                elif base == 'exp':
                    v = [np.exp2(x) for x in a]
                elif base == 'frc':
                    v = [x - np.floor(x) for x in a]
                elif base == 'round_ni':
                    v = [np.floor(x) for x in a]
                elif base == 'round_pi':
                    v = [np.ceil(x) for x in a]
                elif base == 'round_z':
                    v = [np.trunc(x) for x in a]
                elif base == 'lt':
                    v = [msk(x < y) for x, y in zip(a, b)]
                elif base == 'ge':
                    v = [msk(x >= y) for x, y in zip(a, b)]
                elif base == 'eq':
                    v = [msk(x == y) for x, y in zip(a, b)]
                elif base == 'ne':
                    v = [msk(x != y) for x, y in zip(a, b)]
                elif base == 'and':
                    v = [F(U(x) & U(y)) for x, y in zip(a, b)]
                elif base == 'or':
                    v = [F(U(x) | U(y)) for x, y in zip(a, b)]
                elif base == 'movc':
                    v = [np.where(U(x) != 0, y, z) for x, y, z in zip(a, b, c)]
                else:
                    raise ReplayError('op %s not replayed' % op)
            self.dst(ops[0], v, sat)
        return [self.reg.get(('o0', ch), np.zeros(self.n, np.float32)) for ch in LANE]


# ------------------------------------------------------------------------------------------------ rasterising
def edge(ax, ay, bx, by, qx, qy):
    """Edge function of a -> b at q (twice the signed area of a, b, q), computed from the edge's endpoints in one fixed
    order so that the two triangles sharing an edge get exactly opposite values (a pixel centre on it is one
    triangle's)."""
    if (ax, ay) > (bx, by):
        return -((ax - bx) * (qy - by) - (ay - by) * (qx - bx))
    return (bx - ax) * (qy - ay) - (by - ay) * (qx - ax)


def raster_fragments(clip, tris, W, H, cull='NoCull', ccw=False, x0=0.0, y0=0.0):
    """Triangles (instances x vertices x 4 clip, index triples) to fragments: (per-triangle table, fragment x, y,
    triangle index, triangles behind the camera). A pixel centre inside a triangle counts, one on an edge only on a top
    or left edge (D3D's fill rule: a centre on two triangles' shared edge is drawn once)."""
    T = {'sx': [], 'sy': [], 'sz': [], 'w': [], 'area': [], 'front': [], 'vi': []}
    FX, FY, FT = [], [], []
    behind = 0
    for inst in range(clip.shape[0]):
        cv = clip[inst].astype(np.float64)
        for tri in tris:
            c = cv[tri]
            if (c[:, 3] <= 1e-3).any():
                behind += 1
                continue
            sx = (c[:, 0] / c[:, 3] * 0.5 + 0.5) * W + x0
            sy = (0.5 - c[:, 1] / c[:, 3] * 0.5) * H + y0
            area = (sx[1] - sx[0]) * (sy[2] - sy[0]) - (sx[2] - sx[0]) * (sy[1] - sy[0])
            if area == 0:
                continue
            front = (area < 0) if ccw else (area > 0)     # pixel y runs down: CCW on screen has a negative area
            if (cull == 'Back' and not front) or (cull == 'Front' and front):
                continue
            xa, xb = max(int(x0), int(math.floor(sx.min()))), min(int(x0 + W) - 1, int(math.ceil(sx.max())))
            ya, yb = max(int(y0), int(math.floor(sy.min()))), min(int(y0 + H) - 1, int(math.ceil(sy.max())))
            if xa > xb or ya > yb:
                continue
            ys, xs = np.mgrid[ya:yb + 1, xa:xb + 1]
            qx, qy = xs.ravel() + 0.5, ys.ravel() + 0.5
            sg = 1.0 if area > 0 else -1.0
            inside = np.ones(qx.shape, bool)
            for j, k in ((1, 2), (2, 0), (0, 1)):
                e = sg * edge(sx[j], sy[j], sx[k], sy[k], qx, qy)
                dx, dy = sg * (sx[k] - sx[j]), sg * (sy[k] - sy[j])
                top_left = dy < 0 or (dy == 0 and dx > 0)
                inside &= (e > 0) | ((e == 0) & top_left)
            if not inside.any():
                continue
            ti = len(T['sx'])
            T['sx'].append(sx)
            T['sy'].append(sy)
            T['sz'].append(c[:, 2] / c[:, 3])
            T['w'].append(c[:, 3])
            T['area'].append(area)
            T['front'].append(front)
            T['vi'].append((inst, tri))
            FX.append(qx[inside])
            FY.append(qy[inside])
            FT.append(np.full(int(inside.sum()), ti, np.int64))
    if not FX:
        return None, None, None, None, behind
    for k in ('sx', 'sy', 'sz', 'w', 'area', 'front'):
        T[k] = np.array(T[k])
    return T, np.concatenate(FX), np.concatenate(FY), np.concatenate(FT), behind


def shade(prog, T, FX, FY, FT, attrs, regs, cbs, sample_fn, own='rgb', depth_test=None, maxfrag=MAXFRAG,
          image=None, origin=(0.0, 0.0)):
    """Sum of the fragments' own light (R, G, B), fragments, stride. attrs: {v register: (triangles, 3, 4)}; regs: {v
    register: semantic}; sample_fn(kind, slot, sampler, coords, extra, frag_x, frag_y); depth_test(x, y, z) -> bool mask
    (None: no test). image: an (H, W, 3) array the light is added into (pixel x - origin[0], y - origin[1]), or None.
    own 'alpha': the fragments' premultiplied light composited per pixel in draw order (composite_over_black), and a
    draw past maxfrag thinned by pixel (pixel_pick), so each kept pixel holds all its layers."""
    alpha = own == 'alpha'
    stride = max(1, int(math.ceil(len(FX) / float(maxfrag)))) if image is None else 1
    if stride > 1:
        keep = pixel_pick(FX, FY, stride) if alpha else slice(None, None, stride)
        FX, FY, FT = FX[keep], FY[keep], FT[keep]
    tot = np.zeros(3)
    layers = []
    for s0 in range(0, len(FX), CHUNK):
        qx, qy, ti = FX[s0:s0 + CHUNK], FY[s0:s0 + CHUNK], FT[s0:s0 + CHUNK]
        N = len(qx)
        # each fragment shaded at (x, y), (x + 1, y), (x, y + 1): the neighbours give the UV derivatives a sample's
        # level of detail needs
        QX, QY = np.concatenate([qx, qx + 1.0, qx]), np.concatenate([qy, qy, qy + 1.0])
        TI = np.concatenate([ti, ti, ti])
        sx, sy, sz, ww, ar = T['sx'][TI], T['sy'][TI], T['sz'][TI], T['w'][TI], T['area'][TI]
        b0 = ((sx[:, 1] - QX) * (sy[:, 2] - QY) - (sx[:, 2] - QX) * (sy[:, 1] - QY)) / ar
        b1 = ((sx[:, 2] - QX) * (sy[:, 0] - QY) - (sx[:, 0] - QX) * (sy[:, 2] - QY)) / ar
        b2 = 1.0 - b0 - b1
        iw = b0 / ww[:, 0] + b1 / ww[:, 1] + b2 / ww[:, 2]
        p0, p1, p2 = b0 / ww[:, 0] / iw, b1 / ww[:, 1] / iw, b2 / ww[:, 2] / iw
        fz = b0 * sz[:, 0] + b1 * sz[:, 1] + b2 * sz[:, 2]
        inputs = {}
        for reg, sem in regs.items():
            if sem == 'SV_POSITION':
                vals = [QX, QY, fz, 1.0 / iw]
            elif sem == 'SV_ISFRONTFACE':
                vals = [np.where(T['front'][TI], np.uint32(0xFFFFFFFF), np.uint32(0)).view(np.float32)] * 4
            else:
                a = attrs[reg][TI]
                vals = [p0 * a[:, 0, k] + p1 * a[:, 1, k] + p2 * a[:, 2, k] for k in range(4)]
            for k, ch in enumerate(LANE):
                inputs[(reg, ch)] = np.asarray(vals[k], np.float32)
        mach = Machine(3 * N, inputs, cbs, lambda *a_: sample_fn(*a_, QX, QY))
        o = mach.run(prog)
        rgb = np.stack([o[0][:N], o[1][:N], o[2][:N]], 1).astype(np.float64)
        al = np.nan_to_num(np.clip(o[3][:N], 0.0, 1.0).astype(np.float64), nan=0.0)
        if alpha:
            rgb *= al[:, None]
        if depth_test is not None:
            kept = depth_test(qx, qy, fz[:N])
            rgb[~kept] = 0
            al = np.where(kept, al, 0.0)
        rgb = np.nan_to_num(rgb, nan=0.0, posinf=0.0, neginf=0.0)
        if alpha:
            layers.append((qx, qy, ti, rgb, al))
            continue
        tot += rgb.sum(0) * stride
        if image is not None:
            np.add.at(image, ((qy - origin[1]).astype(np.int64), (qx - origin[0]).astype(np.int64)),
                      rgb.astype(np.float32))
    if alpha and layers:
        qx, qy, E = composite_over_black(*[np.concatenate([x[i] for x in layers]) for i in range(5)])
        tot += E.sum(0) * stride
        if image is not None:
            image[(qy - origin[1]).astype(np.int64), (qx - origin[0]).astype(np.int64)] += E.astype(np.float32)
    return tot, len(FX) * stride, stride


def pixel_pick(FX, FY, stride):
    """Mask of the fragments on about one pixel in stride (a fixed hash of the pixel), all of each picked pixel's
    fragments: thinning an alpha draw by pixel keeps the layers it composites."""
    h = (FX.astype(np.int64) * 73856093) ^ (FY.astype(np.int64) * 19349663)
    return (h % stride) == 0


def composite_over_black(qx, qy, ti, rgb, al):
    """Fragments of one alpha draw (pixel x, y, triangle index in draw order, premultiplied light, alpha) blended per
    pixel over black in draw order, E = E (1 - a) + rgb: (pixel x, y, E) per covered pixel. A pixel with one fragment
    gets that fragment's light, so a draw whose instances never overlap keeps its sum."""
    pix = (qy.astype(np.int64) << 20) + qx.astype(np.int64)
    order = np.lexsort((ti, pix))
    pix, rgb, al, qx, qy = pix[order], rgb[order], al[order], qx[order], qy[order]
    first = np.r_[True, pix[1:] != pix[:-1]]
    grp = np.cumsum(first) - 1
    start = np.flatnonzero(first)
    rank = np.arange(len(pix)) - start[grp]
    E = np.zeros((len(start), 3))
    by = np.argsort(rank, kind='stable')
    pos = 0
    for cnt in np.bincount(rank):
        sel = by[pos:pos + cnt]
        pos += cnt
        j = grp[sel]
        E[j] = E[j] * (1.0 - al[sel])[:, None] + rgb[sel]
    return qx[start], qy[start], E


# ------------------------------------------------------------------------------------------------ a digest draw
class Replayer:
    """Replays draws of one rdcdigest store, caching textures and depth images."""

    def __init__(self, store, maxfrag=MAXFRAG):
        self.store, self.maxfrag = store, maxfrag
        self._tex, self._depth = {}, {}

    def tex(self, srv):
        if srv['hash'] not in self._tex:
            self._tex[srv['hash']] = Tex(self.store, srv)
        return self._tex[srv['hash']]

    def texel(self, srv):
        """The one texel of a 1 x 1 (x 1) texture as RGBA floats."""
        key = ('1x1', srv['hash'])
        if key not in self._tex:
            p = os.path.join(self.store, 'blobs', 'textures', srv['hash'] + '.dds')
            if not os.path.isfile(p):
                raise ReplayError('texture %s (%s) not stored' % (srv.get('name'), srv['hash'][:8]))
            px = _rgba(ddsio.read_dds(open(p, 'rb').read()), 0).reshape(-1, 4)[0]
            if 'SRGB' in (srv.get('view_format') or ''):
                px[:3] = srgb_to_linear(px[:3])
            self._tex[key] = px
        return self._tex[key]

    def depth(self, m, srv):
        key = (m['id'], srv['hash'])
        if key not in self._depth:
            k = [k for k, v in (m.get('depth') or {}).items() if v.get('md5') == srv['hash']]
            if not k:
                raise ReplayError('scene depth %s not stored' % srv['hash'][:8])
            files = m['depth'][k[0]].get('files') or {}
            p = os.path.join(self.store, 'captures', m['id'], 'rt', files.get('exr') or '')
            if not os.path.isfile(p):
                p = os.path.join(self.store, 'captures', m['id'], files.get('exr') or '')
            if not files.get('exr') or not os.path.isfile(p):
                raise ReplayError('scene depth %s: no image' % srv['hash'][:8])
            self._depth[key] = ddsio.read_exr(p)['Z'].astype(np.float32)
        return self._depth[key]

    def replay(self, m, cid, eid, image=False):
        """{'scene': [R, G, B], 'whole': [R, G, B], 'fragments', 'stride', 'behind_camera', 'own'} of draw eid of
        capture cid (manifest m); image: also 'scene_image' / 'whole_image' (H, W, 3). Raises ReplayError."""
        r = R.find_row(m, eid, cid)
        bs = (r.get('blend_summary') or [{}])[0]
        own = OWN.get(bs.get('color')) if bs.get('enabled') else 'rgb'      # blending off: the colour is written
        if own is None:
            raise ReplayError('blend %s not replayed' % bs.get('color'))
        vp = r.get('viewport') or []
        if len(vp) < 4:
            raise ReplayError('no viewport')
        x0, y0, W, H = float(vp[0]), float(vp[1]), int(vp[2]), int(vp[3])
        pv, lay, f = R.postvs_data(self.store, m, r)
        if f is None or not lay:
            raise ReplayError('no post-VS data')
        ps = (r.get('shaders') or {}).get('ps') or {}
        base = os.path.join(self.store, 'blobs', 'shaders', ps.get('checksum') or '-')
        if not (os.path.isfile(base + '.json') and os.path.isfile(base + '.asm')):
            raise ReplayError('pixel shader %s not stored' % (ps.get('checksum') or '?')[:8])
        sj = json.load(open(base + '.json', encoding='utf-8'))
        prog = parse_asm(open(base + '.asm', encoding='utf-8', errors='replace').read())
        cbs = {}
        for cb in ps.get('cbuffers') or []:
            b = bytes.fromhex(m['tables']['cbdata'][cb['data']]) if cb.get('data') in m['tables']['cbdata'] else b''
            cbs[cb['register']] = np.frombuffer(b[:len(b) // 16 * 16], '<f4').reshape(-1, 4)
        srvs = {s['register']: s for s in ps.get('srvs') or []}
        samps = {s['register']: m['tables']['sampler'].get(s['state'], {}) for s in ps.get('samplers') or []}
        rast = m['tables']['raster'].get(r.get('raster'), {})
        dstate = m['tables']['depth'].get(r.get('depth'), {})
        off = {(e['name'].upper(), e['index']): (e['offset'] // 4, e['comps']) for e in lay}
        regs, sem_of = {}, {}
        for inp in sj.get('inputs') or []:
            key = (inp['semantic'].upper(), inp['index'])
            sem_of[inp['reg']] = key[0]
            if key[0] not in ('SV_POSITION', 'SV_ISFRONTFACE') and key not in off:
                raise ReplayError('PS input %s%d not in the post-VS data' % key)
            regs[inp['reg']] = key
        if ('SV_POSITION', 0) not in off:
            raise ReplayError('no SV_POSITION in the post-VS data')
        pos = off[('SV_POSITION', 0)][0]
        if pv.get('index'):
            raw = open(os.path.join(self.store, 'blobs', 'postvs', pv['index'] + '.bin'), 'rb').read()
            idx = np.frombuffer(raw, '<u2' if pv.get('index_stride', 2) == 2 else '<u4').astype(np.int64)
            idx = idx[:pv['num_indices']] + (pv.get('base_vertex') or 0)
        else:
            idx = np.arange(f.shape[1])
        tris = idx[:len(idx) // 3 * 3].reshape(-1, 3)
        dslot = next((s for s, v in srvs.items() if any(k in (v.get('view_format') or '') for k in ('D32', 'D24'))),
                     None)
        sceneZ = self.depth(m, srvs[dslot]) if dslot is not None else None
        T, FX, FY, FT, behind = raster_fragments(f[:, :, pos:pos + 4], tris, W, H, rast.get('cullMode', 'NoCull'),
                                                 rast.get('frontCCW', False), x0, y0)
        out = {'own': own, 'behind_camera': behind, 'scene': [0.0, 0.0, 0.0], 'whole': [0.0, 0.0, 0.0],
               'fragments': 0, 'stride': 1}
        if T is None:
            if image:
                out['scene_image'] = out['whole_image'] = np.zeros((H, W, 3), np.float32)
            return out
        attrs = {}
        for reg, (sem, si) in regs.items():
            if sem in ('SV_POSITION', 'SV_ISFRONTFACE'):
                continue
            o, nc = off[(sem, si)]
            a = np.zeros((len(T['vi']), 3, 4), np.float64)
            for k, (inst, tri) in enumerate(T['vi']):
                a[k, :, :nc] = f[inst][tri, o:o + nc]
            attrs[reg] = a

        def sampler(Z):
            def fn(kind, slot, samp, coords, extra, QX, QY):
                srv = srvs.get(slot)
                n3 = coords[0].shape[0]
                if srv is None:
                    raise ReplayError('t%d not bound' % slot)
                if slot == dslot:
                    u, v = coords[0], coords[1]
                    xi = np.clip((u * W).astype(np.int64), 0, W - 1)
                    yi = np.clip((v * H).astype(np.int64), 0, H - 1)
                    z = Z[yi, xi]
                    return np.stack([z, z, z, np.ones_like(z)], 1)
                if srv.get('kind') != 'texture':
                    raise ReplayError('t%d is not a texture (%s)' % (slot, srv.get('kind')))
                if (srv.get('width') or 1) <= 1 and (srv.get('height') or 1) <= 1 and (srv.get('depth') or 1) <= 1:
                    return np.tile(self.texel(srv), (n3, 1))
                if srv.get('type') not in (None, 'Texture2D') or srv.get('cubemap'):
                    raise ReplayError('t%d is a %s' % (slot, srv.get('type')))
                t = self.tex(srv)
                st = samps.get(samp, {})
                u, v = coords[0], coords[1]
                N = n3 // 3
                if kind == 'sample_l':
                    lod = np.asarray(extra, np.float32) if extra is not None else np.zeros(n3, np.float32)
                else:
                    h0, w0 = t.mips[0].shape[:2]
                    du_x, dv_x = (u[N:2 * N] - u[:N]) * w0, (v[N:2 * N] - v[:N]) * h0
                    du_y, dv_y = (u[2 * N:] - u[:N]) * w0, (v[2 * N:] - v[:N]) * h0
                    amax = aniso_max(st)
                    if amax > 1:
                        return sample_aniso(t, u, v, (du_x, dv_x, du_y, dv_y), amax,
                                            extra[:N] if kind == 'sample_b' and extra is not None else None, st)
                    rho = np.maximum(np.hypot(du_x, dv_x), np.hypot(du_y, dv_y))
                    lod1 = np.log2(np.maximum(rho, 1e-8))
                    if kind == 'sample_b' and extra is not None:
                        lod1 = lod1 + extra[:N]
                    lod = np.concatenate([lod1, lod1, lod1])
                return sample2d(t, u, v, lod, st)
            return fn

        test = None
        if dstate.get('depthEnable') and sceneZ is not None:
            fun = dstate.get('depthFunction')
            cmp = {'GreaterEqual': np.greater_equal, 'Greater': np.greater, 'Less': np.less,
                   'LessEqual': np.less_equal, 'Equal': np.equal, 'NotEqual': np.not_equal}.get(fun)
            if cmp is None and fun not in ('AlwaysTrue', None):
                raise ReplayError('depth function %s not replayed' % fun)
            if cmp is not None:
                def test(x, y, z):
                    return cmp(z, sceneZ[(y - y0).astype(np.int64), (x - x0).astype(np.int64)])
        far = np.zeros_like(sceneZ) if sceneZ is not None else None         # reversed Z: 0 is the far plane
        imgs = {}
        for key, Z, dt in (('scene', sceneZ, test), ('whole', far, None)):
            img = np.zeros((H, W, 3), np.float32) if image else None
            tot, n, stride = shade(prog, T, FX, FY, FT, attrs, sem_of, cbs, sampler(Z), own, dt, self.maxfrag, img,
                                   (x0, y0))
            out[key] = [float(x) for x in tot]
            out['fragments'], out['stride'] = n, stride
            if image:
                imgs[key + '_image'] = img
        out.update(imgs)
        return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--store', required=True)
    ap.add_argument('draws', nargs='+', metavar='CAPTURE:EID')
    a = ap.parse_args(argv)
    rp = Replayer(a.store)
    mans = {}
    for x in a.draws:
        cid, _, eid = x.rpartition(':')
        m = mans.setdefault(cid, R.load(a.store, cid))
        try:
            o = rp.replay(m, cid, int(eid))
        except ReplayError as e:
            print('%s %s: not replayed: %s' % (cid, eid, e))
            continue
        print('%s %s: scene G %.0f, whole G %.0f (scene kept %.3f), %d fragments%s, own light %s' % (
            cid, eid, o['scene'][1], o['whole'][1], o['scene'][1] / o['whole'][1] if o['whole'][1] else float('nan'),
            o['fragments'], '' if o['stride'] == 1 else ' (every %d-th shaded)' % o['stride'], o['own']))


if __name__ == '__main__':
    main()
