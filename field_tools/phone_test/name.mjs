// 11 Dec: "name your recording or skip" at the end, on emulated phones through the real page.
// Phone 1 talks, taps End & save, taps Download, types a Bengali name, taps Save: the phone must download
// "<name>.wav" and the server must hold the same file under that name (+ session.json recording_name).
// Phone 2 does the same but taps Skip: download "person_<id>.wav", nothing named on the server.
// Also measures End & save -> "✓ Saved on the server" on the phone.
//   OUT_DIR=<server>/interview/out node name.mjs http://127.0.0.1:7871
import { chromium, devices } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';

const HERE = path.dirname(new URL(import.meta.url).pathname);
const URL_ = (process.argv[2] || 'http://127.0.0.1:7871').replace(/\/$/, '');
const OUTDIR = process.env.OUT_DIR || path.resolve(HERE, '../../interview/out');
const OUT = path.join(HERE, 'results', 'name_' + new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19));
fs.mkdirSync(OUT, { recursive: true });
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function phone(i, mode) {
  const wav = path.join(HERE, 'audio', `phone_${i}.wav`);
  const row = { phone: i, mode, errors: [], console_errors: [] };
  const browser = await chromium.launch({ headless: true, args: ['--use-fake-ui-for-media-stream',
    '--use-fake-device-for-media-stream', `--use-file-for-fake-audio-capture=${wav}%noloop`, '--disable-audio-output',
    '--autoplay-policy=no-user-gesture-required'] });
  try {
    const ctx = await browser.newContext({ ...devices[i === 1 ? 'Pixel 7' : 'Galaxy S9+'], permissions: ['microphone'], acceptDownloads: true });
    const page = await ctx.newPage();
    page.on('pageerror', e => row.console_errors.push(String(e).slice(0, 160)));
    await page.goto(URL_ + '/', { waitUntil: 'domcontentloaded' });
    await page.tap('#langPick .lp[data-lang="bn"]');
    await page.tap('#startBtn');
    await sleep(40000);                                  // greeting + a couple of answers
    const t0 = Date.now();
    await page.tap('#endSaveBtn');
    await page.waitForSelector('#savedBox.ok', { timeout: 30000 });
    row.end_to_saved_s = +((Date.now() - t0) / 1000).toFixed(2);
    row.saved_text = (await page.textContent('#savedBox')).replace(/\s+/g, ' ');
    await sleep(300);
    row.namebox_visible = await page.isVisible('#dlStart');
    row.dl_label = await page.textContent('#dlStart');
    row.convo_link_shown = await page.evaluate(() => ((document.querySelector('#t-sum') || {}).innerText || '').includes('Download full conversation'));
    row.namebox_in_summary = await page.evaluate(() => !!document.querySelector('#t-sum #nameBox'));
    row.session_id = (row.saved_text.match(/[a-f0-9]{12}/) || [null])[0];
    await page.screenshot({ path: path.join(OUT, `phone${i}_1_saved.png`) });
    await page.tap('#dlStart');
    row.form_visible = await page.isVisible('#recName');
    await page.screenshot({ path: path.join(OUT, `phone${i}_2_form.png`) });
    const dlP = page.waitForEvent('download', { timeout: 20000 });
    if (mode === 'name') {
      await page.fill('#recName', 'রহিম কলকাতা ১');
      await page.tap('#nmSave');
    } else {
      await page.tap('#nmSkip');
    }
    const dl = await dlP;
    row.downloaded_as = dl.suggestedFilename();
    const local = path.join(OUT, `phone${i}_${row.downloaded_as}`);
    await dl.saveAs(local);
    row.downloaded_bytes = fs.statSync(local).size;
    await sleep(800);
    row.msg = await page.textContent('#nmMsg');
    await page.screenshot({ path: path.join(OUT, `phone${i}_3_done.png`) });
    // server side
    const d = path.join(OUTDIR, 'sessions', row.session_id || '-');
    const meta = JSON.parse(fs.readFileSync(path.join(d, 'session.json'), 'utf8'));
    row.server_recording_name = meta.recording_name || null;
    row.server_files = fs.readdirSync(d);
    const person = fs.statSync(path.join(d, 'person_16k.wav'));
    row.person_bytes = person.size;
    if (meta.recording_file) {
      const named = fs.statSync(path.join(d, meta.recording_file));
      row.server_named_same_file = named.ino === person.ino;
    }
    await ctx.close();
  } catch (e) {
    row.errors.push(String(e).slice(0, 300));
  } finally { await browser.close(); }
  return row;
}

const rows = await Promise.all([phone(1, 'name'), (async () => { await sleep(3000); return phone(2, 'skip'); })()]);
for (const r of rows) {
  r.ok = !r.errors.length && r.namebox_visible && r.form_visible && !r.convo_link_shown && r.downloaded_bytes === r.person_bytes
    && (r.mode === 'name' ? r.downloaded_as === 'রহিম_কলকাতা_১.wav' && r.server_recording_name === 'রহিম_কলকাতা_১' && r.server_named_same_file
                          : r.downloaded_as === `person_${r.session_id}.wav` && !r.server_recording_name);
  console.log(JSON.stringify(r));
}
console.log('SUMMARY ' + JSON.stringify({ ok: rows.filter(r => r.ok).length, of: rows.length, out: OUT }));
fs.writeFileSync(path.join(OUT, 'result.json'), JSON.stringify(rows, null, 1));
