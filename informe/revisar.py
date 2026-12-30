"""Datos de Crossref para trabajos antiguos de ORCID que no están en la web (solo lectura)."""
import json, sys, os
sys.path.insert(0, ".")
os.environ.setdefault("FICHA_SECRET", "x"); os.environ.setdefault("GMAIL_USER", "x@x.com")
import sistema as S
out = {}
for d in ["10.3389/fpsyg.2011.00136", "10.15366/bibliotecababel2023.4.006", "10.54512/YLTY5400", "10.1101/586768", "10.21203/rs.3.rs-3404499/v1"]:
    m = S.crossref(d)
    if m:
        e = S.from_crossref(m); e["crossref_type"] = m.get("type"); e["relation"] = m.get("relation", {})
        out[d] = e
    else:
        out[d] = None
json.dump(out, open("informe/resultado.json", "w"), ensure_ascii=False, indent=1)
