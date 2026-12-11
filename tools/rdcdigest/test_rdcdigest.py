"""Tests for tools/rdcdigest (no RenderDoc needed): DDS parsing and decoding, EXR round trip, cbuffer rows; v2:
changed box and crop, RenderDoc format names, contribution and dynamic-snapshot conversion, post-VS screen maths.
usage: python tools/rdcdigest/test_rdcdigest.py --work <folder>"""
import argparse
import contextlib
import io
import json
import os
import re
import shutil
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ddsio  # noqa: E402
import rawdiff  # noqa: E402
import rdcdigest  # noqa: E402

FAILS = []


def check(name, cond, detail=''):
    print('%s %s %s' % ('ok  ' if cond else 'FAIL', name, detail))
    if not cond:
        FAILS.append(name)


def dds_dx10(fmt, w, h, mips, payload, arr=1, cube=False):
    hdr = bytearray(148)
    hdr[:4] = b'DDS '
    struct.pack_into('<7I', hdr, 4, 124, 0x1 | 0x2 | 0x4 | 0x1000 | (0x20000 if mips > 1 else 0), h, w, 0, 0, mips)
    struct.pack_into('<II4s', hdr, 76, 32, 0x4, b'DX10')
    struct.pack_into('<I', hdr, 112, 0x200 | 0xFC00 if cube else 0)
    struct.pack_into('<5I', hdr, 128, fmt, 3, 0x4 if cube else 0, arr, 0)
    return bytes(hdr) + payload


def dds_fourcc(cc, w, h, mips, payload):
    hdr = bytearray(128)
    hdr[:4] = b'DDS '
    struct.pack_into('<7I', hdr, 4, 124, 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000, h, w, 0, 0, mips)
    struct.pack_into('<II4s', hdr, 76, 32, 0x4, cc)
    return bytes(hdr) + payload


def ue56_cb(lay, size, values):
    """Bytes of a UE 5.6 uniform buffer of `size` bytes: every *DataOffset -1 unless given, `values` by member name."""
    raw = bytearray(size)
    for (reg, comp), name in lay.items():
        o = (reg * 4 + comp) * 4
        if o + 4 > size:
            continue
        v = values.get(name, -1 if name.endswith('DataOffset') else 0)
        struct.pack_into('<f' if isinstance(v, float) else '<i', raw, o, v)
    return bytes(raw).hex()


def niagara_reflected_order(store):
    """UE54-game (UE 5.4, reflected): a sprite reads its stride, sorted-index offset and buffers from the loose cbuffer and
    its rows through SortedIndices; a mesh drawn through GPUScene takes each instance's particle index from the last
    float4 of its GPUScene payload; refusals (another primitive layout, unwritten instance ids, an index past the
    stride) keep particle order with a reason; niagara prints which order the rows are in."""
    from types import SimpleNamespace
    bd, md = os.path.join(store, 'blobs', 'buffers'), os.path.join(store, 'blobs', 'meshes')
    os.makedirs(md, exist_ok=True)
    stride, n = 4, 3
    fl = np.full((7, stride), -9, np.float32)
    for j in range(n):                                     # particle j: position (j, 10j, 100j), size (j, 2j),
        fl[0:3, j], fl[3:5, j], fl[5, j], fl[6, j] = [j, 10 * j, 100 * j], [j, 2 * j], 30 * j, 0.1 * j  # rot, age
    open(os.path.join(bd, 'rf.bin'), 'wb').write(fl.tobytes())
    open(os.path.join(bd, 'rh.bin'), 'wb').write(np.zeros(1, np.float16).tobytes())
    open(os.path.join(bd, 'rs.bin'), 'wb').write(np.array([7, 7, 2, 0, 1, 7], '<u4').tobytes())
    vf = {'PositionDataOffset': 0, 'SizeDataOffset': 3, 'RotationDataOffset': 5, 'NormalizedAgeDataOffset': 6,
          'ColorDataOffset': -1, 'DefaultPos': [5, 0, 0, 0]}
    cbv = {'vf': {'NiagaraSpriteVF': vf},
           'lo': {'NiagaraSpriteVFLooseParameters': {'NiagaraFloatDataStride': stride, 'SortedIndicesOffset': 2}},
           'lu': {'NiagaraSpriteVFLooseParameters': {'NiagaraFloatDataStride': stride, 'SortedIndicesOffset': -1}}}
    pre = 'NiagaraSpriteVFLooseParameters_'
    srvs = [{'name': pre + 'NiagaraParticleDataFloat', 'hash': 'rf'}, {'name': pre + 'NiagaraParticleDataHalf',
                                                                       'hash': 'rh'},
            {'name': pre + 'SortedIndices', 'hash': 'rs'}]
    m = {'tables': {'cbvars': cbv}}

    def sprite(loose):
        return {'eid': 9, 'instances': n, 'shaders': {'vs': {'srvs': srvs, 'cbuffers': [
            {'name': 'View', 'vars': None}, {'name': 'NiagaraSpriteVF', 'vars': 'vf'},
            {'name': 'NiagaraSpriteVFLooseParameters', 'vars': loose}]}}}
    V, a = rdcdigest.niagara_data(store, m, sprite('lo'))
    check('niagara reflected sprite: stride and offset from the loose cbuffer, rows through SortedIndices',
          a is not None and a.get('position', np.zeros(0)).tolist() == [[2, 20, 200], [0, 0, 0], [1, 10, 100]] and
          a['size'].tolist() == [[2, 4], [0, 0], [1, 2]] and a['rotation'].shape == (3, 1) and
          np.allclose(a['age'][:, 0], [0.2, 0, 0.1]) and V.get('_sorted') == 'SortedIndices from 2' and
          V.get('DefaultPosition') == [5, 0, 0], '%s %s' % (V, a))
    check('niagara reflected sprite: the digest table is not written into', 'NiagaraFloatDataStride' not in vf, vf)
    V, a = rdcdigest.niagara_data(store, m, sprite('lu'))
    check('niagara reflected sprite: offset -1 keeps particle order, with no note',
          a['position'][:, 0].tolist() == [0, 1, 2] and '_sorted' not in V and '_unsorted' not in V, str(V))

    # GPUScene mesh: InstanceIdOffset 2 -> ids (custom-data flag in the culling flags) -> instances 10..12 of
    # primitive 5 (relative 0..2) -> payload offset 7, stride 2: the custom float4 is the second of each instance's two
    # (the first, a decoy 1, stands for other payload data) -> particles 2, 0, 1
    P = np.zeros((6 * 42, 4), '<u4')
    P[5 * 42, 1], P[5 * 42 + 28, 3], P[5 * 42 + 29, 3] = 10, 7, 2
    S = np.zeros((16, 4), '<u4')
    for rel in range(3):
        S[10 + rel, 0], S[10 + rel, 1] = (0x4 << 20) | 5, (1 << 24) | rel
    Y = np.zeros((16, 4), np.float32)
    Y[[7, 9, 11], 0] = 1
    Y.view('<u4')[[8, 10, 12], 0] = [2, 0, 1]

    def mesh_store(tag, ids, P=P, Y=Y):
        for name, arr in (('ids', np.asarray(ids, '<u4')), ('S', S), ('Y', Y), ('P', P)):
            open(os.path.join(bd, 'g%s%s.bin' % (tag, name)), 'wb').write(arr.tobytes())
        open(os.path.join(md, 'g%soff.bin' % tag), 'wb').write(np.array([2], '<u4').tobytes())
        m_ = {'tables': {'cbvars': {'mv': {'NiagaraMeshVF': {
            'NiagaraFloatDataStride': stride, 'PositionDataOffset': 0, 'SortedIndicesOffset': -1,
            'ColorDataOffset': -1}}}}}
        r_ = {'eid': 11, 'instances': n, 'vb': [{'slot': 0, 'stride': 12, 'per_instance': False, 'hash': 'x'},
                                                {'slot': 1, 'stride': 4, 'bound_stride': 0, 'per_instance': True,
                                                 'hash': 'g%soff' % tag}],
              'shaders': {'vs': {'cbuffers': [{'name': 'NiagaraMeshVF', 'vars': 'mv'}], 'srvs': [
                  {'name': 'InstanceCulling_InstanceIdsBuffer', 'hash': 'g%sids' % tag},
                  {'name': 'Scene_GPUScene_GPUSceneInstanceSceneData', 'hash': 'g%sS' % tag},
                  {'name': 'Scene_GPUScene_GPUSceneInstancePayloadData', 'hash': 'g%sY' % tag},
                  {'name': 'Scene_GPUScene_GPUScenePrimitiveSceneData', 'hash': 'g%sP' % tag},
                  {'name': 'NiagaraMeshVF_NiagaraParticleDataFloat', 'hash': 'rf'},
                  {'name': 'NiagaraMeshVF_NiagaraParticleDataHalf', 'hash': 'rh'}]}}}
        return m_, r_
    good = [0, 0] + [(1 << 24) | (10 + k) for k in range(3)]
    m_, r_ = mesh_store('a', good)
    V, a = rdcdigest.niagara_data(store, m_, r_)
    check('niagara GPUScene mesh: particle index from the last float4 of each instance payload',
          a['position'][:, 0].tolist() == [2, 0, 1] and V.get('_sorted') == 'GPUScene instance custom data',
          '%s %s' % (a.get('position'), V.get('_unsorted')))
    # the fill-pattern warning and the age NOTE run on reflected draws too
    open(os.path.join(bd, 'rfill.bin'), 'wb').write((0.01295 + 0.02 * np.arange(28 * 4)).astype(np.float32).tobytes())
    rf = sprite('lu')
    rf['shaders']['vs']['srvs'] = [dict(srvs[0], hash='rfill')] + srvs[1:]
    V, a = rdcdigest.niagara_data(store, m, rf)
    check('niagara reflected sprite: a fill-pattern buffer is flagged', '0.02 k' in (V.get('_junk') or ''),
          str(V.get('_junk')))
    V, a = rdcdigest.niagara_data(store, m, sprite('lo'))
    check('niagara reflected sprite: real values are not flagged', '_junk' not in V, str(V.get('_junk')))
    # PixelCoverage: a NOTE when the VS fades sub-pixel sprites (a non-zero colour blend), none with a zero blend.
    # SystemLWCTile: a NOTE for a world-space emitter in a non-zero tile, none in local space or tile 0
    for blend, want, tile, local, want_tile in (([0, 0, 0, 1], True, [0, 0, 0], 0, False),
                                                ([0, 0, 0, 0], False, [1, 0, -2], 0, True),
                                                ([0, 0, 0, 0], False, [1, 0, -2], 1, False)):
        cbv['pc'] = {'NiagaraSpriteVF': dict(vf, PixelCoverageEnabled=1, PixelCoverageColorBlend=blend,
                                             SystemLWCTile=tile, bLocalSpace=local)}
        rp = sprite('lo')
        rp['shaders']['vs']['cbuffers'][1]['vars'] = 'pc'
        out = io.StringIO()
        old_load, old_find = rdcdigest.load, rdcdigest.find_row
        rdcdigest.load, rdcdigest.find_row = (lambda s, c: m), (lambda mm, e, c: rp)
        try:
            with contextlib.redirect_stdout(out):
                rdcdigest.niagara(SimpleNamespace(store=store, capture='c', eid=9, screen=False, attr=None,
                                                  limit=10, csv=None))
        finally:
            rdcdigest.load, rdcdigest.find_row = old_load, old_find
        check('niagara sprite: PixelCoverage NOTE with colour blend %s: %s' % (blend, 'printed' if want else 'none'),
              ('NOTE: PixelCoverage is on (colour blend 0 0 0 1)' in out.getvalue()) == want and
              ('PixelCoverage' in out.getvalue()) == want, out.getvalue())
        check('niagara sprite: SystemLWCTile NOTE, tile %s, %s space: %s' % (tile, 'local' if local else 'world',
                                                                            'printed' if want_tile else 'none'),
              ('NOTE: SystemLWCTile 1 0 -2: a world-space emitter' in out.getvalue()) == want_tile and
              ('SystemLWCTile' in out.getvalue()) == want_tile, out.getvalue())
    out = io.StringIO()
    old_load, old_find = rdcdigest.load, rdcdigest.find_row
    rdcdigest.load, rdcdigest.find_row = (lambda s, c: m_), (lambda mm, e, c: r_)
    try:
        with contextlib.redirect_stdout(out):
            rdcdigest.niagara(SimpleNamespace(store=store, capture='c', eid=11, screen=False, attr=None, limit=10,
                                              csv=None))
    finally:
        rdcdigest.load, rdcdigest.find_row = old_load, old_find
    check('niagara prints the GPUScene row order', 'rows in draw-instance order (GPUScene instance custom data)' in
          out.getvalue(), out.getvalue())
    P2 = P.copy()
    P2[5 * 42, 1] = 11
    for tag, ids, kw, want in (('b', good, {'P': P2}, 'not the UE 5.4 primitive layout'),
                               ('c', [0, 0] + [0xFFFFFFFF] * 3, {}, 'unwritten (0xFFFFFFFF)')):
        m_, r_ = mesh_store(tag, ids, **kw)
        V, a = rdcdigest.niagara_data(store, m_, r_)
        check('niagara GPUScene mesh refused (%s): particle order, with the reason' % want,
              a['position'][:, 0].tolist() == [0, 1, 2] and '_sorted' not in V and want in V.get('_unsorted', ''),
              str(V.get('_unsorted')))
    Y2 = Y.copy()
    Y2.view('<u4')[8, 0] = 9
    m_, r_ = mesh_store('d', good, Y=Y2)
    V, a = rdcdigest.niagara_data(store, m_, r_)
    check('niagara GPUScene mesh: an index past the buffer stride falls back to particle order',
          a['position'][:, 0].tolist() == [0, 1, 2] and 'past the buffer stride' in V.get('_unsorted', ''),
          str(V.get('_unsorted')))


