"""
Búsqueda semanal de apariciones en medios (la usa sistema.py, tarea «medios»).

Busca «Duñabeitia» y «Dunabeitia» en fuentes abiertas, descarta lo que ya está en data/medios.json
y clasifica cada resultado:
  clara      -> eres tú (nombre completo o una institución tuya) y es de ciencia o psicología
  dudosa     -> sale el apellido pero falta una de las dos señales: te llega marcada para que decidas
  descartada -> sale el apellido en otro contexto: no te llega ficha, solo aparece en el resumen
Nada se publica sin tu confirmación.
"""
import datetime, difflib, email.utils, re, unicodedata, urllib.parse
import xml.etree.ElementTree as ET
import requests
from bs4 import BeautifulSoup

UA = {"User-Agent": "Mozilla/5.0 (compatible; jonandoni-web/2.0; +https://jonandoni.com)"}
DIAS = 14   # ventana de búsqueda (se solapa con la semana anterior: lo repetido se descarta solo)

YO = ["jon andoni", "j. a. dunabeitia", "j.a. dunabeitia", "ja dunabeitia", "nebrija", "bcbl", "basque center on cognition",
      "cinc", "cognifit", "universidad de la laguna", "catedratico de psicologia", "catedratico en psicologia"]
CIENCIA = ["cerebro", "brain", "lenguaje", "language", "idioma", "lengua", "bilingu", "multilingu", "lectura", "leer", "reading",
           "memoria", "memory", "cognit", "psicolog", "psycholog", "neuro", "mente", "mind", "estudio", "study", "investigacion",
           "research", "cientific", "scientist", "ciencia", "science", "aprendizaje", "learning", "educacion", "palabrota",
           "insulto", "swear", "emocion", "emotion", "vocabulario", "envejecimiento", "ageing", "aging", "garun", "hizkuntza"]
