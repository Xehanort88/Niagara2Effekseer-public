"""rdcdigest: open each RenderDoc capture once, keep what effect work needs, and query it without replaying.

  python tools/rdcdigest/rdcdigest.py digest <capture.rdc | folder>... [--store out/rdcdigest] [--all]
         [--ps-list FILE] [--marker-re RE] [--id ID] [--force] [--final-only]
  python tools/rdcdigest/rdcdigest.py captures                      digested captures, sizes, times
  python tools/rdcdigest/rdcdigest.py draws [-c ID] [--shader CHK] [--texture HASH] [--marker RE] [--kept]
         [--blend additive|alpha|opaque|...] [--target RID]        list draws (prefixes match)
  python tools/rdcdigest/rdcdigest.py draw ID EID [--json]          one draw: state, shaders, SRVs, cbuffers
  python tools/rdcdigest/rdcdigest.py cbuffer ID KEY                one constant buffer as float4/uint4 rows
  python tools/rdcdigest/rdcdigest.py texture HASH [--png OUT] [--mip N] [--slice N] [--scale K] [--via-renderdoc]
  python tools/rdcdigest/rdcdigest.py shader CHK                    paths of a shader's .dxbc/.asm/.json
  python tools/rdcdigest/rdcdigest.py contrib ID EID [--png OUT] [--scale K] [--abs] [--full]
                                                                    a kept draw's own change to its targets
  python tools/rdcdigest/rdcdigest.py postvs ID EID [--gs] [--csv OUT] [--attr NAME] [--group N]
                                                                    post-VS output: screen position/size per instance
  python tools/rdcdigest/rdcdigest.py niagara ID EID [--screen] [--attr KEY] [--csv OUT]
                                                                    a Niagara sprite/mesh draw's particles: age,
                                                                    position, velocity, scale, spin, colour, params
                                                                    (UE 5.6 / UE56-game without reflection: by layout)
  python tools/rdcdigest/rdcdigest.py dynamic ID                    render targets/depth kept draws read, as stored
  python tools/rdcdigest/rdcdigest.py exposure ID                   1x1 targets (UE eye adaptation...) after each write
  python tools/rdcdigest/rdcdigest.py clock [-c ID] [--offset B] [--cast-gap S] [--find] [--json]
                                                                    the game clock in each capture's UE View buffer:
                                                                    time between captures, and which share a cast
  python tools/rdcdigest/rdcdigest.py camera [-c ID] [--indices N,..] [--eid E]
                                                                    the UE camera's pitch and field; with draws, the
                                                                    angle it sees each instance from (an effect's view tilt)
  python tools/rdcdigest/rdcdigest.py gpu ID [--top N] [--kept]     per-event GPU time on the replay machine
  python tools/rdcdigest/rdcdigest.py stats                         store size and blobs shared across captures

The digest runs rd_digest.py inside qrenderdoc (RenderDoc 1.46, set RENDERDOC_DIR or --renderdoc) and then turns
the render-target dumps (rt/*.dds) into ZIP-compressed .exr. Captures are only read, never moved or changed.
--ps-list takes a text file of pixel-shader DXBC checksums (one per line) or a UE ShaderIndex.csv (its
DXBCChecksum column, SF_Pixel rows): draws using one of them are kept even with blending off (masked effects).
"""
import argparse
import csv
import glob
import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ddsio  # noqa: E402
import numpy as np  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DEFAULT_STORE = os.path.join(REPO, 'out', 'rdcdigest')
DEFAULT_RD = os.environ.get('RENDERDOC_DIR', '')


def dir_size(p):
    n = 0
    for root, _, files in os.walk(p):
        for f in files:
            n += os.path.getsize(os.path.join(root, f))
    return n


def mb(n):
    return '%.1f MB' % (n / 1048576.0)


def load(store, cid):
    return json.load(open(os.path.join(store, 'captures', cid, 'manifest.json')))


def manifests(store, only=None):
    for p in sorted(glob.glob(os.path.join(store, 'captures', '*', 'manifest.json'))):
        cid = os.path.basename(os.path.dirname(p))
        if only and cid not in only:
            continue
        yield cid, json.load(open(p))


FROZEN_FILE = 'frozen.json'


def frozen_captures(store):
    """{capture id: note} of the captures of a store declared taken while the game was frozen (<store>/frozen.json,
    {"captures": {id: note}}; written by capture-intake's `intake.py frozen`). A capture stalls the game for about half
    a second, and the next capture of the cast shows the particles owed meanwhile; under the enemy-control mods' freeze
    the world moves about 0.00005 s in that time, so nothing is owed (one skill, 2026-12-15: gaps of 5, 8 and 11 whole
    frames between the captures of one cast). Nothing in a capture says it was frozen, so it is declared, never guessed.
    No file: {}. A malformed file is an error, not an empty list."""
    p = os.path.join(store, FROZEN_FILE)
    if not os.path.isfile(p):
        return {}
    with open(p, encoding='utf-8') as f:
        caps = json.load(f).get('captures')
    if not isinstance(caps, dict):
        sys.exit('%s: needs {"captures": {id: note}}' % p)
    return caps


# ---- digest ----------------------------------------------------------------------------------------------------
def ps_list_file(path, store):
    """A plain checksum list for rd_digest.py, from a list file or a ShaderIndex.csv."""
    if not path.lower().endswith('.csv'):
        return os.path.abspath(path)
    out = set()
    rd = csv.DictReader(open(path, encoding='utf-8-sig'))
    if 'DXBCChecksum' not in (rd.fieldnames or []):
        # the export's own Content/Effect/ShaderIndex.csv has none: the digest then kept no masked draw, silently
        # (healhpsp 8742 / 8927, 2026-11-25)
        raise SystemExit('--ps-list %s has no DXBCChecksum column, so no masked draw would be kept: use the index of '
                         'tools/cascade/index_ot2_shaders.py or a plain checksum list' % path)
    for r in rd:
        if r.get('DXBCChecksum') and 'Pixel' in r.get('Stages', 'Pixel'):
            out.add(r['DXBCChecksum'].lower())
    os.makedirs(os.path.join(store, 'tmp'), exist_ok=True)
    p = os.path.join(store, 'tmp', 'pslist_%d.txt' % os.getpid())
    open(p, 'w').write('\n'.join(sorted(out)) + '\n')
    return p


def convert_targets(capdir, man):
    """rt/*.dds -> rt/*.exr (exact: half stays half, depth float32 + stencil uint), then drop the .dds."""
    done = 0
    ents = [e[k] for e in man['targets'].values() for k in ('before', 'after')]
    ents += [d['files'] for d in man.get('depth', {}).values()]
    for ent in ents:
        if 'dds' not in ent:
            continue
        p = os.path.join(capdir, 'rt', ent['dds'])
        try:
            dds = ddsio.read_dds(open(p, 'rb').read())
            ch = ddsio.decode_raw(dds)
            ent['raw_format'] = dds.format
            exr = p[:-4] + '.exr'
            ddsio.write_exr(exr, ch)
            ent['exr'] = os.path.basename(exr)
            ent['exr_channels'] = sorted(ch)
            os.remove(p)
            del ent['dds']
            done += 1
        except Exception as ex:                       # noqa: BLE001  (kept as .dds)
            ent['exr_error'] = repr(ex)
    return done


# formats whose dynamic snapshots become exact ZIP EXR (half stays half; R11G11B10 fits half exactly); 8/10-bit and
# D24 snapshots stay DDS, which is smaller and keeps the bytes
EXR_FORMATS = {'R16G16B16A16_FLOAT': None, 'R32G32B32A32_FLOAT': None, 'R16G16_FLOAT': None, 'R32G32_FLOAT': None,
               'R16_FLOAT': None, 'R32_FLOAT': None, 'D32_FLOAT': None, 'D32_FLOAT_S8X24_UINT': None,
               'R11G11B10_FLOAT': np.float16}


def convert_contribs(capdir, man, dtype='half', threshold=0.0, keep_raw=False):
    """contrib/<eid>_<slot>.raw (the changed box before, then after) -> <eid>_<slot>.exr holding after - before
    (ZIP; HALF channels, or FLOAT with dtype 'float') + <eid>_<slot>.png thumbnail of |after - before|, scaled so the
    99.5th percentile of the changed pixels is white. threshold > 0 shrinks the box to pixels whose largest |change|
    exceeds it. Returns (files converted, bytes written)."""
    from PIL import Image
    n = nbytes = 0
    for r in man['draws']:
        for c in r.get('contrib', []):
            if 'raw' not in c:
                continue
            p = os.path.join(capdir, 'contrib', c['raw'])
            try:
                data = open(p, 'rb').read()
                x, y, cw, ch = c['box']
                half = len(data) // 2
                b = ddsio.decode_pixels(c['format'], data[:half], cw, ch)
                a = ddsio.decode_pixels(c['format'], data[half:], cw, ch)
                names = [k for k in 'RGBA' if k in a]
                d = {k: (a[k].astype(np.float64) - b[k].astype(np.float64)).astype(np.float32) for k in names}
                with np.errstate(invalid='ignore'):
                    mag = np.max(np.stack([np.abs(d[k]) for k in names]), axis=0)
                    mask = ~(mag <= threshold)        # NaN counts as changed
                if threshold > 0:
                    ys, xs = np.nonzero(mask)
                    if not len(ys):
                        c.update({'changed': False, 'below_threshold': threshold})
                        del c['raw'], c['box']
                        if not keep_raw:
                            os.remove(p)
                        continue
                    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
                    d = {k: v[y0:y1, x0:x1] for k, v in d.items()}
                    mask, mag = mask[y0:y1, x0:x1], mag[y0:y1, x0:x1]
                    c['box'] = [x + int(x0), y + int(y0), int(x1 - x0), int(y1 - y0)]
                stem = c['raw'][:-4]
                exr = os.path.join(capdir, 'contrib', stem + '.exr')
                ddsio.write_exr(exr, {k: v.astype(np.float16) if dtype == 'half' else v for k, v in d.items()})
                c.update({'exr': stem + '.exr', 'dtype': dtype, 'pixels': int(mask.sum()),
                          'sum': {k: float(np.nansum(d[k][mask])) for k in names},
                          'min': {k: float(np.nanmin(d[k])) for k in names},
                          'max': {k: float(np.nanmax(d[k])) for k in names}})
                rgb = [k for k in 'RGB' if k in d] or names
                img = np.stack([np.abs(d[k]) for k in rgb], axis=-1)
                vals = mag[mask & np.isfinite(mag)]
                top = float(np.percentile(vals, 99.5)) if len(vals) else 1.0
                top = top if top > 0 else 1.0
                img = (np.clip(np.nan_to_num(img / top), 0, 1) * 255 + 0.5).astype(np.uint8)
                im = Image.fromarray(img[..., 0] if img.shape[-1] == 1 else img[..., :3], 'L' if img.shape[-1] == 1
                                     else 'RGB')
                if max(im.size) > 128:
                    k = 128.0 / max(im.size)
                    im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.BOX)
                im.save(os.path.join(capdir, 'contrib', stem + '.png'))
                c.update({'png': stem + '.png', 'thumb_white': top})
                nbytes += os.path.getsize(exr) + os.path.getsize(os.path.join(capdir, 'contrib', stem + '.png'))
                del c['raw']
                if not keep_raw:
                    os.remove(p)
                n += 1
            except Exception as ex:                   # noqa: BLE001  (kept as .raw)
                c['exr_error'] = repr(ex)
    return n, nbytes


def convert_dynamic(store, man):
    """blobs/dynamic/<md5>.dds of float and D32 formats (one mip, one slice) -> <md5>.exr, exact, then drop the .dds.
    The key stays the md5 of the DDS RenderDoc wrote, so later captures with the same content find the .exr."""
    n = 0
    for h in man['blobs'].get('dynamic', []):
        p = os.path.join(store, 'blobs', 'dynamic', h + '.dds')
        if not os.path.exists(p) or os.path.exists(p[:-4] + '.exr') or os.path.exists(p[:-4] + '.png'):
            continue
        try:
            dds = ddsio.read_dds(open(p, 'rb').read())
            f = ddsio.typed_name(dds.format)
            if dds.mips != 1 or dds.slices != 1 or dds.depth != 1:
                continue
            sp = p[:-4] + '.json'
            meta = json.load(open(sp)) if os.path.exists(sp) else {}
            if f in EXR_FORMATS:
                ch = ddsio.decode_raw(dds)
                cast = EXR_FORMATS[f]
                ddsio.write_exr(p[:-4] + '.exr', {k: v.astype(cast) if cast and v.dtype.kind == 'f' else v
                                                  for k, v in ch.items()})
                meta.update({'exr': h + '.exr', 'exr_channels': sorted(ch), 'raw_format': dds.format})
            elif f in ddsio.PNG_EXACT:
                ddsio.exact_png(dds).save(p[:-4] + '.png', optimize=False, compress_level=6)
                meta.update({'png': h + '.png', 'raw_format': dds.format,
                             'png_note': 'the stored bytes, as 8-bit PNG (BGRA reordered to RGBA, X8 dropped)'})
            else:
                continue
            json.dump(meta, open(sp, 'w'), indent=1)
            new = [x for x in (p[:-4] + '.exr', p[:-4] + '.png') if os.path.exists(x)]
            bn = man['blob_stats']['bytes_new']
            bn['dynamic'] = bn.get('dynamic', 0) - os.path.getsize(p) + sum(os.path.getsize(x) for x in new)
            os.remove(p)
            n += 1
        except Exception as ex:                       # noqa: BLE001  (kept as .dds)
            print('  dynamic %s: kept as DDS (%r)' % (h, ex))
    return n


def texel_values(fmt, hexstr, w=1, h=1):
    ch = ddsio.decode_pixels(fmt, bytes.fromhex(hexstr), w, h)
    return [[float(ch[k].flat[i]) for k in 'ZSRGBA' if k in ch] for i in range(w * h)]


