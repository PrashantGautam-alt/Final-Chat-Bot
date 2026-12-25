/* Custom mode on the generic screen (24 Dec).  Loaded only with CHATBOT_CUSTOM_LIVE=1, before custom.js.
   custom.js keeps the Generic / Custom switch and the upload; this file shows the check screen (original + translation + easier
   version), starts the generic conversation with the approved questions, and adds what is different on the generic screen:
   "Custom mode - Question 2 of 7", Next question instead of Change topic, "One moment...", the answers in the summary.
   The server decides everything (interview/custom_live.py). */
(function () {
  const HI = {of: (a, b) => `सवाल ${a} / ${b}`, mode: 'कस्टम मोड', over: 'सारे सवाल पूरे', free: 'खुली बातचीत', next: '⏭ अगला सवाल · Next question', going: 'अगला सवाल…', slow: 'एक मिनट… · One moment…', offer: 'जवाब आने में देर हो रही है। · The reply is taking long.',
    retry: '↻ फिर कोशिश · Retry', wait: 'एक पल रुकिए · Please wait a moment', full: 'सर्वर पर जगह नहीं बची, इसलिए बातचीत रोक दी गई। ऊपर लिखी आवाज़ सेव है; आख़िरी जवाब शायद सेव नहीं हुआ। कृपया ज़िम्मेदार व्यक्ति को बताइए। · The server storage is full, so we stopped. The voice shown above is saved; your last answer may not be. Please tell the person in charge.', quiet: 'कुछ सुनाई नहीं दिया, इसलिए रोक दिया। आवाज़ सेव है। · We heard nothing, so it is paused.', title: 'क्या ये सवाल सही हैं?', sub: 'हर सवाल ठीक इन्हीं शब्दों में पूछा जाएगा। समझ न आए या जवाब न पता हो तो आसान रूप पूछा जाएगा।', asked: 'पूछा जाएगा', easy: 'आसान रूप', go: 'इंटरव्यू शुरू करें',
    other: 'दूसरी फ़ाइल चुनें', again: 'फिर से अनुवाद करें', working: 'सवाल तैयार हो रहे हैं… कुछ सेकंड लगेंगे।', pickS: 'एक टेक्स्ट फ़ाइल (.txt) अपलोड करें: हर लाइन में एक सवाल, ज़्यादा से ज़्यादा 20। सवाल अंग्रेज़ी, हिन्दी या बांग्ला में हो सकते हैं; बातचीत ऊपर चुनी भाषा में होगी।', retryT: 'फिर कोशिश करें'};
  const EN = {of: (a, b) => `Question ${a} of ${b}`, mode: 'Custom mode', over: 'All questions done', free: 'Free conversation', next: '⏭ পরের প্রশ্ন · Next question', going: 'পরের প্রশ্ন…', slow: 'একটু অপেক্ষা করুন… · One moment…', offer: 'উত্তর আসতে দেরি হচ্ছে। · The reply is taking long.',
    retry: '↻ আবার চেষ্টা · Retry', wait: 'একটু অপেক্ষা করুন · Please wait a moment', full: 'সার্ভারে আর জায়গা নেই, তাই কথা থামানো হয়েছে। উপরে লেখা কথা সেভ আছে; শেষ উত্তরটি হয়তো সেভ হয়নি। দয়া করে দায়িত্বে থাকা ব্যক্তিকে জানান। · The server storage is full, so we stopped. The voice shown above is saved; your last answer may not be. Please tell the person in charge.', quiet: 'কিছু শোনা যায়নি, তাই থামানো হয়েছে। কথা সেভ আছে। · We heard nothing, so it is paused.', title: 'Are these questions right?', sub: 'Each question is asked in exactly these words. The easier version is used if the person does not understand or does not know.', asked: 'Will be asked', easy: 'Easier version', go: 'Start interview',
    other: 'Choose another file', again: 'Translate again', working: 'Preparing the questions… this takes a few seconds.', pickS: 'Upload a text file (.txt): one question on each line, at most 20. The questions can be in English, Hindi or Bengali; the conversation is in the language chosen above.', retryT: 'Try again'};
  const $ = s => document.querySelector(s), KEY = 'customLiveLang';
  const get = (st, k, d) => { try { return JSON.parse(st.getItem(k)) ?? d; } catch (e) { return d; } }, put = (st, k, v) => { try { st.setItem(k, JSON.stringify(v)); } catch (e) {} };
  let conv = get(localStorage, KEY, 'bn') === 'hi' ? 'hi' : 'bn';
  let ready = get(sessionStorage, 'customLiveReady', null);          // {key, items}: the approved text survives a refresh
  let asked = '', failed = '', ctx = null;                           // asked = the list being translated now
  let job = null;                                                    // {lang, of, fields, back, resumable, title}: the interview being run
  let on = false, last = null, send = () => {};      // on = the conversation on the generic screen is an interview
  const W = () => conv === 'hi' ? HI : EN, phase = () => last ? last.phase : 'ask';
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));

  const css = document.createElement('style');
  css.textContent = `
  #custom .qi .o{font-size:13.5px;color:var(--muted);overflow-wrap:anywhere}#custom .qi .a{font-size:16.5px;line-height:1.45;margin-top:4px;overflow-wrap:anywhere}#custom .qi .e{font-size:14.5px;line-height:1.45;margin-top:6px;overflow-wrap:anywhere}
  #custom .qi .t{display:block;font:600 11px var(--font);letter-spacing:.03em;color:#8fe9d8;margin-top:6px}#custom .qi .e .t{color:#ffd48a;margin-top:0}
  .clbar{display:none}body.custom-live .clbar{display:flex;flex-direction:column;align-items:center;gap:6px;position:relative;z-index:3;margin-bottom:4px;flex:none}
  .clbar .p{font:600 14px var(--font);padding:7px 16px;border-radius:999px;border:1px solid rgba(53,224,194,.5);background:rgba(53,224,194,.13);color:#c9fff4}
  .clslow{display:none;flex-wrap:wrap;justify-content:center;align-items:center;gap:8px;font:500 14px var(--font);color:#ffe2a8}.clslow.on{display:flex}
  .clslow button{padding:8px 16px;border-radius:999px;border:1px solid var(--line);background:var(--glass);color:var(--text);font:600 14px var(--font);cursor:pointer}
  .clqa{margin:4px 0 12px}.clqa h4{font:600 14px var(--font);margin:0 0 6px}.clqa .q{padding:9px 0;border-bottom:1px solid var(--line);font-size:14px;line-height:1.45;overflow-wrap:anywhere}.clqa .q small{display:block;color:var(--muted);font-size:12px}.clqa .c{color:#ffd48a}
  body.cl-offer #voicePop{display:none!important}
  body.cl-nocont #contBtn,body.cl-nocont #contBtn2,body.cl-nocont #contNote{display:none!important}`;
  document.head.appendChild(css);
  const bar = document.createElement('div'); bar.className = 'clbar';
  bar.innerHTML = '<div class="p" id="clProg" role="status"></div><div class="clslow" id="clSlow" role="status"><span></span><button id="clRetry" type="button"></button><button id="clNext" type="button"></button></div>';
  $('#live').prepend(bar);
  const slow = (words, offer, next) => { document.body.classList.toggle('cl-offer', !!offer); $('#clSlow').classList.toggle('on', !!words); $('#clSlow span').textContent = words || ''; $('#clRetry').hidden = !offer; $('#clNext').hidden = !offer || !next; };
  $('#clRetry').onclick = () => { slow(W().slow); send({type: 'retry'}); };
  $('#clNext').onclick = () => { slow(''); send({type: 'next_question'}); };
  function paint() {
    $('#clProg').textContent = job && job.title ? job.title(last, phase()) : `${W().mode} · ${phase() === 'free' ? W().free : phase() === 'end' || phase() === 'bye' ? W().over : last ? W().of(last.n, last.of) : ''}`;
    $('#clRetry').textContent = W().retry; $('#clNext').textContent = W().next;
    buttons();
  }
  function buttons() {
    if (!on || phase() === 'free') return;
    const b = $('#topicBtn'); b.textContent = W().next; b.title = 'Leave this question and go on to the next one';
    if (!['ask', 'early'].includes(phase())) b.disabled = true;
    const h = $('#hint'); h.textContent = h.textContent.replace('Nothing more to say? Tap 🔀 Change topic', 'Leave a question? Tap ⏭ Next question');
  }

  /* the generic page's own functions: the same work first, then what is different in an interview */
  const wrap = (name, after) => { const f = window[name]; window[name] = function (...a) { const r = f.apply(this, a); if (on) after(...a); return r; }; };
  const state = window.setState;
  window.setState = function (s, cap) {
    if (on && s === 'thinking' && /^(नया विषय|নতুন বিষয়)/.test(cap || '') && phase() !== 'free') cap = W().going;
    const r = state(s, cap); if (on) buttons(); return r;
  };
  wrap('renderSession', () => {
    const c = stats && stats.custom || last, chips = $('#sess .tchips'); if (!c || !chips || phase() === 'free') return;
    chips.innerHTML = c.statuses.map((s, i) => `<span class="${i === c.n - 1 && c.phase === 'ask' ? 'now' : ''}">${i + 1}: ${esc(s)}</span>`).join('');
    const goal = $('#sess .timer span'); if (goal) goal.textContent = goal.textContent.replace(/ of \d+:\d\d/, '');      // no five minutes here
    if (chips.previousElementSibling) chips.previousElementSibling.textContent = 'Questions';
    const kv = [...document.querySelectorAll('#sess .kv')].find(e => e.textContent.startsWith('Personal questions')); if (kv) kv.innerHTML = `<small>Questions answered</small><b>${c.statuses.filter(s => s === 'answered').length} of ${c.of}</b>`;
  });
  wrap('renderSummary', s => {
    if (!s.custom) return;
    document.querySelectorAll('#t-sum .srow').forEach(r => { if (['Topics', 'Personal questions'].includes(r.querySelector('.sl').textContent)) r.remove(); });
    const d = document.createElement('div'); d.className = 'clqa';
    d.innerHTML = '<h4>Questions and answers</h4>' + s.custom.questions.map((q, i) => `<div class="q"><small>${i + 1}. ${esc(q.original)}</small>${q.answer ? esc(q.answer) : '–'}<small>${esc(q.status)}${q.please_check.length ? ` · <span class="c">please check: ${esc(q.please_check.join('; '))}</span>` : ''}</small></div>`).join('');
    ($('#t-sum .note') || $('#t-sum').lastElementChild).before(d);
  });
  const view = window.showView;
  window.showView = function (v) {
    view(v);
    if (v === 'home' && on) { on = false; document.body.classList.remove('custom-live', 'cl-nocont'); slow(''); setTimeout(() => { paintBack(); if (job) job.back(); }, 0); }      // back to the interview's own start screen
  };
  function paintBack() { const b = $('#topicBtn'); b.title = 'Nothing more to say? The assistant moves to a new, random topic'; }

  /* ---------- the check screen ---------- */
  const key = d => conv + '|' + d.join('\n');
  async function prepare(d) {
    const k = asked = key(d); failed = ''; ctx.render();
    try {
      const r = await ctx.call('prepare', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({questions: d, lang: conv})});
      if (asked !== k) return;                                       // another file or language was chosen meanwhile
      ready = {key: k, items: r.items}; put(sessionStorage, 'customLiveReady', ready);
    } catch (e) { if (asked !== k) return; failed = e.message; }
    asked = ''; ctx.render();
  }
  function choose(l) { conv = l; put(localStorage, KEY, l); ctx.setLang(l === 'hi' ? 'hi' : 'en'); failed = ''; ctx.render(); }
  function screen(c) {
    ctx = c; const {el, btn, draft} = c, t = W();
    const langs = el('div', {className: 'cl'}, ...[['bn', 'বাংলা'], ['hi', 'हिन्दी']].map(([k, n]) => btn(n, () => choose(k), 'sm' + (conv === k ? ' on' : ''))));
    const pick = (label, cls) => btn(label, c.choose, cls, 'cFile');
    if (!draft.length) return [c.voiceRow(), langs, el('h2', {}, c.L().title), el('p', {className: 'cs'}, t.pickS), el('div', {className: 'crow'}, pick(c.L().pick, 'pri')), c.note(), c.unfinished()];
    const good = ready && ready.key === key(draft);
    if (!good && !failed && asked !== key(draft)) setTimeout(() => prepare([...draft]), 0);
    const list = good ? ready.items.map((x, i) => el('li', {className: 'qi'}, el('b', {style: 'padding-top:0'}, String(i + 1)), el('div', {}, x.original !== x.text ? el('div', {className: 'o'}, x.original) : null,
        el('div', {className: 'a'}, el('span', {className: 't'}, t.asked), x.text), el('div', {className: 'e'}, el('span', {className: 't'}, t.easy), x.easy))))
      : draft.map((q, i) => el('li', {className: 'qi'}, el('b', {style: 'padding-top:0'}, String(i + 1)), el('div', {}, q)));
    return [c.voiceRow(), langs, el('h2', {}, t.title), el('p', {className: 'cs'}, good ? t.sub : c.L().count(draft.length)), el('ol', {id: 'clList'}, ...list),
      el('div', {className: 'note0', id: 'clNote', role: 'status'}, good ? '' : failed || t.working),
      el('div', {className: 'crow'}, good ? btn(t.go, begin, 'pri', 'cGo') : failed ? btn(t.retryT, () => prepare([...draft]), 'pri', 'clAgain') : null, pick(t.other, ''), good ? btn(t.again, () => { ready = null; ctx.render(); }, '', 'clAgain') : null)];
  }
  function begin() {
    if (!ready) return;
    if (window.LocationRule && !LocationRule.ready(begin)) return;
    ctx.home(); put(sessionStorage, 'customMode', true);
    $(`#langPick .lp[data-lang=${conv}]`).click();
    run({lang: conv, of: ready.items.length, fields: {custom: ready.items}, back: () => ctx.back()});
  }
  /* The generic conversation as an interview.  Called inside the tap (phones allow sound only then). */
  function run(j, sid) {
    if (window.LocationRule && !LocationRule.ready(() => run(j, sid))) return;      // location is required: nothing has started yet
    job = j; conv = j.lang; on = true; document.body.classList.add('custom-live'); document.body.classList.toggle('cl-nocont', !j.resumable);
    last = {n: j.n || 1, of: j.of, known: j.known, phase: 'ask', statuses: Array(j.of).fill('not answered')}; paint(); slow('');
    if (sid) continueRecording(sid, conv); else $('#startBtn').click();
  }

  function message(m, reply) {
    if (!on) return;
    send = reply; if (job.message) job.message(m);
    if (m.stats && m.stats.custom && m.type !== 'question') { last = m.stats.custom; paint(); }
    if (m.type === 'question') { last = m; slow(''); paint(); if (stats) stats.custom = m; }
    else if (m.type === 'slow') slow(W().slow);
    else if (m.type === 'slow_over') slow('');
    else if (m.type === 'offer') slow(W().offer, true, m.next);
    else if (m.type === 'next_question' && !m.ok) { toast(W().wait); if (document.body.dataset.s === 'thinking') setState('listening', 'Listening…'); }
    else if (m.type === 'auto_pause') { if (document.body.dataset.s !== 'paused') { $('#pauseBtn').click(); toast(W().quiet); } }
    else if (m.type === 'voice_saved') { const e = $('#voicePop small'); if (e) e.textContent = e.textContent.replace(/ of \d+:\d\d/, ''); }
    else if (m.type === 'ended' || m.type === 'error') { slow(''); if (m.type === 'ended' && last.statuses.every(x => x !== 'not answered')) document.body.classList.add('cl-nocont');
      if (m.type === 'ended' && /storage full/.test(m.stop_reason)) setTimeout(() => { const b = $('#savedBox'), p = document.createElement('p'); if (!(m.saved && m.saved.ok)) b.textContent = ''; p.id = 'fullNote'; p.textContent = W().full; b.append(p); }, 0); }      // 25 Dec; complete: nothing to continue
  }
  window.CustomLive = {screen, message, run, running: () => on, startFields: sid => on && !sid ? job.fields : {}, asking: () => on && phase() !== 'free'};
})();
