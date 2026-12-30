"""Configurazione del radar: regioni, parole chiave, esclusioni."""

REGIONI = {"Campania", "Puglia", "Lazio", "Basilicata", "Calabria", "Molise", "Abruzzo"}

# Parole cercate nel testo completo degli atti su ANAC (ricerca esatta, non fuzzy)
# Enti seguiti per codice fiscale sulla pubblicita legale ANAC: tutte le loro procedure, qualunque sia l'oggetto.
# Serve per gli enti i cui siti bloccano i programmi automatici (Scabec, SUA Basilicata) e per le Regioni.
ENTI_ANAC = {
    "04476151214": "Scabec S.p.A. (Campania)",
    "80002950766": "Regione Basilicata e SUA-RB",
    "80011990639": "Regione Campania",
    "80017210727": "Regione Puglia",
    "80143490581": "Regione Lazio",
    "02205340793": "Regione Calabria",
    "00169440708": "Regione Molise",
    "80003170661": "Regione Abruzzo",
    "91022630676": "AreaCom (Abruzzo)",
}

PAROLE_RICERCA = [
    "animazione", "intrattenimento", "spettacolo", "spettacoli", "organizzazione eventi",
    "organizzazione di eventi", "evento", "eventi", "festival", "concerto", "concerti",
    "artisti di strada", "buskers", "natale", "natalizio", "natalizie", "natalizi", "capodanno",
    "carnevale", "notte bianca", "scenografia", "scenografie", "allestimento", "allestimenti",
    "service audio", "impianto audio", "service luci", "gonfiabili", "street marketing",
    "guerrilla marketing", "marketing esperienziale", "convention", "congresso", "premiazione",
    "cerimonia", "cena di gala", "rassegna", "parata", "villaggio di natale", "luminarie",
    "segreteria organizzativa", "estate", "cartellone", "installazione artistica",
]

CPV_RICERCA = [
    "79952000", "79952100", "79953000", "79954000", "79950000", "79951000", "79956000",
    "79342200", "92000000", "92300000", "92312000", "92331210", "92340000", "92370000",
]

# Segnali positivi (per il pre-filtro, prima dell'AI)
POSITIVI = [
    "animazion", "intratteniment", "spettacol", "event", "festival", "concert", "artisti di strada",
    "busker", "natal", "capodanno", "carnevale", "notte bianca", "scenograf", "allestiment",
    "service audio", "audio", "luci", "gonfiabil", "street marketing", "guerrilla", "esperienzial",
    "convention", "congress", "premiazion", "cerimoni", "gala", "rassegna", "parata", "villaggio",
    "luminari", "segreteria organizzativa", "cartellone", "installazion", "manifestazioni culturali",
    "promozione turistica", "promozione del territorio",
]

# Esclusioni nette
ESCLUSIONI = [
    "centro estivo", "centri estivi", "ludoteca", "ludoteche", "animazione territoriale",
    "animatore digitale", "socio-educativ", "socio educativ", "mensa", "refezione",
    "lavori di", "manutenzione strad", "farmac", "vigilanza armata", "pulizi", "rifiuti",
    "trasporto scolastico", "formazione del personale", "eventi avversi", "eventi sismici",
    "evento sismico", "eventi meteo", "eventi calamitosi", "evento calamitoso",
]

# Per le RdO MEPA (tutta Italia, titoli brevi) servono segnali forti nel titolo
MEPA_FORTI = [
    "event", "animazion", "spettacol", "intratteniment", "festival", "concert", "scenograf",
    "artisti di strada", "natal", "capodanno", "carnevale", "gonfiabil", "service audio",
    "impianto audio", "impianti audio", "audio e luci", "audio-luci", "palco", "convention",
    "congress", "cerimoni", "premiazion", "rassegna", "manifestazion", "allestimento di event",
    "allestimenti per event", "segreteria organizzativa", "street marketing", "promozione turistica",
]
