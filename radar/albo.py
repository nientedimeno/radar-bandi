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

TEMPO_TOTALE = 25 * 60

# Albi trovati a mano per i Comuni prioritari (il sito non li linka in modo riconoscibile)
ALBO_MANUALI = {
    "Salerno": "https://servizi.comune.salerno.it/web/servizi/albo-pretorio",
    "Forio": "https://asp.urbi.it/urbi/progs/urp/solhome.sto?DB_NAME=n201947",
    "Nocera Inferiore": "https://nocerainferiore.soluzionipa.it/openweb/albo/albo_pretorio.php",
    "Pomigliano D'Arco": "https://pomigliano.soluzionipa.it/openweb/albo/albo_pretorio.php",
    "Agropoli": "https://portale-agropoli.cloud.cstsistemisud.it/web/trasparenza/albo-pretorio",
    "Torre Annunziata": "https://servizi-online.comune.torreannunziata.na.it/c063083/mc/mc_p_ricerca.php",
    "Frattamaggiore": "https://frattamaggiore.halleyegov.it/redirect.html?F=MC09",
    "Cava De Tirreni": "https://www.comune.cavadetirreni.sa.it/novita/avvisi",
    "Caserta": "https://www.comune.caserta.it/pagina133704_avvisi.html",
    "Roma": "https://www.comune.roma.it/gedalbonet/",
    "Lecce": "https://lecce.trasparenza-valutazione-merito.it/web/trasparenza/albo-pretorio",
    # punto 3: Comuni sopra 15.000 abitanti
    "Modugno": "https://servizi.comune.modugno.ba.it/openweb/albo/albo_pretorio.php",
    "Cerveteri": "https://servizionline.comune.cerveteri.rm.it/urbi/progs/urp/ur1ME001.sto?DB_NAME=wt00035231&w3cbt=S",
    "Cassino": ["https://servizionline.hspromilaprod.hypersicapp.net/cmscassino/portale/albopretorio/albopretorioconsultazione.aspx?P=600",
                "https://servizionline.hspromilaprod.hypersicapp.net/cmscassino/portale/albopretorio/albopretorioconsultazione.aspx?P=400"],
    "Rocca di Papa": "https://roccadipapa.halleyegov.it/redirect.html?F=MC09",
    "Terlizzi": "https://www.comune.terlizzi.ba.it/redirect.html?F=MC09",
    "Santeramo in Colle": "https://servizionline.hspromilaprod.hypersicapp.net/cmssanteramo/portale/albopretorio/albopretorioconsultazione.aspx?P=400",
    "Sezze": "https://www.halleyweb.com/c059028/mc/mc_p_ricerca.php",
    "Silvi": "https://silvi.trasparenza-valutazione-merito.it/web/trasparenza/albo-pretorio",
    "Pisticci": "https://servizi.comune.pisticci.mt.it/openweb/albo/albo_pretorio.php",
    "Conversano": "https://servizi.comune.conversano.ba.it/sito/",
    "Ostuni": "https://dgegovpa.it/ostuni/Albo/Albo",
    "Capurso": "https://www.comune.capurso.bari.it/in-albo/",
    "San Severo": "https://comunesansevero.traspare.com/albo",
    # Comuni sopra 15.000 abitanti, giro del 29/12
    "Foggia": ["https://portalehypersic.comune.foggia.it/cmsfoggia/portale/albopretorio/albopretorioconsultazione.aspx?P=600",
               "https://portalehypersic.comune.foggia.it/cmsfoggia/portale/albopretorio/albopretorioconsultazione.aspx?P=400"],
    "Barletta": "https://servizionline.hypersic.net/cmsbarletta/portale/albopretorio/albopretorioconsultazione.aspx?P=400",
    "Ladispoli": "https://ladispoli.trasparenza-valutazione-merito.it/web/trasparenza/albo-pretorio",
    "Roseto Degli Abruzzi": "https://servizi.comune.roseto.te.it/redirect.html?F=MC09",
    "San Giorgio a Cremano": "https://www.comune.sangiorgioacremano.na.it/sito/",
    "Cassano all'Ionio": "https://cassanoalloionio.trasparenza-valutazione-merito.it/web/trasparenza/albo-pretorio",
    "Capaccio Paestum": "https://portale-capaccio.cloud.cstsistemisud.it/web/trasparenza/albo-pretorio",
    "Gallipoli": "https://trasparenza.parsec326.it/it/gallipoli/-/pubblicazionionline_WAR_pubblicazionionlineportlet",
    "Mercato San Severino": ["https://servizionline.hspromilaprod.hypersicapp.net/cmsmercatoseverino/portale/albopretorio/albopretorioconsultazione.aspx?P=400",
                             "https://servizionline.hspromilaprod.hypersicapp.net/cmsmercatoseverino/portale/albopretorio/albopretorioconsultazione.aspx?P=600"],
    "San Nicola La Strada": "https://sannicolalastrada.soluzionipa.it/openweb/albo/albo_pretorio.php",
    "Mesagne": "https://www.comune.mesagne.br.it/albo-pretorio/",
    "L'Aquila": "https://cloud.urbi.it/urbi/progs/urp/ur1ME001.sto?DB_NAME=wt00042700",
    "Reggio Calabria": "https://albo.reggiocal.it/albopretorioreggiocalabria/",
    "Bari": "https://albobari.egov.ba.it/AlboPretorio/",
    "Rieti": ["https://rieti-albo.palgpi.it/AlboRieti/atto/incorso.html",
              "https://cloud.urbi.it/urbi/progs/urp/ur1ME001.sto?DB_NAME=wt00036611"],
    "Chieti": [f"https://ww2.gazzettaamministrativa.it/opencms/opencms/_gazzetta_amministrativa/albo_pretorio/_abruzzo/_comuni/_chieti/{x}/"
               for x in ("avvisi", "bandi", "determinazioni", "delibere", "ordinanze", "atti", "varie")],
    "Catanzaro": "https://albo.comunecatanzaro.it/albopa/alboonline/avvioalbo.jsf",
}
# Albi pubblici con certificato HTTPS scaduto o incompleto: li leggo senza verificarlo (solo lettura)
CERTIFICATO_NON_VALIDO = {"www.regione.abruzzo.it", "www2.regione.abruzzo.it", "servizi-online.comune.torreannunziata.na.it", "www.comune.lecce.it",
                          "ww2.gazzettaamministrativa.it"}