def niagara_ue56_no_tools():
    """A copy without the layout tools (tools/gameprofile.py, tools/niagara: the public one) has no UE 5.6 reader:
    ue56_layouts() returns None and says why, instead of failing on the import."""
    saved, mods = dict(rdcdigest._ue56), {k: sys.modules.get(k) for k in ('gameprofile', 'uelayout')}
    rdcdigest._ue56.clear()
    sys.modules['gameprofile'] = None          # makes `import gameprofile` raise ImportError
    try:
        L = rdcdigest.ue56_layouts()
        check('niagara UE 5.6 without the layout tools: no reader, no crash',
              L is None and rdcdigest._ue56.get('why') == 'no layout tools', str(rdcdigest._ue56))
    finally:
        for k, m in mods.items():
            if m is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = m
        rdcdigest._ue56.clear()
        rdcdigest._ue56.update(saved)


def niagara_ue56_ribbon_guard(store):
    """UE56-game (UE 5.6, no reflection) has no ribbon draw in any capture, so there is no reader: a draw that binds a
    cbuffer the size of the 5.6 ribbon VF with a consistent InterpCount and id packing exits naming it; a cbuffer of
    that size holding something else, and a reflected draw, exit with the plain not-a-Niagara line."""
    from types import SimpleNamespace
    L = rdcdigest.ue56_layouts()
    if L is None:
        no_tools = rdcdigest._ue56.get('why') == 'no layout tools'   # a copy without tools/niagara
        check('niagara UE 5.6 ribbon guard: layouts from out/ue-src-5.6.1' if not no_tools else 'niagara UE 5.6 ribbon guard: not in this copy (no layout tools)', no_tools,
              rdcdigest._ue56.get('why'))
        return
    size, lay = L['NiagaraRibbonVF']
    check('niagara UE 5.6: ribbon VF size from the 5.6.1 source', size == 232, str(size))
    ids = {'InterpCount': 4, 'OneOverInterpCount': 0.25, 'ParticleIdShift': 3, 'ParticleIdMask': 127,
           'InterpIdShift': 1, 'InterpIdMask': 3, 'SliceVertexIdMask': 1}
    m = {'tables': {'cbvars': {}, 'cbdata': {'rib': ue56_cb(lay, size, ids),
                                             'not': ue56_cb(lay, size, dict(ids, OneOverInterpCount=0.5))}}}

    def draw(data, name='cbuffer2'):
        return {'eid': 21, 'instances': 1, 'shaders': {'vs': {'srvs': [], 'cbuffers': [
            {'register': 0, 'name': 'cbuffer0' if name.startswith('cbuffer') else 'View', 'size': 60, 'data': None},
            {'register': 2, 'name': name, 'size': size, 'data': data}]}}}
    old_load, old_find = rdcdigest.load, rdcdigest.find_row
    try:
        rdcdigest.load = lambda s, c: m
        for what, r, want in (
                ('a 232-byte ribbon VF', draw('rib'), 'eid 21: a UE 5.6 Niagara ribbon (cbuffer register 2, '
                                                      'InterpCount 4) without shader reflection: not decoded'),
                ('232 bytes of something else', draw('not'),
                 'eid 21: no Niagara vertex-factory constant buffer (not a Niagara sprite, mesh or ribbon draw)'),
                ('a reflected draw', draw('rib', 'SomeVF'),
                 'eid 21: no Niagara vertex-factory constant buffer (not a Niagara sprite, mesh or ribbon draw)')):
            rdcdigest.find_row = lambda mm, e, c: r
            msg = ''
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    rdcdigest.niagara(SimpleNamespace(store=store, capture='c', eid=21, screen=False, attr=None,
                                                      limit=10, csv=None))
            except SystemExit as e:
                msg = str(e)
            check('niagara UE 5.6 ribbon guard, %s: %s' % (what, want[8:60]), msg.startswith(want), msg)
    finally:
        rdcdigest.load, rdcdigest.find_row = old_load, old_find


