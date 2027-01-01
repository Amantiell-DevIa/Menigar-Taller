"""Services page: specialties, featured services and the selector options (26 Oct 2026).

The services page (/servicios/, in servicios/index.html) opens with what MENIGAR repairs instead of
the whole catalogue in 92 pages. The blocks that depend on the catalogue are written here, between
markers in that page, so every count, brand and title always matches data/catalogo-v2.json and the
public titles of data/catalogo-v2.js. The rest of the page is edited by hand.

The featured services are a choice of the company: change FEATURED (and their photos) and run
    python3 scripts/build_servicios.py
"""
from collections import Counter
from html import escape
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / 'servicios' / 'index.html'

# The six main specialties, with a representative photograph of the kind of piece (not of a vehicle
# match). «contain» keeps a product shot or a cut-out whole; «cover» fills the frame with a scene.
SPECIALTIES = [
    ('cuadro', '/assets/media/46/46a3bcf3b664035c-cuadros-analogicos-cuadros.webp', 'contain',
     'Cuadro de instrumentos abierto, con su placa electrónica a la vista', 'Turismos, furgonetas, motos y camiones.'),
    ('abs', '/assets/home/abs-modulo-497.webp', 'contain',
     'Módulo ABS con su grupo hidráulico, su motor y su centralita', 'Módulos hidráulicos y electrónicos.'),
    ('multimedia', '/assets/home/pantalla-medianav-recorte-652.webp', 'contain',
     'Pantalla multimedia encendida, con el menú de radio, teléfono y GPS', 'Táctiles, navegadores y radios.'),
    ('display', '/assets/bmw/aa76d38fccf4-display_bmw_serie1.jpg', 'cover',
     'Display encendido de un cuadro de instrumentos BMW Serie 1', 'Píxeles, iluminación y odómetro.'),
    ('cambio', '/assets/media/b6/b636239748b5504e-dsg-dq250-blanco.webp', 'contain',
     'Mecatrónica de un cambio automático DSG', 'Mecatrónicas y centralitas de cambio.'),
    ('palanca', '/assets/media/ec/ec35762447a5cb0b-palanca-selectora-jeep-grand-cherokee.webp', 'contain',
     'Palanca selectora de un cambio automático', 'Selectoras de cambio automático.'),
]
# General services, each with a photograph from its own ficha (or MENIGAR's own photo of that kind of piece).
FEATURED = [
    ('main-171', '/assets/media/ba/ba983ebdbaaa984e-cuadro-digital-cuadros.webp', 'cover', 'Cuadro de instrumentos digital encendido'),
    ('main-13323', '/assets/media/eb/eb432f107376d95f-abs-ate-mk100-fondo.webp', 'contain', 'Tres módulos ABS ATE MK100'),
    ('main-8674', '/assets/media/85/850c1ff9de5d9fa5-int-pantalla-vw-golf-7.webp', 'cover', 'Pantalla multimedia táctil encendida en el salpicadero'),
    ('main-2834', '/assets/media/82/82d107ce2326c43f-display-seat-leon2.webp', 'cover', 'Display del cuadro de un Seat León con la información del viaje'),
    ('main-2646', '/assets/media/dc/dc5bc1f79683851a-boxer-odo.webp', 'cover', 'Cuentakilómetros con el fallo 399999 km'),
    ('main-8394', '/assets/media/02/028870dc622186ee-reparacion-cuadro-rayado.webp', 'cover', 'Pantalla TFT de un cuadro de instrumentos con arañazos'),
]

