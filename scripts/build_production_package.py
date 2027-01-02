#!/usr/bin/env python3
"""Build a production-ready, SEO-safe Plesk deployment package for https://www.menigar.com/.

Design invariants:
- NEVER modifies the Git working tree or Vercel preview (which deliberately stays noindex).
- Strips noindex/nofollow ONLY from public indexable HTML pages in the output package
  (keeping noindex, nofollow on resumen.html, 404.html and /equipo/).
- Writes a unified Apache/Plesk .htaccess with single-hop HTTPS + www 301, all WordPress 301s
  (with QSA,NE so ?gclid= and ?utm_ are never lost), 11,674 legacy media/PDF routes, trailing-slash
  canonicalization, ErrorDocument 404 /404.html, Gzip/caching and production CSP.
- Preserves legacy Google Search Console verification files (4 google*.html + meta tag),
  the 12 MB ebay/ product-image directory, and external CSP-safe Usercentrics/GTM/GA4 tracking.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from site_paths import GENERAL_PAGES
from build_prueba_formulario import BACKEND_FILES

DEFAULT_OUTPUT = Path('/Users/kaykostar/Documents/MENIGAR/menigar-produccion-plesk')
DEFAULT_LEGACY_HTTPDOCS = Path('/Users/kaykostar/Documents/MENIGAR/respaldo-web-2026-10-14/archivos/httpdocs')

ROOT_FILES = [
    'index.html', 'solicitud.html', 'resumen.html', '404.html',
    'style.css', 'solicitud.css', 'hyundai.css', 'bmw.css', 'reparaciones.css',
    'garantia.css', 'servicios.css', 'paginas.css',
    'app.js', 'solicitud.js', 'resumen.js', 'receipt.js',
    'sitemap.xml', 'favicon.ico', 'apple-touch-icon.png',
]
DATA_FILES = ['catalogo-v2.js', 'preguntas-pieza.js']
PRIVATE_BACKEND_FILES = list(BACKEND_FILES)
GOOGLE_VERIFY_FILES = [
    'google52d4a1a5d3a3ace2.html',
    'google97760edfc7244203.html',
    'googleabf3a69ca27fd300.html',
    'googlefee84f6135a53316.html',
]
GOOGLE_VERIFY_META = '<meta name="google-site-verification" content="rp5msaj1680OQ4l5l6MF_fimcHEwjNWTTKBt3eYQNac">'
USERCENTRICS_CBID = 'cYEeajF-vu8jDj'
GTM_ID = 'GTM-WCXFGGD'
GA4_ID = 'G-J3L8FVNYBC'

NOINDEX_META_RE = re.compile(r'<meta\s+name="robots"\s+content="noindex,\s*nofollow"\s*>\s*', re.I)
LEGAL_NOTICE_RE = re.compile(r'<div class="notice"><strong>Documento en revisión para la nueva web\.</strong>.*?</div>', re.S)
PROTOTYPE_ENVIO_NOTE_RE = re.compile(
    r'<p class="pg-note">Durante esta revisión de la nueva web, la solicitud digital solo sirve para pruebas\.</p>'
)

ANALYTICS_JS = f"""/* MENIGAR · External CSP-safe GTM loader ({GTM_ID} -> GA4 {GA4_ID} + Google Ads AW-11026735801).
 * GA4 ({GA4_ID}) is fired inside GTM Tag 16; do NOT load gtag/js separately or pageviews/conversions double-count.
 * Loaded only in production Plesk builds; never active in local/Vercel review previews. */
