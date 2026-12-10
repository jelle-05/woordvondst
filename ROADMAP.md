# Woordvondst — ideeën en vervolgstappen

Stand 9 december 2026: basisflow, WikiWoordenboek-import (192k lemma's), dagelijks level met XP/sterren en
live op https://woorden.jellebol.nl.

## Gedaan (10 december 2026)

1. **Woord van de dag** — kwam vaak uit het level van dezelfde dag (net geoefend → in één keer geraden); nu liefst een
   geoefend woord dat vandaag niet voorbijkwam. Eigen QWERTY-toetsenbord onderin i.p.v. het telefoontoetsenbord dat
   het raster afdekte; woorden t/m 10 letters. *Nog checken met Jelle of dit was wat er misging.*
2. **Back-ups buiten de VPS** — woordenboek in eigen bestand (`woordenboek.sqlite`); back-up van eigen gegevens ±10 kB,
   60 dagen bewaard; de pc haalt ze dagelijks op naar `D:\Backups\woordvondst` (geplande taak).
3. **Installeerbaar als app (PWA)** — manifest, iconen, service worker, offline-pagina; delen naar Woordvondst
   (`/deel`) met de zin mee naar het bewaarscherm. Statische bestanden met versie in de URL.

4. **Woordpad (Duolingo-achtig)** — wachtrij met 4 nieuwe woorden per dag (instelbaar, met rem bij veel
   herhalingen), eenheden van 8 in willekeurige volgorde, afstuderen bij ≥ 3 weken in beide sporen, korte controles
   daarna. Pad op het startscherm van het level en op `/pad`.

## Wow-ideeën (10 december 2026)

- **Camera op de boekpagina** — tekstherkenning in de browser; markeert bewaarde en waarschijnlijk onbekende woorden.
- **Woordenschat-schatting en jaaroverzicht** — adaptieve test op frequentielijst ("je kent ±41.000 woorden").
- **Hoofdstuk voorbereiden** — plak/deel een hoofdstuk; voorspel onbekende woorden en leer ze vooraf.
- **Hardop oefenen** — Web Speech API (nl-NL) voor uitspraak en antwoorden.
- **Woordweb** — interactieve kaart van je woorden via herkomst en verwantschap.
- **Geheugen in beeld** — vergeetcurve per woord en een "geheugenstand" op het startscherm.

## Eerst oppakken

- Nog leeg: kies uit de lijsten hieronder.

## Studie-ervaring

- **Herkomst en verwante woorden op de kaart** — etymologie ("afgeleid van ketter", "Middelnederlands *lanc* + *moed*"),
  synoniemen en verwante woorden. Data zit al in de kaikki-import, wordt nog niet opgeslagen/getoond.
- **Eigen uitleg stimuleren** — markeer kaarten die nog de formele brontekst hebben; uitnodiging
  "Leg het in je eigen woorden uit" (generation effect).
- **Lastige woorden herkennen** — vaak vergeten → label, voorstel om uitleg te verduidelijken of een ezelsbruggetje toe
  te voegen. Woorden die je in Koppelen verwart samen oefenen.
- **Zelf een zin schrijven** — extra ronde: eigen zin met het woord, vergelijken met de voorbeeldzin, zelf beoordelen.
- **Boeken als verzameling** — per boek de gevonden woorden; een boek-level spelen.
- **Dagdoel instelbaar** — kort (3 min) / normaal (5) / lang (10).
- **Statistieken** — aantal echt gekende woorden, retentie vs. doel (90%), woorden per maand.
- **FSRS-parameters optimaliseren** — na een paar honderd beoordelingen de planning op jouw geheugen afstemmen
  (optimizer van `fsrs`).
- **Uitspraak en lettergrepen** — ket·te·rij, met audio uit WikiWoordenboek.

## UI

- **Vegen bij ophalen** — rechts = Wist ik, links = Opnieuw, met korte trilling.
- **Lettergrootte-instelling** en optionele **avond-/leesmodus** (standaard blijft licht).
- **Kalender en reeks op het startscherm**, niet alleen na afronden.
- **Mijn woorden sorteren/filteren** op beheersing, boek of "lastig".

## Techniek en onderhoud

- **Woordenboek maandelijks bijwerken** — systemd-timer die de kaikki-dump downloadt en `import-wiktionary` draait.
- **Exporteren** — CSV of Anki-deck.
- **Slimmere meerkeuze-afleiders** — woorden uit hetzelfde onderwerp/register; zinvoller zodra de lijst groeit.
- **Eén bron van waarheid** — lokaal en live zijn losse databases; voortaan live gebruiken
  (overzetten kan met `tools/transfer_cards.py`).

## Bewust geparkeerd

- **Lokale AI voor makkelijkere uitleg** — VPS te klein (2 cores, 1,5 GB vrij). Haalbaar via de pc (RTX 5060):
  vooraf makkelijke uitleg genereren met Ollama (bv. Gemma 3 4B) en naar de VPS sturen.
