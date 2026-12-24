// Old page copies on phones: (1) an old copy (no build tag) must be told to reload, (2) a new page whose build differs
// from the server's must reload itself when the tab comes back.
import { chromium, devices } from 'playwright';
import fs from 'node:fs';
const [URL_, OLD] = process.argv.slice(2);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const browser = await chromium.launch({ headless: true, args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', '--disable-audio-output'] });
// (1) old copy: run with OLD=1 while the server's index.html is temporarily the old file
if (process.env.OLD === '1') { const ctx = await browser.newContext({ ...devices['Pixel 7'], permissions: ['microphone'] });
  const page = await ctx.newPage();
  page.on('websocket', w => { w.on('framesent', f => console.log('  sent', String(f.payload).slice(0, 80))); w.on('framereceived', f => { if (typeof f.payload === 'string') console.log('  got', f.payload.slice(0, 80)); }); });
  page.on('console', m => console.log('  console', m.type(), m.text().slice(0, 120)));
  await page.goto(URL_ + '/'); await page.tap('#startBtn'); await sleep(4000);
  console.log('  state', await page.evaluate(() => document.body.dataset.s + ' | ' + (document.querySelector('#hint') || {}).textContent + ' | ' + (document.querySelector('#toast') || {}).textContent));
  const txt = await page.evaluate(() => document.body.innerText);
  console.log('old copy -> told to reload:', /old copy/i.test(txt), '| has doneBtn:', await page.$('#doneBtn') !== null);
  await ctx.close(); }
// (2) new page
// server says another build -> reloads by itself
if (process.env.OLD !== '1')
{ const ctx = await browser.newContext({ ...devices['Pixel 7'], permissions: ['microphone'] });
  const page = await ctx.newPage(); let loads = 0, fake = false;
  page.on('load', () => loads++);
  await page.route(URL_ + '/api/info', async r => { const res = await r.fetch(); const j = await res.json();
    if (fake) j.page_build = 'newer-build'; r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(j) }); });
  await page.goto(URL_ + '/'); await sleep(1500); const before = loads;
  fake = true;
  await page.evaluate(() => { Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true }); document.dispatchEvent(new Event('visibilitychange')); });
  await sleep(2500);
  console.log('tab back + newer build on server -> reloaded exactly once:', loads - before === 1, `(loads ${before} -> ${loads})`, page.url());
  fake = false; await page.unroute(URL_ + '/api/info');
  await ctx.close(); }
await browser.close();