(function () {{
  'use strict';
  if (location.hostname !== 'www.menigar.com' && location.hostname !== 'menigar.com') return;
  window.dataLayer = window.dataLayer || [];
  window.dataLayer.push({{ 'gtm.start': Date.now(), event: 'gtm.js' }});
  var first = document.getElementsByTagName('script')[0];
  var s = document.createElement('script');
  s.async = true;
  s.src = 'https://www.googletagmanager.com/gtm.js?id={GTM_ID}';
  first.parentNode.insertBefore(s, first);
}})();
"""


def production_csp(with_tracking: bool) -> str:
    if not with_tracking:
        return (
            "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; "
            "font-src 'self'; connect-src 'self'; object-src 'none'; "
            "frame-src https://www.youtube-nocookie.com https://www.google.com; "
            "frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
        )
    # Allows Usercentrics CMP v2 / Cookiebot CMP (inside GTM) + Google Tag Manager + GA4 + Google Ads conversion pings cleanly.
    script_src = (
        "'self' https://www.googletagmanager.com https://www.google-analytics.com "
        "https://www.googleadservices.com https://googleads.g.doubleclick.net "
        "https://web.cmp.usercentrics.eu https://app.usercentrics.eu https://privacy-proxy.usercentrics.eu "
        "https://consent.cookiebot.com https://consentcdn.cookiebot.com"
    )
    style_src = (
        "'self' 'unsafe-inline' https://web.cmp.usercentrics.eu https://app.usercentrics.eu "
        "https://consent.cookiebot.com https://consentcdn.cookiebot.com"
    )
    img_src = (
        "'self' data: https://www.google-analytics.com https://www.googletagmanager.com "
        "https://www.google.com https://www.google.es https://googleads.g.doubleclick.net "
        "https://www.googleadservices.com https://web.cmp.usercentrics.eu "
        "https://imgsct.cookiebot.com https://consent.cookiebot.com"
    )
    connect_src = (
        "'self' https://www.google-analytics.com https://region1.google-analytics.com "
        "https://analytics.google.com https://www.googletagmanager.com "
        "https://www.googleadservices.com https://googleads.g.doubleclick.net "
        "https://www.google.com https://web.cmp.usercentrics.eu https://app.usercentrics.eu "
        "https://api.usercentrics.eu https://v1.api.service.cmp.usercentrics.eu "
        "https://consent-rt-service.consent.usercentrics.eu https://graphql.usercentrics.eu "
        "https://aggregator.service.usercentrics.eu https://privacy-proxy.usercentrics.eu "
        "https://consent.cookiebot.com https://consentcdn.cookiebot.com"
    )
    frame_src = (
        "https://www.youtube-nocookie.com https://www.google.com "
        "https://www.googletagmanager.com https://bid.g.doubleclick.net https://td.doubleclick.net "
        "https://consentcdn.cookiebot.com"
    )
    return (
        f"default-src 'self'; style-src {style_src}; script-src {script_src}; "
        f"img-src {img_src}; font-src 'self' https://web.cmp.usercentrics.eu; "
        f"connect-src {connect_src}; object-src 'none'; frame-src {frame_src}; "
        f"frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
    )


def transform_html(content: str, relative_path: str, with_tracking: bool, legal_approved: bool, cmp_mode: str = 'usercentrics') -> str:
    is_private_or_error = relative_path in ('resumen.html', '404.html')
    if not is_private_or_error:
        content = NOINDEX_META_RE.sub('', content)
    content = content.replace('Vista de prueba · Consultas reales:', 'Atención directa:')
    content = PROTOTYPE_ENVIO_NOTE_RE.sub('', content)
    if legal_approved:
        content = LEGAL_NOTICE_RE.sub('', content)
    if with_tracking and relative_path != 'resumen.html':
        inject = ''
        if relative_path == 'index.html' and 'google-site-verification' not in content:
            inject += GOOGLE_VERIFY_META + '\n'
        if cmp_mode == 'usercentrics':
            inject += (
                f'<script src="https://web.cmp.usercentrics.eu/modules/autoblocker.js"></script>'
                f'<script id="usercentrics-cmp" src="https://web.cmp.usercentrics.eu/ui/loader.js" '
                f'data-settings-id="{USERCENTRICS_CBID}" async></script>'
            )
        inject += '<script src="/assets/analytics.js" defer></script>'
        content = content.replace('</head>', inject + '\n</head>', 1)
    return content


def build_htaccess(redirects: list[dict], with_tracking: bool) -> str:
    lines = [
        '# MENIGAR · Production .htaccess for Plesk / Apache (https://www.menigar.com/)',
        '# Generated by scripts/build_production_package.py — zero redirect chains, QSA preserved for Google Ads gclid.',
        'Options -Indexes',
        'ErrorDocument 404 /404.html',
        '',
        '<IfModule mod_mime.c>',
        '  AddType font/woff2 .woff2',
        '  AddType image/webp .webp',
        '</IfModule>',
        '',
        '<IfModule mod_rewrite.c>',
        '  RewriteEngine On',
        '  RewriteBase /',
        '',
        '  # Preserve HTTP Authorization header for FastCGI / PHP-FPM (/api & /equipo)',
        '  RewriteRule .* - [E=HTTP_AUTHORIZATION:%{HTTP:Authorization}]',
        '',
        '  # Keep Let\'s Encrypt SSL verification untouched',
        '  RewriteRule ^\\.well-known/ - [L]',
        '',
        '  # Single-hop canonical HTTPS + www.menigar.com (preserves ?gclid= and ?utm_ via QSA)',
        '  RewriteCond %{HTTPS} !=on [OR]',
        '  RewriteCond %{HTTP_HOST} ^menigar\\.com$ [NC]',
        '  RewriteRule ^(.*)$ https://www.menigar.com/$1 [R=301,L,QSA]',
        '',
        '  # Block non-public folders if accidentally exposed',
        '  RewriteRule ^(?:backend|private|var|scripts|tests)(?:/|$) - [R=404,L]',
        '',
        '  # Legacy WordPress 301 redirects (all QSA + NE so fragments and ?gclid= stay intact)',
    ]
    for entry in sorted(redirects, key=lambda r: r['fromPath']):
        src = entry['fromPath'].lstrip('/')
        dst = entry['to']
        if src.endswith('/'):
            pat = '^' + re.escape(src.rstrip('/')) + '/?$'
        else:
            pat = '^' + re.escape(src) + '$'
        lines.append(f'  RewriteRule {pat} {dst} [R=301,L,QSA,NE]')

    lines += [
        '',
        '  # Case-sensitive & accented legacy URLs seen in Google Search Console (Linux/Apache safety)',
        '  RewriteRule ^reparacion-cuadro-instrumentos/vw/PASSAT/?$ /reparacion-cuadro-instrumentos/vw/passat/ [R=301,L,QSA,NE]',
        '  RewriteRule ^reparacion-abs/citroen/c5-2001-2008-ate-MK60/?$ /reparacion-abs/citroen/c5-2001-2008-ate-mk60/ [R=301,L,QSA,NE]',
        '  RewriteRule ^reparacion-pantalla-t\\xC3\\xA1ctil-multimedia/?$ /reparacion-pantalla-tactil-multimedia/ [R=301,L,QSA,NE]',
        '  RewriteRule ^reparacion-pantalla-t\\xC3\\xA1ctil-multimedia/(.+)$ /reparacion-pantalla-tactil-multimedia/$1 [R=301,L,QSA,NE]',
        '  RewriteRule ^reparaci\\xC3\\xB3n-palanca-selectora-cambio-automatico/?$ /reparacion-palanca-selectora-cambio-automatico/ [R=301,L,QSA,NE]',
        '  RewriteRule ^reparacion-palanca-selectora-cambio-autom\\xC3\\xA1tico/?$ /reparacion-palanca-selectora-cambio-automatico/ [R=301,L,QSA,NE]',
        '  RewriteRule ^reparacion-palanca-selectora-cambio-autom\\xC3\\xA1tico/(.+)$ /reparacion-palanca-selectora-cambio-automatico/$1 [R=301,L,QSA,NE]',
        '',
        '  # Legacy WordPress images (wp-content/uploads) and historical PDFs (/docs/) -> 301 via exact map',
        '  RewriteRule ^(?:(?:reparacion-abs/)?wp-content/uploads/|docs/) api/legacy-media.php [L]',
        '',
        '  # Internal PHP entrypoints',
        '  RewriteRule ^api/(?:index|legacy-media)\\.php$ - [L]',
        '  RewriteRule ^(?:api|equipo)(?:/|$) api/index.php [L]',
        '',
        '  # Trailing slash canonicalization for directory pages (preserves ?gclid= via QSA)',
        '  RewriteCond %{REQUEST_FILENAME} -d',
        '  RewriteCond %{REQUEST_URI} !/$',
        '  RewriteRule ^(.*)$ https://www.menigar.com/$1/ [R=301,L,QSA]',
        '</IfModule>',
        '',
        '<IfModule mod_headers.c>',
        '  Header always set X-Content-Type-Options "nosniff"',
        '  Header always set X-Frame-Options "DENY"',
        '  Header always set Referrer-Policy "strict-origin-when-cross-origin"',
        '  Header always set Cross-Origin-Opener-Policy "same-origin-allow-popups"',
        '  Header always set Permissions-Policy "camera=(), microphone=(), geolocation=(), payment=(), usb=()"',
        '  Header always set Strict-Transport-Security "max-age=31536000; includeSubDomains" env=HTTPS',
        f'  Header always set Content-Security-Policy "{production_csp(with_tracking)}"',
        '  <FilesMatch "^(?:solicitud|resumen)\\.html$">',
        '    Header always set Cache-Control "no-store"',
        '    Header always set Referrer-Policy "no-referrer"',
        '  </FilesMatch>',
        '  <FilesMatch "^(?:resumen|404)\\.html$">',
        '    Header always set X-Robots-Tag "noindex, nofollow"',
        '  </FilesMatch>',
        '  <FilesMatch "\\.(?:webp|jpg|jpeg|png|gif|svg|ico|woff2|mp4)$">',
        '    Header set Cache-Control "public, max-age=31536000, immutable"',
        '  </FilesMatch>',
        '  <FilesMatch "\\.(?:css|js)$">',
        '    Header set Cache-Control "public, max-age=604800"',
        '  </FilesMatch>',
        '  # The form and its page change together: with last week\'s script, the new page might not send the request.',
        '  <FilesMatch "^(?:solicitud|receipt|preguntas-pieza)\\.(?:css|js)$">',
        '    Header set Cache-Control "no-cache"',
        '  </FilesMatch>',
        '</IfModule>',
        '',
        '<IfModule mod_deflate.c>',
        '  AddOutputFilterByType DEFLATE text/html text/plain text/xml text/css text/javascript application/javascript application/json image/svg+xml',
        '</IfModule>',
    ]
    return '\n'.join(lines) + '\n'


PLESK_NGINX_DIRECTIVES = """# MENIGAR · Plesk Additional nginx directives (ONLY needed if "Smart static files processing" /
# "Serve static files directly by nginx" is enabled in Plesk -> Apache & nginx Settings).
# Ensures legacy WordPress image/PDF URLs reach Apache/PHP api/legacy-media.php instead of nginx 404.
location ~* ^/(?:(?:reparacion-abs/)?wp-content/uploads/|docs/) {
    try_files $uri @fallback;
}
"""

PRODUCTION_ROBOTS_TXT = """User-agent: *
Allow: /
Disallow: /api/
Disallow: /equipo/
Disallow: /private/
Disallow: /backend/
Disallow: /var/
Disallow: /scripts/
Disallow: /resumen.html

