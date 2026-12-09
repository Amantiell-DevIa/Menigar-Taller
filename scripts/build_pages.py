#!/usr/bin/env python3
"""Generate source-backed public information pages and repair detail pages.

Only the Python standard library is required. No source caches are changed and
no page is published by this script. Review pages deliberately remain noindex.
Run from any directory: python3 scripts/build_pages.py
"""
from __future__ import annotations

import html
import json
from pathlib import Path
import re
from urllib.parse import quote, urlparse
import xml.etree.ElementTree as ET
from hyundai_views import pilot_content, pilot_references
from bmw_views import bmw_content
from source_sections import render_sections
from public_copy import public_text, reset_copy_report, write_copy_report
from site_paths import FICHA_PATH, GENERAL_PAGES, PAGE


ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://www.menigar.com"
ADDRESS = "C/ José Echegaray 16, Edificio A1 · Planta 2.ª · Nave 4, 28100 Alcobendas, Madrid"
PHONE = "91 662 27 81"
EMAIL = "informacion@menigar.com"


def e(value):
    return html.escape(str(value or ""), quote=True)


def safe_url(value):
    value = str(value or "")
    parsed = urlparse(value)
    if parsed.scheme in ("https", "http") or (value.startswith("/") and not value.startswith("//")):
        return e(value)
    return "#"


def paragraphs(value):
    if not value:
        return ""
    if isinstance(value, list):
        items = value
    else:
        items = re.split(r"\n\s*\n", str(value))
    return "".join(f"<p>{e(item)}</p>" for item in items if str(item).strip())


def list_html(items, class_name=""):
    items = [str(item).strip() for item in (items or []) if str(item).strip()]
    if not items:
        return ""
    return f'<ul class="{e(class_name)}">' + "".join(f"<li>{e(item)}</li>" for item in items) + "</ul>"


def header(active=""):
    links = [(PAGE["servicios"], "Servicios"), (PAGE["como-funciona"], "Cómo funciona"), (PAGE["garantia"], "Garantía"),
             (PAGE["sobre-nosotros"], "Sobre nosotros"), (PAGE["ayuda"], "Ayuda")]
    nav = "".join(f'<li><a href="{path}"' + (' aria-current="page"' if path == active else '') + f'>{label}</a></li>' for path, label in links)
    return f'''<a class="skip-link" href="#contenido">Saltar al contenido</a>
<header class="site-header"><div class="container header-inner">
  <a class="brand" href="/" aria-label="MENIGAR, inicio"><img class="brand-logo" src="/assets/marca/menigar-logo-1x.webp" srcset="/assets/marca/menigar-logo-2x.webp 2x, /assets/marca/menigar-logo-3x.webp 3x" width="256" height="38" alt=""></a>
  <button class="menu-toggle" type="button" aria-expanded="false" aria-controls="site-nav"><span>Menú</span><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button>
  <nav id="site-nav" aria-label="Navegación principal"><ul class="nav-list">{nav}</ul><a class="button button-primary header-cta" href="/solicitud.html?tipo=consulta">Consultar mi pieza <span aria-hidden="true">↗</span></a></nav>
</div></header>'''


def footer():
    return f'''<footer class="site-footer"><div class="container footer-grid">
  <div><a class="brand brand--placa" href="/" aria-label="MENIGAR, inicio"><img class="brand-logo" src="/assets/marca/menigar-logo-1x.webp" srcset="/assets/marca/menigar-logo-2x.webp 2x, /assets/marca/menigar-logo-3x.webp 3x" width="256" height="38" alt="" loading="lazy" decoding="async"></a><p>Reparación de electrónica del automóvil.<br>Talleres y particulares.</p><a class="footer-phone" href="tel:+34916622781">{PHONE}</a></div>
  <div><h2>Tu reparación</h2><a href="/servicios/">Buscar mi pieza</a><a href="/solicitud.html?tipo=consulta">Consultar mi pieza</a><a href="/solicitud.html?intencion=envio">Preparar solicitud de envío</a><a href="/preguntas-frecuentes/#reparacion-en-curso">Consultar una reparación en curso</a><a href="/envios/#preparar">Cómo preparar el paquete</a><a href="/garantias/">Garantía de la reparación</a></div>
  <div><h2>Encuéntranos</h2><p>C/ José Echegaray, 16<br>Edificio A1 · Planta 2ª · Nave 4<br>28100 Alcobendas, Madrid</p><a href="mailto:{EMAIL}">{EMAIL}</a><a href="https://www.google.com/maps/search/?api=1&amp;query=Menigar+Alcobendas" target="_blank" rel="noopener noreferrer">Cómo llegar ↗</a></div>
  <div><h2>Horario de atención</h2><p>Lunes a jueves<br><strong>8:00–16:00</strong></p><p>Viernes<br><strong>8:00–14:00</strong></p><a href="/preguntas-frecuentes/#contacto">Consultar con el equipo →</a></div>
</div><div class="container footer-bottom"><span>© <span data-current-year>2026</span> MENIGAR</span><div><a href="/politica-de-privacidad/">Privacidad</a><a href="/avisos-legales/">Condiciones</a><a href="/politica-de-cookies/">Cookies</a></div><span>Alcobendas · Madrid</span></div></footer>'''


def page(title, description, path, body, active="", extra_head="", body_class=""):
    document_manifest = ROOT / 'data/documentos-local-manifest.json'
    if document_manifest.exists():
        for document in json.loads(document_manifest.read_text()):
            old = 'https://www.menigar.com' + document['sourcePath']
            for original in (old, old.replace(' ', '%20')):
                body = body.replace(original, document['localPath'])
    return f'''<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)} | Menigar</title><meta name="description" content="{e(description)}"><meta name="robots" content="noindex, nofollow">
<link rel="canonical" href="{ORIGIN}{e(path)}"><link rel="icon" href="/favicon.ico" sizes="any"><link rel="apple-touch-icon" href="/apple-touch-icon.png"><link rel="stylesheet" href="/style.css">{extra_head}<script src="/app.js" defer></script></head>
<body class="{e(body_class)}">{header(active)}<main id="contenido">{body}</main>{footer()}</body></html>\n'''


def write_page(path, document):
    """A page lives at its address, as on WordPress: /envios/ is envios/index.html."""
    target = ROOT / path.strip("/") / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(document, encoding="utf-8")


def page_intro(kicker, title, intro, breadcrumb=""):
    crumb = f'<nav class="breadcrumb" aria-label="Ruta de navegación"><a href="/">Inicio</a><span aria-hidden="true">/</span>{breadcrumb}</nav>' if breadcrumb else ""
    return f'<section class="page-intro page-heading"><div class="container">{crumb}<p class="eyebrow">{e(kicker)}</p><h1>{e(title)}</h1><p class="lead">{e(intro)}</p></div></section>'


def contact_card(title="¿Necesitas ayuda?"):
    return f'''<aside class="card contact-card"><p class="eyebrow">Atención humana</p><h2>{e(title)}</h2><p>Si no sabes qué pieza enviar, cuéntanos qué falla y añade una foto de su etiqueta.</p><a class="button button-primary" href="/solicitud.html?tipo=consulta">Consultar mi pieza</a><p><a href="tel:+34916622781">{PHONE}</a></p><p><a href="/preguntas-frecuentes/#reparacion-en-curso">Consultar una reparación en curso</a></p><p class="source-note">Lunes a jueves, de 8:00 a 16:00.<br>Viernes, de 8:00 a 14:00.</p></aside>'''


