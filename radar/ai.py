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


def chiama(prompt, max_tokens=16000, log=print):
    chiave = os.environ.get("ANTHROPIC_API_KEY")
    if not chiave:
        raise ErroreAI("ANTHROPIC_API_KEY non impostata nei Secrets")
    ultimo = ""
    for modello in MODELLI:
        for tentativo in range(5):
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
                j = r.json()
                testo = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
                if j.get("stop_reason") not in ("end_turn", "stop_sequence"):
                    log(f"  AI stop_reason={j.get('stop_reason')} ({len(testo)} caratteri)")
                return testo
            ultimo = f"{modello}: {r.status_code} {r.text[:300]}"
            if r.status_code in (429, 500, 502, 503, 529):
                attesa = int(r.headers.get("retry-after") or 0) or 15 * (tentativo + 1)
                log(f"  AI {r.status_code}, attendo {attesa}s")
                time.sleep(min(attesa, 120))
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
        "oggetto": (rec.get("titolo") or "")[:600],
        "descrizione": (rec.get("descrizione") or "")[:600] if rec.get("descrizione") != rec.get("titolo") else "",
        "lotti": [(l.get("descrizione") or "")[:250] for l in (rec.get("lotti") or [])[:5]],
        "cpv": rec.get("cpv"),
        "importo": rec.get("importo"),
    }


def _prompt(blocco):
    return (
        "Sei l'analista gare di un'agenzia eventi. Per ogni atto pubblico qui sotto decidi se e pertinente "
        "al profilo aziendale, applicando le regole.\n\nPROFILO:\n" + PROFILO + "\n\nREGOLE:\n" + REGOLE +
        "\n\nCategorie ammesse: " + ", ".join(CATEGORIE) +
        "\n\nRispondi SOLO con un array JSON valido (niente testo prima o dopo), un oggetto per atto, "
        'nello stesso ordine, con i campi: {"id": str, "pertinente": bool, "categoria": str, '
        '"punteggio": int 0-100 (quanto e adatto a Nientedimeno), "opportunita": bool (true se l\'atto invita '
        'operatori economici a partecipare ed e quindi ancora un\'occasione: bando, avviso pubblico, manifestazione '
        'd\'interesse, indagine di mercato, avviso esplorativo, RdO; false se e un affidamento, una determina, '
        'un\'aggiudicazione, una liquidazione o un esito gia conclusi), "motivo": str (max 15 parole, in italiano, '
        'senza virgolette doppie)}.\n\nATTI:\n' +
        json.dumps([_scheda(r) for r in blocco], ensure_ascii=False)
    )



def classifica(record, cache, salva=None, dimensione=20, tempo_max=55 * 60, log=print):
    """Aggiunge rec['ai'] a ogni record. Salva la cache dopo ogni blocco; si ferma dopo tempo_max secondi.
    Restituisce il numero di atti rimasti da valutare."""
    t0 = time.time()
    da_fare = [r for r in record if r["id"] not in cache]
    log(f"  AI: {len(record) - len(da_fare)} gia in cache, {len(da_fare)} da valutare")
    blocchi = (len(da_fare) + dimensione - 1) // dimensione
    def valuta(blocco, profondita=0):
        try:
            esiti = _estrai_json(chiama(_prompt(blocco), log=log))
        except ErroreAI:
            raise
        except Exception as e:  # noqa: BLE001
            if len(blocco) > 1 and profondita < 2:
                meta = len(blocco) // 2
                log(f"  AI: risposta non valida ({e}), riprovo in due meta da {meta}")
                valuta(blocco[:meta], profondita + 1)
                valuta(blocco[meta:], profondita + 1)
            else:
                log(f"  AI: risposta non valida ({e}) anche su blocco piccolo, salto {len(blocco)} atti")
            return
        for e in esiti:
            if isinstance(e, dict) and e.get("id") and isinstance(e.get("pertinente"), bool):
                cache[e["id"]] = {k: e.get(k) for k in ("pertinente", "categoria", "punteggio", "opportunita", "motivo")}

    for n, i in enumerate(range(0, len(da_fare), dimensione), start=1):
        if time.time() - t0 > tempo_max:
            log("  AI: tempo massimo raggiunto, riprendo al prossimo giro")
            break
        valuta(da_fare[i:i + dimensione])
        if salva:
            salva()
        log(f"  AI blocco {n}/{blocchi} fatto ({round(time.time() - t0)}s)")
    for r in record:
        r["ai"] = cache.get(r["id"])
    return sum(1 for r in record if r["ai"] is None)
