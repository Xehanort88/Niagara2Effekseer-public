// Injected into the game page by tools/ingame/run.js. Test-only runtime changes,
// none written to disk:
// - SceneManager.isGameActive is forced true: the engine pauses without window
//   focus, and a headless page never has focus.
// - The battle is held still after it starts (BattleManager.update and sound
//   effects disabled) so only the animation under test varies.
// - In capture mode the game runs exactly one update per browser frame, so runs
//   are repeatable frame for frame.
// Hooks go on functions the engine looks up by name each frame: the PIXI ticker
// keeps its own bound copy of Graphics._onTick, so wrapping that does nothing.
(async function () {
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const post = (obj) => fetch('/__result', { method: 'POST', body: JSON.stringify(obj) });
  window.addEventListener('error', (e) => post({ pageError: String(e.message) }));
  const job = await (await fetch('/__job.json')).json();
  let SEED = null;           // run.js --seed: { value, plays } once the plays are seeded
  const ID = job.id;
  // How long an animation may play, from its first frame, before it counts as
  // not ending (run.js --max-frames / --capture-seconds). Loading has its own
  // allowance: an animation not started this many frames after the request
  // never started. Both count game frames (Graphics.frameCount, 60 per second),
  // not browser frames: on a 144-165 Hz display requestAnimationFrame ticks two
  // to three times per game frame, and a browser-frame limit cut effects off
  // at a third of their length. A game that stops updating (an engine
  // exception calls SceneManager.stop) would never reach either limit, so a
  // play also ends when the game frame stands still for STALL_FRAMES browser
  // frames (10 s at 60 Hz, 3.6 s at 165 Hz; a load freeze is one long frame).
  const MAX_FRAMES = job.maxFrames || 3000, CAPTURE_S = job.captureSeconds || 120, LOAD_FRAMES = 3000, STALL_FRAMES = 600;
  const P = { loads: {}, renderMs: 0, updMs: 0, finish: false, peakLive: 0, instanceCapacity: null, longTasks: [], engineErrors: [] };
  // Console warnings and errors (first 40 distinct, with repeat counts).
  const consoleLog = {};
  for (const level of ['warn', 'error']) {
    const orig = console[level].bind(console);
    console[level] = function (...a) {
      const msg = level + ': ' + a.map((x) => (x && x.message) || String(x)).join(' ').slice(0, 300);
      if (consoleLog[msg]) consoleLog[msg]++; else if (Object.keys(consoleLog).length < 40) consoleLog[msg] = 1;
      return orig(...a);
    };
  }
  // Shaders that fail to compile or link (2026-11-24). A failed Effekseer material prints nothing and draws its
  // sprites as flat coloured quads: five probes of an OT2 study skill with textureLod / textureGrad all read 1.171 with
  // status ok (out/edits/needle-rebuilds-20261123/probes/invalid). The GL methods are looked up on the prototype at
  // every call, so wrapping them here also catches contexts created before this script ran.
  const shaderErrors = [];
  const noteShader = (kind, log, src) => {
    const lines = String(log || '(no log)').trim().split('\n');
    const first = lines.find((l) => /ERROR/.test(l)) || lines[0];     // the log opens with warnings (reserved macro names)
    const line = /ERROR:\s*\d+:(\d+)/.exec(first);
    const at = line && src ? String(src).split('\n')[+line[1] - 1] : '';
    const msg = kind + ': ' + first.trim().slice(0, 200) + (at ? '  | ' + at.trim().slice(0, 160) : '');
    if (shaderErrors.length < 20 && !shaderErrors.includes(msg)) shaderErrors.push(msg);
  };
  for (const C of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) {
    if (!C || C.prototype.__shaderGuard) continue;
    const cs = C.prototype.compileShader, lp = C.prototype.linkProgram;
    C.prototype.compileShader = function (sh) {
      cs.call(this, sh);
      try { if (!this.isContextLost() && !this.getShaderParameter(sh, this.COMPILE_STATUS)) noteShader('compile', this.getShaderInfoLog(sh), this.getShaderSource(sh)); } catch (e) {}
    };
    C.prototype.linkProgram = function (p) {
      lp.call(this, p);
      try { if (!this.isContextLost() && !this.getProgramParameter(p, this.LINK_STATUS)) noteShader('link', this.getProgramInfoLog(p), ''); } catch (e) {}
    };
    C.prototype.__shaderGuard = true;
  }
  const postResult = post;
  const postWithConsole = (obj) => postResult({ ...obj, console: consoleLog, shaderErrors: shaderErrors.slice() });
  try {
    new PerformanceObserver((l) => { for (const e of l.getEntries()) P.longTasks.push(Math.round(e.duration)); })
      .observe({ type: 'longtask', buffered: true });
  } catch (e) {}

  // Every play of this context's class gets random seed `value`: set on the new handle, and kept when the engine sets
  // its own (an HDR effect and its companion). Returns the record { value, plays } it counts the plays in.
  function seedPlays(context, value) {
    const rec = { value: value | 0, plays: 0 };
    const proto = Object.getPrototypeOf(context), play0 = proto.play;
    proto.play = function () {
      const h = play0.apply(this, arguments);
      if (h && h.setRandomSeed) {
        const set0 = h.setRandomSeed;
        set0.call(h, rec.value);
        h.setRandomSeed = function () { return set0.call(this, rec.value); };
        rec.plays++;
      }
      return h;
    };
    return rec;
  }
  function hookEngine() {
    SceneManager.isGameActive = () => true;
    const ce = SceneManager.catchException;
    SceneManager.catchException = function (e) { P.engineErrors.push(String((e && e.stack) || e).slice(0, 800)); return ce.call(this, e); };
    const sl = EffectManager.startLoading;
    EffectManager.startLoading = function (url) { P.loads[url] = { t0: performance.now() }; return sl.call(this, url); };
    const ol = EffectManager.onLoad;
    EffectManager.onLoad = function (url) { if (P.loads[url]) P.loads[url].t1 = performance.now(); return ol.apply(this, arguments); };
    const oe = EffectManager.onError;
    EffectManager.onError = function (url) { if (P.loads[url]) P.loads[url].err = true; return oe.apply(this, arguments); };
    const ue = SceneManager.updateEffekseer;
    SceneManager.updateEffekseer = function () { const t = performance.now(); ue.call(this); P.updMs += performance.now() - t; };
    // Wrappers keep the context they are called on: since runtime 20261027.3 the engine steps the in-scene
    // context with the overlay's own update (SceneLayer.update(Graphics.effekseer.update), called on the scene's
    // context). A wrapper bound to the overlay stepped the overlay instead, so in-scene effects never advanced or
    // ended and every run reported "did not end".
    const ctx = Graphics.effekseer, gl = Graphics._effekseerGL;
    const dh = ctx.drawHandle;
    ctx.drawHandle = function (h) { if (P.finish) gl.finish(); const t = performance.now(); dh.call(this, h); if (P.finish) gl.finish(); P.renderMs += performance.now() - t; };
    const up = ctx.update;
    // Live instances per context: its free count when idle (the most seen) minus the fewest free during the play;
    // the overlay's pool and the in-scene context's differ in size.
    const pools = new Map();
    ctx.update = function (d) {
      up.call(this, d);
      if (!this.getRestInstancesCount) return;
      const rest = this.getRestInstancesCount();
      let st = pools.get(this);
      if (!st) { st = { most: rest }; pools.set(this, st); }
      st.most = Math.max(st.most, rest);
      // The pool's size is its free count when idle (the most seen), which includes a custom init(instanceMaxCount);
      // the capacity reported is that of the pool where the peak was reached.
      if (st.most - rest >= P.peakLive) { P.peakLive = st.most - rest; P.instanceCapacity = st.most; }
    };
    hookSceneLayer();
  }

  // Screen animations drawn inside PIXI's scene (Sprite_Animation.SceneLayer, runtime 20261027.3+): they load in the
  // layer's own Effekseer context (not through EffectManager) and draw from a RenderContainer during PIXI's render.
  const sceneLayer = () => (window.Sprite_Animation && Sprite_Animation.SceneLayer) || null;
  const inScene = () => { const L = sceneLayer(); return !!(L && L.active && L.active()); };
  function hookSceneLayer() {
    const L = sceneLayer();
    if (!L) return;
    const ec = L.ensureContext;
    L.ensureContext = function () {
      const c = ec.call(this);
      if (c && !c.__ingameHooked) {
        c.__ingameHooked = true;
        const le = c.loadEffect;
        c.loadEffect = function (url, scale, onload, onerror) {
          P.loads[url] = { t0: performance.now() };
          return le.call(this, url, scale,
            function () { if (P.loads[url]) P.loads[url].t1 = performance.now(); if (onload) return onload.apply(this, arguments); },
            function () { if (P.loads[url]) P.loads[url].err = true; if (onerror) return onerror.apply(this, arguments); });
        };
      }
      return c;
    };
    for (const name of ['draw', 'drawHdr']) {
      const f = L[name];
      if (typeof f !== 'function') continue;
      L[name] = function (renderer) {
        const g = renderer && renderer.gl;
        if (P.finish && g) g.finish();
        const t = performance.now();
        try { return f.apply(this, arguments); } finally { if (P.finish && g) g.finish(); P.renderMs += performance.now() - t; }
      };
    }
  }
  // An effect's cache entry on the path the game plays it on now.
  function cacheEntry(effectName) {
    if (inScene()) return sceneLayer().cache.get(effectName) || null;
    return EffectManager._cache[EffectManager.makeUrl(effectName)] || null;
  }

  // Mean colour of the rendered battle scene before the animation: a run whose
  // backdrop did not load (it happens in headless runs) shows up here.
  // Read through a 2D canvas in the same task as the render, so no GL state of
  // the game's renderer is touched.
  function sceneMean() {
    const c = document.createElement('canvas'); c.width = 320; c.height = 180;
    const c2 = c.getContext('2d', { willReadFrequently: true });
    c2.drawImage(Graphics._canvas, 0, 0, 320, 180);
    const px = c2.getImageData(0, 0, 320, 180).data;
    const s = [0, 0, 0];
    for (let i = 0; i < px.length; i += 16) { s[0] += px[i]; s[1] += px[i + 1]; s[2] += px[i + 2]; }
    const n = px.length / 16;
    return s.map((v) => +(v / n).toFixed(1));
  }
  function grabSceneMean() {
    return new Promise((res) => {
      const ra = Sprite_Animation.renderActive;
      Sprite_Animation.renderActive = function (renderer) { ra.call(this, renderer); Sprite_Animation.renderActive = ra; res(sceneMean()); };
    });
  }

  async function idle() {
    const d = []; let l = performance.now();
    await new Promise((r) => { let k = 0; function t(now) { d.push(now - l); l = now; if (++k < 180) requestAnimationFrame(t); else r(); } requestAnimationFrame(t); });
    d.sort((a, b) => a - b); return { medianMs: +d[90].toFixed(1), maxMs: +d[179].toFixed(1) };
  }

  async function probe(id, { finish = false, maxFrames = MAX_FRAMES } = {}) {
    P.finish = finish; P.peakLive = 0; P.longTasks.length = 0;
    const anim = $dataAnimations[id];
    const url = EffectManager.makeUrl(anim.effectName);
    const entry = cacheEntry(anim.effectName);
    const cached = !!entry;
    // Fully loaded before the request (preloaded): the cast a player sees when
    // plugins/ReactorEffectPreload.js covers it. cachedBefore alone is also true
    // for a load still in progress.
    const loaded = cached && !!entry.isLoaded;
    const ss = SceneManager._scene._spriteset;
    const frames = []; let started = null, ended = null, stalled = false;
    const tReq = performance.now();
    $gameTemp.requestAnimation($gameTroop.aliveMembers(), id);
    // n counts browser frames (frame-time statistics); the limits use gf, the
    // game frames since the request.
    let last = performance.now(), n = 0;
    const gf0 = Graphics.frameCount; let lastGf = gf0, lastGfN = 0;
    await new Promise((res) => {
      function tick(now) {
        const dt = now - last; last = now; n++;
        const sp = (ss._animationSprites || []).find((s) => s._animation === anim);
        frames.push({ dt, upd: P.updMs, rend: P.renderMs }); P.updMs = 0; P.renderMs = 0;
        if (started === null && sp && sp._started) started = { n, gf: Graphics.frameCount, ms: now - tReq };
        if (started !== null && !ss.isAnimationPlaying()) { ended = { n, gf: Graphics.frameCount }; return res(); }
        const gf = Graphics.frameCount;
        if (gf !== lastGf) { lastGf = gf; lastGfN = n; } else if (n - lastGfN > STALL_FRAMES) { stalled = true; return res(); }
        if (started === null ? gf - gf0 > LOAD_FRAMES : gf - started.gf > maxFrames) return res();
        requestAnimationFrame(tick);
      }
      requestAnimationFrame(tick);
    });
    const L = P.loads[url] || {};
    const play = started ? frames.slice(started.n) : [];
    const pre = started ? frames.slice(0, started.n) : frames;
    const srt = (a) => a.slice().sort((x, y) => x - y);
    const dts = srt(play.map((f) => f.dt)), rs = srt(play.map((f) => f.rend));
    const q = (a, p, d = 1) => (a.length ? +a[Math.min(a.length - 1, Math.floor(p * a.length))].toFixed(d) : null);
    return {
      id, name: anim.name, effectName: anim.effectName, cachedBefore: cached, loadedBefore: loaded,
      loadMs: L.t1 && !cached ? Math.round(L.t1 - L.t0) : null, loadErr: !!L.err,
      // Requested but neither loaded nor failed: the runtime gave no answer (a
      // corrupt .efkefc does this), so the game waits for it forever.
      loadPending: !cached && !!L.t0 && !L.t1 && !L.err,
      requestToStartMs: started ? Math.round(started.ms) : null,
      worstFrameDuringLoadMs: pre.length ? Math.round(Math.max(...pre.map((f) => f.dt))) : null,
      longTasksMs: P.longTasks.slice(),
      gameFrames: started && ended ? ended.gf - started.gf : null, ended: !!ended, frameLimit: maxFrames, frameLimitUnit: 'game', stalled,
      // Browser frames over the play: about gameFrames on a 60 Hz display, more
      // on a faster one. frameMs and framesOver20ms are per browser frame.
      browserFrames: started ? (ended ? ended.n : n) - started.n : null,
      frameMs: { median: q(dts, 0.5), p95: q(dts, 0.95), max: q(dts, 1) },
      framesOver20ms: play.filter((f) => f.dt > 20).length,
      drawMs: { median: q(rs, 0.5, 2), p95: q(rs, 0.95, 2), max: q(rs, 1, 2), gpuSynced: finish },
      updateMsMax: play.length ? +Math.max(...play.map((f) => f.upd)).toFixed(2) : null,
      peakLiveInstances: P.peakLive,
      instanceCapacity: P.instanceCapacity,
      displayType: anim.displayType,
    };
  }

  // The square the engine draws each played effect in (Sprite_Animation.effekseerViewportSide: 2 x the screen's height,
  // centred on the target), in game pixels: an effect ends in a straight edge at x +- half. tools/ingame/lookcheck.py
  // reads it: an all-enemies effect's edge was looked for at a single target's column (529) while a group's lay at 566 (2026-12-18).
  // `target` is where the effect itself stands: lookcheck.py footage read a slid square's centre as that (2027-01-01).
  function drawSquares(renderer, ss, anim) {
    if (!Sprite_Animation.effekseerViewportSide || !Sprite_Animation.prototype.effekseerScreenPosition) return [];
    const half = Sprite_Animation.effekseerViewportSide(Graphics.height) / 2;
    return (ss._animationSprites || []).filter((s) => s._animation === anim && s._targets && s._targets.length).map((s) => {
      const p = s.effekseerScreenPosition(renderer), target = { x: +p.x.toFixed(2), y: +p.y.toFixed(2) };
      // The square's own place, asked of the engine: since 20270101.1 it slides over the screen for every effect (before,
      // only for a fitted one), and the target's column is then no edge. Its rect counts canvas pixels, y from the bottom.
      if (s.effekseerViewportRect) {
        const c = Graphics._effekseerCanvas || renderer.view, r = s.effekseerViewportRect(renderer), k = Graphics.height / c.height;
        if (Number.isFinite(r.x) && Number.isFinite(k)) { p.x = (r.x + r.side / 2) * k; p.y = Graphics.height - (r.y + r.side / 2) * k; }
      }
      return { x: +p.x.toFixed(2), y: +p.y.toFixed(2), half, target };
    });
  }

  async function capture(id, step, shots) {
    P.peakLive = 0;
    SceneManager.determineRepeatNumber = function () { return 1; };
    const anim = $dataAnimations[id];
    const ss = SceneManager._scene._spriteset;
    const gl = Graphics._effekseerGL;
    // In the scene the game's own canvas holds the finished frame (read through a 2D canvas in the render's task,
    // no GL state touched); on the overlay path the overlay's buffer holds the composited frame.
    const scene = inScene();
    const W = scene ? Graphics._canvas.width : gl.drawingBufferWidth, H = scene ? Graphics._canvas.height : gl.drawingBufferHeight;
    const full = new Uint8Array(W * H * 4);
    const comp = document.createElement('canvas'); comp.width = 640; comp.height = 360;
    const c2 = comp.getContext('2d');
    const half = document.createElement('canvas'); half.width = W >> 1; half.height = H >> 1;
    const h2 = half.getContext('2d', { willReadFrequently: true });
    let startGf = null, done = false, lastF = -1, squares = null;
    const sends = [];
    // run.js --hdr-float: the HDR overlay's light buffer itself, exactly. reactor_hdr_overlay.js post() resolves its
    // multisampled light buffer into H.main (RGBA16F) with one blitFramebuffer per grade group; right after each such
    // blit (a float draw framebuffer) the buffer holds the light Effekseer drew, before bloom, grade and composite, so
    // it is read as float32 and summed over the frame's groups. Stored per captured frame as lf###.f32: the 2x2 MEAN
    // (same pixel grid and units as the halved f###.rgba, rows top-down), RGB float32. A frame with no resolve has no
    // file (no HDR light). Unlike REACTOR_HDR debugScale frames this needs no backdrop and loses no sub-pixel hot spot:
    // the debugScale reading took a hot pixel averaged with dark neighbours as unclipped at a small K and read it
    // 100-1000x under (an OT2 glow layer, 2026-11-16). The light buffer of a frame is read in the render's task
    // and labelled with that frame's number, as f###.rgba is (frames the 2026-11-16 check matched one to one).
    const LF = job.hdrFloat ? { gf: null, acc: null, blits: 0, nonFloat: 0, frames: 0, size: null, px: null } : null;
    let unhook = null;
    const flushLF = () => {
      if (!LF || LF.acc === null || LF.gf === null || startGf === null) { if (LF) LF.acc = null; return; }
      const f = LF.gf - startGf;
      if (f >= 0 && f % step === 0) {
        sends.push(fetch('/__lframe', { method: 'POST', headers: { 'x-frame': String(f) }, body: LF.acc }));
        LF.frames++;
      }
      LF.acc = null;
    };
    if (LF) {
      const proto = WebGL2RenderingContext.prototype, orig = proto.blitFramebuffer;
      unhook = () => { proto.blitFramebuffer = orig; };
      proto.blitFramebuffer = function (sx0, sy0, sx1, sy1, dx0, dy0, dx1, dy1, mask, filter) {
        orig.apply(this, arguments);
        if (done || !(mask & this.COLOR_BUFFER_BIT)) return;
        const g = this, gf = Graphics.frameCount;
        if (startGf !== null && (gf - startGf) % step !== 0) return;
        const drawFb = g.getParameter(g.DRAW_FRAMEBUFFER_BINDING);
        if (!drawFb || g.getFramebufferAttachmentParameter(g.DRAW_FRAMEBUFFER, g.COLOR_ATTACHMENT0, g.FRAMEBUFFER_ATTACHMENT_COMPONENT_TYPE) !== g.FLOAT) { LF.nonFloat++; return; }
        if (LF.gf !== gf) { flushLF(); LF.gf = gf; }
        const w = Math.abs(dx1 - dx0), h = Math.abs(dy1 - dy0), w2 = w >> 1, h2 = h >> 1;
        if (!LF.px || LF.px.length !== w * h * 4) LF.px = new Float32Array(w * h * 4);
        const readFb = g.getParameter(g.READ_FRAMEBUFFER_BINDING), pack = g.getParameter(g.PIXEL_PACK_BUFFER_BINDING);
        g.bindBuffer(g.PIXEL_PACK_BUFFER, null);
        g.bindFramebuffer(g.READ_FRAMEBUFFER, drawFb);
        g.readPixels(Math.min(dx0, dx1), Math.min(dy0, dy1), w, h, g.RGBA, g.FLOAT, LF.px);
        g.bindFramebuffer(g.READ_FRAMEBUFFER, readFb);
        g.bindBuffer(g.PIXEL_PACK_BUFFER, pack);
        if (!LF.acc) { LF.acc = new Float32Array(w2 * h2 * 3); LF.size = [w2, h2]; }
        if (LF.acc.length !== w2 * h2 * 3) { LF.sizeChanged = true; return; }
        const px = LF.px, acc = LF.acc;
        for (let y = 0; y < h2; y++) {
          const r0 = 2 * y * w * 4, r1 = r0 + w * 4, o = (h2 - 1 - y) * w2 * 3;     // GL rows are bottom-up
          for (let x = 0; x < w2; x++) {
            const i = r0 + 8 * x, j = r1 + 8 * x, k = o + 3 * x;
            for (let c = 0; c < 3; c++) acc[k + c] += 0.25 * (px[i + c] + px[i + 4 + c] + px[j + c] + px[j + 4 + c]);
          }
        }
        LF.blits++;
      };
    }
    const ra = Sprite_Animation.renderActive;
    Sprite_Animation.renderActive = function (renderer) {
      ra.call(this, renderer);
      if (done) return;
      const sp = (ss._animationSprites || []).find((s) => s._animation === anim);
      if (startGf === null && sp && sp._started) startGf = Graphics.frameCount;
      if (startGf !== null && squares === null) squares = drawSquares(renderer, ss, anim);
      if (startGf === null) return;
      // the light of an earlier game frame is complete once a later frame renders
      if (LF && LF.gf !== null && LF.gf !== Graphics.frameCount) { flushLF(); LF.gf = null; }
      const f = Graphics.frameCount - startGf;
      if (f !== lastF && f % step === 0) {
        lastF = f;
        const w = W >> 1, h = H >> 1;
        let out;
        if (scene) {
          h2.imageSmoothingEnabled = true; h2.imageSmoothingQuality = 'high';
          h2.drawImage(Graphics._canvas, 0, 0, w, h);
          out = new Uint8Array(h2.getImageData(0, 0, w, h).data.buffer);
        } else {
          // While an effect plays, the overlay holds the whole composited frame.
          gl.bindFramebuffer(gl.FRAMEBUFFER, null);
          gl.readPixels(0, 0, W, H, gl.RGBA, gl.UNSIGNED_BYTE, full);
          out = new Uint8Array(w * h * 4);
          for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) for (let c = 0; c < 4; c++) {
            const i = ((2 * y) * W + 2 * x) * 4 + c;
            out[((h - 1 - y) * w + x) * 4 + c] = (full[i] + full[i + 4] + full[i + W * 4] + full[i + W * 4 + 4] + 2) >> 2;
          }
        }
        sends.push(fetch('/__frame', { method: 'POST', headers: { 'x-frame': String(f) }, body: out }));
        if (shots && f % shots === 0) {
          c2.drawImage(Graphics._canvas, 0, 0, 640, 360);
          if (!scene) c2.drawImage(Graphics._effekseerCanvas, 0, 0, 640, 360);
          sends.push(fetch('/__shot', { method: 'POST', headers: { 'x-frame': String(f) }, body: comp.toDataURL('image/jpeg', 0.9) }));
        }
      }
      if (!ss.isAnimationPlaying()) done = true;
    };
    $gameTemp.requestAnimation($gameTroop.aliveMembers(), id);
    for (let i = 0; i < CAPTURE_S * 20 && !done; i++) await sleep(50);
    if (LF) { await sleep(100); flushLF(); unhook(); }
    await Promise.all(sends);
    return { frames: lastF, ended: done, size: [W >> 1, H >> 1], step, captureSeconds: CAPTURE_S,
      peakLiveInstances: P.peakLive, instanceCapacity: P.instanceCapacity, displayType: anim.displayType,
      drawSquares: squares || [], screen: [Graphics.width, Graphics.height],
      ...(LF ? { hdrFloat: { frames: LF.frames, blits: LF.blits, nonFloatBlits: LF.nonFloat, size: LF.size,
        sizeChanged: !!LF.sizeChanged, layout: 'lf###.f32: RGB float32, 2x2 mean of the light buffer, rows top-down' } } : {}) };
  }

  try {
    for (let i = 0; i < 900; i++) {
      if (window.SceneManager) SceneManager.isGameActive = () => true;
      if (window.SceneManager && SceneManager._scene && SceneManager._scene.constructor.name === 'Scene_Title' &&
          DataManager.isDatabaseLoaded() && Graphics.effekseer) break;
      await sleep(100);
    }
    if (!window.Graphics || !Graphics.effekseer) throw new Error('game never reached the title screen with Effekseer running');
    // The battle's backdrop is the title screen as Scene_Title.terminate snaps it (SceneManager.snapForBackground).
    // Until 2026-11-15 the battle started as soon as a Scene_Title existed: its drawn title text was there at once,
    // but its background picture (title1, loaded asynchronously) often was not, and the battle drew on black
    // ("BACKDROP LOST", scene mean 8.3 against 32.3; every time under load, e.g. beside a build). Wait for the scene
    // to start (Scene_Base.isReady: every image loaded) and its background to be loaded, then two drawn frames.
    const titleReady = () => {
      const s = SceneManager._scene;
      const bitmaps = s ? [s._backSprite1, s._backSprite2].filter((sp) => sp && sp.bitmap).map((sp) => sp.bitmap) : [];
      return s && s.isStarted && s.isStarted() && ImageManager.isReady() && bitmaps.every((b) => b.isReady());
    };
    for (let i = 0; i < 1000 && !titleReady(); i++) await sleep(10);
    if (!titleReady()) throw new Error('title screen never finished loading its background (the battle backdrop)');
    for (let f0 = Graphics.frameCount, i = 0; i < 100 && Graphics.frameCount < f0 + 2; i++) await sleep(10);
    hookEngine();
    const anim = $dataAnimations[ID];
    if (!anim || !anim.effectName) throw new Error(`animation ${ID} has no Effekseer effect`);
    const glr = (() => { const g = Graphics._effekseerGL; const d = g.getExtension('WEBGL_debug_renderer_info'); return d ? g.getParameter(d.UNMASKED_RENDERER_WEBGL) : g.getParameter(g.RENDERER); })();
    DataManager.setupNewGame();
    // run.js --preload-id: the tested id joins the preload plugin's list, as
    // --prepare "ReactorEffectPreload.params.extraIds.push(ID);" would.
    if (job.preloadId) {
      if (!window.ReactorEffectPreload || !ReactorEffectPreload.params) throw new Error('--preload-id: the project does not run plugins/ReactorEffectPreload.js (window.ReactorEffectPreload missing)');
      if (!ReactorEffectPreload.params.extraIds.includes(ID)) ReactorEffectPreload.params.extraIds.push(ID);
    }
    // run.js --overlay: the engine's overlay canvas instead of PIXI's scene (its fallback path).
    if (job.overlay) Graphics.effekseerInScene = false;
    if (job.prepare) (0, eval)(job.prepare);
    // run.js --seed N: every Effekseer play gets random seed N, through the handle's own setRandomSeed (the call the
    // engine makes for an HDR effect and its companion, which then keep N as well). A fresh page always draws the same
    // seed, so without it every capture of a build is the same one random draw; one capture per seed samples the
    // build's spread (README § Measuring an OT2 skill: a capture is one random draw).
    if (job.seed !== undefined && job.seed !== null) SEED = seedPlays(Graphics.effekseer, job.seed);
    // A battle started from the title screen has no map: $dataMap is null. VisuStella's BattleCore asks the map for the
    // battleback by region, so its battle threw on the first frame (REACTOR DRAFT PROJECT, 2026-12-08). The engine's own
    // battle test sets this empty map up for the same reason.
    if (!$dataMap) DataManager.makeEmptyMap();
    BattleManager.setup(job.troop || 1, true, false);
    const tGoto = performance.now();
    SceneManager.goto(Scene_Battle);
    for (let i = 0; i < 1200 && !(SceneManager._scene instanceof Scene_Battle && SceneManager._scene.isStarted()); i++) await sleep(10);
    const battleStartMs = Math.round(performance.now() - tGoto);
    const preloadRecord = window.ReactorEffectPreload && ReactorEffectPreload.last ? { ...ReactorEffectPreload.last } : null;
    if (preloadRecord) preloadRecord.readyMs = preloadRecord.readyMs === null ? null : Math.round(preloadRecord.readyMs);
    await sleep(2500); $gameMessage.clear();
    BattleManager.update = function () {}; AudioManager.playSe = function () {};
    await sleep(500);
    // An exception while the battle opens stops the game loop: the next wait for a game frame never ended, and the job
    // timed out after 240 s with no reason given. Say what the engine said.
    if (P.engineErrors.length) throw new Error('the game stopped while the battle opened, before the animation played: ' + P.engineErrors[0]);
    const warmupId = job.warmup === undefined ? 1 : job.warmup;
    let warmup = null;
    if (warmupId && $dataAnimations[warmupId] && $dataAnimations[warmupId].effectName && warmupId !== ID) {
      // The stock warm-up always gets the default limit, not the job's.
      warmup = await probe(warmupId, { maxFrames: 3000 }); await sleep(500);
    }
    const backdrop = await grabSceneMean();
    // overlayRequested + sceneLayer let verdict.js fail a run that fell back to the overlay unasked (an engine
    // without Sprite_Animation.SceneLayer, e.g. js/ rewritten by an older editor: an OT0 effect never started there).
    const common = { id: ID, preloadId: !!job.preloadId, hdrFloatRequested: !!job.hdrFloat, effekseerPath: inScene() ? 'scene' : 'overlay',
      overlayRequested: !!job.overlay, seedRequested: job.seed === undefined ? null : job.seed, sceneLayer: !!sceneLayer(), renderer: glr, battleStartMs, preload: preloadRecord, warmupLoadMs: warmup && warmup.loadMs, sceneMean: backdrop };
    if (job.mode === 'capture') {
      // Loaded before the capture starts, on the path the animation will play on.
      if (inScene()) sceneLayer().load(anim.effectName); else EffectManager.load(anim.effectName);
      for (let i = 0; i < 1200 && !(cacheEntry(anim.effectName) && cacheEntry(anim.effectName).isLoaded); i++) await sleep(50);
      const cap = await capture(ID, job.step || 1, job.shots || 0);
      postWithConsole({ ...common, seed: SEED, capture: cap, errors: EffectManager._errorUrls.slice(), engineErrors: P.engineErrors });
      return;
    }
    const idleBase = await idle();
    const cold = await probe(ID);
    await sleep(500);
    const warm = await probe(ID, { finish: true });
    postWithConsole({ ...common, seed: SEED, idle: idleBase, cold, warm, errors: EffectManager._errorUrls.slice(), engineErrors: P.engineErrors });
  } catch (e) {
    postWithConsole({ id: ID, pageError: String((e && e.stack) || e), engineErrors: P.engineErrors });
  }
})();