# Information pages (26 Oct 2026), in the language of the services page: a title band with the main actions,
# short blocks in cards, steps numbered once and a closing card. Styles in paginas.css.
ICONS = {
    "buscar": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
    "documento": '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5M10 13h6M10 17h6"/>',
    "caja": '<path d="M3 8l9-5 9 5v8l-9 5-9-5z"/><path d="M3 8l9 5 9-5M12 13v8"/>',
    "camion": '<path d="M2 7h11v9H2zM13 10h4l3 3v3h-7z"/><circle cx="6" cy="18" r="2"/><circle cx="17" cy="18" r="2"/>',
    "consulta": '<path d="M4 5h16v11H8l-4 4z"/><path d="M8 9h8M8 12h5"/>',
    "reloj": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "escudo": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="m9 12 2 2 4-4"/>',
}


def svg_icon(name, class_name=""):
    return f'<svg class="{class_name}" viewBox="0 0 24 24" aria-hidden="true" focusable="false">{ICONS[name]}</svg>'


def photo(src, alt, sizes, eager=False, widths=(280, 480, 640)):
    from build_servicios import variants
    candidates = variants(src, "paginas", widths)
    url, width, height = candidates[-1]
    srcset = ", ".join(f"{path} {size}w" for path, size, _ in candidates)
    loading = 'fetchpriority="high" decoding="async"' if eager else 'loading="lazy" decoding="async"'
    return f'<img src="{url}" srcset="{srcset}" sizes="{sizes}" width="{width}" height="{height}" alt="{e(alt)}" {loading}>'


def intro_band(kicker, title, lead, breadcrumb, actions, media=""):
    crumb = f'<nav class="breadcrumb" aria-label="Ruta de navegación"><a href="/">Inicio</a><span aria-hidden="true">/</span>{e(breadcrumb)}</nav>'
    buttons = "".join(f'<a class="{"pg-button-light" if primary else "pg-link-light"}" href="{href}"{extra}>{label}</a>' for href, label, primary, extra in actions)
    text = f'<p class="eyebrow">{e(kicker)}</p><h1>{e(title)}</h1><p class="lead">{e(lead)}</p><div class="pg-actions">{buttons}</div>'
    body = f'<div class="pg-intro-grid"><div>{text}</div>{media}</div>' if media else text
    return f'<section class="page-intro page-heading pg-intro"><div class="container">{crumb}{body}</div></section>'


def help_card(eyebrow="¿Tienes dudas?", title="Habla con el laboratorio", text="Cuéntanos qué falla y añade una foto de la etiqueta. Te orientamos aunque no conozcas la referencia."):
    return f"""<section class="pg-help"><div class="container"><div class="pg-help-card"><div><p class="eyebrow">{e(eyebrow)}</p><h2>{e(title)}</h2><p>{e(text)}</p></div>
<div class="pg-help-actions"><a class="pg-button-light" href="/solicitud.html?tipo=consulta">Consultar mi pieza <span aria-hidden="true">↗</span></a><a href="tel:+34916622781">Llamar al {PHONE}</a><a href="/preguntas-frecuentes/#reparacion-en-curso">Consultar una reparación en curso</a></div></div></div></section>"""


INFO_HEAD = '<link rel="stylesheet" href="/paginas.css">'


def fragment(name):
    """Markup moved from the homepage (28 Oct 2026), kept in scripts/fragmentos/ without its header comment."""
    return (ROOT / "scripts" / "fragmentos" / f"{name}.html").read_text(encoding="utf-8").split("-->", 1)[1].strip()
SPECIALTIES = [("cuadro", "Cuadros de instrumentos"), ("abs", "ABS y ESP"), ("multimedia", "Pantallas y multimedia"),
               ("display", "Displays y cuentakilómetros"), ("cambio", "Electrónica de cambio"), ("palanca", "Palancas selectoras")]


