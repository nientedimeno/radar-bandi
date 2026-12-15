"""Esegue il censimento dei Comuni se manca o se e piu vecchio di 30 giorni."""
import json
import os
import time

from radar import censimento, config

FILE = "output/comuni.json"
RIEP = "output/comuni_riepilogo.json"


def serve():
    if os.environ.get("CENSIMENTO") == "1" or not os.path.exists(RIEP):
        return True
    try:
        with open(RIEP, encoding="utf-8") as f:
            return time.time() - json.load(f).get("timestamp", 0) > 30 * 86400
    except Exception:  # noqa: BLE001
        return True


def esegui(S, mappa):
    if not serve():
        print("Censimento Comuni: aggiornato, salto")
        return
    print("Censimento Comuni: avvio")
    try:
        risultati, riepilogo = censimento.esegui(S, mappa, config.REGIONI)
    except Exception as e:  # noqa: BLE001
        print(f"Censimento Comuni: errore {e}")
        return
    riepilogo["timestamp"] = time.time()
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump(risultati, f, ensure_ascii=False, indent=1)
    with open(RIEP, "w", encoding="utf-8") as f:
        json.dump(riepilogo, f, ensure_ascii=False, indent=2)
    print("Censimento Comuni:", json.dumps({k: v for k, v in riepilogo.items() if k != "domini_albo"}, ensure_ascii=False))