# server con TLS vecchio: servono cifrari meno recenti per aprire la connessione (solo lettura di pagine pubbliche)
TLS_VECCHIO = {"ww2.gazzettaamministrativa.it"}
# Comuni che il censimento non trova (nome diverso nell'IPA o sito che non risponde alla home)
COMUNI_EXTRA = [
    {"comune": "Roma", "regione": "Lazio", "provincia": "RM", "stato": 200, "url_finale": "https://www.comune.roma.it/", "albo": []},
    {"comune": "Reggio Calabria", "regione": "Calabria", "provincia": "RC", "stato": 200,
     "url_finale": "https://www.comune.reggio-calabria.it/", "albo": []},
    {"comune": "Lecce", "regione": "Puglia", "provincia": "LE", "stato": 200, "url_finale": "https://www.comune.lecce.it/", "albo": []},
    {"comune": "Capaccio Paestum", "regione": "Campania", "provincia": "SA", "stato": 200,
     "url_finale": "https://www.comune.capaccio.sa.it/", "albo": []},
    {"comune": "Cassano all'Ionio", "regione": "Calabria", "provincia": "CS", "stato": 200,
     "url_finale": "https://www.comune.cassanoalloionio.cs.it/", "albo": []},
    {"comune": "Gallipoli", "regione": "Puglia", "provincia": "LE", "stato": 200,
     "url_finale": "https://www.comune.gallipoli.le.it/", "albo": []},
    {"comune": "San Giorgio a Cremano", "regione": "Campania", "provincia": "NA", "stato": 200,
     "url_finale": "https://www.comune.sangiorgioacremano.na.it/", "albo": []},
]
# Portali regionali: gare telematiche, bandi e avvisi di Regioni e agenzie regionali (non comunali)
ENTI_REGIONALI = [
    ("Puglia", "EmPULIA - gare telematiche", "https://eproc.empulia.it/portale/rss_bandi.asp?FilterHide=bScaduto=0+and+tipo%3C%3E%27Esito%27+&numRowForPag=20&nPag=1"),
    ("Puglia", "Regione Puglia - Bandi e avvisi", "https://www.regione.puglia.it/bandi-e-avvisi?p_p_id=RicercaNews_INSTANCE_4CYftWJNTppj&p_p_lifecycle=2&p_p_state=normal&p_p_mode=view&p_p_resource_id=%2Fricerca%2Fnews%2Fnews-list&p_p_cacheability=cacheLevelPage&_RicercaNews_INSTANCE_4CYftWJNTppj_delta=60&_RicercaNews_INSTANCE_4CYftWJNTppj_cur=1"),
    ("Puglia", "Pugliapromozione - Bandi e avvisi", "https://aret.regione.puglia.it/bandi-e-avvisi?p_p_id=com_minsait_assetsearch_AssetSearchPortlet_INSTANCE_NPpoInPLEH2N&p_p_lifecycle=2&p_p_state=normal&p_p_mode=view&p_p_resource_id=search&p_p_cacheability=cacheLevelPage&_com_minsait_assetsearch_AssetSearchPortlet_INSTANCE_NPpoInPLEH2N_delta=40&_com_minsait_assetsearch_AssetSearchPortlet_INSTANCE_NPpoInPLEH2N_cur=1"),
    ("Puglia", "Puglia Sounds (Teatro Pubblico Pugliese) - Avvisi", "https://www.pugliasounds.it/avvisi-pubblici/"),
    ("Puglia", "Apulia Film Commission - Bandi", "https://www.apuliafilmcommission.it/bandi-e-fornitori/"),
    ("Campania", "Regione Campania - Portale gare", "https://pgt.regione.campania.it/portale/rss_bandi.asp?FilterHide=bScaduto=0+and+tipo%3C%3E%27Esito%27+&numRowForPag=20&nPag=1"),
    ("Campania", "Regione Campania - Notizie e avvisi", "https://www.regione.campania.it/"),
    ("Lazio", "Regione Lazio - S.TEL.LA. gare telematiche", "https://stella.regione.lazio.it/portale/rss_bandi.asp?FilterHide=bScaduto=0+and+tipo%3C%3E%27Esito%27+&numRowForPag=20&nPag=1"),
    ("Lazio", "Regione Lazio - Avvisi e bandi", "https://www.regione.lazio.it/avvisi-e-bandi"),
    ("Lazio", "Regione Lazio - Avvisi di affidamento", "https://www.regione.lazio.it/amministrazione-trasparente/atti-procedure-affidamento"),
    ("Lazio", "LAZIOcrea - Avvisi e bandi", "https://www.laziocrea.it/avvisi-e-bandi-altre-categorie/"),
    ("Lazio", "LAZIOcrea - Bandi di gara", "https://laziocrea.portaletrasparenza.net/it/trasparenza/bandi-di-gara-e-contratti.html"),
    # SUA Basilicata (PortaleAppalti) ha una verifica anti-robot: non la aggiro
    ("Basilicata", "Regione Basilicata - Portale bandi (anche Comuni lucani)", "https://portalebandi.regione.basilicata.it/avvisi-e-bandi/feed/"),
    ("Calabria", "Regione Calabria - Bandi e avvisi di gara", "https://www.regione.calabria.it/feed/?post_type=rc-procedure"),
    ("Calabria", "Regione Calabria - Bandi altre amministrazioni", "https://www.regione.calabria.it/bandi-altre-amministrazioni/"),
    ("Molise", "Regione Molise - Portale gare", "https://eproc.regione.molise.it/portale/rss_bandi.asp?FilterHide=bScaduto=0+and+tipo%3C%3E%27Esito%27+&numRowForPag=20&nPag=1"),
    ("Molise", "Regione Molise - Ultimi bandi", "https://eproc.regione.molise.it/portale/"),
    ("Campania", "Fondazione Campania dei Festival - Bandi di gara", "https://trasparenza.fondazionecampaniadeifestival.it/amministrazione-trasparente/bandi-di-gara-e-contratti/"),
    ("Lazio", "Lazio Innova - Bandi", "https://www.lazioinnova.it/bandi/feed/"),
    ("Lazio", "Lazio Innova - Altri avvisi", "https://www.lazioinnova.it/altri-avvisi/"),
    ("Basilicata", "APT Basilicata - Avvisi pubblici attivi", "https://www.aptbasilicata.it/avvisi-pubblici-attivi/"),
    ("Basilicata", "APT Basilicata - Bandi pubblici", "https://www.aptbasilicata.it/bandi-pubblici/"),
    ("Basilicata", "Regione Basilicata - Indagini di mercato", "https://www.regione.basilicata.it/feed/?post_type=avvisi-im"),
    ("Basilicata", "Regione Basilicata - Avvisi di selezione", "https://www.regione.basilicata.it/feed/?post_type=avvisi-sel"),
    ("Calabria", "Calabria Film Commission - Bandi e avvisi", "https://www.calabriafilmcommission.it/bandi-avvisi/"),
    ("Abruzzo", "AreaCom GIADA - gare telematiche", "https://giada.areacom.eu/portalegare/rss_bandi.asp?FilterHide=bScaduto=0+and+tipo%3C%3E%27Esito%27+&numRowForPag=20&nPag=1"),
    ("Abruzzo", "AreaCom GIADA - bandi", "https://giada.areacom.eu/portalegare/index.php/bandi"),
    ("Abruzzo", "AreaCom - Bandi di gara aperti", "https://areacom.eu/bandi-gara-aperti"),
    ("Abruzzo", "Regione Abruzzo - Novita e avvisi", "https://www.regione.abruzzo.it/rss.xml"),
    ("Abruzzo", "Regione Abruzzo - Bandi, contributi e finanziamenti", "https://www2.regione.abruzzo.it/content/bandi-contributi-e-finanziamenti"),
    ("Abruzzo", "Regione Abruzzo - Bandi di gara e contratti", "https://www2.regione.abruzzo.it/content/bandi-di-gara-contratti-1"),
    ("Abruzzo", "Regione Abruzzo - Bandi di gara aperti", "https://www.regione.abruzzo.it/content/bandi-di-gara-aperti"),
]