def write_info_pages():
    # Cómo funciona (28 Oct 2026, formerly «Cómo enviar»): the three steps of a repair first, then how to
    # prepare the parcel, the address and what to check before closing the box.
    blank = ' target="_blank" rel="noopener"'
    funciona = intro_band("Cómo funciona", "Así funciona, en tres pasos", "Cuéntanos qué falla, te orientamos y envías tu pieza desde cualquier punto de España.", "Cómo funciona",
                          [("/solicitud.html?tipo=consulta", 'Consultar mi pieza <span aria-hidden="true">↗</span>', True, ""), ("#preparar", "Cómo preparar el envío", False, "")])
    journey = [("documento", "Cuéntanos qué falla", "Indica el vehículo y lo que observas. Una foto de la pieza y de su etiqueta nos ayuda a identificarla."),
               ("consulta", "Te orientamos", "El equipo revisa tu caso y te explica cómo continuar."),
               ("caja", "Envía tu pieza", "Desde cualquier punto de España, siguiendo nuestras instrucciones de embalaje.")]
    journey_html = "".join(f'<li>{svg_icon(icon, "pg-step-icon")}<h3>{title}</h3><p>{text}</p></li>' for icon, title, text in journey)
    steps = [
        ("buscar", "Identifica la pieza y cuéntanos el fallo", "<p>Busca tu servicio o describe la avería. Añade la referencia y una foto de la etiqueta si la tienes. Si el caso no está claro, consúltanos antes de enviar.</p>", ""),
        ("documento", "Incluye un resumen dentro de la caja", "<p>Incluye la petición de reparación cumplimentada o el resumen de solicitud, con tus datos de contacto, la pieza y el fallo observado. Si envías varias unidades, identifica cada una y sus accesorios.</p><p class=\"pg-note\">Durante esta revisión de la nueva web, la solicitud digital solo sirve para pruebas. Para un envío real utiliza el documento vigente y confirma las instrucciones con el laboratorio.</p>",
         f'<a class="pg-step-link" href="https://www.menigar.com/docs/peticion_reparacion%202026a.pdf"{blank}>Descargar petición de reparación vigente (PDF)</a>'),
        ("caja", "Protege las partes delicadas", "<p>Utiliza una caja resistente ajustada a la pieza. Envuelve la unidad con material protector, protege conectores y rellena los huecos para que no se mueva. No envíes componentes adicionales sin comprobar las instrucciones del servicio.</p>",
         f'<a class="pg-step-link" href="https://www.menigar.com/docs/como_embalar.pdf"{blank}>Ver instrucciones de embalaje (PDF)</a>'),
        ("camion", "Confirma el transporte y guarda el seguimiento", "<p>Puedes consultar al laboratorio las opciones de envío y sus condiciones. Para Canarias, Ceuta, Melilla o envíos internacionales, confirma previamente la documentación necesaria. Conserva el justificante y número de seguimiento.</p><p class=\"pg-note\">No confundas el número del transportista con la referencia de tu solicitud.</p>", ""),
    ]
    steps_html = "".join(f'<li>{svg_icon(icon, "pg-step-icon")}<h3>{title}</h3>{text}{link}</li>' for icon, title, text, link in steps)
    funciona += f"""<section class="pg-section" aria-label="Los tres pasos"><div class="container"><ol class="pg-steps pg-steps--3">{journey_html}</ol>
<div class="pg-grid pg-grid--stretch pg-audience"><article class="pg-card"><h2>La información útil, a mano</h2><ul class="pg-check"><li>Marca, modelo y año del vehículo.</li><li>Referencia o fotografía legible de la etiqueta.</li><li>Qué falla y cuándo ocurre.</li><li>Códigos de diagnosis, si los tienes.</li></ul></article>
<article class="pg-card"><h2>Una alternativa a estudiar antes de sustituir</h2><p>Si tu pieza tiene reparación, recuperar su funcionamiento puede evitar una sustitución completa. La solución y el presupuesto dependen de la unidad, la avería y su estado. También puedes consultar disponibilidad de recambio cuando sea necesario.</p><p>El presupuesto final se confirma al revisar la unidad.</p></article></div></div></section>
{fragment("proceso")}
<section class="pg-section" id="preparar" aria-labelledby="pasos-titulo"><div class="container"><div class="pg-head"><p class="eyebrow">Paso a paso</p><h2 id="pasos-titulo">Cómo preparar el envío</h2><p>Sigue el orden: así podremos identificar la pieza en cuanto llegue.</p><div class="pg-links"><a href="/solicitud.html?intencion=envio">Preparar mi solicitud de envío <span aria-hidden="true">→</span></a></div></div><ol class="pg-steps">{steps_html}</ol></div></section>
<section class="pg-section" aria-labelledby="destino-titulo"><div class="container pg-grid pg-grid--stretch">
<div class="pg-card pg-address"><p class="eyebrow">Destino del envío</p><h2 id="destino-titulo">Menigar · Alcobendas, Madrid</h2><address>{e(ADDRESS)}<br>Desarrollos Digitales Menigar, S.L.<br>Teléfono: <a href="tel:+34916622781">{PHONE}</a></address><div class="pg-links"><a href="https://www.menigar.com/docs/direccion_envio.pdf"{blank}>Descargar etiqueta con la dirección (PDF)</a></div>
<div class="pg-guide"><a href="/assets/ayuda-embalaje.svg"{blank}><img src="/assets/ayuda-embalaje.svg" width="680" height="1090" alt="Guía de embalaje: proteger los conectores, inmovilizar la pieza dentro de la caja e incluir el resumen de solicitud" loading="lazy" decoding="async"></a><p><strong>Guía visual de embalaje</strong><br>Guía general de preparación. Consulta las instrucciones específicas de tu pieza. <a href="/assets/ayuda-embalaje.svg"{blank}>Ampliar esquema ↗</a></p></div></div>
<div class="pg-card pg-checklist-card"><p class="eyebrow">Antes de cerrar la caja</p><h2>Comprueba que incluyes</h2><ul class="pg-check"><li>La referencia o una foto legible de la etiqueta.</li><li>La petición de reparación o el resumen de solicitud, dentro de la caja.</li><li>Cada unidad y sus accesorios identificados, si envías varias.</li><li>Los conectores protegidos y los huecos rellenos para que la pieza no se mueva.</li><li>El justificante y el número de seguimiento guardados.</li></ul><div class="pg-callout-inline"><h3>Cada pieza puede necesitar una preparación distinta</h3><p>En algunos servicios debe enviarse el conjunto completo; en otros, una parte concreta. Revisa la ficha de tu pieza antes de desmontar y enviar. Los componentes de seguridad deben ser manipulados por personal cualificado.</p><a href="/servicios/">Consultar mi servicio →</a></div></div>
</div><div class="container"><p class="source-note">Información preparada a partir de las instrucciones de <a href="https://www.menigar.com/envios/" target="_blank" rel="noopener">envíos de Menigar</a>. Las modalidades y tarifas de transporte deben confirmarse para cada envío.</p></div></section>
{help_card("¿Dudas antes de enviar?")}"""
    path = PAGE["como-funciona"]
    write_page(path, page("Cómo funciona", "Cómo reparar tu pieza con Menigar: cuéntanos qué falla, te orientamos y la envías desde cualquier punto de España. Dirección, embalaje y petición de reparación.", path, funciona, path, INFO_HEAD, "info-page"))

    # Sobre nosotros (28 Oct 2026, formerly «El laboratorio»): the laboratory, why repair, what we repair, videos,
    # reviews and where we are. Why repair, the videos, the reviews and the contact block come from the homepage.
    lab_photo = f'<figure class="pg-intro-photo">{photo("/assets/hero-lab.jpg", "Banco de trabajo de electrónica con instrumental y una pieza en revisión", "(max-width: 900px) 92vw, 520px", eager=True, widths=(480, 760, 1024))}<figcaption>Trabajo especializado en electrónica del automóvil.</figcaption></figure>'
    sobre = intro_band("Sobre nosotros · Desde 1989", "Laboratorio de reparación de electrónica del automóvil en Alcobendas", "Cuadros de instrumentos, ABS, pantallas y módulos electrónicos. Atención para talleres y particulares desde Alcobendas, Madrid.", "Sobre nosotros",
                       [("/solicitud.html?tipo=consulta", 'Consultar mi pieza <span aria-hidden="true">↗</span>', True, ""), ("#donde-estamos", "Cómo llegar", False, "")], lab_photo)
    chips = "".join(f'<li><a href="/servicios/?pieza={key}#resultados">{e(name)}</a></li>' for key, name in SPECIALTIES) + '<li><a href="/servicios/">Ver todos los servicios →</a></li>'
    gallery = [
        ("/assets/family/abs-taller-menigar.jpg", "Técnico de MENIGAR trabajando sobre un módulo ABS en el taller.", "Reparación de un módulo ABS", "Diagnóstico hidráulico y electrónico"),
        ("/assets/family/taller-banco-cuadro-archivo-2017.jpg", "Archivo de MENIGAR: técnico comprobando un cuadro de instrumentos en un banco de trabajo.", "Comprobación de un cuadro de instrumentos", "Pruebas en banco de simulación propio"),
        ("/assets/family/taller-revision-ecu-archivo-2017.jpg", "Archivo de MENIGAR: técnica inspeccionando una placa electrónica en el banco de trabajo.", "Inspección de una placa electrónica", "Microelectrónica y control de calidad"),
    ]
    # On phones the first photograph takes the whole width and the other two share a row.
    gallery_html = "".join(f'<li><figure>{photo(src, alt, ("(max-width: 600px) 92vw" if index == 0 else "(max-width: 600px) 46vw") + ", (max-width: 1240px) 31vw, 400px")}<figcaption><strong>{e(title)}</strong>{e(subtitle)}</figcaption></figure></li>' for index, (src, alt, title, subtitle) in enumerate(gallery))
    sobre += f"""<section class="pg-section" aria-labelledby="laboratorio-titulo"><div class="container"><div class="pg-head"><p class="eyebrow">El laboratorio</p><h2 id="laboratorio-titulo">Ingeniería, bancos propios y diagnóstico a medida</h2><p>Ingenieros y técnicos especializados en el automóvil, con sistemas propios de diagnosis y programación. Pioneros en España en la reparación y programación de sistemas digitales del vehículo.</p></div><ul class="pg-gallery">{gallery_html}</ul></div></section>
{fragment("por-que-reparar")}
<section class="pg-section" aria-labelledby="reparamos-titulo"><div class="container"><div class="pg-head"><p class="eyebrow">Qué reparamos</p><h2 id="reparamos-titulo">Encontrar una solución empieza por entender el fallo</h2><p>Trabajamos con componentes electrónicos del automóvil y con las averías descritas en nuestro catálogo. Cuéntanos qué ocurre y aporta la referencia de la pieza o los códigos de diagnosis disponibles.</p></div><ul class="pg-chips">{chips}</ul>
<div class="pg-grid pg-grid--stretch pg-audience"><article class="pg-card"><h3>Para talleres</h3><p>Tu departamento de electrónica. Fichas con referencias y fallos relacionados para consultar el servicio y preparar el envío de la pieza de tu cliente. Envía varias unidades en una sola solicitud, cada una con su referencia, sus fotos y su fallo.</p><div class="pg-links"><a href="/solicitud.html?cliente=empresa&amp;tipo=consulta">Consultar como taller <span aria-hidden="true">↗</span></a></div></article><article class="pg-card"><h3>Para particulares</h3><p>Ayuda para identificar la pieza, explicar los síntomas y preparar la solicitud aunque no conozcas su código.</p><div class="pg-links"><a href="/solicitud.html?tipo=consulta">Consultar mi pieza <span aria-hidden="true">↗</span></a></div></article></div></div></section>
{fragment("videos")}
{fragment("opiniones")}
{fragment("donde-estamos")}"""
    path = PAGE["sobre-nosotros"]
    write_page(path, page("Sobre nosotros", "Menigar, laboratorio especializado en la reparación de electrónica del automóvil para profesionales y particulares en Alcobendas, Madrid, desde 1989.", path, sobre, path, INFO_HEAD, "info-page"))

    # Ayuda: the most common needs first, then the questions by topic and the two ways to reach us.
    faqs = [
        ("¿Atendéis a particulares o solo a talleres?", "Atendemos tanto a talleres y profesionales del sector como a particulares. Puedes buscar el servicio o contarnos qué falla, aunque no conozcas la referencia."),
        ("¿Y si no encuentro mi pieza o avería?", "Consúltanos antes de enviarla. Indica marca, modelo y referencia si la tienes; añade fotos y códigos de diagnosis. Que una pieza no aparezca en la búsqueda no significa que no podamos ayudarte."),
        ("¿Cómo encuentro la referencia de la pieza?", "Suele figurar en una etiqueta o inscripción sobre la unidad. Si no sabes cuál es, envía una foto nítida de la etiqueta completa y describe el vehículo y el fallo. No desmontes componentes de seguridad por tu cuenta."),
        ("¿Puedo enviar varias piezas?", "Sí: identifica cada unidad y describe su fallo por separado. Distingue las piezas que quieres revisar de cables, llaves u otros accesorios incluidos. Consulta qué componentes requiere el servicio antes de preparar la caja."),
        ("¿Lo que aparece en el catálogo confirma la reparación?", "El catálogo ayuda a localizar servicios y fallos relacionados. La posibilidad de reparación y el presupuesto se confirman tras valorar el caso y revisar la unidad."),
        ("¿Cuánto cuesta y cuánto tarda?", "Depende del servicio y de la avería. Consulta la ficha o pide orientación con los datos de tu pieza. El laboratorio te comunica el presupuesto correspondiente; el tiempo de reparación y el transporte son distintos."),
        ("¿Puedo enviar una pieza que ya se ha manipulado?", "Cuéntanos qué intervención ha tenido y cuál es su estado antes de enviarla. Menigar debe valorar la admisión del caso. No ocultes humedad, daños ni intentos de reparación previos."),
        ("¿Necesita ajustes al volver a montarla?", "Depende de la pieza y de la intervención. Si requiere observaciones para su reinstalación, el laboratorio te lo indicará. El montaje debe realizarlo personal cualificado."),
        ("¿Cómo preparo el paquete?", "Protege la pieza y sus conectores, rellena los huecos de la caja e incluye la petición cumplimentada con tus datos. Revisa las instrucciones específicas del servicio y conserva el seguimiento del envío."),
        ("¿Cómo consulto una reparación que ya está en Menigar?", "Contacta directamente con el laboratorio e indica el número de orden, si lo tienes, y los datos necesarios para localizar el caso. El buscador y la solicitud nueva no son un seguimiento de reparaciones existentes."),
    ]
    def faq(index):
        question, answer = faqs[index]
        anchor = ' id="reparacion-en-curso-pregunta"' if question.startswith("¿Cómo consulto una reparación") else ""
        return f'<details class="faq-item"{anchor}><summary>{e(question)}</summary><div>{paragraphs(answer)}</div></details>'
    groups = [("Antes de consultar", [0, 1, 2, 4]), ("Al preparar el envío", [3, 6, 8]), ("Precio, plazos y después", [5, 7, 9])]
    faq_html = "".join(f'<div class="pg-card"><h3>{e(name)}</h3>{"".join(faq(index) for index in indexes)}</div>' for name, indexes in groups)
    assert sorted(index for _, indexes in groups for index in indexes) == list(range(len(faqs))), "Every question belongs to one topic"
    tiles = [("consulta", "/solicitud.html?tipo=consulta", "Consultar mi pieza", "Cuéntanos qué falla y añade una foto de la etiqueta."),
             ("reloj", "#reparacion-en-curso", "Mi pieza ya está en Menigar", "Consulta una reparación en curso."),
             ("caja", "/envios/", "Cómo funciona", "Los pasos y cómo preparar el envío."),
             ("escudo", "/garantias/", "Garantía", "Qué cubre y cómo reclamarla.")]
    tiles_html = "".join(f'<li><a class="pg-tile" href="{href}"><span class="pg-tile-icon">{svg_icon(icon)}</span><span class="pg-tile-title">{e(title)}</span><span class="pg-tile-text">{e(text)}</span></a></li>' for icon, href, title, text in tiles)
    ayuda = intro_band("Ayuda", "¿En qué podemos ayudarte?", "Información para consultar un servicio, preparar la solicitud y enviar la unidad. Si tu caso necesita más contexto, habla con el laboratorio.", "Ayuda",
                       [("#contacto", "Contactar con el laboratorio", True, ""), ("tel:+34916622781", f"Llamar al {PHONE}", False, "")])
    ayuda += f"""<section class="pg-section pg-section--compact" aria-label="Lo más consultado"><div class="container"><ul class="pg-tiles">{tiles_html}</ul></div></section>
<section class="pg-section" aria-labelledby="preguntas-titulo"><div class="container"><div class="pg-head"><p class="eyebrow">Preguntas frecuentes</p><h2 id="preguntas-titulo">Respuestas rápidas</h2></div><div class="pg-faq">{faq_html}</div></div></section>
<section class="pg-help" aria-labelledby="contacto-titulo"><div class="container"><div class="pg-head"><p class="eyebrow">Contacto</p><h2 id="contacto-titulo">Habla con el laboratorio</h2></div><div class="pg-grid pg-grid--stretch">
<section class="pg-card existing-repair-contact" id="reparacion-en-curso"><p class="eyebrow">Tu pieza ya está en Menigar</p><h2>Consultar una reparación en curso</h2><p>Contacta con el laboratorio e indica el número de orden, si lo tienes, y el nombre de quien solicitó la reparación. No necesitas crear otra consulta nueva.</p><p><a class="button button-primary" href="mailto:{EMAIL}?subject=Consulta%20de%20reparaci%C3%B3n%20en%20curso">Escribir sobre mi reparación</a></p><p><a href="tel:+34916622781">Llamar al {PHONE}</a></p></section>
<div class="pg-card pg-contact" id="contacto"><p class="eyebrow">Atención directa</p><h2>Laboratorio y administración</h2><p>Escríbenos o llámanos en horario de laboratorio para consultas técnicas, envíos o facturación.</p><dl><dt>Asistencia técnica</dt><dd><a href="mailto:{EMAIL}">{EMAIL}</a></dd><dt>Administración</dt><dd><a href="mailto:admon@menigar.com">admon@menigar.com</a></dd><dt>Teléfonos</dt><dd><a class="pg-nowrap" href="tel:+34916622781">{PHONE}</a> / <a class="pg-nowrap" href="tel:+34916610397">91 661 03 97</a></dd><dt>Horario</dt><dd>Lunes a jueves: <span class="pg-nowrap">8:00–16:00</span>. Viernes: <span class="pg-nowrap">8:00–14:00</span>.</dd></dl></div>
</div><p class="source-note">Contenido adaptado de las <a href="https://www.menigar.com/preguntas-frecuentes/" target="_blank" rel="noopener">preguntas frecuentes actuales</a> y del proceso documentado del laboratorio. Las condiciones concretas se comunican para cada caso.</p></div></section>"""
    path = PAGE["ayuda"]
    write_page(path, page("Ayuda y contacto", "Preguntas frecuentes sobre las reparaciones de Menigar. Cómo identificar tu pieza, preparar el envío y contactar con el laboratorio.", path, ayuda, path, INFO_HEAD, "info-page"))


