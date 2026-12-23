<?php
// Sends pending requests to Odoo and deletes from here the photos Odoo already has.
// Schedule it every 10 minutes in Plesk; the form also does both right after saving.
require __DIR__ . '/common.php';
$options = getopt('', ['config:', 'public-root:', 'limit:']);
reportCli(function () use ($options) {
    $sync = new \Menigar\OdooSync(intakeFromOptions($options));
    return ['requests' => $sync->run((int) ($options['limit'] ?? 10)), 'copiesDeleted' => $sync->freeSpace()];
});
