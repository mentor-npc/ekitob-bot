# -*- coding: utf-8 -*-
"""E-Kitobni Cloudflare Workers'ga (bepul tarif) joylaydi. Node va wrangler kerak emas.

    D:\\python\\python.exe cloudflare\\joyla.py          fayllarni yuklaydi, Worker'ni yoqadi (bot hali kompyuterda qoladi)
    D:\\python\\python.exe cloudflare\\joyla.py --yoq    botni Cloudflare'ga o'tkazadi (kompyuterdagi server to'xtatilgan bo'lsin)
    D:\\python\\python.exe cloudflare\\joyla.py --qayt   botni kompyuterga qaytaradi (keyin server.py ni yoqing)

.env da CF_API_TOKEN bo'lishi kerak. Ruxsatlari: Workers Scripts - Edit, D1 - Edit, Account Settings - Read.
Oldin tayyorla.py yurgizilgan bo'lsin. Uzilib qolsa qayta yurgizing: yuklangan fayllar qayta yuborilmaydi.
"""
import base64
import hashlib
import json
import os
import secrets
import socket
import sqlite3
import sys
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

sys.stdout.reconfigure(encoding="utf-8")
SHU = os.path.dirname(os.path.abspath(__file__))
ASOS, FAYLLAR = os.path.dirname(SHU), os.path.join(SHU, "fayllar")
CF = os.environ.get("CF_ASOS", "https://api.cloudflare.com/client/v4")
TG = "https://api.telegram.org"
NOM, BAZA, GURUH = "ekitob", "ekitob", "https://t.me/texnikum6_darsliklar"
BOSQICH = 200 * 2**20   # yuklash tokeni 1 soat yashaydi: har bosqichda shuncha yangi fayl qo'shiladi
TURLAR = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
          ".webp": "image/webp", ".bin": "application/octet-stream"}
BOSHLIQLAR = """/m/*
  Cache-Control: public, max-age=604800
/b/*
  Cache-Control: public, max-age=604800
/*
  X-Content-Type-Options: nosniff
"""
SXEMA = """CREATE TABLE IF NOT EXISTS likelar (odam INTEGER NOT NULL, kitob INTEGER NOT NULL, PRIMARY KEY (odam, kitob)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS likelar_kitob ON likelar (kitob);
CREATE TABLE IF NOT EXISTS sonlar (kitob INTEGER PRIMARY KEY, soni INTEGER NOT NULL);"""


def env_oqi():
    s = {}
    with open(os.path.join(ASOS, ".env"), encoding="utf-8-sig") as f:
        for q in f:
            if "=" in q and not q.lstrip().startswith("#"):
                k, v = q.strip().split("=", 1)
                s[k.strip()] = v.strip()
    return s


ENV = env_oqi()


def env_qosh(k, v):
    with open(os.path.join(ASOS, ".env"), "rb") as f:
        oxir = f.read()[-1:]
    with open(os.path.join(ASOS, ".env"), "a", encoding="utf-8") as f:
        f.write(("" if oxir in (b"", b"\n") else "\n") + f"{k}={v}\n")
    ENV[k] = v


def sorov(url, metod="GET", tana=None, tur="application/json", token=None, urinish=4):
    if tana is not None and not isinstance(tana, bytes):
        tana = json.dumps(tana).encode()
    bosh = {"Authorization": f"Bearer {token or ENV['CF_API_TOKEN']}"} if url.startswith(CF) else {}
    if tana is not None:
        bosh["Content-Type"] = tur
    for i in range(urinish):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, tana, bosh, method=metod), timeout=300) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            matn = e.read().decode("utf-8", "replace")[:600]
            if e.code not in (429, 500, 502, 503, 504) or i == urinish - 1:
                raise SystemExit(f"XATO {metod} {url.split('/bot')[0]}: {e.code} {matn}") from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if i == urinish - 1:
                raise SystemExit(f"Internet xatosi: {e}") from None
        time.sleep(min(60, 3 * 2**i))


def cf(yol, *a, **k):
    return sorov(CF + yol, *a, **k)["result"]


def tg(metod, **p):
    return sorov(f"{TG}/bot{ENV['BOT_TOKEN']}/{metod}", "POST", p)["result"]


def shakl(qismlar):
    """[(nom, fayl_nomi, tur, bytes)] -> multipart/form-data"""
    ch = uuid.uuid4().hex
    t = b"".join(f'--{ch}\r\nContent-Disposition: form-data; name="{n}"'.encode() + (f'; filename="{f}"'.encode() if f else b"")
                 + f"\r\nContent-Type: {tur}\r\n\r\n".encode() + b + b"\r\n" for n, f, tur, b in qismlar)
    return t + f"--{ch}--\r\n".encode(), f"multipart/form-data; boundary={ch}"


