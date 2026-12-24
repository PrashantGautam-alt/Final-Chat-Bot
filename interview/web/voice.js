/* Male / Female voice of the bot (24 Dec).  Loaded only with CHATBOT_VOICE_SWITCH=1, before custom.js.
   Chosen on the start screens.  Every page load starts on Female: a choice is never remembered (the professor's decision).
   The server keeps the voice of each conversation, so "Continue this recording" goes on with it. */
(function () {
  const get = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch (e) { return d; } };
  let voice = 'female';                                                       // the voice of before
  try { localStorage.removeItem('botVoice'); } catch (e) {}                    // from the version that remembered it
  const all = [], hindi = () => get('customLang', 'en') === 'hi';             // same language as the Generic / Custom switch
  const css = document.createElement('style');
  css.textContent = `
  .voicesw{display:flex;align-items:center;justify-content:center;gap:14px;margin-top:12px;font:500 15px var(--font)}
  .langpick + .voicesw{margin-top:16px}.voicesw + .cta{margin-top:16px}
  .voicesw .ml{background:none;border:0;padding:8px 2px;cursor:pointer;color:var(--text);opacity:.45;transition:opacity .2s;min-width:56px}
  .voicesw .ml:first-child{text-align:right}.voicesw .ml:last-child{text-align:left}
  .voicesw .ml.on{opacity:1}
  .voicesw .tr0{position:relative;width:64px;height:32px;flex:none;border:0;border-radius:999px;background:#9a9a9a;cursor:pointer;padding:0}
  .voicesw .tr0 i{position:absolute;left:3px;top:3px;width:26px;height:26px;border-radius:50%;background:#eef0ef;transition:transform .22s ease}
  .voicesw .tr0[aria-checked=true] i{transform:translateX(32px)}
  .voicesw button:focus-visible{outline:2px solid var(--orange);outline-offset:2px}
  @media (prefers-reduced-motion:reduce){.voicesw .tr0 i{transition:none}}`;
  document.head.appendChild(css);
  const button = (cls, fn) => { const b = document.createElement('button'); b.type = 'button'; b.className = cls; b.onclick = fn; return b; };
  function set(v) {
    voice = v;
    all.forEach(w => w.paint()); dispatchEvent(new Event('bot-voice'));
  }
  function make() {
    const w = document.createElement('div'), m = button('ml', () => set('male')), t = button('tr0', () => set(voice === 'male' ? 'female' : 'male')), f = button('ml', () => set('female'));
    w.className = 'voicesw'; t.setAttribute('role', 'switch'); t.append(document.createElement('i')); w.append(m, t, f);
    w.paint = () => { m.textContent = hindi() ? 'पुरुष' : 'Male'; f.textContent = hindi() ? 'महिला' : 'Female'; m.classList.toggle('on', voice === 'male'); f.classList.toggle('on', voice === 'female');
      t.setAttribute('aria-checked', voice === 'female'); t.setAttribute('aria-label', (hindi() ? 'आवाज़: ' : 'Voice: ') + `${m.textContent} / ${f.textContent}`); };
    w.paint(); all.push(w); return w;
  }
  addEventListener('pageshow', e => { if (e.persisted) set('female'); });      // the phone brings an old page back: also a reopening
  window.VoiceSwitch = {get: () => voice, make};
  if (new URLSearchParams(location.search).get('mode') !== 'ptt') document.querySelector('#langPick').after(make());      // push-to-talk keeps its one voice
})();