# Specialty hub metadata: focused intro copy, AI process videos (from Cómo funciona), and curated
# recurring services shown before the visual brand selector (avoiding full-catalogue dumps).
HUB_BRAND_LIMIT = 16
MOTO_BRANDS = {
    'Aprilia', 'BMW Motorrad', 'Benelli', 'Ducati', 'Harley-Davidson',
    'Honda Moto', 'KTM', 'Kawasaki', 'Kymco', 'Moto Guzzi', 'Piaggio',
    'Suzuki Moto', 'Triumph', 'Vespa', 'Yamaha',
}
POPULAR_MOTO_BRANDS = [
    'BMW Motorrad', 'Yamaha', 'Piaggio', 'Suzuki Moto', 'Vespa', 'Ducati',
    'Honda Moto', 'Kawasaki', 'KTM', 'Aprilia', 'Triumph', 'Harley-Davidson',
    'Kymco', 'Benelli', 'Moto Guzzi',
]
POPULAR_BRANDS = [
    'Volkswagen', 'Audi', 'Seat', 'BMW', 'Mercedes-Benz', 'Renault', 'Peugeot', 'Citroën',
    'Ford', 'Opel', 'Fiat', 'Hyundai', 'Kia', 'Toyota', 'Nissan', 'Škoda',
    'Volvo', 'Mazda', 'Honda', 'Dacia', 'Mini', 'Alfa Romeo', 'Land Rover', 'Jeep',
    'Porsche', 'Suzuki', 'BMW Motorrad', 'Iveco', 'Mitsubishi', 'Chevrolet',
]
HUB_INTRO = {
    'cuadro': (
        'Turismos, furgonetas, motos y camiones. Elige tu marca o busca por referencia o avería.',
        'Referencia, código o modelo',
    ),
    'abs': (
        'Módulos hidráulicos y centralitas ABS/ESP. Elige tu marca o busca por código de avería.',
        'Código (01130) o modelo',
    ),
    'multimedia': (
        'Pantallas táctiles, navegadores y equipos de radio. Elige tu marca o busca tu avería.',
        'Referencia, fallo o modelo',
    ),
    'display': (
        'Píxeles muertos, falta de iluminación y fallos de odómetro. Elige tu marca o busca tu modelo.',
        'Referencia, 399999 o modelo',
    ),
    'cambio': (
        'Mecatrónicas DSG, Multitronic, 7G-Tronic y centralitas de cambio. Elige tu marca o referencia.',
        'Referencia, DSG o modelo',
    ),
    'palanca': (
        'Palancas selectoras electrónicas de cambio automático. Elige tu marca o busca tu modelo.',
        'Referencia o modelo',
    ),
}
HUB_VIDEOS = {
    'cuadro': {
        'src': '/assets/video/proceso-cuadros-instrumentos.mp4',
        'poster': '/assets/video/proceso-cuadros-instrumentos.webp',
        'width': 854,
        'height': 480,
        'duration': '0:37',
        'heading': 'Qué pasa cuando tu cuadro llega a MENIGAR',
        'body': 'Recepción, diagnosis en banco, reparación electrónica y envío de vuelta con garantía.',
        'embed_title': 'Vídeo: el recorrido de un cuadro de instrumentos',
        'sr_label': 'Reproducir el vídeo: el recorrido de un cuadro de instrumentos, 37 segundos',
    },
    'abs': {
        'src': '/assets/video/proceso-abs.mp4',
        'poster': '/assets/video/proceso-abs.webp',
        'width': 1280,
        'height': 720,
        'duration': '0:49',
        'heading': 'Qué pasa cuando tu módulo ABS llega a MENIGAR',
        'body': 'Recepción, comprobación hidráulica y electrónica en banco, reparación y envío de vuelta.',
        'embed_title': 'Vídeo: el recorrido de un módulo ABS',
        'sr_label': 'Reproducir el vídeo: el recorrido de un módulo ABS, 49 segundos',
    },
}
HUB_RECURRING = {
    'cuadro': [
        ('main-2646', '/assets/media/dc/dc5bc1f79683851a-boxer-odo.webp', 'cover', 'Cuentakilómetros con el fallo 399999 km'),
        ('main-8394', '/assets/media/02/028870dc622186ee-reparacion-cuadro-rayado.webp', 'cover', 'Pantalla TFT de un cuadro de instrumentos con arañazos'),
        ('main-2840', '/assets/media/1b/1bf71738d16c618f-audi-a6-4g.webp', 'cover', 'Cuadro de instrumentos Grupo VAG con fallo de iluminación'),
        ('main-3842', '/assets/media/9b/9b6e5dca73af05d0-img-2939.webp', 'cover', 'Esferas de cuadro de instrumentos en millas y kilómetros por hora'),
    ],
    'abs': [
        ('main-13323', '/assets/media/eb/eb432f107376d95f-abs-ate-mk100-fondo.webp', 'contain', 'Módulos ABS ATE MK100 del Grupo VAG'),
        ('abs-1616', '/assets/media/35/3567bcb6d7d24e3e-abs-vw-golf-vi.webp', 'contain', 'Módulo ABS ATE Grupo VAG con código de error 01130'),
        ('main-2832', '/assets/media/4c/4c5a3ae7c158bfc0-absbmwserie1-mk60.webp', 'contain', 'Módulo ABS BMW ATE MK60 con error 5DF5'),
        ('main-13299', '/assets/media/3d/3d4d4448d3f361ba-abs-citroen-c3-mk70.webp', 'contain', 'Módulo ABS Citroën ATE MK70 con fallo C1380'),
    ],
    'multimedia': [
        ('main-13688', '/assets/media/92/9258601eaa9c3c06-fallo-pantalla-multimedia-jeep.webp', 'cover', 'Pantalla táctil multimedia con burbujas internas'),
        ('main-12564', '/assets/media/d7/d7822df5200d8973-pantalla-multimedia-nmw-punto-negro.webp', 'cover', 'Pantalla multimedia con manchas o puntos negros'),
        ('main-8674', '/assets/media/85/850c1ff9de5d9fa5-int-pantalla-vw-golf-7.webp', 'cover', 'Pantalla multimedia táctil encendida en el salpicadero'),
        ('main-8695', '/assets/media/c7/c7b924581dd5141e-pantalla-multimedia-audi-mmi.webp', 'cover', 'Pantalla táctil de navegador MMI Audi'),
    ],
    'display': [
        ('main-2834', '/assets/media/82/82d107ce2326c43f-display-seat-leon2.webp', 'cover', 'Display FIS MFA de un cuadro del Grupo VAG'),
        ('main-2677', '/assets/media/dd/dda03b8ac0dda4ae-error-km-399999.webp', 'cover', 'Display de odómetro bloqueado en 399999 km'),
        ('main-3653', '/assets/media/00/0056650510b4cbde-888888-opel-antara.webp', 'cover', 'Display de cuentakilómetros mostrando 888888'),
        ('main-2819', '/assets/media/7e/7ed0bbef69555df6-display-bmw-e34-serie-5.webp', 'cover', 'Display del cuentakilómetros de BMW Serie 5 E34 y E39'),
    ],
    'cambio': [
        ('main-2495', '/assets/media/b6/b636239748b5504e-dsg-dq250-blanco.webp', 'contain', 'Mecatrónica de cambio automático DSG Volkswagen'),
        ('main-3153', '/assets/media/4f/4f9033c8f7da7a9d-multitronic-vl300-2.webp', 'contain', 'Unidad de control Multitronic VL300 de Audi'),
        ('main-2581', '/assets/media/2c/2c8658647109f27b-reparacion-mercedes-7g-tronic-m.webp', 'contain', 'Placa electrónica de cambio automático Mercedes 7G-Tronic'),
        ('main-2497', '/assets/media/a6/a6b5e5e8a7f52f90-reparacion-cambio-easytronic-m.webp', 'contain', 'Módulo de cambio automático Easytronic de Opel'),
    ],
    'palanca': [
        ('main-7981', '/assets/media/a6/a65c637db0a36afe-mercedes-clase-a-97-04.webp', 'cover', 'Palanca selectora de cambio automático Mercedes Clase A'),
        ('main-7997', '/assets/media/60/601105a35ce7b163-palanca-mercedes.webp', 'contain', 'Palanca selectora de cambio automático Mercedes Clase B'),
        ('main-11063', '/assets/media/ec/ec35762447a5cb0b-palanca-selectora-jeep-grand-cherokee.webp', 'contain', 'Palanca selectora de cambio automático Jeep Grand Cherokee'),
    ],
}
GENERIC_BRAND = re.compile(r'^(otras?|otros?|varios?|multimarca|general|todas? las marcas|sin marca)$', re.I)


