"""
Sección «Medios» (sala de prensa) de jonandoni.com.

Lee data/medios.json (una entrada por aparición; las republicaciones llevan en «original» el id de la pieza
original) y fabrica las piezas de la página /medios/ (y /en/media/) y la tarjeta de la página principal.
La usa build.py; no se ejecuta sola.
"""
import html, io, json, os, zipfile

def esc(s):
    return html.escape(str(s or ""), quote=True)

AREAS = {
    "bil": ("Bilingüismo y multilingüismo", "Bilingualism and multilingualism"),
    "emo": ("Emoción y decisiones en otra lengua", "Emotion and decisions in another language"),
    "tabu": ("Palabrotas e insultos", "Swearing and insults"),
    "lec": ("Lectura y escritura", "Reading and writing"),
    "sab": ("Vocabulario y cultura general", "Vocabulary and general knowledge"),
    "tec": ("Inteligencia artificial y cerebro", "Artificial intelligence and the brain"),
    "edad": ("Envejecimiento y salud cognitiva", "Ageing and cognitive health"),
    "edu": ("Educación y neurociencia", "Education and neuroscience"),
    "div": ("Mente y vida cotidiana", "Mind and everyday life"),
}
TIPOS = {"art": ("Artículo firmado", "Signed article"), "ent": ("Entrevista", "Interview"),
         "exp": ("Experto consultado", "Expert comment"), "not": ("Noticia", "News"), "vid": ("Vídeo / charla", "Video / talk")}
FORMATOS = {"prensa": ("Prensa", "Press"), "radio": ("Radio", "Radio"), "tv": ("Televisión", "Television"), "video": ("Vídeo", "Video")}
IDIOMAS = {"es": ("Castellano", "Spanish"), "en": ("Inglés", "English"), "eu": ("Euskera", "Basque"), "ca": ("Catalán", "Catalan"),
           "fr": ("Francés", "French"), "pt": ("Portugués", "Portuguese"), "gl": ("Gallego", "Galician")}
MESES = {"es": "ene feb mar abr may jun jul ago sep oct nov dic".split(), "en": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()}
LOGOS = ["El País", "The Guardian", "La Vanguardia", "Scientific American", "The Conversation", "BBC Mundo", "Cadena SER",
         "The Atlantic", "ABC", "RNE", "Infobae", "El Mundo", "ETB", "Daily Mail", "Onda Cero", "El Confidencial", "SINC",
         "Radio Euskadi", "Europa Press", "El Correo", "Diario Vasco", "Berria"]
FOTOS = [("1", "Retrato", "Portrait"), ("2", "Hablando", "Speaking"), ("3", "Tres cuartos", "Three-quarter"), ("4", "Brazos cruzados", "Arms crossed")]
FOTO_URL = "/wp-content/uploads/2026/12/jon-andoni-dunabeitia-{}.{}"
KIT_ZIP = "/wp-content/uploads/2026/12/kit-prensa-jon-andoni-dunabeitia.zip"

BIOS = {
    "es": [("Rótulo (TV / radio)", "Jon Andoni Duñabeitia, catedrático en psicología y científico cognitivo en la Universidad Nebrija"),
           ("Bio corta · 45 palabras", "Jon Andoni Duñabeitia es catedrático en psicología en la Universidad Nebrija y científico cognitivo. Investiga cómo leemos, cómo usamos varias lenguas, cómo cambia la mente a lo largo de la vida y cómo cuidar la salud cognitiva. Es autor de más de 200 publicaciones científicas."),
           ("Bio larga · 100 palabras", "El doctor Jon Andoni Duñabeitia es catedrático en psicología y experto en ciencia cognitiva, con más de 200 publicaciones científicas. Figura entre el 3 % de científicos más influyentes de España y ha liderado proyectos públicos y privados en centros de prestigio internacional. Actualmente dirige el CINC, un centro de investigación en ciencia cognitiva en la Universidad Nebrija. Sus líneas de investigación incluyen la lectura, el multilingüismo, las emociones, la toma de decisiones y la salud cognitiva. Colabora con numerosas empresas e instituciones en proyectos de innovación e investigación y divulga en prensa, radio y televisión desde hace dos décadas.")],
    "en": [("On-screen caption (TV / radio)", "Jon Andoni Duñabeitia, Professor of Psychology and cognitive scientist at Nebrija University"),
           ("Short bio · 45 words", "Jon Andoni Duñabeitia is Professor of Psychology at Nebrija University and a cognitive scientist. He studies how we read, how we use several languages, how the mind changes across the lifespan and how to look after cognitive health. He has authored more than 200 scientific publications."),
           ("Long bio · 100 words", "Dr Jon Andoni Duñabeitia is Professor of Psychology and an expert in cognitive science, with more than 200 scientific publications. He ranks among the top 3% most influential scientists in Spain and has led public and private projects at internationally renowned centres. He currently directs CINC, a cognitive science research centre at Nebrija University. His research covers reading, multilingualism, emotions, decision-making and cognitive health. He works with many companies and institutions on innovation and research projects, and has been sharing science in the press, on radio and on television for two decades.")],
}