def enti_regionali(regioni):
    return [{"comune": nome, "ente": nome, "fonte": "Portale regionale", "regione": reg, "stato": 200,
             "albo": [url], "url_finale": url, "albo_dominio": "portale regionale"}
            for reg, nome, url in ENTI_REGIONALI if reg in regioni]


_CAMPIONI_API = {}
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
# fornitori con server robusti e molte pagine per Comune: qualche richiesta in parallelo in piu
LIMITI = {"trasparenza-valutazione-merito.it": 6, "parsec326.it": 4}
_LOCK = threading.Lock()


def _host(url):
    h = urlparse(url).netloc.lower()
    fam = _famiglia(h)
    return h if fam == "sito del comune" else fam


def _get(S, url):
    url = _html.unescape(url)
    chiave = _host(url)
    with _LOCK:
        sem = _SEMAFORI.setdefault(chiave, threading.Semaphore(LIMITI.get(chiave, 2)))
    for tentativo in range(2):
        with sem:
            try:
                ris = _scarica(S, url, max_byte=3_000_000, tempo=45)
                time.sleep(0.3)
                return ris
            except requests.Timeout:
                if tentativo:
                    raise
                # sito lento: secondo tentativo con piu pazienza
                r = S.get(url, timeout=(15, 45))
                return r.status_code, r.url, r.text[:600000]
            except requests.ConnectionError:
                if tentativo:
                    raise
        time.sleep(4)


def _ritocca(url):
    """Corregge gli indirizzi noti che portano a una pagina ponte."""
    url = _html.unescape(url)
    if "parsec326.it/en/" in url:  # versione italiana: date nel formato gg/mm/aaaa
        url = url.replace("parsec326.it/en/", "parsec326.it/it/")
    return url


MESI = {"gen": 1, "feb": 2, "mar": 3, "apr": 4, "mag": 5, "giu": 6, "lug": 7, "ago": 8, "set": 9, "ott": 10,
        "nov": 11, "dic": 12}
DATA_IT = re.compile(r"\b(\d{1,2})\s+(gen|feb|mar|apr|mag|giu|lug|ago|set|ott|nov|dic)[a-z]*\.?\s+(20\d{2})\b", re.I)


def _date(testo):
    out = ["%02d/%02d/%s" % (int(g), int(m), a) for g, m, a in DATA.findall(testo)]
    out += ["%02d/%02d/%s" % (int(g), MESI[m.lower()[:3]], a) for g, m, a in DATA_IT.findall(testo)]
    return out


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
    for tag, blocco in BLOCCHI.findall(html):
        low = blocco.lower()
        if "<tr" in low:
            continue  # contenitore: le righe interne vengono lette a parte
        if "<li" in low:
            if tag.lower() != "tr":
                continue
            # riga di tabella con l'elenco degli allegati dentro: tolgo gli allegati e tengo la riga
            blocco = re.sub(r"<ul\b.*?</ul>", " ", blocco, flags=re.S | re.I)
        testo = _testo(blocco)
        if not (25 <= len(testo) <= 1500):
            continue
        link = [urljoin(base, h.strip()) for h in HREF.findall(blocco)]
        date = _date(testo)
        out.append({"testo": testo, "link": link[:3], "date": date})
    if "maggiolialbopretorioportlet" in html:
        out += _maggioli_righe(html, base)
    if len([r for r in out if r["date"]]) < 3:
        out += _schede(html, base)
    return out


def _maggioli_righe(html, base):
    out = []
    for pezzo in re.split(r'class="list row-fluid"', html)[1:]:
        pezzo = pezzo[:6000]
        ogg = re.search(r"<dt>\s*Oggetto\s*</dt>\s*<dd>(.*?)</dd>", pezzo, re.S)
        if not ogg:
            continue
        tipo = re.search(r"<dt>\s*Tipologia atto\s*</dt>\s*<dd>(.*?)</dd>", pezzo, re.S)
        per = re.search(r"Da\s+(\d{2}/\d{2}/20\d{2})\s+A\s+(\d{2}/\d{2}/20\d{2})", _testo(pezzo))
        link = re.search(r'href="(https?[^"]+documentoId[^"]+)"', _html.unescape(pezzo))
        testo = _testo(ogg.group(1)) + (" [" + _testo(tipo.group(1)) + "]" if tipo else "")
        out.append({"testo": testo[:1500], "link": [link.group(1)] if link else [base],
                    "date": [per.group(1), per.group(2)] if per else []})
    return out


def _maggioli(S, finale, html):
    """Albo Maggioli su Liferay: apro la voce 'Tutti gli atti in pubblicazione'."""
    m = re.search(r"refreshDetails\('(\d+)','(\d+)','(\d+)'\);\"[^>]*>\s*(?:Tutti gli atti in pubblicazione|Lista completa)", html)
    if not m:
        return None
    t, prof, voce = m.groups()
    P = "_detailscontroller_WAR_maggiolialbopretorioportlet_"
    u = (finale.split("?")[0] + "?p_p_id=detailscontroller_WAR_maggiolialbopretorioportlet&p_p_lifecycle=0"
         f"&p_p_state=normal&p_p_mode=view&{P}targetId={t}&{P}profiloId={prof}&{P}menuItemId={voce}"
         f"&{P}search=false&{P}advancedSearch=false&{P}delta=200")
    stato, f2, h2 = _get(S, u)
    righe = _maggioli_righe(h2, f2)
    visti = {r["testo"] for r in righe}
    # l'elenco si allunga scorrendo: la stessa sessione chiede il blocco successivo
    altro = re.search(r'uri:"([^"]+includedPage=true[^"]*)"', h2) or re.search(r'uri:"([^"]+includedPage=true[^"]*)"', html)
    for _ in range(15):
        if not altro:
            break
        try:
            _, _, h3 = _get(S, altro.group(1).encode().decode("unicode_escape"))
        except Exception:  # noqa: BLE001
            break
        nuove = [r for r in _maggioli_righe(h3, f2) if r["testo"] not in visti]
        if not nuove:
            break
        righe += nuove
        visti.update(r["testo"] for r in nuove)
    return stato, f2, righe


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
        date = _date(testo)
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
        sem = _SEMAFORI.setdefault(chiave, threading.Semaphore(LIMITI.get(chiave, 2)))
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


