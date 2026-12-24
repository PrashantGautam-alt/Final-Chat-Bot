// 17 Dec: the "▶ Continue this recording" button on emulated phones through the real page.
// Phone 1 (Bengali): talks, taps End & save -> the Continue button must appear; tap it -> the SAME recording id,
//   the assistant speaks again (no new greeting); End & save -> session.json says continued, earlier answers kept.
// Phone 2 (Hindi): talks, then the phone loses its internet (offline 20 s) -> "Connection lost" + the Continue
//   button; back online, tap Continue -> same recording, the assistant speaks; End & save.
//   OUT_DIR=<server>/interview/out node cont.mjs <url>
import { chromium, devices } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';

const HERE = path.dirname(new URL(import.meta.url).pathname);
const URL_ = (process.argv[2] || 'http://127.0.0.1:7871').replace(/\/$/, '');
const OUTDIR = process.env.OUT_DIR || path.resolve(HERE, '../../interview/out');
const OUT = path.join(HERE, 'results', 'cont_' + new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19));
fs.mkdirSync(OUT, { recursive: true });
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function waitSpeaking(page, secs) {
  for (let k = 0; k < secs * 2; k++) {
    if ((await page.evaluate(() => document.body.dataset.s)) === 'speaking') return true;
    await sleep(500);
  }
  return false;
}

async function phone(i, lang, drop) {
  const wav = path.join(HERE, 'audio', `phone_${i}.wav`);
  const row = { phone: i, lang, how: drop ? 'connection lost' : 'End & save', errors: [], console_errors: [] };
  const browser = await chromium.launch({ headless: true, args: ['--use-fake-ui-for-media-stream',
    '--use-fake-device-for-media-stream', `--use-file-for-fake-audio-capture=${wav}%noloop`, '--disable-audio-output',
    '--autoplay-policy=no-user-gesture-required'] });
  try {
    const ctx = await browser.newContext({ ...devices[i === 1 ? 'Pixel 7' : 'Galaxy S9+'], permissions: ['microphone'] });
    const page = await ctx.newPage();
    page.on('pageerror', e => row.console_errors.push(String(e).slice(0, 160)));
    await page.goto(URL_ + '/', { waitUntil: 'domcontentloaded' });
    await page.tap(`#langPick .lp[data-lang="${lang}"]`);
    await page.tap('#startBtn');
    await sleep(40000);                                  // greeting + the person's answers
    row.sid = await page.evaluate(() => (document.querySelector('#t-chat').innerText.match(/ID ([a-f0-9]{12})/) || [])[1] || null);
    row.cont_hidden_while_talking = !(await page.isVisible('#contBtn'));
    if (drop) {
      await ctx.setOffline(true);
      await page.waitForFunction(() => document.body.dataset.s === 'done', null, { timeout: 40000 });
      row.status_after_drop = (await page.textContent('#statusText')).trim();
      await sleep(3000);
      row.cont_shown = await page.isVisible('#contBtn');
      await ctx.setOffline(false);
      await sleep(2000);
    } else {
      await page.tap('#endSaveBtn');
      await page.waitForSelector('#savedBox.ok', { timeout: 30000 });
      await sleep(1000);
      row.cont_shown = await page.isVisible('#contBtn2') || await page.isVisible('#contBtn');
      row.cont_in_summary_panel = await page.isVisible('#contBtn2');
    }
    row.cont_label = row.cont_shown ? (await page.textContent('#contBtn')).trim() : null;
    await page.screenshot({ path: path.join(OUT, `phone${i}_1_ended.png`) });
    const p1 = path.join(OUTDIR, lang === 'hi' ? 'sessions_hindi' : 'sessions', row.sid || '-', 'person_16k.wav');
    row.wav_bytes_before = fs.existsSync(p1) ? fs.statSync(p1).size : null;
    await page.tap((await page.isVisible('#contBtn2')) ? '#contBtn2' : '#contBtn');
    row.continued_line = null;
    for (let k = 0; k < 60 && !row.continued_line; k++) {
      row.continued_line = await page.evaluate(() => (document.querySelector('#t-chat').innerText.match(/continued the same recording[^\n]*/) || [null])[0]);
      if (!row.continued_line) await sleep(500);
    }
    row.sid_after = await page.evaluate(() => [...document.querySelector('#t-chat').innerText.matchAll(/ID ([a-f0-9]{12})/g)].map(m => m[1]).pop() || null);
    row.assistant_spoke = await waitSpeaking(page, 30);
    await sleep(8000);
    row.chat_tail = (await page.textContent('#t-chat')).replace(/\s+/g, ' ').slice(-260);
    await page.screenshot({ path: path.join(OUT, `phone${i}_2_continued.png`) });
    await page.tap('#endSaveBtn');
    await page.waitForSelector('#savedBox.ok', { timeout: 30000 });
    await sleep(1500);
    const meta = JSON.parse(fs.readFileSync(path.join(OUTDIR, lang === 'hi' ? 'sessions_hindi' : 'sessions', row.sid, 'session.json'), 'utf8'));
    row.continued_times = meta.continued_times || 0;
    row.turns = (meta.turns || []).map(t => [t.turn, t.person_seconds]);
    row.wav_bytes_after = fs.statSync(p1).size;
    await ctx.close();
  } catch (e) {
    row.errors.push(String(e).slice(0, 300));
  } finally { await browser.close(); }
  return row;
}

const rows = await Promise.all([phone(1, 'bn', false), (async () => { await sleep(3000); return phone(2, 'hi', true); })()]);
for (const r of rows) {
  r.ok = !r.errors.length && !r.console_errors.length && r.cont_hidden_while_talking && r.cont_shown && !!r.continued_line
    && r.sid && r.sid_after === r.sid && r.assistant_spoke && r.continued_times >= 1
    && r.wav_bytes_before && r.wav_bytes_after >= r.wav_bytes_before;
  console.log(JSON.stringify(r));
}
console.log('SUMMARY ' + JSON.stringify({ ok: rows.filter(r => r.ok).length, of: rows.length, out: OUT,
  test_sessions: rows.map(r => [r.lang, r.sid]) }));
fs.writeFileSync(path.join(OUT, 'result.json'), JSON.stringify(rows, null, 1));