def write_warranty_page():
    """Warranty of repairs and stock (26 Oct 2026), from https://www.menigar.com/garantias/ as published
    that day. Every condition of the source is kept; the wording only addresses the reader as «tú», like the
    rest of the site, and splits long sentences. Pending review and approval for the new website."""
    def items(values, class_name):
        return f'<ul class="g-list {class_name}">' + "".join(f"<li>{value}</li>" for value in values) + "</ul>"
    covered = ["La reparación de tu unidad, para que vuelva a funcionar como lo hacía originalmente.",
               "Cualquier problema derivado de defectos de fabricación o de la intervención de nuestra mano de obra.",
               "Todos los componentes internos y el trabajo realizado en Menigar.",
               "Es válida mientras seas el dueño del vehículo. No es transferible."]
    not_covered = ["Portes", "Desmontaje y montaje", "Diagnosis", "Codificación y programación", "Descarga de software", "Mano de obra"]
    voiding = ["Precintos manipulados o alterados.", "Daños por agua.", "Daños por fuego.", "Daños por una subida de tensión.",
               "Daños causados por otra unidad defectuosa del vehículo.", "Daños por arrancar el vehículo con pinzas.",
               "Uso incorrecto de la unidad.", "En una unidad de intercambio, devolver la unidad antigua fuera de los plazos indicados."]
    intro = f"""<section class="page-intro page-heading g-intro"><div class="container"><nav class="breadcrumb" aria-label="Ruta de navegación"><a href="/">Inicio</a><span aria-hidden="true">/</span>Garantía</nav>
<p class="eyebrow">Garantía de reparaciones y stock</p><h1>Garantía limitada de dos años</h1><p class="lead">Las unidades reparadas, remanufacturadas o intercambiadas por Menigar llevan una garantía limitada de dos años desde la fecha de factura.</p>
<ul class="g-facts"><li><strong>2 años</strong><span>de garantía limitada, desde la fecha de factura</span></li><li><strong>3 meses</strong><span>si la pieza llega manipulada o con intentos de reparación previos, sobre la parte reparada</span></li><li><strong>10 días</strong><span>para devolver tu compra sin usar, con su factura</span></li></ul></div></section>"""
    body = intro + f"""<section class="section g-section"><div class="container subpage-grid"><div class="g-body">
<div class="g-pair"><article class="card g-card"><h2>Qué cubre</h2>{items(covered, "g-list--yes")}</article><article class="card g-card"><h2>Qué no cubre</h2>{items(not_covered, "g-list--no")}</article></div>
<article class="card g-card"><h2>Pieza manipulada antes de llegar</h2><p>Si recibimos la pieza con síntomas de manipulación o intentos de reparación previos, la garantía se limita a 3 meses sobre la parte del material reparado, no sobre la totalidad de la pieza.</p></article>
<article class="card g-card"><h2>Qué puede anular la garantía</h2><p>Estos son algunos de los motivos; puede haber otros:</p>{items(voiding, "g-list--warn g-list--cols")}</article>
<article class="card g-card g-card--callout"><h2>Si tu unidad ya no tiene reparación</h2><p>Si Menigar determina que la unidad ya no se puede reparar, te ofrecerá, a su criterio, una unidad de intercambio o la devolución de la totalidad del importe facturado.</p></article>
<article class="card g-card" id="devolucion"><p class="eyebrow">Garantía de devolución del dinero</p><h2>10 días para devolver tu compra</h2><p>Si por cualquier motivo no estás totalmente satisfecho con tu compra, envíanosla de vuelta y podrás cambiar el producto u obtener la devolución del dinero pagado por la pieza. Para ello, la pieza debe volver:</p><ul class="g-chips"><li>Sin usar</li><li>En un plazo de 10 días</li><li>En su embalaje original</li><li>Con la factura</li></ul><p class="g-note">No se devuelven las codificaciones o programaciones, las adaptaciones ni las comprobaciones posteriores del material vendido codificado o programado, listo para montar (<span lang="en">ready to run</span>).</p></article>
<section class="g-claim" id="reclamar" aria-labelledby="reclamar-titulo"><h2 id="reclamar-titulo">Cómo reclamar la garantía</h2><ol class="g-steps">
<li><h3>Ten a mano la factura original</h3><p>Sin la factura original de compra de la pieza no se puede efectuar ninguna devolución. Menigar se reserva el derecho a aceptarla o no.</p></li>
<li><h3>Prepara la referencia y los códigos</h3><p>Para cualquier consulta, ten siempre preparada la referencia de la pieza defectuosa y los códigos de avería generados por la diagnosis.</p></li>
<li><h3>Contacta con el laboratorio</h3><p>En garantía, Menigar puede volver a ver la pieza y repararla una vez más si es necesario. Si la pieza no puede enviarse para que la revisen sus técnicos, se pedirá la factura original de compra de la pieza de recambio. Cada caso se estudia de forma individual.</p></li></ol></section>
<p class="source-note">Condiciones publicadas en la <a href="https://www.menigar.com/garantias/" target="_blank" rel="noopener">página de garantías de Menigar</a> (consultada el 26 de octubre de 2026). Pendientes de revisión y aprobación para la nueva web.</p>
</div><aside class="card contact-card g-aside"><p class="eyebrow">¿Dudas con tu garantía?</p><h2>Habla con el laboratorio</h2><p>Ten a mano la factura, la referencia de la pieza y los códigos de avería de la diagnosis.</p><a class="button button-primary" href="mailto:{EMAIL}?subject=Consulta%20de%20garant%C3%ADa">Escribir sobre mi garantía</a><p><a href="tel:+34916622781">{PHONE}</a></p><p class="source-note">Si quieres comunicarte directamente con el Director General del grupo, escribe a <a href="mailto:{EMAIL}">{EMAIL}</a>.</p><p class="source-note">Lunes a jueves, de 8:00 a 16:00.<br>Viernes, de 8:00 a 14:00.</p></aside></div></section>"""
    path = PAGE["garantia"]
    write_page(path, page("Garantía de reparaciones", "Garantía limitada de dos años en las reparaciones de Menigar: qué cubre, qué no cubre, qué puede anularla, la devolución en 10 días y cómo reclamarla.", path, body, path, '<link rel="stylesheet" href="/garantia.css">', "warranty-page"))


