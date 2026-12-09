# Woordvondst

**Repo:** `woordvondst`  
**Product:** Een Nederlandstalige webapp voor woorden die ik tijdens het lezen tegenkom. Ik wil ze snel begrijpen, bewaren en later uit mijn hoofd kunnen uitleggen of gebruiken.

## Opdracht voor Claude Code

Lees deze briefing en bekijk de repo. Geef eerst een kort voorstel voor de gebruikersflow, woordenboekbron en technische opzet. Beantwoord de open ontwerpvragen onderaan met je advies en stel mij alleen vragen als mijn antwoord het ontwerp wezenlijk verandert. Gebruik voor omkeerbare keuzes een redelijke aanname en benoem die. Bouw na afstemming eerst de volledige basisflow met een kleine demonstratieset, zodat we die op mobiel kunnen proberen voordat we een groot woordenboek importeren.

## Wat de eerste versie moet kunnen

### 1. Opzoeken en bewaren

- Ik zoek tijdens het lezen een Nederlands woord op en zie direct de gevonden betekenissen. Bij meerdere betekenissen kies ik de betekenis die in mijn boek past.
- De uitleg is helder en volwassen. **Ketterij** kan bijvoorbeeld worden uitgelegd als: “Een geloofsopvatting die ingaat tegen wat een kerk of geloofsgemeenschap officieel leert.”
- Toon relevante labels zoals *verouderd* of *beledigend* wanneer de bron ze levert. Bewaar de bron bij geïmporteerde definities.
- Ik kan de definitie aanpassen en optioneel een boeknaam en boekzin toevoegen. Ontbreekt het woord in het woordenboek, dan kan ik zelf een kaart maken.
- Als een woord al is opgeslagen, kan ik de bestaande kaart openen of bewust een tweede betekenis bewaren.

### 2. Oefenen en herhalen

- Open **Vandaag** en toon één kaart tegelijk. Vraag bij een woord eerst om de betekenis uit het hoofd op te halen. Typen mag, maar ik kan het antwoord ook in gedachten formuleren.
- Via **Toon opties** krijg ik een hint met vier keuzes waarvan precies één juist is. Gebruik geloofwaardige afleiders en vermijd synoniemen of meerdere juiste antwoorden. Bied de meerkeuzeoptie alleen aan als er drie geschikte afleiders zijn. Lever voor de demonstratieset handmatig gecontroleerde opties.
- Toon na mijn antwoord direct de betekenis en eventueel mijn boekzin. Open definities beoordeel ik zelf met **Wist ik** of **Opnieuw**. Een juiste keuze na een hint telt niet als zelfstandig opgehaald. Leg uit hoe je dat in de planning verwerkt.
- Laat de app de volgende herhaling bepalen op basis van mijn resultaat. Gebruik FSRS als uitgangspunt, met 90% gewenste retentie. Vermijd een verplicht traject van vier dagen meerkeuze. Bewaar voortgang en oefengeschiedenis na een herstart.
- Voeg als volgende uitbreiding invulzinnen toe. Voorbeeld: “De kerk veroordeelde zijn afwijkende geloofsopvattingen als ___.” Controleer het ingevulde woord aan de hand van opgeslagen varianten. Een vrije zin kan ik vergelijken met een voorbeeld en zelf beoordelen.

### 3. Mijn woorden

- Doorzoek opgeslagen woorden en open of bewerk een kaart met de bijbehorende betekenis, bron, boekzin en eerstvolgende oefendatum.
- Bewerkingen zoals het verduidelijken van de definitie moeten mijn bestaande oefengeschiedenis behouden.

## Ontwerp en techniek

- Drie schermen: **Opzoeken**, **Vandaag**, **Mijn woorden**. Ontwerp eerst voor een telefoon en zorg dat het ook op desktop prettig werkt.
- Denk aan een rustige leesomgeving met een warme lichte achtergrond, een seriflettertype voor het woord en goed leesbare bediening. Maak de hoofdactie duidelijk en geef de quiz voldoende ruimte voor bediening met één hand.
- Eén persoonlijke gebruiker op mijn VPS. Voorgestelde stack: Flask, server-rendered HTML, CSS, beperkte JavaScript, SQLite en de Python-bibliotheek `fsrs`. Motiveer eventuele afwijkingen.
- Geen AI, betaalde API of externe dienst nodig tijdens normaal gebruik. Claude Code helpt bij de bouw. Woordenboekdata en herhaalplanning draaien op de VPS. Een eenmalige import of periodieke update mag een download vereisen.
- Onderzoek Nederlandstalig WikiWoordenboek als bron. Controleer of de gekozen export Nederlandse definities, woordsoorten en beschikbare gebruikslabels bevat. Controleer herkomst, licentie, naamsvermelding en voorwaarden voor hergebruik. Maak duidelijk hoe je omgaat met formele of ontbrekende definities.
- Voorzie een persoonlijke login voordat de app publiek bereikbaar is. Documenteer hoe ik lokaal start en welke stappen nodig zijn voor VPS-deploy, HTTPS en het maken en terugzetten van een SQLite-back-up. Stem de deploy af op wat er al op mijn VPS draait.

## Open vragen voor Claude

1. **Woordenboek:** Welke concrete download of importbron raad je aan? Hoe goed werkt die voor Nederlandse definities, verbogen vormen en oudere of zeldzame woorden? Hoe groot is de import ongeveer?
2. **Uitleg:** Hoe kunnen we zonder AI snel tot een bruikbare, heldere uitleg komen als de bron ingewikkeld is? Hoe zou je de brondefinitie en mijn eigen uitleg in de interface tonen?
3. **Meerkeuze:** Hoe genereer of selecteer je drie geloofwaardige afleiders zonder AI? Welke gevallen vragen om handmatige opties of een open vraag?
4. **Leerplanning:** Hoe behandel je zelfstandig opgehaalde antwoorden, een goed antwoord na een hint en vergeten woorden in FSRS? Wanneer laat je een nieuwe kaart voor het eerst terugkomen?
5. **Boekcontext:** Hoe maak je van mijn opgeslagen boekzin een betrouwbare invulvraag, ook als het woord in de tekst een vervoegde of verbogen vorm heeft? Zou je woordbetekenis en actief woordgebruik apart bijhouden?
6. **VPS:** Welke gegevens heb je daadwerkelijk nodig over mijn VPS en bestaande webserver voordat we de deployment kunnen kiezen? Is Docker Compose of een gewone service in mijn situatie eenvoudiger te beheren?

## Wanneer de eerste versie klaar is

Ik kan op mobiel **ketterij** opzoeken, de betekenis aanpassen, een boekzin opslaan en het woord later oefenen. Ik kan vier opties opvragen of mijn eigen antwoord vergelijken met de definitie. De app onthoudt het resultaat en toont het woord opnieuw wanneer het aan de beurt is. Ik kan ook een ontbrekend woord handmatig toevoegen. De demonstratie blijft werken zonder externe API en mijn woorden en voortgang blijven behouden na een herstart.

## Achtergrond

- [Karpicke & Roediger – The Critical Importance of Retrieval for Learning](https://pubmed.ncbi.nlm.nih.gov/18276894/)
- [Rawson & Dunlosky e.a. – Successive Relearning](https://doi.org/10.1177/09637214221100484)
- [FSRS voor Python](https://pypi.org/project/fsrs/)
- [Nederlandstalig WikiWoordenboek](https://nl.wiktionary.org/)
