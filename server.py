# -*- coding: utf-8 -*-
"""E-Kitob: Telegram bot + Web App serveri (qo'shimcha kutubxona: pymupdf, pillow).

    D:\\python\\python.exe server.py

Bitta dastur uch ishni qiladi:
  1) 127.0.0.1:8095 da Web App va kitoblarni beradi;
  2) SSH tunnel orqali vaqtincha https manzil ochadi va uni bot menyusiga o'zi yozadi;
  3) bot xabarlariga javob beradi.
"""
import collections
import gzip
import hashlib
import hmac
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pymupdf
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ASOS = os.path.dirname(os.path.abspath(__file__))
WEB, KITOB, MUQOVA, SAHIFA = (os.path.join(ASOS, p) for p in ("web", "kitoblar", "muqova", "sahifa"))
KATALOG, FAYL_ID = os.path.join(ASOS, "katalog.json"), os.path.join(ASOS, "fayl_id.json")
PORT = 8095
GURUH_HAVOLA = "https://t.me/texnikum6_darsliklar"
BOT_CHEGARA = 49 * 1024 * 1024      # Bot API bundan katta faylni yubora olmaydi
SAHIFA_ENI = 1200

TUNNELLAR = [  # birinchisi tezroq (2026-12-26 da o'lchangan: 1 s, ikkinchisi 20 s)
    (["-R", "80:127.0.0.1:%d" % PORT, "serveo.net"], r"https://(?!console\.)[\w.-]+\.(?:serveo\.net|serveousercontent\.com)"),
    (["-R", "80:127.0.0.1:%d" % PORT, "nokey@localhost.run"], r"https://[\w.-]+\.lhr\.(?:life|rocks)"),
]


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def env_oqi():
    s = {}
    with open(os.path.join(ASOS, ".env"), encoding="utf-8-sig") as f:
        for q in f:
            if "=" in q and not q.lstrip().startswith("#"):
                k, v = q.strip().split("=", 1)
                s[k] = v
    return s


SOZLAMA = env_oqi()
TOKEN, BOT = SOZLAMA["BOT_TOKEN"], SOZLAMA["BOT_USERNAME"]
EGA = int(SOZLAMA.get("EGA_ID") or 0)  # shu odam "kitob_id:N" izohi bilan yuborgan faylning file_id si saqlanadi
DOIMIY_MANZIL = SOZLAMA.get("WEB_MANZIL", "").strip().rstrip("/")  # haqiqiy serverda: tunnel ochilmaydi
KESH_CHEGARA = int(SOZLAMA.get("KESH_MB") or 800) * 1024 * 1024     # sahifa\ papkasi shundan oshmaydi


# ---------- katalog ----------
KIRILL = dict(zip("абвгдежзийклмнопрстуфхцчшъыьэюяёўқғҳ",
                  ["a", "b", "v", "g", "d", "e", "j", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u",
                   "f", "x", "s", "ch", "sh", "", "i", "", "e", "yu", "ya", "yo", "o", "q", "g", "h"]))