def norm_search(value):
    ascii_text = unicodedata.normalize('NFKD', value).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', ascii_text).strip()


def brand_slug(brand):
    return norm_search(brand).replace(' ', '-')


def brand_sort_key(value):
    return (norm_search(value), value)


def brand_logo(brand):
    path = f'/assets/logos/{brand_slug(brand)}.webp'
    if not (ROOT / path.lstrip('/')).is_file():
        raise SystemExit(f'Falta el logotipo de {brand} en {path}. Ejecuta python3 scripts/build_brand_logos.py')
    return path


def catalogue():
    records = json.loads((ROOT / 'data/catalogo-v2.json').read_text())
    browser = (ROOT / 'data/catalogo-v2.js').read_text()
    families = json.loads(browser.split('window.MENIGAR_FAMILIES = ', 1)[1].split(';\nwindow.MENIGAR_CATALOG', 1)[0])
    public = {item['uid']: item.get('publicTitle') or item['title']
              for item in json.loads(browser.split('window.MENIGAR_CATALOG = ', 1)[1].rstrip().rstrip(';'))}
    return records, families, public


def number(value):
    return f'{value:,}'.replace(',', '.')


def plural(value, one, many):
    return f'{number(value)} {one if value == 1 else many}'


VARIANTS = (280, 480, 640)


