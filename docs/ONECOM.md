# Publicera Astro på one.com

Efter merge till main, skapa miljön onecom under Settings → Environments i GitHub.
Begränsa den till main. Aktivera SFTP under SSH & SFTP på one.com.
Använd gärna en separat testdomän med egen tom webbrot först.

## Environment variables

- SITE_URL är den exakta HTTPS-adressen utan avslutande snedstreck, t.ex. https://pulsanalys.se. Använd den slutliga adressen efter eventuella omdirigeringar.
- SFTP_HOST är servernamnet från one.com, port 22.
- SFTP_ROOT är webbrotens absoluta sökväg i SFTP. Kontrollera sökvägen via en SFTP-klient. File Manager kan visa en annan rot.
- PUBLIC_STAGING ska vara true under test och false för indexering vid lansering.
- PUBLIC_TURNSTILE_SITE_KEY är den publika nyckeln för rätt domän.
- Lämna APPROVED_URL tom tills webbplatsen är redo.

## Environment secrets

Spara SFTP_USER och SFTP_PASSWORD enbart som hemligheter.
SFTP_KNOWN_HOST ska innehålla en hel verifierad OpenSSH-rad med värdnamn, nyckeltyp och publik nyckel.
Kontrollera fingeravtrycket med one.com via en betrodd kanal innan du sparar raden.

## Kontroll och publicering

1. Kör openssl rand -hex 16 lokalt. Lägg resultatet som enda raden i onecom-target.txt i målkatalogen via File Manager. Använd ett nytt värde per katalog. Filen är offentlig och ska ligga kvar.
2. Välj Actions → one.com SFTP → Run workflow på main. Lämna publish avmarkerad. Kontrollen läser filen via både HTTPS och SFTP utan att följa omdirigeringar. Den testar inte skrivbehörighet.
3. Ta backup av befintliga filer och eventuell databas. Flytta undan gammal webbplats efter backup inför bytet. Kontrollera index.php, .htaccess, underdomäner och eventuella delade mappar.
4. Innan skarp drift måste /api/bokning, kursdata och äldre bokningslänkar hanteras separat. Behåll exempelvis Cloudflare Worker med aktuella eventdata och rätt routes på domänen. Verifiera Turnstile och e-post. Översätt _headers och _redirects till serverregler och kontrollera 404-sidan. Dessa Cloudflare-filer laddas inte upp.
5. Sätt APPROVED_URL till exakt SITE_URL. Kör igen med publish markerad. Testa först på testdomänen att servern stöder OpenSSH posix-rename. Filer byts en i taget med startsidan sist. Samma filnamn skrivs över, gamla filer raderas inte och en avbruten körning kan lämna blandade versioner. Återställ från backup vid behov.
6. Kontrollera startsida, svenska och engelska sidor, bilder, gamla länkar, robots.txt och en riktig testbokning. Töm APPROVED_URL för att spärra nya uppladdningar.
