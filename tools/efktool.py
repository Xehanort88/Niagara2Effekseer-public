"""Which Niagara2Efk tool build a script runs (README § Two builds).

    import efktool
    efktool.DEFAULT                 # the build new effects are written with: 1.8 (src/Niagara2Efk1803, format 1810)
    efktool.pick(efk18)             # by a manifest's runtime.efk18 / a builder's --efk170
    efktool.for_file(effect)        # the build that keeps an existing .efkefc in its own format

Since 2026-11-27 new work is written by the 1.8 build: every project runs the 1.80.7 runtime, which plays both
formats, and the 1.80.7 editor opens both. The 1.70 build (src/Niagara2Efk, format 1710) stays for effects already
kept in that format: a manifest with `runtime.efk18: false`, a builder run with `--efk170`, and any edit of an existing
1.70-format file (`for_file`), so that an edit of a copy never changes its format on the way. The 1.70 build cannot
open a 1.8 file at all ("Version Error", exit 3); the 1.8 build opens a 1.70 file and saves it as 1.8.

Every Python tool takes its tool path from here, so retiring the 1.70 build later is a change to this file."""
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL_170 = ROOT / 'src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll'
TOOL_18 = ROOT / 'src/Niagara2Efk1803/bin/Release/net9.0/Niagara2Efk.dll'
DEFAULT = TOOL_18
LAST_170_BINARY = 1710      # the newest binary version the 1.70 build writes and loads


def pick(efk18=True):
    """The 1.8 build, or the 1.70 one for an explicit False."""
    return TOOL_170 if efk18 is False else TOOL_18


def label(tool):
    return '1.70e' if Path(tool) == TOOL_170 else '1.8'


def binary_version(efkefc):
    """The binary version an .efkefc was saved as (1710 from the 1.70 build, 1810 from the 1.8 one, lower from older
    editors): the int after 'SKFE' in its BIN_ chunk."""
    data = Path(efkefc).read_bytes()
    if data[:4] != b'EFKE':
        raise ValueError('%s is not an .efkefc (no EFKE magic)' % efkefc)
    off = 8
    while off + 8 <= len(data):
        tag, size = data[off:off + 4], struct.unpack_from('<i', data, off + 4)[0]
        if tag == b'BIN_':
            if data[off + 8:off + 12] != b'SKFE':
                break
            return struct.unpack_from('<i', data, off + 12)[0]
        off += 8 + size
    raise ValueError('%s has no BIN_ chunk with a version' % efkefc)


def for_file(efkefc):
    """The build that reads `efkefc` and saves it in the format it has: the 1.70 build up to binary 1710, the 1.8
    build above."""
    return TOOL_170 if binary_version(efkefc) <= LAST_170_BINARY else TOOL_18
