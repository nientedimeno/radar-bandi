"""Mappa Comune -> Regione (e sigla provincia) dall'elenco ufficiale ISTAT."""
import csv
import io
import unicodedata

URL = "https://www.istat.it/storage/codici-unita-amministrative/Elenco-comuni-italiani.csv"
PROVINCE = {}  # nome comune normalizzato -> sigla provincia


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return " ".join(s.upper().replace("'", " ").replace("-", " ").replace(".", " ").split())


def carica(sessione):
    r = sessione.get(URL, timeout=90)
    r.raise_for_status()
    testo = r.content.decode("latin-1")
    lettore = csv.reader(io.StringIO(testo), delimiter=";")
    intest = next(lettore)
    low = [h.strip().lower() for h in intest]
    i_com = next(i for i, h in enumerate(low) if h.startswith("denominazione in italiano"))
    i_reg = next(i for i, h in enumerate(low) if "regione" in h and "denominazione" in h)
    i_sig = next((i for i, h in enumerate(low) if "sigla automobilistica" in h), None)
    mappa = {}
    for riga in lettore:
        if len(riga) > max(i_com, i_reg):
            k = norm(riga[i_com])
            mappa[k] = riga[i_reg].strip()
            if i_sig is not None and len(riga) > i_sig:
                PROVINCE[k] = riga[i_sig].strip()
    return mappa


def regione_da_nome_ente(ente, mappa):
    """Prova a ricavare la citta dal nome di un ente (es. 'Universita degli Studi di Messina')."""
    e = norm(ente)
    for sep in (" DI ", " DEL ", " DELLA ", " DELLE ", " DEI "):
        if sep in e:
            coda = e.rsplit(sep, 1)[1].split()
            for n in (3, 2, 1):
                if len(coda) >= n:
                    r = mappa.get(" ".join(coda[:n]))
                    if r:
                        return r
    parole = e.split()
    for n in (3, 2, 1):
        if len(parole) >= n:
            r = mappa.get(" ".join(parole[-n:]))
            if r and len(" ".join(parole[-n:])) > 4:
                return r
    return None
