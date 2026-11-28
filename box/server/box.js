/* Riffcaster Box helper. The box server adds this to the game page (it is not part of index.html).
   - Song library on the start screen: songs from USB sticks and songs added from phones, all pickable with a
     controller or guitar (D-pad + A), no keyboard or mouse.
   - "Add songs from your phone" QR code (and a Wi-Fi QR when the box runs its own hotspot).
   - Points phone band mode at the box's own PeerJS server and LAN address, so phones can join with no internet. */
(()=>{
  'use strict';
  const onTv = /^(localhost|127\.0\.0\.1|\[::1\])$/.test(location.hostname);
  // The band layer reads these when the band opens. Set now, corrected once /box/api/info answers.
  window.RC_PEER_OPTS = { host: location.hostname, port: 9000, path: '/', debug: 0 };
  let info = null;

  const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const getJSON = async u => { const r = await fetch(u, { cache: 'no-store' }); if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); };

  async function refreshInfo() {
    try {
      info = await getJSON('/box/api/info');
      if (info.peer && info.peer.up) window.RC_PEER_OPTS = { host: location.hostname, port: info.peer.port, path: info.peer.path, debug: 0 };
      else delete window.RC_PEER_OPTS;              // fall back to the public PeerJS broker (needs internet)
      const a = info.addresses && info.addresses[0];
      // On the TV the page is http://localhost, which a phone can't open. Hand the band QR the box's real address.
      window.RC_JOIN_BASE = onTv ? (a ? a.url : '') : location.origin + '/';
      drawAddCard();
    } catch (e) { /* server restarting; try again on the next tick */ }
  }

  /* ---------------- chart memory ----------------
     Listening to a song takes a while on a small box (roughly half a minute for a 3-4 minute song on a Pi-class CPU).
     The box keeps each song's analysis, so the second time anyone picks that song it starts in a second.
     Stored: the analysis numbers only (note timings, pitches, beat grid), never audio. Wraps the game's global
     analyze(); a new game version with a changed analyzer gets a fresh cache automatically. */
  function fnv(str, h = 2166136261) { for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; }
  function fingerprint(buf) {
    const d = buf.getChannelData(0), n = d.length; let h = 2166136261;
    for (let k = 0; k < 8192; k++) { const v = Math.round(d[Math.floor(k * (n - 1) / 8191)] * 1e6); h ^= v; h = Math.imul(h, 16777619); h ^= h >>> 13; }
    return (h >>> 0).toString(36) + '-' + n.toString(36) + '-' + buf.sampleRate.toString(36) + '-' + buf.numberOfChannels;
  }
  const TA = { Float32Array, Float64Array, Int8Array, Int16Array, Int32Array, Uint8Array, Uint16Array, Uint32Array, Uint8ClampedArray };
  function b64(u8) { let s = ''; for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000)); return btoa(s); }
  function unb64(s) { const bin = atob(s), u8 = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i); return u8; }
  const pack = v => JSON.stringify(v, function (k, x) {
    const raw = this[k];
    if (ArrayBuffer.isView(raw) && TA[raw.constructor.name]) return { __ta: raw.constructor.name, b: b64(new Uint8Array(raw.buffer, raw.byteOffset, raw.byteLength)) };
    return x; });
  const unpack = s => JSON.parse(s, (k, x) => { if (x && x.__ta && TA[x.__ta]) { const u8 = unb64(x.b); return new TA[x.__ta](u8.buffer, 0, u8.byteLength / TA[x.__ta].BYTES_PER_ELEMENT); } return x; });
  function wrapAnalyze() {
    const orig = window.analyze;
    if (typeof orig !== 'function' || orig.__box) return;
    const ver = fnv(orig.toString()).toString(36);
    const wrapped = async function (buffer, progress, opts) {
      if ((opts && Object.keys(opts).length) || !buffer || buffer.duration < 20) return orig.apply(this, arguments);  // live mode etc.
      let key = null;
      try {
        key = ver + '-' + fingerprint(buffer);
        const r = await fetch('/box/api/chart/' + key, { cache: 'no-store' });
        if (r.ok) { const song = unpack(await r.text()); if (progress) progress(1, 'Remembered from last time'); return song; }
      } catch (e) { /* no memory for this one: analyse it */ }
      const song = await orig.apply(this, arguments);
      if (key) fetch('/box/api/chart/' + key, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: pack(song) }).catch(() => {});
      return song;
    };
    wrapped.__box = true;
    window.analyze = wrapped;
  }

  /* ---------------- QR codes ---------------- */
  let qrLib = null;
  function loadQr() {
    return qrLib || (qrLib = new Promise((ok, no) => {
      if (window.qrcode) return ok();
      const s = document.createElement('script'); s.src = '/box/vendor/qrcode.js';
      s.onload = ok; s.onerror = () => { s.remove(); const c = document.createElement('script');
        c.src = 'https://cdn.jsdelivr.net/npm/qrcode-generator@1.4.4/qrcode.js'; c.onload = ok; c.onerror = no; document.head.appendChild(c); };
      document.head.appendChild(s);
    }));
  }
  async function qrImg(text, alt) {
    try { await loadQr(); const q = qrcode(0, 'M'); q.addData(text); q.make();
      const d = el('div', 'bx-qr', q.createImgTag(5, 0)); const im = d.querySelector('img'); if (im) im.alt = alt; return d; }
    catch (e) { return el('div', 'bx-qr bx-noqr', ''); }
  }
  const wifiEsc = s => String(s).replace(/([\\;,:"])/g, '\\$1');

  /* ---------------- styles ---------------- */
  const css = el('style', null, `
  body.rc-box .urlrow{display:none!important}
  body.rc-box #consoleNote{display:none}
  #bxLib{margin:18px 0 6px;text-align:left;border:1px solid var(--line,#333);border-radius:14px;padding:14px 16px;background:var(--panel,rgba(255,255,255,.03))}
  #bxLib h2{margin:0 0 4px;font-size:22px}
  #bxLib .bx-sub{color:var(--muted,#aaa);font-size:14px;margin:0 0 10px}
  #bxLib .bx-tabs,#bxLib .bx-pager{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0}
  #bxLib .bx-tabs button{min-width:64px;padding:8px 12px}
  #bxLib .bx-tabs button.sel{outline:2px solid var(--accent,#f90);outline-offset:1px}
  #bxLib .bx-list{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:8px;margin:8px 0}
  #bxLib .bx-song{display:block;width:100%;text-align:left;padding:10px 12px;min-height:56px}
  #bxLib .bx-song b{display:block;font-size:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #bxLib .bx-song small{display:block;color:var(--muted,#aaa);font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  #bxLib .bx-empty{color:var(--muted,#aaa);padding:10px 0}
  #bxLib .bx-pager span{align-self:center;color:var(--muted,#aaa);font-size:14px}
  #bxAdd{display:flex;flex-wrap:wrap;gap:18px;align-items:center;margin-top:12px;padding-top:12px;border-top:1px solid var(--line,#333)}
  #bxAdd .bx-step{display:flex;gap:12px;align-items:center;flex:1 1 300px}
  #bxAdd .bx-step b{display:block;font-size:16px}
  #bxAdd .bx-step span{color:var(--muted,#aaa);font-size:14px;word-break:break-all}
  .bx-qr{background:#fff;padding:6px;border-radius:8px;line-height:0;flex:none}
  .bx-qr img{width:132px;height:132px;image-rendering:pixelated}
  .bx-noqr{display:none}
  #bxToast{position:fixed;left:50%;top:18px;transform:translateX(-50%);z-index:50;background:rgba(15,12,8,.94);color:#fff;
    border:1px solid var(--accent,#f90);border-radius:12px;padding:12px 18px;font:600 17px system-ui;display:none;max-width:90vw}
  #bxToast.on{display:block}`);
  document.head.appendChild(css);

  /* ---------------- library panel ---------------- */
  const PAGE = 8;
  const GROUPS = [['All', null], ['USB', 'usb'], ['Phone uploads', 'lib'], ['0-9', /^[^a-z]/], ['A-D', /^[a-d]/], ['E-H', /^[e-h]/],
    ['I-L', /^[i-l]/], ['M-P', /^[m-p]/], ['Q-T', /^[q-t]/], ['U-Z', /^[u-z]/]];
  const S = { songs: [], group: 0, page: 0, sig: '', sources: new Set(), first: true };
  let panel, listBox, pager, tabs, addBox;

  const sortKey = s => (s.artist ? s.artist.replace(/^the\s+/i, '') + ' ' : '') + s.title;
  function filtered() {
    const g = GROUPS[S.group][1];
    return S.songs.filter(s => !g ? true : g === 'usb' ? s.source.startsWith('usb:') : g === 'lib' ? s.source === 'lib'
      : g.test(sortKey(s).toLowerCase()));
  }

  function build() {
    const wrap = document.querySelector('#sTitle .wrap'); const drop = document.getElementById('drop');
    if (!wrap || !drop || document.getElementById('bxLib')) return false;
    document.body.classList.add('rc-box');
    panel = el('section', null); panel.id = 'bxLib';
    panel.innerHTML = '<h2>Song library</h2><p class="bx-sub" id="bxSub">Looking for songs…</p>';
    tabs = el('div', 'bx-tabs'); listBox = el('div', 'bx-list'); pager = el('div', 'bx-pager'); addBox = el('div'); addBox.id = 'bxAdd';
    panel.append(tabs, listBox, pager, addBox);
    drop.before(panel);
    const dropHint = drop.querySelector('b'); if (dropHint) dropHint.textContent = 'Or pick a file on this box';
    drawTabs(); drawList(); drawAddCard();
    return true;
  }

  function drawTabs() {
    tabs.innerHTML = '';
    GROUPS.forEach(([label], i) => {
      const b = el('button', i === S.group ? 'sel' : '', esc(label));
      b.onclick = () => { S.group = i; S.page = 0; drawTabs(); drawList(); const f = tabs.children[i]; if (f) f.focus(); };
      tabs.appendChild(b);
    });
  }

  function drawList() {
    const list = filtered().sort((a, b) => sortKey(a).localeCompare(sortKey(b), undefined, { sensitivity: 'base' }));
    const pages = Math.max(1, Math.ceil(list.length / PAGE)); S.page = Math.min(S.page, pages - 1);
    const usb = S.songs.filter(s => s.source.startsWith('usb:')).length, up = S.songs.length - usb;
    document.getElementById('bxSub').textContent = S.songs.length
      ? `${S.songs.length} song${S.songs.length > 1 ? 's' : ''}: ${usb} on USB, ${up} added from phones. Pick one to play.`
      : 'No songs yet. Plug in a USB stick with music on it, or add songs from your phone (below).';
    listBox.innerHTML = '';
    if (!list.length && S.songs.length) listBox.appendChild(el('div', 'bx-empty', 'Nothing in this group.'));
    for (const s of list.slice(S.page * PAGE, S.page * PAGE + PAGE)) {
      const b = el('button', 'bx-song', `<b>${esc(s.title)}</b><small>${esc(s.artist || s.sourceLabel)}${s.artist ? ' · ' + esc(s.source === 'lib' ? 'phone upload' : 'USB') : ''}</small>`);
      b.onclick = () => play(s); listBox.appendChild(b);
    }
    pager.innerHTML = '';
    if (pages > 1) {
      const prev = el('button', '', '◀ Previous'), next = el('button', '', 'Next ▶');
      prev.disabled = S.page === 0; next.disabled = S.page >= pages - 1;
      prev.onclick = () => { S.page--; drawList(); (pager.querySelector('button:not([disabled])') || listBox.firstChild)?.focus(); };
      next.onclick = () => { S.page++; drawList(); const n = pager.querySelectorAll('button')[1]; (n && !n.disabled ? n : listBox.firstChild)?.focus(); };
      pager.append(prev, el('span', '', `Page ${S.page + 1} of ${pages}`), next);
    }
  }

  async function drawAddCard() {
    if (!addBox || !info) return;
    const a = info.addresses && info.addresses[0];
    const sig = JSON.stringify([a && a.url, info.hotspot]);
    if (addBox.dataset.sig === sig) return; addBox.dataset.sig = sig; addBox.innerHTML = '';
    if (!a) { addBox.appendChild(el('div', 'bx-sub', 'Connect the box to Wi-Fi or a network cable to add songs from phones.')); return; }
    if (info.hotspot && info.hotspot.ssid) {
      const st = el('div', 'bx-step');
      st.append(await qrImg(`WIFI:T:WPA;S:${wifiEsc(info.hotspot.ssid)};P:${wifiEsc(info.hotspot.password)};;`, 'QR code to join the box’s Wi-Fi'),
        el('div', '', `<b>1. Join the box’s Wi-Fi</b><span>Network <strong>${esc(info.hotspot.ssid)}</strong><br>Password <strong>${esc(info.hotspot.password)}</strong></span>`));
      addBox.appendChild(st);
    }
    const st2 = el('div', 'bx-step'), url = a.url + 'add';
    st2.append(await qrImg(url, 'QR code to add songs from a phone'),
      el('div', '', `<b>${info.hotspot ? '2. ' : ''}Add songs from your phone</b><span>Scan, or open <strong>${esc(url.replace(/^http:\/\//, ''))}</strong> on a phone on the same Wi-Fi.</span>`));
    addBox.appendChild(st2);
  }

  async function play(s) {
    if (typeof loadFile !== 'function') return;
    try { getCtx(); } catch (e) {}
    show('sAnalyze');
    const t = document.getElementById('anTitle'), bar = document.getElementById('anBar');
    if (t) t.textContent = 'Loading ' + s.title; if (bar) bar.style.width = '1%';
    try {
      const r = await fetch('/box/song/' + s.id); if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || 'HTTP ' + r.status);
      const blob = await r.blob();
      // the game uses the file name as the song title and the key for best scores: give it 'Artist - Title'
      const ext = (s.file.match(/\.[^.]+$/) || [''])[0];
      loadFile(new File([blob], (s.artist ? s.artist + ' - ' : '') + s.title + ext, { type: blob.type }));
    } catch (e) {
      show('sTitle'); const err = document.getElementById('err'); if (err) err.textContent = 'Could not load that song. ' + e.message;
      poll(true);
    }
  }

  /* ---------------- polling + toasts ---------------- */
  let toastT = 0;
  function toast(msg) {
    let t = document.getElementById('bxToast'); if (!t) { t = el('div'); t.id = 'bxToast'; document.body.appendChild(t); }
    t.textContent = msg; t.classList.add('on'); clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove('on'), 5000);
  }
  async function poll(fresh) {
    try {
      const d = await getJSON('/box/api/songs' + (fresh ? '?fresh=1' : ''));
      const sig = d.songs.map(s => s.id).join(',');
      const srcs = new Set(d.songs.map(s => s.source).filter(x => x.startsWith('usb:')));
      if (!S.first) {
        for (const x of srcs) if (!S.sources.has(x)) { const n = d.songs.filter(s => s.source === x).length; toast(`USB stick found: ${n} song${n === 1 ? '' : 's'}`); }
        for (const x of S.sources) if (!srcs.has(x)) toast('USB stick removed');
        const added = d.songs.filter(s => s.source === 'lib').length - S.songs.filter(s => s.source === 'lib').length;
        if (added > 0) toast(`${added} new song${added > 1 ? 's' : ''} added from a phone`);
      }
      S.first = false; S.sources = srcs;
      if (sig !== S.sig) {
        S.sig = sig; S.songs = d.songs;
        const hadFocus = panel && panel.contains(document.activeElement);
        drawList();
        if (hadFocus && !panel.contains(document.activeElement)) (listBox.firstChild || tabs.firstChild).focus();
      }
    } catch (e) {}
  }

  function start() {
    wrapAnalyze();
    if (!onTv && matchMedia('(pointer:coarse)').matches) {
      // a phone that opened the game from the box: offer the song page instead of the TV's library
      const row = document.querySelector('#sTitle .row');
      if (row) { const b = el('button', '', 'Add songs to the box'); b.onclick = () => { location.href = '/add'; }; row.appendChild(b); }
      refreshInfo(); return;
    }
    if (!build()) return;
    refreshInfo(); poll(true);
    setInterval(() => { if (document.getElementById('sTitle').classList.contains('on')) poll(false); }, 4000);
    setInterval(refreshInfo, 15000);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  window.RC_BOX = { refreshInfo, poll, play, state: S };
})();
