// 14 Dec: the Pause / Continue button on emulated phones through the real page.
// Each phone talks, taps ⏸ Pause: the button must turn into ▶ Continue, the banner must say the voice is saved,
// Done / Change topic must be disabled, and the page must send NO microphone audio while paused.  Then Continue:
// the button is Pause again and the assistant speaks again.  Then End & save; the server's session.json must list
// the pause.  Phone 1 = Bengali, phone 2 = Hindi.
//   OUT_DIR=<server>/interview/out node pause.mjs http://127.0.0.1:7871
import { chromium, devices } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';

const HERE = path.dirname(new URL(import.meta.url).pathname);
const URL_ = (process.argv[2] || 'http://127.0.0.1:7871').replace(/\/$/, '');
const OUTDIR = process.env.OUT_DIR || path.resolve(HERE, '../../interview/out');
const OUT = path.join(HERE, 'results', 'pause_' + new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19));
fs.mkdirSync(OUT, { recursive: true });
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function phone(i, lang) {
  const wav = path.join(HERE, 'audio', `phone_${i}.wav`);
  const row = { phone: i, lang, errors: [], console_errors: [] };
  const browser = await chromium.launch({ headless: true, args: ['--use-fake-ui-for-media-stream',
    '--use-fake-device-for-media-stream', `--use-file-for-fake-audio-capture=${wav}%noloop`, '--disable-audio-output',
    '--autoplay-policy=no-user-gesture-required'] });
  try {
    const ctx = await browser.newContext({ ...devices[i === 1 ? 'Pixel 7' : 'Galaxy S9+'], permissions: ['microphone'] });
    await ctx.addInitScript(() => {                     // count microphone pieces the page sends
      window.__bin = 0;
      const send = WebSocket.prototype.send;
      WebSocket.prototype.send = function (d) { if (typeof d !== 'string') window.__bin++; return send.call(this, d); };
    });
    const page = await ctx.newPage();
    page.on('pageerror', e => row.console_errors.push(String(e).slice(0, 160)));
    await page.goto(URL_ + '/', { waitUntil: 'domcontentloaded' });
    await page.tap(`#langPick .lp[data-lang="${lang}"]`);
    await page.tap('#startBtn');
    await sleep(30000);                                  // greeting + the person's answer
    row.before_label = (await page.textContent('#pauseBtn')).trim();
    await page.tap('#pauseBtn');
    await page.waitForFunction(() => /saved|सेव|সেভ/.test(document.querySelector('#pauseBanner').innerText)
      && /\d+:\d\d/.test(document.querySelector('#pauseBanner').innerText), null, { timeout: 15000 });
    row.paused_label = (await page.textContent('#pauseBtn')).trim();
    row.banner = (await page.textContent('#pauseBanner')).replace(/\s+/g, ' ').trim();
    row.banner_visible = await page.isVisible('#pauseBanner');
    row.status = (await page.textContent('#statusText')).trim();
    row.done_disabled = await page.isDisabled('#doneBtn');
    row.topic_disabled = await page.isDisabled('#topicBtn');
    await page.screenshot({ path: path.join(OUT, `phone${i}_1_paused.png`) });
    const b0 = await page.evaluate(() => window.__bin);
    await sleep(12000);
    row.mic_pieces_sent_while_paused = (await page.evaluate(() => window.__bin)) - b0;
    row.status_after_12s = (await page.textContent('#statusText')).trim();
    await page.tap('#pauseBtn');                         // Continue
    await sleep(500);
    row.resumed_label = (await page.textContent('#pauseBtn')).trim();
    row.banner_hidden = !(await page.isVisible('#pauseBanner'));
    const b1 = await page.evaluate(() => window.__bin);
    let spoke = false;
    for (let k = 0; k < 60 && !spoke; k++) {             // the assistant welcomes them back
      spoke = (await page.evaluate(() => document.body.dataset.s)) === 'speaking';
      if (!spoke) await sleep(500);
    }
    row.assistant_spoke_after_continue = spoke;
    await sleep(6000);
    row.mic_pieces_after_continue = (await page.evaluate(() => window.__bin)) - b1;
    await page.screenshot({ path: path.join(OUT, `phone${i}_2_continued.png`) });
    await page.tap('#endSaveBtn');
    await page.waitForSelector('#savedBox.ok', { timeout: 30000 });
    const saved = (await page.textContent('#savedBox')).replace(/\s+/g, ' ');
    row.session_id = (saved.match(/[a-f0-9]{12}/) || [null])[0];
    await sleep(1000);
    const d = path.join(OUTDIR, lang === 'hi' ? 'sessions_hindi' : 'sessions', row.session_id || '-', 'session.json');
    const meta = JSON.parse(fs.readFileSync(d, 'utf8'));
    row.server_pauses = (meta.summary || {}).pauses || null;
    await ctx.close();
  } catch (e) {
    row.errors.push(String(e).slice(0, 300));
  } finally { await browser.close(); }
  return row;
}

const rows = await Promise.all([phone(1, 'bn'), (async () => { await sleep(3000); return phone(2, 'hi'); })()]);
for (const r of rows) {
  r.ok = !r.errors.length && !r.console_errors.length && /Pause/.test(r.before_label) && /Continue/.test(r.paused_label)
    && r.banner_visible && r.status === 'Paused' && r.status_after_12s === 'Paused' && r.done_disabled && r.topic_disabled
    && r.mic_pieces_sent_while_paused === 0 && /Pause/.test(r.resumed_label) && r.banner_hidden
    && r.assistant_spoke_after_continue && r.mic_pieces_after_continue > 0
    && Array.isArray(r.server_pauses) && r.server_pauses.length === 1 && r.server_pauses[0].seconds >= 10;
  console.log(JSON.stringify(r));
}
console.log('SUMMARY ' + JSON.stringify({ ok: rows.filter(r => r.ok).length, of: rows.length, out: OUT }));
fs.writeFileSync(path.join(OUT, 'result.json'), JSON.stringify(rows, null, 1));
