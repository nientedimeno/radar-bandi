"""Filtro AI: Claude valuta se ogni atto e pertinente al profilo di Nientedimeno."""
import json
import os
import time

import requests

from radar.profilo import CATEGORIE, PROFILO, REGOLE

URL = "https://api.anthropic.com/v1/messages"
MODELLI = [m for m in [os.environ.get("RADAR_MODELLO"), "claude-haiku-5-5", "claude-sonnet-5-5"] if m]


class ErroreAI(RuntimeError):
    pass


def chiama(prompt, max_tokens=6000, log=print):
    chiave = os.environ.get("ANTHROPIC_API_KEY")
    if not chiave:
        raise ErroreAI("ANTHROPIC_API_KEY non impostata nei Secrets")
    ultimo = ""
    for modello in MODELLI:
        for tentativo in range(4):
            try:
                r = requests.post(URL, timeout=240, headers={
                    "x-api-key": chiave, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                    json={"model": modello, "max_tokens": max_tokens,
                          "messages": [{"role": "user", "content": prompt}]})
            except Exception as e:  # noqa: BLE001
                ultimo = str(e)
                time.sleep(8 * (tentativo + 1))
                continue
            if r.status_code == 200:
                return "".join(b.get("text", "") for b in r.json().get("content", []))
            ultimo = f"{modello}: {r.status_code} {r.text[:300]}"
            if r.status_code in (429, 500, 502, 503, 529):
                time.sleep(15 * (tentativo + 1))
                continue
            log("  AI " + ultimo)
            break
    raise ErroreAI(ultimo or "nessun modello disponibile")


def _estrai_json(testo):
    a, b = testo.find("["), testo.rfind("]")
    if a < 0 or b < 0:
        raise ValueError("risposta senza JSON")
    return json.loads(testo[a:b + 1])


def _scheda(rec):
    return {
        "id": rec["id"],
        "tipologia": rec.get("tipologia"),
        "ente": rec.get("ente"),
        "oggetto": (rec.get("titolo") or "")[:700],
        "descrizione": (rec.get("descrizione") or "")[:700],
        "lotti": [(l.get("descrizione") or "")[:300] for l in (rec.get("lotti") or [])[:6]],
        "cpv": rec.get("cpv"),
        "importo": rec.get("importo"),
    }


def classifica(record, cache, dimensione=25, massimo=4000, log=print):
    """Aggiunge rec['ai'] a ogni record; usa e aggiorna la cache {id: esito}."""
    da_fare = [r for r in record if r["id"] not in cache][:massimo]
    log(f"  AI: {len(record) - len(da_fare)} gia in cache, {len(da_fare)} da valutare")
    for i in range(0, len(da_fare), dimensione):
        blocco = da_fare[i:i + dimensione]
        prompt = (
            "Sei l'analista gare di un'agenzia eventi. Per ogni atto pubblico qui sotto decidi se e pertinente "
            "al profilo aziendale, applicando le regole.\n\nPROFILO:\n" + PROFILO + "\n\nREGOLE:\n" + REGOLE +
            "\n\nCategorie ammesse: " + ", ".join(CATEGORIE) +
            "\n\nRispondi SOLO con un array JSON, un oggetto per atto, nello stesso ordine, con i campi: "
            '{"id": str, "pertinente": bool, "categoria": str, "punteggio": int 0-100 (quanto e adatto a Nientedimeno), '
            '"motivo": str (max 20 parole, in italiano)}.\n\nATTI:\n' +
            json.dumps([_scheda(r) for r in blocco], ensure_ascii=False)
        )
        try:
            esiti = _estrai_json(chiama(prompt, log=log))
        except ErroreAI:
            raise
        except Exception as e:  # noqa: BLE001
            log(f"  AI blocco {i // dimensione}: risposta non valida ({e}), salto")
            continue
        for e in esiti:
            if isinstance(e, dict) and e.get("id"):
                cache[e["id"]] = {k: e.get(k) for k in ("pertinente", "categoria", "punteggio", "motivo")}
        log(f"  AI blocco {i // dimensione + 1}/{(len(da_fare) + dimensione - 1) // dimensione} fatto")
    for r in record:
        r["ai"] = cache.get(r["id"])
    return record
