"""The services page (26 Oct 2026) opens with the specialties and the featured services instead of the
whole catalogue page by page, and loads the catalogue only when someone searches or chooses. Since 2 Nov 2026
it answers at the address of its WordPress page, /servicios/."""
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_servicios


class ServicesPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = (ROOT / 'servicios/index.html').read_text()

    def test_generated_blocks_match_the_catalogue(self):
        for name, html in build_servicios.build().items():
            with self.subTest(block=name):
                self.assertIn(f'<!-- generado:{name} -->{html}<!-- /generado:{name} -->', self.page,
                              'Ejecuta python3 scripts/build_servicios.py')

    def test_the_catalogue_is_not_loaded_on_arrival(self):
        self.assertNotIn('<script src="/data/catalogo-v2.js"', self.page)
        self.assertIn('data-catalog-src="/data/catalogo-v2.js"', self.page)
        app = (ROOT / 'app.js').read_text()
        self.assertIn('dataset?.catalogSrc', app)
        self.assertIn('const useCatalogue = () =>', app)

    def test_controller_elements_and_homepage_entries_exist(self):
        for element_id in ['catalog-filter-form', 'catalog-query', 'catalog-brand', 'catalog-model', 'catalog-component',
                           'catalog-results', 'catalog-related-brand', 'results-count', 'results-pagination', 'active-filters',
                           'results-title', 'results-guidance', 'catalog-filter-panel', 'catalog-selection', 'catalog-selection-text',
                           'resultados', 'catalog-showcase', 'family-brands', 'catalogo']:
            with self.subTest(element=element_id):
                self.assertEqual(len(re.findall(rf'\bid="{element_id}"', self.page)), 1)
        self.assertRegex(self.page, r'<input type="search" name="q" id="catalog-query" form="catalog-filter-form"')
        # On phones the button shows only the arrow; its visually hidden text keeps the name «Buscar».
        self.assertRegex(self.page, r'<button class="button button-primary s-search-btn" type="submit" form="catalog-filter-form"><span>Buscar</span><svg [^>]*aria-hidden="true"')

    def test_specialties_and_featured_services_are_real(self):
        tiles = re.findall(r'<a class="s-family" href="/servicios/\?pieza=(\w+)#resultados" data-catalog-link>', self.page)
        self.assertEqual(tiles, ['cuadro', 'abs', 'multimedia', 'display', 'cambio', 'palanca'])
        self.assertNotIn('s-section--featured', self.page)
        self.assertNotIn('fichas de reparación', self.page)
        for src in re.findall(r'<img class="s-fit-\w+" src="([^"]+)"', self.page):
            with self.subTest(src=src):
                self.assertTrue((ROOT / src.lstrip('/')).is_file())
                self.assertNotRegex(src, r'no-disponible|garantia|slide', 'Sin carteles ni fotos con texto incrustado.')

    def test_specialty_hubs_videos_recurring_and_brand_logos(self):
        hub_keys = re.findall(r'<section class="s-hub" id="hub-(\w+)" data-hub="\1"', self.page)
        self.assertEqual(hub_keys, ['cuadro', 'abs', 'multimedia', 'display', 'cambio', 'palanca'])
        self.assertNotRegex(self.page, r'(?i)<video|<iframe', 'Los vídeos de los hubs se cargan solo al hacer clic.')
        # AI process videos appear only on Cuadros and ABS, with explicit AI disclosure.
        for key in hub_keys:
            section = re.search(rf'<section class="s-hub" id="hub-{key}".*?</section>', self.page, re.S).group(0)
            with self.subTest(hub=key):
                if key in ('cuadro', 'abs'):
                    self.assertIn('data-embed="video"', section)
                    self.assertIn('Vídeo realizado con inteligencia artificial.', section)
                else:
                    self.assertNotIn('data-embed="video"', section)
                recurring = re.findall(r'<a class="s-hub-card" href="([^"]+)">', section)
                self.assertGreaterEqual(len(recurring), 3)
                for path in recurring:
                    self.assertTrue((ROOT / path.strip('/') / 'index.html').is_file(), path)
                logos = re.findall(r'<a class="s-brand-card"[^>]*><span class="s-brand-logo"><img src="(/assets/logos/[^"]+\.webp)"', section)
                self.assertGreater(len(logos), 0)
                for logo in logos:
                    logo_file = ROOT / logo.lstrip('/')
                    self.assertTrue(logo_file.is_file(), logo)
                    self.assertLess(logo_file.stat().st_size, 15_000, logo)
                # Brand dropdown + carousel appear first inside every specialty hub.
                self.assertIn(f'data-hub-brand-select="{key}"', section)
                self.assertIn('class="s-brand-marquee', section)
                self.assertLess(section.index(f'id="hub-marcas-{key}"'), section.index('s-hub-recurring'))
                if key == 'abs':
                    self.assertNotIn('class="s-vehicle-tabs"', section)
                    self.assertNotIn('data-hub-segment="moto"', section)
                    self.assertNotIn('data-hub-marquee="moto"', section)
                    self.assertEqual(len(logos), 43)
        self.assertNotRegex(self.page, r'(?i)\b(motos|bmw motorrad|ducati|harley-davidson|yamaha|vespa|piaggio|kawasaki|aprilia|triumph|ktm|kymco|benelli|moto guzzi)\b')
        self.assertIn('id="services-brand-carousel"', self.page)
        self.assertIn('id="catalog-brand-picker"', self.page)
        self.assertIn('id="catalog-brand-step"', self.page)
        self.assertIn('<option value="">Selecciona tu marca (55)…</option>', self.page)
        self.assertLess(self.page.index('id="catalogo"'), self.page.index('id="catalog-showcase"'))
        self.assertIn('class="s-trust-bar"', self.page)
        self.assertIn('href="/solicitud.html?cliente=empresa&amp;intencion=envio"', self.page)
        self.assertIn('id="catalog-model-step"', self.page)
        self.assertIn('id="catalog-search-box"', self.page)
        # Single-ficha brand hubs (e.g. BMW in multimedia) link straight to their ficha in 1 click.
        multimedia_section = re.search(r'<section class="s-hub" id="hub-multimedia".*?</section>', self.page, re.S).group(0)
        self.assertIn('href="/reparacion-pantalla-tactil-multimedia/bmw-connecteddrive/?marca=BMW&amp;familia=multimedia" data-hub-direct-ficha="1"', multimedia_section)
        # Single-ficha minor families go straight to their ficha instead of an empty list of 1.
        minor_block = re.search(r'<div class="s-minor">.*?</div>', self.page, re.S).group(0)
        for direct in ('/reparacion-modulo-bluetooth-blueme-fiat/', '/reparacion-centralitas-clima/',
                       '/reparacion-bsi/', '/reparacion-inmovilizadores-transponder/'):
            self.assertIn(f'href="{direct}"', minor_block)
        self.assertIn('href="/servicios/?pieza=ecu#resultados"', minor_block)

    def test_stylesheet_is_published(self):
        self.assertIn('<link rel="stylesheet" href="/servicios.css">', self.page)
        self.assertNotRegex(self.page, r'\sstyle="', 'La CSP no admite estilos en línea.')
        for name in ['servidor.py', 'backend/dev-router.php', 'backend/review-router.php',
                     'scripts/build_vercel_static.cjs', 'scripts/build_review_package.py']:
            with self.subTest(file=name):
                self.assertIn("'servicios.css'", (ROOT / name).read_text())


if __name__ == '__main__':
    unittest.main()
