"""
Sistema automático de jonandoni.com (versión Vercel)

  python sistema.py prueba      -> te envía una ficha de prueba (no cambia la web)
  python sistema.py quincenal   -> citas + novedades de ORCID + errores + resumen (días 1 y 15)
  python sistema.py buzon       -> lee tus respuestas por correo (cada 10 minutos)
  python sistema.py medios      -> busca apariciones en medios y te manda una ficha por cada una (lunes)
  python sistema.py aviso_error -> te avisa por correo si una tarea falla

Publicar = añadir a data/publications.json, guardar el PDF en public/ y fabricar la web (build.py).
Al guardarse los cambios en GitHub, Vercel publica la web sola en 1-2 minutos.
"""
import datetime, difflib, email, hashlib, hmac, imaplib, json, os, re, smtplib, subprocess, sys, traceback
import unicodedata, urllib.parse
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr
import requests
from bs4 import BeautifulSoup

CFG = json.load(open("config.json", encoding="utf-8"))
PUBS, I18N, CIT = "data/publications.json", "data/i18n.json", "data/citations.json"
IGN, FICHAS, PROC = "data/ignored.json", "data/fichas.json", "data/procesados.json"
MEDIOS = "data/medios.json"
TODAY = datetime.date.today()
UA = {"User-Agent": "jonandoni-web/2.0 (+https://jonandoni.com)"}
HDR = "X-Jonandoni-Sistema"
MARK = "✂ Escribe tu respuesta encima de esta línea ✂"


# ---------------------------------------------------------------- utilidades
def load(p, d=None):
    try:
        return json.load(open(p, encoding="utf-8"))
    except FileNotFoundError:
        return d

