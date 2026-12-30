# -*- coding: utf-8 -*-
"""Guruhdagi kitoblarni serverga yig'adi: fayl, muqova va katalog.json.

    D:\\python\\python.exe vositalar\\yigish.py

Guruhga yangi kitob qo'shilganda qayta ishga tushiring: faqat yangisi olinadi.
Guruhga hech narsa yozmaydi, faqat o'qiydi.
"""
import asyncio
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.environ["TG_PAPKA"])
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Telethon shifrni sof Python'da ochsa juda sekin (0,5 MB/s). Python bilan kelgan OpenSSL'ni ko'rsatamiz.
import ctypes.util
_asl = ctypes.util.find_library
_SSL = os.path.join(sys.base_prefix, "DLLs", "libcrypto-3.dll")
ctypes.util.find_library = lambda n: _SSL if n == "ssl" and os.path.exists(_SSL) else _asl(n)

import pymupdf
from PIL import Image
from telethon import TelegramClient

import telegram_joylash as tj

ASOS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KITOB, MUQOVA = os.path.join(ASOS, "kitoblar"), os.path.join(ASOS, "muqova")
KATALOG = os.path.join(ASOS, "katalog.json")
GURUH = int(os.environ["GURUH_ID"])

# Guruhda izohsiz turgan fayllar: xabar raqami -> (nom, muallif)
KASBIY = {
    151: ("Bank ishi asoslari", "Maftunaxon Maxmudova"),
    150: ("Pazandachilik texnologiyasi", "Muazzamxon Abdullayeva"),
    149: ("Xorijiy mamlakatlar oshpazlik texnologiyasi", "D. Zakirova"),
    148: ("Kompyuter tarmoqlari (o‘quv-metodik majmua)", ""),
    147: ("Psixologiya va sport psixologiyasi", ""),
    144: ("Ingliz tili: oshpazlik (600 soat)", ""),
    143: ("Axborot xavfsizligining kriptografiyasi (o‘quv amaliyoti)", ""),
    142: ("Biznesda buxgalteriya hisobi", "Baxriddin Xudayarov"),
    141: ("Elektr mashinalari, elektr o‘lchov asboblari va elektr o‘lchashlar", ""),
    140: ("Mehnat muhofazasi va xavfsizlik texnikasi", "Qilichbek Qudratov"),
    139: ("Kasb etikasi va psixologiyasi", ""),
    138: ("Umumiy ovqatlanish korxonalarida hisob-kitob va kalkulyatsiya", ""),
    137: ("Bolalar psixologiyasi va psixodiagnostikasi", "Xurshid Altiyev"),
    136: ("Badiiy bezash ishlari", "Mashhura Boyitova"),
    135: ("Ustki kiyimlarni tikish (o‘quv amaliyoti)", "Sanobar Jo‘rayeva"),
    134: ("Oilada bolalarni intellektual rivojlantirish", "A. Xamrayeva"),
    133: ("Kiyimlarni kompyuterda loyihalash", "Ogiloy Yuldasheva"),
}
MAXSUS = {328: ("Atom yadrosi va zarralar fizikasi", "T.Mo‘minov, A.Xoliqulov")}


def tutuq(s):
    """o' g' -> o‘ g‘, qolgan tutuq belgisi -> ’"""
    s = re.sub(r"([OoGg])['`’ʻ‘]", r"\1‘", s)
    return re.sub(r"['`]", "’", s).strip(" ._-")


