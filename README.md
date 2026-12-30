# E-Kitob: Telegram kutubxona boti

Texnikum o'quvchilari uchun elektron kutubxona. Kitob Telegram ichida ochiladi, qidiriladi va o'qiladi.

**Bot:** [@ekitob_darslik_bot](https://t.me/ekitob_darslik_bot)

## Imkoniyatlar

- Web App: kitoblarni varaqlab o'qish, bo'lim va qidiruv
- Botga kitob nomini yozib topish, lotin va kirillcha yozuvni tushunadi
- Kitobni PDF qilib olish, yoqtirganlarni belgilash
- Ikki xil ishlash: kompyuterdagi Python server yoki Cloudflare Workers

## Tuzilishi

| Joyi | Vazifasi |
|---|---|
| `server.py` | Web server, bot va tunnel |
| `web/` | Web App ko'rinishi |
| `cloudflare/worker.js` | Bot va API, Cloudflare Workers + D1 |
| `cloudflare/joyla.py` | Wrangler'siz joylash skripti |
| `vositalar/` | Guruhdan kitob va muqovalarni yig'ish |

## Xavfsizlik

Web App so'rovlari Telegram imzosi (HMAC) bilan, webhook maxfiy sarlavha bilan tekshiriladi.
Kalitlar kodda yo'q, ular `.env` dan o'qiladi (nomlari `.env.example` da). Kitob fayllari repoga kiritilmagan.

## Texnologiya

Python, Telethon, PyMuPDF, JavaScript, Cloudflare Workers, D1.

## Mualliflik

© 2026 Nazirjon Madaminov. Kod ko'rish uchun ochiq, lekin ruxsatsiz nusxalash va ishlatish mumkin emas: [LICENSE](LICENSE).