# --- Publisys (portali Angular /sito/ con API kapi)
def _publisys(S, url):
    from datetime import date
    p = urlparse(url)
    origine = f"{p.scheme}://{p.netloc}"
    kapi = origine + "/kapi/api/"
    try:
        _, _, env = _get(S, origine + "/sito/assets/env.js")
        m = re.search(r'kapiUrl"\]\s*=\s*"([^"]+)"', env)
        if m:
            kapi = m.group(1)
    except Exception:  # noqa: BLE001
        pass
    oggi = date.today().isoformat()
    corpo = {"dataOption": "all", "papSearchCriteriaList": [
        {"otherCriterias": [], "filterKey": "cntDataFinePubblicazione", "operation": "ge", "value": oggi},
        {"otherCriterias": [], "filterKey": "cntDataInizioPubblicazione", "operation": "le", "value": oggi},
        {"otherCriterias": [], "filterKey": "status", "operation": "in", "value": ["PUBBLICATO", "ANNULLATO", "CERTIFICATO"]},
        {"otherCriterias": [{"otherCriterias": [], "dataOption": "ANY", "filterKey": "cntExternalStatus", "operation": "in",
                             "value": ["PUBBLICATO", "ANNULLATO", "CERTIFICATO"]}],
         "filterKey": "cntExternalStatus", "operation": "nu", "value": ""},
        {"otherCriterias": [], "filterKey": "cntNumeroPap", "operation": "nn"},
        {"otherCriterias": [], "filterKey": "cntAnnoNumeroPap", "operation": "nn"}]}
    chiave = _host(kapi)
    with _LOCK:
        sem = _SEMAFORI.setdefault(chiave, threading.Semaphore(LIMITI.get(chiave, 2)))
    intest = {"Accept": "application/json", "Referer": origine + "/sito/albo-pretorio"}
    with sem:
        r = S.post(kapi + "pap/filter?page=0&size=300", json=corpo, timeout=(8, 30), headers=intest)
        if r.status_code >= 400:  # alcune installazioni non accettano il filtro sullo stato esterno
            corpo["papSearchCriteriaList"] = corpo["papSearchCriteriaList"][:3]
            r = S.post(kapi + "pap/filter?page=0&size=300", json=corpo, timeout=(8, 30), headers=intest)
    dati = r.json()
    elementi = (dati.get("results") or dati.get("content")) if isinstance(dati, dict) else dati
    pagina = 1
    while elementi and len(elementi) == 300 * pagina and pagina < 4:  # altre pagine
        with sem:
            r2 = S.post(kapi + f"pap/filter?page={pagina}&size=300", json=corpo, timeout=(8, 30), headers=intest)
        d2 = r2.json()
        altri = (d2.get("results") or d2.get("content")) if isinstance(d2, dict) else d2
        if not altri:
            break
        elementi = elementi + altri
        pagina += 1
    righe = []

    def iso2it(v):
        v = str(v or "")[:10]
        return f"{v[8:10]}/{v[5:7]}/{v[:4]}" if re.match(r"\d{4}-\d{2}-\d{2}", v) else None

    for el in elementi or []:
        if not isinstance(el, dict):
            continue
        testi = [str(v) for k, v in el.items() if isinstance(v, str) and re.search(r"oggetto|titolo|title|descr|natura", k, re.I) and not re.search(r"login|autore|responsabile", k, re.I)]
        testo = " | ".join(dict.fromkeys(t.strip() for t in testi if t.strip()))
        d1 = iso2it(el.get("cntDataInizioPubblicazione"))
        d2 = iso2it(el.get("cntDataFinePubblicazione"))
        if testo:
            righe.append({"testo": _testo(testo)[:1500], "date": [d for d in (d1, d2) if d],
                          "link": [f"{origine}/sito/albo-pretorio/dettaglio/{el.get('id')}"]})
    campione = json.dumps((elementi or [None])[0], ensure_ascii=False)[:4000] if elementi else r.text[:500]
    return r.status_code, origine + "/sito/albo-pretorio", righe, campione


# --- ISWEB (siti con /news.json.php): avvisi e notizie via JSON
def _isweb(S, finale, html):
    o = urlparse(finale)
    q = "&tipologia=avvisi" if "avvisi" in finale.lower() else ""
    r = S.get(f"{o.scheme}://{o.netloc}/news.json.php?page=1{q}&notizieScadute=0&limit=60",
              headers={"Accept": "application/json"}, timeout=(8, 30))
    righe = []
    for el in (r.json().get("notizie") or []):
        if not isinstance(el, dict):
            continue
        testi = [str(v) for k, v in el.items() if isinstance(v, str) and re.search(r"titol|title|oggetto|sottotit|abstract|descr", k, re.I)]
        date = []
        for k, v in el.items():
            if isinstance(v, str) and re.search(r"data|date", k, re.I):
                m = re.match(r"(\d{4})-(\d{2})-(\d{2})", v)
                m2 = re.match(r"(\d{2})/(\d{2})/(\d{2})$", v.strip())
                if m:
                    date.append(f"{m.group(3)}/{m.group(2)}/{m.group(1)}")
                elif m2:
                    date.append(f"{m2.group(1)}/{m2.group(2)}/20{m2.group(3)}")
                else:
                    date += _date(v)
        link = [urljoin(finale, str(el[k])) for k in el if re.search(r"url|link", k, re.I) and isinstance(el[k], str)][:1]
        if testi:
            righe.append({"testo": _testo(" | ".join(dict.fromkeys(testi)))[:1500], "date": date[:2], "link": link})
    return r.status_code, finale, righe


# --- Halley e-gov (*.halleyegov.it e portali EG0): il ponte redirect.html fa una POST
def _halley_egov(S, url):
    """Halley e-gov: la pagina apre una sessione (meta ja/jb) e poi carica l'albo con richieste POST di testo."""
    p = urlparse(url)
    origine = f"{p.scheme}://{p.netloc}"
    funz = (parse_qs(p.query).get("F") or ["MC09"])[0]
    chiave = _host(origine)
    with _LOCK:
        sem = _SEMAFORI.setdefault(chiave, threading.Semaphore(LIMITI.get(chiave, 2)))
    with sem:
        r = S.post(origine + "/EG0/EGHOMEPAGE.HBL", data={"F": funz, "ss": "1", "freeze": "1"}, timeout=(8, 30))
    ja = re.search(r'<meta name="ja" content="([^"]*)"', r.text)
    jb = re.search(r'<meta name="jb" content="([^"]*)"', r.text)
    if not jb or not jb.group(1):
        return r.status_code, r.url, _righe(r.text, r.url)
    dest = origine + "/" + jb.group(1).lstrip("/")
    ente = ja.group(1) if ja else ""

    def J(a):
        corpo = a + (f"&en={ente}" if ente else "")
        with sem:
            rr = S.post(dest, data=corpo.encode("utf-8"), timeout=(8, 30),
                        headers={"Content-Type": "text/plain;charset=UTF-8; boundary=AZazAZ"})
            time.sleep(0.3)
        return rr.text

    J("&F=MC09")
    h = J("&F=MC01")
    righe = _righe(h, dest)
    visti = {x["testo"] for x in righe}
    tot = re.search(r'id="totalePagine"[^>]*>\s*(\d+)', h)
    for pag in range(2, min(int(tot.group(1)) if tot else 8, 10) + 1):
        try:
            nuove = [x for x in _righe(J(f"&F=PMC02&1={pag}"), dest) if x["testo"] not in visti]
        except Exception:  # noqa: BLE001
            break
        if not nuove:
            break
        righe += nuove
        visti.update(x["testo"] for x in nuove)
    for x in righe:
        x["link"] = x.get("link") or [url]
    return r.status_code, url, righe


# --- Albo "albopa" PrimeFaces (es. Catanzaro): categorie da aprire con richieste AJAX JSF
PF_UTILI = re.compile(r"AVVIS|DETERMIN|BANDI|ATTI E PROVV|DELIBER|MANIFEST", re.I)