T = {
    "es": dict(
        stat_total="apariciones verificadas en medios", stat_media="medios distintos", logos="Han contado conmigo",
        rep="+{n} medios lo republicaron", also="También en:", more_of="y {n} más",
        read="Leer →", listen="Escuchar →", watch="Ver →",
        chart="Apariciones por año · toca una barra para filtrar", chart_y="Mostrando {y} · toca otra vez para ver todos",
        search="Buscar: «palabrotas», «El País», «euskera»…", all_topics="Todos los temas", all_formats="Todos los formatos",
        all_langs="Todos los idiomas", others="Otros", all="Todo", clear="Quitar filtros", empty="Ninguna aparición con estos filtros.",
        show_more="Ver {n} más (quedan {r})", copy="Copiar", copied="Copiado", photos="Fotografías", present="Cómo presentarme",
        dl_photo="Descargar", dl_kit="Descargar kit de prensa", kit_h="Kit de prensa", kit_how="Para entrevistas",
        kit_inc=["4 fotografías en alta resolución, sin fondo (PNG)", "Rótulo y bios en español e inglés"],
        facts=["Idiomas de entrevista: castellano, inglés y euskera.", "Formatos: directo, grabado, por escrito o consulta de fondo sin cita.",
               "Para piezas con datos, puedo facilitar el artículo científico original."],
        f_name="Nombre", f_outlet="Medio", f_outlet_ph="Periódico, emisora, programa…", f_contact="Correo electrónico",
        f_deadline="Plazo", f_deadlines=["Hoy", "Esta semana", "Sin prisa"], f_format="Formato",
        f_formats=["Entrevista en directo", "Grabada", "Por escrito", "Consulta de fondo"], f_topic="Tema", f_topic_ph="Elige un tema",
        f_other="Otro", f_msg="Qué necesitas", f_msg_ph="Ej.: pieza sobre por qué decimos palabrotas, 5 minutos en directo a las 13:20",
        f_send="Enviar solicitud", f_wait="Enviando…", f_ok="¡Gracias! He recibido tu solicitud y te responderé lo antes posible.",
        f_err="No se ha podido enviar. Escríbeme a info@jonandoni.com.", motivo="Prensa y medios",
        home_k="En los medios", home_h="Ciencia cognitiva en prensa, radio y televisión.",
        home_p="Desde 2008 explico en los medios cómo leemos, hablamos, decidimos y aprendemos. Si preparas una pieza, puedo ayudarte.",
        home_cta="Ir a la sala de prensa →", home_latest="Lo último", url="/medios/"),
    "en": dict(
        stat_total="verified media appearances", stat_media="different media outlets", logos="Featured in",
        rep="+{n} outlets republished it", also="Also in:", more_of="and {n} more",
        read="Read →", listen="Listen →", watch="Watch →",
        chart="Appearances per year · tap a bar to filter", chart_y="Showing {y} · tap again to see all",
        search="Search: «swearing», «El País», «bilingual»…", all_topics="All topics", all_formats="All formats",
        all_langs="All languages", others="Others", all="All", clear="Clear filters", empty="No appearances match these filters.",
        show_more="Show {n} more ({r} left)", copy="Copy", copied="Copied", photos="Photographs", present="How to introduce me",
        dl_photo="Download", dl_kit="Download press kit", kit_h="Press kit", kit_how="For interviews",
        kit_inc=["4 high-resolution photos, transparent background (PNG)", "Caption and bios in Spanish and English"],
        facts=["Interview languages: Spanish, English and Basque.", "Formats: live, recorded, written or background briefing (not for quotation).",
               "For data-driven pieces, I can share the original scientific article."],
        f_name="Name", f_outlet="Outlet", f_outlet_ph="Newspaper, station, programme…", f_contact="Email",
        f_deadline="Deadline", f_deadlines=["Today", "This week", "No rush"], f_format="Format",
        f_formats=["Live interview", "Recorded", "Written", "Background briefing"], f_topic="Topic", f_topic_ph="Choose a topic",
        f_other="Other", f_msg="What do you need?", f_msg_ph="E.g. a piece on why we swear, 5 minutes live at 13:20",
        f_send="Send request", f_wait="Sending…", f_ok="Thank you! I have received your request and will reply as soon as possible.",
        f_err="It could not be sent. Please write to info@jonandoni.com.", motivo="Press and media",
        home_k="In the media", home_h="Cognitive science in the press, on radio and on television.",
        home_p="Since 2008 I have been explaining in the media how we read, speak, decide and learn. If you are working on a story, I can help.",
        home_cta="Go to the press room →", home_latest="Latest", url="/en/media/"),
}

ICONS = {
    "prensa": '<path d="M4 5h13v14H6a2 2 0 0 1-2-2V5ZM17 9h3v8a2 2 0 0 1-2 2M8 9h5M8 13h5M8 16h3"/>',
    "radio": '<rect x="3" y="8" width="18" height="12" rx="2"/><circle cx="15" cy="14" r="2.5"/><path d="M7 12h3M7 16h3M6 8l12-5"/>',
    "tv": '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="m8 21 4-3 4 3M9 3l3 3 3-3"/>',
    "video": '<circle cx="12" cy="12" r="9"/><path d="m10 8 6 4-6 4Z"/>',
}
COLORS = {"prensa": "#f2c15c", "radio": "#4fb3e8", "tv": "#2fc2b5", "video": "#c9d6e6"}


def li(lang):
    return 0 if lang == "es" else 1

def fdate(d, lang):
    p = (d or "").split("-")
    if not p or not p[0]:
        return ""
    out = p[0]
    if len(p) > 1 and p[1] not in ("", "00"):
        out = MESES[lang][int(p[1]) - 1] + " " + out
        if len(p) > 2 and p[2] not in ("", "00"):
            out = str(int(p[2])) + " " + out
    return out

def num(n, lang):
    return f"{n:,}".replace(",", "." if lang == "es" else ",")

def originals(M):
    return [e for e in M if not e.get("original")]

def reps_of(M):
    r = {}
    for e in M:
        if e.get("original"):
            r.setdefault(e["original"], []).append(e)
    for v in r.values():
        v.sort(key=lambda e: e.get("fecha") or "")
    return r

def stats(M):
    return len(M), len({e["medio"] for e in M})


# ---------------------------------------------------------------- piezas de la página
def media_stats(lang, M):
    t, (total, outlets) = T[lang], stats(M)
    return (f'<div class="jad-stat"><div class="jad-stat-icon">✦</div><div><div class="jad-stat-number">{num(total, lang)}</div>'
            f'<div class="jad-stat-label">{t["stat_total"]}</div></div></div>'
            f'<div class="jad-stat"><div class="jad-stat-icon">❝</div><div><div class="jad-stat-number">{num(outlets, lang)}</div>'
            f'<div class="jad-stat-label">{t["stat_media"]}</div></div></div>')

def media_logos(lang, M):
    names = "".join(f"<b>{esc(n)}</b>" for n in LOGOS * 2)
    return (f'<div class="jm-logos"><div class="jad-container jm-logos-in"><span class="jm-logos-t">{T[lang]["logos"]}</span>'
            f'<div class="jm-mask" aria-hidden="true"><div class="jm-marq">{names}</div></div></div></div>')

def action(e, lang):
    t = T[lang]
    return t["listen"] if e["formato"] == "radio" else t["watch"] if e["formato"] in ("tv", "video") else t["read"]

