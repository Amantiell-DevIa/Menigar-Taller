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
PHONE = "+34 91 662 27 81"
PHONE_SECONDARY = "+34 91 661 03 97"
WHATSAPP_URL = "https://api.whatsapp.com/send?phone=34916622781"
EMAIL = "informacion@menigar.com"
DEFAULT_OG_IMAGE = "/assets/home/cuadro-cruze-1280.webp"

PHONE_SVG = '<svg class="contact-ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72 12.84 12.84 0 0 0 .7 2.81 2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45 12.84 12.84 0 0 0 2.81.7A2 2 0 0 1 22 16.92z"/></svg>'
WA_SVG = '<svg class="contact-ico contact-ico--wa" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12.04 2C6.58 2 2.13 6.45 2.13 11.91c0 1.75.46 3.45 1.32 4.95L2.05 22l5.25-1.38c1.45.79 3.08 1.21 4.74 1.21 5.46 0 9.91-4.45 9.91-9.91C21.95 6.45 17.5 2 12.04 2zm5.79 14.01c-.24.68-1.41 1.3-1.95 1.38-.5.07-1.14.1-1.84-.12-.42-.13-.97-.32-1.67-.62-2.94-1.27-4.86-4.23-5.01-4.43-.15-.2-1.2-1.6-1.2-3.05s.76-2.16 1.03-2.46c.27-.29.59-.37.79-.37h.57c.18 0 .43-.07.67.51.24.59.84 2.04.91 2.19.07.15.12.32.02.52-.1.2-.15.32-.29.5-.15.17-.31.38-.44.51-.15.15-.3.31-.13.6.17.3.76 1.26 1.64 2.04 1.13 1 2.08 1.32 2.38 1.47.3.15.47.12.64-.07.17-.2.74-.86.94-1.16.2-.3.4-.25.67-.15.27.1 1.72.81 2.02.96.3.15.5.22.57.34.07.12.07.72-.17 1.4z"/></svg>'
SOCIAL_LINKS = [
    ("fb", "Facebook", "https://www.facebook.com/people/Menigar/100057097224735/",
     '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M13.5 22v-8h2.7l.4-3h-3.1V9.1c0-.9.3-1.5 1.6-1.5h1.6V4.9c-.3 0-1.3-.1-2.4-.1-2.4 0-4 1.4-4 4.1V11H7.6v3h2.7v8h3.2z"/></svg>'),
    ("tt", "TikTok", "https://www.tiktok.com/@desarrollosdigita",
     '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M19.59 6.69a4.83 4.83 0 0 1-3.77-4.25V2h-3.45v13.67a2.89 2.89 0 0 1-5.2 1.74 2.89 2.89 0 0 1 2.31-4.64c.29 0 .58.04.86.12V9.4a6.33 6.33 0 0 0-.86-.06A6.34 6.34 0 1 0 15.82 15.7V8.76a8.16 8.16 0 0 0 4.77 1.52V6.84c-.34 0-.68-.05-1-.15z"/></svg>'),
    ("yt", "YouTube", "https://www.youtube.com/channel/UCMBk_kGfrNSJUAn3wueblqQ",
     '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M23.5 6.2a3.02 3.02 0 0 0-2.12-2.14C19.5 3.5 12 3.5 12 3.5s-7.5 0-9.38.56A3.02 3.02 0 0 0 .5 6.2 31.6 31.6 0 0 0 0 12a31.6 31.6 0 0 0 .5 5.8 3.02 3.02 0 0 0 2.12 2.14c1.88.56 9.38.56 9.38.56s7.5 0 9.38-.56a3.02 3.02 0 0 0 2.12-2.14A31.6 31.6 0 0 0 24 12a31.6 31.6 0 0 0-.5-5.8zM9.6 15.6V8.4l6.3 3.6-6.3 3.6z"/></svg>'),
]

# Standalone top-level fichas mapped to their natural specialty/brand hub so 100% of the
# 1,642 fichas stay reachable from / via static HTML links (zero orphan SEO islands).
STANDALONE_PARENTS = {
    "/fallo-cuentakilometros-fiat-doblo/": "/reparacion-displays/",
    "/fallo-display-cuentakilometros-mercedes-clase-a-y-b/": "/reparacion-displays/",
    "/fallo-display-cuentakilometros-mercedes-vito/": "/reparacion-displays/",
    "/reparacion-fallo-abs-renault-ate-mk60/": "/reparacion-abs/renault/",
    "/reparacion-fallo-iluminacion-cuadro-renault-laguna-3/": "/reparacion-cuadro-instrumentos/renault/",
    "/reparacion-fallo-iluminacion-cuadro-renault-megane-3/": "/reparacion-cuadro-instrumentos/renault/",
    "/reparacion-centralita-opel-isuzu/": "/programacion-reparacion-centralitas/",
    "/reparacion-unidad-de-mando-hibrida-gm-opel/": "/programacion-reparacion-centralitas/",
}

_YOAST_META = None


def yoast_meta():
    global _YOAST_META
    if _YOAST_META is None:
        meta_path = ROOT / "data" / "yoast-seo-meta.json"
        _YOAST_META = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {"byUid": {}, "special": {}}
    return _YOAST_META


def e(value):
    return html.escape(str(value or ""), quote=True)


def json_ld(payload):
    """Structured data block (JSON-LD), safely escaped and permitted by the strict CSP."""
    return '<script type="application/ld+json">' + json.dumps(payload, ensure_ascii=False).replace("</", "<\\/") + "</script>"


AUTO_REPAIR_SCHEMA = {
    "@context": "https://schema.org",
    "@type": "AutoRepair",
    "name": "MENIGAR",
    "legalName": "Desarrollos Digitales Menigar, S.L.",
    "url": ORIGIN + "/",
    "telephone": "+34 916 62 27 81",
    "email": EMAIL,
    "foundingDate": "1989",
    "address": {
        "@type": "PostalAddress",
        "streetAddress": "C/ José Echegaray 16, Edificio A1, Planta 2.ª, Nave 4",
        "addressLocality": "Alcobendas",
        "addressRegion": "Madrid",
        "postalCode": "28100",
        "addressCountry": "ES",
    },
    "areaServed": "ES",
    "openingHoursSpecification": [
        {
            "@type": "OpeningHoursSpecification",
            "dayOfWeek": ["Monday", "Tuesday", "Wednesday", "Thursday"],
            "opens": "08:00",
            "closes": "16:00",
        },
        {
            "@type": "OpeningHoursSpecification",
            "dayOfWeek": ["Friday"],
            "opens": "08:00",
            "closes": "14:00",
        },
    ],
    "aggregateRating": {
        "@type": "AggregateRating",
        "ratingValue": "4.8",
        "reviewCount": "612",
    },
}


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
  <a class="brand" href="/" aria-label="MENIGAR, inicio"><img class="brand-logo" src="/assets/marca/menigar-logo-1x.webp" srcset="/assets/marca/menigar-logo-2x.webp 2x, /assets/marca/menigar-logo-3x.webp 3x" width="240" height="68" alt=""></a>
  <button class="menu-toggle" type="button" aria-expanded="false" aria-controls="site-nav"><span>Menú</span><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button>
  <nav id="site-nav" aria-label="Navegación principal"><ul class="nav-list">{nav}</ul><a class="button button-primary header-cta" href="/solicitud.html?tipo=consulta">Consultar mi pieza <span aria-hidden="true">↗</span></a></nav>
