"""Censimento dei Comuni delle regioni monitorate: sito istituzionale (Indice PA),
software usato dal sito, link all'albo pretorio e alla sezione bandi."""
import csv
import io
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin, urlparse

import requests

from radar import istat, progresso

CKAN = "https://indicepa.gov.it/ipa-dati/api/3/action/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
MAX_BYTE = 600_000
TEMPO_SITO = 25
TEMPO_TOTALE = 20 * 60

FIRME = {
    "halley": ["halleyweb", "halley"],
    "municipium": ["municipium"],
    "maggioli_portaleappalti": ["portaleappalti"],
    "jcitygov": ["jcitygov"],
    "gazzetta_amministrativa": ["gazzettaamministrativa"],
    "traspare": ["traspare.com", "traspare.it"],
    "asmel": ["asmecomm", "asmel"],
    "saga": ["sagasrl", "saga.it"],
    "civilia": ["civilia"],
    "hypersic_apkappa": ["hypersic", "apkappa"],
    "isweb": ["isweb"],
    "tuttogare": ["tuttogare"],
    "net4market": ["net4market"],
    "studiok": ["studiok"],
    "dedagroup": ["dedagroup"],
    "cloud_ap": ["cloud-ap", "cloudap"],
    "servizionline": ["servizionline"],
    "design_comuni_italia": ["bootstrap-italia", "design-comuni"],
    "wordpress": ["wp-content"],
    "drupal": ["drupal"],
    "joomla": ["joomla"],
}

ANCORE = re.compile(r'<a\b[^>]*?href\s*=\s*["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', re.I | re.S)


def _risorse_csv(S):
    trovate = []
    for azione in ("package_show?id=enti", "package_search?q=enti&rows=30"):
        try:
            j = S.get(CKAN + azione, timeout=60).json()
        except Exception as e:  # noqa: BLE001
            progresso.segna(f"IPA {azione}: {e}")
            continue
        res = j.get("result") or {}
        pacchetti = res.get("results") if isinstance(res, dict) and "results" in res else [res]
        for p in pacchetti or []:
            for r in p.get("resources") or []:
                url = r.get("url") or ""
                if (r.get("format") or "").lower() == "csv" or url.lower().endswith(".csv"):
                    trovate.append({"pacchetto": p.get("name"), "nome": r.get("name"), "url": url})
        if trovate:
            break
    return trovate


def _leggi_csv(testo):
    dialetto = csv.Sniffer().sniff(testo[:5000], delimiters=",;\t|")
    return list(csv.DictReader(io.StringIO(testo), dialect=dialetto))


IPA_DIRETTI = [
    "https://indicepa.gov.it/ipa-dati/datastore/dump/d09adf99-dc10-4349-8c53-27b1e5aa97b6?format=csv",
    "https://www.indicepa.gov.it/ipa-dati/datastore/dump/d09adf99-dc10-4349-8c53-27b1e5aa97b6?format=csv",
]


def _slug(nome, sep=""):
    n = istat.norm(nome).lower()
    return sep.join(n.split())


def _da_ipa(S, mappa, regioni):
    risorse = _risorse_csv(S)
    urls = [r["url"] for r in risorse if "enti" in (r["nome"] or "").lower()] + IPA_DIRETTI
    for url in urls:
        try:
            t = S.get(url, timeout=120)
            progresso.segna(f"IPA {url[:90]} -> {t.status_code} {len(t.content)} byte", forza=True)
            if t.status_code != 200 or len(t.content) < 10000:
                continue
            righe = _leggi_csv(t.content.decode("utf-8", "replace"))
            chiavi = list(righe[0].keys())
            k_den = next(k for k in chiavi if "denominazione" in k.lower())
            k_sito = next((k for k in chiavi if "sito" in k.lower()), None)
            out = []
            for r in righe:
                den = (r.get(k_den) or "").strip()
                if den.lower().startswith("comune di "):
                    nome = den[10:].strip()
                    reg = mappa.get(istat.norm(nome))
                    if reg in regioni:
                        out.append({"comune": nome, "regione": reg, "provincia": istat.PROVINCE.get(istat.norm(nome)),
                                    "sito": (r.get(k_sito) or "").strip() if k_sito else "", "origine": "IPA"})
            if out:
                return out
        except Exception as e:  # noqa: BLE001
            progresso.segna(f"IPA {url[:90]} errore {e.__class__.__name__}", forza=True)
    return []


def comuni_ipa(S, mappa, regioni):
    out = _da_ipa(S, mappa, regioni)
    if out:
        return out
    progresso.segna("IPA non disponibile: uso elenco ISTAT e indirizzi standard", forza=True)
    for nome_norm, reg in mappa.items():
        if reg not in regioni:
            continue
        sigla = (istat.PROVINCE.get(nome_norm) or "").lower()
        a, b = _slug(nome_norm), _slug(nome_norm, "-")
        cand = []
        for slug in dict.fromkeys([a, b]):
            if sigla:
                cand += [f"https://www.comune.{slug}.{sigla}.it", f"https://comune.{slug}.{sigla}.it"]
            cand += [f"https://www.comune.{slug}.it", f"https://comune.{slug}.it"]
        out.append({"comune": nome_norm.title(), "regione": reg, "provincia": sigla.upper(),
                    "sito": "", "candidati": cand, "origine": "ISTAT+schema"})
    return out


