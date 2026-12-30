// E-Kitob: Cloudflare Worker. Statik fayllarni (ilova, muqova, sahifa paketlari, /api/katalog) Cloudflare o'zi beradi,
// bu kod faqat bot webhook'i, like va kitob yuborish uchun ishlaydi.
// Bog'lanishlar: ASSETS, DB (D1), BOT_TOKEN, WEBHOOK_SIR (maxfiy), BOT, GURUH. Kitoblar: ./malumot.js
import { KITOBLAR, FAYL_ID } from './malumot.js';

const KIRILL = { а:'a',б:'b',в:'v',г:'g',д:'d',е:'e',ж:'j',з:'z',и:'i',й:'y',к:'k',л:'l',м:'m',н:'n',о:'o',п:'p',р:'r',с:'s',т:'t',у:'u',ф:'f',х:'x',ц:'s',ч:'ch',ш:'sh',ъ:'',ы:'i',ь:'',э:'e',ю:'yu',я:'ya',ё:'yo',ў:'o',қ:'q',ғ:'g',ҳ:'h' };
const sodda = s => [...s.toLowerCase()].map(h => KIRILL[h] ?? h).join('')
  .replace(/['`’ʻ‘ʼ]/g, '').replace(/[^\p{L}\p{N}_\s]/gu, '').replace(/\s+/g, ' ').trim();
const IDLAR = new Map(KITOBLAR.map(k => [k.id, { ...k, q: sodda(`${k.nom} ${k.muallif} ${k.tur}`) }]));

const js = (d, status = 200) => new Response(JSON.stringify(d), {
  status, headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' }
});
const xato = (m, status) => js({ ok: false, xato: m }, status);

/* ---------- Telegram ---------- */
async function api(env, metod, p) {
  const r = await fetch(`https://api.telegram.org/bot${env.BOT_TOKEN}/${metod}`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(p)
  });
  const j = await r.json();
  if (!j.ok) throw new Error(`${metod}: ${j.error_code} ${j.description}`);
  return j.result;
}
const kod = new TextEncoder();
async function hmac(kalit, matn) {
  const k = await crypto.subtle.importKey('raw', kalit, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return new Uint8Array(await crypto.subtle.sign('HMAC', k, kod.encode(matn)));
}
function teng(a, b) {                            // vaqti uzunlikdan boshqa narsani oshkor qilmaydi
  if (a.length !== b.length) return false;
  let f = 0;
  for (let i = 0; i < a.length; i++) f |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return f === 0;
}
/** Web App yuborgan initData imzosini tekshiradi; to'g'ri bo'lsa user id qaytaradi. */
export async function foydalanuvchi(env, init) {
  try {
    const d = new URLSearchParams(init), imzo = d.get('hash');
    if (!imzo) return null;
    d.delete('hash');
    const satr = [...d].map(([k, v]) => `${k}=${v}`).sort().join('\n');
    const h = await hmac(await hmac(kod.encode('WebAppData'), env.BOT_TOKEN), satr);
    if (!teng([...h].map(b => b.toString(16).padStart(2, '0')).join(''), imzo)) return null;
    if (!(Date.now() / 1000 - Number(d.get('auth_date')) < 2 * 86400)) return null;
    const id = JSON.parse(d.get('user')).id;
    return Number.isSafeInteger(id) ? id : null;
  } catch { return null; }
}

const izoh = (env, k) => `📘 ${k.nom}` + (k.muallif ? `\n✍️ ${k.muallif}` : '') + `\n📄 ${k.bet} bet`;
async function kitobYubor(env, chat, k) {
  const f = FAYL_ID[k.id], matn = `${izoh(env, k)}\n\n@${env.BOT}`;
  if (f) return api(env, 'sendDocument', { chat_id: chat, document: f, caption: matn });
  return api(env, 'sendMessage', { chat_id: chat, text: `${matn}\n\nFaylni guruhdan yuklab oling:`,
    reply_markup: { inline_keyboard: [[{ text: '⬇️ Faylni ochish', url: `${env.GURUH}/${k.id}` }]] } });
}
async function xavfsizYubor(env, chat, k) {
  try { await kitobYubor(env, chat, k); } catch (e) {
    console.log('Yuborilmadi', k.id, e.message);
    await api(env, 'sendMessage', { chat_id: chat, text: 'Kitobni yuborib bo‘lmadi. Birozdan keyin qayta urinib ko‘ring.' }).catch(() => {});
  }
}
export function qidir(matn, n = 8) {
  const s = sodda(matn).split(' ').filter(Boolean);
  if (!s.length) return [];
  return [...IDLAR.values()].filter(k => s.every(x => k.q.includes(x)))
    .sort((a, b) => !a.q.startsWith(s[0]) - !b.q.startsWith(s[0]) || a.nom.length - b.nom.length).slice(0, n);
}
async function xabar(env, asos, m) {
  if (m.chat.type !== 'private' || typeof m.text !== 'string') return;
  const chat = m.chat.id, matn = m.text.trim(), ilova = [[{ text: '📚 Kutubxonani ochish', web_app: { url: asos } }]];
  const yoz = (text, tugma = ilova) => api(env, 'sendMessage', { chat_id: chat, text, reply_markup: { inline_keyboard: tugma } });
  const k = IDLAR.get(Number(/^\/start kitob_(\d{1,9})$/.exec(matn)?.[1]));
  if (k) return yoz(izoh(env, k), [[{ text: '⬇️ Yuklab olish', callback_data: `k:${k.id}` }], ...ilova]);
  if (matn.startsWith('/')) {
    return yoz(`Assalomu alaykum! Bu Andijon shahar 6-son texnikumining elektron kutubxonasi: ${IDLAR.size} ta kitob va darslik.\n\n`
      + '📖 Pastdagi tugma bilan kutubxonani oching: kitob qidiring, shu yerda o‘qing yoki yuklab oling.\n\n'
      + '🔎 Yoki kitob nomini shu yerga yozing, masalan: Navoiy');
  }
  const r = qidir(matn.slice(0, 100));
  if (!r.length) return yoz('Bunday kitob topilmadi. Nomini qisqaroq yozib ko‘ring yoki kutubxonani oching.');
  return yoz(`🔎 Topildi: ${r.length} ta. Olish uchun kitobni bosing:`,
    [...r.map(b => [{ text: b.nom + (b.muallif ? ` — ${b.muallif}` : ''), callback_data: `k:${b.id}` }]), ...ilova]);
}
async function yangilik(env, asos, u) {
  try {
    if (u.message) await xabar(env, asos, u.message);
    else if (u.callback_query) {
      const c = u.callback_query, k = IDLAR.get(Number(/^k:(\d{1,9})$/.exec(c.data || '')?.[1]));
      await api(env, 'answerCallbackQuery', { callback_query_id: c.id, text: k ? 'Yuborilmoqda…' : 'Kitob topilmadi' }).catch(() => {});
      if (k) await xavfsizYubor(env, c.from.id, k);
    }
  } catch (e) { console.log('Bot xatosi', e.message); }
}

/* ---------- like (D1) ---------- */
async function likeQoy(env, kitob, odam, yoqdi) {
  const r = await env.DB.batch([
    env.DB.prepare(yoqdi ? 'INSERT OR IGNORE INTO likelar (odam, kitob) VALUES (?1, ?2)' : 'DELETE FROM likelar WHERE odam = ?1 AND kitob = ?2').bind(odam, kitob),
    env.DB.prepare('INSERT INTO sonlar (kitob, soni) VALUES (?1, (SELECT COUNT(*) FROM likelar WHERE kitob = ?1)) '
      + 'ON CONFLICT (kitob) DO UPDATE SET soni = excluded.soni RETURNING soni').bind(kitob)
  ]);
  return r[1].results[0].soni;
}
async function likelar(env, odam) {
  const s = [env.DB.prepare('SELECT kitob, soni FROM sonlar WHERE soni > 0')];
  if (odam) s.push(env.DB.prepare('SELECT kitob FROM likelar WHERE odam = ?1').bind(odam));
  const r = await env.DB.batch(s);
  return { soni: Object.fromEntries(r[0].results.map(x => [x.kitob, x.soni])), men: odam ? r[1].results.map(x => x.kitob) : [] };
}

/* ---------- yo'llar ---------- */
const oxirgi = new Map();
export default {
  async fetch(req, env, ctx) {
    const u = new URL(req.url), y = u.pathname;
    try {
      if (req.method === 'GET' || req.method === 'HEAD') {
        if (y === '/api/holat') return js({ ok: true, kitob: IDLAR.size });
        const f = /^\/f\/(\d{1,9})$/.exec(y);
        if (f && IDLAR.has(+f[1])) return Response.redirect(`https://t.me/${env.BOT}?start=kitob_${f[1]}`, 302);
        return xato('Topilmadi', 404);
      }
      if (req.method !== 'POST') return xato('Topilmadi', 404);
      if (y === '/tg') {
        if (!teng(req.headers.get('X-Telegram-Bot-Api-Secret-Token') || '', env.WEBHOOK_SIR)) return xato('Ruxsat yo‘q', 403);
        ctx.waitUntil(yangilik(env, u.origin, await req.json()));
        return js({ ok: true });
      }
      if (!['/api/yubor', '/api/like', '/api/likelar'].includes(y)) return xato('Topilmadi', 404);
      const tana = await req.text();
      if (tana.length > 10000) return xato('Noto‘g‘ri so‘rov', 400);
      let d;
      try { d = JSON.parse(tana); } catch { return xato('Noto‘g‘ri so‘rov', 400); }
      const odam = await foydalanuvchi(env, String(d?.init ?? ''));
      if (y === '/api/likelar') return js({ ok: true, ...await likelar(env, odam) });
      if (!odam) return xato('Ilovani Telegram bot ichidan oching', 403);
      const k = IDLAR.get(d.id);
      if (!k) return xato('Kitob topilmadi', 404);
      if (y === '/api/like') return js({ ok: true, yoqdi: d.yoqdi === true, soni: await likeQoy(env, k.id, odam, d.yoqdi === true) });
      if (Date.now() - (oxirgi.get(odam) || 0) < 2000) return xato('Biroz kuting va qayta bosing', 429);
      if (oxirgi.size > 5000) oxirgi.clear();
      oxirgi.set(odam, Date.now());
      ctx.waitUntil(xavfsizYubor(env, odam, k));
      return js({ ok: true });
    } catch (e) {
      console.log('Xato', y, e.message);
      return xato('Serverda xato. Birozdan keyin qayta urinib ko‘ring.', 500);
    }
  }
};
