#!/usr/bin/env node
// Regression tests for tools/ingame (README § Testing). Node only, no packages.
//
//   node tools/ingame/test_ingame.js --work out/tests/ingame [--port 8931] [--no-chrome] [--project <game dir>]
//
// verdict: unit cases. compare: generated capture folders run through the real
// CLI. run: the real runner, server and headless Chrome against fake projects
// (one hangs, one throws, the rest post a canned result); no game is involved,
// so these are not live-game checks. --no-chrome skips the run cases.
// --project adds live cases in that game (read-only, stock animation 3): a clean
// run, then each failure path forced inside the real game (broken effect file,
// engine exception, engine error while the battle opens, page error, animation cut off by --max-frames and
// --capture-seconds), --max-frames counting game frames when browser frames
// run faster, a capture rerun over stale frames compared live, and
// --preload-id (the project must run plugins/ReactorEffectPreload.js).
// Every file goes under --work, in a fresh run-* folder.
const fs = require('fs'), path = require('path'), assert = require('assert');
const { spawnSync } = require('child_process');
const { verdict } = require('./verdict');

const argv = process.argv.slice(2), opts = {};
for (let i = 0; i < argv.length; i++) {
  if (argv[i] === '--no-chrome') opts.noChrome = true;
  else if (argv[i].startsWith('--')) opts[argv[i].slice(2)] = argv[++i];
}
if (!opts.work) { console.error('usage: test_ingame.js --work <dir> [--port N] [--no-chrome] [--project <game dir>]'); process.exit(2); }
const ROOT = path.resolve(__dirname, '..', '..');
const workRoot = path.resolve(opts.work);
for (const p of ['src', 'external', 'tests', 'tools']) {
  const s = path.join(ROOT, p);
  if (workRoot === ROOT || workRoot === s || workRoot.startsWith(s + path.sep)) { console.error('--work must be outside repository source folders'); process.exit(2); }
}
fs.mkdirSync(workRoot, { recursive: true });
const WORK = fs.mkdtempSync(path.join(workRoot, 'run-'));
const PORT = +(opts.port || 8931);
const node = (script, args) => spawnSync(process.execPath, [path.join(__dirname, script), ...args], { encoding: 'utf8', timeout: 300000 });

// ---- verdict -------------------------------------------------------------
const okTime = () => ({ tag: 't', cold: { requestToStartMs: 40, ended: true, loadErr: false }, warm: { requestToStartMs: 1, ended: true, loadErr: false }, errors: [], engineErrors: [], console: {} });
const okCap = (frames = 2, step = 1) => ({ tag: 'c', capture: { frames, ended: true, size: [2, 1], step }, errors: [], engineErrors: [], console: {}, sceneMean: [10, 10, 10] });

const cases = [];
const test = (name, fn) => cases.push([name, fn]);

