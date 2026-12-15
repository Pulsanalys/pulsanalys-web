<?php
declare(strict_types=1);

const EVENT_TYPES = [0=>'fordjupningskurs', 1=>'forelasning', 2=>'grundutbildning', 3=>'event'];
const EVENT_COLUMNS = 'id, eventname, eventdesc, date, dateTo, time, endtime, seats, address, price, contact, phone, typeto, english_event';

function localNow(): DateTimeImmutable {
    return new DateTimeImmutable('now', new DateTimeZone('Europe/Stockholm'));
}

function plainText(string $value): string {
    return trim(html_entity_decode(strip_tags(preg_replace('~<br\s*/?>|</p>~i', "\n", $value)), ENT_QUOTES | ENT_HTML5, 'UTF-8'));
}

function presentEvent(array $row): array {
    $id = (int)$row['id'];
    $start = $row['date'];
    $end = max($start, $row['dateTo'] ?? $start);
    $time = substr($row['time'], 0, 5);
    if ($row['endtime'] !== '00:00:00') $time .= '–' . substr($row['endtime'], 0, 5);
    $type = EVENT_TYPES[(int)$row['typeto']] ?? 'event';
    return [
        'slug'=>'event-' . $id, 'legacyId'=>$id, 'title'=>plainText($row['eventname']),
        'start'=>$start, 'end'=>$end, 'dateLabel'=>eventDate($start, $end, 'sv'),
        'time'=>$time, 'place'=>plainText($row['address']), 'price'=>plainText($row['price']),
        'type'=>$type, 'description'=>plainText($row['eventdesc']), 'contact'=>plainText($row['contact']),
        'phone'=>plainText($row['phone']), 'language'=>(int)$row['english_event'],
        'booking'=>in_array($type, ['grundutbildning','fordjupningskurs'], true) ? 'bindande' : 'intresseanmalan',
    ];
}

function eventDate(string $start, string $end, string $lang): string {
    $months = $lang === 'sv' ? explode(' ', 'januari februari mars april maj juni juli augusti september oktober november december')
                             : explode(' ', 'January February March April May June July August September October November December');
    $format = static fn($d) => (int)substr($d,8) . ' ' . $months[(int)substr($d,5,2)-1] . ' ' . substr($d,0,4);
    if ($start === $end) return $format($start);
    if (substr($start,0,7) === substr($end,0,7)) return (int)substr($start,8) . '–' . $format($end);
    return $format($start) . ' – ' . $format($end);
}

function upcoming(PDO $db): array {
    $q = $db->prepare('SELECT ' . EVENT_COLUMNS . ' FROM events WHERE date >= ? ORDER BY date, time, id');
    $q->execute([localNow()->format('Y-m-d')]);
    return array_map('presentEvent', $q->fetchAll(PDO::FETCH_ASSOC));
}