def sodda(s):
    s = "".join(KIRILL.get(h, h) for h in s.lower())
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", re.sub(r"['`’ʻ‘ʼ]", "", s))).strip()


class Katalog:
    def __init__(self):
        self.vaqt, self.royxat, self.idlar, self.gz = 0, [], {}, b""
        self.qulf = threading.Lock()
        self.yangila()

    def yangila(self):
        """yigish.py yangi kitob qo'shsa, serverni qayta yoqmasdan ko'rinadi."""
        t = os.path.getmtime(KATALOG)
        if t == self.vaqt:
            return self
        with self.qulf:
            if t != self.vaqt:
                with open(KATALOG, encoding="utf-8") as f:
                    r = json.load(f)
                for k in r:
                    k["_q"] = sodda(f'{k["nom"]} {k["muallif"]} {k["tur"]}')
                self.idlar = {k["id"]: k for k in r}
                ochiq = [{a: b for a, b in k.items() if a != "_q"} for k in r]
                self.gz = gzip.compress(json.dumps(
                    {"bot": BOT, "guruh": GURUH_HAVOLA, "chegara": BOT_CHEGARA, "kitoblar": ochiq},
                    ensure_ascii=False).encode())
                self.royxat, self.vaqt = r, t
        return self

    def qidir(self, matn, n=8):
        sozlar = sodda(matn).split()
        if not sozlar:
            return []
        mos = [k for k in self.yangila().royxat if all(s in k["_q"] for s in sozlar)]
        return sorted(mos, key=lambda k: (not k["_q"].startswith(sozlar[0]), len(k["nom"])))[:n]


KAT = Katalog()


# ---------- sahifalarni rasmga aylantirish ----------
PDF_QULF = threading.Lock()  # MuPDF bir vaqtda bir oqimda ishlaydi


def kesh_tozala():
    """Sahifa keshi chegaradan oshsa, eng eski rasmlarni o'chiradi (kerak bo'lsa qayta yasaladi)."""
    r = []
    for papka, _, fayllar in os.walk(SAHIFA):
        for f in fayllar:
            if f.endswith(".webp"):
                yol = os.path.join(papka, f)
                s = os.stat(yol)
                r.append((s.st_mtime, s.st_size, yol))
    jami = sum(x[1] for x in r)
    if jami <= KESH_CHEGARA:
        return 0
    n = 0
    for _, hajm, yol in sorted(r):
        if jami <= KESH_CHEGARA * 0.8:
            break
        try:
            os.remove(yol)
            jami -= hajm
            n += 1
        except OSError:
            pass
    log(f"Kesh tozalandi: {n} ta rasm")
    return n


def kesh_nazorat():
    while True:
        try:
            kesh_tozala()
        except OSError as e:
            log("Kesh xatosi:", e)
        time.sleep(600)


def sahifa_rasmi(kid, n):
    papka = os.path.join(SAHIFA, str(kid))
    yol = os.path.join(papka, f"{n}.webp")
    if not os.path.exists(yol):
        with PDF_QULF:
            if not os.path.exists(yol):
                with pymupdf.open(os.path.join(KITOB, f"{kid}.pdf")) as d:
                    b = d[n - 1]
                    z = SAHIFA_ENI / b.rect.width
                    px = b.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
                    xom, olcham = px.samples, (px.width, px.height)
                buf = io.BytesIO()
                Image.frombytes("RGB", olcham, xom).save(buf, "WEBP", quality=68, method=2)
                os.makedirs(papka, exist_ok=True)
                with open(yol + ".q", "wb") as f:
                    f.write(buf.getvalue())
                os.replace(yol + ".q", yol)
    return yol


# ---------- Bot API ----------
class BotXato(Exception):
    pass


def api(metod, kutish=30, fayl=None, **p):
    url = f"https://api.telegram.org/bot{TOKEN}/{metod}"
    if fayl:
        maydon, nom, yol = fayl
        ch = uuid.uuid4().hex
        tana = b"".join(
            f'--{ch}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n'
            f'{v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}\r\n'.encode() for k, v in p.items())
        tana += (f'--{ch}\r\nContent-Disposition: form-data; name="{maydon}"; filename="{nom}"\r\n'
                 f"Content-Type: application/pdf\r\n\r\n").encode()
        with open(yol, "rb") as f:
            tana += f.read()
        tana += f"\r\n--{ch}--\r\n".encode()
        tur = f"multipart/form-data; boundary={ch}"
    else:
        tana, tur = json.dumps(p).encode(), "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, tana, {"Content-Type": tur}), timeout=kutish) as r:
            return json.load(r)["result"]
    except urllib.error.HTTPError as e:
        try:
            izoh = json.load(e).get("description", "")
        except Exception:
            izoh = ""
        raise BotXato(f"{metod}: {e.code} {izoh}") from None


try:
    with open(FAYL_ID, encoding="utf-8") as f:
        fayl_idlar = json.load(f)
except (OSError, ValueError):
    fayl_idlar = {}
FAYL_QULF = collections.defaultdict(threading.Lock)
SAQLASH_QULF = threading.Lock()


def fayl_nomi(k):
    s = f'{k["muallif"]} - {k["nom"]}' if k["muallif"] else k["nom"]
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\r\n]+', " ", s)).strip(" .")[:110] + ".pdf"


