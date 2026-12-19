"""Lettore generico degli albi pretori comunali.

Per ogni Comune apre la pagina dell'albo trovata dal censimento, se serve segue un link
verso l'elenco degli atti, estrae le righe (oggetto, date, link) e tiene quelle con
segnali del settore eventi. La valutazione finale la fa il filtro AI."""
import hashlib
import html as _html
import os
import threading
import json
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import parse_qs, urljoin, urlparse

import requests

from radar import config, progresso
from radar.censimento import UA, _famiglia, _scarica

TEMPO_TOTALE = 15 * 60
DATA = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](20\d{2})\b")
BLOCCHI = re.compile(r"<(tr|li|article)\b[^>]*>(.*?)</\1>", re.I | re.S)
HREF = re.compile(r'href\s*=\s*["\']([^"\'#]+)["\']', re.I)
ANCORE = re.compile(r'<a\b[^>]*?href\s*=\s*["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', re.I | re.S)
SEGUI = re.compile(r"albo|consulta|elenco|atti in pubblicazione|pubblicazioni|in corso|visualizza|ricerca atti", re.I)

SETTORE = [re.compile(p) for p in [
    r"\beventi?\b", r"animazion", r"spettacol", r"intratteniment", r"festival", r"concert",
    r"scenograf", r"artisti di strada", r"\bnatal", r"capodanno", r"carnevale", r"gonfiabil",
    r"service audio", r"impiant\w* (audio|di amplificazione)", r"amplificazione", r"luminari",
    r"\bpalco", r"convention", r"congress", r"cerimoni", r"premiazion", r"rassegna",
    r"manifestazioni? (culturali|natalizi|estiv|turistic|ricreativ)", r"segreteria organizzativa",
    r"street marketing", r"promozione turistica", r"notte bianca", r"\bparata", r"musical",
    r"teatral", r"\bdj\b", r"\bband\b", r"\bfuochi\b", r"\bsagra", r"estate (in|a|20)",
]]


# Al massimo 2 richieste contemporanee per fornitore (Halley, Urbi...): il primo giro a 32 thread
# ha fatto scattare i blocchi dei server condivisi.
_SEMAFORI = {}
_LOCK = threading.Lock()


def _host(url):
    h = urlparse(url).netloc.lower()
    fam = _famiglia(h)
    return h if fam == "sito del comune" else fam


def _get(S, url):
    url = _html.unescape(url)
    chiave = _host(url)
    with _LOCK:
        sem = _SEMAFORI.setdefault(chiave, threading.Semaphore(2))
    for tentativo in range(2):
        with sem:
            try:
                ris = _scarica(S, url)
                time.sleep(0.3)
                return ris
            except (requests.ConnectionError, requests.Timeout):
                if tentativo:
                    raise
        time.sleep(4)


def _ritocca(url):
    """Corregge gli indirizzi noti che portano a una pagina ponte."""
    url = _html.unescape(url)
    if "redirect.html?F=MC09" in url:  # Halley e-gov: il ponte porta all'albo standard
        return urljoin(url, "/mc/mc_p_ricerca.php")
    return url


def _testo(html):
    t = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.I | re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    t = (t.replace("&nbsp;", " ").replace("&amp;", "&").replace("&#39;", "'").replace("&quot;", '"')
          .replace("&agrave;", "a").replace("&egrave;", "e").replace("&eacute;", "e").replace("&igrave;", "i")
          .replace("&ograve;", "o").replace("&ugrave;", "u").replace("&rsquo;", "'"))
    t = _html.unescape(t)
    return re.sub(r"\s+", " ", t).strip()


def _righe(html, base):
    out = []
    for _, blocco in BLOCCHI.findall(html):
        if "<tr" in blocco.lower() or "<li" in blocco.lower():
            continue  # contenitore: le righe interne vengono lette a parte
        testo = _testo(blocco)
        if not (25 <= len(testo) <= 1500):
            continue
        link = [urljoin(base, h.strip()) for h in HREF.findall(blocco)]
        date = ["%02d/%02d/%s" % (int(g), int(m), a) for g, m, a in DATA.findall(testo)]
        out.append({"testo": testo, "link": link[:3], "date": date})
    if len([r for r in out if r["date"]]) < 3:
        out += _schede(html, base)
    return out


CARD = re.compile(r'class="card-body[^"]*"', re.I)
CARD_TITOLO = re.compile(r'card-title[^>]*>\s*(?:<a[^>]*href="([^"]+)"[^>]*>)?(.*?)</', re.I | re.S)


