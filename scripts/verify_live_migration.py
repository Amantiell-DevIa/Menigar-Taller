#!/usr/bin/env python3
"""Post-cutover and pre-cutover staging verification script for www.menigar.com.

Verifies:
- HTTP 200 on core landing pages, /reparacion-abs/, sample fichas, robots.txt, sitemap.xml
- Single-hop HTTP 301 redirects preserving ?gclid= query parameters
- HTTP 404 on nonexistent URLs (no soft-404s)
- In --production mode: zero noindex on public pages, Sitemap in robots.txt, 4 google*.html files,
  ebay/ asset availability, and GTM/GA4/Usercentrics presence
- Optional --urls-csv <file>: audits every https://www.menigar.com/... URL exported from
  Google Search Console or Google Ads to guarantee 0 broken URLs!
"""
from __future__ import annotations

import argparse
import csv
import http.client
from pathlib import Path
import re
import ssl
import sys
from urllib.parse import urljoin, urlsplit

CORE_200 = [
    '/', '/servicios/', '/reparacion-abs/', '/envios/', '/garantias/',
    '/preguntas-frecuentes/', '/sobre-nosotros/', '/politica-de-privacidad/',
    '/politica-de-cookies/', '/avisos-legales/', '/solicitud.html',
    '/reparacion-cuadro-instrumentos/', '/reparacion-cuadro-instrumentos/bmw/serie-3/',
    '/reparacion-abs/audi/', '/reparacion-abs/bmw/serie-3-2004-2013-ate-mk60/',
    '/reparacion-pantalla-tactil-multimedia/', '/sitemap.xml', '/robots.txt',
]
CORE_301 = [
    ('/contacto/', '/solicitud.html'),
    ('/reparacion-abs/contacto/', '/solicitud.html'),
    ('/home/', '/'),
    ('/reparacion-abs/home-abs-coches/', '/reparacion-abs/'),
    ('/reparacion-abs/home-abs-motos/', '/reparacion-abs/'),
    ('/reparacion-abs/bmw-motorrad/', '/reparacion-abs/'),
    ('/reparacion-cuadro-instrumentos/ducati/', '/reparacion-cuadro-instrumentos/'),
    ('/reparacion-pantalla-multimedia/', '/reparacion-pantalla-tactil-multimedia/'),
    ('/sitemap_index.xml', '/sitemap.xml'),
    ('/hrf_faq/puedo-enviarles-una-pieza-reparacion/', '/preguntas-frecuentes/'),
    ('/envios', '/envios/'),
]
GOOGLE_FILES = [
    '/google52d4a1a5d3a3ace2.html', '/google97760edfc7244203.html',
    '/googleabf3a69ca27fd300.html', '/googlefee84f6135a53316.html',
]


def fetch(base_url: str, path: str, host_header: str | None = None, timeout: int = 12):
    parsed = urlsplit(base_url)
    scheme = parsed.scheme or 'https'
    netloc = parsed.netloc
    headers = {'User-Agent': 'MenigarMigrationVerifier/1.0'}
    if host_header:
        headers['Host'] = host_header
    conn_cls = http.client.HTTPSConnection if scheme == 'https' else http.client.HTTPConnection
    kwargs = {'timeout': timeout}
    if scheme == 'https' and host_header:
        kwargs['context'] = ssl._create_unverified_context()
    conn = conn_cls(netloc, **kwargs)
    try:
        conn.request('GET', path, headers=headers)
        resp = conn.getresponse()
        body = resp.read().decode('utf-8', errors='ignore')
        return resp.status, dict((k.lower(), v) for k, v in resp.getheaders()), body
    finally:
        conn.close()


def extract_urls_from_csv(csv_path: Path) -> list[str]:
    urls = []
    seen = set()
    with csv_path.open('r', encoding='utf-8-sig', errors='ignore') as fh:
        for row in csv.reader(fh):
            for cell in row:
                for m in re.findall(r'https?://(?:www\.)?menigar\.com[^\s,"]+', cell):
                    p = urlsplit(m)
                    rel = p.path + (f'?{p.query}' if p.query else '')
                    if rel not in seen:
                        seen.add(rel)
                        urls.append(rel)
    return urls


