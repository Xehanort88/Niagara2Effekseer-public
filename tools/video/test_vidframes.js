// Tests for vidframes.js without a browser or a game clip.
//   node tools/video/test_vidframes.js
// - mp4Fps reads a synthetic MP4's video track (moov after mdat, an audio track first, mdhd version 0 and 1);
// - with a "Chrome" that never loads the page, the run stops after --start-timeout, starts it once more, then exits 1
//   naming the last phase (2026-12-06: a run sat its whole 600 s with no metadata and no output).
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path');
const { spawnSync } = require('child_process');
const VF = path.join(__dirname, 'vidframes.js');
const { mp4Fps } = require(VF);
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'vidframes-test-'));

const u32 = (n) => { const b = Buffer.alloc(4); b.writeUInt32BE(n); return b; };
const u64 = (n) => { const b = Buffer.alloc(8); b.writeBigUInt64BE(BigInt(n)); return b; };
const box = (type, ...parts) => { const body = Buffer.concat(parts); return Buffer.concat([u32(8 + body.length), Buffer.from(type, 'latin1'), body]); };
const full = (v) => Buffer.from([v, 0, 0, 0]);
const mdhd = (v, timescale) => v === 1
  ? box('mdhd', full(1), u64(0), u64(0), u32(timescale), u64(0), u32(0))
  : box('mdhd', full(0), u32(0), u32(0), u32(timescale), u32(0), u32(0));
const hdlr = (h) => box('hdlr', full(0), u32(0), Buffer.from(h, 'latin1'), Buffer.alloc(12), Buffer.from('x\0'));
const stts = (entries) => box('stts', full(0), u32(entries.length), ...entries.map(([c, d]) => Buffer.concat([u32(c), u32(d)])));
const trak = (h, v, timescale, entries) => box('trak', box('mdia', mdhd(v, timescale), hdlr(h), box('minf', box('stbl', stts(entries)))));
function mp4(name, ...traks) {
  const f = path.join(tmp, name);
  fs.writeFileSync(f, Buffer.concat([box('ftyp', Buffer.from('isom'), u32(0)), box('mdat', Buffer.alloc(1000)), box('moov', ...traks)]));
  return f;
}

const cases = [];
const test = (name, fn) => cases.push([name, fn]);

test('mp4Fps: video track after an audio track, moov after mdat', () => {
  const r = mp4Fps(mp4('a.mp4', trak('soun', 0, 48000, [[100, 1024]]), trak('vide', 0, 600, [[89, 10], [1, 11]])));
  assert.deepStrictEqual(r, { fps: 60, timescale: 600, delta: 10 });
});
test('mp4Fps: mdhd version 1, the most common sample duration (variable rate as recorded)', () => {
  const r = mp4Fps(mp4('b.mp4', trak('vide', 1, 90000, [[3, 1500], [40, 1491], [5, 1502]])));
  assert.strictEqual(r.delta, 1491); assert.ok(Math.abs(r.fps - 90000 / 1491) < 1e-9, JSON.stringify(r));
});
test('mp4Fps: no video track, or not an MP4, gives null', () => {
  assert.strictEqual(mp4Fps(mp4('c.mp4', trak('soun', 0, 48000, [[100, 1024]]))), null);
  const junk = path.join(tmp, 'junk.webm'); fs.writeFileSync(junk, Buffer.from([0x1a, 0x45, 0xdf, 0xa3, 0, 0, 0, 0, 0, 0]));
  assert.strictEqual(mp4Fps(junk), null);
  assert.strictEqual(mp4Fps(path.join(tmp, 'missing.mp4')), null);
});
test('a Chrome that never loads the page: restarted once after --start-timeout, then exit 1 naming the phase', () => {
  // node as the "Chrome": it refuses Chrome's flags and exits, so the page never asks for anything
  const t0 = Date.now();
  const r = spawnSync(process.execPath, [VF, mp4('d.mp4', trak('vide', 0, 600, [[10, 10]])), path.join(tmp, 'out'), '1',
    '--chrome', process.execPath, '--port', '9172', '--start-timeout', '2', '--timeout', '60'], { encoding: 'utf8', timeout: 45000 });
  const secs = (Date.now() - t0) / 1000;
  assert.strictEqual(r.status, 1, r.stdout + r.stderr);
  assert.ok(secs < 30, 'took ' + secs + ' s');
  assert.strictEqual((r.stdout.match(/no video metadata after 2 s \(last phase: Chrome started\)/g) || []).length, 2, r.stdout);
  assert.ok(/phase Chrome started \(attempt 2\)/.test(r.stdout) && /failed: no video metadata in 2 Chrome starts/.test(r.stdout), r.stdout);
  assert.ok(/container fps 60\.0000 \(600 \/ 10\)/.test(r.stdout), r.stdout);
  assert.deepStrictEqual(fs.readdirSync(path.join(tmp, 'out')), [], 'Chrome profiles removed, nothing written');
});

let passed = 0, failed = 0;
for (const [name, fn] of cases) {
  try { fn(); console.log('PASS ' + name); passed++; } catch (e) { console.log('FAIL ' + name + ': ' + String(e.message).split('\n').join(' ').slice(0, 600)); failed++; }
}
try { fs.rmSync(tmp, { recursive: true, force: true }); } catch (e) {}
console.log(`RESULT: ${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