def _albopa(S, url):
    stato, finale, html = _get(S, url)
    voci = re.findall(r'<a id="(formPrincipale:[^"]+)"[^>]*aria-label="([^"]+)"[^>]*onclick="[^"]*PrimeFaces\.ab', html)
    righe = []
    for ident, etichetta in voci:
        if not PF_UTILI.search(etichetta):
            continue
        try:
            _, f1, h1 = _get(S, url)  # pagina fresca: ViewState valido
            vs = re.search(r'name="javax\.faces\.ViewState"[^>]*value="([^"]+)"', h1)
            az = re.search(r'<form id="formPrincipale"[^>]*action="([^"]+)"', h1)
            if not vs or not az:
                break
            dati = {"javax.faces.partial.ajax": "true", "javax.faces.source": ident,
                    "javax.faces.partial.execute": "@all", "javax.faces.partial.render": "formPrincipale",
                    ident: ident, "formPrincipale": "formPrincipale", "javax.faces.ViewState": vs.group(1)}
            r = S.post(urljoin(f1, _html.unescape(az.group(1))), data=dati, timeout=(8, 45),
                       headers={"Faces-Request": "partial/ajax", "X-Requested-With": "XMLHttpRequest"})
            pezzi = re.findall(r"<!\[CDATA\[(.*?)\]\]>", r.text, re.S)
            for p in pezzi:
                righe += [{**x, "testo": x["testo"] + f" [{etichetta.title()}]"} for x in _righe(p, f1)]
        except Exception:  # noqa: BLE001
            continue
    return stato, finale, righe


# --- "AlboOnline" Angular con dispatcher/alboPretorioServlet (Reggio Calabria, Bari)
def _alboonline(S, url):
    base = url if url.endswith("/") else url.rsplit("/", 1)[0] + "/"
    disp = base + "dispatcher/alboPretorioServlet/invoke"
    campi = [("FULL_TEXT", ""), ("TIPO_DOC", ""), ("ID_RICHIEDENTE", ""), ("NUMERO", ""), ("OGGETTO", ""),
             ("DATA_DA", ""), ("DATA_A", ""), ("INIZIO_PUBBL_DA", ""), ("INIZIO_PUBBL_A", ""),
             ("FINE_PUBBL_DA", ""), ("FINE_PUBBL_A", ""), ("NASCONDI_ANNULLATE", "VALIDA")]
    filtro = ('<?xml version="1.0" encoding="UTF-8" ?><filtriAlboPretorio>'
              + "".join(f"<filtroAlbo><name>{n}</name><value>{v}</value></filtroAlbo>" for n, v in campi)
              + "</filtriAlboPretorio>")
    # come il browser: prima la pagina (sessione e cookie XSRF), poi i tipi di documento, poi la ricerca
    try:
        S.get(base, timeout=(8, 30))
        S.get(base + "assets/config.json", timeout=(8, 30))
    except Exception:  # noqa: BLE001
        pass
    xsrf = S.cookies.get("XSRF-TOKEN")
    extra = {"X-XSRF-TOKEN": xsrf} if xsrf else {}
    intest = {"isMultiEnte": "false", "codEnte": "", "isStorico": "false", "isStoricoAut": "false",
              "Accept": "application/json, text/plain, */*", "Content-Type": "application/x-www-form-urlencoded",
              "Referer": base, **extra}
    try:
        S.post(disp, data=b"nameService=getTipologieDocTree", headers=intest, timeout=(8, 30))
    except Exception:  # noqa: BLE001
        pass
    r = S.post(disp, data=("dataInputXml=" + filtro + "&nameService=search").encode("utf-8"), timeout=(8, 45),
               headers=intest)
    try:
        dati = r.json()
    except ValueError:
        _CAMPIONI_API[url] = f"HTTP {r.status_code} {r.headers.get('Content-Type')} " + r.text[:1500]
        return r.status_code, base, []
    el = dati.get("data") if isinstance(dati, dict) else dati
    el = el if isinstance(el, list) else ([el] if el else [])
    righe = []

    def data_it(v):
        v = str(v or "")
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", v)
        if m:
            return f"{m.group(3)}/{m.group(2)}/{m.group(1)}"
        d = _date(v)
        if d:
            return d[0]
        if v.isdigit() and len(v) >= 12:  # millisecondi
            from datetime import datetime
            return datetime.utcfromtimestamp(int(v) / 1000).strftime("%d/%m/%Y")
        return None

    for x in el:
        if not isinstance(x, dict):
            continue
        testo = " | ".join(str(x[k]) for k in ("oggetto", "tipo", "richiedente") if x.get(k))
        date = [d for d in (data_it(x.get(k)) for k in ("dataInizioPubbl", "inizioPubbl", "dataPubblicazione",
                                                         "tsPubblicazione", "dataFinePubbl", "finePubbl")) if d]
        if testo:
            righe.append({"testo": _testo(testo)[:1500], "date": date, "link": [base + "#/albo/atto/" + str(x.get("idUd", ""))]})
    return r.status_code, base, righe


# --- Roma Capitale (gedalbonet): API JSON "ricercapubblicazioni"
def _roma(S, url):
    o = urlparse(url)
    api = f"{o.scheme}://{o.netloc}/gedalbonet/restgwb/api/gwalbopretorioonline/gestionericercapubblicazioneao/ricercapubblicazioni"
    righe, stato = [], None
    for pag in range(0, 6):
        corpo = {"input": {"codUte": "1", "tipMit": "A", "stsPbl": "4", "codApl": "GSTALB"},
                 "pageable": {"page": pag, "size": 100, "eseguiCount": True}}
        r = S.post(api, json=corpo, timeout=(8, 45), headers={"Accept": "application/json"})
        stato = r.status_code
        j = r.json()
        lista = (((j.get("payload") or {}).get("listaDettaglio") or {}).get("content")) or []
        for x in lista:
            if not isinstance(x, dict):
                continue
            testi = [str(v) for k, v in x.items() if isinstance(v, str) and re.search(r"ogg|des|tip|mit", k, re.I) and len(v) > 3]
            date = []
            for k, v in x.items():
                if isinstance(v, str) and re.search(r"^dt|data|dat", k, re.I):
                    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", v)
                    date += [f"{m.group(3)}/{m.group(2)}/{m.group(1)}"] if m else _date(v)
            if testi:
                righe.append({"testo": _testo(" | ".join(dict.fromkeys(testi)))[:1500], "date": date[:3],
                              "link": [f"{o.scheme}://{o.netloc}/gedalbonet/"]})
        pg = ((j.get("payload") or {}).get("listaDettaglio") or {}).get("pageable") or {}
        if str(pg.get("hasNext")) not in ("1", "true", "True") or not lista:
            break
    if not righe:
        _CAMPIONI_API[url] = r.text[:1500]
    return stato, url, righe


# --- PAL GPI (es. Rieti): ricerca POST degli atti in corso
def _palgpi(S, url):
    stato, finale, html = _get(S, url)
    az = re.search(r"<form action='([^']+)'", html) or re.search(r'<form action="([^"]+)"', html)
    if not az:
        return stato, finale, _righe(html, finale)
    campi = {n: v for n, v in re.findall(r'<input[^>]*name="([^"]+)"[^>]*value="([^"]*)"', html)}
    for n in re.findall(r'<(?:input|select)[^>]*name="([^"]+)"', html):
        campi.setdefault(n, "")
    campi.pop("annulla", None)
    campi["cerca"] = campi.get("cerca") or "Cerca"
    r = S.post(urljoin(finale, _html.unescape(az.group(1))), data=campi, timeout=(8, 45))
    return r.status_code, r.url, _righe(r.text, r.url)