def niagara_ribbon(store):
    """UE54-game (UE 5.4, reflected) ribbons: one draw instance; the rows are the ribbon record's raw particle ids
    Start..Last through SortedIndices, in order along the ribbon; stride and buffers from the loose cbuffer; Width in
    the scale column. Refused with a reason: GPU-built, multi-ribbon, no indices, a record past SortedIndices, an
    index buffer that names other ids, an index past the stride."""
    from types import SimpleNamespace
    bd, md = os.path.join(store, 'blobs', 'buffers'), os.path.join(store, 'blobs', 'meshes')
    os.makedirs(md, exist_ok=True)
    stride = 6
    fl = np.full((6, stride), -9, np.float32)
    for j in range(5):                                     # particle j: position (j, 10j, 100j), width, twist, distance
        fl[0:3, j], fl[3, j], fl[4, j], fl[5, j] = [j, 10 * j, 100 * j], 2 + j, 0.5 * j, 7 * j
    open(os.path.join(bd, 'bf.bin'), 'wb').write(fl.tobytes())
    open(os.path.join(bd, 'bh.bin'), 'wb').write(np.zeros(1, np.float16).tobytes())
    rec = np.zeros(9, '<u4')
    rec[6], rec[7] = 1, 3                                  # raw ids 1..3 -> particles 3, 0, 4
    for tag, arr in (('bs', [2, 3, 0, 4, 1]), ('bs9', [2, 3, 9, 4, 1]), ('br', rec),
                     ('brx', np.where(np.arange(9) == 7, 40, rec))):
        open(os.path.join(bd, tag + '.bin'), 'wb').write(np.asarray(arr, '<u4').tobytes())
    # vertex id = raw id << 3 | interp << 1 | slice; segments 1 -> 2 and 2 -> 3, with bits above the packed range set
    # on one id (the VS masks them)
    ids = [(1 << 3) | 0, (1 << 3) | 1, (1 << 3) | 2, (2 << 3) | 0, (2 << 3) | 3, (2 << 3) | 1 | (5 << 6)]
    open(os.path.join(md, 'bi.bin'), 'wb').write(np.asarray(ids, '<u2').tobytes())
    open(os.path.join(md, 'bi0.bin'), 'wb').write(np.asarray([0, 1, (1 << 3)] + ids[3:], '<u2').tobytes())
    vf = {'PositionDataOffset': 0, 'WidthDataOffset': 3, 'TwistDataOffset': 4, 'DistanceFromStartOffset': 5,
          'ColorDataOffset': -1, 'VelocityDataOffset': -1, 'ParticleIdShift': 3, 'ParticleIdMask': 7, 'InterpIdShift': 1,
          'InterpIdMask': 3, 'SliceVertexIdMask': 1, 'InterpCount': 4, 'ShouldUseMultiRibbon': 0, 'bLocalSpace': 1,
          'DeltaSeconds': 0.0166, 'SystemLWCTile': [0, 0, 0]}
    loose = {'NiagaraFloatDataStride': stride, 'IndirectDrawOutputOffset': -1}
    cbv = {'vf': {'NiagaraRibbonVF': vf}, 'lo': {'NiagaraRibbonVFLooseParameters': loose},
           'gpu': {'NiagaraRibbonVFLooseParameters': dict(loose, IndirectDrawOutputOffset=0)},
           'multi': {'NiagaraRibbonVF': dict(vf, ShouldUseMultiRibbon=1)}}
    m = {'tables': {'cbvars': cbv}}
    pre = 'NiagaraRibbonVFLooseParameters_'

    def ribbon(vfk='vf', lok='lo', sorted_='bs', record='br', ib='bi', indices=6):
        return {'eid': 13, 'instances': 1, 'indices': indices, 'ib': {'format': 'R16_UINT', 'hash': ib},
                'shaders': {'vs': {'cbuffers': [{'name': 'View', 'vars': None}, {'name': 'NiagaraRibbonVF', 'vars': vfk},
                                                {'name': 'NiagaraRibbonVFLooseParameters', 'vars': lok}],
                                   'srvs': [{'name': pre + 'NiagaraParticleDataFloat', 'hash': 'bf'},
                                            {'name': pre + 'NiagaraParticleDataHalf', 'hash': 'bh'},
                                            {'name': pre + 'SortedIndices', 'hash': sorted_},
                                            {'name': pre + 'PackedPerRibbonDataByIndex', 'hash': record}]}}}
    V, a = rdcdigest.niagara_data(store, m, ribbon())
    check('niagara ribbon: rows are the record\'s raw ids 1..3 through SortedIndices, in ribbon order',
          a.get('position', np.zeros(0)).tolist() == [[3, 30, 300], [0, 0, 0], [4, 40, 400]] and
          a['width'][:, 0].tolist() == [5, 2, 6] and a['twist'][:, 0].tolist() == [1.5, 0, 2] and
          a['distance'][:, 0].tolist() == [21, 0, 28] and 'color' not in a and
          V.get('_ribbon') == 'ribbon points 1..3 through SortedIndices', '%s %s' % (V, a))
    check('niagara ribbon: the digest tables are not written into',
          'NiagaraFloatDataStride' not in vf and '_ribbon' not in vf and '_ribbon' not in loose, '%s %s' % (vf, loose))
    out = io.StringIO()
    old_load, old_find = rdcdigest.load, rdcdigest.find_row
    try:
        rdcdigest.load, rdcdigest.find_row = (lambda s, c: m), (lambda mm, e, c: ribbon())
        with contextlib.redirect_stdout(out):
            rdcdigest.niagara(SimpleNamespace(store=store, capture='c', eid=13, screen=False, attr='distance',
                                              limit=10, csv=None))
        rows = [ln.split() for ln in out.getvalue().splitlines() if ln[:5].strip().isdigit()]
        check('niagara ribbon: prints 3 points, the order line and the width in the scale column',
              'c eid 13: 3 particle(s), stride 6, local space' in out.getvalue() and
              'ribbon: one row per ribbon point, in order along the ribbon (ribbon points 1..3 through SortedIndices); '
              'the VS draws 4 sub-segment(s) between neighbours' in out.getvalue() and
              [r_[4] for r_ in rows] == ['5.00', '2.00', '6.00'] and [r_[-1] for r_ in rows] == ['21', '0', '28'],
              out.getvalue())
        for name, kw, want in (('GPU-built', {'lok': 'gpu'}, 'GPU-built (IndirectDrawOutputOffset 0)'),
                               ('multi-ribbon', {'vfk': 'multi'}, 'a multi-ribbon draw'),
                               ('no indices', {'indices': 0}, 'the draw has no indices'),
                               ('a record past SortedIndices', {'record': 'brx'},
                                'the ribbon record names particle ids 1..40, SortedIndices holds 5'),
                               ('an index buffer naming other ids', {'ib': 'bi0'},
                                'the index buffer names particle ids 0..2, the ribbon record 1..3'),
                               ('a sorted index past the stride', {'sorted_': 'bs9'},
                                'gave particle 9, past the buffer stride 6')):
            r_ = ribbon(**kw)
            V, a = rdcdigest.niagara_data(store, m, r_)
            rdcdigest.find_row = lambda mm, e, c: r_
            msg = ''
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    rdcdigest.niagara(SimpleNamespace(store=store, capture='c', eid=13, screen=False, attr=None,
                                                      limit=10, csv=None))
            except SystemExit as e:
                msg = str(e)
            check('niagara ribbon refused (%s): no rows, exits with the reason' % name,
                  a == {} and want in V.get('_refused', '') and msg == 'eid 13: ' + V['_refused'] and
                  msg.startswith('eid 13: ribbon not decoded: '), '%s | %s' % (V.get('_refused'), msg))
        # --screen: each point's box is that of its cross-section vertices (interpolation step 0), found through the
        # post-VS index buffer stored entry for entry with the draw's own; the post-VS vertex order here is not the
        # id order, and the step-1 vertices (ids 10, 19) sit far away
        pd = os.path.join(store, 'blobs', 'postvs')
        os.makedirs(pd, exist_ok=True)
        ids2 = [8, 9, 10, 16, (2 << 3) | 1 | (5 << 6), 19, 24, 25, 9]
        open(os.path.join(md, 'bi2.bin'), 'wb').write(np.asarray(ids2, '<u2').tobytes())
        open(os.path.join(pd, 'bpi.bin'), 'wb').write(np.asarray([5, 0, 1, 2, 3, 4, 6, 7, 0], '<u2').tobytes())
        open(os.path.join(pd, 'bpi8.bin'), 'wb').write(np.asarray([5, 0, 1, 2, 3, 4, 6, 7], '<u2').tobytes())
        pvv = np.array([[0.1, 0.2, 0, 1], [9, 9, 0, 1], [0, 0, 0, 1], [0, 0.5, 0, 1], [-9, 9, 0, 1], [-0.5, 0, 0, 1],
                        [0.2, 0.2, 0, 1], [0.3, 0.2, 0, -1]], np.float32)
        open(os.path.join(pd, 'bpv.bin'), 'wb').write(pvv.tobytes())
        m['tables']['postvs_layout'] = {}
        for index, want in (('bpi', ['30.0 x 10.0', '0.0 x 25.0', 'behind camera']), ('bpi8', None)):
            r_ = ribbon(ib='bi2', indices=9)
            r_['viewport'] = [0, 0, 100, 100, 0, 1]
            r_['postvs'] = {'vs': {'stride': 16, 'vertices': 8, 'inst_stride': 0, 'vertex': 'bpv', 'index': index,
                                   'index_stride': 2, 'num_indices': 9, 'base_vertex': 0}}
            rdcdigest.find_row = lambda mm, e, c: r_
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rdcdigest.niagara(SimpleNamespace(store=store, capture='c', eid=13, screen=True, attr=None, limit=10,
                                                  csv=None))
            got = [' '.join(ln.split()[5:]) for ln in out.getvalue().splitlines() if ln[:5].strip().isdigit()]
            if want:
                check('niagara ribbon --screen: the box of the cross-section vertices of each point',
                      got == want and "--screen: a ribbon point's box is that of its cross-section vertices (2 per "
                      "point)" in out.getvalue(), out.getvalue())
            else:
                check('niagara ribbon --screen: a post-VS index buffer of another length gives no box',
                      got == ['', '', ''] and '--screen: no post-VS data with one entry per particle' in out.getvalue(),
                      out.getvalue())
    finally:
        rdcdigest.load, rdcdigest.find_row = old_load, old_find


