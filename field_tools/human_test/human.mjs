// Human-like test of the REAL page on a phone screen.  The microphone is virtual: it says each answer only when the
// "person" decides to (after the bot has finished, with a human pause), so turns happen like with a real person -
// unlike a fixed fake-mic file.  Behaviours: fillers + thinking pauses, a long story, a quiet voice with a fan, talking
// over the bot, the Done button, long silence, screen lock (mic stops), network drop, Hindi with mixed words, phone
// sound.  FICTIONAL voices.  Checks what a field person would notice, and what the server saved.
//
//   cd field_tools/human_test && LD_LIBRARY_PATH=../phone_test/alsa-stub node human.mjs http://127.0.0.1:7871 OUT_DIR [names]
import { chromium, devices } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';

const HERE = path.dirname(new URL(import.meta.url).pathname);
const [URL_, OUTDIR, ONLY] = process.argv.slice(2);
const PAR = +(process.env.PAR || 2);
const CLIPS = JSON.parse(fs.readFileSync(path.join(HERE, 'clips', 'clips.json'), 'utf8'));
const RES = path.join(HERE, 'results', new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19));
fs.mkdirSync(RES, { recursive: true });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const rnd = (a, b) => a + Math.random() * (b - a);

const VIRTUAL_MIC = `(() => {
  let actx = null, bus = null, dest = null, qEnd = 0;
  window.__h = { until: 0, gums: 0 };
  function ensure() {
    if (actx) return;
    actx = new AudioContext({ sampleRate: 48000 });
    bus = actx.createGain();
    const nb = actx.createBuffer(1, 48000, 48000), d = nb.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * 0.0015;      // quiet room
    const s = actx.createBufferSource(); s.buffer = nb; s.loop = true; s.connect(bus); s.start();
  }
  navigator.mediaDevices.getUserMedia = async () => {
    ensure(); if (actx.state !== 'running') await actx.resume();
    if (dest) try { bus.disconnect(dest); } catch (e) {}
    dest = actx.createMediaStreamDestination(); bus.connect(dest); window.__h.gums++;
    return dest.stream;
  };
  function buf(b64) {
    const bin = atob(b64), n = bin.length >> 1, b = actx.createBuffer(1, n, 16000), ch = b.getChannelData(0);
    for (let i = 0; i < n; i++) { let v = bin.charCodeAt(2 * i) | (bin.charCodeAt(2 * i + 1) << 8); if (v >= 32768) v -= 65536; ch[i] = v / 32768; }
    return b;
  }
  window.__say = (b64) => {
    ensure(); const b = buf(b64), s = actx.createBufferSource(); s.buffer = b; s.connect(bus);
    const t = Math.max(actx.currentTime + 0.02, qEnd); s.start(t); qEnd = t + b.duration;
    window.__h.until = performance.now() + (qEnd - actx.currentTime) * 1000;
    return b.duration;
  };
  window.__loop = (b64, level) => {                 // background noise for the whole conversation
    ensure(); const g = actx.createGain(); g.gain.value = level; g.connect(bus);
    const s = actx.createBufferSource(); s.buffer = buf(b64); s.loop = true; s.connect(g); s.start();
  };
  window.__lockScreen = () => { if (dest) dest.stream.getTracks().forEach(t => t.stop()); };   // the phone stops the mic
})();`;

const b64 = f => fs.readFileSync(path.join(HERE, 'clips', f)).toString('base64');

