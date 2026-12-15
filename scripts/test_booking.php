<?php
require __DIR__ . '/booking.php';
$schema = json_decode(file_get_contents($argv[1]), true, 512, JSON_THROW_ON_ERROR);
$events = [['slug'=>'kurs', 'legacyId'=>7, 'title'=>'Kurs', 'booking'=>'bindande', 'start'=>'2099-01-01',
            'dateLabel'=>'1 januari', 'time'=>'09:00', 'place'=>'Online', 'price'=>'100 kr']];
$server = ['REQUEST_URI'=>'/api/bokning', 'REQUEST_METHOD'=>'POST', 'HTTP_ACCEPT'=>'application/json'];
$form = ['event'=>'kurs', 'firstname'=>'Åsa', 'lastname'=>'Exempel', 'email'=>'test@example.org',
         'emailConfirm'=>'test@example.org', 'phone'=>'0701234567', 'reference'=>'Annat',
         'billingAddress'=>'Gatan 1', 'zipcode'=>'118 50', 'city'=>'Stockholm', 'cf-turnstile-response'=>'valid'];
$count = 0;
function check($ok, $name) {
    if (!$ok) throw new Exception($name);
}
function runCase($fields=[], $request=[], $deliver=true) {
    global $server, $form, $schema, $events, $count;
    return bookingResponse($request + $server, $fields + $form, $schema, $events,
        fn($token) => $token === 'valid', fn($event, $data) => 'saved',
        function($subject, $body, $reply) use (&$count, $deliver) {
            check(str_contains($subject, 'Kurs') && str_contains($body, 'Åsa') && $reply === 'test@example.org', 'mail');
            $count++;
            return $deliver;
        });
}
check(runCase([], ['REQUEST_METHOD'=>'GET'])[0] === 405, 'method');
check(runCase([], ['HTTP_ORIGIN'=>'https://example.org'])[0] === 403, 'origin');
check(runCase([], ['CONTENT_LENGTH'=>20000])[0] === 413, 'size');
check(runCase(['website'=>'bot'])[2]['ok'], 'honeypot');
check(!runCase(['cf-turnstile-response'=>'bad'])[2]['ok'], 'turnstile');
check(isset(runCase(['email'=>"abc@example.org\r\nBcc: other@example.org"])[2]['errors']['email']), 'headers');
check(isset(runCase(['emailConfirm'=>'x@example.org'])[2]['errors']['emailConfirm']), 'confirmation');
check(isset(runCase(['event'=>'unknown'])[2]['errors']['event']), 'unknown');
check(runCase([], ['REQUEST_URI'=>'/anmalan/?eventid=7','QUERY_STRING'=>'eventid=7'])[1]['Location'] === CALENDAR . 'kurs/', 'legacy');
check(runCase([], ['REQUEST_URI'=>'/bokning/'])[1]['Location'] === CALENDAR, 'calendar');
check($count === 0, 'unexpected mail');
check(runCase()[2]['ok'], 'valid');
check(runCase([], [], false)[2]['ok'], 'mail failure');
check(runCase([], ['HTTP_ACCEPT'=>'text/html'])[0] === 303, 'browser');
$events[0]['start'] = '2000-01-01';
check(isset(runCase()[2]['errors']['event']) && $count === 3, 'expired');
echo "Booking checks passed\n";

$db = new PDO('sqlite::memory:');
$db->exec('CREATE TABLE events (' . str_replace("id,", "id INTEGER,", EVENT_COLUMNS) . ')');
$db->exec("INSERT INTO events VALUES (537,'DISC &amp; test','&lt;img&gt;','2099-01-20','2099-01-21',
    '09:00:00','16:00:00',2,'Online','100 kr','Test','123',2,0)");
$db->exec('CREATE TABLE events_registrations (id INTEGER PRIMARY KEY, firstname, lastname, email,
    address, zipcode, city, company, eventid INTEGER, phone, billingaddress, distributor, orgnumber,
    date_reg, subscribed, deleted)');
$db->exec('INSERT INTO events_registrations (id,eventid,deleted) VALUES (10,537,1)');
$event = upcoming($db)[0];
check($event['slug'] === 'event-537', 'id');
check(str_contains(renderCalendar('__PA_list_sv_all__', [$event]), 'DISC &amp; test'), 'list');
check(renderDetail('__PA_DESCRIPTION__', $event) === '&lt;img&gt;', 'escape');
$data = $form + ['company'=>'Test', 'orgnumber'=>'', 'address'=>'A'];
check(registerAttendee($db,$event,$data) === 'saved', 'save');
check(registerAttendee($db,$event,$data) === 'duplicate', 'duplicate');
check(registerAttendee($db,$event,['firstname'=>'B'] + $data) === 'full', 'capacity');
check($db->query('SELECT billingaddress,distributor,address,deleted,subscribed FROM events_registrations WHERE id=11')->fetch(PDO::FETCH_NUM)
    === ['Gatan 1','Annat','A',0,0], 'registration fields');
$db->exec("UPDATE events SET date='2000-01-01'");
check(registerAttendee($db,$event,$data) === 'changed' && !$db->inTransaction(), 'changed');
check(!$db->query('SELECT COUNT(*) FROM events_registrations WHERE id=10 AND deleted<>1')->fetchColumn()
    && (int)$db->query('SELECT COUNT(*) FROM events_registrations')->fetchColumn() === 2, 'history');
echo "Database checks passed\n";
