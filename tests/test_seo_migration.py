"""SEO migration readiness tests: 100% static HTML reachability, /reparacion-abs/ parity,
Yoast metadata, Open Graph, 404.html, legacy docs/FAQs redirects, and Plesk production packager."""
from collections import deque
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from site_paths import GENERAL_PAGES, WORDPRESS_HRF_FAQS
import build_production_package


class SeoMigrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads((ROOT / 'data/catalogo-v2.json').read_text(encoding='utf-8'))
        cls.all_fichas = {row['localPath'] for row in cls.rows}
        cls.general_paths = {'/'} | {p['path'] for p in GENERAL_PAGES}

    def test_100_percent_static_html_reachability_from_homepage(self):
        """Every single one of the 1,563 fichas must be reachable from / via static HTML <a href>."""
        def file_for(path):
            return ROOT / 'index.html' if path == '/' else ROOT / path.lstrip('/') / 'index.html'

        visited = {'/'}
        queue = deque(['/'])
        while queue:
            cur = queue.popleft()
            target = file_for(cur)
            if not target.is_file():
                continue
            text = target.read_text(encoding='utf-8', errors='ignore')
            for href in re.findall(r'href="(/[^"#?]+)"', text):
                if href not in visited and (href in self.general_paths or href in self.all_fichas):
                    visited.add(href)
                    queue.append(href)
        unreachable = sorted(self.all_fichas - visited)
        self.assertEqual(unreachable, [], f'{len(unreachable)} fichas desconectadas de / en HTML estático')

    def test_reparacion_abs_static_landing_page_and_all_43_car_brands(self):
        abs_page = (ROOT / 'reparacion-abs/index.html').read_text(encoding='utf-8')
        self.assertIn('<link rel="canonical" href="https://www.menigar.com/reparacion-abs/">', abs_page)
        self.assertIn('data-hub="abs"', abs_page)
        self.assertNotIn('data-hub-segment="moto"', abs_page)
        self.assertNotRegex(abs_page, r'(?i)\b(motos?|motorrad|ducati|yamaha|vespa|harley|kawasaki)\b')
        self.assertIn('data-embed="video"', abs_page)
        self.assertIn('"@type": "Service"', abs_page)
        self.assertIn('property="og:title"', abs_page)
        brand_links = re.findall(r'<a class="s-brand-card" href="(/reparacion-abs/[a-z0-9_-]+/)"', abs_page)
        self.assertEqual(len(brand_links), 43)
        for link in brand_links:
            self.assertTrue((ROOT / link.lstrip('/') / 'index.html').is_file(), link)

    def test_yoast_metadata_open_graph_and_custom_404(self):
        yoast = json.loads((ROOT / 'data/yoast-seo-meta.json').read_text(encoding='utf-8'))
        self.assertGreaterEqual(yoast['counts']['titles'], 1560)
        self.assertEqual(yoast['counts']['descriptions'], len(self.rows))
        self.assertNotRegex(json.dumps(yoast, ensure_ascii=False), r'(?i)\b(motos?|motorrad|ducati)\b')
        sample = (ROOT / 'reparacion-bsi/index.html').read_text(encoding='utf-8')
        self.assertIn('Peugeot, Citroen, Renault', sample)
        self.assertIn('property="og:title"', sample)
        self.assertIn('property="og:image"', sample)
        page_404 = (ROOT / '404.html').read_text(encoding='utf-8')
        self.assertIn('noindex, nofollow', page_404)
        self.assertIn('action="/servicios/"', page_404)
        self.assertNotRegex(page_404, r'\sstyle="')

    def test_legacy_sitemap_hrf_faqs_and_all_6_docs_pdfs_redirect(self):
        redirects = {r['fromPath']: r['to'] for r in json.loads((ROOT / 'data/redirects.json').read_text(encoding='utf-8'))}
        self.assertEqual(redirects['/contacto/'], '/solicitud.html')
        self.assertEqual(redirects['/reparacion-abs/contacto/'], '/solicitud.html')
        self.assertEqual(redirects['/sitemap_index.xml'], '/sitemap.xml')
        self.assertEqual(redirects['/reparacion-abs/home-abs-coches/'], '/reparacion-abs/')
        self.assertEqual(redirects['/reparacion-abs/home-abs-motos/'], '/reparacion-abs/')
        self.assertEqual(redirects['/reparacion-abs/bmw-motorrad/'], '/reparacion-abs/')
        self.assertEqual(redirects['/reparacion-abs/bmw-motorrad/r1200gs/'], '/reparacion-abs/')
        self.assertEqual(redirects['/reparacion-abs/yamaha-moto/xj6-2009-2016/'], '/reparacion-abs/')
        self.assertEqual(redirects['/reparacion-abs/suzuki-motocicletas/'], '/reparacion-abs/')
        self.assertEqual(redirects['/reparacion-cuadro-instrumentos/ducati/'], '/reparacion-cuadro-instrumentos/')
        self.assertEqual(redirects['/reparacion-displays/reparacion-display-ducati/'], '/reparacion-displays/')
        self.assertEqual(redirects['/reparacion-abs/peugeot/207-2004-2009-2/'], '/reparacion-abs/peugeot/207-2004-2009/')
        self.assertEqual(redirects['/reparacion-abs/citroen/c4-cactus/'], '/reparacion-abs/citroen/')
        for slug in WORDPRESS_HRF_FAQS:
            self.assertEqual(redirects[f'/hrf_faq/{slug}/'], '/preguntas-frecuentes/')
        media = json.loads((ROOT / 'data/legacy-media-routes.json').read_text(encoding='utf-8'))
        for doc in ('/docs/peticion', '/docs/como_embalar.pdf', '/docs/direccion_envio.pdf', '/docs/peticion_reparacion 2026a.pdf',
                    '/docs/peticion_reparacion 2026.pdf', '/docs/peticion_reparacion_2026.pdf', '/docs/peticion reparacion menigar.pdf'):
            self.assertIn(doc, media)

    def test_production_packager_strips_noindex_preserves_tracking_and_leaves_repo_noindex(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'menigar-prod'
            summary = build_production_package.build(out, with_tracking=True, legal_approved=False, legacy_httpdocs=None)
            public = out / 'public'
            self.assertGreater(summary['publicFileCount'], 1570)
            # Public indexable pages must NEVER have noindex, and must include tracking + verification
            home = (public / 'index.html').read_text(encoding='utf-8')
            self.assertNotIn('noindex', home)
            self.assertIn('rp5msaj1680OQ4l5l6MF_fimcHEwjNWTTKBt3eYQNac', home)
            self.assertIn('cYEeajF-vu8jDj', home)
            self.assertIn('/assets/analytics.js', home)
            abs_html = (public / 'reparacion-abs/index.html').read_text(encoding='utf-8')
            self.assertNotIn('noindex', abs_html)
            ficha = (public / 'reparacion-cuadro-instrumentos/bmw/serie-3/index.html').read_text(encoding='utf-8')
            self.assertNotIn('noindex', ficha)
            self.assertNotIn('Vista de prueba', ficha)
            sol_html = (public / 'solicitud.html').read_text(encoding='utf-8')
            self.assertNotIn('noindex', sol_html)
            self.assertIn('<link rel="canonical" href="https://www.menigar.com/solicitud.html">', sol_html)
            # Private receipt and 404 MUST remain noindex
            self.assertIn('noindex', (public / 'resumen.html').read_text(encoding='utf-8'))
            self.assertIn('noindex', (public / '404.html').read_text(encoding='utf-8'))
            # Production robots.txt announces Sitemap
            robots = (public / 'robots.txt').read_text(encoding='utf-8')
            self.assertIn('Sitemap: https://www.menigar.com/sitemap.xml', robots)
            # Production .htaccess has single-hop HTTPS+www, QSA+NE redirects, ErrorDocument 404, and tracking CSP
            htaccess = (public / '.htaccess').read_text(encoding='utf-8')
            self.assertIn('ErrorDocument 404 /404.html', htaccess)
            self.assertIn('https://www.menigar.com/$1 [R=301,L,QSA]', htaccess)
            self.assertIn('[R=301,L,QSA,NE]', htaccess)
            self.assertIn('api/legacy-media.php [L]', htaccess)
            self.assertIn('googletagmanager.com', htaccess)
            self.assertIn('web.cmp.usercentrics.eu', htaccess)
            self.assertIn('consent.cookiebot.com', htaccess)
            self.assertIn('vw/PASSAT', htaccess)
            self.assertIn('ate-MK60', htaccess)
            # Production legacy-media.php does not send X-Robots-Tag: noindex
            self.assertNotIn('X-Robots-Tag: noindex', (public / 'api/legacy-media.php').read_text(encoding='utf-8'))
            # External analytics loader loads GTM only (GA4 G-J3L8FVNYBC lives inside GTM Tag 16 -> no duplication)
            analytics = (public / 'assets/analytics.js').read_text(encoding='utf-8')
            self.assertIn('GTM-WCXFGGD', analytics)
            self.assertNotIn('googletagmanager.com/gtag/js', analytics)
            # Verify --cmp gtm-cookiebot omits Usercentrics <head> loader cleanly
            out_cb = Path(tmp) / 'menigar-prod-cb'
            build_production_package.build(out_cb, with_tracking=True, legacy_httpdocs=None, cmp_mode='gtm-cookiebot')
            home_cb = (out_cb / 'public/index.html').read_text(encoding='utf-8')
            self.assertNotIn('usercentrics-cmp', home_cb)
            self.assertIn('/assets/analytics.js', home_cb)
        # Repo working tree (Vercel preview) must STAY noindex!
        self.assertIn('noindex, nofollow', (ROOT / 'index.html').read_text(encoding='utf-8'))
        self.assertIn('noindex, nofollow', (ROOT / 'reparacion-abs/index.html').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