def _schede(html, base):
    """Schede del modello 'Comuni Italia' (Designers Italia): categoria, data, titolo, descrizione."""
    out = []
    pezzi = CARD.split(html)
    for pezzo in pezzi[1:]:
        pezzo = pezzo.split(">", 1)[-1][:2500]
        pezzo = pezzo[:pezzo.rfind("<")] if "<" in pezzo else pezzo
        t = CARD_TITOLO.search(pezzo)
        if not t:
            continue
        testo = _testo(pezzo)
        date = ["%02d/%02d/%s" % (int(g), int(m), a) for g, m, a in DATA.findall(testo)]
        if not date or not (20 <= len(testo) <= 1500):
            continue
        link = [urljoin(base, _html.unescape(t.group(1)))] if t.group(1) else []
        out.append({"testo": testo, "link": link, "date": date})
    return out


def _con_date(righe):
    return [r for r in righe if r["date"]]


# --- Urbi (cloud.urbi.it, asp.urbi.it): l'elenco arriva da una POST, non dalla pagina
URBI_RIGA = re.compile(r"<tr>(.*?)</tr>", re.S)
URBI_DATE = re.compile(r"in pubblicazione dal (\d\d)-(\d\d)-(\d{4}) al (\d\d)-(\d\d)-(\d{4})")


def _post(S, url, dati, timeout=(8, 30)):
    chiave = _host(url)
    with _LOCK:
        sem = _SEMAFORI.setdefault(chiave, threading.Semaphore(2))
    with sem:
        r = S.post(url, files={k: (None, v) for k, v in dati.items()}, timeout=timeout)
        time.sleep(0.3)
        return r


def _urbi(S, url):
    p = urlparse(_html.unescape(url))
    db = (parse_qs(p.query).get("DB_NAME") or [None])[0]
    if not db:
        raise ValueError("Urbi senza DB_NAME")
    base = f"{p.scheme}://{p.netloc}{p.path.rsplit('/', 1)[0]}/ur1ME001.sto"
    pagina = f"{base}?DB_NAME={db}&w3cbt=S"
    stato, _, html = _get(S, pagina)
    radici = re.findall(r'data-w3cbt-treeview-item="(\d+)" data-w3cbt-treeview-item-type="1"', html) or ["1"]
    righe = []
    for radice in list(dict.fromkeys(radici))[:3]:
        dati = {"OpenTreeSel": radice, "OpenTree": radice, "OpenTreeText": "albo", "Archivio": "",
                "DB_NAME": db, "w3cbt": "S", "Stepper_StepAttivo": "1", "Stepper_NextStep": "2"}
        _post(S, f"{base}?StwEvent=910001&DB_NAME={db}&w3cbt=S", dati)
        r = _post(S, f"{base}?DB_NAME={db}&w3cbt=S&StwEvent=9100030"
                     "&ElencoPubblicazioni_DimensionePagina=500&ElencoPubblicazioni_PaginaCorrente=1", dati)
        for blocco in URBI_RIGA.findall(r.text):
            d = URBI_DATE.search(blocco)
            if not d:
                continue
            forti = [_testo(x) for x in re.findall(r"<strong>(.*?)</strong>", blocco, re.S)]
            oggetto = forti[-1] if forti else _testo(blocco)
            tipo = forti[1].split("/")[-1] if len(forti) > 2 else ""
            g1, m1, a1, g2, m2, a2 = d.groups()
            righe.append({"testo": (oggetto + (" [" + tipo + "]" if tipo else ""))[:1500], "link": [pagina],
                          "date": [f"{g1}/{m1}/{a1}", f"{g2}/{m2}/{a2}"]})
    return stato, pagina, righe


# --- JCityGov (trasparenza-valutazione-merito.it e simili): l'elenco sta in data-mainurl
JCITY = re.compile(r'data-resource="Albo pretorio"[^>]*?data-mainurl="([^"]+)"', re.I | re.S)


def _jcity(S, finale, html):
    m = JCITY.search(html)
    if not m:
        m = re.search(r'data-mainurl="(/web/[^"]*papca[^"]*)"', html)
    if not m:
        return None
    u = urljoin(finale, _html.unescape(m.group(1)))
    stato, f2, h2 = _get(S, u)
    righe = _righe(h2, f2)
    # pagine successive dell'elenco, se ci sono
    for href in list(dict.fromkeys(re.findall(r'href="([^"]*(?:cur|delta|page)=\d+[^"]*)"', h2)))[:4]:
        try:
            _, f3, h3 = _get(S, urljoin(f2, _html.unescape(href)))
            righe += _righe(h3, f3)
        except Exception:  # noqa: BLE001
            break
    return stato, f2, righe