def media_featured(lang, M):
    i, R = li(lang), reps_of(M)
    feat = sorted([e for e in originals(M) if e.get("destacada")], key=lambda e: e["destacada"])[:10]
    sizes = ["big", "big"] + ["sm"] * 6 + ["big", "big"]
    wave = '<span class="jm-wave" aria-hidden="true">' + "".join(f'<i style="height:{h}px"></i>' for h in (8, 16, 22, 12, 26, 18, 10, 20, 14, 24, 9, 17)) + "</span>"
    out = []
    for k, e in enumerate(feat):
        tp = "art" if e["tipo"] == "art" else e["formato"]
        n = len(R.get(e["id"], []))
        badge = f'<span class="jm-badge">{T[lang]["rep"].format(n=n)}</span>' if n else ""
        side = wave if e["formato"] in ("radio", "tv") else f'<span>{TIPOS[e["tipo"]][i]}</span>'
        out.append(f'<a class="jm-card jm-{sizes[k] if k < len(sizes) else "sm"}" href="{esc(e["url"])}" target="_blank" rel="noopener">'
                   f'<div class="jm-top jm-tp-{tp}"><span class="jm-m">{esc(e["medio"])}</span>{side}</div>'
                   f'<div class="jm-bd">{badge}<h3>{esc(e["titulo"])}</h3><div class="jm-meta"><span>{fdate(e["fecha"], lang)} · {AREAS[e["area"]][i]}</span>'
                   f'<span class="jm-go">{action(e, lang)}</span></div></div></a>')
    return '<div class="jm-feat">' + "".join(out) + "</div>"

def media_intl(lang, M):
    i = li(lang)
    items = sorted([e for e in originals(M) if e.get("internacional")], key=lambda e: e["internacional"])[:6]
    return '<div class="jm-ig">' + "".join(
        f'<a class="jm-ic" href="{esc(e["url"])}" target="_blank" rel="noopener"><span class="jm-m">{esc(e["medio"])}</span>'
        f'<span class="jm-t">{esc(e["titulo"])}</span><span class="jm-y">{fdate(e["fecha"], lang)} · {IDIOMAS.get(e["idioma"], ("", ""))[i]}</span></a>'
        for e in items) + "</div>"