def decode_texels(man):
    for ent in man.get('tiny', {}).values():
        w, h = ent['size'][0], ent['size'][1] * max(1, ent['size'][2])
        for wr in ent['writes'] + ([ent['first_read']] if 'first_read' in ent else []):
            try:
                wr['values'] = texel_values(ent['format'], wr['hex'], w, h)
            except Exception as ex:                   # noqa: BLE001
                wr['values_error'] = repr(ex)
    for ent in man.get('dynamic', {}).values():
        if 'texel_hex' in ent:
            try:
                ent['texel'] = texel_values(ent['format'], ent['texel_hex'], ent['size'][0],
                                            ent['size'][1] * max(1, ent['size'][2]))
            except Exception as ex:                   # noqa: BLE001
                ent['texel_error'] = repr(ex)


def gpu_name():
    try:
        out = subprocess.run(['powershell', '-NoProfile', '-Command',
                              '(Get-CimInstance Win32_VideoController).Name'], capture_output=True, text=True,
                             timeout=60).stdout
        return '; '.join(x.strip() for x in out.splitlines() if x.strip())
    except Exception:                                 # noqa: BLE001
        return ''


def redo_final(qrd, script, cap, store, cid, capdir, mpath, timeout):
    """digest --final-only: redo final.png and the manifest's 'final' of a digested capture (the presented swap
    buffer, rd_digest.presented_buffer), nothing else. 1 on failure."""
    if not os.path.exists(mpath):
        print('%s: not digested' % cid)
        return 1
    if json.load(open(mpath))['capture'] != cap:
        print('%s: id belongs to another capture; pass --id' % cid)
        return 1
    env = dict(os.environ, RD_CAPTURE=cap, RD_STORE=store, RD_ID=cid, RD_TOOLDIR=HERE, RD_FINAL_ONLY='1')
    t0 = time.time()
    subprocess.run([qrd, '--python', script], env=env, timeout=timeout)
    logp = os.path.join(capdir, 'log_final.txt')
    lines = open(logp).read().strip().splitlines() if os.path.exists(logp) else []
    last = lines[-1] if lines else '(empty log: qrenderdoc ended before writing)'
    print('%s: %s%s (%.0f s)' % (cid, '' if last.startswith('done:') else 'FAILED: ', last, time.time() - t0))
    return 0 if last.startswith('done:') else 1


def digest(args):
    store = os.path.abspath(args.store)
    qrd = os.path.join(args.renderdoc, 'qrenderdoc.exe')
    script = os.path.join(HERE, 'rd_digest.py')
    pslist = ps_list_file(args.ps_list, store) if args.ps_list else ''
    caps = []
    for p in args.paths:
        caps += sorted(glob.glob(os.path.join(p, '*.rdc'))) if os.path.isdir(p) else [p]
    if args.id and len(caps) != 1:
        sys.exit('--id needs exactly one capture')
    failed = 0
    gpu = ''
    for cap in caps:
        cap = os.path.abspath(cap).replace('\\', '/')
        cid = args.id or os.path.splitext(os.path.basename(cap))[0]
        capdir = os.path.join(store, 'captures', cid)
        mpath = os.path.join(capdir, 'manifest.json')
        st = os.stat(cap)
        if args.final_only:
            failed += redo_final(qrd, script, cap, store, cid, capdir, mpath, args.timeout)
            continue
        if os.path.exists(mpath):
            old = json.load(open(mpath))
            if old['capture'] != cap:
                print('%s: id already used by %s; pass --id' % (cid, old['capture']))
                failed += 1
                continue
            if not args.force and old['capture_bytes'] == st.st_size and old['capture_mtime'] == int(st.st_mtime):
                print('%s: already digested (use --force to redo)' % cid)
                continue
        env = dict(os.environ, RD_CAPTURE=cap, RD_STORE=store, RD_ID=cid, RD_ALL='1' if args.all else '',
                   RD_RESOURCES_ALL='1' if args.all_resources else '', RD_BUFFER_CAP=str(args.buffer_cap << 20),
                   RD_PSLIST=pslist, RD_MARKER_RE=args.marker_re or '', RD_TOOLDIR=HERE, RD_CONTRIB=args.contrib,
                   RD_POSTVS=args.postvs, RD_POSTVS_CAP=str(args.postvs_cap << 20),
                   RD_DYNAMIC='0' if args.no_dynamic else '1', RD_DYNAMIC_CAP=str(args.dynamic_cap << 20),
                   RD_COUNTERS='0' if args.no_counters else '1', RD_REHASH='1' if args.rehash else '')
        logp = os.path.join(capdir, 'log.txt')
        for attempt in (1, 2):
            t0 = time.time()
            subprocess.run([qrd, '--python', script], env=env, timeout=args.timeout)
            wall = time.time() - t0
            lines = open(logp).read().strip().splitlines() if os.path.exists(logp) else []
            last = lines[-1] if lines else '(no log)' if not os.path.exists(logp) else '(empty log)'
            # qrenderdoc sometimes exits at once without running the script (2026-10-20, Boost lv1loop: empty
            # log.txt, no crash event; the retry digested it normally): try that case once more
            if lines or attempt == 2:
                break
            print('%s: qrenderdoc exited after %.0f s without a log line; retrying' % (cid, wall))
        if not last.startswith('done:') or not os.path.exists(mpath):
            print('%s: FAILED after %.0f s: %s' % (cid, wall, last))
            failed += 1
            continue
        man = json.load(open(mpath))
        t1 = time.time()
        n = convert_targets(capdir, man)
        nc, cbytes = convert_contribs(capdir, man, args.contrib_dtype, args.contrib_threshold, args.keep_raw)
        nd = convert_dynamic(store, man)
        decode_texels(man)
        man['options'].update({'contrib_dtype': args.contrib_dtype, 'contrib_threshold': args.contrib_threshold})
        if man.get('gpu') and 'error' not in man['gpu']:
            man['gpu']['replay_gpu'] = gpu or gpu_name()
            gpu = man['gpu']['replay_gpu']
        man['contrib_bytes'] = cbytes
        man['timing']['qrenderdoc_wall_s'] = round(wall, 1)
        man['timing']['exr_s'] = round(time.time() - t1, 1)
        man['timing']['wall_s'] = round(time.time() - t0, 1)
        man['digest_dir_bytes'] = 0
        with open(mpath + '.tmp', 'w') as f:
            json.dump(man, f, separators=(',', ':'))
        os.replace(mpath + '.tmp', mpath)
        man['digest_dir_bytes'] = dir_size(capdir)
        with open(mpath + '.tmp', 'w') as f:
            json.dump(man, f, separators=(',', ':'))
        os.replace(mpath + '.tmp', mpath)
        c = man['counts']
        print('%s: %d draws, %d dispatches, %d kept, %d errors | %d targets, %d contributions (%s), %d dynamic -> exr '
              '| capture %s, digest dir %s, new blobs %s | %.0f s' % (
                  cid, c['draws'], c['dispatches'], c['kept'], c['errors'], n, nc, mb(cbytes), nd,
                  mb(man['capture_bytes']), mb(man['digest_dir_bytes']),
                  mb(sum(man['blob_stats']['bytes_new'].values())), man['timing']['wall_s']))
    if pslist and args.ps_list.lower().endswith('.csv'):
        os.remove(pslist)
    if args.dedup:
        dedup_store(store)
    if args.compress:
        compress_store(store)
    return 1 if failed else 0


def dedup_store(store, min_bytes=1 << 20):
    """digest --dedup: a per-capture file (rt/, contrib/, final.*) whose bytes equal a blob, or another capture's file,
    becomes a hard link to it (NTFS: one copy on disk, every reader unchanged). Blobs are already one file per content;
    this catches the rest, e.g. rt/<target>_after.exr equal to the blobs/dynamic snapshot the next pass reads.
    Writers replace files (os.replace, remove + write), never write in place, so a link is never written through."""
    t0 = time.time()
    seen, n, saved = {}, 0, 0
    files = []
    for top in ('blobs', 'captures'):            # blobs first: they become the kept copy
        for r, _, fs in os.walk(os.path.join(store, top)):
            files += [os.path.join(r, f) for f in sorted(fs)]
    for p in files:
        try:
            st = os.stat(p)
        except OSError:
            continue
        if st.st_size < min_bytes or p.endswith(('.tmp', '.json')):
            continue
        key = (st.st_size, hashlib.md5(open(p, 'rb').read()).hexdigest())
        first = seen.setdefault(key, p)
        if first == p or os.path.samefile(first, p):
            continue
        tmp = p + '.lnk.tmp'
        if os.path.exists(tmp):
            os.remove(tmp)
        os.link(first, tmp)
        os.replace(tmp, p)
        n += 1
        saved += st.st_size
    print('dedup %s: %d file(s) now hard links, %s saved (%.0f s)' % (store, n, mb(saved), time.time() - t0))


def compress_store(store):
    """digest --compress: Windows file compression (LZX, `compact /exe:lzx`) on every file of the store: lossless and
    transparent (every reader opens the files as before), 1.4-2.3x on the 2026-10-20 pilot stores. A file written
    again later is stored uncompressed until the next --compress; blobs are written once."""
    if os.name != 'nt':
        print('--compress: not on Windows, skipped')
        return
    t0 = time.time()
    r = subprocess.run(['compact.exe', '/c', '/s:' + store, '/exe:lzx', '/i', '/q'], capture_output=True, text=True,
                       errors='replace')
    lines = [x for x in r.stdout.splitlines() if x.strip()]
    print('compressed %s (LZX, %.0f s): %s' % (store, time.time() - t0, ' | '.join(lines[-2:])))


# ---- queries ---------------------------------------------------------------------------------------------------
def captures(args):
    print('%-36s %-6s %6s %6s %5s %10s %10s %7s' % ('id', 'api', 'draws', 'disp', 'kept', 'capture', 'digest', 'time'))
    for cid, m in manifests(args.store):
        c = m['counts']
        print('%-36s %-6s %6d %6d %5d %10s %10s %6.0fs' % (cid, m['api'], c['draws'], c['dispatches'], c['kept'],
                                                          mb(m['capture_bytes']), mb(m.get('digest_dir_bytes', 0)),
                                                          m['timing'].get('wall_s', m['timing']['total_s'])))


def textures_of(r):
    return [s for sh in r.get('shaders', {}).values() for s in sh.get('srvs', []) if s.get('kind') == 'texture']


def draws(args):
    if getattr(args, 'db', None):
        import digestlib
        with digestlib.open(args.db) as d:
            selected = [(r.pop('capture'), r) for r in d.draws(
                args.capture, kept=args.kept, shader=args.shader, texture=args.texture,
                marker=args.marker, blend=args.blend, target=args.target)]
    else:
        selected = []
        mre = re.compile(args.marker) if args.marker else None
        for cid, m in manifests(args.store, args.capture):
            for r in m['draws']:
                if args.kept and not r.get('keep'):
                    continue
                sh = r.get('shaders', {})
                if args.shader and not any(v['checksum'].startswith(args.shader.lower()) or
                                           v['md5'].startswith(args.shader.lower()) for v in sh.values()):
                    continue
                tex = textures_of(r)
                if args.texture and not any((t.get('hash') or '').startswith(args.texture.lower()) for t in tex):
                    continue
                if mre and not mre.search(r.get('path', '')):
                    continue
                bs = r.get('blend_summary') or [{}]
                if args.blend and bs[0].get('kind') != args.blend:
                    continue
                if args.target and not any(t['id'] == args.target for t in r.get('targets', [])):
                    continue
                selected.append((cid, r))
    n = 0
    for cid, r in selected:
        sh = r.get('shaders', {})
        tex = textures_of(r)
        bs = r.get('blend_summary') or [{}]
        n += 1
        print('%-30s %6d %-8s idx %6s inst %5s  %-9s rt %-6s vs %s ps %s  tex %s' % (
            cid[-30:], r['eid'], r['kind'], r.get('indices', ''), r.get('instances', ''),
            bs[0].get('kind', '-'), (r.get('targets') or [{'id': '-'}])[0]['id'],
            sh.get('vs', sh.get('cs', {})).get('checksum', '-')[:8], sh.get('ps', {}).get('checksum', '-')[:8],
            ' '.join('t%d:%s' % (t['register'], (t.get('hash') or 'dyn')[:8]) for t in tex)))
    print('%d draws' % n)


