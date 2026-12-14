"""Mappa Comune -> Regione dall'elenco ufficiale ISTAT."""
import csv
import io
import unicodedata

import requests

URL = "https://www.istat.it/storage/codici-unita-amministrative/Elenco-comuni-italiani.csv"


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return " ".join(s.upper().replace("'", " ").replace("-", " ").split())


def carica(sessione):
    r = sessione.get(URL, timeout=90)
    r.raise_for_status()
    testo = r.content.decode("latin-1")
    lettore = csv.reader(io.StringIO(testo), delimiter=";")
    intest = next(lettore)
    i_com = next(i for i, h in enumerate(intest) if h.strip().lower().startswith("denominazione in italiano"))
    i_reg = next(i for i, h in enumerate(intest) if "regione" in h.lower() and "denominazione" in h.lower())
    mappa = {}
    for riga in lettore:
        if len(riga) > max(i_com, i_reg):
            mappa[norm(riga[i_com])] = riga[i_reg].strip()
    # province e capoluoghi spesso indicati come nome comune: gia inclusi
    return mappa