def fayl_id_saqla(kid, fid):
    with SAQLASH_QULF:
        fayl_idlar[kid] = fid
        with open(FAYL_ID + ".q", "w", encoding="utf-8") as f:
            json.dump(fayl_idlar, f)
        os.replace(FAYL_ID + ".q", FAYL_ID)


def kitob_yubor(chat, k):
    """Kitobni chatga yuboradi. Birinchi marta yuklaydi, keyin file_id bilan darhol yuboradi."""
    kid = str(k["id"])
    izoh = f'📘 {k["nom"]}' + (f'\n✍️ {k["muallif"]}' if k["muallif"] else "") + f'\n📄 {k["bet"]} bet\n\n@{BOT}'
    if k["hajm"] > BOT_CHEGARA and kid not in fayl_idlar:
        api("sendMessage", chat_id=chat, text=izoh + "\n\nFayl katta, uni guruhdan yuklab oling:",
            reply_markup={"inline_keyboard": [[{"text": "⬇️ Faylni ochish", "url": f"{GURUH_HAVOLA}/{kid}"}]]})
        return
    with FAYL_QULF[kid]:
        if kid not in fayl_idlar:
            try:
                api("sendChatAction", chat_id=chat, action="upload_document")
            except BotXato:
                pass
            r = api("sendDocument", kutish=600, fayl=("document", fayl_nomi(k), os.path.join(KITOB, kid + ".pdf")),
                    chat_id=str(chat), caption=izoh)
            fayl_id_saqla(kid, r["document"]["file_id"])
            return
    api("sendDocument", chat_id=chat, document=fayl_idlar[kid], caption=izoh)


def foydalanuvchi(init):
    """Web App yuborgan initData imzosini tekshiradi; to'g'ri bo'lsa user id qaytaradi."""
    try:
        d = dict(urllib.parse.parse_qsl(init, strict_parsing=True))
        imzo = d.pop("hash")
        satr = "\n".join(f"{k}={d[k]}" for k in sorted(d))
        kalit = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(hmac.new(kalit, satr.encode(), hashlib.sha256).hexdigest(), imzo):
            return None
        if time.time() - int(d["auth_date"]) > 2 * 86400:
            return None
        return int(json.loads(d["user"])["id"])
    except (KeyError, ValueError, TypeError):
        return None


# ---------- like ----------
class Likelar:
    """Har odam har kitobga bittadan like bosadi; hisob likelar.db da."""
    def __init__(self, yol):
        self.qulf = threading.Lock()
        self.db = sqlite3.connect(yol, check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS likelar (kitob INTEGER, odam INTEGER, PRIMARY KEY (kitob, odam)) WITHOUT ROWID")

    def qoy(self, kid, uid, yoqdi):
        with self.qulf, self.db:
            self.db.execute("INSERT OR IGNORE INTO likelar VALUES (?, ?)" if yoqdi
                            else "DELETE FROM likelar WHERE kitob = ? AND odam = ?", (kid, uid))
            return self.db.execute("SELECT COUNT(*) FROM likelar WHERE kitob = ?", (kid,)).fetchone()[0]

    def hammasi(self, uid):
        with self.qulf:
            soni = dict(self.db.execute("SELECT kitob, COUNT(*) FROM likelar GROUP BY kitob"))
            men = [r[0] for r in self.db.execute("SELECT kitob FROM likelar WHERE odam = ?", (uid,))] if uid else []
        return soni, men


LIKE = Likelar(os.path.join(ASOS, "likelar.db"))


# ---------- Web server ----------
STATIK = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8"),
          "/logo.webp": ("logo.webp", "image/webp")}
oxirgi_sorov = {}