test('verdict_pool_capacity', () => {
  for (const capacity of [4000, 32000]) {
    const r = okTime();
    Object.assign(r.cold, { instanceCapacity: capacity, peakLiveInstances: capacity - 1 });
    assert.strictEqual(verdict(r).status, 'ok');
    r.cold.peakLiveInstances++;
    assert.strictEqual(verdict(r).status, 'warn');
    assert.match(verdict(r).warnings.join(), /instance pool capacity reached/);
  }
  const r = okCap(); Object.assign(r.capture, { instanceCapacity: 4000, peakLiveInstances: 4000 });
  assert.strictEqual(verdict(r).status, 'warn');
});
test('page_reads_actual_idle_pool', () => {
  // The pool's capacity is its free count when idle (the most seen per context), so a custom
  // init(instanceMaxCount) is read as it is; peak live = that capacity minus the fewest free.
  const src = fs.readFileSync(path.join(__dirname, 'page.js'), 'utf8');
  const hook = src.slice(src.indexOf('  function hookEngine()'), src.indexOf('  // Mean colour'));
  for (const capacity of [4000, 12000]) {
    let rest = capacity;
    const P = { peakLive: 0, instanceCapacity: null, loads: {}, engineErrors: [], updMs: 0, renderMs: 0 };
    const ctx = { getRestInstancesCount: () => rest, drawHandle() {}, update() {} };
    const context = { P, window: {}, performance: { now: () => 0 }, SceneManager: { updateEffekseer() {} },
      EffectManager: {}, Graphics: { effekseer: ctx, _effekseerGL: {} } };
    require('vm').runInNewContext(hook + '; hookEngine();', context);
    ctx.update(1);                                  // idle: nothing alive yet
    assert.strictEqual(P.instanceCapacity, capacity);
    assert.strictEqual(P.peakLive, 0);
    rest -= 123; ctx.update(1);
    assert.strictEqual(P.peakLive, 123);
    rest = 0; ctx.update(1);
    assert.strictEqual(P.peakLive, capacity);
    assert.strictEqual(P.instanceCapacity, capacity);
  }
});
test('verdict_ok_time', () => assert.deepStrictEqual(verdict(okTime()), { status: 'ok', failures: [], warnings: [] }));
test('verdict_ok_capture', () => assert.strictEqual(verdict(okCap()).status, 'ok'));
test('verdict_missing_resource_fails', () => {
  // a --sub effect whose material is not in the project folder drew without it (2026-11-18)
  const r = { ...okCap(), missingEffectFiles: ['/effects/Edited/OT2/X/Materials/ot2o_Spark_a4c84be5.efkmat'] };
  assert.strictEqual(verdict(r).status, 'fail');
  assert.match(verdict(r).failures.join(), /effect resources not found \(1\): .*a4c84be5\.efkmat .*--map/);
  assert.strictEqual(verdict({ ...okCap(), missingEffectFiles: [] }).status, 'ok');
});
test('verdict_unused_override_fails', () => {
  const r = { ...okCap(), servedOverrides: ['/js/a.js'], unusedOverrides: ['/js/b.js'] };
  assert.strictEqual(verdict(r).status, 'fail');
  assert.match(verdict(r).failures.join(), /override\(s\) never requested: \/js\/b\.js/);
  assert.strictEqual(verdict({ ...okCap(), servedOverrides: ['/js/a.js'], unusedOverrides: [] }).status, 'ok');
});
test('verdict_timeout_fails', () => assert.strictEqual(verdict({ timeout: true }).status, 'fail'));
test('verdict_page_error_fails', () => assert.match(verdict({ pageError: 'Error: boom\n at x' }).failures[0], /page error: Error: boom$/));
test('verdict_engine_error_fails', () => assert.strictEqual(verdict({ ...okTime(), engineErrors: ['LoadError'] }).status, 'fail'));
// 2026-11-24: a material the GPU refused draws flat quads with no other sign (textureLod probes)
test('verdict_shader_error_fails', () => {
  const v = verdict({ ...okCap(), shaderErrors: ["compile: ERROR: 0:88: 'textureLod' : no matching overloaded function found  | tx3 = textureLod(efk_t5, uv, 0.0);"] });
  assert.strictEqual(v.status, 'fail');
  assert.match(v.failures.join(), /1 shader\(s\) failed to compile or link .*textureLod/);
  assert.strictEqual(verdict({ ...okCap(), shaderErrors: [] }).status, 'ok');
});
test('verdict_load_error_fails', () => assert.match(verdict({ ...okTime(), errors: ['effects/x.efkefc'] }).failures.join(), /load errors: effects\/x.efkefc/));
test('verdict_never_ended_fails', () => { const r = okTime(); r.cold.ended = false; assert.match(verdict(r).failures.join(), /cold play: animation did not end/); });
test('verdict_never_started_fails', () => { const r = okTime(); r.warm.requestToStartMs = null; r.warm.ended = false; assert.match(verdict(r).failures.join(), /warm play: animation never started/); });
test('verdict_reports_job_limits', () => {
  const r = okTime(); r.cold.ended = false; r.cold.frameLimit = 20;
  assert.match(verdict(r).failures.join(), /did not end within 20 game frames \(--max-frames\)/);
  const c = okCap(); c.capture.ended = false; c.capture.captureSeconds = 7;
  assert.match(verdict(c).failures.join(), /did not end within 7 s/);
  assert.match(verdict({ timeout: true, timeoutSeconds: 300 }).failures.join(), /timed out after 300 s/);
});
test('verdict_stalled_game_fails', () => { const r = okTime(); r.cold.ended = false; r.cold.stalled = true; assert.deepStrictEqual(verdict(r).failures, ['cold play: the game stopped updating (no new game frame for 600 browser frames)']); });
test('verdict_capture_not_ended_fails', () => { const r = okCap(); r.capture.ended = false; assert.strictEqual(verdict(r).status, 'fail'); });
// 2026-12-12: an aura that loops by design read INSTALL FAIL on every install: --endless
test('verdict_endless_not_ended_ok', () => {
  const r = { ...okTime(), endlessRequested: true }; r.cold.ended = false; r.warm.ended = false;
  assert.strictEqual(verdict(r).status, 'ok');
  const c = { ...okCap(), endlessRequested: true }; c.capture.ended = false;
  assert.strictEqual(verdict(c).status, 'ok');
});
test('verdict_endless_ended_warns', () => {
  const v = verdict({ ...okTime(), endlessRequested: true });
  assert.strictEqual(v.status, 'warn'); assert.match(v.warnings.join(), /cold play: --endless, but the animation ended/);
  const c = verdict({ ...okCap(), endlessRequested: true });
  assert.strictEqual(c.status, 'warn'); assert.match(c.warnings.join(), /capture: --endless, but the animation ended/);
});
test('verdict_endless_keeps_other_failures', () => {
  const r = { ...okTime(), endlessRequested: true, missingEffectFiles: ['/effects/Texture/x.png'] }; r.cold.ended = false; r.warm.ended = false;
  assert.match(verdict(r).failures.join(), /effect resources not found/);
  const s = { ...okTime(), endlessRequested: true }; s.cold.ended = false; s.cold.stalled = true;
  assert.match(verdict(s).failures.join(), /the game stopped updating/);
  const n = { ...okTime(), endlessRequested: true }; n.warm.requestToStartMs = null; n.warm.ended = false;
  assert.match(verdict(n).failures.join(), /warm play: animation never started/);
  const l = { ...okTime(), endlessRequested: true }; l.cold.loadErr = true; l.cold.ended = false;
  assert.match(verdict(l).failures.join(), /cold play: effect failed to load/);
});
test('verdict_capture_never_started_fails', () => assert.strictEqual(verdict(okCap(-1)).status, 'fail'));
test('verdict_empty_result_fails', () => assert.strictEqual(verdict({ tag: 'x' }).status, 'fail'));
test('verdict_load_pending_fails', () => {
  const r = okTime(); r.cold.loadPending = true; r.cold.requestToStartMs = null; r.cold.ended = false;
  assert.match(verdict(r).failures.join(), /cold play: effect never finished loading/);
  assert.match(verdict(r).failures.join(), /more than 1024 rendering nodes.*lint --strict/);
});
test('verdict_preload_timeout_warns', () => { const v = verdict({ ...okTime(), preload: { timedOut: true } }); assert.strictEqual(v.status, 'warn'); assert.deepStrictEqual(v.failures, []); });
test('verdict_hdr_float_needs_a_resolve', () => {
  // run.js --hdr-float reads the light buffer at the overlay's MSAA resolve: none seen means nothing was measured
  const r = { ...okCap(), hdrFloatRequested: true };
  assert.match(verdict(r).failures.join(), /--hdr-float: no HDR light-buffer resolve seen/);
  r.capture.hdrFloat = { frames: 0, blits: 0, size: null };
  assert.match(verdict(r).failures.join(), /no HDR light-buffer resolve seen/);
  r.capture.hdrFloat = { frames: 2, blits: 2, size: [640, 360], sizeChanged: true };
  assert.match(verdict(r).failures.join(), /changed size/);
  r.capture.hdrFloat.sizeChanged = false;
  assert.strictEqual(verdict(r).status, 'ok');
  // not asked for: no rule
  assert.strictEqual(verdict(okCap()).status, 'ok');
});
test('verdict_preload_id_needs_loaded_cold_play', () => {
  const r = { ...okTime(), preloadId: true };
  assert.match(verdict(r).failures.join(), /cold play: --preload-id, but the effect was not loaded before the cast/);
  r.cold.loadedBefore = true;
  assert.strictEqual(verdict(r).status, 'ok');
  // Without --preload-id an uncovered cast is the normal case, not a failure.
  assert.strictEqual(verdict(okTime()).status, 'ok');
});
test('verdict_overlay_without_scene_layer_fails', () => {
  const v = verdict({ ...okCap(), effekseerPath: 'overlay', overlayRequested: false, sceneLayer: false });
  assert.strictEqual(v.status, 'fail'); assert.match(v.failures.join(), /no Sprite_Animation\.SceneLayer.*restore js\//);
});
test('verdict_overlay_with_inactive_scene_layer_fails', () => {
  const v = verdict({ ...okTime(), effekseerPath: 'overlay', overlayRequested: false, sceneLayer: true });
  assert.strictEqual(v.status, 'fail'); assert.match(v.failures.join(), /SceneLayer inactive/);
});
test('seed_plays_sets_and_keeps_the_seed', () => {
  // run.js --seed: page.js seedPlays gives every play the seed, and keeps it over the engine's own call (HDR companions)
  const src = fs.readFileSync(path.join(__dirname, 'page.js'), 'utf8');
  const fn = src.slice(src.indexOf('  function seedPlays('), src.indexOf('  function hookEngine()'));
  const seen = [];
  class Handle { setRandomSeed(s) { seen.push(s); } }
  class Context { play() { return new Handle(); } }
  const ctx = new Context(), other = new Context();
  const rec = require('vm').runInNewContext(fn + '; seedPlays(ctx, 23);', { ctx });
  const h = ctx.play();
  h.setRandomSeed(12345);                         // the engine's companion seed: kept at 23
  other.play();                                   // a second context of the class (in-scene layer): seeded too
  assert.deepStrictEqual(seen, [23, 23, 23]);
  assert.deepStrictEqual({ ...rec }, { value: 23, plays: 2 });
});
test('draw_squares_are_where_the_engine_puts_them', () => {
  // Engine 20270101.1 slides the square over the screen for every effect; lookcheck.py edge kept testing the target's column
  const src = fs.readFileSync(path.join(__dirname, 'page.js'), 'utf8').replace(/\r\n/g, '\n');
  const fn = src.slice(src.indexOf('  function drawSquares('), src.indexOf('  async function capture('));
  const anim = {}, squares = (rect, canvas) => {
    class Sprite_Animation { effekseerScreenPosition() { return { x: 340, y: 354 }; } }
    Sprite_Animation.effekseerViewportSide = (h) => 2 * h;
    if (rect) Sprite_Animation.prototype.effekseerViewportRect = () => rect;
    const s = new Sprite_Animation(); s._animation = anim; s._targets = [{}];
    const Graphics = { width: 1280, height: 720, _effekseerCanvas: canvas };
    return JSON.parse(JSON.stringify(require('vm').runInNewContext(fn + '; drawSquares({}, ss, anim);', { Sprite_Animation, Graphics, ss: { _animationSprites: [s] }, anim })));
  };
  const full = { width: 1280, height: 720 }, target = { x: 340, y: 354 };   // the effect's own place, slid or not
  assert.deepStrictEqual(squares({ x: -380, y: -354, side: 1440 }, full), [{ x: 340, y: 354, half: 720, target }]);   // on the target
  assert.deepStrictEqual(squares({ x: -160, y: -354, side: 1440 }, full), [{ x: 560, y: 354, half: 720, target }]);   // slid
  assert.deepStrictEqual(squares({ x: -320, y: -708, side: 2880 }, { width: 2560, height: 1440 }), [{ x: 560, y: 354, half: 720, target }]);
  assert.deepStrictEqual(squares(null, full), [{ x: 340, y: 354, half: 720, target }]);                               // an older engine
});
test('verdict_seed_not_applied_fails', () => {
  assert.strictEqual(verdict({ ...okCap(), seedRequested: 11, seed: { value: 11, plays: 2 } }).status, 'ok');
  assert.match(verdict({ ...okCap(), seedRequested: 11, seed: { value: 11, plays: 0 } }).failures.join(), /--seed 11: no Effekseer play was seeded/);
  assert.match(verdict({ ...okCap(), seedRequested: 11, seed: null }).failures.join(), /--seed 11/);
  assert.strictEqual(verdict({ ...okCap(), seedRequested: null, seed: null }).status, 'ok');
});
test('verdict_overlay_asked_for_passes', () => assert.strictEqual(verdict({ ...okCap(), effekseerPath: 'overlay', overlayRequested: true, sceneLayer: true }).status, 'ok'));
test('verdict_scene_path_passes', () => assert.strictEqual(verdict({ ...okCap(), effekseerPath: 'scene', overlayRequested: false, sceneLayer: true }).status, 'ok'));
test('verdict_old_result_without_overlay_flag_passes', () => assert.strictEqual(verdict({ ...okCap(), effekseerPath: 'overlay' }).status, 'ok'));
test('verdict_console_error_warns',() => assert.strictEqual(verdict({ ...okTime(), console: { 'error: x': 2, 'warn: y': 1 } }).status, 'warn'));

test('backdrop_prepare_scales_any_size_and_cleans', () => {
  const src = fs.readFileSync(path.join(__dirname, 'run.js'), 'utf8');
  const fn = src.slice(src.indexOf('function backdropPrepare('), src.indexOf('const pairs ='));
  function makeEnv(readyNow, bw, bh) {
    let listener = null;
    const bm = {
      width: readyNow ? bw : 0,
      height: readyNow ? bh : 0,
      addLoadListener(cb) { if (readyNow) cb(this); else listener = cb; },
      finishLoad() { this.width = bw; this.height = bh; if (listener) listener(this); },
    };
    const battleField = { kind: 'battleField' };
    const baseSprite = {
      children: [{ kind: 'bg' }, battleField],
      addChildAt(child, idx) { this.children.splice(idx, 0, child); },
    };
    class Sprite { constructor(bitmap) { this.bitmap = bitmap; this.scale = { x: 1, y: 1 }; } }
    class Spriteset_Battle { createLowerLayer() { this._baseSprite = baseSprite; this._battleField = battleField; } }
    class Sprite_Battler { constructor() { this.visible = true; } update() {} }
    class Scene_Battle { constructor() { this._windowLayer = { visible: true }; } update() {} }
    const env = {
      Graphics: { width: 1280, height: 720 },
      ImageManager: { loadPicture(name) { assert.strictEqual(name, 'N2E_BG'); return bm; } },
      Sprite, Spriteset_Battle, Sprite_Battler, Scene_Battle,
    };
    return { env, bm, baseSprite, battleField };
  }
  // Ready 640x360 bitmap scales immediately to 2x2 and inserts right under _battleField; no clean leaves battlers/windows visible.
  const e1 = makeEnv(true, 640, 360);
  require('vm').runInNewContext(fn + '; eval(backdropPrepare(true, false));', e1.env);
  const ss1 = new e1.env.Spriteset_Battle(); ss1.createLowerLayer();
  const bfIdx1 = e1.baseSprite.children.indexOf(e1.battleField);
  assert.strictEqual(bfIdx1, 2);
  const sp1 = e1.baseSprite.children[bfIdx1 - 1];
  assert.deepStrictEqual([sp1.scale.x, sp1.scale.y], [2, 2]);
  const bat1 = new e1.env.Sprite_Battler(), sc1 = new e1.env.Scene_Battle();
  bat1.update(); sc1.update();
  assert.deepStrictEqual([bat1.visible, sc1._windowLayer.visible], [true, true]);

  // Async 320x180 bitmap scales to 4x4 once loaded; clean hides battlers and _windowLayer.
  const e2 = makeEnv(false, 320, 180);
  require('vm').runInNewContext(fn + '; eval(backdropPrepare(true, true));', e2.env);
  const ss2 = new e2.env.Spriteset_Battle(); ss2.createLowerLayer();
  const bfIdx2 = e2.baseSprite.children.indexOf(e2.battleField);
  const sp2 = e2.baseSprite.children[bfIdx2 - 1];
  assert.deepStrictEqual([sp2.scale.x, sp2.scale.y], [1, 1]);
  e2.bm.finishLoad();
  assert.deepStrictEqual([sp2.scale.x, sp2.scale.y], [4, 4]);
  const bat2 = new e2.env.Sprite_Battler(), sc2 = new e2.env.Scene_Battle();
  bat2.update(); sc2.update();
  assert.deepStrictEqual([bat2.visible, sc2._windowLayer.visible], [false, false]);
});

// ---- compare ---------------------------------------------------------------
// Two-pixel frames (8 bytes); record size [2, 1].
const px = (...v) => Buffer.from(v.flatMap((x) => [x, x, x, 255]));
let fixtureN = 0;
function fixture(caps) {
  const out = path.join(WORK, 'compare', String(++fixtureN).padStart(2, '0'));
  const lines = [];
  for (const [tag, c] of Object.entries(caps)) {
    if (c.frames) { fs.mkdirSync(path.join(out, tag), { recursive: true }); for (const [f, b] of Object.entries(c.frames)) fs.writeFileSync(path.join(out, tag, f + '.rgba'), b); }
    if (c.record !== null) lines.push(JSON.stringify({ ...okCap(Object.keys(c.frames || {}).length - 1), tag, ...(c.record || {}) }));
  }
  fs.mkdirSync(out, { recursive: true });
  fs.writeFileSync(path.join(out, 'results.jsonl'), lines.join('\n') + '\n');
  return out;
}
function compare(out, args, code) {
  const r = node('compare.js', ['--out', out, ...args]);
  assert.strictEqual(r.status, code, `exit ${r.status}, expected ${code}: ${r.stdout} ${r.stderr}`);
  return { stdout: r.stdout, report: code === 2 ? null : JSON.parse(fs.readFileSync(path.join(out, 'compare.json'), 'utf8')) };
}
const good = () => ({ frames: { f000: px(255, 255), f001: px(255, 255) } });

test('compare_identical_clean', () => {
  const { report } = compare(fixture({ base: good(), noise: good(), run: good() }), ['--base', 'base', '--noise', 'noise', 'run'], 0);
  assert.strictEqual(report.valid, true);
  assert.deepStrictEqual([report.runs.run.status, report.runs.run.worstPx, report.runs.run.frames], ['ok', 0, 2]);
});
test('compare_real_difference_counted', () => {
  const { report } = compare(fixture({ base: good(), run: { frames: { f000: px(0, 255), f001: px(0, 0) } } }), ['--base', 'base', 'run'], 0);
  assert.deepStrictEqual([report.runs.run.worstPx, report.runs.run.worstFrame, report.runs.run.totalPx], [2, 'f001', 3]);
});
test('compare_threshold_respected', () => {
  const { report } = compare(fixture({ base: good(), run: { frames: { f000: px(250, 255), f001: px(255, 255) } } }), ['--base', 'base', '--threshold', '8', 'run'], 0);
  assert.strictEqual(report.runs.run.totalPx, 0);
});
// The reported defect: one white pixel against an empty buffer counted 0 differences.
test('compare_empty_frames_unusable', () => {
  const { stdout, report } = compare(fixture({ base: good(), run: { frames: { f000: Buffer.alloc(0), f001: Buffer.alloc(0) } } }), ['--base', 'base', 'run'], 1);
  assert.strictEqual(report.valid, false);
  assert.deepStrictEqual([report.runs.run.status, report.runs.run.worstPx, report.runs.run.totalPx], ['UNUSABLE', null, null]);
  assert.match(stdout, /run\s+UNUSABLE: f000: empty frame file/);
});
test('compare_truncated_frame_unusable', () => {
  const { report } = compare(fixture({ base: good(), run: { frames: { f000: px(0), f001: px(255, 255) } } }), ['--base', 'base', 'run'], 1);
  assert.match(report.runs.run.problems.join(), /f000: 4 bytes, expected 8/);
});
test('compare_partial_pixel_unusable', () => {
  const { report } = compare(fixture({ base: good(), run: { frames: { f000: Buffer.alloc(7), f001: px(255, 255) } } }), ['--base', 'base', 'run'], 1);
  assert.match(report.runs.run.problems.join(), /7 bytes is not whole RGBA pixels/);
});
test('compare_size_disagrees_with_base_unusable', () => {
  const big = { frames: { f000: px(1, 1, 1), f001: px(1, 1, 1) }, record: { capture: { frames: 1, ended: true, size: [3, 1], step: 1 } } };
  const { report } = compare(fixture({ base: good(), run: big }), ['--base', 'base', 'run'], 1);
  assert.match(report.runs.run.problems.join(), /frame size 12 bytes differs from the base's 8/);
});
test('compare_lost_frame_unusable', () => {
  // The record says frames 0..1 were captured; f001 never reached the disk.
  const { report } = compare(fixture({ base: good(), run: { frames: { f000: px(255, 255) }, record: { capture: { frames: 1, ended: true, size: [2, 1], step: 1 } } } }), ['--base', 'base', 'run'], 1);
  assert.match(report.runs.run.problems.join(), /1 captured frame\(s\) missing on disk \(f001\)/);
});
test('compare_stale_extra_frame_unusable', () => {
  const run = { frames: { f000: px(255, 255), f001: px(255, 255), f002: px(0, 0) }, record: { capture: { frames: 1, ended: true, size: [2, 1], step: 1 } } };
  const { report } = compare(fixture({ base: good(), run }), ['--base', 'base', 'run'], 1);
  assert.match(report.runs.run.problems.join(), /1 frame file\(s\) the record does not account for.*f002/);
});
test('compare_no_frames_unusable', () => {
  const { report } = compare(fixture({ base: good(), run: { frames: {}, record: { capture: { frames: -1, ended: false, size: [2, 1], step: 1 } } } }), ['--base', 'base', 'run'], 1);
  assert.match(report.runs.run.problems.join(), /no frame files/);
});
test('compare_missing_folder_unusable', () => {
  const { report } = compare(fixture({ base: good() }), ['--base', 'base', 'ghost'], 1);
  assert.match(report.runs.ghost.problems.join(), /no results.jsonl record.*no capture folder/);
});
test('compare_no_record_unusable', () => {
  const { report } = compare(fixture({ base: good(), run: { ...good(), record: null } }), ['--base', 'base', 'run'], 1);
  assert.match(report.runs.run.problems.join(), /no results.jsonl record/);
});
test('compare_allow_unrecorded_accepted_with_warning', () => {
  const { stdout, report } = compare(fixture({ base: good(), run: { ...good(), record: null } }), ['--base', 'base', '--allow-unrecorded', 'run'], 0);
  assert.deepStrictEqual([report.runs.run.status, report.runs.run.worstPx], ['ok', 0]);
  assert.match(report.runs.run.warnings.join(), /no results.jsonl record: whether the run reached its end/);
  assert.match(stdout, /WARNING: no results.jsonl record/);
});
test('compare_allow_unrecorded_lost_frame_inferred', () => {
  // Step 2 inferred from f000 f002 f006: f004 is missing.
  const four = (v) => ({ f000: px(v, v), f002: px(v, v), f004: px(v, v), f006: px(v, v) });
  const run = { frames: { f000: px(255, 255), f002: px(255, 255), f006: px(255, 255) }, record: null };
  const { report } = compare(fixture({ base: { frames: four(255) }, run }), ['--base', 'base', '--allow-unrecorded', 'run'], 1);
  assert.match(report.runs.run.problems.join(), /1 captured frame\(s\) missing on disk \(f004\)/);
});
test('compare_allow_unrecorded_shorter_unusable', () => {
  // Without a record a shorter capture may have been cut off: not a LENGTH DIFFERS result.
  const { report } = compare(fixture({ base: good(), run: { frames: { f000: px(255, 255) }, record: null } }), ['--base', 'base', '--allow-unrecorded', 'run'], 1);
  assert.match(report.runs.run.problems.join(), /length differs from the base and run has no record/);
});
test('compare_allow_unrecorded_bad_name_unusable', () => {
  const { report } = compare(fixture({ base: good(), run: { frames: { f000: px(255, 255), f001: px(255, 255), frame2: px(1, 1) }, record: null } }), ['--base', 'base', '--allow-unrecorded', 'run'], 1);
  assert.match(report.runs.run.problems.join(), /unexpected frame file name\(s\) frame2/);
});
test('compare_failed_job_unusable', () => {
  const { report } = compare(fixture({ base: good(), run: { ...good(), record: { capture: { frames: 1, ended: false, size: [2, 1], step: 1 } } } }), ['--base', 'base', 'run'], 1);
  assert.match(report.runs.run.problems.join(), /job failed: capture: animation did not end/);
});
test('compare_backdrop_unusable', () => {
  const { report } = compare(fixture({ base: good(), run: { ...good(), record: { sceneMean: [90, 10, 10] } } }), ['--base', 'base', 'run'], 1);
  assert.deepStrictEqual([report.runs.run.status, report.runs.run.backdrop], ['UNUSABLE', 'DIFFERENT']);
});
test('compare_base_unusable_voids_all', () => {
  const { report } = compare(fixture({ base: { frames: { f000: Buffer.alloc(0), f001: px(255, 255) } }, run: good() }), ['--base', 'base', 'run'], 1);
  assert.strictEqual(report.baseProblems.length > 0, true);
  assert.deepStrictEqual([report.runs.run.status, report.runs.run.worstPx], ['UNUSABLE', null]);
});
test('compare_empty_noise_unusable', () => {
  const { stdout, report } = compare(fixture({ base: good(), noise: { frames: { f000: Buffer.alloc(0), f001: Buffer.alloc(0) } }, run: good() }), ['--base', 'base', '--noise', 'noise', 'run'], 1);
  assert.deepStrictEqual([report.noiseFloor.status, report.noiseFloor.worstPx], ['UNUSABLE', null]);
  assert.match(stdout, /noise floor \(noise\) UNUSABLE/);
  // The run itself is fine; it just gets no above-noise verdict.
  assert.deepStrictEqual([report.runs.run.status, report.runs.run.framesAboveNoise], ['ok', null]);
});
test('compare_noise_length_mismatch_unusable', () => {
  const noise = { frames: { f000: px(255, 255) } };
  const { report } = compare(fixture({ base: good(), noise, run: good() }), ['--base', 'base', '--noise', 'noise', 'run'], 1);
  assert.match(report.noiseFloor.problems.join(), /noise run has 1 frame\(s\), base has 2/);
});
test('compare_length_differs_reported_not_counted', () => {
  // Both captures are complete; the edit simply ends one frame sooner.
  const { stdout, report } = compare(fixture({ base: good(), run: { frames: { f000: px(255, 255) } } }), ['--base', 'base', 'run'], 0);
  assert.deepStrictEqual([report.runs.run.status, report.runs.run.framesOnlyInBase, report.runs.run.frames], ['LENGTH DIFFERS', ['f001'], 1]);
  assert.match(stdout, /LENGTH DIFFERS: 1 frame\(s\) only in base/);
});
test('compare_above_noise', () => {
  const big = (v) => Buffer.from(Array.from({ length: 300 }, () => [v, v, v, 255]).flat());
  const cap = { capture: { frames: 0, ended: true, size: [300, 1], step: 1 } };
  const { report } = compare(fixture({ base: { frames: { f000: big(255) }, record: cap }, noise: { frames: { f000: big(255) }, record: cap }, run: { frames: { f000: big(0) }, record: cap } }), ['--base', 'base', '--noise', 'noise', 'run'], 0);
  assert.deepStrictEqual(report.runs.run.framesAboveNoise, ['f000']);
});
test('compare_noise_floor_alone', () => {
  const { stdout, report } = compare(fixture({ base: good(), noise: good() }), ['--base', 'base', '--noise', 'noise'], 0);
  assert.deepStrictEqual([report.noiseFloor.status, report.noiseFloor.worstPx], ['ok', 0]);
  assert.match(stdout, /noise floor \(noise\): worst 0 px/);
});
test('compare_usage_errors', () => {
  const out = fixture({ base: good() });
  for (const args of [['run'], ['--base', 'base'], ['--base', 'base', '--threshold', '-1', 'run']]) {
    const r = node('compare.js', ['--out', out, ...args]);
    assert.strictEqual(r.status, 2, `exit ${r.status} for ${args.join(' ')}`);
  }
});

// ---- run.js under headless Chrome --------------------------------------------
function project(name, body) {
  const dir = path.join(WORK, 'projects', name);
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, 'index.html'), `<html><body>${body}</body></html>`);
  return dir;
}
const postResult = (r) => `<script>fetch('/__result', { method: 'POST', body: JSON.stringify(${JSON.stringify(r)}) });</script>`;
function runjs(name, proj, args, code) {
  const out = path.join(WORK, 'run', name);
  const r = node('run.js', ['--project', proj, '--out', out, '--port', String(PORT), ...args]);
  assert.strictEqual(r.status, code, `exit ${r.status}, expected ${code}: ${r.stdout} ${r.stderr}`);
  const lines = fs.readFileSync(path.join(out, 'results.jsonl'), 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l));
  return { stdout: r.stdout, lines };
}
if (!opts.noChrome) {
  test('run_timeout_exits_1', () => {
    const { stdout, lines } = runjs('timeout', project('hang', 'no game here'), ['--ids', '1', '--timeout', '6'], 1);
    assert.deepStrictEqual([lines[0].status, lines[0].timeout], ['fail', true]);
    assert.match(stdout, /INGAME: 1 job\(s\), 0 ok, 0 warn, 1 failed/);
  });
  test('run_page_error_exits_1', () => {
    const { lines } = runjs('page-error', project('throw', '<script>setTimeout(function () { throw new Error("fake boom"); }, 1500);</script>'), ['--ids', '1', '--timeout', '60'], 1);
    assert.strictEqual(lines[0].status, 'fail');
    assert.match(lines[0].failures[0], /page error: .*fake boom/);
  });
  test('run_independent_jobs_all_finish', () => {
    const jobs = path.join(WORK, 'jobs-two.json');
    fs.writeFileSync(jobs, JSON.stringify([{ tag: 'first', id: 1 }, { tag: 'second', id: 2 }]));
    const { lines } = runjs('two-jobs', project('hang2', 'no game here'), ['--jobs', jobs, '--timeout', '5'], 1);
    assert.deepStrictEqual(lines.map((l) => [l.tag, l.status]), [['first', 'fail'], ['second', 'fail']]);
  });
  test('run_canned_ok_exits_0', () => {
    const { lines } = runjs('ok', project('ok', postResult(okTime())), ['--ids', '1', '--timeout', '60'], 0);
    assert.deepStrictEqual([lines[0].status, lines[0].failures, lines[0].warnings], ['ok', [], []]);
  });
  test('run_canned_warning_exits_0', () => {
    const { stdout, lines } = runjs('warn', project('warn', postResult({ ...okTime(), preload: { requested: [], readyMs: 5, timedOut: true } })), ['--ids', '1', '--timeout', '60'], 0);
    assert.strictEqual(lines[0].status, 'warn');
    assert.match(stdout, /=> WARN: preload plugin timed out/);
  });
  test('run_canned_never_ended_exits_1', () => {
    const r = okTime(); r.cold.ended = false;
    const { lines } = runjs('never-ended', project('never', postResult(r)), ['--ids', '1', '--timeout', '60'], 1);
    assert.match(lines[0].failures.join(), /cold play: animation did not end within 3000 game frames/);
  });
  // The page echoes the job it was given, so the flag's path from the CLI and a
  // jobs file to page.js is checked without a game.
  const echoJob = (cold) => `<script>fetch('/__job.json').then((r) => r.json()).then((j) => {
    const r = ${JSON.stringify(okTime())}; delete r.tag; r.preloadId = j.preloadId; Object.assign(r.cold, ${JSON.stringify(cold)});
    fetch('/__result', { method: 'POST', body: JSON.stringify(r) }); });</script>`;
  test('run_preload_id_flag_reaches_page', () => {
    const { stdout, lines } = runjs('preload-id', project('preload', echoJob({ loadedBefore: true, worstFrameDuringLoadMs: 6 })), ['--ids', '1', '--preload-id', '--timeout', '60'], 0);
    assert.deepStrictEqual([lines[0].tag, lines[0].preloadId, lines[0].status], ['time-1-pre', true, 'ok']);
    assert.match(stdout, /freeze 6 ms \(preloaded\)/);
  });
  test('run_without_preload_id_says_not_preloaded', () => {
    const { stdout, lines } = runjs('no-preload-id', project('nopreload', echoJob({ loadedBefore: false, worstFrameDuringLoadMs: 250 })), ['--ids', '1', '--timeout', '60'], 0);
    assert.deepStrictEqual([lines[0].tag, lines[0].preloadId, lines[0].status], ['time-1', false, 'ok']);
    assert.match(stdout, /freeze 250 ms \(not preloaded\)/);
  });
  test('run_jobs_file_preload_id_not_loaded_fails', () => {
    const jobs = path.join(WORK, 'jobs-preload.json');
    fs.writeFileSync(jobs, JSON.stringify([{ tag: 'pre', id: 1, preloadId: true }]));
    const { lines } = runjs('preload-jobs', project('preload-miss', echoJob({ loadedBefore: false })), ['--jobs', jobs, '--timeout', '60'], 1);
    assert.deepStrictEqual([lines[0].preloadId, lines[0].status], [true, 'fail']);
    assert.match(lines[0].failures.join(), /--preload-id, but the effect was not loaded/);
  });
  test('run_override_never_requested_fails', () => {
    // 2026-12-03: from Git Bash "/js/x.js=..." arrived as "C:/Program Files/Git/js/x.js=...", matched no URL, and the
    // run played the project's own file with status ok (out/edits/ingame-override-guard-20261203).
    const file = path.join(WORK, 'projects', 'override-stand-in.js');
    fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, '// stand-in');
    const page = `<script>fetch('/js/used.js').then(() => fetch('/__result', { method: 'POST', body: JSON.stringify(${JSON.stringify(okTime())}) }));</script>`;
    const proj = project('override', page);
    const ok = runjs('override-used', proj, ['--ids', '1', '--timeout', '60', '--override', '/js/used.js=' + file], 0);
    assert.deepStrictEqual([ok.lines[0].status, ok.lines[0].servedOverrides, ok.lines[0].unusedOverrides], ['ok', ['/js/used.js'], []]);
    const bad = runjs('override-unused', proj, ['--ids', '1', '--timeout', '60', '--override', '/js/used.js=' + file, '--override', '/js/never.js=' + file], 1);
    assert.strictEqual(bad.lines[0].status, 'fail');
    assert.match(bad.lines[0].failures.join(), /override\(s\) never requested: \/js\/never\.js/);
  });
  test('run_bad_override_usage_exit_2', () => {
    const proj = project('override-usage', 'no game here');
    const file = path.join(WORK, 'projects', 'override-stand-in.js');
    fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, '// stand-in');
    for (const [arg, why] of [['C:/Program Files/Git/js/x.js=' + file, /MSYS_NO_PATHCONV=1/], ['js/x.js=' + file, /not a URL path/],
      ['/js/x.js=' + path.join(WORK, 'projects', 'no-such-file.js'), /file not found/]]) {
      const r = node('run.js', ['--project', proj, '--out', path.join(WORK, 'run', 'override-usage'), '--port', String(PORT), '--ids', '1', '--override', arg]);
      assert.strictEqual(r.status, 2, `exit ${r.status} for ${arg}`);
      assert.match(r.stderr, why, arg);
    }
  });
  test('run_bad_limits_usage_exit_2', () => {
    const proj = project('limits', 'no game here');
    for (const args of [['--max-frames', '0'], ['--capture-seconds', 'x'], ['--timeout', '-5']]) {
      const r = node('run.js', ['--project', proj, '--out', path.join(WORK, 'run', 'limits'), '--port', String(PORT), '--ids', '1', ...args]);
      assert.strictEqual(r.status, 2, `exit ${r.status} for ${args.join(' ')}`);
    }
  });
  test('run_backdrop_usage_exit_2', () => {
    const proj = project('backdrop-usage', 'no game here');
    const bgFile = path.join(WORK, 'projects', 'bg-test.png');
    fs.mkdirSync(path.dirname(bgFile), { recursive: true }); fs.writeFileSync(bgFile, 'png-bytes');
    for (const [args, why] of [
      [['--backdrop', path.join(WORK, 'projects', 'missing-bg.png')], /--backdrop: file not found/],
      [['--backdrop', path.dirname(bgFile)], /--backdrop: file not found/],
      [['--backdrop', bgFile, '--override', '/img/pictures/N2E_BG.png=' + bgFile], /--backdrop conflicts with --override \/img\/pictures\/N2E_BG\.png/],
    ]) {
      const r = node('run.js', ['--project', proj, '--out', path.join(WORK, 'run', 'backdrop-usage'), '--port', String(PORT), '--ids', '1', ...args]);
      assert.strictEqual(r.status, 2, `exit ${r.status} for ${args.join(' ')}`);
      assert.match(r.stderr, why, args.join(' '));
    }
  });
  test('run_backdrop_served_ok_and_unserved_fails', () => {
    const bgFile = path.join(WORK, 'projects', 'backdrop-sample.png');
    const payload = Buffer.from('FAKE_PNG_BACKDROP_DATA');
    fs.mkdirSync(path.dirname(bgFile), { recursive: true }); fs.writeFileSync(bgFile, payload);
    const noFetchProj = project('backdrop-nofetch', postResult(okCap()));
    const bad = runjs('backdrop-unserved', noFetchProj, ['--ids', '1', '--mode', 'capture', '--timeout', '60', '--backdrop', bgFile], 1);
    assert.strictEqual(bad.lines[0].status, 'fail');
    assert.deepStrictEqual(bad.lines[0].unusedOverrides, ['/img/pictures/N2E_BG.png']);
    assert.match(bad.lines[0].failures.join(), /override\(s\) never requested: \/img\/pictures\/N2E_BG\.png/);

    const fetchPage = `<script>Promise.all([
      fetch('/__job.json').then((r) => r.json()),
      fetch('/img/pictures/N2E_BG.png').then((r) => r.arrayBuffer()),
    ]).then(([j, buf]) => {
      const bytes = Array.from(new Uint8Array(buf));
      const r = ${JSON.stringify(okCap())}; delete r.tag;
      r.gotPrepare = j.prepare || ''; r.gotBackdropBytes = bytes;
      fetch('/__result', { method: 'POST', body: JSON.stringify(r) });
    });</script>`;
    const fetchProj = project('backdrop-fetch', fetchPage);
    const ok = runjs('backdrop-served', fetchProj, ['--ids', '1', '--mode', 'capture', '--timeout', '60', '--backdrop', bgFile, '--backdrop-clean'], 0);
    assert.deepStrictEqual([ok.lines[0].status, ok.lines[0].servedOverrides, ok.lines[0].unusedOverrides, ok.lines[0].backdropClean],
      ['ok', ['/img/pictures/N2E_BG.png'], [], true]);
    assert.strictEqual(ok.lines[0].backdrop, path.resolve(bgFile));
    assert.deepStrictEqual(ok.lines[0].gotBackdropBytes, Array.from(payload));
    assert.match(ok.lines[0].gotPrepare, /Spriteset_Battle\.prototype\.createLowerLayer/);
    assert.match(ok.lines[0].gotPrepare, /Sprite_Battler\.prototype\.update/);
    assert.match(ok.lines[0].gotPrepare, /Scene_Battle\.prototype\.update/);

    const jobsFile = path.join(WORK, 'jobs-backdrop.json');
    fs.writeFileSync(jobsFile, JSON.stringify([{ tag: 'bg-job', id: 1, mode: 'capture', backdrop: bgFile, backdropClean: true }]));
    const jobRes = runjs('backdrop-jobs', fetchProj, ['--jobs', jobsFile, '--timeout', '60'], 0);
    assert.deepStrictEqual([jobRes.lines[0].tag, jobRes.lines[0].status, jobRes.lines[0].servedOverrides, jobRes.lines[0].backdropClean],
      ['bg-job', 'ok', ['/img/pictures/N2E_BG.png'], true]);
    assert.strictEqual(jobRes.lines[0].backdrop, path.resolve(bgFile));
  });
  test('run_capture_clears_stale_frames', () => {
    // An earlier, longer run of the same tag left f099; run.js removes only its own frame files.
    const out = path.join(WORK, 'run', 'stale');
    fs.mkdirSync(path.join(out, 'capture-1'), { recursive: true });
    for (const f of ['f099.rgba', 'shot-f099.jpg', 'notes.txt']) fs.writeFileSync(path.join(out, 'capture-1', f), 'old');
    const { stdout, lines } = runjs('stale', project('cap', postResult(okCap(0))), ['--ids', '1', '--mode', 'capture', '--timeout', '60'], 0);
    assert.strictEqual(lines[0].clearedStaleFrames, 2);
    assert.deepStrictEqual(fs.readdirSync(path.join(out, 'capture-1')), ['notes.txt']);
    assert.match(stdout, /deleted 2 frame file\(s\) left by an earlier run of this tag/);
  });
}

