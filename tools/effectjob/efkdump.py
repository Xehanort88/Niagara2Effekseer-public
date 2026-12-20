"""Read `Niagara2Efk dump` output, whichever tool build printed it (README § Two builds).

    import efkdump
    nodes = efkdump.read(tool, 'Effect.efkefc')        # {tree path: Node}, in tree order
    nodes['0/1'].name, nodes['0/1']['CommonValues/GenerationTimeOffset']

The 1.8 core moved eight CommonValues settings into its Generation and Removal groups (src/Niagara2Efk/EfkCompat.cs
`Moved`), and `dump` prints a setting as the build's core saves it: `CommonValues/GenerationTime` from the 1.70 build
is `CommonValues/Generation/GenerationTime` from the 1.8 one. A reader that knows one spelling finds nothing in the
other build's dump and takes its default: tools/effectjob/trim.py read every spawn time and interval of a 1.8 build as
0, and the end cut removed 8 Charge layers of one skill m30 at frame 72 (2026-11-27).

So every Python reader of a dump goes through here. A Node holds each setting under its 1.70 name, the one `edit`
specs are written in (`edit` turns it into the build's own spelling on writing), and answers for either spelling:
node['CommonValues/Generation/GenerationTime'] and node['CommonValues/GenerationTime'] are the same value. Values are
the dump's raw text ('61', '[36..60]', 'true', 'fcurve[0:1 10:0]').

A setting missing in both spellings is still missing: a reader whose result hangs on it must refuse the node, never
take a default (`require`)."""
import re
import subprocess
from pathlib import Path

# 1.70 spelling, 1.8 spelling: a copy of EfkCompat.cs `Moved`, which test_effectjob.py compares with the C# table
MOVED = (
    ('CommonValues/GenerationTime', 'CommonValues/Generation/GenerationTime'),
    ('CommonValues/GenerationTimeOffset', 'CommonValues/Generation/GenerationTimeOffset'),
    ('CommonValues/RemoveWhenLifeIsExtinct', 'CommonValues/Removal/WhenLifeIsExtinct'),
    ('CommonValues/RemoveWhenParentIsRemoved', 'CommonValues/Removal/WhenParentIsRemoved'),
    ('CommonValues/RemoveWhenAllChildrenAreRemoved', 'CommonValues/Removal/WhenAllChildrenAreRemoved'),
    ('CommonValues/TriggerParam/ToStartGeneration', 'CommonValues/Generation/ToStartGeneration'),
    ('CommonValues/TriggerParam/ToStopGeneration', 'CommonValues/Generation/ToStopGeneration'),
    ('CommonValues/TriggerParam/ToRemove', 'CommonValues/Removal/TriggerToRemove'),
)


class DumpError(RuntimeError, ValueError):
    """A dump that could not be made or read."""


def _swap(key, frm, to):
    for pair in MOVED:
        a, b = pair[frm], pair[to]
        if key == a or key.startswith(a + '/'):      # whole path segments, as EfkCompat.NormalizePath
            return b + key[len(a):]
    return key


def canonical(key):
    """A dump or edit-spec key in its 1.70 spelling (a 1.8 spelling turned back, any other key as it is)."""
    return _swap(key, 1, 0) if isinstance(key, str) else key


def spelled18(key):
    """A key as the 1.8 build's dump prints it."""
    return _swap(key, 0, 1) if isinstance(key, str) else key


class Node(dict):
    """One node's settings, {1.70 key: raw value}, with its tree path and name. Lookups take either spelling."""

    def __init__(self, path, name):
        super().__init__()
        self.path, self.name = path, name

    def __getitem__(self, key):
        return super().__getitem__(canonical(key))

    def __contains__(self, key):
        return super().__contains__(canonical(key))

    def get(self, key, default=None):
        return super().get(canonical(key), default)


def parse(text, src='dump'):
    """{tree path: Node} of a dump's text, in tree order. Only the nodes ('### 0/4/1 Name'): the procedural-model and
    equation sections that follow them are not nodes. Raises DumpError when a node has one setting in both spellings
    with different values (no tool build prints that; a reader could not tell which one the file plays)."""
    nodes, cur = {}, None
    for line in text.splitlines():
        if line.startswith('### '):
            m = re.match(r'^### ([\d/]+) (.*)$', line)
            cur = None
            if m:
                cur = nodes[m.group(1)] = Node(m.group(1), m.group(2))
        elif cur is not None and ' = ' in line:
            k, v = line.split(' = ', 1)
            c = canonical(k)
            had = dict.get(cur, c)
            if had is not None and had != v and (c != k or spelled18(k) != k):
                raise DumpError('%s: node %s %s has %s in both spellings with two values (%s, %s)'
                                % (src, cur.path, cur.name, c, had, v))
            dict.setdefault(cur, c, v)
    return nodes


def require(nodes, keys, src='dump', what='read it'):
    """Raise DumpError naming the first node that lacks one of `keys` in both spellings: a default for such a setting
    would silently change what the caller does with the node."""
    for p, n in nodes.items():
        missing = [k for k in keys if k not in n]
        if missing:
            raise DumpError('%s: node %s %s has no %s in either spelling (1.70 or 1.8): cannot %s'
                            % (src, p, n.name, ', '.join(missing), what))


def text(tool, efk):
    """The dump text of a saved .efkefc, printed by `tool` (a Niagara2Efk.dll of either build)."""
    p = subprocess.run(['dotnet', str(tool), 'dump', str(efk)], capture_output=True, text=True, encoding='utf-8',
                       errors='replace')
    if p.returncode or not p.stdout.startswith('### '):
        raise DumpError('cannot dump %s with %s (exit %d): %s' % (efk, tool, p.returncode, (p.stdout + p.stderr)[-400:]))
    return p.stdout


def read(tool, efk):
    """{tree path: Node} of a saved .efkefc, in tree order."""
    return parse(text(tool, efk), str(efk))


def moved_in_cs(cs=None):
    """EfkCompat.cs's `Moved` table as ((1.70, 1.8), ...): what MOVED must equal (checked by test_effectjob.py)."""
    cs = Path(cs) if cs else Path(__file__).resolve().parents[2] / 'src' / 'Niagara2Efk' / 'EfkCompat.cs'
    body = re.search(r'string\[,\]\s*Moved\s*=\s*\{(.*?)\};', cs.read_text(encoding='utf-8'), re.S)
    if not body:
        raise DumpError('no Moved table in %s' % cs)
    return tuple(re.findall(r'\{\s*"([^"]+)"\s*,\s*"([^"]+)"\s*\}', body.group(1)))