def variants(src, folder='servicios', sizes=VARIANTS):
    """Light copies of the photograph in assets/<folder>/, so each screen downloads only the size it shows.
    Returns (url, width, height) for each copy, the largest last."""
    from PIL import Image
    source = ROOT / src.lstrip('/')
    if not source.is_file():
        raise SystemExit(f'Falta la imagen {src}')
    original = Image.open(source)
    original = original.convert('RGBA' if original.mode in ('RGBA', 'LA', 'P') else 'RGB')
    target = ROOT / 'assets' / folder
    target.mkdir(exist_ok=True)
    widths = sorted({min(width, original.width) for width in sizes})
    candidates = []
    for width in widths:
        height = round(original.height * width / original.width)
        path = target / f'{source.stem}-{width}.webp'
        if not path.exists() or path.stat().st_mtime < source.stat().st_mtime:
            original.resize((width, height), Image.LANCZOS).save(path, 'WEBP', quality=80, alpha_quality=90, method=6)
        candidates.append((f'/assets/{folder}/{path.name}', width, height))
    return candidates


def image(src, fit, alt, sizes, prefix='s'):
    candidates = variants(src)
    largest = candidates[-1]
    srcset = ', '.join(f'{url} {width}w' for url, width, _ in candidates)
    return (f'<img class="{prefix}-fit-{fit}" src="{largest[0]}" srcset="{srcset}" sizes="{sizes}" alt="{escape(alt)}" '
            f'width="{largest[1]}" height="{largest[2]}" loading="lazy" decoding="async">')


def ordered_brands_for_hub(services, key):
    """Order brands for a specialty hub: the top 16 most common brands in Spain that exist in this
    specialty first, followed by the rest in alphabetical order. For ABS, car brands come first
    (43) and motorcycle brands follow (15) in their own popularity order."""
    counts = Counter(
        r['brand'] for r in services
        if r['componentKey'] == key and r.get('brand') and not GENERIC_BRAND.match(r['brand'])
    )
    available = set(counts)
    if key == 'abs':
        car_available = available - MOTO_BRANDS
        moto_available = available & MOTO_BRANDS
        popular_cars = [b for b in POPULAR_BRANDS if b in car_available][:HUB_BRAND_LIMIT]
        if len(popular_cars) < HUB_BRAND_LIMIT:
            remaining_cars = sorted(car_available - set(popular_cars), key=lambda b: (-counts[b], brand_sort_key(b)))
            popular_cars.extend(remaining_cars[:HUB_BRAND_LIMIT - len(popular_cars)])
        rest_cars = sorted(car_available - set(popular_cars), key=brand_sort_key)
        ordered_motos = [b for b in POPULAR_MOTO_BRANDS if b in moto_available]
        ordered_motos.extend(sorted(moto_available - set(ordered_motos), key=brand_sort_key))
        return popular_cars + rest_cars + ordered_motos
    popular = [b for b in POPULAR_BRANDS if b in available][:HUB_BRAND_LIMIT]
    if len(popular) < HUB_BRAND_LIMIT:
        remaining_by_count = sorted(available - set(popular), key=lambda b: (-counts[b], brand_sort_key(b)))
        popular.extend(remaining_by_count[:HUB_BRAND_LIMIT - len(popular)])
    rest = sorted(available - set(popular), key=brand_sort_key)
    return popular + rest