# --- Traspare (*.traspare.com/albo): schede "PUBBLICAZIONE N." con periodo di pubblicazione
def _traspare_righe(html, base):
    out = []
    for pezzo in re.split(r'class="panel-body"', html)[1:]:
        if "PUBBLICAZIONE N." not in pezzo[:400]:
            continue
        pezzo = pezzo[:4000]
        link = re.search(r'card__title">\s*<a href="([^"]+)"', pezzo)
        testo = _testo(pezzo.split("LEGGI DI PI")[0])
        per = re.search(r"dal\s+(\d{2}/\d{2}/\d{4})\s+al\s+(\d{2}/\d{2}/\d{4})", testo)
        out.append({"testo": testo[:1500], "link": [urljoin(base, link.group(1))] if link else [base],
                    "date": [per.group(1), per.group(2)] if per else _date(testo)})
    return out


def _traspare(S, url):
    base = url.split("?")[0]
    stato, finale, html = _get(S, base)
    righe = _traspare_righe(html, finale)
    for pag in range(2, 6):
        try:
            _, f2, h2 = _get(S, f"{base}?page={pag}")
        except Exception:  # noqa: BLE001
            break
        nuove = _traspare_righe(h2, f2)
        if not nuove:
            break
        righe += nuove
    return stato, finale, righe


# --- Akropolis (albopretorio.akropolis.cloud): API JSON per ente
def _akropolis(S, finale, html):
    m = re.search(r"akropolis\.cloud/albopretorio/api/pfo-pbl-attis-byCriteria/([A-Za-z0-9_-]+)/P", html)
    if not m:
        return None
    api = f"https://albopretorio.akropolis.cloud/albopretorio/api/pfo-pbl-attis-byCriteria/{m.group(1)}/P"
    righe, stato = [], None
    for pag in range(0, 5):
        r = S.get(api, params={"page": pag, "size": 50}, headers={"Accept": "application/json"}, timeout=(8, 30))
        stato = r.status_code
        try:
            j = r.json()
        except ValueError:
            _CAMPIONI_API[finale] = r.text[:1500]
            break
        lista = j.get("content") if isinstance(j, dict) else j
        if not lista:
            if pag == 0:
                _CAMPIONI_API[finale] = json.dumps(j, ensure_ascii=False)[:1500]
            break
        for x in lista:
            if not isinstance(x, dict):
                continue
            testi = [str(v) for k, v in x.items() if isinstance(v, str) and re.search(r"ogg|desc|tipo|dl", k, re.I) and len(v) > 3]
            date = []
            for k, v in x.items():
                if isinstance(v, str) and re.search(r"dt|data", k, re.I):
                    mm = re.match(r"(\d{4})-(\d{2})-(\d{2})", v)
                    date += [f"{mm.group(3)}/{mm.group(2)}/{mm.group(1)}"] if mm else _date(v)
            if testi:
                righe.append({"testo": _testo(" | ".join(dict.fromkeys(testi)))[:1500], "date": date[:3], "link": [finale]})
        if len(lista) < 50:
            break
    return stato, finale, righe


# --- Feed RSS (portali gare regionali "rss_bandi.asp" e feed WordPress): una riga per <item>
def _rss_righe(xml, base):
    if "\u00e2\u0080" in xml:  # UTF-8 letto come Latin-1
        try:
            xml = xml.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    out = []
    for it in re.findall(r"<item\b.*?</item>", xml, re.S | re.I):
        def campo(nome):
            m = re.search(rf"<{nome}\b[^>]*>(.*?)</{nome}>", it, re.S | re.I)
            v = m.group(1) if m else ""
            v = re.sub(r"^<!\[CDATA\[|\]\]>$", "", v.strip())
            return _html.unescape(_html.unescape(v))
        testo = _testo(campo("title") + " | " + campo("description"))
        date = _date(testo)
        pd = re.search(r"(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (20\d\d)", campo("pubDate"))
        if pd:
            mesi = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
            date = [f"{int(pd.group(1)):02d}/{mesi.index(pd.group(2)) + 1:02d}/{pd.group(3)}"] + date
        link = campo("link").strip() or base
        if testo:
            out.append({"testo": testo[:1500], "date": date[:4], "link": [urljoin(base, link)]})
    return out


def _rss(S, url):
    if "nPag=" in url:
        pagine = [re.sub(r"nPag=\d+", f"nPag={n}", url) for n in range(1, 11)]
    elif "/feed/" in url:
        pagine = [url] + [url + ("&" if "?" in url else "?") + f"paged={n}" for n in range(2, 9)]
    else:
        pagine = [url]
    righe, stato, finale = [], None, url
    for n, u in enumerate(pagine):
        try:
            st, fin, xml = _get(S, u)
        except Exception:  # noqa: BLE001
            break
        if n == 0:
            stato, finale = st, fin
        visti = {r["testo"] for r in righe}
        nuove = [x for x in _rss_righe(xml, fin) if x["testo"] not in visti]
        if not nuove:
            break
        righe += nuove
    return stato, finale, righe


# --- Liferay (Regione Puglia, Pugliapromozione): l'elenco arriva da una "resource" della portlet
def _liferay(S, url):
    if "resource_id=search" in url:  # AssetSearchPortlet: POST senza dati
        r = S.post(url, headers={"X-Requested-With": "XMLHttpRequest"}, timeout=(10, 45))
        html, stato, finale = r.text, r.status_code, url
    else:
        stato, finale, html = _get(S, url)
    if "news-list-item" in html:
        righe = []
        for pezzo in html.split("news-list-item")[1:]:
            pezzo = pezzo[:6000]
            link = re.search(r'href="(https?://[^"]+)"', pezzo)
            testo = _testo(pezzo).lstrip('"> ').replace('<div class="row', '').strip()
            righe.append({"testo": testo[:1500], "link": [link.group(1)] if link else [finale], "date": _date(testo)})
    else:
        righe = _righe(html, finale)
    return stato, finale, righe


# --- Gazzetta Amministrativa: schede <h4> titolo + div.alboItem con descrizione e date
def _gazzetta(S, url):
    stato, finale, html = _get(S, url)
    righe = []
    for pezzo in re.split(r"<h4\b", html)[1:]:
        if "alboItem" not in pezzo[:1500]:
            continue
        pezzo = pezzo[:5000]
        link = re.search(r'href="([^"]+)"', pezzo)
        testo = _testo(pezzo)
        righe.append({"testo": testo[:1500], "link": [urljoin(finale, link.group(1))] if link else [finale],
                      "date": _date(testo)})
    return stato, finale, righe


# --- WordPress con albo Parsec via admin-ajax (es. Mesagne): azione load_pag_albopretorio_parsec
def _wp_parsec(S, finale):
    o = urlparse(finale)
    ajax = f"{o.scheme}://{o.netloc}/wp-admin/admin-ajax.php"
    righe, stato = [], None
    visti = set()
    for pag in range(0, 4):
        r = S.get(ajax, params={"action": "load_pag_albopretorio_parsec", "page": pag, "tipologia": "-1"},
                  headers={"X-Requested-With": "XMLHttpRequest", "Referer": finale}, timeout=(8, 40))
        stato = r.status_code
        try:
            j = r.json()
        except ValueError:
            _CAMPIONI_API[finale] = r.text[:1500]
            break
        pezzi = []

        def raccogli(v):
            if isinstance(v, str) and "<" in v:
                pezzi.append(v)
            elif isinstance(v, dict):
                for w in v.values():
                    raccogli(w)
            elif isinstance(v, list):
                for w in v:
                    raccogli(w)
        raccogli(j)
        nuove = [x for x in (_righe("".join(pezzi), finale) if pezzi else []) if x["testo"] not in visti]
        visti.update(x["testo"] for x in nuove)
        if pag == 0 and not nuove:
            _CAMPIONI_API[finale] = json.dumps(j, ensure_ascii=False)[:1500]
        if not nuove:
            break
        righe += nuove
    return stato, finale, righe


