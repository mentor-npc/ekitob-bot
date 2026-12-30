# -*- coding: utf-8 -*-
"""Cloudflare uchun statik fayllarni tayyorlaydi: cloudflare\\fayllar\\

    D:\\python\\python.exe cloudflare\\tayyorla.py [kitob_id ...]

Har kitob sahifalari PAKET tadan bitta .bin faylga yig'iladi: [soni][hajmlar][webp...] (uint32, little-endian).
Tayyor kitoblar qayta ishlanmaydi, to'xtab qolsa qayta yurgizsa davom etadi.
"""
import ctypes
import io
import json
import os
import shutil
import struct
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

import pymupdf
from PIL import Image

ASOS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHIQISH = os.path.join(ASOS, "cloudflare", "fayllar")
PAKET, ENI, SIFAT = 5, 900, 50
NUQSONLI = {11}  # PDF ning o'zida buzuq obyekt bor (Geografiya 10, 15-bet), qolgan betlari to'liq chiziladi
OQIM = int(os.environ.get("OQIM") or max(1, (os.cpu_count() or 2) // 2))  # kompyuter ishlashga yaraydigan bo'lib qolsin


def past_ustuvorlik():
    if os.name == "nt":
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)


def yoz(yol, tana):
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    with open(yol + ".q", "wb") as f:
        f.write(tana)
    os.replace(yol + ".q", yol)


def paket(ish):
    kid, pn = ish
    yol = os.path.join(CHIQISH, "b", str(kid), f"{pn}.bin")
    if os.path.exists(yol):
        return 0
    r = []
    pymupdf.TOOLS.reset_mupdf_warnings()
    with pymupdf.open(os.path.join(ASOS, "kitoblar", f"{kid}.pdf")) as d:
        for n in range(pn * PAKET, min(d.page_count, (pn + 1) * PAKET)):
            z = ENI / d[n].rect.width
            p = d[n].get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
            f = io.BytesIO()
            Image.frombytes("RGB", (p.width, p.height), p.samples).save(f, "WEBP", quality=SIFAT, method=4)
            r.append(f.getvalue())
    ogoh = pymupdf.TOOLS.mupdf_warnings()
    if kid not in NUQSONLI and ("corrupt" in ogoh or "exception stack" in ogoh or "malloc" in ogoh):  # xotira yetmasa sahifa chala chiziladi
        raise RuntimeError("chala chizildi: " + ogoh[:120])
    yoz(yol, struct.pack(f"<{len(r) + 1}I", len(r), *map(len, r)) + b"".join(r))
    return len(r)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with open(os.path.join(ASOS, "katalog.json"), encoding="utf-8") as f:
        kitoblar = json.load(f)
    tanlangan = {int(x) for x in sys.argv[1:]}

    for nom in os.listdir(os.path.join(ASOS, "web")):
        shutil.copy2(os.path.join(ASOS, "web", nom), os.path.join(CHIQISH, nom)) if os.path.isdir(CHIQISH) else (
            os.makedirs(CHIQISH), shutil.copy2(os.path.join(ASOS, "web", nom), os.path.join(CHIQISH, nom)))
    os.makedirs(os.path.join(CHIQISH, "m"), exist_ok=True)
    for k in kitoblar:
        shutil.copy2(os.path.join(ASOS, "muqova", f'{k["id"]}.webp'), os.path.join(CHIQISH, "m", str(k["id"])))
    yoz(os.path.join(CHIQISH, "api", "katalog"), json.dumps(
        {"bot": "ekitob_darslik_bot", "guruh": "https://t.me/texnikum6_darsliklar", "paket": PAKET, "kitoblar": kitoblar},
        ensure_ascii=False, separators=(",", ":")).encode())

    ishlar = [(k["id"], n) for k in kitoblar if not tanlangan or k["id"] in tanlangan
              for n in range((k["bet"] + PAKET - 1) // PAKET)]
    boshi, bet, xato = time.time(), 0, []
    with ProcessPoolExecutor(OQIM, initializer=past_ustuvorlik) as ex:
        kut = {ex.submit(paket, i): i for i in ishlar}
        for n, f in enumerate(as_completed(kut), 1):
            try:
                bet += f.result()
            except Exception as e:
                xato.append((kut[f], repr(e)))
            if n % 500 == 0 or n == len(ishlar):
                print(f"{n}/{len(ishlar)} paket, {bet} bet, {time.time() - boshi:.0f} s, xato {len(xato)}", flush=True)
    for x in xato:
        print("XATO", x)
    h = [os.path.getsize(os.path.join(d, f)) for d, _, ff in os.walk(CHIQISH) for f in ff]
    print(f"TAYYOR: {len(h)} fayl, {sum(h) / 2**30:.2f} GB, eng kattasi {max(h) / 2**20:.1f} MB")
    sys.exit(bool(xato))


if __name__ == "__main__":
    main()