def media_archive(lang, M):
    t, i, R = T[lang], li(lang), reps_of(M)
    O = sorted(originals(M), key=lambda e: e.get("fecha") or "", reverse=True)
    rows, year = [], None
    for e in O:
        y = (e.get("fecha") or "")[:4]
        if y != year:
            if year is not None:
                rows.append("</div>")
            rows.append(f'<div class="jm-yg" data-y="{y}"><div class="jm-yh">{y}</div>')
            year = y
        reps = R.get(e["id"], [])
        title = (f'<a class="jm-tt" href="{esc(e["url"])}" target="_blank" rel="noopener">{esc(e["titulo"])}</a>' if e.get("url")
                 else f'<span class="jm-tt">{esc(e["titulo"])}</span>')
        tags = (f'<span class="jm-tag jm-p-{e["tipo"]}">{TIPOS[e["tipo"]][i]}</span><span class="jm-tag">{AREAS[e["area"]][i]}</span>'
                + (f'<span class="jm-tag">{IDIOMAS.get(e["idioma"], (e["idioma"],) * 2)[i]}</span>' if e["idioma"] != ("es" if lang == "es" else "es") else ""))
        rep = ""
        if reps:
            links = ", ".join(f'<a href="{esc(r["url"])}" target="_blank" rel="noopener">{esc(r["medio"])}</a>' if r.get("url") else esc(r["medio"]) for r in reps[:4])
            rep = f'<div class="jm-rep">{t["also"]} {links}{" " + t["more_of"].format(n=len(reps) - 4) if len(reps) > 4 else ""}</div>'
        search = " ".join([e["titulo"], e["medio"], AREAS[e["area"]][i]] + [r["medio"] for r in reps]).lower()
        lng = e["idioma"] if e["idioma"] in ("es", "en", "eu", "ca") else "otros"
        rows.append(f'<div class="jm-row" data-y="{y}" data-a="{e["area"]}" data-f="{e["formato"]}" data-l="{lng}" data-p="{e["tipo"]}" data-s="{esc(search)}">'
                    f'<div class="jm-dt">{fdate(e["fecha"], lang)}</div><div><div class="jm-md">{esc(e["medio"])}</div>{title}<div class="jm-tags">{tags}</div>{rep}</div>'
                    f'<span class="jm-fm jm-f-{e["formato"]}" title="{FORMATOS[e["formato"]][i]}"><svg viewBox="0 0 24 24" aria-hidden="true">{ICONS[e["formato"]]}</svg></span></div>')
    if year is not None:
        rows.append("</div>")
    legend = "".join(f'<span><i style="background:{COLORS[k]}"></i>{FORMATOS[k][i]}</span>' for k in ("prensa", "radio", "tv", "video"))
    areas = "".join(f'<option value="{k}">{v[i]}</option>' for k, v in AREAS.items())
    fmts = "".join(f'<option value="{k}">{v[i]}</option>' for k, v in FORMATOS.items())
    langs = "".join(f'<option value="{k}">{IDIOMAS[k][i]}</option>' for k in ("es", "en", "eu", "ca")) + f'<option value="otros">{t["others"]}</option>'
    tabs = [("", t["all"])] + [(k, (TIPOS[k][i] if k != "not" else ("Noticias sobre mi investigación" if lang == "es" else "News about my research"))) for k in ("ent", "art", "exp", "not")]
    tabs_html = "".join(f'<button type="button" class="jm-tab{" on" if not k else ""}" data-p="{k}">{esc(n)}<small></small></button>' for k, n in tabs)
    cfg = json.dumps({"chart": t["chart"], "chartY": t["chart_y"], "more": t["show_more"], "colors": COLORS})
    return f"""<div class="jm-chart"><div class="jm-chart-hd"><span id="jmChartT">{t["chart"]}</span><span class="jm-leg">{legend}</span></div>
<div class="jm-bars" id="jmBars"></div><div class="jm-yrs" id="jmYrs"></div></div>
<div class="jm-fbar"><input id="jmQ" type="search" placeholder="{esc(t["search"])}" aria-label="{esc(t["search"])}">
<select id="jmA" aria-label="{t["all_topics"]}"><option value="">{t["all_topics"]}</option>{areas}</select>
<select id="jmF" aria-label="{t["all_formats"]}"><option value="">{t["all_formats"]}</option>{fmts}</select>
<select id="jmL" aria-label="{t["all_langs"]}"><option value="">{t["all_langs"]}</option>{langs}</select></div>
<div class="jm-tabs" id="jmTabs">{tabs_html}</div>
<div class="jm-res"><button id="jmClear" type="button" hidden>{t["clear"]}</button></div>
<div class="jm-list" id="jmList">{"".join(rows)}<div class="jm-empty" id="jmEmpty" hidden>{t["empty"]}</div><button type="button" class="jm-more" id="jmMore" hidden></button></div>
<script>(function(){{
var C={cfg},list=document.getElementById('jmList'),rows=[].slice.call(list.querySelectorAll('.jm-row')),groups=[].slice.call(list.querySelectorAll('.jm-yg'));
var st={{q:'',a:'',f:'',l:'',p:'',y:'',n:25}},$=function(i){{return document.getElementById(i)}};
function norm(s){{return s.toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,'')}}
rows.forEach(function(r){{r._s=norm(r.dataset.s)}});
function ok(r,skip){{var d=r.dataset;return (skip==='p'||!st.p||d.p===st.p)&&(!st.a||d.a===st.a)&&(!st.f||d.f===st.f)&&(!st.l||d.l===st.l)&&(skip==='y'||!st.y||d.y===st.y)&&(!st.q||r._s.indexOf(norm(st.q))>-1)}}
var years=rows.map(function(r){{return +r.dataset.y}}).filter(Boolean),y0=Math.min.apply(null,years),y1=Math.max.apply(null,years),all=[];for(var y=y0;y<=y1;y++)all.push(y);
$('jmYrs').innerHTML=all.map(function(y){{return '<span>'+y+'</span>'}}).join('');
function draw(){{
 var ys=rows.filter(function(r){{return ok(r,'y')}}),by=all.map(function(y){{var rs=ys.filter(function(r){{return +r.dataset.y===y}});return {{y:y,n:rs.length,f:['prensa','radio','tv','video'].map(function(f){{return rs.filter(function(r){{return r.dataset.f===f}}).length}})}}}});
 var mx=Math.max.apply(null,[1].concat(by.map(function(b){{return b.n}}))),bars=$('jmBars');bars.classList.toggle('f',!!st.y);
 var H=Math.max(60,bars.clientHeight-20);
 bars.innerHTML=by.map(function(b){{var h=Math.round(b.n/mx*H),segs='';b.f.forEach(function(n,i){{if(n)segs='<i style="height:'+Math.max(1,Math.round(n/b.n*h))+'px;background:'+C.colors[['prensa','radio','tv','video'][i]]+'"></i>'+segs}});
 return '<button type="button" class="jm-bar'+(st.y==b.y?' on':'')+'" data-y="'+b.y+'" aria-label="'+b.y+': '+b.n+'"><span class="jm-c" style="bottom:'+(h+2)+'px">'+(b.n||'')+'</span><span class="jm-stk" style="height:'+h+'px">'+segs+'</span></button>'}}).join('');
 $('jmChartT').textContent=st.y?C.chartY.replace('{{y}}',st.y):C.chart;
 var tp=rows.filter(function(r){{return ok(r,'p')}});
 [].forEach.call($('jmTabs').children,function(b){{var k=b.dataset.p;b.classList.toggle('on',st.p===k);b.lastChild.textContent=' '+(k?tp.filter(function(r){{return r.dataset.p===k}}).length:tp.length)}});
 var shown=0,match=0;rows.forEach(function(r){{var m=ok(r);if(m)match++;var v=m&&shown<st.n;if(v)shown++;r.hidden=!v}});
 groups.forEach(function(g){{g.hidden=!g.querySelector('.jm-row:not([hidden])')}});
 $('jmEmpty').hidden=match>0;var rest=match-shown,mo=$('jmMore');mo.hidden=rest<=0;mo.textContent=C.more.replace('{{n}}',Math.min(25,rest)).replace('{{r}}',rest);
 $('jmClear').hidden=!(st.q||st.a||st.f||st.l||st.p||st.y);
}}
$('jmQ').addEventListener('input',function(e){{st.q=e.target.value;st.n=25;draw()}});
[['jmA','a'],['jmF','f'],['jmL','l']].forEach(function(x){{$(x[0]).addEventListener('change',function(e){{st[x[1]]=e.target.value;st.n=25;draw()}})}});
$('jmBars').addEventListener('click',function(e){{var b=e.target.closest('[data-y]');if(!b)return;st.y=st.y===b.dataset.y?'':b.dataset.y;st.n=25;draw()}});
$('jmTabs').addEventListener('click',function(e){{var b=e.target.closest('[data-p]');if(!b)return;st.p=b.dataset.p;st.n=25;draw()}});
$('jmMore').addEventListener('click',function(){{st.n+=25;draw()}});
$('jmClear').addEventListener('click',function(){{st={{q:'',a:'',f:'',l:'',p:'',y:'',n:25}};$('jmQ').value='';$('jmA').value='';$('jmF').value='';$('jmL').value='';draw()}});
draw();addEventListener('resize',function(){{clearTimeout(window.jmT);window.jmT=setTimeout(draw,150)}});
}})();</script>"""

def kit_mb():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "public" + KIT_ZIP)
    return os.path.getsize(p) / 1e6 if os.path.exists(p) else 0

def media_kit(lang):
    t, i = T[lang], li(lang)
    bio = lambda k, h, b, cls="": (f'<div class="jm-bio{cls}"><div class="jm-bh">{esc(h)}<button class="jm-cp" type="button" data-c="jmBio{k}">{t["copy"]}</button></div>'
                                   f'<p id="jmBio{k}">{esc(b)}</p></div>')
    (h0, b0), (h1, b1), (h2, b2) = BIOS[lang]
    facts = "".join(f"<li>{esc(f)}</li>" for f in t["facts"])
    inc = "".join(f"<li>{esc(x)}</li>" for x in t["kit_inc"])
    mb = kit_mb()
    mbs = f"{mb:.1f}".replace(".", "," if lang == "es" else ".")
    size = f'<span class="jm-kit-size">ZIP · {mbs} MB</span>' if mb else ""
    return f"""<div class="jm-kit">
<div class="jm-panel"><h3>{t["present"]}</h3>{bio(0, h0, b0, " jm-bio-cap")}<div class="jm-bios">{bio(1, h1, b1)}{bio(2, h2, b2)}</div></div>
<aside class="jm-kitbox"><div class="jm-kit-ic" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M12 3v12m0 0-4.5-4.5M12 15l4.5-4.5M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2"/></svg></div>
<h3>{t["kit_h"]}</h3><ul class="jm-kit-inc">{inc}</ul>
<a class="jad-btn jad-btn-gold jm-dl" href="{KIT_ZIP}" download>{t["dl_kit"]}</a>{size}
<div class="jm-kit-sep"></div><div class="jm-kit-lt">{t["kit_how"]}</div><ul class="jm-facts">{facts}</ul></aside>
</div>
<script>document.querySelectorAll('.jm-cp').forEach(function(b){{b.addEventListener('click',function(){{
var txt=document.getElementById(b.dataset.c).textContent,old=b.textContent;function done(){{b.textContent={json.dumps(t["copied"])};setTimeout(function(){{b.textContent=old}},1600)}}
if(navigator.clipboard)navigator.clipboard.writeText(txt).then(done);else{{var a=document.createElement('textarea');a.value=txt;document.body.appendChild(a);a.select();document.execCommand('copy');a.remove();done()}}}})}});</script>"""

