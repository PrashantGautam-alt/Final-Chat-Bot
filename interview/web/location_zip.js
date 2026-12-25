/* The saved location on the "saved" screen (24 Dec).  Loaded only with CHATBOT_LOCATION_ZIP=1, after location.js.
   The same words as location.txt in the ZIP; no map is shown, only a link. */
(function () {
  const css = document.createElement('style');
  css.textContent = `
  .locbox{margin:14px auto 4px;padding:12px 16px;border-radius:16px;border:1px solid var(--line);background:var(--glass);text-align:left;
    font:400 14px/1.5 var(--font);color:var(--text);max-width:560px;width:100%;box-sizing:border-box}
  .locbox h4{font:600 14px var(--font);margin:0 0 6px}.locbox .t{color:#ffd48a;font-weight:600;margin-top:6px}
  .locbox .rw{display:flex;gap:10px}.locbox .rw span:first-child{flex:0 0 104px;color:var(--muted)}.locbox .rw span:last-child{overflow-wrap:anywhere}
  .locbox a{color:#8fd3ff}.locbox .c{color:var(--muted);font-size:11.5px;margin-top:8px}`;
  document.head.appendChild(css);
  const data = new Map(), boxes = new Set();               // recording id -> what the server said
  const div = (cls, words) => { const d = document.createElement('div'); d.className = cls; if (words) d.textContent = words; return d; };
  function paint(b) {
    const d = data.get(b.dataset.sid), h = document.createElement('h4');
    h.textContent = b.lang === 'hi' ? '📍 रिकॉर्डिंग की जगह (ZIP में भी)' : '📍 Location (also in the ZIP)';
    b.replaceChildren(h);
    if (!d) return b.append(div('', '…'));
    d.entries.forEach(e => {
      if (e.part) b.append(div('t', e.part));                // only if the parts were made at different places
      if (e.title) b.append(div('t', e.title));
      for (const [k, v] of e.rows) {
        const r = div('rw'), a = document.createElement('span'), c = document.createElement(k === 'Map' ? 'a' : 'span'); a.textContent = k;
        if (k === 'Map') { c.href = v; c.target = '_blank'; c.rel = 'noopener noreferrer'; c.textContent = 'Open in Google Maps'; } else c.textContent = v;
        r.append(a, c); b.append(r);
      }
    });
    if (d.entries.some(e => e.rows.some(r => r[0] === 'Coordinates'))) b.append(div('c', d.credit));
  }
  const looking = new Set();
  async function look(sid) {                               // until the position has arrived (the page searches up to 60 s)
    if (looking.has(sid)) return; looking.add(sid);
    for (let i = 0; i < 40; i++) {
      try { const r = await fetch(`/api/location/${sid}`, {cache: 'no-store'}); if (r.ok) { data.set(sid, await r.json()); boxes.forEach(b => b.dataset.sid === sid && paint(b)); if (!data.get(sid).wait) break; } } catch (e) {}
      await new Promise(r => setTimeout(r, 2500));
    }
    looking.delete(sid);
  }
  function box(sid, lang) {
    let b = [...boxes].find(x => x.dataset.sid === sid && x.lang === (lang || 'en') && !x.dataset.sheet);
    if (!b) { b = div('locbox'); b.dataset.sid = sid; b.lang = lang || 'en'; boxes.add(b); paint(b); look(sid); }
    return b;
  }
  addEventListener('recording-started', e => { data.delete(e.detail.sid); boxes.forEach(b => { if (b.dataset.sid === e.detail.sid) { b.remove(); boxes.delete(b); } }); });
  // generic mode: under "Saved on the server", and at the top of the summary, which covers it on a phone
  addEventListener('recording-saved', e => {
    if (e.detail.custom) return;
    const {sid} = e.detail; setTimeout(() => { document.querySelector('#savedBox').append(box(sid)); sheet(); }, 0);
    function sheet() {
      const top = document.querySelector('#t-sum .chips');
      if (!top || document.querySelector('#t-sum .locbox') || !document.querySelector(`#t-sum a[href="/api/session/${sid}/zip"]`)) return;
      const b = div('locbox'); b.dataset.sid = sid; b.dataset.sheet = '1'; b.lang = 'en'; boxes.add(b); paint(b); top.before(b);
    }
    const seen = new MutationObserver(sheet), t = document.querySelector('#t-sum'); if (t) { seen.observe(t, {childList: true, subtree: true}); addEventListener('recording-started', () => seen.disconnect(), {once: true}); }
  });
  window.LocationZip = {box};
})();