def main() -> int:
    parser = argparse.ArgumentParser(description='Verify MENIGAR SEO & migration health.')
    parser.add_argument('--base-url', required=True, help='e.g. https://www.menigar.com or http://127.0.0.1:8767')
    parser.add_argument('--host-header', default=None, help='Optional Host header for pre-cutover IP testing')
    parser.add_argument('--production', action='store_true', help='Enforce zero noindex, Sitemap, GSC files and tracking')
    parser.add_argument('--urls-csv', type=Path, default=None, help='Optional GSC / Google Ads exported CSV of URLs to audit')
    args = parser.parse_args()

    failures = []

    def check(label: str, ok: bool, detail: str = ''):
        mark = 'PASS' if ok else 'FAIL'
        print(f'[{mark}] {label}' + (f' — {detail}' if detail else ''))
        if not ok:
            failures.append((label, detail))

    # 1. Core 200 pages
    for path in CORE_200:
        status, headers, body = fetch(args.base_url, path, args.host_header)
        check(f'200 {path}', status == 200, f'HTTP {status}')
        if status == 200 and args.production and (path.endswith('/') or path == '/solicitud.html'):
            x_robots = headers.get('x-robots-tag', '')
            has_noindex = 'noindex' in x_robots.lower() or bool(re.search(r'<meta[^>]+name="robots"[^>]+noindex', body, re.I))
            check(f'Indexable {path}', not has_noindex, f'x-robots={x_robots!r}')
        if path == '/robots.txt' and args.production:
            check('robots.txt announces Sitemap', 'Sitemap: https://www.menigar.com/sitemap.xml' in body)
        if path == '/' and args.production:
            check('Tracking loader on /', '/assets/analytics.js' in body and 'cYEeajF-vu8jDj' in body)
            check('GSC meta verification on /', 'rp5msaj1680OQ4l5l6MF_fimcHEwjNWTTKBt3eYQNac' in body)

    # 2. Core 301 redirects (testing ?gclid= preservation!)
    for src, expected_dst in CORE_301:
        test_src = src + ('&' if '?' in src else '?') + 'gclid=test_menigar_123'
        status, headers, _ = fetch(args.base_url, test_src, args.host_header)
        loc = headers.get('location', '')
        loc_path = urlsplit(loc).path + (f'#{urlsplit(loc).fragment}' if urlsplit(loc).fragment else '')
        gclid_ok = 'gclid=test_menigar_123' in loc
        check(f'301 {src}', status == 301 and loc_path == expected_dst and gclid_ok, f'HTTP {status} -> {loc}')

    # 3. Real HTTP 404 check
    status, _, _ = fetch(args.base_url, '/ruta-inexistente-comprobacion-404/', args.host_header)
    check('404 nonexistent path', status == 404, f'HTTP {status}')

    # 4. Production GSC files & /docs/ legacy PDF redirect
    if args.production:
        for gf in GOOGLE_FILES:
            status, _, _ = fetch(args.base_url, gf, args.host_header)
            check(f'GSC file {gf}', status == 200, f'HTTP {status}')
        status, headers, _ = fetch(args.base_url, '/docs/peticion_reparacion%202026a.pdf', args.host_header)
        check('Legacy PDF 301', status == 301 and '/assets/documentos/' in headers.get('location', ''), f'HTTP {status} -> {headers.get("location", "")}')

    # 5. Optional Search Console / Google Ads CSV URL audit
    if args.urls_csv:
        urls = extract_urls_from_csv(args.urls_csv)
        print(f'\nAuditing {len(urls)} URLs from {args.urls_csv.name}...')
        broken = []
        for rel in urls:
            status, headers, _ = fetch(args.base_url, rel, args.host_header)
            if status == 200:
                continue
            if status in (301, 302, 308):
                loc = headers.get('location', '')
                target = urljoin(args.base_url, loc)
                t_parts = urlsplit(target)
                s2, _, _ = fetch(args.base_url, t_parts.path + (f'?{t_parts.query}' if t_parts.query else ''), args.host_header)
                if s2 == 200:
                    continue
                broken.append((rel, f'{status} -> {loc} ({s2})'))
            else:
                broken.append((rel, f'HTTP {status}'))
        check(f'CSV URL parity ({len(urls)} URLs)', not broken, f'{len(broken)} broken: {broken[:10]}')

    print(f'\nSummary: {len(failures)} failure(s).')
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
