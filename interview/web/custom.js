/* Custom mode (23 Dec): Generic / Custom switch + the guided interview.  Loaded only with CHATBOT_CUSTOM=1.
   The server owns the interview (interview/custom.py); this file only shows its state and sends what the person does.
   Generic mode's page, buttons and code are not changed: its start screen is hidden while Custom is on. */
(function () {
  const FROM_FILE = document.currentScript.dataset.questionsFile === '1';      // 24 Dec, CHATBOT_QUESTIONS_FILE=1: a .txt file instead of the question box
  const DRAFT = FROM_FILE ? 'customFileDraft' : 'customDraft';
  const S = {
    en: {generic: 'Generic', custom: 'Custom', title: 'Your own interview', sub: 'Add about 7–8 questions. Type them, or speak one at a time.',
      later0: 'Unfinished interviews on this device', cont: 'Continue', forget: 'Remove from this list', ph: 'Type a question, then tap Add (one per line for several)',
      add: 'Add', check: 'Confirm questions', confirmT: 'Are these questions right?', confirmS: 'The interview follows this order.', back: 'Edit', go: 'Start interview',
      of: (a, b) => `Question ${a} of ${b}`, answerPh: 'Type your answer, or tap the mic', send: 'Send', skip: 'Skip this question', later: 'Save and finish later',
      wait: 'Reading your answer…', hearing: 'Writing down what you said…', rec: 'Recording… tap to stop', fix: 'Check the words, correct them if needed, then Send.',
      noWords: 'Your voice is saved, but we could not write it down. Please type it, or speak again.', noWordsQ: 'We could not understand that. Please type it, or speak again.',
      mic: 'The microphone is blocked. You can type instead.', isRight: 'Is this your answer?', isRightS: 'You can correct it before you confirm.', yes: 'Yes, save this answer', no: 'No, ask me again',
      failed: 'We could not check your answer just now. It is saved.', retry: 'Try again', review: 'Please check your answers', reviewS: 'Correct anything that is wrong, then save.',
      skipped: 'skipped by user', save: 'Save the interview', done: 'Interview saved', doneS: 'Thank you. Your answers are on our server.', fresh: 'New interview', laterDone: 'Saved. You can continue later on this device.',
      leave: 'Leave this interview? It is saved, and you can continue it later.', leaveY: 'Leave', leaveN: 'Stay', net: 'No connection. Nothing was lost: please try again.', none: 'Add at least one question first.', del: 'Delete', empty: 'No answer',
      hello: 'Hi! Thank you for talking with me.', again: 'Sorry, I did not catch that. Could you say it again?', still: 'Take your time. I am listening.', thanks: 'Thank you! That was the last question. Please check your answers.',
      got: a => `I understood: ${a.replace(/[.।!\s]+$/, '')}. Is that right?`, noted: "No problem, let's go on.", welcome: "Let's continue.", talking: 'Speaking…', listening: 'Listening… just talk', thinking: 'Thinking…', paused: 'Paused', starting: 'Starting…',
      typeI: 'Type instead', talkI: 'Talk instead', pause: 'Pause', resume: 'Continue', skipS: 'Skip', done1: 'Done speaking', noSound: 'The voice is not working here. You can read and type instead.', quiet: 'I did not hear anything, so I paused. Tap Continue when you are ready.',
      fileSub: 'Upload a text file (.txt) with one question on each line, up to 20 questions.', pick: 'Upload questions (.txt)', other: 'Choose another file', reading: 'Reading your file…',
      count: n => `${n} ${n === 1 ? 'question' : 'questions'}. The interview follows this order.`,
      otherLang: 'These questions look like Hindi, but English is selected. For an interview in Hindi, tap हिन्दी above.',
      zip: 'Download everything (ZIP)', readIt: 'The voice did not come this time. Please read the question and answer.', voiceBusy: 'The voice is in use in another interview right now. Your answers are saved. You can go on by typing, or tap "Talk instead" later.',
      voiceQuota: 'The voice limit is used up for now. Your answers are saved. You can go on by typing.', voiceGone: 'The voice is not working right now. Your answers are saved. You can go on by typing, or tap "Talk instead" to try again.'},
    hi: {generic: 'सामान्य', custom: 'कस्टम', title: 'आपका अपना इंटरव्यू', sub: 'लगभग 7–8 सवाल जोड़ें। लिखें, या एक-एक करके बोलें।',
      later0: 'इस डिवाइस पर अधूरे इंटरव्यू', cont: 'जारी रखें', forget: 'सूची से हटाएँ', ph: 'सवाल लिखें, फिर "जोड़ें" दबाएँ (कई सवाल: हर लाइन में एक)',
      add: 'जोड़ें', check: 'सवाल पक्के करें', confirmT: 'क्या ये सवाल सही हैं?', confirmS: 'इंटरव्यू इसी क्रम में चलेगा।', back: 'बदलें', go: 'इंटरव्यू शुरू करें',
      of: (a, b) => `सवाल ${a} / ${b}`, answerPh: 'जवाब लिखें, या माइक दबाएँ', send: 'भेजें', skip: 'यह सवाल छोड़ें', later: 'सेव करें, बाद में पूरा करें',
      wait: 'आपका जवाब पढ़ रहे हैं…', hearing: 'आपकी बात लिख रहे हैं…', rec: 'रिकॉर्ड हो रहा है… रोकने के लिए दबाएँ', fix: 'शब्द देख लें, ग़लती हो तो सुधारें, फिर भेजें।',
      noWords: 'आपकी आवाज़ सेव हो गई, पर हम उसे लिख नहीं पाए। कृपया लिखें या फिर से बोलें।', noWordsQ: 'हम समझ नहीं पाए। कृपया लिखें या फिर से बोलें।',
      mic: 'माइक बंद है। आप लिख सकते हैं।', isRight: 'क्या यही आपका जवाब है?', isRightS: 'पक्का करने से पहले आप इसे सुधार सकते हैं।', yes: 'हाँ, यही सेव करें', no: 'नहीं, फिर से पूछें',
      failed: 'अभी आपका जवाब जाँच नहीं पाए। जवाब सेव है।', retry: 'फिर कोशिश करें', review: 'अपने जवाब देख लें', reviewS: 'जो ग़लत हो उसे सुधारें, फिर सेव करें।',
      skipped: 'आपने छोड़ा', save: 'इंटरव्यू सेव करें', done: 'इंटरव्यू सेव हो गया', doneS: 'धन्यवाद। आपके जवाब हमारे सर्वर पर हैं।', fresh: 'नया इंटरव्यू', laterDone: 'सेव हो गया। आप इसी डिवाइस पर बाद में जारी रख सकते हैं।',
      leave: 'इंटरव्यू छोड़ें? यह सेव है, बाद में जारी रख सकते हैं।', leaveY: 'छोड़ें', leaveN: 'रुकें', net: 'इंटरनेट नहीं है। कुछ खोया नहीं: फिर कोशिश करें।', none: 'पहले कम से कम एक सवाल जोड़ें।', del: 'हटाएँ', empty: 'कोई जवाब नहीं',
      hello: 'नमस्ते! मुझसे बात करने के लिए धन्यवाद।', again: 'माफ़ कीजिए, मैं सुन नहीं पाई। क्या आप फिर से बोलेंगे?', still: 'आराम से सोचिए। मैं सुन रही हूँ।', thanks: 'धन्यवाद! यह आख़िरी सवाल था। अब अपने जवाब देख लीजिए।',
      got: a => `मैं यह समझी: ${a.replace(/[.।!\s]+$/, '')}। क्या यह सही है?`, noted: 'कोई बात नहीं, आगे बढ़ते हैं।', welcome: 'चलिए, आगे बढ़ते हैं।', talking: 'बोल रही हूँ…', listening: 'सुन रही हूँ… बस बोलिए', thinking: 'सोच रही हूँ…', paused: 'रुका हुआ है', starting: 'शुरू हो रहा है…',
      typeI: 'लिखकर जवाब दें', talkI: 'बोलकर जवाब दें', pause: 'रोकें', resume: 'जारी रखें', skipS: 'छोड़ें', done1: 'बोल चुके', noSound: 'यहाँ आवाज़ नहीं चल रही। आप पढ़कर लिख सकते हैं।', quiet: 'कुछ सुनाई नहीं दिया, इसलिए रोक दिया। तैयार हों तो "जारी रखें" दबाएँ।',
      fileSub: 'एक टेक्स्ट फ़ाइल (.txt) अपलोड करें। हर लाइन में एक सवाल, ज़्यादा से ज़्यादा 20 सवाल।', pick: 'सवाल अपलोड करें (.txt)', other: 'दूसरी फ़ाइल चुनें', reading: 'आपकी फ़ाइल पढ़ रहे हैं…',
      count: n => `${n} सवाल। इंटरव्यू इसी क्रम में चलेगा।`,
      otherLang: 'ये सवाल अंग्रेज़ी में लगते हैं, पर हिन्दी चुनी हुई है। अंग्रेज़ी में इंटरव्यू के लिए ऊपर English दबाएँ।',
      zip: 'सब कुछ डाउनलोड करें (ZIP)', readIt: 'इस बार आवाज़ नहीं आई। कृपया सवाल पढ़कर जवाब दें।', voiceBusy: 'आवाज़ अभी किसी और इंटरव्यू में चल रही है। आपके जवाब सेव हैं। आप लिखकर जारी रख सकते हैं, या बाद में "बोलकर जवाब दें" दबाएँ।',
      voiceQuota: 'आवाज़ की सीमा अभी पूरी हो गई है। आपके जवाब सेव हैं। आप लिखकर जारी रख सकते हैं।', voiceGone: 'आवाज़ अभी काम नहीं कर रही। आपके जवाब सेव हैं। आप लिखकर जारी रख सकते हैं, या फिर कोशिश के लिए "बोलकर जवाब दें" दबाएँ।'}};

  /* 24 Dec, CHATBOT_VOICE_SWITCH=1 (voice.js): Gemini Live speaks, in the voice chosen before the start.  Hindi follows it. */
  const VOICE = window.VoiceSwitch;
  S.hiMale = {...S.hi, again: 'माफ़ कीजिए, मैं सुन नहीं पाया। क्या आप फिर से बोलेंगे?', still: 'आराम से सोचिए। मैं सुन रहा हूँ।', got: a => `मैं यह समझा: ${a.replace(/[.।!\s]+$/, '')}। क्या यह सही है?`,
    talking: 'बोल रहा हूँ…', listening: 'सुन रहा हूँ… बस बोलिए', thinking: 'सोच रहा हूँ…'};
  const isMale = () => VOICE && (v ? v.bot_voice : VOICE.get()) === 'male';

  const css = document.createElement('style');
  css.textContent = `
  .modesw{display:flex;align-items:center;justify-content:center;gap:14px;margin-top:22px;font:500 15px var(--font)}
  .modesw .ml{background:none;border:0;padding:8px 2px;cursor:pointer;color:var(--text);opacity:.45;transition:opacity .2s}
  .modesw .ml.on{opacity:1}
  .modesw .tr0{position:relative;width:64px;height:32px;flex:none;border:0;border-radius:999px;background:#9a9a9a;cursor:pointer;padding:0}
  .modesw .tr0 i{position:absolute;left:3px;top:3px;width:26px;height:26px;border-radius:50%;background:#eef0ef;transition:transform .22s ease}
  .modesw .tr0[aria-checked=true] i{transform:translateX(32px)}
  .modesw button:focus-visible,#custom button:focus-visible,#custom textarea:focus-visible{outline:2px solid var(--orange);outline-offset:2px}
  body.custom-on .controls,body.custom-on .panel,body.custom-on #panelBtn,body.custom-on #capBtn,body.custom-on .pill{display:none}
  body.custom-on .app .panel{display:none!important}
  #custom{color-scheme:dark}
  body.custom-on .app,body.custom-on .app.show-panel{grid-template-columns:minmax(0,1fr)}
  #custom .modesw{margin-top:4px;flex:none}
  #custom .cw{width:min(680px,100%);text-align:left;padding:14px 0 28px;margin:auto}
  #custom h2{font:500 26px/1.2 var(--font);letter-spacing:-.02em;margin-top:14px}
  #custom .cs{color:var(--muted);font-size:14.5px;margin-top:5px;line-height:1.5}
  #custom .cl{display:flex;gap:8px;margin-top:14px}
  #custom .cb{padding:11px 18px;border-radius:999px;border:1px solid var(--line);background:var(--glass);cursor:pointer;font:600 14.5px var(--font);color:var(--text)}
  #custom .cb.sm{padding:7px 14px;font-size:13px}.cb:disabled{opacity:.45;cursor:default}
  #custom .cb.on,#custom .cb.pri{border-color:rgba(53,224,194,.65);background:rgba(53,224,194,.17);color:#c9fff4}
  #custom .crow{display:flex;gap:10px;flex-wrap:wrap;margin-top:16px}
  #custom .comp{display:flex;align-items:flex-end;gap:8px;margin-top:14px;padding:8px 8px 8px 16px;border-radius:22px;background:rgba(255,255,255,.055);border:1px solid var(--line)}
  #custom textarea{width:100%;resize:none;background:none;border:0;outline:0;color:var(--text);font:400 16px/1.45 var(--font);padding:7px 0;max-height:160px}
  #custom .cm{width:42px;height:42px;border-radius:50%;flex:none;border:1px solid var(--line);background:var(--glass);cursor:pointer;display:grid;place-items:center}
  #custom .cm.rec{background:#c93a3a;border-color:#ff8f8f;animation:blink 1.2s infinite}
  #custom .note0{min-height:20px;margin-top:8px;font-size:13.5px;color:#ffe2a8;line-height:1.45}
  #custom ol{list-style:none;margin-top:14px}
  #custom .qi{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;border-radius:14px;background:rgba(255,255,255,.04);border:1px solid var(--line);margin-top:8px}
  #custom .qi>b{color:var(--muted);font-weight:500;padding-top:7px;min-width:20px}
  #custom .qi .x{background:none;border:0;color:var(--muted);cursor:pointer;padding:8px;font-size:15px}
  #custom .qi .qt{font-size:14px;color:var(--muted);margin-bottom:4px}
  #custom .bar{height:4px;border-radius:4px;background:rgba(255,255,255,.1);overflow:hidden;margin:8px 0 6px}#custom .bar i{display:block;height:100%;background:var(--orange);transition:width .4s}
  #custom .m{max-width:86%;padding:10px 14px;border-radius:16px;margin-top:10px;font-size:15.5px;line-height:1.5;white-space:pre-wrap;overflow-wrap:anywhere}
  #custom .m.bot{background:rgba(255,255,255,.07);border-top-left-radius:5px}#custom .m.you{background:#12705f;margin-left:auto;border-top-right-radius:5px}
  #custom .m.old{opacity:.5}
  #custom .box{margin-top:14px;padding:14px 16px;border-radius:16px;border:1px solid rgba(255,214,102,.5);background:rgba(255,214,102,.08)}
  #custom .box textarea,#custom .qi textarea{background:rgba(0,0,0,.3);border:1px solid var(--line);border-radius:12px;padding:8px 12px}
  #custom .dg{margin-top:12px;padding:12px 14px;border-radius:14px;background:#8e1208;color:#fff;font-weight:600}
  #custom .vs{text-align:center;display:flex;flex-direction:column;align-items:center}
  #custom .vs .orbwrap{--orb:min(170px,20vh);margin:6px 0 10px;pointer-events:none}#custom .modesw,#custom .vs .crow,#custom .vs .tx{position:relative;z-index:2}#custom .vs .caption{min-height:24px}
  #custom .vs .tx{width:100%;max-height:34vh;overflow-y:auto;text-align:left;margin-top:6px;padding:0 4px 4px}
  #custom .vs .m.now{font-size:19px}#custom .vs .crow{justify-content:center;gap:8px}#custom .vs .cs{margin-top:0}#custom .vs .bar{width:min(260px,70%)}
  @media (max-width:600px){.modesw{margin-top:14px}#custom .modesw{margin-top:0}#custom h2{font-size:22px}#custom .cw{padding-top:8px}}
  @media (prefers-reduced-motion:reduce){.modesw .tr0 i,#custom .cm.rec{transition:none;animation:none}}`;
  document.head.appendChild(css);

  const get = (st, k, d) => { try { return JSON.parse(st.getItem(k)) ?? d; } catch (e) { return d; } };
  const put = (st, k, v) => { try { v == null ? st.removeItem(k) : st.setItem(k, JSON.stringify(v)); } catch (e) {} };
  const el = (tag, props, ...kids) => { const e = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) k in e ? e[k] = v : e.setAttribute(k, v);
    e.append(...kids.filter(x => x != null && x !== false)); return e; };
  let lang = get(localStorage, 'customLang', 'en'), draft = get(sessionStorage, DRAFT, []);
  let me = get(sessionStorage, 'customNow', null);          // {sid, token} of the interview in this tab: survives a refresh
  let v = null, on = false, screen = 'edit', busy = false, note = '', text = '', turn = null, danger = '', leaving = false, reviewEdits = {};
  const LIVE = window.CustomLive;                           // 24 Dec, CHATBOT_CUSTOM_LIVE=1 (custom_live.js): the interview runs on the generic screen
  const L = () => { const l = v ? v.lang : lang; return l === 'hi' && isMale() ? S.hiMale : S[l]; };

  /* ---------- the switch ---------- */
  function makeSwitch() {
    const t = el('button', {className: 'tr0', type: 'button', role: 'switch', onclick: () => want(!on)}, el('i'));
    const g = el('button', {className: 'ml', type: 'button', onclick: () => want(false)}), c = el('button', {className: 'ml', type: 'button', onclick: () => want(true)});
    const w = el('div', {className: 'modesw'}, g, t, c);
    w.paint = () => { g.textContent = L().generic; c.textContent = L().custom; g.classList.toggle('on', !on); c.classList.toggle('on', on);
      t.setAttribute('aria-checked', on); t.setAttribute('aria-label', `${L().generic} / ${L().custom}`); };
    return w;
  }
  const swHome = makeSwitch(), swHere = makeSwitch(), body = el('div', {className: 'cw'});
  document.querySelector('#langPick').before(swHome);
  const swVoice = VOICE && VOICE.make(); if (VOICE) addEventListener('bot-voice', () => { if (on && !v) render(); });
  const view = el('section', {className: 'view', id: 'custom'}, swHere, body);
  document.querySelector('main').append(view);

  function want(custom) {
    if (custom === on) return;
    if (!custom && v && v.state !== 'saved') { pause(); leaving = true; return render(); }   // in the middle: ask first
    setMode(custom);
  }
  function setMode(custom) {
    if (custom && document.body.classList.contains('is-live')) return;     // a generic conversation is running: it ends first
    on = custom; stopMic(true); halt(); leaving = false; if (!on) closeEar();
    if (!custom && v) park();
    document.body.classList.toggle('custom-on', on);
    document.querySelector('#home').classList.toggle('on', !on); view.classList.toggle('on', on);
    put(sessionStorage, 'customMode', on || null);
    render();
  }

  /* ---------- server ---------- */
  async function call(path, opt) {
    let r, j = {};
    try { r = await fetch('/api/custom/' + path, opt); } catch (e) { throw Error(L().net); }
    try { j = await r.json(); } catch (e) {}
    if (r.status === 409 && j.view) { v = j.view; throw Error(''); }
    if (!r.ok) throw Object.assign(Error(j.error || L().net), {status: r.status});
    return j;
  }
  const head = () => ({'x-session-token': me.token});
  async function act(action, extra) {
    if (busy) return;
    busy = true; note = ''; danger = ''; render();
    try {
      const r = await call(`${me.sid}/${action}`, {method: 'POST', headers: {...head(), 'Content-Type': 'application/json'}, body: JSON.stringify({rev: v.rev, ...extra})});
      v = r; danger = r.danger || ''; if (action === 'reply') { text = ''; turn = null; }
      return r;
    } catch (e) { note = e.message; } finally { busy = false; render(true); }
  }
  async function open(sid, token, resume) {
    me = {sid, token};
    try { v = await call(sid + (resume ? '?resume=1' : ''), {headers: head()}); put(sessionStorage, 'customNow', me); text = ''; turn = null; if (v.state === 'review') phase = 'idle'; }
    catch (e) { note = e.message; me = null; v = null; put(sessionStorage, 'customNow', null); if (e.status === 404) forget(sid); }
    if (v) place();
    render(true);
  }
  // 24 Dec, CHATBOT_LOCATION_ZIP=1: the server asks for the place at every start and continue
  function place() { if (v.ask_location) dispatchEvent(new CustomEvent('recording-started', {detail: {sid: me.sid, token: me.token}})); }
  const laters = () => get(localStorage, 'customLater', []);
  const forget = sid => put(localStorage, 'customLater', laters().filter(x => x.sid !== sid));
  function park() {                                         // keep it for later on this device, and show an empty start
    if (v && me && v.state !== 'saved') {
      const n = v.questions.filter(q => q.status !== 'pending').length;
      put(localStorage, 'customLater', [{...me, when: new Date().toLocaleString(), n, of: v.questions.length}, ...laters().filter(x => x.sid !== me.sid)].slice(0, 5));
      fetch(`/api/custom/${me.sid}/later`, {method: 'POST', keepalive: true, headers: {...head(), 'Content-Type': 'application/json'}, body: JSON.stringify({rev: v.rev})}).catch(() => {});
      dispatchEvent(new CustomEvent('recording-saved', {detail: {sid: me.sid, custom: true}}));      // location: they may walk away now
    }
    clear();
  }
  function clear() { halt(); closeEar(); typing = false; put(sessionStorage, 'customTyping', null);  v = null; me = null; screen = 'edit'; text = ''; turn = null; danger = ''; reviewEdits = {}; put(sessionStorage, 'customNow', null); }

  /* ---------- microphone: tap to start, tap to stop ---------- */
  let rec = null, stream = null;
  async function mic(done) {
    if (rec) return rec.stop();
    note = '';
    try { stream = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true, noiseSuppression: false, autoGainControl: false}}); }
    catch (e) { note = L().mic; return render(); }
    const parts = [], r = rec = new MediaRecorder(stream, MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? {mimeType: 'audio/webm;codecs=opus'} : {});
    r.ondataavailable = e => { if (e.data.size) parts.push(e.data); };
    r.onstop = () => { const drop = r.drop; stopMic(); if (!drop) done(new Blob(parts, {type: r.mimeType})); };
    r.start(); setTimeout(() => { if (rec === r) r.stop(); }, 290000);
    render();
  }
  function stopMic(drop) {
    if (rec && rec.state === 'recording') { rec.drop = drop; const r = rec; rec = null; r.stop(); }
    rec = null; if (stream) stream.getTracks().forEach(t => t.stop()); stream = null;
  }
  async function heard(blob, forQuestion) {
    busy = true; note = L().hearing; render();
    try {
      const r = await call(forQuestion ? 'transcribe' : `${me.sid}/voice`, {method: 'POST', headers: {...(forQuestion ? {} : head()), 'Content-Type': blob.type}, body: blob});
      const words = forQuestion ? r.text : r.transcript;
      if (!forQuestion) {
        v.rev = r.rev; turn = r.turn;
        if (r.ask_location) dispatchEvent(new CustomEvent('recording-started', {detail: {sid: me.sid, token: me.token}}));
      }
      if (words) text = (text.trim() ? text.trim() + ' ' : '') + words;
      note = words ? L().fix : forQuestion ? L().noWordsQ : L().noWords;
      if (words && forQuestion) note = '';
    } catch (e) { note = e.message; }
    busy = false; render(true);
  }
  const MIC = '<svg viewBox="0 0 24 24"><path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3z"/><path d="M19 11a7 7 0 0 1-14 0M12 18v3"/></svg>';
  function composer(ph, label, send, forQuestion) {
    const t = el('textarea', {rows: 1, value: text, placeholder: ph, id: 'cText', disabled: busy, oninput: () => { text = t.value; grow(t); }});
    t.setAttribute('aria-label', ph);
    t.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); send(); } };
    const m = el('button', {className: 'cm' + (rec ? ' rec' : ''), type: 'button', id: 'cMic', disabled: busy, innerHTML: MIC, title: rec ? L().rec : 'Mic', onclick: () => mic(b => heard(b, forQuestion))});
    m.setAttribute('aria-label', rec ? L().rec : 'Mic');
    return el('div', {className: 'comp'}, t, m, el('button', {className: 'cb pri', type: 'button', id: 'cSend', disabled: busy || !!rec, onclick: send}, label));
  }
  const grow = t => { t.style.height = 'auto'; const h = t.scrollHeight + t.offsetHeight - t.clientHeight; t.style.height = Math.min(160, h) + 'px'; t.style.overflowY = h > 160 ? 'auto' : 'hidden'; };
  const btn = (label, fn, cls, id) => el('button', {className: 'cb ' + (cls || ''), type: 'button', disabled: busy, onclick: fn, id: id || ''}, label);
  const line = () => el('div', {className: 'note0', role: 'status'}, rec ? L().rec : note || (busy ? L().wait : ''));

  /* ---------- the spoken interview: speak -> listen -> save + transcribe -> judge -> speak ... ----------
     The browser's own voice speaks (no wait, no quota).  The microphone is off while it speaks.  Anything that does not
     work ends in typing(...): the chat with the text box, same interview, nothing lost. */
  const PAUSE_MS = 2200, NOTHING_MS = 15000, LONGEST_MS = 120000;     // silence that ends an answer / nothing said / longest answer
  let typing = !!get(sessionStorage, 'customTyping', null), ep = 0, phase = 'paused', hold = null, ear = null, cut = null, heardNow = '', utter = null, silentTimes = 0, missed = 0;
  const wait = ms => new Promise(r => setTimeout(r, ms));
  function setTyping(t) { typing = t; put(sessionStorage, 'customTyping', t || null); }
  function toTyping(why) { ep++; hush(); setTyping(true); closeEar(); setPhase('idle'); note = why || ''; render(true); }
  function setPhase(p) { phase = p; document.body.dataset.s = {paused: 'ready', starting: 'connecting'}[p] || p; render(); }
  function hush() { try { speechSynthesis.cancel(); } catch (e) {} if (stopClip) stopClip(); if (cut) cut(null); }
  function halt() { ep++; hold = null; hush(); heardNow = saying = ''; if (phase !== 'idle') { phase = 'paused'; document.body.dataset.s = 'idle'; } }
  function wake() {                                          // inside the tap: phones allow voice and sound only then
    try { speechSynthesis.cancel(); speechSynthesis.speak(new SpeechSynthesisUtterance(' ')); } catch (e) {}
    try { ear = ear || {ctx: new (window.AudioContext || window.webkitAudioContext)()}; ear.ctx.resume(); } catch (e) {}
  }
  function pickVoice() {
    const all = speechSynthesis.getVoices(), want = v.lang === 'hi' ? ['hi'] : ['en-IN', 'en-US', 'en-GB', 'en'];
    const good = x => (/natural|premium|enhanced|neural/i.test(x.name) ? 4 : 0) + (/google|siri/i.test(x.name) ? 3 : 0) + (/samantha|lekha|rishi|veena|aman|tara/i.test(x.name) ? 2 : 0);
    const near = x => { const i = want.findIndex(w => x.lang.replace('_', '-').startsWith(w)); return i < 0 ? -9 : -i * .5; };
    return all.filter(x => near(x) > -9).sort((a, b) => good(b) + near(b) - good(a) - near(a))[0] || null;
  }
  /* Gemini's voice: the server sends one checked clip.  No clip = the text is on the screen and the interview goes on;
     never another voice.  -> true = go on listening; false = go on by typing (noVoice says why) */
  let stopClip = null, saying = '', noVoice = '', failed = 0;
  async function geminiSpeak(words) {
    const my = ep, ctl = new AbortController(); let src = null, over = null, wav = null, code = 'failed';
    saying = words; render();
    const stop = stopClip = () => { ctl.abort(); try { if (src) src.stop(); } catch (e) {} if (over) over(); };
    for (let i = 0; i < 2 && !wav && my === ep; i++) {       // twice only if the server could not be reached: it retries by itself
      try {
        const r = await fetch(`/api/custom/${me.sid}/speech`, {method: 'POST', signal: ctl.signal, headers: {...head(), 'Content-Type': 'application/json'}, body: JSON.stringify({text: words})});
        if (r.ok) wav = await r.arrayBuffer(); else { code = (await r.json().catch(() => ({}))).code || 'failed'; break; }
      } catch (e) { if (my === ep) await wait(600); }
    }
    if (my !== ep) return true;
    try {
      if (!wav) throw 0;
      const clip = await ear.ctx.decodeAudioData(wav), an = ear.ctx.createAnalyser(), b = new Float32Array(an.fftSize); await ear.ctx.resume();
      if (my !== ep) return true;
      src = ear.ctx.createBufferSource(); src.buffer = clip; src.connect(an); an.connect(ear.ctx.destination);
      await new Promise(done => { over = done; src.onended = done; src.start(); setTimeout(done, clip.duration * 1000 + 1500);      // "ended" may never come
        const move = setInterval(() => { an.getFloatTimeDomainData(b); let e = 0; for (const x of b) e += x * x; vs.orb.style.setProperty('--lvl', Math.min(1, Math.sqrt(e / b.length) * 6).toFixed(2)); }, 60); src.stopMove = () => clearInterval(move); });
      src.stopMove(); failed = 0; if (my === ep) note = '';
      return true;
    } catch (e) {
      if (my !== ep) return true;
      note = L().readIt; noVoice = code === 'quota' ? L().voiceQuota : code === 'busy' ? L().voiceBusy : L().voiceGone;
      return code === 'failed' && ++failed < 3;              // three lines in a row without a voice: typing is better
    } finally { if (stopClip === stop) stopClip = null; }
  }
  async function speak(words) {                              // -> true = spoken; false = this browser cannot speak
    noVoice = ''; if (v.bot_voice) return geminiSpeak(words);
    if (!window.speechSynthesis) return false;
    for (let i = 0; i < 10 && !speechSynthesis.getVoices().length; i++) await wait(100);
    const voice = pickVoice();
    if (v.lang === 'hi' && !voice) return false;
    return new Promise(done => {
      let begun = false; const end = ok => { clearInterval(watch); clearTimeout(late); clearTimeout(most); done(ok); };
      const u = utter = new SpeechSynthesisUtterance(words); u.voice = voice; u.lang = voice ? voice.lang : v.lang === 'hi' ? 'hi-IN' : 'en-US'; u.rate = 1;
      u.onstart = () => { begun = true; }; u.onend = () => end(true); u.onerror = e => end(begun || e.error === 'interrupted' || e.error === 'canceled');
      const late = setTimeout(() => { if (!begun && !speechSynthesis.speaking) { speechSynthesis.cancel(); end(false); } }, 4000);
      const most = setTimeout(() => { speechSynthesis.cancel(); end(begun); }, 5000 + words.length * 160);     // "ended" sometimes never comes
      const watch = setInterval(() => { vs.orb.style.setProperty('--lvl', (.2 + Math.random() * .5).toFixed(2)); if (begun && !speechSynthesis.speaking) end(true); }, 140);
      speechSynthesis.cancel(); speechSynthesis.speak(u);
    });
  }
  async function openEar() {
    if (ear && ear.stream && ear.stream.active) return;
    const s = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1, echoCancellation: true, noiseSuppression: false, autoGainControl: false}});
    ear = ear || {ctx: new (window.AudioContext || window.webkitAudioContext)()};
    ear.stream = s; ear.an = ear.ctx.createAnalyser(); ear.an.fftSize = 2048; ear.ctx.createMediaStreamSource(s).connect(ear.an);
    s.getAudioTracks()[0].enabled = false;
  }
  function closeEar() { if (cut) cut(null); if (ear) { if (ear.stream) ear.stream.getTracks().forEach(t => t.stop()); ear.ctx.close().catch(() => {}); } ear = null; }
  async function listen() {                                  // -> the recording, or null = nothing was said
    await wait(250); await ear.ctx.resume();
    const track = ear.stream.getAudioTracks()[0], buf = new Float32Array(ear.an.fftSize), parts = [];
    if (track.readyState !== 'live') throw Error('mic');
    track.enabled = true;
    const r = new MediaRecorder(ear.stream, MediaRecorder.isTypeSupported('audio/webm;codecs=opus') ? {mimeType: 'audio/webm;codecs=opus'} : {});
    r.ondataavailable = e => { if (e.data.size) parts.push(e.data); }; r.start();
    const t0 = performance.now(); let floor = .004, loud = 0, last = 0, prev = t0;
    return new Promise(done => {
      const stop = keep => { if (!cut) return; cut = null; clearInterval(tick); vs.orb.style.setProperty('--lvl', 0);
        r.onstop = () => { track.enabled = false; done(keep ? new Blob(parts, {type: r.mimeType}) : null); }; r.stop(); };
      cut = stop; stop.spoke = () => loud >= 300;
      const tick = setInterval(() => {
        ear.an.getFloatTimeDomainData(buf); let e = 0; for (const x of buf) e += x * x; e = Math.sqrt(e / buf.length);
        const now = performance.now(), limit = Math.max(.008, Math.min(.05, floor * 2.5));
        floor = Math.min(.03, e < floor ? (e + floor) / 2 : floor * 1.01);
        vs.orb.style.setProperty('--lvl', Math.min(1, e * 9).toFixed(2));
        if (e > limit) { loud += Math.min(200, now - prev); last = now; } prev = now;
        if (loud >= 300 && now - last > PAUSE_MS || now - t0 > LONGEST_MS) stop(loud >= 300);
        else if (loud < 300 && now - t0 > NOTHING_MS) stop(null);
      }, 50);
      render();
    });
  }
  async function sendVoice(blob) {                           // saved on the server first, then turned into words
    for (let i = 0; ; i++) {
      try {
        const r = await call(`${me.sid}/voice`, {method: 'POST', headers: {...head(), 'Content-Type': blob.type}, body: blob});
        v.rev = r.rev; if (r.ask_location) dispatchEvent(new CustomEvent('recording-started', {detail: {sid: me.sid, token: me.token}}));
        return r;
      } catch (e) { if (e.status || i > 1) throw e; await wait(1500 * (i + 1)); }      // no connection: twice more
    }
  }
  async function post(action, extra) {
    const r = await call(`${me.sid}/${action}`, {method: 'POST', headers: {...head(), 'Content-Type': 'application/json'}, body: JSON.stringify({rev: v.rev, ...extra})});
    v = r; danger = r.danger || ''; return r;
  }
  const lastBot = () => { const m = v.messages[v.messages.length - 1]; return m && m.who === 'bot' ? m.text : v.state === 'confirm' ? '' : ([...v.messages].reverse().find(m => m.who === 'bot') || {text: ''}).text; };
  const sayNow = () => [danger, lastBot(), v.state === 'confirm' ? L().got(v.proposed) : ''].filter(Boolean).join(' ');
  async function converse(first) {
    const my = ++ep, live = () => my === ep && on && v; hold = null; note = ''; silentTimes = missed = 0;
    setPhase('starting');
    try { await openEar(); } catch (e) { return live() && toTyping(L().mic); }
    let say = live() && [first, sayNow()].filter(Boolean).join(' ');
    while (live()) {
      if (hold) { const h = hold; hold = null; if (h === 'type') return toTyping(); if (h === 'later') return finishLater(); if (h === 'pause') return setPhase('paused'); }
      if (v.state === 'review') { setPhase('speaking'); await speak([v.reaction, L().thanks].filter(Boolean).join(' ')); if (live()) { closeEar(); setPhase('idle'); render(true); } return; }
      if (v.state === 'check_failed') return toTyping();     // it has the "Try again" button; the reply is saved
      setPhase('speaking'); const ok = await speak(say);
      if (!live()) return; if (!ok) { failed = 0; return toTyping(noVoice || L().noSound); }
      let blob, r; setPhase('listening');
      try { blob = await listen(); } catch (e) { return live() && toTyping(L().mic); }
      if (!live()) return;
      if (!blob) { if (hold) continue; if (++silentTimes > 1) { note = L().quiet; return setPhase('paused'); } say = L().still; continue; }
      silentTimes = 0; saying = ''; setPhase('thinking');
      try { r = await sendVoice(blob); } catch (e) { if (!live()) return; if (e.status !== 400) return toTyping(e.message); r = {transcript: ''}; }
      if (!live()) return;
      if (!r.transcript) { if (++missed > 1) return toTyping(L().noWords); say = L().again; continue; }
      missed = 0; heardNow = r.transcript; render();
      try {
        if (hold === 'skip') { hold = null; await post('skip'); say = L().noted + ' ' + sayNow(); }
        else { await post('say', {text: r.transcript, turn: r.turn}); if (live() && v.state === 'check_failed') await post('retry'); say = live() && sayNow(); }
      } catch (e) { heardNow = ''; if (!live()) return; if (e.message) { text = r.transcript; turn = r.turn; return toTyping(e.message); } say = sayNow(); }
      heardNow = '';
    }
  }
  // The buttons.  Something already said is never thrown away: the recording is finished and sent first.
  function after(what, now) { if (phase === 'thinking') { hold = what; render(); } else if (cut && cut.spoke()) { hold = what; cut(true); } else { ep++; hush(); now(); } }
  function pause() { if (v && !typing && phase !== 'paused' && phase !== 'idle') after('pause', () => setPhase('paused')); }
  function finishLater() { const m = L().laterDone; park(); note = m; render(); }
  const vs = el('div', {className: 'vs'});
  function voiceScreen() {
    if (!vs.orb) {
      vs.orb = document.querySelector('#live .orbwrap').cloneNode(true); vs.orb.querySelectorAll('[id]').forEach(e => e.removeAttribute('id'));
      vs.cap = el('div', {className: 'caption', role: 'status', id: 'cCap'}); vs.prog = el('p', {className: 'cs', id: 'cProg'}); vs.fill = el('i'); vs.tx = el('div', {className: 'tx', 'aria-live': 'polite'}); vs.low = el('div', {className: 'crow'}); vs.nt = el('div', {className: 'note0'});
      vs.append(vs.prog, el('div', {className: 'bar'}, vs.fill), vs.orb, vs.cap, vs.tx, vs.nt, vs.low);
    }
    const n = v.questions.findIndex(q => q.id === v.current), t = v.questions.length, rest = phase === 'paused';
    vs.prog.textContent = n < 0 ? '✓' : L().of(n + 1, t); vs.fill.style.width = (n < 0 ? 100 : n / t * 100) + '%';
    vs.cap.textContent = {speaking: L().talking, listening: L().listening, thinking: L().thinking, starting: L().starting}[phase] || L().paused; vs.nt.textContent = note;
    const ms = [...v.messages]; if (heardNow && phase === 'thinking') ms.push({who: 'you', text: heardNow, q: v.current}); if (v.state === 'confirm') ms.push({who: 'bot', text: L().got(v.proposed), q: v.current});
    if (saying && phase !== 'thinking') {                    // spoken words that are no message ("Take your time ...") are shown too
      const shown = ms.slice(-2).filter(m => m.who === 'bot').map(m => m.text), extra = [danger, ...shown].filter(Boolean).reduce((s, x) => s.replace(x, ''), saying).trim();
      if (extra) ms.splice(shown.length && saying.startsWith(extra) && ms.length ? ms.length - 1 : ms.length, 0, {who: 'bot', text: extra, q: v.current});
    }
    vs.tx.replaceChildren(...ms.slice(-12).map((m, i, a) => el('div', {className: `m ${m.who}${i < a.length - 2 ? ' old' : ''}${i === a.length - 1 && m.who === 'bot' ? ' now' : ''}`}, m.text)), ...(danger ? [el('div', {className: 'dg', role: 'alert'}, danger)] : []));
    vs.tx.scrollTop = vs.tx.scrollHeight; requestAnimationFrame(() => { vs.tx.scrollTop = vs.tx.scrollHeight; });
    const idle = phase === 'thinking' || phase === 'starting' || n < 0, b = (label, fn, cls, id, off) => { const x = btn(label, fn, 'sm ' + (cls || ''), id); x.disabled = !!off; return x; };
    vs.low.replaceChildren(...[
      rest ? b('▶ ' + L().resume, () => { wake(); converse(); }, 'pri', 'cResume') : b(L().pause, pause, '', 'cPause', !!hold || n < 0),
      phase === 'listening' ? b('✓ ' + L().done1, () => cut && cut(cut.spoke() || null), '', 'cDone') : null,
      v.allow_skip ? b(L().skipS, () => after('skip', async () => { setPhase('thinking'); try { await post('skip'); } catch (e) { note = e.message; } v.state === 'asking' || v.state === 'confirm' || v.state === 'review' ? converse(L().noted) : setPhase('paused'); }), '', 'cSkip', idle) : null,
      b(L().typeI, () => after('type', () => toTyping()), '', 'cType', !!hold || n < 0), b(L().later, () => after('later', finishLater), '', 'cLater', !!hold || n < 0)].filter(Boolean));
    return vs;
  }

  /* ---------- screens ---------- */
  const voiceRow = () => swVoice || null;                   // only on the start screens: during an interview the voice is locked
  function langRow() {
    return el('div', {className: 'cl'}, ...[['en', 'English'], ['hi', 'हिन्दी']].map(([k, n]) => btn(n, () => { lang = k; put(localStorage, 'customLang', k); if (VOICE) swVoice.paint(); render(); }, 'sm' + (lang === k ? ' on' : ''))));
  }
  function addQuestion() {
    const more = text.split('\n').map(s => s.trim()).filter(Boolean);
    if (!more.length) return;
    draft = [...draft, ...more].slice(0, 20); text = ''; note = ''; put(sessionStorage, DRAFT, draft); render(true);
  }
  /* the questions from a .txt file: the server reads and checks it; nothing starts before "Start interview" */
  const file = el('input', {type: 'file', accept: '.txt,text/plain', id: 'cFileIn', hidden: true, onchange: () => { const f = file.files[0]; if (f) upload(f); }});
  if (FROM_FILE) view.append(file);
  const choose = () => { file.value = ''; file.click(); };                 // '' = the same file can be chosen again after a correction
  async function upload(f) {
    if (busy || v) return;
    draft = []; put(sessionStorage, DRAFT, null); busy = true; note = L().reading; render();     // never the old list next to a new file's message
    try {                                                    // 65 KB are enough for the server to see "too large"
      draft = (await call('questions?lang=' + lang, {method: 'POST', headers: {'Content-Type': 'application/octet-stream', 'X-File-Name': encodeURIComponent(f.name)}, body: f.slice(0, 65 * 1024)})).questions;
      put(sessionStorage, DRAFT, draft); note = '';
    } catch (e) { note = e.message; }
    busy = false; render();
  }
  /* 'hi' / 'en' only when it is clear: most questions in Hindi letters, or most with everyday English words.  Hindi typed in
     English letters ("Aap kya kaam karte hain?") or a mix = null: no message. */
  function looksLike(qs) {
    const n = (q, r) => (q.match(r) || []).length, most = f => qs.filter(f).length > qs.length / 2;
    if (most(q => n(q, /[\u0900-\u097f]/g) > n(q, /[a-z]/gi))) return 'hi';
    return most(q => !n(q, /[\u0900-\u097f]/g) && n(q, /\b(what|how|why|when|where|which|who|do|does|did|is|are|was|were|you|your|the|of|have|can|would|tell|about)\b/gi) > 1) ? 'en' : null;
  }
  function langHint() {                                     // a suggestion only: nothing is blocked or changed
    const l = looksLike(draft);
    return l && l !== lang ? el('p', {className: 'note0', id: 'cLangHint', role: 'status'}, L().otherLang) : null;
  }
  function fileScreen() {
    if (LIVE) return LIVE.screen({el, btn, call, draft, voiceRow, choose, busy, note: line, unfinished, home: () => setMode(false), back: () => setMode(true), setLang: l => { lang = l; put(localStorage, 'customLang', l); if (VOICE) swVoice.paint(); }, render, L});
    if (!draft.length) return [voiceRow(), langRow(), el('h2', {}, L().title), el('p', {className: 'cs'}, L().fileSub), el('div', {className: 'crow'}, btn(L().pick, choose, 'pri', 'cFile')), line(), unfinished()];
    return [voiceRow(), langRow(), el('h2', {}, L().confirmT), el('p', {className: 'cs'}, L().count(draft.length)), langHint(), questionList(), line(),
      el('div', {className: 'crow'}, btn(L().go, begin, 'pri', 'cGo'), btn(L().other, choose, '', 'cFile'))];
  }
  function edit() {
    return [voiceRow(), langRow(), el('h2', {}, L().title), el('p', {className: 'cs'}, L().sub),
      el('ol', {}, ...draft.map((q, i) => { const t = el('textarea', {rows: 1, value: q, oninput: () => { draft[i] = t.value; put(sessionStorage, DRAFT, draft); grow(t); }});
        t.setAttribute('aria-label', L().of(i + 1, draft.length));
        return el('li', {className: 'qi'}, el('b', {}, String(i + 1)), t, el('button', {className: 'x', type: 'button', title: L().del, 'aria-label': L().del, onclick: () => { draft.splice(i, 1); put(sessionStorage, DRAFT, draft); render(); }}, '✕')); })),
      composer(L().ph, L().add, addQuestion, true), line(),
      el('div', {className: 'crow'}, btn(L().check, () => { addQuestion(); draft = draft.map(s => s.trim()).filter(Boolean); if (!draft.length) { note = L().none; return render(); } screen = 'confirm'; render(); }, 'pri', 'cCheck')),
      unfinished()];
  }
  function unfinished() {
    const old = laters();
    return old.length ? el('div', {}, el('p', {className: 'cs', style: 'margin-top:26px'}, L().later0), ...old.map(x => el('div', {className: 'crow', style: 'align-items:center;margin-top:8px'},
        el('span', {className: 'cs', style: 'margin:0'}, `${x.when} · ${x.n}/${x.of}`), btn(L().cont, function on() { if (window.LocationRule && !LocationRule.ready(on)) return; wake(); forget(x.sid); open(x.sid, x.token, true).then(() => v && converse(L().welcome)); }, 'sm'), btn(L().forget, () => { forget(x.sid); render(); }, 'sm')))) : null;
  }
  const questionList = () => el('ol', {}, ...draft.map((q, i) => el('li', {className: 'qi'}, el('b', {style: 'padding-top:0'}, String(i + 1)), el('div', {}, q))));
  function confirmList() {
    return [el('h2', {}, L().confirmT), el('p', {className: 'cs'}, L().confirmS),
      questionList(), line(),
      el('div', {className: 'crow'}, btn(L().back, () => { screen = 'edit'; render(); }), btn(L().go, begin, 'pri', 'cGo'))];
  }
  async function begin() {
    if (busy) return; if (window.LocationRule && !LocationRule.ready(begin)) return; busy = true; note = ''; wake(); render();
    try {
      v = await call('start', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({questions: draft, lang, ...(window.LocationRule ? {location_allowed: true} : {}), ...(VOICE ? {bot_voice: VOICE.get()} : {})})});
      me = {sid: v.session_id, token: v.token}; put(sessionStorage, 'customNow', me);
      place(); draft = []; put(sessionStorage, DRAFT, null); screen = 'edit'; text = ''; reviewEdits = {}; typing = false;
    } catch (e) { note = e.message; }
    busy = false; render(true); if (v) converse(L().hello);
  }
  const reply = () => { if (text.trim() && !busy && !rec) act('reply', {text: text.trim(), ...(turn ? {turn} : {})}); };
  function chat() {
    if (!typing) return [voiceScreen()];
    const n = v.questions.findIndex(q => q.id === v.current), out = [];
    out.push(el('p', {className: 'cs', id: 'cProg'}, L().of(n + 1, v.questions.length)), el('div', {className: 'bar'}, el('i', {style: `width:${n / v.questions.length * 100}%`})));
    v.messages.forEach(m => out.push(el('div', {className: `m ${m.who}${m.q !== v.current ? ' old' : ''}`}, m.text)));
    if (danger) out.push(el('div', {className: 'dg', role: 'alert'}, danger));
    if (v.state === 'confirm') {
      const t = el('textarea', {rows: 2, value: v.proposed || '', id: 'cProp', disabled: busy});
      out.push(el('div', {className: 'box'}, el('b', {}, L().isRight), el('p', {className: 'cs', style: 'margin-bottom:8px'}, L().isRightS), t,
        el('div', {className: 'crow'}, btn(L().yes, () => t.value.trim() && act('confirm', {text: t.value.trim()}), 'pri', 'cYes'), btn(L().no, () => act('reject'), '', 'cNo'))), line());
    } else {
      if (v.state === 'check_failed' && !busy) out.push(el('div', {className: 'box'}, L().failed, el('div', {className: 'crow'}, btn(L().retry, () => act('retry'), 'pri', 'cRetry'))));
      out.push(composer(L().answerPh, L().send, reply, false), line());
    }
    out.push(el('div', {className: 'crow'}, v.allow_skip ? btn(L().skip, () => { stopMic(true); text = ''; turn = null; act('skip'); }, 'sm', 'cSkip') : null,
      btn('🎙 ' + L().talkI, () => { wake(); stopMic(true); setTyping(false); note = ''; converse(); }, 'sm', 'cTalk'),
      btn(L().later, () => { stopMic(true); const m = L().laterDone; park(); note = m; render(); }, 'sm', 'cLater')));
    return out;
  }
  function review() {
    return [el('h2', {}, L().review), el('p', {className: 'cs'}, L().reviewS),
      el('ol', {}, ...v.questions.map((q, i) => { const t = el('textarea', {rows: 1, value: reviewEdits[q.id] ?? q.answer ?? '', placeholder: q.status === 'answered' ? '' : L().skipped, disabled: busy, oninput: () => { reviewEdits[q.id] = t.value; grow(t); }});
        t.setAttribute('aria-label', q.text);
        return el('li', {className: 'qi'}, el('b', {style: 'padding-top:0'}, String(i + 1)), el('div', {style: 'flex:1'}, el('div', {className: 'qt'}, q.text), t)); })), line(),
      el('div', {className: 'crow'}, btn(L().save, async () => {
        for (const q of v.questions) { const t = (reviewEdits[q.id] ?? '').trim(); if (t && t !== q.answer && !(await act('edit', {question: q.id, text: t}))) return; }
        if (await act('save')) dispatchEvent(new CustomEvent('recording-saved', {detail: {sid: me.sid, custom: true}}));
      }, 'pri', 'cSave'))];
  }
  function saved() {
    forget(me.sid);
    return [el('h2', {}, '✓ ' + L().done), el('p', {className: 'cs'}, L().doneS), el('ol', {}, ...v.questions.map((q, i) => el('li', {className: 'qi'}, el('b', {style: 'padding-top:0'}, String(i + 1)),
      el('div', {}, el('div', {className: 'qt'}, q.text), q.answer || L().skipped)))), ...(window.LocationZip ? [LocationZip.box(me.sid, v.lang)] : []),
      el('div', {className: 'crow'}, window.LocationZip ? el('a', {className: 'cb', id: 'cZip', href: `/api/custom/${me.sid}/zip`, download: `interview_${me.sid}.zip`, style: 'text-decoration:none'}, L().zip) : null, btn(L().fresh, () => { clear(); render(); }, 'pri', 'cNew'))];
  }
  function render(toEnd) {
    swHome.paint(); swHere.paint();
    if (!on) return;
    const focus = document.activeElement && document.activeElement.id;
    const speaking = v && !typing && (phase !== 'idle' || !['review', 'saved'].includes(v.state)) && v.state !== 'saved';
    if (speaking && !leaving && vs.parentNode === body && body.children.length === 1) { voiceScreen(); return; }     // keep the face moving
    body.replaceChildren(...(leaving ? [el('div', {className: 'box'}, L().leave, el('div', {className: 'crow'}, btn(L().leaveY, () => setMode(false), 'pri', 'cLeave'), btn(L().leaveN, () => { leaving = false; render(true); })))] : []),
      ...(!v ? (FROM_FILE ? fileScreen() : screen === 'confirm' ? confirmList() : edit()) : speaking ? [voiceScreen()] : v.state === 'review' ? review() : v.state === 'saved' ? saved() : chat()).filter(Boolean));
    body.querySelectorAll('textarea').forEach(grow);
    const t = document.querySelector('#cText');
    if (t && (toEnd || focus === 'cText') && !busy && matchMedia('(hover:hover)').matches) { t.focus(); t.setSelectionRange(t.value.length, t.value.length); }
    if (toEnd) view.scrollTop = v && v.state !== 'review' && v.state !== 'saved' ? view.scrollHeight : 0;
  }
  swHome.paint();
  if (get(sessionStorage, 'customMode', null)) { setMode(true); if (me) open(me.sid, me.token, false); }   // refresh: go on where we were
})();
