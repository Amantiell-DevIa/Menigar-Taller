"""The public site (23 Dec 2026): nothing the pages or the form need is missing from the package, and its private settings
let real customers in. Both had gaps that would only have shown on launch day."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'tests')]
import build_review_package as package  # noqa: E402
from build_production_package import build_htaccess  # noqa: E402
from test_php_intake import PHP  # noqa: E402


class PublicPackageTests(unittest.TestCase):
    def test_every_style_script_and_image_the_pages_ask_for_travels(self):
        files = {str(path.relative_to(ROOT)) for path in package.public_files()}
        missing = {}
        for page in sorted(name for name in files if name.endswith('.html')):
            for address in re.findall(r'\b(?:src|href)="/([^"?#]+\.(?:css|js|png|jpe?g|webp|svg|ico|pdf|mp4))["?#]', (ROOT / page).read_text(encoding='utf-8')):
                if address not in files: missing.setdefault(address, page)
        self.assertEqual(missing, {})
        # The team's area is written by PHP, not by a page.
        for address in re.findall(r"/(assets/equipo\.(?:css|js))", (ROOT / 'backend/Views.php').read_text(encoding='utf-8')):
            self.assertIn(address, files)

    def test_the_php_code_travels_whole_with_everything_it_loads(self):
        backend = set(package.BACKEND_FILES)
        for name in backend:
            self.assertTrue((ROOT / 'backend' / name).is_file(), name)
        for source in [ROOT / 'api/index.php', *(ROOT / 'backend' / name for name in backend if name.endswith('.php'))]:
            for needed in re.findall(r"(?:/backend|dirname\(__DIR__\) \. '|__DIR__ \. ')/((?:bin/)?[A-Z]\w+\.php)'", source.read_text(encoding='utf-8')):
                self.assertIn(needed, backend, source.name)
        # The questions about the piece: without this file the server would drop the answers without saying so.
        self.assertIn(ROOT / 'data/preguntas-pieza.js', package.public_files())

    def test_the_browser_never_keeps_an_old_form(self):
        # A workshop that comes back after an update would load the new page with last week's script, and could not send.
        rules = build_htaccess([], False)
        always, general = re.search(r'<FilesMatch "([^"]+)">\n    Header set Cache-Control "no-cache"', rules), rules.index('max-age=604800')
        self.assertGreater(always.start(), general, 'la regla del formulario va después: la última es la que vale')
        for page in ('solicitud.html', 'resumen.html'):
            files = re.findall(r'(?:src|href)="/(?:data/)?([\w-]+\.(?:js|css))"', (ROOT / page).read_text(encoding='utf-8'))
            for name in set(files) - {'style.css', 'app.js', 'catalogo-v2.js'}:  # shared with the whole web: an older one still works
                self.assertRegex(name, always[1], page)

    def test_no_private_file_travels(self):
        for path in package.public_files():
            name = str(path.relative_to(ROOT))
            self.assertRegex(name, r'(?:\.(?:html|css|js|xml|ico|jpe?g|png|gif|webp|svg|pdf|woff2|mp4)|(?:^|/)(?:robots|LICENSE[^/]*)\.txt)$')
            self.assertNotRegex(name, r'^(?:backend|private|var|scripts|tests)/')


@unittest.skipUnless(Path(PHP).is_file(), 'Set MENIGAR_PHP to a PHP 8.3 runtime')
class PublicSettingsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='menigar-definitiva-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def create(self, destination, *options):
        return subprocess.run([sys.executable, str(ROOT / 'scripts/crear_config_produccion.py'), str(destination), '--app-root', str(self.root),
                               '--odoo', 'https://empresa-de-prueba.odoo.com', '--usuarios', 'uno,dos,tres', *options], capture_output=True, text=True, env={**os.environ, 'MENIGAR_PHP': PHP})

    def check(self):
        result = subprocess.run([PHP, str(ROOT / 'backend/bin/check.php'), '--config', str(self.root / 'private/config.php'), '--public-root', str(ROOT)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_the_form_opens_for_real_customers_and_every_request_goes_to_odoo(self):
        result = self.create(self.root / 'private', '--para', 'uno@example.invalid, dos@example.invalid')
        self.assertEqual(result.returncode, 0, result.stderr)
        report = self.check()
        self.assertEqual((report['mode'], report['submissionsEnabled'], report['odooOnlyTestData'], report['staffUsersConfigured']), ('production', True, False, 3))
        self.assertEqual(report['warnings'], ['Odoo no está conectado: las solicitudes se quedan en la bandeja del equipo.'])
        (self.root / 'private/odoo-clave.txt').write_text('clave-inventada-para-la-prueba\n')
        self.assertEqual(self.check()['warnings'], [])

    def test_the_check_warns_about_settings_copied_from_the_test_form(self):
        self.create(self.root / 'private')
        (self.root / 'private/odoo-clave.txt').write_text('clave-inventada-para-la-prueba\n')
        path = self.root / 'private/config.php'
        path.write_text(path.read_text().replace('"repliesToOdoo": true', '"onlyTestData": true, "testTag": "PRUEBA formulario"').replace('"customerCopy": true', '"customerCopy": false'))
        self.assertEqual(len(self.check()['warnings']), 4)

    def test_secrets_stay_in_private_files_and_an_existing_configuration_is_never_replaced(self):
        result = self.create(self.root / 'private')
        config, access = self.root / 'private/config.php', self.root / 'private/accesos-equipo.txt'
        secret = re.search(r'"secret": "([0-9a-f]{64})"', config.read_text()).group(1)
        passwords = re.findall(r'^\S+: ((?:\w{4}-){3}\w{4})$', access.read_text(), re.M)
        self.assertEqual(len(passwords), 3)
        for hidden in [secret, *passwords]:
            self.assertNotIn(hidden, result.stdout + result.stderr)
        for password in passwords:
            self.assertNotIn(password, config.read_text())
        self.assertEqual({path.stat().st_mode & 0o777 for path in (config, access)}, {0o600})
        before = config.read_text()
        self.assertNotEqual(self.create(self.root / 'private').returncode, 0)
        self.assertEqual(config.read_text(), before)
        self.assertNotEqual(self.create(ROOT / 'privado-de-prueba').returncode, 0)
        self.assertFalse((ROOT / 'privado-de-prueba').exists())


if __name__ == '__main__':
    unittest.main()
