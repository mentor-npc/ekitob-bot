# -*- coding: utf-8 -*-
"""Nusxalangan (Copy) Cloudflare kalitini buferdan olib, .env ga yozadi. Kalit ekranda ko'rsatilmaydi."""
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")
YOL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")


def main():
    k = subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"],
                       capture_output=True, text=True).stdout.strip()
    if not re.fullmatch(r"[\w.~+/=-]{30,300}", k):
        return "Buferda kalit yo'q. Cloudflare sahifasida Copy ni bosing va buni qayta oching."
    try:
        rq = urllib.request.Request("https://api.cloudflare.com/client/v4/user/tokens/verify",
                                    headers={"Authorization": f"Bearer {k}"})
        with urllib.request.urlopen(rq, timeout=30) as r:
            if json.load(r)["result"]["status"] != "active":
                return "Kalit faol emas."
    except urllib.error.HTTPError as e:
        return f"Cloudflare bu kalitni qabul qilmadi ({e.code}). To'liq nusxalanganini tekshiring."
    except OSError:
        return "Internet aloqasi yo'q, qayta urinib ko'ring."
    with open(YOL, encoding="utf-8-sig") as f:
        q = [x for x in f.read().splitlines() if not x.startswith("CF_API_TOKEN=")]
    with open(YOL + ".q", "w", encoding="utf-8") as f:
        f.write("\n".join(q + [f"CF_API_TOKEN={k}"]) + "\n")
    os.replace(YOL + ".q", YOL)
    subprocess.run(["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value ' '"])
    return "TAYYOR: kalit saqlandi va buferdan o'chirildi. Endi Veronikaga yozing: kalit tayyor"


print("\n" + main() + "\n")
