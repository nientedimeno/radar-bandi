"""Radar bandi - diagnostica 3: rotte API di ANAC PVL e dati della vetrina RdO MEPA."""
import json
import os
import re
from datetime import datetime, timezone
from urllib.parse import urljoin

import requests

S = requests.Session()
S.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept-Language": "it-IT,it;q=0.9",
})
OUT = {}
PAROLE = re.compile(r"band|avvis|search|ricerc|notice|atti|pubblic|esit|filter|page|list", re.I)


def contesti(testo, chiave, n=12, ampiezza=350):
    res = []
    for m in re.finditer(re.escape(chiave), testo):
        a = max(0, m.start() - ampiezza)
        res.append(testo[a:m.end() + ampiezza])
        if len(res) >= n:
            break
    return res


def anac():
    base = "https://pubblicitalegale.anticorruzione.it/"
    html = S.get(base, timeout=40).text
    main_js = [s for s in re.findall(r'src="([^"]+\.js)"', html) if s.startswith("main")][0]
    js = S.get(urljoin(base, main_js), timeout=60).text
    rotte = sorted({r for r in re.findall(r'["\'`](/[a-zA-Z][a-zA-Z0-9_\-/{}$.]{2,90})["\'`]', js) if PAROLE.search(r)})
    ctx = contesti(js, "api/v0", n=6) + contesti(js, "/bandi", n=6) + contesti(js, "search", n=6, ampiezza=200)
    prove = {}
    for p in ["/api/v0/bandi", "/api/v0/bandi?page=0&size=5", "/api/v0/avvisi?page=0&size=5",
              "/api/v0/search?page=0&size=5", "/api/v0/bandi/search?page=0&size=5"]:
        try:
            r = S.get(urljoin(base, p.lstrip("/")), timeout=40, headers={"Accept": "application/json"})
            prove[p] = {"stato": r.status_code, "tipo": r.headers.get("content-type"), "anteprima": r.text[:600]}
        except Exception as e:  # noqa: BLE001
            prove[p] = {"errore": str(e)[:200]}
    return {"main_js": main_js, "rotte": rotte[:400], "contesti": ctx, "prove": prove}


def mepa():
    url = "https://www.acquistinretepa.it/opencms/opencms/vetrina_bandi.html?filter=RDO"
    html = S.get(url, timeout=40).text
    script = re.findall(r'src="([^"]+\.js[^"]*)"', html)
    urls = sorted(set(re.findall(r'["\'](/[^"\'\s]*(?:json|ajax|service|rest|api|servlet|search|vetrina)[^"\'\s]*)["\']', html, re.I)))
    ctx = contesti(html, "RDO", n=10, ampiezza=300)
    js_info = {}
    for s in script:
        if "vetrina" in s.lower() or "bandi" in s.lower() or "search" in s.lower():
            try:
                t = S.get(urljoin(url, s), timeout=40).text
                js_info[s] = sorted(set(re.findall(r'["\'](/[^"\'\s]{3,150})["\']', t)))[:120]
            except Exception as e:  # noqa: BLE001
                js_info[s] = str(e)[:200]
    return {"script": script, "url_dati": urls[:150], "contesti_RDO": ctx, "js_vetrina": js_info}


def campania():
    r = S.get("https://pgt.regione.campania.it/portalegare/index.php/bandi?scaduti=no&tipobando=SERVIZI", timeout=40)
    righe = re.findall(r"<tr.*?</tr>", r.text, re.S)
    dati = []
    for x in righe:
        link = re.findall(r'href="([^"]+)"', x)
        testo = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", x)).strip()
        dati.append({"testo": testo[:400], "link": link[:3]})
    return {"n": len(righe), "righe": dati[:30]}


def main():
    os.makedirs("output", exist_ok=True)
    for nome, fn in [("anac", anac), ("mepa", mepa), ("campania", campania)]:
        try:
            OUT[nome] = fn()
        except Exception as e:  # noqa: BLE001
            OUT[nome] = {"errore": str(e)[:400]}
        print(nome, "ok" if "errore" not in OUT[nome] else OUT[nome]["errore"])
    with open("output/diagnostica3.json", "w", encoding="utf-8") as f:
        json.dump({"eseguito": datetime.now(timezone.utc).isoformat(), **OUT}, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