def prose_name(name):
    """Lowercase a specialty name for mid-sentence prose while preserving acronyms like ABS/ESP."""
    return ' '.join(word if word.isupper() else word.lower() for word in name.split())


def brand_marquee_html(items, key, segment='', direct_brand_links=False, abs_brand_paths=None, carousel_general=False):
    """Build a continuous official-logo carousel track (with an aria-hidden duplicate for seamless looping).

    SEO & Accessibility: all primary links live in the first <ul class="s-brands-grid"> using
    class="s-brand-card" so static HTML crawlers reach every brand page cleanly; the visual loop
    clone uses s-brand-card-clone + tabindex="-1" + aria-hidden="true".
    """
    abs_brand_paths = abs_brand_paths or {}
    primary_lis = []
    clone_lis = []
    for brand in items:
        if carousel_general:
            href = f'/servicios/?{urlencode({"marca": brand})}#resultados'
            attrs = f' data-carousel-brand="{escape(brand)}"'
        elif direct_brand_links:
            href = abs_brand_paths.get(brand) or f'/servicios/?{urlencode({"pieza": key, "marca": brand})}#resultados'
            attrs = ''
        else:
            href = f'/servicios/?{urlencode({"pieza": key, "marca": brand})}#resultados'
            attrs = f' data-hub-brand="{escape(brand)}" data-hub-component="{key}"'
        logo = brand_logo(brand)
        seg_attr = f' data-brand-vehicle="{segment}"' if segment else ''
        primary_lis.append(
            f'<li data-brand-item{seg_attr} data-brand-search="{escape(norm_search(brand))}">'
            f'<a class="s-brand-card" href="{escape(href)}"{attrs}>'
            f'<span class="s-brand-logo"><img src="{escape(logo)}" alt="" width="64" height="64" loading="lazy" decoding="async"></span>'
            f'<span class="s-brand-name">{escape(brand)}</span>'
            f'</a></li>'
        )
        clone_lis.append(
            f'<li aria-hidden="true">'
            f'<a class="s-brand-card s-brand-card--clone" href="{escape(href)}"{attrs} tabindex="-1">'
            f'<span class="s-brand-logo"><img src="{escape(logo)}" alt="" width="64" height="64" loading="lazy" decoding="async"></span>'
            f'<span class="s-brand-name">{escape(brand)}</span>'
            f'</a></li>'
        )

    is_static = len(items) < 6
    speed_cls = ' s-brand-marquee--static' if is_static else (' s-brand-marquee--fast' if len(items) <= 18 else (' s-brand-marquee--slow' if len(items) >= 35 else ''))
    seg_data = f' data-hub-marquee="{segment}"' if segment else ''
    hidden_attr = ' hidden' if segment == 'moto' else ''
    ul_id = f' id="hub-brands-{key}"' if (not segment or segment == 'coche') and not carousel_general else ''
    clone_html = '' if is_static else f'<ul class="s-brands-grid s-brands-grid--clone" aria-hidden="true">{"".join(clone_lis)}</ul>'
    return (
        f'<div class="s-brand-marquee{speed_cls}"{seg_data}{hidden_attr}>'
        f'<div class="s-brand-marquee-inner">'
        f'<ul class="s-brands-grid"{ul_id}>{"".join(primary_lis)}</ul>'
        f'{clone_html}'
        f'</div></div>'
    )


