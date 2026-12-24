// Several PHONES at once on the real page (not a simulation of the protocol): each phone is its own Chromium with
// an Android phone's screen, touch and user agent, a fake microphone playing fictional Bengali answers
// (audio/phone_N.wav from make_phone_audio.py) and a silent fake speaker.  Each phone taps Start, talks hands-free,
// says goodbye; we watch the page's own status, count the turns, take screenshots and check the server saved it.
//
//   cd ~/Navneet/chatbot_store/field_tools/phone_test
//   ./run.sh 4                                  # 4 phones on the public link (from ../logs/tunnel-status.txt)
//   ./run.sh 2 http://127.0.0.1:7870            # 2 phones on this server directly
//
import { chromium, devices } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';

const HERE = path.dirname(new URL(import.meta.url).pathname);
const N = +(process.argv[2] || 4);
const URL_ = (process.argv[3] || '').replace(/\/$/, '');
const STAGGER_S = +(process.env.STAGGER || 3);
const MODELS = ['Pixel 7', 'Galaxy S9+', 'Pixel 5', 'Galaxy S8', 'Pixel 4a (5G)', 'Galaxy Tab S4'];
const OUTDIR = process.env.OUT_DIR || path.resolve(HERE, '../../interview/out');     // the server's interview/out
const LANGS = (process.env.LANGS || 'bn,hi').split(',');                                 // phone 1 = first, phone 2 = second, ...
const SESSION_DIRS = [path.join(OUTDIR, 'sessions'), path.join(OUTDIR, 'sessions_hindi')];
const OUT = path.join(HERE, 'results', new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19));
fs.mkdirSync(OUT, { recursive: true });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const stamp = () => new Date().toISOString().slice(11, 19);

async function wavSeconds(f) { const b = fs.readFileSync(f); return (b.length - 44) / 32000; }

async function phone(i) {
  await sleep((i - 1) * STAGGER_S * 1000);
  const model = MODELS[(i - 1) % MODELS.length];
  const wav = path.join(HERE, 'audio', `phone_${i}.wav`);
  const lang = LANGS[(i - 1) % LANGS.length];
  const row = { phone: i, model, lang, errors: [], console_errors: [], states: [] };
  const browser = await chromium.launch({
    headless: true,
    args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream',
           `--use-file-for-fake-audio-capture=${wav}%noloop`, '--disable-audio-output',
           '--autoplay-policy=no-user-gesture-required'],
  });
  try {
    const ctx = await browser.newContext({ ...devices[model], permissions: ['microphone'] });
    const page = await ctx.newPage();
    page.on('console', m => { if (m.type() === 'error') row.console_errors.push(m.text().slice(0, 160)); });
    page.on('pageerror', e => row.console_errors.push(String(e).slice(0, 160)));
    const t0 = Date.now();
    await page.goto(URL_ + '/', { waitUntil: 'domcontentloaded', timeout: 45000 });
    row.page_load_s = +((Date.now() - t0) / 1000).toFixed(2);
    row.secure_mic_ok = await page.evaluate(() => !!(window.isSecureContext && navigator.mediaDevices));
    await page.tap(`#langPick .lp[data-lang="${lang}"]`);
    await page.screenshot({ path: path.join(OUT, `phone${i}_1_home.png`) });
    await page.tap('#startBtn');
    const tStart = Date.now();
    const talkMs = (await wavSeconds(wav)) * 1000;
    let last = '', shot = false;
    while (Date.now() - tStart < talkMs + 60000) {
      const st = await page.evaluate(() => ({ s: document.body.dataset.s, cap: (document.querySelector('#hint') || {}).textContent || '' }));
      if (st.s !== last) { row.states.push(`${((Date.now() - tStart) / 1000).toFixed(0)}s:${st.s}`); last = st.s; }
      if (!shot && st.s === 'speaking' && Date.now() - tStart > 25000) {
        await page.screenshot({ path: path.join(OUT, `phone${i}_2_talking.png`) }); shot = true;
      }
      if (st.s === 'done') break;
      // 7 Dec: the separate button. While the bot talks it is "✋ Interrupt"; while the person talks "✓ Done – reply"
      const pop = await page.evaluate(() => { const v = document.querySelector('#voicePop.on'); return v ? v.innerText.replace(/\s+/g, ' ') : ''; });
      if (pop && !(row.voice_pops || []).includes(pop)) (row.voice_pops = row.voice_pops || []).push(pop);
      if (!row.tapped_interrupt && st.s === 'speaking' && Date.now() - tStart > 30000) {
        await sleep(800);
        if (await page.evaluate(() => document.body.dataset.s) !== 'speaking') { await sleep(1000); continue; }
        row.interrupt_label = await page.textContent('#doneBtn');
        await page.tap('#doneBtn');
        await sleep(400);
        row.tapped_interrupt = { label: row.interrupt_label, state_after: await page.evaluate(() => document.body.dataset.s),
                                 toast: await page.evaluate(() => (document.querySelector('#toast') || {}).textContent || '') };
        if (!shot) { await page.screenshot({ path: path.join(OUT, `phone${i}_2_after_interrupt.png`) }); }
      }
      if (st.s === 'listening' && !row._listenSince) row._listenSince = Date.now();
      if (st.s !== 'listening') row._listenSince = 0;
      if (row.tapped_interrupt && !row.tapped_done && st.s === 'listening' && Date.now() - row._listenSince > 4000) {
        row.done_label = await page.textContent('#doneBtn');
        await page.tap('#doneBtn');
        await sleep(800);
        row.tapped_done = { label: row.done_label, toast: await page.evaluate(() => (document.querySelector('#toast') || {}).textContent || '') };
        await page.screenshot({ path: path.join(OUT, `phone${i}_2b_done.png`) });
      }
      // 10 Dec: "Change topic" (random new topic). Tapped once, after Done; the toast names the new topic
      if (row.tapped_done && !row.tapped_topic && (st.s === 'listening' || st.s === 'speaking')) {
        const label = await page.textContent('#topicBtn');
        const vis = await page.isVisible('#topicBtn');
        await page.tap('#topicBtn');
        let toast = '';
        for (let k = 0; k < 20 && !/🔀/.test(toast); k++) {
          await sleep(500);
          toast = await page.evaluate(() => (document.querySelector('#toast') || {}).textContent || '');
        }
        row.tapped_topic = { label, visible: vis, toast };
        await page.screenshot({ path: path.join(OUT, `phone${i}_2c_topic.png`) });
      }
      if (Date.now() - tStart > talkMs + 5000 && st.s !== 'thinking' && !row.pressed_end_save) {   // still going: End & save
        row.pressed_end_save = true;
        await page.tap('#endSaveBtn').catch(() => {});
        await sleep(1000);
      }
      await sleep(1000);
    }
    row.talk_s = +((Date.now() - tStart) / 1000).toFixed(0);
    row.final_state = await page.evaluate(() => document.body.dataset.s);
    row.final_text = await page.evaluate(() => (document.querySelector('#hint') || {}).textContent || '');
    await page.screenshot({ path: path.join(OUT, `phone${i}_3_end.png`) });
    row.summary = await page.evaluate(() => {
      const t = document.querySelector('#t-sum'); return t ? t.innerText.replace(/\s+/g, ' ').slice(0, 400) : '';
    });
    row.session_id = (row.summary.match(/\b[a-f0-9]{12}\b/) || [null])[0];
    row.toasts = await page.evaluate(() => (document.querySelector('#toast') || {}).textContent || '');
    await page.waitForSelector('#savedBox.ok, #savedBox.bad', { timeout: 20000 }).catch(() => {});
    row.saved_message = await page.evaluate(() => { const b = document.querySelector('#savedBox'); return b ? `${b.className} | ${b.innerText}` : ''; });
    row.brand = await page.evaluate(() => document.querySelector('.brand span').textContent);
    await ctx.close();
  } catch (e) {
    row.errors.push(String(e).slice(0, 200));
  } finally {
    await browser.close();
  }
  return row;
}

