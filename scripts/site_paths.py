"""Public addresses of the new website: those of www.menigar.com (URL parity, 2 Nov 2026).

The migration must keep the search ranking built over ten years, so a page keeps the address of the
WordPress page it replaces. Every ficha answers at its WordPress address: its localPath is the path of
its url. Each general page answers at the address of its WordPress counterpart; the menu labels do not
change. scripts/build_redirects.py writes the old addresses that do change, each with its reason.
"""
from __future__ import annotations

import re

# A ficha address is its WordPress path: a service folder (/reparacion-abs/, /reparacion-displays/,
# /fallo-display-fis-mfa-grupo-vag/...) and up to three folders below it. The local servers, the PHP
# routers and the Vercel build serve this shape, the general pages below and the root files.
FICHA_PATH = re.compile(r'/(?:reparacion|fallo|programacion|sustitucion)-[a-z0-9_-]+/(?:[a-z0-9_-]+/){0,3}')

# «path» is the public address, «wordpress» the WordPress page it keeps (None for a new page) and
# «prototype» the address the prototype used until 2 Nov 2026, which vercel.json redirects.
GENERAL_PAGES = [
    {'key': 'servicios', 'path': '/servicios/', 'wordpress': '/servicios/', 'prototype': '/servicios.html',
     'decision': 'Equivalente 1:1 de la página de servicios de WordPress.'},
    {'key': 'reparacion-abs', 'path': '/reparacion-abs/', 'wordpress': '/reparacion-abs/', 'prototype': None,
     'decision': 'Portada histórica del WordPress de ABS, conservada como página estática indexable 1:1 para proteger su posicionamiento y enlazado interno.'},
    {'key': 'como-funciona', 'path': '/envios/', 'wordpress': '/envios/', 'prototype': '/como-funciona.html',
     'decision': 'Cómo funciona nació de «Envíos» (cómo preparar y enviar la pieza) y conserva su dirección.'},
    {'key': 'garantia', 'path': '/garantias/', 'wordpress': '/garantias/', 'prototype': '/garantia.html',
     'decision': 'Equivalente 1:1: las mismas condiciones de garantía.'},
    {'key': 'ayuda', 'path': '/preguntas-frecuentes/', 'wordpress': '/preguntas-frecuentes/', 'prototype': '/ayuda.html',
     'decision': 'Ayuda une las preguntas frecuentes y el contacto. Conserva /preguntas-frecuentes/, indexable y en el '
                 'mapa del sitio de WordPress; /contacto/, bloqueada en su robots.txt, redirige a su apartado de contacto.'},
    {'key': 'sobre-nosotros', 'path': '/sobre-nosotros/', 'wordpress': None, 'prototype': '/sobre-nosotros.html',
     'decision': 'Página nueva, sin equivalente en WordPress: dirección nueva, con barra final como las demás.'},
    {'key': 'privacidad', 'path': '/politica-de-privacidad/', 'wordpress': '/politica-de-privacidad/', 'prototype': '/privacidad.html',
     'decision': 'Equivalente 1:1 de la política de privacidad.'},
    {'key': 'cookies', 'path': '/politica-de-cookies/', 'wordpress': '/politica-de-cookies/', 'prototype': '/cookies.html',
     'decision': 'Equivalente 1:1 de la política de cookies.'},
    {'key': 'condiciones', 'path': '/avisos-legales/', 'wordpress': '/avisos-legales/', 'prototype': '/condiciones.html',
     'decision': 'Equivalente 1:1 del aviso legal.'},
]
PAGE = {page['key']: page['path'] for page in GENERAL_PAGES}
# Names the prototype had used before, already redirected since 28 Oct 2026.
OLDER_PROTOTYPE_PAGES = {'/envios.html': PAGE['como-funciona'], '/taller.html': PAGE['sobre-nosotros']}

CONTACT = PAGE['ayuda'] + '#contacto'
ABS_RESULTS = PAGE['reparacion-abs']
EMPTY_PAGE = 'Página publicada sin contenido: lleva a la ficha de su marca, la página superior en WordPress.'