Sitemap: https://www.menigar.com/sitemap.xml
"""

DEPLOYMENT_GUIDE = """# MENIGAR · Guía rápida de corte en Plesk (0 s de caída · rollback en 5 s)

1. **Backup fresco:** haz copia de `httpdocs/` + las bases de datos WordPress fuera del servidor antes de tocar nada.
2. **Subir en paralelo:** sube esta carpeta completa como `menigar-web/` al mismo nivel que `httpdocs/` (NO dentro de `httpdocs/`).
3. **Configuración privada:** copia `menigar-web/private/config.example.php` a `menigar-web/private/config.php`, establece `mode = 'production'`, `baseUrl = 'https://www.menigar.com'`, secreto aleatorio, credenciales de `/equipo/` y destinatario `informacion@menigar.com`.
4. **Verificar permisos y entorno:**
   `php menigar-web/backend/bin/check.php --config menigar-web/private/config.php --public-root menigar-web/public`
5. **Confirmar `ebay/` y `google*.html`:** verifica que dentro de `menigar-web/public/` estén los 4 archivos `google*.html`, la carpeta `ebay/` y `.well-known/`.
6. **Nginx en Plesk:** en *Plesk → Configuración de Apache y nginx*, desactiva *«Procesar archivos estáticos directamente por nginx»* o pega `plesk-nginx-additional-directives.conf` en *Directivas adicionales de nginx*.
7. **Corte atómico:** en *Plesk → Configuración de alojamiento*, cambia la **Raíz de documentos (Document Root)** de `httpdocs` a `menigar-web/public` y pulsa Aplicar.
8. **Verificación inmediata (30 segundos):**
   `python3 scripts/verify_live_migration.py --base-url https://www.menigar.com --production`