def media_form(lang):
    t, i = T[lang], li(lang)
    seg = lambda name, opts: "".join(f'<label><input type="radio" name="{name}" value="{esc(o)}"{" checked" if k == 0 else ""}><span>{esc(o)}</span></label>' for k, o in enumerate(opts))
    topics = "".join(f"<option>{esc(v[i])}</option>" for v in AREAS.values()) + f"<option>{t['f_other']}</option>"
    return f"""<form class="jm-form" id="jmForm" novalidate>
<label>{t["f_name"]} *<input name="nombre" required autocomplete="name"></label>
<label>{t["f_outlet"]} *<input name="medio" required placeholder="{esc(t["f_outlet_ph"])}"></label>
<label class="jm-full">{t["f_contact"]} *<input name="email" type="email" required autocomplete="email"></label>
<div class="jm-full"><span class="jm-lab">{t["f_deadline"]}</span><div class="jm-seg">{seg("plazo", t["f_deadlines"])}</div></div>
<div class="jm-full"><span class="jm-lab">{t["f_format"]}</span><div class="jm-seg">{seg("formato_medio", t["f_formats"])}</div></div>
<label class="jm-full">{t["f_topic"]} *<select name="tema" required><option value="" selected disabled>{t["f_topic_ph"]}</option>{topics}</select></label>
<label class="jm-full">{t["f_msg"]} *<textarea name="mensaje" rows="4" required placeholder="{esc(t["f_msg_ph"])}"></textarea></label>
<label class="jad-hp" aria-hidden="true">Web<input name="web" tabindex="-1" autocomplete="off"></label>
<input type="hidden" name="motivo" value="{esc(t["motivo"])}"><input type="hidden" name="tipo" value="prensa"><input type="hidden" name="idioma" value="{lang}">
<button class="jad-btn jad-btn-gold jm-full" type="submit">{t["f_send"]}</button>
<p class="jad-form-msg jm-full" role="status"></p>
</form>
<script>(function(){{var f=document.getElementById('jmForm'),m=f.querySelector('.jad-form-msg'),b=f.querySelector('button');
f.addEventListener('submit',function(e){{e.preventDefault();if(!f.reportValidity())return;b.disabled=true;var old=b.textContent;b.textContent={json.dumps(t["f_wait"])};
fetch('/api/contacto',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(Object.fromEntries(new FormData(f)))}})
.then(function(r){{if(!r.ok)throw 0;f.reset();m.className='jad-form-msg jm-full ok';m.textContent={json.dumps(t["f_ok"])};}})
.catch(function(){{m.className='jad-form-msg jm-full err';m.textContent={json.dumps(t["f_err"])};}})
.finally(function(){{b.disabled=false;b.textContent=old;}});}});}})();</script>"""

def media_home(lang, M):
    t, i, (total, outlets) = T[lang], li(lang), stats(M)
    latest = sorted(originals(M), key=lambda e: e.get("fecha") or "", reverse=True)[:3]
    items = "".join(f'<a class="jm-hl" href="{esc(e["url"])}" target="_blank" rel="noopener"><span class="jm-hl-m">{esc(e["medio"])} · {fdate(e["fecha"], lang)}</span>'
                    f'<span class="jm-hl-t">{esc(e["titulo"])}</span></a>' for e in latest)
    return f"""<section class="jad-container jm-home">
<div class="jm-home-box">
<div><div class="jad-small-kicker">{t["home_k"]}</div><h2>{t["home_h"]}</h2><p>{t["home_p"]}</p>
<div class="jm-home-nums"><div><b>{num(total, lang)}</b><span>{t["stat_total"]}</span></div><div><b>{num(outlets, lang)}</b><span>{t["stat_media"]}</span></div></div>
<a class="jad-btn jad-btn-gold" href="{t["url"]}">{t["home_cta"]}</a></div>
<div class="jm-home-list"><div class="jm-home-lt">{t["home_latest"]}</div>{items}</div>
</div></section>"""


def write_kit_zip(root):
    """ZIP del kit de prensa (fotos + bios). Fecha fija para que no cambie en cada fabricación."""
    out = os.path.join(root, "public" + KIT_ZIP)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        for n, es, _ in FOTOS:
            p = os.path.join(root, "public" + FOTO_URL.format(n, "png"))
            if os.path.exists(p):
                zi = zipfile.ZipInfo(f"jon-andoni-dunabeitia-{n}-{es.lower().replace(' ', '-')}.png", (2026, 12, 16, 0, 0, 0))
                z.writestr(zi, open(p, "rb").read())
        for lang in ("es", "en"):
            txt = "\n\n".join(f"{h}\n{b}" for h, b in BIOS[lang])
            z.writestr(zipfile.ZipInfo(f"bio-{lang}.txt", (2026, 12, 16, 0, 0, 0)), txt.encode("utf-8"))
    data = buf.getvalue()
    if not os.path.exists(out) or open(out, "rb").read() != data:
        open(out, "wb").write(data)


def render(body, lang, M):
    return (body.replace("<!--MEDIA_STATS-->", media_stats(lang, M))
                .replace("<!--MEDIA_LOGOS-->", media_logos(lang, M))
                .replace("<!--MEDIA_FEATURED-->", media_featured(lang, M))
                .replace("<!--MEDIA_INTL-->", media_intl(lang, M))
                .replace("<!--MEDIA_ARCHIVE-->", media_archive(lang, M))
                .replace("<!--MEDIA_KIT-->", media_kit(lang))
                .replace("<!--MEDIA_FORM-->", media_form(lang))
                .replace("<!--MEDIA_HOME-->", media_home(lang, M)))