def tur_top(yol):
    if yol.startswith("/m/"):
        return "image/webp"
    if yol == "/api/katalog":
        return "application/json; charset=utf-8"
    return TURLAR[os.path.splitext(yol)[1]]


def fayllar():
    """/yol -> (hash, hajm, diskdagi yo'l). Kitob paketlari oxirida turadi."""
    r = {}
    for d, _, ff in os.walk(FAYLLAR):
        for f in ff:
            if f.endswith(".q"):
                continue
            y = os.path.join(d, f)
            yol = "/" + os.path.relpath(y, FAYLLAR).replace("\\", "/")
            with open(y, "rb") as h:
                b = h.read()
            r[yol] = (hashlib.sha256(b + tur_top(yol).encode()).hexdigest()[:32], len(b), y)
    return dict(sorted(r.items(), key=lambda x: (x[0].startswith("/b/"), x[0])))


def bosqichlar(hammasi):
    """Har bosqich oldingilarini ham o'z ichiga oladi: manifest to'liq bo'lishi shart."""
    joriy, hajm = {}, 0
    for y, v in hammasi.items():
        joriy[y] = v
        hajm += v[1]
        if hajm >= BOSQICH:
            yield dict(joriy)
            hajm = 0
    yield joriy


def yukla(acc, manifest):
    """Yangi fayllarni yuboradi, yakuniy (completion) tokenni qaytaradi."""
    s = cf(f"/accounts/{acc}/workers/scripts/{NOM}/assets-upload-session", "POST",
           {"manifest": {y: {"hash": h, "size": n} for y, (h, n, _) in manifest.items()}})
    if not s.get("buckets"):
        return s["jwt"]
    hashlar = {h: (tur_top(y), d) for y, (h, _, d) in manifest.items()}

    def bitta(b):
        q = []
        for h in b:
            tur, d = hashlar[h]
            with open(d, "rb") as f:
                q.append((h, h, tur, base64.b64encode(f.read())))
        t, tur = shakl(q)
        r = sorov(f"{CF}/accounts/{acc}/workers/assets/upload?base64=true", "POST", t, tur, token=s["jwt"], urinish=12)
        return (r.get("result") or {}).get("jwt")

    yakun, n, boshi = None, 0, time.time()
    with ThreadPoolExecutor(2) as ex:
        for j in ex.map(bitta, s["buckets"]):
            yakun, n = j or yakun, n + 1
            if n % 10 == 0 or n == len(s["buckets"]):
                print(f"   {n}/{len(s['buckets'])} to'plam, {time.time() - boshi:.0f} s", flush=True)
    if not yakun:
        raise SystemExit("Yakuniy token kelmadi, qayta yurgizing")
    return yakun


def malumot_js():
    with open(os.path.join(ASOS, "katalog.json"), encoding="utf-8") as f:
        k = [{a: x[a] for a in ("id", "nom", "muallif", "tur", "bet")} for x in json.load(f)]
    try:
        with open(os.path.join(ASOS, "fayl_id.json"), encoding="utf-8") as f:
            i = json.load(f)
    except OSError:
        i = {}
    print(f"Kitob {len(k)}, file_id {len(i)}")
    return f"export const KITOBLAR = {json.dumps(k, ensure_ascii=False)};\nexport const FAYL_ID = {json.dumps(i)};\n".encode()


def skript(acc, baza, jwt):
    if "WEBHOOK_SIR" not in ENV:
        env_qosh("WEBHOOK_SIR", secrets.token_urlsafe(32))
    meta = {
        "main_module": "worker.js", "compatibility_date": "2026-12-01",
        "assets": {"jwt": jwt, "config": {"_headers": BOSHLIQLAR}},
        "observability": {"enabled": True},
        "bindings": [
            {"type": "assets", "name": "ASSETS"}, {"type": "d1", "name": "DB", "id": baza},
            {"type": "secret_text", "name": "BOT_TOKEN", "text": ENV["BOT_TOKEN"]},
            {"type": "secret_text", "name": "WEBHOOK_SIR", "text": ENV["WEBHOOK_SIR"]},
            {"type": "plain_text", "name": "BOT", "text": ENV["BOT_USERNAME"]},
            {"type": "plain_text", "name": "GURUH", "text": GURUH}]}
    with open(os.path.join(SHU, "worker.js"), "rb") as f:
        kod = f.read()
    t, tur = shakl([("metadata", "", "application/json", json.dumps(meta).encode()),
                    ("worker.js", "worker.js", "application/javascript+module", kod),
                    ("malumot.js", "malumot.js", "application/javascript+module", malumot_js())])
    cf(f"/accounts/{acc}/workers/scripts/{NOM}", "PUT", t, tur)


