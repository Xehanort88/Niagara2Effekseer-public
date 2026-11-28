"""Read-only extractor for UE 5.x IoStore shader libraries (ShaderArchive-<lib>-<format>.ushaderbytecode).

A library is a ShaderCodeLibrary chunk holding an FIoStoreShaderCodeArchiveHeader (version 1): map hashes, shader
hashes, shader-group chunk ids, map entries, shader entries, group entries, shader indices. Each group is a ShaderCode
chunk of its own, compressed again inside the chunk (Oodle, through iostore.oodle_decompress) unless its
CompressedSize equals its UncompressedSize. Rewritten into tools/ on 2026-11-28 after the 2026-11-07 sweep deleted
the 2026-10-18 extractor (scratch scripts of an earlier study); it reproduces that
extraction's layout, which tools/niagara/gpulink.py --shader-libraries reads:

    <out>/<library>/<library>.ushaderbytecode   the library chunk as stored
    <out>/<library>/header.json                 the header (hashes as upper-case hex, entries unpacked)
    <out>/<library>/Shaders/<i>.pending.bin     shader i's code: its group's bytes from its offset to the next
                                                shader's offset in that group (or the group's end)
    <out>/<library>/Shaders/<i>.dxbc            the DXBC/DXIL container inside it (no file when there is none)
    <out>/summary.json                          [{library, container, shader_maps, shaders, groups, dxbc_written,
                                                  no_dxbc, problems}], sorted by library

A library found in several containers is taken from the one the game mounts last: patch containers (`_P`) over the
others, a higher patch number over a lower (the entry then gains `overrides`: the containers it shadows). Group
chunks are looked up in the library's own container first, then in the others. Never writes beside its inputs.

    python tools/iostore/shaderlib.py list <utoc or Paks folder> ...
    python tools/iostore/shaderlib.py extract <utoc or Paks folder> ... --out <folder> [--format PCD3D_SM5]
        [--only <library substring>] [--replace]       # --out must be new or empty unless --replace
    python tools/iostore/shaderlib.py find <utoc or Paks folder> ... --checksum <32 hex> [--format PCD3D_SM6]

`find` reads every shader of the matching libraries (nothing written) and prints those whose container checksum
(bytes 4..20 of the DXBC header, rdcdigest's `checksum`) matches, with their frequency and maps.
"""
import argparse
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import iostore as I  # noqa: E402

SUFFIX = '.ushaderbytecode'
FREQUENCIES = {0: 'VS', 1: 'MS', 2: 'AS', 3: 'PS', 4: 'GS', 5: 'CS', 6: 'RayGen', 7: 'RayMiss', 8: 'RayHitGroup',
               9: 'RayCallable', 10: 'WorkGraphRoot', 11: 'WorkGraphComputeNode'}     # UE 5.4-5.6 EShaderFrequency


def parse_header(b):
    """FIoStoreShaderCodeArchiveHeader bytes -> dict in header.json's key order (without Container/Library)."""
    r = I.Reader(b)
    version = r.u32()
    if version != 1:
        raise ValueError('shader library version %d, only version 1 is read' % version)

    def arr(size):
        n = r.u32()
        if n * size > len(b) - r.p:
            raise ValueError('truncated shader library header')
        return [r.take(size) for _ in range(n)]
    h = {'Version': version}
    h['ShaderMapHashes'] = [x.hex().upper() for x in arr(20)]
    h['ShaderHashes'] = [x.hex().upper() for x in arr(20)]
    h['ShaderGroupIoHashes'] = [x.hex().upper() for x in arr(12)]
    h['ShaderMapEntries'] = [dict(zip(('ShaderIndicesOffset', 'NumShaders'), struct.unpack('<2I', x))) for x in arr(8)]
    entries = []
    for x in arr(8):                    # uint64 bitfield: Frequency:4 | ShaderGroupIndex:30 | UncompressedOffsetInGroup:30
        v = struct.unpack('<Q', x)[0]
        entries.append({'Frequency': v & 0xF, 'ShaderGroupIndex': (v >> 4) & 0x3FFFFFFF,
                        'UncompressedOffsetInGroup': v >> 34})
    h['ShaderEntries'] = entries
    h['ShaderGroupEntries'] = [dict(zip(('ShaderIndicesOffset', 'NumShaders', 'UncompressedSize', 'CompressedSize'),
                                        struct.unpack('<4I', x))) for x in arr(16)]
    h['ShaderIndices'] = [struct.unpack('<I', x)[0] for x in arr(4)]
    h['_trailing_bytes'] = len(b) - r.p
    if len(h['ShaderHashes']) != len(h['ShaderEntries']) or len(h['ShaderMapHashes']) != len(h['ShaderMapEntries']) \
            or len(h['ShaderGroupIoHashes']) != len(h['ShaderGroupEntries']):
        raise ValueError('shader library header arrays disagree in length')
    return h


