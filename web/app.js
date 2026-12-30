'use strict';
const $ = id => document.getElementById(id);
const tg = window.Telegram && Telegram.WebApp;
const ichida = !!(tg && tg.initData);          // Telegram ichida ochilganmi
const bor = v => ichida && tg.isVersionAtLeast(v);

/* ---------- xotira (shu qurilmada) ---------- */
const xotira = {
  ol(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  yoz(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* xotira yopiq */ } }
};
let saqlangan = new Set(xotira.ol('saqlangan', []));
let oqilgan = xotira.ol('oqilgan', {});        // id -> {bet, vaqt}

/* ---------- holat ---------- */
const BOLIM = { hammasi: 'Hammasi', maktab: 'Maktab', kasbiy: 'Kasbiy', darslik: 'Darsliklar', badiiy: 'Badiiy', saqlangan: 'Saqlangan' };
let malumot = { kitoblar: [] }, bolim = 'hammasi', tur = '', tanlangan = null;

const KIRILL = { а:'a',б:'b',в:'v',г:'g',д:'d',е:'e',ж:'j',з:'z',и:'i',й:'y',к:'k',л:'l',м:'m',н:'n',о:'o',п:'p',р:'r',с:'s',т:'t',у:'u',ф:'f',х:'x',ц:'s',ч:'ch',ш:'sh',ъ:'',ы:'i',ь:'',э:'e',ю:'yu',я:'ya',ё:'yo',ў:'o',қ:'q',ғ:'g',ҳ:'h' };
const sodda = s => [...s.toLowerCase()].map(h => KIRILL[h] ?? h).join('').replace(/['`’ʻ‘ʼ]/g, '').replace(/[^\p{L}\p{N}\s]/gu, '').trim();

function el(teg, sinf, matn) {
  const e = document.createElement(teg);
  if (sinf) e.className = sinf;
  if (matn != null) e.textContent = matn;
  return e;
}
function rasm(k) {
  const i = el('img');
  i.loading = 'lazy'; i.decoding = 'async'; i.alt = ''; i.src = `/m/${k.id}`;
  return i;
}
let xabarVaqt;
function xabar(m) {
  $('xabar').textContent = m; $('xabar').classList.add('bor');
  clearTimeout(xabarVaqt); xabarVaqt = setTimeout(() => $('xabar').classList.remove('bor'), 3200);
}
const tebran = () => bor('6.1') && tg.HapticFeedback.impactOccurred('light');

/* ---------- like ---------- */
let likeSoni = {}, likeMen = new Set();         // id -> soni; men bosganlar
const likeBand = new Set();
function yurakChiz(b, id) {
  const bosilgan = likeMen.has(id), n = likeSoni[id] || 0;
  b.dataset.like = id;
  b.setAttribute('aria-pressed', bosilgan);
  b.setAttribute('aria-label', `Yoqdi, ${n} ta`);
  if (!b.firstChild) {
    b.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20.5 4.6 13a4.9 4.9 0 0 1 7-6.9l.4.4.4-.4a4.9 4.9 0 0 1 7 6.9z"/></svg><span></span>';
  }
  b.lastChild.textContent = n || '';
}
const yuraklar = id => document.querySelectorAll(id ? `[data-like="${id}"]` : '[data-like]').forEach(b => yurakChiz(b, +b.dataset.like));
function likeQoy(id, bor_) {
  if (bor_ === likeMen.has(id)) return;
  bor_ ? likeMen.add(id) : likeMen.delete(id);
  likeSoni[id] = Math.max(0, (likeSoni[id] || 0) + (bor_ ? 1 : -1));
}
const sorov = (yol, tana) => fetch(yol, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(tana) }).then(r => r.json());
async function likeBos(id) {
  if (!ichida) { xabar('Like bosish uchun kutubxonani Telegram botdan oching.'); return; }
  if (likeBand.has(id)) return;
  const yangi = !likeMen.has(id);
  likeBand.add(id); likeQoy(id, yangi); yuraklar(id); tebran();
  try {
    const j = await sorov('/api/like', { id, yoqdi: yangi, init: tg.initData });
    if (!j.ok) throw j.xato;
    likeSoni[id] = j.soni;
  } catch (e) {
    likeQoy(id, !yangi);
    xabar(typeof e === 'string' ? e : 'Like saqlanmadi. Internetni tekshirib, qayta bosing.');
  }
  likeBand.delete(id); yuraklar(id);
}
async function likelarOl() {
  try {
    const j = await sorov('/api/likelar', { init: ichida ? tg.initData : '' });
    if (j.ok) { likeSoni = j.soni; likeMen = new Set(j.men); yuraklar(); }
  } catch { /* likelar ko'rinmasa ham kutubxona ishlayveradi */ }
}

/* ---------- javon ---------- */
function bolimlarChiz() {
  $('bolimlar').replaceChildren(...Object.entries(BOLIM).map(([k, nom]) => {
    const b = el('button', '', nom);
    b.setAttribute('aria-pressed', k === bolim);
    b.onclick = () => { bolim = k; tur = ''; bolimlarChiz(); javonChiz(); };
    return b;
  }));
}
function javonChiz() {
  const q = sodda($('q').value).split(/\s+/).filter(Boolean);
  let r = malumot.kitoblar;
  if (bolim === 'saqlangan') r = r.filter(k => saqlangan.has(k.id));
  else if (bolim !== 'hammasi') r = r.filter(k => k.bolim === bolim);

  const turlar = bolim === 'hammasi' || bolim === 'saqlangan' ? [] : [...new Set(r.map(k => k.tur))].sort();
  $('turlar').replaceChildren(...(turlar.length > 1 ? ['', ...turlar] : []).map(t => {
    const b = el('button', '', t || 'Barchasi');
    b.setAttribute('aria-pressed', t === tur);
    b.onclick = () => { tur = t; javonChiz(); };
    return b;
  }));
  if (tur) r = r.filter(k => k.tur === tur);
  if (q.length) r = r.filter(k => q.every(s => k.q.includes(s)));

  $('javon').replaceChildren(...r.map(k => {
    const q_ = el('div', 'kitob'), b = el('button', 'kitob-och'), m = el('span', 'muqova'), y = el('button', 'yurak');
    m.append(rasm(k));
    b.append(m, el('b', '', k.nom), el('small', '', k.muallif || k.tur));
    b.onclick = () => varaqOch(k);
    yurakChiz(y, k.id);
    y.onclick = () => likeBos(k.id);
    q_.append(b, y);
    return q_;
  }));
  const h = $('bosh_holat');
  h.hidden = r.length > 0;
  if (!r.length) h.textContent = bolim === 'saqlangan' && !q.length
    ? 'Hali kitob saqlanmagan. Kitobni oching va “Saqlash” tugmasini bosing.'
    : 'Bunday kitob topilmadi. Nomini qisqaroq yozing yoki boshqa bo‘limni tanlang.';
  davomChiz(q.length > 0 || bolim !== 'hammasi');
}
function davomChiz(yashir) {
  const r = Object.entries(oqilgan).sort((a, b) => b[1].vaqt - a[1].vaqt)
    .map(([id, o]) => [malumot.kitoblar.find(k => k.id === +id), o]).filter(x => x[0]).slice(0, 8);
  $('davom').hidden = yashir || !r.length;
  $('davomRoyxat').replaceChildren(...r.map(([k, o]) => {
    const b = el('button', 'davom-k'), d = el('div'), s = el('div'), c = el('i');
    c.style.setProperty('--foiz', Math.round(o.bet / k.bet * 100) + '%');
    s.style.display = 'block';
    s.append(el('small', '', `${o.bet} / ${k.bet} bet`), c);
    d.append(el('b', '', k.nom), s);
    b.append(rasm(k), d);
    b.onclick = () => oqi(k);
    return b;
  }));
}

/* ---------- kitob varaqasi ---------- */
const hajm = b => b > 1048576 ? (b / 1048576).toFixed(1).replace('.', ',') + ' MB' : Math.round(b / 1024) + ' KB';
function varaqOch(k) {
  tanlangan = k; tebran();
  $('vRasm').src = `/m/${k.id}`;
  $('vTur').textContent = k.tur;
  $('vNom').textContent = k.nom;
  $('vMuallif').textContent = k.muallif;
  $('vMuallif').hidden = !k.muallif;
  $('vMalumot').textContent = `${k.bet} bet, PDF ${hajm(k.hajm)}`;
  const o = oqilgan[k.id];
  $('vOqi').textContent = o && o.bet > 1 ? `Davom etish, ${o.bet}-bet` : 'O‘qish';
  $('vSaqla').textContent = saqlangan.has(k.id) ? 'Saqlangan ✓' : 'Saqlash';
  yurakChiz($('vLike'), k.id);
  $('parda').hidden = $('varaq').hidden = false;
  document.body.classList.add('qulf');
  $('vOqi').focus({ preventScroll: true });
  orqaTugma();
}
function varaqYop() {
  $('parda').hidden = $('varaq').hidden = true;
  document.body.classList.remove('qulf');
  orqaTugma();
}
$('parda').onclick = $('vYop').onclick = varaqYop;
$('vOqi').onclick = () => { varaqYop(); oqi(tanlangan); };
$('vLike').onclick = () => likeBos(tanlangan.id);
$('vSaqla').onclick = () => {
  const id = tanlangan.id;
  saqlangan.has(id) ? saqlangan.delete(id) : saqlangan.add(id);
  xotira.yoz('saqlangan', [...saqlangan]);
  $('vSaqla').textContent = saqlangan.has(id) ? 'Saqlangan ✓' : 'Saqlash';
  if (bolim === 'saqlangan') javonChiz();
};
$('vUlash').onclick = () => {
  const havola = `https://t.me/${malumot.bot}?start=kitob_${tanlangan.id}`;
  const u = `https://t.me/share/url?url=${encodeURIComponent(havola)}&text=${encodeURIComponent(tanlangan.nom)}`;
  ichida ? tg.openTelegramLink(u) : window.open(u, '_blank', 'noopener');
};
$('vYukla').onclick = async () => {
  const k = tanlangan, b = $('vYukla');
  if (!ichida) { location.href = `/f/${k.id}`; return; }
  b.disabled = true;
  try {
    const j = await sorov('/api/yubor', { id: k.id, init: tg.initData });
    xabar(j.ok ? 'Kitob bot chatiga yuborilmoqda. Uni o‘sha yerdan saqlab oling.' : j.xato);
    if (j.ok && bor('6.1')) tg.HapticFeedback.notificationOccurred('success');
  } catch { xabar('Internet aloqasi yo‘q. Qayta urinib ko‘ring.'); }
  b.disabled = false;
};

/* ---------- o'qish ---------- */
let kitob = null, kuzatuv = null, zum = 1, joriy = 1;
/* Bepul hostda sahifalar paketlab turadi: [soni][hajmlar][webp...] (uint32, little-endian). Kompyuterda har sahifa alohida. */
const paketlar = new Map();
function betManzil(k, n) {
  const P = malumot.paket;
  if (!P) return Promise.resolve(`/p/${k.id}/${n}`);
  const pn = Math.floor((n - 1) / P), yol = `/b/${k.id}/${pn}.bin`;
  if (!paketlar.has(yol)) {
    const v = fetch(yol).then(r => { if (!r.ok) throw 0; return r.arrayBuffer(); }).then(a => {
      const d = new DataView(a), soni = d.getUint32(0, true);
      let o = 4 + soni * 4;
      return Array.from({ length: soni }, (_, i) => {
        const h = d.getUint32(4 + i * 4, true);
        o += h;
        return URL.createObjectURL(new Blob([new Uint8Array(a, o - h, h)], { type: 'image/webp' }));
      });
    });
    v.catch(() => paketlar.delete(yol));
    paketlar.set(yol, v);
  }
  return paketlar.get(yol).then(r => r[(n - 1) % P]);
}
function paketTozala() {
  paketlar.forEach(v => v.then(r => r.forEach(u => URL.revokeObjectURL(u)), () => {}));
  paketlar.clear();
}
function betYukla(d) {
  if (d.firstChild) return;
  const i = new Image();
  i.alt = `${d.dataset.n}-bet`;
  d.classList.remove('xato');
  i.onload = () => d.classList.add('tayyor');
  i.onerror = () => { i.remove(); d.classList.add('xato'); };
  d.append(i);
  betManzil(kitob, +d.dataset.n).then(u => { i.src = u; }, i.onerror);
}
function oqi(k) {
  kitob = k; zum = 1; joriy = Math.min(oqilgan[k.id]?.bet || 1, k.bet);
  const quti = $('betlar');
  $('oNom').textContent = k.nom;
  $('oSurgich').max = k.bet;
  quti.style.setProperty('--zum', 1);
  const m = new Image();
  m.onload = () => quti.style.setProperty('--nisbat', m.naturalWidth / m.naturalHeight);
  m.src = `/m/${k.id}`;
  quti.replaceChildren(...Array.from({ length: k.bet }, (_, i) => {
    const d = el('div', 'bet'); d.dataset.n = i + 1;
    d.onclick = () => d.classList.contains('xato') && betYukla(d);
    return d;
  }));
  $('oquvchi').hidden = false;
  document.body.classList.add('qulf');
  quti.children[joriy - 1].scrollIntoView();
  kuzatuv = new IntersectionObserver(es => es.forEach(e => e.isIntersecting && betYukla(e.target)), { root: quti, rootMargin: '120% 0px' });
  [...quti.children].forEach(d => kuzatuv.observe(d));
  betKorsat(joriy);
  quti.focus({ preventScroll: true });
  if (bor('7.7')) tg.disableVerticalSwipes();
  orqaTugma();
}
function betKorsat(n) {
  joriy = n;
  $('oSurgich').value = n;
  $('oBet').textContent = `${n} / ${kitob.bet}`;
  oqilgan[kitob.id] = { bet: n, vaqt: Date.now() };
}
let kadr = 0;
$('betlar').onscroll = () => {
  if (kadr || !kitob) return;
  kadr = requestAnimationFrame(() => {
    kadr = 0;
    if (!kitob) return;
    const c = $('betlar').children, y = $('betlar').scrollTop + $('betlar').clientHeight * .4, bosh = $('betlar').offsetTop;
    let a = 0, b = c.length - 1;
    while (a < b) { const o = (a + b + 1) >> 1; c[o].offsetTop - bosh <= y ? a = o : b = o - 1; }
    if (a + 1 !== joriy) betKorsat(a + 1);
  });
};
$('oSurgich').oninput = e => { $('oBet').textContent = `${e.target.value} / ${kitob.bet}`; };
$('oSurgich').onchange = e => { const n = +e.target.value; $('betlar').children[n - 1].scrollIntoView(); betKorsat(n); };
function zumla(z) {
  zum = Math.min(3, Math.max(1, z));
  const n = joriy;
  $('betlar').style.setProperty('--zum', zum);
  $('betlar').children[n - 1].scrollIntoView();
}
$('oKatta').onclick = () => zumla(zum + .5);
$('oKichik').onclick = () => zumla(zum - .5);
function oquvchiYop() {
  kuzatuv.disconnect();
  xotira.yoz('oqilgan', oqilgan);
  kitob = null;
  $('oquvchi').hidden = true;
  $('betlar').replaceChildren(); paketTozala();
  document.body.classList.remove('qulf');
  if (bor('7.7')) tg.enableVerticalSwipes();
  javonChiz(); orqaTugma();
}
$('oYop').onclick = oquvchiYop;
document.addEventListener('visibilitychange', () => document.hidden && xotira.yoz('oqilgan', oqilgan));
addEventListener('pagehide', () => xotira.yoz('oqilgan', oqilgan));

/* ---------- Telegram ---------- */
const orqaga = () => !$('oquvchi').hidden ? oquvchiYop() : !$('varaq').hidden && varaqYop();
function orqaTugma() {
  if (!bor('6.1')) return;
  $('oquvchi').hidden && $('varaq').hidden ? tg.BackButton.hide() : tg.BackButton.show();
}
addEventListener('keydown', e => e.key === 'Escape' && orqaga());
function rang() {
  const tun = ichida ? tg.colorScheme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
  document.documentElement.dataset.rang = tun ? 'tun' : 'kun';
  if (bor('6.1')) {
    const c = getComputedStyle(document.documentElement);
    tg.setHeaderColor(c.getPropertyValue('--bosh').trim());
    tg.setBackgroundColor(c.getPropertyValue('--fon').trim());
  }
}
rang();
if (ichida) {
  tg.ready(); tg.expand();
  tg.onEvent('themeChanged', rang);
  if (bor('6.1')) tg.BackButton.onClick(orqaga);
}

/* ---------- qor ---------- */
(() => {
  const c = $('qor'), x = c.getContext('2d'), tinch = matchMedia('(prefers-reduced-motion: reduce)');
  let E, B, donalar = [], oldin = 0, kadr = 0;
  function shakl(r, rangi) {                    // olti qirrali qor parchasi, bir marta chiziladi
    const s = document.createElement('canvas'), z = devicePixelRatio || 1;
    s.width = s.height = Math.ceil(r * 2.4 * z);
    const g = s.getContext('2d');
    g.scale(z, z); g.translate(r * 1.2, r * 1.2);
    g.strokeStyle = rangi; g.lineCap = 'round'; g.lineWidth = Math.max(1, r / 7);
    for (let i = 0; i < 6; i++) {
      g.beginPath(); g.moveTo(0, 0); g.lineTo(0, -r);
      for (const t of r > 5 ? [.45, .72] : [.6]) {
        g.moveTo(0, -r * t); g.lineTo(r * .24, -r * (t + .22));
        g.moveTo(0, -r * t); g.lineTo(-r * .24, -r * (t + .22));
      }
      g.stroke(); g.rotate(Math.PI / 3);
    }
    return s;
  }
  let shakllar;
  function olcham() {
    const z = devicePixelRatio || 1;
    E = innerWidth; B = innerHeight;
    c.width = E * z; c.height = B * z; x.setTransform(z, 0, 0, z, 0, 0);
    const r = getComputedStyle(document.documentElement).getPropertyValue('--qor').trim();
    shakllar = [3.5, 5.5, 8, 11].map(o => ({ o, tepa: shakl(o, '#dbe8f6'), past: shakl(o, r) }));
    const n = Math.min(64, Math.round(E * B / 8500));
    donalar = Array.from({ length: n }, () => {
      const t = Math.min(3, Math.floor(Math.random() ** 1.6 * 4));
      return { t, x: Math.random() * E, y: Math.random() * B, v: 14 + t * 8 + Math.random() * 10, f: Math.random() * 6.28, a: Math.random() * 6.28, w: (Math.random() - .5) * .7, k: .5 + Math.random() * .45 };
    });
    chiz();
  }
  function chiz() {
    x.clearRect(0, 0, E, B);
    const chegara = document.querySelector('header').getBoundingClientRect().bottom;
    for (const d of donalar) {
      const s = shakllar[d.t], h = s.o * 2.4;
      x.save(); x.globalAlpha = d.k; x.translate(d.x + Math.sin(d.f) * 12, d.y); x.rotate(d.a);
      x.drawImage(d.y < chegara ? s.tepa : s.past, -h / 2, -h / 2, h, h); x.restore();
    }
  }
  function yur(v) {
    kadr = requestAnimationFrame(yur);
    if (v - oldin < 30) return;                 // ~30 kadr: telefon batareyasini tejaydi
    const s = Math.min(.1, (v - oldin) / 1000); oldin = v;
    if (!$('oquvchi').hidden) return;
    for (const d of donalar) {
      d.y += d.v * s; d.f += s * .8; d.a += d.w * s;
      if (d.y > B + 16) { d.y = -16; d.x = Math.random() * E; }
    }
    chiz();
  }
  function holat() {
    cancelAnimationFrame(kadr);
    if (!document.hidden && !tinch.matches) kadr = requestAnimationFrame(yur);
  }
  let eni = 0, boyi = 0;
  addEventListener('resize', () => { if (innerWidth !== eni || Math.abs(innerHeight - boyi) > 120) { eni = innerWidth; boyi = innerHeight; olcham(); } });
  document.addEventListener('visibilitychange', holat); tinch.addEventListener('change', holat);
  new MutationObserver(olcham).observe(document.documentElement, { attributeFilter: ['data-rang'] });
  eni = innerWidth; boyi = innerHeight; olcham(); holat();
})();

/* ---------- boshlash ---------- */
let qVaqt;
$('q').oninput = () => { clearTimeout(qVaqt); qVaqt = setTimeout(javonChiz, 120); };
async function boshla() {
  $('bosh_holat').hidden = true;
  try {
    const r = await fetch('/api/katalog');
    if (!r.ok) throw 0;
    malumot = await r.json();
    const tartib = Object.keys(BOLIM);          // maktab, kasbiy, darslik, badiiy
    malumot.kitoblar.sort((a, b) => tartib.indexOf(a.bolim) - tartib.indexOf(b.bolim) || a.tur.localeCompare(b.tur) || a.nom.localeCompare(b.nom));
    malumot.kitoblar.forEach(k => { k.q = sodda(`${k.nom} ${k.muallif} ${k.tur}`); });
    $('soni').textContent = `${malumot.kitoblar.length} ta kitob`;
    bolimlarChiz(); javonChiz(); likelarOl();
  } catch {
    $('soni').textContent = '';
    const b = el('button', '', 'Qayta urinish'); b.onclick = boshla;
    $('bosh_holat').replaceChildren('Kutubxona ochilmadi. Internetni tekshiring.', b);
    $('bosh_holat').hidden = false;
  }
}
boshla();