</div></header>'''


def footer():
    socials = "".join(
        f'<li><a class="social-pill social-pill--{cls}" href="{url}" target="_blank" rel="noopener noreferrer">'
        f'<span class="social-pill-icon" aria-hidden="true">{svg}</span><span>{label}</span></a></li>'
        for cls, label, url, svg in SOCIAL_LINKS
    )
    return f'''<footer class="site-footer"><div class="container footer-social-band"><div class="footer-social-copy"><p class="footer-social-kicker">Síguenos en redes</p><p class="footer-social-lead">Reparaciones reales, pruebas en banco y novedades del laboratorio.</p></div><ul class="footer-social-list" aria-label="Redes sociales de MENIGAR">{socials}</ul></div><div class="container footer-grid">
  <div><a class="brand brand--placa" href="/" aria-label="MENIGAR, inicio"><img class="brand-logo" src="/assets/marca/menigar-logo-1x.webp" srcset="/assets/marca/menigar-logo-2x.webp 2x, /assets/marca/menigar-logo-3x.webp 3x" width="240" height="68" alt="" loading="lazy" decoding="async"></a><p>Reparación de electrónica del automóvil.<br>Talleres y particulares.</p><div class="footer-phones"><div class="footer-phone-row"><a class="footer-phone" href="tel:+34916622781">{PHONE_SVG}<span>{PHONE}</span></a><a class="footer-wa-pill" href="{WHATSAPP_URL}" target="_blank" rel="noopener noreferrer" aria-label="Escribir por WhatsApp al {PHONE}">{WA_SVG}<span>WhatsApp</span></a></div><div class="footer-phone-row"><a class="footer-phone footer-phone--secondary" href="tel:+34916610397">{PHONE_SVG}<span>{PHONE_SECONDARY}</span></a></div></div></div>
  <div><h2>Tu reparación</h2><a href="/servicios/">Buscar mi pieza</a><a href="/reparacion-cuadro-instrumentos/">Cuadros de instrumentos</a><a href="/reparacion-abs/">Reparación de módulos ABS</a><a href="/solicitud.html?tipo=consulta">Consultar mi pieza</a><a href="/solicitud.html?intencion=envio">Preparar solicitud de envío</a><a href="/preguntas-frecuentes/#reparacion-en-curso">Consultar una reparación en curso</a><a href="/envios/#preparar">Cómo preparar el paquete</a><a href="/garantias/">Garantía de la reparación</a></div>
  <div><h2>Encuéntranos</h2><p>C/ José Echegaray, 16<br>Edificio A1 · Planta 2ª · Nave 4<br>28100 Alcobendas, Madrid</p><a href="mailto:{EMAIL}">{EMAIL}</a><a href="https://www.google.com/maps/search/?api=1&amp;query=Menigar+Alcobendas" target="_blank" rel="noopener noreferrer">Cómo llegar ↗</a></div>
  <div><h2>Horario de atención</h2><p>Lunes a jueves<br><strong>8:00–16:00</strong></p><p>Viernes<br><strong>8:00–14:00</strong></p><a href="/preguntas-frecuentes/#contacto">Consultar con el equipo →</a></div>