def baza_och(acc):
    b = next((x for x in cf(f"/accounts/{acc}/d1/database?name={BAZA}") if x["name"] == BAZA), None) \
        or cf(f"/accounts/{acc}/d1/database", "POST", {"name": BAZA})
    cf(f"/accounts/{acc}/d1/database/{b['uuid']}/query", "POST", {"sql": SXEMA})
    return b["uuid"]


def manzil_och(acc):
    try:
        sub = (cf(f"/accounts/{acc}/workers/subdomain") or {}).get("subdomain")
    except SystemExit:
        sub = None
    if not sub:
        raise SystemExit("Cloudflare saytida Workers bo'limini bir marta oching va workers.dev nomini tanlang, keyin qayta yurgizing")
    cf(f"/accounts/{acc}/workers/scripts/{NOM}/subdomain", "POST", {"enabled": True, "previews_enabled": False})
    return f"https://{NOM}.{sub}.workers.dev"


def tekshir(url):
    for _ in range(20):
        try:
            rq = urllib.request.Request(url + "/api/holat", headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(rq, timeout=20) as r:
                return json.load(r)
        except (urllib.error.URLError, ValueError, TimeoutError):
            time.sleep(6)
    raise SystemExit(f"{url} javob bermayapti")


def yoq(acc, baza, url):
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", 8095)) == 0:
            raise SystemExit("Kompyuterdagi server hali ishlayapti, avval uni to'xtating")
    tekshir(url)
    yol = os.path.join(ASOS, "likelar.db")
    if os.path.exists(yol):
        db = sqlite3.connect(yol)
        r = db.execute("SELECT odam, kitob FROM likelar").fetchall()
        db.close()
        for i in range(0, len(r), 40):
            q = r[i:i + 40]
            cf(f"/accounts/{acc}/d1/database/{baza}/query", "POST",
               {"sql": "INSERT OR IGNORE INTO likelar (odam, kitob) VALUES " + ",".join("(?, ?)" for _ in q),
                "params": [str(v) for x in q for v in x]})
        cf(f"/accounts/{acc}/d1/database/{baza}/query", "POST",
           {"sql": "INSERT OR REPLACE INTO sonlar (kitob, soni) SELECT kitob, COUNT(*) FROM likelar GROUP BY kitob"})
        print("Like ko'chirildi:", len(r))
    # Telegram yangi workers.dev nomini DNS dan topa olmasligi mumkin, shuning uchun Cloudflare IP si aniq beriladi
    ip = socket.gethostbyname(url.split("//")[1])
    tg("setWebhook", url=url + "/tg", ip_address=ip, secret_token=ENV["WEBHOOK_SIR"],
       allowed_updates=["message", "callback_query"])
    tg("setChatMenuButton", menu_button={"type": "web_app", "text": "Kitoblar", "web_app": {"url": url}})
    print("BOT CLOUDFLARE'DA:", url)


def main():
    if "--qayt" in sys.argv:
        tg("deleteWebhook")
        print("Webhook o'chirildi. Endi server.py ni yoqing.")
        return
    if not ENV.get("CF_API_TOKEN"):
        raise SystemExit(".env da CF_API_TOKEN yo'q")
    acc = ENV.get("CF_ACCOUNT_ID")
    if not acc:
        r = cf("/accounts")
        if len(r) != 1:
            raise SystemExit(f"Akkaunt aniq emas ({len(r)} ta): .env ga CF_ACCOUNT_ID yozing")
        acc = r[0]["id"]
    baza = baza_och(acc)
    if "--yoq" in sys.argv:
        return yoq(acc, baza, manzil_och(acc))
    h = fayllar()
    if len(h) > 20000 or max(v[1] for v in h.values()) > 25 * 2**20:
        raise SystemExit("Bepul chegaradan oshdi: 20 000 fayl yoki 25 MB")
    print(f"{len(h)} fayl, {sum(v[1] for v in h.values()) / 2**30:.2f} GB")
    for n, m in enumerate(bosqichlar(h), 1):
        print(f"{n}-bosqich: {len(m)} fayl", flush=True)
        for urinish in range(5):  # internet uzilsa bosqich qaytadan boshlanadi, yuklangan fayllar o'tkazib yuboriladi
            try:
                skript(acc, baza, yukla(acc, m))
                break
            except SystemExit as e:
                print("   uzildi:", e, flush=True)
                if urinish == 4:
                    raise
                time.sleep(30)
    url = manzil_och(acc)
    print("Tayyor:", url, tekshir(url))
    print("Botni o'tkazish: server.py ni to'xtatib, joyla.py --yoq")


if __name__ == "__main__":
    main()