# --- Plone / io-Comune (siti con ++api++): elenco via API REST
def _plone(S, url):
    p = urlparse(url)
    percorso = p.path.rstrip("/")
    api = f"{p.scheme}://{p.netloc}/++api++{percorso}/@search?sort_on=effective&sort_order=descending&b_size=60" \
          "&metadata_fields=effective&metadata_fields=Description"
    r = S.get(api, headers={"Accept": "application/json"}, timeout=(8, 30))
    righe = []
    for el in (r.json().get("items") or []):
        eff = str(el.get("effective") or "")[:10]
        data = f"{eff[8:10]}/{eff[5:7]}/{eff[:4]}" if re.match(r"\d{4}-\d{2}-\d{2}", eff) else None
        testo = (el.get("title") or "") + (" — " + el["description"] if el.get("description") else "")
        if testo.strip():
            righe.append({"testo": _testo(testo)[:1500], "date": [data] if data else [],
                          "link": [str(el.get("@id", "")).replace("/++api++", "")]})
    return r.status_code, url, righe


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
    # pagine successive: il portale tiene il segno nella sessione e risponde al link "NEXT"
    tot = re.search(r"trovati\s+\d+\s+risultati\s+in\s+(\d+)\s+pagine", _testo(h2))
    pagine = min(int(tot.group(1)), 10) if tot else 10
    visti = {r["testo"] for r in righe}
    hcur = h2
    for _ in range(pagine - 1):
        nxt = re.search(r'href="([^"]*paginationAction=NEXT[^"]*)"', _html.unescape(hcur))
        if not nxt:
            break
        try:
            _, f3, hcur = _get(S, urljoin(f2, nxt.group(1)))
        except Exception:  # noqa: BLE001
            break
        nuove = [r for r in _righe(hcur, f3) if r["testo"] not in visti]
        if not nuove:
            break
        righe += nuove
        visti.update(r["testo"] for r in nuove)
    return stato, f2, righe


ESTERNO_ALBO = re.compile(r"urbi|soluzionipa|halley|albo|pretorio|jcity|trasparenza-valutazione|parsec|"
                          r"hypersic|tinnvision|asmenet|akropolis|traspare|egov|openweb", re.I)


def _publisys_esterni(S, url):
    """Siti Publisys il cui albo interno e' vuoto: l'albo vero e' linkato nella testata o nel piede (config JSON)."""
    p = urlparse(url)
    origine = f"{p.scheme}://{p.netloc}"
    trovati = []
    for parte in ("header", "footer"):
        try:
            _, _, testo = _get(S, f"{origine}/kapi/api/sito/config/{parte}")
        except Exception:  # noqa: BLE001
            continue
        testo = testo.replace("\\/", "/").replace('\\"', '"')
        for m in re.finditer(r'https?://[^"\\\s<>]+', testo):
            u = m.group(0)
            intorno = testo[max(0, m.start() - 300):m.end() + 100]
            if urlparse(u).netloc == p.netloc or not ESTERNO_ALBO.search(u):
                continue
            if re.search(r"fornitor|whistle", u, re.I) or (re.search(r"trasparen", u, re.I) and "albo" not in u.lower()):
                continue
            if re.search(r"albo", intorno, re.I):
                trovati.append(u.replace("/menu-albo-pretorio", "/albo-pretorio"))
    return list(dict.fromkeys(trovati))[:4]


def _leggi_albo(S, url):
    if "urbi.it" in urlparse(url).netloc.lower() or "/urbi/progs/urp/" in url:
        return _urbi(S, url)
    if urlparse(url).path.rstrip("/").endswith("/sito"):
        stato, pagina, righe, campione = _publisys(S, url)
        _CAMPIONI_API[url] = campione
        if len(_con_date(righe)) < 3:
            for u in _publisys_esterni(S, url):
                try:
                    st2, pg2, rr2 = _leggi_albo(S, u)
                except Exception:  # noqa: BLE001
                    continue
                if len(_con_date(rr2)) > len(_con_date(righe)):
                    stato, pagina, righe = st2, pg2, rr2
        return stato, pagina, righe
    if "redirect.html?F=" in url:
        return _halley_egov(S, url)
    if "rss_bandi.asp" in url or "/feed/" in url or url.endswith("rss.xml"):
        return _rss(S, url)
    if "p_p_lifecycle=2" in url and "p_p_resource_id=" in url:
        return _liferay(S, url)
    if "gazzettaamministrativa.it" in url:
        ris = _gazzetta(S, url)
        if ris[2]:
            return ris
    if "/albopa/alboonline/" in url:
        return _albopa(S, url)
    if url.rstrip("/").endswith(("albopretorioreggiocalabria", "egov.ba.it/AlboPretorio")):
        return _alboonline(S, url)
    if "palgpi.it" in url:
        return _palgpi(S, url)
    if "/gedalbonet" in url:
        return _roma(S, url)
    if ".traspare.com/albo" in url:
        return _traspare(S, url)
    stato, finale, html = _get(S, url)
    if "load_pag_albopretorio_parsec" in html:
        ris = _wp_parsec(S, finale)
        if ris and len(_con_date(ris[2])) >= 3:
            return ris
    if "akropolis.cloud/albopretorio/api/pfo-pbl-attis-byCriteria" in html:
        ris = _akropolis(S, finale, html)
        if ris and len(_con_date(ris[2])) >= 3:
            return ris
    if "++api++" in html[:300000]:
        ris = _plone(S, finale)
        if ris and len(_con_date(ris[2])) >= 3:
            return ris
    if "maggiolialbopretorioportlet_refreshDetails" in html:
        ris = _maggioli(S, finale, html)
        if ris and len(_con_date(ris[2])) >= 3:
            return ris
    if "news.json.php" in html:
        ris = _isweb(S, finale, html)
        if ris and len(_con_date(ris[2])) >= 3:
            return ris
    if "mc_p_ricerca.php" in finale and re.search(r"&(?:amp;)?pag=\d", html):  # Halley: 10 atti per pagina, dai piu recenti
        righe = _righe(html, finale)
        base = finale.split("?")[0]
        ente = re.search(r"multiente=(\w+)", _html.unescape(html))
        for pag in range(1, 12):
            u = f"{base}?{'multiente=' + ente.group(1) + '&' if ente else ''}pag={pag}"
            try:
                _, f3, h3 = _get(S, u)
            except Exception:  # noqa: BLE001
                break
            nuove = _righe(h3, f3)
            if not _con_date(nuove):
                break
            righe += nuove
        return stato, finale, righe
    if "tabella_albo[page]" in html:  # Soluzionipa openweb: pagine dell'elenco
        righe = _righe(html, finale)
        for href in list(dict.fromkeys(re.findall(r'href="([^"]*tabella_albo\[page\]=\d+[^"]*)"', html)))[:14]:
            try:
                _, f3, h3 = _get(S, urljoin(finale, _html.unescape(href)))
                righe += _righe(h3, f3)
            except Exception:  # noqa: BLE001
                break
        return stato, finale, righe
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
    extra = []
    if "/EG0/" in html:  # portale Halley e-gov: l'albo si apre col ponte F=MC09
        o = urlparse(finale)
        extra = [f"{o.scheme}://{o.netloc}/redirect.html?F=MC09"]
    return extra + list(dict.fromkeys(trovati))[:2] + [finale]


