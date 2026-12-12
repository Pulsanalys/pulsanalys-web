# Pulsanalys.se på one.com

Båda arbetsflödena startas manuellt på main och delar samma kö. Ingen publicering vid push.

## Första körningen

1. Skapa miljön onecom under Settings → Environments. Begränsa den till main. Sätt SFTP_ROOT till /customers/f/3/1/cohcslez0/webroots/www. Kontrollera att samma absoluta sökväg fungerar i SSH och SFTP.
2. Ange SFTP_USER, SFTP_PASSWORD och SFTP_KNOWN_HOST som secrets. Den sista ska vara en verifierad hel known_hosts-rad med värdnamn, algoritm och nyckel. Standardvärden är ssh.cohcslez0.service.one och port 22. Behåll onecom-target.txt med samma 32 hextecken även efter lansering.
3. Kör Deploy to one.com utan publish. Testet jämför markören över SFTP och HTTPS. Det testar varken skrivrättigheter, SSH-kommandon eller databasexport.
4. Kontrollera ledigt utrymme för minst sex fullständiga kopior plus temporära filer och nya versioner. Ta även en oberoende kopia utanför kontot. Privat lagring för backup är /home/cohcslez0_ssh/.pulsanalys med behörighet 700. Säkerställ att den är beständig och inte är åtkomlig via webben.
5. SSH behöver tar, gzip, grep och antingen fungerande WP-CLI med wp db export eller mysqldump. Utan WP-CLI behövs secret ONECOM_DB_NAME samt en privat ~/.pulsanalys.cnf med behörighet 600 och sektionen [client] med host, user och password för WordPress-databasen. Lägg aldrig databasuppgifter i repot. Kontrollera att rätt databas valts. Exporten kontrollerar att options och posts finns. Öva återläsning i en separat databas före lansering.
6. Före lansering måste one.com stödja posix-rename, .htaccess, DirectoryIndex, ErrorDocument och mod_rewrite med END. Prova reglerna i en isolerad miljö. Kontrollera befintliga regler för HTTPS, Wordfence och andra appar. Under Astro ersätts hela rotens .htaccess. WordPress, administrationen, events och system-uploads finns kvar på disk men nås normalt inte via webbplatsen. Granska beroenden och skydda kvarvarande PHP-filer. Översätt _headers och _redirects separat före lansering.
7. Konfigurera Cloudflare Worker separat för /api/bokning och äldre bokningslänkar. Synkronisera eventdata, verifiera Turnstile och gör en riktig testbokning. GET /api/bokning ska ge 405 med Allow POST. Detta bevisar inte e-postleverans. Sätt PUBLIC_TURNSTILE_SITE_KEY och PUBLIC_STAGING=false. Sätt APPROVED_URL till https://pulsanalys.se först när allt är klart. Behåll värdet för manuell rollback.

## Publicera

Kör Deploy to one.com med publish markerat. Jobbet skapar backup-<run>-<attempt> privat med wordpress.tar.gz inklusive dolda filer men exklusive pa-releases, mysql.sql.gz och complete. Arkiv och komprimering kontrolleras. Avbruten backup lämnar aktuell webbplats kvar. Databas och filer kopieras vid olika tidpunkter. Pausa redaktionella ändringar vid första bytet.

Astro laddas upp i pa-releases/<run>-<attempt>. En atomisk ersättning av .htaccess växlar version. Jobbet jämför startsidan, engelska sidan, kurskalendern och eventdata med uppladdade filer och kontrollerar bokningsrutten. Vid fel försöker det återställa föregående regler. Sidcache eller HTML-omskrivning kan ge avvikelse. En avbruten körning eller tappad SSH-anslutning kan kräva manuell rollback.

De fem senaste lyckade Astro-versionerna med backup behålls. Första WordPress-backupen och ursprungliga regler sparas tills de tas bort manuellt. Kontrollera diskutrymme och rensa ofullständiga körningar manuellt. Skydda arkiven eftersom de innehåller personuppgifter och lösenord.

## Återställ

Kör Rollback one.com på main. Välj wordpress eller ett sparat ID, exempelvis 123456789-1 från Active version i loggen. Giltiga ID:n visas även som ok-<ID> i privata katalogen. Återställning kan köras vid HTTP-fel tack vare den sparade markörens kontrollsumma. Om WordPress-kontrollen misslyckas ligger originalreglerna kvar för felsökning.

Rollback växlar enbart webbserverns regler. Den skriver aldrig tillbaka SQL, ändrar inte DNS eller Cloudflare och återställer inte borttagna WordPress-filer. Om originalinstallationen skadats, ta först en färsk kopia och återläs wordpress.tar.gz i en separat katalog. Jämför ändringar innan filer återförs. Importera mysql.sql.gz endast efter separat beslut och avstämning av nya bokningar. Kontrollera cache, länkar och ett riktigt bokningsflöde efter bytet.
