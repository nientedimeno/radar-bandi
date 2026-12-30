"""Radar bandi - esecuzione: raccolta ANAC + MEPA, filtro regioni, pre-filtro, filtro AI, mercato."""
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone

import requests

from radar import ai, albo, anac, config, istat, main_censimento, mepa, sonda

sys.stdout.reconfigure(line_buffering=True)

S = requests.Session()
S.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "it-IT,it;q=0.9",
})

GIORNI = int(os.environ.get("RADAR_GIORNI", "30"))
CACHE_AI = "output/ai_cache.json"


def regione_di(rec, mappa):
    for luogo in rec.get("luoghi") or []:
        r = mappa.get(istat.norm(luogo))
        if r:
            return r
    ente = istat.norm(rec.get("ente"))
    for prefisso in ("COMUNE DI ", "CITTA DI ", "COMUNE ", "CITTA METROPOLITANA DI ", "PROVINCIA DI "):
        if ente.startswith(prefisso):
            r = mappa.get(ente[len(prefisso):].strip())
            if r:
                return r
    return istat.regione_da_nome_ente(rec.get("ente"), mappa)


def prefiltro(rec):
    testo = " ".join([rec.get("titolo") or "", rec.get("descrizione") or "",
                      " ".join(l.get("descrizione") or "" for l in rec.get("lotti") or []),
                      " ".join(rec.get("cpv") or []), str(rec.get("categoria_mepa") or "")]).lower()
    escl = [e for e in config.ESCLUSIONI if e in testo]
    pos = [p for p in config.POSITIVI if p in testo]
    return pos, escl