# Menigar does not service motorcycles of any kind; historical moto pages are excluded from the
# catalogue and consolidated via 301 into their parent specialty landing page.
MOTO_BRANDS = frozenset({
    'Aprilia', 'BMW Motorrad', 'Benelli', 'Ducati', 'Harley-Davidson',
    'Honda Moto', 'KTM', 'Kawasaki', 'Kymco', 'Moto Guzzi', 'Piaggio',
    'Suzuki Moto', 'Triumph', 'Vespa', 'Yamaha',
})


def discontinued_moto_target(path):
    """301 destination for historical motorcycle URLs so domain/backlink equity is preserved cleanly."""
    if path.startswith('/reparacion-cuadro-instrumentos/'):
        return '/reparacion-cuadro-instrumentos/'
    if path.startswith('/reparacion-displays/'):
        return '/reparacion-displays/'
    return ABS_RESULTS

# WordPress pages that are neither a ficha nor one of the general pages: (destination, kind, reason).
# The six copies merged into a ficha come from MERGED_COPIES in build_catalog.py, and the old addresses
# that WordPress itself redirects, from data/legacy-link-resolution.json.
WORDPRESS_PAGES = {
    '/home/': ('/', 'duplicate-home', 'Copia de la portada publicada como página aparte, con su propia dirección.'),
    '/contacto/': ('/solicitud.html', 'merged-page', 'Contacto histórico (14.921 clics/año de Google Ads); redirige directo al formulario de consulta.'),
    '/top-repair/': (PAGE['servicios'], 'no-equivalent', 'Lista de reparaciones frecuentes sin página propia en la nueva web; '
                     'Servicios presenta las destacadas. Pendiente de confirmar con el dueño.'),
    '/ofertas-de-empleo/': (PAGE['sobre-nosotros'], 'no-equivalent', 'Ofertas de empleo antiguas (noindex en WordPress) sin '
                            'página en la nueva web; Sobre nosotros presenta la empresa. Pendiente de confirmar con el dueño.'),
    '/reparacion-abs/home-abs-coches/': (ABS_RESULTS, 'no-equivalent', 'Portada de ABS para coches; consolida en la portada estática de ABS.'),
    '/reparacion-abs/home-abs-motos/': (ABS_RESULTS, 'discontinued-moto', 'Servicio de motocicletas retirado: Menigar no trabaja con motos; consolida en la portada estática de ABS.'),
    '/reparacion-abs/404-2/': (ABS_RESULTS, 'no-equivalent', 'Página de error de la web de ABS, publicada como indexable y en su mapa del sitio.'),
    '/reparacion-abs/contacto/': ('/solicitud.html', 'merged-page', 'Contacto de la web de ABS (490 clics de pago + 105 orgánicos); redirige directo al formulario de consulta.'),
    '/reparacion-abs/politica-de-privacidad/': (PAGE['privacidad'], 'merged-page', 'Copia de la política de privacidad en la web de ABS; la nueva web tiene una sola.'),
    '/reparacion-abs/politica-de-cookies/': (PAGE['cookies'], 'merged-page', 'Copia de la política de cookies en la web de ABS; la nueva web tiene una sola.'),
    '/reparacion-abs/avisos-legales/': (PAGE['condiciones'], 'merged-page', 'Copia del aviso legal en la web de ABS; la nueva web tiene uno solo.'),
    '/reparacion-abs/land-rover/freelander-1997-2006-ate-mk25/': ('/reparacion-abs/land-rover/', 'empty-page', EMPTY_PAGE),
}
# WordPress pages that disappear without a redirect.
WORDPRESS_DROPPED = {
    '/error-404/': 'Página de error de WordPress: noindex y bloqueada en su robots.txt, nunca estuvo en Google.',
}
# The 15 individual FAQ entries published under /hrf_faq/<slug>/ on legacy WordPress.
WORDPRESS_HRF_FAQS = (
    'coste-no-se-detecta-ningun-fallo-la-pieza-enviada',
    'cuando-precio-la-reparacion-no-merece-la-pena-mas-caro-la-pieza-nueva-intercambio-actuan',
    'debo-empaquetar-la-pieza-envio',
    'he-recibido-la-pieza-reparada-necesario-algun-ajuste-del-componente-la-hora-volver-instalarlo-vehiculo',
    'la-pieza-me-ha-devuelta-indicando-no-tenia-ningun-error-aun-errores-hago',
    'no-estoy-seguro-una-pieza-fallo-no-puedo-enviarla-solo-probarla',
    'permiten-envio-piezas-defectuosas-la-reparacion-equipo-ya-haya-reparado-previamente',
    'puede-la-pieza-enviada-no-tenga-reparacion',
    'puedo-enviarles-una-pieza-reparacion',
    'puedo-pedirles-piezas-recambio',
    'reparan-piezas-hayan-reparadas-previamente-sitio',
    'se-puede-enviar-una-pieza-defectuosa-desde-pais-no-sea-espana-portugal',
    'servicios-talleres-profesionales-tambien-particulares',
    'temo-la-pieza-he-mandado-sufra-algun-dano-sufrira-algun-riesgo-la-reparacion',
    'una-pieza-no-encuentro-pagina-web-la-reparan-puedo-enviarsela',
)
# Historical / legacy URLs detected in Google Search Console (12-month Performance & Indexation exports)
# that no longer exist as WordPress pages today but still receive clicks or impressions.
GSC_LEGACY_REDIRECTS = {
    '/reparacion-abs/peugeot/207-2004-2009-2/': ('/reparacion-abs/peugeot/207-2004-2009/', 'gsc-legacy',
        'Variante histórica en Google Search Console (8 clics / 837 impresiones); consolida en la ficha de Peugeot 207.'),
    '/reparacion-abs/citroen/c4-cactus/': ('/reparacion-abs/citroen/', 'gsc-legacy',
        'URL histórica de C4 Cactus en Search Console (7 clics); dirige a ABS Citroën con sus variantes MK100 y Bosch 9.'),
    '/reparacion-instrumentacion/mercedes/vito/': ('/reparacion-cuadro-instrumentos/mercedes/vito/', 'gsc-legacy',
        'Variante de ruta histórica en Search Console; consolida en el cuadro de instrumentos de Mercedes Vito.'),
    '/fallo-display-cuentakilometros/': ('/reparacion-displays/', 'gsc-legacy',
        'URL histórica detectada en Search Console; consolida en la categoría de reparación de displays.'),
    '/reparacion-bsi-': ('/reparacion-bsi/', 'gsc-legacy',
        'URL truncada detectada en Search Console (20 impresiones); consolida en /reparacion-bsi/.'),
    '/cuadro-instrumentos/': ('/reparacion-cuadro-instrumentos/', 'gsc-legacy',
        'Ruta abreviada detectada en Search Console; consolida en /reparacion-cuadro-instrumentos/.'),
    '/reparacion-abs/ford/fiesta-2014-2017/': ('/reparacion-abs/ford/fiesta-2014-2017-ate-mk100/', 'gsc-legacy',
        'URL corta detectada en Search Console; consolida en la ficha ATE MK100 de Ford Fiesta 2014-2017.'),
    '/reparacion-error-fallo-5df5-abs-bmw-ate-mk60-mk61/': ('/reparacion-error-fallo-5df5-abs-bmw-ate-mk60-y-mk61/', 'gsc-legacy',
        'Variante de slug detectada en Search Console; consolida en la ficha del error 5DF5 BMW ATE MK60 y MK61.'),
    '/reparacion-instrumentos/mercedes/clase-a/': ('/reparacion-cuadro-instrumentos/mercedes/clase-a/', 'gsc-legacy',
        'Variante de ruta detectada en Search Console; consolida en el cuadro de Mercedes Clase A.'),
    '/reparacion-palanca-selectora-cambio-automatico/reparacion-palanca-selectora-jeep/palanca-selectora-jeep-grand-cherokee/': (
        '/reparacion-palanca-selectora-cambio-automatico/reparacion-palanca-selectora-cambio-jeep/palanca-selectora-jeep-grand-cherokee/',
        'gsc-legacy', 'Variante de ruta detectada en Search Console; consolida en palanca selectora Jeep Grand Cherokee.'),
    '/reparacion-palanca-selectora-cambio-automatico/reparacion-palanca-selectora-mercedes/mercedes-clase-a-1997/': (
        '/reparacion-palanca-selectora-cambio-automatico/reparacion-palanca-selectora-cambio-mercedes/mercedes-clase-a-1997/',
        'gsc-legacy', 'Variante de ruta detectada en Search Console; consolida en palanca selectora Mercedes Clase A 1997.'),
    '/reparacion-palanca-selectora-cambio/reparacion-palanca-selectora-cambio-mercedes/': (
        '/reparacion-palanca-selectora-cambio-automatico/reparacion-palanca-selectora-cambio-mercedes/',
        'gsc-legacy', 'Variante de ruta detectada en Search Console; consolida en palancas selectoras Mercedes.'),
    '/reparacion-pantalla-multimedia-coche/': ('/reparacion-pantalla-tactil-multimedia/', 'gsc-legacy',
        'Variante de ruta detectada en Search Console; consolida en reparación de pantalla táctil multimedia.'),
    '/reparacion-pantalla-multimedia-coche/dacia-multimedia/': ('/reparacion-pantalla-tactil-multimedia/dacia-multimedia/', 'gsc-legacy',
        'Variante de ruta detectada en Search Console; consolida en Dacia Multimedia.'),
    '/reparacion-pantalla-multimedia/suzuki-multimedia/': ('/reparacion-pantalla-tactil-multimedia/suzuki-multimedia/', 'gsc-legacy',
        'Ruta antigua de pantalla multimedia detectada en Search Console; consolida en Suzuki Multimedia.'),
    '/reparacion-pantalla-multimedia/ds-navegador/': ('/reparacion-pantalla-tactil-multimedia/ds-navegador/', 'gsc-legacy',
        'Ruta antigua de pantalla multimedia detectada en Search Console; consolida en DS Navegador.'),
    '/reparacion-tactil-multimedia/audi-navegador-mmi/': ('/reparacion-pantalla-tactil-multimedia/audi-navegador-mmi/', 'gsc-legacy',
        'Variante de ruta detectada en Search Console; consolida en Audi Navegador MMI.'),
    '/reparacion-tactil-multimedia/kia-connect/': ('/reparacion-pantalla-tactil-multimedia/kia-connect/', 'gsc-legacy',
        'Variante de ruta detectada en Search Console; consolida en Kia Connect.'),
    '/reparacion-abs/ford/transit-tourneo-courier/': ('/reparacion-abs/ford/transit-courier-2014-2022-ate-mk100/', 'gsc-legacy',
        'Variante de ruta detectada en Search Console; consolida en Ford Transit Courier ATE MK100.'),
    '/reparacion-abs/renault/kangoo-1997-2018/': ('/reparacion-abs/renault/', 'gsc-legacy',
        'Ruta histórica de Kangoo en Search Console; consolida en ABS Renault con todas las generaciones de Kangoo.'),
}