def write_legal_pages():
    note = '<div class="notice"><strong>Documento en revisión para la nueva web.</strong><p>Esta página recoge información de la web vigente. Antes de utilizar el nuevo servicio con clientes deben validarse sus condiciones y la información sobre el tratamiento de datos. El prototipo utiliza únicamente datos de prueba.</p></div>'
    privacy = page_intro("Información sobre tus datos", "Privacidad", "Identificación del responsable y vías de contacto para consultas sobre datos personales.", "Privacidad")
    privacy += f'''<section class="section"><div class="container prose legal-prose">{note}<h2>Responsable</h2><p>Desarrollos Digitales Menigar, S.L. · NIF B87461950.<br>{e(ADDRESS)}<br><a href="mailto:admon@menigar.com">admon@menigar.com</a>.</p><h2>Consultas y solicitudes</h2><p>La política vigente de Menigar contempla tramitar encargos y solicitudes, responder consultas y atender las peticiones realizadas por sus vías de contacto. La finalidad de la nueva solicitud es aportar la información necesaria para consultar y gestionar la reparación de una pieza.</p><h2>Información que puede incluir la solicitud</h2><p>Datos de contacto e identificación del solicitante, información del vehículo y de la pieza, descripción de la avería, dirección para la devolución y archivos aportados. No adjuntes documentación personal ajena a la reparación ni datos bancarios.</p><h2>Conservación, proveedores y base del tratamiento</h2><p>La política de origen indica que los datos se conservan durante el tiempo necesario para su finalidad y las obligaciones legales que correspondan. El nuevo servicio debe confirmar sus plazos concretos, la base jurídica aplicable y los proveedores que intervienen antes de su publicación. No se presume que un proveedor o una integración estén ya configurados.</p><h2>Tus derechos y contacto</h2><p>La política vigente informa sobre acceso, rectificación, supresión, portabilidad, limitación y oposición, y sobre la retirada del consentimiento cuando sea aplicable. Puedes dirigirte a <a href="mailto:admon@menigar.com">admon@menigar.com</a>. También puedes presentar una reclamación ante la <a href="https://www.aepd.es/" target="_blank" rel="noopener">Agencia Española de Protección de Datos</a>.</p><h2>Política de origen</h2><p><a href="https://www.menigar.com/politica-de-privacidad/" target="_blank" rel="noopener">Consultar la política de privacidad publicada por Menigar</a>.</p><p class="source-note">Adaptación informativa de la política conservada en las fuentes del proyecto. No sustituye la revisión y aprobación de la información aplicable al nuevo servicio.</p></div></section>'''
    write_page(PAGE["privacidad"], page("Privacidad", "Información de privacidad y contacto del responsable Menigar. Documento en revisión para el nuevo servicio de solicitudes.", PAGE["privacidad"], privacy))

    terms = page_intro("Información del servicio", "Aviso legal y condiciones", "Datos del titular y condiciones que debes confirmar para tu reparación.", "Aviso legal y condiciones")
    terms += f'''<section class="section"><div class="container prose legal-prose">{note}<h2>Titular del sitio</h2><dl class="detail-list"><dt>Denominación social</dt><dd>Desarrollos Digitales Menigar, S.L.</dd><dt>NIF</dt><dd>B87461950</dd><dt>Dirección</dt><dd>{e(ADDRESS)}</dd><dt>Contacto</dt><dd><a href="mailto:admon@menigar.com">admon@menigar.com</a> · <a href="tel:+34916610397">91 661 03 97</a></dd><dt>Datos registrales publicados</dt><dd>Registro Mercantil de Madrid, tomo 34.319, folio 1, sección 8, hoja M-617387, inscripción 1.ª.</dd></dl><h2>Catálogo y solicitud</h2><p>Las fichas describen servicios y referencias relacionados. Consultarlas o preparar una solicitud no confirma el diagnóstico de una unidad, su reparabilidad ni un presupuesto final. Si falta información o no sabes qué enviar, consulta con el laboratorio.</p><h2>Presupuesto, transporte y garantía</h2><p>Confirma las condiciones aplicables a tu servicio con Menigar. El coste, el plazo y las instrucciones pueden depender de la pieza y de su estado. Las condiciones de garantía y transporte de la web actual deben revisarse y aprobarse para esta nueva web antes de publicarla.</p><ul><li><a href="/garantias/">Garantía de las reparaciones</a>, con las condiciones actualmente publicadas.</li><li><a href="https://www.menigar.com/envios/" target="_blank" rel="noopener">Información de transporte actualmente publicada</a>.</li><li><a href="https://www.menigar.com/avisos-legales/" target="_blank" rel="noopener">Aviso legal actualmente publicado</a>.</li></ul><h2>Contenido y marcas</h2><p>El aviso de origen identifica al titular de los contenidos propios y reconoce los derechos de los titulares de marcas y contenidos de terceros. La mención de una marca de vehículo o fabricante de componente sirve para identificar el servicio relacionado.</p><h2>Estado del prototipo</h2><p>Esta versión se utiliza para revisar la nueva experiencia y realizar pruebas. No formaliza pedidos ni confirma cobros, reparaciones o transportes reales.</p></div></section>'''
    write_page(PAGE["condiciones"], page("Aviso legal y condiciones", "Titular de la web Menigar e información del servicio. Condiciones pendientes de validación para la nueva web.", PAGE["condiciones"], terms))

    cookies = page_intro("Preferencias y navegación", "Cookies y almacenamiento", "Información sobre el funcionamiento de esta versión y su política de origen.", "Cookies")
    cookies += f'''<section class="section"><div class="container prose legal-prose">{note}<h2>Esta versión en revisión</h2><p>El prototipo no incorpora herramientas de publicidad ni seguimiento de visitas. Las fotografías y los recursos principales se sirven desde el propio proyecto. Los enlaces a mapas, correo y documentos externos solo abren esos servicios cuando los utilizas.</p><h2>Vídeos y mapa</h2><p>Algunas páginas enseñan vídeos del canal de YouTube de MENIGAR y un mapa de Google, pero no los cargan al abrirse: hasta que pulsas «Reproducir» o «Ver el mapa aquí» solo se ve una imagen servida desde el propio proyecto. Al pulsar, el navegador se conecta con YouTube, en su modo de privacidad mejorada (youtube-nocookie.com), o con Google Maps. Esos servicios reciben tu dirección IP y pueden usar sus propias cookies según sus políticas. Si prefieres no hacerlo, puedes abrir los vídeos en YouTube o la ubicación en Google Maps desde sus enlaces.</p><h2>Datos de prueba en tu dispositivo</h2><p>El formulario puede conservar un borrador en el navegador para no perder lo escrito al cambiar de paso. Utiliza únicamente datos ficticios. La acción para borrar el borrador está disponible en el propio formulario cuando esta función esté activada.</p><h2>Antes de publicar</h2><p>La política definitiva debe corresponder a las herramientas y al almacenamiento realmente instalados. Si se añaden analítica u otros servicios, deben revisarse sus condiciones y los controles de consentimiento que correspondan. El texto sobre los vídeos y el mapa debe confirmarlo el asesor legal de la empresa.</p><h2>Política de la web actual</h2><p><a href="https://www.menigar.com/politica-de-cookies/" target="_blank" rel="noopener">Consultar la política de cookies publicada por Menigar</a>.</p><p class="source-note">La política de origen describe servicios de la web actual; no se atribuyen automáticamente a este prototipo.</p></div></section>'''
    write_page(PAGE["cookies"], page("Cookies y almacenamiento", "Información sobre cookies, almacenamiento de borradores y política de origen de Menigar.", PAGE["cookies"], cookies))