def carica_json(percorso, vuoto):
    try:
        with open(percorso, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return vuoto


def salva(percorso, dati, indent=1):
    with open(percorso, "w", encoding="utf-8") as f:
        json.dump(dati, f, ensure_ascii=False, indent=indent)


def _ordine(r):
    try:
        giorno = datetime.fromisoformat((r.get("pubblicato") or "2000-01-01")[:10]).toordinal()
    except ValueError:
        giorno = 0
    return (not r["aperto"], -giorno)


def main():
    t0 = time.time()
    os.makedirs("output", exist_ok=True)
    fine = date.today()
    inizio = fine - timedelta(days=GIORNI)
    print(f"Periodo: {inizio} -> {fine}")

    try:
        sonda.esegui()
    except Exception as e:  # noqa: BLE001
        print(f"Sonda: errore {e}")
    mappa = istat.carica(S)
    print(f"Comuni ISTAT caricati: {len(mappa)}")
    main_censimento.esegui(S, mappa)

    # --- ANAC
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
    for cf, nome in getattr(config, "ENTI_ANAC", {}).items():
        res = anac.cerca(S, inizio, fine, keywords=cf, _troncati=troncati)
        conteggi[f"ente:{nome}"] = len(res)
        for a in res:
            grezzi[a.get("idAvviso")] = a
    print(f"ANAC: atti unici raccolti in Italia: {len(grezzi)}")
    record = [anac.normalizza(a) for a in grezzi.values()]

    # --- MEPA RdO aperte
    stato_mepa = "ok"
    mepa_rec = []
    try:
        grezzi_mepa = mepa.leggi_rdo(S)
        salva("output/mepa_campione_grezzo.json", grezzi_mepa[:5], indent=2)
        mepa_rec = [mepa.normalizza(b) for b in grezzi_mepa]
    except Exception as e:  # noqa: BLE001
        stato_mepa = f"errore: {e}"
        print("MEPA " + stato_mepa)

    # --- Albi pretori dei Comuni
    regioni_albi = {x.strip() for x in os.environ.get("ALBO_REGIONI", "Campania").split(",") if x.strip()}
    albo_rec, riep_albi = [], {}
    try:
        albo_rec, riep_albi = albo.esegui(regioni_albi)
    except Exception as e:  # noqa: BLE001
        riep_albi = {"errore": str(e)[:300]}
        print("Albi errore:", e)

    # Storico degli atti d'albo: molti albi mostrano solo le ultime pagine, ma il radar gira ogni giorno.
    # Tengo gli atti visti nei giorni scorsi finche' sono ancora in pubblicazione (o per 21 giorni se senza data).
    try:
        from datetime import date as _d, timedelta as _td
        oggi = _d.today().isoformat()
        limite = (_d.today() - _td(days=21)).isoformat()
        try:
            storico = json.load(open("output/albi_storico.json", encoding="utf-8"))
        except Exception:  # noqa: BLE001
            storico = {}
        for r in albo_rec:
            storico[r["id"]] = {**r, "visto": oggi}
        storico = {k: v for k, v in storico.items()
                   if (v.get("scadenza") and v["scadenza"] >= oggi) or (not v.get("scadenza") and v.get("visto", "") >= limite)}
        with open("output/albi_storico.json", "w", encoding="utf-8") as f:
            json.dump(storico, f, ensure_ascii=False)
        albo_rec = list(storico.values())
    except Exception as e:  # noqa: BLE001
        print("Storico albi errore:", e)

    # --- Solo copertura (senza AI) per le regioni in config/albo_copertura.txt: misura quali albi si leggono
    if os.path.exists("config/albo_copertura.txt"):
        regioni_cop = {x.strip() for x in open("config/albo_copertura.txt", encoding="utf-8")
                       if x.strip() and not x.startswith("#")}
        if regioni_cop:
            try:
                _, riep_cop = albo.esegui(regioni_cop, nome="albi_regioni")
                with open("output/albi_regioni_riepilogo.json", "w", encoding="utf-8") as f:
                    json.dump(riep_cop, f, ensure_ascii=False, indent=1)
            except Exception as e:  # noqa: BLE001
                print("Copertura regioni errore:", e)

    # --- Portali regionali (gare telematiche, bandi e avvisi di Regioni e agenzie): per ora solo lettura, senza AI
    try:
        tutte = {"Campania", "Puglia", "Lazio", "Basilicata", "Calabria", "Molise", "Abruzzo"}
        reg_rec, riep_reg = albo.esegui(tutte, nome="enti_regionali", comuni=albo.enti_regionali(tutte))
        with open("output/enti_regionali_riepilogo.json", "w", encoding="utf-8") as f:
            json.dump(riep_reg, f, ensure_ascii=False, indent=1)
        with open("output/enti_regionali_atti.json", "w", encoding="utf-8") as f:
            json.dump(reg_rec, f, ensure_ascii=False, indent=1)
    except Exception as e:  # noqa: BLE001
        print("Portali regionali errore:", e)

    nelle_regioni = list(albo_rec)
    for rec in record:
        rec["regione"] = regione_di(rec, mappa)
        if rec["regione"] in config.REGIONI:
            rec["segnali"], rec["esclusioni"] = prefiltro(rec)
            rec["aperto"] = anac.aperto(rec)
            nelle_regioni.append(rec)
    mepa_regioni = 0
    for rec in mepa_rec:
        rec["regione"] = regione_di(rec, mappa)
        # RdO aperte: tengo quelle delle 7 regioni e quelle con regione non riconosciuta
        if rec["regione"] in config.REGIONI or rec["regione"] is None:
            rec["segnali"], rec["esclusioni"] = prefiltro(rec)
            titolo = (rec.get("titolo") or "").lower() + " " + (rec.get("descrizione") or "").lower()
            if not any(f in titolo for f in config.MEPA_FORTI):
                rec["segnali"] = []
            rec["aperto"] = True
            nelle_regioni.append(rec)
            mepa_regioni += 1

    candidati = sorted([r for r in nelle_regioni if r["segnali"] and not r["esclusioni"]], key=_ordine)
    print(f"MEPA candidati dopo pre-filtro: {sum(1 for r in candidati if r['fonte'].startswith('MEPA'))}")
    print(f"Nelle 7 regioni (ANAC + MEPA): {len(nelle_regioni)}, candidati dopo pre-filtro: {len(candidati)}")

    cache = carica_json(CACHE_AI, {})
    stato_ai, in_attesa = "ok", 0
    try:
        in_attesa = ai.classifica(candidati, cache, salva=lambda: salva(CACHE_AI, cache, indent=0),
                                  tempo_max=max(120, 75 * 60 - (time.time() - t0)))
    except ai.ErroreAI as e:
        stato_ai = f"errore: {e}"
        print("  AI " + stato_ai)
        for r in candidati:
            r["ai"] = cache.get(r["id"])
        in_attesa = sum(1 for r in candidati if r["ai"] is None)
    salva(CACHE_AI, cache, indent=0)

    def pertinente(r):
        return True if r.get("ai") is None else bool(r["ai"].get("pertinente"))

    def e_opportunita(r):
        if r["fonte"] == "Albo pretorio":
            return pertinente(r) and (r.get("ai") is None or bool(r["ai"].get("opportunita")))
        return r["aperto"] and pertinente(r)

    def e_mercato(r):
        if not (r.get("ai") and r["ai"].get("pertinente")):
            return False
        if r["fonte"] == "Albo pretorio":
            return not r["ai"].get("opportunita")
        return not r["aperto"]

    opportunita = sorted([r for r in candidati if e_opportunita(r)], key=lambda r: r.get("scadenza") or "9999")
    mercato = sorted([r for r in candidati if e_mercato(r)], key=lambda r: r.get("pubblicato") or "", reverse=True)
    scartati_ai = [r for r in candidati if r.get("ai") and not r["ai"].get("pertinente")]

    riepilogo = {
        "eseguito": datetime.now(timezone.utc).isoformat(),
        "periodo": [inizio.isoformat(), fine.isoformat()],
        "atti_anac_italia": len(record),
        "mepa": stato_mepa,
        "mepa_rdo_aperte_italia": len(mepa_rec),
        "mepa_rdo_regioni_o_nd": mepa_regioni,
        "nelle_7_regioni": len(nelle_regioni),
        "candidati_prefiltro": len(candidati),
        "filtro_ai": stato_ai,
        "ai_in_attesa": in_attesa,
        "albi": riep_albi,
        "opportunita_aperte": len(opportunita),
        "opportunita_per_fonte": {f: sum(1 for r in opportunita if r["fonte"] == f) for f in {r["fonte"] for r in opportunita}},
        "mercato_affidamenti_pertinenti": len(mercato),
        "scartati_dall_ai": len(scartati_ai),
        "opportunita_per_regione": {g: sum(1 for r in opportunita if r["regione"] == g) for g in sorted(config.REGIONI)},
        "mercato_per_regione": {g: sum(1 for r in mercato if r["regione"] == g) for g in sorted(config.REGIONI)},
        "ricerche_troncate": troncati,
        "conteggi_ricerche": conteggi,
        "secondi": round(time.time() - t0),
    }
    salva("output/riepilogo.json", riepilogo, indent=2)
    salva("output/opportunita.json", opportunita)
    salva("output/mercato.json", mercato)
    salva("output/scartati_ai_campione.json", scartati_ai[:200])
    for vecchio in ("output/settore_altri_atti.json", "output/scartati_campione.json", "output/diag_mepa.json"):
        if os.path.exists(vecchio):
            os.remove(vecchio)
    print(json.dumps({k: v for k, v in riepilogo.items() if k != "conteggi_ricerche"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