def build_hub(key, name, services, by_uid, public, direct_brand_links=False):
    lead, placeholder = HUB_INTRO[key]
    fam_brands = ordered_brands_for_hub(services, key)
    meta = plural(len(fam_brands), 'marca', 'marcas')
    abs_brand_paths = {
        r['brand']: r['localPath']
        for r in services
        if r['componentKey'] == 'abs' and r.get('brand') and r['localPath'].startswith('/reparacion-abs/') and r['localPath'].count('/') == 3
    } if (direct_brand_links and key == 'abs') else {}

    has_segments = key == 'abs'
    car_brands = [b for b in fam_brands if b not in MOTO_BRANDS] if has_segments else fam_brands
    moto_brands = [b for b in fam_brands if b in MOTO_BRANDS] if has_segments else []

    def brand_select_options(brand_list, seg=''):
        seg_attr = f' data-brand-vehicle="{seg}"' if seg else ''
        opts = []
        for b in sorted(brand_list, key=brand_sort_key):
            val = (abs_brand_paths.get(b) or b) if direct_brand_links else b
            opts.append(f'<option value="{escape(val)}"{seg_attr}>{escape(b)}</option>')
        return ''.join(opts)

    if has_segments and moto_brands:
        select_options = brand_select_options(car_brands, 'coche') + brand_select_options(moto_brands, 'moto')
        marquee_html = (
            brand_marquee_html(car_brands, key, segment='coche', direct_brand_links=direct_brand_links, abs_brand_paths=abs_brand_paths)
            + brand_marquee_html(moto_brands, key, segment='moto', direct_brand_links=direct_brand_links, abs_brand_paths=abs_brand_paths)
        )
        tabs_html = (
            f'<div class="s-vehicle-tabs" role="tablist" aria-label="Tipo de vehículo en {escape(name)}">'
            f'<button type="button" class="s-vehicle-tab is-active" role="tab" aria-selected="true" '
            f'aria-controls="hub-brands-{key}" data-hub-segment="coche">'
            f'Coches <span class="s-vehicle-tab-count">({len(car_brands)})</span></button>'
            f'<button type="button" class="s-vehicle-tab" role="tab" aria-selected="false" '
            f'aria-controls="hub-brands-{key}" data-hub-segment="moto">'
            f'Motos <span class="s-vehicle-tab-count">({len(moto_brands)})</span></button>'
            f'</div>'
        )
    else:
        select_options = brand_select_options(fam_brands)
        marquee_html = brand_marquee_html(fam_brands, key, direct_brand_links=direct_brand_links, abs_brand_paths=abs_brand_paths)
        tabs_html = ''

    direct_attr = ' data-hub-direct="1"' if direct_brand_links else ''
    select_html = (
        f'<div class="s-hub-select-wrap">'
        f'<label for="hub-select-{key}">Elige tu marca en el desplegable</label>'
        f'<select id="hub-select-{key}" class="s-hub-select" data-hub-brand-select="{key}"{direct_attr}>'
        f'<option value="">Selecciona tu marca ({len(car_brands if has_segments else fam_brands)})…</option>'
        f'{select_options}'
        f'</select></div>'
    )

    brands_heading = 'Selecciona tu marca de vehículo' if has_segments else 'Selecciona tu marca de coche'
    abs_page_note = ' <a class="text-link" href="/reparacion-abs/">Ver página dedicada de ABS →</a>' if (key == 'abs' and not direct_brand_links) else ''
    hint_html = '<p class="s-marquee-hint">Pasa el ratón para pausar el carrusel y haz clic en tu marca.</p>' if len(fam_brands) >= 6 else ''
    brands_html = (
        f'<div class="s-hub-band s-hub-band--brands" id="hub-marcas-{key}"><div class="container">'
        f'<div class="s-brands-head">'
        f'<div class="s-head"><p class="eyebrow">Paso 1 · Tu marca</p>'
        f'<h2>{brands_heading}</h2>'
        f'<p>Usa el desplegable o elige tu marca en el carrusel para ver solo tus modelos de {escape(prose_name(name))}.{abs_page_note}</p></div>'
        f'<div class="s-hub-controls">{tabs_html}{select_html}</div></div>'
        f'{marquee_html}{hint_html}'
        f'</div></div>'
    )

    video_html = ''
    if key in HUB_VIDEOS:
        v = HUB_VIDEOS[key]
        play_svg = '<svg viewBox="0 0 24 24" focusable="false"><path d="M8.5 5.8v12.4L18.6 12Z"/></svg>'
        video_html = (
            f'<div class="s-hub-band s-hub-band--video"><div class="container">'
            f'<div class="s-hub-video">'
            f'<div class="s-hub-video-copy">'
            f'<p class="eyebrow">En el laboratorio</p>'
            f'<h2>{escape(v["heading"])}</h2>'
            f'<p>{escape(v["body"])}</p>'
            f'<div class="s-hub-video-foot">'
            f'<a class="s-hub-jump" href="#hub-marcas-{key}">Elegir mi marca arriba <span aria-hidden="true">↑</span></a>'
            f'<p class="s-hub-ai-note">Vídeo realizado con inteligencia artificial. Refleja el proceso real de MENIGAR.</p>'
            f'</div></div>'
            f'<div class="s-hub-video-frame" data-embed="video" data-embed-src="{escape(v["src"])}" data-embed-title="{escape(v["embed_title"])}">'
            f'<img src="{escape(v["poster"])}" width="{v["width"]}" height="{v["height"]}" alt="" loading="lazy" decoding="async">'
            f'<a class="s-hub-video-play" href="{escape(v["src"])}" target="_blank" rel="noopener noreferrer" data-embed-load>'
            f'<span class="s-hub-play" aria-hidden="true">{play_svg}</span>'
            f'<span class="p-visually-hidden">{escape(v["sr_label"])}</span></a>'
            f'<span class="s-hub-video-time" aria-hidden="true">{escape(v["duration"])}</span>'
            f'</div></div></div></div>'
        )

    recurring_cards = []
    for uid, src, fit, alt in HUB_RECURRING[key]:
        record = by_uid[uid]
        recurring_cards.append(
            f'<li><a class="s-hub-card" href="{escape(record["localPath"])}">'
            f'<span class="s-hub-card-media">{image(src, fit, alt, "(max-width: 600px) 76vw, (max-width: 1100px) 46vw, 280px")}</span>'
            f'<span class="s-hub-card-body">'
            f'<span class="s-hub-card-title">{escape(public[uid])}</span>'
            f'<span class="s-hub-card-go">Ver servicio <span aria-hidden="true">→</span></span>'
            f'</span></a></li>'
        )
    recurring_cols = ' s-hub-recurring--tres' if len(recurring_cards) == 3 else ''
    recurring_html = (
        f'<div class="s-hub-band"><div class="container">'
        f'<div class="s-head"><p class="eyebrow">Averías frecuentes</p>'
        f'<h2>Servicios recurrentes en {escape(prose_name(name))}</h2></div>'
        f'<ul class="s-hub-recurring{recurring_cols}">{"".join(recurring_cards)}</ul>'
        f'</div></div>'
    )

    hidden_attr = '' if direct_brand_links else ' hidden'
    return (
        f'<section class="s-hub" id="hub-{key}" data-hub="{key}" '
        f'data-hub-title="{escape(name)}" data-hub-meta="{escape(meta)}" '
        f'data-hub-lead="{escape(lead)}" data-hub-placeholder="{escape(placeholder)}"{hidden_attr}>'
        f'{brands_html}{video_html}{recurring_html}</section>'
    )