def instruction_tables(groups):
    parts = []
    for group in groups or []:
        label = group.get("label", "Instrucciones según el caso")
        columns = group.get("columns") or []
        rows = group.get("rows") or []
        if not rows:
            continue
        heading = f'<h3>{e(label)}</h3>'
        if columns:
            heading += '<div class="instruction-table-wrap"><table><thead><tr>' + ''.join(f'<th scope="col">{e(v)}</th>' for v in columns) + '</tr></thead><tbody>'
            for row in rows:
                values = list(row.values()) if isinstance(row, dict) else row
                if not isinstance(values, (list, tuple)):
                    values = [values]
                heading += '<tr>' + ''.join(f'<td>{e(v)}</td>' for v in values) + '</tr>'
            heading += '</tbody></table></div>'
        else:
            heading += list_html([' · '.join(str(v) for v in row) if isinstance(row, (list, tuple)) else str(row) for row in rows])
        parts.append(heading)
    return "".join(parts)


GENERIC_VEHICLES = {"varios", "general", "multimarca", "otras marcas"}


def ancestor_pages(record, records_by_path):
    """The WordPress pages above a ficha, top first, as (address, label). WordPress linked every page to its parent."""
    parts = record["localPath"].strip("/").split("/")
    ancestors = []
    for depth in range(1, len(parts)):
        parent = records_by_path.get("/" + "/".join(parts[:depth]) + "/")
        if not parent:
            continue
        if depth == 1:
            label = parent.get("componentName")
        else:
            label = next((v for v in (parent.get("model"), parent.get("brand")) if v and v.lower() not in GENERIC_VEHICLES), None)
        ancestors.append((parent["localPath"], label or public_text(parent.get("title"), parent["uid"], "title")))
    return ancestors


