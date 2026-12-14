"""Lettore della piattaforma ANAC di pubblicita legale (api/v0)."""
import time
from datetime import date, datetime, timedelta, timezone

API = "https://pubblicitalegale.anticorruzione.it/api/v0"
DETTAGLIO = "https://pubblicitalegale.anticorruzione.it/bandi/"
LIMITE = 100  # risultati massimi restituiti da ANAC per singola ricerca


def _it(d):
    return d.strftime("%d/%m/%Y")


def _una_ricerca(sessione, inizio, fine, keywords=None, cpv=None, log=print):
    p = {"dataPubblicazioneStart": _it(inizio), "dataPubblicazioneEnd": _it(fine), "page": 0,
         "size": LIMITE, "sortField": "dataPubblicazione", "sortDirection": "desc",
         "atlasFuzzySearchEnabled": "false"}
    if keywords:
        p["keywords"] = keywords
    if cpv:
        p["cpv"] = cpv
    for _ in range(3):
        try:
            r = sessione.get(API + "/avvisi-full-text-search", params=p, timeout=90)
            if r.ok:
                return (r.json() or {}).get("content") or []
            log(f"  {keywords or cpv} {inizio}..{fine}: stato {r.status_code} {r.text[:150]}")
            if r.status_code < 500:
                return []
        except Exception as e:  # noqa: BLE001
            log(f"  errore rete ({e.__class__.__name__}), riprovo")
        time.sleep(4)
    return []


def cerca(sessione, inizio, fine, keywords=None, cpv=None, log=print, _troncati=None):
    """Ricerca completa: se un intervallo supera il limite di ANAC lo divide a meta, ricorsivamente."""
    risultati = _una_ricerca(sessione, inizio, fine, keywords, cpv, log)
    time.sleep(0.3)
    if len(risultati) < LIMITE:
        return risultati
    if inizio >= fine:
        log(f"  ATTENZIONE: '{keywords or cpv}' il {inizio} supera {LIMITE} risultati in un solo giorno")
        if _troncati is not None:
            _troncati.append(f"{keywords or cpv} {inizio}")
        return risultati
    meta = inizio + timedelta(days=(fine - inizio).days // 2)
    a = cerca(sessione, inizio, meta, keywords, cpv, log, _troncati)
    b = cerca(sessione, meta + timedelta(days=1), fine, keywords, cpv, log, _troncati)
    visti, uniti = set(), []
    for x in a + b:
        if x.get("idAvviso") not in visti:
            visti.add(x.get("idAvviso"))
            uniti.append(x)
    return uniti


def normalizza(a):
    """Riduce un atto ANAC ai campi utili."""
    tpl = ((a.get("templates") or [{}])[0] or {}).get("template") or {}
    meta = tpl.get("metadata") or {}
    sezioni = tpl.get("sections") or []
    ente, link_doc, lotti = "", "", []
    for s in sezioni:
        campi = s.get("fields") or {}
        if campi.get("soggetti_sa"):
            ente = campi["soggetti_sa"][0].get("denominazione_amministrazione", "")
        link_doc = link_doc or campi.get("documenti_di_gara_link") or ""
        for it in s.get("items") or []:
            lotti.append({
                "cig": it.get("cig"),
                "descrizione": it.get("descrizione"),
                "cpv": it.get("cpv"),
                "importo": it.get("valore_complessivo_stimato") or it.get("valore_affidamento") or it.get("importo"),
                "luogo_istat": it.get("luogo_istat"),
                "luogo_nuts": it.get("luogo_nuts"),
                "termine": it.get("termine_invito") or it.get("termine_ricezione") or it.get("termine_ricezione_offerte"),
                "link": it.get("documenti_di_gara_link"),
                "natura": it.get("natura_principale"),
                "aggiudicatari": [s.get("denominazione") for ag in (it.get("aggiudicatari_ad") or [])
                                  for s in (ag.get("soggetti") or []) if s.get("denominazione")],
            })
            link_doc = link_doc or it.get("documenti_di_gara_link") or ""
    scadenza = a.get("dataScadenza") or next((l["termine"] for l in lotti if l.get("termine")), None)
    importi = [l["importo"] for l in lotti if isinstance(l.get("importo"), (int, float))]
    return {
        "id": "anac-" + str(a.get("idAvviso")),
        "fonte": "ANAC pubblicita legale",
        "tipologia": a.get("tipologia"),
        "codice_scheda": a.get("codiceScheda"),
        "titolo": (meta.get("titolo") or meta.get("descrizione") or "").strip(),
        "descrizione": (meta.get("descrizione") or "").strip(),
        "ente": ente,
        "pubblicato": a.get("dataPubblicazione"),
        "scadenza": scadenza,
        "importo": sum(importi) if importi else None,
        "cig": [l["cig"] for l in lotti if l.get("cig")],
        "cpv": sorted({l["cpv"] for l in lotti if l.get("cpv")}),
        "luoghi": sorted({l["luogo_istat"] for l in lotti if l.get("luogo_istat")}),
        "aggiudicatari": sorted({x for l in lotti for x in l.get("aggiudicatari") or []}),
        "lotti": lotti,
        "link_documenti": link_doc,
        "link_anac": DETTAGLIO + str(a.get("idAvviso")),
    }


def _data(s):
    s = (s or "").strip()
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        try:
            d = datetime.fromisoformat(s[:10] + "T23:59:00")
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d


def aperto(rec, oggi=None):
    """True se l'atto ha una scadenza futura (opportunita ancora aperta)."""
    oggi = oggi or datetime.now(timezone.utc)
    d = _data(rec.get("scadenza"))
    return bool(d and d >= oggi)
