# Pulsanalys.se på one.com

Alla tre arbetsflödena startas manuellt på main och delar samma kö. Ingen publicering vid push.

## Första körningen

1. Skapa miljön onecom under Settings → Environments. Begränsa den till main. Sätt SFTP_ROOT till /customers/f/3/1/cohcslez0/webroots/www. Kontrollera att samma absoluta sökväg fungerar i SSH och SFTP.
2. Ange SFTP_USER, SFTP_PASSWORD och SFTP_KNOWN_HOST som secrets. Den sista ska vara en verifierad hel known_hosts-rad med värdnamn, algoritm och nyckel. Standardvärden är ssh.cohcslez0.service.one och port 22. Behåll onecom-target.txt med samma 32 hextecken även efter lansering.
3. Kör Deploy to one.com utan publish. Testet jämför markören över SFTP och HTTPS. Det testar varken skrivrättigheter, SSH-kommandon eller databasexport.
4. Kontrollera ledigt utrymme för minst sex fullständiga kopior plus temporära filer och nya versioner. Ta även en oberoende kopia utanför kontot. Privat lagring för backup är /home/cohcslez0_ssh/.pulsanalys med behörighet 700. Säkerställ att den är beständig och inte är åtkomlig via webben.
5. SSH behöver tar, gzip, grep och antingen fungerande WP-CLI med wp db export eller mysqldump. Utan WP-CLI behövs secret ONECOM_DB_NAME samt en privat ~/.pulsanalys.cnf med behörighet 600 och sektionen [client] med host, user och password för WordPress-databasen. Lägg aldrig databasuppgifter i repot. Kontrollera att rätt databas valts. Exporten kontrollerar att options och posts finns. Öva återläsning i en separat databas före lansering.
6. Före lansering måste one.com stödja posix-rename, .htaccess, DirectoryIndex, ErrorDocument och mod_rewrite med END. Prova reglerna i en isolerad miljö. Kontrollera befintliga regler för HTTPS, Wordfence och andra appar. Under Astro ersätts hela rotens .htaccess. WordPress, administrationen, events och system-uploads finns kvar på disk men nås normalt inte via webbplatsen. Granska beroenden och skydda kvarvarande PHP-filer. Reglerna genereras från public/_redirects och public/_headers. Testa omdirigeringar och kontrollera att mod_headers är aktiverat.
7. Använd PHP 8.1 eller senare med PDO MySQL, cURL, mbstring och mail(). Kontrollera att info@pulsanalys.se är en aktiv brevlåda på one.com. Den används för både avsändare och mottagare. Reply-To är deltagarens adress.
8. Sätt PUBLIC_TURNSTILE_SITE_KEY under Variables och TURNSTILE_SECRET_KEY under Secrets i miljön onecom. Båda ska komma från samma widget för pulsanalys.se. Behåll action booking. Sätt PUBLIC_STAGING=false vid lansering och APPROVED_URL till https://pulsanalys.se för skrivande jobb.
9. Kontrollera att PHP på webbservern kan läsa den privata katalogen för SSH-kontot. Varje version får en egen fil för Turnstile och databasuppgifter med behörighet 600 utanför webbroten. Om open_basedir eller separata användare blockerar åtkomst måste det lösas med one.com före skarp drift. Gör aldrig katalogen eller nyckeln publik.
10. Säkerställ att eventuell tidigare Worker inte fångar /api/bokning, /anmalan eller /bokning. Webbservern ska hantera dem direkt. Testa först i en isolerad miljö. Kontrollera även hur e-post och kurslänkar fungerar efter bytet.

## Bokning

I GitHub-miljön onecom ska ONECOM_DB_NAME peka på originaldatabasen. Lägg till ONECOM_DB_USER och ONECOM_DB_PASSWORD under Secrets. Använd helst ett separat konto med SELECT på events och SELECT samt INSERT på events_registrations. PHP använder localhost. ONECOM_DB_HOST gäller bara backup via SSH. Kontrollera PHP:s åtkomst till den privata filen och testa rättigheterna i en isolerad kopia.

