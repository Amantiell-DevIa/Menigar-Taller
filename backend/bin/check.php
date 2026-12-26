<?php
require __DIR__ . '/common.php';
$options = getopt('', ['config:', 'public-root:']);
reportCli(function () use ($options) {
    $app = intakeFromOptions($options);
    $odoo = class_exists(\Menigar\OdooSync::class) ? new \Menigar\OdooSync($app) : null;
    $settings = $app->config['odoo'] ?? [];
    $production = $app->config['mode'] === 'production';
    // What would make the form lose or misplace a real customer's request without anyone noticing.
    $warnings = array_keys(array_filter([
        'Odoo no está conectado: las solicitudes se quedan en la bandeja del equipo.' => !$odoo?->configured(),
        'En producción solo pasan a Odoo los datos de prueba: quita onlyTestData o ponlo en false.' => $production && $odoo?->configured() && $odoo->testOnly(),
        'Las órdenes reales llevarían la etiqueta de prueba: quita testTag.' => $production && trim((string) ($settings['testTag'] ?? '')) !== '',
        'La respuesta del cliente a su confirmación llega al buzón y no a la orden de Odoo: activa repliesToOdoo.' => $production && !$odoo?->repliesToOdoo(),
        'El cliente no recibe la copia de su solicitud: activa customerCopy en notifications.' => $production && ($app->config['notifications']['customerCopy'] ?? false) !== true,
        'El espacio para solicitudes está por encima del 70 %.' => $app->storageBytes() > 0.7 * $app->storageBudget(),
    ]));
    return ['php' => PHP_VERSION, 'sqlite' => $app->db->query('SELECT sqlite_version()')->fetchColumn(),
        'privateStorage' => true, 'limits' => $app->limits, 'mode' => $app->config['mode'],
        'submissionsEnabled' => $app->enabled(), 'staffUsersConfigured' => count($app->config['staffUsers'] ?? []),
        'notificationTransport' => $app->config['notifications']['transport'] ?? 'not_configured',
        'storageBytes' => $app->storageBytes(), 'storageBudgetBytes' => $app->storageBudget(),
        'odooConfigured' => (bool) $odoo?->configured(), 'odooOnlyTestData' => (bool) $odoo?->testOnly(), 'odooPending' => $odoo ? (int) $app->db->query("SELECT count(*) FROM odoo_sync WHERE state IN ('queued','error')")->fetchColumn() : 0,
        'warnings' => $warnings,
        'integrity' => $app->db->query('PRAGMA integrity_check')->fetchColumn(),
        'workshopIntegrationConfigured' => false,
        'remainingChecks' => ['Staff notification delivery is not proved by this command.', 'Validate the deployed HTTP flow, access protection, backup/restore and workshop reception before production.']];
});