PERCORSI = ["albo-pretorio", "albo-pretorio-online", "albo_pretorio", "albopretorio", "albo",
            "it/albo-pretorio", "pagina/albo-pretorio"]


class _TLSVecchio(requests.adapters.HTTPAdapter):
    def init_poolmanager(self, *a, **k):
        import ssl
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.set_ciphers("DEFAULT@SECLEVEL=0")
        try:
            ctx.minimum_version = ssl.TLSVersion.TLSv1
        except Exception:  # noqa: BLE001
            pass
        k["ssl_context"] = ctx
        return super().init_poolmanager(*a, **k)


def leggi_comune(c):
    S = requests.Session()
    S.headers.update({"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    esito = {"comune": c["comune"], "regione": c["regione"], "provincia": c.get("provincia"),
             "albo": (c.get("albo") or [None])[0], "dominio": _famiglia(c.get("albo_dominio")),
             "software": c.get("software"), "righe": 0, "righe_con_data": 0, "pertinenti": []}
    if c.get("ente"):
        esito.update(ente=c["ente"], fonte=c.get("fonte"))
    tentativi = list(dict.fromkeys(_ritocca(u) for u in (c.get("albo") or [])))[:3]
    if ALBO_MANUALI.get(c["comune"]) == "NOTIZIE" and c.get("url_finale"):
        tentativi = _pagine_notizie(S, c["url_finale"])
        esito["dominio"] = "notizie del sito (manuale)"
    elif isinstance(ALBO_MANUALI.get(c["comune"]), list):
        # piu pagine da leggere tutte (es. sezioni dell'albo): unisco le righe
        esito["dominio"] = "indirizzo manuale (piu pagine)"
        tutte, ultima = [], None
        for u in ALBO_MANUALI[c["comune"]]:
            for h in TLS_VECCHIO:
                if urlparse(u).netloc == h:
                    S.mount(f"https://{h}", _TLSVecchio())
            if urlparse(u).netloc in CERTIFICATO_NON_VALIDO:
                S.verify = False
            try:
                st, pg, rr = _leggi_albo(S, u)
                gia = {x["testo"] for x in tutte}
                tutte += [x for x in rr if x["testo"] not in gia]
                ultima = (st, pg)
            except Exception as e:  # noqa: BLE001
                esito["errore"] = e.__class__.__name__
        if ultima:
            esito["albo"] = ALBO_MANUALI[c["comune"]][0]
            return _chiudi_esito(esito, c, ultima[0], ultima[1], tutte, S)
        esito["stato"] = "errore " + esito.get("errore", "")
        return esito
    elif c["comune"] in ALBO_MANUALI:
        tentativi = [ALBO_MANUALI[c["comune"]]] + tentativi[:2]
        esito["dominio"] = "indirizzo manuale"
    elif (c.get("url_finale") or "").rstrip("/").endswith("/sito"):
        tentativi = [c["url_finale"]]
        esito["dominio"] = "publisys (/sito)"
    for h in TLS_VECCHIO:
        if any(urlparse(u).netloc == h for u in tentativi):
            S.mount(f"https://{h}", _TLSVecchio())
    if any(urlparse(u).netloc in CERTIFICATO_NON_VALIDO for u in tentativi):
        import urllib3
        urllib3.disable_warnings()
        S.verify = False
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
            if u in _CAMPIONI_API:
                esito["api_campione"] = _CAMPIONI_API[u]
        if len(_con_date(righe)) >= 3:
            break
    if pagina is None:
        esito["stato"] = "errore " + esito.get("errore", "")
        return esito
    return _chiudi_esito(esito, c, stato, pagina, righe, S)


def _chiudi_esito(esito, c, stato, pagina, righe, S):
    esito.update(stato=stato, pagina=pagina, righe=len(righe), righe_con_data=len(_con_date(righe)))
    if "redirect.html?F=" in (pagina or "") and str(esito.get("dominio", "")).startswith("notizie"):
        esito["dominio"] = "halleyegov (sito del comune)"  # e' l'albo vero, aperto col ponte Halley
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
        "fonte": esito.get("fonte") or "Albo pretorio",
        "tipologia": "ATTO_ALBO_PRETORIO",
        "titolo": r["testo"][:600],
        "descrizione": "",
        "ente": esito.get("ente") or "Comune di " + esito["comune"],
        "pubblicato": iso(date[0]) if date else None,
        "scadenza": max(iso(d) for d in date) if len(date) > 1 else None,
        "importo": None, "cig": [], "cpv": [], "luoghi": [esito["comune"]], "lotti": [],
        "link_documenti": (r.get("link") or [esito.get("pagina") or esito["albo"]])[0],
        "link_anac": None,
        "albo": esito.get("pagina") or esito["albo"],
        "regione": esito["regione"],
        "segnali": r.get("segnali") or [],
        "esclusioni": [],
        "aperto": True,
    }


def esegui(regioni, log=print, nome="albi", comuni=None):
    t0 = time.time()
    try:
        if comuni is not None:
            raise StopIteration
        with open("output/comuni.json", encoding="utf-8") as f:
            comuni = [c for c in json.load(f) if c.get("regione") in regioni and c.get("stato") == 200]
        presenti = {c["comune"] for c in comuni}
        comuni += [dict(c) for c in COMUNI_EXTRA if c["regione"] in regioni and c["comune"] not in presenti]
    except StopIteration:
        pass
    except Exception as e:  # noqa: BLE001
        progresso.segna(f"Albi: censimento non disponibile ({e})", forza=True)
        return [], {}
    progresso.segna(f"{nome}: {len(comuni)} Comuni da leggere ({', '.join(sorted(regioni))})", forza=True)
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
                progresso.segna(f"{nome}: {len(esiti)}/{len(comuni)} letti")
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
    with open(f"output/{nome}_copertura.json", "w", encoding="utf-8") as f:
        json.dump([{k: v for k, v in e.items() if k not in ("pertinenti", "campione")}
                   | {"n_pertinenti": len(e.get("pertinenti") or [])} for e in esiti], f, ensure_ascii=False, indent=1)
    campioni, conta = [], Counter()
    for e in esiti:
        if e.get("campione") and conta[e.get("dominio")] < 4:
            conta[e.get("dominio")] += 1
            campioni.append({"comune": e["comune"], "dominio": e.get("dominio"), "pagina": e.get("pagina"),
                             "albo": e.get("albo"), **e["campione"]})
    with open(f"output/{nome}_campioni.json", "w", encoding="utf-8") as f:
        json.dump(campioni, f, ensure_ascii=False, indent=1)
    progresso.segna(f"{nome}: finito, {len(letti)}/{len(comuni)} letti bene, {len(recs)} righe del settore", forza=True)
    return recs, riepilogo
