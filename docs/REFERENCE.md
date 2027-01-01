# Reference

The full documentation of every command and tool, with what was measured and found along the way. Start with the
[README](../README.md) for setup and an overview. This file was kept while the tools were built, so sections carry
dates, measurements and the reasons behind each choice; `out/...` paths name local working folders that are not part
of the repository.

> **Scope.** No game or third-party content is included. Use the tools on effects, packs and exports you have the
> right to use, and do not distribute effects converted from someone else's content without permission
> ([README § Scope and responsibility](../README.md#scope-and-responsibility)).

## Layout

| Path | What |
|---|---|
| `external/Effekseer/` | Pristine shallow clone, **pinned to tag `170e`**. Do not edit. |
| `src/EffekseerCore170e/` | Our SDK-style wrapper that builds the upstream sources at net9.0. |
| `src/Niagara2Efk/` | Console generator. Currently sample effects + validation, not the converter. |
| `tools/render-harness/` | Self-contained WebGL page that plays effects under the projects' 1.80.7 runtime (1.70e until 2026-11-27). |
| `tools/parts/` | Contact-sheet pipeline: enumerate distinct parts, render each, build the sheet. |
| `tools/fontatlas/` | Letter sheets for the POLISH Quests/Results text effects from any TTF/OTF font. |
| `tools/meshimport/` | GLB mesh to `.efkmodel` + lit 1710 `.efkmat` (with tests). |
| `tools/gradientmap/` | Gradient-map recolour: greyscale texture through a colour ramp, unlit 1710 `.efkmat` + `edit` spec (with tests). |
| `tools/hlslcheck/` | Checks that `.efkmat` file materials compile as DirectX HLSL, as the Effekseer editor builds them (Windows, with tests). |
| `tools/assetinspect/` | Read-only inspection of source assets: binary FBX inventory, texture contact sheets, OBJ wireframes (with tests). |
| `tools/rdcdigest/` | Digests RenderDoc captures once into a content-addressed store (draw state, cbuffers, textures, meshes, shaders, targets, each kept draw's contribution and post-VS output, dynamic textures it reads, GPU times) and queries it without replaying (README § Digesting RenderDoc captures, with tests). |
| `tools/unity/` | Unity front end: Studio FX-reference index, UnityPy bundle dumper and Shuriken prefab summaries with a census, and `unity_rdc.py`, the capture side (digest, footage sheet, upright layer report), packed for Windows by `pack.py` (README § Studying a Unity (Shuriken) effect, with tests); `unity_shader.py` reads a game's compiled shaders and `formula_check.py` checks our particle material against them (§ The games' own shaders). |
| `tools/ingame/` | Plays animations in a real game project's battle scene on the real GPU: first-cast freeze, frame times, end, per-frame captures. |
| `plugins/` | RPGReactor plugins (mods) for game projects, e.g. `ReactorEffectPreload.js`. |
| `docs/TRAIL-CHECKLIST.md` | Checklist and diagnosis order for trail effects that look doubled, sharp or too short. |
| `efkefc_dump.py` | `.efkefc` → readable XML decoder (independent of the C# path). |
| `out/` | Generated effects, `audit-report.csv`, `niagara2efk.log` (not in the repository). |

## Build

`external/Effekseer` is a git submodule pinned to tag `170e`. On a fresh clone,
fetch it first:

```bash
git submodule update --init --depth 1
```

`out/` and the pack-derived harness cases are not in the repository; see
`.gitignore`.

```bash
dotnet build src/Niagara2Efk/Niagara2Efk.csproj -c Release -p:Platform=x64
```

On a fresh Linux sandbox or cloud container (Ubuntu 24.04 tested), one script does all of it: submodules,
the .NET 9 SDK when none is on `PATH`, the Python modules the test suites use, and both tool builds.

```bash
bash tools/setup/cloud_setup.sh
```

It tries Microsoft's `dotnet-install.sh` first and, where `builds.dotnet.microsoft.com` is blocked (the
default cloud network policy), installs conda-forge's build of SDK 9.0.318 instead, pinned by name and
sha256. The SDK goes to `/opt/dotnet` (`DOTNET_DIR`), linked as `/usr/local/bin/dotnet`, with
`DOTNET_ROOT` in `~/.bashrc`. Running it again skips what is already done; `SKIP_BUILD=1` stops before the
builds. It needs github.com, conda.anaconda.org, pypi.org and api.nuget.org, and took about 35 s.

Claude Code cloud sessions run it by themselves: `.claude/settings.json` registers a SessionStart hook,
`.claude/hooks/session-start.sh`, that does nothing unless `CLAUDE_CODE_REMOTE=true` (so local sessions,
Codex and Antigravity are untouched; the settings command checks it before starting bash, and `.gitattributes`
keeps `*.sh` at LF so Git Bash can parse them). In a cloud session it runs the script without builds every time
(under a second once everything is there). It builds when a tool DLL is missing, and at session startup also
when a fingerprint of `src/`, `tools/setup/` and the hook (tracked blobs, uncommitted changes, untracked files
under `src/`, submodule commits) differs from the one stored after its last build
(`src/Niagara2Efk/bin/.session-start.sha256`), or when a DLL was rebuilt by hand since. On resume, `/clear`
and `/compact`, which land mid-session, changed sources only get a note. Its output goes to
`out/setup/session-start.log`; the session sees one line, or `cloud setup FAILED` with the log's last lines.

### Two builds: Effekseer 1.70e and 1.8

The same sources also build against Effekseer **1.80.7** (tag `1807`, commit
`b87d1a2e`, checked out at `external/Effekseer1803`), through
`src/EffekseerCore1803` and `src/Niagara2Efk1803`. The names still say `1803`,
the tag this build was pinned to until 2026-10-17; they were kept because scripts
across `out/edits/` and the builders reach the 1.8 build by those paths. Upstream's
`EffekseerCore` differs between 1803 and 1807 only in `Core.Version` (the
`ToolVersion` a save stamps and the newest one a load accepts), a node-rename
editor event and a logger guard; the binary stays version 1810.

```bash
dotnet build src/Niagara2Efk1803/Niagara2Efk1803.csproj -c Release
```

**New work is written by the 1.8 build** (since 2026-11-27): every project runs the 1.80.7
runtime, which plays both formats, and the user's 1.80.7 editor opens both. The 1.70 build
stays for effects already kept in its format, each until its own next round:

- a manifest builds with the 1.8 build unless it says `"runtime": {"efk18": false}`. Every
  manifest written before carries `runtime.efk18` (it was required), so none changed its
  build; a new round of a 1.70 effect moves to 1.8 by setting it `true` or leaving it out
  (`runtime.eye`, beside it, is the battle camera distance: § Effect manifest and ledger);
- `build_effekseer.py`, `ot2port_build.py`, `tsport_build.py`, `build_niagara.py` and
  `check_build.py` write with the 1.8 build unless given `--efk170` (`--efk18` is still
  accepted). A build script from before 2026-11-27 that passed neither now writes a 1.8
  file, with the 1.8-only features on (DirectionalBillboard for velocity sprites, ground
  collision): add `--efk170` to rebuild it as it was;
- `efkauthor` (`Spec.build`, `make_blank`) writes with the 1.8 build unless given
  `tool=efktool.TOOL_170`;
- a tool that opens an existing effect takes the build that wrote it, so an edit never
  changes a file's format on the way: `tools/install/install.py` (by the spec's source
  effect), `tools/gradientmap`, `tools/ingame/lightning_audit.py`, and `check_build.py` for
  its checks. `--tool` overrides it.

`tools/efktool.py` holds the two paths and these rules (`DEFAULT`, `pick(efk18)`,
`for_file(effect)`, `binary_version(effect)`); Python tools take their tool path from it.
Calling `dotnet ... Niagara2Efk.dll edit` by hand, pick the build by the file you edit:


| Build | Output | Plays in |
|---|---|---|
| `src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll` | binary version **1710** | 1.70 and 1.8 runtimes |
| `src/Niagara2Efk1803/bin/Release/net9.0/Niagara2Efk.dll` | binary version **1810** | 1.8 runtimes only |

Only the 1.8 build can open files saved by the 1.8 editor, and only it can set
1.8 features. A core refuses a file whose `ToolVersion` is newer than its own
("Version Error", exit 3), so the 1.8 build reads files the 1.80.7 editor saved,
and its own saves (stamped 1.80.7) need an editor of at least 1.80.7.
`ASSEMBLER TEST PROJECT`, `REACTOR DRAFT PROJECT` and the RPGReactor source
repo's `runtime/libs`, `editor/libs` and `template/Demo` run the **1.80.7** web runtime
since 2026-10-17 (1.80.3 from 2026-09-27/29; no copy of the 1.80.3 files is kept). The user's preview editor is 1.80.7 too (since 2026-10-17). The binary format is the same (1810) from 1.80.3 to
1.80.7.

1.80.7 plays two things differently from 1.80.3 and 1.70e, both upstream fixes
(all 444 test-project effects load, draw and
end on the same frame under both):

- **"Simple" turbulence force fields** (LightCurlNoise) are normalised (#1166): particles
  drift along different paths with about the same strength.
- **A curve whose key span is not a multiple of its `Sampling`** (#1164): 1.80.3 spreads
  the shorter last segment over a full `Sampling`, then snaps to the last key. 1.80.7 plays
  it over its real length. Curves sampled every unit (what `keys`/`shift` write) are
  unaffected. `lint --runtime` picks which playback it checks against; the default is
  1.80.7 (§ Checking curve timing).

`src/Niagara2Efk/EfkCompat.cs` holds every difference between the two cores.
1.8 moved six `CommonValues` settings into new groups and kept the old names as
load-only shims, so writing the old name succeeds in memory and is **silently
dropped on save**. Code reaches them through `EfkCompat`, and `edit` translates
spec paths, so a spec written with either spelling works on both builds:

| 1.70 path | 1.8 path |
|---|---|
| `CommonValues/GenerationTime` | `CommonValues/Generation/GenerationTime` |
| `CommonValues/GenerationTimeOffset` | `CommonValues/Generation/GenerationTimeOffset` |
| `CommonValues/RemoveWhenLifeIsExtinct` | `CommonValues/Removal/WhenLifeIsExtinct` |
| `CommonValues/RemoveWhenParentIsRemoved` | `CommonValues/Removal/WhenParentIsRemoved` |
| `CommonValues/RemoveWhenAllChildrenAreRemoved` | `CommonValues/Removal/WhenAllChildrenAreRemoved` |
| `CommonValues/TriggerParam/ToStartGeneration`, `ToStopGeneration`, `ToRemove` | `CommonValues/Generation/ToStartGeneration`, `ToStopGeneration`, `CommonValues/Removal/TriggerToRemove` |

That list is every property 1.8 loads but no longer saves (diffed from both
cores' `[IO(Export = false)]` attributes). Two smaller API changes are also
gated: `Effekseer.Utl` became `Effekseer.Utils`, and `EfkEfc.Load` now returns
success and keeps the document in `EditorData`.

**Reading a dump in Python: `tools/effectjob/efkdump.py`.** `dump` prints each setting as
the build's core saves it, so the same node reads `CommonValues/GenerationTimeOffset = 8`
from the 1.70 build and `CommonValues/Generation/GenerationTimeOffset = 8` from the 1.8
one. A script that looks for one spelling finds nothing in the other build's dump and
takes its default without an error (the trim fault of 2026-11-27, § Effect manifest and
ledger). `efkdump.read(tool, effect)` (or `parse(text)`) returns `{tree path: Node}` in
tree order, each node's settings under their 1.70 names, the ones `edit` specs use; a
lookup takes either spelling, and `.name` / `.path` give the header. Only tree nodes are
returned, not the procedural-model and equation sections. `require(nodes, keys)` refuses
a node that lacks a setting in both spellings: use it wherever a default would change
the result. `trim.py`, `widths.py` and `poststeps.py` read through it; a new script that
reads any of the eight settings above from a dump must too. Its table is a copy of
`EfkCompat.cs` `Moved`, and `test_effectjob.py` fails when the two differ.

Verified 2026-09-27: `selftest` gives 182/182 byte-identical on **both** builds;
the 1.70 build still reproduces earlier outputs byte for byte; the same
assemble + edit specs give the same end frame and particle peak from either
build when played under 1.80.3; a spec using the old names saves the values
into the new fields on the 1.8 build.

**1.8 features by spec path** (1.8 build only; `dump` lists every path):

| Feature | Path |
|---|---|
| Ground collision | `CollisionsValues/IsGroundCollisionEnabled`, `Height`, `WorldCoordinateSyatem` (`Local` = relative to the effect's centre), `Bounce`, `Friction`, `LifetimeReductionPerCollision` |
| Face direction of travel | `RotationValues/Type` = `RotateToVelocity` (`RotationValues/Velocity/Axis`), or `RotateToViewpoint` |
| Trail and ribbon tiling by length | `DrawingValues/TextureUVType/Type` = `Tile` or `TilePerParticle`, `DrawingValues/TextureUVType/TileLength` |
| Directional billboard | `DrawingValues/Sprite/Billboard` = `DirectionalBillboard` |
| UV flip and mirror wrap | `RendererCommonValues/UVFlipHorizontalProbability`, `RendererCommonValues/Wrap` = `Mirror` |
| Spawn timing and triggers | `CommonValues/Generation/Timing`, `Trigger`, `TriggerCount`, `CommonValues/Removal/TriggerToRemove` |

**Collisions need force-field gravity.** The runtime corrects only world-space
motion (`Effekseer.Instance.cpp`), and a particle's own PVA acceleration keeps
pulling it through the floor. Put gravity in a force field instead:
`LocationAbsValues/LocalForceField1/Type` = `Gravity` with
`LocationAbsValues/LocalForceField1/Gravity/Gravity` = `[0, -g, 0]`. Measured with
one dropped sprite: it settles on the plane with collision on, and falls off
screen with it off.

`src/Niagara2Efk.Mapper` (the Niagara converter's back half) still builds
against 1.70e only.

## Commands

Minimal node with no renderer resources, diffable between runs:

```bash
dotnet src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll roundtrip out/a.efkefc 60 2.0
```

A visible additive sprite burst. The `.efkefc` must be written next to a
`Texture/` folder, because resource paths serialize relative to the effect file
(copy `Particle100.png` there from `tools/render-harness/Texture/`):

```bash
dotnet src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll sprite out/effects_test/SpriteBurst.efkefc out/effects_test/Texture/Particle100.png
```

A neutral base to author a new effect from with `edit` (see
[Building an effect from scratch](#building-an-effect-from-scratch)): one node,
one particle, fixed life (default 60), still at the origin, upright, scale 1, no
gravity, a white additive sprite. Use it instead of `sprite`, whose burst
settings (random velocity, gravity, shrinking, random life) leak into every
node copied from it:

```bash
dotnet src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll blank out/edits/<task>/blank.efkefc 60
```

Load and re-write an effect. Doubles as the "upgrade an old effect to binary
version 1710" utility:

```bash
dotnet src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll resave in.efkefc out.efkefc
```

Load every effect under a directory, re-save it, read it back, and report:

```bash
dotnet src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll audit <effectsDir> out/audit-report.csv
```

The corpus is left exactly as it was found. Each effect is re-saved to a
temporary file beside itself, because resource paths serialize relative to the
effect file and writing anywhere else would shift every texture path. That file
is then always removed: deleted, or moved out to `out/audit-intermediates/`
when the effect was already at binary version 1710 and still came back
different, which is the case worth looking at by hand. Pass a third argument to
choose another directory, or `none` to keep nothing:

```bash
dotnet src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll audit <effectsDir> out/audit-report.csv none
```

A kept intermediate mirrors its path under the corpus root, so two effects with
the same name in different folders cannot collide. It is there to be **decoded
and diffed**, not played: its resource paths point back to where the original
effect lives and no longer resolve from the intermediates folder. The report's
`intermediate` column gives the path for each one.

Build the effect-assembler parts catalogue. Walks every node of every effect
under each corpus and writes one JSON index (see `ASSEMBLER-BRIEF.md`).
Corpora are given as `id=dir`; nothing under them is written:

```bash
dotnet src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll catalogue out/catalogue.json "stock=../REACTOR DRAFT PROJECT/effects" "death-dancer=<Effekseer tool folder>/death dancer"
```

`out/catalogue.json` covers **52 corpora** (rebuilt 2026-11-07): the stock
effects and every effect pack under `<Effekseer tool folder>`, without
`premium-44` (see below). The pack corpus id is
the folder name lowercased with each run of non-alphanumeric characters
collapsed to a hyphen, so part ids stay stable across runs. Build the argument
list rather than typing it:

```bash
PACKS="<Effekseer tool folder>"
echo "stock=../REACTOR DRAFT PROJECT/effects" > corpora.txt
for d in "$PACKS"/*/; do
  n=$(basename "$d")
  case "$n" in Tool|"EVFX Death Dancer MZ Demo"|"Premium #44") continue;; esac
  id=$(echo "$n" | tr 'A-Z' 'a-z' | sed -e 's/[^a-z0-9][^a-z0-9]*/-/g' -e 's/^-//' -e 's/-$//')
  echo "$id=$PACKS/$n" >> corpora.txt
done
mapfile -t ARGS < corpora.txt
dotnet src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll catalogue out/catalogue.json "${ARGS[@]}"
```

`Tool` holds no effects. `EVFX Death Dancer MZ Demo` is skipped because it is the
same 16 files byte for byte as `death dancer`, which already has the established
corpus id. `Premium #44` is an RPG Maker sample project, not a plain pack
folder. 199 of its 205 effects are byte-identical to files in `MCG`, 7 of its
effect sets are still zipped, and two of its copies were re-saved in 1.8
format. The 33 effects not already in `MCG` were catalogued as `premium-44` until
2026-11-07, when the staged copy and its script were deleted with `out/corpora`: the
`0043_MaleficGaze` and `0044_Claws` folders, plus zips `0031`–`0036` extracted
with their `MZ & Effekseer/effects/` or `Effekseer/` prefix stripped. To catalogue
them again, put those into one folder and add `premium-44=<folder>` to `corpora.txt`
(`catalogue` stops on a corpus folder that does not exist).

The command exits 1 while any effect fails to load. As of 2026-09-29 exactly
one fails: `evfx-spellblade-mz-demo/effects/heavencloud ultima blade light hilt
needs work`. It was created in the 1.8 editor, it is not part of the Spellblade
pack, and no 1.7 version exists. Five other pack files had been re-saved in 1.8
format by the editor. On 2026-09-29 they were restored from verified originals
(their sibling files match byte for byte). The five are:

- `fireforge/EVFXForge11_11_BlazeforgeStrike`, from `<effect pack folder>`
- `Astrology_Effekseer.1.0.4/Starflare`, from `<effect pack folder>`
- `Sample/00_Version16/ProceduralPudding`, from the Effekseer install's
  `ResourceData/samples`
- Premium #44's `Pain_V2` and `MegatonPressure`, from `MCG`

`Sample/00_Basic/Simple_Sprite_Directional` (1800) ships that way from
Effekseer, and 170e reads it.

Per node it records the tree path, name, renderer, parent renderer and whether
that parent is a controller (renderer `None`), the parent-inheritance flags,
life / generation settings, motion and spawn types, force fields, material type,
blend, advanced-render toggles, and the resource files the runtime will load.
Resource gating follows `Binary/Exporter.cs` exactly, so a texture set on a node
but unreachable by the exporter's rules is not listed. Model references are
reported as the `.efkmodel` the runtime opens, with the authored `.fbx` path
alongside.

Assemble a new effect from parts of existing ones, and verify it:

```bash
dotnet src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll assemble <spec>.json out/assembled/<Name>.efkefc
```

A spec names parts by catalogue id (or file path) plus a node path, with optional
`offset`, `scale`, `delay`, `lifeScale` and `ancestors`:

```json
{
  "catalogue": "../catalogue.json",
  "parts": [
    { "source": "stock/MGC_W3_WaterShield", "node": "0/6", "name": "WaterShell" },
    { "source": "death-dancer/EVFXParagon15_09_FlameHoop", "node": "2/0/0/0",
      "offset": [7, 0, 0], "scale": 0.5 }
  ]
}
```

`delay` is in frames and is **added to the part's authored start**, never
substituted for it, and any randomness the author put in that start is kept. It
is applied to the outermost node of the part, the first ancestor carrier when a
chain is rebuilt, because a child only spawns while its parent is alive: a delay
placed on the part itself could outlast a short-lived carrier and stop the part
spawning at all. A negative delay pulls the part earlier but not before frame 0,
and the assembler says when it clamps one.

This was measured rather than assumed. By first visible frame under the shipped
runtime, a part authored to start around frame 40 appeared at 45 with no delay,
at 36 with a delay of 30 under the old substitute-the-value behaviour, and at 75
now. A 90-frame delay on a part under a four-link ancestor chain never appeared
under the old placement and appears at frame 108 now.

A part given an `offset` or `scale` hangs under a non-drawing anchor node. The
anchor is removed once everything under it is gone. Before that fix it lived
for ever, so the effect never ended, and RPGReactor waits on `handle.exists`
before moving on: every assembled effect with an offset or scale stalled the
battle. The runtime keeps a child group active until it has spawned its last
instance, so a delayed part is not cut short.

Check that grafting is faithful, against the whole corpus:

```bash
dotnet src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll selftest out/catalogue.json
```

### Testing

To run every suite below (and the cascade, author, install, niagara, effectjob and in-game ones the
sections further on name) in one go, each with its own arguments:

```bash
python tools/run_all_tests.py --work out/tests/all
```

It prints one line per suite: `PASS`, `SKIP` (ran, but some tests skipped: the reasons are shown, and a
`SKIP` from the cascade suites is a failure to fix), `FAIL` (a non-zero exit, or a failure line despite exit
0), `TIMEOUT` (`--timeout`, default 1200 s per suite; only the process tree the runner started is stopped),
`UNKNOWN` (exit 0 but no summary line it recognises: read the log) or `NOT RUN` (an input is missing:
the BD2 export for the `test_ue423*` suites (its `M_EffectBasic.uexp` under `NIAGARA_EXPORTS` or
`tools/gameprofile.py`'s export root, or `--master`), `--project` for the HDR overlay test, a font for the letter sheets,
the TS dossiers, a Python module or `node`). Full output is in `<work>/logs/<suite>.log`, every line in
`<work>/summary.json`. `--only cascade,edit` picks suites by name, `--list` lists them, and `--port`
(default 8931) is the in-game suites' port. Exit 0 means every selected suite passed, 1 any `FAIL`,
`TIMEOUT` or `UNKNOWN`, 2 nothing failed but something skipped, did not run, or a `test_*` file on disk is
not registered in the runner (it warns about each one; add new suites to its `SUITES` table). It also
prints whether both tool builds exist, since `test_build_effekseer` skips without the 1.70e DLL. `run.js` finds
its browser as `--chrome`, else `N2E_CHROME`, else `C:/Program Files/Google/Chrome/Application/chrome.exe`, else
Playwright's Chromium (a Linux cloud container has one; there it uses SwiftShader WebGL and `--no-sandbox`); only
when none is there does the runner give `test_ingame.js` `--no-chrome`, which reports `SKIP`. The corpus `selftest`
is not part of it.

#### Kept-effects baseline

The suites check pieces; none rebuilds the effects that are installed. `tools/effectjob/baseline.py` does: each
entry of a kept list (`[{"name", "manifest"}]`, the manifests of the kept installs) is copied into the base folder
and rebuilt there with `effectjob.py run` (the original task folder is not touched), every install spec of each
variant (`<variant>/install/*.edit.json`, companions included) is built with `edit` as `install.py` stages it, and
each stem is compared with its reference by bytes, `dump`, HDR sidecar and the resources its dump names:

```bash
python tools/effectjob/baseline.py run out/edits/kept-baseline-20261125/kept.json --out out/edits/<task>/base \
    --against out/edits/kept-baseline-20261125/base     # without --against: the installed files
```

One line per stem: `SAME` (bytes identical), `SAME DUMP`, `CHANGED <n> dump line(s); resources`, `NO REFERENCE`,
`NOT REBUILT` (preflight or build failed); `<base>/REPORT.md` has the first differing lines of each and
`<variant>/stage/<stem>.diff.txt` the whole diff. Anything but `SAME` / `SAME DUMP` makes the run `BASELINE DIFFERS`
and exits 1, `NO REFERENCE` included: a kept install that was renamed or retired is a failure, not a pass. So does
`HEAD MOVED <entry>` (since 2026-11-30): each entry is rebuilt by a fresh `effectjob.py` that reads the tools from the
checkout, so the run records the checkout's HEAD and its uncommitted changes under `src/`, `tools/`, `.claude/skills/`
at the start, reads them again after every entry, and checks the commit effectjob recorded for each build
(`job.json`, `build/*.argv.json`). An entry built with other tools fails the run, and so does one kept from an earlier
`--only` run at another commit; `compare` flags entries off the commit most were built at. Another session switching
the shared checkout an hour into a run built 21 of 28 entries on another branch, and that run passed. Run a baseline
from a worktree nobody else switches, with the branch committed. Against
the installed files, a variant's own effect is looked up at its dest, whatever the dest's file name; its companion
beside it under its own name. `--only a,b` rebuilds some entries and keeps the others' results (their old lines count
in the summary too). Before a tool change merges, every `CHANGED` must be one its branch
predicted: the `tool-change` skill (`.claude/skills/tool-change/`) holds the steps, and its `checks.py` lists the
suites and extra steps owed by the files a branch touches. Build-script installs of other games are not in it yet.

**Chain entries** (since 2026-12-21). A round made by a manifest and then hand steps (a perspective pass, `edit` specs a
task script wrote, an end frame set by hand) has no manifest that gives its installed files. A kept entry
`{"name", "chain": <recipe.json>}` replays it: `tools/effectjob/chain.py` runs the recipe's steps in order, each into
its own folder of the base, and `{<step id>}` in a later step names that folder:

- `effectjob`: a manifest copied in and run, as a manifest entry is;
- `copy`: a recorded intermediate taken as it is (the start of a chain whose first build cannot be replayed on today's
  tools: a builder run at an old commit whose later hand steps address its node paths);
- `edit`: recorded specs re-pointed with `source` at the step before (`replace` re-points other paths into a recorded
  job folder, `set` adds a key set by hand such as `endFrame`, `append` adds ops), built with `edit` (VERIFY OK
  required); `sidecar` / `sidecar_set` give the HDR sidecar with the keys the hand rounds changed;
- `perspective`: `perspective.py` with the recorded arguments (PERSPECTIVE OK required).

The `outputs` are staged under their install dests' names and compared like a manifest entry's stems (variant
`chain`); without `--against` each is compared with its dest in the recipe's `project`. `chain.py check <recipe>`
lists missing inputs; `chain.py run <recipe> --out <folder>` replays one alone. A recipe replays the specs and
materials the task scripts wrote, so it sees a change to a builder, `perspective.py` or `edit`, not one to the
scripts' own logic. Write it so that a control replay from the recorded round folder gives the installed bytes
(`out/edits/bd2-kept-20261221/`: skill E r6's control is SAME, its full replay differs only by the merges since). A
chain that starts with `copy` past the builder (a tail) guards only the steps after it; its entry's `installed`
text says so.

**Which installed rounds the list covers** (since 2026-12-21). On 2026-12-21 none of the eleven BD2 rounds installed in
the test project was on the list: their builds were task-folder scripts and hand post-steps, so any builder change
could alter them unseen. `tools/install/kept.py` counts, per animation, the round it plays (the effect, and for an HDR
effect the twin and companion its sidecar names) against the files the kept entries compare: a manifest entry's
install dest per variant and the companion beside it, a chain entry's `outputs`. A round no entry can cover is listed
with its reason in `kept-exempt.json` beside the kept list (`[{"effects": [<fnmatch patterns>], "reason": "..."}]`).

```bash
python tools/install/kept.py uncovered --under Edited/BD2        # COVERED / EXEMPT / UNCOVERED per animation; exit 1 on a gap
python tools/install/kept.py fallbacks                           # HDR sidecars that fall back to another round's twin
```

`install.py` prints `WARNING: KEPT LIST` after installing a round no entry covers, and `final.py` refuses one unless
`--not-kept "<reason>"` (README § Installing an effect into a game project). A new round's entry goes into the list
and main's reference as below (§ After a kept effect changes in the `tool-change` skill).

**Main's reference** (since 2026-12-05). The installed reference is older than main: tool merges since changed kept
effects, so against it a branch reads main's own changes as `CHANGED` too. Branches used to build a second baseline
of main each (1 to 2 hours, often beside their own run); three did from one commit on 2026-12-05, and one compared
with a branch base that missed five of main's merges. Now a build of main is shared: `out/edits/kept-baseline-main/
references.txt` lists main's references (commit, `effects` or `measures`, base folder), `checks.py` names the one
that stands for a branch's start (the nearest registered ancestor with nothing under its kind's paths changed on main
since, test files aside, its `baseline.json` / `measures.json` on disk) as the `--against`, or prints the one command
that builds it into `out/edits/kept-baseline-main/<commit>/base`. After a merge, `checks.py register effects
out/edits/<task>/base` makes the merged branch's base main's reference; it refuses a base that is unfinished, has
`HEAD MOVED` entries, was built with uncommitted changes, or was built before main changed those paths (unless
`--why` gives the comparison that shows it stands), and the line keeps where it was built. A registered base stays
until a newer reference stands. A merge that skips the register is caught on the next branch: while no reference
stands for main's tip, `checks.py` prints `MAIN GAP` with the commits on main's first-parent line since the newest
registered one that changed those paths, and a branch that owes that kind of baseline gets `REFUSED` and exit 1 (one
that owes none is told). On 2026-12-06 four merges (bd2-srgbguard and three UE56-game merges: `tools/cascade/bd2.py`,
`tools/effectjob/preflight.py`, `tools/niagara/build_niagara.py`) landed with no baseline and no register, `checks.py`
said so in one line with exit 0, and later branches waited about 3 h for main's reference to be rebuilt.

**Each entry against the files its build loads** (since 2026-12-07). A full run is about 1 h 40 min, and most tool
changes reach a few entries. A rule per game or per builder would miss the builders' imports of each other:
`build_niagara.py` imports `build_effekseer`, `cascade` and `efkauthor`, so a Cascade-builder change can change OT0
and UE56-game Niagara effects. Instead, `baseline.py run` records what each entry's build really loads.
`tools/effectjob/deps.py` puts `tools/effectjob/depsrec/` on PYTHONPATH with `N2E_DEPS_DIR` for each rebuild. Its
`sitecustomize` adds an audit hook to every Python process of that build: effectjob, the builders and their Python
children. The hook writes the repo files the process opened or imported, and the commands it launched, under `src/`,
`tools/` and `.claude/skills/`. Each effect row of `baseline.json` gets `deps` (`files`, `complete`, `processes`).
`complete` is false when a launched Python process left no record, for example one ended by `os._exit`. The file also
gets `runner_deps`: the files of baseline.py's own process. The recorder only observes, and nothing a build writes
changes. `checks.py` reads the recordings from main's standing reference:

- `BASELINE: needed ... for N of M kept entries` prints the command with `--only` and one `BASELINE SCOPE` line per
  entry, giving the touched files that reach it.
- A touched build file that no recording names, such as a `.py` no kept build imports (`bd2measure.py`), gives
  `BASELINE: not needed`.
- Every entry runs for a change under `src/` (the dotnet tool is not recorded file by file) or to baseline.py's own
  files.
- An entry with an incomplete recording or none runs for any change.
- An unrecorded non-Python file reaches the entries that loaded its folder. If no entry loaded that folder, it reaches
  every entry, because what node or dotnet read is not recorded.
- A file any recording names counts as a build path wherever it lies. `BUILD_PATHS` itself gained `tools/author/` and
  `tools/efktool.py`, which three builders import and which owed no baseline before.
- Main's reference also stands after main changed only files no kept build loads. `register` accepts such a base
  without `--why`; 3 of the first 10 register lines needed one by hand.
- A scoped base holds only some entries. After the merge, `baseline.py inherit <kept.json> --out <base>` makes it
  whole: every entry it lacks is taken from the reference it compared against (stage folders hard-linked, build argv
  records copied, the row marked `inherited_from` with that reference and the commit the entry was built at), and
  REPORT.md lists those stems as `INHERITED`. It refuses, writing nothing, an entry whose recorded build files or
  baseline.py's own changed between that commit and the base's, one with an incomplete recording, one not wholly
  built in the reference, one the reference lacks, and a base built with uncommitted changes. Then `register` takes
  it. `register` refuses an effects base that lacks kept entries and names the command: before 2026-12-08 nothing
  stopped a scoped base from being registered, which would have left the missing entries out of every later scope,
  and every merge of the 12-07 night ran all 37 entries (1.5 h each) to avoid it. A kept entry main's reference has no
  row for (added to kept.json after it was built) runs for any change.
- A reference built before recording records nothing, so every entry runs, as before, and `BASELINE SCOPE` says so.

**Each entry against the functions its build runs** (since 2026-12-09). Most entries load the builders whole, so a
fix inside one builder function reached every entry that imports the builder (`build_effekseer.py`: 37 of 38 kept
entries in December). The recorder now also registers a `sys.monitoring` PY_START callback in every build process. It
notes each code object once and turns itself off there, so each function costs one callback per process. `deps.py`
sums the code objects per repo file as units: a function or method by its qualified name, with anything nested in one
counted as that function (`f.<locals>.g` is `f`). `baseline.py` writes them to `<base>/<entry>/functions.json`, and
the row's `deps.functions` says `complete` or `incomplete`. A process without `sys.monitoring` (Python before 3.12),
or an incomplete file recording, makes it `incomplete`. `checks.py` compares each touched `.py` file at the branch's
merge-base with the working tree by syntax tree (`deps.py_change`):

- If only function bodies differ, the file is at **function level**. Of the entries that loaded it, it reaches those
  whose recorded units include a changed function. `BASELINE SCOPE: <entry>: <file> (<functions>)` names them.
- A change to docstrings, comments or layout only reaches no entry with a function record.
- Anything outside function bodies keeps the **file level** rule above: module-level or class-level statements,
  constants, imports, a def's signature, defaults or decorators, or a file that does not parse.
- A def added or removed at module or class level (since 2026-12-10) is a unit like a changed one: an entry that
  ran a removed def is reached, and an added one is reached through its callers, which changed with it. It keeps the
  file rule when something could reach it by name. That is the case when the def is decorated, special, or a method
  of a class with bases (it may override one), or shares its name with another binding of its scope. It is also the
  case when its module looks names up by a computed key (`globals()[x]`, `getattr(sys.modules[...], x)`, or
  `getattr(self, x)` for a method), or when its name appears as a string in its file or in any non-test file under
  `tools/` or `.claude/skills` (`deps._added_or_removed`). Over the 32 past runs this left out 35 entries the file
  rule ran, against 10 before, and missed nothing (out/edits/baseline-speed-20261210/replay-guarded.md).
- An entry without a complete function record keeps the file rule. This includes every entry of a reference built
  before 2026-12-09.

The same rule decides whether main's reference stands over main's own changes (`main_reference`, `register`) and
which entries `inherit` may take. `inherit` copies each taken entry's `functions.json` with it. Each row also records
`seconds`, the entry's build time.

**Fail fast** (since 2026-12-09). `baseline.py run` builds the entries cheapest first, by the seconds the `--against`
base recorded. A base from before then has no `seconds`, so its time is read from the entry folder's creation to its
newest stage file. skill I (`otm-*`) always comes last, ties keep the kept list's order, and REPORT.md and
`baseline.json` keep the kept list's order. skill I is not the long one: in the 12-09 bases it took 9-10 min, the
three Boost entries 35-60 min together, a UE 5.4 study skill 11-14 min, and the whole run 100-150 min. `--fail-fast --expect name,name/stem,...` stops after the first entry
with a `CHANGED` stem `--expect` does not name, a `NOT REBUILT` stem, or `HEAD MOVED`, and prints `NOT RUN <entry>`
for each entry left. `--expect` lists the entries or stems the branch's `## Predicted` says change. The run ends
`BASELINE STOPPED at <entry>` (exit 1), and `baseline.json` gets `stopped` {at, reason, not_run}. `register` refuses a
stopped base, and so does `inherit`: making it whole from the reference would hide the entries it never built. A later
run that builds the `not_run` entries (`--only`) into the same folder clears the mark. A stopped run tells a branch
early that its change broke something. The base a merge registers comes from a run that went through.

**Parallel builds** (since 2026-12-10). `--jobs N` builds N entries at once. The default is a quarter of the CPU
threads, at most 6; `--jobs 1` is the order above. One worker takes the cheapest entries first, so `--fail-fast` still
hears early from them. The others take the longest first, so the run ends about when its longest entry does. When
`--fail-fast` stops a parallel run, the builds still running are ended (this run's own processes and their children,
`taskkill /T`) and listed `NOT RUN ... (ended while building)`. Their folders are removed. Each row records `jobs`.
Under load an entry builds about 1.8x slower than alone. The full run took 146 min one at a time, 63 min at
`--jobs 6` and 60 min at `--jobs 5` (out/edits/baseline-jobs-20261209). In those runs the four Boost entries waited
for each other: their builds wrote model copies into their shared `--meshes` folder. Since 2026-12-10 the Cascade
builders write those copies into the build's own folder (`Builder.derived`), and nothing waits. Several runs still
never go at once: run one baseline at a time.

The same list checks the measures the manifests read. `ot2measure.py game` writes the arguments that define a
measure into it (`game_args`: system, store, exports, shader index, ground z, captures, moments, siblings; not
`--out`), and `baseline.py measures` reruns every measure file of each kept manifest from them. A measure made
before 2026-11-25 is rerun from the command line its `.log` starts with, or from `measure_args` given in the kept
entry. It compares each result with the reference key by key (`suggested.args` by flag name), and flags a capture
store that gained or lost captures since:

```bash
python tools/effectjob/baseline.py measures out/edits/kept-baseline-20261125/kept.json --out out/edits/<task>/base \
    --against out/edits/kept-baseline-20261125/base
```

`<base>/MEASURES.md` and `measures.json` list `SAME` / `CHANGED` per measure, with the differing keys. ot2measure
has no randomness: two runs of one measure are equal. So a `CHANGED` is the tool or the store, and an ot2measure
change owes this run besides the effect baseline. The reference measures of 2026-11-25 are in
`out/edits/kept-baseline-20261125/base/measures/`; 14 of the 19 differ from the stored files the manifests read,
every one by a later ot2measure commit or new captures (`out/edits/measure-baseline-20261125/REPORT.md`).

A change that only adds or changes a refusal or a warning in effectjob's preflight cannot alter what a build writes;
the one thing it can break is a kept manifest being refused. For that, `baseline.py preflight` answers in seconds
instead of the rebuild's hour or two (since 2026-11-30; five tool changes in two days had each paid the full run):

```bash
python tools/effectjob/baseline.py preflight out/edits/kept-baseline-20261125/kept.json \
    --against <main's reference: the --against checks.py prints>
```

It builds and writes nothing. Each kept manifest goes through effectjob's preflight, and every build it would launch
is compared with the command that base recorded (`<variant>/build/<build>.argv.json`: the builder's argv and
`NIAGARA_FIELDS`; the variant folder, the task folder and the checkout's root are set aside, so a base built from a
worktree compares). One line per manifest, or per build that differs: `PASS`, `REFUSED` (preflight's problems),
`ARGV DIFFERS` (the first differing arguments, `--night 0 -> --night 1`; also a build the base has and the manifest no
longer plans), `NO REFERENCE`; anything but `PASS` ends `PREFLIGHT DIFFERS` and exits 1. It does not see the builders
or the combine, trim, widths and install steps, which run in `effectjob.py` from the loaded manifest. So it is enough
only when the branch touches nothing under the build paths but `tools/effectjob/manifest.py`, `preflight.py` and
their test (`checks.py` then prints it as a second `BASELINE:` line), and its prediction names the functions
touched and says none is one a build reads (`load`, `builds`, `env`, `tool` and what they call). Anything else owes
`run`.

#### Test data for a cloud session

Several suites read game exports and other tasks' outputs from the local drives (`E:/…/Exports`,
`D:/…/out/edits`, `out/catalogue.json`), so in a cloud session they fail or do not run. To run them there for a
while, upload exactly the files they read, on a branch of their own, and delete it afterwards:

```bash
python tools/run_all_tests.py --work out/tests/trace --trace-files --only cascade-bd2,cascade-ot2port,cascade-tsport,niagara,effectjob
python tools/testdata/pack.py --traces out/tests/trace/traces --out testdata --dry-run
python tools/testdata/pack.py --traces out/tests/trace/traces --out testdata
```

Run these on the machine that has the data. `--trace-files` makes every Python process of each suite record
the files it reads outside the repository, its work folder and Python's install (`<work>/traces/<suite>.tsv`;
repository `out/` files count as external). It also records files a test only checks for (`exists`/`is_file`:
tests check their inputs, and `dotnet` may then read them), files named on a `dotnet`/`node` command line or inside
a JSON file on it (an `edit` spec names its textures and models), and folders passed there (a `--meshes` folder:
`pack.py` copies the files directly in it, up to 50 MB). The first upload of 2026-11-02 was traced without the last
two, which left out one effect's meshes, a dossier and a default texture. The dry run
prints `REPORT.md`: files and megabytes per suite, files over 95 MB (GitHub refuses 100 MB; not copied), and
folders that were only listed (not copied; `--listing <folder>` adds one whose files a test counts). The packed
folder mirrors each path: `E:/a/b` → `testdata/E/a/b`, repository files → `testdata/_repo/<path>`. Commit it on a
branch that is never merged, e.g. `git switch -c testdata-20261102`, `git add -f testdata`, commit, push. In the
cloud session:

```bash
bash tools/testdata/link.sh testdata-20261102
python tools/run_all_tests.py --work out/tests/all --only cascade-bd2
bash tools/testdata/link.sh --remove
```

`link.sh` extracts the branch's `testdata/` to `/opt/n2e-testdata` without touching the checkout and links it
where the tests look. On Linux a path like `E:/Games/…` is relative, resolved against the repository root
where the runner starts every suite, so `E:` and `D:` there become links to symlink farms under `/opt/n2e-drives`
(listed in `.git/info/exclude`, so `git status` stays clean). The repository's own Windows path (from
`manifest.json`) links to the checkout, and `_repo/out/…` files are copied into `out/` (never over an existing
file; `--remove` deletes only those). The data is extracted as real files, not links, because the builders compare
`resolve()`d paths. A tool that changes its working folder before opening such a path will not find it; its trace in
the cloud shows that. Delete the branch when done (`git push origin --delete testdata-20261102`); it never reaches
main, so `tools/release/sync_public.py` never sees it.

What only Windows can run comes along as stored results. `tools/wincache.py` wraps d3dcompiler_47 (`D3DCompile`,
`D3DDisassemble`: `ueshader`, `gpulink`, `hlslcheck`, the TS oracle) and `decompress_shader.exe` (`gpulink`): on
Windows it runs them as before and stores each result in `out/cache/wincache/<kind>/<sha256 of the input>.json`; a
traced run lists those files, so `pack.py` uploads them; elsewhere the stored result is read back, and a missing one
stops with `wincache.Unavailable` ("needs Windows ... run the same step once on Windows") instead of a ctypes error.
`hlslcheck` reports such a material as `N/A` and exits 2. `tools/portpath.py` covers the rest of the difference:
folder lists split on `os.pathsep` (`:` on Linux, also inside `E:/…`) are joined back (`split_paths`), Windows paths
stored inside data files get forward slashes (`native`), and an export whose letter case differs from its reference
is still found (`find`). On Windows all three return what the plain code did. `python tools/test_portable.py --work
out/tests/portable` checks them, `hlslcheck`'s `N/A` path and a `link.sh` round trip. The lint catalogue of
`check_build.py` and `effectjob.py` can be named with `N2E_CATALOGUE`; `test_effectjob.py` uses an empty stub
when `out/catalogue.json` is missing.

Run the generated-fixture `edit`/`dump` regression suite with system Python
(standard library only) and the .NET 9 SDK:

```bash
python tests/edit/run_tests.py --work out/tests/edit
```

The runner builds both tool versions, generates its own effects and PNG, and
prints one line per named test; exit 0 means every test passed. No pack content
is used. Build outputs, caches, temporary files, fixtures and command transcripts
stay under `--work`; each invocation keeps a fresh `run-*` evidence folder.
Run it twice with the same work path to check repeatability. NuGet access is
needed on the first build. The corpus `selftest` above remains a separate check.

The runner sets `DOTNET_ADD_GLOBAL_TOOLS_TO_PATH=false`. Without it, the SDK's first run in each fresh `--work`
added `<work>\cli-home\.dotnet\tools` to the Windows user PATH; `DOTNET_SKIP_FIRST_TIME_EXPERIENCE` does not stop
that. By 2026-12-07, 38 such entries, all pointing at deleted folders, made up 4261 of the user PATH's 4914
characters. On Windows, `runner user_path_untouched` fails a run that added an entry under its `--work`, and names it.

The tool folders have their own unit tests (Pillow required), each keeping its
files under `--work`:

```bash
python tools/gradientmap/test_gradientmap.py --work out/tests/gradientmap
```

Its plan test builds a fixture with the tool's `sprite` and `edit` commands and
needs the built 1.70e DLL (`--tool` points at another build; it is skipped when
the DLL is missing).

```bash
python tools/assetinspect/test_assetinspect.py --work out/tests/assetinspect
python tools/unity/test_unity.py --work out/tests/unity
python tools/rdcdigest/test_rdcdigest.py --work out/tests/rdcdigest
python tools/fontatlas/test_make_atlases.py --work out/tests/fontatlas
node tools/ingame/test_ingame.js --work out/tests/ingame --port 8931
```

The asset-inspection tests write their own binary FBX files (both record
layouts, raw and zlib arrays, plus truncated, corrupt, ASCII and big-endian
variants), OBJ text and PNGs; no third-party asset is used.
The Unity tests need PyYAML (not UnityPy): they write one prefab as Unity YAML with its `.meta`/`.mat`/`.shader`
files and as stand-in UnityPy readers for the dumper, check that both summarise alike, and build their own
modding-template tar for the Studio index.
The letter-sheet tests need fontTools to build their fixture fonts (subsets of
`--font`, default Arial: missing `Z` and `!`, an empty `Z`, `Z` mapped to
glyph 0, `Z` and `Q` drawn with the `X` and `O` glyphs) and git, to
check that a complete font still gives sheets byte-identical to the committed
`make_atlases.py`. The in-game tests run the result rules, `compare.js` on
generated capture folders, and `run.js` under real headless Chrome against fake
projects that hang, throw or post a canned result (`--no-chrome` skips those).
No game runs in those. `--project "../ASSEMBLER TEST PROJECT"` adds live cases
in that game, read-only, on stock animation 3: a clean run, then each failure
forced for real (a corrupt effect file through `--sub`, an engine exception and
a page error through `--prepare`, an animation cut off by `--max-frames` and
`--capture-seconds`), `--max-frames` still counting game frames when the game is
slowed to one update per two browser frames, and a capture rerun over stale
frames compared with a noise floor. They take about five minutes and need the real GPU.

Read a cooked Unreal **Cascade** dump and write the intermediate document. This
is a front end only: it never touches Effekseer, and the mapper turns the
document into an effect. The four numbers are world scale, sprite scale,
turbulence gain and lift gain, none of which is derivable from the source:

```bash
dotnet src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll cascade intermediate/dumps/FX_SpawnShapes.cascade.json intermediate/FX_SpawnShapes.json 0.5 2.0 0.2 0.1
```

What it reads: lifetime, the whole spawn envelope, emitter delay, spawn volume,
initial velocity, constant acceleration, drag, sprite size and how it changes
across the life, rotation and spin, camera offset, constant colour, colour ramps,
flipbook sheets, and the local vector field with the orientation it was given.
The blend mode too, where the emitter states it: stock Cascade leaves it in the
material graph, but a forked engine may name it outright, and assuming additive
turns every soft smoke into a glowing one.

A fork is the harder case in general. It states the same quantity in different
units, degrees where stock Cascade counts turns, and puts the same job under a
different module name. So a module this reader has no rule for is now declared
rather than passed over: a name nobody taught it becomes a line in the report.

Motion is stated in frames on the Effekseer side and in seconds on the Cascade
side, so velocities are divided by the frame rate and accelerations by its
square. Rotation is worse: Cascade counts turns and Effekseer authors degrees, so
a turn is 360 and a turn per second is 6 degrees per frame. A value in a dump may also be written inline or as a pointer to a
separate distribution export, and the two forms sit side by side inside one
effect, so every read follows the pointer before giving up. Emitters switched off in Cascade are skipped rather than converted.
Everything else is written into the document's `unsupported` array, which the
schema treats as a deliverable rather than a log.

Spawning is three things at once and they only make sense together: a continuous
rate, a list of bursts, and a duration and loop count that decide when the
emitter stops. A node has one generation interval, so a rate and a burst cannot
both arrive as written. Where there is a rate it wins and the burst joins the
total, which is declared as approximated; where there is none, a near-zero
interval fires the burst at once. The number of particles a finite run would
produce becomes the generation cap, which is what stops a one-shot cast from
converting into an emitter that never ends.

Flipbooks are worth a note, because Effekseer states UV rectangles in **texels**
and its exporter divides them by the real texture size. Writing a rectangle into
the document would tie it to one resolution, so the document carries the grid and
the timing and the mapper measures the cell against the texture it copied. Author
a sheet at whatever size suits it and nothing needs changing. The grid itself is
declared on Cascade's required module, not on its SubUV module: SubUV only says
how the cell index moves.

Spawn volumes come from the primitive modules, where the size lives in
`StartRadius` and `StartHeight`. A sphere becomes a sphere, keeping its shell or
its volume; a cylinder becomes a flat circle and declares the lost height; a
plain location module becomes a point randomised per axis, which is the same box
the source described.

`intermediate/dumps/FX_SpawnShapes.cascade.json` is a hand-written dump that
exercises those paths and carries no third-party content.

## How the assembler stays accurate

`Core.Copy`/`Core.Paste` serialize with `isClip: true`, and in that mode
`Data/IO.cs` writes every `Value.Path` **absolute**. A pasted subtree therefore
still points at the source effect's own files, which is what makes an exact
rebuild possible: the destination tree is walked, each referenced file is copied
next to the output, and the path is repointed. Nothing is guessed.

Four things do not survive a paste and are repaired explicitly.

| Hazard | What breaks | Repair |
|---|---|---|
| Procedural models and dynamic equations | stored as a bare index into a project-level collection, so they dangle in a fresh project | the index is read on the source side, the definition carried over, and the reference repointed |
| File materials | changing the material path reloads the `.efkmat` and resets its texture slots | slots are captured first and restored afterwards |
| Project settings | `Global.RandomSeed`, `Culling` and `LodValues` go straight into the runtime chunk | taken from the first part's source |
| The ancestor chain | a part's position, rotation, scale and spawn timing come from its ancestors, whatever their renderer | rebuilt as non-drawing carriers by default (`"ancestors": "controllers"`) |

Paths on switched-off slots are a normal thing to find in the corpus. They are
not copied and a missing file there is not an error, matching exactly what
`Binary/Exporter.cs` would write.

**Measured.** For all 182 corpus effects whose root has a single child, grafting
that child into a fresh project reproduces the source **byte for byte in the
`BIN_` and `INFO` chunks** — the data the player actually consumes. The control
is a plain `resave`, not the file on disk, because most of the corpus predates
binary version 1710 and is legitimately migrated on save.

## Parts contact sheet

A catalogue you cannot look at is not a catalogue. `out/catalogue.json` describes
28,647 drawing nodes, and no one picks a part out of that by reading metadata:
"Ring, Default material, three-link chain" does not tell you it is a shockwave.
The contact sheet renders one thumbnail per part so parts can be chosen by eye.

Three stages, each usable on its own.

**1. Enumerate.** Collapse the corpus's drawing nodes down to distinct parts and
pick one representative for each. A part's identity is what it renders, how it
moves, what it inherits, which files it loads and the shape of its ancestor
chain — everything except its name and which effect it sits in. The corpus
repeats itself heavily, so this roughly halves the work:

```bash
python tools/parts/enumerate.py out/catalogue.json out/parts/selection.json --renderers Ring,Model,Track,Ribbon
```

Pass `--renderers all` to include Sprite, which is most of the library, or
`--limit N` to take a slice. The representative chosen for a fingerprint is the
one with the shallowest ancestor chain, so reruns pick the same node.

**2. Assemble.** Build one standalone effect per part, all in one process:

```bash
dotnet src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll parts out/parts/selection.json out/parts/all
```

Every part is lifted with `ancestors: controllers`, which is the only setting
that works for Track and Ribbon — not one Track node in the corpus stands on its
own. Thousands of separate `assemble` processes would spend their time starting
the runtime, and the self-test already proves many grafts in one process stay
byte-exact. Output is one directory per part holding the `.efkefc` and its own
copy of the textures, plus `manifest.json`.

**3. Render.** Play every part under the shipped runtime (1.80.7 since 2026-11-27, 1.70e before) in headless
Chrome and keep the brightest frame:

```bash
node tools/parts/render.js --parts out/parts/all
node tools/parts/sheet.js --parts out/parts/all
```

`render.js` is a static file server that also accepts results; the page does the
work and the run ends when the page says so. No browser-automation dependency.
`sheet.js` then writes the contact sheet, filterable by renderer, pack, whether
the part drew anything, and free text. Give it several rendered directories to
get one sheet over all of them:

```bash
node tools/parts/sheet.js --parts out/parts/all,out/parts/sprite --out out/parts/contact-sheet.html
```

Serve the sheet over HTTP rather than opening it from `file://`.

**4. Pick and build.** Clicking a card adds it to a tray on the right, in graft
order, and the tray writes the assembler spec for you: source, node path, and
`ancestors: controllers`, plus optional offset, scale, delay and life multiplier
per part. Save the spec into `out/parts/specs/`, run the command the tray
prints, and the effect is built. The picked set survives a reload, and the
`picked only` filter shows just what is in the tray.

**Align to a lead.** Mark one picked part as the lead and press align. Every
other part is scaled so its measured 90% radius matches the lead's, and delayed
so its brightest frame lands on the lead's brightest frame. Neither number is
tuned. Size scales linearly with a spec's `scale` because both are taken about
the origin, and a part's peak moves by exactly its `delay` because the peak was
measured at the part's authored start and `delay` adds to that start. The lead's
own scale and delay are respected. Scale is clamped to 0.1 to 10.

A part that peaks later than the lead would need a negative delay, and the
assembler can only pull a part earlier as far as its outermost carrier's
authored start, often frame 0. So when any delay comes out negative, align
pushes every part later instead, lead included, and the peaks still coincide.
The tray says when it does this, and warns when a part or the lead was clipped
when measured, since a clipped size is a lower bound and the scale is then off
in a known direction.

Verified by rendering each aligned part on its own. The lead was a particle
ring, aligned against an aura and an impact glow:

| Part | Measured before | Rendered after align |
|---|---|---|
| Particle ring, lead | size 5.38, peak frame 24 | size 5.49, peak frame 54 |
| Aura | size 2.49, peak frame 54 | size 5.07, peak frame 54 |
| Impact glow | size 1.45, peak frame 0 | size 5.49, peak frame 54 |

Every peak landed on the same frame, and sizes agree within about 8%; the lead
itself varies about 2% between renders. Combined, the unaligned effect showed
only the ring, while the aligned one reads as a single impact, drawing 9,717
pixels at its peak against 1,198. Align matches extent, not brightness: the glow,
scaled up 3.71 times, now washes out the centre of the ring, so an additive part
may still need its scale brought down by hand.

**Filmstrips.** A manifest entry may carry `strip`, a list of frame numbers, and
the render page snapshots each one alongside the usual brightest frame.
`strip.py` joins them into one labelled row per effect plus a stacked
`all-strips.png`. This is the only fair way to judge an assembled effect: a
single brightest frame cannot tell a column that bursts at its end from one that
bursts at its start. Strip frames are drawn even off the three-frame sampling
grid, but only grid frames feed the trace, so peak and visibility frames keep
their meaning. `render.js --manifest` renders effects straight out of a corpus
without writing a manifest into it; `--out` takes the thumbnails and report.

**Seed A/B renders.** One page plays every entry in one Effekseer context, and
the context's random state runs on from play to play: the same file listed twice
can come out different (46 of 159 wind nodes did, up to 69% of their pixels).
Give each entry the same `"seed": <int>` when comparing renders, e.g. an effect
against a copy with one value changed; the page then calls
`handle.setRandomSeed(seed)` right after `play`, and identical files render
pixel-identical. Both `tools/parts/render.js` and `tools/parts/gamecam/render.js`
take it. To keep the random draws in the same order in the copy, narrow a range
instead of fixing it (zero a `[2.3..9.9]` as `[0, 0.0001]`; see § Procedural
lightning bolts on new ranges).

The seed fixes every random: the runtime makes an effect's instances at its first
update, not in `play`, so seeding right after `play` is early enough (seed 7
renders the same wherever it sits in a manifest, seed 8 differs). What a seed does
not fix is a file material's `$TIME$`: it is the renderer's clock, which runs on
through every earlier play of the same context, so a seeded `.efkmat` part still
moved with its place in the manifest (a ToonImpact part by up to 189 levels).
Since 2026-10-18 the gamecam page plays each seeded entry in an Effekseer context
of its own, so a seeded job no longer depends on the jobs before it; unseeded
entries share one context as before and render byte-identical to the old page.
`tools/parts/render.js` (the black contact-sheet page) still shares one context
for seeded entries too, so render `.efkmat` A/B pairs with the gamecam page, or
render the same file twice and check the pair matches (`MGC_W3_WindShield`'s
sphere nodes differed between seeded plays there).

```bash
node tools/parts/render.js --parts "<Effekseer tool folder>" --manifest out/parts/sources/packs/manifest.json --out out/parts/sources/packs
python tools/parts/strip.py out/parts/sources/packs
```

**Colour.** `colours.py` names each rendered part's dominant colour from its
thumbnail, weighting each lit pixel by how far it stands out from the ground.
Names alone miss most of it; plenty of green bursts are called `Node`.

```bash
python tools/parts/colours.py out/parts/all,out/parts/sprite out/parts/colours.json
```

**Two things to know when writing specs by hand.** Omitting `node` does not graft
the whole effect: it grafts the first root child only. For an effect with several
root children, list each as its own part with the same delay, scale and offset.
And align is wrong for anything meant to unfold. It lands every peak on one frame,
which suits an impact; a three-part test collapsed into a single flash at frame
54 with nothing after 66. A sequence needs its delays set from the source effects'
own filmstrips.

**Trial, 2026-09-13.** Seven effects were built from parts of 17 source effects
across six packs and the stock set (the specs of both rounds are gone):

| Effect | Built from | Parts |
|---|---|---|
| Column of light, explosion at the end | stock light pillar, stock explosion, MCG light burst | 3 |
| Planetary grand cross convergence | four Astrology zodiac planets, MCG charge, 3D pack cross, MCG burst | 7 |
| Repeated green energy explosion | Stormforge vacuum burst three times, stock poison cloud three times | 15 |
| Starred recovery | stock heal, Sanctuary revitalize | 4 |
| Horizontal energy beam | MCG charge, Blast charge beam, MCG burst at the tip | 3 |
| Vertical energy beam | MCG charge, Blast focus beam, stock explosion at impact | 5 |
| Ice explosion | Frostforge flash freeze, stock ice AoE, 3D pack ice streaks | 3 |

All seven assembled and verified first time and drew. On the first filmstrip
review three read as intended straight away. Four needed one round of tuning,
all of it spec values rather than code: identical planet signs, repeated bursts
too close in place and time to read as repeated, a star burst landing late, and
an ice crystal outgrowing the frame.

**Playing them in RPGReactor.** The seven are installed in a separate project,
`<your RPGReactor test project>`, as animations 151 to 157
named `Assembled: ...`, each effect in its own folder under `effects/Assembled/`.
`SCRATCH PROJECT` was not used, because its `effects` folder is a junction into
the source repository's `template/Demo/effects`, which is tracked on `main`. The
test project is a copy of the scratch project with a real `effects` folder. Its
`3d`, `audio`, `movies`, `img/fogs` and `img/parallaxes` are still junctions into
the Demo template, so treat those as read-only and never delete the project with
a tool that follows junctions. The scratch tools do not know about it, so a
scratch rebuild neither updates nor removes it. Rendered from their installed
location, all seven loaded with no missing files and matched the trial render
pixel for pixel.

**Second round: one art series per effect.** Played in RPGReactor, only the ice
explosion satisfied. The problem was not colour or timing but drawing style
mixing across sources, plus some poor part choices, such as zodiac-sign orbs
standing in for planets and stock poison clouds beside Stormforge wind. The
other six were rebuilt so that every part comes from one artist's series, chosen
after rendering 46 candidate source effects as filmstrips. All six are installed alongside the first versions as
animations 158 to 163, named `Assembled (series): ...`, under
`effects/Assembled/Series/`.

| Effect | Series | Parts used |
|---|---|---|
| Column burst | MCG Holy | Holy Ascent column, Holy Impact burst |
| Grand cross | AstrorogeVFX | Selene Grace moons, Astroforge Blast planets, Event Horizon black hole, Genesis Nova finale |
| Green burst chain | Stormforge | vacuum burst three times, Storm Conjuration glyph rings |
| Star recovery | Sanctuary | Resurrect star trail, Regenerate stars, Revitalize star cloud |
| Horizontal beam | Blast | energy beam shot, charge beam, single blast at the tip |
| Vertical beam | Blast | focus beam aiming rays, satellite beam, focus beam impact dome |

Many series effects paint a full-frame backdrop: a `RENDER BG` or `Color BG`
layer, a galaxy backdrop, a haze or a whiteout. Those root children were left
out deliberately; lifting a whole effect would have dragged them in. The only
tuning needed was shrinking Genesis Nova's star field, which otherwise filled
the frame and outlasted a 200-frame render.

The spec's `catalogue` is written as an absolute path, because a generated spec
that resolves wherever it is saved beats one that depends on its own depth.
`sheet.js` takes `--catalogue`, `--specdir`, `--outdir` and `--dll` if those
defaults are wrong.

The page's CSS and script are `sheet.css` and `sheet-page.js`, inlined at build
time so the output stays one self-contained file. Edit those, not the emitted
HTML.

**Verified end to end.** Three parts picked from the sheet by clicking
— an MCG lightning-ball emitter, a Death Dancer aura and an MCG impact glow —
produced a spec that assembled cleanly (12 nodes, verify OK, each part carrying
its own three ancestor links) and rendered.

**Measured, 2026-09-12.** Sprite was run as a second pass because it is two and
a half times the rest of the library put together.

| | Parts | Drew | Blank | Failed |
|---|---|---|---|---|
| Ring, Model, Track, Ribbon | 3271 | 2870 | 357 | 44 |
| Sprite | 8412 | 7332 | 1076 | 4 |
| Total | 11683 | 10202 | 1433 | 48 |

Assembly took about 1h40m for all of them and used 1.7 GB, because each part
keeps its own copy of the textures it needs. Rendering took 16 minutes.

Three things worth knowing before reading the sheet.

**Playing before the effect finishes loading fails silently.** `loadEffect`
fetches the effect and every texture it names. The first run of the page played
on the next tick and reported all twelve sample parts blank. The page now waits
for the load callback, with a timeout that is recorded rather than swallowed.

**Simulation runs every frame; drawing does not.** Drawing is the expensive half
under SwiftShader, so frames are sampled every third one. A part's brightest
moment is not sharp enough in time for that to cost anything real.

**A black ground hides a lot of the library.** Nearly a quarter of the parts that
show nothing on black are subtractive, which on black can only darken what is
already at the floor; alpha-blended parts with dark textures fare little better.
Anything blank on black is retried on grey, and "lit" means differing from the
background rather than being bright, or the retry would score zero for the same
reason. This recovers 1,048 parts, and the sheet tags them `grey bg`.

**Every part that draws is measured for size.** From the brightest frame the page
records a bounding box, the union box over the whole run, and the radius around
the effect origin that holds half and nine tenths of the drawn pixels, with a
flag when the part touches the edge of the frame, in which case its size is only
a lower bound. The radii are percentiles rather than box sides, so one stray spark
cannot inflate them, and they are centred on the origin because a spec's `scale`
is applied about the origin. Pixels are converted to effect units on the plane
through the origin, so the figure is an apparent size from this camera, which is
what matters when parts are seen together. Each card shows its 90% radius, and
the sheet can sort by it.

The measurement was checked for linearity by assembling the same part at scale
0.5, 1 and 2. For one part the 90% radius came out at 0.52, 1.0 and 2.0 times the
unscaled value; for another, 1.92 at double size. A small part scaled down can
fall below the visibility threshold and stop counting as drawn.

Across the library, 11.6% of the parts that draw touch the frame edge at their
peak, so their size is a lower bound. Track and Ribbon are clipped twice as
often as the rest, at about 21%, because trails run long. For the parts that fit,
the 90% radius in effect units spreads like this:

| Renderer | Parts | 10th pct | Median | 90th pct |
|---|---|---|---|---|
| Sprite | 6527 | 2.49 | 5.07 | 10.46 |
| Ring | 1311 | 2.69 | 5.38 | 11.08 |
| Model | 710 | 2.80 | 5.49 | 12.01 |
| Track | 386 | 3.42 | 6.58 | 11.60 |
| Ribbon | 89 | 3.73 | 6.73 | 12.32 |

A part at the 90th percentile is about four times the size of one at the 10th,
which is the mismatch two parts picked at random would typically show.

**A blank thumbnail is not proof of a dead part.** BackDistortion draws nothing
in this harness at all, which is a known limitation and not a broken part: this
page does not capture the backdrop, and it is a flat colour, which a distortion
leaves as it was. Check distortion with `verify.html?backdrop=checker`
(§ Render harness). A
part lifted with its chain but none of its siblings can also look nothing like
it does in its source effect, so a thumbnail is a hint rather than a promise.
Where the brightest frame lands in the last tenth of a part's run, the sheet
says "peak at end": the run may have been cut off rather than finished, and 830
parts are in that position.

**Backing the camera off was tried and does not help.** It is the obvious first
guess for a blank part, so it is worth recording that it was measured and
failed: every part that draws, draws at distance 40, and not one of 667 blanks
recovered at 140, 450 or 1400.

**48 parts fail to load, and the fault is in the source packs.** They carry
`.efkmat` file materials that name `Textures/Distortion01.png`, a path that
exists only in Effekseer's own `Sample/00_MaterialBasic` and in none of the packs
that ship those materials. The original effects fail the same way.

Chrome needs `--enable-unsafe-swiftshader`, which `render.js` passes. Headless
has no GPU, and without it WebGL is refused outright rather than falling back —
which looks exactly like every effect drawing nothing.

## Editing a copy of an effect

`edit` changes named values on a copy of an existing effect. It loads the whole
source (so project settings, procedural models and dynamic equations need no
repair), sets each value, copies resources beside the output, saves, then reads
every value back from the saved file and compares it with the request. The
source is only read. A path through any property marked `[IO(Export = false)]`
is refused, since those are silently dropped on save.

To stretch the whole effect's authored time before per-node `edits`, use a
top-level `retime` (unknown keys, including a misspelled `factor`, are errors):

```json
{ "source": "Comet.efkefc", "retime": { "factor": 2 }, "edits": [] }
```

`factor` must be finite and positive: 2 is half speed, 0.5 is double speed.
Life, generation intervals/offsets, fades, UV animation frame lengths,
alpha-cutoff transition frames and 1.8 collision lifetime reduction scale by
the factor. PVA/SinglePVA/AxisPVA velocities (including ring PVA) and every UV
scroll rate divide by it; PVA accelerations, Gravity and Force/Wind strengths
divide by its square. Random ranges are retained. Integer durations and key
frames round to nearest (ties to even); every non-exact rounding is printed.
Set `endFrame` explicitly to override the scaled editor preview end.

Time FCurves scale key frames and both handle X coordinates while preserving
values, handle Y and interpolation, and use `Sampling` 1 through the same
helper as `keys`/`shift`. Percent keys and their Sampling remain unchanged:
they follow the stretched lifetime. Existing Percent keys outside 0..100 print
a warning because they never play. Saved curves are checked for frames,
values, handles, interpolation, Timeline and Sampling. Per-node edits run
after retime and can override it; a foreign `add` subtree arrives afterwards
and is not retimed, while an in-project copy inherits its already retimed source.

A curve's `OffsetMin`/`OffsetMax` (`dump` prints them when set) are not time and
retime leaves them alone: the runtime adds one random pick from that range to the
curve's value for each particle (`FCurve::GetOffset`; rotation, location, scale,
colour, alpha cutoff, UV and custom data curves). They are in the runtime's units,
which differ from the keys' for rotation: keys are degrees, the offset is radians
(the writer multiplies keys by pi/180 but stores the offset as it is).

Unsupported controls print node/path warnings and remain unchanged: dynamic
equations, velocity-dependent Vortex/Turbulence/Drag/AttractiveForce strengths,
sound delays, parent-follow steering, NURBS motion and Track/Ribbon sampling.
1.8 GPU particles scale lifetime/offset, initial/angular velocity and gravity;
their discrete emission, damping, vortex and turbulence controls warn. Spatial
procedural noise frequencies/powers remain unchanged (neither core has a
procedural noise speed field). Infinite UV frame lengths remain infinite.
Setter clamping and rounded key collisions are reported. This is authored
retiming; a field or curve whose stretched numbers exceed the core's numeric
range prints a warning and remains unchanged while other fields continue.
With discrete spawn/update approximations, verify the saved dump and
live-instance trace. Preview-speed settings and game animation database sound
cues are outside this operation.

```bash
Niagara2Efk edit out/edits/ThunderFall-lightning.edit.json "<project>/effects/Edited/ThunderFall-lightning/ThunderFall.efkefc"
```

A spec names nodes by child index from the root (`"1/0/0"`, as in the
catalogue), optionally guarded by `expect` (the node's current name), and sets
values by EffekseerCore property path, which is also how the EDIT chunk spells
them: `"CommonValues/Life": 5`, `"CommonValues/GenerationTime": [2, 3]` (a
random range), `"LocationValues/Fixed/Location": [0, 12, 0]`,
`"DrawingValues/TrailColorCenter/Fixed": [255, 255, 255]`, and enums by integer
or name. A random colour range (the dump shows `rgba([73..128], 0, [84..128], 255)`)
is written with `"DrawingValues/ColorAll/Easing/Start": {"min": [110, 0, 0, 255],
"max": [255, 0, 0, 255]}`: four bytes each, ordered, 0..255. Keep the random
range on one channel: Effekseer draws each channel independently, so a range
across several can produce off-hue streaks. For a random brightness at one hue,
add `"space": "hsva"` and give the ends as the runtime's raw H, S, V bytes (H
0..252 is a full turn, 42 per 60 degrees; the dump then shows `hsva(...)`):
`{"min": [21, 255, 128, 255], "max": [21, 255, 255, 255], "space": "hsva"}` is
an orange from half to full brightness. `"space": "rgba"` turns a slot back
without converting its values; without `space` a slot keeps its own. Decode the source with
`efkefc_dump.py` to find paths. Old files keep
colour in legacy spots (`DrawingValues/Sprite/ColorAll`,
`DrawingValues/Track/ColorCenter_*`); load migrates them, so read a no-op edit's
output for the live layout.

`Niagara2Efk dump <effect> [node ...]` prints every saved value of the chosen
nodes in that same path spelling, then the procedural models they use (see
[Procedural models](#procedural-models)). Beside each keyed FCurve it also prints
`.../Sampling` (1 follows the curve exactly; the default 10 steps through it)
and the curve's `.../Timeline`: `Percent`, the default, reads key frames as % of
the node's life, `Time` reads them as frames. Keys meant as frames on a Percent
curve play at the wrong time; set `Timeline` to `Time` in the same op.
Whole-number fields also take a JSON float with no fraction (`60.0`, as Python
writes it); `2.5` is refused.

File materials accept named per-node values in `set`, on both builds. Set
`RendererCommonValues/Material` to `File` and `RendererCommonValues/MaterialFile/Path`
first, then `RendererCommonValues/MaterialFile/Uniforms/<UniformName>` to a number
(float1) or an array of exactly 2, 3 or 4 finite floats matching the declaration.
Use `RendererCommonValues/MaterialFile/Textures/<UniformName>` for a texture path,
absolute or relative to the spec, copied beside the output like other resources.
The names are the material's shader parameter names, case-sensitive, not display
labels. Unknown, ambiguous or wrong-kind names are refused. `dump` prints these
same paths; `edit` reloads and compares every requested value after resource copying.

A resource is copied beside the output only when the destination does not already hold the same bytes (length and hash,
the clash check's test). Before 2026-12-08 the copy was skipped only when the two paths were equal as text, so an
in-place edit from a worktree, whose source resolved through the `out/` junction while its output did not, copied a
file onto itself and failed with IOException (skill H m35 2026-12-04, skill K r4 2026-12-02).

An unknown key anywhere in a spec (`"ops"` for `"edits"`, `"sets"` for `"set"`,
`"frm"` in a `shift`) is an error that names the key, where it is, and the keys
that are allowed there; nothing is written. Before this, a misspelt key was
skipped and the edit reported `VERIFY OK` with 0 values set. Keys starting with
`//` are comments and are allowed at any level. Path keys inside `set` are
checked separately, when they are resolved against the node.

An op may also carry `"add": {"from": "<path>", "name": "..."}`: it appends a
copy of the `from` node (with its subtree) as the LAST child of `node`, through
the editor's own clipboard, so no existing index shifts. `expect` then guards
the parent, `set`/`tint` apply to the new copy, and later ops address it as
`<node>/<old child count>`. A path value of `""` clears that resource slot.
An op's `"shift": [{"curve": "ScalingValues/SingleFCurve/S", "from": 21, "by": 40}]`
moves every key of that FCurve at or after frame `from` by `by` frames, handles
included, and verifies the saved key frames.
An op's `"keys": [{"curve": "LocationValues/LocationFCurve/FCurve/Y", "points": [[0, 0], [12, 5]]}]`
replaces every key of a float FCurve with straight lines through `points`
(`[frame, value]`) and verifies frames and values. It also takes a colour channel
(`DrawingValues/ColorAll/FCurve/FCurve/R`, `G`, `B`, `A`: int curves, 0..255), whole
values only; a fraction is refused rather than rounded.

Both write curves the runtime plays exactly, and refuse the two ways a curve
silently plays something else:

- **Sampling.** A saved curve reaches the runtime as samples every `Sampling`
  units from its first key, joined by straight lines (EffekseerCore
  `FCurve.GetBytes`, runtime `FCurve::GetValue`; the editor previews the same
  data). At the default 10 a key between samples is smoothed away: a pop at
  frame 1 became a 10-frame ramp, a hold that ended at 42 started shrinking at 40.
  `keys` and `shift` set the curve's `Sampling` to 1 (read back like any `set`
  value) unless the same op sets `<curve>/Sampling` itself.
- **Percent timeline.** On a `Timeline` `Percent` curve the key frames are % of
  the node's life, and keys outside 0..100 never play. `keys` refuses points
  outside 0..100 there; `shift` refuses unless the node lives exactly 100 frames
  (1% = 1 frame) and every moved key stays within 0..100. The fix is to set
  `"<group>/Timeline": "Time"` in the same op's `set` (applied before `shift` and
  `keys`), so every key counts in frames; `"percentOfLife": true` on a shift says
  `by` is meant as percent. A fresh location FCurve defaults to Percent. The
  Shineforge sequence lost its orb fade this way (life 280, keys moved to 255 and
  280 per cent); the installed copies have `-timing` variants
  (`out/edits/timing-fix-20261001`).
A spec's top-level `"endFrame": N` sets the Effekseer editor's preview range end
(`Core.EndFrame`, saved in the EDIT chunk only; the runtime ignores it). Pack
effects save it at their own length (Lightforge: 120, looping), so the editor
preview of a LENGTHENED effect stops or loops early unless this is raised. The
RPGReactor editor's animation preview also plays to it, so a too-large value (the
`720` many of our specs carry) shows empty frames after the effect: set it to the
effect's real end (§ Installing an effect into a game project). Changing it
leaves BIN_ byte-identical; `dump` does not print it (read it back from the EDIT chunk,
`EfkEfc.cs` format). A copy placed under the same controller follows the
same particle, which is how to layer a glow, a core and filaments on one
projectile (a projectile's tail was built this way).

### Procedural models

A procedural model is a mesh the runtime builds from numbers (a sphere, cone,
cylinder or a `Spline4` profile spun round an axis, or `Ribbon` strands, with
shape noise and a 3×3 vertex-colour grid), so there is no `.efkmodel` file to
ship. Models live in a project-level list (`Core.ProceduralModel`, the editor's
"Procedural Model" window), and a node's `DrawingValues/Model/Reference` (or its
spawn shape, `GenerationLocationValues/Model/Reference`) holds only an index into
it. The packs lean on them: 1,226 Model-renderer nodes in the catalogue use one,
664 use a model file.

A spec's top-level `"procedural"` list changes or creates models. It runs before
`edits`, so a node can reference a model the same spec creates:

```json
{ "source": "Base.efkefc",
  "procedural": [
    { "add": "BeamTube", "set": { "Shape/PrimitiveType": "Spline4",
        "Shape/Point1": [0.2, 0], "Shape/Point2": [0.5, 0.3], "Shape/Point3": [0.5, 0.7],
        "Shape/Point4": [0.2, 1], "Mesh/Divisions/X": 24,
        "VertexColor/ColorLowerCenter": [255, 200, 80, 255] } },
    { "add": "BeamTubeWide", "from": 0, "expect": "BeamTube", "set": { "Shape/Point2": [0.8, 0.3] } },
    { "index": 0, "set": { "ShapeNoise/WaveNoisePower": [0.05, 0, 0.05] } } ],
  "edits": [ { "node": "0", "set": { "DrawingValues/Type": "Model",
      "DrawingValues/Model/ModelReference": "ProceduralModel",
      "DrawingValues/Model/Reference": "BeamTube" } } ] }
```

- `"index": N` changes model N; `expect` guards its current name.
- `"add": "<name>"` appends a new model (so no existing index shifts), from the
  defaults (a Mesh sphere, 10×10 divisions) or, with `"from": N`, as a copy of
  model N (`expect` then guards model N). A copy is how to change one node's
  shape without changing every other node that shares the original. Names must
  be unique; an `add` whose name already exists is refused.
- Values use the model's own property paths, the ones `dump` prints under
  `### procedural <i> <name>`: `"Shape/Point2": [0.9, 0.08]`,
  `"VertexColor/ColorLowerCenter": [255, 255, 255, 255]`, `"Mesh/Divisions/X": 24`.
- A node's `.../Model/Reference` takes a model index or a model name. A name must
  match exactly one model (the error lists the project's models otherwise). The
  reference only draws with `.../ModelReference` `ProceduralModel` and the group's
  `Type` `Model`; a reference set without both prints a `WARNING`, as does an
  added model no node references.

For a Spline4 mesh the points are (radius, depth), the profile is a natural cubic
through all four (vertex rows spaced by distance along the control polygon), spun round
the axis; with the model's `UV/UVSize` = (Divisions X - 1, Divisions Y - 1) each
facet quad gets one copy of the texture, so a cell texture drawing its borders and its
bottom-left to top-right diagonal draws the mesh's own wireframe; vertex colour "Lower" is the depth-0 end (UV v = 1 - depth).

**How a texture lands on a procedural model** (runtime
`ProceduralModelGenerator.cpp`). On a Mesh, U runs around the swept arc
(`Mesh/AngleBeginEnd`) and V along the profile, 1 at the first point and 0 at
the last; the texture wraps once around whatever arc is swept, and
`Mesh/Rotate` turns it into a spiral. A Ribbon strand is a strip like a trail:
U across its width, V along its length; `RibbonScales` tapers it,
`RibbonAngles` twists it, and the `Point` cross-section builds no triangles at
all. Vertex colours follow the same U,V (Left/Right are a strip's edges), and
the model's `UV/UVSize` and `UV/UVPosition` remap U,V (`uv * size + position`).
Shape noise is baked once, so a tendril cannot wriggle on its own. For a
texture with a shape on it: crop its empty margins with `UV/UVSize` and
`UV/UVPosition`, set repeats to strip length / (strip width x tile
width:height) or the shape stretches out of recognition, and show a single
sprite once with a partial sweep (a curved card) rather than a full 0..360
wrap. Detail finer than about a tenth of a strip's width does not survive the
battle camera.

**Further procedural findings** (Codex's lab, checked against its files): a spawn shape on a procedural model
(`GenerationLocationValues/Type` Model, `Model/ModelReference` ProceduralModel)
puts particles at random points on the triangles (`Random`), on vertices
(`Vertex`/`RandomVertex`) or at triangle centres (`Face`/`RandomFace`), with no
edge mode. `VertexColorNoise` shifts the vertex colour channels only (never
position or alpha), so equal power on all three channels gives rainbow patches;
put power on one channel for single-hue mottling. A per-facet wireframe without
the diagonal (a quad grid) reads better on spheres and cylinders; the diagonal
suits faceted shapes. A flipbook on a model keeps the model's own UV crop, so
animate atlas cells with the full model UV and a flipbook. A shaped slash sprite
scrolled along a partial-sweep arc does not read as a swing; use a band texture
for scrolling, or the sprite once, fitted.

An `add` op with `"file"` (a node copied out of another effect) carries the
procedural models that subtree references: each definition is appended to this
effect's list and the pasted references are repointed (the assembler's repair).
Identical definitions carried by several adds in one spec share one model.
Dynamic equations the subtree references are carried the same way (appended, references repointed; effectjob's
combine relies on it for builds with `--component-scale-curve`); a subtree whose equations read the project's inputs
(`@In0`..`@In3`, `@1`..`@4`) is still refused: use the assembler for those.

**Dynamic equations.** A spec's top-level `"equations"` list changes or creates the project's dynamic equations (the
editor's Dynamic Parameters window, at most 16 per effect). It runs first, so a value can reference an equation the
same spec creates:

```json
{ "source": "Base.efkefc",
  "equations": [
    { "add": "Pulse", "code": "s = 1.0 + 0.7 * sin(6.2831853 * @GTime)\n@O.x = @P.x * s\n@O.y = @P.y * s\n@O.z = @P.z * s" },
    { "index": 0, "expect": "Pulse", "code": "@O.x = @P.x\n@O.y = @P.y\n@O.z = @P.z" } ],
  "edits": [ { "node": "0", "set": {
      "ScalingValues/PVA/Scale/DynamicEquationMin": "Pulse", "ScalingValues/PVA/Scale/DynamicEquationMax": 0 } } ] }
```

- `add` (unique name, with `code`) appends; `index` (with `expect` as a guard) changes the code. Every equation
  written is compiled the way the exporter compiles it and refused if it does not compile: the exporter would write it
  as empty bytecode and the runtime would keep the stored number without a word. VERIFY reads each back (name, code,
  still compiles) and checks every value's reference reaches the same equation after saving.
- The code (`EffekseerCore/InternalScript`): `@O.x`..`@O.w` out; `@P.x`..`@P.w` the value the reference sits on (its
  min, its max or the fixed value: one equation serves both ends of a range); `@GTime` the effect's time in seconds
  (updated frames / 60, Effekseer.Parameters.cpp ApplyEq); `@PTime` the parent's age in seconds; `@In0`..`@In3` the
  project's inputs; temporaries (`s = ...`); `sin`, `cos`, `rand`, `step(edge, x)` (x >= edge: 1).
- A value's `DynamicEquation` (Fixed vectors), `DynamicEquationMin` / `DynamicEquationMax` (ranges) take an equation
  index, a unique name, or `null` to clear; setting one switches the value's `IsDynamicEquationEnabled` on (read back
  too). Only values the editor offers an equation on are accepted (`CanSelectDynamicEquation`): SinglePVA,
  SingleEasing and the FCurve types have no reference in the runtime (Effekseer.Scaling.h) and are refused.
- When it runs: a Fixed scale's equation every frame (UpdateScaling), so the value follows `@GTime` live; PVA and
  Easing equations once, when the particle spawns (InitScaling), and the runtime still draws between min and max.
  Checked in battle: `out/edits/ot2-boost-spawnpulse-20261114` (a row of PVA dots keeps each dot's birth size, a row
  of Fixed dots pulses together; `scratch/measure_dots.py`).
- `dump` prints a reference as `#<index> "<name>"` (an unset one prints nothing) and each equation once, as
  `### equation <i> <name>` with a `Code = "..."` line (JSON string, `\n` line breaks).

`dump` prints a node's reference as `#<index> "<name>"` and each model once at
the end (a whole-effect dump lists every model; a node dump lists the models
those nodes use). Every edit now also checks, after saving, that the model list
and the definition each node's reference reaches are identical to what was
saved; it reports this on the `VERIFY OK` line.

### Building an effect from scratch

`tools/author/efkauthor.py` packages these lessons as helpers for writing such
specs (standard library only; test: `python tools/author/test_efkauthor.py --work
out/tests/author`). A `Spec` starts from a `blank` base; `Spec.fresh` adds a part
copied from the blank file (inherits nothing), `Spec.copy` copies a part of this
effect; helpers cover lifetimes (`once`, `emit`, `delayed`), placement
(`at`, `on_circle`, `ring_of`, `rising`, `floor_tilt`), motion (`spin`, `grow`,
`scale_keys`, `spin_keys`), renderers (`model_node`, `sprite`, `hidden`,
`scroll`, `flipbook`), shapes (`spline4`, `sphere`, `cylinder`, `flat_disc`,
`ribbon`, `noise`, `rows`, `fade_rows`, `soft_edges`, `uv`, `facet_uv`, `card`,
`repeats`) and `spline4_rows`, a port of the runtime's profile curve to preview
where a Spline4's vertex rows land. `Spec.build` runs `edit` and raises on
anything but `VERIFY OK`.

Lessons from building ten effects out of procedural models (crystal bursts
356-359, tornado 355, chain binds 360-364):

- **Start from `blank`, never `sprite`.** The sprite burst carries gravity
  (`LocationValues/PVA/Acceleration/Y` -0.08), random velocity, a shrinking
  random scale and a random life. Every copied node inherits them: lab shapes
  shrank to nothing, and rising flames and sparkles in two installed effects fell
  through the floor until the acceleration was zeroed.
- **`add` copies everything the source node has by then**, including settings
  meant only for it (a floor tilt laid a sigil card flat). Reset what a copy
  should not inherit, or copy a fresh node out of the blank file:
  `{"node": "root", "add": {"file": "blank.efkefc", "from": "0", "name": "..."}}`.
- **The battle camera looks straight ahead.** Floor discs and rings are tilted
  about 65 degrees on X towards it, as the packs do; flat they are edge-on. Parts
  standing on the true floor never meet a tilted ring on screen, so parts that
  should start on the ring are children of a tilted, non-drawing controller
  (sprites stay upright, being billboards), and 3D parts come from above or
  around instead. The eye sits level with the target's feet, so at 65 degrees a
  ring shows 91% of its height and can read as a hoop standing behind the target;
  a ground ring under a column read as a floor ring at 25 degrees
  ([Procedural beams](#procedural-beams), side-by-side captures). Judge the tilt
  in battle, per effect.
- **Plane ribbons whose strip faces sideways are edge-on**: chains or tendrils
  radial to the camera vanish into lines. Use the `Cross` cross-section.
- **Fit shaped textures** (section above): crop margins with the model's UV,
  repeats = length / (width x tile aspect). Only then did chain links read.
- **A coloured texture tints badly**: a purple chain tinted gold turns brown.
  Use a desaturated, brightened copy for other palettes.
- **Flipbook sprites** (flames, sparkles): the drawn shape fills only part of
  each cell, so they need roughly 2-3x the scale you would guess;
  `DrawingValues/Sprite/Position` Fixed with LL/LR at y 0 and UL/UR at y 1 stands
  each one on its spawn point. Stop emitting so the last ones die with the rest
  of the effect, or stragglers outlive it.
- **Dark versions**: dark parts are Blend (additive dark is invisible); give
  them violet tips or rims and check on grey and on black. Wide dark ribbons at
  the same radius as the subject bury it: keep them thin, transparent and
  outside.
- **Brightness stacks**: several additive layers in one place (holy, lightning)
  turn the centre white and swallow a sigil; it reads in the moment it pops in.
- **Lightning**: shape noise is baked once, so flicker comes from a flipbook or
  from re-spawning a bolt at a random turn; a strike from the sky needs to be
  long enough to leave the top of the screen; a glow for a re-spawned bolt must
  be its child. Zigzag bolt strands: see § Procedural lightning bolts.
- **Render with the game camera** (`tools/parts/gamecam/render.js --harness
  <project>/js/libs`) and check the live-instance trace reaches 0; then
  `tools/ingame/run.js` for the real first-cast freeze. Isolate a missing part
  with a debug copy where every other node has `IsRendered` false.
- **A Spline4 built from the defaults needs all four points**: one left unset
  keeps its default ((1,0) (1,0.5) (1,1) (1,2)) and bends the profile; `edit`
  now warns. (A `#` comment in a generator script swallowed `Point4` and folded a
  crystal's top into a bowl.) `edit` writes its log beside the spec, so building
  straight into a game project leaves only the effect and its textures there;
  `tools/install/install.py` does the whole checked install.
- **Regenerating a texture under the same name** next to an earlier build makes
  the resource copier keep both (hash suffix) and the read-back fail; the
  message now says so. Delete the stale copy or rename the texture. In a folder
  other effects share, the same-named file is theirs: `edit <spec> <out>
  --shared-folder` (what `tools/install/install.py` passes there, since
  2026-12-06) accepts the renamed copy when it holds the asked file's bytes and
  prints a `SHARED:` line naming it.

**Track facts behind that example** (1.70 runtime,
`EffekseerRenderer.TrackRendererBase.h`): index 0 is the OLDEST point, so
`TrackSizeFor` is the tail end and `TrackSizeBack` the head; the non-`Middle`
colours apply at both ends and `*Middle` at the midpoint; colour easing runs
per point over that point's own age, which is what fades a tail from head to
tail. Left/Right colours are multiplied by the colour texture, so over a soft
bar such as `DCSD_GradientV_002` an edge-only tint is invisible.

A spec with no edits is byte-identical, in all three chunks, to Effekseer's own
resave of the source with its resources present. Specs and a before/after strip
for the first job are in `out/edits/`; `render.js --thumb 320` saves full-size
frames for judging detail.

### Making a Thunderforge bolt read as lightning

The Thunderforge pack draws all its electricity as thin wispy tendrils; no effect in
it has a conventional bolt. At the game camera, `EVFXForge03_06_ThunderFall` node 1's
bolt reads as a thin wisp, and straightening or widening it naively gives flat white
slabs or a smooth beam. Worked out on that bolt (specs in `out/edits/`:
`ThunderFall-lightning`, `-fluid`, `-goldarcs`, `-goldarcs-jagged`):

- **A Track is the position history of its points, sampled once per frame** from a
  moving parent. Speeding the fall gives a few corners, not a bolt. An instant bolt
  needs all its points spawned in one frame by a **Line** spawn (Type 4, Order).
- **Line `PositionNoize` moves points ALONG the line only.** Sideways kinks come from
  randomising `PositionStart`/`PositionEnd` X/Z, drawn per point.
- **Track width is multiplied by the node's scale**, which in this pack is a random
  easing that includes negatives. Fix the scale at 1 first; at camera distance 40 a
  width of 0.6 is invisible and 3 reads well.
- **Flat slabs come from segment length against ribbon width**, not orientation: a wide
  ribbon over many one-unit segments folds at every kink. Use fewer points (about 6)
  with SplineDivision 8 and TrailSmoothing on for long clean curves.
- **Jaggedness belongs in the shared falling path**: Movement Controller turbulence
  (`LocalForceField1/Type` 1, FieldScale 0.5, Power 3, Octave 2; stronger = Power 5,
  FieldScale 0.3, Octave 3 plus a Drag field, LocalForceField2 Type 7, Power 0.5, so
  arcs don't drift off the impact). A force field of Type None is off whatever its
  sub-settings say, and this pack fills in turbulence values on such nodes.
  Per-point jitter separates the core from the glow.
- **A sharp core inside a smooth glow reads as lightning; one smooth ribbon reads as
  rope.** The first bolts that looked like lightning at the game camera (thunder pilot,
  2026-09-28) used a thin zigzag core (width 0.25,
  16 points, SplineDivision 1) inside a wide soft glow (width 3, 8 points,
  SplineDivision 8), with Movement Controller turbulence Power 5, FieldScale 0.3,
  Octave 3 and a Drag field of Power 0.5. Six smoothed points on a single ribbon gave
  soft S-curved ropes.
- Track `*_Easing` colours in this pack are dead data (colour type Fixed); the
  visible colour is inherited from the parent controller.
- A texture on the procedural trail varies with every strike; a flat sprite repeats
  and ghosts when strikes overlap. Prefer the trail for anything that re-strikes.
- The harness is deterministic per batch slot: render each variant alone when
  comparing settings, or you compare different random paths.

### Procedural lightning bolts

A bolt built as a procedural Ribbon strand, carrying a bolt texture, replaced the
Track bolts above (2026-10-06; scripts in
`out/edits/lightning/sparkforge-procedural/thunderfall/`). The user's approved version
carries their own tiling bolt texture; the same approach (fit a procedural model
to a texture the user supplies) is the default for their future textures.

**Tools.** `tools/author/efkbolts.py` packages everything below: `make_kit` builds
a bolt kit effect from `blank` (three strike strands with their forks, foot
flashes and sparks, plus a free arc with its base spark; glows are generated, no
pack texture needed), and `strikes()` / `arcs()` / `arc_spark()` return `edit` ops
that copy those parts into any effect (a pack effect whose own bolt you hide, or a
new one). Helpers: `centred` (a copy of a tiling texture padded so its line,
measured where it crosses the tile edges, sits in the middle; the kit widens each
strip by the padding factor), `side_fade` (strips fade to transparent at their
sides), `remap` (recolour by
brightness ramp), `rng` (one-channel colour range, refuses more), `bolt_model`,
`fork_model`, and texture cleaning (below): `haze_cut`, `seamless_y`, `soft_mask`. `make_kit(...,
burst=<soft_mask card>)` adds a Strike Burst to every bolt (child 4): one branching-discharge card at the foot per
strike, turned at random (`RotatedBillboard`), one frame late because the bolt fades in over its first frame. `widen`
(default 1) makes every strand that many times wider for drawings wider than 128 px (the kit fits 128 px across a
2.2-unit strand; the user's 256-wide "-12_3" bolts came out squeezed, the thin one lost). A widened strand's edge
vertices lie far from the drawn line, so its foot flash is then ONE glow at the foot (`WIDE_FLASH` x the plain
factor: three edge glows spread into a haze, then stood apart as spots) and its sparks start there too.
Test: `python tools/author/test_efkbolts.py --work out/tests/bolts`.

`tools/ingame/lightning_audit.py` checks the rules in a real battle: it captures
every frame on a one-enemy troop (default 4) and flags `bare-ground` (a line
reaching the ground line with no impact glow, 33x33 mean of the added light under
60) and `lone-line` (a line with no spark or impact near it). Calibrated on
374-style bare strikes and on Static Flare without its base sparks (both caught;
the fixed versions pass). Pass `--ground Y` for strike effects (210 for troop 4 in
the ASSEMBLER TEST PROJECT): in a good strike the foot sits in its flash, so the
ground line is often not found automatically, and the report then says the ground
was NOT checked. Leave it out for floating effects (static clouds can sit below
the target's feet). It writes `audit.json` and a sheet of every flagged frame,
circled; exit 1 on any violation. Test: `python tools/ingame/test_lightning_audit.py`.
It captures, judges and then deletes the raw frames one effect at a time. Each frame is an uncompressed 0.9 MB
`.rgba`, so a run over the 23 lightning effects used to leave 3.4 GB behind, and one day's runs about 20 GB.
Pass `--keep-frames` to keep them, for GIFs, measurements or a later `--frames` run. Frames read with
`--frames` are never deleted.

**`--isolate` judges only our lightning.** A rebuilt effect keeps pack parts that
the line finder also sees as lines: starburst rays, impact debris, crack rings, a
falling arrow, static crackle. Without `--isolate`, most rebuilds "failed" on those,
and every report needed a list of excused flags. With `--isolate`, each effect also
plays as a copy where only the nodes drawing a bolt texture show (`--keep`, a regex
on texture file names; by default the user's bolt drawings, their recolours and
padded copies, and the kit's core strip). Lines are found in that copy, but light
(flash, explosion, spark) is measured in the full play, so a pack explosion still
counts as an impact.

The two plays line up because an effect plays identically twice: two captures of
375 differ in 0.06% of pixels, which is the backdrop flicker. That only holds if the
copy draws the same random numbers:
- Blank a node by giving it a fully transparent texture. Do not hide it:
  `IsRendered` false skips the node's render setup and its random draws, which
  shifts everything after it (Levin Barrage had 27 bogus bare-ground frames that
  way).
- Switch nodes that draw through a material file to the default material first.
- Serve the copy's whole folder (`--map`), because the blank texture exists only
  there.

The report checks the alignment by position. It compares the share of our line
pixels that lie on a line edge in the full play with the same share 3 frames off.
Brightness can't be compared, because packs darken the screen with a Blend tint.
If the aligned share doesn't win by 8 points or reach 85%, the result is marked
unproven. On the lightning set, aligned plays scored 66-93% against 35-65%
shifted. If no line is found at all (the Aura's thin arcs), it says NOTHING JUDGED
rather than PASS. Negative control: 375's bolts-only copy played as the full effect
fails with 6 bare-ground and 5 lone-line frames.

`--isolate` also judges **fading** lines, which the normal check misses because it
only finds lines brighter than 170. In the copy, a line under that bar is judged if a
bright line stood in the same place within the last 12 frames: a bolt fading out.
This is safe only in the copy, where no pack lines are left. A fading line needs light
at its foot (or a lit point, for an arc) of at least 1.3 times its own brightness,
capped at the normal bar. Calibration on ThunderFall calm (403, 404):
- old version (bolt and light faded together): fails at f46-49;
- fixed version: passes.

Faint lines that never were bright are not judged, such as the loose drawn fragments
of a fork or dim chain pieces. Judging those flooded the report: 39 flags on Chain
Currents. Two more safeguards:
- pixels that already flicker before the effect starts (the party's idle animation)
  are ignored;
- light up to 80 px straight below a faint piece counts, because a fading bolt is
  found only in pieces and its weaker lower part can go undetected.

These flags carry `faint: true` in the report.
Measuring traps found while calibrating it: take the background from the frames
BEFORE the effect starts, as a per-pixel maximum (a minimum over all frames counted
the pulsing backdrop light as glow); a bolt texture's own halo is not an impact
(measure wider than it); a spark over a bright backdrop adds little light (also
count a near-white core in the frame itself); one arc is found in fragments (join
pieces within 3 px); and a capture can come back with a black backdrop (check
`frame0` brightness before trusting a threshold set on it). Known false alarms
(Levin Barrage, 2026-10-06): thin starburst rays (`DCSD_Slash_Motion` sprites) at an
impact read as lines touching the ground; lines inside a large white blast; and a
strike site far back on the field (its flash is drawn small, the 33x33 window is
not scaled by depth). More (Sparkforge Aura/Shoot, 2026-10-06): lightning drawn ON a lit shell (a B1 sphere) at
its fading edge, and a pack arrow whose shaft and trail fall on through the ground after the hit. Open the flagged
sheet before acting on a flag.

- **Sharp kinks come from the mesh.** A Ribbon strand has one vertex row per
  `1/Vertices` of its profile, straight quads between rows, and shape noise moves
  each finished vertex (`ProceduralModelGenerator.cpp`, RibbonGenerator). Few rows
  (14 over 9 units) plus curl noise that changes fast UP the bolt
  (`CurlNoiseFrequency` Y 1.4) and slowly ACROSS it (X/Z 0.25, so both edges of a
  row move together) give a polyline zigzag. `WaveNoise` X depends on height only
  and adds the overall wander; a different `CurlNoiseOffset` is a different bolt.
- **A Plane strand on a vertical profile faces the battle camera**: its width runs
  along X at sweep angle 0.
- **Plank trap**: the strip keeps its width along X, so a row pushed sideways by
  more than the row spacing becomes a horizontal plank. Keep the X noise below the
  row spacing, and never put a halo on a wide strip; spawn faint glow sprites on
  the bolt's own surface instead (child node, `GenerationLocationValues/Type`
  Model, Random). A texture that has its own glow needs no halo (sprites on it read
  as spots).
- **A tiling bolt texture rides the strand**: model `UV/UVSize` [1, 2] puts two
  tiles up the bolt, and a `UVPosition` V shift per bolt shape shows a different
  stretch. Measure where the bolt leaves the top and enters the bottom first.
- **Draw bolt textures additively.** A texture with a dark outline (the user's beam)
  drawn with normal blending gives a black-outlined bolt the user found awful; with
  `Add` the outline adds nothing and only the light shows.
- **Centre an off-centre line by padding the texture, never by sliding it.** An
  off-centre line lands beside the strike's flash. Sliding it with the UV scroll
  `Start/X` (texture u = model u + Start/width, `Parameter/UV.h` GetUV) wraps the
  texture round: branches on the far side come back at the strip's other edge and
  are cut by the strip's edge, so arcs "end or start in nothing mid-arc" (user,
  2026-10-06, seen close up in the editor). Pad a copy with empty pixels instead
  (`efkbolts.centred`) and widen the strip by the same factor so the line keeps its
  width; size the foot flash by that factor too, or its three glows separate.
- **Fade bolt strips at their sides.** A drawn bolt carries a soft haze over most of
  its tile, which a strip shows as a hard-edged band; vertex alpha 0 on the strip's
  Left/Right columns fades it out (a Plane strip has three vertices across, so the
  fade is linear from the centre line).
- **Fit the drawing to each arc's proportions; keep arc strands gently bent.** A
  fork or arc strand shows the whole tile along its length by default, so a short
  fork squashed the drawing 2.5x and its zigzag collapsed into smooth streaks; with
  6 rows and strong noise the strand also folded into one sharp V, and the two read
  as glossy blades (user, 2026-10-06). Set the UV scroll `Size/Y` to the tile
  height x `efkbolts.arc_tiles(length, width)` (= 2.5 length / width for the kit's
  strand) and let the texture carry the jaggedness (10 rows, curl 0.18).
- **A child draws one update after its parent**: a strike's foot flash missed the
  bolt's first frame. Fade the bolt in over 1 frame (life +1) so both arrive
  together.
- **Recolour a coloured texture by remapping it, not by tinting.** Node colour
  multiplies (yellow x violet = mud). Map each pixel's brightness (max channel)
  through a ramp, black -> hue -> white, so the core stays white.
- **The impact starts while the bolt is still coming down** (user rule, 2026-10-07; in the original ThunderFall the
  explosion starts at f11 while the bolts are still travelling). Instant strikes stood on the ground three frames
  before the pack's explosion: a violation the user saw although `lightning_audit` passed. `strikes(travel=3)` draws
  each strike down from the sky (scale-Y and location-Y FCurves on frame time: the top stays put, the base slides to
  the ground) and is timed so the effect's own impact starts during the travel. While it comes down the tip carries
  only a small white-hot spark (`Strike Head`, `HEAD_SIZE`, the arc spark texture, one at the foot): the full foot
  flash riding the tip read as the explosion falling with the bolt (user, 2026-10-07), and a small dim flash was still
  an unlit tip to the audit. The full flash opens on landing; it must not inherit the bolt's height scale (a flat
  disc), so it gets `ScaleEffectType` NotBind with its size x the strike's scale. Sparks and burst come a frame before
  landing, forks on landing; forks turn 10-35 degrees below horizontal (`FORK_TURN`; at 20-50 a fork from low on the
  bolt still reached the floor beside the flash). The strike burst rests ON the ground (`BURST_LIFT`): centred at the foot, half of it drew below the floor
  over the battle's status window. Check a strike's first frames by eye, not only with the audit.
- **A bolt fades out before its light, never with it** (user, 2026-10-07, ThunderFall calm f47).
  A bolt is brighter than a soft glow, so when the two fade over the same frames, the
  bolt ends up standing dim with no visible light under it. Make the bolt's fade end
  first, and let the foot light last a few frames longer. Measured as bolt brightness
  against the light at its foot: 44 against 40 failed, 45 against 107 passed. The pack's
  ThunderFall keeps a small bright point at the foot of its bolt to the very end.
  `lightning_audit --isolate` checks this (see below).
- **A bolt strikes INTO its explosion, not beside it** (user, 2026-10-07, ThunderFall calm seen in the editor: the
  bolt landed about a unit beside the pack's explosion). Two things move a kit bolt's visible foot off its node's
  origin. The strand's shape noise moves the foot itself: `bolt_foot(i, scale, lean)` computes where (a port of
  Effekseer's wave and curl noise, `shape_noise`; bolt 0 lands 1.56 units right), and `strikes(pin_feet=True)`
  moves each bolt back by that much. And the texture scrolling down the strip moves the drawn line's foot across
  the strip's width (the drawings wander over 21-55% of it): a bolt that HOLDS should not scroll. Measured in
  battle on ThunderFall calm: foot 13-25 px right of the explosion's centre and drifting, pinned and still 0-2 px.
  The kit's own foot flash spawns on the foot vertices and follows the noise, so pinning matters where a bolt must
  hit something else at the origin (a pack explosion). A child placed at a fixed point (the travelling tip spark, a
  foot point) must sit on the foot too, not at the bolt's origin: `foot_point(i, scale, lift)` (pinned without it,
  ThunderFall calm's foot glow ended 19 px beside the bolt).
- **Pinning a foot only works at one lean.** With the kit's old seeds (1, 2, 3) the foot sits 0.6-1.6 units off,
  so a random lean or turn swings it off the pin again. `FOOT_SEEDS` are noise seeds whose foot lands within 0.1 units
  of the origin (found by searching `shape_noise`). Build with `make_kit(seeds=FOOT_SEEDS)` and every strike can
  lean and turn at random while still hitting its spot. A strand's shape is built once per effect, so random lean and
  turn are the only per-cast variety in shape (user, 2026-10-07: "it's always the same shape").
- **Hold, don't machine-gun** (user, 2026-10-07: nine quick strikes read "too fast and chaotic" next to the pack's
  ThunderFall). `held_strike()` gives one strike that travels down, holds and fades. The drawing stands still. One
  set of forks and sparks on landing, then re-strikes as a CHILD of the bolt, so they overlay it at any random lean.
  `restrike_from` makes them flash a second drawing. The foot flash and a foot point outlast the bolt.
  `strikes(life=, flow=)` slows quick strikes instead (Levin: 10 frames, -12 px a frame).
- **A strike grows by reveal, not by scale.** Growing the strand from a short stub squashed the whole drawing into
  flat horizontal streaks with a glow behind them (user, 2026-10-07: "they start like in the screenshot and it looks
  a bit ugly"). A stub of 2% also let the tip glow fall alone for a frame ("glow travels without lightning"). Now the
  strand stands at full size where it lands from its first frame. An alpha flipbook (`reveal_texture` / `reveal`:
  travel+1 cells, one a frame, played once, so it holds the last cell, which carries the soft foot) uncovers it from
  the top. The tip spark (`head_keys`) rides the uncovered edge down the strand's own noisy path (`strand_point`).
  The glow is FAINT down the first segments (`HEAD_FAINT` alpha, "Strike Head Faint") and BRIGHT only on the last one
  into the landing ("Strike Head"), as the user asked: "transparent until the last segment".
- **A new random range reshuffles the whole effect.** Effekseer takes its random numbers in a fixed order per
  instance. Turning a fixed value into a range (or back) adds or removes a draw, and every random value after it
  changes: different sweeps, positions and turns everywhere. Chain Currents went from passing to 13 audit flags
  because of one random UV start. Widening or narrowing an existing range keeps the order. When an audit result
  flips after an unrelated edit, check for an added or removed range first.
- **A strip's bottom is a straight cut.** The bolt is drawn on a flat strip, and the strip ends square across its whole
  width. Tilted by the lean, half of that cut stands under the ground beside the foot, which the editor's camera
  shows from above. `make_kit(soft=SOFT_FOOT)` fades the strand's last 4% into the foot with a clamped alpha ramp
  (`soft_foot`), and `haze=35` cuts the drawings' faint haze, which otherwise showed the strip's outline. Raising the
  bolt instead (`HELD_LIFT`) only made the cut float. To see such a cut, look from an
  editor-like camera over a ground grid, not only from the battle camera (the page once used for this is gone).
- **A strand's top half fades out; a beam from a source needs `fade_top=False`.** Every kit strand fades over its
  upper half (vertex alpha 0 on the top row), so a bolt from the sky melts into it. Turned on its side as a beam
  whose top sits on a lit source (Sparkforge Blast: held strikes at Z -(90 + rise), feet pinned off the left of the
  screen, revealed from the source outward), the drawing stopped ~6 units short of the source. `make_kit(...,
  fade_top=False)` keeps the strands solid to their top. Scaled up for a long beam the strip widens with it: at
  scale 3.6 it is ~8 units wide, and a drawing whose line swings across its strip (the user's LightningBolt_B) hung
  down to the floor. Use the centred drawing for long beams, and keep a beam's far end and its foot lights off the
  screen (hide the bolt's children 2, 3 and the Foot Point) when nothing lands there.
- **Strike timing**: three bolt shapes take turns, a new strike every 3 frames, each
  turned a little at random round Y (the Z noise then shows). A still bolt held for
  3 frames and then swapped reads as stutter; give each strike a life of 6 with a
  5-frame fade (strikes overlap instead of cutting) and scroll the texture down the
  strand (`UV` Scroll, Size = texture size, Speed Y -24) so every frame moves.
- **Never a bolt without an impact under it** (user rule): the last strikes must
  not outlive the impact. Give every strike its own flash and sparks as children
  of the bolt node (born and fading with it, the flash a frame longer), or make
  the bolt disappear from the ground upwards.
- **Put the strike flash on the bolt's real foot, not at the origin.** Shape noise
  moves the strand's bottom row too (up to ~1 unit here), so a flash at the node
  origin misses the tip. Spawn it with `GenerationLocationValues/Type` Model,
  `Model/Type` Vertex: the n-th child takes vertex n (`Model.cpp`
  GetEmitterFromVertex), and a Plane strand's vertices 0, 1, 2 are the left edge,
  centre and right edge of its bottom row. Three large soft flashes merge into one
  glow along the foot; small ones read as a row of beads.
- **Forks must not reach the floor bare**: keep them short (about 2 units) and
  20-50 degrees below horizontal, so one low enough to touch the floor lands inside
  the foot flash. Free-floating arcs (static, crackle) start from a small spark and
  point up or sideways.
- **Audit on a single target.** The test troop 1 has two goblins: RPG Maker plays
  the animation on each, the second 12 frames later beside the first, which looks
  like a stray bolt. `tools/ingame/run.js --troop 4` (one Treant) shows one strike;
  check every frame of the capture, not a GIF.
- **Rebuilding a pack effect with it**: hide the pack's bolt (`IsRendered` false on
  its drawing nodes) and copy the bolt nodes in with a foreign `add` from the bolt
  effect; their procedural models come along. Test a variant in battle without
  installing: `tools/ingame/run.js --sub <installed name>.efkefc=<variant file>`.
- In the test project's troop 1 (two goblins), RPG Maker plays an animation on
  each target, the second 12 frames later: captures show two strikes.
- **A long free arc needs a core.** The user's drawn bolt is a thin line: stretched to 14 units it read as faint
  grey wisps. A child strand on the same model (same transform, scale X 0.4) with the soft core texture gives it a
  bright centre; at 1.8x the strip's width it became a fat glossy zigzag ribbon instead (Sparkforge Aura, 2026-10-06).
- **A whole-screen black-out in battle is the engine, not the effect.** The pack Sparkforge Aura blacked out the
  battle from f7 for 53 frames, every run, and hiding its sphere removed it. The sphere is a model with Culling Front;
  drawn last, it left CULL_FACE on and the engine's scene blit was culled (a Sub layer did the same through
  blendEquation). Fixed in the engine 2026-10-06 (RPGReactor PR #73; ASSEMBLER TEST PROJECT patched), after which the
  pack Aura plays without it (it was first blamed on its UV distortion, wrongly). Check a capture's corner
  brightness against frame 0; a capture black from frame 0 is the headless backdrop failing: rerun.
- **Clean a lightning texture before using it** (the user's Lightningrep set,
  2026-10-06). Additive drawing adds ALL
  of a texture's light. Measure the share that comes from dim pixels (<=128): C1
  had no true black (median 16) and 92% of its light was a grey cloud that coated a
  sphere in grey glass. `haze_cut(src, dst, floor)` sets everything under the floor
  to black and stretches the rest (C1: 40, since 60 also took most of its lines; B1's
  thin fog: 14). A tile that does not
  meet itself top to bottom shows a pinch travelling down a scrolling strand: tile
  it with itself and look for joins (the drawing may have been offset once already,
  hiding a second join mid-tile; Lightningrep_A had both, rows 255/0 and 127/128),
  then `seamless_y(src, dst, seams=(0, 128))` crossfades each join into a copy
  shifted by a quarter tile (24 rows each side; 48 smeared a double-exposed band). A texture whose lines run off every side (B1, C1) is
  cut along a hard rectangle on a flat card: `soft_mask` gives a copy faded to a
  circle; vary it by turning the card (`RotatedBillboard`, random Z every 2-3
  frames reads as a live discharge), not by UV (the mask would move). A disc's polar
  UV bends such lines into rings; spheres are fine with a slow scroll. A dense
  drawing reads as wool at battle size (A at ~80 px wide): keep it for a pillar body,
  not a thin bolt.

### Procedural beams

Beams built from procedural models (2026-10-06; the study folder is gone). Six archetypes were tried at
the game camera; then a vertical holy column and a piercing beam were built from the
best. Not installed yet.

- **Core + sheath reads as a solid beam; the others mostly do not.** A thin bright
  tube inside a wider, fainter one, scrolling the other way and slower, is the
  clearest beam. A single tube reads as a soft pipe and a Spline4 taper as a
  flared muzzle (past about 2:1 it reads as a comet). Ribbon strands wound round a
  beam read as a coiled spring (the camera sees the coils face-on), a wobbling tube
  as a rope, and the user's `LightningBeam_V` on a strand as a lightning bolt (its
  drawn core is about a fifth of the tile's width). That texture works as crackle
  on top of a tube.
- **Falloff gives a tube soft edges.** `AdvancedRendererCommonValuesValues/FalloffParam`
  (Model renderer only): `ColorBlendType` Mul, `BeginColor` white alpha 255,
  `EndColor` white alpha 0. The shader (`ad_model_unlit_ps.fx`) multiplies alpha by
  `mix(End, Begin, dot(-cameraFront, normal)^Pow)` with the dot clamped at 0, so the
  tube fades towards its silhouette, and back faces get the End colour, so only the
  front half draws. `Pow` cannot go below 1 (`Value.Float(1, 100, 1)`; the edit
  read-back catches it). Higher `Pow` softens further (2.5 for a faint rim). Like the
  other advanced settings, it does not draw on a node with a `.efkmat`.
- **Lay a beam with a non-drawing rig node, not `Shape/AxisType`.** Every beam part
  is a child of a hidden rig: a vertical column at (0, L, 0) rotated X 180, a beam
  from the right at (L, y, 0) rotated Z 90. Between two points, the rig sits at the
  source and is rotated on Z by atan2(-dx, dy) degrees, where (dx, dy) runs from
  source to target; its length is hypot(dx, dy). Growth is then scale Y on each
  part, and a part's own Y rotation spins it round the beam. `AxisType` only moves
  the model (not sprites or children), still needs a rotation to point the beam
  from right to left, and moves growth to scale X. The runtime applies it after
  shape noise and vertex colour.
- **UV on a tube and the seam.** U wraps once round, V runs along. V is 1 at the
  source (the first profile point), so texture v 0 lands at the target end, and a
  positive `UVScroll/Speed/Y` flows from source to target in both orientations. U 0
  (the seam) is at the model's +Z (`ProceduralModelGenerator.cpp`,
  `RotatorMeshGenerator::GetPosition`, angle 0 = +Z). A Z rotation leaves it facing
  the camera along the front of a horizontal beam; an X rotation turns it to the
  back. It shows only with a texture that does not tile in U: then set
  `Mesh/AngleBeginEnd` to (180, 540) (still a closed tube).
- **Soft ends are a length, not a fraction.** Alpha 0 on the Upper and Lower vertex
  rows with `VertexColor/ColorCenterArea` (0, 1 - 2 x end / length) fades both ends.
  4% of a 9-unit beam (0.37 units) left a hard square cut at the source; give each
  end about 1 unit. `CalculateVertexColor` assumes `ColorCenterPosition` 0.5 for
  both sides.
- **Grow, hold, retract.** Grow with a Time-timeline scale curve on Y (0.02 to 1
  over 6-8 frames). To retract into the target, shrink scale Y from 1 to s while
  sliding the part's origin along the beam by (1 - s) x L on the same keys
  (`LocationFCurve` Y): the far end stays put. A glow sprite under the rig with a
  location curve 0 to L over the grow frames rides the tip. A column can instead
  thin out (scale X/Z to 0.08), and its sheath can breathe (X/Z 1.07, 0.96, 1.06)
  during the hold.
- **Lit ends** (the lightning rule applies to beams): a source glow from frame 0, and
  an impact glow from the arrival frame that outlives the beam by a few frames.
  `lightning_audit.py` flags a tilted ground ring's outline as `bare-ground`; open
  the sheet before acting on it.
- **Sprites turn only as `RotatedBillboard`.** With `DrawingValues/Sprite/Billboard`
  `Billboard` (what `efkauthor.sprite()` sets), the runtime builds the quad from the
  camera's up and front alone and drops the particle's rotation
  (`EffekseerRenderer.CommonUtils.cpp`, the billboard switch). A Fixed or PVA Z
  rotation is saved, reads back fine, and is ignored. Spinning crescents and
  randomly turned glyphs need `RotatedBillboard`. A sprite's quad is square: give a
  2:1 texture a 2:1 scale.
- **A Ribbon strand stops one row short of its profile.** `RotatedWireMeshGenerator`
  adds rows `while (currentDepth < endDepth)` in steps of 1/Vertices from 0, so the
  last row sits at (Vertices - 1)/Vertices of the profile, with the full UV range
  spread over that shorter strand. A 10-vertex bolt strand of height 9 ends at 8.1; a
  2-vertex segment draws half its length. To make a strand span exactly L, give its
  profile L x Vertices/(Vertices - 1).
- **A strand can follow a texture's drawn line exactly.** Measure the line's centre in
  every row, simplify it to its corners (Douglas-Peucker), straighten a copy of the
  texture (each row shifted so the line sits at u 0.5), and build a chain of short
  straight Plane segments, one per corner-to-corner stretch, each rotated to that
  stretch and cropped (model UV) to its rows of the straightened texture. The drawing
  stays registered to the geometry, so animate by re-striking chains, not by UV scroll.
  This worked for the Coruscate crackle lines (drawn about 2x and offset from the beam
  axis to read); a branched drawing such as ThornStrand tears when straightened and
  reads better wrapped round the beam tube.
- **A horizontal beam is seen at an angle.** The eye is about 10.8 units from the
  target, so a beam reaching far to the side shows its open end and any coils
  face-on near its source.
- **Fire from the caster, not from a fixed side.** In the ASSEMBLER TEST PROJECT
  (side view, 1280x720, `setActorHome` 600 + 32 i, 280 + 48 i), the leader's hand
  is about (6.35, 9.24) units from troop 4's enemy, up and to the right. A beam
  aimed there at 0.6 width, with the charge at 0.6 scale so it does not swallow the
  small actor sprite, matched the scene; a full-width level beam from x 17 did not.
  An animation plays at its target, so this offset holds only for this layout and
  enemy position.
- **Recolour by remap.** Generated textures are greyscale (tileable periodic noise
  so scrolling never shows a seam), and the user's coloured ones are remapped by
  brightness (`efkbolts.remap`). In battle, the four finished builds froze the first
  cast for 6-14 ms (12 runs) and ended at frames 87 (column) and 67 (beam).

### Trail effects (swing and sword trails)

Before changing a trail that looks doubled, hard-edged or too short, work
through [TRAIL-CHECKLIST.md](TRAIL-CHECKLIST.md). Check the causes in this
order: active layers, UV direction, RGB/alpha and blend mode, edge feathering,
material binding, then timing. Edit the texture or the timing only after all
of those. Measure how long the trail alone stays visible, separately from the
whole effect's lifetime (sparks lengthen it). Count it in simulated updates,
not from a slowed preview. A softer or sharper texture never changes the
trail's life. The checklist marks which points were measured on one Effekseer
Track effect. The (1−V, U) streak mapping and its frame counts are examples
from that effect, not rules.

### Many particles from one node: track textures (vertex animation)

An option when an effect draws hundreds of particles as one node per particle (source tracks from a game
simulation, e.g. one TS study effect's 968 dust nodes): put every particle's per-frame values in a small data texture
and draw them all with **one model node** whose material places each quad in its vertex stage. one TS study effect
animation 639 (2026-10-18; its scripts are gone, the steps below describe them) draws all its dust this way against 631 at the noise floor (whole effect 0.016-0.033 %
mean difference; dust alone 0.011 / 0.038 % against noise 0.009 / 0.024 %), with the file 8.9 -> 0.8 MB, keyed
curves 16,153 -> 147 and warm draw p95 1.8 -> 0.2 ms; the first uncovered cast was ~125 ms slower (new textures and
shaders; 6-9 ms with the preload plugin). Reach for it when per-particle nodes press on the 1024 rendering-node cap
(§ The runtime's 1024 caps), the 32767-value editor limit below, file size or draw time; for a few dozen particles
plain nodes are simpler.

How it is built:
- **Data texture**, RGB only (browsers decode PNGs premultiplied, so alpha cannot carry data): one column per frame
  of the system's clock, a few rows per particle (position 16-bit per axis, size, halo size, roll, alpha, colour),
  sampled from the per-particle curves the nodes had. Row 0 is a marker (magenta at the top, green at the bottom)
  that the shader reads to know which way V runs, so the texture needs no mirrored copy.
- **Model**: one quad per particle, all vertices at the local origin, the particle index in the vertex colour, the
  corner in uv1, tangent / binormal / normal = local X / Y / Z. The material rebuilds the node's axes and scale from
  `worldTangent` / `worldBinormal` / `worldNormal` x `objectScale`, so no matrix is needed.
- **Material**: the particle's original material (here the ported game material with its bloom halo), plus a vertex
  stage that reads the particle's row at frame `round($LOCALTIME$ x 60) - 1` and writes `worldPositionOffset`.
  `$LOCALTIME$` is the effect's clock / 60 (`Effekseer.EffectNodeModel.cpp`), not the particle's age, and it runs
  one frame ahead of the sprites' age (measured: -1 frame 0.030 %, 0 frames 0.157 %).
- **Billboards as this game draws them**: Effekseer's sprites here stand upright (vertical = world up) and face one
  horizontal direction; quads tilted toward the camera came out 1.156 x as tall. The corner is
  `R (x s.x) + U (y s.y)` with `s` the instance's per-axis scale; RotatedBillboard rolls R / U by the angle Effekseer
  takes from the instance's world Y axis (`CalcBillboard`: `s_z = Y.x / |Y.xy|`, `c_z = Y.y / |Y.xy|`).
- **Random stream**: removing the particle nodes changes the randoms of other nodes born in the same frames (the
  start swirl at f48-84 turned to another angle), even when the per-frame instance totals stay the same; merging a
  frame's births into one multi-instance node did it too (cause in the runtime not found). Keep one colour-0,
  one-frame placeholder node per original instance (same birth frame and tree position, Fixed transforms, no
  curves) and turn the first one born into the model node. The node count stays; the per-frame data goes.
- **Editor data**: decode the EDIT chunk (EfkEfc.cs format), drop hidden nodes and the
  placeholders' unused curve subtrees, and re-encode it; re-save the result with `edit` and check that its BIN_ chunk
  is byte-identical to the unstripped build (it was: the game gets exactly what was measured). `edit` itself has no
  delete op.
- The EDIT chunk numbers distinct value strings with **Int16** (`EfkEfc.cs`): above 32767 the file no longer loads in
  the editor or our tools (`KeyNotFoundException` in `edit`'s read-back). Round per-frame values you add (1e-4
  fractions, 0.1 px) and count the distinct strings in the EDIT chunk.
- **Check the WebGL compile, not only hlslcheck**: GLSL ES refuses `float + int`, so a literal like `42` instead of
  `42.0` makes the game drop the material (nothing drawn, no error) while the editor's HLSL and `hlslcheck` accept
  it. An in-game capture catches it: `tools/ingame/run.js` fails a job whose shaders do not compile or link and
  quotes the GL error in `shaderErrors` (§ In-game test tool).

## Checking curve timing

`lint` reads one effect or recursively checks a folder without saving effects:

```bash
dotnet src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll lint "../ASSEMBLER TEST PROJECT/effects/Edited" --catalogue out/catalogue.json --json out/edits/my-lint/report.json
```

It reports keys off the Sampling grid (relative to the first key) and Percent
keys outside 0..100, naming the node, curve, Timeline, Sampling and offending
keys. For off-grid curves it also gives the largest difference between the
authored curve (Effekseer's own `GetValue`, Bezier included) and what the
runtime plays, at every integer curve unit; JSON adds intended/played values at
each off-grid key, offsets and unreadable files. Every curve has `KeyCount`; the
full key/handle data (`Keys`) is there only for a curve with a finding, since the
keys of every curve of a whole project made a 2 GB report (2026-11-29). Lint
does not guess whether Percent keys were meant as frames.

The played model is the runtime's, not a plain join of the samples, and it
depends on `--runtime 1.80.3|1.80.7` (default **1.80.7**: every game project and
the RPGReactor source runtime play 1.80.7 since 2026-10-17). It matters only for
a curve whose length isn't a multiple of Sampling, a *short tail* (JSON
`ShortTail` = the last segment's length, 0 for none):

- **1.80.7** plays the last, shorter segment over its real length (upstream
  #1164), so the last key is never a finding; a short-tail curve is reported
  only for other off-grid keys.
- **1.80.3** (also right for 1.70e) spreads that segment over a full Sampling
  and then snaps to the last key on its frame (the short-interval branch in
  `FCurve::GetValue` is unreachable there), so the last key is listed as
  off-grid. Use it for a 1.80.3 or 1.70 runtime, or to see how the user's 1.80.3
  preview editor plays the effect. Its findings include every 1.80.7 finding.

The runtime is printed on the `Runtime:` and `LINT:` lines and stored as
`Runtime` in the JSON report. These are curve measurements, not a substitute
for rendering.

With `--catalogue`, an identical keys + Sampling + Timeline signature anywhere
in the catalogue marks the curve `pack`; otherwise it is `ours`. Key identity
includes interpolation and handles, but not node/path names or random offsets.
Signatures are cached by source path, size and UTC mtime in `lint-cache.json`
beside the JSON report, or beside the catalogue when no JSON report is given.
The cache keeps one section per reader set (the running build and the other one, by the sha256 of `Niagara2Efk.dll` and
`EffekseerCore.dll`), so the 1.70 and 1.8 builds do not discard each other's cache, and worktrees that reach one build
through junctions share its section; a DLL rebuilt from changed code starts a new one, and the eight most recently used
are kept. A lint reads the file again under `lint-cache.json.lock` just before it saves, so sections saved while it
read the corpus stay, and a file whose last read failed is read again. Until 2026-12-22 the key held the DLLs' paths:
parallel worktrees pushed each other's sections out, and one lint then read all 1967 library files again (over 13
minutes). Each effect loads in a fresh
worker process; an unreadable file is retried with the other build when that
DLL is available in the regular or `--artifacts-path` build layout. Build both
versions first to enable that fallback. Unreadable files are listed, not fatal.
Exit 0 means no `ours` findings, 1 means findings (or a count over the runtime's
cap, below), and 2 means a usage error.

Exit 0 therefore says nothing about effects that could not be read. When any
target effect is unreadable, or a folder holds no `.efkefc` at all, lint ends
with a `LINT INCOMPLETE:` line saying how many of the targets the findings
cover, and the JSON report has `Complete: false` with `TargetEffects` and
`UnreadableEffects`. `--strict` makes that exit 3 (even when there are also
findings), for callers that need every target read, such as a check before
installing. Unreadable *corpus* files are only counted: they can at most turn a
`pack` curve into `ours`, never hide a finding, and one corpus (heavencloud) is
known to be unloadable, so they do not trigger `--strict`.

### The runtime's 1024 caps

`lint` also checks the counts the runtime reads with a cap. `EffectImplemented::LoadBody`
(`Effekseer.Effect.cpp`, 1.70e and 1.80.7 alike) reads the number of rendering nodes, images, normal
images, distortion images, sounds, models, materials, curves, procedural models, dynamic inputs and
dynamic equations, and each resource path's length, with `elementCountMax` = 1024. One value above
1024 and `LoadEffect` returns nothing: the browser runtime calls neither onload nor onerror, so the
game never plays the effect and shows no error (`tools/ingame` reports "effect never finished
loading"). The editor core has no cap, so `edit` VERIFY passes. Rendering nodes are the one you
will hit: `Exporter.cs` writes every node whose subtree draws something (the node or a descendant
is rendered, plays a sound or has GPU particles), so a node that draws nothing still counts when a
child draws. A TS study effect build with 150 dust tracks had 1047 and never loaded; the shipped
build keeps 1023.

Each effect line gives `N rendering nodes (runtime cap 1024)`; a count over the cap adds a
`LIMIT <name> <count> > 1024` line under it and `LINT LIMIT:` at the end, and lint exits 1 with
or without `--strict`. The JSON report has every count in `Effects[].Elements` and the total in
`LimitFindings`. If the counts could not all be taken (`LIMITS UNCHECKED:`), the check is
incomplete and `--strict` exits 3. `edit` takes the same counts after VERIFY and prints
`WARNING: rendering nodes 1025 > 1024: the runtime will not load this effect`; it still writes
the file and exits 0, so a spec that adds nodes can be checked before trimming.

A drawn node whose `DepthValues/DepthOffset` is 10.1495 or more gets a `DEPTH node <path> (<name>)` line and
`LINT DEPTH:` at the end (`Effects[].DepthOffsets`, `DepthFindings` in the JSON), and `edit` a matching `WARNING`:
that offset carries a particle at the effect past RPGReactor's battle-camera near plane, so it never draws (README §
Building a Cascade effect, `--source-camera-distance`). It does not change the exit status.

## Letter sheets from a font

The POLISH Classical Quests and Results packs spell their words from four
1024×1024 sheets of 16 letters each (`DCP_Mask_UnlockAcceptComplete`,
`_AbandonDismiss`, `_VictoryDefeat`, `_SuccessFailure`), each with a `_Blur`
partner for the glow. `tools/fontatlas/make_atlases.py` draws all eight from
any TTF/OTF under the same names, cell order and blank slot, so a copy of the
pack's `effects/` folder with these dropped into its `Texture/` shows the new
font with no effect edits. Keep one font per `Texture/` folder: the names
match on purpose. The packs have capitals and `!` only.

The font must contain all 24 of those characters itself. Before writing
anything, the tool reads the font's Unicode cmap (with fontTools when it is
installed; otherwise it compares each glyph with what the font draws for an
unmapped code point) and refuses, exit 1, with every missing or empty character
and the sheet cells that use it. Without this check a missing `Z` or `!` drew
the font's `.notdef` box in its cell and passed every other check. A character
mapped to glyph 0 counts as missing. Characters that draw the identical glyph
(compared against every capital the font has, including ones the sheets do not
use) are refused too: that is how demo and placeholder fonts stand in for
letters they lack. On the 336 fonts installed here, no complete font was
refused this way. A single letter drawn as some other unique shape cannot be
detected, so still look at `preview.png`. `manifest.json` records the method
under `characterCoverage`.

```bash
python tools/fontatlas/make_atlases.py --font "<font.ttf>" --out out/edits/<task>/sherlock
```

Defaults are measured from the pack's own sheets (read from
`--reference-root`, default `<Effekseer tool folder>`; built-in values
if absent). The `_Blur` sheets are a Gaussian blur of the sharp ones at radius
3.0, gain 1.0, which reproduces the pack's to 0.15 grey levels (`--blur`).
Letters are sized and placed so the capital top and baseline of the flat
letters (E, T, I, ...) land where the pack's do, 62 and 193 px of a 256 px cell
(`--fit pack`); a font whose widest glyph would not fit shrinks as a whole, and
`manifest.json` records it. `--fit cell --blur 7` is the earlier rule (widest
glyph fills the cell, ink centred, softer glow), which made letters 11% smaller
and 20 px higher in one font and 19% larger and 12 px lower in another.
Width and stroke weight stay the font's own. Every sheet is read back
(size, opaque, grey) and checked against the pack's cell occupancy;
`preview.png` shows the saved cells. Review and in-effect renders of Victory
and Success: `out/edits/fontatlas-review-20261001/`.

## Render harness

`tools/render-harness/` plays effects through the project's own
`effekseer.min.js` + `effekseer.wasm`, side by side with a stock effect as a
control, and counts lit pixels so the result is a measurement rather than an
eyeball check. Serve it over HTTP (the wasm will not load from `file://`):

```bash
python -m http.server 8731 --bind 127.0.0.1
```

Then open `http://127.0.0.1:8731/`. Drop any `.efkefc` plus its textures into
that folder and edit the `SLOTS` list at the top of the script to point at it.

**The harness runtime is 1.80.7 since 2026-11-27**: `effekseer.min.js` and
`effekseer.wasm` are the files of `ASSEMBLER TEST PROJECT/js/libs`, byte for byte, so the
harness, `tools/parts/render.js`, the contact sheet and `tools/parts/gamecam` without
`--harness` play what the game plays, and 1.8-format files (the default for new work,
§ Two builds) load. Under the 1.70e runtime it carried before, none of 10 sampled
1810-format effects loaded (`load timed out` after 20 s each) and nothing said why.
Before and after on 33 effects of the test project in the older formats (binary 15, 1500,
1610, 1710; same seed, frames 10/30/60/120 at 320 px): all load under both; 18 give
identical frames, 10 differ by less than 1/255 on average, 5 by more (at most 3.8/255 on
one frame, lit pixels within 3 %): the same shapes with particles in other places, which
is 1.80.7's turbulence and curve playback (above, § Two builds), not a fault
(`out/edits/efkdump-reader-20261127/harness/`, `compare.json`,
`differ-side-by-side.png`). `index.html` and `verify.html` give the same lit-pixel counts
for both control effects under either runtime. The 1.70e files are in git history
(`c3db35bc1`); pass `--harness <folder>` to play under another runtime.

**BackDistortion and refraction materials.** Both pages and the gamecam page
(`tools/parts/gamecam/batch.html`) create their WebGL canvas the way the game
overlay does (`reactor_core.js`: `alpha: true, premultipliedAlpha: false`), call
`ctx.captureBackground` after drawing the backdrop and before `ctx.draw()`, as
the game does before each animation, and set alpha to 1 after drawing, before
readback. Until 2026-10-18 they used `alpha: false`, and on an alpha-less canvas
WebGL1 cannot copy the framebuffer into the runtime's RGBA background texture:
`captureBackground` failed with `GL_INVALID_OPERATION` and BackDistortion nodes
drew dark smudges from an empty background (on black, nothing). That was the
"distortion draws nothing in the harness" mystery. A distortion bends what is
behind it, so it shows only over a patterned backdrop:
`verify.html?backdrop=checker&f=<effect>` counts pixels changed against the
checker. The stock `sample/00_Basic/Simple_Distortion` ring now changes 535 px
there, all of them still checker colours, where the old page drew 3,471 dark
pixels.
A refraction file material that reads the background (the prototype in
`out/edits/bd2-backdrop-read-20261018`) now draws on the gamecam page's grey: its `1 - B` probe disc changes 5,072 px, peak
123 (= 1 - grey), and drew nothing before. Renders without a BackDistortion node or
refraction material are byte-identical to the old pages (35 gamecam parts, 11
`verify.html` effects on black and on the checker, `index.html`'s five slots);
`index.html`'s ColumnExplode differs only on a frame where its BackDistortion node
`ExploAnimDist` draws. The captured background is the frame before the effect, so
a layer that reads it erases the effect's own earlier layers under it, as in the
game.

## In-game test tool

`tools/ingame/` answers "how does this effect run in the game", which the
render harness cannot: the harness plays effects outside the engine on
SwiftShader, so it never sees load stalls, the engine's compositing or the real
GPU. `run.js` serves a game project read-only with `page.js` injected, opens
one fresh headless Chrome per job on the hardware GPU (ANGLE D3D11), starts a
battle and plays the animation on the troop.

```bash
node tools/ingame/run.js --project "../ASSEMBLER TEST PROJECT" --out out/edits/<task>/ingame --ids 317,318 --repeat 3
```

The battle is opened straight from the title screen. Since 2026-12-15 `page.js` first sets up the engine's empty map
(`DataManager.makeEmptyMap`, as the engine's battle test does), so a project whose plugins read the map while a battle
opens plays too: VisuStella's BattleCore looks up the battleback by map region, and REACTOR DRAFT PROJECT's battle
stopped there on 2026-12-08, which the tool reported only as a timeout. An engine error while the battle opens now ends
the job at once with the engine's message (`page error: the game stopped while the battle opened ...`). The draft
project plays with `--project "../REACTOR DRAFT PROJECT"`, its captures at 640x400.

Time mode (default) plays the animation twice. The first play reports
`worstFrameDuringLoadMs`, the freeze a player sees on the first cast (texture
decode and upload, model parse, material shader compile all run on the main
thread). It also reports `loadMs`, `gameFrames` until the animation ended,
`framesOver20ms` while playing, Effekseer update cost and peak live instances.
The second play is cached and times the draw with `gl.finish` around it. A
stock warm-up animation (`--warmup`, default 1) plays first so the runtime's
one-time start-up cost is not charged to the effect.

Which first cast that is depends on the preload plugin
(`plugins/ReactorEffectPreload.js`, § Battle effect preload plugin). It loads only
what the battle can play: the party's skills and items, the troop's actions and
troop events. The animation under test is normally none of those, so by default
the freeze is an **uncovered cast** (`cold.loadedBefore: false`): what a player
sees when the plugin does not know the effect is coming. `--preload-id` (jobs
file `"preloadId": true`) adds the tested id to the plugin's `extraIds` before
the battle scene is created, and the freeze becomes the cast a player sees with
the plugin covering it; the effect's load moves behind the battle transition
(`preload.readyMs`). The results line says which (`freeze N ms (preloaded)` or
`(not preloaded)`), the line carries `preloadId`, and CLI tags get `-pre`. A
`--preload-id` job fails when the project does not run the plugin or the effect
was still not loaded when the cold play started. Material shaders dominate the
gap: OT2 HP Recovery r1015 (animation 477, four `.efkmat` = eight programs
compiled at load) froze about 250 ms uncovered and 6 ms preloaded. Quote both numbers, and say
which is which.

**Which Effekseer path.** Since RPG Reactor runtime 20261027.3 (Reactor commit f41e5c9f, 2026-10-27) the game
plays screen animations inside PIXI's scene: each in an Effekseer context of its own on PIXI's WebGL2 context
(`Sprite_Animation.SceneLayer`), drawn under the windows and inside the spriteset's colour filters. The older overlay
canvas is the engine's fallback (`Graphics.effekseerInScene = false`, WebGL1 or WebGPU, a lost context). The tool
measures whichever path the game takes, by default the in-scene one: loads in the layer's own context, draw time
around `SceneLayer.draw` / `drawHdr`, live instances per context, captures from the game's canvas. `--overlay` (jobs
file `"overlay": true`, tags `-ovl`) forces the fallback, and every result says which it played on
(`effekseerPath: scene | overlay`). Before 2026-10-28 the tool knew only the overlay: on the new runtime its
update wrapper, bound to the overlay's context, stepped the overlay whenever the engine stepped the scene's, so no
in-scene effect ever advanced. Every run reported "did not end", with no load time and black captures.

Since 2026-11-16 a run that lands on the overlay without `--overlay` fails (`played on the overlay fallback, not in
the scene`; results carry `overlayRequested` and `sceneLayer`, and older results without them are not judged).
The usual cause is a project whose `js/` was replaced by an older engine build: on 2026-11-15 opening ASSEMBLER TEST
PROJECT in a 0.98.5 editor rewrote 19 engine files with a build that has no `Sprite_Animation.SceneLayer` (its
`reactor_sprites.js` 193 KB against the template's 326 KB). Every effect then played on the overlay with the 4000-instance
pool, and an OT0 effect (1442/1443) never started there. Restore `js/` from the engine template
(`Reactor Source Code Github Branch/template/Demo/js`, keeping the project's `reactor_plugins.js` and `js/plugins/`),
or pass `--overlay` when the fallback is what you mean to measure.

Capture mode (`--mode capture`, `--step N`, `--shots N`) saves what the player
sees every Nth game frame as raw RGBA, at half resolution: from the game's canvas when effects play in the scene, from
the Effekseer overlay canvas (which then holds the whole composited frame) on the fallback path. The game runs
exactly one update per browser frame, so two runs of the same files match
within a small noise floor. `compare.js` counts differing pixels per frame
against a base run, with a second identical run as the noise floor:

```bash
node tools/ingame/run.js --project "../ASSEMBLER TEST PROJECT" --out out/edits/<task>/cap --mode capture --ids 319 --repeat 2
node tools/ingame/run.js --project "../ASSEMBLER TEST PROJECT" --out out/edits/<task>/cap --mode capture --ids 319 --sub "SmallMeteor-DissolveMask.png=<flat 4x4 png>"
node tools/ingame/compare.js --out out/edits/<task>/cap --base capture-319-0 --noise capture-319-1 capture-319
```

**Exact HDR light (`--hdr-float`, capture mode).** The light an HDR effect draws, read as float from the overlay's
light buffer: `reactor_hdr_overlay.js` resolves its multisampled buffer (RGBA16F) with one `blitFramebuffer` per grade
group, and right after it `page.js` reads that buffer (before bloom, grade and composite) and sums the groups of the
frame. Each captured frame gets `lf###.f32` beside `f###.rgba`: RGB float32, the 2x2 mean on the same 640 x 360 grid,
rows top-down, in exposed light units; a frame with no HDR light has no file. It needs the in-scene WebGL2 path (the
default) and its MSAA resolve: a capture that saw no resolve fails (`--hdr-float: no HDR light-buffer resolve seen`),
and the result's `capture.hdrFloat` gives the frames, resolves and size. The frames carry the same numbers as the
`.rgba` (checked 2026-11-16: a hook labelled by its own count matched lf<f+1> to 1e-4). Use it instead of
`REACTOR_HDR.debugScale` frames for any light number: there is no backdrop to subtract and nothing is clipped, while
the debugScale reading under-reads light held in sub-pixel hot spots 10-1000x (§ Measuring an OT2 skill from its
captures). `tools/ingame/test_hdr_overlay.py` checks it (job `hdr-float`: the fixture's 4.0 red read back exactly).

**A fixed random seed (`--seed N`).** Effekseer seeds each play from the page's C `rand()`, which a fresh page starts
the same way, so every run of a build is the same random draw. `--seed N` (jobs file `"seed"`, tags `-seedN`) gives
every play random seed N, through the handle's own `setRandomSeed` (the engine's call for an HDR effect and its
companion then keeps N). The result records `seed {value, plays}`, and a job whose plays were not seeded fails. Use
one run per seed to sample a build's spread (preview.py `capture --seeds`, § Measuring an OT2 skill from its captures).

Swapping files without touching the project: `--map Edited/Meteors/=<dir>`
serves a whole effects folder from elsewhere, `--sub <file name>=<file>`
replaces one texture/model by name (knockout tests: replace a texture with a
flat image of its average colour to see whether it matters; a `--sub` of an `.efkefc` serves that file alone, and
its materials, textures and models still load from the project folder, so preview a rebuilt effect through
`--map` / `preview.py capture --efk`: a job fails when an effect resource it asks for is not found, naming it in
`missingEffectFiles`, since the layer draws without it and the engine reports nothing. Spark isolates of a study effect
whose material had a new hashed name read 0.006 of the game that way, 2026-11-18; a job also fails when a shader the
page builds does not compile or link, naming it in `shaderErrors` with the GL log's ERROR line and the source line it
points at: a failed Effekseer material prints nothing and draws its sprites as flat coloured quads, 2026-11-24), and
`--override /js/reactor_plugins.js=<file>` replaces any served file (for example
to run with and without a plugin). From Git Bash, run it with `MSYS_NO_PATHCONV=1`:
MSYS rewrites an argument that starts with `/` into a Windows path, so the override
key never matches and the run used the project's own file (a test with an
empty `reactor_core.js` still played normally; an overlay fix compared with itself in
six captures, 2026-12-03). Since 2026-12-03 `run.js` refuses that before the first job
(exit 2: a key that does not start with `/` or holds a drive letter, or a missing file),
and a job fails when the page never asked for one of its overrides; the results list
`servedOverrides` and `unusedOverrides`.
A marker at the top of an engine script is logged before the tool's console hook
exists; put it in a function that runs during the battle. `--prepare "<js>"` runs after the new game
is set up and before the battle scene is created, in memory only. For example,
`$dataSkills[$gameParty.leader().attackSkillId()].animationId = 319;` makes the
party's attack use an animation. A jobs file sets any of these per job.

**Battle backdrop (`--backdrop <image>`, `--backdrop-clean`).** Distortion/refraction effects only show over a
detailed backdrop (shifting a flat colour looks unchanged), and the test project's dark 3D battle hides them. A battle
whose 3D map shows through never requests battlebacks (`ASSEMBLER TEST PROJECT`), so `--override /img/battlebacks2/...`
fails as never requested. `--backdrop <image>` (jobs file `"backdrop"`) serves `<image>` in memory at
`/img/pictures/N2E_BG.png` and wraps `Spriteset_Battle.prototype.createLowerLayer` to place
`Sprite(ImageManager.loadPicture("N2E_BG"))` directly under `this._battleField`, scaled from its own size to
`Graphics.width` × `Graphics.height`; it fails the job via `unusedOverrides` if the picture was never served.
`--backdrop-clean` (jobs file `"backdropClean"`) additionally hides battlers (`Sprite_Battler.update`) and the battle
window layer (`Scene_Battle.update` -> `_windowLayer.visible = false`) for clean coordinate-grid or refraction
measurements. `preview.py capture --backdrop <image>` / `--backdrop-clean` passes both flags on and skips the
lost-backdrop check so dark or synthetic backdrops are not retaken. No project file is touched.

Results go to `<out>/results.jsonl`; each line also carries the console's
warnings and errors, the battle start time and the preload plugin's record.

Every results line has a `status` (`ok`, `warn` or `fail`) with its `failures`
and `warnings` (rules in `tools/ingame/verdict.js`). A job fails when it times
out, the page or engine throws, an effect fails to load or never finishes
loading, or the animation never starts or does not end. "Does not end" means
still playing `--max-frames` game frames after its first frame (time mode, default
3000) or `--capture-seconds` after capture began (default 120). Raise them for
a genuinely long animation; a jobs file sets `maxFrames`/`captureSeconds` per
job, and the default `--timeout` grows to fit. An effect that loops by design (an aura held
while a state lasts, build_niagara `--loop N`) takes `--endless` (job field
`endless`): not ending is then no failure, ending within the limit is a warning,
and every other check stands. `install.py --ingame --endless` passes it with
`--max-frames 600`, and `round.py install` does so by itself for a manifest
building with `--loop N`. Loading has its own allowance:
not started 3000 game frames after the request is "never started". Both limits
count game frames (`Graphics.frameCount`, 60 per second, the unit of the results
line's `N frames` and `gameFrames`), not browser frames: on a 144-165 Hz display
the browser draws 2-3 frames per game frame, and before 2026-10-17 the limits
counted browser frames, so `--max-frames 900` cut off a 331-game-frame effect.
Each play also reports `browserFrames`; `frameMs` and `framesOver20ms` are per
browser frame, so compare them only between runs on the same display. A play
whose game frame stands still for 600 browser frames (an engine exception stops
the game loop) ends there and fails as "the game stopped updating". A corrupt
`.efkefc`, or one over the runtime's 1024 caps (more than 1024 rendering nodes;
`lint` reports it, § The runtime's 1024 caps), makes the runtime answer neither load
nor error, so the game waits forever; that is reported as "never finished loading". Console errors and the
preload plugin timing out are warnings. All jobs run even after one fails; the
last line is `INGAME: N job(s), ... failed`. `run.js` exits 0 when no job
failed (warnings included), 1 when any job failed, and 2 for a usage error
(missing project or Chrome, busy port, a limit that is not a positive number).
A capture job first deletes the frame files (`f###.rgba`, `shot-f###.jpg`) an
earlier run with the same tag left in its folder, and says how many
(`clearedStaleFrames`), so a shorter rerun cannot leave stale frames behind.

`compare.js` checks each capture before it counts a pixel, against that run's
own line in `results.jsonl`. A capture is `UNUSABLE` when its record is missing
or failed, a frame file is empty, not width × height × 4 bytes, or a different
size from the base's, a frame the record says was captured is missing, an extra
frame file is present (left from an earlier run with the same tag), or its
backdrop differs from the base. An unusable run gets `null` pixel counts, not
0. An unusable base voids every comparison, and an unusable noise run (or one
whose length differs from the base's) leaves `framesAboveNoise` null. Two
complete captures of different length are a real result: `LENGTH DIFFERS`, and
the frames only one side has are listed in `compare.json`, not counted.
`compare.js` exits 0 when every capture is usable, 1 when any is unusable
(`compare.json` has `valid: false` and each run's `problems`), and 2 for a usage
error. `--allow-unrecorded` accepts captures without a `results.jsonl` line
(folders put together by hand): every frame file is still checked, the frame
step is inferred from the file names so a frame lost in the middle is caught,
and the run carries a warning that its end is unverified. A capture without a
record that is shorter or longer than the base stays unusable, since it may
simply have been cut off.

Things the tool handles that cost time to find:

- The engine pauses when its window has no focus (`SceneManager.isGameActive`
  is `document.hasFocus()`), and a headless or hidden page never has focus. The
  page forces it on. In Claude's browser pane the same applies, and Chrome also
  throttles a hidden pane, so frame times measured there are meaningless.
- The PIXI ticker keeps its own bound copy of `Graphics._onTick`; replacing it
  does nothing. Hook `Sprite_Animation.renderActive`, which the engine looks up
  by name after each render.
- The battle is held still once it starts (`BattleManager.update` and sound
  effects off). Otherwise turns run, sounds load and the test project's missing
  `Blow1.ogg` stops the game loop with a LoadError.
- The battle backdrop (a snapshot of the title screen) sometimes fails to load
  in a headless run, which turns a pixel comparison into nonsense. Every result
  records `sceneMean` before the animation; `compare.js` flags a run whose
  backdrop differs as `UNUSABLE` (exit 1), and that run must be repeated.
- Sampling every 3rd frame misses short events. The small-rock breakups in
  Extinction Event last three frames and fall between samples: the dissolve mask
  looked unused at `--step 3` and clearly matters at `--step 1`. Use step 1
  before concluding that something has no effect.

Measured with it on the meteor effects:
2048 rock maps froze the first cast 218-473 ms against 24-42 ms for the pack
originals; 512 maps cut it to 79-133 ms with no visible change. The rest is
models and shader compile, which `plugins/ReactorEffectPreload.js` moves out
of the spell.

### Look checks before a final

`tools/ingame/lookcheck.py` holds the two checks `tools/install/final.py` asks for. BD2 skill F was called final in December
2026 with a build-up 2-3.5 x too bright on screen: its light ratios read 95 %, but nobody had put it beside the game's
video, and its cut-off test looked at a single target's column (529) for an all-enemies effect (566).

```bash
python tools/ingame/lookcheck.py edge <work> --project "../ASSEMBLER TEST PROJECT" --out <work>/look.json
python tools/ingame/lookcheck.py footage <look config.json> --project "../ASSEMBLER TEST PROJECT" --out <work>/look.json --sheet sheet.jpg
python tools/install/final.py --ids 2283 2284 --game BD2 --look <work>/look.json
```

`<work>` is a folder `preview.py capture --work` wrote with at least six `--seeds` (each effect needs its own captures,
the twin too). `edge` needs captures made since 2026-12-19, which record the engine's drawing square; it fails a glow or a
streak that ends at it.
Since engine 20270101.1 that square slides over the screen for every effect, so nothing is cut on a 16:9 screen and `edge` says
`column off screen`; captures record where the engine put it. An older engine still cuts at a screen's height from the target.
`footage` compares mean light, width and height on screen with the game's videos at moments you
list; the config is described in the script's header. Read its lag line first: a wrong clock or a wrong `origin` reads as
a wrong shape, and the origin should come from a capture of the same cast. It judges totals, so look at the sheet as well:
it does not say where on the picture light is missing. With one video at a moment a small difference may be chance.

**Where it reads, and against what (since 2027-01-01).** One study skill was called a third too bright at
0.4-0.7 s; it was not. Two things in the check were wrong, and both are refused now:
- the `empty` stretch had the camera still swinging. The check keeps each point's brightest value there, so the pan smeared the
  caster and the pillars over the picture, and that smear was taken off the game's light only. A stretch whose compared area
  shifts 6 px of 640 or more (between two samples, or from first to last) is refused, naming the last move; snow, swaying
  enemies and glows do not shift the picture and pass. Of the 36 stretches in use then, three were refused;
- our origin was the drawing square's centre, which on engine 20270101.1 is no longer the target (560 against 340 of 1280).
  Captures record the target's own place now (`drawSquares[].target`). One without it whose square lies at the end of its slide
  is refused: capture it again, or give `ours.origin`.

**A camera that stood still in the stretch and stands elsewhere when the effect plays** smears just as much, and no test of the
stretch can see it: the check warns, naming the moments (two in a row or more). The videos of three study skills do it.
Two ways out:
- one stretch of footage per view: list the video twice, each `clock` covering the moments of one view and each `empty` taken in
  that same view (say: lit scene before the swing, dark scene after it, the swing itself left out);
- `"steady": {"area": [0, 90, 135, 150], "share": 0.87}` in the game entry, for a camera that never rests. The backdrop in
  `area` (px of 640 x 360, textured, away from the effect) is followed through the video and every frame is moved back. `share` is
  how far the backdrop behind the effect moves for 1 px of it. It reproduces an earlier hand-made steadying
  (0.70 / 0.53 / 0.68 at 0.7-0.9 s). It takes out a shift, no zoom. An area with no texture, or whose readings disagree, is refused, and what
  is left in the stretch is refused and at the moments warned of as before.

The output names our origin and where it comes from. A light left on by an earlier effect is scene, not effect: give a stretch
that has it.

**A round smaller than in the game: the sky (since 2026-12-20).** Skill F2 m9 plays at 0.68 of the game's size. Shrunk towards
its ground point, the sky glow, which the game hangs above its screen, came to hang inside ours: the charge-up appeared in
mid-air instead of coming down from the top. The footage check passed it, because its box is laid out at the round's own size
and ended 83 rows below the top of our picture, and nothing looked above it. For `size` under 0.95 `footage` now also
- compares those rows with the same rows of the video, screen to screen (light and width; `SKY OFF`);
- names each layer whose source lies above the game's screen and inside ours (`SKY LAYER`, `tools/effectjob/skylayers.py`;
  effectjob prints the same as a warning when `install.scale` is below the measure's, and the script runs alone too).

The cure is to raise and size such a layer by about 1 / size, the game's share of the screen. Its light is then wider than
the round's size in the box: declare it with `"screen_share": {"moments": [1.3, 2.1], "why": "..."}`, which lets a width or
height pass only while it is no larger on screen than in the video. `"sky_ok": {"<layer>": "<why>"}` accepts a named layer.
A sky that stays emptier than the game's because the round is smaller still reads FAIL, and `--look-accepted` is the way past
it once the user has seen it: m10 (glow and rays raised) matches the sky from 0.8 to 2.7 s where m9 is 0.64-0.79 x, and both
fall short from 2.8 to 3.4 s (0.5-0.7 x), where the game's dust fills the top of the screen and ours keeps the round's size.

`final.py` also refuses a round the kept-effects baseline does not compare: every animation's round (effect, twin,
companion) must be covered by a kept entry or exempt in `kept-exempt.json` (`kept.py`), else `--not-kept "<reason>"`
(on record in `finals.jsonl`); `--kept` names another list. It refuses an HDR sidecar that falls back to another round's
twin unless `--other-round-fallback "<reason>"` (§ Installing an effect into a game project). Neither applies to a
round already in both places.

A look file names each effect by its sha256, so a rebuilt effect needs new checks. `final.py` refuses a round whose file
lacks one; `--look-accepted "<words>"` takes a CUT or FAIL the user has seen and wants, `--no-footage "<why>"` a skill
without a video. Checked on known rounds (2026-12-19): Skill F2 at scale 148 and skill F at 182 read CUT, at 100 and 150 OK;
Skill F2 m6 fails as 1.4-1.6 x too bright in the build-up, and m7 as 0.58-0.66 x from 1.1 to 1.5 s, which no earlier check had
shown (one vignette factor per layer, where the game's runs from 0.42 at the top of its shafts to 0.92 at the ground).

## Installing an effect into a game project

`tools/install/install.py` installs an effect built by an `edit` spec, with its
animation entry, in one checked step:

```bash
python tools/install/install.py --project "../ASSEMBLER TEST PROJECT" --spec out/edits/<task>/X.edit.json --dest Edited/<Folder>/X --name "Edited: X" --ingame
```

It builds the spec into a staging folder (`out/install/<name>`, `--work`) and
requires `VERIFY OK`, runs `lint --strict --catalogue`, refuses a build whose file
materials have a known trap (`tools/hlslcheck/traps.py`, README § Checking file materials in the editor), refuses if the effect
already exists (`--replace` reinstalls and keeps its animation), builds straight
into `<project>/effects/<dest>.efkefc` (textures beside it in the folder's shared
`Texture/`) and requires that to be byte-identical to the staged build. It then
appends the animation to `data/Animations.json` in the file's own one-entry-per-line
format, re-reading the file just before writing and refusing if another session
changed it meanwhile, and with `--ingame` plays it twice in a real battle with
`tools/ingame/run.js`, once uncovered and, when the project has
`js/plugins/ReactorEffectPreload.js`, once more with `--preload-id`, printing both freezes. `--tool` picks the
`Niagara2Efk.dll`. Its test: `python tools/install/test_install.py --work out/tests/install`.

**Sprites that ignore the animation scale (since 2026-12-19).** `widths.py` and `camoffset.py` draw some sprites at a size
that already holds `install.scale`, so an install at another scale moves every layer but those. BD2 skill F, built for 182
and installed at 150, drew its rising dots and impact sparks 1.21x too large, Skill F2 (148 at 100) 1.48x
(`out/edits/bd2-skillf-spark-20261219`). `install.py` now reads the scale those sprites were sized for
(`tools/install/bakedscale.py`: the copy's size against its undrawn original's and the fixed scales above it, a size in
Custom Data 2 and a factor in the material included), in the effect, its twin and its companion, and refuses (exit 2) when it
is more than 3 % off the scale the animation plays at. Install at the scale they were sized for, rebuild with the new
`install.scale`, or rescale the copies; `--baked-scale-ok "<reason>"` installs a size that is meant. A sprite made NotBind
where it stood, or under an animated scale, has nothing to compare with: it prints `CANNOT TELL` and is not refused. A
companion (`--no-animation`) is checked when the HDR effect that names it is installed.

```bash
python tools/install/bakedscale.py check --project "../ASSEMBLER TEST PROJECT" [--ids 2281,2282]
python tools/install/bakedscale.py rescale <effect>.efkefc --scale 150 --name <stem> --out <spec>.edit.json
```

`rescale` writes an `edit` spec for one file (do the twin and companion too). It moves sizes only, not a mip bias or pixel
spacing fitted at the old size. Tests: `python tools/install/test_bakedscale.py --work out/tests/install-bakedscale`.

**Pushes that ignore the animation scale (since 2026-12-31).** An Effekseer Gravity field is added to a particle's place in
the world after the effect's scale, so at 348 a push plays at 29 % of the strength written while speeds, sizes and PVA
accelerations grow with the scale. The builders write the source's strength and do not know the scale: one effect's dots
(150) and another's smoke and stars (348) rose too little. `install.py` prints a `PUSH SCALE` WARNING for the
effect, its twin and its companion, never a refusal: the file does not say whether its values were already written for the
scale, and an effect tuned by eye is right as it is. `rescale` writes an `edit` spec with each Gravity value x scale / 100
(once, on values written for scale 100; the twin and companion too); where the node has no Drag the push can instead be a
`LocationValues/PVA/Acceleration`. The values come from the file's own editor data, because `dump` rounds the vector to
three decimals. On 2026-12-31 34 of the 108 animations installed away from scale 100 held such a push, 28 of them OT2.

```bash
python tools/install/pushscale.py check --project "../ASSEMBLER TEST PROJECT" [--ids 2075,2076]
python tools/install/pushscale.py rescale <effect>.efkefc --scale 348 --name <stem> --out <spec>.edit.json
```

Its tests are in `test_bakedscale.py`.

**An HDR fallback from another round is refused (since 2026-12-21).** skill C r13 to r15 fell back to r12's graded
twin, so with HDR off (or float render targets refused) the game played r12, which has none of their changes. A round
token is a name part, split at `-`, that holds a digit (`r15`, `m9`, `g1026c2`). `install.py` refuses (exit 2) a
sidecar whose `fallback` holds a token the HDR effect's name lacks; a twin named without a round (`X-graded`) passes,
and so does one with fewer tokens (`Glow1-r6sh` for `Glow1-r6sh-t15-hdr`, a tilt added to the HDR effect only).
`--other-round-fallback "<reason>"` installs one that is meant. `python tools/install/kept.py fallbacks` lists the
installed ones.

**The kept list (since 2026-12-21).** After installing, `install.py` says whether a kept entry covers the round
(§ Kept-effects baseline, "Which installed rounds the list covers"): `WARNING: KEPT LIST: no kept entry covers ...`
when none does, `kept list: not covered, exempt: <reason>` for an exempt round. `--kept` names another list. It
warns and never refuses: a round is installed before its entry can compare it.

**Resources against the folder they go into (since 2026-12-06).** The resource copier never overwrites a different
file of the same name: it saves this build's as `<stem>_<6 hex><ext>`. Before anything reaches the project, the
install compares every resource the staged build wrote with the destination folder (step 2c):
- a same-named different file that no other effect in the folder reads (the effect being replaced does not count) is
  a stale copy, from an earlier install of a regenerated texture: refused, naming it. Delete it or give the new file
  its own name;
- one that another effect reads is that effect's (variants sharing one folder). The install stages again beside
  copies of those files and their renamed siblings with `edit --shared-folder`, so the staged build makes the copier's
  exact choices; its read-back accepts a renamed copy that holds the asked file's bytes (a `SHARED:` line names it).
  The install is refused when that build would rewrite a renamed copy another effect reads: the copier names a renamed
  copy after its source path, so a resource changed and rebuilt from the same path lands on the earlier copy.

Which effects read a file is found from the UTF-16 resource paths saved in the folder's `.efkefc` files. `.efkmat`
files rebuilt in a new task folder take the same path: each embeds its build's texture folder (and a header id and
chunk sizes that follow from it), so a same-code material differs in bytes from the copy an earlier install put in a
shared folder. To keep one shared copy instead, point the spec's material paths at the earlier build's byte-identical
files after checking the code matches.

**A failed install leaves the project as it was (since 2026-12-06).** Building into the project, writing the HDR
sidecar and the animation entry are one step. The files the staged build says the install writes are backed up in
`--work` when they already exist; on any failure (read-back, byte compare, a pre-existing file the build changed, the
animation entry) the new ones are removed and the backed-up ones restored, and the `INSTALL FAIL` line ends with
`nothing of this install is left in the project`. Before, a read-back failure at that step left the effect and its
resources in the project (skill N u10 into `Edited/UnityFx/`: 36 files).

**Retiring old rounds.** `tools/install/retire.py` takes installed animations out again, reversibly:

```bash
python tools/install/retire.py --project "../ASSEMBLER TEST PROJECT" --ids 881 882 886-903 --orphans Edited/<Folder>          # the plan only
python tools/install/retire.py --project "../ASSEMBLER TEST PROJECT" --ids 881 882 886-903 --orphans Edited/<Folder> --apply
python tools/install/retire.py --project "../ASSEMBLER TEST PROJECT" --restore out/retired/<project>/<stamp>/retired.json --apply
```

It refuses an id that a skill, item or weapon (`animationId`), a Show Animation / Show Battle Animation command
(212/337 in troops, common events and maps) or an `animationId` key in any other data file still uses (plugin data:
ASSEMBLER TEST PROJECT's `ActionSequences.json` named 13 installed ids the check missed until 2026-12-08), and refuses
when a data file does not parse. It blanks each slot in place as the editor leaves a cleared one,
so no other animation is renumbered, with the same re-read and line-format checks as the install. It also moves the
effect file (and an HDR sidecar) to `out/retired/<project>/<stamp>/effects/...`, unless an animation that stays plays
the same file or a remaining HDR sidecar names it as its fallback twin or companion (then only the slot is blanked;
since 2026-11-15, when retiring Boost twins 1049/1051 would have taken the fallback of 1050/1053). `--orphans Edited/<Folder>` also moves that folder's effects that no animation plays (rounds repointed
or never given an entry). Files are moved, never deleted. Shared `Texture/`, `Model/` and `Materials/` stay: other
effects in the folder read them, and neither a file's name nor its date says who owns it. `retired.json` keeps the old
entries and the moved paths, and `--restore` puts both back, as long as the slots are still blank. A range runs over
every id in it, so read the plan's names before `--apply`. First use: a Unity study effect, 2026-10-29 (15 rounds retired,
884 and 1000 kept).

**A final round.** The test project (ASSEMBLER TEST PROJECT) holds every round; a round the user calls final also goes
into the draft game project (REACTOR DRAFT PROJECT) and into the effects backup on F:, which the user opens in the
editor (user, 2026-12-08). `tools/install/final.py` does both from the round's animations in the test project:

```bash
python tools/install/final.py --ids 1973 1974 --game OT2 --folder MyEffect            # the plan only
python tools/install/final.py --ids 1973 1974 --game OT2 --folder MyEffect --apply
```

It takes each animation's effect, the HDR sidecar beside it, the graded twin and companion the sidecar names (an HDR
effect whose twin is not among `--ids` is refused), and every texture, model, material, curve and sound those effects
name (their saved UTF-16 relative paths), so files of other rounds in a shared folder stay behind. Into the draft
project they go at the same path under `effects/`, each animation copied whole (name, scale, offsets, `alignBottom`,
timings, sounds, flashes) into a new slot after the last, twins first; an animation the draft already has for that
effect is kept, so a rerun adds nothing. The draft's `Animations.json` is JSON indented by 2, not one entry per line
as the test project's is: the tool keeps whichever format it finds and refuses one it cannot reproduce exactly. Into
the backup they go as `<export>/<game>/<folder>/`, effects directly and resources in the folders they name, with a
README.txt of file, test id and draft id (a README.txt it did not write is left alone). A file already there that
differs (another round of the same name) is refused, as is an HDR effect in a project without
`js/reactor_hdr_overlay.js`. Every copy is read back against the source; a failure removes what the run made, and
each run that writes is recorded in `out/final/finals.jsonl`.

**No empty frames: an effect ends right after its last drawn frame.** An installed effect should not draw nothing
for a stretch at its end (or begin with frames where nothing is drawn), and its `endFrame` should be that end, not a
round number: RPGReactor waits for the effect to finish before the battle moves on, and the RPGReactor editor's
preview plays to `endFrame`. What keeps an effect alive after its last visible frame is usually undrawn holder nodes
with a fixed life (system roots, Turn, car/aim/tilt chains: give them `CommonValues/RemoveWhenAllChildrenAreRemoved`)
or a long-lived node whose last cells are empty (cut its life). one TS study effect's round 3 cut 512 frames to 305 this
way (`out/edits/ts-sourcedust-20261017`, REPORT.md § Round 3). Find the last drawn frame in a step-1 capture
(the last frame that still differs from the frame after the effect, battle view only), then set the spec's `endFrame` to
the frame count the `--ingame` runs print for the animation (`305 frames, ended` for one TS study effect 639; RPGReactor
counts a few frames past the last drawn pixel, f288 there) and reinstall with `--replace --id N`.

Before building, it checks that every file the spec names is on disk (its `source` effect, `add.file` sources, and
the textures, models and materials in its values) and refuses with the list (exit 2) when one is missing. The edit
tool itself only reports `exit 1`. Two ways to get there (2026-10-10): a spec written by a post-step builds on the
effect that step read (an OT2 study effect's `boost_light.py` on `Lv<n>-flash.efkefc`, which the build script deleted), and a
`build_effekseer.py` spec names the bakes in its work folder's `tex/` and `mesh/`, not the copies in `build/`: those
folders are inputs of the spec, not leftovers, and recycling them leaves the built effect playable but no longer
installable from its spec.

To move an effect to another folder, install it at the new `--dest` with `--id N` (instead of `--name`): existing
animation N is pointed at it and keeps its name, sounds, flashes and timings; refused if another animation already
plays that effect. The old file stays where it was until you delete it (check first that no animation names it). A
spec that no longer rebuilds the installed file byte for byte (an older tool build) is better moved by copying the
`.efkefc` and the resources it names, unchanged. The 25 lightning effects moved into `Edited/Lightning` this way
(2026-10-07): 24 with `--id`, one by copying.

**Build a patched copy of an installed effect from a copy outside the project.** A spec whose `source` is the installed
`.efkefc` itself, installed into that same folder, fails step 4 with `installed file differs from the staged build`. The
staged and project builds then write different resource paths into the EDIT chunk, and the dumps are identical. Copy the
`.efkefc` and its resource folders (`Materials/`, `Texture/`, `Model/`) into your task folder, put new materials beside
the copy and build from there (`out/edits/ot2-unsquash-normals-20261115/scratch/patch.py`). The failed attempt leaves its
`.efkefc` in the project: delete that file (nothing plays it yet) before retrying, or step 3 refuses it. The installer
builds with the 1.70 tool unless `--tool` names the 1.8 one. A source saved by the 1.8 tool needs that (`saved by an
Effekseer newer than 1.70`).

## Perspective pass for a finished round

`tools/effectjob/perspective.py` (2026-11-30) redraws a finished, installed round with the source game's perspective,
as one step after the round is done. RPG Reactor draws a battle effect from a camera 10.18 units in front of it, on its
axis, with a 90 degree vertical view; the games film from 20-50 m with a narrow lens. An effect wider than the
camera's distance puts the camera inside it. BD2 skill A's rock ring is ~27 units across at 0.0225 units per cm, so
our installs looked down into the ring and onto its molten floor, which the game never shows. A manifest build gets the
cure from `install.depth_scale` (§ Effect manifest and ledger); the BD2 rounds since skill A r3 were built with none.

```bash
python tools/effectjob/perspective.py "<project>/effects/Edited/BD2/SkillA-r8" --name SkillA-r8p \
    --out out/edits/<task>/SkillA-r8p --measure out/edits/bd2measure-20261129/measure/SkillA.json \
    --units-per-cm 0.0225 --project "<project>" --anim 1937 [--tilt 5] [--spin 30] [--hide gound_glow] \n    [--light shock=2.78]
```

- **What it reads.** Every `.efkefc` in the folder: the HDR effect, and the graded twin and companion its sidecar
  names, or a lone effect. It works on a copy (`<out>/src/`) and never writes into the project.
- **The two values.** The depth and the animation scale come from the game measure's `suggested.install`
  (`bd2measure.py game` / `ot2measure.py game`: "install at builder scale 1: animation scale N, Root depth scale D").
  The scale is for the builder's 0.025 units per cm, so the tool converts it to the build's `--units-per-cm` (BD2
  builds are `--scale 0.9`: 121 becomes 134). The depth does not change with the units. `--scale` / `--depth` may differ
  from the measure only with `--override-reason`; without a measure all three are required, and the report says
  `WARNING: no game measure`.
- **Each file, the same way**, so the three keep one node layout and one seed set:
  1. A pre-stage `edit` of the copy. `--hide NAME` sets IsRendered false on every node of that name (it still runs).
     `--tilt` adds to the Root's fixed X, `--spin` to the Turn node's fixed Y. The file materials that read world space
     are rewritten (below).
  2. effectjob's own `_depth_squash`: a host with Scale (1, 1, depth) above the Root, `widths.py` and `camoffset.py`.
     This is what a manifest's `install.depth_scale` writes. A round built with a `runtime.eye` gives it as `--eye`.
  3. `edit` into `<out>/<name>-<role>.efkefc`, VERIFY required. Then `lint --strict --catalogue`, hlslcheck and traps.py
     on its materials, the rendering-node count against the 1024 cap, and `<stem>.diff.txt`: the dump against the
     source, with the host taken out.
- **Output.** The sidecar is copied with `fallback` / `companion` renamed. Notes go to `<stem>.widths.txt` and the
  summary to `perspective.txt`, ending `PERSPECTIVE OK` or `FAILED`. The install commands are printed and not run:
  twin, companion `--no-animation`, then HDR, with `--tool` and the new `--scale`.
- **Materials.** Effekseer gives a material the squashed world. worldNormal, worldTangent and worldBinormal are the
  transform times the mesh's vectors, so they bend away from the camera axis. A Fixed sprite's normal is its node's
  Z axis and bends the same way. A Billboard's normal faces the camera and is untouched (EffekseerRenderer
  SpriteRendererBase). worldPos has z x depth, and every position is x the animation scale. The game has no squash, so
  each read is taken back to the unsquashed world, as ot2port's `--depth-scale` does for OT2:
  - the BD2 lit port's basis (`bdN` / `bdT` / `bdB`): z / depth, normalised;
  - `normalize(pixelNormalDir)` and the camera vector `cameraPosition.xyz - worldPos`: z / depth. The camera sits on
    the effect's axis, so this is the view vector of the game's farther camera;
  - a ground fade's height (`gndH = ((worldPos.y * A + worldPos.z * B) - (C))`, the BD2 ground fade): A / k and
    B / (k depth), with k = new scale / installed scale. Every point then measures the same height as before.
  Any other world-space read prints `MATERIAL WORLD SPACE LEFT SQUASHED` and keeps its material. A rewritten material
  is a new file, `<stem>_pp<hash>.efkmat`, with a new GUID.
- **Spin with `--spin`, not the animation's rotation field.** Effekseer applies the handle's rotation outside the host,
  so a rotation turns the squashed shape. The handle that would spin it, (Root S)^-1 Ry (Root S), is not a rotation.
  No field value comes within 0.10-0.43 of the ring's width at 45, 90 and 180 degrees (skill A, skill B:
  `out/edits/perspective-pass-20261130/rotation_squash.txt`).
- **Ground layers the game's terrain hides** are the user's choice per effect, with `--hide`. The tool adds no new
  fade: the plane's height must be measured per effect. skill B's fire moved from 0.29 to 1.02 of the game between
  planes 0 and 5 cm under (out/edits/bd2-skillb-groundfade-20261130). A fade already in the round is kept in place
  by the material rewrite.
- **Re-tune the light after the pass.** Layer light factors fitted without the squash were fitted to the camera-inside
  view, where ground layers fill far more of the screen than the game shows. After the pass, skill A r8 read 0.23 of
  the game (was 0.60) and skill B r8 0.44 (was 0.99); skill A's shock and ground_shock isolates read about a third
  of their fit. Measure the pass's own captures (`bd2measure.py ours` at the new `--install-scale`) and re-fit per layer
  before installing a round made from it. `--light NAME=F` does the re-fit in the same run: on the HDR effect only
  (the light fit is made on the HDR draw, as r8's was), each node named NAME draws through a copy of its file material
  whose code ends `emissive = emissive * F;`. That is not held to the 255 ceiling of the node's colour keys
  (skill A's ground_shock R is 255 already). A layer without a file material is refused. Isolates for the fit:
  `--hide` every other drawn name (`out/edits/perspective-pass-20261130/scratch/isolates.py`).
- **Layouts and refusals** (2026-12-01, from a 45-effect inventory):
  - The tilted node is found by structure: the first node with a fixed X rotation under the system root (skill C
    tilts its Turn).
  - A file whose node 0 is an empty placeholder over hosts (effectjob's combined layout: skill D, skill G) is
    squashed on each host in place. Its uniform or mirrored scale is kept: (0.345, 0.345, -0.345) -> (0.345, 0.345,
    -0.034).
  - Refused, with the node and placement named: a squash the file already carries above the tilt, the pass done
    before (OT0 `-dz` rounds, skill C r10), and a squash on the tilted node itself whose X and Y differ.
  - **A squash on the tilted node itself is lifted** (2026-12-02). skill E r5 carries the old Cascade placement, Root
    Scale (1, 1, 0.204) under its 12 / 13 degree tilt: S x R x T puts it before the tilt, so it flattened the rings.
    The pre-stage edit sets that Z back to X (sign kept) and the pass squashes on its host above the tilt; the report
    prints `SQUASH LIFTED <file>: node ...`.
  - **The node cap is counted as the runtime counts it**: rendering nodes, lint's rule (a node that draws, sounds or
    has GPU particles, and every ancestor of one), not all nodes. One TS study effect has 1024 nodes, 1023 rendering (its
    967 zero-size `*_pad_*` placeholders keep other nodes' randoms), and passes: a combined layout adds no node. Before
    the build the pass refuses a file whose count plus its own host passes 1024, naming how many drawn nodes to hide.
    After the build a file over 1024 fails with a `LIMIT <stem>` line: the count, what the pass added (widths.py
    holders) and the largest drawn layers to `--hide`.
  - **Sprites keep full width on a moving offset.** widths.py's holder (the node keeps its spawning and offset and
    stops drawing; a copy under it, born with it, at offset 0 and NotBind, draws the particle) takes LocationFCurve and
    Easing offsets as well as PVA: they are functions of the shared age. It takes DirectionalBillboard sprites too: their
    up axis is the global position delta (Effekseer `Instance.cpp`), which the bound copy shares. skill G went from
    312 / 393 `WIDTH LEFT NARROW` notes per file to 0; each held sprite adds a node. Zero-size sprites get no op or note.
  - `--edits FILE` applies `edit` ops addressed by node name to every file of the round (skill A r9p's uncapped
    ring sizes and young-disk fade).
- Demonstrated on skill A r8 and skill B r8: `out/edits/perspective-pass-20261130/REPORT.md`.

### Checking a round's layer sizes against its source build

`tools/effectjob/sizes.py` compares every drawn layer's scale (its own `ScalingValues` times every ancestor's, down
to the first NotBind) with the same layer, by name and occurrence, in the build a round descends from:

```bash
python tools/effectjob/sizes.py check <round>.efkefc --reference <build>.efkefc [--allow NAME=REASON]
python tools/effectjob/sizes.py restore <round>.efkefc --reference <build>.efkefc     --layers Sky_Beam_bg,org_TSUCHI_Kaze --name <stem> --out <spec>.edit.json
```

- The reference's `RESIZED` notes (`<stem>.notes.txt` beside it, or `--notes`) give the cap the builder took off a
  layer, so `check` measures each layer against its **source** size: a layer still at its cap prints
  `SIZE CAPPED ... xF` and passes; a layer more than 15% (`--tolerance`) from its source prints
  `SIZE DRIFT <name> (<path>): drawn xR of the source size (X.. Y.. Z..)` and the command exits 1. A deliberate
  resize passes with `--allow NAME=REASON` (`SIZE ALLOWED`). The ratios are normalised by the file's median ratio,
  so a whole-effect scale or a depth squash on `_host` cancels.
- A layer that is NotBind in the round but inherits in the reference (widths.py's `WIDTH FIX` sprites, which carry
  the animation scale in their own size) is `SIZE NOT COMPARED`, counted, not judged.
- `restore` writes an `edit` spec that scales each named node (a layer or a holder) by the inverse of the drift of
  the drawn layers under it; it refuses a node whose layers drift by different amounts, and run again on its own
  output it writes x1.000. Build the spec with `edit` as usual.
- `perspective.py --edits` refuses ops that set `ScalingValues/...` unless it is given `--size-reference <build>`
  (then each final file gets the check and a drift fails the round) or `--size-check-skip REASON`.
- Why: skill A r10 (2026-12-02) undid the builder's caps from the 11-11 build's notes on r8 files that already
  had them undone (Sky_Beam) or compensated by a holder (Kaze x1.7), so the beam drew 2.3x and the Kaze swirls 1.7x
  of the game through r12 (`out/edits/bd2-skilla-shadow-20261205/REPORT.md`).

## HDR effect overlay

Runtime 20261203.2 adds `bloom.downsample` (`"low"`, the default, or `"high"`): with `"high"` every bloom downsample
averages a 4x4 box of its source and the first level's setup a 1-2-1 tent, so light is averaged before the bloom
threshold as OT2 does (its downsample 0874dff9 before setup ae347353). With the default the overlay thresholds raw
pixels, and thin bright rays bloomed into thick bands (skill H: 9,594 red-clipped pixels against the game's 687;
`out/edits/skillh-footage-20261203/REPORT.md`). OT2 sidecars carry `"high"` since 2026-12-03; other games' builders
leave it out until their bloom chain is checked. Older runtimes ignore the key, and `tools/install` warns on them.

Runtime 20261031.2 adds `bloom.intensityKeys` (`[[frame, intensity], ...]`) to the sidecar: the bloom intensity on
the effect's own clock (60 frames a second at speed 100, slowed with battle slow motion), straight lines between keys
and held outside them; `bloom.intensity` stays, for older runtimes. Same-grade animations whose intensities differ at
a frame bloom in separate passes.

Runtime 20261031.1 adds an optional ordinary `companion` to the HDR sidecar,
with `companionOccludes` (boolean, default true). It draws solid bodies under
the HDR light, sharing the HDR effect's node tree, random seed, clock and
transforms. Install the twin, then the companion, then the HDR effect, all in
one folder. `--offset-x` / `--offset-y` set the animation's screen offsets (new animations, or with `--replace` /
`--id`), as `--display-type` sets its type (BD2 skill C r7: `--display-type 2 --offset-y 130`). Install companions
using `tools/install/install.py --no-animation`
to leave `Animations.json` byte-identical. Companion names have no `.efkefc`
extension and resolve like `fallback`; a companion cannot be HDR itself or
alias the twin or main effect. Older engines ignore the companion fields.

`build_effekseer.py --hdr-companion NAME --companion-occlusion` also puts the dimming of translucent layers in the
companion: the overlay only adds light, so a translucent layer's `scene x (1 - a)` was lost. Every Blend node is kept with
its own material and opacity and its colour curve's R, G, B (keys and random offsets) set to 0, so it draws black at
opacity a under the overlay's `colour x a`; Sub nodes (they only darken) are kept as built. BackDistortion nodes are
kept in every companion, with or without `--companion-occlusion`: since 2026-11-04 an HDR effect never draws its
refraction (its BackDistortion nodes go on the alpha-zero material and keep spawning), because the overlay drew the
copied backdrop as added light. `--companion-skip NAME,...` keeps named layers (and their `_hi`/`_neg`/`car_` nodes)
from spawning in the companion: it shares the 4000-instance pool with the HDR effect. Pass `--no-companion-occludes`.
Measured on a BD2 effect: BD2 draws its effects into a separate-translucency
target whose A channel is that transmittance; from the capture camera, in float, the companion's total occlusion was
1.01x and 0.96x the game's at 1.86 s and 1.97 s.

**Built into the engine since RPG Reactor 0.99.2 (runtime 20261025.1).** The Reactor source's
`docs/HDR-EFFECT-OVERLAY.md` is the reference. Projects on that runtime need no plugin: an effect opts in by its
sidecar alone, with the same format and fallback rules as below. Since runtime 20261027.2 the editor's animation
previews draw HDR effects in HDR with the sidecar's bloom and grade (Database › Animations has an HDR checkbox; cleared,
it plays the twin), and play the twin only when the preview has no float targets, the grade does not compile or the
runtime file cannot be loaded (the Reactor source's `docs/HDR-EFFECT-OVERLAY.md` § Editor previews). The plugin
below is for projects on older runtimes; with an enabled `ReactorHdrOverlay` entry, the engine passes its parameters
to the built-in overlay and skips the script. Install the graded twin first, then the HDR effect: `tools/install` takes
the sidecar beside the spec (`X-hdr.edit.json` -> `X-hdr.hdr.json`, which `effectjob` writes beside the combined build) or
`--hdr FILE`, refuses (exit 2, before building) an `-hdr` effect without one, a sidecar breaking the contract below, and a
fallback twin that is not installed, is the effect itself or is HDR too, and writes it beside the installed `.efkefc`;
`--hdr-fallback NAME` sets the twin's name when the pair is installed under other names. A non-HDR reinstall over a
leftover sidecar is refused.

`plugins/ReactorHdrOverlay.js` wraps RPGReactor's overlay animation loader and render queue at runtime. It draws
opted-in effects into a shared WebGL1 half-float target (float fallback), adds UE 4.27's six bloom kernels at reduced
resolutions, and runs the display grade once on the accumulated light for each distinct grade string in a frame.
Ordinary animations retain their original drawing function and relative order. HDR groups composite after the ordinary
queue, in order of their first appearance; interactions between the two queues therefore do not preserve arbitrary
interleaving. The plugin does not modify engine files. Adoption and installation in a game are separate decisions.

Opt in by installing `<effectName>.hdr.json` beside `<effectName>.efkefc` in the game's `effects/` tree, and the
normally graded fallback twin alongside it. Metadata is fetched once per effect and cached, including a 404. The
plugin starts the metadata request when the effect loads. If necessary, animation start waits for metadata so HDR
materials never draw unprocessed. Invalid metadata fails closed with a warning. Failed float-target allocation or
shader compilation selects the fallback. A bare fallback name is relative to the HDR effect's folder; a name containing
`/` is an effect name relative to `effects/`. No filename suffix alone enables HDR.

Sidecar format (the illustrative grade below is replaced by the porter's measured display formula):

```json
{
  "version": 1,
  "grade": "vec3 tmOut = hdr / (hdr + vec3(1.0));",
  "gradeInput": "hdr",
  "bloom": {
    "intensity": 0.675,
    "sizes": [0.3, 1, 2, 10, 30, 64],
    "tints": [0.3465, 0.138, 0.1176, 0.066, 0.066, 0.061],
    "radiusScale": 2.4
  },
  "fallback": "Example-ldr"
}
```

The grade reads already exposed `vec3 hdr` and declares `vec3 tmOut` in display space. Program compilation is cached
by the entire grade string. The first sidecar in a grade group supplies its kernel sizes/tints. Use matching bloom
settings for effects sharing a grade. Plugin parameters supply bloom intensity/radius overrides, buffer type
(`auto`, `half`, `float`), and debug logging. `window.REACTOR_HDR = {bloom, bloomScale, debugScale, coverage}` supplies
live test overrides. `[HDR]` animation names and `window.REACTOR_HDR_IDS` can use a validated metadata object supplied
through `ReactorHdrOverlay.overrides[effectName]`; neither invents a grade or a fallback when metadata is absent.

Build original-asset OT2 materials with `tools/cascade/ot2port_build.py ... --ot2port-hdr --ot2port-display STORE::CAPTURE`
(and the same `--ot2port-display-taps 1|8`, dossiers and other flags as the ordinary build). Each material retains its
own exposure, outputs `light * exposure / max(alpha, 1e-4)` with opacity `alpha` for translucent layers, or exposed
light with opacity 1 for additive layers. Floor/near fades remain after that output. The sidecar contains the same
grade and tap count at exposure 1, since exposure has already been applied. The ordinary path is unchanged without
the flag. HDR mode requires an analytic display capture rather than a texture LUT or the older film approximation.
The sidecar's `bloom` is OT2's, decoded from the captures, not fitted (`ot2_display.HDR_BLOOM`, since 2026-10-26; until
then the porter wrote UE's defaults above). It holds the setup threshold, six kernel sizes
(0.28081 .. 38.16336) and the blur gains x the tonemap's bloom scale as tints, intensity 1. `standard` (threshold 0.15,
scale 8), `holy-light` (-0.8, scale 5) and `high-threshold` (20, scale 10:
only exposed light above 20 blooms) are read from the display capture's bloom setup
and tonemap cbuffers. `--ot2port-bloom-setting standard|holy-light|high-threshold` overrides that. A capture matching none
of them stops the build before it starts. `--ot2port-hdr-radius R` sets
`bloom.radiusScale` (default 2.4): the effect's size on RPG Reactor's view over its size on the game's.
`bloom.downsample` is `"high"` (OT2 averages before its threshold; § HDR effect overlay).
`--ot2port-hdr-bloom-threshold T` sets `bloom.threshold` (default the setting's own; since 2026-12-22): a fitted value
for an effect played smaller than in the game, whose sparks average below the game's threshold (skill H at scale
55 instead of 75: 15 for 20). The sidecar's note names both.
`--ot2port-hdr-bloom I` sets `bloom.intensity` (default 1, the game's; one beam skill needed 0.5 against eight
captures and the footage, so measure it per effect). **The grade ends in the display the user sees** (since
2026-11-12): a capture's stored final image is not what the game shows on screen or in recorded footage, which is
that image ^2.2 (identical HUD pixels 118 stored, 56 in the footage, day and night; `final.png` ^2.2 equalled the
footage at every moment of that skill tested, `out/edits/otm-helix-width-20261112/NOTES.md`). The sidecar's grade is
therefore followed by `pow(tmOut, 2.2)` before the backdrop is solved (`--ot2port-hdr-display-gamma G`, default
`ot2_display.DISPLAY_GAMMA` 2.2; `1` gives the stored image, as every sidecar written before that date: they play
brighter and hazier than the game). The graded twins and the ordinary OT2 builds still compute the stored image in
their materials. The build prints an `HDR SIDECAR:` line with the setting used. On identical light the overlay gives 1.04-1.17x the game's bloom
energy.

**The game's vignette** (since 2026-11-16). OT2's tonemap pass multiplies all light by UE's vignette after bloom:
`lin = EA x (1 / preExposure) x (scene + bloom x scale) x vignette`, vignette `1 / (1 + |1.44 x 1.2329 x (x, 0.5625 y)|^2)^2`
over NDC (cb0[62].x 1.44 in every OT2 battle capture read so far: 0.31 at half the screen width, 0.04 in the corners).
Skills play over the party on the right, so the game shows them at a fraction of their light: one study skill 0.27-0.56,
light-weighted per capture. The overlay has no vignette, so a build whose light matches the captures was shown at
2-3x the game's light. Tested on the game's own frame (one study capture, replayed:
`out/edits/ot2-mipbias-scan-20261115/REPORT.md`, "The post, tested on the game's own frame"):
- that formula rebuilds the pass output within 0.79/255;
- the overlay's bloom on the game's light is 1.04x the game's bloom texture;
- the sidecar's grade equals the capture's CombineLUTs exactly;
- our composite on the game's own scene and effect is 1.7-1.9x the game's effect gain without the vignette, 0.94-0.99x
  with it.

`--ot2port-hdr-vignette V` (0 < V <= 1, default 1) puts it in the sidecar's grade, `(hdr * V + bk)`. That scales the
effect's light and its bloom, as the game blooms before its vignette; the backdrop is not scaled. `ot2measure.py game`
measures V (below). Light ratios against the captures (`ot2measure.py ours`) stay before the vignette, so their target
is still 1.0. The graded twin has no vignette yet.
The sidecar has one vignette for the whole effect, while the game darkens each layer at its own place on the screen: skill
K's chant stands at 0.95 and its stars at 0.29 under a 0.697 sidecar. `--ot2port-layer-vignette EMITTER=V`
(2026-12-16, repeatable, `EMITTER#i` as in `--layer-light`) gives a layer its own: V over the sidecar's vignette goes into
its `--layer-light` factor, and the builder prints it. The graded twin has no vignette, so there the factor is V itself:
give every layer of a twin one, or none. `ot2measure.py game` lists the layers more than 0.05 off the sidecar's. Compare
such a build with `ot2measure.py ours --layer-vignette GROUP=F` (F the printed factor), or the layer reads F instead of
1.0.
`--ot2port-clock-phase LAYER@SECONDS` (2026-12-16) scrolls a layer's pattern by one fixed phase that every particle and
every cast shares; `LAYER` or `LAYER=PERIOD` draws a random phase per particle. A phase drawn once per cast, as the
game has it, is not possible: an Effekseer instance draws its randoms alone, and the only value a whole play can share
is its dynamic input, which RPG Reactor does not set.
`--ot2port-hdr-gain K` (> 0, default 1, 2026-11-23) multiplies that light by K more, `(hdr * V * K + bk)`, noted in the
sidecar's `note`. It carries an exposure fitted by eye, not a measure: skill J's night x8, fitted to the user's night
footage on 1387 with no vignette (ot2-toolfix-20261112), is `--ot2port-hdr-gain 14.625` beside the measured vignette 0.547.
The default fallback is the build name without `-hdr`, or `<name>-ldr` when no suffix was present; edit the sidecar
when naming the installed pair differently. `effectjob` accepts `"hdr": true` at manifest, system, or build level for
`"builder": "cascade-port"`; the checker verifies the sidecar and absence of per-material grades. Combining requires
every subsystem to be HDR with the same grade/bloom; the combined fallback defaults to `<combined name without -hdr>-ldr`.
`"hdr_companion": true` (any scope; HDR variants only) adds `--hdr-companion <build>-companion` to every build: the
layers that only darken (§ Building a Cascade effect) draw in an ordinary companion. It works for `"builder":
"cascade-ts"` too (since 2026-12-08): the TS kit's sidecar then names the companion, and the HDR variant's `args` give
`--companion-occlusion` (translucent layers drawn black at their opacity) and `--companion-occludes` when wanted. The runner combines the builds'
companions under the same hosts as the HDR effect into `<combined name without -hdr>-companion`, names it in the final
sidecar, and lints and hlslchecks it (`COMPANION PASS` line). Install the twin, then the companion with
`--no-animation`, then the HDR effect, all in one folder.

Generated bloom twins/cards and sprite halo padding are omitted, as are refraction nodes/twins. Each omission is
reported as `HDR: left out (...)` in `.port.txt` and counted separately in `PORT SUMMARY`. Actual emitters with
names such as `01_Core_glow`, `glowSub` and `Glow` are retained. Task-local post-processing scripts that add stand-ins
must omit them too. Unported/default-material layers remain approximations and are identified by the port report.

BD2 effects build HDR with `build_effekseer.py --bd2-hdr` (name the build `<effect>-hdr`): every BD2
layer writes its light without the per-layer tonemap (additive c x a at opacity 1, translucent c at opacity a; the
backdrop-aware `_neg`/`_hi` twins are left out, the mixed-sign additive Add/Sub split stays) and the build writes
`<name>.hdr.json` beside its spec (`bd2.hdr_sidecar`): the grade is the same BD2 tonemap fit as the graded twin, over
the twin's backdrop V (tmOut = (T(V + hdr) - T(V)) / (1 - T(V)), so the overlay's screen blend over a scene shown at
T(V) gives T(V + hdr)); the bloom is read from a capture's post passes (`bd2.BLOOM`: threshold -0.4,
tints = UE's defaults / 6, the six combining blur passes' weights, the tonemapper's bloom factor 1; kernel sizes from BD2's own blur passes,
the three wide ones 0.77x TS's). `--bd2-hdr-fallback` names the twin (default the name without `-hdr`), `--bd2-hdr-radius` sets radiusScale
(BD2's battle camera, 17.1 deg at 23.6 m for one spell: 712 cm of view against RPG Reactor's 399 cm, 1.784) and
`--bd2-hdr-bloom` the intensity, the capture's tonemapper cb0[39].x, set per spell.
A spell that animates it (2.0 -> 1.31 -> 0.12) takes `--bd2-hdr-bloom-keys "frame:factor,..."`, each capture's
cb0[39].x at its effect time x 60 on the build's clock: the sidecar's `bloom.intensityKeys` (runtime 20261031.2+, straight
lines between keys, held outside them; `intensity` stays for older runtimes). `tools/install` refuses keys on a project
whose `js/reactor_main.js` revision is older, since that runtime ignores them.
Lit (deferred) BD2 layers draw only their own emissive in HDR builds, linear and Add, from an unlit material (the overlay adds
light and cannot draw an opaque body: one effect's rocks keep their molten veins, their dark rock is the graded twin's).
The work folder needs `bd2-tonemap.json`.

**Two screen steps stand between the game's light and what the player sees (2026-12-19).** Give them to the HDR build and
to its graded twin alike (`bd2measure.py game` suggests both; preflight refuses an HDR BD2 manifest without them, and the
builder warns):
- `--bd2-vignette V`: the tonemap pass multiplies the light, bloom included, by UE's vignette, 0.2-0.6 where effects play; a
  battle in RPG Reactor has none. The sidecar's grade takes `hdr * V` (after the overlay's bloom, never on the backdrop); the
  twin's materials take it before their tonemap. `--bd2-layer-vignette NAME=V` (or `NAME#i=V`) gives a layer its own where it
  stands elsewhere on the game's screen: V in the twin, V over `--bd2-vignette` in the HDR layer's material.
- `--bd2-display-gamma 2.2`: the screen shows a capture's stored picture ^2.2 (one capture against the video of the same
  frozen frame: 64 > 12, 128 > 54, 192 > 134, 224 > 189), as OT2's does. The power follows the tonemap in the grade and in
  every twin material, and the backdrop's V is solved again so that it still shows at 0.12 (0.0352 -> 0.1507).

**The vignette by place: `--bd2-vignette-map X,Y[,K]` (2026-12-19).** One factor per layer is wrong along a tall layer: up
Skill F2's shafts the game's vignette runs from 0.42 to 0.92, and one factor drew their lower half at half the game's light.
With the map each layer's material takes the game's own curve at every drawn point (`bd2.MapLight`): its offset from the
effect's origin through RPG Reactor's lens, put on the game's screen. X,Y is the origin in pixels of the game's 1280 x 720
screen (`bd2measure.py game` suggests it; the ground under the component, which `--root-y` lifts). K is the game's pixels
per pixel of ours: 1 at the measured install scale, 1/s for an animation played at s times it.
- Give it to both builds, beside `--bd2-vignette` (still the sidecar's, after the bloom; the HDR layers take the curve over
  it). A layer with its own `--bd2-layer-vignette` keeps that one: tiny sparkles fitted on screen.
- Preflight refuses a build without the map, with an origin more than 15 px off, or with a K that does not answer the
  install scale, when its measure suggests one (`measure_overrides.--bd2-vignette-map` to keep it; measures from before
  2026-12-19 suggest none, so rerun `game` for a new round).
- Compare light with `bd2measure.py ours --vignette-map V` (V the build's `--bd2-vignette`): each group of the game's light
  takes its own vignette at that capture.
- Limits: the curve is the intensity 1.25's (`game` says when a capture holds another), and the origin stands still. Where
  the camera moves during the skill `game` prints `THE ORIGIN MOVES`; take the origin of the moment with most light. It
  knows the battle's screen animations, not an effect anchored in a 3D scene.
- Checked in battle: Skill F2 built with and without it, the origin at a capture's place, HDR light buffer: map / plain
  is `ot2measure.vignette` at every lit pixel within 0.2 % (out/edits/bd2-shadeheight-20261219).

**Layers that end at the ground: `--bd2-floor-fade NAME` (2026-12-19).** The game ends a beam or a bolt where the ground
stands in front of it; Effekseer draws over a flat backdrop, so ours ran on below the floor (skill E's red rays gave 2.01x the
game's red light, 1.01x once ended there). Name each beam, bolt and streak that reaches the ground (`NAME#i` for one of several
with that name); portals, glyphs and glows stay whole (the user's rule). The notes name every layer whose shader fades at the
scene's depth (`scene-depth fade modifier not converted`); nothing is ended unless it is named.
- The ground is the plane through the build's origin, tilted by `--view-pitch`. `--root-y` lifts the component above it, so a
  negative one is refused. Install it with Align Bottom (`install.align_bottom` true; effectjob warns without it): on the
  default anchor the origin, and so the cut, is at the target's middle.
- A point h above the ground is h / sin(pitch) in front of it along the view, the depth the shader divides by FadeDistance:
  the fade is clamp(h / (FadeDistance x units per cm x animation scale x sin(pitch)), 0, 1), FadeDistance each layer's own
  material value. Where it is 0 (1e-5 in the buffer), or the shader has no such fade, the game's depth test is drawn as a
  10 cm step.
- The fade goes where the shader has it, inside its clamp, not outside the finished opacity: in 95 of the 249 layers of the
  installed rounds' sources the opacity can pass 1 before that clamp, and such a layer is full before the fade is. It
  comes before the tonemap and reaches every twin material. A distortion layer's refraction is not ended.
- `--bd2-install-scale N`, the animation scale in percent, is needed: heights are in the installed size. effectjob passes
  `install.scale`. Installed at another scale the cut stays in place and only the fade's length is off.
- Put the depth squash on with `tools/effectjob/perspective.py`, which takes the `gndH` line through it. effectjob refuses
  `install.depth_scale` beside this option: that squash leaves the materials as they are.
- A named layer the option cannot reach (a lit body, a layer not built) is a WARNING, which `check_build.py` fails.

Left out, the steps are off and a build is what it was. Every BD2 HDR round before that day lacks them: light ratios stay before
both, so Skill F2's build-up read 95 % of the game's light and showed three times too bright. Compare a BD2 round with its
footage on screen, at equal height above the ground, before calling it right. Tiny sparkles need a look of their own: the
game's pinpoints clip at its 3328 pixels, so equal total light in larger dots shows too bright (out/edits/bd2-skillf-light-20261219).

TS effects build HDR pairs through the TS kit with `--tsport-hdr 1` (effectjob `"hdr": true` with `"hdr_radius"` for `"builder": "cascade-ts"`). TS's bloom comes from the captures,
not from a fit: the same UE 4.27 setup and six blur pairs as OT2, threshold -0.6, tonemap bloom scale 6. On identical
light, the overlay mirror gives 1.03-1.16x the game's bloom energy.

OT0 effects build HDR pairs with `tools/niagara/build_niagara.py --niagara-hdr` (build the graded twin
from the same arguments without it). Ported layers write the game's light x `--niagara-hdr-light K` (default 1) with no
tonemap: translucent light / alpha at opacity alpha (Blend), additive light (Add). `--overlap` is not applied, and a
`--layer-exposure` becomes its ratio to `--exposure`. Baked layers write light / peak, drawn x peak with
`RendererCommonValues/EmissiveScaling`; the notes give the peak and the share of light that rounds to 0 in 8 bits.
`--bloom` stand-ins, bloom halos and refraction are left out. A boost start's `--stage-light boostN-flash` is drawn as
light whose grade is the twin's flash (per screen row, Newton on the grade; the fade per colour channel, exact at the
bottom row; the top of the screen within ~0.05 during the fade); screen-blended by the overlay rather than added. The
other `--stage-light` kinds (scene dim, ground glow), `--boost-light`, `--post-process` and another Niagara game's sources stop the build
(not converted yet). A bake that bypasses the HDR save is counted `NOT CONVERTED` in the `HDR
SUMMARY` line. `<out-dir>/<name>.hdr.json` holds the ported layers' display transform at `--exposure` (efkmat_ot0.tm_code)
and OT0's bloom, `--niagara-hdr-radius R` as radiusScale and the fallback (the name without `-hdr`, or
`--niagara-hdr-fallback`). OT0's bloom (UE 5.4) is decoded from four captures of one effect, one setting:
threshold 0, eye adaptation 1, OT2's six sizes, UE's default tints x 0.5, no tonemap bloom scale. On identical light the
overlay mirror gives 1.02-1.05x the game's bloom energy; lens flares (0.7-1.8 %) are left out. Pilot pair in ASSEMBLER
TEST PROJECT: 969 twin / 970 HDR (light x0.42 measured against the captures, radiusScale 1.79 measured) / 971 (light x1,
comparison). effectjob has no `"hdr"` for the Niagara builder yet.

**OT0 sets bloom per scene**, so the blue flame's setting is only the default. Decode the bloom of the battle the effect
plays in from that battle's captures and pass it with `--niagara-hdr-bloom`:

```bash
python tools/niagara/ot0_bloom.py --store "<capture folder>/rdcdigest" --out out/edits/<task>/bloom.json
```

It reads the digest only (no replay): the setup pass's threshold and the six Gaussian passes' filter weights, as above.
It exits 1 when the store's captures disagree (pick the battle's with `--capture`). The `HDR SUMMARY` line names the
bloom file, or says the default was used.

**The game's tonemap vignette and scene tint go in the sidecar grade.** UE 5.4's tonemap multiplies the scene and its
bloom by the vignette mask, and the scene light by the battle's SceneColorTint; the overlay has neither. With
`--niagara-hdr`, `--niagara-hdr-vignette V` (0 < V <= 1, default 1: none) makes the sidecar's grade take the effect's
light with its bloom x V, after the bloom as in the game. `--niagara-hdr-tint R,G,B` (linear, each in (0, 1]) takes it
x the tint, and the bloom with it: the game leaves its bloom untinted, but the overlay grades light and bloom summed, so
a halo where bloom outweighs the light is up to 1 - tint off. Neither touches the backdrop or the graded twin, and the
`.efkefc` is the same with or without them: only the sidecar changes (`vignette`, `tint`, `note`). OT0 measures V per
effect, light-weighted over its own draws (an effect reaches the screen at 0.68-0.90 of its light), and the tint per
battle: (1, 0.957, 0.85) in one battle map, (1, 0.968, 0.786) in another, neutral elsewhere
(`out/edits/ot0-step1-20261206/REPORT.md` §4-5). Both need `--niagara-hdr`; UE56-game takes its vignette and ColorScale0
from `--ue56-display` instead. First round on them: `out/edits/ot0-hdrvig-20261208` (four sidecars).

**OT0 grades per scene too: give the sidecar the battle's own grade.** The tonemap reads a 32^3 grading LUT that holds
the level's colour correction; the neutral UE 5.4 transform the sidecar uses without it is RMS 0.113 of display off
one battle's LUT, with less contrast and warm light paler (light (1, 0.25, 0.01) x 2 shows blue 0.105 where
the game shows 0). Fit it from that battle's captures and pass it with `--niagara-hdr-grade`:

```bash
python tools/niagara/ot0_lut.py --store "<capture folder>/rdcdigest" --out out/edits/<task>/grade.json
```

It decodes the LUT the tonemap draw reads (digest only), fits UE's film curve and a global colour correction to it
(that battle: RMS 0.005; slope 0.87, toe 0.55, shoulder 0.28, white clip 1.06, saturation 1.10, contrast 1.18, gain 0.73),
refuses a fit worse than RMS 0.01 (exit 3, `LUT FIT POOR`) and captures whose LUTs differ, and `tm_code` writes it into
the sidecar grade (`HDR SUMMARY` names the file). The twin keeps its ordinary grade (`out/edits/hdrgrade-20261212`).

Coverage is implemented as an optional composite `display(hdr) + scene * (1 - alpha)`, but **screen blending is the
default**. In the shipped RPGReactor runtime, an additive fixture used
`blendFuncSeparate(SRC_ALPHA, ONE, ONE, ONE)` and wrote alpha 1 despite having no occluding coverage; translucent
alpha also uses an additive destination term. Thus target alpha is not a reliable coverage union. The debug fixture
readback confirms alpha 1; enabling `coverage` can darken the scene incorrectly. Correct mixed-blend coverage would
need a separate coverage render with controlled alpha blend states, which is not implemented.

Resize disposes and recreates targets/programs lazily on the next HDR draw; context restoration invalidates them too.
The engine stops active effects when its WebGL context is lost. An unavailable/lost context cannot display either
twin; subsequent plays select fallback until a usable target exists. In-scene 3D effects are outside this overlay path.
A future refraction twin can contain only refracting nodes and play as a separate ordinary animation with matched
transform, speed, start delay and lifetime, before the HDR group. It cannot be obtained by filtering nodes during an
Effekseer draw; no automatic refraction-twin authoring/playback is included.

Tests: `python tools/cascade/test_ot2port.py --work <folder>` and
`python tools/ingame/test_hdr_overlay.py --work <fresh folder> --project <project> --port <own port>`.
The test plays the project's built-in overlay (`js/reactor_hdr_overlay.js`, runtime 20261025.1+; an empty override of that
file is the vanilla baseline) and appends `plugins/ReactorHdrOverlay.js` only to a project without it: appended to a
built-in project it replaced the engine's object, and every animation died in `Sprite_Animation.setup` (fixed
2026-11-15). The fixture, fallback and resize jobs play on the overlay path (`overlay` job flag), which their checks
read; `hdr-scene` plays the fixture in-scene. It uses a small HDR fixture, a fixed in-memory scene canvas/target,
random seed and identical non-MSAA WebGL1 contexts, and `tools/ingame/compare.js --threshold 0` to check vanilla
animation pixels, and ends with a `RESULT: N passed, M failed` line. It writes no project files.
`node tools/ingame/test_hdr_overlay_unit.js` covers loader/cache/fail-closed control flow.
`tools/ingame/run.js --headed` runs measurements in a visible Chrome app window; keep it visible and foreground.
Debug-only `REACTOR_HDR.probeScale`/`probeFrame` records quantized HDR lower bounds through an RGBA8 staging target;
`measureGpu` records synchronized post-pass wall times. Those readbacks/finishes are excluded from ordinary playback.

## Battle effect preload plugin

`plugins/ReactorEffectPreload.js` is an RPGReactor plugin. When a battle scene
is created it loads the Effekseer effects that battle can play: the party's
attacks, skills and battle items, the troop enemies' actions, Show Animation
commands in the troop's events, and any IDs listed in `extraIds`. The engine's
`Scene_Base.isReady` already waits for every cached effect, so the battle starts
after they load (behind the transition) instead of the first cast freezing.
`maxWaitMs` (default 3000) caps the wait. Effects stay cached until the next map
transfer clears them.

Since RPG Reactor runtime 20261027.3 a screen animation plays inside PIXI's scene, in
the in-scene layer's own Effekseer context (`Sprite_Animation.SceneLayer`), and its
cast never reads `EffectManager._cache`. The plugin then loads through
`SceneLayer.preload` (what the engine's own `EffectManager.preload` does), and those
effects stay loaded for the session. Before 2026-10-28 the plugin still loaded into
the overlay context, so on that runtime it preloaded nothing a cast used (the first
cast froze as without it, and `run.js --preload-id` failed). The overlay path is
unchanged for older runtimes and for `Graphics.effekseerInScene = false`. The engine
itself now also loads a map's effects with the map (`EffectManager.preloadWithMap`);
the plugin still covers what that list leaves out (battle items, the troop's battle
event commands, skills past the twelfth an actor or enemy has, `extraIds`).
Measured 2026-10-28 with `--preload-id` in ASSEMBLER TEST PROJECT: anims 3 and 998
were loaded before the cast on both paths, freeze 6 ms (998 uncovered: load ~600 ms).

**HDR effects.** An HDR animation names only its `-hdr` effect; the engine reads the sidecar when the cast starts
and only then loads the companion it names (§ HDR effect overlay), so a preloaded HDR effect with a companion that has
file materials still stopped the game for the companion's load. Since 2026-11-11 the plugin asks the engine's sidecar
cache (`ReactorHdrOverlay.request`, the built-in overlay of 0.99.2+) for every effect it preloads and loads the
companion and the fallback twin with it (`hdrCompanions`, `hdrTwins`, both on by default; `last.hdr` lists them). A
project copy from before that date does not: copy the plugin again. Measured on Ruin r8 black-and-white HDR (1356,
companion Ruin-r8bw-body), three runs each with `--preload-id`: before, one 825-866 ms main-thread stall in every run;
after, none (longest task 66 ms), and the battle became ready after ~2.04 s instead of ~0.6 s (companion and twin
compile their materials behind the transition; `hdrTwins` off saves the twin's share on machines that always run HDR).
`run.js`'s `freeze` figure missed that stall in half the old runs: the companion's load sometimes lands a few frames
after the effect has started, where only `longTasksMs` and `frameMs.max` show it, so read those for an HDR effect.
With Git Bash, pass `--override /js/plugins/...=file` under `MSYS_NO_PATHCONV=1`, or the leading `/` is rewritten into
a Windows path (`run.js` then stops with exit 2).

Install: copy it into a project's `js/plugins/` and add an entry to `$plugins` in
`js/reactor_plugins.js` (`"name": "ReactorEffectPreload", "status": true`, plus
parameters as strings). ASSEMBLER TEST PROJECT has it since 2026-10-03.

Measured in ASSEMBLER TEST PROJECT with `tools/ingame`, party attack set to
Extinction Event (319), three runs each: first cast froze 127-140 ms without the
plugin and 6 ms with it. The battle became ready about 165-195 ms after the scene
was created. A battle that does not use the effect is unaffected.

The Effekseer web runtime treats any HTTP response as a loaded file
(`_loadBinFile` only calls `onerror` on a network error), so a missing `.efkefc`
served over HTTP never fails and never finishes loading. The plugin checks each
file before loading it and skips missing ones, so they cannot hold the battle.
Not covered: effects drawn inside a 3D battle room load through
`Reactor3D.GpuEffects` and are not preloaded.

## Why the version pin is `170e` and not `1807`

RPGReactor ships **Effekseer 1.70e** (`js/plugins/EffekseerForRPGMakerMZ_Ex.js`
declares `v1.70e`), which reads effect binaries up to version **1710**.

Building against tag `1807` was tried first and produced files stamped `SKFE`
**1810** — unloadable by the shipped runtime. The generator was repinned to
`170e` rather than upgrading the runtime.

If the runtime is ever moved to 1.8x, a repin is **not** sufficient — see
"1.8x gotcha" below.

## Verification performed

The write path is confirmed four independent ways:

1. `efkefc_dump.py` decodes the output; the decoded tree consumes the
   decompressed EDIT buffer with zero leftover bytes.
2. Effekseer's own `Core.LoadFrom()` reads the file back with every value
   intact (name, life, generation time, max generation, renderer type).
3. Two effects differing only in life (60→90) and generation time (2.0→5.5)
   differ in the compiled `BIN_` chunk by exactly 4 bytes — 3 for Life's
   center/max/min, 1 for the float. The runtime binary really is derived from
   the node tree, not a stub.
4. RPGReactor's own `editor/src/forge/EffekseerGenerator/format/efk_format.js`
   parses the output and reports the correct `Root → Sprite` tree.
5. **It renders.** `sprite` output played under the project's own 1.70e WebGL
   runtime in `tools/render-harness/`, side by side with stock
   `HitPhysical.efkefc`: 40 additive billboard sprites, texture resolved from
   `Texture/Particle100.png`, PVA motion and fade-out all correct. Measured by
   lit-pixel count, not by eye.
6. **The node model holds up across the whole stock corpus.** All 405 stock
   effects load, re-save and re-load through EffekseerCore 170e without a single
   failure or exception, and all 405 emit binary version 1710.

## Findings that correct the original handoff

**`EffekseerCore` at `170e` is not an SDK-style net9.0 project.** That was true
of the 1.8x line only. At `170e` upstream ships a legacy .NET Framework 4.5
csproj with `packages.config`, plus an `EffekseerCore.Std.csproj` targeting the
out-of-support `netcoreapp3.1`. `src/EffekseerCore170e/` exists so the clone can
stay untouched while still building on a modern SDK, using the same
`SCRIPT_ENABLED;DOTNET_STARNDARD` defines as the `.Std` variant.

**Default-value omission is real and proven, not just plausible.**
`RendererValues`' constructor sets `Type = Sprite`
(`Data/RendererValues.cs:280`), and `Data/IO.cs:734` returns null for any enum
equal to its default. So a node with no `<DrawingValues><Type>` element **is** a
sprite renderer. Our own output reproduces the omission. This closes the open
question raised by the `Glitter` node in the reference sample.

**1.8x gotcha (does not apply at `170e`, but will bite on any retarget).** On
1.8x, `CommonValues.GenerationTime`, `GenerationTimeOffset` and the
`RemoveWhen*` booleans are annotated `[IO(Import = true, Export = false)]` —
load-only shims. Writing them succeeds in memory and is silently discarded on
save. The live fields moved to `CommonValues.Generation.*` and
`CommonValues.Removal.*`. At `170e` the flat names are correct and exported.

**Locale hazard.** This machine is `it-IT`, whose decimal separator is `,`.
`Core`'s static constructor patches `CurrentCulture`, but only for whichever
thread first touches `Core`. `Program.cs` pins invariant culture process-wide so
no float can serialize as `1,5` into the EDIT chunk's XML.

**`Effekseer.Utils.Logger.LogPath` must be set.** It is a bare static that only
the GUI ever assigns. Left null, every internal `Logger.Write()` throws, gets
swallowed, and dumps a stack trace to stdout.

## What the corpus audit showed

Run against the 405 stock effects (copied out of the project — the audit writes
only a temporary file beside each effect and deletes it). The renderer census
below is wider, and comes from the catalogue rather than the audit; everything
after it is stock-only.

**Renderer usage.** Measured by the 2026-09-12 catalogue over its 47 corpora — 1,819
effects, 1,817 of them loadable, 43,741 nodes (the 2026-09-29 rebuild adds
`premium-44` and the restored 1.7 originals: 1,852 effects, 1,851 loadable,
44,086 nodes; the tables below are not re-measured). "Drawing" excludes nodes with
`IsRendered` off, which the runtime never draws.

| Renderer | Nodes | Drawing nodes | Effects | Corpora |
|---|---|---|---|---|
| Sprite | 27678 | 21541 | 1792 | 47 |
| None (organisational nodes) | 8503 | – | 1498 | 45 |
| Ring | 4001 | 3733 | 930 | 45 |
| Model | 1859 | 1763 | 414 | 40 |
| Track | 1436 | 1366 | 479 | 38 |
| Ribbon | 264 | 244 | 90 | 26 |

This contradicts the agreed v1 scope of Sprite + Ribbon + Ring + Model. Ribbon
appears in 90 effects; Track, which the scope omits, appears in 479. The stock
corpus alone put that gap at 9 against 108, so widening the sample softened the
ratio without changing the answer: Sprite + Ring + Track + Model is the right
list. Worth settling before the schema is designed.

Two materials are too rare to design around: **Lighting** is on 2 drawing nodes
and **BackDistortion** on 21, against 27,491 Default and 1,133 File.

**Two effects will not load**, both saved by Effekseer Tool 1.80.2 and refused by
170e's version gate — `astrology-effekseer-1-0-4/Starflare` and
`evfx-spellblade-mz-demo/effects/heavencloud ultima blade light hilt needs work`.
The shipped runtime cannot play them either.

**Three resource references do not resolve**, so their two effects cannot be part
sources: stock `MGC_W2_MakeTornadoFromHere` wants two textures under
`../[AFTER EFFECTS PARTS]/`, and `sc-technlogy/Laser03` wants
`../../Texture/EasySTAR/Horizontal_01.png`.

**Parts that stand alone are the minority.** Of 28,647 drawing nodes, 3,227 can
be lifted on their own; 25,420 need their ancestor chain carried across. Chains
run 1 to 17 links, most often 2 or 3. Every Track node is ancestor-dependent —
1,366 of 1,366 — and Ribbon has one standalone node out of 244, so neither
renderer can ever be grafted as a bare node.

Loose parts are almost all Sprite (2,440) and Ring (692); Model contributes 94
and Ribbon 1.

**Source binary versions in the corpus:** 72 files at version 15 (Effekseer
1.4x), 98 at 1500, 198 at 1610, 37 at 1710. Everything re-saves as 1710.

**Re-saving an existing effect is not byte-preserving.** Of the 37 files already
at 1710, only 3 come back textually identical. The differences are:

- the `ToolVersion` stamp being rewritten (e.g. `1.70b` → `1.70e`),
- element reordering — `Name` moves after `CommonValues`, for instance,
- schema migration for anything below 1710 (`<Sprite><ColorAll_Fixed>` becomes
  `<ColorAll><Fixed>`, and so on), applied by `ProjectVersionUpdator`,
- small float text changes (`0.1` → `0.10000001`, `3.8` → `3.8000002`), coming
  out of arithmetic in the migration path.

None of this is data loss, but it does mean the generator should be treated as a
tool for **authoring new effects**, not as a lossless editor for existing ones.
Do not build a workflow that round-trips hand-made effects through it.

**Idempotence: 438 of 439 files are stable.** Resaving each effect in one
process, resaving that output in a second process, and comparing hashes, every
file settles after a single pass except one.

`EVFXShoot/EVFX04_06_ConvergingArrow.efkefc` never settles. It cycles with
period 4 — the fifth resave is byte-identical to the first. The writer itself is
deterministic (the same input always produces the same output), so this is the
load/save transform rotating FCurve Bezier handle values between keys: handle X
coordinates alternate between their real values (69.16663, 88.83307, 89.75) and
degenerate ones equal to the key's own frame (80, 100).

Consequences: it does not affect newly authored effects, since the generator
writes curves from scratch. But do not build a workflow that repeatedly resaves
existing effects, and when the mapper emits FCurves, sort keys by frame and keep
each handle inside its neighbouring keys' frames.

**A caution about in-process state.** Comparing in-memory trees across a
load → save → load cycle inside one process does not work: EffekseerCore carries
static state that survives `Core.New()`, and the second load can yield a subtly
different tree even when the file on disk is correct. The audit therefore
compares decoded EDIT chunks read off disk via `Effekseer.IO.EfkEfc.Load`, never
two in-process trees. Anything built on top of EffekseerCore should assume one
effect per process.

## Prior art already in the repo

`editor/src/forge/EffekseerGenerator/` in the RPGReactor source contains an
in-house `.efkefc` reader/writer — `efk_format.js` (reads 15/1500/1610/1710,
writes 1500), `efk_builder.js` (defaults anchored in the 120 stock MZ effects),
`efk_model.js`, `efk_symbols.js`, and ~18 recipe modules. It overlaps a
significant part of what the C# path would otherwise rebuild, and is worth
reading before designing the intermediate schema.

## Next

1. Revisit the v1 renderer scope against the usage census above.
2. Mine `efk_builder.js` for its field defaults. They are anchored in the stock
   effects, which is exactly the knowledge the C# mapper would otherwise have to
   rediscover by trial and error.
3. Design the intermediate JSON schema, grounded in `170e` property names.
4. Build the JSON-driven mapper.
5. Niagara exporter — blocked, no Unreal Editor available yet, so the
   `NiagaraSystemConversionContext` accessors remain unverified. It can be
   unblocked by hand-authoring the intermediate JSON for a few effects and
   building the mapper against that, leaving the exporter as a replaceable front
   end.

## Model renderer note

Effekseer's **Tool** imports FBX, but the **runtime** loads `.efkmodel`. A
Niagara mesh therefore needs converting to `.efkmodel`, not to FBX:
`tools/meshimport` does that from GLB (next section; v3 single-frame). The
format is also documented byte-exact in RPGReactor's
`editor/src/forge/EffekseerGenerator/format/efk_model.js` (v3 single-frame and
v5 multi-frame), verified there against the stock models. Multi-frame (v5)
models play one frame per update from each particle's birth, looping, with no
blending (`Model.cpp`, `EffectNodeModel.cpp`); `meshimport --bake` for them is
not built yet.

## Importing a mesh

`tools/meshimport/meshimport.py` converts a GLB triangle mesh with UVs into a
v3 single-frame `.efkmodel`, an optional overlay model, RGB PNG maps,
and a native lit 1710 `.efkmat`. It needs system Python and Pillow only:

```bash
python tools/meshimport/meshimport.py rock.glb --out out/edits/my-rock --name Rock --color rock-color.png --normal rock-normal.png --overlay-uv spherical
```

Output is `Model/<name>.efkmodel`, optional `Model/<name>-overlay.efkmodel`,
`Materials/<name>.efkmat`, `Texture/<name>-*.png`, and `<name>.import.json`.
The report includes bounds, fit, weld counts, degenerate UV triangles, map
sources, normal-green inversion, and strict saved-model/map read-back.
These materials have no editable Material Editor graph.

Welding is on by default: stored-identical position, normal, UV and supplied
tangent attributes merge in first-occurrence order (the small meteor GLB stores
every triangle with its own three vertices: 29,925 become 5,555, same shape).
Missing tangents are generated after welding, so they average across
neighbouring triangles; `--no-weld` keeps the duplicates and is only for
reproducing models built that way (per-triangle tangents can show facets).
`--overlay-uv spherical` writes `<name>-overlay.efkmodel` with spherical UVs,
which suit generic overlay textures on an unwrapped rock (small meteor);
`--overlay-uv source` keeps the source UVs from before atlasing (big meteor).
Tangents use Gram–Schmidt and handedness; supplied normals
and tangents are retained as normalized bases. Missing normals are generated
and declared. Animated GLBs, morph targets, and non-identity transforms on a
mesh node or its scene ancestors are refused. A nonanimated skin reads the
mesh-space bind positions; joint transforms are metadata, not applied motion.
`--bake` (animated models baked to multi-frame v5) is not implemented yet and
refuses. Height/displacement, FBX, and OBJ are outside scope.

**FModel's byte normals lose their bias on import (since 2026-12-05).** UE 4.20+ stores a mesh normal and tangent as
signed bytes s (the GPU reads s/127, so a source 0 is 0.000); FModel (CUE4Parse) flips the sign bit and reads
(s + 128)/127.5 - 1 = s/127.5 + 1/255, then renormalizes. Every component of every export carries +1/255: a source 0
reads 0.0039-0.0040, and UE's BasicShapes cube reads its +1 tangent as 1.000 and its -1 as -0.992. Effekseer turns a
model particle's normal by the plain model matrix (`EffekseerMaterialCompiler/GLSLGenerator/ShaderGenerator.cpp`,
`normalize(mat3(ModelMatrix) * a_Normal)`), so a stretched mesh multiplies the 0.0039 by its axis ratio: BD2 skill F's
pillar (S_cylinder_14 at 0.07 x 9.6 x 0.07) tilted its normals about 28 deg and its fresnel drew at about 0.3 of the game
(out/edits/bd2-skillf-20261205). meshimport now takes 1/255 off every provided normal and tangent component of a
primitive that shows the byte signature (at least one component near 0, and every component within 0.011 of 0 on the
0.0036-0.0043 band: an exact 0 or a value between byte steps is a float mesh, left as it is), renormalizes, and sets
the tangent sign to +-1. Over the 1247 exported GLBs of BD2, OT2, OT0, TS, UE56-game and UE54-game, 1246 primitives show the
signature and 11 cannot be told (no component near 0; left as they are). After the correction every near-zero component
lands exactly on 0, 1/127 or 2/127. The largest turn at unit scale is 0.39 deg. The import record's sections say
`normal_byte_bias` per primitive. `--keep-normal-bias` writes the old model, float for float. Builds read models
imported earlier (manifest `inputs.meshes`), so an installed effect picks up the fix only when its meshes are imported
again (out/edits/meshimport-normalbias-20261205 lists which installs tilt by how much).

`--diameter` defaults to 2, measured on the longest dimension. `--scale S` multiplies source units by S instead (a GLB in metres at 0.025 units per cm is `--scale 2.5`), and `--keep-origin` keeps the source pivot instead of centring on the bounds: a game mesh that grows from its base (a twist column) must keep it. `--uv2-centre CM_PER_UNIT` (40 at `--scale 2.5`) writes an Effekseer 1.8 model (version 6; the 1.70 runtime reads up to 5) whose UV2 holds each vertex's offset from the origin in Unreal cm, as (|x|, |(y, z)|) in Unreal axes: a material then measures the distance to the particle's centre from it and the particle's size, which Effekseer gives no model's pixel stage. The builder's pre-rotation and bent-normal copies take these models too and recompute UV2 after turning them. Select body
materials with `--fit-sections A,B` to exclude fragments from the fit.
`--lod low.glb` uses that geometry with the main GLB's center and scale.
`--rotate-x`, `--rotate-y`, and `--rotate-z` take degrees, applied in that
order to positions and the complete normal/binormal/tangent basis, rounding
the input to float32 before each rotation.

Maps are explicit: `--color`, `--normal`, `--emission`, `--roughness`,
`--metallic`, and `--ao`. Paths are relative to optional `--maps <folder>`;
templates such as `--color "{material}_C.png"` resolve once per material.
Two to four materials use a 2×2 atlas with replicated borders; tile order
defaults to first primitive occurrence, or specify every material using
`--material-order A,B,C,D`. `--size` defaults to 2048; atlases require a
multiple of 1024 so the prescribed gutter is an integer number of pixels.
Tiles resize directly from source maps. Surface packs roughness/metallic/AO
in R/G/B; missing roles use declared constants (1/0/1) and are not read by
the shader. No missing map files are fabricated. 16-bit scalar maps convert
to 8-bit by division by 257. `--flip-normal-green` explicitly inverts green.
`--dissolve-mask mask.png` adds `opacityMask = mask - (1 - vcolor.w)`.
RGB source encoding is retained when it is smaller and pixel-identical.

Use `edit` on an effect copy to set `DrawingValues/Model/Model` and
`RendererCommonValues/MaterialFile/Path`. The effect node stores its own
material texture paths: `ApplyMaterial` keeps a slot whose name the node
already has, so changing a material path alone can keep old textures, while
a slot with a new name takes the material's default path. `edit` and `dump`
cannot set or print these per-node slots yet (planned as
`RendererCommonValues/MaterialFile/Textures/<Name>`); until then give a
material the texture names it needs as its defaults. Importing a mesh does
not edit or install an effect.

## Gradient-map recolour

`tools/gradientmap/gradientmap.py` recolours an effect through a colour ramp
(an N x 1 PNG, dark end on the left): each converted node gets an unlit 1710
`.efkmat` that looks its texture's tone up on the ramp. Needs system Python and
Pillow, plus the built tool for `plan`:

```bash
python tools/gradientmap/gradientmap.py plan <effect.efkefc> --ramp ramp.png --out out/edits/<task> --catalogue out/catalogue.json
dotnet src/Niagara2Efk/bin/x64/Release/net9.0/Niagara2Efk.dll edit out/edits/<task>/<name>.edit.json <copy.efkefc>
```

`plan` dumps the effect and sorts every drawn node: **convert**, **keep** (its
active colours are black: brightest reachable channel at or below `--black`,
default 24, so black layers stay black), or **refused** (already a file
material, or an advanced render feature is on). It copies the textures and the
ramp into `--out`, writes one material per base texture and an `edit` spec, and
a `.plan.json` with the verdict and reason for each node. `--lift` looks up
`sqrt(tone)`; `--only`/`--skip` take node paths. `material` writes a single
material. Tests: `tools/gradientmap/test_gradientmap.py` (§ Testing).

The material, per pixel:

- tone = luminance(texture) x texture alpha x the node colour's brightest
  channel. Most EVFX textures are flat white shapes whose form is in alpha,
  so luminance alone would paint a node one colour. Soft edges and dim or
  fading particles take the ramp's dark end, solid bright cores its light end;
  per-particle brightness ranges survive as positions along the ramp. Node hue
  is discarded; node alpha still multiplies opacity.
- colour = ramp(tone), sampled at row 0.5 and kept inside the first and last
  texel centres. The ramp slot is a Color texture with **Clamp** (Repeat
  bleeds the light end into the dark end); the base slot is a Value texture
  (no sRGB conversion of the tone).

What the first tests showed (2026-10-03, ASSEMBLER TEST PROJECT's 1.80.3 runtime):

- **Additive overdraw turns a ramp white.** On stock FireOne1, dozens of
  stacked additive Fog sprites saturated to white with any ramp whose light end
  has all three channels; the original yellow and red never do because a
  channel is 0. Blend-mode layers showed the ramp; dimming each sprite to 35%
  barely helped. Prefer effects with few large layers, or a ramp whose light
  end has a zero channel.
- **A near-black start shrinks soft halos.** Soft glow edges have low tone, so
  a ramp whose first third is almost black turns them dark instead of glowing;
  `--lift` restores part of the glow.
- On EVFXParagon20_04_DisintegratingRing (19 nodes converted, 7 black ones
  kept, dump diff confirms) the recolour was clean, and the effect played and
  ended exactly like the original.
- **A file material drops the node's advanced render settings.** With a
  material file the renderer switches to the generated material shader
  (`EffekseerRenderer.CommonUtils.h`, `RendererShaderType::Material`), which
  never samples an alpha texture, UV distortion or blend texture, and has no
  alpha cutoff, falloff or soft particle. About 5,300 catalogued nodes use an
  alpha texture; `plan` refuses them rather than silently changing their shape.
- `edit` cannot set a node's material texture slots yet (§ Importing a mesh),
  so `plan` gives each base texture its own material whose default path names
  it. A slot name the node didn't have before takes that default.

## Inspecting source assets

`tools/assetinspect/` has two read-only inspectors for assets that arrive with
an effect (an Animator FBX, a `Texture2D` folder, a `Mesh` folder). Each takes
files and/or folders (searched recursively) and a new or empty `--out` folder,
and writes a JSON inventory plus a `REPORT.md` whose every line is computed
from the parsed files. Neither tool knows any effect by name.

```bash
python tools/assetinspect/fbx_inspect.py "<pack>/Animator" --out out/edits/<task>/fbx [--trees]
python tools/assetinspect/asset_sheet.py "<pack>" --out out/edits/<task>/assets [--view front] [--per-page 24]
```

`fbx_inspect.py` (standard library only) reports per file: SHA256, version
and record layout, object counts by record and subclass, the Model hierarchy
(parent links from OO connections, stored `Lcl` transforms, attached objects),
Geometry/Material/Texture/Video/Deformer presence, geometry control points,
polygons and layer elements, each material's stored `ShadingModel` and
`Properties70` with its connected textures, texture/video file names, and
every AnimationCurve with its curve node, channel (`d|X`), target object and
property, layer and stack, keys in ticks, seconds and frames, stored values
and interpolation. Also listed: connections naming an id that `Objects` does
not contain (either end; 0 is the scene root), Definitions counts that
disagree with `Objects`, and, across files, byte-identical files and files
with identical curves. `--trees` adds `trees/NNN-<name>.tree.json`, the full
parsed record tree (raw `R` data summarised as length and SHA256).

- Presence is `present`, `absent` (the Objects record was parsed and has no
  object of that type) or `not_inspected` (the file or the section could not be
  read). A missing `Objects`/`Connections` record or an unreadable curve makes
  the file `incomplete`, never "absent".
- Material and texture entries are the stored fields and connections only;
  nothing about shading is inferred from file, node or material names.
- Seconds use 46186158000 ticks per second and frames use GlobalSettings
  `TimeMode` (or `CustomFrameRate`), both as in the pinned ufbx
  (`external/Effekseer1803/Tool/EffekseerResourceConverter/external/ufbx/ufbx.c`).
  Without a stored TimeMode no frames are given. Interpolation decodes
  `KeyAttrFlags` run-length expanded by `KeyAttrRefCount`, constant before
  cubic before linear, as ufbx does; tangents and weights are not reported.
- Parsing checks the 22-byte magic, the endian byte and every length against
  its parent record: 13-byte record headers before version 7500, 25-byte from
  7500, null terminators, property-list lengths, nesting depth, and arrays
  that must decode (raw or zlib) to exactly count x element size bytes.
  Unknown property types or array encodings are errors, not guesses.
- Unsupported, reported as such: ASCII FBX, big-endian binary, version 6.x
  (objects keyed by name), and non-`.fbx` files given explicitly. Mesh
  deformation, skin weights, layered textures and FBX constraints are counted
  but not decoded.

`asset_sheet.py` (Pillow) handles textures (`.png .jpg .jpeg .tga .bmp .tif
.tiff .webp .dds .gif`, as far as the installed Pillow decodes them) and
`.obj` meshes; other files in folders are listed as skipped. Textures:
stored mode, size, frames, per-channel min/max/mean/standard deviation (16-bit
and float images from the stored values, palette images after RGBA
conversion, which the report states), alpha coverage and whether R, G and B
are equal in every pixel. Sheets (`textures-01.png`...) draw each texture on a
checkerboard; images thinner than 16 px are stretched nearest-neighbour for
display and labelled so. Meshes: record counts, faces by corner count, fan
triangles, line/point elements, UV and normal coverage per face (`absent`,
`all faces`, `partial`, or records present but unreferenced), bounds, UV range,
normal lengths, unreferenced vertices, faces repeating a vertex, and stored
`o`/`g`/`usemtl`/`mtllib` names (a `.mtl` is only checked for existence,
never read). Wireframes (`meshes-01.png`...) use positions only, in an
`oblique` (default), `front`, `side` or `top` orthographic view.

- OBJ indices: negative indices count back from the records read so far,
  positive ones may refer forward and are checked at the end; index 0,
  out-of-range indices, non-numeric values, faces with fewer than 3 corners and
  normals on line elements are errors with the line number. Backslash line
  continuations are joined. Curves/surfaces (`curv`, `surf`, `vp`, ...) are
  counted as unsupported statements and not drawn.
- Labels use `--font`, else the first of DejaVu Sans, Arial, Liberation Sans,
  Helvetica, Segoe UI, FreeSans that Pillow finds, else Pillow's built-in font;
  the inventory records which one was used.

Both tools never write beside the sources: `--out` must be new or empty and
must not lie inside an input folder, and every file is created exclusively
(an existing file is never replaced). Per-file names carry an index prefix,
so two inputs with the same name cannot collide. Exit status: 0 every file
inspected, 1 at least one file could not be (fully) inspected — the report is
still written and names the reason — and 2 for a usage error, no matching
input, or a refused output folder (nothing is written). Tests:
`tools/assetinspect/test_assetinspect.py` (§ Testing).

## Studying a Unity (Shuriken) effect

`tools/unity/` is the Unity front end: it reads particle prefabs (Shuriken `ParticleSystem`) from a Unity game and
writes per-prefab summaries in the inspector's units, the counterpart of `tools/niagara/niagara_summary.py`. It is
built for Studio's games (Unity game A on Unity 2020.3.48f1, Unity game B on
6000.0.64f1, per the Studio modding wiki) but knows no game: field names are Unity's own. `build_effekseer.py` builds an
Effekseer effect from the summaries (§ Building a Unity effect, at the end of this section).

```bash
# Unity game B: which blueprints use which FX prefab (stream-reads the modding template, never unpacks it)
python tools/unity/fx_reference_index.py --game "<Unity game B folder>" [--bundle-map AssetToBundle_RT.txt] \
    [--field FxPrefab --field <other FieldName>] [--query plasma] [--save-cache <work>/cache.json] --out <work>/fx.csv
# find and dump prefabs straight from the bundles (UnityPy: pip install UnityPy)
python tools/unity/unity_dump.py --bundles "<game>/Bundles" --out <work>/index          # cab_index.csv
python tools/unity/unity_dump.py "FX*" --bundles "<game>/Bundles" --out <work>/list --list
python tools/unity/unity_dump.py <bundle> --cab-index <work>/index/cab_index.csv --bundles "<game>/Bundles" \
    --out <work>/dump --container "<prefab path regex>" [--export-textures] [--export-meshes]
# summarise dumps and/or an AssetRipper export's .prefab files
python tools/unity/shuriken_summary.py <work>/dump ["<AssetRipper export>/Assets/FX"] --out <work>/summary \
    [--assets "<AssetRipper export>"]
python tools/unity/test_unity.py --work out/tests/unity
```

- `unityfx.ps1` runs those steps on Windows for `-Game RT` or `-Game WOTR` from the folder it is saved in (the five
  `.py` files beside it; nothing else from the repository is needed): Unity game B's FX index, the bundle index,
  the prefab list, and with `-Container <text>` (plus `-Bundle` for Unity game A) a dump and its summaries, all under
  `-Out` (default `D:\UnityFX-out\rt` / `\wotr`). It skips a step whose output exists, so it resumes after an
  interruption, and exits 1 when a step failed. Run it as
  `powershell -ExecutionPolicy Bypass -File unityfx.ps1 -Game RT`. Pasting the commands one by one merged lines
  more than once; the script avoids that.
- `fx_reference_index.py` (standard library) reads `Assets/ModTemplateCaches/BlueprintUnityObjectReferences.json`
  out of `Modding/WhRtModificationTemplate.tar` (or a loose copy with `--json`) and writes one CSV row per reference
  (`BlueprintName`, `BlueprintGuid`, `FieldName`, `ObjectPath`, `Guid`, `FileId`, `ScriptGuid`, `ScriptFileId`),
  sorted by blueprint, and beside it `<out>_prefabs.csv`, one row per prefab, most used first (category = the folder
  under `Prefabs/`, how many blueprints use it with examples, and `Container`, the text to give `-Container`). Unity
  game B 1.6: 1111 references (146 exact duplicate rows) name 186 prefabs. It prints every `FieldName` in the cache with its count, so other fields that hold effects
  can be found and added with `--field`. `--bundle-map` joins a community `GUID:bundle` map (tab, comma, `=` or
  space instead of the colon are accepted too) into `CandidateBundle`, with `MappingStatus` `historical-map-match`,
  `not-in-provided-map` or `no-map-provided`. Such a map was made for an older build, so a match names a candidate
  bundle, not a fact. Started from the user's `fx_reference_index.py`; all of its options and outputs are kept.
- `unity_dump.py` loads the given bundles with UnityPy. An input holding `*`, `?` or `[` is a pattern over the file
  names in its folder (`--bundles` when it names none), ignoring case: PowerShell does not expand it. Unity game B
  keeps its effects in one `FX` bundle; Unity game A has a main `FX` bundle and many FX bundles with descriptive names,
  hence `"FX*"`. `--list` loads one bundle at a time, freeing each before the next, and writes `containers.csv`
  (bundle, container path, class, serialized file, path id); it prints each bundle's entry and GameObject counts. A dump takes roots by container path (`--container`), root GameObject name (`--name`)
  or `CAB-name:pathID` (`--path-id`, any object). It writes each root's whole hierarchy and its components in
  full, the Materials and MonoScripts they use in full, and everything else they reference trimmed to its name and
  header fields (texture size and format, mesh vertex count, shader name). It never writes pixel or vertex data:
  `--export-textures`/`--export-meshes` save those as PNG/OBJ instead. An OBJ is UnityPy's export with X negated
  (positions and normals; Unity is left-handed): negate x and nx back before using a mesh in Unity coordinates (an
  emitter mesh's normals otherwise point the mirrored way; a Unity study effect's blades flew against their orbit). Its first
  line and the record's `obj_mirror: "x"` say so. Since 2026-12-06 the mesh's vertex colours follow the faces as
  `#vc r g b a` lines (0..1, one per `v` line), or one `# unity_dump vertex colours: none` line, and the record's
  `vertex_colours` says which. Unity multiplies them into the particle colour, and most Studio FX meshes fade their
  edges that way (skill N's shockwaves, hit wave and `*_AlphaEdge` discs have up to 20 of 21 vertices at alpha 0).
  An OBJ dumped before then has neither line: dump it again before building from it. References name the files inside other
  bundles (`CAB-<hash>`), not bundle file names. So `--bundles <folder>` first reads every bundle's directory from
  its header (nothing decompressed but that small block; checked against UnityPy on real bundles and on every
  header layout: blocks info after the header or at the end, LZ4/LZMA/none, 16-byte alignment from header
  version 7 or Unity 2019.4.15) into `cab_index.csv`. A dump then loads, round by round, the bundles its
  unresolved references point into. An input given by bare name is looked up in `--bundles` too. What still
  cannot be resolved stays as `unresolved: <file>:<path id>`; `unresolved_not_in_index` names the files no
  bundle holds (Unity's built-in resources are in `<game>_Data`). An object whose typetree does not read is
  listed under `errors` (a MonoBehaviour without script typetrees keeps its head) and the exit status is 1. Never
  load a whole Bundles folder: UnityPy decompresses every bundle it loads, and Unity game A's ~40 GB of interdependent
  bundles have exhausted memory when loaded whole.
- `shuriken_summary.py` reads Unity YAML (`--- !u!<class> &<id>` documents, as AssetRipper exports and Unity saves)
  or the dump JSON, and gives the same summary from both (the tests build one prefab both ways and compare). For
  YAML, `--assets` folders resolve guids through their `.meta` files: materials (`.mat`), textures, shader names
  (from the `.shader` file's first `Shader "..."` line) and script names (the `.cs` file). Per prefab:
  - the hierarchy, with each GameObject's components (MonoBehaviours by script class), active flag and transform
    (Euler angles in Unity's Z-X-Y order);
  - per ParticleSystem, every enabled module with every field decoded: curves as their mode, keys and 11 samples of
    the min..max range, gradients as their keys, enums by name. InitialModule counts as enabled always (Unity
    always runs it). Also: disabled modules, the renderer (mode, alignment, materials, meshes), sub-emitters by
    path (trigger type, inherited properties), and timing: particles per cycle from rate and bursts, last spawn,
    and the end of a one-shot (largest delay + last spawn + longest life; sub-emitters and simulation speed are
    not counted in it);
  - materials: shader, textures with tiling, floats, colours, keywords, render queue and tags. When the shader
    exposes `_SrcBlend`/`_DstBlend`, the blend is named from those factors (additive, alpha blend, premultiplied,
    multiply...). Nothing about blending is inferred from shader or material names;
  - every other component (Studio's own controllers, locators) with its stored fields.
  `census.md` counts modules, render modes, alignments, shapes, simulation spaces, curve modes, blends, shaders and
  component classes over all inputs: use it to choose which features a builder must cover first.

Serialized conventions, taken from Unity's own code rather than from memory: field layouts from the type trees UnityPy
ships (AssetRipper's database, `ParticleSystem` 198 and `ParticleSystemRenderer` 199, compared for 2020.3.48f1 and
6000.0.64f1: Unity 6 adds a gradient `m_ColorSpace`, `emitterVelocityMode`, `gravitySource` and the trail's
`textureScale`, and removes `useRigidbodyForVelocity`). Enum values come from UnityCsReference
`Modules/ParticleSystem/Managed/ParticleSystemEnums.cs`, and unit remaps from its particle inspector
(`Modules/ParticleSystemEditor`):
- start rotation and rotation over lifetime/by speed are stored in **radians** (the inspector multiplies them by
  Rad2Deg); the summary gives degrees and degrees/s. Shape `angle`, `arc` and `m_Rotation` are stored in degrees;
- frame over time and start frame are stored as a **fraction of the sheet** (the inspector multiplies by tilesX for a
  SingleRow animation, else tilesX x tilesY, or the sprite count); the summary gives frames;
- a MinMaxCurve's curve modes are the stored curve times `scalar`; two constants are `minScalar`..`scalar`;
- particle curves run over normalised life, except InitialModule and EmissionModule curves (over the emitter's
  duration) and the *BySpeed modules (over their speed range). The summary states the axis per curve.

Not verified against a running Unity: a `Fixed` gradient is read as the colour of the first key at or after t;
`PerceptualBlend` mixes in Oklab with the keys taken as sRGB; weighted keys are solved as cubic Beziers with the
stored weights. None of this has been run on Studio's own files yet. Studio's official template says their shaders
are custom (not Unity's built-ins), so a material's look will need its shader read or a RenderDoc capture
(§ The capture side below; both games run on Direct3D 11, so DXBC).

### The capture side: `unity_rdc.py`

The bundle side gives what the prefab says; a RenderDoc capture gives what the game drew with it (Studio's shaders
are custom, so the look needs the capture). `tools/unity/unity_rdc.py` runs the first three steps on one capture
folder (one that holds `.rdc` files):

```bash
python tools/unity/unity_rdc.py "C:/Program Files (x86)/Steam/steamapps/common/Unity Game A/Renderdoc/unityfx"
python tools/unity/unity_rdc.py "C:/Program Files (x86)/Steam/steamapps/common/Unity Game B/Renderdpc"
python tools/unity/unity_rdc.py "<folder>" --skip-digest --overwrite --work <same work folder>   # redo the analysis only
python tools/unity/test_unity_rdc.py --work out/tests/unity-rdc
```

1. Every video in the folder becomes `frames-1fps-<video>/<second>.png` beside it (ffmpeg on `PATH`
   or `--ffmpeg`), plus a contact sheet labelled with second and frame in `<work>/footage/`.
2. `rdcdigest digest` of every `.rdc` into `<folder>/rdcdigest/`, with the exact options of
   § Digesting RenderDoc captures (`--quick` for the default digest; `--renderdoc <dir>` when RenderDoc
   1.46 is not at the default path). Captures already digested are skipped.
3. The analysis, in `<work>` (default `out/edits/<game>-<folder>-<yyyymmdd>/`, `<game>` `wotr` or `rt`
   from the folder's path, else `unity`; an existing folder needs `--overwrite`): `REPORT.md`, `layers.json`
   and `view.html`. Kept scene draws (blended, marked or listed, with a depth target, so not post) are
   grouped into layers by shaders, textures and blend. Layers writing the scene colour target (the one most
   non-UI scene draws write) are ranked by the light they add to it (sum of |dRGB| of their contributions on that
   target). Layers writing another target (a refraction or blur mask, a glow buffer) are listed apart under "Side
   targets" with their change, and with every later draw that reads the target, kept or not, and its shader. UI
   draws are left out of the ranking: a draw reading a UI texture (sprite atlases, TextMeshPro atlases,
   portraits, `UnityWhite`, `UI_*`; `--ui-re`), or sharing the shader pair of one that does. Per layer: blend,
   depth and cull state, targets by id and name, every texture as PNG (and its alpha when not flat; dynamic scene
   textures are named, e.g. `_CameraDepthTexture` for soft particles), the material's named cbuffer values (when
   the shaders kept reflection names; `unity_*` globals and matrices are left out; values that differ per draw are
   listed per draw; WotR's shaders keep none, so `draw <capture> <eid> --cbuffers` gives the raw rows) and the
   shaders' disassembly. Per draw: each contribution as an image, and the particles: Unity billboards found by
   their 6-index quads, instances, or mesh copies (Unity batches mesh particles as one mesh repeated in one draw,
   each copy's vertices after the last): count, screen size and spread from the post-VS output, and the
   per-particle vertex inputs (`COLOR` is Unity's start colour x colour over lifetime at this frame: a
   billboard's first vertex, a mesh copy's brightest), with a CSV per draw. A draw that is none of these gets its
   vertex inputs' range over the vertices it uses (meshes carry their colour in `COLOR` too). The report names the
   capture and eid of every value. Its **Capture clock** section gives each capture's Unity `_Time.y`, as the kept
   scene draws read it: by name, or else the first constant row shaped (t/20, t, 2t, 3t). WotR and Unity game B keep
   no names, and both put a second clock of that shape a few rows later, which is not `_Time`. The section also gives
   the 60 fps frame each capture falls on and the game's frame rate between captures. **A capture's frame number
   counts rendered frames, not 60 fps frames**: a Unity study effect captures ran at ~51 fps. r16-r19d placed
   every capture by its frame number, so each check compared the build at the wrong moment, except the one capture
   it was anchored on.

**Unity captures look upside down in RenderDoc**, and the script turns them upright. On D3D Unity uploads
imported textures bottom row first (its UV v = 0 is the image's bottom) and flips its projection while it draws
into a render texture, which every scene draw does (only the final blit reaches the swap chain, so `final.png` is
upright). Texture PNGs are flipped; each draw's contribution image and box, and its particles' y, are flipped
when the draw's `_ProjectionParams.x` is -1 (Unity's own flag for a flipped projection; a draw without the name
is taken as flipped), and the report's `orientation` line says which. `--no-flip` keeps everything as stored.
UnityPy flips its texture images the same way by default (`flip=True` in its `Texture2DConverter`, 1.25.4), so
`unity_dump.py --export-textures` PNGs and these compare directly, and both are the right way up for
Effekseer's top-left UV origin.

**What the first real run (2026-10-24) got wrong, fixed since:** `final.png` was black
(a D3D11 flip-model swap chain: the frame is drawn into one buffer, the Present names the other; § Digesting
RenderDoc captures; a digest made before the fix gets the scene target after its last kept draw instead, with a
note, until `digest --final-only` redoes it); the breath's refraction-mask writes (B = 10, the mask's "on"
flag) ranked as the three brightest layers and the composite that reads the mask appeared nowhere; 171 HUD draws
(the HUD is drawn into the scene target with depth bound) ranked as particles; 3-copy mesh-particle batches
counted as one particle; meshes showed no `COLOR`; the summary table named textures `texture0...`; and Unity's
RGB9E5 GI texture failed to decode.

**Porting a Unity effect to Effekseer: conventions measured on a Unity study effect** (2026-10-28/29;
a task report; `tools/unity/build_effekseer.py` carries them since
2026-12-06). Each was a visible error before it was measured:
- **Texture V:** Unity counts V from the image's bottom and Effekseer from the top. Build the game's UV as
  `(u, 1 - v)` from Effekseer's UV, and flip once more where the texture is sampled. Flipping only the UV input
  scrolled the right way but sampled mirrored: the sigil's kaleidoscope showed other panes and other colours.
- **Shader clock:** a scrolling texture's phase is rate x `_Time`, and `_Time` was ~50 s into the game (Capture clock
  above). Fold rate x `_Time` at the effect's start into each scroll's constant offset; starting from 0 drew another
  part of the texture.
- **Y rotation turns the other way:** Effekseer's rotation about Y runs opposite to Unity's (the sigil turned
  backwards and stood 28 deg off). Unity particle meshes are baked into world space in the capture. A rigid fit of the
  captured vertices to the mesh gives the exact rotation, scale and place. The vertex alpha, read against the
  colour-over-life curve, dates each particle's birth.
- **Mirrors:** `unity_dump.py` OBJ meshes are X-mirrored (above). Points taken from the prefab in Unity's own frame
  (smoke locators) then come out Z-mirrored against the mirrored mesh: check one against the capture.
- **A material's depth offset only moves the depth test:** Studio's cb0[15].y shifts the depth compare and does not
  move the particle. As Effekseer `DepthValues/DepthOffset` it moves the particle toward the camera and draws it
  d/(d - offset) larger, unless `DepthValues/IsScaleChangedDependingOnDepthOffset` is on. Rays at 9.4 were 7.6x and
  cut by the near plane. Cascade's CameraOffset does move the particle, so this applies to Unity ports only.
- **Measure a Blend layer over the target as it stood just before its draw:** the game's draw lands on scene fog,
  smoke and the effect's own earlier layers, which RPGReactor does not have. The backdrop is the target before the
  first kept draw plus every earlier draw's digest contribution. Fitted over the bare scene, a smoke disc came out
  yellow-green from the fog under it.
- **HDR: the light an Studio particle writes is its gamma value** (2026-10-31). The particle pixel shaders multiply the texture in gamma space by the vertex colour and
  the material's HDR scale, decode to linear only for the cloud shadow, then encode back to gamma before fog,
  multiply by alpha and clamp with cb[15].x (RT 58125a21: decode l.58-65, encode l.82-88, write l.192-194; the same
  in all 14 of one effect's shaders and WotR's dc506748 / 7aa9389f / 44744f9c). The float scene target therefore holds
  the gamma number, and that is what the game's tonemapper and bloom read. An HDR port (§ HDR effect overlay) outputs
  that value undecoded, its clamp included. The task builders decoded it: one impact, 1060, was 3.6-11x the
  game's per-pixel light per layer (a white blob, deep-blue swirls), and another build, 1039, drew a wide white-lavender
  ray instead of a narrow gold one. 1039 / 1040 / 1042 / 1060 were retired and rebuilt as 1075-1078. Measured
  through a linear probe sidecar (grade `hdr / 8`, bloom off; the overlay screens it, so hdr = 8 (out - bg) /
  (1 - bg) over a capture with the effect moved off-screen), against the game's per-draw contributions. Those are
  net (premultiplied blending subtracts alpha x the scene behind), so faint layers over a bright beam read low on
  the game's side.

**On Windows without the repo**: `python tools/unity/pack.py` zips both sides from the current files into
`out/unity/unityfx-bundle.zip`: `unityfx.ps1` with its five `.py` files, `unity_rdc.py` with `run_rdc.bat` and
the six `tools/rdcdigest` modules (in `rdc_tools/`), `README-unity.txt`, and the commit in `VERSION.txt`.
Unzipped anywhere, `run_rdc.bat "<folder>"` analyses a capture folder, or every subfolder holding `.rdc` files
when given a folder of them (Unity game A's `Renderdoc`), and writes to `<capture folder's parent>/_analysis/`.
Repack after a change to `tools/unity` or `tools/rdcdigest` rather than editing the bundled copies.

### The games' own shaders: `unity_shader.py` and `formula_check.py`

Since 2026-12-15. A Unity game ships its compiled shaders in a bundle (both Studio games: `Bundles/shaders`), so what
a material draws can be read without a capture.

```bash
python tools/unity/unity_shader.py "<game>/Bundles/shaders" --list
python tools/unity/unity_shader.py "<game>/Bundles/shaders" --shader Studio/Particles --pass "FORWARD LIT" \
    --material <work>/summary/<prefab>/summary.json <material> --out <new folder>
python tools/unity/formula_check.py "<game>/Bundles/shaders" <work>/summary/*/summary.json --sweep [--json <file>]
python tools/unity/test_unity_shader.py --work out/tests/unity-shader
```

- **`unity_shader.py`** lists a bundle's shaders, a shader's passes and keyword sets, and writes the program Unity
  would pick for a material as a disassembly with the property's name after every constant and texture read. It knows
  two formats (Unity 2020.3, WotR; 6000.0, Unity game B) and stops with the number on another. It read all 7928 WotR
  and 4092 RT `Studio/Particles` programs.
- **`formula_check.py`** runs the game's vertex and pixel program and our compiled `material_code()` through one
  interpreter, on the same pixels, material values and invented textures, and compares what the blend adds and keeps.
  Run it after any change to `material_code` or `material_uniforms`; exit 1 names the materials that differ. `--sweep`
  adds one material with random values per keyword set the port claims (229 in RT, 534 in WotR), for the branches no
  dumped material takes.
- Result on 2026-12-15 (`out/edits/unity-shaderread-20261215/REPORT.md`): all 163 dumped materials and 763 invented ones agree within
  0.01; before the fixes 53 of the 163 did not. 38 distortion and 6 lit materials are outside the port.
- It says nothing about motion, sizes, draw order, soft particles, fog, or how our textures are sampled: it compares
  one pixel's formula.

### Building a Unity effect: `build_effekseer.py`

```bash
python tools/unity/build_effekseer.py <scene.json> --work <new folder> [--efk170] [--name N] [--hdr]
```

One shared builder since 2026-12-06. The task builders of 2026-10/11 were lost in the 2026-11-07 sweep
(`out/edits/unity-builder-20261206/REPORT.md`).

Its input is a **scene file** naming which prefab summaries (`shuriken_summary.py` `summary.json`) play where and
when. That is game logic (a blueprint's cast, projectile and hit), not prefab data; the format is in the script's
docstring. Each part takes:
- `at`: an anchor, in Effekseer units from the effect origin.
- `start` and `hold`: frames at 60 fps.
- `rays`: draws the part's LineRenderers from one anchor to another.
- `launch`: the frame the projectile leaves.
- `cut`: frames after `start` at which the whole part is removed.
- `face_camera` and `keep_world`: system names (short or full path), the camera decisions below.

It writes `<name>.efkefc` (1.8 tool unless `--efk170`), `<name>.edit.json` and `<name>.notes.txt`. The notes give
one line per system: what it became, and every module or setting not converted. Exit 0 built, 1 the edit failed, 2
usage or input error.

**`--hdr` (since 2026-12-06)** also builds `<name>-hdr.efkefc` and its sidecar `<name>-hdr.hdr.json` for the HDR
effect overlay (§ HDR effect overlay); `<name>`, built as usual, is its fallback twin. The game draws Studio particles
into a float buffer: a ray at `_HdrColorScale` 4 that has faded to a quarter still reads full white there, and bloom
and the display transform then take it down. In an 8-bit build the same fade shows nothing until the light drops under
1, so skill N's beam stayed saturated 0.1-0.2 s longer than the game's (by eye against the footage). The HDR
effect is the twin with one uniform changed on every material node (`timePrm.z` 1): the `Blend` node writes the
unclamped light pm / a at opacity a, which draws pm exactly, and its `X` twin draws nothing. The scene's `"hdr"` block
gives the sidecar's grade and bloom, measured per game: `{"grade": "<GLSL declaring vec3 tmOut>", "bloom": {...},
"measured": "<where from>"}` (WotR: 1078's, measured 2026-10-31). The sidecar names `<name>` as its fallback: install
the twin first, then the HDR effect with `tools/install/install.py --hdr-fallback <the twin's installed name>`.

**The camera rule (since 2026-12-06).** WotR and Unity game B look down on the battle (WotR about 43 deg, from a DLT
fit of capture 44472's post-VS positions); RPGReactor
looks level along the effect's Z axis. Unity's prefabs are set up against the game's view. The scene must give
`"game_camera": {"pitch": <deg down>, "measured": "<where from>"}` or the builder stops. Systems that Unity turns to
any camera (View / Facing renderers, unturned or round spawn shapes) look the same from ours and need nothing. Every
other system (`camera_dependence`: a mesh aligned to Local / World / Velocity, a horizontal or vertical billboard, a
billboard aligned to Local / World, a directional spawn shape the prefab or shape turns) must be named in its part's
`face_camera` or `keep_world`, or the build stops and lists them. A system turned within 5 deg of the game's pitch is
marked as likely aimed at the camera. A refused build (these and the scene's other input errors) exits 2 and leaves
its work folder as empty as it found it, so the same command runs again once the scene is fixed.
- `face_camera`: aimed at the game's camera. Its pitch and yaw are dropped, so it faces ours. skill N's hit
  burst `Rays (1)` is turned (-43, 26, -1), the artist's aim at WotR's camera.
- `keep_world`: placed in the world (on the ground, along a direction): drawn as placed, seen from our side
  (skill N's FrontWave and Smoke).
- A bent ray (§ rays below, since 2026-12-07) is decided the same way, by its LineRenderer's name.
- A name matching no system or LineRenderer of the part, or in both lists, is an error.
- The ray taper needs no rule: the anchors are 3D, so the caster end of a ray (z 2.8) sits 1.34x nearer our eye
  than the target. That matches the w ratio 1002 measured from the capture (1.345).

Before this rule, the hit burst's plane was drawn as aimed at WotR's camera, turned away and squashed to about
cos 43 = 0.73 from ours.

- **One shared file material for every Studio particle material.** `StudioParticle.efkmat` (16 uniforms, Effekseer's
  maximum, and 5 texture slots) is driven by per-node uniforms, so the effect compiles one shader program pair per
  renderer kind instead of two per keyword set (the first cast compiles each pair in ~16-27 ms). All 16 are full:
  `idPrm.w` and `timePrm.w` hold switches as sums of bits.
  - **The formula is checked against the games' compiled programs** (since 2026-12-15, § The games' own shaders).
    Before, it was the one decoded from a few captures, and 53 of the 163 dumped materials it can draw came out
    wrong. What decides each step, in both games:
    - the cutoff (`_Cutoff`) and vertex-alpha subtraction (`_SubstractVertexAlpha` > 0) are floats with no keyword.
      The materials' `CUTOUT_ON` and `SUBSTRACT_VERTEX_ALPHA` are leftovers no program has, like
      `NOISE0_UV_CORRECTION` (only `NOISE_UV_CORRECTION` counts);
    - radial alpha, the opacity falloff and its inversion are the keywords `RADIAL_ALPHA`, `OPACITY_FALLOFF` and
      `INVERT_OPACITY_FALLOFF`, not the `...Enabled` floats. Inverting alone, without `OPACITY_FALLOFF`, draws none;
    - radial alpha is (1 - min(r ^ `_RadialAlphaGradientPower`, 1)) x `_RadialAlphaGradientStart`, multiplied, or with
      `_RadialAlphaSubstract` subtracted;
    - the tint is `_BaseColor` with its alpha, never `_Color`;
    - `COLOR_ALPHA_RAMP` without a texture reads Unity's white;
    - `_SrcBlend` 5 without `_ALPHAPREMULTIPLY_ON` clamps the light before it is multiplied by alpha; `_DstBlend` 1 is
      additive: the `Blend` node covers nothing and the `X` twin adds all of it.
    - `ApplyActiveColorSpace` on the renderer (21 of 374 dumped RT systems) hands the shader a linear particle colour.
      From Unity's documentation of the setting, not from a capture.
    - Not converted, and noted: lighting, distortion, the emission map, `WORLD_UV_XZ`.
  - **Main texture from `_BaseMap`** (since 2026-12-12). Both games' compiled `Studio/Particles` read `_BaseMap` and
    `_BaseMap_ST`, never `_MainTex_ST`: a capture draws its beam glow at `_BaseMap`'s (0.1, 0.8) where
    `_MainTex` says (1, 1).
    - The modding template's `Particles.shader` source, which still uses `_MainTex`, is older than the shipped shader.
    - Materials keep `_MainTex` as a leftover. Its texture is always the same, but its tiling or offset differs in
      249 of 630 dumped materials, nearly all of them RT's. In two WotR study effects, no drawn
      material differs.
    - The builder reads `_BaseMap` when the material has it and notes a difference
      (`out/edits/unity-basemap-20261212/`).
  - **Per-particle randoms** (since 2026-12-07). The shader moves noise N's UV by id x `_NoiseNIDSpeedScale` (one
    scalar on u and v): id is the particle's U, or with `_RandomizeNoiseOffset` its custom data 1 x. It adds custom
    data 1 y to the ramp U with `_RandomizeRampOffset`. `Studio.Visual.Particles.ParticlesMaterialController`
    (WotR IL) sets both flags on the shared material in `Awake` (a disabled one too), from `RandomizeNoiseUv` /
    `RandomizeColorRampOffset`. Once enabled, it gives each new particle x = random 0..1 and y = random /
    `_ColorAlphaRamp_ST.x`. The builder writes the same as the node's Custom Data 1 `Random2D` (uniform `idPrm`:
    the two IDSpeedScales and the flag). skill N: 5 systems (Sparks, the three SmallParticlesEmission, the hit's
    Smoke), noise id only.
    - **Spawn buckets (since 2026-12-08).** An `X` twin cannot share its base's random: Effekseer seeds every
      instance from the effect's own stream (`Effekseer.Instance.cpp`), and custom data has no inherit mode. Before,
      the twin drew its own, so in an 8-bit build the light above 1 took another noise id (and a random start cell
      another cell). Now a system whose base draws a `Random2D` custom data 1 or a random start cell is split into
      spawn buckets. Its particles, counted in spawn order across its spawn entries, go to bucket (index mod K).
      Each bucket is one base/twin pair, `<node> j/K`, holding fixed values (`Fixed2D`, a fixed `StartSheet`)
      spread over the range, y over a permutation of x's order.
      - K is 8 at most and no more than the system's particles; one particle takes the middle value. A random cell
        alone gets one bucket per cell, which is exactly Effekseer's own draw (`(int)GetRand(lo, hi)`: cells lo to
        hi-1).
      - A split that would add more than 48 pairs takes fewer buckets (noted).
      - `--hdr` splits the same way, though its twins draw nothing, so its file stays the twin's tree with
        `timePrm.z` as its one difference.
      - skill N u10: 101 to 173 nodes (`out/edits/unity-twinrand-20261208/REPORT.md`).
    - A disabled controller writes no data (id 0). Without a controller, a set flag reads the renderer's own vertex
      stream, which is not read (drawn as 0). A LineRenderer supplies no TEXCOORD1 (0). Each case is noted.
    - The controller also swaps a `COLOR_ALPHA_RAMP` material's ramp for its own `TexColorAlphaRamp`, or a texture
      baked from its gradient: noted, not converted.
    - On a texture sheet with `_TexSheetEnabled`, the circle's centre (noise correction, radial alpha) reads the whole
      quad's UV, and so does each of noise 0, noise 1 and texture 1 whose `_ApplyTexSheetUv...` is 0. Converted since
      2026-12-15 for sprites (`quad_uv`), where the renderer sends UV2 (custom vertex streams with 5, or a
      ParticlesMaterialController, which sets them) and the sheet module's `uvChannelMask` leaves UV2 alone. Otherwise
      the cell's UV is drawn, with a note. A mesh keeps the cell's: Effekseer animates both its UVs.
  - **Opacity falloff** (`OPACITY_FALLOFF`) is read from the game's shaders (WotR vertex shader fb8359bd, pixel shader
    b897871f; skill N's FrontWave, capture 44472 eid 10480). The falloff is pow(min(|N.V|, 1),
    _OpacityFalloff). With `_SubstractFalloff` the pixel shader subtracts (1 - falloff) before the alpha scale;
    otherwise it multiplies by the falloff after it. The inverted falloff is pow(1 - |N.V|, _OpacityFalloff) (until
    2026-12-15 drawn as 1 - falloff).
- **Premultiplied blending is two nodes.** A `Blend` node draws clamp(rgb) at alpha a. An `X` child, bound
  `Already` in everything, draws `Add` with clamp(pm - clamp(rgb) a). The pair is exact while that Add part stays
  within 0..1.
- **Systems** convert as follows:
  - start lifetime to life;
  - rate and bursts to generation: one node per burst, and a mover node per system at its place in the prefab;
  - sphere, hemisphere, circle, edge and cone shapes;
  - start speed outward, velocity over life, and gravity as a local force field;
  - size and colour over life as Percent curves (11 keys);
  - start rotation and spin: the sprite roll's sign flipped, mesh 3D start rotations converted;
  - billboard, stretched, horizontal, vertical and mesh renderers. Meshes are OBJ from `unity_dump.py`, its X
    mirror undone, **with their vertex colours** (its `#vc` lines; Effekseer, like Unity, multiplies them into the
    particle colour). Without them, skill N's FrontWave drew a solid yellow cup where the game draws wisps:
    `_SubstractVertexAlpha` takes (1 - vertex alpha) off the noise. Its shockwave rings drew as wide solid discs.
    An OBJ from an older dump gets a `mesh vertex colours unknown` note;
  - a velocity-aligned mesh flying outward from a circle, sphere, hemisphere or donut (Unity points its +Z along
    the velocity) is built as a turned model `<mesh>.out.efkmodel` (new x, y, z = y, -z, -x: forward to the spawn
    rotation's outward +Y, a flat ray's face to the circle's axis). Its 3D size and size curves follow the turned
    axes; Unity's start rotation and spin on it are not drawn. Other velocity-aligned meshes are drawn fixed, with a
    note. Before 2026-12-06 all of skill N's 59 hit rays pointed one way;
  - circles spawn over their whole arc: Effekseer's random circle picks one of `Circle/Division` evenly spaced
    angles (default 8, an 8-spoke star), so the builder writes one division per degree of the arc (360 for a cone);
  - `SizeModule` with separate axes: Unity stores the X curve as `curve`. Until 2026-12-06 the builder read only `x`,
    found none and dropped all three size curves (skill N's hit rays lost their growth, 0.04 to 1);
  - **per-particle randoms through curves (since 2026-12-08).** Unity draws size = start size (one random number per
    particle) x size over life, colour = start colour (two colours lerped at one random) x colour over life.
    Effekseer cannot multiply a random into a curve on one node: an FCurve's random offset adds, an Easing draws its
    start, middle and end apart. Until 2026-12-08 the builder took the mean of both (skill N's sparks and small
    particles all one size and one brightness). It does multiply through inheritance, so a system with a random start
    size or colour and a curve gets a **carrier** per spawn node, `<name> spread` (per spawn bucket in a split
    system, `<name> j/K spread`, the bucket's fixed custom data and cell on the drawn pair): an unrendered Sprite
    (`IsRendered` false still computes and passes its colour) that spawns, moves and holds a uniform scale random
    (`SinglePVA`) and the start colour random, life = the particle's longest + 2, removed with its child. Under it one
    drawn node per particle, bound in location, rotation, scale and colour, holds the renderer, the material, the
    rotation, the curves alone and the particle's own random life; the X twin stays under it. Notes say `... held by
    a carrier node`. Without a curve, a uniform random size is `SinglePVA` on the node itself (Effekseer's PVA scale
    drew X, Y and Z apart: randomly stretched billboards). A 3D start size keeps its per-axis PVA (or its mean with a
    curve), a start size that is a curve over the emitter's duration its mean (not random);
  - **random start colours are HSVA** (`edit`'s `"space": "hsva"`): brightness, saturation and hue each between the
    two ends' (a grey end takes the other's hue). RGBA drew R, G and B apart: grey..white sparks came out in random
    tints. Exact for two ends of one hue and saturation; otherwise the three vary apart within the ends' values (noted
    with the ranges). Alpha is drawn apart from the colour (noted when both vary); ends more than half a turn apart
    in hue stay RGBA (noted);
  - **a random gravity** is PVA acceleration Y `[lo, hi]`, per particle, on a node without a spawn rotation.
    Effekseer turns PVA acceleration by the spawn rotation (`EffectsRotation`, particles flying outward) but not the
    force field's gravity, so there it stays the force field at the mean (noted);
  - the texture sheet;
  - draw order by render queue.
- **LineRenderers (rays)** become `YAxisFixed` sprites. Each quad runs from the first anchor up its +Y to the second,
  turned in the runtime's own order (`turn_y_onto`: `Mat43f::RotationZXY`, so +Y goes to
  (-sin z, cos z cos x, cos z sin x)). Until 2026-12-12 the turn was solved X then Z: bent rays drew as broken dashes
  and straight rays ended off in depth; `test_runtime_turn_source` checks the formula against the pinned source.
  It grows at the RayView's `m_FadeInSpeed` from `launch`; without `launch`, it starts so that its tip reaches the
  second anchor at `start`.
  - **Fade-out:** RayView's own fade-out (`Studio.View.RayView`, read from WotR's Assembly-CSharp IL) starts at the
    hit, `start` + `m_DelayAfterHit`. A front sweeps from the source at `m_FadeOutSpeed`, with a soft edge
    max(0.1, `m_FadeOutDistance` / length) of the line long, and the ray is gone when it passes the target. The
    builder writes the mean alpha over the line as a Time alpha curve.
  - skill N's 800 m/s over 500 m on a 3.3 m line is a uniform linear fade over (L + D) / v = 0.63 s. That
    matches the capture's ray vertex alpha between 44472 and 44485 on every ray: predicted drops 0.490 / 0.615 /
    0.541 / 0.462, measured 0.493 / 0.616 / 0.539 / 0.462. Every ray is gone by 44498.
  - A ray with the fade-out off, or with no RayView, holds to start + hold and fades over its last 6 frames.
  - **Trajectory** (since 2026-12-07): RayView puts a vertex every `m_DistanceBetweenVertices` and moves each one by
    its `m_Trajectory` blueprint. `tools/unity/studio_trajectory.py` ports the game's formula
    (`Studio.Utility.TrajectoryCalculator.CalculateShift`, from the IL in
    `out/edits/unity-studio-scripts-20261207/il/`) and finds the blueprint by its AssetId (the scene's
    `"blueprints"`, or `--blueprints`). The note says `flat, drawn straight (exact)` for a trajectory that moves
    nothing (skill N's trajectory). 89 of WotR's 106 trajectory blueprints bend. Without
    blueprints the note says the trajectory was not read, and the ray is drawn straight.
    - **Where the blueprints are.** WotR: `blueprints.zip`. Unity game B (since 2026-12-11): the modding template,
      `Modding/WhRtModificationTemplate.tar`, read in place (a header walk of its 400k members takes 12 s). A folder
      of `.jbp` works for either game.
    - **RT's form.** Vectors are `{x, y, z}`, and a curve is a list of keys. RT's `AnimationCurveConverter` sets the
      curve's wrap from every key that names one, so the last such key wins; with none, the curve keeps
      ClampForever. `AddKey` keeps the keys sorted and drops a second key at the same time.
    - **RT's random phase.** A looping offset's `RandomOffset` adds a per-cast phase, Range(-R, R), to its distance.
      A build draws it at 0 and says so in the ray's note (`out/edits/unity-rtbp-20261211/`).
  - **Bent rays** (since 2026-12-07) are drawn as a chain of quads between the game's own vertices: a holder
    `<name> (ray)` and one `YAxisFixed` segment `<name> (ray) i/K` per pair of neighbouring vertices, each with its
    slice of the line's texture (`mainSpd.z` segment start, `mainSpd.w` 1 - its length, as fractions of the line),
    its span's mean gradient colour and its span's mean fade-out alpha. Above 64 segments some vertices are skipped
    (each one kept is still a game vertex; the note gives the largest skipped offset). A fixed bend gets fixed
    segment transforms; a wave along the ray gets location, rotation and length keys every frame. The offsets are
    placed in the world, so a bent ray must be named in its part's `face_camera` (the bend computed in the game's
    world and seen as the game camera saw it, `game_camera.pitch` down, its yaw taken as 0) or `keep_world` (the
    bend in our frame, world up our +Y). Otherwise the build stops and lists it. A WotR lightning prefab: 6 rays,
    36 segments, 72 nodes with their X twins. Under `keep_world` its sideways zigzag points into our depth and the
    bolt looks almost straight (`out/edits/unity-bentrays-20261207/`).
    - Not converted: `m_SnapToGround` (the game raycasts each vertex onto the ground, at most 1 m below the
      source's height); noted per ray, drawn between the anchors.
    - Each segment is its own quad, so the outer corner of a sharp turn can open slightly, where Unity's line shares
      the corner point.
    - The `X` twin of an LDR build is a copy of each segment.
  - **Texture scroll** (since 2026-12-11): RayView's `UpdateAlpha` sets its line material's main-texture offset every
    tick to (-(A + `m_UV0XSpeed`) x `Time.time`, 0) (RT and WotR IL alike). A is `m_FadeInSpeed` x
    `m_UV0XAlphaSpeedScale` while the line grows, and only with `m_ApplyFadeInSpeeedToUV0X`.
    - The material's own offset is never drawn: the builder sets `mainST.zw` to 0 on every ray with a RayView.
    - -`m_UV0XSpeed` adds to the shader's `_UV0Speed.x`: one ray's material, -3 and -2, scrolls at -1.
    - The fade-in term is warned and not drawn; no ray in either game sets it.
    - 6 of RT's 296 RayViews scroll, in three effects
      (`out/edits/unity-rayscroll-20261211/`).
- **Not built:** systems and LineRenderers whose material has `DISTORTION_ON`. They bend the backdrop and draw no
  colour, and in-battle distortion drew black in RPGReactor.
- **Not built: sub-emitters** (since 2026-12-06), systems another system's SubModule names. Unity spawns them where a
  parent particle is born, dies or collides; built standalone, they played at the part's start at full size. skill
  N's `Noise` and `Center` (Collision sub-emitters of its falling sparks) drew an orange glow disc on the target,
  where the game draws only small splashes where sparks land. The note names the parent and the trigger.
- **`cut`:** the prefabs give no end of their own (they are pooled), and Unity plays every particle to its full life
  (skill N's sparks live 2-5 s). The part's holder dies at start + cut and takes every node of the part with
  it. Choose the value from footage, captures or a kept install; the user's rule is that battle effects end fast.

**Acceptance build (2026-12-06): not passed.** skill N, built from its three prefabs (u8), against the
installed 1038 (whose builder was lost) and the game's footage (`Renderdoc/unityfx/*.mp4`, 4 s at 60 fps). It has
the same systems and phases, and plays 133 frames against 1038's 134. The user does not like it ("all": beam, cast,
hit, timing). Against the footage:
- **Beam:** in the game the ray reaches full length within 0.1 s, holds about 0.35 s, and has broken into sparkles
  0.5 s after it appears. The build's ray loses alpha at the game's rate, but its light (x5 HDR scale, clamped in an
  LDR build) stays saturated until the alpha is nearly gone, so it reads full for longer than the game's.
- **Hit:** the game's hit burst is large and white-gold (partly bloom); the build's is small. From about 0.9 s after
  the ray appears, the game draws a large blue-white swirling ring at the target, still on screen when the clip ends.
  Neither the build nor 1038 draws it, and no capture covers it (the last, 44498, is 0.9 s after the first).
- The build lacks what 1002/1038 carried from the user's feedback: billboards re-faced to the battle camera, depth
  moved toward the eye, trails.
- **u9 (camera rule, 2026-12-06):** the hit burst faces our camera and its rays spread round the full circle, growing
  over life. The depth toward the eye was already there (the 3D caster anchor). The beam timing and the late ring are
  unchanged and still open (`out/edits/unity-builder-20261206/REPORT.md` § Camera swap).
- **u10 (`--hdr`, sub-emitters, timing, 2026-12-06):** the HDR build fades the beam from the start, as the game's float
  buffer shows it; it is gone into sparkles about 0.7 s after the launch (the game: 0.6 s) and reads whiter than the
  game's golden beam. The captures date the cast's own particles: the projectile leaves with the cast flash and hits
  0.09 s later, so the 12-frame wait 1038 and u9 had before the launch is gone. The late swirl ring and the orange
  column of the footage are not skill N's (most likely a companion's heal: the combat log shows a heal after each
  cast, and no skill N system draws them). Its collision sub-emitters, built standalone, drew an orange glow
  disc on the target; they are no longer built (REPORT.md § Beam, sub-emitters and timing).

**Inputs:**
1. Find each prefab's bundle through `Bundles/locationlist.json`, which maps an asset guid to its bundle
   (`containers.csv` from `--list` does not list them all).
2. Dump them: `unity_dump.py <bundles> --bundles <the game's Bundles folder> --container "<guid prefixes>"
   --export-textures --export-meshes`. Without `--bundles`, the meshes and shaders in other bundles (WotR's `fx`,
   `shaders`) are not loaded.
3. Summarise the dump: `shuriken_summary.py <dump>`.

`test_unity_build.py --work <folder>` (suite `unity-build`) checks the builder.

## Frames from a video

`tools/video/vidframes.js` takes frames in headless Chrome, which decodes the game clips (H.264 MP4, WebM), with no
ffmpeg. Where there is no ffmpeg on `PATH`:

```bash
node tools/video/vidframes.js "<video>" "<capture folder>/frames-1fps-<video name>" 1          # one frame a second
node tools/video/vidframes.js "<video>" out/edits/<task>/footage/dense 1.5,1.6,1.7 --width 384  # chosen times
```

It seeks to each time, draws the frame `--width` px wide (default 640) and writes `s<seconds>_f<frame>.png`
(frame = round(t x fps)) and `meta.json` (duration, fps and `fps_source`, the source `width`/`height`, the PNGs'
`out_width`/`out_height`, and an MP4's `container_fps` from its sample table). fps is read from the playing video's
frame callbacks, so it can differ from the container's by a fraction (59.80 and 60.08 on the same 60 fps clip): take
`container_fps` when it matters; it is also the fallback when the callbacks give nothing within 10 s. Each start-up
step prints a `phase` line; with no video metadata after `--start-timeout` seconds (default 60) it starts its Chrome
once more, then exits 1 naming the last phase (a run on 2026-12-06 sat its whole 600 s `--timeout` with no output). Chrome: `--chrome`, `N2E_CHROME`, the Windows install, or Playwright's Chromium,
as `tools/ingame/run.js`. `--port` (default 8831) for the page it serves; it kills only the Chrome it starts. The
contact sheet is a few lines of Pillow. `unity_rdc.py`'s first
step and the preview skill's `footage` call ffmpeg: they find it on `PATH` (the user's PC since 2026-12-07), or give
`unity_rdc.py` `--ffmpeg`; without one, use this.

## Reading IoStore containers

`tools/iostore/iostore.py` reads UE 5.x IoStore containers (`.utoc` + `.ucas`) directly: the table of contents, the
directory index and chunk reads, Oodle blocks through the Oodle DLL (`N2E_OODLE`, default the FModel copy
`F:/FMODEL/oo2core_9_win64.dll`; Windows only), uncompressed blocks anywhere. Unencrypted containers only. `tools/iostore/stringtable.py` scans a cooked StringTable package in one for its key/value
pairs: one study game's skill names (`ST_SkillName`, 1,160 pairs) are not in the FModel export, so a skill named by the user is
found this way.

```bash
python tools/iostore/iostore.py list "<Paks>/UE56-game-Windows.utoc" ST_Skill
python tools/iostore/iostore.py extract "<Paks>/UE56-game-Windows.utoc" ST_SkillName.uasset --out out/edits/<task>/pak
PYTHONIOENCODING=utf-8 python tools/iostore/stringtable.py "<Paks>/UE56-game-Windows.utoc" ST_SkillName.uasset "スキルアルファ"
python tools/iostore/shaderlib.py list "<Paks>"                    # shader libraries, and which container wins
python tools/iostore/shaderlib.py extract "<Paks>" --out "<Exports>/<game>/ShaderLibrary-SM5-<name>"   # new folder
python tools/iostore/shaderlib.py find "<Paks>" --checksum <32 hex>  # a capture's shader (DXBC bytes 4..20), SM6 default
python tools/iostore/test_iostore.py --work out/tests/iostore      # synthetic containers, no game data
```

`shaderlib.py` reads `ShaderArchive-*.ushaderbytecode` libraries (FIoStoreShaderCodeArchiveHeader version 1) and their
shader groups, which are ShaderCode chunks compressed again inside (Oodle). `extract` writes what
`tools/niagara/gpulink.py --shader-libraries` reads:
- `<library>/header.json` and the library chunk;
- `Shaders/<i>.pending.bin` (the shader's slice of its group) and `.dxbc`;
- `summary.json`.

The default format is SM5, and `--out` must be new or empty. **A library in a patch container (`_P`) wins over the
base container's,** with its groups looked up in every given container. UE56-game needs this: the full game's UE56-game SM5 and
SM6 headers are in `MyGame-Windows_0_P.utoc`, which holds no groups. They have the base headers' hashes in another
order, so shader indices follow the patch header. The method reproduces the 2026-10-18 UE54-game extraction byte for byte
(82,369 files; `out/edits/iostore-shaderlib-20261128/REPORT.md`).

Both scripts were first written in task folders
(a shader-library extraction, 2026-10-18; skill names, 2026-11-01) and moved here after the 2026-11-07
sweep deleted those folders. The string scan is a heuristic (an FString whose text looks like a key, letters then a
digit, followed by another FString): a table whose keys do not look like that needs another reading.

## Digesting RenderDoc captures

`tools/rdcdigest/rdcdigest.py` opens each `.rdc` once in headless qrenderdoc
(`rd_digest.py`, RenderDoc 1.46; `--renderdoc <dir>` or `RENDERDOC_DIR`) and
writes what effect work reads from captures into a store, so later tasks query
the store instead of replaying a 0.4-1.3 GB capture with their own script.
Captures are only read.

`rdcdigest.py clock [-c ID] [--offset B] [--cast-gap S] [--find] [--json]` reads the game clock from each capture's
UE View buffer, for dating captures: the time between them, and which belong to one cast (a step over `--cast-gap`,
default 3 s, starts a new one). A capture's frame number does not convert to time (85, 67 and 115 "fps" within one
BD2 cast). The default offset 2136 is UE 4.23 (BD2), where differences match particle-age differences to about 1 ms;
for another engine, `--find` lists the floats that rise through the captures, so check a candidate against known ages.
Known offsets: BD2 2136, OT2 2232, TS (UE 4.27) 2280.

`clock` refuses (`NOT A CLOCK at offset N`) when a value is 1 s or less, or when half the neighbouring pairs or more
read the same value. TS read at 2136 had given 0.0123 s for three captures, with no error. A few equal pairs among
rising clocks are copies of one capture, so they only print a `WARNING`. OT2's skill H `sphere_r5` and `sphere_r6` are
such a pair.

`psreplay.py --store <store> CAPTURE:EID ...` replays a draw's pixel shader per fragment from the store alone: it
rasterises the post-VS geometry (D3D's fill rule, perspective-correct interpolation, the draw's cull and depth states)
and runs the stored DXBC (the op set UE 4 particle shaders use; 2D texture samples with the stored sampler states and
mips) once with the captured scene depth and depth test and once with the depth far and no test: what the game drew,
and the layer with nothing of the scene in front of it. A fragment's own light is o0.rgb (additive, opaque) or
o0.a x o0.rgb (alpha). Anything else raises `ReplayError`; a draw over 3 M fragments is shaded on every k-th one (an
alpha draw on every k-th pixel, all its fragments). Since 2026-12-08:
- **An alpha draw is composited, not summed.** Its fragments are blended per pixel over black in draw order (instances
  in buffer order, triangles in index order), E = E (1 - a) + a rgb, as ot2measure's own light reads the game's.
  Summed, the instances of OT2 skill J's Main_Cyl that overlap read 1.4-3.1x the digest.
- **Anisotropic samplers are sampled so.** A sampler with an Anisotropic filter and maxAnisotropy > 1 takes
  N = min(ceil(Pmax / Pmin), max) trilinear taps along the footprint's major axis at level log2(Pmax / min(Pmax / Pmin,
  max)) (Px, Py: the UV derivatives along x and y in texels). OT2 particle shaders read their shape texture through
  an Anisotropic x8 sampler: sampled isotropically, skill J's flat ShockWave ring replayed 0.80-0.95 of the game's
  own light and its floor circle 0.61-0.97; with it 0.98-1.03. Taps at log2(Pmax / N) instead overshot thin-ringed
  draws by up to 1.6x (out/edits/skillj-shape-20261208, replay-aniso*.json).
- `sincos` runs.

bd2measure's and ot2measure's `game --unoccluded` use it (§ Measuring a BD2 skill from its captures, § Measuring an
OT2 skill from its captures).

`rdcdigest.py camera [-c ID] [--indices N,..] [--eid E]` reads each capture's game camera from the UE 4.2x View buffer:
- **Pitch and vertical field.** The buffer is the one whose TranslatedWorldToView (byte 192) is a rotation and whose
  ViewToClip (byte 448) is an infinite reversed-Z perspective.
- **With draws:** for every instance it unprojects the post-VS vertices to camera-relative world space and prints:
  - the angle the camera sees the instance's centre from;
  - the lean of a plane fitted to it, from level;
  - its radius and distance;
  - a median `--view-pitch` suggestion.
- **Lean ~0 means a flat ground mesh,** whose angle is the view tilt a build needs: § Building a Cascade effect,
  calibration. OT2: `--indices 1008,768,432` (Ring_B, Ring_A, Circle_B), about 7 deg for most skills.

**The store lives beside the captures:** `<folder of the .rdc>/rdcdigest/`, one
per capture folder (the user's rule, 2026-10-19). Pass it as `--store` to every
command, `digest` included; the default `out/rdcdigest/` is only for tests. A
store is self-contained (manifests hold no store path), and blobs are shared
inside one store only. Before replaying a `.rdc`, look for its folder's
`rdcdigest/`: all 170 OT0, OT2, BD2 and TS captures have one (TS shader list:
`out/edits/ts-prep-20261015/shaders/ShaderIndex.csv`).

```bash
python tools/rdcdigest/rdcdigest.py --store "<capture folder>/rdcdigest" <command> ...   # every command below
python tools/rdcdigest/rdcdigest.py digest <capture.rdc | folder>... [--ps-list ShaderIndex.csv] [--all]
python tools/rdcdigest/rdcdigest.py draws --kept --blend additive        # or --shader / --texture / --marker / --target
python tools/rdcdigest/rdcdigest.py draw <capture id> <eid> [--cbuffers] [--json]
python tools/rdcdigest/rdcdigest.py texture <hash prefix> --png out.png [--mip N]   # static or dynamic
python tools/rdcdigest/rdcdigest.py contrib <capture id> <eid> --png out.png [--scale K] [--abs] [--full]
python tools/rdcdigest/rdcdigest.py postvs <capture id> <eid> [--attr TEXCOORD1] [--csv out.csv] [--group 4]
python tools/rdcdigest/rdcdigest.py dynamic <capture id>                  # scene colour/depth etc. kept draws read
python tools/rdcdigest/rdcdigest.py exposure <capture id>                 # 1x1 targets (eye adaptation) per write
python tools/rdcdigest/rdcdigest.py gpu <capture id> [--kept] [--top N]
python tools/rdcdigest/rdcdigest.py niagara <capture id> <eid> [--screen] [--attr dyn1] [--csv out.csv]   # a Niagara draw's particles
python tools/rdcdigest/rdcdigest.py stats                                 # store size, blobs shared across captures
```

Per capture, `captures/<id>/manifest.json` lists every draw and dispatch: event
id, marker path, counts, each stage's DXBC checksum (the same checksum UE
`ShaderIndex.csv` files carry) and md5, blend/depth-stencil/raster state
(shared tables), viewport and scissor, render and depth targets, every SRV with
its register, view format, size and content hash, samplers, every constant
buffer as raw bytes (`tables.cbdata`, once per content) plus decoded variables
when the shader kept its reflection names, the vertex input layout and the
vertex/index ranges the draw reads, and `gpu_us`. `final.png` is the swap buffer
the frame's last Present shows: a flip-model swap chain (D3D12) has two or three and presents a different one each
frame, so the buffer is the one the Present action names (until 2026-10-19 the first swap buffer was saved, a stale
image on all 50 OT0 captures; `digest --final-only` redoes just `final.png` and the manifest's `final` of a digested
capture, about 20 s each). The named buffer counts only when the frame wrote it before the Present: a D3D11
flip-model chain (Unity, WotR) draws the frame into buffer 457 while its Present names 458 as copy destination,
and saving 458 gave a black `final.png` (before 2026-10-24); then the swap buffer written last wins. Every capture so far presents an R10G10B10A2 swap chain, which `final.png` rounds to
8 bits; since 2026-10-20 `final.dds` beside it keeps the buffer's exact bits. `rt/` holds each colour target the kept draws write while depth
tested (effect passes, not UI or post) before the first and after the last of
them, as a PNG (8-bit, clamped) and a ZIP-compressed EXR with the exact values
(half targets stay half; depth as `Z` float32 + `S` stencil), plus the depth
buffer before each such pass, stored once per distinct content.

Blobs are content addressed and shared across captures: `blobs/textures/<md5>.dds`
(RenderDoc's DDS: native format, all mips and slices, BCn left compressed; typeless
written as UNORM, the view format is in the manifest), `blobs/meshes/<md5>.bin`,
`blobs/buffers/<md5>.bin` (buffer SRVs), `blobs/shaders/<checksum>.dxbc|.asm|.json`,
`blobs/postvs/<md5>.bin` and `blobs/dynamic/<md5>.exr|.png|.dds`.
They are written only for kept draws: blending enabled on a bound target, a
marker path matching `--marker-re` (effect/particle/Niagara/Cascade/... names),
or a pixel-shader checksum in `--ps-list` (a checksum list or a UE
`ShaderIndex.csv`); `--all` keeps every draw. TS captures have no markers, and
their masked effect materials draw with blending off, so pass the game's
`ShaderIndex.csv`: without it the blend rule misses them (89 of 240 effect
draws in the portal pilot). Hashes are recorded for every draw either way.

Digest version 2 adds, each on by default and recorded in `options`:

- **Contributions** (`--contrib depth|all|off`, default `depth`: kept draws with a
  depth target, i.e. scene passes, not UI/post). For each colour target, the
  draw's own change: after the draw minus before it (before = the last event
  that wrote the target, from RenderDoc's resource usage), cropped to the box of
  pixels whose bits changed, as a ZIP EXR in `captures/<id>/contrib/<eid>_<slot>.exr`
  (HALF channels; `--contrib-dtype float` for FLOAT) plus a PNG thumbnail of
  |change| (at most 128 px, white = the 99.5th percentile, `thumb_white`). The
  manifest row's `contrib` has the box, `before_eid`, changed pixels and the
  per-channel sum/min/max; a draw that changed nothing says `changed: false`.
  Half rounding adds up over a pass: summing the 120-127 half contributions of
  the TS portal's translucency pass rebuilt 97.4-99.2 % of its pixels bit for
  bit (largest error 0.27); with `--contrib-dtype float` (about 1.8x the size)
  every pixel came back exact. `--contrib-threshold T` shrinks each box to
  pixels changing by more than T.
- **Post-VS output** (`--postvs depth|all|off`, same default as contributions;
  `--postvs-cap MB` per draw, default 32): `GetPostVSData` VS out (and GS out,
  or DS out with tessellation) of every kept scene draw as `blobs/postvs/<md5>.bin`, with the index blob, instance stride, vertex
  count, RenderDoc's near/far guess and the layout (`tables.postvs_layout`:
  RenderDoc's D3D11 stream-out puts the position first, every element as 32-bit
  components). `postvs` prints each instance's (or `--group N` vertices') screen
  centre, size in pixels, z/w and w in the draw's viewport, and `--attr` one
  output (colour, UV...).
- **Dynamic textures** (`--no-dynamic`, `--dynamic-cap MB`, default 64):
  render targets, UAVs and depth that a draw reads (scene colour and depth copies,
  UE GPU-particle state, LUTs) get a content hash at every use and, for kept
  draws, a snapshot at the first kept draw that reads each distinct content:
  float and D32 formats as exact ZIP EXR (R11G11B10 as half, which holds it
  exactly), 8-bit 2D as PNG of the stored bytes, the rest (3D, mips, D24) as
  DDS. Depth-stencil snapshots are keyed by the depth plane: UE translucency
  rewrites stencil bits on every draw, so stencil-only changes reuse the
  snapshot. The SRV entry says `written_at` (the last write before the read)
  and `hash`; `dynamic <id>` lists them and `texture <hash>` decodes one.
- **Tiny targets**: every dynamic texture of at most 16 texels (the 1x1 UE eye
  adaptation, average luminance) has its value after each write in the frame,
  or at its first read when the frame does not write it. `exposure <id>` prints
  them; in UE 4.25+ the eye-adaptation x is the exposure multiplier.
- **GPU time** (`--no-counters`): `gpu_us` per event from `EventGPUDuration`.
  This is the replay machine (this PC's GPU under RenderDoc replay, one event at
  a time), not the game's frame timing; the manifest's `gpu` names the GPU.
  D3D12 captures (OT0) get none: the counter is offered but returns no results.
  Counters are fetched after every readback, because on D3D12 `FetchCounters`
  leaves the replay unable to read textures back (before 3c337d3 the OT0 digests
  silently lost every target dump and `final.png`).
- **`--rehash`** (off): hash a texture SRV at every use, not only the first, and
  store each new version for kept draws. Without it, an SRV whose texture
  RenderDoc's usage shows written since its first hash (CPU write, copy) is
  flagged `rewritten`, so a stale hash is visible; `counts.rewritten_srv_uses`
  totals them.
- **`--all-resources`** (off): the resources of every draw, not only kept ones (shaders,
  textures, buffers, meshes, and snapshots of the render targets it reads), while
  contributions, post-VS output and the `rt/` pass targets stay with the kept draws
  (`counts.resources_kept`, row `resources_kept`). This is what holds the inputs of the
  bloom, lighting, tonemap and UI passes. `--all` instead keeps every draw for
  everything, contributions and post-VS included.
- **`--buffer-cap MB`** (default 64): larger buffer SRVs are hashed only.
- **`--dedup`** (off): after digesting, a per-capture file whose bytes equal a blob or another
  file (e.g. `rt/<target>_after.exr` = the `blobs/dynamic` snapshot the next pass reads)
  becomes an NTFS hard link to it: 336 MB of one OT2 study capture store. Writers replace files
  rather than write in place, so a link is never written through.
- **`--compress`** (off, Windows): after digesting, `compact /exe:lzx` on every file of
  the store. Lossless and transparent: every reader opens the files as before.

The exact digest (2026-10-20) is
`--all-resources --contrib-dtype float --dynamic-cap 256 --buffer-cap 256 --dedup --compress`:
every SRV of every draw stored, contributions in float, nothing over the snapshot cap
(the largest so far, BD2's 8192x8192 R16 shadow maps, are 134 MB). Compressed, one
capture's store was 19 % of the `.rdc` (OT0), 47 % (BD2), 54 % (TS) and 112 % (OT2
study skill), against 14-34 % for the default digest.

Vertex blobs hold only the elements the draw reads: element 0 is
`first_element`, so index `i` reads element `i + base_vertex - first_element`;
per-instance slots start at `instance_offset`. Index blobs hold the draw's own
indices. Stripped shaders (UE cooks) have reflection names like `cb0_v3`; for
those only the raw bytes are kept, and `draw --cbuffers` prints them as float4
rows, or uint rows when they look like integers. On D3D12 a root constant buffer
has no size (RenderDoc reports the rest of UE's 4 MB upload heap), so it is read
at the shader's reflected block size, at most 64 KB without reflection; before
3c337d3 this made 3.6 GB manifests.

`texture --png` decodes with Pillow: identical to RenderDoc for BC7 and 8-bit
formats, but its BC1/BC4 decode differs from RenderDoc's by up to 6 levels.
`texture --png --via-renderdoc` opens the DDS blob itself in qrenderdoc (not
the capture) and matches PNGs earlier tasks saved from the captures bit for bit.

Build one incremental SQLite catalogue over all stores (the source stores stay read-only):

```bash
python tools/rdcdigest/rdcdigest.py index --root "<Exports>" --db out/rdcdigest-index/index.sqlite
python tools/rdcdigest/rdcdigest.py index --root "<Exports>" --root "<another root>" --rebuild
python tools/rdcdigest/rdcdigest.py --db out/rdcdigest-index/index.sqlite captures
python tools/rdcdigest/rdcdigest.py --db out/rdcdigest-index/index.sqlite draws --kept --shader a475c614
python tools/rdcdigest/rdcdigest.py --db out/rdcdigest-index/index.sqlite where 5cf4ea10
```

`--root` accepts several directories and store paths directly. The default database is
`out/rdcdigest-index/index.sqlite`; `--rebuild` clears the catalogue and indexes only the supplied
roots. Without it, newly discovered stores are added to previously indexed stores. A manifest with
unchanged nanosecond mtime and byte size is skipped; changed manifests replace their capture rows and
child rows, and deleted manifests remove them. Blob files are inventoried again on each run, one row
per file per store. A missing store is removed. Added/updated/removed/skipped captures and elapsed
seconds are printed. The `draws.vertices` column is the stored vertex input range count for indexed
draws (NULL when unavailable), and the draw's vertex count for non-indexed draws; `indices` retains
the manifest's draw count (`numIndices`, also used by RenderDoc for non-indexed draws). If a manifest
changes during the read, indexing fails and rolls back that run;
rerun after the digest finishes. Never put the database in a source store or under `Exports`.

All existing read commands accept `--db` in place of `--store`, before or after the command.
`draws` filters use SQLite; full draw details and buffers load the resolved manifest on demand.
`captures`, `draws`, and `stats` cover every indexed store (`stats` reports each store separately).
For a single store, output stays the same. A capture id found in two stores makes database commands
refuse with both paths: for example, indexing the older repo `out/rdcdigest` together with the Exports
stores can expose duplicate TS ids. Keep those catalogues separate, or supply non-overlapping roots;
the tool never chooses a duplicate silently. `where` accepts a hexadecimal hash or shader checksum
prefix and returns JSON lines with capture, store, event, stage, slot, kind and matched hash. It covers
all recorded uses, including hashes whose blob was not stored: SRV textures/buffers, shader checksum
and md5, vertex/index buffers (`ia`, slot -1 for the index buffer), and post-VS/GS buffers.

Scripts can import `digestlib` with `tools/rdcdigest` on `sys.path`. It opens SQLite read-only and
does not import RenderDoc or replay captures:

```python
import sys
sys.path.insert(0, 'tools/rdcdigest')
import digestlib

with digestlib.open('out/rdcdigest-index/index.sqlite') as d:
    captures = d.captures(game='OT2')  # also OT0, BD2, TS, or the exact Exports game directory
    capture = captures[0]['id']
    rows = d.draws(capture, kept=True, ps='9a3f')
    # Other filters: shader (any stage), texture, marker (regex), blend, target.
    # capture may also be a list of ids, or None for all captures.
    for row in rows:
        eid = row['eid']
        manifest_row = d.draw(capture, eid)
        cb = d.cbuffer(capture, eid, 'ps', 0)
        raw, float4, uint_rows = cb['raw'], cb['float4'], cb['uint_rows']
        decoded_variables = cb['decoded']  # None if reflection names were stripped
        mesh = d.mesh(capture, eid)
        post = d.postvs(capture, eid)  # optional stage='gs'
        contribution = d.contrib(capture, eid, slot=0)
    uses = d.where('5cf4ea10')
    texture = d.texture('5cf4ea10', mip=0, slice=0)
    pixels, format_name, size = texture['array'], texture['format'], texture['size']
    disk_path = d.texture_path('5cf4ea10')
```

`captures()` returns dictionaries for the indexed metadata (including the store, original `.rdc`
path/bytes, digest version/options, counts and manifest stat). `draws()` returns manifest draw
dictionaries with `capture` and `store` added; `draw()` returns the original manifest row as a dict.
`manifest(capture)` exposes the shared tables when needed. `cbuffer()` returns the exact raw bytes,
float4 tuples, a dictionary of uint4 rows keyed by row number using `draw --cbuffers`' integer rule,
and decoded variables if available. Buffer bytes remain in the manifest, not SQLite.

`texture()` returns a dict with an 8-bit NumPy array decoded like `texture --png`, format, `(width,
height)` and path. Float textures are clamped and depth normalised as in that command; use the returned
EXR path with `ddsio.read_exr` for raw float channels. PNG/EXR snapshots support only mip 0/slice 0.
Pillow's BC1/BC4 decode can differ from RenderDoc by up to 6 levels; BC7 and 8-bit formats match.
`texture_path()` returns a DDS/EXR/PNG filename, refuses ambiguous hash prefixes, and chooses the
first store in path order when the same hash is stored in several places.

`mesh()` returns `attributes` (NumPy arrays keyed by semantic), the original `indices` array (or
None), `layout`, and `element_indices` per semantic. The latter maps each draw index or instance to
its stored attribute row: vertex `i + base_vertex - first_element`, non-indexed
`vertex_offset + i - first_element`, instance `instance_offset + i // rate - first_element`.
Primitive-restart indices map to -1; zero-stride buffers always map to row 0. Apply these mappings
before indexing the attributes; vertex and instance attributes have different row counts. Scalar
and vector FLOAT/UINT/SINT/UNORM/SNORM formats and packed R10G10B10A2 UNORM/UINT are decoded;
other packed layouts raise an explicit error. `postvs()` returns the stored `(instances, vertices,
stride/4)` float32 array, layout, semantic arrays, entry metadata and `(pixel_x, pixel_y, z/w)` arrays,
using the same helpers as the CLI. `contrib()` returns a float32 array, channel names, box and original
entry. Missing/unkept data raises an error instead of replaying or inventing values. Use the API as
a context manager (or call `close()`).

`niagara` reads a Niagara sprite, mesh or ribbon draw's particle buffers. With reflection (UE54-game; no OT0 draw has a
Niagara VF) it finds the VF constant buffer and the buffers by name, and every sprite or mesh row is a draw instance. An
UE54-game sprite's stride, sorted-index offset and buffers are in `NiagaraSpriteVFLooseParameters`, and its rows go through
`SortedIndices`. A UE54-game mesh is drawn through GPUScene and its VS reads no `SortedIndices`: each instance's particle
index is its GPUScene custom data float 0 (InstanceIdOffset stream, `InstanceCulling_InstanceIdsBuffer`, the instance's
data0, then the last float4 of its payload; UE 5.4 primitive stride 42). Particle-buffer order is wrong for 419 of the
668 mesh draws checked against post-VS. When a piece is missing, `niagara` keeps particle order and prints a `NOTE`
saying why. Unwritten instance ids (0xFFFFFFFF) make the GPU draw particle 0 at every instance, and post-VS shows
exactly that. Checked against post-VS on every UE54-game draw (out/edits/rdcdigest-reflsorted-20261206/REPORT.md). A UE54-game
ribbon is one draw instance: its rows are the ribbon's points in order along it, the raw particle ids
`PackedPerRibbonDataByIndex[6]`..`[7]` (Start / LastParticleId) through `SortedIndices`, with the width in the scale
column and twist, facing, distance and the UV overrides under `--attr`; `--screen` gives each point the box of its
cross-section vertices (a ribbon's post-VS is per vertex; the vertices at interpolation step 0 of a particle id are the
cross-section there, found through the post-VS index buffer), so a flat ribbon's drawn width is hypot(w, h): the two
vertices unproject to exactly the row's Width apart on all 214 UE54-game draws checked, and their centre is the particle's
projected position (out/edits/rdcdigest-ribbonscreen-20261206/REPORT.md). Only CPU-built ribbons are read (388 of 598
draws, post-VS dynamic parameters exact on all 306 that have them): a GPU-built one (`IndirectDrawOutputOffset` set)
exits with the reason, because the replay re-runs the compute passes that write its index buffer and ribbon record and
they come back wrong (a record of inf and INT_MAX with LastParticleId 51043 against 34 sorted indices;
out/edits/rdcdigest-ribbons-20261206/REPORT.md). No UE56-game capture has a ribbon draw (8923 draws, 2026-12-06), so no
unreflected ribbon reader exists: a draw that binds the 232-byte 5.6 ribbon VF exits naming itself
(out/edits/rdcdigest-ue56ribbon-20261206/REPORT.md). UE56-game (UE 5.6.1, D3D12 SM 6.6) keeps no reflection: there it takes
the vertex-shader cbuffer whose size is the 5.6 `FNiagaraSpriteUniformParameters` (596 bytes) or
`FNiagaraMeshUniformParameters` (548), decodes it with the layout `tools/niagara/uelayout.py` derives from
`out/ue-src-5.6.1` (UE56-game profile), and takes the buffers by format: R32_FLOAT float data with R16_FLOAT half data in the
next register, then R32_UINT sorted indices. A sprite's stride and sorted-index offset come from its second buffer,
`FNiagaraSpriteVFLooseParameters`. Rows are the draw's instances, through `SortedIndices` as the 5.6 VS reads them, so
`--screen` joins each row with its own post-VS box. Checked on the skill M vortex capture (9960 eid 4967:
colour.w 0.4537, dyn1.w 0.1342, dyn3 (0.5, 1, 1, 0), the post-VS COLOR1.w / COLOR3.w / COLOR5) and against post-VS on
every UE56-game draw (out/edits/rdcdigest-ue56-niagara-20261206/REPORT.md). **Some UE56-game and UE54-game GPU emitters replay with a
fill pattern instead of particles** (one value in every float, or values on one step from an offset that is not a
multiple of it: 0.1, 1/7, down to 0.0005; NormalizedAge 8.56), and post-VS reads the same: `niagara` prints `WARNING:
... fill pattern` on them (109 of the 1786 UE56-game draws, all GPU sprites; 427 of the 987 UE54-game sprite draws that decode and
24 UE54-game mesh draws), and a `NOTE` when NormalizedAge leaves 0..1 (a renderer binding or a fill it misses). Date a capture
from draws without either line. Two more `NOTE` lines: **PixelCoverage** (473 UE54-game and 533 UE56-game sprite draws): the sprite
VS draws a sprite under 2 px enlarged to 2 px and under 1 px with the blended colour channels x coverage^2, so the drawn
colour (post-VS TEXCOORD0) is below the particle's and the `--screen` box is the enlarged quad; and **SystemLWCTile**,
when a world-space emitter sits in a non-zero large-world tile (world position = position + tile x 2097152; every
capture so far has tile 0, so positions print as stored).

Index/API tests run without RenderDoc:
`python tools/rdcdigest/test_rdcdigest.py --work out/tests/rdcdigest`.

Keep the `.rdc` for what a digest cannot hold: interactive shader debugging
(stepping a vertex or pixel, register values), arbitrary per-pixel history
(which draws touched a pixel; contributions cover kept draws only, by box),
targets at events other than the saved points (non-kept passes such as bloom
mips, UI, post), data of draws that were not kept (hashed only; rerun with
`--all` or a wider `--ps-list`), buffer SRVs over 64 MB, MSAA targets, and any
question nobody anticipated. The full v2 run (2026-10-19): 170
captures plus 2 byte-identical copies, 132 GB of `.rdc` -> 28.4 GB of stores, 21.5 %; 79 s per capture,
OT0 122 s.
Most of a store is full-resolution float images: target dumps, dynamic
snapshots and contributions are 87 % of it.

## Unreal readers

The Cascade and Niagara readers and study builders (`tools/cascade`, `tools/niagara`) are not part of this release.
