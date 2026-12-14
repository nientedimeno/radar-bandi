"""Radar bandi - diagnostica 2: individua gli endpoint da cui leggere i dati."""
import json
import os
import re
import time
from datetime import datetime, timezone
from urllib.parse import urljoin

import requests

BROWSER = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "it-IT,it;q=0.9,en;q=0.8",
}
S = requests.Session()
S.headers.update(BROWSER)
OUT = {}


def get(url, **kw):
    kw.setdefault("timeout", 40)
    return S.get(url, **kw)


def passo(nome, fn):
    t0 = time.time()
    try:
        OUT[nome] = fn()
    except Exception as e:  # noqa: BLE001
        OUT[nome] = {"errore": str(e)[:400]}
    print(f"{nome}: {round(time.time() - t0, 1)}s")


def anac_pvl():
    base = "https://pubblicitalegale.anticorruzione.it/"
    html = get(base).text
    scripts = re.findall(r'src="([^"]+\.js)"', html)
    trovati = set()
    for s in scripts:
        js = get(urljoin(base, s)).text
        for m in re.findall(r'["\'`]((?:https?://[^"\'`\s]{4,200})|(?:/?api[^"\'`\s]{2,200}))["\'`]', js):
            trovati.add(m)
    return {"script": scripts, "endpoint": sorted(trovati)[:300]}


def anac_opendata():
    r = get("https://dati.anticorruzione.it/opendata/dataset")
    return {"stato": r.status_code, "anteprima": r.text[:300]}


def empulia():
    r = get("https://www.empulia.it/tno-a/empulia/SitePages/Home.aspx", timeout=90)
    return {"stato": r.status_code, "byte": len(r.content)}


def mepa():
    base = "https://www.acquistinretepa.it/"
    html = get(base).text
    link = sorted(set(re.findall(r'href="([^"]+)"', html)))
    utili = [l for l in link if re.search(r"rdo|bandi|vetrina|negozia|opportunit|gare", l, re.I)]
    pagine = {}
    for l in utili[:15]:
        u = urljoin(base, l)
        try:
            r = get(u)
            pagine[u] = {"stato": r.status_code, "byte": len(r.content),
                         "titolo": (re.findall(r"<title>(.*?)</title>", r.text, re.S) or [""])[0].strip()[:120],
                         "cita_rdo_aperte": bool(re.search(r"rdo aperte|rdo aperta", r.text, re.I))}
        except Exception as e:  # noqa: BLE001
            pagine[u] = {"errore": str(e)[:200]}
    return {"link_utili": utili[:60], "pagine": pagine}


def campania():
    r = get("https://pgt.regione.campania.it/portalegare/index.php/bandi")
    testo = re.sub(r"<script.*?</script>|<style.*?</style>", " ", r.text, flags=re.S)
    righe = re.findall(r"<tr.*?</tr>", testo, re.S)
    pulite = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", x)).strip() for x in righe]
    link = sorted(set(re.findall(r'href="([^"]*(?:bando|gara|dettaglio|id=)[^"]*)"', r.text, re.I)))
    return {"righe_tabella": len(righe), "esempi": pulite[:15], "link": link[:40]}


def ted():
    regioni = "ITF3 ITF4 ITI4 ITF5 ITF6 ITF2 ITF1"
    cpv = "79952000 79952100 79953000 79954000 79950000 79951000 79956000 79342200 92000000 92300000 92312000 92331210 92340000"
    prove = {}
    for nome, q in {
        "con_data": f"classification-cpv IN ({cpv}) AND place-of-performance IN ({regioni}) AND publication-date>=20260901",
        "senza_data": f"classification-cpv IN ({cpv}) AND place-of-performance IN ({regioni})",
    }.items():
        r = S.post("https://api.ted.europa.eu/v3/notices/search", json={
            "query": q, "fields": ["publication-number", "notice-title", "publication-date", "buyer-name", "deadline-receipt-tender-date-lot"],
            "limit": 10, "sort": "publication-date desc" if False else None,
        } if False else {
            "query": q, "fields": ["publication-number", "notice-title", "publication-date", "buyer-name"], "limit": 10,
        }, timeout=40)
        prove[nome] = {"stato": r.status_code, "risposta": r.text[:3000]}
    return prove


def main():
    os.makedirs("output", exist_ok=True)
    for nome, fn in [("anac_pvl", anac_pvl), ("anac_opendata", anac_opendata), ("empulia", empulia),
                     ("mepa", mepa), ("campania", campania), ("ted", ted)]:
        passo(nome, fn)
    with open("output/diagnostica2.json", "w", encoding="utf-8") as f:
        json.dump({"eseguito": datetime.now(timezone.utc).isoformat(), **OUT}, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
