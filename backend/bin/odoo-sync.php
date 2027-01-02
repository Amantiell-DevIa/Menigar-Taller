<?php
// Retries the team's notices that could not go out, sends pending requests to Odoo and the customer copies still waiting,
// and deletes from here the photos Odoo already has.
// Schedule it every 10 minutes in Plesk: the form does all of it right after saving, unless the customer loses the connection.
require __DIR__ . '/common.php';
$options = getopt('', ['config:', 'public-root:', 'limit:']);
reportCli(function () use ($options) {
    $intake = intakeFromOptions($options);
    $sync = new \Menigar\OdooSync($intake);
    return ['notices' => (new \Menigar\Notifications($intake))->run(), 'requests' => $sync->run((int) ($options['limit'] ?? 10)), 'emailsSent' => $intake->sendWaitingCopies(), 'copiesDeleted' => $sync->freeSpace()];
});