def niagara_ue56(store):
    """UE56-game (UE 5.6, no shader reflection): the sprite and mesh VF found by their 5.6 layout sizes, the sprite's stride
    and sorted-index offset in its loose buffer (a decoy small cbuffer whose stride cannot hold the draw is passed
    over), rows in draw-instance order through SortedIndices, a mesh scale from the half buffer, the one-value buffer
    warning."""
    L = rdcdigest.ue56_layouts()
    if L is None:
        no_tools = rdcdigest._ue56.get('why') == 'no layout tools'   # a copy without tools/niagara
        check('niagara UE 5.6: layouts from out/ue-src-5.6.1' if not no_tools else 'niagara UE 5.6: not in this copy (no layout tools)', no_tools,
              rdcdigest._ue56.get('why'))
        return
    check('niagara UE 5.6: VF sizes from the 5.6.1 source', (L['NiagaraSpriteVF'][0], L['NiagaraMeshVF'][0],
                                                            L['NiagaraSpriteVFLoose'][0]) == (596, 548, 24),
          str({k: v[0] for k, v in L.items()}))
    bd = os.path.join(store, 'blobs', 'buffers')
    stride, n = 4, 3
    fl = np.full((8, stride), -9, np.float32)
    for j in range(n):                                      # particle j: position (j, 10j, 100j), size (j, 2j),
        fl[0:3, j], fl[3:5, j] = [j, 10 * j, 100 * j], [j, 2 * j]   # rotation 30j deg (prev 30j - 1), age 0.1j
        fl[5, j], fl[6, j], fl[7, j] = 30 * j, 30 * j - 1, 0.1 * j
    open(os.path.join(bd, 'u5f.bin'), 'wb').write(fl.tobytes())
    open(os.path.join(bd, 'u5h.bin'), 'wb').write(np.zeros(1, np.float16).tobytes())
    open(os.path.join(bd, 'u5s.bin'), 'wb').write(np.array([7, 7, 2, 0, 1, 7], '<u4').tobytes())
    sprite = ue56_cb(L['NiagaraSpriteVF'][1], 596, {
        'bLocalSpace': 1, 'DeltaSeconds': 1 / 60., 'PositionDataOffset': 0, 'SizeDataOffset': 3,
        'RotationDataOffset': 5, 'PrevRotationDataOffset': 6, 'NormalizedAgeDataOffset': 7, 'DefaultPos.x': 5.})
    loose = struct.pack('<15I', 0, stride, 0, 0, 2, 0, *([0] * 9)).hex()
    decoy = struct.pack('<15I', 0, 1, 0, 0, 0, 0, *([0] * 9)).hex()
    srvs = [{'register': 3, 'kind': 'buffer', 'view_format': 'R32G32_FLOAT', 'size': 32},
            {'register': 4, 'kind': 'buffer', 'view_format': 'R32_FLOAT', 'size': fl.nbytes, 'hash': 'u5f'},
            {'register': 5, 'kind': 'buffer', 'view_format': 'R16_FLOAT', 'size': 2, 'hash': 'u5h'},
            {'register': 6, 'kind': 'buffer', 'view_format': 'R32_UINT', 'size': 24, 'hash': 'u5s'}]
    m = {'tables': {'cbdata': {'spr': sprite, 'loose': loose, 'decoy': decoy}, 'cbvars': {}}}
    r = {'eid': 7, 'instances': n, 'viewport': [0, 0, 64, 64, 0, 1], 'shaders': {'vs': {'srvs': srvs, 'cbuffers': [
        {'register': 0, 'name': 'cbuffer0', 'size': 60, 'data': 'decoy'},
        {'register': 3, 'name': 'cbuffer3', 'size': 596, 'data': 'spr'},
        {'register': 4, 'name': 'cbuffer4', 'size': 60, 'data': 'loose'}]}}}
    V, a = rdcdigest.niagara_data(store, m, r)
    check('niagara UE 5.6 sprite: rows in draw order through SortedIndices',
          V is not None and a['position'].tolist() == [[2, 20, 200], [0, 0, 0], [1, 10, 100]] and
          a['size'].tolist() == [[2, 4], [0, 0], [1, 2]] and np.allclose(a['age'][:, 0], [0.2, 0, 0.1]) and
          a['rotation'].shape == (3, 1) and V.get('NiagaraFloatDataStride') == stride and
          V.get('DefaultPosition') == [5, 0, 0] and V.get('_sorted') == 'SortedIndices from 2' and '_junk' not in V,
          '%s %s' % (V and {k: V.get(k) for k in ('NiagaraFloatDataStride', '_sorted', '_vf')}, a))
    out = io.StringIO()
    old_load, old_find = rdcdigest.load, rdcdigest.find_row
    rdcdigest.load = lambda s, c: m
    rdcdigest.find_row = lambda m_, e, c: r
    from types import SimpleNamespace
    try:
        with contextlib.redirect_stdout(out):
            rdcdigest.niagara(SimpleNamespace(store=store, capture='c', eid=7, screen=False, attr=None, csv=None,
                                              limit=40))
    finally:
        rdcdigest.load, rdcdigest.find_row = old_load, old_find
    txt = out.getvalue()
    rows = [ln.split() for ln in txt.splitlines() if re.match(r'\s+\d+ ', ln)]
    check('niagara UE 5.6 sprite: printed, sizes in the scale column, spin from degrees',
          'no shader reflection: NiagaraSpriteVF' in txt and len(rows) == 3 and
          rows[0] == ['0', '0.200', '2.00', '20.00', '200.00', '2.00', '4.00', '60.0'] and
          all(x[-1] == '60.0' for x in rows) and 'NormalizedAge is outside' not in txt, txt)
    fl[7, 1] = 1.5                                          # particle 1 (row 2) past the end of its life
    open(os.path.join(bd, 'u5f.bin'), 'wb').write(fl.tobytes())
    out = io.StringIO()
    rdcdigest.load, rdcdigest.find_row = (lambda s, c: m), (lambda m_, e, c: r)
    try:
        with contextlib.redirect_stdout(out):
            rdcdigest.niagara(SimpleNamespace(store=store, capture='c', eid=7, screen=False, attr=None, csv=None,
                                              limit=40))
    finally:
        rdcdigest.load, rdcdigest.find_row = old_load, old_find
    check('niagara UE 5.6: a NormalizedAge outside 0..1 is noted',
          'NormalizedAge is outside 0..1 for 1 of 3' in out.getvalue(), out.getvalue())
    # mesh: stride and sorted-index offset inside the VF buffer (-1: no sorting), scale in the half buffer
    mf = np.full((7, 2), -9, np.float32)
    mf[0:3, 0], mf[0:3, 1] = [1, 2, 3], [4, 5, 6]
    mf[3:7, 0] = mf[3:7, 1] = [0, 0, 0, 1]
    open(os.path.join(bd, 'u5mf.bin'), 'wb').write(mf.tobytes())
    mh = np.zeros((3, 2), np.float16)
    mh[0:3, 1] = [0.5, 0.25, 2]
    open(os.path.join(bd, 'u5mh.bin'), 'wb').write(mh.tobytes())
    mesh = ue56_cb(L['NiagaraMeshVF'][1], 548, {
        'NiagaraFloatDataStride': 2, 'SortedIndicesOffset': -1, 'PositionDataOffset': 0, 'RotationDataOffset': 3,
        'ScaleDataOffset': -2147483648})
    m = {'tables': {'cbdata': {'mesh': mesh}, 'cbvars': {}}}
    r = {'instances': 2, 'shaders': {'vs': {'cbuffers': [{'register': 2, 'name': 'cbuffer2', 'size': 548,
                                                         'data': 'mesh'}], 'srvs': [
        {'register': 4, 'kind': 'buffer', 'view_format': 'R32_FLOAT', 'size': mf.nbytes, 'hash': 'u5mf'},
        {'register': 5, 'kind': 'buffer', 'view_format': 'R16_FLOAT', 'size': mh.nbytes, 'hash': 'u5mh'}]}}}
    V, a = rdcdigest.niagara_data(store, m, r)
    check('niagara UE 5.6 mesh: stride inside the VF, half scale, quaternion rotation',
          V is not None and V['_vf'].startswith('NiagaraMeshVF') and
          a['position'].tolist() == [[1, 2, 3], [4, 5, 6]] and a['scale'][1].tolist() == [0.5, 0.25, 2] and
          a['rotation'].shape == (2, 4) and '_sorted' not in V, '%s %s' % (V and V.get('_vf'), a))
    rng = np.random.default_rng(3)
    for name, vals, flagged in (
            ('one value', np.full(96, 0.3468), 'one value (0.3468)'),
            ('0.0605 + 0.1 k', 0.0605 + 0.1 * rng.integers(0, 100, 96), '0.0605 + 0.1 k'),
            ('a round value throughout', np.full(96, 0.4), 'one value (0.4)'),
            ('a 1/7 ramp', np.mod(1.918 - np.arange(96) / 7, 2.0), 'distinct values'),
            ('a fine step with 8+ values (UE54-game: 0.01295 + 0.02 k)', 0.01295 + 0.02 * rng.integers(0, 103, 400),
             '0.01295 + 0.02 k'),
            ('a fine step past 256 values (UE54-game: 0.00069 + 0.005 k)', 0.00069 + 0.005 * np.arange(436), '0.005 k'),
            ('three values on a fine step (any 3 values fit one)', np.tile([0.2113, 0.2293, 0.2653], 32), None),
            ('a 0.0005 step is a lattice, not one value (UE54-game mesh)', 0.00031504 + 0.0005 * rng.integers(0, 290, 4000),
             '0.0005 k'),
            ('round numbers (residue 0)', rng.integers(-90, 3000, 96) * 5.0, None),
            ('real values', rng.normal(0, 300, 96), None)):
        open(os.path.join(bd, 'u5mf.bin'), 'wb').write(vals.astype(np.float32).tobytes())
        V, a = rdcdigest.niagara_data(store, m, r)
        j = V.get('_junk') if V else 'no V'
        check('niagara UE 5.6 fill-pattern guard: %s %s' % (name, 'flagged' if flagged else 'not flagged'),
              (flagged is None and j is None) or (flagged is not None and j is not None and flagged in j), str(j))
    r['shaders']['vs']['cbuffers'][0]['name'] = 'Primitive'
    check('niagara UE 5.6: a reflected shader never takes the layout path', rdcdigest.niagara_data(store, m, r) ==
          (None, None))
    r['shaders']['vs']['cbuffers'][0]['name'] = 'cbuffer2'
    r['shaders']['vs']['srvs'][1]['view_format'] = 'R32_FLOAT'
    check('niagara UE 5.6: no float/half buffer pair, not a Niagara draw', rdcdigest.niagara_data(store, m, r) ==
          (None, None))


