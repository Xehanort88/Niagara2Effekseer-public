"""Tests for tools/iostore (iostore.py, stringtable.py, shaderlib.py) on synthetic containers built here: no game data.
    python tools/iostore/test_iostore.py --work out/tests/iostore
Builds a one-file, uncompressed, indexed .utoc/.ucas with a string-table-like package in it, then checks the TOC,
the directory index, chunk reads across two blocks, the string-table scan, the refusal of an encrypted or foreign
file, and the list/extract commands. shaderlib: a base container with every shader group and a patch container
with the current library header (the UE 5.6 study game's layout), extracted with a zlib stand-in for Oodle and read back through
tools/niagara/gpulink.py's Archive. Ends with 'N passed, M failed'.
"""
import argparse
import io
import json
import shutil
import struct
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import iostore as I  # noqa: E402
import stringtable as ST  # noqa: E402

RESULTS = []
NONE = 0xFFFFFFFF


def check(name, ok, detail=''):
    RESULTS.append(bool(ok))
    print('%s %s%s' % ('PASS' if ok else 'FAIL', name, '' if ok else '  ' + str(detail)))


def fstring(s):
    try:
        b = s.encode('ascii') + b'\0'
        return struct.pack('<i', len(b)) + b
    except UnicodeEncodeError:
        b = s.encode('utf-16-le') + b'\0\0'
        return struct.pack('<i', -(len(b) // 2)) + b


def package_bytes():
    """A fake StringTable package: filler, then key/value FStrings (one ANSI value, two UTF-16)."""
    body = b'\x07' * 37 + fstring('ST_SkillName') + b'\x00' * 9
    for k, v in (('SkillName000002', 'スキルアルファ'), ('SkillName000001', 'スキルベータ'), ('SkillName100010', 'Potion')):
        body += fstring(k) + fstring(v) + b'\x01\x02'
    return body


def build(folder, data, block_size=64, flags=8):
    """<folder>/T.utoc + T.ucas: one chunk (`data`) split into uncompressed blocks, indexed as
    ../../../Game/UI/ST_SkillName.uasset."""
    blocks, ucas, off = [], b'', 0
    while off < len(data):
        part = data[off:off + block_size]
        blocks.append(off.to_bytes(5, 'little') + len(part).to_bytes(3, 'little') + len(part).to_bytes(3, 'little') + b'\0')
        ucas += part + b'\0' * (block_size - len(part))
        off += block_size
    d = fstring('../../../')
    dirs = [(NONE, 1, NONE, NONE), (0, 2, NONE, NONE), (1, NONE, NONE, 0)]      # root -> Game -> UI (one file)
    d += struct.pack('<i', len(dirs)) + b''.join(struct.pack('<4I', *x) for x in dirs)
    d += struct.pack('<i', 1) + struct.pack('<3I', 2, NONE, 0)
    names = ['Game', 'UI', 'ST_SkillName.uasset']
    d += struct.pack('<i', len(names)) + b''.join(fstring(s) for s in names)
    method_len = 32
    head = b'-==--==--==--==-' + struct.pack('<BBH', 3, 0, 0)
    head += struct.pack('<9I', 144, 1, len(blocks), 12, 1, method_len, block_size, len(d), 1)
    head += struct.pack('<Q', 0x1234) + b'\0' * 16 + struct.pack('<BBH', flags, 0, 0)
    head += struct.pack('<I', 0) + struct.pack('<Q', 0) + struct.pack('<I', 0)
    head += b'\0' * (144 - len(head))
    chunk_id = b'\x11' * 11 + bytes([1])                                         # ExportBundleData
    toc = head + chunk_id + (0).to_bytes(5, 'big') + len(data).to_bytes(5, 'big') + b''.join(blocks)
    toc += b'Oodle'.ljust(method_len, b'\0') + d
    (folder / 'T.utoc').write_bytes(toc)
    (folder / 'T.ucas').write_bytes(ucas)
    return folder / 'T.utoc'


def build_multi(folder, stem, chunks, files, block_size=64):
    """<folder>/<stem>.utoc + .ucas holding several uncompressed chunks [(12-byte chunk id, data)], each starting
    on a block; `files` {name: chunk index} are indexed under ../../../Game/Content/."""
    blocks, offlen, ucas = [], [], b''
    for _, data in chunks:
        offlen.append((len(ucas), len(data)))
        for off in range(0, max(len(data), 1), block_size):
            part = data[off:off + block_size]
            blocks.append(len(ucas).to_bytes(5, 'little') + len(part).to_bytes(3, 'little')
                          + len(part).to_bytes(3, 'little') + b'\0')
            ucas += part + b'\0' * (block_size - len(part))
    names = sorted(files)
    d = fstring('../../../')
    dirs = [(NONE, 1, NONE, NONE), (0, 2, NONE, NONE), (1, NONE, NONE, 0 if names else NONE)]  # root/Game/Content
    d += struct.pack('<i', len(dirs)) + b''.join(struct.pack('<4I', *x) for x in dirs)
    d += struct.pack('<i', len(names)) + b''.join(
        struct.pack('<3I', 2 + k, k + 1 if k + 1 < len(names) else NONE, files[n]) for k, n in enumerate(names))
    strings = ['Game', 'Content'] + names
    d += struct.pack('<i', len(strings)) + b''.join(fstring(s) for s in strings)
    method_len = 32
    head = b'-==--==--==--==-' + struct.pack('<BBH', 8, 0, 0)
    head += struct.pack('<9I', 144, len(chunks), len(blocks), 12, 1, method_len, block_size, len(d), 1)
    head += struct.pack('<Q', 0x99) + b'\0' * 16 + struct.pack('<BBH', 8, 0, 0)
    head += struct.pack('<I', 0) + struct.pack('<Q', 0) + struct.pack('<I', 0)
    head += b'\0' * (144 - len(head))
    toc = head + b''.join(c for c, _ in chunks)
    toc += b''.join(o.to_bytes(5, 'big') + n.to_bytes(5, 'big') for o, n in offlen) + b''.join(blocks)
    toc += b'Oodle'.ljust(method_len, b'\0') + d
    (folder / (stem + '.utoc')).write_bytes(toc)
    (folder / (stem + '.ucas')).write_bytes(ucas)
    return folder / (stem + '.utoc')


def dxbc(size, checksum):
    """A fake DXBC container: magic, 16-byte checksum, version 1, total size, filler."""
    return b'DXBC' + checksum + struct.pack('<II', 1, size) + bytes((7 * i) & 0xFF for i in range(size - 28))


def library_bytes(shader_maps, entries, groups, indices, version=1):
    """FIoStoreShaderCodeArchiveHeader bytes. entries [(freq, group, offset)], groups [(chunk id, ioff, n, usize,
    csize)], shader_maps [(hash, ioff, n)]; shader hashes are made up."""
    b = struct.pack('<I', version)
    b += struct.pack('<I', len(shader_maps)) + b''.join(h for h, _, _ in shader_maps)
    b += struct.pack('<I', len(entries)) + b''.join(bytes([0xA0 + i]) * 20 for i in range(len(entries)))
    b += struct.pack('<I', len(groups)) + b''.join(g[0] for g in groups)
    b += struct.pack('<I', len(shader_maps)) + b''.join(struct.pack('<2I', o, n) for _, o, n in shader_maps)
    b += struct.pack('<I', len(entries)) + b''.join(struct.pack('<Q', f | (g << 4) | (o << 34)) for f, g, o in entries)
    b += struct.pack('<I', len(groups)) + b''.join(struct.pack('<4I', *g[1:]) for g in groups)
    b += struct.pack('<I', len(indices)) + b''.join(struct.pack('<I', i) for i in indices)
    return b


def test_shaderlib(work):
    """A two-container game: base Game.utoc with an old library header and every group, patch Game_0_P.utoc with the
    current header and no groups (the UE 5.6 study game ships its libraries this way)."""
    import zlib
    import shaderlib as SL
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'niagara'))
    import gpulink  # noqa: E402
    folder = work / 'shaderlib'
    (folder / 'Paks').mkdir(parents=True)
    cs = [bytes([0x10 + i]) * 16 for i in range(4)]
    s0, s1, s2 = b'\x01' * 36 + dxbc(100, cs[0]) + b'opt0', b'\x02' * 20 + dxbc(80, cs[1]) + b'opt', \
        b'\x03' * 12 + dxbc(64, cs[2])
    g0 = s1 + s0 + s2                   # shader 0 sits after shader 1 in its group: slices go by offset, not index
    s3 = b'no container here, just bytes'
    s4 = b'\x05' * 8 + dxbc(90, cs[3])
    g1 = s3 + s4
    g1z = zlib.compress(g1)
    gid = [b'\x51' * 11 + b'\x09', b'\x52' * 11 + b'\x09', b'\x53' * 11 + b'\x09']
    maps = [(b'\xC0' * 20, 0, 3), (b'\xC1' * 20, 3, 2)]
    entries = [(3, 0, len(s1)), (0, 0, 0), (5, 0, len(s1) + len(s0)), (3, 1, 0), (5, 1, len(s3))]
    groups = [(gid[0], 5, 3, len(g0), len(g0)), (gid[1], 8, 2, len(g1), len(g1z))]
    indices = [0, 1, 2, 3, 4] + [1, 0, 2] + [3, 4]
    lib = library_bytes(maps, entries, groups, indices)
    old = library_bytes(maps[:1], entries[:3], [(gid[0], 3, 3, len(g0), len(g0))], [0, 1, 2, 1, 0, 2])
    name = 'ShaderArchive-Game-PCD3D_SM5-PCD3D_SM5'
    sm6 = 'ShaderArchive-Game-PCD3D_SM6-PCD3D_SM6'
    base = build_multi(folder / 'Paks', 'Game', [(b'\x41' * 11 + b'\x08', old), (gid[0], g0), (gid[1], g1z),
                                                 (b'\x42' * 11 + b'\x08', old)],
                       {name + '.ushaderbytecode': 0, sm6 + '.ushaderbytecode': 3})
    patch = build_multi(folder / 'Paks', 'Game_0_P', [(b'\x43' * 11 + b'\x08', lib)], {name + '.ushaderbytecode': 0})
    h = SL.parse_header(lib)
    check('shaderlib: header unpacks the shader entry bitfield',
          h['ShaderEntries'][2] == {'Frequency': 5, 'ShaderGroupIndex': 0, 'UncompressedOffsetInGroup': len(s1) + len(s0)}
          and h['ShaderGroupIoHashes'][1] == gid[1].hex().upper() and h['_trailing_bytes'] == 0, h['ShaderEntries'])
    try:
        SL.parse_header(library_bytes(maps, entries, groups, indices, version=2))
        check('shaderlib: a version 2 header is refused', False)
    except ValueError as e:
        check('shaderlib: a version 2 header is refused', 'version 2' in str(e), e)
    real = SL.I.oodle_decompress
    SL.I.oodle_decompress = lambda src, n: zlib.decompress(src)       # stands in for Oodle: no DLL needed
    try:
        out = folder / 'out'
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = SL.main(['extract', str(folder / 'Paks'), '--out', str(out)])
        summ = json.loads((out / 'summary.json').read_text(encoding='utf-8'))
        want = [{'library': name, 'container': 'Game_0_P.utoc', 'shader_maps': 2, 'shaders': 5, 'groups': 2,
                 'dxbc_written': 4, 'no_dxbc': 1, 'problems': [], 'overrides': ['Game.utoc']}]
        check('shaderlib: the patch header wins, groups come from the base container, SM6 left out',
              rc == 0 and summ == want, (rc, summ, buf.getvalue()))
        check('shaderlib: summary.json is CRLF as the 2026-10-18 extraction wrote it',
              b'\r\n' in (out / 'summary.json').read_bytes() and b'\n\n' not in (out / 'summary.json').read_bytes())
        sh = out / name / 'Shaders'
        pend = [(sh / ('%d.pending.bin' % i)).read_bytes() for i in range(5)]
        check('shaderlib: pending.bin is each shader\'s slice of its group (compressed group too)',
              pend == [s0, s1, s2, s3, s4], [len(p) for p in pend])
        check('shaderlib: .dxbc is the container inside, none for code without one',
              (sh / '0.dxbc').read_bytes() == dxbc(100, cs[0]) and not (sh / '3.dxbc').exists()
              and (sh / '4.dxbc').read_bytes() == dxbc(90, cs[3]))
        hj = json.loads((out / name / 'header.json').read_text(encoding='utf-8'))
        check('shaderlib: header.json keeps the key order and names container and library',
              list(hj)[-3:] == ['_trailing_bytes', 'Container', 'Library'] and hj['Container'] == 'Game_0_P.utoc'
              and hj['Library'] == '../../../Game/Content/%s.ushaderbytecode' % name
              and (out / name / (name + '.ushaderbytecode')).read_bytes() == lib, list(hj))
        arch = gpulink.Archive(out / name / 'header.json', out / name / (name + '.ushaderbytecode'))
        ok = arch.shaders_of(arch.maps[b'\xC1' * 20]) == [3, 4] and arch.code(2, None) == dxbc(64, cs[2])
        try:
            arch.code(0, None)
            ok = False
        except ValueError:
            pass
        check('shaderlib: gpulink.Archive reads the folder (maps, compute DXBC, non-compute refused)', ok)
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(buf):
            rc = SL.main(['extract', str(patch), '--out', str(out)])
        check('shaderlib: a folder that is not empty is refused', False, 'rc %s' % rc)
    except SystemExit as e:
        check('shaderlib: a folder that is not empty is refused', e.code == 2 and 'not empty' in buf.getvalue(), e)
    finally:
        SL.I.oodle_decompress = real
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = SL.main(['extract', str(patch), '--out', str(folder / 'alone')])
    summ = json.loads((folder / 'alone' / 'summary.json').read_text(encoding='utf-8'))
    check('shaderlib: groups in no given container are problems, exit 1',
          rc == 1 and len(summ[0]['problems']) == 2 and 'not in any container' in summ[0]['problems'][0], summ)
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = SL.main(['find', str(base), '--format', 'PCD3D_SM5', '--checksum', cs[2].hex()])
    check('shaderlib: find names the shader with that checksum',
          rc == 0 and 'FOUND %s shader 2 (CS' % name in buf.getvalue() and ('C0' * 20) in buf.getvalue(),
          buf.getvalue())
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = SL.main(['find', str(base), '--checksum', 'ee' * 16])
    check('shaderlib: find reads SM6 by default and exits 1 on no match',
          rc == 1 and '0 match(es) among 3 shaders of 1 library' in buf.getvalue(), buf.getvalue())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work', required=True)
    a = ap.parse_args()
    work = Path(a.work)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    test_shaderlib(work)
    data = package_bytes()
    utoc = build(work, data)
    t = I.Toc(utoc)
    check('toc: one entry, %d blocks' % len(t.blocks), t.entry_count == 1 and len(t.blocks) == (len(data) + 63) // 64)
    path = '../../../Game/UI/ST_SkillName.uasset'
    check('directory index names the file under its mount', t.files == {path: 0}, t.files)
    check('chunk type ExportBundleData', I.CHUNK_TYPES[t.chunk_type(0)] == 'ExportBundleData')
    check('read joins the blocks back', t.read(0) == data)
    ps = ST.pairs(t.read(0))
    want = [('SkillName000002', 'スキルアルファ'), ('SkillName000001', 'スキルベータ'), ('SkillName100010', 'Potion')]
    check('string table pairs (UTF-16 and ANSI values)', ps == want, ps)
    check('fstr refuses a non-string', ST.fstr(b'\xff\xff\xff\x7f' + b'\0' * 8, 0) == (None, 0))
    enc = work / 'enc'
    enc.mkdir()
    try:
        I.Toc(build(enc, data, flags=8 | 2))
        check('an encrypted container is refused', False)
    except ValueError as e:
        check('an encrypted container is refused', 'encrypted' in str(e), e)
    (work / 'x.utoc').write_bytes(b'not a toc' * 4)
    try:
        I.Toc(work / 'x.utoc')
        check('a foreign file is refused', False)
    except ValueError as e:
        check('a foreign file is refused', 'not a utoc' in str(e), e)
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = ST.main([str(utoc), 'ST_SkillName.uasset', 'アルファ'])
    out = buf.getvalue()
    check('stringtable command filters by value', rc == 0 and 'SkillName000002' in out and 'Potion' not in out, out)
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = I.main(['list', str(utoc), 'Skill'])
    check('list command', rc == 0 and path in buf.getvalue() and '1 of 1 files' in buf.getvalue(), buf.getvalue())
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = I.main(['extract', str(utoc), 'ST_Skill', '--out', str(work / 'x')])
    got = work / 'x' / 'Game/UI/ST_SkillName.uasset'
    check('extract command writes the package', rc == 0 and got.is_file() and got.read_bytes() == data, buf.getvalue())
    print('%d passed, %d failed' % (sum(RESULTS), len(RESULTS) - sum(RESULTS)))
    return 0 if all(RESULTS) else 1


if __name__ == '__main__':
    sys.exit(main())
