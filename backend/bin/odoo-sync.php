<?php
// Sends pending requests to Odoo. Schedule it every 10 minutes in Plesk; the form also sends right after saving.
require __DIR__ . '/common.php';
$options = getopt('', ['config:', 'public-root:', 'limit:']);
reportCli(fn() => (new \Menigar\OdooSync(intakeFromOptions($options)))->run((int) ($options['limit'] ?? 10)));