def repair_page(record, records_by_id, records_by_path=None):
    if records_by_path is None:
        records_by_path = {item["localPath"]: item for item in records_by_id.values()}
    uid = record["uid"]
    title = public_text(record.get("title") or record.get("variant") or record.get("model") or record.get("componentName"), uid, 'title')
    description = public_text(record.get("description") or f'Información sobre {title}. Consulta referencias y cuéntanos la avería de tu pieza.', uid, 'description')
    family = record.get("componentName") or "Reparación electrónica"
    brand = record.get("brand") or ""
    model = record.get("model") or ""
    vehicle = " · ".join(dict.fromkeys(v for v in [brand, model] if v and v.lower() not in GENERIC_VEHICLES))
    path = record["localPath"]
    request = "/solicitud.html?pieza=" + quote(uid, safe="") + "&tipo=consulta"
    # Servicios, then the family and brand pages above the ficha as links; the family is named as text
    # when it has no page of its own (ABS lost /reparacion-abs/).
    ancestors = ancestor_pages(record, records_by_path)
    crumbs = ['<a href="/servicios/">Servicios</a>']
    if not (ancestors and ancestors[0][0].count("/") == 2):
        crumbs.append(f'<span>{e(family)}</span>')
    crumbs += [f'<a href="{e(address)}">{e(label)}</a>' for address, label in ancestors]
    crumb = '<span aria-hidden="true">/</span>'.join(crumbs)
    kicker = f"{family} · {vehicle}" if vehicle else family
    body = page_intro(kicker, title, description, crumb)
    body += '<section class="section"><div class="container subpage-grid"><div class="prose">'
    # Keep the initial focus on identifying the unit. Budget conditions remain
    # next to the consultation action and in the request review, without an
    # additional warning card before every model selector.
    if record.get("isAggregator") and not record.get('contentExpansion') and not record.get('contentPilot'):
        body += '<div class="notice"><strong>Elige tu modelo o consulta tu pieza.</strong><p>Busca el modelo o la referencia concreta para consultar su variante. Si no aparece, cuéntanos el caso.</p></div>'
    body += pilot_content(record, records_by_id)
    body += bmw_content(record, records_by_id)
    body += render_sections(record)
    # Track texts already displayed verbatim inside sourceSections so the closing blocks
    # never repeat the exact same shipping/timing/warranty paragraph two or three times.
    norm = lambda value: " ".join(str(value or "").split()).casefold()
    seen_texts = set()
    for section in record.get("sourceSections") or []:
        if section.get("title"):
            seen_texts.add(norm(section["title"]))
        for block in section.get("blocks") or []:
            if block.get("text"):
                seen_texts.add(norm(block["text"]))
    if record.get("symptoms") and not record.get('contentExpansion'):
        body += '<h2>¿Tu pieza tiene alguno de estos fallos?</h2><p>Comprueba si coinciden con lo que observas. La revisión de tu unidad permite confirmar el caso.</p>' + list_html([public_text(value, uid, 'symptom:' + str(i)) for i, value in enumerate(record["symptoms"])])
    if record.get("dtcCodes"):
        body += '<h2>Códigos de avería de esta ficha</h2><p>El código ayuda a identificar el caso; por sí solo no confirma el origen del fallo.</p>' + list_html(record["dtcCodes"], "reference-list")
        details = [item for item in record.get("dtcDetails", []) if item.get("description") and item.get("code") in record["dtcCodes"]]
        if details and not record.get("isInstruction"):
            body += '<details class="card"><summary>Ver descripción de los códigos</summary><dl class="detail-list">' + ''.join(f'<dt>{e(item["code"])}</dt><dd>{e(item["description"])}</dd>' for item in details) + '</dl></details>'
    if record.get("referenceGroups"):
        body += pilot_references(record)
    elif record.get("references") and record.get('contentExpansion') != 'source-v1':
        body += f'<details class="card references-panel"><summary>Ver referencias de pieza ({len(record["references"])})</summary><p>Comprueba la etiqueta completa y la variante. Si no estás seguro, añade una fotografía a tu solicitud.</p>' + list_html(record["references"], "reference-list") + '</details>'
    fresh_instructions = [item for item in (record.get("instructions") or []) if str(item).strip() and norm(item) not in seen_texts]
    for item in fresh_instructions:
        seen_texts.add(norm(item))
    if fresh_instructions or record.get("instructionGroups") or record.get("relatedInstructions"):
        body += '<h2>Qué debes tener en cuenta antes de enviar</h2>' + list_html(fresh_instructions) + instruction_tables(record.get("instructionGroups"))
        related = []
        for related_uid in record.get("relatedInstructions") or []:
            item = records_by_id.get(related_uid)
            if item:
                related.append(f'<li><a href="{safe_url(item["localPath"])}">{e(item.get("title") or "Instrucciones específicas del servicio")}</a></li>')
        if related:
            body += '<ul class="related-instructions">' + ''.join(related) + '</ul>'
        body += '<p>Si no identificas con seguridad la variante o los componentes que se solicitan, confirma con Menigar antes de enviar. No desmontes componentes de seguridad sin personal cualificado.</p>'
    if record.get("sourceText") and not record.get("contentPilot") and not record.get('contentExpansion'):
        body += '<details class="card source-detail"><summary>Más información del servicio y sus variantes</summary><p class="source-note">Consulta la generación y referencia de tu unidad; los fallos descritos no se atribuyen automáticamente a todas las variantes.</p><div class="source-excerpt">' + paragraphs([public_text(value, uid, 'additional:' + str(i)) for i, value in enumerate(str(record["sourceText"]).splitlines())]) + '</div></details>'
    if record.get("timing") or record.get("warranty"):
        timing_text = public_text(record["timing"], uid, "timing") if record.get("timing") else ""
        warranty_text = public_text(record["warranty"], uid, "warranty") if record.get("warranty") else ""
        show_timing = bool(timing_text and norm(record.get("timing")) not in seen_texts and norm(timing_text) not in seen_texts)
        show_warranty = bool(warranty_text and norm(record.get("warranty")) not in seen_texts and norm(warranty_text) not in seen_texts)
        if show_timing or show_warranty:
            body += '<h2>Plazo y garantía de este servicio</h2><dl class="detail-list">'
            if show_timing:
                body += f'<dt>Plazo indicado</dt><dd>{e(timing_text)}</dd>'
            if show_warranty:
                body += f'<dt>Garantía indicada</dt><dd>{e(warranty_text)}</dd>'
            body += '</dl><p>Confirma las condiciones aplicables a tu pieza con Menigar. El plazo del laboratorio no incluye automáticamente el transporte.</p>'
        body += '<p class="repair-warranty-link"><a href="/garantias/">Qué cubre la garantía y cómo reclamarla</a></p>'
    body += '<p class="source-note">La selección del servicio no confirma un diagnóstico ni un presupuesto final.</p>'
    body += f'''</div><aside class="card contact-card"><p class="eyebrow">Tu siguiente paso</p><h2>Consulta con los datos de tu pieza</h2><p>Cuéntanos qué falla y añade una foto de la etiqueta. Este servicio quedará seleccionado y podrás corregirlo aunque no reconozcas la variante.</p><a class="button button-primary" href="{e(request)}">Consultar mi pieza <span aria-hidden="true">↗</span></a><p>El laboratorio te orientará; el presupuesto final depende de la revisión de tu unidad.</p><hr><a class="button button-secondary" href="/servicios/">Buscar otra pieza</a><p><a href="/preguntas-frecuentes/#reparacion-en-curso">Consultar una reparación en curso</a></p><p class="source-note">Esta versión solo admite pruebas. Para una consulta real, contacta directamente con el laboratorio.</p></aside></div></section>'''
    detail_head = ''
    if record.get('contentPilot'):
        detail_head += '<link rel="stylesheet" href="/hyundai.css">'
    if record.get('contentExpansion') == 'bmw-v1':
        detail_head += '<link rel="stylesheet" href="/bmw.css">'
    detail_head += '<link rel="stylesheet" href="/reparaciones.css">'
    return page(title, description[:240], path, body, PAGE["servicios"], detail_head, "repair-detail-page")


