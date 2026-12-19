"""Sonda di diagnosi: se esiste config/sonda.txt scarica quegli indirizzi e salva l'HTML grezzo
(primi 40 KB) in output/sonda.json, per studiare le piattaforme degli albi."""
import json
import os

import requests

from radar.censimento import UA


def esegui(log=print):
    if not os.path.exists("config/sonda.txt"):
        return
    S = requests.Session()
    S.headers.update({"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    out = []
    for riga in open("config/sonda.txt", encoding="utf-8"):
        url = riga.strip()
        if not url or url.startswith("#"):
            continue
        try:
            r = S.get(url, timeout=(10, 20))
            out.append({"url": url, "stato": r.status_code, "finale": r.url,
                        "intestazioni": dict(r.headers), "html": r.text[:3000000]})
        except Exception as e:  # noqa: BLE001
            out.append({"url": url, "errore": repr(e)[:300]})
    with open("output/sonda.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    log(f"Sonda: {len(out)} indirizzi salvati")
