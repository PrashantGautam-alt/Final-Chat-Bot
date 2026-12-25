/* The admin's tab "Custom questions" in the top-right panel (24 Dec).  Loaded only with CHATBOT_ADMIN_QUESTIONS=1.
   Hiding things here is only for comfort: the server checks the login on every request (admin.py).
   Uploaded text is only ever shown with textContent, never as HTML.  Nothing is asked from the server before the tab is opened. */
(function () {
  const $ = s => document.querySelector(s);
  const css = document.createElement('style');
  css.textContent = `
  #t-adm{font:400 14px/1.5 var(--font)}#t-adm h3{font:600 17px/1.3 var(--font);margin:14px 0 6px}#t-adm p{margin:6px 0}
  #t-adm .am{color:var(--muted);font-size:13px}#t-adm label{display:block;margin:12px 0 4px;color:var(--muted);font-size:13px}
  #t-adm input:not([type=file]){width:100%;box-sizing:border-box;padding:12px 14px;border-radius:12px;border:1px solid var(--line);background:rgba(255,255,255,.05);color:var(--text);font:400 16px var(--font)}
  #t-adm .ab{display:block;width:100%;margin-top:10px;padding:12px 14px;border-radius:999px;cursor:pointer;font:600 15px var(--font);border:1px solid var(--line);background:var(--glass);color:var(--text)}
  #t-adm .ab.pri{border-color:rgba(53,224,194,.7);background:rgba(53,224,194,.2);color:#c9fff4}#t-adm .ab:disabled{opacity:.45;cursor:default}
  #t-adm button:focus-visible,#t-adm input:focus-visible{outline:2px solid var(--orange);outline-offset:2px}
  #t-adm .box{margin:12px 0;padding:12px 14px;border:1px solid var(--line);border-radius:14px;overflow-wrap:anywhere}#t-adm .box b{font-weight:600}
  #t-adm .sure{border-color:rgba(255,154,60,.7);background:rgba(255,154,60,.1)}#t-adm .err{color:#ffb4a8}#t-adm .good{color:#9ff5e3}
  #t-adm ol{list-style:none;margin:0;padding:0}#t-adm dl{margin:4px 0 0;display:grid;grid-template-columns:62px minmax(0,1fr);gap:4px 10px}#t-adm dt{color:var(--muted);font-size:12.5px}#t-adm dd{margin:0}
  .tab{white-space:nowrap}.tabs{overflow-x:auto;scrollbar-width:none}.tabs::-webkit-scrollbar{display:none}.ph .iconbtn{flex:none}
  @media (max-width:600px){.tab{padding:8px 11px}}`;
  document.head.appendChild(css);
  const el = (tag, props, ...kids) => { const e = document.createElement(tag); Object.assign(e, props || {}); e.append(...kids.filter(k => k != null && k !== false)); return e; };
  const tab = el('button', {className: 'tab', type: 'button', id: 'admTab'}, 'Custom questions'); tab.dataset.t = 'adm';
  const view = el('div', {className: 'tabbody', id: 't-adm'});
  $('#sumTab').after(tab);                               // the third tab; after a conversation Summary comes before it and stays in view
  $('#t-sum').before(view);

  // four tabs do not fit on a phone: the selected one always comes into view (only the row of tabs moves, never the page)
  const row = tab.parentElement;
  new MutationObserver(() => { const b = row.querySelector('.tab.on'); if (!b) return; const r = b.getBoundingClientRect(), p = row.getBoundingClientRect();
    if (r.right > p.right) row.scrollLeft += r.right - p.right + 4; else if (r.left < p.left) row.scrollLeft -= p.left - r.left + 4; }).observe(row, {subtree: true, attributes: true, attributeFilter: ['class', 'hidden']});

  let known = false, inside = false, active = null, draft = null, token = '', busy = '', error = '', good = '', sure = null;     // sure = 'activate' | 'default'
  async function call(what, opt = {}) {
    let r, b = {};
    try { r = await fetch('/api/admin/' + what, {credentials: 'same-origin', cache: 'no-store', ...opt, headers: {'X-Admin-Token': token, ...opt.headers}}); b = await r.json(); }
    catch (e) { throw Object.assign(Error('No connection to the server. Nothing was changed. Please try again.'), {status: 0}); }
    if (!r.ok) throw Object.assign(Error(b.error || 'Something went wrong. Please try again.'), {status: r.status, active: b.active});
    return b;
  }
  const post = (what, body) => call(what, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body || {})});
  async function act(words, fn) {
    if (busy) return;
    busy = words; error = good = ''; draw();
    try { await fn(); }
    catch (e) {
      error = e.message; sure = null;
      if (e.active) active = e.active;
      if (e.status === 401 && inside) { out(); error = 'You were logged out. Please log in again.'; }
    }
    busy = ''; draw();
  }
  function out() { inside = false; draft = null; token = ''; active = null; sure = null; }
  async function state() {
    try { const s = await call('state'); inside = true; token = s.token; active = s.active; draft = s.draft; }
    catch (e) { if (e.status !== 401) throw e; const was = inside; out(); if (was) throw Error('You were logged out. Please log in again.'); }
    known = true;
  }
  const changed = r => { active = r.active; draft = null; sure = null; if (window.fixedNote) fixedNote(active.source === 'uploaded'); };

  const btn = (text, fn, cls, id) => el('button', {className: 'ab ' + (cls || ''), type: 'button', id: id || '', disabled: !!busy, onclick: fn}, text);
  const lines = () => [busy && el('p', {className: 'am', role: 'status'}, busy), error && el('p', {className: 'err', role: 'alert', id: 'admErr'}, error), good && el('p', {className: 'good', role: 'status', id: 'admGood'}, good)];
  const when = t => t ? new Date(t).toLocaleString([], {day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit'}) : '';

  function login() {
    const name = el('input', {id: 'admName', name: 'username', autocomplete: 'username', autocapitalize: 'none', spellcheck: false, maxLength: 200, required: true});
    const pass = el('input', {id: 'admPass', name: 'password', type: 'password', autocomplete: 'current-password', maxLength: 200, required: true});
    const form = el('form', {id: 'admForm'}, el('h3', {}, 'Admin login'), el('p', {className: 'am'}, 'Only for the person who changes the custom mode questions. You do not need it to talk.'),
      el('label', {htmlFor: 'admName'}, 'Username'), name, el('label', {htmlFor: 'admPass'}, 'Password'), pass, el('button', {className: 'ab pri', id: 'admLogin', disabled: !!busy}, 'Log in'), ...lines());
    form.onsubmit = e => { e.preventDefault(); const b = {username: name.value, password: pass.value}; act('Checking…', async () => { await post('login', b); await state(); }); };
    return [form];
  }
  function now() {
    const own = active.source === 'uploaded';
    return el('div', {className: 'box', id: 'admActive'}, el('div', {className: 'am'}, 'Active now, for all users'), el('b', {}, own ? active.file : 'Default questions'),
      el('div', {}, active.asked < active.n ? `${active.n} questions, ${active.asked} of them are asked in each interview` : `${active.n} questions, all are asked`),
      active.since && el('div', {className: 'am'}, 'Since ' + when(active.since)),
      active.problem && el('p', {className: 'err'}, 'The saved question file is damaged, so the default questions are asked. Please upload your questions again.'));
  }
  function confirm(what) {
    const act2 = what === 'activate'
      ? () => act('Saving…', async () => { changed(await post('activate', {draft: draft.id, expect: active.id})); good = 'Done. Every new custom interview uses these questions now.'; })
      : () => act('Saving…', async () => { changed(await post('default', {expect: active.id})); good = 'Done. Every new custom interview uses the default questions now.'; });
    return el('div', {className: 'box sure', id: 'admSure', role: 'alertdialog', ariaLabel: 'Are you sure?'}, el('b', {}, 'Are you sure?'),
      el('p', {}, `This changes the custom mode questions for ALL users. New interviews will use ${what === 'activate' ? `the ${draft.questions.length} questions from this file` : 'the default questions'}. Interviews that have already started keep their questions.`),
      btn(what === 'activate' ? 'Yes, make active for all users' : 'Yes, use the default for all users', act2, 'pri', 'admYes'), btn('No, go back', () => { sure = null; draw(); }, '', 'admNo'));
  }
  function check() {
    const row = (n, t) => [el('dt', {}, n), el('dd', {}, t)];
    const n = draft.questions.length;
    return [el('h3', {}, 'Please check these questions'), el('p', {}, `${draft.file}: ${n} question${n > 1 ? 's' : ''}. Nothing has changed yet. To correct something, change your file and upload it again.`),
      n > 10 && el('p', {className: 'am', id: 'admLong'}, 'With more than 10 questions an interview can be long. It ends by itself after about 40 minutes, and the rest is then not asked.'),
      el('ol', {id: 'admList'}, ...draft.questions.map((q, i) => el('li', {className: 'box'}, el('div', {className: 'am'}, 'Question ' + (i + 1)),
        el('dl', {}, ...row('Original', q.original), ...row('Hindi', q.hi.text), ...row('easier', q.hi.easier), ...row('Bengali', q.bn.text), ...row('easier', q.bn.easier))))),
      now(), ...lines(), sure ? confirm(sure) : el('div', {}, btn('Make active', () => { sure = 'activate'; error = ''; draw(); }, 'pri', 'admMake'), btn('Cancel', () => act('…', async () => { active = (await post('cancel')).active; draft = null; }), '', 'admCancel'))];
  }
  function home() {
    const file = el('input', {type: 'file', accept: '.txt,text/plain', id: 'admFile', hidden: true});
    file.onchange = () => { const f = file.files[0]; if (f) act('Checking and translating the questions… this can take a minute.', async () => { const r = await call('upload', {method: 'POST', headers: {'X-File-Name': encodeURIComponent(f.name), 'Content-Type': 'application/octet-stream'}, body: f}); draft = r.draft; active = r.active; view.scrollTop = 0; }); };
    return [el('h3', {}, 'Custom mode questions'), now(), ...lines(), ...(sure ? [confirm(sure)] : [
      btn('Upload questions (.txt)', () => file.click(), 'pri', 'admUp'), file, el('p', {className: 'am'}, 'One question on each line, at most 20, in English, Hindi or Bengali.'),
      (active.source === 'uploaded' || active.problem) && btn('Use default questions', () => { sure = 'default'; error = good = ''; draw(); }, '', 'admDefault'),
      btn('Log out', () => act('…', async () => { await post('logout'); out(); good = 'You are logged out.'; }), '', 'admOut')])];
  }
  function draw() {
    const at = view.scrollTop, typed = $('#admName') && $('#admName').value;
    view.replaceChildren(...(!known ? [el('p', {className: 'am'}, 'One moment…'), ...lines()] : !inside ? login() : draft ? check() : home()).filter(Boolean));
    if (typed && $('#admName')) $('#admName').value = typed;
    view.scrollTop = at;
    const s = $('#admSure'); if (s) s.scrollIntoView({block: 'nearest'});
  }
  tab.onclick = async () => { showTab('adm'); if (busy) return; error = good = ''; draw(); try { await state(); } catch (e) { known = true; error = e.message; } if (!busy) draw(); };
})();
