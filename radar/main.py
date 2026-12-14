"""Radar bandi - punto di ingresso.

Fase 1: diagnostica. Verifica dai server di GitHub quali fonti rispondono
e salva il risultato in output/diagnostica.json.
"""
import json
import os
import time
from datetime import datetime, timezone

import requests

UA = "Mozilla/5.0 (compatible; RadarBandi/0.1; +https://github.com/nientedimeno/radar-bandi)"

FONTI = [
    ("ANAC pubblicita legale", "GET", "https://pubblicitalegale.anticorruzione.it/", None),
    ("ANAC open data", "GET", "https://dati.anticorruzione.it/", None),
    ("TED search API", "POST", "https://api.ted.europa.eu/v3/notices/search", {
        "query": "classification-cpv IN (79952000) AND place-of-performance IN (ITA)",
        "fields": ["publication-number", "notice-title", "publication-date"],
        "limit": 5,
    }),
    ("MEPA Acquisti in rete", "GET", "https://www.acquistinretepa.it/", None),
    ("EmPULIA", "GET", "https://www.empulia.it/", None),
    ("Portale gare Campania", "GET", "https://pgt.regione.campania.it/portalegare/index.php/bandi", None),
    ("STELLA Lazio", "GET", "https://stella.regione.lazio.it/Portale", None),
    ("Regione Lazio trasparenza", "GET", "https://www.regione.lazio.it/amministrazione-trasparente/atti-procedure-affidamento", None),
    ("Indice PA", "GET", "https://www.indicepa.gov.it/", None),
    ("BURC Campania", "GET", "https://burc.regione.campania.it/", None),
]


def prova(nome, metodo, url, corpo):
    t0 = time.time()
    esito = {"fonte": nome, "url": url}
    try:
        if metodo == "POST":
            r = requests.post(url, json=corpo, headers={"User-Agent": UA}, timeout=40)
        else:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=40)
        esito.update(
            stato=r.status_code,
            byte=len(r.content),
            secondi=round(time.time() - t0, 1),
            tipo=r.headers.get("content-type", ""),
            anteprima=r.text[:400].replace("\n", " "),
        )
    except Exception as e:  # noqa: BLE001
        esito.update(stato="errore", errore=str(e)[:300], secondi=round(time.time() - t0, 1))
    return esito


def main():
    os.makedirs("output", exist_ok=True)
    risultati = [prova(*f) for f in FONTI]
    for r in risultati:
        print(f"{r['fonte']:35} {r.get('stato')}  {r.get('byte', '-')} byte  {r.get('secondi')}s")
    with open("output/diagnostica.json", "w", encoding="utf-8") as f:
        json.dump(
            {"eseguito": datetime.now(timezone.utc).isoformat(), "risultati": risultati},
            f, ensure_ascii=False, indent=2,
        )


if __name__ == "__main__":
    main()