def _leggi_albo(S, url):
    if "urbi.it" in urlparse(url).netloc.lower() or "/urbi/progs/urp/" in url:
        return _urbi(S, url)
    stato, finale, html = _get(S, url)
    if "jcitygov" in html[:200000] and "papca" in html:
        ris = _jcity(S, finale, html)
        if ris and len(_con_date(ris[2])) >= 3:
            return ris
    righe = _righe(html, finale)
    pagina = finale
    if len(_con_date(righe)) < 3:
        # pagina di ingresso: provo a seguire un link verso l'elenco
        candidati = []
        for href, t in ANCORE.findall(html):
            tt = _testo(t)
            if SEGUI.search(tt) or SEGUI.search(href):
                u = _ritocca(urljoin(finale, href.strip()))
                if u != finale and u.startswith("http") and not u.lower().endswith((".pdf", ".p7m", ".doc", ".docx")):
                    candidati.append(u)
        for u in list(dict.fromkeys(candidati))[:3]:
            try:
                s2, f2, h2 = _get(S, u)
            except Exception:  # noqa: BLE001
                continue
            r2 = _righe(h2, f2)
            if len(_con_date(r2)) > len(_con_date(righe)):
                righe, pagina, stato = r2, f2, s2
            if len(_con_date(righe)) >= 3:
                break
    return stato, pagina, righe


def segnali(testo):
    t = testo.lower()
    pos = [p.pattern for p in SETTORE if p.search(t)]
    escl = [e for e in config.ESCLUSIONI if e in t]
    return pos, escl


NOTIZIE = re.compile(r"tutte le novit|^\s*avvisi\s*$|^\s*novit|^\s*notizie\s*$|bandi e avvisi|avvisi pubblici", re.I)


def _pagine_notizie(S, home):
    try:
        _, finale, html = _get(S, home)
    except Exception:  # noqa: BLE001
        return []
    trovati = []
    for href, t in ANCORE.findall(html):
        tt = _testo(t)
        if NOTIZIE.search(tt) or "EGSCHTST6.HBL" in href:
            u = urljoin(finale, _html.unescape(href.strip()))
            if u.startswith("http") and urlparse(u).netloc == urlparse(finale).netloc:
                trovati.append(u)
    return list(dict.fromkeys(trovati))[:2] + [finale]


PERCORSI = ["albo-pretorio", "albo-pretorio-online", "albo_pretorio", "albopretorio", "albo",
            "it/albo-pretorio", "pagina/albo-pretorio"]


