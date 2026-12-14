"""Radar bandi - diagnostica 4: chiamate reali ai servizi dati ANAC PVL e MEPA."""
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


def contesti(testo, chiave, n=4, ampiezza=900):
    res = []
    for m in re.finditer(re.escape(chiave), testo):
        a = max(0, m.start() - ampiezza)
        res.append(testo[a:m.end() + ampiezza])
        if len(res) >= n:
            break
    return res


def breve(r):
    return {"stato": r.status_code, "tipo": r.headers.get("content-type"), "byte": len(r.content), "anteprima": r.text[:1500]}


def anac():
    base = "https://pubblicitalegale.anticorruzione.it/api/v0"
    oggi = date.today()
    inizio = oggi - timedelta(days=7)
    prove = {}
    formati = {
        "iso": (inizio.isoformat(), oggi.isoformat()),
        "iso_ora": (inizio.isoformat() + "T00:00:00", oggi.isoformat() + "T23:59:59"),
        "it": (inizio.strftime("%d/%m/%Y"), oggi.strftime("%d/%m/%Y")),
    }
    for nome, (a, b) in formati.items():
        p = {"dataPubblicazioneStart": a, "dataPubblicazioneEnd": b, "page": 0, "size": 5}
        prove["avvisi_" + nome] = breve(S.get(base + "/avvisi", params=p, timeout=60))
    p = {"dataPubblicazioneStart": inizio.isoformat(), "dataPubblicazioneEnd": oggi.isoformat(),
         "page": 0, "size": 5, "cpv": "79952000"}
    prove["avvisi_cpv"] = breve(S.get(base + "/avvisi", params=p, timeout=60))
    p = {"dataPubblicazioneStart": inizio.isoformat(), "dataPubblicazioneEnd": oggi.isoformat(),
         "page": 0, "size": 5, "testo": "animazione", "text": "animazione", "q": "animazione"}
    prove["full_text"] = breve(S.get(base + "/avvisi-full-text", params=p, timeout=60))
    # parametri usati dal frontend
    js = S.get("https://pubblicitalegale.anticorruzione.it/main.e59fdcd1059cbf44.js", timeout=60).text
    ctx = contesti(js, "getAvvisiFullText", 2) + contesti(js, "dataPubblicazioneStart", 3, 600)
    return {"prove": prove, "contesti_js": ctx}


def mepa():
    js = S.get("https://www.acquistinretepa.it/opencms/export/restyle.template/resources/js/vetrina_bandi_dyn-restyle.js", timeout=60).text
    ctx = contesti(js, "getAltriBandiRdoAperte", 3) + contesti(js, "vetrina/ricerca", 2)
    prove = {}
    base = "https://www.acquistinretepa.it"
    for metodo, path, corpo in [
        ("GET", "/publicservices/vetrineservices/getAltriBandiRdoAperte", None),
        ("POST", "/publicservices/vetrineservices/getAltriBandiRdoAperte", {}),
        ("POST", "/publicservices/vetrineservices/getAltriBandiRdoAperte", {"tipoBando": "RDO"}),
        ("POST", "/adi/api/v1/vetrina/ricerca", {}),
        ("POST", "/adi/api/v1/vetrina/ricerca", {"strumento": "RDO"}),
    ]:
        chiave = f"{metodo} {path} {json.dumps(corpo)}"
        try:
            if metodo == "GET":
                r = S.get(base + path, timeout=60)
            else:
                r = S.post(base + path, json=corpo, timeout=60)
            prove[chiave] = breve(r)
        except Exception as e:  # noqa: BLE001
            prove[chiave] = {"errore": str(e)[:300]}
    return {"contesti_js": ctx, "prove": prove}


def main():
    os.makedirs("output", exist_ok=True)
    for nome, fn in [("anac", anac), ("mepa", mepa)]:
        try:
            OUT[nome] = fn()
        except Exception as e:  # noqa: BLE001
            OUT[nome] = {"errore": str(e)[:400]}
        print(nome, "fatto")
    with open("output/diagnostica4.json", "w", encoding="utf-8") as f:
        json.dump({"eseguito": datetime.now(timezone.utc).isoformat(), **OUT}, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
