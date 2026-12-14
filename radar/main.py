"""Radar bandi - diagnostica 5: struttura completa dei dati ANAC e payload MEPA."""
import json
import os
import re
from datetime import date, datetime, timedelta, timezone

import requests

S = requests.Session()
S.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "it-IT,it;q=0.9",
})
OUT = {}
ANAC = "https://pubblicitalegale.anticorruzione.it/api/v0"


def it(d):
    return d.strftime("%d/%m/%Y")


def contesti(testo, chiave, n=4, ampiezza=1200):
    res = []
    for m in re.finditer(re.escape(chiave), testo):
        a = max(0, m.start() - ampiezza)
        res.append(testo[a:m.end() + ampiezza])
        if len(res) >= n:
            break
    return res


def anac():
    ieri = date.today() - timedelta(days=1)
    res = {}
    # bandi di un giorno (schede usate dalla sezione Bandi del portale)
    p = {"dataPubblicazioneStart": it(ieri), "dataPubblicazioneEnd": it(ieri), "page": 0, "size": 100,
         "codiceScheda": "1,3,5a,5b,6,8b,10"}
    r = S.get(ANAC + "/avvisi", params=p, timeout=90)
    j = r.json() if r.ok else {}
    res["bandi_ieri"] = {"stato": r.status_code, "totalElements": j.get("totalElements"), "totalPages": j.get("totalPages"),
                         "chiavi": list(j.keys())}
    if j.get("content"):
        res["esempio_bando_completo"] = j["content"][0]
    # tutti gli avvisi di un giorno (anche avvisi e affidamenti)
    p2 = {"dataPubblicazioneStart": it(ieri), "dataPubblicazioneEnd": it(ieri), "page": 0, "size": 5}
    r2 = S.get(ANAC + "/avvisi", params=p2, timeout=90)
    j2 = r2.json() if r2.ok else {}
    res["tutti_ieri"] = {"stato": r2.status_code, "totalElements": j2.get("totalElements")}
    # ricerca full text
    inizio = date.today() - timedelta(days=30)
    for nome, extra in {
        "kw": {"keywords": "animazione"},
        "cpv": {"cpv": "79952000"},
    }.items():
        q = {"dataPubblicazioneStart": it(inizio), "dataPubblicazioneEnd": it(date.today()), "page": 0, "size": 8,
             "sortField": "dataPubblicazione", "sortDirection": "desc", **extra}
        r3 = S.get(ANAC + "/avvisi-full-text-search", params=q, timeout=90)
        res["fulltext_" + nome] = {"stato": r3.status_code, "anteprima": r3.text[:2500]}
    return res


def mepa():
    js = S.get("https://www.acquistinretepa.it/opencms/export/restyle.template/resources/js/vetrina_bandi_dyn-restyle.js", timeout=60).text
    ctx = contesti(js, "paginazione", 4) + contesti(js, "GET_ALTRI_BANDI_URL", 4, 1500)
    prova = {"isArchive": False, "idt": 0, "orderBy": "dataPubblicazione",
             "paginazione": {"numeroPagina": 0, "dimensionePagina": 10}}
    r = S.post("https://www.acquistinretepa.it/publicservices/vetrineservices/getAltriBandiRdoAperte", json=prova, timeout=60)
    return {"contesti_js": ctx, "prova": {"stato": r.status_code, "anteprima": r.text[:1500]}}


def main():
    os.makedirs("output", exist_ok=True)
    for nome, fn in [("anac", anac), ("mepa", mepa)]:
        try:
            OUT[nome] = fn()
        except Exception as e:  # noqa: BLE001
            OUT[nome] = {"errore": str(e)[:400]}
        print(nome, "fatto")
    with open("output/diagnostica5.json", "w", encoding="utf-8") as f:
        json.dump({"eseguito": datetime.now(timezone.utc).isoformat(), **OUT}, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