class Ishlovchi(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "EKitob", ""
    timeout = 60

    def log_message(self, *a):
        pass

    def yoz(self, kod, tana=b"", tur="application/json; charset=utf-8", **bosh):
        self.send_response(kod)
        self.send_header("Content-Type", tur)
        self.send_header("Content-Length", str(len(tana)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in bosh.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(tana)

    def js(self, kod, **d):
        self.yoz(kod, json.dumps(d, ensure_ascii=False).encode(), Cache_Control="no-store")

    def fayl(self, yol, tur, kesh):
        with open(yol, "rb") as f:
            self.yoz(200, f.read(), tur, Cache_Control=kesh)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            self.marshrut(self.path.split("?")[0])
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception as e:
            log("Web xato:", type(e).__name__, e)
            self.close_connection = True

    def marshrut(self, y):
        if y in STATIK:
            nom, tur = STATIK[y]
            return self.fayl(os.path.join(WEB, nom), tur, "no-cache")
        if y == "/api/holat":
            return self.js(200, ok=True, kitob=len(KAT.yangila().royxat))
        if y == "/api/katalog":
            return self.yoz(200, KAT.yangila().gz, Content_Encoding="gzip", Cache_Control="no-cache")
        m = re.fullmatch(r"/(m|p|f)/(\d{1,9})(?:/(\d{1,5}))?", y)
        k = KAT.yangila().idlar.get(int(m.group(2))) if m else None
        if k:
            tur, n = m.group(1), m.group(3)
            if tur == "m" and not n:
                return self.fayl(os.path.join(MUQOVA, f'{k["id"]}.webp'), "image/webp", "public, max-age=604800")
            if tur == "p" and n and 1 <= int(n) <= k["bet"]:
                return self.fayl(sahifa_rasmi(k["id"], int(n)), "image/webp", "public, max-age=604800")
            if tur == "f" and not n:
                return self.pdf(k)
        self.js(404, ok=False, xato="Topilmadi")

    def pdf(self, k):
        yol, jami = os.path.join(KITOB, f'{k["id"]}.pdf'), k["hajm"]
        bosh, oxir, kod = 0, jami - 1, 200
        r = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if r and (r.group(1) or r.group(2)):
            if r.group(1):
                bosh = int(r.group(1))
                oxir = min(int(r.group(2) or jami - 1), jami - 1)
            else:
                bosh = max(0, jami - int(r.group(2)))
            if bosh > oxir:
                return self.yoz(416, Content_Range=f"bytes */{jami}")
            kod = 206
        self.send_response(kod)
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Content-Length", str(oxir - bosh + 1))
        self.send_header("Accept-Ranges", "bytes")
        if kod == 206:
            self.send_header("Content-Range", f"bytes {bosh}-{oxir}/{jami}")
        self.send_header("Content-Disposition",
                         f"attachment; filename=\"kitob_{k['id']}.pdf\"; filename*=UTF-8''"
                         + urllib.parse.quote(fayl_nomi(k)))
        self.send_header("Access-Control-Allow-Origin", "https://web.telegram.org")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(yol, "rb") as f:
            f.seek(bosh)
            qoldi = oxir - bosh + 1
            while qoldi > 0:
                b = f.read(min(65536, qoldi))
                if not b:
                    break
                self.wfile.write(b)
                qoldi -= len(b)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if self.path not in ("/api/yubor", "/api/like", "/api/likelar") or not 0 < n < 10000:
                self.close_connection = True
                return self.js(404, ok=False, xato="Topilmadi")
            d = json.loads(self.rfile.read(n))
            uid = foydalanuvchi(str(d.get("init", "")))
            if self.path == "/api/likelar":
                soni, men = LIKE.hammasi(uid)
                return self.js(200, ok=True, soni=soni, men=men)
            if not uid:
                return self.js(403, ok=False, xato="Ilovani Telegram bot ichidan oching")
            k = KAT.yangila().idlar.get(d.get("id"))
            if not k:
                return self.js(404, ok=False, xato="Kitob topilmadi")
            if self.path == "/api/like":
                yoqdi = d.get("yoqdi") is True
                return self.js(200, ok=True, yoqdi=yoqdi, soni=LIKE.qoy(k["id"], uid, yoqdi))
            if time.time() - oxirgi_sorov.get(uid, 0) < 2:
                return self.js(429, ok=False, xato="Biroz kuting va qayta bosing")
            oxirgi_sorov[uid] = time.time()
            threading.Thread(target=fonda_yubor, args=(uid, k), daemon=True).start()
            self.js(200, ok=True)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except (ValueError, AttributeError, TypeError):
            self.js(400, ok=False, xato="Noto‘g‘ri so‘rov")


def fonda_yubor(chat, k):
    try:
        kitob_yubor(chat, k)
        log("Yuborildi:", k["nom"])
    except Exception as e:
        log("Yuborilmadi:", k["nom"], "|", e)
        try:
            api("sendMessage", chat_id=chat, text="Kitobni yuborib bo‘lmadi. Birozdan keyin qayta urinib ko‘ring.")
        except Exception:
            pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # Windows'da ikkinchi nusxa ishga tushib ketmasin; Linux'da tez qayta yonsin

    def handle_error(self, *a):
        pass


# ---------- tunnel ----------
class Tunnel:
    manzil = ""
    jarayon = None

    def ishla(self):
        i = 0
        while True:
            arg, naqsh = TUNNELLAR[i % len(TUNNELLAR)]
            boshi = time.time()
            try:
                self.bir_marta(arg, naqsh)
            except Exception as e:
                log("Tunnel xatosi:", e)
            self.manzil = ""
            if time.time() - boshi < 90:  # uzoq ishlamadi: keyingisini sinaymiz
                i += 1
            time.sleep(5)

    def bir_marta(self, arg, naqsh):
        log("Tunnel ochilmoqda:", arg[-1].split("@")[-1])
        self.jarayon = p = subprocess.Popen(
            ["ssh", "-T", "-o", "StrictHostKeyChecking=accept-new",
             "-o", "UserKnownHostsFile=" + os.path.join(ASOS, "tunnel_hosts").replace("\\", "/"),
             "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=3",
             "-o", "ExitOnForwardFailure=yes", "-o", "ConnectTimeout=20", *arg],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        threading.Thread(target=self.nazorat, args=(p,), daemon=True).start()
        try:
            for q in p.stdout:
                m = re.search(naqsh, q.decode("utf-8", "replace"))
                if m and m.group(0) != self.manzil:
                    self.manzil = m.group(0)
                    log("Web App manzili:", self.manzil)
                    menyu_yangila(self.manzil)
        finally:
            p.kill()

    def nazorat(self, p):
        """Tashqaridan ochilmay qolsa, tunnelni qayta ochadi."""
        xato, boshi = 0, time.time()
        while p.poll() is None:
            time.sleep(45)
            if not self.manzil:
                if time.time() - boshi > 60:
                    p.kill()
                continue
            try:
                with urllib.request.urlopen(self.manzil + "/api/holat", timeout=20) as r:
                    xato = 0 if json.load(r).get("ok") else xato + 1
            except Exception:
                xato += 1
            if xato >= 3:
                log("Tunnel javob bermayapti, qayta ochiladi")
                p.kill()


TUN = Tunnel()


def menyu_yangila(manzil):
    for _ in range(5):
        try:
            api("setChatMenuButton", menu_button={"type": "web_app", "text": "Kitoblar", "web_app": {"url": manzil}})
            return
        except Exception as e:
            log("Menyu yangilanmadi:", e)
            time.sleep(5)


# ---------- bot ----------
def ilova_tugma(matn="📚 Kutubxonani ochish"):
    return [[{"text": matn, "web_app": {"url": TUN.manzil}}]] if TUN.manzil else []


def xabar(m):
    q = re.fullmatch(r"kitob_id:(\d{1,9})", m.get("caption", ""))
    if q and EGA and m.get("from", {}).get("id") == EGA and "document" in m and int(q.group(1)) in KAT.yangila().idlar:
        return fayl_id_saqla(q.group(1), m["document"]["file_id"])
    if m["chat"]["type"] != "private" or "text" not in m:
        return
    chat, matn = m["chat"]["id"], m["text"].strip()
    q = re.fullmatch(r"/start kitob_(\d{1,9})", matn)
    k = KAT.yangila().idlar.get(int(q.group(1))) if q else None
    if k:
        return api("sendMessage", chat_id=chat,
                   text=f'📘 {k["nom"]}' + (f'\n✍️ {k["muallif"]}' if k["muallif"] else "") + f'\n📄 {k["bet"]} bet',
                   reply_markup={"inline_keyboard": [[{"text": "⬇️ Yuklab olish", "callback_data": f'k:{k["id"]}'}]]
                                 + ilova_tugma()})
    if matn.startswith("/"):
        return api("sendMessage", chat_id=chat,
                   text=f"Assalomu alaykum! Bu Andijon shahar 6-son texnikumining elektron kutubxonasi: "
                        f"{len(KAT.royxat)} ta kitob va darslik.\n\n"
                        "📖 Pastdagi tugma bilan kutubxonani oching: kitob qidiring, shu yerda o‘qing yoki yuklab oling.\n\n"
                        "🔎 Yoki kitob nomini shu yerga yozing, masalan: Navoiy",
                   reply_markup={"inline_keyboard": ilova_tugma()})
    topildi = KAT.qidir(matn[:100])
    if not topildi:
        return api("sendMessage", chat_id=chat,
                   text="Bunday kitob topilmadi. Nomini qisqaroq yozib ko‘ring yoki kutubxonani oching.",
                   reply_markup={"inline_keyboard": ilova_tugma()})
    api("sendMessage", chat_id=chat, text=f"🔎 Topildi: {len(topildi)} ta. Olish uchun kitobni bosing:",
        reply_markup={"inline_keyboard": [
            [{"text": f'{k["nom"]}' + (f' — {k["muallif"]}' if k["muallif"] else ""), "callback_data": f'k:{k["id"]}'}]
            for k in topildi] + ilova_tugma()})


def yangilik(u):
    try:
        if "message" in u:
            xabar(u["message"])
        elif "callback_query" in u:
            c = u["callback_query"]
            q = re.fullmatch(r"k:(\d{1,9})", c.get("data", ""))
            k = KAT.yangila().idlar.get(int(q.group(1))) if q else None
            api("answerCallbackQuery", callback_query_id=c["id"], text="Yuborilmoqda…" if k else "Kitob topilmadi")
            if k:
                fonda_yubor(c["from"]["id"], k)
    except Exception as e:
        log("Bot xatosi:", e)


def bot_ishla():
    for metod, p in (("setMyCommands", dict(commands=[{"command": "start", "description": "Kutubxonani ochish"}])),
                     ("setMyDescription", dict(description="Andijon shahar 6-son texnikumi elektron kutubxonasi: maktab darsliklari, kasbiy fanlar va "
                                               "badiiy kitoblar. Qidiring, o‘qing, yuklab oling.")),
                     ("setMyShortDescription", dict(short_description="Darsliklar va badiiy kitoblar: qidirish, o‘qish, "
                                                    "yuklab olish"))):
        try:
            api(metod, **p)
        except Exception as e:
            log(e)
    keyingi = 0
    log(f"Bot ishlayapti: https://t.me/{BOT}")
    while True:
        try:
            for u in api("getUpdates", kutish=70, offset=keyingi, timeout=50,
                         allowed_updates=["message", "callback_query"]):
                keyingi = u["update_id"] + 1
                threading.Thread(target=yangilik, args=(u,), daemon=True).start()
        except Exception as e:
            log("Internet yoki Telegram bilan aloqa yo‘q:", type(e).__name__, e if isinstance(e, BotXato) else "")
            time.sleep(5)


def main():
    try:
        srv = Server(("127.0.0.1", PORT), Ishlovchi)
    except OSError:
        raise SystemExit("Server allaqachon ishlayapti (port band). Ikkinchi nusxa kerak emas.")
    try:  # server ishlayotganda kompyuter uxlab qolmasin (ekran o'chishi mumkin)
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
    except Exception:
        pass
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log(f"Server: http://127.0.0.1:{PORT}  |  {len(KAT.royxat)} ta kitob")
    threading.Thread(target=kesh_nazorat, daemon=True).start()
    if DOIMIY_MANZIL:
        TUN.manzil = DOIMIY_MANZIL
        log("Doimiy manzil:", DOIMIY_MANZIL)
        threading.Thread(target=menyu_yangila, args=(DOIMIY_MANZIL,), daemon=True).start()
    else:
        threading.Thread(target=TUN.ishla, daemon=True).start()
    try:
        bot_ishla()
    except KeyboardInterrupt:
        log("To‘xtatildi")
    finally:
        if TUN.jarayon:
            TUN.jarayon.kill()


if __name__ == "__main__":
    main()
