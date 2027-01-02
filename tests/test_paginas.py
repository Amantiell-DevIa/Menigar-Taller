"""Cómo funciona, Sobre nosotros and Ayuda share paginas.css and the language of the services page: a title band
with the main actions, short blocks in cards and a closing block to talk to the laboratory. On 28 Oct 2026
«Cómo enviar» became Cómo funciona and «El laboratorio» became Sobre nosotros, which received the homepage's
why repair, videos, reviews and contact sections. On 2 Nov 2026 Cómo funciona and Ayuda moved to the addresses
of their WordPress pages, /envios/ and /preguntas-frecuentes/, and Sobre nosotros to /sobre-nosotros/."""
from pathlib import Path
import json
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
PAGES = ['envios/index.html', 'sobre-nosotros/index.html', 'preguntas-frecuentes/index.html']
# Every name the prototype gave a general page before it took its WordPress address.
FORMER_NAMES = r'/(?:envios|taller|como-funciona|sobre-nosotros|ayuda|garantia|servicios|privacidad|cookies|condiciones)\.html'


def local_files(html):
    """Every local file an <img> or a link points to, including each srcset candidate."""
    paths = re.findall(r'\ssrc="(/[^"]+)"', html)
    for srcset in re.findall(r'\ssrcset="([^"]+)"', html):
        paths += [candidate.split()[0] for candidate in srcset.split(',')]
    paths += re.findall(r'href="(/assets/[^"#?]+)"', html)
    return paths


class InformationPagesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = {name: (ROOT / name).read_text() for name in PAGES}

    def test_shared_stylesheet_band_and_no_inline_styles(self):
        for name, html in self.pages.items():
            with self.subTest(page=name):
                self.assertIn('<link rel="stylesheet" href="/paginas.css">', html)
                self.assertNotRegex(html, r'\sstyle="', 'La CSP no admite estilos en línea.')
                self.assertEqual(len(re.findall(r'<h1[\s>]', html)), 1)
                self.assertRegex(html, r'<section class="page-intro page-heading pg-intro"')
                self.assertRegex(html, r'class="pg-actions"')
        for name in ['servidor.py', 'backend/dev-router.php', 'backend/review-router.php',
                     'scripts/build_vercel_static.cjs', 'scripts/build_review_package.py']:
            with self.subTest(file=name):
                text = (ROOT / name).read_text()
                for page in ['paginas.css', 'envios/', 'sobre-nosotros/', 'preguntas-frecuentes/']:
                    self.assertIn(f"'{page}'", text)
                self.assertNotRegex(text, "'" + FORMER_NAMES[1:])

    def test_former_addresses_redirect_and_no_page_links_to_them(self):
        redirects = {item['source']: item['destination'] for item in json.loads((ROOT / 'vercel.json').read_text())['redirects']}
        self.assertEqual(redirects['/envios.html'], '/envios/')
        self.assertEqual(redirects['/taller.html'], '/sobre-nosotros/')
        self.assertEqual(redirects['/como-funciona.html'], '/envios/')
        self.assertEqual(redirects['/sobre-nosotros.html'], '/sobre-nosotros/')
        self.assertEqual(redirects['/ayuda.html'], '/preguntas-frecuentes/')
        for name in ['envios', 'taller', 'como-funciona', 'sobre-nosotros', 'ayuda']:
            self.assertFalse((ROOT / (name + '.html')).exists(), name)
        for name in ['index.html', 'servicios/index.html', 'solicitud.html', 'garantias/index.html', 'sitemap.xml', *PAGES]:
            with self.subTest(page=name):
                self.assertNotRegex((ROOT / name).read_text(), FORMER_NAMES)

    def test_every_image_and_document_exists(self):
        for name, html in self.pages.items():
            for path in local_files(html):
                with self.subTest(page=name, path=path):
                    self.assertTrue((ROOT / path.lstrip('/')).is_file())

    def test_how_it_works_opens_with_three_steps_and_keeps_the_shipping_guide(self):
        html = self.pages['envios/index.html']
        self.assertIn('<a href="/envios/" aria-current="page">Cómo funciona</a>', html)
        journey = re.search(r'<ol class="pg-steps pg-steps--3">(.*?)</ol>', html, re.S)
        self.assertEqual(re.findall(r'<h3>([^<]+)</h3>', journey.group(1)), ['Cuéntanos qué falla', 'Te orientamos', 'Envía tu pieza'])
        steps = re.search(r'<ol class="pg-steps">(.*?)</ol>', html, re.S)
        titles = re.findall(r'<h3>([^<]+)</h3>', steps.group(1))
        self.assertEqual(len(titles), 4)
        for title in titles:
            with self.subTest(title=title):
                self.assertNotRegex(title, r'^\s*(\d|Paso)', 'El número lo pone la lista, no el título.')
        self.assertRegex(html, r'<section class="pg-section" id="preparar"')
        self.assertNotIn('https://www.menigar.com/docs/', html, 'Los PDF se sirven desde /assets/documentos/.')
        self.assertRegex(html, r'href="/assets/documentos/[0-9a-f]+-como_embalar\.pdf"')
        self.assertNotIn('Durante esta revisión de la nueva web, la solicitud digital solo sirve para pruebas', html)
        self.assertNotIn('Guía adaptada de', html)
        self.assertIn('No confundas el número del transportista', html)
        self.assertIn('El presupuesto final se confirma al revisar la unidad.', html)
        self.assertIn('vacía los restos de líquido o aceite', html)
        self.assertIn('href="/solicitud.html?cliente=empresa&amp;intencion=envio"', html)

    def test_the_shipping_guide_starts_at_the_web_form_and_not_at_a_blank_pdf(self):
        """1 Jan 2027: the form sends the request to Odoo and returns it filled in. The guide must say what the form does."""
        html = self.pages['envios/index.html']
        for document in ['peticion_reparacion', 'direccion_envio']:
            with self.subTest(document=document):
                self.assertNotIn(document, html)
        steps = re.findall(r'<li>(.*?)</li>', re.search(r'<ol class="pg-steps">(.*?)</ol>', html, re.S).group(1), re.S)
        self.assertIn('href="/solicitud.html?intencion=envio"', steps[0])
        self.assertIn('aceptas ahí mismo las condiciones', steps[0])
        self.assertIn('Escríbela por fuera de la caja', steps[1])
        self.assertIn('No es obligatoria', steps[1])
        self.assertIn('hoja de servicio', steps[3])
        for name, text in [*self.pages.items(), ('esquema', (ROOT / 'assets/ayuda-embalaje.svg').read_text())]:
            with self.subTest(page=name):
                self.assertNotRegex(text, r'(?i)resumen (de solicitud|dentro|en la caja)|solo sirve para pruebas')
                self.assertNotRegex(text, r'(?i)f[ií]rma(la|da)|imprímela|petición de reparación \(PDF\)')

    def test_the_conditions_say_the_same_in_the_form_the_server_and_the_legal_page(self):
        """The customer accepts them in the form; the server keeps its own copy with the request, and the legal page shows them."""
        shown = re.search(r'<div id="repairTermsText">(.*?)</div>', (ROOT / 'solicitud.html').read_text()).group(1)
        kept = re.search(r'const REPAIR_TERMS = \[(.*?)\];', (ROOT / 'backend/Intake.php').read_text(), re.S).group(1)
        self.assertEqual(re.findall(r'<p>(.*?)</p>', shown), re.findall(r"'(.*?)',\n", kept))
        legal = (ROOT / 'avisos-legales/index.html').read_text()
        self.assertIn(shown, legal)
        self.assertIn('id="envio-y-reparacion"', legal)

    def test_about_page_calls_menigar_a_laboratory_and_holds_the_moved_sections(self):
        html = self.pages['sobre-nosotros/index.html']
        self.assertIn('<a href="/sobre-nosotros/" aria-current="page">Sobre nosotros</a>', html)
        h1 = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S).group(1)
        self.assertIn('Laboratorio', h1)
        self.assertNotRegex(h1, r'\b[Tt]aller\b')
        self.assertNotIn('pg-chips', html)
        self.assertIn('<span class="p-num">55</span>', html)
        self.assertIn('+34 91 662 27 81', html)
        self.assertIn('+34 91 661 03 97', html)
        self.assertNotIn('Google no verifica las opiniones', html)
        gallery = re.search(r'<ul class="pg-gallery">(.*?)</ul>', html, re.S).group(1)
        self.assertEqual(len(re.findall(r'<figcaption><strong>', gallery)), 3)
        self.assertRegex(html, r'<img src="/assets/paginas/hero-lab-\d+\.webp"[^>]*fetchpriority="high"')
        for section in ['por-que-reparar', 'videos', 'opiniones', 'donde-estamos']:
            with self.subTest(section=section):
                self.assertEqual(len(re.findall(rf'<section class="p-section [^"]+" id="{section}"', html)), 1)
        self.assertIn('<a href="/garantias/">Ver la garantía</a>', html)
        self.assertIn('href="#donde-estamos">Cómo llegar', html)
        self.assertIn('href="/solicitud.html?cliente=empresa&amp;tipo=consulta"', html, 'El bloque para talleres vive aquí.')
        self.assertIn('"@type": "AutoRepair"', html)

    def test_videos_and_map_load_only_on_request(self):
        html = self.pages['sobre-nosotros/index.html']
        self.assertNotRegex(html, r'(?i)<iframe', 'Nada de marcos de terceros al abrir la página.')
        videos = re.findall(r'data-embed="youtube" data-embed-src="([^"]+)".*?href="https://www\.youtube\.com/watch\?v=([^"]+)"', html, re.S)
        self.assertEqual(len(videos), 3)
        for video_id, link in videos:
            with self.subTest(video=video_id):
                self.assertRegex(video_id, r'^[\w-]{11}$')
                self.assertEqual(link, video_id, 'El enlace sin JavaScript abre el mismo vídeo.')
        self.assertRegex(html, r'data-embed="map" data-embed-src="https://www\.google\.com/maps/embed\?pb=[\w!%.-]+"')
        self.assertRegex(html, r'class="p-score-label"><span class="p-g p-g--lg" aria-hidden="true">')
        css = (ROOT / 'paginas.css').read_text()
        for selector in ['.p-video-frame', '.p-score-num', '.p-map-card', '.p-readouts']:
            with self.subTest(selector=selector):
                self.assertIn(selector, css)

    def test_help_page_keeps_every_question_and_anchor(self):
        html = self.pages['preguntas-frecuentes/index.html']
        for anchor in ['reparacion-en-curso', 'reparacion-en-curso-pregunta', 'contacto']:
            with self.subTest(anchor=anchor):
                self.assertEqual(len(re.findall(rf'\bid="{anchor}"', html)), 1)
        self.assertEqual(len(re.findall(r'<details class="faq-item"', html)), 16)
        self.assertIn('"@type": "FAQPage"', html)
        for href in re.findall(r'<a class="pg-tile" href="([^"]+)"', html):
            with self.subTest(tile=href):
                if href.startswith('#'):
                    self.assertIn(f'id="{href[1:]}"', html)
                else:
                    # A folder address is its index.html, as on WordPress.
                    target = ROOT / href.split('?')[0].lstrip('/')
                    self.assertTrue((target / 'index.html' if href.endswith('/') else target).is_file())
        for contact in ['mailto:informacion@menigar.com', 'mailto:admon@menigar.com', 'tel:+34916622781', 'tel:+34916610397']:
            with self.subTest(contact=contact):
                self.assertIn(f'href="{contact}', html)


if __name__ == '__main__':
    unittest.main()