AREAS_KW = [("tabu", ["palabrot", "insult", "taco", "swear", "tabu", "taboo"]),
            ("emo", ["emocion", "emotion", "miedo", "fear", "mentir", "decision", "moral"]),
            ("edad", ["envejec", "mayores", "ageing", "aging", "older", "salud cognitiva"]),
            ("bil", ["biling", "multiling", "idioma", "language learning", "lengua extranjera", "euskera", "segunda lengua"]),
            ("lec", ["lectura", "leer", "reading", "ortograf", "escritura", "dislexia", "alfabet"]),
            ("tec", ["inteligencia artificial", "artificial intelligence", " ia ", "digital", "gemelo", "twin", "pantalla"]),
            ("edu", ["educac", "escuela", "school", "aula", "alumn", "altas capacidades", "docente"]),
            ("sab", ["vocabulario", "palabras", "cultura general", "words", "knowledge"])]


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    return re.sub(r"\s+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip()

def clean(s):
    return re.sub(r"\s+", " ", BeautifulSoup(str(s or ""), "html.parser").get_text(" ")).strip()

def norm_url(u):
    u = re.sub(r"^https?://(www\.|m\.|amp\.)?", "", (u or "").strip().lower()).split("#")[0]
    u = re.sub(r"[?&](utm_[^=&]+|ocid|cmp|ref|fbclid|gclid)=[^&]*", "", u)
    return re.sub(r"(\.html?|/amp|/)$", "", u.rstrip("?&/"))

def domain(u):
    return re.sub(r"^www\.", "", urllib.parse.urlparse(u or "").netloc)

def date_of(s):
    if not s:
        return ""
    try:
        return email.utils.parsedate_to_datetime(s).date().isoformat()
    except Exception:
        m = re.search(r"(\d{4})-?(\d{2})-?(\d{2})", s)
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else ""

def get(url, **kw):
    r = requests.get(url, headers=UA, timeout=25, **kw)
    r.raise_for_status()
    return r


# ---------------------------------------------------------------- fuentes
def rss(url, fuente, idioma="es"):
    root = ET.fromstring(get(url).content)
    out = []
    for it in root.iter("item"):
        src = it.find("source")
        title = clean(it.findtext("title"))
        medio = clean(src.text) if src is not None and src.text else ""
        if not medio:   # Bing: <News:Source>
            medio = next((clean(c.text) for c in it if c.tag.lower().endswith("source") and c.text), "")
        if medio and title.endswith(" - " + medio):
            title = title[: -len(" - " + medio)]
        link = clean(it.findtext("link"))
        if "bing.com" in link and "url=" in link:
            link = urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("url", [link])[0]
        out.append(dict(titulo=title, url=link, medio=medio or domain(link), fecha=date_of(it.findtext("pubDate")),
                        texto=clean(it.findtext("description")), fuente=fuente, idioma=idioma, formato="prensa"))
    return out

def google_news():
    out = []
    for q in ("Duñabeitia", "Dunabeitia"):
        for hl, gl, ceid, lang in (("es", "ES", "ES:es", "es"), ("es-419", "MX", "MX:es-419", "es"), ("en-US", "US", "US:en", "en")):
            url = f"https://news.google.com/rss/search?q={urllib.parse.quote(q + f' when:{DIAS}d')}&hl={hl}&gl={gl}&ceid={ceid}"
            out += rss(url, "Google News", lang)
    return out

def bing_news():
    out = []
    for q in ("Duñabeitia", "Dunabeitia"):
        out += rss(f"https://www.bing.com/news/search?q={urllib.parse.quote(q)}&format=rss&qft=interval%3d%228%22", "Bing News")
    return out

def gdelt():
    j = get("https://api.gdeltproject.org/api/v2/doc/doc", params={"query": "(Duñabeitia OR Dunabeitia)", "mode": "artlist",
            "format": "json", "maxrecords": "100", "timespan": f"{DIAS}d", "sort": "datedesc"}).json()
    return [dict(titulo=clean(a.get("title")), url=a.get("url", ""), medio=a.get("domain", ""), fecha=date_of(a.get("seendate", "")),
                 texto="", fuente="GDELT", idioma="en" if a.get("language") == "English" else "es", formato="prensa")
            for a in j.get("articles", [])]

def podcasts():
    out = []
    for q in ("Duñabeitia", "Dunabeitia"):
        j = get("https://itunes.apple.com/search", params={"term": q, "media": "podcast", "entity": "podcastEpisode", "limit": "50"}).json()
        for a in j.get("results", []):
            out.append(dict(titulo=clean(a.get("trackName")), url=a.get("trackViewUrl", ""), medio=clean(a.get("collectionName")),
                            fecha=(a.get("releaseDate") or "")[:10], texto=clean(a.get("description")), fuente="Pódcast (Apple)",
                            idioma="es", formato="radio"))
    return out

def the_conversation():
    out = []
    for lang, base in (("es", "https://theconversation.com/es"), ("en", "https://theconversation.com")):
        try:
            root = ET.fromstring(get(f"{base}/profiles/jon-andoni-dunabeitia-600571/articles.atom").content)
        except Exception:
            continue
        ns = {"a": "http://www.w3.org/2005/Atom"}
        for e in root.findall("a:entry", ns):
            link = e.find("a:link", ns)
            out.append(dict(titulo=clean(e.findtext("a:title", namespaces=ns)), url=link.get("href") if link is not None else "",
                            medio="The Conversation", fecha=(e.findtext("a:published", namespaces=ns) or "")[:10],
                            texto="Jon Andoni Duñabeitia " + clean(e.findtext("a:summary", namespaces=ns)), fuente="The Conversation",
                            idioma=lang, formato="prensa", tipo="art"))
    return out

def sinc():
    soup = BeautifulSoup(get("https://www.agenciasinc.es/Search", params={"searchText": "Duñabeitia"}).text, "html.parser")
    out = []
    for a in soup.select("a[href*='/Noticias/'], a[href*='/Reportajes/'], a[href*='/Entrevistas/']"):
        t = clean(a.get_text())
        if len(t) > 25:
            out.append(dict(titulo=t, url=urllib.parse.urljoin("https://www.agenciasinc.es", a["href"]), medio="SINC", fecha="",
                            texto="", fuente="SINC", idioma="es", formato="prensa"))
    return out

def bluesky():
    out = []
    for q in ("Duñabeitia", "Dunabeitia"):
        j = get("https://public.api.bsky.app/xrpc/app.bsky.feed.searchPosts", params={"q": q, "limit": "50", "sort": "latest"}).json()
        for p in j.get("posts", []):
            ext = ((p.get("embed") or {}).get("external") or {})
            if not ext.get("uri"):
                continue   # solo publicaciones que enlazan a una pieza de un medio
            out.append(dict(titulo=clean(ext.get("title")) or clean(p.get("record", {}).get("text"))[:140], url=ext["uri"],
                            medio=domain(ext["uri"]), fecha=(p.get("record", {}).get("createdAt") or "")[:10],
                            texto=clean(p.get("record", {}).get("text")) + " " + clean(ext.get("description")),
                            fuente="Bluesky", idioma="es", formato="prensa"))
    return out

FUENTES = [("Google News", google_news), ("Bing News", bing_news), ("GDELT", gdelt), ("Pódcast", podcasts),
           ("The Conversation", the_conversation), ("SINC", sinc), ("Bluesky", bluesky)]


# ---------------------------------------------------------------- clasificación
def page_text(url):
    if not url or "news.google.com" in url:
        return ""
    try:
        r = requests.get(url, headers=UA, timeout=20, stream=True)
        raw = r.raw.read(600_000, decode_content=True)
        soup = BeautifulSoup(raw, "html.parser")
        for t in soup(["script", "style", "nav", "footer", "header", "aside"]):
            t.decompose()
        return clean(soup.get_text(" "))
    except Exception:
        return ""

def fragmento(texto):
    m = re.search(r".{0,140}du[ñn]abeitia.{0,140}", texto, re.I)
    return ("…" + m.group(0).strip() + "…") if m else ""

OTRO_CONTEXTO = ["sporting", "gol", "goles", "defensor", "lateral izquierdo", "lateral derecho", "entrenador", "liga", "jugador",
                 "futbol", "futbolista", "fichaje", "molinon", "candidatura", "candidata", "candidato", "elecciones municipales",
                 "concejal", "concejala", "alcalde", "alcaldesa", "eh bildu", "pnv", "pse", "pse ee", "enmiendas"]
RELACIONADOS = re.compile(r"\bEn\s+[A-Z][\w ]{1,30}\s*\|[^|]{0,220}", re.S)   # «En Xataka | otro artículo…»
OTRO_NOMBRE = re.compile(r"\b([A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)\s+(?:[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+\s+)?Du[ñn]abeitia", re.U)
MIOS = {"Jon", "Andoni", "Prof", "Profesor", "Dr", "Doctor", "Catedrático", "investigador", "psicólogo", "científico"}

def _hay(lista, texto, raiz=False):
    """Palabra completa; con raiz=True basta con que la palabra empiece así (bilingu → bilingüe, bilingual…)."""
    fin = "" if raiz else r"(?![a-z0-9])"
    return any(re.search(r"(?<![a-z0-9])" + re.escape(k) + fin, texto) for k in lista)

def clasificar(c):
    full = RELACIONADOS.sub(" ", c["titulo"] + " " + c["texto"] + " " + page_text(c["url"]))
    if not re.search(r"du[ñn]abeitia", full, re.I):
        return "descartada", "No aparece el apellido en lo que se ha podido leer (fuera de enlaces a otros artículos).", ""
    frag = fragmento(full)
    # ¿otra persona con el mismo apellido? (Iratxe, Izaskun… Duñabeitia, sin «Jon Andoni» en ningún sitio)
    nombres = {m.group(1) for m in OTRO_NOMBRE.finditer(full)}
    if nombres and not (nombres & MIOS) and "jon andoni" not in norm(full):
        return "descartada", f"Es otra persona con tu apellido ({', '.join(sorted(nombres))}).", frag
    # mira solo alrededor de cada mención del apellido
    ventanas = [" " + norm(full[max(0, m.start() - 300): m.end() + 300]) + " " for m in re.finditer(r"du[ñn]abeitia", full, re.I)]
    yo = c.get("tipo") == "art" or any(_hay(YO, v) for v in ventanas)
    sci = any(_hay(CIENCIA, v, True) for v in ventanas) or _hay(CIENCIA, " " + norm(c["titulo"]) + " ", True)
    if re.search(r"du[ñn]abeitia(?:\s*,)?\s+(?:et al|y col|& |and )[^()]{0,40}\(?(?:19|20)\d\d", full, re.I) and not yo:
        return "descartada", "Es una cita bibliográfica a uno de tus trabajos, no una aparición en medios.", fragmento(full)
    otro = all(_hay(OTRO_CONTEXTO, v) for v in ventanas)
    if otro and not yo:
        return "descartada", "Sale el apellido en un contexto de deporte o política local.", frag
    if yo and sci:
        return "clara", "Sale tu nombre o una institución tuya y el tema es de ciencia.", frag
    if yo or sci:
        falta = "no he encontrado tu nombre completo ni tus instituciones" if not yo else "el tema no parece de ciencia o psicología"
        return "dudosa", f"Sale el apellido, pero {falta}. Revísalo.", frag
    return "descartada", "Sale el apellido en un contexto que no parece tuyo ni de ciencia.", frag

def area_de(c):
    t = " " + norm(c["titulo"] + " " + c["texto"]) + " "
    return next((a for a, kws in AREAS_KW if any(k in t for k in kws)), "div")


# ---------------------------------------------------------------- búsqueda
def buscar(existentes, ignoradas, abiertas):
    """Devuelve (candidatas clasificadas, avisos de fuentes que fallaron)."""
    urls = {norm_url(e.get("url")) for e in existentes if e.get("url")}
    titulos = [norm(e.get("titulo")) for e in existentes]
    hoy = datetime.date.today()
    todas, fallos = [], []
    for nombre, fn in FUENTES:
        try:
            todas += fn()
        except Exception as ex:
            fallos.append(f"{nombre}: {type(ex).__name__} {str(ex)[:120]}")
    vistas, out = set(), []
    for c in todas:
        if not c.get("titulo") or not c.get("url"):
            continue
        if c.get("fecha"):
            try:
                if (hoy - datetime.date.fromisoformat(c["fecha"])).days > 45:
                    continue
            except ValueError:
                c["fecha"] = ""
        nu, nt = norm_url(c["url"]), norm(c["titulo"])
        key = "medio:" + (nu or nt)[:120]
        if key in vistas or key in ignoradas or key in abiertas or nu in urls:
            continue
        if any(difflib.SequenceMatcher(None, nt, x).ratio() > .9 for x in titulos if x):
            continue   # mismo titular que una pieza ya publicada (p. ej. otro enlace al mismo artículo)
        vistas.add(key)
        titulos.append(nt)
        c["key"] = key
        c["clase"], c["motivo"], c["fragmento"] = clasificar(c)
        c["area"] = area_de(c)
        c.setdefault("tipo", "ent" if c["formato"] == "radio" else "not")
        out.append(c)
    orden = {"clara": 0, "dudosa": 1, "descartada": 2}
    out.sort(key=lambda c: c.get("fecha") or "", reverse=True)
    out.sort(key=lambda c: orden[c["clase"]])
    return out, fallos