PUBLIC_ONECOM_EVENTS=true sätts i publiceringsjobbet. Kalendern, /data/events.json och kurssidorna läser kommande event från events. Typ 0, 1, 2 och 3 tolkas som fördjupning, föreläsning, grundutbildning respektive event. Svenska listor visar språk 0, engelska visar 0 och 1. Inga tabeller migreras. Historiska anmälningar finns kvar. Det gamla administrationsgränssnittet ingår inte.

Efter validering och Turnstile låser PHP eventraden i InnoDB. Samma företag, förnamn, efternamn, e-post, adress och eventid med deleted=0 ger dubblett. Alla rader för eventet räknas mot seats, även borttagna, enligt tidigare kod. Undvik parallella bokningsvägar som inte använder samma lås. Nya rader får subscribed=0 och deleted=0. Referensens etikett sparas i distributor utan e-postadress. Rabattkod finns bara i mejlet. Efter commit skickas en avisering till info@pulsanalys.se. Ett mejlfel loggas och bokningen kvarstår. Kontrollera villkor, aviseringar och eventtyper innan lansering.

Testkör Deploy to one.com utan publish för att köra PHP-tester med simulerad Turnstile och e-post. Vid publicering kontrolleras att GET /api/bokning ger 405 med Allow POST efter bytet. Om PHP-konfigurationen saknas ger anropet 503 och jobbet försöker växla tillbaka. Ett positivt svar från mail() bekräftar inte leverans. Gör en riktig provanmälan och kontrollera inkorg, skräppost, svarsadress och kursdatum. Äldre länkar med eventid ska leda till motsvarande kurs eller kalendern.

## Publicera

Kör Deploy to one.com med publish markerat. Jobbet skapar backup-<run>-<attempt> privat med wordpress.tar.gz inklusive dolda filer men exklusive pa-releases, mysql.sql.gz och complete. Arkiv och komprimering kontrolleras. Avbruten backup lämnar aktuell webbplats kvar. Databas och filer kopieras vid olika tidpunkter. Pausa redaktionella ändringar vid första bytet.

Astro laddas upp i pa-releases/<run>-<attempt>. En atomisk ersättning av .htaccess växlar version. Jobbet kontrollerar statiska filer, versionsmarkörer för dynamiska sidor, eventlistan, första tillgängliga detaljsidan och bokningsrutten. Vid fel försöker det återställa föregående regler. Sidcache eller HTML-omskrivning kan ge avvikelse. En avbruten körning eller tappad SSH-anslutning kan kräva manuell rollback.

De fem senaste lyckade Astro-versionerna med backup behålls. Första WordPress-backupen och ursprungliga regler sparas tills de tas bort manuellt. Kontrollera diskutrymme och rensa ofullständiga körningar manuellt. Skydda arkiven eftersom de innehåller personuppgifter och lösenord.

## Återställ

Kör Rollback one.com på main. Välj wordpress eller ett sparat ID, exempelvis 123456789-1 från Active version i loggen. Giltiga ID:n visas även som ok-<ID> i privata katalogen. Återställning kan köras vid HTTP-fel tack vare den sparade markörens kontrollsumma. Om WordPress-kontrollen misslyckas ligger originalreglerna kvar för felsökning.

Rollback växlar enbart webbserverns regler. Den skriver aldrig tillbaka SQL, ändrar inte DNS eller Cloudflare och återställer inte borttagna WordPress-filer. Om originalinstallationen skadats, ta först en färsk kopia och återläs wordpress.tar.gz i en separat katalog. Jämför ändringar innan filer återförs. Importera mysql.sql.gz endast efter separat beslut och avstämning av nya bokningar. Kontrollera cache, länkar och ett riktigt bokningsflöde efter bytet.