# The other addresses listed in the sitemaps and custom post types of the two WordPress installations.
WORDPRESS_SITEMAP = 'Mapa del sitio XML de WordPress; el nuevo /sitemap.xml reúne todas las páginas de las dos webs.'
WORDPRESS_OTHER = {
    '/reparacion-abs/sitemap.html': (ABS_RESULTS, 'old-sitemap', 'Mapa del sitio en HTML de la web de ABS.'),
    **{path: ('/sitemap.xml', 'old-sitemap', WORDPRESS_SITEMAP) for path in (
        '/sitemap_index.xml', '/sitemap-posttype-page.xml', '/sitemap-author.xml', '/reparacion-abs/sitemap.xml',
        '/reparacion-abs/page-sitemap.xml', '/reparacion-abs/sitemap-misc.xml')},
    **{f'/hrf_faq/{slug}/': (PAGE['ayuda'], 'old-faq',
       'Entrada individual de preguntas frecuentes (hrf_faq) en WordPress; integrada en /preguntas-frecuentes/.')
       for slug in WORDPRESS_HRF_FAQS},
    **GSC_LEGACY_REDIRECTS,
}


def prototype_path(record):
    """The address the prototype gave a ficha until 2 Nov 2026."""
    return f"/reparaciones/{record['uid']}-{record['slug']}/"
