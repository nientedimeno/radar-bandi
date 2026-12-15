"""Pubblica lo stato di avanzamento nel repository durante il giro (output/progresso.txt)."""
import subprocess
import time
from datetime import datetime, timezone

_ultimo = [0.0]
_righe = []


def segna(msg, forza=False, ogni=150):
    riga = f"{datetime.now(timezone.utc).strftime('%H:%M:%S')} UTC  {msg}"
    print(riga, flush=True)
    _righe.append(riga)
    if not forza and time.time() - _ultimo[0] < ogni:
        return
    _ultimo[0] = time.time()
    try:
        with open("output/progresso.txt", "w", encoding="utf-8") as f:
            f.write("\n".join(_righe[-200:]) + "\n")
        cmd = ("git config user.name radar-bot && git config user.email radar-bot@users.noreply.github.com && "
               "git add output/progresso.txt && (git diff --cached --quiet || git commit -q -m 'Avanzamento radar') && "
               "git pull -q --rebase origin main && git push -q")
        subprocess.run(cmd, shell=True, timeout=60, capture_output=True)
    except Exception:  # noqa: BLE001
        pass
