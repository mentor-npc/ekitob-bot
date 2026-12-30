# -*- coding: utf-8 -*-
"""Kitoblarni guruhdan botga (qayta yuklamasdan) ko'rsatib, file_id larini fayl_id.json ga yig'adi.
server.py ishlab turgan bo'lsin: file_id larni u saqlaydi. Yuborilgan vaqtinchalik xabarlar oxirida o'chiriladi.

    D:\\python\\python.exe vositalar\\fayl_id_yig.py [soni]
"""
import asyncio
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.environ["TG_PAPKA"])
import telegram_joylash as tj
from telethon import TelegramClient

ASOS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GURUH, BOT = int(os.environ["GURUH_ID"]), "ekitob_darslik_bot"


def idlar():
    try:
        with open(os.path.join(ASOS, "fayl_id.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


async def main():
    with open(os.path.join(ASOS, "katalog.json"), encoding="utf-8") as f:
        kitoblar = json.load(f)
    kerak = [k["id"] for k in kitoblar if str(k["id"]) not in idlar()]
    if len(sys.argv) > 1:
        kerak = kerak[:int(sys.argv[1])]
    print("Kerak:", len(kerak))
    a, b, _ = tj.sozlama_oqi()
    c = TelegramClient(tj.SESSIYA, a, b)
    await c.connect()
    yuborilgan = []
    try:
        async for _ in c.iter_dialogs():
            pass
        for i in range(0, len(kerak), 50):
            for m in await c.get_messages(GURUH, ids=kerak[i:i + 50]):
                if not m or not m.document:
                    print("Fayl topilmadi")
                    continue
                yuborilgan.append((await c.send_file(BOT, m.document, caption=f"kitob_id:{m.id}", silent=True)).id)
                await asyncio.sleep(.7)
        for _ in range(20):
            qoldi = [k for k in kerak if str(k) not in idlar()]
            if not qoldi:
                break
            await asyncio.sleep(1)
        print("Yig'ildi:", len(kerak) - len(qoldi) if kerak else 0, "| qoldi:", qoldi if kerak else [])
    finally:
        if yuborilgan:
            await c.delete_messages(BOT, yuborilgan)
        await c.disconnect()


asyncio.run(main())
