// Is the Done/Interrupt + End & save row on screen on small real phones (browser bars eat height)?
import { chromium } from 'playwright';
import path from 'node:path';
const HERE = path.dirname(new URL(import.meta.url).pathname);
const URL_ = process.argv[2];
const SIZES = [[360, 560, 'small Android, bars shown'], [360, 640, 'Galaxy A 360x640'], [375, 548, 'iPhone SE w/ bars'],
               [393, 700, 'Pixel 7 w/ bars'], [412, 780, 'big Android'], [640, 360, 'landscape']];
const sleep = ms => new Promise(r => setTimeout(r, ms));
const wav = path.join(HERE, 'audio', 'phone_1.wav');
const browser = await chromium.launch({ headless: true, args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream',
  `--use-file-for-fake-audio-capture=${wav}%noloop`, '--disable-audio-output', '--autoplay-policy=no-user-gesture-required'] });
for (const [w, h, name] of SIZES) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, isMobile: true, hasTouch: true, deviceScaleFactor: 2,
    userAgent: 'Mozilla/5.0 (Linux; Android 13; SM-A145F) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36',
    permissions: ['microphone'] });
  const page = await ctx.newPage();
  await page.goto(URL_ + '/');
  await page.tap('#startBtn');
  for (let i = 0; i < 30 && (await page.evaluate(() => document.body.dataset.s)) !== 'speaking'; i++) await sleep(500);
  await sleep(1500);
  const r = await page.evaluate(() => {
    const vis = id => { const e = document.getElementById(id); if (!e) return 'missing'; const b = e.getBoundingClientRect(), cs = getComputedStyle(e);
      if (cs.display === 'none' || cs.visibility === 'hidden' || b.width === 0) return 'hidden';
      return b.bottom <= innerHeight && b.top >= 0 && b.right <= innerWidth ? 'on screen' : `OFF screen (top ${Math.round(b.top)}, bottom ${Math.round(b.bottom)}, viewport ${innerHeight})`; };
    return { state: document.body.dataset.s, done: vis('doneBtn'), end: vis('endSaveBtn'), mic: vis('micBtn'), label: document.getElementById('doneBtn')?.textContent };
  });
  console.log(`${name.padEnd(28)} ${w}x${h}`, JSON.stringify(r));
  await page.screenshot({ path: path.join(HERE, 'results', `size_${w}x${h}.png`) });
  await page.evaluate(() => document.getElementById('endSaveBtn').click()); await sleep(1500);
  await ctx.close();
}
await browser.close();
