"""Vetrina pubblica MEPA: RdO aperte (visibili senza login)."""
import time

BASE = "https://www.acquistinretepa.it"
SERVIZIO = BASE + "/publicservices/vetrineservices/getAltriBandiRdoAperte"
VETRINA = BASE + "/opencms/opencms/vetrina_bandi.html?filter=RDO"
INTEST = {"Content-Type": "application/json", "Origin": BASE, "Referer": VETRINA}


def _pagina(sessione, n, per_pagina):
    corpo = {"isArchive": False, "idt": "", "orderBy": {"campo": "dataPubblicazione", "verso": "desc"},
             "paginazione": {"pagina": n, "itemPagina": per_pagina},
             "strumento": [{"id": "RDO", "label": "RDO APERTE"}], "categoria": [], "stato": [], "tempo": {}}
    r = sessione.post(SERVIZIO, json=corpo, timeout=45, headers=INTEST)
    r.raise_for_status()
    j = r.json()
    payload = j.get("payload") or {}
    if str((j.get("result") or {}).get("exitCode")) != "200":
        raise RuntimeError(f"MEPA: {j.get('result')}")
    totale = ((payload.get("filters") or {}).get("paginazione") or {}).get("totaleIniziative")
    return payload.get("elencoBandi") or [], totale


def leggi_rdo(sessione, per_pagina=50, max_pagine=40, tempo_max=8 * 60, log=print):
    tutti, visti = [], set()
    totale = None
    t0 = time.time()
    for n in range(1, max_pagine + 1):
        if time.time() - t0 > tempo_max:
            log("MEPA: tempo massimo di lettura raggiunto")
            break
        try:
            elenco, tot = _pagina(sessione, n, per_pagina)
        except Exception as e:  # noqa: BLE001
            log(f"MEPA pagina {n}: {e}")
            break
        totale = totale or tot
        nuovi = [b for b in elenco if b.get("idBando") not in visti]
        for b in nuovi:
            visti.add(b.get("idBando"))
        tutti.extend(nuovi)
        if not nuovi or len(elenco) < per_pagina or (totale and len(tutti) >= int(totale)):
            break
        log(f"  MEPA pagina {n}: {len(elenco)} RdO")
        time.sleep(0.5)
    log(f"MEPA RdO aperte lette: {len(tutti)} (totale dichiarato: {totale})")
    return tutti


def _campo(b, *chiavi):
    for k in chiavi:
        if b.get(k) not in (None, ""):
            return b[k]
    for k, v in b.items():
        if any(c.lower() in k.lower() for c in chiavi) and v not in (None, ""):
            return v
    return None


def _data(v):
    if v is None:
        return None
    if isinstance(v, (int, float)) and v > 10**11:
        from datetime import datetime, timezone
        return datetime.fromtimestamp(v / 1000, tz=timezone.utc).isoformat()
    return str(v)


def normalizza(b):
    ente = _campo(b, "enteCommittente", "stazioneAppaltante") or ""
    valore = _campo(b, "valore")
    try:
        valore = float(str(valore).replace(",", ".")) if valore not in (None, "") else None
    except ValueError:
        valore = None
    titolo = (_campo(b, "titoloBando") or "").strip()
    return {
        "id": "mepa-" + str(b.get("idBando")),
        "fonte": "MEPA RdO aperte",
        "tipologia": "RDO_APERTA_MEPA",
        "titolo": titolo,
        "descrizione": (_campo(b, "descrizioneBando") or "").strip(),
        "ente": ente,
        "pubblicato": _data(_campo(b, "dataPubblicazione", "dataInizio")),
        "scadenza": _data(_campo(b, "dataScadenza", "dataFine", "termine", "scadenza")),
        "importo": valore,
        "cig": [],
        "cpv": [],
        "luoghi": [],
        "lotti": [],
        "categoria_mepa": _campo(b, "categoria", "categorie", "bando"),
        "link_documenti": VETRINA,
        "link_anac": None,
        "id_mepa": b.get("idBando"),
    }