async function run(name) {
  const meta = CLIPS[name];
  const lang = name.startsWith('hindi') ? 'hi' : 'bn';
  const row = { name, lang, cut_ins: [], done_presses: 0, auto_done_presses: 0, toasts: [], pops: [], states: [], notes: [],
                page_errors: [], answers_said: 0, voiced_said_s: 0 };
  const browser = await chromium.launch({ headless: true, args: ['--use-fake-ui-for-media-stream', '--disable-audio-output',
    '--autoplay-policy=no-user-gesture-required'] });
  const ctx = await browser.newContext({ ...devices['Pixel 5'], permissions: ['microphone'] });
  const page = await ctx.newPage();
  await page.addInitScript(VIRTUAL_MIC);
  page.on('pageerror', e => row.page_errors.push(String(e).slice(0, 160)));
  page.on('console', m => { if (m.type() === 'error' && !/404/.test(m.text())) row.page_errors.push(m.text().slice(0, 160)); });
  const t0 = Date.now();
  const T = () => +((Date.now() - t0) / 1000).toFixed(1);
  const st = () => page.evaluate(() => document.body.dataset.s).catch(() => 'gone');
  let last = '';
  const watch = setInterval(async () => {          // timeline + every toast / pop-up the person sees
    try {
      const v = await page.evaluate(() => ({ s: document.body.dataset.s, toast: (document.querySelector('#toast') || {}).textContent || '',
        pop: (document.querySelector('#voicePop.on') || {}).innerText || '', warn: getComputedStyle(document.querySelector('#micWarn')).display }));
      if (v.s !== last) { row.states.push(`${T()}:${v.s}`); last = v.s; }
      if (v.toast && row.toasts[row.toasts.length - 1] !== v.toast) row.toasts.push(v.toast);
      const p = v.pop.replace(/\s+/g, ' ');
      if (p && !row.pops.includes(p)) row.pops.push(p);
      if (v.warn !== 'none' && !row.mic_banner_seen) row.mic_banner_seen = T();
    } catch (e) {}
  }, 250);
  const waitState = async (want, ms) => { const end = Date.now() + ms; while (Date.now() < end) { if (want.includes(await st())) return true; await sleep(200); } return false; };
  const botDone = async ms => {                    // the bot finished talking: listening for >= 0.6 s
    const end = Date.now() + ms;
    while (Date.now() < end) { if (await st() === 'listening') { await sleep(600); if (await st() === 'listening') return true; } if (await st() === 'done') return true; await sleep(200); }
    return false;
  };
  try {
    await page.goto(URL_ + '/', { waitUntil: 'domcontentloaded' });
    await page.tap(`#langPick .lp[data-lang="${lang}"]`);
    await page.tap('#startBtn');
    if (name === 'quiet_fan') await page.evaluate(([b, l]) => window.__loop(b, l), [b64('fan.pcm'), 0.9]);
    row.greeting_ok = await waitState(['speaking'], 20000) && await botDone(40000);
    for (let i = 0; i < meta.answers.length; i++) {
      const a = meta.answers[i];
      if (await st() === 'done') { row.notes.push(`ended before answer ${i + 1}`); break; }
      if (name === 'screen_lock' && i === 1) {      // the phone locks: mic stops; the person unlocks and taps the banner
        await page.evaluate(() => window.__lockScreen());
        await sleep(4000);
        row.mic_banner_visible = await page.evaluate(() => getComputedStyle(document.querySelector('#micWarn')).display !== 'none');
        await page.screenshot({ path: path.join(RES, `${name}_banner.png`) });
        if (row.mic_banner_visible) await page.tap('#micWarn');
        await sleep(2000);
        row.mic_reopened = await page.evaluate(() => window.__h.gums);
      }
      if (name === 'talk_over' && i === 1) {       // impatient: starts talking 1.5 s into the bot's reply
        row.talked_over_at = T();
      } else if (name === 'silent_then_talk' && i === 0) {
        await sleep(25000);                        // says nothing for 25 s after the question
        row.after_silence_state = await st();
      } else {
        await sleep(rnd(800, 2000));               // a human pause before answering
      }
      const dur = await page.evaluate(b => window.__say(b), b64(a.file));
      row.answers_said++; row.voiced_said_s += a.voiced;
      const tEnd = Date.now() + dur * 1000;
      while (Date.now() < tEnd - 500) {            // did the bot jump in while the person was still talking?
        const s = await st();
        if ((s === 'thinking' || s === 'speaking') && !(name === 'talk_over' && i === 1)) {
          row.cut_ins.push({ answer: i + 1, at_s_into_answer: +((dur * 1000 - (tEnd - Date.now())) / 1000).toFixed(1), of_s: +dur.toFixed(1), state: s });
          break;
        }
        await sleep(200);
      }
      while (Date.now() < tEnd) await sleep(100);
      if (name === 'network_drop' && i === 1) {    // signal lost for 8 s right after this answer
        // signal lost for DROP_S: with BLACKHOLE_FLAG (blackhole_proxy.py in front of the server) bytes really vanish
        const flag = process.env.BLACKHOLE_FLAG, dropS = +(process.env.DROP_S || 25);
        if (flag) fs.writeFileSync(flag, '1'); else await ctx.setOffline(true);
        row.offline_at = T(); await sleep(dropS * 1000);
        row.during_drop = await page.evaluate(() => document.body.dataset.s + ' | ' + ((document.querySelector('#savedBox') || {}).innerText || '') + ' | ' + ((document.querySelector('#hint') || {}).textContent || ''));
        await page.screenshot({ path: path.join(RES, `${name}_during_drop.png`) });
        if (flag) fs.rmSync(flag, { force: true }); else await ctx.setOffline(false);
        row.online_again_at = T();
        await page.waitForSelector('#savedBox.ok, #savedBox.bad', { timeout: 120000 }).catch(() => {});
        row.lost_detected_s = +(T() - row.offline_at).toFixed(1);
        row.after_drop = await page.evaluate(() => ({ s: document.body.dataset.s, saved: (document.querySelector('#savedBox') || {}).className + ' | ' + ((document.querySelector('#savedBox') || {}).innerText || '') }));
        await page.screenshot({ path: path.join(RES, `${name}_after_drop.png`) });
        break;
      }
      if (name === 'done_button') { await sleep(300); await page.tap('#doneBtn'); row.done_presses++; row.done_press_t = row.done_press_t || T(); }
      const isBye = /ধন্যবাদ|धन्यवाद/.test(a.text);
      const replied = await waitState(['thinking', 'speaking', 'done'], 15000);
      if (!replied) {                              // no reply after 15 s: a person would press Done
        row.auto_done_presses++; await page.tap('#doneBtn').catch(() => {});
        await waitState(['thinking', 'speaking', 'done'], 15000);
      }
      if (isBye) { row.ended_by_goodbye = await waitState(['done'], 45000); break; }
      if (!(name === 'talk_over' && i === 0)) await botDone(60000);
      else {                                        // next answer starts 1.5 s into the bot's reply
        await waitState(['speaking'], 20000); await sleep(1500);
      }
      if (i === 1) await page.screenshot({ path: path.join(RES, `${name}_mid.png`) });
    }
    if (await st() !== 'done' && !row.after_drop) {
      row.pressed_end_save = T(); await page.tap('#endSaveBtn').catch(() => {});
    }
    await page.waitForSelector('#savedBox.ok, #savedBox.bad', { timeout: 30000 }).catch(() => {});
    row.saved_box = await page.evaluate(() => { const b = document.querySelector('#savedBox'); return b ? `${b.className} | ${b.innerText.replace(/\s+/g, ' ')}` : ''; });
    row.session_id = ((await page.evaluate(() => document.body.innerText)).match(/ID ([a-f0-9]{12})/) || [])[1] || null;
    await page.screenshot({ path: path.join(RES, `${name}_end.png`) });
  } catch (e) {
    row.error = String(e).slice(0, 300);
  } finally {
    clearInterval(watch);
    row.total_s = T();
    await browser.close();
  }
  // what the server kept
  await sleep(3000);
  if (row.session_id) {
    const dir = path.join(OUTDIR, lang === 'hi' ? 'sessions_hindi' : 'sessions', row.session_id);
    try {
      const sj = JSON.parse(fs.readFileSync(path.join(dir, 'session.json'), 'utf8'));
      row.server = { files: Object.keys(sj.files || {}), saved_speech_s: sj.real_speech_seconds, turns: (sj.turns || []).length,
        stop: sj.summary && sj.summary.ended_because, notes: (sj.turns || []).map(t => t.note).filter(Boolean) };
    } catch (e) { row.server = { error: 'no session.json: ' + String(e).slice(0, 80), files_on_disk: fs.existsSync(dir) ? fs.readdirSync(dir) : [] }; }
    const log = fs.readdirSync(OUTDIR).find(f => f.includes(row.session_id) && f.endsWith('.jsonl'));
    if (log) {
      const ev = fs.readFileSync(path.join(OUTDIR, log), 'utf8').trim().split('\n').map(l => { try { return JSON.parse(l); } catch (e) { return {}; } });
      const kinds = {}; ev.forEach(e => kinds[e.kind] = (kinds[e.kind] || 0) + 1);
      row.server_events = kinds;
      row.corrections = ev.filter(e => e.kind === 'correction').map(e => e.data.reason);
      row.bot_lines = ev.filter(e => e.kind === 'turn').map(e => (e.data.said || '').slice(0, 110));
      row.heard = ev.filter(e => e.kind === 'turn').map(e => (e.data.heard || '').slice(0, 80));
      row.errors_logged = ev.filter(e => /error|fail/i.test(e.kind)).map(e => `${e.kind}: ${JSON.stringify(e.data).slice(0, 120)}`);
    }
  }
  return row;
}

const names = ONLY ? ONLY.split(',') : Object.keys(CLIPS);
const rows = [];
for (let i = 0; i < names.length; i += PAR) {
  const batch = names.slice(i, i + PAR);
  console.log(new Date().toISOString().slice(11, 19), 'running', batch.join(', '));
  const got = await Promise.all(batch.map((n, k) => sleep(k * 4000).then(() => run(n))));
  for (const r of got) { rows.push(r); console.log(JSON.stringify(r)); }
  fs.writeFileSync(path.join(RES, 'result.json'), JSON.stringify(rows, null, 1));
}
console.log('saved', path.join(RES, 'result.json'));
