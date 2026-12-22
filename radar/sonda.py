"""Sonda di diagnosi: se esiste config/sonda.txt scarica quegli indirizzi e salva le risposte grezze
in output/sonda.json, per studiare le piattaforme degli albi.

Righe accettate:
  https://...                      GET
  POST https://... {"json": 1}     POST con corpo JSON
  FORM https://... a=1&b=2         POST come modulo
  INSECURE https://...             GET senza verificare il certificato (siti con certificato scaduto)
"""
import json
import os

import requests
import urllib3

from radar.censimento import UA


def esegui(log=print):
    if not os.path.exists("config/sonda.txt"):
        return
    urllib3.disable_warnings()
    S = requests.Session()
    S.headers.update({"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    out = []
    for riga in open("config/sonda.txt", encoding="utf-8"):
        riga = riga.strip()
        if not riga or riga.startswith("#"):
            continue
        modo, _, resto = riga.partition(" ") if riga.split(" ", 1)[0] in ("POST", "FORM", "INSECURE") else ("GET", "", riga)
        url, _, corpo = resto.partition(" ")
        try:
            if modo == "POST":
                r = S.post(url, json=json.loads(corpo or "{}"), timeout=(10, 60),
                           headers={"Accept": "application/json"})
            elif modo == "FORM":
                r = S.post(url, data=dict(p.split("=", 1) for p in corpo.split("&") if "=" in p), timeout=(10, 60))
            else:
                r = S.get(url, timeout=(10, 60), verify=(modo != "INSECURE"))
            out.append({"url": riga[:300], "stato": r.status_code, "finale": r.url,
                        "intestazioni": dict(r.headers), "html": r.text[:3000000]})
        except Exception as e:  # noqa: BLE001
            out.append({"url": riga[:300], "errore": repr(e)[:300]})
    with open("output/sonda.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    log(f"Sonda: {len(out)} indirizzi salvati")