def psreplay_checks():
    """tools/rdcdigest/psreplay.py (2026-12-05, bd2measure game --unoccluded): rasterising, interpolation, a texture
    sample, the depth test, alpha draws' own light and the ops it refuses, on hand-made draws."""
    import numpy as np
    import psreplay as P
    W, H = 20, 20

    def quad(x0, y0, x1, y1, z=0.5, w=1.0):
        """Two triangles covering pixels x0..x1, y0..y1 (clip space, w = 1 unless given), with TEXCOORD0 = (u, v)."""
        px = lambda x, y: [(x / W * 2 - 1) * w, (1 - y / H * 2) * w, z * w, w]
        v = np.array([[px(x0, y0) + [0, 0, 0, 0], px(x1, y0) + [1, 0, 0, 0], px(x1, y1) + [1, 1, 0, 0],
                       px(x0, y1) + [0, 1, 0, 0]]], np.float64)
        return v, np.array([[0, 1, 2], [0, 2, 3]])

    def run(asm, v, tris, sample_fn=None, own='rgb', depth_test=None, cull='NoCull'):
        prog = P.parse_asm(asm)
        T, FX, FY, FT, behind = P.raster_fragments(v[:, :, :4], tris, W, H, cull)
        if T is None:
            return [0.0, 0.0, 0.0], 0
        attrs = {1: np.stack([v[i][tri, 4:8] for i, tri in T['vi']])}
        tot, n, _ = P.shade(prog, T, FX, FY, FT, attrs, {0: 'SV_POSITION', 1: 'TEXCOORD'}, {0: np.array([[2.0, 0.5, 0.25, 0.5]])},
                            sample_fn or (lambda *a: None), own, depth_test)
        return list(tot), n

    v, tris = quad(5, 5, 15, 15)
    tot, n = run('   0: mov o0.xyzw, l(1.000000, 0.500000, 0.250000, 1.000000)\n   1: ret', v, tris)
    check('psreplay: a constant-colour quad over 10 x 10 pixels gives 100 fragments and 100 x its colour',
          n == 100 and np.allclose(tot, [100, 50, 25]), (n, tot))
    tot, _ = run('   0: mul o0.xyzw, v1.xyxx, cb0[0].xxxx\n   1: ret', v, tris)
    check('psreplay: interpolated TEXCOORD0 x a constant buffer value (u, v average 0.5 over the quad, x 2)',
          np.allclose(tot[:2], [100, 100], rtol=1e-6), tot)
    tot, _ = run('   0: mov o0.xyzw, l(1.000000, 1.000000, 1.000000, 0.250000)\n   1: ret', v, tris, own='alpha')
    check("psreplay: an alpha draw's own light is alpha x colour (0.25 x 100)", np.allclose(tot, [25, 25, 25]), tot)
    tot, _ = run('   0: mov o0.xyzw, l(1.000000, 1.000000, 1.000000, 1.000000)\n   1: ret', v, tris,
                 depth_test=lambda x, y, z: x < 10.0)
    check('psreplay: the depth test drops the fragments it fails (the left half kept: 50)', np.allclose(tot, [50] * 3), tot)
    # a texture sample: a 2 x 2 texture, left column 1, right column 0, point-sampled at the quad's UV
    tex = type('T', (), {})()
    img = np.zeros((2, 2, 4), np.float32)
    img[:, 0] = 1.0
    tex.mips = [img]
    st = {'addressU': 'Clamp', 'addressV': 'Clamp', 'filter': {'minify': 'Point', 'magnify': 'Point', 'mip': 'Point'}}
    sf = lambda kind, slot, samp, coords, extra, QX, QY: P.sample2d(tex, coords[0], coords[1],
                                                                     np.zeros(len(coords[0])), st)
    tot, _ = run('   0: sample_indexable(texture2d)(float,float,float,float) r0.xyzw, v1.xyxx, t2.xyzw, s0\n'
                 '   1: mov o0.xyzw, r0.xyzw\n   2: ret', v, tris, sf)
    check('psreplay: a texture sample reads the texel at the fragment\'s UV (half the quad white: 50)',
          np.allclose(tot[:3], [50, 50, 50]), tot)
    # perspective: the same quad at w = 4 covers the same pixels, its UV interpolated perspective-correct (still 0.5)
    v4, _ = quad(5, 5, 15, 15, w=4.0)
    tot, n = run('   0: mov o0.xyzw, v1.xyxx\n   1: ret', v4, tris)
    check('psreplay: clip-space w divides out (same pixels at w 4)', n == 100 and np.allclose(tot[:2], [50, 50]), (n, tot))
    vb = v.copy()
    vb[0, :, 3] = -1.0
    tot, n = run('   0: mov o0.xyzw, l(1.000000, 1.000000, 1.000000, 1.000000)\n   1: ret', vb, tris)
    check('psreplay: triangles behind the camera are not drawn', n == 0, n)
    nb = run('   0: mov o0.xyzw, l(1.000000, 1.000000, 1.000000, 1.000000)\n   1: ret', v, tris, cull='Back')[1]
    nf = run('   0: mov o0.xyzw, l(1.000000, 1.000000, 1.000000, 1.000000)\n   1: ret', v, tris, cull='Front')[1]
    check('psreplay: culling: a clockwise-on-screen quad is a front face (frontCCW off): kept by cull Back, dropped by '
          'cull Front', nb == 100 and nf == 0, (nb, nf))
    for asm, want in (('   0: deriv_rtx o0.xyzw, v1.xyxx\n   1: ret', 'op deriv_rtx'),
                      ('   0: lt r0.x, v1.x, l(0.500000)\n   1: if_nz r0.x\n   2: mov o0.xyzw, l(1.0, 1.0, 1.0, 1.0)\n'
                       '   3: endif\n   4: ret', 'differs per fragment'),
                      ('   0: sample_indexable(texture3d)(float,float,float,float) r0.xyzw, v1.xyzx, t0.xyzw, s0\n'
                       '   1: ret', '2D texture')):
        try:
            run(asm, v, tris, sf)
            got = 'replayed'
        except P.ReplayError as e:
            got = str(e)
        check('psreplay: refuses what it does not replay (%s)' % want, want in got, got)

    # 2026-12-08 (out/edits/measure-unocc-20261208): sincos, alpha draws composited in draw order, anisotropic samples
    tot, _ = run('   0: mul r0.x, v1.x, l(0.000000)\n   1: sincos r1.x, r2.x, r0.x\n'
                 '   2: mov o0.xyzw, l(0.0, 0.0, 0.0, 1.0)\n   3: mov o0.x, r1.x\n   4: mov o0.y, r2.x\n   5: ret', v, tris)
    check('psreplay: sincos writes sin and cos (of 0: 0 and 1, over 100 fragments)', np.allclose(tot, [0, 100, 0]), tot)
    tot, _ = run('   0: add r0.x, v1.x, l(1.570796)\n   1: sincos null, r1.x, r0.x\n'
                 '   2: mov o0.xyzw, l(0.0, 0.0, 0.0, 1.0)\n   3: mov o0.z, r1.x\n   4: ret', v, tris)
    check('psreplay: sincos with a null sine destination (cos(u + pi / 2) = -sin u, summed negative)', tot[2] < -10, tot)
    va, _ = quad(5, 5, 15, 15)
    vb2, _ = quad(10, 5, 20, 15)
    two = np.concatenate([va, vb2])
    tot, n = run('   0: mov o0.xyzw, l(1.000000, 1.000000, 1.000000, 0.500000)\n   1: ret', two, tris, own='alpha')
    # 150 pixels: 100 covered once (0.5 each), 50 twice (0.5 x 0.5 + 0.5 = 0.75): 50 + 37.5; summed it was 100
    check("psreplay: an alpha draw's overlapping instances composite over black in draw order (87.5, not their sum 100)",
          n == 200 and np.allclose(tot, [87.5] * 3), (n, tot))
    tot, _ = run('   0: mov o0.xyzw, l(1.000000, 1.000000, 1.000000, 0.500000)\n   1: ret', two, tris, own='rgb')
    check('psreplay: an additive draw still sums (200 fragments x 1)', np.allclose(tot, [200] * 3), tot)
    qx_ = np.array([1.5, 1.5, 2.5]); qy_ = np.array([1.5, 1.5, 1.5])
    _, _, E = P.composite_over_black(qx_, qy_, np.array([1, 0, 2]), np.array([[0.0, 0.8, 0.0], [0.5, 0.0, 0.0],
                                                                              [0.0, 0.0, 0.3]]), np.array([0.8, 0.5, 0.3]))
    check('psreplay: compositing follows the triangle order, not the fragment order (red under green: 0.1 red left)',
          np.allclose(E.sum(0), [0.1, 0.8, 0.3]), E)
    FXp = np.repeat(np.arange(200) + 0.5, 3)
    FYp = np.full(600, 4.5)
    pk = P.pixel_pick(FXp, FYp, 4)
    check('psreplay: thinning an alpha draw keeps whole pixels (each picked pixel keeps its 3 fragments, about 1 in 4)',
          np.all(pk.reshape(-1, 3).all(1) == pk.reshape(-1, 3).any(1)) and 25 <= pk.reshape(-1, 3)[:, 0].sum() <= 75,
          pk.reshape(-1, 3)[:, 0].sum())
    tex8 = type('T', (), {})()
    stripe = np.zeros((64, 64, 4), np.float32)
    stripe[:, ::8] = 1.0                                    # thin vertical lines, 1 texel in 8
    tex8.mips = [stripe]
    for k in range(1, 7):
        h_ = stripe.shape[0] >> k
        tex8.mips.append(np.full((h_, h_, 4), 0.125, np.float32))   # every coarser level: the lines' mean
    aniso = {'addressU': 'Wrap', 'addressV': 'Wrap', 'filter': {'minify': 'Anisotropic', 'magnify': 'Linear',
                                                                'mip': 'Anisotropic'}, 'maxAnisotropy': 8}
    check('psreplay: aniso_max reads an anisotropic sampler (8) and not a linear one (0)',
          P.aniso_max(aniso) == 8.0 and P.aniso_max({'filter': {'minify': 'Linear', 'mip': 'Linear'},
                                                     'maxAnisotropy': 8}) == 0.0)
    # one fragment whose footprint is 4 texels along v and 0.5 along u: isotropic at log2(4) reads the blurred level
    # (0.125); anisotropic takes ratio 8, level log2(4 / 8) < 0, so level 0, 8 taps along v at the line's u: 1.0
    uu = np.array([0.5 / 64 + 0 * 8 / 64] * 3); vv = np.array([0.5, 0.5, 0.5 + 4 / 64])
    uu[1] += 0.5 / 64
    got = P.sample_aniso(tex8, uu, vv, (np.array([0.5]), np.array([0.0]), np.array([0.0]), np.array([4.0])), 8.0, None,
                         aniso)[0]
    iso = P.sample2d(tex8, uu[:1], vv[:1], np.array([2.0]), aniso)[0]
    check('psreplay: an anisotropic sample at a grazing footprint stays sharp (the line 1.0; isotropic 0.125)',
          abs(got[0] - 1.0) < 0.05 and abs(iso[0] - 0.125) < 1e-6, (got, iso))
    got1 = P.sample_aniso(tex8, uu, vv, (np.array([4.0]), np.array([0.0]), np.array([0.0]), np.array([4.0])), 8.0, None,
                          aniso)[0]
    check('psreplay: an anisotropic sample of a round footprint is the trilinear one (1 tap, level 2: 0.125)',
          abs(got1[0] - 0.125) < 1e-6, got1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work', required=True)
    work = ap.parse_args().work
    os.makedirs(work, exist_ok=True)
    # Execute the real snapshot method without importing RenderDoc. MSAA is
    # explicitly recorded as unstored, and has no raw-subresource hash.
    import ast
    import time
    from types import SimpleNamespace
    from pathlib import Path
    tree = ast.parse(Path(__file__).with_name('rd_digest.py').read_text())
    snapshot = next(n for cls in tree.body if isinstance(cls, ast.ClassDef)
                    for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == 'snapshot')
    namespace = {'time': time, 'rid': str}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[snapshot], type_ignores=[])),
                 'rd_digest.snapshot', 'exec'), namespace)
    fake = SimpleNamespace(last_write=lambda *a: 5, snaps={}, dynamic={}, phase={'dynamic_s': 0.0})
    row = {}
    namespace['snapshot'](fake, 7, SimpleNamespace(msSamp=4), row, 10, True)
    check('MSAA snapshot explicitly unstored', row == {'written_at': 5, 'snapshot': 'msaa: not stored'})
    namespace['snapshot'](fake, 7, SimpleNamespace(msSamp=4), row, 11, True)
    check('MSAA snapshot cache read', len(fake.snaps) == 1 and 'raw_md5' not in row)
    for sub in ('cap', 'store'):                     # this test's own folders, from an earlier run
        shutil.rmtree(os.path.join(work, sub), ignore_errors=True)

    # half RGBA, 2 mips: layout and exact decode
    m0 = np.arange(4 * 4 * 4, dtype=np.float16).reshape(4, 4, 4) / 7
    m1 = -np.arange(2 * 2 * 4, dtype=np.float16).reshape(2, 2, 4)
    d = ddsio.read_dds(dds_dx10(10, 4, 4, 2, m0.tobytes() + m1.tobytes()))
    check('dx10 header', (d.format, d.width, d.height, d.mips, d.slices) == ('R16G16B16A16_FLOAT', 4, 4, 2, 1))
    ch = ddsio.decode_raw(d, 1)
    check('half mip 1 exact', all(np.array_equal(ch[c], m1[..., i]) for i, c in enumerate('RGBA')))

    # cube: 6 slices x 1 mip
    faces = b''.join(bytes([i] * 16) for i in range(6))
    d = ddsio.read_dds(dds_dx10(87, 2, 2, 1, faces, cube=True))
    check('cube slices', d.slices == 6 and d.surface(0, 5) == bytes([5] * 16))
    check('bgra order', ddsio.decode_raw(d, 0, 2)['R'][0, 0] == 2 / 255.0)

    # legacy BC4U, 8x8 with 4 mips (blocks: 4, 1, 1, 1): decodes through Pillow
    blocks = [bytes([200, 100]) + b'\0' * 6] * 4 + [bytes([50, 50]) + b'\0' * 6] * 3
    d = ddsio.read_dds(dds_fourcc(b'BC4U', 8, 8, 4, b''.join(blocks)))
    check('bc4 legacy', d.format == 'BC4_UNORM' and d.mip_bytes(0) == 32 and d.mip_bytes(3) == 8)
    im = ddsio.to_image(d, 0)
    check('bc4 pillow', np.asarray(im.convert('L'))[0, 0] == 200, str(np.asarray(im.convert('L'))[0, 0]))

    # R11G11B10: 1.0 in every channel (exponent 15, mantissa 0)
    v = (15 << 6) | ((15 << 6) << 11) | ((15 << 5) << 22)
    d = ddsio.read_dds(dds_dx10(26, 1, 1, 1, struct.pack('<I', v)))
    ch = ddsio.decode_raw(d)
    check('r11g11b10', [float(ch[c][0, 0]) for c in 'RGB'] == [1.0, 1.0, 1.0])

    # R9G9B9E5 (Unity GI irradiance): shared exponent 16 -> mantissa / 256
    v = 256 | (128 << 9) | (511 << 18) | (16 << 27)
    d = ddsio.read_dds(dds_dx10(67, 1, 1, 1, struct.pack('<I', v)))
    ch = ddsio.decode_raw(d)
    check('r9g9b9e5', d.format == 'R9G9B9E5_SHAREDEXP' and
          [float(ch[c][0, 0]) for c in 'RGB'] == [1.0, 0.5, 511 / 256.0], [float(ch[c][0, 0]) for c in 'RGB'])
    check('r9g9b9e5 png', ddsio.to_image(d).getpixel((0, 0)) == (255, 128, 255, 255))

    # depth + stencil
    d = ddsio.read_dds(dds_dx10(20, 1, 1, 1, struct.pack('<fI', 0.25, 0x7F)))
    ch = ddsio.decode_raw(d)
    check('d32s8', float(ch['Z'][0, 0]) == 0.25 and int(ch['S'][0, 0]) == 0x7F)

    # EXR round trip: half, float, uint, a size that is not a multiple of 16 lines
    p = os.path.join(work, 'rt.exr')
    a = {'R': (np.random.rand(37, 53) * 9).astype(np.float16), 'Z': np.random.rand(37, 53).astype(np.float32),
         'S': np.arange(37 * 53, dtype=np.uint32).reshape(37, 53)}
    ddsio.write_exr(p, a)
    b = ddsio.read_exr(p)
    check('exr round trip', all(np.array_equal(a[k], b[k]) for k in a))

    # cbuffer rows: floats, and ints shown as ints
    rows = rdcdigest.floats_rows(struct.pack('<4f4I', 1.5, 0, -2, 3, 1, 2, 0, 7).hex())
    check('cb float row', rows[0][1] == (1.5, 0.0, -2.0, 3.0) and '(uint)' not in rdcdigest.fmt_row(*rows[0]))
    check('cb uint row', '(uint)' in rdcdigest.fmt_row(*rows[1]))

    # ---- v2 ------------------------------------------------------------------------------------------------
    # changed box (pure Python, runs inside qrenderdoc) against numpy, and crop
    rng = np.random.default_rng(7)
    a = rng.integers(0, 255, (37, 53, 8), dtype=np.uint8)
    check('box equal', rawdiff.changed_box(a.tobytes(), a.tobytes(), 53, 37, 8) is None)
    ok = True
    for _ in range(40):
        b = a.copy()
        for _ in range(rng.integers(1, 4)):
            b[rng.integers(0, 37), rng.integers(0, 53), rng.integers(0, 8)] ^= 1 << int(rng.integers(0, 8))
        ys, xs = np.nonzero((a != b).any(axis=2))
        want = (xs.min(), ys.min(), xs.max() - xs.min() + 1, ys.max() - ys.min() + 1)
        got = rawdiff.changed_box(a.tobytes(), b.tobytes(), 53, 37, 8)
        ok = ok and tuple(int(v) for v in want) == got
        x, y, w, h = got
        ok = ok and rawdiff.crop(b.tobytes(), 53, 8, got) == b[y:y + h, x:x + w].tobytes()
    check('box matches numpy + crop', ok)

    # RenderDoc format names
    d32s8 = np.zeros((2, 3, 2), np.uint32)
    d32s8[..., 0] = np.float32(0.75).view(np.uint32)
    d32s8[..., 1] = 0x81
    ch = ddsio.decode_pixels('D32S8_TYPELESS', d32s8.tobytes(), 3, 2)
    check('D32S8 alias', float(ch['Z'][1, 2]) == 0.75 and int(ch['S'][0, 0]) == 0x81)
    ch = ddsio.decode_pixels('B8G8R8A8_TYPELESS', bytes([10, 20, 30, 40]), 1, 1)
    check('BGRA typeless alias', [round(float(ch[c][0, 0]) * 255) for c in 'RGBA'] == [30, 20, 10, 40])
    check('texel values', rdcdigest.texel_values('R32G32B32A32_FLOAT', struct.pack('<4f', 1.5, 2, 3, 4).hex()) ==
          [[1.5, 2.0, 3.0, 4.0]])

    # contributions: a half target, before/after crops -> difference EXR (half), stats, thumbnail, threshold
    cap = os.path.join(work, 'cap')
    os.makedirs(os.path.join(cap, 'contrib'), exist_ok=True)
    before = np.zeros((4, 5, 4), np.float16)
    after = before.copy()
    after[1, 2] = (0.5, 0.25, 0.0, 1.0)
    after[3, 4] = (0.0, 0.0, 0.001, 0.0)                       # a tiny change at the box corner
    open(os.path.join(cap, 'contrib', '7_0.raw'), 'wb').write(before.tobytes() + after.tobytes())
    open(os.path.join(cap, 'contrib', '8_0.raw'), 'wb').write(before.tobytes() + after.tobytes())
    man = {'draws': [{'eid': 7, 'contrib': [{'slot': 0, 'format': 'R16G16B16A16_FLOAT', 'box': [10, 20, 5, 4],
                                             'raw': '7_0.raw'}]},
                     {'eid': 8, 'contrib': [{'slot': 0, 'format': 'R16G16B16A16_FLOAT', 'box': [10, 20, 5, 4],
                                             'raw': '8_0.raw'}]}]}
    n, _ = rdcdigest.convert_contribs(cap, {'draws': man['draws'][:1]})
    c = man['draws'][0]['contrib'][0]
    e = ddsio.read_exr(os.path.join(cap, 'contrib', c['exr']))
    check('contrib exr', n == 1 and e['R'].dtype == np.float16 and float(e['R'][1, 2]) == 0.5 and
          float(e['B'][3, 4]) == float(np.float16(0.001)) and c['pixels'] == 2 and abs(c['sum']['G'] - 0.25) < 1e-9)
    check('contrib thumbnail', os.path.exists(os.path.join(cap, 'contrib', c['png'])) and
          not os.path.exists(os.path.join(cap, 'contrib', '7_0.raw')))
    rdcdigest.convert_contribs(cap, {'draws': man['draws'][1:]}, 'float', 0.01)
    c = man['draws'][1]['contrib'][0]
    e = ddsio.read_exr(os.path.join(cap, 'contrib', c['exr']))
    check('contrib threshold box', c['box'] == [12, 21, 1, 1] and e['R'].dtype == np.float32 and e['R'].shape == (1, 1))

    # dynamic snapshots: float -> EXR (exact), 8-bit -> PNG with the stored bytes
    store = os.path.join(work, 'store')
    os.makedirs(os.path.join(store, 'blobs', 'dynamic'), exist_ok=True)
    hf = np.array([[1.5, -2.0], [65504.0, 0.0]], np.float16)
    rgba = np.stack([hf] * 4, -1)
    open(os.path.join(store, 'blobs', 'dynamic', 'aa.dds'), 'wb').write(dds_dx10(10, 2, 2, 1, rgba.tobytes()))
    bgra = np.array([[[1, 2, 3, 4], [5, 6, 7, 8]]], np.uint8)
    open(os.path.join(store, 'blobs', 'dynamic', 'bb.dds'), 'wb').write(dds_dx10(87, 2, 1, 1, bgra.tobytes()))
    man = {'blobs': {'dynamic': ['aa', 'bb']}, 'blob_stats': {'bytes_new': {'dynamic': 1000}}}
    n = rdcdigest.convert_dynamic(store, man)
    e = ddsio.read_exr(os.path.join(store, 'blobs', 'dynamic', 'aa.exr'))
    from PIL import Image
    im = np.asarray(Image.open(os.path.join(store, 'blobs', 'dynamic', 'bb.png')))
    check('dynamic exr/png exact', n == 2 and np.array_equal(e['G'], hf) and im[0, 1].tolist() == [7, 6, 5, 8] and
          not os.path.exists(os.path.join(store, 'blobs', 'dynamic', 'aa.dds')))

    # post-VS: clip -> pixels, and instance grouping of a stored blob
    clip = np.array([[0.0, 0.0, 0.5, 1.0], [-2.0, 2.0, 0.0, 2.0]], np.float32)
    px, py, z = rdcdigest.screen_of(clip, [10, 20, 100, 50, 0, 1])
    check('screen_of', px.tolist() == [60.0, 10.0] and py.tolist() == [45.0, 20.0] and z.tolist() == [0.5, 0.0])
    os.makedirs(os.path.join(store, 'blobs', 'postvs'), exist_ok=True)
    verts = np.arange(3 * 4 * 6, dtype=np.float32).reshape(3, 4, 6)       # 3 instances x 4 vertices x 24 bytes
    open(os.path.join(store, 'blobs', 'postvs', 'cc.bin'), 'wb').write(verts.tobytes())
    m = {'tables': {'postvs_layout': {'L': [{'name': 'SV_Position', 'index': 0, 'offset': 0, 'comps': 4},
                                            {'name': 'TEXCOORD', 'index': 0, 'offset': 16, 'comps': 2}]}}}
    r = {'postvs': {'vs': {'vertex': 'cc', 'stride': 24, 'vertices': 4, 'inst_stride': 96, 'layout': 'L'}}}
    _, lay, f = rdcdigest.postvs_data(store, m, r)
    check('postvs grouping', f.shape == (3, 4, 6) and f[2, 3, 5] == 71 and lay[1]['offset'] == 16)
    # a GPU sprite tile (2026-11-26): 16 quads per instance (64 vertices, 96 indices) is read per quad, a CPU sprite
    # (one quad), a mesh instance (130 vertices, 384 indices) or a non-instanced draw stays per instance
    k = rdcdigest.quads_per_instance
    check('postvs: a GPU sprite tile holds 16 quads per instance',
          k({'inst_stride': 6400, 'vertices': 64, 'num_indices': 96}) == 16)
    check('postvs: one quad, a mesh or a non-instanced draw is one row per instance',
          [k({'inst_stride': 400, 'vertices': 4, 'num_indices': 6}),
           k({'inst_stride': 0, 'vertices': 130, 'num_indices': 384}),
           k({'inst_stride': 9000, 'vertices': 130, 'num_indices': 384}),
           k({'vertices': 64, 'num_indices': 96}), k(None)] == [1, 1, 1, 1, 1])
    tile = np.zeros((2, 8, 4), np.float32)                                 # 2 instances x 2 quads x 4 vertices
    tile[..., 3] = 1.0
    for q in range(4):
        tile.reshape(-1, 4, 4)[q, :, 0] = [q * 0.1, q * 0.1 + 0.02, q * 0.1, q * 0.1 + 0.02]
    open(os.path.join(store, 'blobs', 'postvs', 'tile.bin'), 'wb').write(tile.tobytes())
    tm = {'tables': {'postvs_layout': {'T': [{'name': 'SV_Position', 'index': 0, 'offset': 0, 'comps': 4,
                                              'type': 'Float', 'system': 'Position'}]}},
          'draws': [{'eid': 5, 'viewport': [0, 0, 1000, 1000, 0, 1],
                     'postvs': {'vs': {'vertex': 'tile', 'stride': 16, 'vertices': 8, 'num_indices': 12,
                                       'inst_stride': 128, 'layout': 'T'}}}]}
    import io
    import contextlib
    from types import SimpleNamespace
    out = io.StringIO()
    old_load, old_find = rdcdigest.load, rdcdigest.find_row
    rdcdigest.load = lambda s, c: tm
    rdcdigest.find_row = lambda m_, e, c: m_['draws'][0]
    try:
        for per in (False, True):
            with contextlib.redirect_stdout(out):
                rdcdigest.postvs(SimpleNamespace(store=store, capture='c', eid=5, gs=False, group=None,
                                                 per_instance=per, attr=None, limit=40, csv=None))
    finally:
        rdcdigest.load, rdcdigest.find_row = old_load, old_find
    txt = out.getvalue()
    check('postvs: a tile draw prints one row per quad by default and says so, --per-instance one per instance',
          'each instance holds 2 quads' in txt and '4 group of 4(s)' in txt and '2 instance(s)' in txt, txt)

    # Niagara particle data: SoA at a stride wider than the particle count, an unbound attribute (-1), one in
    # the half buffer (top bit set), and the spin between Rotation and PrevRotation.
    os.makedirs(os.path.join(store, 'blobs', 'buffers'), exist_ok=True)
    stride, comps = 3, 11                                  # 2 particles live in 3-wide columns
    fl = np.full((comps, stride), -9, np.float32)
    fl[0:3, 0], fl[0:3, 1] = [1, 2, 3], [4, 5, 6]          # Position (offset 0)
    fl[3:7, 0] = fl[3:7, 1] = [0, 0, 0, 1]                 # Rotation (offset 3): identity
    fl[7:11, 0] = [0, 0, 0, 1]                             # PrevRotation (offset 7): identity, then
    fl[7:11, 1] = [0, 0, np.sin(np.pi / 4), np.cos(np.pi / 4)]  # 90 degrees about z
    open(os.path.join(store, 'blobs', 'buffers', 'nf.bin'), 'wb').write(fl.tobytes())
    hl = np.zeros((3, stride), np.float16)
    hl[0:3, 1] = [0.5, 0.25, 2]                            # Scale (half, offset 0) of particle 1
    open(os.path.join(store, 'blobs', 'buffers', 'nh.bin'), 'wb').write(hl.tobytes())
    m = {'tables': {'cbvars': {'V': {'NiagaraMeshVF': {
        'NiagaraFloatDataStride': stride, 'PositionDataOffset': 0, 'RotationDataOffset': 3,
        'PrevRotationDataOffset': 7, 'ScaleDataOffset': -2147483648, 'ColorDataOffset': -1}}}}}
    r = {'instances': 2, 'shaders': {'vs': {
        'cbuffers': [{'name': 'NiagaraMeshVF', 'vars': 'V'}],
        'srvs': [{'name': 'NiagaraMeshVF_NiagaraParticleDataFloat', 'hash': 'nf'},
                 {'name': 'NiagaraMeshVF_NiagaraParticleDataHalf', 'hash': 'nh'}]}}}
    V, a = rdcdigest.niagara_data(store, m, r)
    spin = rdcdigest.quat_degrees(a['rotation'], a['prev_rotation'])
    check('niagara SoA decode', a['position'].tolist() == [[1, 2, 3], [4, 5, 6]] and 'color' not in a and
          a['scale'][1].tolist() == [0.5, 0.25, 2] and np.allclose(spin, [0, 90], atol=1e-3),
          '%s %s %s' % (a.get('position'), a.get('scale'), spin))
    check('niagara non-Niagara draw', rdcdigest.niagara_data(store, m, {'shaders': {'vs': {}}}) == (None, None))
    check('niagara: a reflected draw keeps the reflection path', '_vf' not in V)
    niagara_ue56_no_tools()
    niagara_ue56(store)
    niagara_reflected_order(store)
    niagara_ribbon(store)
    niagara_ue56_ribbon_guard(store)
    # --dedup: a capture file equal to a blob becomes a hard link; rewriting it later (write_exr) never touches the blob
    ds = os.path.join(work, 'dedup')
    if os.path.exists(ds):
        shutil.rmtree(ds)
    os.makedirs(os.path.join(ds, 'blobs', 'dynamic'))
    os.makedirs(os.path.join(ds, 'captures', 'c1', 'rt'))
    big = {'R': np.arange(512 * 600, dtype=np.float32).reshape(512, 600)}
    blob = os.path.join(ds, 'blobs', 'dynamic', 'dd.exr')
    rt = os.path.join(ds, 'captures', 'c1', 'rt', '1_after.exr')
    other = os.path.join(ds, 'captures', 'c1', 'rt', '2_after.exr')
    ddsio.write_exr(blob, big)
    ddsio.write_exr(rt, big)
    ddsio.write_exr(other, {'R': big['R'] + 1})
    rdcdigest.dedup_store(ds, min_bytes=1)
    check('dedup links equal files only', os.path.samefile(blob, rt) and not os.path.samefile(blob, other))
    ddsio.write_exr(rt, {'R': big['R'] * 2})
    check('rewrite breaks the link, blob unchanged', not os.path.samefile(blob, rt) and
          np.array_equal(ddsio.read_exr(blob)['R'], big['R']) and np.array_equal(ddsio.read_exr(rt)['R'], big['R'] * 2))

    # clock: the View buffer is found by its rotation, steps and casts follow the clock, not the capture names
    cs = os.path.join(work, 'clockstore')

    def view_manifest(t, rotation=True):
        raw = bytearray(4096)
        if rotation:
            struct.pack_into('<16f', raw, 192, 0, 1, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 1)
        struct.pack_into('<f', raw, 2136, t)
        return {'tables': {'cbdata': {'k': raw.hex()}}, 'draws': [
            {'eid': 5, 'keep': False, 'shaders': {'vs': {'cbuffers': [{'data': 'k'}]}}},
            {'eid': 9, 'keep': True, 'shaders': {'ps': {'cbuffers': [{'data': None}]}, 'vs': {'cbuffers': [{'data': 'k'}]}}}]}

    for cid, t, rot in (('c10', 419.25, True), ('c2', 419.0, True), ('c30', 430.0, True), ('c4', 1.0, False)):
        os.makedirs(os.path.join(cs, 'captures', cid))
        json.dump(view_manifest(t, rot), open(os.path.join(cs, 'captures', cid, 'manifest.json'), 'w'))
    check('view buffer: kept draw, by rotation', rdcdigest.view_buffer(view_manifest(1.0))[0] == 9)
    check('view buffer: none without a rotation', rdcdigest.view_buffer(view_manifest(1.0, False)) == (None, None))
    # a short buffer with a rotation at byte 192 binds before the View in OT2 captures (one study capture): skipped
    short = bytearray(256)
    struct.pack_into('<16f', short, 192, 0, 1, 0, 0, 0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 1)
    vm = view_manifest(7.5)
    vm['tables']['cbdata']['s'] = short.hex()
    vm['draws'].insert(0, {'eid': 3, 'keep': True, 'shaders': {'vs': {'cbuffers': [{'data': 's'}]}}})
    eid_, raw_ = rdcdigest.view_buffer(vm)
    check('view buffer: a 256-byte rotation buffer before the View is skipped',
          eid_ == 9 and struct.unpack_from('<f', raw_, 2136)[0] == 7.5)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rdcdigest.clock(argparse.Namespace(store=cs, capture=None, offset=2136, cast_gap=3.0, find=False, json=True))
    text = out.getvalue()
    rows = json.loads(text[text.index('['):])
    check('clock: order, step and casts', [(r['capture'], r['cast']) for r in rows] == [('c2', 1), ('c10', 1), ('c30', 2)] and
          abs(rows[1]['step'] - .25) < 1e-6 and rows[0]['step'] is None, rows)
    check('clock: a capture without a View buffer is reported', 'c4: no kept draw' in text, text)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rdcdigest.clock(argparse.Namespace(store=cs, capture=['c2', 'c10', 'c30'], offset=2136, cast_gap=3.0, find=True, json=False))
    check('clock --find lists the rising float', re.search(r'^\s+2136\s', out.getvalue(), re.M) is not None, out.getvalue())
    # 2026-12-05: TS (UE 4.27) read at the BD2 offset gave 0.0123 for three captures, one cast, no error. An offset
    # whose value is under a second, or equal in two captures, is refused and names --find.
    def refused(offset, capture=None):
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rdcdigest.clock(argparse.Namespace(store=cs, capture=capture, offset=offset, cast_gap=3.0, find=False, json=True))
        except SystemExit as e:
            return str(e.code)
        return None
    msg = refused(2140)
    check('clock: an offset reading 0 in every capture is refused, naming --find',
          msg is not None and 'NOT A CLOCK at offset 2140' in msg and '--find' in msg and 'TS 2280' in msg, msg)
    for cid, t in (('d1', 0.0123), ('d2', 0.0123), ('d3', 400.0), ('d4', 400.0)):
        os.makedirs(os.path.join(cs, 'captures', cid))
        json.dump(view_manifest(t), open(os.path.join(cs, 'captures', cid, 'manifest.json'), 'w'))
    msg = refused(2136, ['d1', 'd2'])
    check('clock: a value of 1 s or less is refused', msg is not None and 'read 1 s or less' in msg, msg)
    msg = refused(2136, ['d3', 'd4'])
    check('clock: two captures with the same value are refused', msg is not None and 'd3 = d4' in msg, msg)
    check('clock: a real clock is not refused', refused(2136, ['c2', 'c10', 'c30']) is None)
    # one equal pair among rising clocks = one capture twice (one skill's sphere_r5 / r6): warned, not refused
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        msg = refused(2136, ['c2', 'c10', 'c30', 'd3', 'd4'])
    check('clock: a copy among real clocks is warned, not refused',
          msg is None and 'WARNING: d3 = d4 read the same game time' in err.getvalue(), (msg, err.getvalue()))

    # camera: a synthetic UE View buffer 3 deg down; a level ring 300 cm below the camera's height, 3000 cm ahead,
    # projected with it, comes back at its own angle (asin(300 / distance)), level, at its radius
    pitch = np.radians(3.0)
    Rv = np.array([[0, 1, 0], [np.sin(pitch), 0, np.cos(pitch)], [np.cos(pitch), 0, -np.sin(pitch)]])  # right, up, forward
    sx, sy = 3.5, 6.2222
    raw = bytearray(8192)
    for i in range(3):
        struct.pack_into('<4f', raw, 192 + 16 * i, *Rv.T[i], 0)
    for i, row in enumerate(((sx, 0, 0, 0), (0, sy, 0, 0), (0, 0, 0, 1), (0, 0, 10, 0))):
        struct.pack_into('<4f', raw, 448 + 16 * i, *row)
    ring = np.array([[3000 + 200 * np.cos(t), 200 * np.sin(t), -300] for t in np.linspace(0, 2 * np.pi, 48, endpoint=False)])
    v = ring @ Rv.T
    clip = np.stack([v[:, 0] * sx, v[:, 1] * sy, np.full(len(v), 10.0), v[:, 2]], 1).astype('<f4')
    st = os.path.join(work, 'camstore')
    os.makedirs(os.path.join(st, 'captures', 'cam1'))
    os.makedirs(os.path.join(st, 'blobs', 'postvs'))
    clip.tofile(os.path.join(st, 'blobs', 'postvs', 'ring.bin'))
    small = bytearray(256)
    struct.pack_into('<9f', small, 192, 1, 0, 0, 0, 1, 0, 0, 0, 1)
    man = {'tables': {'cbdata': {'s': small.hex(), 'v': raw.hex()}, 'postvs_layout': {'L': []}}, 'draws': [
        {'eid': 3, 'kind': 'draw', 'shaders': {'vs': {'cbuffers': [{'data': 's'}]}}},
        {'eid': 7, 'kind': 'draw', 'indices': 1008, 'keep': True, 'shaders': {'vs': {'cbuffers': [{'data': 'v'}]}},
         'postvs': {'vs': {'vertex': 'ring', 'stride': 16, 'vertices': 48, 'layout': 'L'}}}]}
    json.dump(man, open(os.path.join(st, 'captures', 'cam1', 'manifest.json'), 'w'))
    cam = rdcdigest.view_camera(man)
    check('camera: the View buffer by rotation and perspective, not a 256-byte rotation', cam is not None and cam[0] == 7, cam)
    s = rdcdigest.seen_from(rdcdigest.camera_relative(clip, cam))
    want = np.degrees(np.arcsin(300 / np.linalg.norm([3000, 0, 300])))
    check('camera: a level ring comes back at its angle, level, at its radius',
          abs(s['angle'] - want) < 0.01 and s['lean'] < 0.01 and abs(s['radius'] - 200) < 0.1, (s, want))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rdcdigest.camera(argparse.Namespace(store=st, capture=None, indices='1008', eid=None))
    text = out.getvalue()
    check('camera command: pitch, field and the suggested --view-pitch',
          'pitch   3.00 deg down' in text and 'vertical field 18.26' in text and '--view-pitch -6' in text, text)

    import index_tests
    index_tests.run(work, check, dds_dx10)

    # 2026-11-25: --ps-list with the export's own ShaderIndex.csv (no checksums) kept no masked draw, silently
    import csv as _csv
    good, bad = os.path.join(work, 'index-good.csv'), os.path.join(work, 'index-hlsl-only.csv')
    with open(good, 'w', newline='', encoding='utf-8') as f:
        w = _csv.DictWriter(f, fieldnames=['Material', 'Stages', 'DXBCChecksum'])
        w.writeheader()
        w.writerow({'Material': 'A', 'Stages': 'SF_Pixel', 'DXBCChecksum': 'AB12'})
        w.writerow({'Material': 'A', 'Stages': 'SF_Vertex', 'DXBCChecksum': 'CD34'})
    with open(bad, 'w', newline='', encoding='utf-8') as f:
        w = _csv.DictWriter(f, fieldnames=['Material', 'Stages', 'HLSLPath'])
        w.writeheader()
        w.writerow({'Material': 'A', 'Stages': 'SF_Pixel', 'HLSLPath': 'a.hlsl'})
    p = rdcdigest.ps_list_file(good, work)
    check('ps-list: a checksum index gives its pixel checksums only', open(p).read().split() == ['ab12'], open(p).read())
    try:
        rdcdigest.ps_list_file(bad, work)
        got = 'accepted'
    except SystemExit as e:
        got = str(e)
    check('ps-list: an index without DXBCChecksum is refused, not read as no masked draw',
          'DXBCChecksum' in got and 'index_ot2_shaders.py' in got, got)
    psreplay_checks()
    print('%d failure(s)' % len(FAILS))
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