CSS = """
/* ===== Medios / sala de prensa ===== */
/* Retrato de cabecera (Inicio y Medios): baja hasta el borde y se funde abajo, sin corte seco */
.jad-portrait{-webkit-mask-image:linear-gradient(to bottom,#000 78%,transparent 100%);mask-image:linear-gradient(to bottom,#000 78%,transparent 100%)}
@media(min-width:981px){.jad-hero-main{align-items:end}.jad-hero-main>.jad-hero-copy{align-self:center}.jad-hero-visual{margin-bottom:-96px}}
.jad-stats.jad-stats-2{grid-template-columns:repeat(2,1fr)!important;max-width:760px;margin:0 auto}
.jad-stats.jad-stats-2 .jad-stat{padding:26px 30px;align-self:stretch;align-content:start}.jad-stats.jad-stats-2 .jad-stat-number{font-size:40px}.jad-stats.jad-stats-2 .jad-stat-label{font-size:15px}
.jm-chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:6px}
.jm-chip{font-size:13px;font-weight:600;color:rgba(255,255,255,.9);border:1px solid rgba(255,255,255,.2);background:rgba(255,255,255,.05);padding:7px 12px;border-radius:999px;display:inline-flex;gap:7px;align-items:center}
.jm-dot{width:8px;height:8px;border-radius:50%;background:#3ddc97;box-shadow:0 0 0 4px rgba(61,220,151,.18)}
.jm-logos{background:#fff;border-bottom:1px solid var(--jad-border);margin-top:34px}
.jm-logos-in{display:flex;align-items:center;gap:22px;padding:22px 0;overflow:hidden}
.jm-logos-t{font-size:12px;font-weight:800;color:var(--jad-muted);text-transform:uppercase;letter-spacing:.08em;flex:none}
.jm-mask{overflow:hidden;flex:1;min-width:0;-webkit-mask-image:linear-gradient(90deg,transparent,#000 6%,#000 94%,transparent);mask-image:linear-gradient(90deg,transparent,#000 6%,#000 94%,transparent)}
.jm-marq{display:flex;gap:34px;width:max-content;animation:jmMq 60s linear infinite;white-space:nowrap}
.jm-marq b{flex:none;font-family:Georgia,serif;font-weight:400;font-size:22px;color:#33475f;opacity:.8}
@keyframes jmMq{to{transform:translateX(-50%)}}
.jm-sec{padding:64px 0}.jm-sec-soft{background:linear-gradient(180deg,#fff,var(--jad-soft))}
.jm-dark{background:var(--jad-navy-2);color:#fff}.jm-darker{background:var(--jad-navy)}
.jm-sh{margin-bottom:26px}.jm-sh h2{font-size:clamp(30px,3.2vw,44px);line-height:1.08;margin:0;color:var(--jad-navy);letter-spacing:-.02em}
.jm-sh p{margin:8px 0 0;color:var(--jad-muted);max-width:640px;font-size:17px}
.jm-k2{color:var(--jad-blue);font-size:13px;font-weight:800;letter-spacing:.1em;text-transform:uppercase;margin-bottom:10px}
.jm-dark .jm-sh h2,.jm-darker .jm-sh h2{color:#fff}.jm-dark .jm-sh p,.jm-darker .jm-sh p{color:rgba(255,255,255,.75)}.jm-dark .jm-k2,.jm-darker .jm-k2{color:var(--jad-gold-2)}
.jm-feat{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:16px}
.jm-card{background:#fff;border:1px solid var(--jad-border);border-radius:var(--jad-radius);overflow:hidden;box-shadow:var(--jad-shadow-soft);display:flex;flex-direction:column;transition:transform .18s,box-shadow .18s}
.jm-card:hover{transform:translateY(-3px);box-shadow:var(--jad-shadow)}
.jm-top{padding:14px 18px;color:#fff;display:flex;justify-content:space-between;align-items:center;gap:10px;font-weight:700;font-size:13px}
.jm-top .jm-m{font-family:Georgia,serif;font-size:19px;font-weight:400}
.jm-tp-prensa{background:var(--jad-navy-2)}.jm-tp-radio{background:var(--jad-blue)}.jm-tp-tv,.jm-tp-video{background:var(--jad-teal)}
.jm-tp-art{background:linear-gradient(135deg,var(--jad-gold),var(--jad-gold-2));color:var(--jad-navy)}
.jm-bd{padding:18px;display:flex;flex-direction:column;gap:10px;flex:1}
.jm-card h3{margin:0;font-size:21px;line-height:1.22;color:var(--jad-navy)}
.jm-meta{font-size:13px;color:var(--jad-muted);margin-top:auto;display:flex;justify-content:space-between;gap:10px;align-items:center}
.jm-go{color:var(--jad-blue);font-weight:800;white-space:nowrap}
.jm-badge{font-size:12px;font-weight:800;color:#7a5410;background:#fdf1d8;border-radius:999px;padding:3px 10px;width:fit-content}
.jm-big{grid-column:span 3}.jm-big h3{font-size:27px}.jm-sm{grid-column:span 2}
.jm-wave{display:flex;gap:3px;align-items:center;height:26px}.jm-wave i{width:3px;background:currentColor;border-radius:2px;opacity:.8}
@media(max-width:940px){.jm-big,.jm-sm{grid-column:span 3}}
@media(max-width:600px){.jm-feat{grid-template-columns:1fr}.jm-big,.jm-sm{grid-column:auto}.jm-big h3{font-size:23px}}
.jm-ig{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
.jm-ic{display:flex;flex-direction:column;gap:8px;padding:18px;border-radius:var(--jad-radius-sm);background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.14);color:#fff;transition:background .18s}
.jm-ic:hover{background:rgba(255,255,255,.11)}
.jm-ic .jm-m{font-family:Georgia,serif;font-size:21px;color:var(--jad-gold-2)}.jm-ic .jm-t{font-size:15px;line-height:1.4}.jm-ic .jm-y{font-size:12px;color:rgba(255,255,255,.65);margin-top:auto}
@media(max-width:860px){.jm-ig{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:560px){.jm-ig{grid-template-columns:1fr}}
.jm-chart{background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.1);border-radius:var(--jad-radius);padding:18px 18px 10px;margin-bottom:18px;color:#fff}
.jm-chart-hd{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;font-size:13px;color:rgba(255,255,255,.75);margin-bottom:12px}
.jm-leg{display:flex;gap:12px;flex-wrap:wrap}.jm-leg span{display:inline-flex;gap:6px;align-items:center}.jm-leg i{width:10px;height:10px;border-radius:3px;display:inline-block}
.jm-bars{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:4px;align-items:end;height:150px}
.jm-bar{display:block;position:relative;height:100%;cursor:pointer;border:0;background:none;padding:0;-webkit-appearance:none;appearance:none}
.jm-stk{position:absolute;left:0;right:0;bottom:0;display:block;border-radius:5px 5px 0 0;overflow:hidden;transition:opacity .15s}
.jm-stk i{display:block;width:100%}
.jm-bar:hover .jm-stk,.jm-bar.on .jm-stk{outline:2px solid var(--jad-gold-2)}
.jm-bars.f .jm-bar:not(.on) .jm-stk{opacity:.35}
.jm-c{position:absolute;left:0;right:0;font-size:11px;color:rgba(255,255,255,.8);text-align:center;line-height:16px}
.jm-yrs{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:4px;font-size:11px;color:rgba(255,255,255,.6);text-align:center;margin-top:6px}
@media(max-width:900px){.jm-yrs span:nth-child(even){visibility:hidden}}
@media(max-width:600px){.jm-yrs span:not(:nth-child(4n+1)){visibility:hidden}.jm-yrs{font-size:10px}.jm-c{display:none}}
.jm-fbar{display:grid;grid-template-columns:minmax(0,1.6fr) repeat(3,minmax(0,1fr));gap:10px;margin-bottom:12px}
.jm-fbar input,.jm-fbar select{width:100%;min-height:46px;border-radius:12px;border:1px solid rgba(255,255,255,.2);background:rgba(255,255,255,.07);color:#fff;padding:0 14px;font:inherit;font-size:16px}
.jm-fbar select option{color:var(--jad-text)}.jm-fbar input::placeholder{color:rgba(255,255,255,.55)}
@media(max-width:800px){.jm-fbar{grid-template-columns:1fr 1fr}.jm-fbar input{grid-column:1/-1}}
.jm-tabs{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px}
.jm-tab{min-height:40px;padding:0 14px;border-radius:999px;border:1px solid rgba(255,255,255,.22);background:transparent;color:rgba(255,255,255,.85);font:inherit;font-weight:700;font-size:14px;cursor:pointer}
.jm-tab.on{background:var(--jad-gold-2);color:var(--jad-navy);border-color:var(--jad-gold-2)}.jm-tab small{opacity:.7}
.jm-res{display:flex;justify-content:flex-end;min-height:30px;margin-bottom:6px}
.jm-res button{background:none;border:0;color:var(--jad-gold-2);font:inherit;font-weight:700;cursor:pointer;padding:6px 0}
.jm-list{background:#fff;color:var(--jad-text);border-radius:var(--jad-radius);overflow:clip}
.jm-yh{background:var(--jad-soft-2);font-family:Georgia,serif;font-size:20px;color:var(--jad-navy);padding:10px 20px;position:sticky;top:0;z-index:2}
.jm-row{display:grid;grid-template-columns:96px minmax(0,1fr) auto;gap:16px;padding:14px 20px;border-top:1px solid var(--jad-border);align-items:center}
.jm-row:hover{background:#fbfcfe}
.jm-dt{font-size:13px;color:var(--jad-muted)}.jm-md{font-weight:800;font-size:14px;color:var(--jad-navy)}
.jm-tt{font-size:16px;line-height:1.35}a.jm-tt:hover{color:var(--jad-blue);text-decoration:underline}
.jm-tags{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}
.jm-tag{font-size:12px;font-weight:600;padding:2px 8px;border-radius:6px;background:var(--jad-soft-2);color:#33475f}
.jm-p-art{background:#fdf1d8;color:#7a5410}.jm-p-ent{background:#e1f0f8;color:#0b5a88}.jm-p-exp{background:#dff3f1;color:#05625f}
.jm-rep{font-size:13px;color:var(--jad-muted);margin-top:6px}.jm-rep a{color:var(--jad-blue);font-weight:600}.jm-rep a:hover{text-decoration:underline}
.jm-fm{width:38px;height:38px;border-radius:10px;display:grid;place-items:center;flex:none}
.jm-fm svg{width:20px;height:20px;fill:none;stroke:#fff;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.jm-f-prensa{background:var(--jad-navy-2)}.jm-f-radio{background:var(--jad-blue)}.jm-f-tv{background:var(--jad-teal)}.jm-f-video{background:#b5791a}
@media(max-width:600px){.jm-row{grid-template-columns:minmax(0,1fr) auto;gap:6px 12px;padding:14px 16px}.jm-dt{grid-column:1/-1}}
.jm-more{display:block;width:100%;min-height:52px;border:0;border-top:1px solid var(--jad-border);background:#fff;color:var(--jad-blue);font:inherit;font-weight:800;cursor:pointer}
.jm-empty{padding:30px 20px;color:var(--jad-muted);text-align:center}
.jm-kit{display:grid;grid-template-columns:minmax(0,1.75fr) minmax(0,1fr);gap:22px;align-items:start}
.jm-panel{background:#fff;border:1px solid var(--jad-border);border-radius:var(--jad-radius);padding:26px;box-shadow:var(--jad-shadow-soft)}
.jm-panel h3,.jm-kitbox h3{margin:0 0 14px;font-size:24px;color:var(--jad-navy)}
.jm-bio{border:1px solid var(--jad-border);border-radius:var(--jad-radius-sm);padding:16px 18px;background:#fbfcfe}
.jm-bio-cap{margin-bottom:14px;border-left:4px solid var(--jad-gold)}.jm-bio-cap p{font-family:Georgia,serif;font-size:18px;color:var(--jad-navy)}
.jm-bios{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.35fr);gap:14px;align-items:start}
.jm-bh{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:8px;font-weight:800;font-size:13px;letter-spacing:.02em;color:var(--jad-blue)}
.jm-bio p{margin:0;font-size:15px;color:#33475f;line-height:1.6}
.jm-cp{min-height:34px;padding:0 12px;border-radius:9px;border:1px solid var(--jad-border);background:#fff;font:inherit;font-weight:700;font-size:13px;cursor:pointer;color:var(--jad-navy)}
.jm-cp:hover{background:var(--jad-soft)}
.jm-kitbox{background:linear-gradient(160deg,var(--jad-navy-2),var(--jad-navy));color:#fff;border-radius:var(--jad-radius);padding:26px;box-shadow:var(--jad-shadow);display:grid;gap:12px}
.jm-kitbox h3{color:#fff;margin:0}
.jm-kit-ic{width:48px;height:48px;border-radius:14px;background:var(--jad-gold-2);display:grid;place-items:center}
.jm-kit-ic svg{width:24px;height:24px;fill:none;stroke:var(--jad-navy);stroke-width:2.2;stroke-linecap:round;stroke-linejoin:round}
.jm-kit-inc{list-style:none;padding:0;margin:0;display:grid;gap:8px}
.jm-kit-inc li{display:flex;gap:10px;font-size:15px;color:rgba(255,255,255,.88)}.jm-kit-inc li::before{content:"✓";color:var(--jad-gold-2);font-weight:800}
.jm-dl{width:100%;margin-top:6px}
.jm-kit-size{font-size:12px;color:rgba(255,255,255,.6);text-align:center;margin-top:-4px}
.jm-kit-sep{height:1px;background:rgba(255,255,255,.14);margin:6px 0}
.jm-kit-lt{font-size:12px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:var(--jad-gold-2)}
.jm-facts{list-style:none;padding:0;margin:0;display:grid;gap:8px}
.jm-facts li{display:flex;gap:10px;font-size:14px;color:rgba(255,255,255,.85);line-height:1.45}.jm-facts li::before{content:"";flex:none;width:7px;height:7px;margin-top:7px;border-radius:50%;background:var(--jad-gold)}
@media(max-width:1000px){.jm-bios{grid-template-columns:1fr}}
@media(max-width:860px){.jm-kit{grid-template-columns:1fr}.jm-panel,.jm-kitbox{padding:20px}}
.jm-contact{background:radial-gradient(circle at 85% 20%,rgba(0,139,139,.3),transparent 40%),linear-gradient(160deg,var(--jad-navy-2),var(--jad-navy-3));color:#fff}
.jm-cgrid{display:grid;grid-template-columns:minmax(0,.9fr) minmax(0,1.1fr);gap:34px;align-items:start}
.jm-contact h2{font-size:clamp(30px,3.2vw,44px);line-height:1.08;margin:0 0 14px;color:#fff}.jm-contact p{color:rgba(255,255,255,.82);font-size:17px}
.jm-steps{list-style:none;padding:0;margin:22px 0;display:grid;gap:12px}.jm-steps li{display:flex;gap:12px;align-items:flex-start}
.jm-steps b{flex:none;width:30px;height:30px;border-radius:50%;background:var(--jad-gold-2);color:var(--jad-navy);display:grid;place-items:center;font-size:14px}
.jm-form{background:#fff;color:var(--jad-text);border-radius:var(--jad-radius);padding:24px;box-shadow:var(--jad-shadow);display:grid;grid-template-columns:1fr 1fr;gap:14px}
.jm-form label,.jm-lab{display:grid;gap:6px;font-size:14px;font-weight:700;color:var(--jad-navy)}.jm-lab{margin-bottom:6px}
.jm-form .jm-full{grid-column:1/-1}
.jm-form input:not([type=radio]),.jm-form select,.jm-form textarea{min-height:46px;border-radius:11px;border:1px solid var(--jad-border);padding:10px 12px;font:inherit;font-size:16px;font-weight:400;background:var(--jad-soft);color:var(--jad-text);width:100%}
.jm-form textarea{min-height:96px;resize:vertical}.jm-form button{border:0;cursor:pointer}.jm-form button[disabled]{opacity:.6;cursor:wait}
.jm-seg{display:flex;flex-wrap:wrap;gap:8px}.jm-seg label{display:inline-flex;font-weight:600;position:relative}
.jm-seg input{position:absolute;opacity:0;width:1px;height:1px}
.jm-seg span{min-height:40px;display:inline-flex;align-items:center;padding:0 14px;border-radius:999px;border:1px solid var(--jad-border);background:var(--jad-soft);cursor:pointer}
.jm-seg input:checked+span{background:var(--jad-navy);color:#fff;border-color:var(--jad-navy)}.jm-seg input:focus-visible+span{outline:3px solid var(--jad-gold-2)}
@media(max-width:860px){.jm-cgrid{grid-template-columns:1fr}.jm-form{grid-template-columns:1fr}}
.jm-home{margin-top:34px;margin-bottom:34px}
.jm-home-box{background:linear-gradient(135deg,var(--jad-navy),#0b3557);color:#fff;border-radius:var(--jad-radius);padding:32px;display:grid;grid-template-columns:1.1fr 1fr;gap:28px;align-items:center;box-shadow:var(--jad-shadow)}
.jm-home-box h2{color:#fff;margin:6px 0 10px;font-size:30px;line-height:1.15}.jm-home-box p{color:rgba(255,255,255,.82);margin:0 0 16px;line-height:1.55}
.jm-home-nums{display:flex;gap:28px;flex-wrap:wrap;margin:0 0 20px}.jm-home-nums div{display:grid}
.jm-home-nums b{font-family:Georgia,serif;font-weight:400;font-size:40px;color:var(--jad-gold-2);line-height:1}.jm-home-nums span{font-size:13px;color:rgba(255,255,255,.75)}
.jm-home-list{display:grid;gap:10px}.jm-home-lt{font-size:12px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:rgba(255,255,255,.65)}
.jm-hl{display:grid;gap:4px;background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.16);border-radius:var(--jad-radius-sm);padding:13px 16px;color:#fff!important;transition:background .2s}
.jm-hl:hover{background:rgba(255,255,255,.16)}.jm-hl-m{font-size:12px;font-weight:700;color:var(--jad-gold-2)}.jm-hl-t{font-weight:600;line-height:1.35}
@media(max-width:860px){.jm-home-box{grid-template-columns:1fr;padding:24px}.jm-home-box h2{font-size:24px}}
@media(prefers-reduced-motion:reduce){.jm-marq{animation:none}.jm-card,.jm-card:hover{transition:none;transform:none}}
"""