9. **Google Search Console + GTM/GA4 (MUY IMPORTANTE el día del corte):**
   - Envía `https://www.menigar.com/sitemap.xml` en Search Console.
   - En **GTM (`GTM-WCXFGGD`)**: importa `GTM-WCXFGGD_v9_migracion.json` (Combinar → Sobrescribir en conflicto) y publica. Esto pausa Cookiebot duplicado (Etiqueta 19), pausa la Etiqueta 11 obsoleta y WhatsApp retirada (Etiqueta 5), corrige `formulario de contacto` (Etiqueta 15) y dispara el evento GA4 `form_submit` solo cuando una solicitud real queda registrada (`menigar_solicitud_enviada`).
   - En **GA4 (`G-J3L8FVNYBC` → Administrar → Flujos de datos → Web → Medición mejorada)**: **DESACTIVA «Interacciones con formularios»** al publicar la nueva web. Así el buscador de piezas no generará falsas conversiones `form_submit` en Google Ads y se mantiene intacto el histórico de 510 conversiones/año de `Formulario`.
   - Verifica en Tag Assistant / Vista previa de GTM que cargan `Usercentrics`, `GTM-WCXFGGD`, `G-J3L8FVNYBC` (1 sola vez) y las conversiones al enviar una solicitud real.
10. **Rollback en 5 segundos:** si detectaras cualquier incidencia grave, cambia el Document Root de vuelta a `httpdocs`. Conserva `httpdocs` sin borrar durante 15–30 días monitorizando Search Console.
"""


def load_extra_redirects(path: Path | None) -> list[dict]:
    if not path:
        return []
    data = json.loads(path.read_text(encoding='utf-8'))
    return [{'fromPath': row['fromPath'], 'to': row['to'], 'status': 301} for row in data]


def build(destination: Path, with_tracking: bool = True, legal_approved: bool = False,
          legacy_httpdocs: Path | None = DEFAULT_LEGACY_HTTPDOCS,
          extra_redirects_path: Path | None = None, make_zip: bool = False,
          cmp_mode: str = 'usercentrics') -> dict:
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(mode=0o755, parents=True, exist_ok=True)
    public = destination / 'public'
    public.mkdir(exist_ok=True)

    catalogue = json.loads((ROOT / 'data/catalogo-v2.json').read_text(encoding='utf-8'))
    page_folders = [p['path'].lstrip('/') for p in GENERAL_PAGES]
    selected = [ROOT / f for f in ROOT_FILES] + [ROOT / 'data' / f for f in DATA_FILES]
    selected += [ROOT / folder / 'index.html' for folder in page_folders]
    selected += [ROOT / row['localPath'].lstrip('/') / 'index.html' for row in catalogue]
    selected += [
        p for p in (ROOT / 'assets').rglob('*')
        if p.is_file() and not p.name.startswith('.')
        and p.suffix.lower() in {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.svg', '.ico', '.pdf', '.css', '.woff2', '.mp4'}
    ]
    if (ROOT / 'assets/equipo.js').is_file():
        selected.append(ROOT / 'assets/equipo.js')
    selected += sorted((ROOT / 'assets/fonts').rglob('LICENSE*.txt'))

    manifest = []
    for source in selected:
        if not source.is_file():
            raise FileNotFoundError(source)
        relative = source.relative_to(ROOT).as_posix()
        target = public / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix.lower() == '.html':
            raw = source.read_text(encoding='utf-8')
            transformed = transform_html(raw, relative, with_tracking, legal_approved, cmp_mode=cmp_mode)
            target.write_text(transformed, encoding='utf-8')
        else:
            shutil.copyfile(source, target)
        manifest.append({'path': relative, 'bytes': target.stat().st_size,
                         'sha256': hashlib.sha256(target.read_bytes()).hexdigest()})

    if with_tracking:
        analytics_target = public / 'assets/analytics.js'
        analytics_target.write_text(ANALYTICS_JS, encoding='utf-8')
        manifest.append({'path': 'assets/analytics.js', 'bytes': analytics_target.stat().st_size,
                         'sha256': hashlib.sha256(analytics_target.read_bytes()).hexdigest()})

    # Production robots.txt announcing sitemap.xml
    robots_target = public / 'robots.txt'
    robots_target.write_text(PRODUCTION_ROBOTS_TXT, encoding='utf-8')
    manifest.append({'path': 'robots.txt', 'bytes': robots_target.stat().st_size,
                     'sha256': hashlib.sha256(robots_target.read_bytes()).hexdigest()})

    # Copy backend files outside public/ + public API controllers
    backend_files = []
    for relative in PRIVATE_BACKEND_FILES:
        src = ROOT / 'backend' / relative
        dst = destination / 'backend' / relative
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        backend_files.append(dst)
    media_map_dst = destination / 'backend/legacy-media-routes.json'
    shutil.copyfile(ROOT / 'data/legacy-media-routes.json', media_map_dst)
    backend_files.append(media_map_dst)
    config_tpl = destination / 'private/config.example.php'
    config_tpl.parent.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / 'backend/config.example.php', config_tpl)
    backend_files.append(config_tpl)

    api_index = public / 'api/index.php'
    api_index.parent.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / 'api/index.php', api_index)
    api_media = public / 'api/legacy-media.php'
    # In production, legacy-media 301s must NOT send X-Robots-Tag: noindex.
    media_php = (ROOT / 'api/legacy-media.php').read_text(encoding='utf-8').replace("header('X-Robots-Tag: noindex');\n", '')
    api_media.write_text(media_php, encoding='utf-8')

    # Unified production .htaccess
    redirects = [r for r in json.loads((ROOT / 'data/redirects.json').read_text(encoding='utf-8')) if r['status'] == 301]
    extra = load_extra_redirects(extra_redirects_path)
    seen_from = {r['fromPath'] for r in redirects}
    for row in extra:
        if row['fromPath'] not in seen_from:
            redirects.append(row)
            seen_from.add(row['fromPath'])
    htaccess = public / '.htaccess'
    htaccess.write_text(build_htaccess(redirects, with_tracking), encoding='utf-8')

    # Preserve legacy Google Search Console verification files & ebay/ product images
    preserved_google = []
    preserved_ebay_count = 0
    warnings = []
    if legacy_httpdocs and legacy_httpdocs.is_dir():
        for gfile in GOOGLE_VERIFY_FILES:
            src = legacy_httpdocs / gfile
            if src.is_file():
                dst = public / gfile
                shutil.copyfile(src, dst)
                preserved_google.append(gfile)
                manifest.append({'path': gfile, 'bytes': dst.stat().st_size,
                                 'sha256': hashlib.sha256(dst.read_bytes()).hexdigest()})
        ebay_src = legacy_httpdocs / 'ebay'
        if ebay_src.is_dir():
            ebay_dst = public / 'ebay'
            shutil.copytree(ebay_src, ebay_dst)
            for item in sorted(ebay_dst.rglob('*')):
                if item.is_file():
                    preserved_ebay_count += 1
                    rel = item.relative_to(public).as_posix()
                    manifest.append({'path': rel, 'bytes': item.stat().st_size,
                                     'sha256': hashlib.sha256(item.read_bytes()).hexdigest()})
    else:
        warnings.append('Legacy httpdocs backup not found: copy the 4 google*.html files and ebay/ folder manually into public/.')

    for ctrl in (api_index, api_media, htaccess):
        rel = ctrl.relative_to(public).as_posix()
        manifest.append({'path': rel, 'bytes': ctrl.stat().st_size,
                         'sha256': hashlib.sha256(ctrl.read_bytes()).hexdigest()})

    (destination / 'plesk-nginx-additional-directives.conf').write_text(PLESK_NGINX_DIRECTIVES, encoding='utf-8')
    (destination / 'DESPLIEGUE-PLESK.md').write_text(DEPLOYMENT_GUIDE, encoding='utf-8')

    summary = {
        'mode': 'production-plesk',
        'origin': 'https://www.menigar.com',
        'withTracking': with_tracking,
        'cmpMode': cmp_mode if with_tracking else 'none',
        'legalApproved': legal_approved,
        'trackingIds': {'gtm': GTM_ID, 'ga4ViaGtm': GA4_ID, 'usercentrics': USERCENTRICS_CBID if cmp_mode == 'usercentrics' else None} if with_tracking else {},
        'publicFileCount': len(manifest),
        'publicBytes': sum(x['bytes'] for x in manifest),
        'activeRedirectCount': len(redirects),
        'legacyMediaRouteCount': len(json.loads(media_map_dst.read_text(encoding='utf-8'))),
        'preservedGoogleVerifyFiles': preserved_google,
        'preservedEbayFiles': preserved_ebay_count,
        'warnings': warnings,
        'files': manifest,
    }
    (destination / 'manifest.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    if make_zip:
        archive = destination.with_suffix('.zip')
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for item in sorted(destination.rglob('*')):
                if item.is_file():
                    zf.write(item, item.relative_to(destination))
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        archive.with_suffix('.zip.sha256').write_text(f'{digest}  {archive.name}\n', encoding='utf-8')
        summary['archive'] = str(archive)
        summary['archiveBytes'] = archive.stat().st_size

    print(json.dumps({k: v for k, v in summary.items() if k != 'files'}, ensure_ascii=False, indent=2))
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Generate production Plesk deployment package for www.menigar.com.')
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument('--no-tracking', action='store_true', help='Omit CMP and GTM scripts')
    parser.add_argument('--cmp', choices=('usercentrics', 'gtm-cookiebot', 'none'), default='usercentrics',
                        help='CMP mode: usercentrics in <head> (default), gtm-cookiebot (handled by GTM Tag 19), or none')
    parser.add_argument('--legal-approved', action='store_true', help='Strip "Documento en revisión" banners from legal pages')
    parser.add_argument('--legacy-httpdocs', type=Path, default=DEFAULT_LEGACY_HTTPDOCS)
    parser.add_argument('--extra-redirects', type=Path, default=None)
    parser.add_argument('--zip', action='store_true', help='Also create a verified .zip + .sha256 archive')
    args = parser.parse_args()
    build(args.output, with_tracking=not args.no_tracking, legal_approved=args.legal_approved,
          legacy_httpdocs=args.legacy_httpdocs, extra_redirects_path=args.extra_redirects,
          make_zip=args.zip, cmp_mode=args.cmp)
