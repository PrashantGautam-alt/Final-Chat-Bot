/* Custom mode with fixed questions: a friendly chat about a trip (24 Dec).  Loaded only with CHATBOT_FIXED_QUESTIONS=1, after
   custom_live.js, which adds "Custom mode - Question 1 of N", Next question etc. to the generic screen.
   This file is the start: the Generic / Custom switch on the home screen.  In Custom a tap on a language starts at once.
   The questions are in interview/fixed_questions.json on the server; the page never gets the list. */
(function () {
  if (new URLSearchParams(location.search).get('mode') === 'ptt') return;
  const OWN = document.currentScript.dataset.own === '1';            // the admin's own questions are active (admin.js): not about a trip
  const $ = s => document.querySelector(s), KEY = 'fixedNow', MAX_AGE = 6 * 3600e3;
  const get = k => { try { return JSON.parse(sessionStorage.getItem(k)); } catch (e) { return null; } }, put = (k, v) => { try { v ? sessionStorage.setItem(k, JSON.stringify(v)) : sessionStorage.removeItem(k); } catch (e) {} };
  let custom = !!get('fixedMode'), now = get(KEY);                    // now = {sid, lang, n, of, t}: an interview of this tab that is not complete
  if (now && Date.now() - now.t > MAX_AGE) put(KEY, now = null);
  const css = document.createElement('style');
  css.textContent = `
  .modesw{display:flex;align-items:center;justify-content:center;gap:14px;font:500 15px var(--font);margin:4px 0 18px}
  .modesw .ml{background:none;border:0;padding:8px 2px;cursor:pointer;color:var(--text);opacity:.45;transition:opacity .2s;min-width:62px}
  .modesw .ml:first-child{text-align:right}.modesw .ml:last-child{text-align:left}.modesw .ml.on{opacity:1}
  .modesw .tr0{position:relative;width:64px;height:32px;flex:none;border:0;border-radius:999px;background:#9a9a9a;cursor:pointer;padding:0}
  .modesw .tr0 i{position:absolute;left:3px;top:3px;width:26px;height:26px;border-radius:50%;background:#eef0ef;transition:transform .22s ease}
  .modesw .tr0[aria-checked=true] i{transform:translateX(32px)}.modesw button:focus-visible{outline:2px solid var(--orange);outline-offset:2px}
  .tripnote{display:none;text-align:center;font:500 16px/1.5 var(--font);margin:0 0 14px}.tripnote small{display:block;color:var(--muted);font-size:14px}
  body.trip #home .tripnote{display:block}body.trip #startBtn,body.trip #home .cards{display:none}
  body.trip .lp,body.trip .lp.on{color:var(--text);border-color:var(--orange);box-shadow:none}.modesw{margin-top:16px}
  #tripCont{display:none;margin:0 auto 16px}body.trip #tripCont.on{display:block}
  @media (prefers-reduced-motion:reduce){.modesw .tr0 i{transition:none}}`;
  document.head.appendChild(css);
  const el = (html) => { const d = document.createElement('div'); d.innerHTML = html; return d.firstElementChild; };
  const sw = el('<div class="modesw"><button class="ml" type="button">Generic</button><button class="tr0" type="button" role="switch" aria-label="Generic / Custom"><i></i></button><button class="ml" type="button">Custom</button></div>');
  const note = el('<p class="tripnote">আপনার যাত্রা নিয়ে একটু গল্প · आपकी यात्रा के बारे में थोड़ी बातें<small>A friendly chat about your trip. Tap a language to start.</small></p>');
  const TRIP = note.innerHTML;
  window.fixedNote = own => { note.innerHTML = own ? 'একটু গল্প, কয়েকটা প্রশ্ন · थोड़ी बातें, कुछ सवाल<small>A friendly chat with a few questions. Tap a language to start.</small>' : TRIP; };
  if (OWN) fixedNote(true);
  const cont = el('<button class="cta contbtn" id="tripCont" type="button"></button>');
  $('#langPick').before(sw, cont, note);
  const [g, t, c] = sw.children;
  function paint() {
    document.body.classList.toggle('trip', custom); g.classList.toggle('on', !custom); c.classList.toggle('on', custom); t.setAttribute('aria-checked', custom);
    cont.classList.toggle('on', !!now);
    if (now) cont.textContent = `${now.lang === 'hi' ? '▶ फिर से जारी रखें' : '▶ আবার চালিয়ে যান'} · Continue (question ${now.n} of ${now.of})`;
  }
  const mode = x => { custom = x; put('fixedMode', x || null); paint(); };
  g.onclick = () => mode(false); c.onclick = () => mode(true); t.onclick = () => mode(!custom);

  const job = (lang, more) => ({lang, of: 1, known: !!more, fields: {fixed: true}, resumable: true, message, ...more,
    title: (p, phase) => 'Custom mode - ' + (phase === 'bye' ? 'All questions done' : p && p.known !== false ? `Question ${p.n} of ${p.of}` : '…'),
    back: () => { if (began) put(KEY, now = null); paint(); }});       // New conversation: the next person starts fresh
  let sid = null, lang = 'bn', began = false;                        // began = the server really started it (not: microphone blocked)
  function message(m) {
    if (m.type === 'started') { sid = m.session_id; began = true; }
    if (m.continue_failed) { put(KEY, now = null); paint(); }
    const p = m.type === 'question' ? m : m.stats && m.stats.custom; if (!p || !sid) return;
    now = p.statuses.some(s => s === 'not answered') ? {sid, lang, n: p.n, of: p.of, t: Date.now()} : null; put(KEY, now); paint();
  }
  document.querySelectorAll('#langPick .lp').forEach(b => b.addEventListener('click', () => {      // (after the page's own handler: the language is set)
    if (!custom || document.body.classList.contains('hf-running')) return;
    if (window.LocationRule && !LocationRule.ready(() => b.click())) return;      // location is required: a "Continue" that is offered stays
    sid = null; began = false; lang = b.dataset.lang; put(KEY, now = null); paint(); CustomLive.run(job(lang));
  }));
  cont.onclick = () => { if (!now) return; const x = now; sid = x.sid; began = false; lang = x.lang; CustomLive.run(job(lang, {of: x.of, n: x.n}), x.sid); };
  paint();
})();