def _scarica(S, url, max_byte=None, tempo=None):
    """GET con limite di tempo totale e di dimensione."""
    max_byte = max_byte or MAX_BYTE
    tempo = tempo or TEMPO_SITO
    t0 = time.time()
    r = S.get(url, timeout=(8, 12), allow_redirects=True, stream=True)
    dati = b""
    for pezzo in r.iter_content(32768):
        dati += pezzo
        if len(dati) > max_byte or time.time() - t0 > tempo:
            break
    r.close()
    cod = r.encoding or "utf-8"
    return r.status_code, r.url, dati.decode(cod, "replace")


RIMANDO = re.compile(r'http-equiv=["\']?refresh["\']?[^>]*content=["\'][^"\'>]*?url=\s*["\']?([^"\'>\s]+)'
                     r'|(?:window\.|document\.)?location(?:\.href)?\s*=\s*["\']([^"\']+)["\']', re.I)
ALBO_NO = re.compile(r"fornitor|associazion|sindac|scrutator|president|volontar|professionist|avvocat|"
                     r"operatori economici|albo d.?oro|giudici popolari|imprese|beneficiar", re.I)


def _testo_breve(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.I | re.S))).strip()


def analizza(c):
    S = requests.Session()
    S.headers.update({"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    url = c.get("sito") or ""
    candidati = ([url if url.startswith("http") else "https://" + url] if url else []) + (c.get("candidati") or [])
    if not candidati:
        return {**c, "stato": "senza sito"}
    stato = finale = html = None
    errore = None
    for u in candidati:
        for prova in (u, u.replace("https://", "http://")):
            try:
                stato, finale, html = _scarica(S, prova)
                if stato == 200:
                    break
            except Exception as e:  # noqa: BLE001
                errore = e.__class__.__name__
        if stato == 200:
            break
    c = {k: v for k, v in c.items() if k != "candidati"}
    if stato is None:
        return {**c, "stato": "irraggiungibile", "errore": errore}
    # molte home dei Comuni sono solo un rimando (meta refresh o location in JavaScript)
    for _ in range(2):
        m = RIMANDO.search(html[:5000])
        if not m or len(_testo_breve(html)) > 400:
            break
        try:
            s2, f2, h2 = _scarica(S, urljoin(finale, (m.group(1) or m.group(2)).strip()))
        except Exception:  # noqa: BLE001
            break
        if s2 != 200:
            break
        stato, finale, html = s2, f2, h2
    low = html.lower()
    software = [k for k, firme in FIRME.items() if any(f in low for f in firme)]
    albo, gare = [], []
    for href, testo in ANCORE.findall(html):
        t = re.sub(r"<[^>]+>", " ", testo).lower()
        h = href.lower()
        if ("albo" in t or "albo" in h) and not ALBO_NO.search(t):
            albo.append(urljoin(finale, href.strip()))
        if re.search(r"bandi|gare|avvisi", t):
            gare.append(urljoin(finale, href.strip()))
    albo = sorted(dict.fromkeys(a for a in albo if not ALBO_NO.search(a)),
                  key=lambda a: 0 if re.search(r"pretori|albo.?on.?line|mc_p_ricerca|albo_pretorio", a, re.I) else 1)[:5]
    gare = list(dict.fromkeys(gare))[:5]
    return {**c, "stato": stato, "url_finale": finale, "software": software,
            "albo": albo, "albo_dominio": urlparse(albo[0]).netloc if albo else None, "gare": gare}


def esegui(S, mappa, regioni, log=print):
    t0 = time.time()
    comuni = comuni_ipa(S, mappa, regioni)
    progresso.segna(f"Comuni nelle regioni: {len(comuni)}", forza=True)
    risultati = []
    ex = ThreadPoolExecutor(max_workers=32)
    futuri = {ex.submit(analizza, c): c for c in comuni}
    try:
        for f in as_completed(futuri, timeout=TEMPO_TOTALE):
            try:
                risultati.append(f.result())
            except Exception as e:  # noqa: BLE001
                risultati.append({**futuri[f], "stato": "errore", "errore": str(e)[:100]})
            if len(risultati) % 100 == 0:
                progresso.segna(f"Censimento: {len(risultati)}/{len(comuni)} siti analizzati")
    except Exception:  # noqa: BLE001
        progresso.segna("Censimento: tempo massimo raggiunto", forza=True)
    for f, c in futuri.items():
        if not f.done():
            risultati.append({**c, "stato": "tempo scaduto"})
    ex.shutdown(wait=False, cancel_futures=True)
    ok = [r for r in risultati if r.get("stato") == 200]
    riepilogo = {
        "comuni": len(comuni),
        "siti_raggiungibili": len(ok),
        "con_link_albo": sum(1 for r in ok if r.get("albo")),
        "per_regione": dict(Counter(r["regione"] for r in risultati)),
        "software": dict(Counter(s for r in ok for s in r.get("software") or []).most_common()),
        "domini_albo": dict(Counter(_famiglia(r.get("albo_dominio")) for r in ok if r.get("albo_dominio")).most_common(40)),
        "stati": dict(Counter(str(r.get("stato")) for r in risultati)),
        "secondi": round(time.time() - t0),
    }
    progresso.segna(f"Censimento finito in {riepilogo['secondi']}s", forza=True)
    return risultati, riepilogo


def _famiglia(dominio):
    """Raggruppa i domini degli albi per fornitore (es. *.halleyweb.com -> halleyweb.com)."""
    if not dominio:
        return None
    parti = dominio.lower().split(".")
    base = ".".join(parti[-2:]) if len(parti) >= 2 else dominio
    if base in ("gov.it", "it") or parti[0] in ("www", "comune") or "comune" in dominio:
        return "sito del comune"
    return base