async function loadWatch(stop, peak) {
  while (!stop.done) {
    try { const r = await (await fetch(URL_ + '/api/load')).json(); peak.max = Math.max(peak.max, r.live); peak.cap = r.max; } catch (e) {}
    await sleep(2000);
  }
}

const listAll = () => SESSION_DIRS.flatMap(d => fs.existsSync(d) ? fs.readdirSync(d).map(x => path.join(d, x)) : []);
const before = new Set(listAll());
console.log(`${stamp()} ${N} phones -> ${URL_}  (screenshots: ${OUT})`);
const stop = { done: false }, peak = { max: 0, cap: null };
const watch = loadWatch(stop, peak);
const rows = await Promise.all(Array.from({ length: N }, (_, k) => phone(k + 1)));
stop.done = true; await watch;
await sleep(4000);                                       // the server saves the recordings after the end
const fresh = listAll().filter(d => !before.has(d));
const saved = fresh.map(d => ({ id: path.basename(d), folder: path.basename(path.dirname(d)), files: fs.readdirSync(d) }));
for (const r of rows) {
  const turns = r.states.filter(s => s.endsWith(':speaking')).length;
  r.bot_spoke_times = turns;
  r.ok = r.errors.length === 0 && r.final_state === 'done' && turns >= 3
    && r.tapped_interrupt && r.tapped_interrupt.state_after === 'listening' && /Interrupt/.test(r.tapped_interrupt.label)
    && (r.voice_pops || []).length >= 1 && /savedbox on ok/.test(r.saved_message || '')
    && r.tapped_topic && r.tapped_topic.visible && /Change topic/.test(r.tapped_topic.label) && /🔀/.test(r.tapped_topic.toast)
    && saved.some(x => x.folder === (r.lang === 'hi' ? 'sessions_hindi' : 'sessions') && x.files.includes('person_16k.wav'));
  console.log(JSON.stringify(r));
}
const busy = rows.filter(r => /busy/i.test(r.final_text + r.toasts)).length;
const summary = {
  phones: N, url: URL_, ok: rows.filter(r => r.ok).length, busy_message: busy,
  peak_live_on_server: peak.max, server_cap: peak.cap,
  recordings_saved: saved.filter(s => s.files.includes('person_16k.wav')).length, new_session_folders: saved.length,
  page_errors: rows.reduce((a, r) => a + r.console_errors.length, 0),
};
console.log('SUMMARY ' + JSON.stringify(summary));
fs.writeFileSync(path.join(OUT, 'result.json'), JSON.stringify({ summary, rows, saved }, null, 1));
console.log(`saved ${path.join(OUT, 'result.json')}`);
