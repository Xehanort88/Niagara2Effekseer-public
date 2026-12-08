// vidframes.js: frames of a video at chosen times, without ffmpeg.
//
//   node tools/video/vidframes.js <video> <out folder> <step seconds | t1,t2,...> [--width 640] [--port 8831]
//        [--chrome <exe>] [--timeout 600] [--start-timeout 60]
//
// Headless Chrome plays the video (H.264/VP9/AV1 MP4 or WebM, whatever Chrome decodes), seeks to each time, draws
// the frame onto a canvas `--width` px wide and POSTs a PNG back. Files: s<seconds>_f<frame>.png, frame =
// round(t x fps). fps is read from the playing video (requestVideoFrameCallback media-time steps, at most
// FPS_WAIT_MS), else from the MP4's own sample table, and written with the duration and sizes to <out>/meta.json
// (`width`/`height` the source's, `out_width`/`out_height` the PNGs', `fps_source`, `container_fps` for an MP4).
// Step 1 gives the 1 fps sheet AGENTS.md asks for before judging a clip.
// Each start-up phase prints a `phase` line. When no video metadata arrives within --start-timeout seconds, the
// Chrome it started is stopped and started once more, then it fails (exit 1) naming the last phase reached: on
// 2026-12-06 a run sat its whole 600 s with no metadata and no output, and the same command then worked.
// Chrome: --chrome, else N2E_CHROME, else the Windows install, else Playwright's Chromium (as tools/ingame/run.js).
// It only kills the Chrome it starts. Written 2026-11-07 when the ffmpeg copy AGENTS.md named was swept away.
const fs = require('fs'), http = require('http'), path = require('path');
const { spawn } = require('child_process');

const FPS_WAIT_MS = 10000;      // the frame-callback fps measure gives up after this and the container's rate is used

// MP4 frame rate from the first video track's sample table: timescale / the most common sample duration.
// Returns {fps, timescale, delta} or null (not an MP4, no video track, an unreadable box).
function mp4Fps(file) {
  let fd;
  try { fd = fs.openSync(file, 'r'); } catch (e) { return null; }
  try {
    const size = fs.fstatSync(fd).size;
    const read = (pos, n) => { const b = Buffer.alloc(n); fs.readSync(fd, b, 0, n, pos); return b; };
    let pos = 0, moov = null;                       // top-level boxes: read only moov (it may sit after mdat)
    while (pos + 8 <= size) {
      const h = read(pos, 16);
      let len = h.readUInt32BE(0); const type = h.toString('latin1', 4, 8);
      if (len === 1) len = Number(h.readBigUInt64BE(8)); else if (len === 0) len = size - pos;
      if (len < 8) return null;
      if (type === 'moov') { moov = read(pos, Math.min(len, size - pos)); break; }
      pos += len;
    }
    if (!moov) return null;
    const boxes = (buf, start, end) => {           // [{type, start (payload), end}]
      const out = [];
      for (let p = start; p + 8 <= end;) {
        let len = buf.readUInt32BE(p), hdr = 8; const type = buf.toString('latin1', p + 4, p + 8);
        if (len === 1) { len = Number(buf.readBigUInt64BE(p + 8)); hdr = 16; } else if (len === 0) len = end - p;
        if (len < hdr || p + len > end) break;
        out.push({ type, start: p + hdr, end: p + len }); p += len;
      }
      return out;
    };
    const child = (box, type) => box && boxes(moov, box.start, box.end).find((b) => b.type === type);
    const top = boxes(moov, 0, moov.length).find((b) => b.type === 'moov');
    for (const trak of boxes(moov, top.start, top.end).filter((b) => b.type === 'trak')) {
      const mdia = child(trak, 'mdia'), hdlr = child(mdia, 'hdlr'), mdhd = child(mdia, 'mdhd');
      if (!hdlr || !mdhd || moov.toString('latin1', hdlr.start + 8, hdlr.start + 12) !== 'vide') continue;
      const timescale = moov.readUInt32BE(mdhd.start + (moov[mdhd.start] === 1 ? 20 : 12));
      const stts = child(child(child(mdia, 'minf'), 'stbl'), 'stts');
      if (!stts || !timescale) return null;
      const counts = new Map();
      const n = moov.readUInt32BE(stts.start + 4);
      for (let i = 0; i < n; i++) {
        const c = moov.readUInt32BE(stts.start + 8 + 8 * i), d = moov.readUInt32BE(stts.start + 12 + 8 * i);
        if (d) counts.set(d, (counts.get(d) || 0) + c);
      }
      const delta = [...counts.entries()].sort((a, b) => b[1] - a[1])[0];
      return delta ? { fps: timescale / delta[0], timescale, delta: delta[0] } : null;
    }
    return null;
  } catch (e) {
    return null;
  } finally {
    fs.closeSync(fd);
  }
}