def leggi_comune(c):
    S = requests.Session()
    S.headers.update({"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    esito = {"comune": c["comune"], "regione": c["regione"], "provincia": c.get("provincia"),
             "albo": (c.get("albo") or [None])[0], "dominio": _famiglia(c.get("albo_dominio")),
             "software": c.get("software"), "righe": 0, "righe_con_data": 0, "pertinenti": []}
    tentativi = list(dict.fromkeys(_ritocca(u) for u in (c.get("albo") or [])))[:3]
    if not tentativi and c.get("url_finale"):
        # nessun albo linkato: leggo la pagina delle notizie/avvisi del sito (dove escono avvisi e manifestazioni)
        tentativi = _pagine_notizie(S, c["url_finale"])
        esito["dominio"] = "notizie del sito"
    if not tentativi:
        esito["stato"] = "albo non trovato"
        return esito
    stato = pagina = None
    righe = []
    for u in tentativi:
        try:
            s2, p2, r2 = _leggi_albo(S, u)
        except Exception as e:  # noqa: BLE001
            esito["errore"] = e.__class__.__name__
            continue
        if len(_con_date(r2)) > len(_con_date(righe)) or pagina is None:
            stato, pagina, righe = s2, p2, r2
            esito["albo"] = u
        if len(_con_date(righe)) >= 3:
            break
    if pagina is None:
        esito["stato"] = "errore " + esito.get("errore", "")
        return esito
    esito.update(stato=stato, pagina=pagina, righe=len(righe), righe_con_data=len(_con_date(righe)))
    if esito["righe_con_data"] < 3:
        try:
            _, _, html = _get(S, pagina)
            esito["campione"] = {"testo": _testo(html)[:2500],
                                 "link": [(urljoin(pagina, h), _testo(t)[:60]) for h, t in ANCORE.findall(html)][:60],
                                 "script": re.findall(r'<script[^>]+src="([^"]+)"', html)[:10],
                                 "iframe": re.findall(r'<iframe[^>]+src="([^"]+)"', html)[:5]}
        except Exception:  # noqa: BLE001
            pass
    for r in righe:
        pos, escl = segnali(r["testo"])
        if pos and not escl:
            esito["pertinenti"].append({**r, "segnali": pos})
    return esito


def record(esito, r):
    chiave = hashlib.sha1((esito["comune"] + "|" + r["testo"][:300]).encode()).hexdigest()[:16]
    date = r.get("date") or []

    def iso(d):
        g, m, a = d.split("/")
        return f"{a}-{m}-{g}"

    return {
        "id": "albo-" + chiave,
        "fonte": "Albo pretorio",
        "tipologia": "ATTO_ALBO_PRETORIO",
        "titolo": r["testo"][:600],
        "descrizione": "",
        "ente": "Comune di " + esito["comune"],
        "pubblicato": iso(date[0]) if date else None,
        "scadenza": iso(date[-1]) if len(date) > 1 else None,
        "importo": None, "cig": [], "cpv": [], "luoghi": [esito["comune"]], "lotti": [],
        "link_documenti": (r.get("link") or [esito.get("pagina") or esito["albo"]])[0],
        "link_anac": None,
        "albo": esito.get("pagina") or esito["albo"],
        "regione": esito["regione"],
        "segnali": r.get("segnali") or [],
        "esclusioni": [],
        "aperto": True,
    }


def esegui(regioni, log=print):
    t0 = time.time()
    try:
        with open("output/comuni.json", encoding="utf-8") as f:
            comuni = [c for c in json.load(f) if c.get("regione") in regioni and c.get("stato") == 200]
    except Exception as e:  # noqa: BLE001
        progresso.segna(f"Albi: censimento non disponibile ({e})", forza=True)
        return [], {}
    progresso.segna(f"Albi: {len(comuni)} Comuni da leggere ({', '.join(sorted(regioni))})", forza=True)
    esiti = []
    ex = ThreadPoolExecutor(max_workers=32)
    futuri = {ex.submit(leggi_comune, c): c for c in comuni}
    try:
        for f in as_completed(futuri, timeout=TEMPO_TOTALE):
            try:
                esiti.append(f.result())
            except Exception as e:  # noqa: BLE001
                esiti.append({"comune": futuri[f]["comune"], "stato": "errore " + str(e)[:60], "righe": 0,
                              "righe_con_data": 0, "pertinenti": []})
            if len(esiti) % 100 == 0:
                progresso.segna(f"Albi: {len(esiti)}/{len(comuni)} letti")
    except Exception:  # noqa: BLE001
        progresso.segna("Albi: tempo massimo raggiunto", forza=True)
    ex.shutdown(wait=False, cancel_futures=True)
    recs = []
    for e in esiti:
        for r in e.get("pertinenti") or []:
            recs.append(record(e, r))
    letti = [e for e in esiti if e.get("righe_con_data", 0) >= 3]
    per_dominio = {}
    for e in esiti:
        d = e.get("dominio") or "nessuno"
        x = per_dominio.setdefault(d, {"comuni": 0, "letti": 0})
        x["comuni"] += 1
        x["letti"] += 1 if e.get("righe_con_data", 0) >= 3 else 0
    riepilogo = {
        "comuni": len(comuni),
        "albi_letti_bene": len(letti),
        "albi_con_poche_righe": sum(1 for e in esiti if 0 < e.get("righe_con_data", 0) < 3),
        "albi_vuoti_o_errore": sum(1 for e in esiti if e.get("righe_con_data", 0) == 0),
        "righe_del_settore": len(recs),
        "per_dominio": dict(sorted(per_dominio.items(), key=lambda kv: -kv[1]["comuni"])),
        "secondi": round(time.time() - t0),
    }
    with open("output/albi_copertura.json", "w", encoding="utf-8") as f:
        json.dump([{k: v for k, v in e.items() if k not in ("pertinenti", "campione")}
                   | {"n_pertinenti": len(e.get("pertinenti") or [])} for e in esiti], f, ensure_ascii=False, indent=1)
    campioni, conta = [], Counter()
    for e in esiti:
        if e.get("campione") and conta[e.get("dominio")] < 4:
            conta[e.get("dominio")] += 1
            campioni.append({"comune": e["comune"], "dominio": e.get("dominio"), "pagina": e.get("pagina"),
                             "albo": e.get("albo"), **e["campione"]})
    with open("output/albi_campioni.json", "w", encoding="utf-8") as f:
        json.dump(campioni, f, ensure_ascii=False, indent=1)
    progresso.segna(f"Albi: finito, {len(letti)}/{len(comuni)} letti bene, {len(recs)} righe del settore", forza=True)
    return recs, riepilogo