// ---- live: run.js and compare.js in a real game ------------------------------
if (opts.project && !opts.noChrome) {
  const P = path.resolve(opts.project);
  const ID = '3';
  test('live_clean_run_ok', () => {
    const { lines } = runjs('live-ok', P, ['--ids', ID], 0);
    assert.deepStrictEqual([lines[0].status, lines[0].cold.ended, lines[0].warm.ended], ['ok', true, true]);
  });
  test('live_broken_effect_file_fails', () => {
    const anims = JSON.parse(fs.readFileSync(path.join(P, 'data', 'Animations.json'), 'utf8'));
    const broken = path.join(WORK, 'broken.efkefc');
    fs.writeFileSync(broken, 'SKFE this is not an effect');
    const { lines } = runjs('live-broken', P, ['--ids', ID, '--sub', `${anims[+ID].effectName}.efkefc=${broken}`, '--max-frames', '300'], 1);
    assert.strictEqual(lines[0].status, 'fail');
    assert.match(lines[0].failures.join(), /cold play: effect never finished loading/);
  });
  test('live_engine_exception_fails', () => {
    const { lines } = runjs('live-engine', P, ['--ids', ID, '--warmup', '0', '--max-frames', '300',
      '--prepare', 'Sprite_Animation.prototype.update = function () { throw new Error("injected engine error"); };'], 1);
    assert.match(lines[0].failures.join(), /engine error/);
    assert.match(lines[0].engineErrors.join(), /injected engine error/);
    // The exception stops the game loop: the game-frame limits cannot trip, the stall guard must.
    assert.ok(lines[0].cold.stalled, JSON.stringify(lines[0].cold));
  });
  test('live_shader_error_fails', () => {
    // 2026-11-24: a shader the GPU refuses is recorded by page.js's compileShader hook, with the offending line
    const bad = 'precision mediump float; void main() { gl_FragColor = textureLod(undefinedSampler, vec2(0.0), 0.0); }';
    const { lines } = runjs('live-shader', P, ['--ids', ID, '--max-frames', '300', '--prepare',
      `(function () { const c = document.createElement('canvas'), gl = c.getContext('webgl'); const s = gl.createShader(gl.FRAGMENT_SHADER); gl.shaderSource(s, ${JSON.stringify(bad)}); gl.compileShader(s); })();`], 1);
    assert.strictEqual(lines[0].status, 'fail');
    assert.match(lines[0].failures.join(), /1 shader\(s\) failed to compile or link/);
    assert.match(lines[0].shaderErrors.join(), /compile: ERROR: .*\| precision mediump float/);
  });
  test('live_page_error_fails', () => {
    const { lines } = runjs('live-page', P, ['--ids', ID, '--prepare', 'throw new Error("injected prepare error");'], 1);
    assert.match(lines[0].failures.join(), /page error: .*injected prepare error/);
  });
  // 2026-12-15: VisuStella's BattleCore reads the map while the battle opens; started from the title there was none.
  test('live_battle_that_reads_the_map_plays', () => {
    const reads = 'const b1 = Game_Map.prototype.battleback1Name; Game_Map.prototype.battleback1Name = function () { $gamePlayer.regionId(); return b1.call(this); };';
    const { lines } = runjs('live-map', P, ['--ids', ID, '--prepare', reads], 0);
    assert.deepStrictEqual([lines[0].status, lines[0].cold.ended], ['ok', true]);
  });
  test('live_engine_error_at_battle_start_says_so', () => {
    const t0 = Date.now();
    const { lines } = runjs('live-battlestop', P, ['--ids', ID, '--prepare',
      'Spriteset_Battle.prototype.update = function () { throw new Error("injected battle start error"); };'], 1);
    assert.match(lines[0].failures.join(), /page error: .*stopped while the battle opened.*injected battle start error/);
    assert.ok(!lines[0].timeout && Date.now() - t0 < 120000, 'the job waited for its timeout');
  });
  test('live_max_frames_cut_off_fails', () => {
    const { lines } = runjs('live-maxframes', P, ['--ids', ID, '--max-frames', '20'], 1);
    assert.match(lines[0].failures.join(), /cold play: animation did not end within 20 game frames/);
  });
  // the same cut-off with --endless: the run passes, and the result says it was asked for
  test('live_endless_cut_off_ok', () => {
    const { lines } = runjs('live-endless', P, ['--ids', ID, '--max-frames', '20', '--endless'], 0);
    assert.strictEqual(lines[0].endlessRequested, true);
    assert.strictEqual(lines[0].status, 'ok', JSON.stringify(lines[0].failures.concat(lines[0].warnings)));
  });
  // --max-frames counts game frames, not browser frames. Dropping every other
  // update gives two browser frames per game frame (as a 120 Hz display does);
  // a limit just above the animation's length in game frames must still let it end.
  test('live_max_frames_counts_game_frames', () => {
    const base = runjs('live-gf-base', P, ['--ids', ID, '--warmup', '0'], 0).lines[0];
    const len = base.cold.gameFrames;
    assert.ok(len > 20, `stock animation ${ID} plays ${len} game frames`);
    const halve = 'const o = SceneManager.determineRepeatNumber; let k = 0; SceneManager.determineRepeatNumber = function (d) { const r = o.call(this, d); return k++ % 2 ? 0 : r; };';
    const { lines } = runjs('live-gf-slow', P, ['--ids', ID, '--warmup', '0', '--max-frames', String(len + 10), '--prepare', halve], 0);
    const c = lines[0].cold;
    assert.deepStrictEqual([lines[0].status, c.ended, c.frameLimitUnit], ['ok', true, 'game'], lines[0].failures.join());
    assert.ok(c.browserFrames >= 1.8 * c.gameFrames, `${c.browserFrames} browser frames for ${c.gameFrames} game frames: the slowdown did not take`);
  });
  test('live_capture_cut_off_unusable', () => {
    const { lines } = runjs('live-capcut', P, ['--ids', ID, '--mode', 'capture', '--capture-seconds', '0.3'], 1);
    assert.match(lines[0].failures.join(), /capture: animation did not end within 0.3 s/);
    const r = node('compare.js', ['--out', path.join(WORK, 'run', 'live-capcut'), '--base', `capture-${ID}`, `capture-${ID}`]);
    assert.strictEqual(r.status, 1, r.stdout);
    assert.match(r.stdout, /UNUSABLE: job failed: capture: animation did not end/);
  });
  // Both cases of the first-cast freeze: --preload-id must leave the effect
  // loaded before the cold play (the plugin's extraIds), and fail loudly when
  // the project does not run the plugin instead of timing an uncovered cast.
  test('live_preload_id_preloads', () => {
    const { lines } = runjs('live-preload', P, ['--ids', ID, '--preload-id'], 0);
    assert.deepStrictEqual([lines[0].status, lines[0].preloadId, lines[0].cold.loadedBefore], ['ok', true, true]);
    assert.ok(lines[0].preload && lines[0].preload.requested.includes(lines[0].cold.effectName), JSON.stringify(lines[0].preload));
  });
  test('live_preload_id_without_plugin_fails', () => {
    const empty = path.join(WORK, 'no-preload-plugin.js');
    fs.writeFileSync(empty, '// stands in for ReactorEffectPreload.js: no plugin');
    const { lines } = runjs('live-preload-missing', P, ['--ids', ID, '--preload-id', '--override', `/js/plugins/ReactorEffectPreload.js=${empty}`], 1);
    assert.match(lines[0].failures.join(), /page error: .*--preload-id: the project does not run plugins\/ReactorEffectPreload.js/);
  });
  // Runtime 20261027.3+ plays screen animations inside PIXI's scene (Sprite_Animation.SceneLayer). The tool used to
  // step the overlay context whenever the engine stepped the scene's (a wrapper bound to the overlay), so no effect
  // ever ended, and it read loads, draws and frames from the overlay only: every run failed with black captures.
  const sceneRuntime = fs.readdirSync(path.join(P, 'js')).some((f) => f.endsWith('.js') &&
    fs.readFileSync(path.join(P, 'js', f), 'utf8').includes('Sprite_Animation.SceneLayer = {'));
  if (sceneRuntime) {
    test('live_in_scene_path_measured', () => {
      const { lines } = runjs('live-scene', P, ['--ids', ID, '--warmup', '0'], 0);
      const r = lines[0], c = r.cold;
      assert.deepStrictEqual([r.status, r.effekseerPath, c.ended], ['ok', 'scene', true], r.failures.join());
      assert.ok(c.loadMs > 0 && c.drawMs.max > 0 && c.peakLiveInstances > 0, JSON.stringify(c));
    });
    test('live_overlay_flag_plays_on_the_overlay', () => {
      const { lines } = runjs('live-overlay', P, ['--ids', ID, '--overlay'], 0);
      assert.deepStrictEqual([lines[0].tag, lines[0].status, lines[0].effekseerPath, lines[0].cold.ended], [`time-${ID}-ovl`, 'ok', 'overlay', true]);
    });
    test('live_in_scene_capture_not_black', () => {
      const out = path.join(WORK, 'run', 'live-scene-cap');
      const { lines } = runjs('live-scene-cap', P, ['--ids', ID, '--mode', 'capture', '--step', '5'], 0);
      assert.strictEqual(lines[0].effekseerPath, 'scene');
      const frames = fs.readdirSync(path.join(out, `capture-${ID}`)).filter((f) => f.endsWith('.rgba'));
      const buf = fs.readFileSync(path.join(out, `capture-${ID}`, frames[Math.floor(frames.length / 2)]));
      let sum = 0; for (let i = 0; i < buf.length; i += 4) sum += buf[i] + buf[i + 1] + buf[i + 2];
      assert.ok(sum / (buf.length / 4) / 3 > 8, `mid capture frame mean ${(sum / (buf.length / 4) / 3).toFixed(1)}: black`);
    });
  }
  test('live_capture_rerun_over_stale_frames', () => {
    const out = path.join(WORK, 'run', 'live-cap');
    fs.mkdirSync(path.join(out, `capture-${ID}-1`), { recursive: true });
    fs.writeFileSync(path.join(out, `capture-${ID}-1`, 'f998.rgba'), Buffer.alloc(16));
    const { lines } = runjs('live-cap', P, ['--ids', ID, '--mode', 'capture', '--repeat', '2', '--step', '2'], 0);
    assert.deepStrictEqual(lines.map((l) => [l.status, l.clearedStaleFrames || 0]), [['ok', 0], ['ok', 1]]);
    const r = node('compare.js', ['--out', out, '--base', `capture-${ID}-0`, '--noise', `capture-${ID}-1`, `capture-${ID}-1`]);
    assert.strictEqual(r.status, 0, r.stdout);
    const rep = JSON.parse(fs.readFileSync(path.join(out, 'compare.json'), 'utf8'));
    assert.deepStrictEqual([rep.valid, rep.runs[`capture-${ID}-1`].status], [true, 'ok']);
  });
}

let passed = 0, failed = 0;
for (const [name, fn] of cases) {
  try { fn(); console.log('PASS ' + name); passed++; } catch (e) { console.log('FAIL ' + name + ': ' + String(e.message).split('\n').join(' ').slice(0, 600)); failed++; }
}
const summary = `RESULT: ${passed} passed, ${failed} failed` + (opts.noChrome ? ' (run.js cases skipped: --no-chrome)' : '') +
  (opts.project && !opts.noChrome ? ' (includes live game cases)' : ' (no live game cases: pass --project)');
console.log(summary);
fs.writeFileSync(path.join(WORK, 'summary.txt'), summary + '\n');
process.exit(failed ? 1 : 0);