def floats_rows(hexstr):
    b = bytes.fromhex(hexstr)
    rows = []
    for i in range(0, len(b) // 16 * 16, 16):
        f = struct.unpack('<4f', b[i:i + 16])
        u = struct.unpack('<4I', b[i:i + 16])
        rows.append((i, f, u))
    return rows


def fmt_row(i, f, u):
    looks_int = all(x == 0 or 0 < x < 0x00800000 or x == 0xFFFFFFFF for x in u) and any(u)
    vals = ' '.join('%11d' % x for x in u) if looks_int else ' '.join('%11.5g' % x for x in f)
    return '  [%3d] +%-5d %s%s' % (i // 16, i, vals, '   (uint)' if looks_int else '')


def draw(args):
    m = load(args.store, args.capture)
    r = next((x for x in m['draws'] if x['eid'] == args.eid), None)
    if r is None:
        sys.exit('no draw %d in %s' % (args.eid, args.capture))
    T = m['tables']
    if args.json:
        full = dict(r)
        for k in ('blend', 'depth', 'raster', 'layout'):
            if r.get(k):
                full[k] = T[k][r[k]]
        for sh in full.get('shaders', {}).values():
            for cb in sh.get('cbuffers', []):
                if cb.get('data'):
                    cb['hex'] = T['cbdata'][cb['data']]
                if cb.get('vars'):
                    cb['decoded'] = T['cbvars'][cb['vars']]
            for s in sh.get('samplers', []):
                s['state'] = T['sampler'][s['state']]
        print(json.dumps(full, indent=1))
        return
    print('%s eid %d  %s  %s' % (args.capture, r['eid'], r['name'], r.get('path', '')))
    if r['kind'] == 'draw':
        print('  indices %d instances %d indexed %s base_vertex %d index_offset %d instance_offset %d topology %s' % (
            r['indices'], r['instances'], r['indexed'], r['base_vertex'], r['index_offset'], r['instance_offset'],
            r.get('topology')))
        print('  kept: %s' % (', '.join(r.get('keep') or []) or 'no'))
        for t in r.get('targets', []):
            print('  target %d: %s %s %s' % (t['slot'], t['id'], t['format'], t['size']))
        if r.get('depth_target'):
            print('  depth: %s %s' % (r['depth_target']['id'], r['depth_target']['format']))
        print('  viewport %s scissor %s' % (r['viewport'], r['scissor']))
        for b in r.get('blend_summary', []):
            print('  blend rt%d: %s  color %s | alpha %s | mask %d' % (b['slot'], b['kind'] if b['enabled'] else 'off',
                                                                    b['color'], b['alpha'], b['writeMask']))
        d = T['depth'][r['depth']]
        print('  depth: %s' % json.dumps({k: d[k] for k in d if k in ('depthEnable', 'depthWrites', 'depthFunction',
                                                                         'stencilEnable')}))
        rs = T['raster'][r['raster']]
        print('  raster: %s' % json.dumps({k: rs[k] for k in rs if k in ('cullMode', 'fillMode', 'frontCCW',
                                                                           'depthBias', 'depthClip')}))
        if r.get('layout'):
            for v in T['layout'][r['layout']]:
                print('  input %-12s slot %d +%-3d %-20s %s' % (v['name'], v['slot'], v['offset'], v['format'],
                                                              'instance' if v['perInstance'] else 'vertex'))
        if r.get('ib'):
            print('  ib: %s' % json.dumps(r['ib']))
        for v in r.get('vb', []):
            print('  vb: %s' % json.dumps(v))
    if 'gpu_us' in r:
        print('  gpu %.2f us (replay machine)' % r['gpu_us'])
    for c in r.get('contrib', []):
        what = ('box %s, %s px changed, %s' % (c['box'], c.get('pixels'), c.get('exr')) if c.get('changed')
                else 'unchanged')
        print('  contrib rt%s: %s' % (c.get('slot'), what))
    for k, pv in (r.get('postvs') or {}).items():
        print('  postvs %s: %s' % (k, json.dumps({x: pv[x] for x in ('vertices', 'instances', 'stride', 'bytes',
                                                                    'vertex', 'truncated', 'status', 'error')
                                                 if x in pv})))
    for stage, sh in r.get('shaders', {}).items():
        print('  %s %s (md5 %s)' % (stage.upper(), sh['checksum'], sh['md5']))
        for s in sh.get('srvs', []):
            if s.get('kind') == 'texture':
                print('    t%-2d %-14s %s %dx%dx%d mips %d %s view %s %s%s%s' % (
                    s['register'], s.get('hash', 'dynamic')[:32] if s.get('hash') else 'dynamic', s['format'],
                    s['width'], s['height'], s['depth'], s['mips'], s['type'], s['view_format'],
                    'stored' if s.get('stored') else '', ' dynamic, written at eid %s' % s.get('written_at')
                    if s.get('dynamic') else '', ' REWRITTEN since first hash' if s.get('rewritten') else ''))
            else:
                print('    t%-2d %s %s' % (s['register'], s.get('kind', 'null'), json.dumps(
                    {k: s[k] for k in ('id', 'size', 'stride', 'hash', 'view_format') if k in s})))
        for s in sh.get('samplers', []):
            st = T['sampler'][s['state']]
            print('    s%-2d %s' % (s['register'], json.dumps({k: st[k] for k in st if 'address' in k.lower() or
                                                             'filter' in k.lower()})))
        for cb in sh.get('cbuffers', []):
            print('    b%-2d %s size %s data %s%s' % (cb['register'], cb['name'], cb.get('size'), cb.get('data'),
                                                   ' vars ' + cb['vars'] if cb.get('vars') else ''))
            if args.cbuffers and cb.get('data') and cb.get('size', 0) <= args.max_cb:
                for i, f, u in floats_rows(T['cbdata'][cb['data']]):
                    print('  ' + fmt_row(i, f, u))


def cbuffer(args):
    m = load(args.store, args.capture)
    T = m['tables']
    key = args.key.split('-')[0]
    hexs = T['cbdata'].get(key)
    if hexs is None:
        sys.exit('no cbuffer %s' % key)
    for i, f, u in floats_rows(hexs):
        print(fmt_row(i, f, u))
    for k, v in T['cbvars'].items():
        if k.startswith(key):
            print(json.dumps(v, indent=1))


def find_dynamic(store, h):
    hits = [x for x in glob.glob(os.path.join(store, 'blobs', 'dynamic', h.lower() + '*'))
            if os.path.splitext(x)[1] in ('.dds', '.exr', '.png')]
    return hits


def dynamic_image(path, scale=1.0, channel=None):
    """A dynamic snapshot (.exr/.png/.dds) as a PIL image; depth is normalised to its own min..max."""
    from PIL import Image
    if path.endswith('.png'):
        return Image.open(path)
    if path.endswith('.dds'):
        return ddsio.to_image(ddsio.read_dds(open(path, 'rb').read()), 0, 0, scale)
    ch = ddsio.read_exr(path)
    if channel:
        ch = {'R': ch[channel]}
    elif 'Z' in ch:
        ch = {'Z': ch['Z']}
    h, w = next(iter(ch.values())).shape
    if 'Z' in ch:
        z = ch['Z'].astype(np.float32)
        lo, hi = float(np.nanmin(z)), float(np.nanmax(z))
        v = (z - lo) / (hi - lo) if hi > lo else np.zeros_like(z)
        return Image.fromarray((np.clip(v, 0, 1) * 255 + 0.5).astype(np.uint8), 'L')
    names = [c for c in 'RGBA' if c in ch]
    if len(names) == 1:
        return Image.fromarray((np.clip(np.nan_to_num(ch[names[0]].astype(np.float32) * scale), 0, 1) * 255 + 0.5)
                               .astype(np.uint8), 'L')
    out = np.zeros((h, w, 3), np.float32)
    for i, c in enumerate('RGB'):
        if c in ch:
            out[..., i] = ch[c].astype(np.float32) * scale
    return Image.fromarray((np.clip(np.nan_to_num(out), 0, 1) * 255 + 0.5).astype(np.uint8), 'RGB')


def texture(args):
    base = os.path.join(args.store, 'blobs', 'textures')
    hits = glob.glob(os.path.join(base, args.hash.lower() + '*.dds'))
    dyn = find_dynamic(args.store, args.hash)
    if not hits and len(dyn) == 1:
        p = dyn[0]
        sp = os.path.splitext(p)[0] + '.json'
        meta = json.load(open(sp)) if os.path.exists(sp) else {}
        print('%s  dynamic snapshot  %s' % (os.path.basename(p), json.dumps(meta)))
        if args.png:
            im = dynamic_image(p, args.scale, args.channel)
            im.save(args.png)
            print('wrote %s (%dx%d %s%s)' % (args.png, im.width, im.height, im.mode,
                                             '; depth normalised to its min..max' if 'Z' in meta.get('exr_channels', [])
                                             and not args.channel else ''))
        return
    if len(hits) != 1:
        sys.exit('%d textures match %s' % (len(hits) + len(dyn), args.hash))
    p = hits[0]
    meta = json.load(open(p[:-4] + '.json')) if os.path.exists(p[:-4] + '.json') else {}
    dds = ddsio.read_dds(open(p, 'rb').read())
    print('%s  %s %dx%dx%d mips %d slices %d  %s' % (os.path.basename(p), dds.format, dds.width, dds.height,
                                                    dds.depth, dds.mips, dds.slices, json.dumps(meta)))
    users = []
    if getattr(args, 'db', None):
        import digestlib
        with digestlib.open(args.db) as d:
            captures_used = {}
            for r in d.where(os.path.basename(p)[:-4]):
                if r['kind'] == 'texture':
                    captures_used.setdefault(r['capture'], set()).add(r['eid'])
            for cid, events in sorted(captures_used.items()):
                e = sorted(events)
                users.append('%s (%d draws, eid %d..%d)' % (cid, len(e), e[0], e[-1]))
    else:
        for cid, m in manifests(args.store):
            e = sorted({r['eid'] for r in m['draws'] for t in textures_of(r) if t.get('hash') == os.path.basename(p)[:-4]})
            if e:
                users.append('%s (%d draws, eid %d..%d)' % (cid, len(e), e[0], e[-1]))
    print('used in: ' + ('; '.join(users) or 'none'))
    if args.png:
        if not (0 <= args.mip < dds.mips and 0 <= args.slice < dds.slices):
            sys.exit('mip %d / slice %d out of range (%d mips, %d slices)' % (args.mip, args.slice, dds.mips, dds.slices))
        if args.via_renderdoc:
            png = os.path.abspath(args.png)
            env = dict(os.environ, RD_DDS=os.path.abspath(p), RD_PNG=png, RD_MIP=str(args.mip), RD_SLICE=str(args.slice))
            subprocess.run([os.path.join(args.renderdoc, 'qrenderdoc.exe'), '--python',
                            os.path.join(HERE, 'rd_texpng.py')], env=env, timeout=600)
            lines = open(png + '.log').read().strip().splitlines() if os.path.exists(png + '.log') else ['(no log)']
            if lines[-1] != 'done':
                sys.exit('RenderDoc export failed: %s' % lines[-1])
            os.remove(png + '.log')
            print('wrote %s (RenderDoc decode, mip %d slice %d)' % (args.png, args.mip, args.slice))
            return
        im = ddsio.to_image(dds, args.mip, args.slice, args.scale)
        im.save(args.png)
        print('wrote %s (%dx%d %s, mip %d slice %d; Pillow decode)' % (args.png, im.width, im.height, im.mode,
                                                                      args.mip, args.slice))


def find_row(m, eid, cid):
    r = next((x for x in m['draws'] if x['eid'] == eid), None)
    if r is None:
        sys.exit('no draw %d in %s' % (eid, cid))
    return r


def contrib(args):
    from PIL import Image
    m = load(args.store, args.capture)
    r = find_row(m, args.eid, args.capture)
    cs = r.get('contrib')
    if cs is None:
        sys.exit('eid %d has no contribution (kept: %s; digest option contrib=%s)' % (
            args.eid, ', '.join(r.get('keep') or []) or 'no', m.get('options', {}).get('contrib', 'n/a (v1 digest)')))
    capdir = os.path.join(args.store, 'captures', args.capture)
    for c in cs:
        if args.slot is not None and c.get('slot') != args.slot:
            continue
        if not c.get('changed'):
            print('rt%s %s %s: unchanged%s' % (c.get('slot'), c.get('id'), c.get('format'),
                                               ' (%s)' % c['skipped'] if c.get('skipped') else ''))
            continue
        x, y, w, h = c['box']
        print('rt%d %s %s  box x %d y %d  %dx%d of %dx%d  changed px %s  before = eid %s' % (
            c['slot'], c['id'], c['format'], x, y, w, h, c['size'][0], c['size'][1], c.get('pixels'), c['before_eid']))
        if 'sum' in c:
            print('   sum  ' + '  '.join('%s %.6g' % (k, v) for k, v in c['sum'].items()))
            print('   min  ' + '  '.join('%s %.6g' % (k, v) for k, v in c['min'].items()))
            print('   max  ' + '  '.join('%s %.6g' % (k, v) for k, v in c['max'].items()))
        for k in ('exr', 'png'):
            if c.get(k):
                print('   %s %s' % (k, os.path.join(capdir, 'contrib', c[k])))
        if args.png and c.get('exr'):
            d = ddsio.read_exr(os.path.join(capdir, 'contrib', c['exr']))
            names = [k for k in 'RGB' if k in d] or sorted(d)
            img = np.stack([d[k].astype(np.float32) for k in names], -1) * args.scale
            img = np.abs(img) if args.abs else img
            img = (np.clip(np.nan_to_num(img), 0, 1) * 255 + 0.5).astype(np.uint8)
            if args.full:
                canvas = np.zeros((c['size'][1], c['size'][0], img.shape[-1]), np.uint8)
                canvas[y:y + h, x:x + w] = img
                img = canvas
            out = args.png
            if len([z for z in cs if z.get('exr')]) > 1:
                out = args.png.replace('.png', '_rt%d.png' % c['slot'])
            Image.fromarray(img[..., 0] if img.shape[-1] == 1 else img, 'L' if img.shape[-1] == 1 else 'RGB').save(out)
            print('   wrote %s (after - before) x %g%s, clamped 0..1%s' % (out, args.scale, ', abs' if args.abs else '',
                                                                       ', on the full target' if args.full else ''))


def postvs_data(store, m, r, stage='vs'):
    """(entry, layout, float32 array (instances, vertices, stride/4)) of a draw's stored post-VS output."""
    pv = (r.get('postvs') or {}).get(stage)
    if not pv or not pv.get('vertex'):
        return pv, None, None
    lay = m['tables']['postvs_layout'].get(pv.get('layout'))
    raw = open(os.path.join(store, 'blobs', 'postvs', pv['vertex'] + '.bin'), 'rb').read()
    f = np.frombuffer(raw, '<f4').reshape(-1, pv['stride'] // 4)
    per = pv['vertices'] if pv.get('inst_stride') else f.shape[0]
    return pv, lay, f[:f.shape[0] // per * per].reshape(-1, per, pv['stride'] // 4)


def screen_of(clip, viewport):
    """Clip-space xyzw -> (pixel x, pixel y, z/w) for a D3D viewport [x, y, w, h, minDepth, maxDepth]."""
    w = clip[..., 3]
    with np.errstate(divide='ignore', invalid='ignore'):
        nx, ny, nz = clip[..., 0] / w, clip[..., 1] / w, clip[..., 2] / w
    vx, vy, vw, vh = viewport[:4]
    return vx + (nx * 0.5 + 0.5) * vw, vy + (0.5 - ny * 0.5) * vh, nz


def quads_per_instance(pv):
    """How many separate quads one instance of an instanced draw holds: k when its vertices are 4k and its indices 6k
    with k > 1 (a UE GPU sprite draw puts a tile of 16 particles in each instance: 64 vertices, 96 indices), else 1.
    A per-instance box of such a draw spans a cluster of particles, not one: a study skill's chant sparks read 200-470 px
    wide per 'instance' where each spark is 4-76 px (2026-11-26)."""
    if not pv or not pv.get('inst_stride'):
        return 1
    nv, ni = pv.get('vertices') or 0, pv.get('num_indices') or 0
    k = ni // 6
    return k if k > 1 and ni == 6 * k and nv == 4 * k else 1


def postvs(args):
    m = load(args.store, args.capture)
    r = find_row(m, args.eid, args.capture)
    pv, lay, f = postvs_data(args.store, m, r, 'gs' if args.gs else 'vs')
    if pv is None:
        sys.exit('eid %d: no post-VS data stored (kept: %s)' % (args.eid, ', '.join(r.get('keep') or []) or 'no'))
    print('%s eid %d %s: %s' % (args.capture, args.eid, 'GS out' if args.gs else 'VS out',
                                json.dumps({k: v for k, v in pv.items() if k != 'layout'})))
    if f is None:
        return
    k = quads_per_instance(pv)
    if k > 1 and not args.group and not args.per_instance:
        args.group = 4
        print('each instance holds %d quads (a GPU sprite tile): one row per quad (4 vertices); --per-instance for one '
              'box per instance, which spans a cluster of particles' % k)
    for x in lay or []:
        print('  +%-4d %-18s %s x%d %s' % (x['offset'], '%s%d' % (x['name'], x['index']), x['type'], x['comps'],
                                          x['system'] if x['system'] != 'Undefined' else ''))
    groups = f
    if args.group:
        flat = f.reshape(-1, f.shape[-1])
        groups = flat[:flat.shape[0] // args.group * args.group].reshape(-1, args.group, f.shape[-1])
    px, py, z = screen_of(groups[..., 0:4], r['viewport'])
    attr = None
    if args.attr:
        a = next((x for x in lay or [] if args.attr in ('%s%d' % (x['name'], x['index']), x['name'])), None)
        if a is None:
            sys.exit('no attribute %s (have %s)' % (args.attr, ', '.join('%s%d' % (x['name'], x['index'])
                                                                          for x in lay or [])))
        attr = groups[:, 0, a['offset'] // 4:a['offset'] // 4 + a['comps']]
    rows = []
    for i in range(groups.shape[0]):
        ok = groups[i, :, 3] > 0
        if not ok.any():
            rows.append((i, groups.shape[1], None))
            continue
        xs, ys = px[i][ok], py[i][ok]
        rows.append((i, groups.shape[1], (float((xs.min() + xs.max()) / 2), float((ys.min() + ys.max()) / 2),
                                          float(xs.max() - xs.min()), float(ys.max() - ys.min()),
                                          float(np.nanmean(z[i][ok])), float(np.mean(groups[i, ok, 3])))))
    unit = 'instance' if pv.get('inst_stride') and not args.group else ('group of %d' % args.group if args.group
                                                                        else 'draw')
    print('%d %s(s); pixel coordinates in the %dx%d viewport at (%g, %g)' % (
        len(rows), unit, r['viewport'][2], r['viewport'][3], r['viewport'][0], r['viewport'][1]))
    print('  %6s %5s %9s %9s %8s %8s %10s %10s%s' % ('#', 'verts', 'centre x', 'centre y', 'width', 'height', 'z/w',
                                                    'w', '  ' + args.attr if attr is not None else ''))
    for n, (i, nv, v) in enumerate(rows):
        if n >= args.limit:
            print('  ... %d more (--limit, or --csv for all)' % (len(rows) - n))
            break
        if v is None:
            print('  %6d %5d   behind the camera (w <= 0)' % (i, nv))
            continue
        print('  %6d %5d %9.1f %9.1f %8.1f %8.1f %10.6f %10.3f%s' % ((i, nv) + v + (
            ('  ' + ' '.join('%.4g' % q for q in attr[i])) if attr is not None else '',)))
    if args.csv:
        with open(args.csv, 'w', newline='') as fh:
            wr = csv.writer(fh)
            wr.writerow(['index', 'vertices', 'centre_x', 'centre_y', 'width_px', 'height_px', 'z_over_w', 'w'] +
                        (['%s_%d' % (args.attr, k) for k in range(attr.shape[1])] if attr is not None else []))
            for i, nv, v in rows:
                wr.writerow([i, nv] + (list(v) if v else [''] * 6) + (list(attr[i]) if attr is not None else []))
        print('wrote %s' % args.csv)


# (key, Niagara VF cbuffer name stem, components). '<stem>DataOffset' locates each in the particle buffers.
NIAGARA_ATTRS = (('position', 'Position', 3), ('velocity', 'Velocity', 3), ('color', 'Color', 4),
                 ('scale', 'Scale', 3), ('rotation', 'Rotation', 4), ('age', 'NormalizedAge', 1),
                 ('random', 'MaterialRandom', 1), ('subimage', 'SubImage', 1),
                 ('dyn0', 'MaterialParam', 4), ('dyn1', 'MaterialParam1', 4), ('dyn2', 'MaterialParam2', 4),
                 ('dyn3', 'MaterialParam3', 4), ('prev_position', 'PrevPosition', 3),
                 ('prev_velocity', 'PrevVelocity', 3), ('prev_scale', 'PrevScale', 3),
                 ('prev_rotation', 'PrevRotation', 4))


def niagara_vars(m, r):
    """The decoded Niagara*VF constant buffer bound to a draw's vertex shader, or None."""
    for cb in (((r.get('shaders') or {}).get('vs') or {}).get('cbuffers') or []):
        if cb.get('name', '').startswith('Niagara') and cb.get('vars'):
            v = m['tables'].get('cbvars', {}).get(cb['vars'])
            if v:
                return next(iter(v.values()))
    return None


def reflected_cbuffer(m, r, name):
    """{var: value} of the reflected vertex-shader cbuffer called `name`, or None."""
    for cb in (((r.get('shaders') or {}).get('vs') or {}).get('cbuffers') or []):
        if cb.get('name') == name and cb.get('vars'):
            v = m['tables'].get('cbvars', {}).get(cb['vars'])
            if v:
                return next(iter(v.values()))
    return None


def sorted_order(store, srv, offset, n):
    """Particle index of draw instances 0..n-1, SortedIndices[offset + i] (what the Niagara VS reads when the offset is
    set), or None: offset -1 / 0xFFFFFFFF (unsorted), the buffer not stored, or too short."""
    if offset in (None, -1, 0xFFFFFFFF) or not srv or not srv.get('hash') or n <= 0:
        return None
    p = os.path.join(store, 'blobs', 'buffers', srv['hash'] + '.bin')
    if not os.path.exists(p):
        return None
    idx = np.frombuffer(open(p, 'rb').read(), '<u4')
    return idx[offset:offset + n].astype(np.int64) if offset + n <= idx.size else None


# UE 5.4 (UE54-game) FPrimitiveSceneShaderData: float4s per primitive in GPUScenePrimitiveSceneData (5.6 has 44). Element 0
# .y is InstanceSceneDataOffset, 28.w InstancePayloadDataOffset, 29.w the payload float4 stride (low 24 bits).
GPUSCENE54_PRIMITIVE_STRIDE = 42
GPUSCENE_SRVS = ('InstanceCulling_InstanceIdsBuffer', 'Scene_GPUScene_GPUSceneInstanceSceneData',
                 'Scene_GPUScene_GPUSceneInstancePayloadData', 'Scene_GPUScene_GPUScenePrimitiveSceneData')


def gpuscene_order(store, r):
    """(particle index of draw instances 0..n-1, None) or (None, why) for a Niagara mesh drawn through GPUScene
    (VF_USE_PRIMITIVE_SCENE_DATA, UE 5.4 UE54-game): the VS takes no SortedIndices but the instance's custom data float 0
    (NiagaraMeshVertexFactory.ush). Instance i: InstanceIdOffset (the per-instance vertex stream) + i indexes
    InstanceCulling.InstanceIdsBuffer, whose low 24 bits are the GPUScene instance; its data0 holds PrimitiveId |
    flags << 20 and RelativeId | custom-float count << 24; the custom floats are the last float4s of the instance's
    payload (InstancePayloadDataOffset + RelativeId * stride). None (with why) for any other shape, and when the
    primitive's InstanceSceneDataOffset + RelativeId does not give back the instance (another primitive layout)."""
    vs = (r.get('shaders') or {}).get('vs') or {}
    srv = {s.get('name'): s for s in vs.get('srvs') or []}
    if not all(k in srv for k in GPUSCENE_SRVS):
        return None, None                              # not a GPUScene draw
    n = r.get('instances') or 0

    def blob(sub, s, what):
        p = s and s.get('hash') and os.path.join(store, 'blobs', sub, s['hash'] + '.bin')
        if not p or not os.path.exists(p):
            raise LookupError('%s not stored' % what)
        return np.frombuffer(open(p, 'rb').read(), '<u4')

    try:
        vb = [v for v in r.get('vb') or [] if v.get('per_instance') and v.get('stride') == 4]
        if len(vb) != 1 or vb[0].get('bound_stride'):
            return None, 'no constant per-instance InstanceIdOffset stream'
        off = int(blob('meshes', vb[0], 'the InstanceIdOffset stream')[0])
        S = blob('buffers', srv['Scene_GPUScene_GPUSceneInstanceSceneData'], 'GPUSceneInstanceSceneData').reshape(-1, 4)
        Y = blob('buffers', srv['Scene_GPUScene_GPUSceneInstancePayloadData'], 'GPUSceneInstancePayloadData').reshape(-1, 4)
        P = blob('buffers', srv['Scene_GPUScene_GPUScenePrimitiveSceneData'], 'GPUScenePrimitiveSceneData').reshape(-1, 4)
        if off & 0x80000000:                           # VF_TREAT_INSTANCE_ID_OFFSET_AS_PRIMITIVE_ID_FLAG
            prim = off & 0x7fffffff
            if (prim + 1) * GPUSCENE54_PRIMITIVE_STRIDE > P.shape[0]:
                return None, 'primitive %d outside GPUScenePrimitiveSceneData' % prim
            inst = int(P[prim * GPUSCENE54_PRIMITIVE_STRIDE, 1]) + np.arange(n)
        else:
            ids = blob('buffers', srv['InstanceCulling_InstanceIdsBuffer'], 'InstanceIdsBuffer')
            if off + n > ids.size:
                return None, 'InstanceIdsBuffer holds %d ids, the draw reads %d..%d' % (ids.size, off, off + n - 1)
            if np.all(ids[off:off + n] == 0xFFFFFFFF):
                return None, ('the InstanceIdsBuffer slots it reads are unwritten (0xFFFFFFFF) in this capture: the GPU '
                              'reads past GPUScene there, and post-VS shows particle 0 at every instance')
            inst = ids[off:off + n].astype(np.int64) & 0xFFFFFF
    except LookupError as e:
        return None, str(e)
    if n <= 0 or inst.max() >= S.shape[0]:
        return None, 'instance id outside GPUSceneInstanceSceneData'
    d0 = S[inst]
    prim, flags = d0[:, 0] & 0xFFFFF, d0[:, 0] >> 20
    rel, ncustom = (d0[:, 1] & 0xFFFFFF).astype(np.int64), d0[:, 1] >> 24
    if np.any(flags & 0x4 == 0) or np.any(ncustom == 0):
        return None, 'an instance carries no custom data'
    base = prim.astype(np.int64) * GPUSCENE54_PRIMITIVE_STRIDE
    if base.max() + 30 > P.shape[0]:
        return None, 'primitive outside GPUScenePrimitiveSceneData'
    if np.any(P[base, 1].astype(np.int64) + rel != inst):
        return None, 'InstanceSceneDataOffset + RelativeId is not the instance: not the UE 5.4 primitive layout'
    stride = (P[base + 29, 3] & 0xFFFFFF).astype(np.int64)
    nc4 = (ncustom.astype(np.int64) + 3) // 4
    at = P[base + 28, 3].astype(np.int64) + rel * stride + stride - nc4
    if np.any(stride < nc4) or at.max() >= Y.shape[0]:
        return None, 'custom data outside GPUSceneInstancePayloadData'
    return Y[at, 0].astype(np.int64), None


# UE 5.6 (UE56-game: D3D12 SM 6.6, no shader reflection): (key, offset member, components) of the sprite and mesh VF
# uniform buffers (NiagaraSpriteVertexFactory.h FNiagaraSpriteUniformParameters, NiagaraMeshVertexFactory.h
# FNiagaraMeshUniformParameters). A sprite's Rotation is one float in degrees and its Size two floats; a mesh's
# Rotation is a quaternion and its Scale three floats.
UE56_SPRITE_ATTRS = (('position', 'PositionDataOffset', 3), ('velocity', 'VelocityDataOffset', 3),
                     ('color', 'ColorDataOffset', 4), ('size', 'SizeDataOffset', 2),
                     ('rotation', 'RotationDataOffset', 1), ('age', 'NormalizedAgeDataOffset', 1),
                     ('random', 'MaterialRandomDataOffset', 1), ('subimage', 'SubimageDataOffset', 1),
                     ('dyn0', 'MaterialParamDataOffset', 4), ('dyn1', 'MaterialParam1DataOffset', 4),
                     ('dyn2', 'MaterialParam2DataOffset', 4), ('dyn3', 'MaterialParam3DataOffset', 4),
                     ('camera_offset', 'CameraOffsetDataOffset', 1), ('uv_scale', 'UVScaleDataOffset', 2),
                     ('pivot', 'PivotOffsetDataOffset', 2), ('facing', 'FacingDataOffset', 3),
                     ('alignment', 'AlignmentDataOffset', 3), ('prev_position', 'PrevPositionDataOffset', 3),
                     ('prev_velocity', 'PrevVelocityDataOffset', 3), ('prev_size', 'PrevSizeDataOffset', 2),
                     ('prev_rotation', 'PrevRotationDataOffset', 1))
UE56_MESH_ATTRS = (('position', 'PositionDataOffset', 3), ('velocity', 'VelocityDataOffset', 3),
                   ('color', 'ColorDataOffset', 4), ('scale', 'ScaleDataOffset', 3),
                   ('rotation', 'RotationDataOffset', 4), ('age', 'NormalizedAgeDataOffset', 1),
                   ('random', 'MaterialRandomDataOffset', 1), ('subimage', 'SubImageDataOffset', 1),
                   ('dyn0', 'MaterialParamDataOffset', 4), ('dyn1', 'MaterialParam1DataOffset', 4),
                   ('dyn2', 'MaterialParam2DataOffset', 4), ('dyn3', 'MaterialParam3DataOffset', 4),
                   ('camera_offset', 'CameraOffsetDataOffset', 1), ('prev_position', 'PrevPositionDataOffset', 3),
                   ('prev_velocity', 'PrevVelocityDataOffset', 3), ('prev_scale', 'PrevScaleDataOffset', 3),
                   ('prev_rotation', 'PrevRotationDataOffset', 4))
# UE 5.4 NiagaraRibbonVF (UE54-game, reflected): Width and Twist are one float each; DistanceFromStart has no 'Data' in its
# member name.
RIBBON_ATTRS = (('position', 'Position', 3), ('velocity', 'Velocity', 3), ('color', 'Color', 4), ('width', 'Width', 1),
                ('twist', 'Twist', 1), ('facing', 'Facing', 3), ('age', 'NormalizedAge', 1),
                ('random', 'MaterialRandom', 1), ('dyn0', 'MaterialParam', 4), ('dyn1', 'MaterialParam1', 4),
                ('dyn2', 'MaterialParam2', 4), ('dyn3', 'MaterialParam3', 4), ('distance', 'DistanceFromStart', 1),
                ('u0', 'U0Override', 1), ('v0_range', 'V0RangeOverride', 2), ('u1', 'U1Override', 1),
                ('v1_range', 'V1RangeOverride', 2), ('prev_position', 'PrevPosition', 3), ('prev_width', 'PrevWidth', 1),
                ('prev_twist', 'PrevTwist', 1), ('prev_facing', 'PrevFacing', 3))


def ribbon_order(store, V, srvs, r):
    """(particle index of each point of a ribbon draw, in order along the ribbon, None), or (None, why not).
    UE 5.4 NiagaraRibbonVertexFactory.ush: a vertex id packs a raw particle id (>> ParticleIdShift & ParticleIdMask),
    the particle is SortedIndices[raw id], and the ribbon's raw ids run from PackedPerRibbonDataByIndex[6] to [7]
    (Start / LastParticleId). Read for a CPU-built single ribbon only: a GPU-built one's index buffer, ribbon record
    and indirect arguments are written by compute passes the replay re-runs, and on all 210 such draws of the UE54-game
    captures they came back wrong (record ids far past SortedIndices, stored arguments unlike the draw's)."""
    def read(name, sub='buffers'):
        s = next((x for x in srvs if x.get('name', '').endswith('_' + name) and x.get('hash')), None)
        p = s and os.path.join(store, 'blobs', sub, s['hash'] + '.bin')
        return np.frombuffer(open(p, 'rb').read(), '<u4') if p and os.path.exists(p) else None
    if not r.get('indices'):
        return None, 'the draw has no indices'
    if V.get('IndirectDrawOutputOffset') not in (None, -1, 0xFFFFFFFF):
        return None, ('GPU-built (IndirectDrawOutputOffset %s): the replay re-runs the compute passes that write its '
                      'index buffer and ribbon record, and they are not the game\'s' % V['IndirectDrawOutputOffset'])
    if V.get('ShouldUseMultiRibbon'):
        return None, 'a multi-ribbon draw (no capture has one to check the per-ribbon records against)'
    rec, so = read('PackedPerRibbonDataByIndex'), read('SortedIndices')
    if rec is None or rec.size < 8:
        return None, 'the ribbon record (PackedPerRibbonDataByIndex) is not stored'
    if so is None:
        return None, 'SortedIndices is not stored'
    start, last = int(rec[6]), int(rec[7])
    if not start <= last < so.size:
        return None, 'the ribbon record names particle ids %d..%d, SortedIndices holds %d' % (start, last, so.size)
    ib = r.get('ib') or {}
    p = ib.get('hash') and os.path.join(store, 'blobs', 'meshes', ib['hash'] + '.bin')
    if p and os.path.exists(p):                        # the ids the draw itself names must be the record's
        ids = np.frombuffer(open(p, 'rb').read(), '<u4' if ib.get('format') == 'R32_UINT' else '<u2')[:r['indices']]
        raw = (ids.astype(np.int64) >> (V.get('ParticleIdShift') or 0)) & (V.get('ParticleIdMask') or 0)
        if raw.size and (raw.min() < start or raw.max() > last):
            return None, ('the index buffer names particle ids %d..%d, the ribbon record %d..%d'
                          % (raw.min(), raw.max(), start, last))
    V['_ribbon'], V['_ribbon_start'] = 'ribbon points %d..%d through SortedIndices' % (start, last), start
    return so[start:last + 1].astype(np.int64), None


def ribbon_point_vertices(store, V, r, pv, n):
    """Post-VS vertex numbers of each ribbon point's cross-section, a list of n arrays, or None. A ribbon vertex id
    packs the raw particle id, an interpolation step and a slice vertex; the ids with step 0 are the cross-section at
    the particle itself. The digest stores the post-VS index buffer entry for entry with the draw's own, so the
    post-VS vertex of each id is read from the pair, with no assumption about RenderDoc's vertex order."""
    ib = r.get('ib') or {}
    p = ib.get('hash') and os.path.join(store, 'blobs', 'meshes', ib['hash'] + '.bin')
    q = pv and pv.get('index') and os.path.join(store, 'blobs', 'postvs', pv['index'] + '.bin')
    if not p or not q or not os.path.exists(p) or not os.path.exists(q):
        return None
    ids = np.frombuffer(open(p, 'rb').read(), '<u4' if ib.get('format') == 'R32_UINT' else '<u2')
    ids = ids[:r.get('indices') or 0].astype(np.int64)
    out = np.frombuffer(open(q, 'rb').read(), '<u2' if pv.get('index_stride', 2) == 2 else '<u4').astype(np.int64)
    if not ids.size or ids.size != out.size:
        return None
    uid, first = np.unique(ids, return_index=True)
    vert = out[first] + (pv.get('base_vertex') or 0)
    if not np.array_equal(out[first][np.searchsorted(uid, ids)], out):   # one post-VS vertex per vertex id
        return None
    step0 = ((uid >> (V.get('InterpIdShift') or 0)) & (V.get('InterpIdMask') or 0)) == 0
    row = ((uid >> (V.get('ParticleIdShift') or 0)) & (V.get('ParticleIdMask') or 0)) - V['_ribbon_start']
    return [vert[step0 & (row == j)] for j in range(n)]


UE56_INTS = ('Offset', 'Stride', 'bLocalSpace', 'MaterialParamValidMask', 'SubImageBlendMode', 'FacingMode',
             'ParticleAlignmentMode', 'ParticleFacingMode', 'CutoutParameters', 'AccurateMotionVectors',
             'PixelCoverageEnabled')
_ue56 = {}


def ue56_layouts():
    """{name: (size in bytes, {(register, component): member})} of the UE 5.6.1 Niagara VF uniform buffers, from the
    source through tools/niagara/uelayout.py under the UE56-game profile (the one UE 5.6 game). None without the source
    or without the layout tools (gameprofile, uelayout); _ue56['why'] says which."""
    if 'L' not in _ue56:
        tools = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for d in (tools, os.path.join(tools, 'niagara')):
            if d not in sys.path:
                sys.path.insert(0, d)
        try:
            import gameprofile
            import uelayout
        except ImportError:     # a copy without tools/gameprofile.py and tools/niagara: no UE 5.6 reader
            _ue56['L'], _ue56['why'] = None, 'no layout tools'
            return None
        gameprofile.select_game('UE56-game', layouts=uelayout)
        rel = uelayout.SOURCES['NiagaraSpriteVF'][0]
        if not (uelayout.UE / rel).exists():
            _ue56['L'], _ue56['why'] = None, 'UE 5.6.1 source missing'
            return None
        uelayout.SOURCES.setdefault('NiagaraSpriteVFLoose', (rel, 'FNiagaraSpriteVFLooseParameters'))
        out = {}
        for ub in ('NiagaraSpriteVF', 'NiagaraMeshVF', 'NiagaraSpriteVFLoose', 'NiagaraRibbonVF'):
            lay = uelayout.layout(ub)
            reg, comp = max(lay)
            out[ub] = (reg * 16 + comp * 4 + 4, lay)
        _ue56['L'] = out
    return _ue56['L']


def ue56_decode(lay, raw):
    """{member: value} of one uniform buffer: ints for offsets, strides, flags and masks, floats otherwise, and each
    vector member also whole as a list ('DefaultPos': [x, y, z, w])."""
    out = {}
    for (reg, comp), name in sorted(lay.items()):
        o = (reg * 4 + comp) * 4
        if o + 4 > len(raw):
            continue
        base = name.split('.')[0].split('[')[0]
        out[name] = struct.unpack_from('<i' if any(k in base for k in UE56_INTS) else '<f', raw, o)[0]
        if '.' in name:
            out.setdefault(name.split('.')[0], []).append(out[name])
    return out


def niagara_vars_ue56(m, r):
    """A Niagara sprite/mesh draw's VF constants when its shaders carry no reflection (UE 5.6, UE56-game): the vertex-shader
    cbuffer whose size is the 5.6 FNiagaraSpriteUniformParameters (596 bytes) or FNiagaraMeshUniformParameters (548),
    decoded with that layout, and the particle buffers: the R32_FLOAT buffer SRV with an R16_FLOAT one in the next
    register (float, half), then the next R32_UINT buffer (SortedIndices). A sprite's stride and sorted-index offset
    live in a second uniform buffer, FNiagaraSpriteVFLooseParameters (24 bytes of constants; 60 bound): the small
    cbuffer whose stride covers the draw's instances and every bound attribute inside the float buffer.
    Returns (vars, attribute table, {'float', 'half', 'sorted': srv}) or None."""
    vs = (r.get('shaders') or {}).get('vs') or {}
    cbs, srvs = vs.get('cbuffers') or [], vs.get('srvs') or []
    if not cbs or not all(re.fullmatch(r'cbuffer\d+', cb.get('name') or '') for cb in cbs):
        return None                                   # reflected: niagara_vars reads it by name, or it is no VF
    data = m['tables'].get('cbdata', {})
    byreg = {s.get('register'): s for s in srvs if s.get('kind') == 'buffer'}
    fl = next((s for s in srvs if s.get('kind') == 'buffer' and s.get('view_format') == 'R32_FLOAT' and
               (byreg.get(s.get('register', -9) + 1) or {}).get('view_format') == 'R16_FLOAT'), None)
    if fl is None:
        return None
    L = ue56_layouts()
    if L is None:
        return None
    hl = byreg[fl['register'] + 1]
    so = next((s for reg, s in sorted(byreg.items()) if reg > hl['register'] and s.get('view_format') == 'R32_UINT'),
              None)
    bufs = {'float': fl, 'half': hl, 'sorted': so}
    nfl = (fl.get('size') or 0) // 4
    for ub, attrs in (('NiagaraSpriteVF', UE56_SPRITE_ATTRS), ('NiagaraMeshVF', UE56_MESH_ATTRS)):
        size, lay = L[ub]
        cb = next((c for c in cbs if c.get('size') == size and c.get('data') in data), None)
        if cb is None:
            continue
        V = ue56_decode(lay, bytes.fromhex(data[cb['data']]))
        need = max([(V.get(o, -1) & 0x7fffffff) + k for _, o, k in attrs
                    if V.get(o, -1) != -1 and V.get(o, -1) >= 0] or [0])
        if ub == 'NiagaraSpriteVF':
            n = r.get('instances') or 0
            loose = None
            for c in cbs:
                if c is cb or c.get('data') not in data or not 24 <= (c.get('size') or 0) <= 64:
                    continue
                lv = ue56_decode(L['NiagaraSpriteVFLoose'][1], bytes.fromhex(data[c['data']]))
                st = lv.get('NiagaraFloatDataStride') or 0
                if st >= max(n, 1) and st * need <= nfl:
                    loose = lv
                    break
            if loose is None:
                continue
            V.update(loose)
            V['DefaultPosition'] = (V.get('DefaultPos') or [])[:3]
        else:
            V['NiagaraFloatDataStride'] = V.get('Common.NiagaraFloatDataStride', V.get('NiagaraFloatDataStride'))
        V['_vf'] = '%s, UE 5.6 layout, cbuffer register %s matched by its size (%d bytes)' % (ub, cb.get('register'),
                                                                                           size)
        return V, attrs, bufs
    return None


def ribbon_vf_ue56(m, r):
    """(cbuffer register, InterpCount) when an unreflected draw (UE 5.6, UE56-game) binds a vertex-shader cbuffer that is a
    ribbon VF: the size of the 5.6 FNiagaraRibbonUniformParameters (232 bytes), InterpCount x OneOverInterpCount = 1
    and the vertex-id shifts and masks in order. Else None. Only a guard: no UE56-game capture had a ribbon draw
    (2026-12-06, 8923 draws), so niagara names one and does not decode it."""
    cbs = ((r.get('shaders') or {}).get('vs') or {}).get('cbuffers') or []
    if not cbs or not all(re.fullmatch(r'cbuffer\d+', cb.get('name') or '') for cb in cbs):
        return None
    L = ue56_layouts()
    if L is None:
        return None
    size, lay = L['NiagaraRibbonVF']
    at = {name: (reg * 4 + comp) * 4 for (reg, comp), name in lay.items()}
    data = m['tables'].get('cbdata', {})
    for cb in cbs:
        if cb.get('size') != size or cb.get('data') not in data:
            continue
        raw = bytes.fromhex(data[cb['data']])
        if len(raw) < size:
            continue
        count, pshift, pmask, ishift, imask, smask = (struct.unpack_from('<i', raw, at[k])[0] for k in (
            'InterpCount', 'ParticleIdShift', 'ParticleIdMask', 'InterpIdShift', 'InterpIdMask', 'SliceVertexIdMask'))
        inv = struct.unpack_from('<f', raw, at['OneOverInterpCount'])[0]
        if 1 <= count <= 64 and abs(inv * count - 1) < 1e-4 and 0 <= ishift < pshift <= 24 and pmask > 0 and                 all(x >= 0 and x & (x + 1) == 0 for x in (pmask, imask, smask)):
            return cb.get('register'), count
    return None


def niagara_data(store, m, r):
    """(cbuffer vars, {key: float32 array (particles, components)}) of a Niagara sprite/mesh/ribbon draw's particles, read
    from the particle buffers bound to its vertex shader. The data is SoA: component c of particle i is at
    buffer[(offset + c) * NiagaraFloatDataStride + i]. An offset of -1 means the attribute is not bound (the
    cbuffer's Default* value applies); one with the top bit set reads the half buffer at the same stride.
    Without reflection (UE 5.6, UE56-game) the buffers are found by layout (niagara_vars_ue56) and row i is the draw's
    instance i: particle SortedIndices[SortedIndicesOffset + i] when that offset is set, as the 5.6 VS reads it.
    Reflected (UE 5.4, UE54-game) rows are draw instances too: a sprite reads its stride, offset and buffers from
    NiagaraSpriteVFLooseParameters and its order from SortedIndices; a mesh drawn through GPUScene takes each
    instance's particle index from the GPUScene custom data (gpuscene_order), any other mesh from SortedIndices.
    V['_sorted'] says which order the rows are in; V['_unsorted'] why they stayed in particle-buffer order.
    A reflected ribbon (one draw instance) gives one row per ribbon point, in order along the ribbon (ribbon_order,
    V['_ribbon']); when that cannot be read there are no rows and V['_refused'] says why."""
    V = niagara_vars(m, r)
    attrs, order = NIAGARA_ATTRS, None
    if V is None:
        found = niagara_vars_ue56(m, r)
        if found is None:
            return None, None
        V, attrs, srv = found
        attrs = tuple((key, off[:-len('DataOffset')], k) for key, off, k in attrs)
        srvs = [dict(srv['float'], name='NiagaraParticleDataFloat'), dict(srv['half'], name='NiagaraParticleDataHalf')]
        so = V.get('SortedIndicesOffset', V.get('Common.SortedIndicesOffset', -1))
        order = sorted_order(store, srv['sorted'], so, r.get('instances') or 0)
        if order is not None:
            V['_sorted'] = 'SortedIndices from %d' % so
    else:
        srvs = ((r.get('shaders') or {}).get('vs') or {}).get('srvs') or []
        V = dict(V)                                    # never write into the digest's cached cbuffer table
        n = r.get('instances') or 0
        sorted_srv = next((s for s in srvs if s.get('name', '').endswith('_SortedIndices')), None)
        loose = reflected_cbuffer(m, r, 'NiagaraSpriteVFLooseParameters')
        if reflected_cbuffer(m, r, 'NiagaraSpriteVF') is not None and loose is not None:
            # UE 5.x sprite: stride, sorted-index offset and the particle buffers sit in the loose uniform buffer;
            # Size is two floats, Rotation one (degrees)
            V.update(loose)
            V['DefaultPosition'] = (V.get('DefaultPos') or [])[:3]
            attrs = tuple((key, off[:-len('DataOffset')], k) for key, off, k in UE56_SPRITE_ATTRS)
        ribbon, rloose = (reflected_cbuffer(m, r, 'NiagaraRibbon' + x) for x in ('VF', 'VFLooseParameters'))
        if ribbon is not None and rloose is not None:
            # UE 5.x ribbon: one draw instance; its points are the ribbon record's particles (ribbon_order)
            V = dict(ribbon, **rloose)
            V['DistanceFromStartDataOffset'] = V.get('DistanceFromStartOffset', -1)
            attrs = RIBBON_ATTRS
            order, why = ribbon_order(store, V, srvs, r)
            if order is None:
                V['_refused'] = 'ribbon not decoded: ' + why
                return V, {}
            n = len(order)
        elif 'SortedIndicesOffset' in V:
            order, why = gpuscene_order(store, r)
            if order is not None:
                V['_sorted'] = 'GPUScene instance custom data'
            elif why:
                V['_unsorted'] = 'GPUScene particle index not read (%s)' % why
            else:
                order = sorted_order(store, sorted_srv, V['SortedIndicesOffset'], n)
                if order is not None:
                    V['_sorted'] = 'SortedIndices from %d' % V['SortedIndicesOffset']
                elif V['SortedIndicesOffset'] not in (-1, 0xFFFFFFFF):
                    V['_unsorted'] = 'SortedIndicesOffset %s, SortedIndices not stored' % V['SortedIndicesOffset']

    def buffer(kind):
        s = next((x for x in srvs if x['name'].endswith('NiagaraParticleData' + kind) and x.get('hash')), None)
        p = s and os.path.join(store, 'blobs', 'buffers', s['hash'] + '.bin')
        if not p or not os.path.exists(p):
            return None
        return np.frombuffer(open(p, 'rb').read(), '<f4' if kind == 'Float' else '<f2')

    bufs = {False: buffer('Float'), True: buffer('Half')}
    stride = V.get('NiagaraFloatDataStride') or 0
    n = len(order) if '_ribbon' in V else r.get('instances') or 0
    if order is not None and stride and order.max() >= stride:
        if '_ribbon' in V:                             # no instance order to fall back to
            V['_refused'] = 'ribbon not decoded: %s gave particle %d, past the buffer stride %d' % (
                V.pop('_ribbon'), order.max(), stride)
            return V, {}
        V['_unsorted'] = '%s gave particle %d, past the buffer stride %d' % (V.pop('_sorted'), order.max(), stride)
        order = None
    out = {}
    for key, stem, k in attrs:
        off = V.get(stem + 'DataOffset')
        if off is None or off == -1:
            continue
        half = off < 0
        src = bufs[half]
        off &= 0x7fffffff
        if src is None or stride <= 0 or n <= 0:
            continue
        cols = np.arange(n)[None, :] if order is None else order[None, :]
        idx = (off + np.arange(k))[:, None] * stride + cols
        if idx.max() < src.size:
            out[key] = src[idx].T.astype(np.float32)
    if out:                                            # reflected (UE54-game) emitters replay as fills too
        junk = fill_pattern(bufs[False])
        if not junk and out:           # the part the draw reads can be a fill where the rest of the buffer is not
            junk = fill_pattern(np.concatenate([v.ravel() for v in out.values()]))
            junk = junk and 'in the values this draw reads, ' + junk
        if junk:
            V['_junk'] = junk
    return V, out


def fill_pattern(buf):
    """A description when a float particle buffer holds a fill pattern instead of particles, else None. UE56-game and UE54-game
    replays hand some GPU emitters such buffers, and post-VS reads them too: 0.34677 or 0.40010 in every float, 48
    values 0.0605 + 0.1 k in 9216 floats (NormalizedAge 8.56), 14 values on a 1/7 step in 4096 (UE56-game); 103 values
    0.01295 + 0.02 k, 436 values 0.00069 + 0.005 k (UE54-game). Flagged: 64 or more floats that hold one value, or values
    all on one step s from an offset c that is not a multiple of s, with s >= 0.05, or s >= 0.0002 when at least 8
    distinct values sit on it (2 or 3 values fit any fine step: UE56-game CPU draws did). Values that are multiples of
    their step (round numbers, integers) are taken as real data. Values closer than 0.00005 count as one: a wider
    merge read an UE54-game mesh fill, 0.000315 + 0.0005 k, as 'one value (0.072815)'."""
    if buf is None or buf.size < 64 or not np.all(np.isfinite(buf)):
        return None
    v = np.unique(buf.astype(np.float64))
    if v.size > 4096:
        return None
    group = np.concatenate([[0], np.cumsum(np.diff(v) > 5e-5)])   # float32 noise must not split one lattice value
    u = np.array([v[group == g].mean() for g in range(int(group[-1]) + 1)])
    if u.size == 1:
        return 'one value (%.6g) throughout' % u[0]
    step = float(np.min(np.diff(u)))
    if step < 0.0002 or (step < 0.05 and u.size < 8):   # a few values fit any fine step
        return None
    k = np.round((u - u[0]) / step)
    step = float(np.sum((u - u[0]) * k) / np.sum(k * k))   # the smallest gap carries float32 noise: fit the step
    k = np.round((u - u[0]) / step)
    c = float(np.mod(u[0], step))
    if np.max(np.abs(u - u[0] - k * step)) > 0.02 * step or min(c, step - c) < 0.01 * step:
        return None
    return '%d distinct values in %d floats, every one %.4g + %.4g k (%.4g..%.4g)' % (u.size, buf.size, c, step,
                                                                                   u[0], u[-1])


def quat_degrees(a, b):
    """Angle in degrees between two arrays of unit quaternions (particles, 4)."""
    return np.degrees(2 * np.arccos(np.clip(np.abs(np.sum(a * b, axis=1)), 0, 1)))


def niagara(args):
    m = load(args.store, args.capture)
    r = find_row(m, args.eid, args.capture)
    V, a = niagara_data(args.store, m, r)
    if V is None:
        cbs = ((r.get('shaders') or {}).get('vs') or {}).get('cbuffers') or []
        if cbs and all(re.fullmatch(r'cbuffer\d+', cb.get('name') or '') for cb in cbs) and ue56_layouts() is None:
            sys.exit('eid %d: no shader reflection, and the UE 5.6.1 source that gives the Niagara VF layout is not '
                     'there (out/ue-src-5.6.1, gameprofile UE56-game)' % args.eid)
        rib = ribbon_vf_ue56(m, r)
        if rib:
            sys.exit('eid %d: a UE 5.6 Niagara ribbon (cbuffer register %s, InterpCount %d) without shader reflection: '
                     'not decoded, no capture had one to build the reader against until this one' % ((args.eid,) + rib))
        sys.exit('eid %d: no Niagara vertex-factory constant buffer (not a Niagara sprite, mesh or ribbon draw)'
                 % args.eid)
    if V.get('_refused'):
        sys.exit('eid %d: %s' % (args.eid, V['_refused']))
    if not a:
        sys.exit('eid %d: particle data not stored, or no attribute is bound' % args.eid)
    n = next(iter(a.values())).shape[0]
    dt = V.get('DeltaSeconds') or 0
    print('%s eid %d: %d particle(s), stride %s, %s space, DeltaSeconds %.4f, DefaultPosition %s' % (
        args.capture, args.eid, n, V.get('NiagaraFloatDataStride'), 'local' if V.get('bLocalSpace') else 'world',
        dt, ' '.join('%.6g' % x for x in V.get('DefaultPosition') or [])))
    if '_vf' in V:
        print('no shader reflection: %s; rows in draw-instance order%s' % (
            V['_vf'], ' (%s)' % V['_sorted'] if V.get('_sorted') else ''))
    elif V.get('_ribbon'):
        print('ribbon: one row per ribbon point, in order along the ribbon (%s); the VS draws %s sub-segment(s) '
              'between neighbours' % (V['_ribbon'], V.get('InterpCount')))
    elif V.get('_sorted'):
        print('rows in draw-instance order (%s)' % V['_sorted'])
    elif V.get('_unsorted'):
        print('NOTE: rows in particle-buffer order, which may not be the draw\'s instance order: %s' % V['_unsorted'])
    if '_junk' in V:
        print('WARNING: the float particle buffer is a fill pattern, %s: this replay did not keep the emitter '
              'particle data (post-VS reads the same); measure this draw from another capture' % V['_junk'])
    if 'age' in a and '_junk' not in V:
        out_ = int(np.sum((a['age'][:, 0] < 0) | (a['age'][:, 0] > 1.0001)))
        if out_:
            print('NOTE: NormalizedAge is outside 0..1 for %d of %d particle(s): the renderer may bind another attribute '
                  'to it, or the replay kept no data for this emitter; check against post-VS or footage before dating '
                  'by it' % (out_, n))
    tile = V.get('SystemLWCTile')
    if isinstance(tile, list) and any(tile[:3]) and not V.get('bLocalSpace'):
        print('NOTE: SystemLWCTile %s: a world-space emitter in a large-world tile, so the world position is the '
              'position here + tile x 2097152 (UE_LWC_RENDER_TILE_SIZE); positions are printed as stored'
              % ' '.join('%g' % x for x in tile[:3]))
    blend = V.get('PixelCoverageColorBlend')
    if V.get('PixelCoverageEnabled') and blend and any(blend):
        print('NOTE: PixelCoverage is on (colour blend %s): the VS draws a sprite under 2 px enlarged to 2 px, and under '
              '1 px with those colour channels x coverage^2, so its drawn colour is below the colour column (the drawn '
              'one is post-VS TEXCOORD0 on UE54-game and UE56-game) and its --screen size is the enlarged quad'
              % ' '.join('%g' % x for x in blend[:4]))
    print('bound: ' + ', '.join(a))
    spin = None
    if dt and 'rotation' in a and 'prev_rotation' in a:
        spin = (quat_degrees(a['rotation'], a['prev_rotation']) if a['rotation'].shape[1] == 4 else
                np.abs(a['rotation'][:, 0] - a['prev_rotation'][:, 0])) / dt   # a UE 5.6 sprite: degrees
    box = None
    if args.screen:
        pv, _, f = postvs_data(args.store, m, r)
        verts = ribbon_point_vertices(args.store, V, r, pv, n) if '_ribbon' in V and f is not None else None
        if verts is not None:
            px, py, _ = screen_of(f[0, :, 0:4], r['viewport'])
            box = []
            for vv in verts:                           # a cross-section with a vertex behind the camera has no box
                ok = vv.size >= 2 and vv.max() < f.shape[1] and bool(np.all(f[0, vv, 3] > 0))
                box.append((float(np.ptp(px[vv])), float(np.ptp(py[vv]))) if ok else None)
            print("--screen: a ribbon point's box is that of its cross-section vertices (%s per point); a flat "
                  "ribbon's drawn width is hypot(w, h)" % '/'.join(str(k) for k in sorted({len(vv) for vv in verts})))
        elif f is None or f.shape[0] != n:
            print('--screen: no post-VS data with one entry per particle for this draw')
        else:
            px, py, _ = screen_of(f[..., 0:4], r['viewport'])
            box = []
            for i in range(n):
                ok = f[i, :, 3] > 0
                box.append((float(px[i][ok].max() - px[i][ok].min()), float(py[i][ok].max() - py[i][ok].min()))
                           if ok.any() else None)
    extra = None
    if args.attr:
        if args.attr not in a:
            sys.exit('attribute %s not bound (have %s)' % (args.attr, ', '.join(a)))
        extra = a[args.attr]

    size_key = next((k for k in ('scale', 'size', 'width') if k in a), None)   # mesh, sprite, ribbon

    def v3(key, i):
        return ' '.join('%8.2f' % x for x in a[key][i]) if key in a else ''
    print('  %3s %5s %-26s %7s %-26s %-17s %8s %-23s%s%s' % (
        '#', 'age', 'position', 'speed', 'velocity', 'scale', 'spin/s', 'colour',
        '  screen w x h' if box else '', '  ' + args.attr if extra is not None else ''))
    for i in range(min(n, args.limit)):
        print('  %3d %5s %-26s %7s %-26s %-17s %8s %-23s%s%s' % (
            i, '%.3f' % a['age'][i, 0] if 'age' in a else '', v3('position', i),
            '%7.2f' % float(np.linalg.norm(a['velocity'][i])) if 'velocity' in a else '', v3('velocity', i),
            ' '.join('%5.2f' % x for x in a[size_key][i]) if size_key else '',
            '%.1f' % spin[i] if spin is not None else '',
            ' '.join('%5.2f' % x for x in a['color'][i]) if 'color' in a else '',
            ('  %5.1f x %5.1f' % box[i] if box[i] else '  behind camera') if box else '',
            '  ' + ' '.join('%.4g' % x for x in extra[i]) if extra is not None else ''))
    if n > args.limit:
        print('  ... %d more (--limit, or --csv for all)' % (n - args.limit))
    if args.csv:
        with open(args.csv, 'w', newline='') as fh:
            wr = csv.writer(fh)
            keys = list(a)
            wr.writerow(['index'] + ['%s_%d' % (k, c) for k in keys for c in range(a[k].shape[1])] +
                        (['spin_deg_per_s'] if spin is not None else []) +
                        (['screen_w_px', 'screen_h_px'] if box else []))
            for i in range(n):
                wr.writerow([i] + [float(x) for k in keys for x in a[k][i]] +
                            ([float(spin[i])] if spin is not None else []) +
                            ((list(box[i]) if box[i] else ['', '']) if box else []))
        print('wrote %s' % args.csv)


def dynamic(args):
    m = load(args.store, args.capture)
    dyn = m.get('dynamic')
    if dyn is None:
        sys.exit('%s: v1 digest, no dynamic snapshots' % args.capture)
    print('%-34s %-6s %-26s %-22s %-14s %6s %6s %5s  %s' % ('hash', 'id', 'name', 'format', 'size', 'first',
                                                           'written', 'kept', 'file'))
    for h, d in sorted(dyn.items(), key=lambda kv: kv[1]['first_eid']):
        f = find_dynamic(args.store, h)
        print('%-34s %-6s %-26s %-22s %-14s %6d %6s %5d  %s%s' % (
            h, d['id'], d['name'][:26], d['format'], 'x'.join(str(v) for v in d['size']), d['first_eid'],
            d['written_at'], d['kept_readers'], os.path.basename(f[0]) if f else 'missing',
            '  texel %s' % d['texel'] if d.get('texel') else ''))
    nodata = {}
    for r in m['draws']:
        for sh in r.get('shaders', {}).values():
            for sv in sh.get('srvs', []):
                if sv.get('dynamic') and sv.get('snapshot'):
                    nodata.setdefault((sv['id'], sv['snapshot']), []).append(r['eid'])
    for (k, why), es in sorted(nodata.items()):
        print('not stored: %s (%s) at %d draws, first eid %d' % (k, why, len(es), es[0]))


def exposure(args):
    m = load(args.store, args.capture)
    if 'tiny' not in m:
        sys.exit('%s: v1 digest, no tiny-target values' % args.capture)
    print('targets of at most 16 texels the frame uses (UE eye adaptation is a 1x1 float target; its x is the '
          'exposure multiplier in UE 4.25+):')
    for k, t in sorted(m['tiny'].items(), key=lambda kv: (kv[1]['writes'] or [kv[1].get('first_read')])[0]['eid']):
        flt = 'FLOAT' in t['format']
        if args.float_only and not flt:
            continue
        print('  %s %s %s %s  writes %d%s  read by kept draws: %s' % (
            k, t['name'], t['format'], 'x'.join(str(v) for v in t['size']), t.get('writes_total', len(t['writes'])),
            '' if len(t['writes']) == t.get('writes_total', len(t['writes'])) else ' (first/last 32 kept)',
            ', '.join(str(e) for e in t['kept_readers'][:10]) or 'none'))
        for wr in t['writes']:
            print('     after eid %6d: %s' % (wr['eid'], wr.get('values', wr.get('values_error'))))
        if 'first_read' in t:
            print('     not written this frame; at its first use (eid %d): %s' % (
                t['first_read']['eid'], t['first_read'].get('values', t['first_read'].get('values_error'))))
    for h, d in m.get('dynamic', {}).items():
        if d.get('texel'):
            print('  read by kept draws: %s %s %s = %s (first eid %d, written at %s)' % (
                d['id'], d['name'], d['format'], d['texel'], d['first_eid'], d['written_at']))


def view_buffer(m, min_len=1024):
    """(eid, bytes) of the first kept draw's UE View uniform buffer: the constant buffer of at least min_len bytes whose
    3x3 at byte 192 (ViewToTranslatedWorld) is a rotation. (None, None) when no kept draw binds one.
    min_len: the View buffer is kilobytes long; a 256-byte buffer with a rotation at byte 192 also binds in OT2 captures
    (four captures of one skill and one of another: eids 1712 / 960) and was taken before 2026-11-17, losing their clock and camera."""
    data = m['tables']['cbdata']
    for r in m['draws']:
        if not r.get('keep'):
            continue
        for st in ('vs', 'ps'):
            for cb in (r.get('shaders', {}).get(st) or {}).get('cbuffers') or []:
                if not cb.get('data'):
                    continue
                raw = bytes.fromhex(data[cb['data']])
                if len(raw) < max(256, min_len):
                    continue
                f = struct.unpack_from('<16f', raw, 192)
                R = [f[0:3], f[4:7], f[8:11]]
                dots = [sum(a * b for a, b in zip(R[i], R[j])) for i in range(3) for j in range(3)]
                if all(abs(d - (1 if k % 4 == 0 else 0)) < 1e-3 for k, d in enumerate(dots)):
                    return r['eid'], raw
    return None, None


def view_camera(m):
    """The camera of a UE 4.2x capture: (eid, R, sx, sy, jitter) from the first draw binding a View buffer (512+ bytes,
    TranslatedWorldToView a rotation at byte 192, ViewToClip a perspective at byte 448: row 30 = (jx, jy, 0, 1)).
    R's rows are the view's right, up and forward axes in UE world (Z up); sx, sy the projection's x / y scale.
    None when no draw binds one."""
    data = m['tables']['cbdata']
    for r in m['draws']:
        for st in ('vs', 'ps'):
            for cb in (r.get('shaders', {}).get(st) or {}).get('cbuffers') or []:
                if not cb.get('data') or cb['data'] not in data:
                    continue
                raw = bytes.fromhex(data[cb['data']])
                if len(raw) < 512:
                    continue
                M = np.array([struct.unpack_from('<3f', raw, 192 + 16 * i) for i in range(3)], np.float64)
                P = np.array([struct.unpack_from('<4f', raw, 448 + 16 * i) for i in range(4)], np.float64)
                if not np.allclose(M @ M.T, np.eye(3), atol=1e-3) or P[0, 0] <= 0 or P[1, 1] <= 0 or abs(P[2, 3] - 1) > 1e-4 \
                        or abs(P[2, 2]) > 1e-4:
                    continue
                return r['eid'], M.T, float(P[0, 0]), float(P[1, 1]), (float(P[2, 0]), float(P[2, 1]))
    return None


def camera_relative(clip, cam):
    """Post-VS clip positions (n, 4) -> camera-relative UE world positions (n, 3), for a perspective with infinite
    reversed Z (UE 4.2x): view = ((x - w jx) / sx, (y - w jy) / sy, w)."""
    _, R, sx, sy, (jx, jy) = cam
    c = np.asarray(clip, np.float64)
    w = c[:, 3]
    return np.stack([(c[:, 0] - w * jx) / sx, (c[:, 1] - w * jy) / sy, w], 1) @ R


def seen_from(X):
    """One instance's camera-relative world vertices -> the angle the camera sees its centre from (degrees above the
    horizontal through the centre: the view tilt of a flat thing lying there), distance, flat-fit lean from level
    (degrees) and outer radius in that plane."""
    c = X.mean(0)
    n = np.linalg.svd(X - c)[2][2]
    n = -n if n[2] < 0 else n
    d = X - c
    return {'angle': float(np.degrees(np.arcsin(-c[2] / np.linalg.norm(c)))), 'distance': float(np.linalg.norm(c)),
            'lean': float(np.degrees(np.arccos(min(1.0, n[2])))),
            'radius': float(np.linalg.norm(d - np.outer(d @ n, n), axis=1).max())}


def camera(args):
    """The game camera of each capture (pitch, vertical field) and, with --indices / --eid, the angle it sees each
    instance of those draws from: for an effect's flat ground mesh (a ring lying level), that angle is the view tilt
    an Effekseer port needs (OT2 builds: --view-pitch -<angle>; our battle view sees the root's ground edge-on)."""
    want = {int(x) for x in (args.indices or '').split(',') if x}
    eids = set(args.eid or [])
    angles = []
    for cid, m in sorted(manifests(args.store, set(args.capture) if args.capture else None), key=lambda kv: natural(kv[0])):
        cam = view_camera(m)
        if cam is None:
            print('%s: no draw binds a UE View buffer' % cid)
            continue
        fw = cam[1][2]
        print('%-36s pitch %6.2f deg %s  vertical field %5.2f deg  (View buffer of eid %d)' % (
            cid, abs(np.degrees(np.arcsin(fw[2]))), 'down' if fw[2] <= 0 else 'up', 2 * np.degrees(np.arctan(1 / cam[3])), cam[0]))
        if not want and not eids:
            continue
        for r in m['draws']:
            if r.get('kind') != 'draw' or not r.get('postvs') or not (r.get('indices') in want or r['eid'] in eids):
                continue
            pv, lay, f = postvs_data(args.store, m, r)
            if f is None:
                continue
            for i in range(f.shape[0]):
                clip = f[i, :, :4]
                clip = clip[clip[:, 3] > 0]
                if len(clip) < 3:
                    continue
                s = seen_from(camera_relative(clip, cam))
                angles.append(s['angle'])
                print('    eid %6d inst %3d  seen from %6.2f deg  lean %5.2f  radius %8.1f  distance %8.1f' % (
                    r['eid'], i, s['angle'], s['lean'], s['radius'], s['distance']))
    if angles:
        a = float(np.median(angles))
        print('median over %d instance(s): seen from %.2f deg -> --view-pitch %.0f (only for flat, level ground meshes: '
              'check the lean column)' % (len(angles), a, -a))


def natural(s):
    return [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', s)]


def clock(args):
    """A capture is one frame and its frame number does not convert to time (85, 67 and 115 'fps' within one BD2 cast);
    View.GameTime does. Differences between captures of one cast match particle-age differences to about 1 ms."""
    views = []
    for cid, m in sorted(manifests(args.store, set(args.capture) if args.capture else None), key=lambda kv: natural(kv[0])):
        eid, raw = view_buffer(m)
        if raw is None:
            print('%s: no kept draw binds a View buffer' % cid)
        else:
            views.append((cid, eid, raw))
    if args.find:
        n = min(len(v[2]) for v in views) // 4 if views else 0
        print('byte offsets whose float rises through the captures in name order (a clock is one of them):')
        for i in range(n):
            vals = [struct.unpack_from('<f', v[2], i * 4)[0] for v in views]
            if len(vals) > 1 and vals[0] > .01 and all(0 < b - a < 1e6 for a, b in zip(vals, vals[1:])):
                print('  %5d  %s' % (i * 4, '  '.join('%.4f' % x for x in vals)))
        return
    rows = sorted(({'capture': c, 'eid': e, 'clock': struct.unpack_from('<f', raw, args.offset)[0]} for c, e, raw in views
                   if len(raw) >= args.offset + 4), key=lambda r: r['clock'])
    # Another engine's View keeps its GameTime elsewhere: TS (UE 4.27) at the BD2 default read 0.0123 for three
    # captures and put eight in one cast, with no error (2026-12-05). A game clock in battle is seconds into the level
    # and differs in every captured frame. A few equal pairs are copies of one capture (one skill's sphere_r5 / r6: same
    # size, time and draws), warned; equal values for half the pairs or more mean the offset is not a clock.
    bad = [r['capture'] for r in rows if not math.isfinite(r['clock']) or r['clock'] <= 1.0]
    same = [(a['capture'], b['capture']) for a, b in zip(rows, rows[1:]) if abs(b['clock'] - a['clock']) < 1e-5]
    if same and not bad and 2 * len(same) < len(rows) - 1:
        print('WARNING: %s read the same game time: the same frame captured or digested twice?' %
              ', '.join('%s = %s' % p for p in same), file=sys.stderr)
    elif bad or same:
        why = []
        if bad:
            why.append('%d capture(s) read 1 s or less or not a number (%s)' % (len(bad), ', '.join(bad[:4])))
        if same:
            why.append('%d pair(s) of captures read the same value (%s)' % (len(same), ', '.join('%s = %s' % p for p in same[:3])))
        sys.exit('NOT A CLOCK at offset %d: %s. The View buffer keeps GameTime at another byte in this engine: run '
                 'clock --find, or pass --offset (BD2 2136, OT2 2232, TS 2280).' % (args.offset, '; '.join(why)))
    cast = 0
    for i, r in enumerate(rows):
        r['step'] = None if i == 0 else r['clock'] - rows[i - 1]['clock']
        cast += i == 0 or r['step'] > args.cast_gap
        r['cast'] = cast
    if args.json:
        print(json.dumps(rows, indent=1))
        return
    print('%-36s %6s %12s %10s %5s   (offset %d; a new cast after a step over %g s)' % (
        'capture', 'eid', 'clock', 'step', 'cast', args.offset, args.cast_gap))
    for r in rows:
        print('%-36s %6d %12.4f %10s %5d' % (r['capture'], r['eid'], r['clock'], '' if r['step'] is None else '%+.4f' % r['step'], r['cast']))


def gpu(args):
    m = load(args.store, args.capture)
    g = m.get('gpu')
    if not g:
        sys.exit('%s: no GPU timing (v1 digest or --no-counters)' % args.capture)
    print(json.dumps(g))
    rows = [r for r in m['draws'] if 'gpu_us' in r and (r.get('keep') or not args.kept)]
    rows.sort(key=lambda r: -r['gpu_us'])
    for r in rows[:args.top]:
        bs = (r.get('blend_summary') or [{}])[0]
        print('  %6d %-8s %9.2f us  %-9s kept %-14s idx %s inst %s' % (
            r['eid'], r['kind'], r['gpu_us'], bs.get('kind', '-'), ','.join(r.get('keep') or []) or '-',
            r.get('indices', ''), r.get('instances', '')))
    print('%d events; total %.1f us (%s)' % (len(rows), sum(r['gpu_us'] for r in rows),
                                            'kept draws' if args.kept else 'all events'))


def shader(args):
    base = os.path.join(args.store, 'blobs', 'shaders')
    hits = sorted(glob.glob(os.path.join(base, args.checksum.lower() + '*')))
    for h in hits:
        print(h)
    if not hits:
        for cid, m in manifests(args.store):
            if any(k.startswith(args.checksum.lower()) for k in m['shaders']):
                print('%s: seen in %s, not stored (no kept draw used it)' % (args.checksum, cid))


def stats(args):
    store = args.store
    print('store %s' % store)
    for kind in ('textures', 'meshes', 'buffers', 'shaders', 'postvs', 'dynamic'):
        d = os.path.join(store, 'blobs', kind)
        files = os.listdir(d) if os.path.isdir(d) else []
        print('  blobs/%-9s %5d files %10s' % (kind, len(files), mb(dir_size(d))))
    caps = list(manifests(store))
    total_cap = sum(m['capture_bytes'] for _, m in caps)
    print('  captures/        %5d dirs  %10s' % (len(caps), mb(dir_size(os.path.join(store, 'captures')))))
    print('  whole store      %10s   vs %d .rdc %s' % (mb(dir_size(store)), len(caps), mb(total_cap)))
    for kind in ('textures', 'meshes', 'buffers', 'shaders', 'postvs', 'dynamic'):
        users = {}
        for cid, m in caps:
            for h in m['blobs'].get(kind, []):
                users.setdefault(h, set()).add(cid)
        shared = sum(1 for v in users.values() if len(v) > 1)
        in_all = sum(1 for v in users.values() if len(v) == len(caps))
        print('  %-9s %5d distinct, %5d in 2+ captures, %5d in all %d' % (kind, len(users), shared, in_all, len(caps)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sources = ap.add_mutually_exclusive_group()
    sources.add_argument('--store', default=DEFAULT_STORE)
    sources.add_argument('--db')
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('digest')
    p.add_argument('paths', nargs='+')
    p.add_argument('--all', action='store_true', help='store blobs for every draw, not only kept ones')
    p.add_argument('--all-resources', action='store_true',
                   help='store the resources (shaders, textures, buffers, meshes, render targets read) of every draw; '
                        'contributions, post-VS output and pass targets stay with the kept draws')
    p.add_argument('--buffer-cap', type=int, default=64, help='MB: larger buffer SRVs are hashed only (default 64)')
    p.add_argument('--dedup', action='store_true',
                   help='after digesting, hard-link per-capture files whose bytes equal a blob or another file (lossless)')
    p.add_argument('--compress', action='store_true',
                   help='after digesting, compress the store with Windows LZX file compression (lossless, transparent)')
    p.add_argument('--ps-list', help='pixel-shader checksums to keep (text file or UE ShaderIndex.csv)')
    p.add_argument('--marker-re', help='marker-path regex for kept draws (default: effect/particle/... names)')
    p.add_argument('--id')
    p.add_argument('--force', action='store_true')
    p.add_argument('--final-only', action='store_true',
                   help="redo only final.png (the presented swap buffer) and the manifest's 'final' of digested captures")
    p.add_argument('--renderdoc', default=DEFAULT_RD)
    p.add_argument('--timeout', type=int, default=7200)
    p.add_argument('--contrib', choices=('depth', 'all', 'off'), default='depth',
                   help="kept draws whose own change to their colour targets is saved: 'depth' (default) those with a "
                        "depth target (scene passes, not UI/post), 'all', or 'off'")
    p.add_argument('--contrib-dtype', choices=('half', 'float'), default='half',
                   help='EXR channel type of a contribution (after - before); half is the default')
    p.add_argument('--contrib-threshold', type=float, default=0.0,
                   help='shrink each contribution box to pixels whose largest |change| exceeds this (default 0: '
                        'every pixel whose bits changed)')
    p.add_argument('--keep-raw', action='store_true', help='keep contrib/*.raw (before+after crops) after conversion')
    p.add_argument('--postvs', choices=('depth', 'all', 'off'), default='depth',
                   help="kept draws whose post-VS/GS output is stored: 'depth' (default, as --contrib), 'all' or 'off'")
    p.add_argument('--postvs-cap', type=int, default=32, help='MB of post-VS data kept per draw (default 32)')
    p.add_argument('--no-dynamic', action='store_true', help='skip snapshots of render targets/UAVs kept draws read')
    p.add_argument('--dynamic-cap', type=int, default=64, help='MB: larger dynamic textures are hashed only')
    p.add_argument('--no-counters', action='store_true', help='skip per-event GPU durations')
    p.add_argument('--rehash', action='store_true',
                   help='hash a texture SRV at every use, not only its first, and store each new version (slower)')
    p.set_defaults(fn=digest)
    p = sub.add_parser('captures')
    p.set_defaults(fn=captures)
    p = sub.add_parser('draws')
    p.add_argument('-c', '--capture', action='append')
    p.add_argument('--shader')
    p.add_argument('--texture')
    p.add_argument('--marker')
    p.add_argument('--kept', action='store_true')
    p.add_argument('--blend')
    p.add_argument('--target')
    p.set_defaults(fn=draws)
    p = sub.add_parser('draw')
    p.add_argument('capture')
    p.add_argument('eid', type=int)
    p.add_argument('--json', action='store_true')
    p.add_argument('--cbuffers', action='store_true', help='print constant buffers as rows')
    p.add_argument('--max-cb', type=int, default=4096, help='largest cbuffer printed by --cbuffers')
    p.set_defaults(fn=draw)
    p = sub.add_parser('cbuffer')
    p.add_argument('capture')
    p.add_argument('key')
    p.set_defaults(fn=cbuffer)
    p = sub.add_parser('texture')
    p.add_argument('hash')
    p.add_argument('--png')
    p.add_argument('--mip', type=int, default=0)
    p.add_argument('--slice', type=int, default=0)
    p.add_argument('--scale', type=float, default=1.0, help='multiplier before clamping float formats')
    p.add_argument('--channel', help='dynamic EXR snapshots: one channel (e.g. S for stencil)')
    p.add_argument('--via-renderdoc', action='store_true',
                   help="decode with RenderDoc (opens the DDS, not the .rdc): matches PNGs saved from captures; "
                        "Pillow's BC1/BC4 decode can differ by a few levels")
    p.add_argument('--renderdoc', default=DEFAULT_RD)
    p.set_defaults(fn=texture)
    p = sub.add_parser('shader')
    p.add_argument('checksum')
    p.set_defaults(fn=shader)
    p = sub.add_parser('contrib')
    p.add_argument('capture')
    p.add_argument('eid', type=int)
    p.add_argument('--slot', type=int)
    p.add_argument('--png')
    p.add_argument('--scale', type=float, default=1.0)
    p.add_argument('--abs', action='store_true', help='|after - before| (shows darkening draws)')
    p.add_argument('--full', action='store_true', help='place the box on a black image of the whole target')
    p.set_defaults(fn=contrib)
    p = sub.add_parser('postvs')
    p.add_argument('capture')
    p.add_argument('eid', type=int)
    p.add_argument('--gs', action='store_true', help='geometry-shader output instead of VS output')
    p.add_argument('--csv')
    p.add_argument('--attr', help='also print this output attribute (e.g. TEXCOORD1) of each group\'s first vertex')
    p.add_argument('--group', type=int, help='vertices per particle when the draw is not instanced (e.g. 4 or 6)')
    p.add_argument('--per-instance', action='store_true',
                   help='one row per instance even when an instance holds several quads (a GPU sprite tile)')
    p.add_argument('--limit', type=int, default=40)
    p.set_defaults(fn=postvs)
    p = sub.add_parser('niagara')
    p.add_argument('capture')
    p.add_argument('eid', type=int)
    p.add_argument('--screen', action='store_true',
                   help="join each particle's post-VS screen box (a ribbon point's: its cross-section)")
    p.add_argument('--attr', help='also print this attribute (e.g. dyn1, random, subimage)')
    p.add_argument('--csv')
    p.add_argument('--limit', type=int, default=40)
    p.set_defaults(fn=niagara)
    p = sub.add_parser('dynamic')
    p.add_argument('capture')
    p.set_defaults(fn=dynamic)
    p = sub.add_parser('exposure')
    p.add_argument('capture')
    p.add_argument('--float-only', action='store_true')
    p.set_defaults(fn=exposure)
    p = sub.add_parser('clock', help='game clock of each capture, from its UE View buffer')
    p.add_argument('-c', '--capture', action='append', help='only these capture ids (repeatable; default all)')
    p.add_argument('--offset', type=int, default=2136, help='byte offset of the clock (default 2136: UE 4.23, BD2; OT2 2232, TS 2280; --find for another engine)')
    p.add_argument('--cast-gap', type=float, default=3.0, help='a step over this many seconds starts a new cast (default 3)')
    p.add_argument('--find', action='store_true', help='list the offsets that rise through the captures')
    p.add_argument('--json', action='store_true')
    p.set_defaults(fn=clock)
    p = sub.add_parser('camera', help='game camera pitch and field, and the angle it sees draws from')
    p.add_argument('-c', '--capture', action='append', help='only these capture ids (repeatable; default all)')
    p.add_argument('--indices', help='draws with these index counts, comma list (OT2 rings: Ring_B 1008, Ring_A 768, Circle_B 432)')
    p.add_argument('--eid', type=int, action='append', help='this draw (repeatable)')
    p.set_defaults(fn=camera)
    p = sub.add_parser('gpu')
    p.add_argument('capture')
    p.add_argument('--top', type=int, default=30)
    p.add_argument('--kept', action='store_true')
    p.set_defaults(fn=gpu)
    p = sub.add_parser('stats')
    p.set_defaults(fn=stats)
    import digestlib
    p = sub.add_parser('index')
    p.add_argument('--root', action='append', nargs='+', required=True)
    p.add_argument('--db', dest='index_db')
    p.add_argument('--rebuild', action='store_true')
    p = sub.add_parser('where')
    p.add_argument('prefix')
    # Also accept source options after the command, without overriding global options.
    for command, parser in sub.choices.items():
        group = parser.add_mutually_exclusive_group()
        group.add_argument('--store', default=argparse.SUPPRESS)
        if command != 'index':
            group.add_argument('--db', default=argparse.SUPPRESS)
    a = ap.parse_args()
    if any(v.split('=')[0] == '--store' for v in sys.argv[1:]) and any(
            v.split('=')[0] == '--db' for v in sys.argv[1:]):
        ap.error('--store and --db are mutually exclusive')
    try:
        if a.cmd == 'index':
            result = digestlib.build_index([r for roots in a.root for r in roots],
                                           a.index_db or a.db or digestlib.DEFAULT_DB, a.rebuild)
            print('captures added {added} / updated {updated} / removed {removed} / skipped {skipped}; '
                  '{seconds:.6f} s'.format(**result))
            return
        if a.cmd == 'where':
            if not a.db:
                ap.error('where requires --db')
            with digestlib.open(a.db) as d:
                for row in d.where(a.prefix):
                    print(json.dumps(row, sort_keys=True))
            return
        if a.db:
            if a.cmd == 'digest':
                ap.error('digest requires --store, not --db')
            with digestlib.open(a.db) as d:
                d.check_duplicates()
                if a.cmd == 'draws':
                    return draws(a)
                if a.cmd in ('draw', 'cbuffer', 'contrib', 'postvs', 'dynamic', 'exposure', 'gpu'):
                    a.store = d.resolve(a.capture)['store']
                    return a.fn(a)
                stores = [r[0] for r in d.con.execute('SELECT path FROM stores ORDER BY path')]
                if a.cmd == 'texture':
                    a.store = str(Path(d.texture_path(a.hash)).parents[2])
                    return a.fn(a)
                for store in stores:
                    a.store = store
                    a.fn(a)
                return
        sys.exit(a.fn(a) or 0)
    except (ValueError, sqlite3.Error) as ex:
        ap.exit(1, str(ex) + '\n')


if __name__ == '__main__':
    main()