function main() {
  const pos = [], opts = {};
  for (let i = 2; i < process.argv.length; i++) {
    const a = process.argv[i];
    if (a.startsWith('--')) opts[a.slice(2)] = process.argv[++i]; else pos.push(a);
  }
  const [video, out, spec] = pos;
  if (!video || !out || !spec) {
    console.error('usage: node tools/video/vidframes.js <video> <out folder> <step seconds | t1,t2,...> [--width W] [--port P] [--chrome EXE] [--timeout S] [--start-timeout S]');
    process.exit(2);
  }
  const width = +(opts.width || 640), port = +(opts.port || 8831), timeout = +(opts.timeout || 600);
  const startTimeout = +(opts['start-timeout'] || 60);
  function findChrome() {
    const found = ['C:/Program Files/Google/Chrome/Application/chrome.exe'];
    try { found.push(require('playwright').chromium.executablePath()); } catch (e) { /* no Playwright here */ }
    return found.find((p) => fs.existsSync(p)) || found[0];
  }
  const chromePath = opts.chrome || process.env.N2E_CHROME || findChrome();
  if (!fs.existsSync(video)) { console.error('no video: ' + video); process.exit(2); }
  if (!fs.existsSync(chromePath)) { console.error('Chrome not found: ' + chromePath); process.exit(2); }
  if (!/^[\d.]+$/.test(spec) && !/^[\d.]+(,[\d.]+)+$/.test(spec)) { console.error('bad times: ' + spec); process.exit(2); }
  fs.mkdirSync(out, { recursive: true });
  const mime = /\.webm$/i.test(video) ? 'video/webm' : 'video/mp4';
  const container = mp4Fps(video);

  const page = `<!doctype html><body style="margin:0;background:#000"><video id=v muted playsinline src="/video"></video>
<canvas id=c></canvas><script>
const v = document.getElementById('v'), c = document.getElementById('c'), spec = ${JSON.stringify(spec)}, W = ${width};
const CFPS = ${container ? container.fps : 0}, FPS_WAIT_MS = ${FPS_WAIT_MS};
const post = (u, body) => fetch(u, { method: 'POST', body });
post('/phase', 'page loaded');
v.addEventListener('loadedmetadata', async () => {
  post('/phase', 'video metadata');
  let fps = 0, source = 'none';                  // media-time steps while playing a dozen frames, at most FPS_WAIT_MS
  if (v.requestVideoFrameCallback) {
    const ts = [];
    const measured = new Promise((res) => { const cb = (n, m) => { ts.push(m.mediaTime); if (ts.length < 12) v.requestVideoFrameCallback(cb); else res(); };
      v.requestVideoFrameCallback(cb); const p = v.play(); if (p) p.catch(() => {}); });
    await Promise.race([measured, new Promise((res) => setTimeout(res, FPS_WAIT_MS))]);
    v.pause();
    const d = ts.slice(1).map((t, i) => t - ts[i]).filter((x) => x > 0).sort((a, b) => a - b);
    if (ts.length >= 12 && d.length) { fps = 1 / d[Math.floor(d.length / 2)]; source = 'frame callbacks'; }
  }
  if (!fps && CFPS) { fps = CFPS; source = 'container'; }
  const dur = v.duration, H = Math.round(W * v.videoHeight / v.videoWidth);
  c.width = W; c.height = H; const g = c.getContext('2d');
  const times = spec.includes(',') ? spec.split(',').map(Number)
    : (() => { const s = +spec, r = []; for (let t = 0; t <= dur + 1e-6; t += s) r.push(+t.toFixed(4)); return r; })();
  await post('/meta', JSON.stringify({ duration: dur, fps, fps_source: source, container_fps: CFPS || null,
    width: v.videoWidth, height: v.videoHeight, out_width: W, out_height: H, count: times.length }));
  for (const t of times) {
    await new Promise((res) => { v.addEventListener('seeked', res, { once: true }); v.currentTime = Math.min(t, dur - 0.001); });
    g.drawImage(v, 0, 0, W, H);
    const blob = await new Promise((res) => c.toBlob(res, 'image/png'));
    const f = fps ? Math.round(t * fps) : 0;
    await post('/frame?name=' + encodeURIComponent('s' + t.toFixed(3).padStart(7, '0') + '_f' + String(f).padStart(4, '0') + '.png'), blob);
  }
  await post('/done', 'ok ' + times.length + ' frame(s)');
});
v.addEventListener('error', () => post('/done', 'video error ' + (v.error && v.error.code) + ' (a codec Chrome cannot play?)'));
</script>`;

  let chrome = null, profile = null, finish, status = 1, phase = 'Chrome started', gotMeta = false, attempt = 0, startTimer;
  const profiles = [];
  const done = new Promise((r) => (finish = r));
  const stopChrome = () => new Promise((r) => {
    if (!chrome || chrome.exitCode !== null) return r();
    chrome.once('exit', r); try { chrome.kill(); } catch (e) { r(); } setTimeout(r, 5000);
  });
  const server = http.createServer((req, res) => {
    const u = new URL(req.url, 'http://x');
    if (req.method === 'GET' && u.pathname === '/') { res.writeHead(200, { 'content-type': 'text/html' }); return res.end(page); }
    if (req.method === 'GET' && u.pathname === '/video') {
      const st = fs.statSync(video), range = req.headers.range;
      if (range) {
        const [a, b] = range.replace('bytes=', '').split('-'); const s = +a, e = b ? +b : st.size - 1;
        res.writeHead(206, { 'content-type': mime, 'accept-ranges': 'bytes', 'content-range': `bytes ${s}-${e}/${st.size}`, 'content-length': e - s + 1 });
        return fs.createReadStream(video, { start: s, end: e }).pipe(res);
      }
      res.writeHead(200, { 'content-type': mime, 'accept-ranges': 'bytes', 'content-length': st.size });
      return fs.createReadStream(video).pipe(res);
    }
    const chunks = []; req.on('data', (d) => chunks.push(d)); req.on('end', () => {
      const body = Buffer.concat(chunks);
      if (u.pathname === '/phase') { phase = body.toString(); console.log('phase', phase); }
      else if (u.pathname === '/meta') {
        gotMeta = true; clearTimeout(startTimer);
        fs.writeFileSync(path.join(out, 'meta.json'), body); console.log('meta', body.toString());
      }
      else if (u.pathname === '/frame') fs.writeFileSync(path.join(out, path.basename(u.searchParams.get('name'))), body);
      else if (u.pathname === '/done') { const s = body.toString(); console.log('done', s); status = s.startsWith('ok') ? 0 : 1; finish(); }
      res.end('ok');
    });
  });
  async function start() {
    attempt += 1; phase = 'Chrome started';
    profile = fs.mkdtempSync(path.join(out, '.chrome-')); profiles.push(profile);
    chrome = spawn(chromePath, ['--headless=new', '--autoplay-policy=no-user-gesture-required', '--no-first-run',
      '--no-default-browser-check', ...(process.platform === 'win32' ? [] : ['--no-sandbox']),
      '--user-data-dir=' + profile, `http://127.0.0.1:${port}/`], { stdio: 'ignore' });
    chrome.on('error', (e) => console.log('Chrome did not start: ' + e.message));
    console.log('phase Chrome started (attempt ' + attempt + ')');
    startTimer = setTimeout(async () => {
      if (gotMeta) return;
      console.log('no video metadata after ' + startTimeout + ' s (last phase: ' + phase + ')');
      await stopChrome();
      if (attempt < 2) start();
      else { console.log('failed: no video metadata in ' + attempt + ' Chrome starts'); status = 1; finish(); }
    }, startTimeout * 1000);
  }
  server.on('error', (e) => { console.error(e.code === 'EADDRINUSE' ? `port ${port} is busy: pick another with --port` : e); process.exit(2); });
  server.listen(port, '127.0.0.1', () => {
    if (container) console.log('container fps ' + container.fps.toFixed(4) + ' (' + container.timescale + ' / ' + container.delta + ')');
    start();
    const timer = setTimeout(() => { console.log('timeout after ' + timeout + ' s (last phase: ' + phase + ')'); finish(); }, timeout * 1000);
    done.then(async () => {
      clearTimeout(timer); clearTimeout(startTimer);
      await stopChrome();
      for (const p of profiles) { try { fs.rmSync(p, { recursive: true, force: true }); } catch (e) {} }
      server.close(); process.exit(status);
    });
  });
}

if (require.main === module) main();
module.exports = { mp4Fps };
