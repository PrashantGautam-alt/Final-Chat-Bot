/* Location is required (24 Dec).  Loaded after location.js, only with CHATBOT_LOCATION_REQUIRED=1.
   LocationRule.ready(go): may a recording start (or go on) now?  true = yes.  false = our message is on the screen, and
   go() is called by itself as soon as the permission is there.
   Only the PERMISSION is needed: no GPS signal, a slow one, or a permission taken away later never stops a recording (location.js).
   The browser decides whether its own question can appear.  Where it cannot, we show the steps instead of promising it. */
(function () {
  const C = window.LocationCore; if (!C) return;
  const UA = navigator.userAgent, IOS = /iPhone|iPad|iPod/.test(UA) || /Macintosh/.test(UA) && navigator.maxTouchPoints > 1, ANDROID = /Android/.test(UA);
  const INSIDE = /; wv\)|FBAN|FBAV|Instagram|Line\//.test(UA) || IOS && !/Safari\//.test(UA);              // a page opened inside another app
  const CHROME = /Chrome\//.test(UA) && !/Edg|OPR\/|SamsungBrowser/.test(UA), SAFARI = !/Chrome|Chromium|CriOS|FxiOS|EdgiOS|OPiOS|Android/.test(UA) && /Safari\//.test(UA);
  const KIND = INSIDE ? 'inside' : IOS ? (SAFARI ? 'iphone' : 'iphoneOther') : ANDROID && CHROME ? 'android' : !ANDROID && CHROME ? 'chrome' : SAFARI ? 'safari' : 'other';
  const T = {
    en: {name: 'English', main: 'To proceed, you need to allow location.', why: 'Your location is saved with the recording, so the research team knows which area the speech comes from.',
      zip: 'Anyone who downloads the recording (ZIP) can see it.', allow: 'Allow location', again: 'Try again', ok: 'OK, continue', close: 'Close', steps: 'How to allow it',
      blocked: 'Location is blocked, so the browser will not ask again by itself. Please allow it like this:', still: 'Location is still blocked. Please follow the steps below.',
      wait: 'Please choose Allow in the question from the browser.', none: 'No question to be seen? Show the steps', ready: 'Location is allowed.', start: 'Start now', info: 'Please note: your location is saved', off: 'This browser cannot give a location here. Please open this page in Chrome or Safari, with an address that starts with https://.',
      last: 'Come back here and tap "Try again". If nothing changes, reload the page.',
      android: ['Tap the icon to the left of the web address, then Permissions, then Location, and choose Allow.', 'Check the phone too: Settings → Location must be on, and there under App permissions, Chrome must be allowed.'],
      iphone: ['Tap the page menu button in the address bar, then Website Settings, then Location, and choose Allow.', 'Check the iPhone too: Settings → Privacy & Security → Location Services must be on. And Settings → Apps → Safari → Location (older iPhones: Settings → Safari → Location) must be Ask or Allow.'],
      iphoneOther: ['Open Settings → Privacy & Security → Location Services: it must be on. In the list below, tap your browser and choose While Using the App.', 'If it still does not work, open this page in Safari.'],
      chrome: ['Click the icon to the left of the web address, then Site settings, and set Location to Allow.', 'Check the computer too. Mac: System Settings → Privacy & Security → Location Services on, also for Google Chrome. Windows: Settings → Privacy & security → Location on.'],
      safari: ['In the menu bar choose Safari → Settings → Websites → Location, and choose Allow for this website.', 'Check the Mac too: System Settings → Privacy & Security → Location Services must be on.'],
      inside: ['This page is open inside another app. Open it in Chrome (Android) or Safari (iPhone) instead.', 'Then allow location there.'],
      other: ['Open the settings for this website, usually with the icon beside the web address, and allow Location.', 'Location must also be switched on in the settings of your phone or computer.']},
    hi: {name: 'हिन्दी', main: 'आगे बढ़ने के लिए आपको लोकेशन की अनुमति देनी होगी।', why: 'आपकी लोकेशन रिकॉर्डिंग के साथ सेव होती है, ताकि रिसर्च टीम को पता चले कि आवाज़ किस इलाक़े की है।',
      zip: 'जो भी रिकॉर्डिंग (ZIP) डाउनलोड करेगा, वह इसे देख सकता है।', allow: 'लोकेशन की अनुमति दें', again: 'फिर कोशिश करें', ok: 'ठीक है, आगे बढ़ें', close: 'बंद करें', steps: 'अनुमति कैसे दें',
      blocked: 'लोकेशन ब्लॉक है, इसलिए ब्राउज़र ख़ुद दोबारा नहीं पूछेगा। कृपया इस तरह अनुमति दें:', still: 'लोकेशन अभी भी ब्लॉक है। कृपया नीचे लिखे तरीक़े से अनुमति दें।',
      wait: 'ब्राउज़र के सवाल में कृपया Allow (अनुमति दें) चुनें।', none: 'कोई सवाल नहीं दिख रहा? तरीक़ा देखें', ready: 'लोकेशन की अनुमति मिल गई।', start: 'अभी शुरू करें', info: 'कृपया ध्यान दें: आपकी लोकेशन सेव होती है', off: 'यह ब्राउज़र यहाँ लोकेशन नहीं दे सकता। कृपया यह पेज Chrome या Safari में खोलें, और पता https:// से शुरू होना चाहिए।',
      last: 'यहाँ वापस आकर "फिर कोशिश करें" दबाएँ। कुछ न बदले, तो पेज को रीलोड करें।',
      android: ['वेब पते के बाईं ओर वाले आइकन पर टैप करें, फिर Permissions (अनुमतियाँ), फिर Location (जगह) चुनें और Allow (अनुमति दें) दबाएँ।', 'फ़ोन में भी देखें: Settings (सेटिंग) → Location (जगह) चालू हो, और वहीं App permissions में Chrome को अनुमति मिली हो।'],
      iphone: ['पते वाली पट्टी में पेज मेन्यू बटन दबाएँ, फिर Website Settings, फिर Location, और Allow चुनें।', 'iPhone में भी देखें: Settings → Privacy & Security → Location Services चालू हो। और Settings → Apps → Safari → Location (पुराने iPhone में Settings → Safari → Location) में Ask या Allow हो।'],
      iphoneOther: ['Settings → Privacy & Security → Location Services खोलें: यह चालू होना चाहिए। नीचे की सूची में अपना ब्राउज़र चुनें और While Using the App दबाएँ।', 'फिर भी न चले, तो यह पेज Safari में खोलें।'],
      chrome: ['वेब पते के बाईं ओर वाले आइकन पर क्लिक करें, फिर Site settings, और Location को Allow करें।', 'कंप्यूटर में भी देखें। Mac: System Settings → Privacy & Security → Location Services चालू हो, Google Chrome के लिए भी। Windows: Settings → Privacy & security → Location चालू हो।'],
      safari: ['ऊपर मेन्यू में Safari → Settings → Websites → Location खोलें, और इस वेबसाइट के लिए Allow चुनें।', 'Mac में भी देखें: System Settings → Privacy & Security → Location Services चालू हो।'],
      inside: ['यह पेज किसी दूसरे ऐप के अंदर खुला है। इसे Chrome (Android) या Safari (iPhone) में खोलें।', 'फिर वहाँ लोकेशन की अनुमति दें।'],
      other: ['इस वेबसाइट की सेटिंग खोलें (अक्सर वेब पते के पास वाले आइकन से) और Location की अनुमति दें।', 'फ़ोन या कंप्यूटर की सेटिंग में भी Location चालू होनी चाहिए।']},
    bn: {name: 'বাংলা', main: 'এগিয়ে যেতে হলে আপনাকে লোকেশনের অনুমতি দিতে হবে।', why: 'আপনার লোকেশন রেকর্ডিংয়ের সঙ্গে সেভ হয়, যাতে গবেষণা দল বুঝতে পারে কথাগুলো কোন এলাকার।',
      zip: 'যে কেউ রেকর্ডিং (ZIP) ডাউনলোড করলে এটা দেখতে পাবেন।', allow: 'লোকেশনের অনুমতি দিন', again: 'আবার চেষ্টা করুন', ok: 'ঠিক আছে, এগিয়ে যান', close: 'বন্ধ করুন', steps: 'কীভাবে অনুমতি দেবেন',
      blocked: 'লোকেশন ব্লক করা আছে, তাই ব্রাউজার নিজে থেকে আর জিজ্ঞেস করবে না। এভাবে অনুমতি দিন:', still: 'লোকেশন এখনও ব্লক করা আছে। নিচের ধাপগুলো দেখুন।',
      wait: 'ব্রাউজারের প্রশ্নে Allow (অনুমতি দিন) বেছে নিন।', none: 'কোনো প্রশ্ন দেখা যাচ্ছে না? ধাপগুলো দেখুন', ready: 'লোকেশনের অনুমতি পাওয়া গেছে।', start: 'এখন শুরু করুন', info: 'মনে রাখবেন: আপনার লোকেশন সেভ হয়', off: 'এই ব্রাউজার এখানে লোকেশন দিতে পারছে না। পেজটি Chrome বা Safari-তে খুলুন, ঠিকানা যেন https:// দিয়ে শুরু হয়।',
      last: 'এখানে ফিরে এসে "আবার চেষ্টা করুন" চাপুন। কিছু না বদলালে পেজটি রিলোড করুন।',
      android: ['ওয়েব ঠিকানার বাঁ দিকের আইকনে ট্যাপ করুন, তারপর Permissions (অনুমতি), তারপর Location (লোকেশন), আর Allow (অনুমতি দিন) বেছে নিন।', 'ফোনেও দেখুন: Settings (সেটিংস) → Location চালু আছে কি না, আর সেখানেই App permissions-এ Chrome-এর অনুমতি আছে কি না।'],
      iphone: ['ঠিকানার ঘরে পেজ মেনু বোতামে ট্যাপ করুন, তারপর Website Settings, তারপর Location, আর Allow বেছে নিন।', 'iPhone-এও দেখুন: Settings → Privacy & Security → Location Services চালু থাকতে হবে। আর Settings → Apps → Safari → Location (পুরোনো iPhone-এ Settings → Safari → Location) যেন Ask বা Allow থাকে।'],
      iphoneOther: ['Settings → Privacy & Security → Location Services খুলুন: এটা চালু থাকতে হবে। নিচের তালিকায় আপনার ব্রাউজার বেছে While Using the App চাপুন।', 'তবুও না হলে পেজটি Safari-তে খুলুন।'],
      chrome: ['ওয়েব ঠিকানার বাঁ দিকের আইকনে ক্লিক করুন, তারপর Site settings, আর Location-কে Allow করুন।', 'কম্পিউটারেও দেখুন। Mac: System Settings → Privacy & Security → Location Services চালু, Google Chrome-এর জন্যও। Windows: Settings → Privacy & security → Location চালু।'],
      safari: ['উপরের মেনুতে Safari → Settings → Websites → Location খুলুন, আর এই ওয়েবসাইটের জন্য Allow বেছে নিন।', 'Mac-এও দেখুন: System Settings → Privacy & Security → Location Services চালু থাকতে হবে।'],
      inside: ['পেজটি অন্য একটি অ্যাপের ভেতরে খোলা আছে। এটি Chrome (Android) বা Safari (iPhone)-এ খুলুন।', 'তারপর সেখানে লোকেশনের অনুমতি দিন।'],
      other: ['এই ওয়েবসাইটের সেটিংস খুলুন (সাধারণত ওয়েব ঠিকানার পাশের আইকনে) আর Location-এর অনুমতি দিন।', 'ফোন বা কম্পিউটারের সেটিংসেও Location চালু থাকতে হবে।']}};
  const css = document.createElement('style');
  css.textContent = `.locreq{padding-right:20px;z-index:99}.locreq .x{position:absolute;right:10px;top:10px;flex:none;width:44px;height:44px;padding:0;border:0;background:none;font-size:20px;color:var(--muted)}
  .locreq h2{padding-right:40px}.locreq .lg{display:flex;gap:6px;margin:0 40px 10px 0}.locreq .lg button{flex:none;padding:7px 12px;font-size:13px;opacity:.6}.locreq .lg button.on{opacity:1;border-color:rgba(53,224,194,.7)}
  .locreq ol{margin:8px 0 0 20px;padding:0}.locreq li{margin-top:7px}.locreq .st{margin-top:10px;color:#c9fff4}.locreq .link{display:block;flex:none;margin-top:8px;padding:8px 0;border:0;background:none;text-decoration:underline;font-weight:500;color:var(--text)}`;
  document.head.appendChild(css);
  const el = (tag, props, ...kids) => { const e = document.createElement(tag); Object.assign(e, props || {}); e.append(...kids.filter(Boolean)); return e; };

  let perm = null, view = 'ask', card = null, pending = null, waiting = false, hint = false, still = false, tapToStart = false;
  const first = (navigator.language || '').slice(0, 2); let lang = T[first] ? first : 'en', chosen = false;
  const SEEN = 'locationZipSeen';                                     // the words about the ZIP were shown (location.js)
  const seen = () => { if (!C.zip) return true; try { return localStorage.getItem(SEEN) === '1'; } catch (e) { return true; } };
  const told = () => { if (C.zip) try { localStorage.setItem(SEEN, '1'); } catch (e) {} };
  const isBlocked = () => !!perm && perm.state === 'denied' || C.refused() && (!perm || perm.state === 'granted' || SAFARI || IOS);      // (Safari does not ask twice on one page)
  const sound = () => { try { ensureCtx(); ctx.resume(); } catch (e) {} };            // inside a tap: phones allow sound only then

  function draw() {
    if (!card) { card = el('div', {className: 'loccard locreq', id: 'locReq'}); card.setAttribute('role', 'dialog'); card.setAttribute('aria-labelledby', 'locTitle'); document.body.appendChild(card); }
    const t = T[lang], steps = view === 'blocked' || view === 'inside', b = (text, fn, cls, id) => el('button', {type: 'button', className: cls || '', id: id || '', onclick: fn}, text);
    const x = b('✕', close, 'x', 'locClose'); x.setAttribute('aria-label', t.close);
    card.lang = lang; card.dataset.view = view;
    card.replaceChildren(x, el('div', {className: 'lg'}, ...Object.keys(T).map(k => b(T[k].name, () => { lang = k; chosen = true; draw(); }, k === lang ? 'on' : ''))),
      el('h2', {id: 'locTitle'}, '📍 ' + (view === 'info' ? t.info : t.main)), el('p', {}, t.why + (C.zip ? ' ' + t.zip : '')),
      ...(view === 'off' ? [el('p', {id: 'locOff'}, t.off)] : tapToStart ? [el('p', {className: 'st'}, '✓ ' + t.ready)] : []),
      ...(steps || hint ? [el('p', {id: 'locState', className: 'st'}, view !== 'blocked' ? t.steps + ':' : still ? t.still : t.blocked), el('ol', {id: 'locSteps'}, ...[...T[lang][KIND], t.last].map(s => el('li', {}, s)))] : []),
      ...(waiting && !hint ? [el('p', {className: 'st', id: 'locWait'}, t.wait), b(t.none, () => { hint = true; draw(); }, 'link', 'locHint')] : []),
      view === 'off' ? null : el('div', {className: 'r'}, tapToStart ? b(t.start, go, 'pri', 'locStart') : view === 'info' ? b(t.ok, () => { told(); sound(); allowed(); }, 'pri', 'locAllow') : b(view === 'ask' ? t.allow : t.again, request, 'pri', 'locAllow')));
  }
  function close() { if (card) card.remove(); card = null; pending = null; hint = still = tapToStart = false; }
  function show(v) { view = !C.supported ? 'off' : v; draw(); }

  async function request() {                                          // the browser's own question, if it still can ask
    told(); sound();
    if (waiting) return;
    waiting = true; still = false; draw();
    const t0 = Date.now(), r = await C.locate(), quick = Date.now() - t0 < 400;      // (nobody can read and answer that fast: no question was shown)
    waiting = false;
    if (r.status !== 'denied') return allowed();                      // also "no position": the permission is there, GPS is not
    if (perm) try { perm = await listen(); } catch (e) {}
    const was = view; view = isBlocked() || quick || !perm ? 'blocked' : 'again'; still = was === 'blocked'; hint = false;
    if (card) draw();
  }
  async function allowed() {
    C.allow(); waiting = false;
    if (!card) return;
    if (view !== 'info' && !seen()) told();
    if (!pending) return close();
    if (document.hidden) return;                                      // still in the settings: see visibilitychange
    for (let i = 0; i < 8 && typeof ctx !== 'undefined' && ctx && ctx.state !== 'running'; i++) { try { ctx.resume(); } catch (e) {} await new Promise(r => setTimeout(r, 80)); }
    if (!card || !pending) return;
    if (typeof ctx !== 'undefined' && ctx && ctx.state === 'running') return go();
    tapToStart = true; draw();                                        // this phone wants a tap before it plays sound
  }
  function go() { const f = pending; sound(); close(); if (f && !document.body.classList.contains('hf-running')) f(); }

  async function listen() {
    const p = await navigator.permissions.query({name: 'geolocation'});
    p.onchange = () => {
      perm = p;
      if (p.state === 'granted') return allowed();
      C.refuse(p.state === 'denied');                                 // a recording that is running goes on; the next one asks
      if (card && !waiting && view !== 'off') { view = p.state === 'denied' ? 'blocked' : 'again'; draw(); }
    };
    return p;
  }
  document.addEventListener('visibilitychange', async () => {
    if (document.hidden || !card || !perm) return;
    try { perm = await listen(); } catch (e) {}
    if (perm.state === 'granted' && (C.isAllowed() || !C.refused())) allowed();
  });

  function ready(f) {
    if (C.isAllowed() && seen()) { if (card) close(); return true; }
    const l = document.querySelector('#langPick .lp.on'); if (!chosen && l) lang = l.dataset.lang;     // the language of the conversation
    pending = f; still = false; tapToStart = false; sound();
    show(C.isAllowed() ? 'info' : isBlocked() ? 'blocked' : C.refused() ? 'again' : 'ask');
    return false;
  }
  window.LocationRule = {ready, kind: KIND};
  (async function () {                                                // the page opens
    if (!C.supported) return;                                         // the message comes when somebody wants to start
    try { perm = await listen(); } catch (e) {}
    if (perm && perm.state === 'denied') return C.refuse(true);
    if (perm && perm.state === 'granted') { C.allow(); if (seen()) return C.locate(); }
    if (!C.recording() && !card) show(C.isAllowed() ? 'info' : 'ask');
  })();
})();