def build_services_carousel(services):
    """Top continuous official-logo carousel shown under the Marca/Modelo/Pieza dropdowns on /servicios/."""
    available = {r['brand'] for r in services if r.get('brand') and not GENERIC_BRAND.match(r['brand'])}
    ordered = [b for b in POPULAR_BRANDS if b in available]
    rest = sorted(available - set(ordered), key=brand_sort_key)
    all_ordered = ordered + rest
    return (
        '<p class="s-services-carousel-label">Marcas con las que trabajamos · haz clic para filtrar</p>'
        + brand_marquee_html(all_ordered, 'servicios', carousel_general=True)
    )


def build():
    records, families, public = catalogue()
    names = {family['key']: family['name'] for family in families}
    services = [record for record in records if not record.get('isInstruction')]
    counts = Counter(record['componentKey'] for record in services)
    by_uid = {record['uid']: record for record in services}

    tiles = []
    hubs = []
    for key, src, fit, alt, text in SPECIALTIES:
        fam_brand_count = len({r['brand'] for r in services if r['componentKey'] == key and r.get('brand') and not GENERIC_BRAND.match(r['brand'])})
        tiles.append(f'''<li><a class="s-family" href="/servicios/?pieza={key}#resultados" data-catalog-link><span class="s-family-media">{image(src, fit, alt, "(max-width: 600px) 120px, (max-width: 1100px) 46vw, 380px")}</span>
<span class="s-family-body"><span class="s-family-name">{escape(names[key])}</span><span class="s-family-text">{escape(text)}</span>
<span class="s-family-meta">{plural(fam_brand_count, "marca", "marcas")}</span></span><span class="s-family-go" aria-hidden="true">→</span></a></li>''')
        hubs.append(build_hub(key, names[key], services, by_uid, public))

    minor = [family for family in families if family['key'] not in {key for key, *_ in SPECIALTIES} and counts[family['key']]]
    minor_parts = []
    for family in minor:
        fam_records = [r for r in services if r['componentKey'] == family['key']]
        if len(fam_records) == 1:
            minor_parts.append(f'<li><a href="{escape(fam_records[0]["localPath"])}">{escape(family["name"])}</a></li>')
        else:
            minor_parts.append(f'<li><a href="/servicios/?pieza={family["key"]}#resultados" data-catalog-link>{escape(family["name"])}</a></li>')
    minor_html = ''.join(minor_parts)
    specialties = (f'<ul class="s-families">{"".join(tiles)}</ul>\n'
                   f'<div class="s-minor"><p>También reparamos</p><ul>{minor_html}</ul></div>')

    cards = []
    for uid, src, fit, alt in FEATURED:
        record = by_uid[uid]
        cards.append(f'''<li><a class="s-featured-card" href="{escape(record["localPath"])}"><span class="s-featured-media">{image(src, fit, alt, "(max-width: 600px) 78vw, (max-width: 1100px) 46vw, 380px")}</span>
<span class="s-featured-body"><span class="s-featured-family">{escape(names[record["componentKey"]])}</span><span class="s-featured-title">{escape(public[uid])}</span><span class="s-featured-go">Ver servicio <span aria-hidden="true">→</span></span></span></a></li>''')
    featured = f'<ul class="s-featured">{"".join(cards)}</ul>'

    # The selectors work before the catalogue arrives: app.js replaces these options with its own.
    brands = sorted({record['brand'] for record in services if record['brand'] and not GENERIC_BRAND.match(record['brand'])},
                    key=brand_sort_key)
    brand_options = ''.join(f'<option value="{escape(brand)}">{escape(brand)}</option>' for brand in brands)
    family_options = ''.join(f'<option value="{family["key"]}">{escape(family["name"])}</option>' for family in families if counts[family['key']])
    total = len(services)
    return {'especialidades': specialties, 'hubs': '\n'.join(hubs), 'destacados': featured,
            'carrusel-marcas': build_services_carousel(services),
            'opciones-marca': brand_options, 'opciones-pieza': family_options,
            'total': f'<strong>{number(total)}</strong> fichas de reparación'}