def priority(utoc):
    """Mount order key: later wins. Plain containers first, then `_P` patches by their number."""
    m = re.search(r'_(\d+)_P$', Path(utoc).stem)
    if m:
        return (1, int(m.group(1)))
    return (1, -1) if Path(utoc).stem.endswith('_P') else (0, 0)


def containers(paths):
    """utoc paths from files and folders (a folder: its own *.utoc, not subfolders such as ~mods)."""
    out = []
    for p in paths:
        p = Path(p)
        out += sorted(p.glob('*.utoc')) if p.is_dir() else [p]
    return out


class Set:
    """The given containers, opened once; libraries by name (the winning container's) and group lookup."""

    def __init__(self, paths, fmt=None):
        self.tocs = [I.Toc(u) for u in sorted(containers(paths), key=lambda u: (priority(u), u.name))]
        self.libs = {}                   # name -> [(toc, mount path)], lowest priority first
        for t in self.tocs:
            for f, i in t.files.items():
                if f.endswith(SUFFIX) and Path(f).name.startswith('ShaderArchive-') \
                        and (fmt is None or '-%s-' % fmt in Path(f).name):
                    if I.CHUNK_TYPES.get(t.chunk_type(i)) != 'ShaderCodeLibrary':
                        continue
                    self.libs.setdefault(Path(f).name[:-len(SUFFIX)], []).append((t, f))

    def group(self, home, chunk_id):
        """(bytes, toc) of a ShaderCode chunk: the library's own container first, then the latest mounted."""
        for t in [home] + [x for x in reversed(self.tocs) if x is not home]:
            i = t.index_of(chunk_id)
            if i is not None:
                return t.read(i), t
        return None, None


def group_code(raw, entry):
    """A group chunk's bytes -> its uncompressed code (Oodle unless both sizes are equal)."""
    if entry['CompressedSize'] == entry['UncompressedSize']:
        code = raw[:entry['UncompressedSize']]
    else:
        code = I.oodle_decompress(raw[:entry['CompressedSize']], entry['UncompressedSize'])
    if len(code) != entry['UncompressedSize']:
        raise ValueError('group is %d bytes, header says %d' % (len(code), entry['UncompressedSize']))
    return code


def slices(h, g, code):
    """{shader index: its bytes} of group g, each from its offset to the next one in the group."""
    e = h['ShaderGroupEntries'][g]
    members = h['ShaderIndices'][e['ShaderIndicesOffset']:e['ShaderIndicesOffset'] + e['NumShaders']]
    starts = sorted({h['ShaderEntries'][s]['UncompressedOffsetInGroup'] for s in members})
    ends = dict(zip(starts, starts[1:] + [len(code)]))
    return {s: code[h['ShaderEntries'][s]['UncompressedOffsetInGroup']:ends[h['ShaderEntries'][s]['UncompressedOffsetInGroup']]]
            for s in members}


def dxbc_of(code):
    """The DXBC/DXIL container inside a shader's code, or None (the size field must fit)."""
    k = code.find(b'DXBC')
    if k < 0 or len(code) < k + 28:
        return None
    size = struct.unpack_from('<I', code, k + 24)[0]
    return code[k:k + size] if 28 <= size <= len(code) - k else None


def shaders(s, name):
    """Yield (header, toc, shader index, code) for every shader of library `name`, with a problem list per group."""
    t, mount = s.libs[name][-1]
    h = parse_header(t.read(t.files[mount]))
    for g, e in enumerate(h['ShaderGroupEntries']):
        raw, _ = s.group(t, bytes.fromhex(h['ShaderGroupIoHashes'][g]))
        if raw is None:
            yield h, t, g, None, 'group %d: chunk %s not in any container' % (g, h['ShaderGroupIoHashes'][g])
            continue
        try:
            code = group_code(raw, e)
        except (ValueError, RuntimeError) as x:
            yield h, t, g, None, 'group %d: %s' % (g, x)
            continue
        for si, c in sorted(slices(h, g, code).items()):
            yield h, t, si, c, None