def write_catalogue():
    reset_copy_report()
    catalog_path = ROOT / "data" / "catalogo-v2.json"
    if not catalog_path.exists():
        print("Information pages generated. Catalogue pending: data/catalogo-v2.json")
        return []
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    if isinstance(catalog, dict):
        catalog = catalog.get("records") or catalog.get("items") or catalog.get("catalog") or []
    lookup = {record["uid"]: record for record in catalog}
    if len(lookup) != len(catalog):
        raise ValueError("Duplicate catalogue UID; pages were not generated")
    seen_paths = set()
    for record in catalog:
        # Each ficha keeps its WordPress address; the routers serve only this shape.
        path = record.get("localPath", "")
        if not FICHA_PATH.fullmatch(path):
            raise ValueError(f"Unsafe catalogue path: {path!r}")
        if path in seen_paths:
            raise ValueError(f"Duplicate catalogue path: {path}")
        seen_paths.add(path)
    by_path = {record["localPath"]: record for record in catalog}
    for record in catalog:
        write_page(record["localPath"], repair_page(record, lookup, by_path))
    write_copy_report(ROOT)
    print(f"Generated {len(catalog)} source-backed repair pages")
    return sorted(seen_paths)


def write_search_engine_files(paths):
    namespace = "http://www.sitemaps.org/schemas/sitemap/0.9"
    ET.register_namespace("", namespace)
    tree = ET.Element(f"{{{namespace}}}urlset")
    # Every page of the new site, as WordPress listed all of its pages, legal ones included.
    for path in ["/"] + [general["path"] for general in GENERAL_PAGES] + paths:
        item = ET.SubElement(tree, f"{{{namespace}}}url")
        ET.SubElement(item, f"{{{namespace}}}loc").text = ORIGIN + path
    ET.indent(tree, space="  ")
    ET.ElementTree(tree).write(ROOT / "sitemap.xml", encoding="utf-8", xml_declaration=True)
    (ROOT / "robots.txt").write_text(
        "# Review prototype: documents carry noindex; do not announce this sitemap yet.\n"
        "# robots.txt is not access control. Private resources are blocked by the server.\n"
        "User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /private/\n"
        "Disallow: /_private/\nDisallow: /scripts/\nDisallow: /data/cache/\nDisallow: /data/cache_abs/\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    write_info_pages()
    write_warranty_page()
    write_legal_pages()
    paths = write_catalogue()
    write_search_engine_files(paths)
