/* Location as metadata on voice recordings (23 Dec).  Loaded only when the server runs with CHATBOT_LOCATION=1.
   - card on the start screen -> "Continue" -> the browser's own permission popup
   - at every recording start: one fresh position, sent in its own request (never on the voice connection)
   - any problem here ends in a status, never in an error for the conversation */
(function () {
  const REQUIRED = document.currentScript.dataset.required === '1';      // 24 Dec: location_required.js asks, not the card below
  const ZIP = document.currentScript.dataset.zip === '1';       // 24 Dec, CHATBOT_LOCATION_ZIP=1: see fresh() below
  const TEXT = {
    title: 'Save your location with your recording?',
    why: 'We save where each voice recording is made, so the research team knows which area the speech comes from. ' +
         'We also save the connection type (for example 4G) if your browser shares it.',
    hi: 'हम रिकॉर्डिंग के साथ आपकी जगह (लोकेशन) भी सेव करते हैं, ताकि पता चले कि आवाज़ किस इलाक़े की है। आप मना कर सकते हैं।',
    bn: 'রেকর্ডিংয়ের সঙ্গে আপনার অবস্থানও (লোকেশন) সেভ করা হয়, যাতে বোঝা যায় কথাগুলো কোন এলাকার। আপনি না-ও বলতে পারেন।',
    keep: '[Placeholder, to be confirmed] Kept as long as the recording. Only people with access to our server can see it.',
    optional: 'You can say no: the chat works the same.'
  };
  if (ZIP) Object.assign(TEXT, {
    why: 'Your location is saved with each recording. Anyone who downloads the recording (ZIP) can see it.',
    hi: 'आपकी जगह (लोकेशन) हर रिकॉर्डिंग के साथ सेव होती है। जो भी रिकॉर्डिंग (ZIP) डाउनलोड करेगा, वह इसे देख सकता है। आप मना कर सकते हैं।',
    bn: 'প্রতিটি রেকর্ডিংয়ের সঙ্গে আপনার অবস্থান (লোকেশন) সেভ হয়। যে কেউ রেকর্ডিং (ZIP) ডাউনলোড করলে এটা দেখতে পাবেন। আপনি না-ও বলতে পারেন।',
    keep: 'Interviewing someone? Please tell them that the location is saved. · जिनसे बात कर रहे हैं, उन्हें भी बताएँ। · যাঁর সঙ্গে কথা বলছেন, তাঁকেও জানান।'
  });
  const css = document.createElement('style');
  css.textContent = `
  .loccard{position:fixed;left:50%;top:max(14px,env(safe-area-inset-top));transform:translateX(-50%);z-index:8;width:min(460px,calc(100vw - 24px));
    max-height:calc(100dvh - 28px);overflow:auto;padding:18px 20px;border-radius:20px;background:#0d1416;border:1px solid rgba(53,224,194,.45);
    box-shadow:0 18px 60px rgba(0,0,0,.65);text-align:left;font:400 14px/1.5 var(--font);color:var(--text)}
  .loccard h2{font:600 17px/1.3 var(--font);margin-bottom:6px}
  .loccard p{margin-top:6px}.loccard .s{color:var(--muted);font-size:13px}
  .loccard .r{display:flex;gap:10px;margin-top:14px}
  .loccard button{flex:1;padding:12px 14px;border-radius:999px;cursor:pointer;font:600 15px var(--font);border:1px solid var(--line);
    background:var(--glass);color:var(--text)}
  .loccard button.pri{border-color:rgba(53,224,194,.7);background:rgba(53,224,194,.2);color:#c9fff4}`;
  document.head.appendChild(css);

  const geo = navigator.geolocation, supported = !!(window.isSecureContext && geo);
  let consent = false;              // Continue was tapped, or the browser permission was already given
  let answer = null;                // 'card' = Not now, 'browser' = blocked in the popup, null = nothing yet
  let last = null, card = null, asking = null;
  let allowed = false;              // the browser permission is certainly given
  let part = null;                  // the recording going on now: {sid, token, sent, granted}

  function connection() {
    const c = navigator.connection;
    if (!c) return {supported: false};
    return {supported: true, effectiveType: c.effectiveType, type: c.type, downlink: c.downlink, rtt: c.rtt, saveData: c.saveData};
  }
  const ask = opt => new Promise(done => {
    try {
      geo.getCurrentPosition(
        p => done({status: 'granted', latitude: p.coords.latitude, longitude: p.coords.longitude, accuracy: p.coords.accuracy,
                   captured_ms: Math.round(p.timestamp)}),
        e => done(e.code === 1 ? {status: 'denied', reason: 'browser'} : e.code === 3 ? {status: 'timeout'}
                               : {status: 'unavailable', reason: 'position_error'}), opt);
    } catch (e) { done({status: 'unavailable', reason: 'position_error'}); }
  });
  // exact first (GPS); indoors that can fail, so then a rougher one (Wi-Fi / mobile network)
  async function position() {
    let r = await ask({enableHighAccuracy: true, timeout: 12000, maximumAge: 60000});
    if (r.status === 'timeout' || r.status === 'unavailable') {
      const r2 = await ask({enableHighAccuracy: false, timeout: 8000, maximumAge: 300000});
      if (r2.status === 'granted' || r2.status === 'denied') r = r2;
    }
    if (r.status === 'granted') { last = r; answer = null; allowed = true; }
    if (r.status === 'denied') { answer = 'browser'; consent = allowed = false; }
    return r;
  }
  function locate() {               // one request at a time
    if (!asking) asking = position().finally(() => { asking = null; });
    return asking;
  }
  function send(p, r) {
    if (!p || p.granted) return;
    p.sent = true; if (r.status === 'granted') p.granted = true;
    const body = JSON.stringify(Object.assign({session_id: p.sid, token: p.token, consent}, r, consent ? {connection: connection()} : {}));
    const go = n => fetch('/api/location', {method: 'POST', headers: {'Content-Type': 'application/json'}, body, keepalive: true})
      .then(x => { if (x.status >= 500) throw 0; }).catch(() => { if (n) setTimeout(() => go(n - 1), 4000); });
    go(3);
  }
  // No answer from the browser (it waits while the page is hidden, e.g. the phone locked just after Start): the
  // position from less than 10 minutes ago if there is one (with its own time), else say what happened
  const recent = () => last && Date.now() - last.captured_ms < 600000 ? last : null;
  const noAnswer = () => recent() || (allowed ? {status: 'timeout'} : {status: 'unavailable', reason: 'popup_not_answered'});
  /* 24 Dec, CHATBOT_LOCATION_ZIP=1: a new position for every recording.  A phone's first position can be hundreds of
     metres off, so it goes on improving for up to 60 s and the most exact one is sent, once.  One from before the start is
     used only if nothing else came, only from the last 10 minutes, and it says how old it is. */
  const SEARCH_MS = +(window.LOCATION_SEARCH_MS || 60000), OLDEST_MS = 600000;
  function fresh(p) {
    const t0 = Date.now(); let best = null, old = last && t0 - last.captured_ms < OLDEST_MS ? last : null, err = null, over = false, done = false, id = null;
    const end = r => { if (done) return; done = true; clearTimeout(timer); try { geo.clearWatch(id); } catch (e) {} send(p, r); };
    const known = () => best || (old && {...old, age_s: Math.round((t0 - old.captured_ms) / 1000)}) || err;
    const take = r => {
      if (done || r.status !== 'granted') return;
      // from before the start, even by a second: never taken for a new one
      if (r.captured_ms < t0) { if (t0 - r.captured_ms < OLDEST_MS && (!old || r.captured_ms > old.captured_ms)) old = r; return; }
      last = r; if (!best || r.accuracy < best.accuracy) best = r;
      if (over || best.accuracy <= 10) end(best);
    };
    const timer = setTimeout(() => {
      over = true; if (known()) return end(known());
      send(p, noPosition()); setTimeout(() => { done = true; try { geo.clearWatch(id); } catch (e) {} }, OLDEST_MS);      // nobody answered yet: a late "yes" still counts
    }, SEARCH_MS);
    const noPosition = () => allowed ? {status: 'timeout'} : {status: 'unavailable', reason: 'popup_not_answered'};
    p.saved = () => { if (best && best.accuracy <= 100) end(best); };           // the recording is over: good enough
    p.leave = () => { if (!p.sent) end(known() || noPosition()); };             // the page closes, or the next recording starts
    const got = q => { answer = null; allowed = true; take({status: 'granted', latitude: q.coords.latitude, longitude: q.coords.longitude, accuracy: q.coords.accuracy, captured_ms: Math.round(q.timestamp)}); };
    const no = e => { if (e.code === 1) { answer = 'browser'; consent = allowed = false; end({status: 'denied', reason: 'browser'}); } else err = e.code === 3 ? {status: 'timeout'} : {status: 'unavailable', reason: 'position_error'}; };
    try { id = geo.watchPosition(got, no, {enableHighAccuracy: true, maximumAge: 0, timeout: SEARCH_MS}); } catch (e) { err = {status: 'unavailable', reason: 'position_error'}; }
    ask({enableHighAccuracy: false, maximumAge: OLDEST_MS, timeout: SEARCH_MS}).then(take);      // Wi-Fi / mobile network: indoors GPS may find nothing
  }
  async function record(p) {        // a recording has started
    if (!supported) return send(p, {status: 'unavailable', reason: 'not_supported'});
    if (answer === 'card') return send(p, {status: 'denied', reason: 'card'});
    if (!consent && answer !== 'browser') return send(p, {status: 'unavailable', reason: 'card_not_answered'});
    if (answer === 'browser') return send(p, {status: 'denied', reason: 'browser'});
    if (ZIP) return fresh(p);
    const waiting = setTimeout(() => { if (!p.sent) send(p, noAnswer()); }, allowed ? 25000 : 45000);
    let r = await locate();
    clearTimeout(waiting);
    if (r.status !== 'granted' && r.status !== 'denied') r = recent() || r;
    send(p, r);
  }
  addEventListener('recording-started', e => {
    hide();                         // never cover the conversation
    if (part && part.leave) part.leave();
    part = {sid: e.detail.sid, token: e.detail.token, sent: false, granted: false};
    record(part).catch(() => {});
  });
  addEventListener('recording-saved', () => { if (part && part.saved) part.saved(); });
  addEventListener('pagehide', () => {
    if (part && part.leave) return part.leave();
    if (part && !part.sent) send(part, noAnswer());
  });

  function hide() { if (card) { card.remove(); card = null; } }
  function show() {
    card = document.createElement('div');
    card.className = 'loccard'; card.setAttribute('role', 'dialog'); card.setAttribute('aria-labelledby', 'locTitle');
    card.innerHTML = `<h2 id="locTitle">📍 ${TEXT.title}</h2><p>${TEXT.why}</p><p class="s" lang="hi">${TEXT.hi}</p>
      <p class="s" lang="bn">${TEXT.bn}</p><p class="s">${TEXT.optional}</p><p class="s">${TEXT.keep}</p>
      <div class="r"><button id="locNo">Not now</button><button id="locYes" class="pri">Continue</button></div>`;
    document.body.appendChild(card);
    card.querySelector('#locYes').onclick = () => { hide(); if (ZIP) try { localStorage.setItem('locationZipSeen', '1'); } catch (e) {} consent = true; answer = null; locate(); };
    card.querySelector('#locNo').onclick = () => { hide(); answer = 'card'; };
  }
  if (REQUIRED) window.LocationCore = {supported, zip: ZIP, locate, isAllowed: () => allowed, refused: () => answer === 'browser', recording: () => !!part,
    allow() { consent = allowed = true; answer = null; }, refuse(blocked) { consent = allowed = false; answer = blocked ? 'browser' : null; }};
  (async function () {
    if (!supported || REQUIRED) return;
    let state = 'prompt';
    try { state = (await navigator.permissions.query({name: 'geolocation'})).state; } catch (e) {}   // older browsers: show the card
    let seen = true; if (ZIP) try { seen = localStorage.getItem('locationZipSeen') === '1'; } catch (e) {}
    if (state === 'granted' && !seen) { if (!part) show(); }                   // allowed under the earlier words: tell them who can see it now
    else if (state === 'granted') { consent = allowed = true; locate(); }          // already allowed: do not ask again
    else if (state === 'denied') answer = 'browser';                // blocked earlier: the browser would not ask anyway
    else if (!part) show();
  })();
})();