</div><div class="container footer-bottom"><span>© <span data-current-year>2026</span> MENIGAR</span><div><a href="/politica-de-privacidad/">Privacidad</a><a href="/avisos-legales/">Condiciones</a><a href="/politica-de-cookies/">Cookies</a></div><span>Alcobendas · Madrid</span></div></footer><a class="wa-float" href="{WHATSAPP_URL}" target="_blank" rel="noopener noreferrer" aria-label="Escribir por WhatsApp a MENIGAR ({PHONE})" title="WhatsApp {PHONE}">{WA_SVG}<span class="wa-float-label">WhatsApp</span></a>'''


def page(title, description, path, body, active="", extra_head="", body_class="", seo_title=None, og_image=DEFAULT_OG_IMAGE):
    document_manifest = ROOT / 'data/documentos-local-manifest.json'
    if document_manifest.exists():
        for document in json.loads(document_manifest.read_text()):
            old = 'https://www.menigar.com' + document['sourcePath']
            for original in (old, old.replace(' ', '%20')):
                body = body.replace(original, document['localPath'])
    doc_title = seo_title if seo_title else f"{title} | Menigar"
    canonical = f"{ORIGIN}{path}" if path else f"{ORIGIN}/"
    og_img_url = f"{ORIGIN}{og_image}" if og_image and og_image.startswith("/") else f"{ORIGIN}{DEFAULT_OG_IMAGE}"
    og_tags = (
        f'<meta property="og:type" content="website">'
        f'<meta property="og:locale" content="es_ES">'
        f'<meta property="og:site_name" content="MENIGAR">'
        f'<meta property="og:title" content="{e(doc_title)}">'
        f'<meta property="og:description" content="{e(description)}">'
        f'<meta property="og:url" content="{e(canonical)}">'
        f'<meta property="og:image" content="{e(og_img_url)}">'
    )
    canonical_tag = f'<link rel="canonical" href="{e(canonical)}">' if path else ""
    return f'''<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(doc_title)}</title><meta name="description" content="{e(description)}"><meta name="robots" content="noindex, nofollow">
{canonical_tag}{og_tags}<link rel="icon" href="/favicon.ico" sizes="any"><link rel="apple-touch-icon" href="/apple-touch-icon.png"><link rel="stylesheet" href="/style.css">{extra_head}<script src="/app.js" defer></script></head>
<body class="{e(body_class)}">{header(active)}<main id="contenido">{body}</main>{footer()}</body></html>\n'''


def write_page(path, document):
    """A page lives at its address, as on WordPress: /envios/ is envios/index.html."""
    target = ROOT / path.strip("/") / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(document, encoding="utf-8")


def page_intro(kicker, title, intro, breadcrumb="", kicker_html=None):
    crumb = f'<nav class="breadcrumb" aria-label="Ruta de navegación"><a href="/">Inicio</a><span aria-hidden="true">/</span>{breadcrumb}</nav>' if breadcrumb else ""
    eyebrow = kicker_html if kicker_html is not None else e(kicker)
    eyebrow_html = f'<p class="eyebrow">{eyebrow}</p>' if eyebrow else ""
    return f'<section class="page-intro page-heading"><div class="container">{crumb}{eyebrow_html}<h1>{e(title)}</h1><p class="lead">{e(intro)}</p></div></section>'


def contact_card(title="¿Necesitas ayuda?"):
    return f'''<aside class="card contact-card"><p class="eyebrow">Atención humana</p><h2>{e(title)}</h2><p>Si no sabes qué pieza enviar, cuéntanos qué falla y añade una foto de su etiqueta.</p><a class="button button-primary" href="/solicitud.html?tipo=consulta">Consultar mi pieza</a><p><a href="tel:+34916622781">{PHONE}</a></p><p><a href="/preguntas-frecuentes/#reparacion-en-curso">Consultar una reparación en curso</a></p><p class="source-note">Lunes a jueves, de 8:00 a 16:00.<br>Viernes, de 8:00 a 14:00.</p></aside>'''


# Information pages (26 Oct 2026), in the language of the services page: a title band with the main actions,
# short blocks in cards, steps numbered once and a closing card. Styles in paginas.css.
ICONS = {
    "buscar": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
    "documento": '<path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5M10 13h6M10 17h6"/>',
    "referencia": '<path d="M3 12V4h8l10 10-8 8z"/><circle cx="7.5" cy="8.5" r="1.5"/>',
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


def help_card(eyebrow="¿Tienes dudas?", title="Habla con el laboratorio", text="Envíanos una foto de la etiqueta y te orientamos antes de desmontar o enviar."):
    return f"""<section class="pg-help"><div class="container"><div class="pg-help-card"><div><p class="eyebrow">{e(eyebrow)}</p><h2>{e(title)}</h2><p>{e(text)}</p></div>
<div class="pg-help-actions"><a class="pg-button-light" href="/solicitud.html?tipo=consulta">Consultar mi pieza <span aria-hidden="true">↗</span></a><a href="tel:+34916622781">Llamar al {PHONE}</a><a href="/preguntas-frecuentes/#reparacion-en-curso">Reparación en curso</a></div></div></div></section>"""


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
    funciona = intro_band("Cómo funciona", "Así funciona, en tres pasos", "Cuéntanos qué falla, te orientamos y envías tu pieza desde toda España.", "Cómo funciona",
                          [("/solicitud.html?tipo=consulta", 'Consultar mi pieza <span aria-hidden="true">↗</span>', True, ""), ("#preparar", "Cómo preparar el envío", False, "")])
    journey = [("documento", "Cuéntanos qué falla", "Rellena el formulario con tu vehículo, el fallo y una foto de la etiqueta. Llega directo al laboratorio y te damos una referencia."),
               ("consulta", "Te orientamos", "Revisamos tu caso y te respondemos por correo o por teléfono."),
               ("caja", "Envía tu pieza", "Desde toda España, con tu referencia escrita en la caja. Sin papeles que imprimir ni firmar.")]
    journey_html = "".join(f'<li>{svg_icon(icon, "pg-step-icon")}<h3>{title}</h3><p>{text}</p></li>' for icon, title, text in journey)
    steps = [
        # 1 Jan 2027: the web form replaced the blank PDF and the conditions are accepted in it: nothing to print or sign.
        # The receipt (receipt.js) and the customer's email (Notifications.php) must say the same as these steps.
        ("documento", "Rellena el formulario de envío", "<p>Tus datos, la pieza, qué le ocurre y una foto de la etiqueta. Si envías varias, añádelas en la misma solicitud. Al final aceptas ahí mismo las condiciones.</p><p class=\"pg-note\">Si dudas, consúltanos antes de enviar.</p>",
         '<a class="pg-step-link" href="/solicitud.html?intencion=envio">Abrir el formulario <span aria-hidden="true">→</span></a>'),
        ("referencia", "Escribe tu referencia en la caja", "<p>Al enviar el formulario recibes una referencia que empieza por SOL. Escríbela por fuera de la caja, bien visible: con ella encontramos tus datos en cuanto llega.</p><p class=\"pg-note\">¿Tienes impresora? En tu resguardo hay una etiqueta lista para pegar. No es obligatoria.</p>", ""),
        ("caja", "Protege la pieza", "<p>Caja rígida ajustada a la pieza, conectores protegidos y sin holguras. Si envías un ABS hidráulico o una mecatrónica de cambio, vacía los restos de líquido o aceite e introdúcelo en una bolsa bien cerrada antes de acolcharlo.</p>",
         f'<a class="pg-step-link" href="https://www.menigar.com/docs/como_embalar.pdf"{blank}>Guía de embalaje (PDF)</a>'),
        ("camion", "Envía y guarda el seguimiento", "<p>El envío de ida lo gestionas tú con tu agencia de mensajería (recomendamos MRW) o en mano en Alcobendas; nosotros gestionamos la devolución por MRW. Para islas o envíos desde fuera de la península, consúltanos antes.</p><p class=\"pg-note\">No confundas el número del transportista con tu referencia. Cuando la pieza llegue, te enviaremos por correo la hoja de servicio.</p>", ""),
    ]
    steps_html = "".join(f'<li>{svg_icon(icon, "pg-step-icon")}<h3>{title}</h3>{text}{link}</li>' for icon, title, text, link in steps)
    funciona += f"""<section class="pg-section" aria-label="Los tres pasos"><div class="container"><ol class="pg-steps pg-steps--3">{journey_html}</ol>
<div class="pg-grid pg-grid--stretch pg-audience"><article class="pg-card"><h2>Qué tener a mano</h2><ul class="pg-check"><li>Marca, modelo y año</li><li>Referencia o foto de la etiqueta</li><li>Qué falla y cuándo ocurre</li><li>Códigos de diagnosis (si los tienes)</li></ul></article>
<article class="pg-card"><h2>Reparar antes que sustituir</h2><p>Recuperar tu pieza original suele evitar comprar una nueva o recodificarla.</p><p>El presupuesto final se confirma al revisar la unidad.</p></article></div></div></section>
{fragment("proceso")}
<section class="pg-section" id="preparar" aria-labelledby="pasos-titulo"><div class="container"><div class="pg-head"><p class="eyebrow">Guía de envío</p><h2 id="pasos-titulo">Cómo preparar el paquete</h2><p>Todo empieza en el formulario de la web: tus datos llegan directos al laboratorio y no hay que imprimir ni firmar nada.</p><div class="pg-links"><a href="/solicitud.html?cliente=empresa&amp;intencion=envio">¿Eres taller? Enviar varias piezas <span aria-hidden="true">→</span></a></div></div><ol class="pg-steps">{steps_html}</ol></div></section>
<section class="pg-section" aria-labelledby="destino-titulo"><div class="container pg-grid pg-grid--stretch">
<div class="pg-card pg-address"><p class="eyebrow">Destino del envío</p><h2 id="destino-titulo">Menigar · Alcobendas, Madrid</h2><address>{e(ADDRESS)}<br>Desarrollos Digitales Menigar, S.L.<br>Tel.: <a href="tel:+34916622781">{PHONE}</a></address><p class="pg-note">Junto a la dirección, escribe tu referencia (SOL-…).</p>
<div class="pg-guide"><a href="/assets/ayuda-embalaje.svg"{blank}><img src="/assets/ayuda-embalaje.svg" width="680" height="1090" alt="Guía de embalaje: proteger los conectores, inmovilizar la pieza dentro de la caja y escribir la referencia por fuera" loading="lazy" decoding="async"></a><p><strong>Esquema de embalaje</strong><br>Protección de conectores y sujeción interior. <a href="/assets/ayuda-embalaje.svg"{blank}>Ampliar ↗</a></p></div></div>
<div class="pg-card pg-checklist-card"><p class="eyebrow">Antes de desmontar</p><h2>¿Pieza completa o módulo suelto?</h2><p>Cada ficha de servicio indica exactamente qué componentes necesitas enviar. Los elementos de seguridad deben ser desmontados y montados por personal cualificado.</p><div class="pg-links"><a href="/servicios/">Ver requisitos de mi pieza →</a></div></div>
</div></section>
{help_card("¿Dudas antes de enviar?")}"""
    path = PAGE["como-funciona"]
    write_page(path, page("Cómo funciona", "Cómo reparar tu pieza con Menigar: cuéntanos qué falla, te orientamos y la envías desde cualquier punto de España. Formulario, dirección y embalaje.", path, funciona, path, INFO_HEAD, "info-page"))

    # Sobre nosotros (28 Oct 2026, formerly «El laboratorio»): the laboratory, why repair, what we repair, videos,
    # reviews and where we are. Why repair, the videos, the reviews and the contact block come from the homepage.
    lab_photo = f'<figure class="pg-intro-photo">{photo("/assets/hero-lab.jpg", "Banco de trabajo de electrónica con instrumental y una pieza en revisión", "(max-width: 900px) 92vw, 520px", eager=True, widths=(480, 760, 1024))}<figcaption>Banco de diagnóstico en Alcobendas.</figcaption></figure>'
    sobre = intro_band("Sobre nosotros · Desde 1989", "Laboratorio de reparación de electrónica del automóvil en Alcobendas", "Cuadros, ABS, pantallas y centralitas. Para talleres y particulares desde 1989.", "Sobre nosotros",
                       [("/solicitud.html?tipo=consulta", 'Consultar mi pieza <span aria-hidden="true">↗</span>', True, ""), ("#donde-estamos", "Cómo llegar", False, "")], lab_photo)
    chips = "".join(f'<li><a href="/servicios/?pieza={key}#resultados">{e(name)}</a></li>' for key, name in SPECIALTIES) + '<li><a href="/servicios/">Ver todos los servicios →</a></li>'
    gallery = [
        ("/assets/family/abs-taller-menigar.jpg", "Técnico de MENIGAR trabajando sobre un módulo ABS en el taller.", "Reparación de un módulo ABS", "Diagnóstico hidráulico y electrónico"),
        ("/assets/family/taller-banco-cuadro-archivo-2017.jpg", "Archivo de MENIGAR: técnico comprobando un cuadro de instrumentos en un banco de trabajo.", "Comprobación de un cuadro de instrumentos", "Pruebas en banco de simulación propio"),
        ("/assets/family/taller-revision-ecu-archivo-2017.jpg", "Archivo de MENIGAR: técnica inspeccionando una placa electrónica en el banco de trabajo.", "Inspección de una placa electrónica", "Microelectrónica y control de calidad"),
    ]
    # On phones the first photograph takes the whole width and the other two share a row.
    gallery_html = "".join(f'<li><figure>{photo(src, alt, ("(max-width: 600px) 92vw" if index == 0 else "(max-width: 600px) 46vw") + ", (max-width: 1240px) 31vw, 400px")}<figcaption><strong>{e(title)}</strong>{e(subtitle)}</figcaption></figure></li>' for index, (src, alt, title, subtitle) in enumerate(gallery))
    sobre += f"""<section class="pg-section" aria-labelledby="laboratorio-titulo"><div class="container"><div class="pg-head"><p class="eyebrow">El laboratorio</p><h2 id="laboratorio-titulo">Ingeniería, bancos propios y diagnóstico a medida</h2><p>Ingenieros y técnicos especializados con sistemas propios de simulación y programación desde 1989.</p></div><ul class="pg-gallery">{gallery_html}</ul></div></section>
{fragment("por-que-reparar")}
<section class="pg-section" aria-labelledby="reparamos-titulo"><div class="container"><div class="pg-head"><p class="eyebrow">A quién atendemos</p><h2 id="reparamos-titulo">Talleres profesionales y particulares</h2></div>
<div class="pg-grid pg-grid--stretch pg-audience"><article class="pg-card"><h3>Para talleres</h3><p>Tu departamento externo de electrónica. Varias piezas en una sola solicitud, cada una con sus fotos y fallo.</p><div class="pg-links"><a href="/solicitud.html?cliente=empresa&amp;tipo=consulta">Consultar como taller <span aria-hidden="true">↗</span></a></div></article><article class="pg-card"><h3>Para particulares</h3><p>Te ayudamos a identificar la pieza aunque no conozcas su referencia.</p><div class="pg-links"><a href="/solicitud.html?tipo=consulta">Consultar mi pieza <span aria-hidden="true">↗</span></a></div></article></div></div></section>
{fragment("videos")}
{fragment("opiniones")}
{fragment("donde-estamos")}"""
    path = PAGE["sobre-nosotros"]
    write_page(path, page("Sobre nosotros", "Menigar, laboratorio especializado en la reparación de electrónica del automóvil para profesionales y particulares en Alcobendas, Madrid, desde 1989.", path, sobre, path, INFO_HEAD + json_ld(AUTO_REPAIR_SCHEMA), "info-page"))

    # Ayuda: the most common needs first, then the questions by topic and the two ways to reach us.
    faqs = [
        ("¿Atendéis a particulares o solo a talleres?", "A ambos: talleres profesionales y clientes particulares, con o sin referencia."),
        ("¿Y si no encuentro mi pieza o avería?", "Consúltanos con modelo, fallo y una foto de la etiqueta. Que no salga en el buscador no descarta la reparación."),
        ("¿Cómo encuentro la referencia de la pieza?", "Está en la etiqueta o grabado de la unidad. Si dudas, sube una foto nítida de la etiqueta completa."),
        ("¿Puedo enviar varias piezas?", "Sí. Añade cada unidad por separado e indica qué llaves o cables la acompañan."),
        ("¿El catálogo confirma que tiene reparación?", "No. La viabilidad y el presupuesto final se confirman tras revisar la unidad en laboratorio."),
        ("¿Cuánto cuesta y cuánto tarda?", "Depende de la pieza y la avería. Te damos orientación antes y confirmamos plazo al recibirla (sin contar transporte)."),
        ("¿Puedo enviar una pieza ya manipulada?", "Avísanos antes indicando qué se ha hecho. Menigar valora su admisión y la garantía pasa a 3 meses sobre lo reparado."),
        ("¿Necesita ajustes al volver a montarla?", "Te indicaremos si requiere codificación o ajuste. El montaje debe realizarlo personal cualificado."),
        ("¿Cómo preparo el paquete?", "Rellena el formulario de envío, acepta las condiciones y escribe por fuera de la caja la referencia que recibes. No hay que imprimir ni firmar nada. Protege conectores, inmoviliza la pieza en caja rígida, vacía líquidos si es ABS hidráulico o mecatrónica (en bolsa sellada) y guarda el seguimiento."),
        ("¿Cómo consulto una reparación que ya está en Menigar?", "Escríbenos o llámanos con tu número de orden. No hace falta abrir una solicitud nueva."),
        ("¿Tenéis piezas en stock o de intercambio?", "Priorizamos la reparación de tu unidad original; en referencias concretas disponemos también de unidades de intercambio. Consúltanos indicando la referencia exacta."),
        ("¿Puedo enviar una pieza solo para comprobar si falla?", "Sí. Podemos comprobar tu unidad en banco y confirmarte si presenta fallo antes de proceder. Indícalo al hacer tu consulta o solicitud."),
        ("¿Tiene coste si la pieza llega bien y no tiene fallo?", "La comprobación en banco requiere tiempo técnico de diagnóstico. Antes del envío te informamos de las condiciones y del posible coste de comprobación si la pieza resulta estar correcta."),
        ("Me devolvisteis la pieza sin fallo pero el coche sigue fallando, ¿qué hago?", "Si la unidad supera nuestras pruebas en banco, la avería suele proceder del cableado, la alimentación, sensores u otro módulo del vehículo. Contacta con el laboratorio con los códigos de diagnosis actuales y te orientaremos."),
        ("¿Cuándo una pieza no tiene reparación?", "Las unidades con daños graves por agua, fuego, cortocircuitos severos, golpes o intentos previos de manipulación destructiva pueden no admitir reparación. Si ocurre, te lo confirmamos tras revisarla."),
        ("¿Quién gestiona el envío y aceptáis piezas desde fuera de la península?", "Menigar no gestiona la recogida inicial: el envío de ida lo realizas con tu mensajería (recomendamos MRW) o entregando la pieza en Alcobendas, y nosotros gestionamos el envío de vuelta por MRW. Para islas (Canarias, Baleares, Ceuta y Melilla) o envíos desde fuera de España, consúltanos antes las condiciones de transporte y aduanas."),
    ]
    def faq(index):
        question, answer = faqs[index]
        anchor = ' id="reparacion-en-curso-pregunta"' if question.startswith("¿Cómo consulto una reparación") else ""
        return f'<details class="faq-item"{anchor}><summary>{e(question)}</summary><div>{paragraphs(answer)}</div></details>'
    groups = [
        ("Antes de consultar", [0, 1, 2, 4, 10, 11]),
        ("Al preparar el envío", [3, 6, 8, 15]),
        ("Precio, plazos y después", [5, 12, 13, 14, 7, 9]),
    ]
    faq_html = "".join(f'<div class="pg-card"><h3>{e(name)}</h3>{"".join(faq(index) for index in indexes)}</div>' for name, indexes in groups)
    assert sorted(index for _, indexes in groups for index in indexes) == list(range(len(faqs))), "Every question belongs to one topic"
    faq_schema = {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": question, "acceptedAnswer": {"@type": "Answer", "text": answer}}
            for question, answer in faqs
        ],
    }
    tiles = [("reloj", "#reparacion-en-curso", "Mi pieza ya está en Menigar", "Seguimiento rápido por número de orden, sin abrir una solicitud nueva.")]
    tiles_html = "".join(f'<li><a class="pg-tile" href="{href}"><span class="pg-tile-icon">{svg_icon(icon)}</span><span class="pg-tile-title">{e(title)}</span><span class="pg-tile-text">{e(text)}</span></a></li>' for icon, href, title, text in tiles)
    ayuda = intro_band("Ayuda", "¿En qué podemos ayudarte?", "Respuestas rápidas sobre consultas, envíos y seguimiento de tu pieza.", "Ayuda",
                       [("#contacto", "Contactar con el laboratorio", True, ""), ("tel:+34916622781", f"Llamar al {PHONE}", False, "")])
    ayuda += f"""<section class="pg-section pg-section--compact" aria-label="Seguimiento rápido"><div class="container"><ul class="pg-tiles">{tiles_html}</ul></div></section>
<section class="pg-section" aria-labelledby="preguntas-titulo"><div class="container"><div class="pg-head"><p class="eyebrow">Preguntas frecuentes</p><h2 id="preguntas-titulo">Respuestas rápidas</h2></div><div class="pg-faq">{faq_html}</div></div></section>
<section class="pg-help" aria-labelledby="contacto-titulo"><div class="container"><div class="pg-head"><p class="eyebrow">Contacto</p><h2 id="contacto-titulo">Habla con el laboratorio</h2></div><div class="pg-grid pg-grid--stretch">
<section class="pg-card existing-repair-contact" id="reparacion-en-curso"><p class="eyebrow">Reparación en marcha</p><h2>Consultar una reparación en curso</h2><p>Indícanos tu número de orden y el nombre del solicitante. No necesitas abrir una consulta nueva.</p><p><a class="button button-primary" href="mailto:{EMAIL}?subject=Consulta%20de%20reparaci%C3%B3n%20en%20curso">Escribir sobre mi reparación</a></p><p><a href="tel:+34916622781">Llamar al {PHONE}</a></p></section>
<div class="pg-card pg-contact" id="contacto"><p class="eyebrow">Atención directa</p><h2>Laboratorio y administración</h2><dl><dt>Asistencia técnica</dt><dd><a href="mailto:{EMAIL}">{EMAIL}</a></dd><dt>Administración</dt><dd><a href="mailto:admon@menigar.com">admon@menigar.com</a></dd><dt>Teléfonos</dt><dd><div class="contact-phone-line"><a class="contact-phone-link pg-nowrap" href="tel:+34916622781">{PHONE_SVG}<span>{PHONE}</span></a><a class="contact-wa-badge" href="{WHATSAPP_URL}" target="_blank" rel="noopener noreferrer" aria-label="Escribir por WhatsApp al {PHONE}">{WA_SVG}<span>WhatsApp</span></a></div><div class="contact-phone-line"><a class="contact-phone-link pg-nowrap" href="tel:+34916610397">{PHONE_SVG}<span>{PHONE_SECONDARY}</span></a></div></dd><dt>Horario</dt><dd>L–J <span class="pg-nowrap">8:00–16:00</span> · V <span class="pg-nowrap">8:00–14:00</span></dd></dl></div>
</div></div></section>"""
    path = PAGE["ayuda"]
    write_page(path, page("Ayuda y contacto", "Preguntas frecuentes sobre las reparaciones de Menigar. Cómo identificar tu pieza, preparar el envío y contactar con el laboratorio.", path, ayuda, path, INFO_HEAD + json_ld(faq_schema), "info-page"))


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
<section class="g-claim" id="reclamar" aria-labelledby="reclamar-titulo"><h2 id="reclamar-titulo">Cómo reclamar la garantía</h2><ol class="g-steps">
<li><h3>Ten a mano la factura original</h3><p>Sin la factura original de compra de la pieza no se puede efectuar ninguna devolución. Menigar se reserva el derecho a aceptarla o no.</p></li>
<li><h3>Prepara la referencia y los códigos</h3><p>Ten preparada la referencia de la pieza defectuosa y los códigos de avería de la diagnosis.</p></li>
<li><h3>Contacta con el laboratorio</h3><p>En garantía, Menigar puede volver a ver la pieza y repararla una vez más si es necesario. Si la pieza no puede enviarse para que la revisen sus técnicos, se pedirá la factura original de compra de la pieza de recambio. Cada caso se estudia de forma individual.</p></li></ol></section>
<div class="g-more">
<p class="eyebrow">Casos particulares y devoluciones</p>
<details class="card g-card g-accordion"><summary><span>Pieza manipulada antes de llegar</span><small>Garantía de 3 meses</small></summary><div class="g-accordion-body"><p>Si recibimos la pieza con síntomas de manipulación o intentos de reparación previos, la garantía se limita a 3 meses sobre la parte del material reparado, no sobre la totalidad de la pieza.</p></div></details>
<details class="card g-card g-accordion"><summary><span>Qué puede anular la garantía</span><small>8 motivos frecuentes</small></summary><div class="g-accordion-body"><p>Estos son algunos de los motivos; puede haber otros:</p>{items(voiding, "g-list--warn g-list--cols")}</div></details>
<details class="card g-card g-accordion"><summary><span>Si tu unidad ya no tiene reparación</span><small>Intercambio o reembolso</small></summary><div class="g-accordion-body"><p>Si Menigar determina que la unidad ya no se puede reparar, te ofrecerá, a su criterio, una unidad de intercambio o la devolución de la totalidad del importe facturado.</p></div></details>
<details class="card g-card g-accordion" id="devolucion"><summary><span>10 días para devolver tu compra</span><small>Garantía de devolución</small></summary><div class="g-accordion-body"><p>Si no estás satisfecho con tu compra, puedes cambiar el producto u obtener la devolución del importe pagado. La pieza debe volver:</p><ul class="g-chips"><li>Sin usar</li><li>En un plazo de 10 días</li><li>En su embalaje original</li><li>Con la factura</li></ul><p class="g-note">No se devuelven las codificaciones o programaciones, las adaptaciones ni las comprobaciones posteriores del material vendido codificado o programado, listo para montar (<span lang="en">ready to run</span>).</p></div></details>
</div>
<p class="source-note">Condiciones de <a href="https://www.menigar.com/garantias/" target="_blank" rel="noopener">menigar.com/garantias</a> (26 oct. 2026). Pendientes de revisión y aprobación para la nueva web.</p>
</div><aside class="card contact-card g-aside"><p class="eyebrow">¿Dudas con tu garantía?</p><h2>Habla con el laboratorio</h2><p>Ten a mano factura, referencia y códigos de avería.</p><a class="button button-primary" href="mailto:{EMAIL}?subject=Consulta%20de%20garant%C3%ADa">Escribir sobre mi garantía</a><p><a href="tel:+34916622781">{PHONE}</a></p><p class="source-note">Contacto directo con el Director General del grupo: <a href="mailto:{EMAIL}">{EMAIL}</a>.<br>L–J 8:00–16:00 · V 8:00–14:00.</p></aside></div></section>"""
    path = PAGE["garantia"]
    write_page(path, page("Garantía de reparaciones", "Garantía limitada de dos años en las reparaciones de Menigar: qué cubre, qué no cubre, qué puede anularla, la devolución en 10 días y cómo reclamarla.", path, body, path, '<link rel="stylesheet" href="/garantia.css">', "warranty-page"))


def write_legal_pages():
    # The conditions are written once, in the form, where the customer accepts them.
    repair_terms = re.search(r'<div id="repairTermsText">(.*?)</div>', (ROOT / "solicitud.html").read_text(encoding="utf-8")).group(1)
    note = '<div class="notice"><strong>Documento en revisión para la nueva web.</strong><p>Esta página recoge información de la web vigente. Antes de utilizar el nuevo servicio con clientes deben validarse sus condiciones y la información sobre el tratamiento de datos. El prototipo utiliza únicamente datos de prueba.</p></div>'
    privacy = page_intro("Información sobre tus datos", "Privacidad", "Identificación del responsable y vías de contacto para consultas sobre datos personales.", "Privacidad")
    privacy += f'''<section class="section"><div class="container prose legal-prose">{note}<h2>Responsable</h2><p>Desarrollos Digitales Menigar, S.L. · NIF B87461950.<br>{e(ADDRESS)}<br><a href="mailto:admon@menigar.com">admon@menigar.com</a>.</p><h2>Consultas y solicitudes</h2><p>La política vigente de Menigar contempla tramitar encargos y solicitudes, responder consultas y atender las peticiones realizadas por sus vías de contacto. La finalidad de la nueva solicitud es aportar la información necesaria para consultar y gestionar la reparación de una pieza.</p><h2>Información que puede incluir la solicitud</h2><p>Datos de contacto e identificación del solicitante, información del vehículo y de la pieza, descripción de la avería, dirección para la devolución y archivos aportados. No adjuntes documentación personal ajena a la reparación ni datos bancarios.</p><h2>Conservación, proveedores y base del tratamiento</h2><p>La política de origen indica que los datos se conservan durante el tiempo necesario para su finalidad y las obligaciones legales que correspondan. El nuevo servicio debe confirmar sus plazos concretos, la base jurídica aplicable y los proveedores que intervienen antes de su publicación. No se presume que un proveedor o una integración estén ya configurados.</p><h2>Tus derechos y contacto</h2><p>La política vigente informa sobre acceso, rectificación, supresión, portabilidad, limitación y oposición, y sobre la retirada del consentimiento cuando sea aplicable. Puedes dirigirte a <a href="mailto:admon@menigar.com">admon@menigar.com</a>. También puedes presentar una reclamación ante la <a href="https://www.aepd.es/" target="_blank" rel="noopener">Agencia Española de Protección de Datos</a>.</p><h2>Política de origen</h2><p><a href="https://www.menigar.com/politica-de-privacidad/" target="_blank" rel="noopener">Consultar la política de privacidad publicada por Menigar</a>.</p><p class="source-note">Adaptación informativa de la política conservada en las fuentes del proyecto. No sustituye la revisión y aprobación de la información aplicable al nuevo servicio.</p></div></section>'''
    write_page(PAGE["privacidad"], page("Privacidad", "Información de privacidad y contacto del responsable Menigar. Documento en revisión para el nuevo servicio de solicitudes.", PAGE["privacidad"], privacy))

    terms = page_intro("Información del servicio", "Aviso legal y condiciones", "Datos del titular y condiciones que debes confirmar para tu reparación.", "Aviso legal y condiciones")
    terms += f'''<section class="section"><div class="container prose legal-prose">{note}<h2>Titular del sitio</h2><dl class="detail-list"><dt>Denominación social</dt><dd>Desarrollos Digitales Menigar, S.L.</dd><dt>NIF</dt><dd>B87461950</dd><dt>Dirección</dt><dd>{e(ADDRESS)}</dd><dt>Contacto</dt><dd><a href="mailto:admon@menigar.com">admon@menigar.com</a> · <a href="tel:+34916610397">{PHONE_SECONDARY}</a></dd><dt>Datos registrales publicados</dt><dd>Registro Mercantil de Madrid, tomo 34.319, folio 1, sección 8, hoja M-617387, inscripción 1.ª.</dd></dl><h2>Catálogo y solicitud</h2><p>Las fichas describen servicios y referencias relacionados. Consultarlas o preparar una solicitud no confirma el diagnóstico de una unidad, su reparabilidad ni un presupuesto final. Si falta información o no sabes qué enviar, consulta con el laboratorio.</p><h2 id="envio-y-reparacion">Condiciones de envío y reparación</h2><p>Se aceptan en el formulario al preparar el envío de una pieza. Guardamos la fecha, la hora y el texto aceptado, y te los enviamos en tu resguardo.</p>{repair_terms}<h2>Presupuesto, transporte y garantía</h2><p>Confirma las condiciones aplicables a tu servicio con Menigar. El coste, el plazo y las instrucciones pueden depender de la pieza y de su estado. Las condiciones de garantía y transporte de la web actual deben revisarse y aprobarse para esta nueva web antes de publicarla.</p><ul><li><a href="/garantias/">Garantía de las reparaciones</a>, con las condiciones actualmente publicadas.</li><li><a href="https://www.menigar.com/envios/" target="_blank" rel="noopener">Información de transporte actualmente publicada</a>.</li><li><a href="https://www.menigar.com/avisos-legales/" target="_blank" rel="noopener">Aviso legal actualmente publicado</a>.</li></ul><h2>Contenido y marcas</h2><p>El aviso de origen identifica al titular de los contenidos propios y reconoce los derechos de los titulares de marcas y contenidos de terceros. La mención de una marca de vehículo o fabricante de componente sirve para identificar el servicio relacionado.</p><h2>Estado del prototipo</h2><p>Esta versión se utiliza para revisar la nueva experiencia y realizar pruebas. No formaliza pedidos ni confirma cobros, reparaciones o transportes reales.</p></div></section>'''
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


def write_abs_landing_page():
    """Dedicated static indexable landing page at /reparacion-abs/ (1:1 parity with legacy WordPress ABS home).

    Preserves the full SEO equity of /reparacion-abs/ and links statically to all ABS car brand pages
    (/reparacion-abs/<brand>/) so all ABS fichas remain directly crawlable from / without JavaScript.
    """
    from build_servicios import build_hub, catalogue as servicios_catalogue, ordered_brands_for_hub
    records, families, public = servicios_catalogue()
    names = {f['key']: f['name'] for f in families}
    services = [r for r in records if not r.get('isInstruction')]
    by_uid = {r['uid']: r for r in services}
    abs_brand_count = len(ordered_brands_for_hub(services, 'abs'))
    abs_hub_html = build_hub('abs', names['abs'], services, by_uid, public, direct_brand_links=True)
    meta = yoast_meta().get('special', {}).get('/reparacion-abs/', {})
    seo_title = meta.get('title') or 'Reparación módulos ABS en 24–48 h | Menigar'
    seo_desc = meta.get('description') or 'Reparación de módulos, bloques hidráulicos y centralitas ABS/ESP en Alcobendas, Madrid. Garantía limitada de 2 años.'
    path = PAGE['reparacion-abs']
    intro = f'''<section class="page-intro catalog-intro s-intro" id="catalog-intro"><div class="container">
    <nav class="breadcrumbs" aria-label="Ruta de navegación"><a href="/">Inicio</a><span aria-hidden="true">/</span><a href="/servicios/">Servicios</a><span aria-hidden="true">/</span><span>ABS y ESP</span></nav>
    <p class="eyebrow">Especialidad · <strong>{abs_brand_count}</strong> marcas</p>
    <h1>Reparación de módulos y centralitas ABS y ESP</h1>
    <p class="s-lead">Módulos hidráulicos, bombas y centralitas ABS/ESP. Elige tu marca abajo o busca por código de avería.</p>
    <form class="s-search" action="/servicios/" method="get" role="search">
      <input type="hidden" name="pieza" value="abs">
      <label class="p-visually-hidden" for="abs-query">Código de avería, referencia o modelo ABS</label>
      <svg class="s-search-icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></svg>
      <input type="search" name="q" id="abs-query" maxlength="180" placeholder="Código (01130) o modelo" autocomplete="off" enterkeyhint="search" required>
      <button class="button button-primary s-search-btn" type="submit"><span>Buscar</span><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button>
    </form>
    <ul class="s-trust-bar" aria-label="Garantías del laboratorio">
      <li><a href="/garantias/"><strong>Garantía limitada de 2 años</strong></a></li>
      <li>Plazo habitual 24–48 h tras recepción</li>
      <li>Desde 1989 · 4,8 ★ en Google</li>
    </ul>
  </div></section>'''
    closing = f'''<section class="s-help"><div class="container"><div class="s-help-card">
    <div><p class="eyebrow">¿No encuentras tu módulo ABS?</p><h2>Mándanos una foto de la etiqueta</h2><p>Reparamos módulos ATE, Bosch, TRW, Lucas, Kelsey-Hayes, Teves y Nissin aunque tu referencia no aparezca en el catálogo.</p></div>
    <div class="s-help-actions"><a class="button button-primary" href="/solicitud.html?tipo=consulta&amp;familia=abs">Consultar mi módulo ABS <span aria-hidden="true">↗</span></a><a class="text-link" href="/solicitud.html?cliente=empresa&amp;intencion=envio">¿Eres un taller? Enviar varias piezas →</a><a class="text-link" href="tel:+34916622781">o llama al {PHONE}</a></div>
  </div></div></section>'''
    schema = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Inicio", "item": ORIGIN + "/"},
                    {"@type": "ListItem", "position": 2, "name": "Servicios", "item": ORIGIN + "/servicios/"},
                    {"@type": "ListItem", "position": 3, "name": "ABS y ESP", "item": ORIGIN + path},
                ],
            },
            {
                "@type": "Service",
                "name": "Reparación de módulos y centralitas ABS y ESP",
                "description": seo_desc[:240],
                "serviceType": "ABS y ESP",
                "url": ORIGIN + path,
                "provider": {"@type": "AutoRepair", "name": "MENIGAR", "url": ORIGIN + "/"},
                "areaServed": "ES",
            },
        ],
    }
    extra = '<link rel="stylesheet" href="/servicios.css">' + json_ld(schema)
    write_page(path, page("Reparación de módulos ABS y ESP", seo_desc, path, intro + abs_hub_html + closing, PAGE["servicios"], extra, "abs-landing-page", seo_title=seo_title, og_image="/assets/home/abs-modulo-497.webp"))


def write_404_page():
    """Custom 404 page for Plesk/Apache (ErrorDocument 404 /404.html) and Vercel."""
    body = f'''<section class="page-intro page-heading pg-intro"><div class="container">
    <nav class="breadcrumb" aria-label="Ruta de navegación"><a href="/">Inicio</a><span aria-hidden="true">/</span>Página no encontrada</nav>
    <p class="eyebrow">Error 404</p>
    <h1>No encontramos esta página</h1>
    <p class="lead">Es posible que la dirección haya cambiado o que la pieza esté agrupada en otra ficha. Puedes buscar tu modelo o referencia directamente.</p>
    <form class="s-search" action="/servicios/" method="get" role="search">
      <label class="p-visually-hidden" for="notfound-query">Buscar pieza, referencia o modelo</label>
      <svg class="s-search-icon" viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></svg>
      <input type="search" name="q" id="notfound-query" maxlength="180" placeholder="Código, referencia o modelo" autocomplete="off" enterkeyhint="search" required>
      <button class="button button-primary s-search-btn" type="submit"><span>Buscar</span><svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button>
    </form>
    <div class="pg-actions">
      <a class="pg-button-light" href="/servicios/">Ver todas las especialidades <span aria-hidden="true">→</span></a>
      <a class="pg-link-light" href="/reparacion-abs/">Módulos ABS y ESP</a>
      <a class="pg-link-light" href="/solicitud.html?tipo=consulta">Consultar con una foto</a>
    </div>
  </div></section>
  {help_card("¿No encuentras tu pieza?", "Te ayudamos a localizarla", "Envíanos el modelo, el fallo y una foto de la etiqueta y te indicamos si tiene reparación.")}'''
    doc = page("Página no encontrada", "La página solicitada no existe en Menigar. Busca tu pieza por referencia, código de avería o modelo.", "", body, "", '<link rel="stylesheet" href="/paginas.css"><link rel="stylesheet" href="/servicios.css">', "info-page")
    (ROOT / "404.html").write_text(doc, encoding="utf-8")


def build_children_map(catalog):
    """Map each parent ficha path to its direct child/standalone fichas for 100% static HTML crawlability."""
    by_path = {r["localPath"]: r for r in catalog}
    children = {}
    for row in catalog:
        path = row["localPath"]
        parent_path = STANDALONE_PARENTS.get(path)
        if not parent_path:
            parts = path.strip("/").split("/")
            for depth in range(len(parts) - 1, 0, -1):
                candidate = "/" + "/".join(parts[:depth]) + "/"
                if candidate in by_path:
                    parent_path = candidate
                    break
        if parent_path and parent_path != path and parent_path in by_path:
            children.setdefault(parent_path, []).append(row)
    for items in children.values():
        items.sort(key=lambda r: (r.get("brand") or "", r.get("model") or "", r.get("title") or "", r["localPath"]))
    return children


def repair_page(record, records_by_id, records_by_path=None, children_map=None):
    if records_by_path is None:
        records_by_path = {item["localPath"]: item for item in records_by_id.values()}
    uid = record["uid"]
    title = public_text(record.get("title") or record.get("variant") or record.get("model") or record.get("componentName"), uid, 'title')
    description = public_text(record.get("description") or f'Información sobre {title}. Consulta referencias y cuéntanos la avería de tu pieza.', uid, 'description')
    family = record.get("componentName") or "Reparación electrónica"
    comp_key = record.get("componentKey") or ""
    brand = record.get("brand") or ""
    model = record.get("model") or ""
    has_brand = bool(brand and brand.lower() not in GENERIC_VEHICLES)
    has_model = bool(model and model.lower() not in GENERIC_VEHICLES and model.lower() != brand.lower())
    vehicle = " · ".join(dict.fromkeys(v for v in [brand, model] if v and v.lower() not in GENERIC_VEHICLES))
    path = record["localPath"]
    request = "/solicitud.html?pieza=" + quote(uid, safe="") + "&tipo=consulta"
    shipping_request = "/solicitud.html?pieza=" + quote(uid, safe="") + "&intencion=envio"
    # Servicios, then the family and brand pages above the ficha as links; the family is named as text
    # when it has no page of its own (ABS lost /reparacion-abs/).
    ancestors = ancestor_pages(record, records_by_path)
    crumbs = ['<a href="/servicios/">Servicios</a>']
    if not (ancestors and ancestors[0][0].count("/") == 2):
        crumbs.append(f'<span>{e(family)}</span>')
    crumbs += [f'<a href="{e(address)}">{e(label)}</a>' for address, label in ancestors]
    crumb = '<span aria-hidden="true">/</span>'.join(crumbs)
    kicker = f"{family} · {vehicle}" if vehicle else family
    # Guided-funnel shortcuts in the eyebrow (keeps <nav class="breadcrumb"> 100% aligned with WordPress parent URLs).
    kicker_parts = [f'<a href="/servicios/?pieza={quote(comp_key, safe="")}">{e(family)}</a>' if comp_key else e(family)]
    if has_brand:
        brand_href = f'/servicios/?pieza={quote(comp_key, safe="")}&amp;marca={quote(brand, safe="")}' if comp_key else f'/servicios/?marca={quote(brand, safe="")}'
        kicker_parts.append(f'<a href="{brand_href}">{e(brand)}</a>')
    if has_model:
        kicker_parts.append(f'<span>{e(model)}</span>')
    kicker_html = ' <span aria-hidden="true">·</span> '.join(kicker_parts)
    body = page_intro(kicker, title, description, crumb, kicker_html="")
    body += '<section class="section"><div class="container subpage-grid"><div class="prose">'
    # Keep the initial focus on identifying the unit. Budget conditions remain
    # next to the consultation action and in the request review, without an
    # additional warning card before every model selector.
    if record.get("isAggregator") and not record.get('contentExpansion') and not record.get('contentPilot'):
        body += '<div class="notice"><strong>Elige tu modelo o consulta tu pieza.</strong><p>Si no ves tu versión, envíanos una foto de la etiqueta.</p></div>'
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
        body += '<h2>Fallos frecuentes</h2>' + list_html([public_text(value, uid, 'symptom:' + str(i)) for i, value in enumerate(record["symptoms"])])
    if record.get("dtcCodes"):
        body += '<h2>Códigos de avería</h2>' + list_html(record["dtcCodes"], "reference-list")
        raw_details = [item for item in record.get("dtcDetails", []) if item.get("description") and item.get("code") in record["dtcCodes"]]
        desc_counts = {}
        for item in raw_details:
            dkey = norm(item["description"])
            desc_counts[dkey] = desc_counts.get(dkey, 0) + 1
        details = [
            item for item in raw_details
            if desc_counts.get(norm(item["description"]), 0) == 1 and norm(item["description"]) not in seen_texts
        ]
        if details and not record.get("isInstruction"):
            body += '<details class="card"><summary>Ver descripción de los códigos</summary><dl class="detail-list">' + ''.join(f'<dt>{e(item["code"])}</dt><dd>{e(item["description"])}</dd>' for item in details) + '</dl></details>'
    if record.get("referenceGroups"):
        body += pilot_references(record)
    elif record.get("references") and record.get('contentExpansion') != 'source-v1':
        body += f'<details class="card references-panel"><summary>Ver referencias de pieza ({len(record["references"])})</summary>' + list_html(record["references"], "reference-list") + '</details>'
    fresh_instructions = [item for item in (record.get("instructions") or []) if str(item).strip() and norm(item) not in seen_texts]
    for item in fresh_instructions:
        seen_texts.add(norm(item))
    if fresh_instructions or record.get("instructionGroups") or record.get("relatedInstructions"):
        body += '<h2>Antes de enviar</h2>' + list_html(fresh_instructions) + instruction_tables(record.get("instructionGroups"))
        related = []
        for related_uid in record.get("relatedInstructions") or []:
            item = records_by_id.get(related_uid)
            if item:
                related.append(f'<li><a href="{safe_url(item["localPath"])}">{e(item.get("title") or "Instrucciones específicas del servicio")}</a></li>')
        if related:
            body += '<ul class="related-instructions">' + ''.join(related) + '</ul>'
    if record.get("sourceText") and not record.get("contentPilot") and not record.get('contentExpansion'):
        body += '<details class="card source-detail"><summary>Más información técnica</summary><div class="source-excerpt">' + paragraphs([public_text(value, uid, 'additional:' + str(i)) for i, value in enumerate(str(record["sourceText"]).splitlines())]) + '</div></details>'
    if record.get("timing") or record.get("warranty"):
        timing_text = public_text(record["timing"], uid, "timing") if record.get("timing") else ""
        warranty_text = public_text(record["warranty"], uid, "warranty") if record.get("warranty") else ""
        show_timing = bool(timing_text and norm(record.get("timing")) not in seen_texts and norm(timing_text) not in seen_texts)
        show_warranty = bool(warranty_text and norm(record.get("warranty")) not in seen_texts and norm(warranty_text) not in seen_texts)
        if show_timing or show_warranty:
            body += '<h2>Plazo y garantía</h2><dl class="detail-list">'
            if show_timing:
                body += f'<dt>Plazo indicado</dt><dd>{e(timing_text)}</dd>'
            if show_warranty:
                body += f'<dt>Garantía indicada</dt><dd>{e(warranty_text)}</dd>'
            body += '</dl>'
    if children_map:
        missing_children = [
            child for child in children_map.get(path, ())
            if f'href="{child["localPath"]}"' not in body
        ]
        if missing_children:
            links = "".join(
                f'<li><a href="{e(child["localPath"])}">{e(public_text(child.get("title") or child.get("model") or child["localPath"], child["uid"], "title"))}</a></li>'
                for child in missing_children
            )
            body += f'<section class="repair-children" aria-label="Versiones y servicios relacionados"><h2>Más versiones y servicios relacionados</h2><ul>{links}</ul></section>'
    if comp_key and has_brand:
        back_funnel = f'<a href="/servicios/?pieza={quote(comp_key, safe="")}&amp;marca={quote(brand, safe="")}">Otros modelos de {e(brand)}</a>'
    elif comp_key:
        back_funnel = f'<a href="/servicios/?pieza={quote(comp_key, safe="")}">Ver {e(family)}</a>'
    else:
        back_funnel = '<a href="/servicios/">Buscar otra pieza</a>'
    body += (
        f'</div><aside class="card contact-card"><h2>¿Es esta tu pieza?</h2>'
        f'<p>Envía el fallo y una foto de la etiqueta. El presupuesto final se confirma al revisar la unidad.</p>'
        f'<div class="contact-card-actions">'
        f'<a class="button button-primary" href="{e(request)}">Consultar mi pieza <span aria-hidden="true">↗</span></a>'
        f'<a class="button button-secondary" href="{e(shipping_request)}">Preparar envío de esta pieza <span aria-hidden="true">→</span></a>'
        f'</div>'
        f'<ul class="repair-trust-list">'
        f'<li><strong>Garantía limitada de 2 años</strong> · <a href="/garantias/">Ver condiciones</a></li>'
        f'<li>Plazo habitual 24–48 h tras recepción</li>'
        f'<li>Laboratorio en Alcobendas desde 1989 · 4,8 ★ Google</li>'
        f'</ul>'
        f'<div class="contact-card-links">{back_funnel}<a href="/preguntas-frecuentes/#reparacion-en-curso">Reparación en curso</a></div>'
        f'<p class="source-note">Vista de prueba · Consultas reales: <a href="tel:+34916622781">{PHONE}</a>.</p></aside></div></section>'
    )
    breadcrumb_items = [
        {"@type": "ListItem", "position": 1, "name": "Inicio", "item": ORIGIN + "/"},
        {"@type": "ListItem", "position": 2, "name": "Servicios", "item": ORIGIN + "/servicios/"},
    ]
    for address, label in ancestors:
        breadcrumb_items.append({"@type": "ListItem", "position": len(breadcrumb_items) + 1, "name": label, "item": ORIGIN + address})
    breadcrumb_items.append({"@type": "ListItem", "position": len(breadcrumb_items) + 1, "name": title, "item": ORIGIN + path})
    ficha_schema = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "BreadcrumbList", "itemListElement": breadcrumb_items},
            {
                "@type": "Service",
                "name": title,
                "description": description[:240],
                "serviceType": family,
                "url": ORIGIN + path,
                "provider": {"@type": "AutoRepair", "name": "MENIGAR", "url": ORIGIN + "/"},
                "areaServed": "ES",
            },
        ],
    }
    yoast = yoast_meta().get("byUid", {}).get(uid, {})
    seo_title = yoast.get("title")
    meta_desc = yoast.get("description") or description[:240]
    first_photo = next((img.get("src") for img in (record.get("gallery") or []) if str(img.get("src", "")).startswith("/assets/")), DEFAULT_OG_IMAGE)
    detail_head = ''
    if record.get('contentPilot'):
        detail_head += '<link rel="stylesheet" href="/hyundai.css">'
    if record.get('contentExpansion') == 'bmw-v1':
        detail_head += '<link rel="stylesheet" href="/bmw.css">'
    detail_head += '<link rel="stylesheet" href="/reparaciones.css">' + json_ld(ficha_schema)
    return page(title, meta_desc[:300], path, body, PAGE["servicios"], detail_head, "repair-detail-page", seo_title=seo_title, og_image=first_photo)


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
    children_map = build_children_map(catalog)
    for record in catalog:
        write_page(record["localPath"], repair_page(record, lookup, by_path, children_map))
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
    write_abs_landing_page()
    write_warranty_page()
    write_legal_pages()
    write_404_page()
    paths = write_catalogue()
    write_search_engine_files(paths)