def extract_library(s, name, out):
    t, mount = s.libs[name][-1]
    raw = t.read(t.files[mount])
    h = parse_header(raw)
    d = Path(out) / name
    (d / 'Shaders').mkdir(parents=True, exist_ok=True)
    (d / (name + SUFFIX)).write_bytes(raw)
    head = dict(h, Container=t.path.name, Library=mount)
    (d / 'header.json').write_text(json.dumps(head), encoding='utf-8')
    written, none, problems, seen = 0, 0, [], set()
    for _, _, si, code, problem in shaders(s, name):
        if problem:
            problems.append(problem)
            continue
        seen.add(si)
        (d / 'Shaders' / ('%d.pending.bin' % si)).write_bytes(code)
        x = dxbc_of(code)
        if x is None:
            none += 1
            continue
        (d / 'Shaders' / ('%d.dxbc' % si)).write_bytes(x)
        written += 1
    missing = len(h['ShaderEntries']) - len(seen)
    if missing and not problems:
        problems.append('%d shader(s) in no group' % missing)
    entry = {'library': name, 'container': t.path.name, 'shader_maps': len(h['ShaderMapHashes']),
             'shaders': len(h['ShaderEntries']), 'groups': len(h['ShaderGroupEntries']), 'dxbc_written': written,
             'no_dxbc': none, 'problems': problems}
    if len(s.libs[name]) > 1:
        entry['overrides'] = [x.path.name for x, _ in s.libs[name][:-1]]
    return entry


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    for c in ('list', 'extract', 'find'):
        p = sub.add_parser(c)
        p.add_argument('containers', nargs='+', help='.utoc files or Paks folders')
        p.add_argument('--format', default=None if c == 'list' else ('PCD3D_SM6' if c == 'find' else 'PCD3D_SM5'),
                       help='shader format in the library name (extract: PCD3D_SM5, find: PCD3D_SM6)')
        p.add_argument('--only', action='append', default=[], help='library name substring (repeatable)')
        if c == 'extract':
            p.add_argument('--out', required=True)
            p.add_argument('--replace', action='store_true', help='write into a folder that is not empty')
        if c == 'find':
            p.add_argument('--checksum', required=True, help='32 hex digits: DXBC header bytes 4..20')
    a = ap.parse_args(argv)
    s = Set(a.containers, a.format)
    names = sorted(n for n in s.libs if not a.only or any(o in n for o in a.only))
    if a.cmd == 'list':
        for n in names:
            print('%-60s %s' % (n, ' < '.join(t.path.name for t, _ in s.libs[n])))
        print('%d librar%s' % (len(names), 'y' if len(names) == 1 else 'ies'))
        return 0
    if a.cmd == 'find':
        want = a.checksum.lower()
        if not re.fullmatch('[0-9a-f]{32}', want):
            ap.error('--checksum takes 32 hex digits')
        hits, count, problems = 0, 0, 0
        for n in names:
            maps_of = None
            for h, t, si, code, problem in shaders(s, n):
                if problem:
                    problems += 1
                    print('PROBLEM %s: %s' % (n, problem))
                    continue
                count += 1
                x = dxbc_of(code)
                if x is None or x[4:20].hex() != want:
                    continue
                if maps_of is None:
                    maps_of = {}
                    for m, e in enumerate(h['ShaderMapEntries']):
                        for k in h['ShaderIndices'][e['ShaderIndicesOffset']:e['ShaderIndicesOffset'] + e['NumShaders']]:
                            maps_of.setdefault(k, []).append(h['ShaderMapHashes'][m])
                hits += 1
                print('FOUND %s shader %d (%s, %d bytes, hash %s) in %s; maps %s' % (
                    n, si, FREQUENCIES.get(h['ShaderEntries'][si]['Frequency'], '?'), len(x), h['ShaderHashes'][si],
                    t.path.name, ', '.join(maps_of.get(si, [])) or 'none'))
        print('%s: %d match(es) among %d shaders of %d librar%s%s' % (
            want, hits, count, len(names), 'y' if len(names) == 1 else 'ies',
            ', %d problem(s)' % problems if problems else ''))
        return 0 if hits else 1
    out = Path(a.out)
    for t in s.tocs:
        if out.resolve() == t.path.parent.resolve() or t.path.parent.resolve() in out.resolve().parents:
            ap.error('--out must not be inside a container folder (%s)' % t.path.parent)
    if out.is_dir() and any(out.iterdir()) and not a.replace:
        ap.error('%s is not empty: pick a new folder, or pass --replace to write over it' % out)
    out.mkdir(parents=True, exist_ok=True)
    summary = []
    for n in names:
        e = extract_library(s, n, out)
        summary.append(e)
        print('%s: %d maps, %d shaders, %d groups, %d DXBC, %d without%s' % (
            n, e['shader_maps'], e['shaders'], e['groups'], e['dxbc_written'], e['no_dxbc'],
            ', %d problem(s)' % len(e['problems']) if e['problems'] else ''))
    # CRLF, as the 2026-10-18 extraction wrote it on Windows, so a re-extraction compares byte for byte
    with open(out / 'summary.json', 'w', encoding='utf-8', newline='\r\n') as f:
        f.write(json.dumps(summary, indent=1))
    bad = sum(len(e['problems']) for e in summary)
    print('%d librar%s, %d shaders, %d DXBC written, %d problem(s) -> %s' % (
        len(summary), 'y' if len(summary) == 1 else 'ies', sum(e['shaders'] for e in summary),
        sum(e['dxbc_written'] for e in summary), bad, out / 'summary.json'))
    return 1 if bad or not summary else 0


if __name__ == '__main__':
    sys.exit(main())
