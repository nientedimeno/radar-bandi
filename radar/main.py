"""Radar bandi - esecuzione: raccolta ANAC, filtro regioni e pre-filtro di settore."""
import json
import os
import time
from datetime import date, datetime, timedelta, timezone

import requests

from radar import anac, config, istat

S = requests.Session()
S.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "it-IT,it;q=0.9",
})

GIORNI = int(os.environ.get("RADAR_GIORNI", "30"))


def regione_di(rec, mappa):
    for luogo in rec.get("luoghi") or []:
        r = mappa.get(istat.norm(luogo))
        if r:
            return r
    ente = istat.norm(rec.get("ente"))
    for prefisso in ("COMUNE DI ", "CITTA DI ", "COMUNE "):
        if ente.startswith(prefisso):
            r = mappa.get(ente[len(prefisso):].strip())
            if r:
                return r
    return None


def prefiltro(rec):
    testo = " ".join([rec.get("titolo") or "", rec.get("descrizione") or "",
                      " ".join(l.get("descrizione") or "" for l in rec.get("lotti") or []),
                      " ".join(rec.get("cpv") or [])]).lower()
    escl = [e for e in config.ESCLUSIONI if e in testo]
    pos = [p for p in config.POSITIVI if p in testo]
    return pos, escl


def main():
    t0 = time.time()
    os.makedirs("output", exist_ok=True)
    fine = date.today()
    inizio = fine - timedelta(days=GIORNI)
    print(f"Periodo: {inizio} -> {fine}")

    mappa = istat.carica(S)
    print(f"Comuni ISTAT caricati: {len(mappa)}")

    grezzi, conteggi, troncati = {}, {}, []
    ricerche = [("kw", k) for k in config.PAROLE_RICERCA] + [("cpv", c) for c in config.CPV_RICERCA]
    for tipo, valore in ricerche:
        if tipo == "kw":
            res = anac.cerca(S, inizio, fine, keywords=valore, _troncati=troncati)
        else:
            res = anac.cerca(S, inizio, fine, cpv=valore, _troncati=troncati)
        conteggi[f"{tipo}:{valore}"] = len(res)
        for a in res:
            grezzi[a.get("idAvviso")] = a
        print(f"  {tipo} '{valore}': {len(res)}")
    print(f"Atti unici raccolti in Italia: {len(grezzi)}")

    record = [anac.normalizza(a) for a in grezzi.values()]
    nelle_regioni, senza_regione = [], 0
    for rec in record:
        reg = regione_di(rec, mappa)
        rec["regione"] = reg
        if reg is None:
            senza_regione += 1
        if reg in config.REGIONI:
            pos, escl = prefiltro(rec)
            rec["segnali"], rec["esclusioni"] = pos, escl
            rec["aperto"] = anac.aperto(rec)
            nelle_regioni.append(rec)

    opportunita = [r for r in nelle_regioni if r["aperto"] and r["segnali"] and not r["esclusioni"]]
    intelligence = [r for r in nelle_regioni if not r["aperto"] and r["segnali"] and not r["esclusioni"]]
    scartati = [r for r in nelle_regioni if r["esclusioni"] or not r["segnali"]]
    opportunita.sort(key=lambda r: r.get("scadenza") or "9999")

    tipologie = {}
    for r in nelle_regioni:
        tipologie[r.get("tipologia")] = tipologie.get(r.get("tipologia"), 0) + 1

    riepilogo = {
        "eseguito": datetime.now(timezone.utc).isoformat(),
        "periodo": [inizio.isoformat(), fine.isoformat()],
        "atti_italia": len(record),
        "senza_regione": senza_regione,
        "nelle_7_regioni": len(nelle_regioni),
        "opportunita_aperte": len(opportunita),
        "affidamenti_e_altri_atti_del_settore": len(intelligence),
        "scartati_prefiltro": len(scartati),
        "per_regione": {reg: sum(1 for r in opportunita if r["regione"] == reg) for reg in sorted(config.REGIONI)},
        "tipologie_nelle_regioni": tipologie,
        "ricerche_troncate": troncati,
        "conteggi_ricerche": conteggi,
        "secondi": round(time.time() - t0),
    }
    with open("output/riepilogo.json", "w", encoding="utf-8") as f:
        json.dump(riepilogo, f, ensure_ascii=False, indent=2)
    with open("output/opportunita.json", "w", encoding="utf-8") as f:
        json.dump(opportunita, f, ensure_ascii=False, indent=1)
    with open("output/settore_altri_atti.json", "w", encoding="utf-8") as f:
        json.dump(intelligence, f, ensure_ascii=False, indent=1)
    with open("output/scartati_campione.json", "w", encoding="utf-8") as f:
        json.dump(scartati[:150], f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in riepilogo.items() if k != "conteggi_ricerche"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