// Every writer on the new site locks the same event row before counting seats.
function registerAttendee(PDO $db, array $event, array $data): string {
    $id = $event['legacyId'];
    $db->beginTransaction();
    try {
        $lock = $db->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql' ? ' FOR UPDATE' : '';
        $q = $db->prepare('SELECT ' . EVENT_COLUMNS . ' FROM events WHERE id = ?' . $lock);
        $q->execute([$id]);
        $row = $q->fetch(PDO::FETCH_ASSOC);
        $now = localNow();
        if (!$row || $row['date'] < $now->format('Y-m-d') || presentEvent($row) !== $event) {
            $db->rollBack();
            return 'changed';
        }
        $address = $data['address'] ?? '';
        $duplicate = $db->prepare('SELECT id FROM events_registrations WHERE eventid=? AND deleted=0
            AND company=? AND firstname=? AND lastname=? AND email=? AND address=? LIMIT 1');
        $duplicate->execute([$id,$data['company'],$data['firstname'],$data['lastname'],$data['email'],$address]);
        if ($duplicate->fetchColumn() !== false) {
            $db->rollBack();
            return 'duplicate';
        }
        // Match the existing controller: all registration rows count towards seats.
        $count = $db->prepare('SELECT COUNT(*) FROM events_registrations WHERE eventid=?');
        $count->execute([$id]);
        if ((int)$count->fetchColumn() >= (int)$row['seats']) {
            $db->rollBack();
            return 'full';
        }
        $insert = $db->prepare('INSERT INTO events_registrations
            (eventid,firstname,lastname,email,address,zipcode,city,company,phone,billingaddress,
             distributor,orgnumber,date_reg,subscribed,deleted) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,0,0)');
        $insert->execute([$id,$data['firstname'],$data['lastname'],$data['email'],$address,
            $data['zipcode'],$data['city'],$data['company'],$data['phone'],$data['billingAddress'],
            $data['reference'],$data['orgnumber'],$now->format('Y-m-d H:i:s')]);
        $db->commit();
        return 'saved';
    } catch (Throwable $e) {
        if ($db->inTransaction()) $db->rollBack();
        throw $e;
    }
}

function escapeEvent(string $text): string {
    return htmlspecialchars($text, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function renderCalendar(string $html, array $events): string {
    return preg_replace_callback('/__PA_(list|next|count)_(sv|en)_([a-z,]+)__/', static function ($match) use ($events) {
        [, $kind, $lang, $filter] = $match;
        $en = $lang === 'en';
        $types = explode(',', $filter);
        $rows = array_filter($events, static fn($e) => ($filter === 'all' || in_array($e['type'], $types, true))
            && ($e['language'] === 0 || ($en && $e['language'] === 1)));
        if ($kind === 'count') return (string)count($rows);
        if (!$rows) return $kind === 'next' ? '' : '<p class="empty">' .
            ($en ? 'Contact us for upcoming dates.' : 'Kontakta oss för kommande datum.') . '</p>';
        $items = '';
        foreach ($rows as $e) {
            $title = escapeEvent($e['title']);
            $place = escapeEvent($e['place']);
            $time = escapeEvent($e['time']);
            $date = eventDate($e['start'], $e['end'], $lang);
            $url = CALENDAR . $e['slug'] . '/';
            if ($kind === 'next') {
                return '<a class="next-card" href="' . $url . '"><span class="next-label">' .
                    ($en ? 'Next course' : 'Nästa utbildning') . '</span><span class="next-title">' .
                    $title . '</span><span class="next-meta">' . $date . ' · ' . $place . '</span></a>';
            }
            $day = (int)substr($e['start'], 8);
            $month = mb_substr(explode(' ', eventDate($e['start'],$e['start'],$lang))[1], 0, 3);
            $items .= '<li><a href="' . $url . '"><span class="tile"><span class="day">' . $day .
                '</span><span class="mon">' . $month . '</span></span><span><span class="what">' . $title .
                '</span><span class="where">' . $date . ', ' . $time . ' · ' . $place .
                '</span></span><span class="go" aria-hidden="true"></span></a></li>';
        }
        return '<ul class="dates dates-max">' . $items . '</ul>';
    }, $html);
}

function renderDetail(string $template, array $event): string {
    $interest = $event['booking'] === 'intresseanmalan';
    $values = [
        'TITLE'=>$event['title'], 'DATE'=>$event['dateLabel'], 'TIME'=>$event['time'],
        'PLACE'=>$event['place'], 'PRICE'=>$event['price'], 'CONTACT'=>$event['contact'],
        'PHONE'=>$event['phone'], 'TEL'=>preg_replace('/[^0-9+]/', '', $event['phone']), 'HEADING'=>$interest ? 'Anmäl ditt intresse' : 'Anmäl dig',
        'SUBMIT'=>$interest ? 'Skicka intresseanmälan' : 'Skicka anmälan',
    ];
    $map = ['pa-event-template'=>$event['slug'], '__PA_DESCRIPTION__'=>nl2br(escapeEvent($event['description']))];
    foreach ($values as $name=>$text) $map['__PA_' . $name . '__'] = escapeEvent($text);
    return strtr($template, $map);
}
