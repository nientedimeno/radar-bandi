"""Lettore della piattaforma ANAC di pubblicita legale (api/v0)."""
import time
from datetime import date, datetime, timezone

API = "https://pubblicitalegale.anticorruzione.it/api/v0"
DETTAGLIO = "https://pubblicitalegale.anticorruzione.it/bandi/"


def _it(d):
    return d.strftime("%d/%m/%Y")


def cerca(sessione, inizio, fine, keywords=None, cpv=None, max_pagine=15, size=100, log=print):
    """Restituisce gli atti grezzi che corrispondono a una parola chiave o a un CPV."""
    visti, risultati = set(), []
    token = None
    for pagina in range(max_pagine):
        p = {"dataPubblicazioneStart": _it(inizio), "dataPubblicazioneEnd": _it(fine), "page": pagina,
             "size": size, "sortField": "dataPubblicazione", "sortDirection": "desc",
             "atlasFuzzySearchEnabled": "false"}
        if keywords:
            p["keywords"] = keywords
        if cpv:
            p["cpv"] = cpv
        if token:
            p["paginationToken"] = token
        for tentativo in range(3):
            try:
                r = sessione.get(API + "/avvisi-full-text-search", params=p, timeout=90)
                break
            except Exception as e:  # noqa: BLE001
                log(f"  errore rete ({e.__class__.__name__}), riprovo")
                time.sleep(5)
        else:
            break
        if not r.ok:
            log(f"  {keywords or cpv}: stato {r.status_code} {r.text[:200]}")
            break
        contenuto = (r.json() or {}).get("content") or []
        nuovi = [a for a in contenuto if a.get("idAvviso") not in visti]
        for a in nuovi:
            visti.add(a.get("idAvviso"))
        risultati.extend(nuovi)
        totale = int(contenuto[0].get("count") or 0) if contenuto else 0
        if not nuovi or len(contenuto) < size or len(risultati) >= totale:
            break
        token = contenuto[-1].get("paginationToken")
        time.sleep(0.5)
    return risultati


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
        "lotti": lotti,
        "link_documenti": link_doc,
        "link_anac": DETTAGLIO + str(a.get("idAvviso")),
    }


def aperto(rec, oggi=None):
    """True se l'atto ha una scadenza futura (opportunita ancora aperta)."""
    oggi = oggi or datetime.now(timezone.utc)
    s = rec.get("scadenza")
    if not s:
        return False
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d >= oggi
    except ValueError:
        return False