def tahlil(m):
    izoh, fayl = (m.message or "").strip(), m.file.name or ""
    if izoh.startswith("📖"):
        sarlavha = izoh.split("\n")[0][1:].strip()
        tur = re.search(r"Turi:\s*([^•\n]+)", izoh)
        tur = tur.group(1).strip() if tur else "Badiiy"
        muallif = ""
        if tur != "Xalq og‘zaki ijodi" and ". " in sarlavha:
            muallif, sarlavha = sarlavha.split(". ", 1)
        return "badiiy", tur, sarlavha, muallif
    if izoh.startswith("📘"):
        fan = re.search(r"Fan:\s*(.+)", izoh)
        fan = fan.group(1).strip() if fan else "Boshqa"
        if m.id in MAXSUS:
            return ("darslik", fan, *MAXSUS[m.id])
        sarlavha = izoh.split("\n")[0][1:].strip()
        q = re.match(r"^(.*)\(([^()]*)\)$", sarlavha)
        if q and not re.search(r"majmua|kitob|qism", q.group(2), re.I):
            return "darslik", fan, q.group(1), q.group(2).replace(" va b.", " va boshqalar")
        return "darslik", fan, sarlavha, ""
    if m.id in KASBIY:
        return ("kasbiy", "Kasbiy fanlar", *KASBIY[m.id])
    s = re.sub(r"\(?@elekton\w*\)?", "", os.path.splitext(fayl)[0]).replace("_", " ")
    if re.match(r"10 11 sinf", s):
        return "maktab", "10-11-sinf", "Informatika va axborot texnologiyalari. 10-11-sinf", ""
    q = re.match(r"^(\d+)[- ]sinf[- ]*(.*)$", s)
    if q:
        sinf, nom = q.groups()
        yil = re.search(r"\b20\d\d\b", nom)
        nom = re.sub(r"\b20\d\d\b|\b\d+-sinf\b|\bdarslik\b", "", nom)
        nom = re.sub(r"-(?=[A-Za-z]|\d-qism)", " ", nom)
        nom = re.sub(r"\s+", " ", nom).strip(" -")
        nom = nom.replace("Chaqiriqqa qadar boshlangich", "Chaqiriqqa qadar boshlang‘ich")
        nom = re.sub(r"\b(\d) qism", r"\1-qism", nom)
        nom = nom.replace("Jahon tarix", "Jahon tarixi").replace("tarixii", "tarixi")
        nom = nom[:1].upper() + nom[1:]
        return "maktab", f"{sinf}-sinf", f"{nom}. {sinf}-sinf" + (f" ({yil.group(0)})" if yil else ""), ""
    return "darslik", "Boshqa", s, ""


def mahalliy():
    """Kompyuterda allaqachon bor PDFlar: hajmi -> yo'li (internetdan qayta olmaslik uchun)."""
    bor = {}
    for papka in ("01_Ona_tili_va_adabiyot", "10_Fizika", "Badiiy_kitoblar"):
        yol = os.path.join(tj.PAPKA, papka)
        for f in os.listdir(yol) if os.path.isdir(yol) else []:
            if f.lower().endswith(".pdf"):
                p = os.path.join(yol, f)
                bor.setdefault(os.path.getsize(p), p)
    return bor


def muqova_va_bet(kid, yol):
    with pymupdf.open(yol) as d:
        n = len(d)
        rasm = os.path.join(MUQOVA, f"{kid}.webp")
        if not os.path.exists(rasm):
            b = d[0]
            px = b.get_pixmap(matrix=pymupdf.Matrix(360 / b.rect.width, 360 / b.rect.width), alpha=False)
            Image.frombytes("RGB", (px.width, px.height), px.samples).save(rasm, "WEBP", quality=80)
    return n


async def main():
    a, b, _ = tj.sozlama_oqi()
    c = TelegramClient(tj.SESSIYA, a, b)
    await c.connect()
    bor, katalog, sem = mahalliy(), [], asyncio.Semaphore(4)

    async def bitta(m):
        async with sem:
            yol = os.path.join(KITOB, f"{m.id}.pdf")
            if not os.path.exists(yol) or os.path.getsize(yol) != m.file.size:
                asl = bor.get(m.file.size)
                if asl:
                    await asyncio.to_thread(shutil.copyfile, asl, yol)
                else:
                    await c.download_media(m, yol + ".qism")
                    os.replace(yol + ".qism", yol)
            bolim, tur, nom, muallif = tahlil(m)
            try:
                bet = muqova_va_bet(m.id, yol)
            except Exception as e:
                print(f"BUZUQ {m.id} {nom}: {e}", flush=True)
                return
            katalog.append(dict(id=m.id, bolim=bolim, tur=tur, nom=tutuq(nom), muallif=tutuq(muallif),
                                bet=bet, hajm=m.file.size))
            print(f"[{len(katalog)}] {nom} | {muallif} | {tur} | {bet} bet", flush=True)

    xabarlar = [m async for m in c.iter_messages(await c.get_entity(GURUH))
                if m.document and (m.file.name or "").lower().endswith(".pdf")]
    natija = await asyncio.gather(*(bitta(m) for m in xabarlar), return_exceptions=True)
    await c.disconnect()
    xato = [x for x in natija if isinstance(x, BaseException)]
    for x in xato:
        print("XATO:", repr(x))
    katalog.sort(key=lambda k: -k["id"])
    with open(KATALOG + ".yangi", "w", encoding="utf-8") as f:
        json.dump(katalog, f, ensure_ascii=False, indent=1)
    os.replace(KATALOG + ".yangi", KATALOG)
    print(f"TUGADI: {len(katalog)}/{len(xabarlar)} kitob, xato: {len(xato)}")


if __name__ == "__main__":
    asyncio.run(main())
