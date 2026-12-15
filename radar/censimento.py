"""Censimento dei Comuni delle regioni monitorate: sito istituzionale (Indice PA),
software usato dal sito, link all'albo pretorio e alla sezione bandi."""
import csv
import io
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlparse

import requests

from radar import istat

CKAN = "https://indicepa.gov.it/ipa-dati/api/3/action/"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

FIRME = {
    "halley": ["halleyweb", "halley"],
    "municipium": ["municipium"],
    "maggioli_portaleappalti": ["portaleappalti"],
    "jcitygov": ["jcitygov"],
    "gazzetta_amministrativa": ["gazzettaamministrativa"],
    "traspare": ["traspare"],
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


def _risorse_csv(S, log):
    trovate = []
    for azione in ("package_show?id=enti", "package_search?q=enti&rows=30"):
        try:
            j = S.get(CKAN + azione, timeout=60).json()
        except Exception as e:  # noqa: BLE001
            log(f"  IPA {azione}: {e}")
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


def comuni_ipa(S, mappa, regioni, log=print):
    risorse = _risorse_csv(S, log)
    log(f"  IPA risorse CSV: {[(r['pacchetto'], r['nome']) for r in risorse][:10]}")
    scelta = next((r for r in risorse if (r["nome"] or "").strip().lower() in ("enti", "elenco enti")), None) \
        or next((r for r in risorse if "enti" in (r["nome"] or "").lower()), None) or (risorse[0] if risorse else None)
    if not scelta:
        raise RuntimeError("nessun CSV IPA trovato")
    t = S.get(scelta["url"], timeout=180)
    t.raise_for_status()
    righe = _leggi_csv(t.content.decode("utf-8", "replace"))
    if not righe:
        raise RuntimeError("CSV IPA vuoto")
    chiavi = list(righe[0].keys())
    k_den = next(k for k in chiavi if "denominazione" in k.lower())
    k_sito = next((k for k in chiavi if "sito" in k.lower()), None)
    log(f"  IPA: {len(righe)} enti, colonne: {chiavi[:20]}")
    out = []
    for r in righe:
        den = (r.get(k_den) or "").strip()
        if not den.lower().startswith("comune di "):
            continue
        nome = den[10:].strip()
        reg = mappa.get(istat.norm(nome))
        if reg in regioni:
            out.append({"comune": nome, "regione": reg, "provincia": istat.PROVINCE.get(istat.norm(nome)),
                        "sito": (r.get(k_sito) or "").strip() if k_sito else ""})
    return out


def analizza(c):
    S = requests.Session()
    S.headers.update({"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    url = c.get("sito") or ""
    if not url:
        return {**c, "stato": "senza sito"}
    if not url.startswith("http"):
        url = "https://" + url
    try:
        r = S.get(url, timeout=20, allow_redirects=True)
    except Exception:  # noqa: BLE001
        try:
            r = S.get(url.replace("https://", "http://"), timeout=20, allow_redirects=True)
        except Exception as e:  # noqa: BLE001
            return {**c, "stato": "irraggiungibile", "errore": e.__class__.__name__}
    html = r.text[:600000]
    low = html.lower()
    software = [k for k, firme in FIRME.items() if any(f in low for f in firme)]
    albo, gare = [], []
    for href, testo in ANCORE.findall(html):
        t = re.sub(r"<[^>]+>", " ", testo).lower()
        h = href.lower()
        if "albo" in t or "albo" in h:
            albo.append(urljoin(r.url, href.strip()))
        if re.search(r"bandi|gare|avvisi", t):
            gare.append(urljoin(r.url, href.strip()))
    albo = list(dict.fromkeys(albo))[:5]
    gare = list(dict.fromkeys(gare))[:5]
    return {**c, "stato": r.status_code, "url_finale": r.url, "software": software,
            "albo": albo, "albo_dominio": urlparse(albo[0]).netloc if albo else None, "gare": gare}


def esegui(S, mappa, regioni, log=print):
    t0 = time.time()
    comuni = comuni_ipa(S, mappa, regioni, log)
    log(f"  Comuni nelle regioni: {len(comuni)}")
    with ThreadPoolExecutor(max_workers=24) as ex:
        risultati = list(ex.map(analizza, comuni))
    ok = [r for r in risultati if r.get("stato") == 200]
    riepilogo = {
        "comuni": len(risultati),
        "siti_raggiungibili": len(ok),
        "con_link_albo": sum(1 for r in ok if r.get("albo")),
        "per_regione": dict(Counter(r["regione"] for r in risultati)),
        "software": dict(Counter(s for r in ok for s in r.get("software") or []).most_common()),
        "domini_albo": dict(Counter(_famiglia(r.get("albo_dominio")) for r in ok if r.get("albo_dominio")).most_common(40)),
        "stati": dict(Counter(str(r.get("stato")) for r in risultati)),
        "secondi": round(time.time() - t0),
    }
    return risultati, riepilogo


def _famiglia(dominio):
    """Raggruppa i domini degli albi per fornitore (es. *.halleyweb.com -> halleyweb.com)."""
    if not dominio:
        return None
    parti = dominio.lower().split(".")
    base = ".".join(parti[-2:]) if len(parti) >= 2 else dominio
    if base in ("gov.it", "it") or base.startswith("comune."):
        return "sito del comune"
    if parti[0] in ("www", "comune") or "comune" in base:
        return "sito del comune"
    return base
