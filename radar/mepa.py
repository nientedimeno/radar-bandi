"""Vetrina pubblica MEPA: RdO aperte e altri bandi (in costruzione)."""
import re

BASE = "https://www.acquistinretepa.it"
JS = BASE + "/opencms/export/restyle.template/resources/js/vetrina_bandi_dyn-restyle.js"
SERVIZIO = BASE + "/publicservices/vetrineservices/getAltriBandiRdoAperte"


def _contesti(testo, chiave, n=6, prima=300, dopo=2500):
    out = []
    for m in re.finditer(re.escape(chiave), testo):
        out.append(testo[max(0, m.start() - prima):m.end() + dopo])
        if len(out) >= n:
            break
    return out


def diagnostica(sessione):
    js = sessione.get(JS, timeout=60).text
    ctx = {
        "input": _contesti(js, "input: {", 6),
        "callFilterService": _contesti(js, "uri: $scope.callFilterService", 3),
        "EprocAAW": _contesti(js, "EprocAAW.", 4, 200, 800),
    }
    base = {"isArchive": False, "idt": "", "orderBy": {"campo": "dataPubblicazione", "verso": "desc"},
            "paginazione": {"pagina": 1, "itemPagina": 20},
            "strumento": [{"id": "RDO", "label": "RDO APERTE"}], "categoria": [], "stato": [], "tempo": {}}
    varianti = {
        "base": base,
        "idt_null": {**base, "idt": None},
        "pag0": {**base, "paginazione": {"pagina": 0, "itemPagina": 20}},
        "senza_strumento": {k: v for k, v in base.items() if k != "strumento"},
        "wrapper": {"uri": "/publicservices/vetrineservices/getAltriBandiRdoAperte", "method": "POST", "input": base},
    }
    prove = {}
    for nome, corpo in varianti.items():
        try:
            r = sessione.post(SERVIZIO, json=corpo, timeout=60,
                              headers={"Content-Type": "application/json", "Origin": BASE,
                                       "Referer": BASE + "/opencms/opencms/vetrina_bandi.html?filter=RDO"})
            prove[nome] = {"stato": r.status_code, "anteprima": r.text[:1200]}
        except Exception as e:  # noqa: BLE001
            prove[nome] = {"errore": str(e)[:300]}
    return {"contesti": ctx, "prove": prove}