def save(p, o):
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    json.dump(o, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

def ws(s):
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip()

def norm(s):
    s = unicodedata.normalize("NFKD", ws(s).lower())
    return re.sub(r"[^a-z0-9]+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip()

def slug(s):
    return norm(s).replace(" ", "-")

def normdoi(d):
    d = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", ws(d), flags=re.I)
    return d.rstrip(".")

def similar(a, b):
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()

def esc(s):
    return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def log(*a):
    print(*a, flush=True)

def topics():
    return load(I18N, {}).get("topics_order", []) or sorted({e["topic"] for e in load(PUBS, [])})

def build():
    subprocess.run([sys.executable, "build.py"], check=True)


# ---------------------------------------------------------------- fuentes externas
def crossref(doi):
    r = requests.get("https://api.crossref.org/works/" + urllib.parse.quote(doi), headers=UA, timeout=30)
    return r.json()["message"] if r.ok else None

def initials(given):
    return " ".join(p[0].upper() + "." for p in re.split(r"[\s\-]+", given or "") if p)

def apa_authors(a):
    """'Duñabeitia, J.A.; Pérez, M.' -> 'Duñabeitia, J. A., & Pérez, M.' (formato APA 7)"""
    parts = [p.strip() for p in (a or "").split(";") if p.strip()]
    etal = parts and parts[-1].lower().startswith("et al")
    if etal:
        parts = parts[:-1]
    parts = [re.sub(r"\.(?=[A-ZÁÉÍÓÚÑ])", ". ", p) for p in parts]
    if etal:
        return ", ".join(parts) + ", et al."
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + ", & " + parts[-1] if parts else ""

def apa(e):
    """Cita APA 7 a partir de los datos de la ficha (artículos y capítulos)."""
    au = apa_authors(e["authors"])
    year = "en prensa" if "prensa" in e["journal"].lower() else e["year"]
    seg = [x for x in e["journal"].split(" · ") if not x.startswith("DOI") and not re.fullmatch(r"\d{4}", x) and "prensa" not in x.lower()]
    doi = f" https://doi.org/{e['doi']}" if e.get("doi") else ""
    m = re.match(r"^In:\s*(.+?)\s*\(Eds?\.\),\s*(.+)$", seg[0]) if seg else None
    if m:   # capítulo de libro
        eds = [x.strip() for x in re.split(r",\s*(?=[^,]+,\s*[A-ZÁÉÍÓÚÑ]\.)", m.group(1)) if x.strip()]
        eds = [" ".join(reversed([y.strip() for y in x.split(",", 1)])) if "," in x else x for x in eds]
        eds = [re.sub(r"\.(?=[A-ZÁÉÍÓÚÑ])", ". ", x) for x in eds]
        eds_s = eds[0] if len(eds) == 1 else (" & ".join(eds) if len(eds) == 2 else ", ".join(eds[:-1]) + ", & " + eds[-1])
        pages = next((x for x in seg[1:] if re.search(r"\d", x)), "")
        pub = f" {e['publisher']}." if e.get("publisher") else ""
        return (f"{au} ({year}). {e['title']}. In {eds_s} ({'Eds.' if len(eds) > 1 else 'Ed.'}), {m.group(2)}"
                + (f" (pp. {pages})" if pages else "") + "." + pub + doi)
    j = seg[0] if seg else ""
    rest = ", ".join(seg[1:])
    return f"{au} ({year}). {e['title']}. {j}" + (f", {rest}" if rest else "") + "." + doi

def from_crossref(m):
    au = [f"{a.get('family', '')}, {initials(a.get('given', '')).replace(' ', '')}".strip(", ") for a in m.get("author", [])]
    authors = "; ".join(au[:10]) + ("; et al." if len(au) > 10 else "")
    title = ws(re.sub(r"<[^>]+>", "", (m.get("title") or [""])[0]))
    t = m.get("type", "")
    ct = m.get("container-title") or [""]
    journal = max(ct, key=len) if t.startswith("book") else ct[0]   # en capítulos: el título del libro, no la colección
    dp = (m.get("issued") or m.get("published") or {}).get("date-parts", [[TODAY.year]])
    year = dp[0][0] or TODAY.year
    vol, iss = m.get("volume", ""), m.get("issue", "")
    vi = f"{vol}({iss})" if vol and iss else vol
    pages = m.get("page") or m.get("article-number") or ""
    doi = normdoi(m.get("DOI", ""))
    pages = pages.replace("-", "–")
    if t.startswith("book") and m.get("editor"):
        eds = ", ".join(f"{x.get('family', '')}, {initials(x.get('given', '')).replace(' ', '')}" for x in m["editor"])
        journal = f"In: {eds} (Eds.), {journal}"
        vi = ""
    line = " · ".join(x for x in [journal, str(year), ", ".join(x for x in [vi, pages] if x), f"DOI: {doi}" if doi else ""] if x)
    typ = "Capítulo / libro" if t.startswith("book") else ("Conferencia" if "proceedings" in t else "Artículo")
    if re.search(r"\breview\b", title, re.I) and typ == "Artículo":
        typ = "Review"
    e = {"year": year, "topic": "", "type": typ, "title": title, "authors": authors, "journal": line,
         "journal_en": line, "doi": doi, "pdf": "", "source": f"https://doi.org/{doi}" if doi else ""}
    pub = m.get("publisher", "")
    if t.startswith("book") and pub:
        e["publisher"] = "Springer" if pub.lower().startswith("springer") else pub
    e["citation"] = apa(e)
    return e

def orcid_works():
    r = requests.get(f"https://pub.orcid.org/v3.0/{CFG['orcid']}/works", headers={**UA, "Accept": "application/json"}, timeout=30)
    r.raise_for_status()
    out = []
    for g in r.json().get("group", []):
        s = g["work-summary"][0]
        ids = (s.get("external-ids") or {}).get("external-id") or []
        doi = next((normdoi(i["external-id-value"]) for i in ids if i.get("external-id-type") == "doi"), "")
        year = int(((s.get("publication-date") or {}).get("year") or {}).get("value") or 0)
        out.append({"title": s["title"]["title"]["value"], "doi": doi, "year": year})
    return out


# ---------------------------------------------------------------- revisión de errores
def entry_key(e):
    return f"{e['year']}-{slug(e['title'])[:60]}"

def local_file(url):
    u = re.sub(r"^https?://(www\.)?jonandoni\.com", "", url or "")
    return "public" + urllib.parse.unquote(u) if u.startswith("/") else None

def find_errors(entries):
    out, seen = [], {}
    for e in entries:
        k = entry_key(e)
        if e.get("source"):
            host = urllib.parse.urlparse(e["source"]).netloc
            if not host or ".." in host or "." not in host.strip("."):
                out.append((f"corr:{k}:fuente", "Enlace roto", f"El enlace «Fuente original» está mal formado:\n{e['source']}",
                            dict(e, source=f"https://doi.org/{e['doi']}" if e.get("doi") else "")))
        if e.get("pdf"):
            fn = e["pdf"].lower().rsplit("/", 1)[-1]
            if not fn.endswith(".pdf"):
                out.append((f"corr:{k}:nopdf", "No es un PDF", f"El archivo vinculado no es un PDF:\n{e['pdf']}\n\nAdjunta el PDF correcto al responder.", dict(e)))
            lf = local_file(e["pdf"])
            if lf and not os.path.exists(lf):
                out.append((f"corr:{k}:pdfcaido", "PDF no encontrado", f"No encuentro el archivo del PDF:\n{e['pdf']}\n\nAdjunta el PDF al responder.", dict(e)))
            code = re.search(r"(s\d{5}-\d{3}-\d{5}-[0-9x])", fn)
            if code and e.get("doi") and code.group(1) not in e["doi"].lower():
                out.append((f"corr:{k}:pdfotro", "PDF de otro artículo",
                            f"El nombre del PDF ({fn}) no corresponde con el DOI {e['doi']}. Puede ser el PDF de otro trabajo.\n\nAdjunta el PDF correcto al responder.", dict(e)))
        key = normdoi(e.get("doi", "")).lower() or norm(e["title"])
        if key in seen:
            out.append((f"corr:{k}:duplicado", "Posible duplicado",
                        f"Parece la misma publicación que «{seen[key]['title']}» ({seen[key]['year']}). Pulsa Ignorar si no lo es.", dict(e)))
        seen[key] = e
    for e in entries:   # en prensa o sin DOI: ¿ya está publicado?
        if e.get("doi") and "prensa" not in e["journal"].lower():
            continue
        try:
            r = requests.get("https://api.crossref.org/works", headers=UA, timeout=30, params={
                "query.bibliographic": e["title"], "query.author": CFG["author_surname"], "rows": 3})
            for it in r.json()["message"]["items"]:
                if it.get("DOI") and similar((it.get("title") or [""])[0], e["title"]) > .92 and normdoi(it["DOI"]).lower() != normdoi(e.get("doi", "")).lower():
                    n = from_crossref(it)
                    n.update(topic=e["topic"], type=e["type"], pdf=e["pdf"])
                    out.append((f"corr:{entry_key(e)}:publicado", "Ya publicado",
                                "Tenías este trabajo en prensa o sin DOI, y ya aparece publicado. Te propongo actualizarlo.", n))
                    break
        except Exception:
            pass
    return out


# ---------------------------------------------------------------- correo
def gmail_user():
    return os.environ["GMAIL_USER"].strip()

def buzon():
    u, d = gmail_user().split("@")
    return f"{u}+{CFG.get('alias', 'jonandoni')}@{d}"

def token(n):
    return hmac.new(os.environ["FICHA_SECRET"].encode(), str(n).encode(), hashlib.sha256).hexdigest()[:8]

def send(subject, html, text):
    m = EmailMessage()
    m["From"] = f"Web jonandoni.com <{gmail_user()}>"
    m["To"] = buzon()
    cc = [x for x in CFG.get("copia_a", []) if x]
    if cc:
        m["Cc"] = ", ".join(cc)
    m["Subject"] = subject
    m["Message-ID"] = make_msgid(domain="jonandoni.com")
    m[HDR] = "1"
    m.set_content(text)
    m.add_alternative(html, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
        s.login(gmail_user(), os.environ["GMAIL_APP_PASSWORD"].replace(" ", ""))
        s.send_message(m)
    log("Correo enviado:", subject)

def webbtn(label, f, accion, etiqueta="", color="#0f6fa8"):
    """Botón que abre una página de jonandoni.com para confirmar (funciona en cualquier móvil o correo)."""
    q = {"n": f["n"], "c": token(f["n"]), "a": accion, "t": f["title"][:80]}
    if etiqueta:
        q["e"] = etiqueta
    href = CFG.get("web", "https://jonandoni.com") + "/api/ficha?" + urllib.parse.urlencode(q)
    return (f'<a href="{esc(href)}" style="display:inline-block;margin:4px 6px 4px 0;padding:10px 14px;border-radius:8px;'
            f'background:{color};color:#fff;text-decoration:none;font-weight:600;font-size:14px">{esc(label)}</a>')

def btn(label, subject, body, color="#0f6fa8"):
    href = "mailto:" + buzon() + "?subject=" + urllib.parse.quote(subject) + "&body=" + urllib.parse.quote(body)
    return (f'<a href="{href}" style="display:inline-block;margin:4px 6px 4px 0;padding:10px 14px;border-radius:8px;'
            f'background:{color};color:#fff;text-decoration:none;font-weight:600;font-size:14px">{esc(label)}</a>')

def ficha_rows(e):
    rows = [("Etiqueta", e.get("topic") or "— (elígela abajo)"), ("Tipo", e.get("type")), ("Año", e.get("year")),
            ("Título", e.get("title")), ("Autores", e.get("authors")), ("Revista", e.get("journal")),
            ("DOI", e.get("doi")), ("Fuente", e.get("source")),
            ("PDF", "recibido ✓ (" + e["pdf_nombre"] + ")" if e.get("pdf_pendiente") else (e.get("pdf") or "— (adjúntalo al responder)")),
            ("Cita APA", e.get("citation"))]
    return "".join(f'<tr><td style="padding:4px 10px 4px 0;color:#5c6b7d;vertical-align:top;white-space:nowrap">{k}</td>'
                   f'<td style="padding:4px 0">{esc(v)}</td></tr>' for k, v in rows)

def edit_body(e):
    return ("publicar\n\n"
            f"etiqueta: {e.get('topic', '')}\ntipo: {e.get('type', '')}\naño: {e.get('year', '')}\n"
            f"título: {e.get('title', '')}\nautores: {e.get('authors', '')}\nrevista: {e.get('journal', '')}\n"
            f"revista_en: {e.get('journal_en', '')}\ndoi: {e.get('doi', '')}\nfuente: {e.get('source', '')}\n"
            f"cita: {e.get('citation', '')}\n\n"
            "(Corrige las líneas que haga falta y, si tienes el PDF, adjúntalo antes de enviar)\n")

def mail_ficha(f):
    if f["kind"] == "medio":
        return mail_medio(f)
    e, n = f["entry"], f["n"]
    subj = f"[jonandoni-web] Ficha {n} · {token(n)} · {f['title']}"
    re_subj = "Re: " + subj
    if f["kind"] in ("nueva", "prueba") and not e.get("topic"):
        buttons = "<p style='margin:14px 0 4px'><b>Publicar con la etiqueta:</b></p>" + "".join(
            webbtn(t, f, "publicar", t) for t in topics())
    elif f["kind"] == "info":
        buttons = ""
    else:
        buttons = webbtn("✅ Publicar" if f["kind"] == "nueva" else "✅ Aplicar", f, "publicar", color="#1a7f37")
    if f["kind"] != "info":
        buttons += btn("✏️ Corregir datos…", re_subj, edit_body(e), "#5c6b7d")
    buttons += webbtn("Ignorar", f, "ignorar", color="#b3261e")
    table = f"<table style='border-collapse:collapse;font-size:14px;margin:6px 0 10px'>{ficha_rows(e)}</table>" if e else ""
    html = f"""<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;font-size:15px;color:#142033;max-width:640px">
<p style="font-size:13px;color:#5c6b7d;margin:0 0 6px">Web jonandoni.com · Ficha {n}</p>
<h2 style="font-size:19px;margin:0 0 10px;font-family:Georgia,serif;color:#061a33">{esc(f['heading'])}</h2>
<p style="margin:0 0 12px">{f['why']}</p>{table}{buttons}
<p style="font-size:13px;color:#5c6b7d;margin-top:14px">Los botones abren una página de tu web para <b>confirmar</b>; en 1-2 minutos recibirás la confirmación por correo. Para <b>añadir o cambiar el PDF</b>, o corregir datos, <b>responde a este correo</b> (adjunta el PDF y escribe <i>publicar</i>). Nada se publica sin tu confirmación.</p>
<p style="font-size:12px;color:#8c959f;border-top:1px solid #d0d7de;padding-top:8px;margin-top:18px">{MARK}</p></div>"""
    text = (f"{f['heading']}\n\n{re.sub('<[^>]+>', '', f['why'])}\n\n" + edit_body(e).replace("publicar\n\n", "") +
            "\nResponde con 'publicar' (y la etiqueta, si falta) o 'ignorar'. Adjunta el PDF si lo tienes.\n\n" + MARK)
    send(subj, html, text)

def new_ficha(kind, key, heading, why, entry, title=None):
    fs = load(FICHAS, {"next": 1, "items": {}})
    if any(x["key"] == key and x["status"] == "abierta" for x in fs["items"].values()):
        return None
    n = fs["next"]; fs["next"] += 1
    icon = {"nueva": "🆕 ", "correccion": "🛠 ", "prueba": "🧪 ", "info": "ℹ️ ", "medio": "📰 "}.get(kind, "")
    f = {"n": n, "kind": kind, "key": key, "heading": heading, "why": why, "entry": entry,
         "title": icon + (title or entry.get("title") or heading)[:70], "status": "abierta", "created": TODAY.isoformat()}
    fs["items"][str(n)] = f
    save(FICHAS, fs)
    mail_ficha(f)
    return f

def open_keys():
    return {x["key"] for x in load(FICHAS, {"items": {}})["items"].values() if x["status"] == "abierta"}

def close_ficha(n, status):
    fs = load(FICHAS)
    fs["items"][str(n)].update(status=status, closed=TODAY.isoformat())
    save(FICHAS, fs)

def confirm(f, ok, detail):
    lines = detail.splitlines()
    subj = f"[jonandoni-web] {'✅' if ok else '⚠️'} Ficha {f['n']}: {f['title']}"
    html = (f'<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;font-size:15px;max-width:640px">'
            f'<p style="font-size:17px;color:{"#1a7f37" if ok else "#9a6700"};font-weight:600">{esc(lines[0])}</p>'
            + (f'<p style="white-space:pre-wrap;font-size:14px">{esc(chr(10).join(lines[1:]))}</p>' if len(lines) > 1 else "") +
            (f'<p><a href="https://jonandoni.com/medios/">Ver medios (ES)</a> · <a href="https://jonandoni.com/en/media/">(EN)</a>'
             if f.get("kind") == "medio" else
             f'<p><a href="https://jonandoni.com/publicaciones-cientificas/">Ver publicaciones (ES)</a> · <a href="https://jonandoni.com/en/publications/">(EN)</a>')
            + ' · la web se actualiza en 1-2 minutos.</p></div>')
    send(subj, html, detail)


# ---------------------------------------------------------------- leer tus respuestas
FIELDS = {"etiqueta": "topic", "tipo": "type", "ano": "year", "titulo": "title", "autores": "authors",
          "revista": "journal", "revista en": "journal_en", "doi": "doi", "fuente": "source", "cita": "citation"}
CUT = re.compile(r"^\s*(>|✂|-{2,}\s*(Original|Mensaje original)|_{5,}|(On|El) .{5,200}(wrote|escribió)\s*:|(From|De|Enviado el|Sent):\s)", re.I)

def parse_fields(text):
    out = {}
    for line in (text or "").splitlines():
        m = re.match(r"^\s*([^:\n]{2,20}):\s?(.*)$", line)
        if m and norm(m.group(1)) == "cita apa":
            out["citation"] = ws(m.group(2)); continue
        if m and norm(m.group(1)) in FIELDS:
            out[FIELDS[norm(m.group(1))]] = ws(m.group(2))
    return out

def own_part(text):
    out = []
    for line in text.replace("\r", "").split("\n"):
        if CUT.match(line):
            break
        out.append(line)
    return "\n".join(out)

def match_topic(v):
    i18n, ts = load(I18N, {}), topics()
    en = {norm(i18n.get("topics", {}).get(t, t)): t for t in ts}
    for t in ts:
        if norm(v) == norm(t):
            return t
    if norm(v) in en:
        return en[norm(v)]
    cand = [t for t in ts if norm(v) and norm(t).startswith(norm(v))]
    return cand[0] if len(cand) == 1 else None

def decode(s):
    return str(make_header(decode_header(s or "")))

def body_text(msg):
    plain = html = None
    for p in msg.walk():
        if p.get_content_maintype() == "multipart" or p.get_filename():
            continue
        if p.get_content_type() == "text/plain" and plain is None:
            plain = p.get_payload(decode=True).decode(p.get_content_charset() or "utf-8", "replace")
        elif p.get_content_type() == "text/html" and html is None:
            html = p.get_payload(decode=True).decode(p.get_content_charset() or "utf-8", "replace")
    if plain is None and html:
        plain = BeautifulSoup(html, "html.parser").get_text("\n")
    return plain or ""

def pdfs_of(msg):
    out = []
    for p in msg.walk():
        if p.get_content_maintype() == "multipart":
            continue
        name, data = decode(p.get_filename() or ""), p.get_payload(decode=True)
        if data and data[:4] == b"%PDF":
            out.append((name or "documento.pdf", data))
    return out

def all_mail(im):
    for b in im.list()[1] or []:
        line = b.decode(errors="replace")
        if "\\All" in line:
            return line.split(' "/" ')[-1]
    return "INBOX"

def cmd_buzon():
    try:
        retry_citations()
    except Exception as ex:   # un fallo de Scholar nunca debe parar el buzón
        log("Reintento de citas fallido:", ex)
    proc = load(PROC, [])
    im = imaplib.IMAP4_SSL("imap.gmail.com")
    im.login(gmail_user(), os.environ["GMAIL_APP_PASSWORD"].replace(" ", ""))
    im.select(all_mail(im), readonly=True)
    ids = []
    for q in ('"subject:(jonandoni-web Ficha) newer_than:30d"', f'"{{to:{buzon()} deliveredto:{buzon()}}} newer_than:30d"'):
        typ, data = im.search(None, "X-GM-RAW", q)
        ids += [i for i in (data[0].split() if data and data[0] else []) if i not in ids]
    allowed = [a.lower() for a in CFG.get("remitentes_permitidos", []) if a] + [gmail_user().lower()]
    for i in ids:
        msg = email.message_from_bytes(im.fetch(i, "(RFC822)")[1][0][1])
        mid = msg.get("Message-ID", "") or f"id-{i.decode()}"
        if mid in proc or msg.get(HDR):
            continue
        proc.append(mid); save(PROC, proc[-800:])
        handle_reply(decode(msg.get("Subject")), parseaddr(msg.get("From", ""))[1].lower(), body_text(msg), pdfs_of(msg), allowed)
    im.logout()

def handle_reply(subject, sender, text, pdfs, allowed):
    m = re.search(r"Ficha (\d+) · ([0-9a-f]{8})", subject)
    if re.search(r"mailer-daemon|postmaster|no-?reply", sender):
        return
    if not m:
        if re.search(r"\bnueva publicacion\b", norm(subject)) and not norm(subject).startswith(("re ", "fw", "rv")):
            nueva_manual(sender, own_part(text), pdfs, allowed)
        else:   # nunca te quedas sin respuesta
            send("[jonandoni-web] ⚠️ No he entendido tu correo",
                 f"<p>He recibido tu correo «{esc(subject)}» (desde {esc(sender)}), pero no sé qué hacer con él.</p>"
                 "<p>Para añadir una publicación, el asunto debe ser <b>Nueva publicación</b>. Para responder a una ficha, usa sus botones.</p>",
                 f"He recibido tu correo «{subject}», pero no sé qué hacer con él.")
        return
    n = int(m.group(1))
    if not hmac.compare_digest(m.group(2), token(n)):
        log("Código de ficha incorrecto; se ignora:", subject)
        send("[jonandoni-web] ⚠️ No reconozco esa ficha", f"<p>He recibido «{esc(subject)}», pero su código no es válido. No he hecho nada.</p>",
             f"He recibido «{subject}», pero su código no es válido.")
        return
    # El código secreto de la ficha ya garantiza que la respuesta es tuya. Así también valen
    # respuestas enviadas desde cualquiera de tus direcciones (alias de Gmail, Outlook, iCloud...)
    # e incluso las que Gmail no llegó a entregar: se leen desde tu carpeta de Enviados.
    if CFG.get("solo_remitentes_permitidos") and sender not in allowed:
        log("Remitente no autorizado:", sender); return
    f = load(FICHAS, {"items": {}})["items"].get(str(n))
    if not f:
        return
    if f["status"] != "abierta":
        confirm(f, False, f"Esta ficha ya estaba cerrada ({f['status']}). No he hecho nada."); return
    mine = own_part(text)
    words = set(norm(mine).split())
    try:
        if "ignorar" in words:
            ign = load(IGN, {}); ign[f["key"]] = TODAY.isoformat(); save(IGN, ign)
            close_ficha(n, "ignorada")
            confirm(f, True, "De acuerdo, no volveré a preguntarte por esto.")
        elif words & {"publicar", "aplicar"}:
            ok, detail = apply_ficha(f, parse_fields(mine), mine, pdfs)
            if ok:
                close_ficha(n, "publicada")
            confirm(f, ok, detail)
        else:
            confirm(f, False, "No he encontrado la palabra «publicar» ni «ignorar» en tu respuesta.\nVuelve a pulsar uno de los botones del correo de la ficha.")
    except Exception:
        confirm(f, False, "Ha habido un error al procesar tu respuesta. No se ha publicado nada.\n" + traceback.format_exc()[-1200:])
        raise

def nueva_manual(sender, text, pdfs, allowed):
    """Correo tuyo con asunto 'Nueva publicación' + DOI (+ PDF) -> ficha para revisar."""
    # No se filtra por remitente: nada se publica sin tu respuesta a la ficha (con su código secreto).
    entries, fields = load(PUBS, []), parse_fields(text)
    m = re.search(r"10\.\d{4,9}/[^\s<>\"']+", text)
    doi = normdoi(m.group(0).rstrip(".,;)")) if m else normdoi(fields.get("doi", ""))
    e = None
    if doi:
        if any(normdoi(x.get("doi", "")).lower() == doi.lower() for x in entries):
            return send("[jonandoni-web] ⚠️ Esa publicación ya está en tu web",
                        f"<p>El DOI <b>{esc(doi)}</b> ya está en tu web. No he hecho nada.</p>", f"El DOI {doi} ya está en tu web.")
        cr = crossref(doi)
        if cr:
            e = from_crossref(cr)
    if e is None:
        if not fields.get("title"):
            return send("[jonandoni-web] ⚠️ No he podido leer tu nueva publicación",
                        "<p>No he encontrado un DOI válido. Escríbelo en el correo (por ejemplo <code>10.1007/978-3-032-18746-8_26</code>) "
                        "o, si no tiene DOI, indica al menos estas líneas:</p><pre>título: …\nautores: Apellido, I.; Apellido, I.\nrevista: …\naño: 2026</pre>",
                        "No he encontrado un DOI válido. Escríbelo en el correo o indica título, autores, revista y año.")
        e = {"year": TODAY.year, "topic": "", "type": "Artículo", "title": "", "authors": "", "journal": "",
             "journal_en": "", "doi": doi, "pdf": "", "source": f"https://doi.org/{doi}" if doi else "", "citation": ""}
    e.update({k: v for k, v in fields.items() if v})
    if fields.get("topic"):
        e["topic"] = match_topic(fields["topic"]) or ""
    e["journal_en"] = e.get("journal_en") or e["journal"]
    if not fields.get("citation") and (fields or not e.get("citation")):
        e["citation"] = apa(e)
    path = None
    if pdfs:
        os.makedirs("data/pdf_pendientes", exist_ok=True)
        path = f"data/pdf_pendientes/{slug(doi or e['title'])[:60]}.pdf"
        open(path, "wb").write(pdfs[-1][1])
        e.update(pdf_pendiente=path, pdf_nombre=pdfs[-1][0])
    f = new_ficha("nueva", f"nueva:{(doi or slug(e['title'])[:60]).lower()}", "Nueva publicación (enviada por ti)",
                  "Revisa los datos y la cita APA. Si todo está bien, elige la etiqueta para publicarla."
                  + (" El PDF que adjuntaste ya está guardado: no hace falta volver a enviarlo." if pdfs else ""), e)
    if f is None:
        if path:
            os.remove(path)
        send("[jonandoni-web] ⚠️ Ya tienes una ficha abierta para esa publicación",
             "<p>Ya te envié una ficha para esa publicación y está pendiente de tu respuesta. Búscala en tu correo.</p>",
             "Ya tienes una ficha abierta para esa publicación.")

def apply_ficha(f, fields, raw, pdfs):
    if f["kind"] == "medio":
        return apply_medio(f, fields, raw)
    entries = load(PUBS, [])
    e = dict(f["entry"]); e.update({k: v for k, v in fields.items() if v})
    if not fields.get("topic"):   # respuesta libre: "publicar salud cognitiva"
        hit = next((t for t in sorted(topics(), key=len, reverse=True) if f" {norm(t)} " in f" {norm(raw)} "), None)
        if hit:
            e["topic"] = hit
    topic = match_topic(e.get("topic", ""))
    if not topic:
        return False, (f"Falta la etiqueta o no la reconozco («{e.get('topic', '')}»). No he publicado nada.\n"
                       "Vuelve al correo de la ficha y pulsa el botón de la etiqueta que quieras.")
    e["topic"] = topic
    e["year"] = int(re.sub(r"\D", "", str(e.get("year", ""))) or TODAY.year)
    e["doi"] = normdoi(e.get("doi", ""))
    if e["doi"] and not e.get("source"):
        e["source"] = f"https://doi.org/{e['doi']}"
    e["journal_en"] = (fields.get("journal_en") or e.get("journal_en") or e["journal"]).replace("En prensa", "In press")
    if f["kind"] == "prueba":
        pdf = f"PDF recibido: {pdfs[0][0]} ({len(pdfs[0][1]) // 1024} KB)" if pdfs else "Sin PDF adjunto"
        return True, (f"¡La prueba ha funcionado! Tu respuesta ha llegado y el sistema la ha entendido.\n"
                      f"Etiqueta elegida: {topic}\n{pdf}\n(Es una prueba: no se ha cambiado nada en la web.)")
    note = ""
    pend = e.pop("pdf_pendiente", None); e.pop("pdf_nombre", None)
    if not pdfs and pend and os.path.exists(pend):
        pdfs = [("guardado.pdf", open(pend, "rb").read())]
    if pend and os.path.exists(pend):
        os.remove(pend)
    if pdfs:
        fam = slug(e["authors"].split(",")[0]) or "articulo"
        words = [w for w in slug(e["title"]).split("-") if len(w) > 3][:6]
        rel = f"/wp-content/uploads/{TODAY:%Y/%m}/{fam}-{e['year']}-{'-'.join(words)}.pdf"
        os.makedirs(os.path.dirname("public" + rel), exist_ok=True)
        open("public" + rel, "wb").write(pdfs[-1][1])
        e["pdf"] = rel
        note = "PDF guardado y vinculado."
    elif not e.get("pdf"):
        note = "Sin PDF: aparece como «PDF pendiente»."
    changed = {k for k, v in fields.items() if v and k not in ("topic", "citation") and v != str(f["entry"].get(k, ""))}
    if fields.get("citation") and fields["citation"] != f["entry"].get("citation"):
        e["citation"] = fields["citation"]   # la has corregido tú
    elif changed or not e.get("citation"):
        e["citation"] = apa(e)
    if changed or fields.get("citation"):
        e.pop("citation_en", None)
    e.pop("publisher", None)
    e.pop("search", None)
    if f["kind"] == "nueva":
        pos = next((i for i, x in enumerate(entries) if x["year"] <= e["year"]), len(entries))
        entries.insert(pos, e)
    else:
        k = f["key"].split(":")[1]
        i = next((i for i, x in enumerate(entries) if entry_key(x) == k), None)
        if i is None:
            return False, "No he encontrado esta publicación en la lista (¿ya se corrigió?). No he hecho nada."
        entries[i] = e
        entries.sort(key=lambda x: -x["year"])   # por si cambió el año (mantiene el orden dentro de cada año)
    save(PUBS, entries)
    build()
    ign = load(IGN, {}); ign[f["key"]] = TODAY.isoformat(); save(IGN, ign)
    fs = load(FICHAS)   # cierra otras fichas abiertas del mismo trabajo
    for x in fs["items"].values():
        if x["status"] == "abierta" and x["n"] != f["n"] and x["kind"] == "nueva" and similar(x["entry"].get("title", ""), e["title"]) > .9:
            x["status"] = "duplicada"
    save(FICHAS, fs)
    return True, f"Publicado en español e inglés. {note}\nLa web tiene ahora {len(entries)} publicaciones."


# ---------------------------------------------------------------- medios de comunicación
import medios as MED, medios_busqueda as MB

M_FIELDS = {"medio": "medio", "fecha": "fecha", "titular": "titulo", "enlace": "url", "tema": "area", "formato": "formato", "tipo": "tipo"}
AREA_POR_NOMBRE = {norm(n): k for k, (es, en) in MED.AREAS.items() for n in (es, en, k)}
TIPO_POR_NOMBRE = {norm(n): k for k, (es, en) in MED.TIPOS.items() for n in (es, en, k)}
FMT_POR_NOMBRE = {norm(n): k for k, (es, en) in MED.FORMATOS.items() for n in (es, en, k)}

def medio_rows(e):
    rows = [("Clasificación", ("✅ Clara" if e.get("clase") == "clara" else "⚠️ Dudosa") + " · " + e.get("motivo", "")),
            ("Medio", e.get("medio")), ("Fecha", e.get("fecha") or "— (corrígela si la sabes)"), ("Titular", e.get("titulo")),
            ("Tema", MED.AREAS.get(e.get("area"), ("",))[0]), ("Formato", MED.FORMATOS.get(e.get("formato"), ("",))[0]),
            ("Tipo", MED.TIPOS.get(e.get("tipo"), ("",))[0]), ("Encontrada en", e.get("fuente"))]
    html = "".join(f'<tr><td style="padding:4px 10px 4px 0;color:#5c6b7d;vertical-align:top;white-space:nowrap">{k}</td>'
                   f'<td style="padding:4px 0">{esc(v)}</td></tr>' for k, v in rows)
    html += (f'<tr><td style="padding:4px 10px 4px 0;color:#5c6b7d">Enlace</td><td style="padding:4px 0"><a href="{esc(e.get("url"))}">'
             f'{esc(MB.domain(e.get("url")) or e.get("url"))}</a></td></tr>')
    if e.get("fragmento"):
        html += (f'<tr><td style="padding:4px 10px 4px 0;color:#5c6b7d;vertical-align:top">Dónde sale</td>'
                 f'<td style="padding:4px 0;font-style:italic">{esc(e["fragmento"])}</td></tr>')
    return html

def medio_edit_body(e):
    return ("publicar\n\n"
            f"medio: {e.get('medio', '')}\nfecha: {e.get('fecha', '')}\ntitular: {e.get('titulo', '')}\nenlace: {e.get('url', '')}\n"
            f"tema: {MED.AREAS.get(e.get('area'), ('',))[0]}\nformato: {MED.FORMATOS.get(e.get('formato'), ('',))[0]}\n"
            f"tipo: {MED.TIPOS.get(e.get('tipo'), ('',))[0]}\n\n"
            "(Corrige las líneas que haga falta. Escribe «destacada» si quieres que salga entre los destacados.)\n"
            f"Temas posibles: {', '.join(v[0] for v in MED.AREAS.values())}\n")

def mail_medio(f):
    e, n = f["entry"], f["n"]
    subj = f"[jonandoni-web] Ficha {n} · {token(n)} · {f['title']}"
    buttons = (webbtn("✅ Publicar", f, "publicar", color="#1a7f37") + webbtn("⭐ Publicar como destacada", f, "publicar", "destacada", "#b7791f")
               + btn("✏️ Corregir datos…", "Re: " + subj, medio_edit_body(e), "#5c6b7d") + webbtn("Descartar", f, "ignorar", color="#b3261e"))
    html = f"""<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;font-size:15px;color:#142033;max-width:640px">
<p style="font-size:13px;color:#5c6b7d;margin:0 0 6px">Web jonandoni.com · Ficha {n} · Medios</p>
<h2 style="font-size:19px;margin:0 0 10px;font-family:Georgia,serif;color:#061a33">{esc(f['heading'])}</h2>
<p style="margin:0 0 12px">{f['why']}</p><table style='border-collapse:collapse;font-size:14px;margin:6px 0 10px'>{medio_rows(e)}</table>{buttons}
<p style="font-size:13px;color:#5c6b7d;margin-top:14px">Al publicar, la aparición entra en la hemeroteca de <b>/medios/</b> (español e inglés) y se actualizan los contadores y la tarjeta de la página principal. Para corregir el medio, la fecha o el tema, <b>responde a este correo</b> con «publicar» y las líneas corregidas. Nada se publica sin tu confirmación.</p>
<p style="font-size:12px;color:#8c959f;border-top:1px solid #d0d7de;padding-top:8px;margin-top:18px">{MARK}</p></div>"""
    text = (f"{f['heading']}\n\n{re.sub('<[^>]+>', '', f['why'])}\n\n" + medio_edit_body(e).replace("publicar\n\n", "") +
            "\nResponde con 'publicar', 'publicar destacada' o 'ignorar'.\n\n" + MARK)
    send(subj, html, text)

def medio_fields(raw):
    out = {}
    for line in (raw or "").splitlines():
        m = re.match(r"^\s*([^:\n]{2,20}):\s?(.*)$", line)
        if m and norm(m.group(1)) in M_FIELDS:
            out[M_FIELDS[norm(m.group(1))]] = ws(m.group(2))
    return out

def apply_medio(f, fields, raw):
    M = load(MEDIOS, [])
    e = dict(f["entry"])
    e.update({k: v for k, v in medio_fields(raw).items() if v})
    e["area"] = AREA_POR_NOMBRE.get(norm(e.get("area")), e.get("area") if e.get("area") in MED.AREAS else "div")
    e["tipo"] = TIPO_POR_NOMBRE.get(norm(e.get("tipo")), e.get("tipo") if e.get("tipo") in MED.TIPOS else "not")
    e["formato"] = FMT_POR_NOMBRE.get(norm(e.get("formato")), e.get("formato") if e.get("formato") in MED.FORMATOS else "prensa")
    if not re.fullmatch(r"\d{4}(-\d{2}){0,2}", e.get("fecha") or ""):
        e["fecha"] = TODAY.isoformat()
    destacada = fields.get("topic") == "destacada" or "destacada" in norm(raw).split()
    if any(MB.norm_url(x.get("url")) == MB.norm_url(e.get("url")) for x in M if x.get("url")):
        return False, "Esta aparición ya estaba en tu web. No he hecho nada."
    nums = [int(x["id"].split("-")[1]) for x in M if re.fullmatch(r"JAD-\d+", x.get("id", ""))]
    new = {"id": f"JAD-{max(nums or [0]) + 1:04d}", "fecha": e["fecha"], "medio": e.get("medio") or MB.domain(e.get("url")),
           "formato": e["formato"], "tipo": e["tipo"], "titulo": e.get("titulo", ""), "area": e["area"], "url": e.get("url", ""),
           "idioma": e.get("idioma", "es"), "original": ""}
    if destacada:
        new["destacada"] = min([x["destacada"] for x in M if x.get("destacada")] or [1]) - 1   # va la primera
    M.insert(0, new)
    save(MEDIOS, M)
    build()
    ign = load(IGN, {}); ign[f["key"]] = TODAY.isoformat(); save(IGN, ign)
    total, outlets = MED.stats(M)
    return True, (f"Publicada en la sección Medios (español e inglés){' y añadida a los destacados' if destacada else ''}.\n"
                  f"Ahora hay {total} apariciones verificadas en {outlets} medios.")

def cmd_medios():
    M, ign, keys = load(MEDIOS, []), load(IGN, {}), open_keys()
    cands, fallos = MB.buscar(M, set(ign), keys)
    budget, made = CFG.get("max_fichas_medios", 15), []
    for c in [c for c in cands if c["clase"] != "descartada"]:
        if len(made) >= budget:
            break
        heading = "Nueva aparición en medios" if c["clase"] == "clara" else "¿Es tuya esta aparición? (dudosa)"
        why = ("He encontrado esta aparición y aún no está en tu web." if c["clase"] == "clara" else
               "He encontrado esta mención, pero no estoy seguro de que seas tú o de que sea de tu ámbito. " + esc(c["motivo"]))
        f = new_ficha("medio", c["key"], heading, why, c, f"{c['medio']}: {c['titulo']}")
        if f:
            made.append(f)
    desc = [c for c in cands if c["clase"] == "descartada"]
    lines = [f"Apariciones en tu web: {MED.stats(M)[0]} en {MED.stats(M)[1]} medios",
             f"Resultados nuevos esta semana: {len(cands)}",
             f"Fichas enviadas: {len(made)} ({sum(1 for f in made if f['entry']['clase'] == 'clara')} claras, "
             f"{sum(1 for f in made if f['entry']['clase'] == 'dudosa')} dudosas)",
             f"Descartadas automáticamente: {len(desc)}"]
    lines += [f"⚠️ No he podido leer {x}" for x in fallos]
    lst = "".join(f'<li><a href="{esc(c["url"])}">{esc(c["medio"])}: {esc(c["titulo"])}</a> <span style="color:#5c6b7d">· {esc(c["fuente"])}</span></li>' for c in desc[:60])
    html = ('<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;font-size:15px;max-width:640px">'
            '<h2 style="font-size:19px;font-family:Georgia,serif;color:#061a33">Búsqueda semanal en medios</h2>' +
            "".join(f"<p style='margin:4px 0'>{esc(l)}</p>" for l in lines) +
            (f"<details style='margin-top:12px'><summary>Ver las descartadas por si el filtro se ha equivocado</summary><ul style='font-size:14px'>{lst}</ul>"
             "</details>" if desc else "") +
            "<p style='font-size:13px;color:#5c6b7d;margin-top:14px'>Fuentes: Google News, Bing News, GDELT, pódcast de Apple, The Conversation, SINC y Bluesky. "
            "Este resumen te llega cada lunes, haya novedades o no.</p></div>")
    send(f"[jonandoni-web] Medios: búsqueda semanal {TODAY:%d/%m/%Y}", html, "\n".join(lines))


# ---------------------------------------------------------------- comandos
def scholar_target():
    """Último día 1 o 15 ya llegado: las citas deberían ser de ese día o posteriores."""
    return TODAY.replace(day=15 if TODAY.day >= 15 else 1)

def citations_stale():
    upd = load(CIT, {}).get("updated", "")
    return upd < scholar_target().isoformat()

def retry_citations():
    """Si la revisión quincenal no pudo leer Scholar, se reintenta en cada vuelta del buzón hasta conseguirlo."""
    if not citations_stale():
        return
    before = load(CIT, {})
    if subprocess.run([sys.executable, "update_citations.py"]).returncode != 0:
        log(f"Scholar sigue sin responder; las citas siguen siendo del {before.get('updated', '?')}. Se reintentará.")
        return
    build()
    cit = load(CIT, {})
    lines = [f"Citas en Google Scholar: {cit.get('total', '?')} (antes {before.get('total', '?')}, del {before.get('updated', '?')})",
             f"Índice h: {cit.get('h_index', '?')} · Índice i10: {cit.get('i10_index', '?')}"]
    html = ('<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;font-size:15px;max-width:640px">'
            '<h2 style="font-size:19px;font-family:Georgia,serif;color:#061a33">Citas actualizadas</h2>' +
            "".join(f"<p style='margin:4px 0'>{esc(l)}</p>" for l in lines) +
            "<p style='font-size:13px;color:#5c6b7d;margin-top:14px'>La revisión quincenal no pudo leer Google Scholar; un reintento automático lo ha conseguido.</p></div>")
    send(f"[jonandoni-web] Citas actualizadas {TODAY:%d/%m/%Y}", html, "\n".join(lines))

def cmd_quincenal():
    scholar_ok = subprocess.run([sys.executable, "update_citations.py"]).returncode == 0
    build()   # recalcula contadores de citas
    entries, cit = load(PUBS, []), load(CIT, {})
    lines = [f"Citas en Google Scholar: {cit.get('total', '?')} (datos del {cit.get('updated', '?')})",
             f"Publicaciones en la web: {len(entries)}"]
    if not scholar_ok:
        lines.insert(0, "⚠️ No he podido actualizar las citas: Google Scholar ha rechazado la petición. "
                        "Las cifras de abajo son las anteriores. Lo reintentaré solo varias veces al día y te escribiré cuando lo consiga.")
    keys, ign, budget, made = open_keys(), load(IGN, {}), CFG.get("max_fichas_por_revision", 10), []
    dois = {normdoi(e["doi"]).lower() for e in entries if e.get("doi")}
    extra = []
    try:
        works = orcid_works()
    except Exception as ex:
        works = []
        lines.append(f"⚠️ No he podido leer ORCID esta vez ({ex}). Lo reintentaré en la próxima revisión.")
    seen_titles = [x["entry"].get("title", "") for x in load(FICHAS, {"items": {}})["items"].values() if x["status"] == "abierta"]
    for w in works:
        if w["doi"] and w["doi"].lower() in dois:
            continue
        match = next((e for e in entries if similar(e["title"], w["title"]) > .9), None)
        enprensa = match and (not match.get("doi") or "prensa" in match["journal"].lower())
        if match and not (enprensa and w["doi"]):
            continue   # ya está en la web
        if any(similar(w["title"], t) > .9 for t in seen_titles if t):
            continue   # duplicado en ORCID o ya tiene ficha abierta
        seen_titles.append(w["title"])
        prensa = match if enprensa else None
        k = f"corr:{entry_key(prensa)}:publicado" if prensa else f"nueva:{(w['doi'] or slug(w['title'])[:60]).lower()}"
        if k in keys or k in ign:
            continue
        if w["year"] and w["year"] < TODAY.year - 1 and not prensa:
            extra.append(w); continue
        if len(made) >= budget:
            break
        m = crossref(w["doi"]) if w["doi"] else None
        e = from_crossref(m) if m else {"year": w["year"] or TODAY.year, "topic": "", "type": "Artículo", "title": w["title"],
                                       "authors": "", "journal": "", "journal_en": "", "doi": w["doi"], "pdf": "", "source": "", "citation": ""}
        if prensa:
            e.update(topic=prensa["topic"], type=prensa["type"], pdf=prensa["pdf"])
            f = new_ficha("correccion", k, "Ya publicado: actualiza la ficha",
                          "Tenías este trabajo <b>en prensa</b> y ya aparece publicado. Te propongo actualizarlo así:", e)
        else:
            f = new_ficha("nueva", k, "Nueva publicación en tu ORCID", "He encontrado esta publicación y aún no está en tu web.", e)
        if f:
            made.append(f)
    if extra and "orcid-antiguas" not in keys and "orcid-antiguas" not in ign:
        lst = "<br>".join(esc(f"· {w['title']} ({w['year']}) {w['doi']}") for w in extra[:60])
        new_ficha("info", "orcid-antiguas", f"{len(extra)} trabajos antiguos de ORCID no están en tu web",
                  "No los he convertido en fichas para no llenarte de avisos. Si quieres alguno, dímelo.<br><br>" + lst, {}, "Trabajos antiguos de ORCID")
    for k, title, why, e in find_errors(entries):
        if len(made) >= budget:
            break
        if k in keys or k in ign:
            continue
        f = new_ficha("correccion", k, f"Corrección: {title}", esc(why).replace("\n", "<br>") + "<br><br>Corrección propuesta:", e)
        if f:
            made.append(f)
    pend = [x for x in load(FICHAS, {"items": {}})["items"].values() if x["status"] == "abierta" and x not in made]
    lines.append(f"Fichas nuevas hoy: {len(made)}")
    if pend:
        lines.append(f"Fichas pendientes de tu respuesta: {len(pend)}")
        lines += [f"· Ficha {x['n']}: {x['title']}" for x in pend[:15]]
    html = ('<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;font-size:15px;max-width:640px">'
            '<h2 style="font-size:19px;font-family:Georgia,serif;color:#061a33">Revisión quincenal de tu web</h2>' +
            "".join(f"<p style='margin:4px 0'>{esc(l)}</p>" for l in lines) +
            "<p style='margin:16px 0 4px'>" + btn("➕ Añadir una publicación", "Nueva publicación",
                "DOI: \n\n(Escribe el DOI, adjunta el PDF si lo tienes y envía. Opcional: etiqueta: …)\n") + "</p>"
            "<p style='font-size:13px;color:#5c6b7d;margin-top:14px'>Este resumen te llega siempre, haya novedades o no: si un día 1 o 15 no lo recibes, algo falla.</p></div>")
    send(f"[jonandoni-web] Revisión quincenal {TODAY:%d/%m/%Y}", html, "\n".join(lines))

def cmd_prueba():
    e = {"topic": "", "type": "Artículo", "year": 2026,
         "title": "Hearing once, reading twice: How dual subtitles shape visual attention in bilingual viewing",
         "authors": "Romero-Ortells, I.; Perea, M.; Duñabeitia, J.A.", "journal": "Bilingualism · 2026 · DOI: 10.1017/S1366728926100984",
         "journal_en": "Bilingualism · 2026 · DOI: 10.1017/S1366728926100984", "doi": "10.1017/S1366728926100984", "pdf": "", "source": ""}
    new_ficha("prueba", f"prueba:{datetime.datetime.now().isoformat()}", "PRUEBA: así te llegarán las fichas",
              "Esto es una <b>prueba</b>. Pulsa el botón de cualquier etiqueta, adjunta un PDF cualquiera y envía. "
              "En unos 10 minutos te llegará una confirmación. <b>No se cambiará nada en la web.</b>", e)

def cmd_accion():
    """Botón pulsado en el correo (llega desde la web vía GitHub)."""
    n, accion, etiqueta = os.environ.get("FICHA", ""), os.environ.get("ACCION", ""), os.environ.get("ETIQUETA", "")
    if not n.isdigit() or not hmac.compare_digest(os.environ.get("CODIGO", ""), token(int(n))):
        log("Acción rechazada: código no válido"); return
    f = load(FICHAS, {"items": {}})["items"].get(n)
    if not f:
        return
    if f["status"] != "abierta":
        return confirm(f, False, f"Esta ficha ya estaba cerrada ({f['status']}). No he hecho nada.")
    if accion == "ignorar":
        ign = load(IGN, {}); ign[f["key"]] = TODAY.isoformat(); save(IGN, ign)
        close_ficha(int(n), "ignorada")
        return confirm(f, True, "De acuerdo, no volveré a preguntarte por esto.")
    if accion == "publicar":
        try:
            ok, detail = apply_ficha(f, {"topic": etiqueta} if etiqueta else {}, "", [])
        except Exception:
            confirm(f, False, "Ha habido un error. No se ha publicado nada.\n" + traceback.format_exc()[-1200:])
            raise
        if ok:
            close_ficha(int(n), "publicada")
        return confirm(f, ok, detail)

def cmd_reenviar():
    """Vuelve a enviarte las fichas abiertas (con los botones nuevos)."""
    for f in load(FICHAS, {"items": {}})["items"].values():
        if f["status"] == "abierta":
            mail_ficha(f)

def cmd_aviso_error():
    run = f"https://github.com/{os.environ.get('GITHUB_REPOSITORY', '')}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"
    send("[jonandoni-web] ⚠️ El sistema ha tenido un error",
         f'<p>Una tarea automática ha fallado. No se ha publicado nada a medias.</p><p><a href="{run}">Ver el detalle</a> (o reenvíame este correo y lo reviso).</p>',
         f"Una tarea automática ha fallado. Detalle: {run}")


if __name__ == "__main__":
    {"accion": cmd_accion, "reenviar": cmd_reenviar, "prueba": cmd_prueba, "quincenal": cmd_quincenal, "buzon": cmd_buzon, "medios": cmd_medios, "aviso_error": cmd_aviso_error}[sys.argv[1]]()
