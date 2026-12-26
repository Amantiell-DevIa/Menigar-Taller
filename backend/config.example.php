<?php
declare(strict_types=1);

// Copy to private/config.php OUTSIDE the public document root. Never publish it.
// A production configuration requires HTTPS, a stable random secret and staff users.
return [
    'mode' => 'review',
    'acceptSubmissions' => false,
    'baseUrl' => 'https://www.menigar.com',
    'secret' => '', // At least 32 random bytes, encoded as hex/base64; retain in backups.
    'dataDir' => __DIR__ . '/data', // Resolve this from the actual PRIVATE config location.
    'termsVersion' => 'draft-2026-10-15',
    'maxFileBytes' => 5 * 1024 * 1024,
    'maxTotalBytes' => 15 * 1024 * 1024,
    'maxFilesPerUnit' => 5,
    'maxTotalFiles' => 50, // Effective limit also respects PHP max_file_uploads.
    'maxUnits' => 10,
    'minFreeBytes' => 50 * 1024 * 1024,
    // Requests stop when this is full. Copies Odoo already has are deleted first ('odoo' => 'keepDays').
    'storageBudgetBytes' => 256 * 1024 * 1024, // Confirm account quota before production.
    'requestsPerHour' => 30,
    'staffUsers' => [
        // 'name' => password_hash('a password chosen by that person', PASSWORD_DEFAULT),
    ],
    // Mandatory when hosting a review through api/review.php. Local loopback preview
    // can remain ungated only without MENIGAR_REVIEW_GATE=1; never expose that server.
    'reviewGate' => [
        'enabled' => false, // Fail closed at the review controller until configured.
        'users' => [/* 'reviewer' => password_hash('separate review password', PASSWORD_DEFAULT), */],
        'stateDir' => __DIR__ . '/review-access', // Private, writable, outside public/.
        'allowLoopbackHttp' => false, // Tests only: requires actual 127.0.0.1 peer and host.
        'maxAgeSeconds' => 28800,
        'idleSeconds' => 1800,
        'attemptsPer15Minutes' => 10,
    ],
    'notifications' => [
        'transport' => 'spool', // Private test spool; never sends mail. Production: sendmail.
        'to' => 'informacion@menigar.com', // Confirmed: customer service.
        'from' => 'informacion@menigar.com', // Validate acceptance/delivery in the target MTA.
        'immediate' => true, // Notify the team right after saving, without waiting for bin/notify.php.
        'customerCopy' => true, // Email the customer a copy of what they sent.
        // While mode is «review», the copy only goes to these addresses or «@domains».
        'customerTestAllowed' => [],
    ],
    // Every request becomes a customer and one repair order per piece in Odoo (backend/OdooSync.php).
    // scripts/crear_config_produccion.py writes this block for the public site.
    'odoo' => [
        'url' => '', // https://company.odoo.com
        'keyFile' => __DIR__ . '/odoo-clave.txt', // Written by scripts/guardar_clave_odoo.py. Never paste the key here.
        // 'onlyTestData' => true, // Left out: true in «review», false in «production».
        // 'testTag' => 'PRUEBA formulario', // Only for tests.
        'repliesToOdoo' => false, // true: the customer's reply to their copy is kept in the order, not in the mailbox.
        'keepDays' => 7, // Days a photo stays here once Odoo has it; sooner when the space is 70 % full.
    ],
];
