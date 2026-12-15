<?php
declare(strict_types=1);
// Executed with php -r over SSH. Only JSON credentials travel on stdin.
if (PHP_SAPI !== 'cli') exit(1);
$stage = 10;
try {
    $config = json_decode(stream_get_contents(STDIN), true, 8, JSON_THROW_ON_ERROR);
    $stage = 11;
    if (!in_array('mysql', PDO::getAvailableDrivers(), true)) exit($stage);
    $stage = 12;
    $db = new PDO('mysql:host=' . $config['host'] . ';dbname=' . $config['name'] . ';charset=utf8mb4',
        $config['user'], $config['password'], [PDO::ATTR_ERRMODE=>PDO::ERRMODE_EXCEPTION,
            PDO::ATTR_EMULATE_PREPARES=>false, PDO::ATTR_TIMEOUT=>5]);
    $stage = 13;
    $db->exec('START TRANSACTION READ ONLY');
    $stage = 14;
    $engines = $db->query("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()
        AND table_name IN ('events','events_registrations') AND engine='InnoDB'");
    if ((int)$engines->fetchColumn() !== 2) exit($stage);
    $stage = 15;
    $db->query('SELECT id,eventname,eventdesc,date,dateTo,time,endtime,seats,address,price,contact,
        phone,typeto,english_event FROM events LIMIT 0');
    $stage = 16;
    $db->query('SELECT id,eventid,firstname,lastname,email,address,zipcode,city,company,phone,
        billingaddress,distributor,orgnumber,date_reg,subscribed,deleted FROM events_registrations LIMIT 0');
    $stage = 17;
    $linked = $db->query('SELECT EXISTS(SELECT 1 FROM events e JOIN events_registrations r ON r.eventid=e.id)');
    if (!(int)$linked->fetchColumn()) exit($stage);
    $db->exec('ROLLBACK');
} catch (Throwable $e) {
    exit($stage);
}
