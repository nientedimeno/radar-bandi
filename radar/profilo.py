"""Profilo aziendale e regole di selezione usati dal filtro AI."""

PROFILO = """Nientedimeno S.r.l. (Salerno), ATECO 93.29.9, PMI abilitata MEPA nella categoria
'Servizi ricreativi, culturali, sportivi e di Organizzazione eventi'.
Attivita: eventi e format personalizzabili per enti pubblici; street marketing e guerrilla marketing;
festival di artisti di strada e festival musicali; cene di gala, cene istituzionali, convention, premiazioni
(intese come ORGANIZZAZIONE dell'evento: spettacoli, scenografie, audio-luci, segreteria organizzativa,
NON il catering); creazione di concept innovativi e scenografie; animazioni e servizi annessi (piazze,
bambini, natalizia, animazione musicale); spettacoli viaggianti teatrali e musicali; noleggio gonfiabili;
noleggio attrezzature audio e video; villaggi tematici, eventi di Natale, Capodanno, estate, notti bianche."""

REGOLE = """- PERTINENTE: l'oggetto riguarda in modo sostanziale una o piu attivita del profilo.
- GARE MISTE (eventi + altro, es. catering, comunicazione, grafica, promozione turistica): PERTINENTI, con categoria 'mista'.
- LUMINARIE natalizie: NON pertinenti se sola fornitura/installazione/noleggio luci; PERTINENTI se nello stesso affidamento ci sono anche eventi, animazione o spettacoli.
- CENTRI ESTIVI, LUDOTECHE, ANIMAZIONE SOCIO-EDUCATIVA, doposcuola, servizi educativi: NON pertinenti.
- CENE: pertinenti solo se l'oggetto e l'organizzazione dell'evento; NON se e solo servizio pasti/catering/mensa.
- NON pertinenti: animazione territoriale (sviluppo locale), animatore digitale (scuole), formazione,
  acquisto spazi pubblicitari, lavori, forniture di beni non legate a eventi (es. arredi, laboratori),
  allestimento di uffici/laboratori/aule, servizi tecnici di ingegneria, eventi atmosferici/sismici.
- Affidamento di un singolo artista o spettacolo (es. concerto di un gruppo, spettacolo teatrale acquistato):
  PERTINENTE come informazione di mercato (categoria 'spettacolo')."""

CATEGORIE = ["eventi_istituzionali", "festival_spettacolo", "animazione_intrattenimento",
             "scenografie_tecnica", "marketing_esperienziale", "mista", "spettacolo", "nessuna"]