def build_home():
    """The homepage's specialty cards (28 Oct 2026): the same six specialties, names and photographs as the
    services page, each opening it on that specialty."""
    _, families, _ = catalogue()
    names = {family['key']: family['name'] for family in families}
    arrow = '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M5 12h14M13 6l6 6-6 6"/></svg>'
    cards = ''.join(f'<li><a class="h-cat" href="/servicios/?pieza={key}#resultados"><span class="h-cat-media">'
                    f'{image(src, fit, alt, "(max-width: 600px) 44vw, (max-width: 1100px) 30vw, 180px", "h")}</span>'
                    f'<span class="h-cat-name">{escape(names[key])}</span><span class="h-cat-go" aria-hidden="true">{arrow}</span></a></li>'
                    for key, src, fit, alt, _ in SPECIALTIES)
    return {'portada-especialidades': f'<ul class="h-cat-grid">{cards}</ul>'}


def fill(path, blocks):
    page = path.read_text()
    for name, html in blocks.items():
        pattern = re.compile(rf'(<!-- generado:{name} -->).*?(<!-- /generado:{name} -->)', re.S)
        if not pattern.search(page):
            raise SystemExit(f'Falta el marcador generado:{name} en {path.name}')
        page = pattern.sub(lambda match: match.group(1) + html + match.group(2), page)
    path.write_text(page)


def write():
    fill(PAGE, build())
    fill(ROOT / 'index.html', build_home())
    print('servicios/index.html e index.html actualizados')

if __name__ == '__main__':
    write()
