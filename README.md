# Woordvondst

Persoonlijke webapp voor woorden die je tijdens het lezen tegenkomt: opzoeken, bewaren met je eigen uitleg en boekzin,
en oefenen met spaced repetition (FSRS, 90% gewenste retentie). Flask + SQLite, geen externe diensten tijdens gebruik.

Zie `PROJECT_BRIEF.md` voor de opdracht en de ontwerpkeuzes hieronder.

## Lokaal starten (Windows / PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python -c "import secrets; print(secrets.token_hex(32))"   # -> WOORDVONDST_SECRET_KEY in .env
.\.venv\Scripts\flask --app woordvondst hash-password                      # -> WOORDVONDST_PASSWORD_HASH in .env (tussen '...')
.\.venv\Scripts\flask --app woordvondst run --host 0.0.0.0                 # http://localhost:5000
```

- Je eigen gegevens komen in `instance/woordvondst.sqlite`, het woordenboek in een apart bestand
  `instance/woordenboek.sqlite` (gekoppeld met `ATTACH`). De demoset (`data/demo_dictionary.json`) wordt bij de eerste
  start automatisch geïmporteerd. Een oude database met het woordenboek erin wordt bij het opstarten vanzelf gesplitst.
- Op je telefoon (zelfde wifi): `http://<ip-van-je-pc>:5000`.
- Nieuwe kaarten verschijnen de dag na het bewaren in **Vandaag**. Direct proberen: op het lege Vandaag-scherm
  **Toch nu oefenen**, of `flask --app woordvondst demo-cards` zet vijf demowoorden klaar die nu al aan de beurt zijn.
- Tests: `.\.venv\Scripts\python -m pytest -q`

## Hoe het werkt

| Scherm | Wat |
|---|---|
| **Opzoeken** | Zoeken op lemma of verbogen vorm (`ketterijen` → `ketterij`), suggesties tijdens typen, kies de betekenis die past. Niet gevonden → zelf een kaart maken. |
| **Bewaren** | Brondefinitie staat vooringevuld als *Mijn uitleg* (aanpasbaar); de originele brontekst blijft apart bewaard. Boek (onthoudt het vorige), boekzin, en tik het woord in de zin aan zoals het daar staat. Al bewaard → bestaande kaart openen of bewust een tweede betekenis bewaren. |
| **Start** (`/`) | De startpagina: begroeting, de mix van het level van vandaag, **Start level**, snel een woord opzoeken en je pad. |
| **Level** | Ophalen, koppelen, omgekeerd, invulzin, woord van de dag. Nieuwe woorden de eerste 3 oefendagen als **meerkeuze** (kennismaken; goed = Hard), daarna open vraag: zelf ophalen, **Toon betekenis** → **Wist ik / Opnieuw**, of **Toon opties** als hint. |
| **Mijn woorden** | Zoeken in woord, uitleg, boek en zin; kaart openen en bewerken. Bewerken raakt planning en geschiedenis niet. |

### Woordpad: wachtrij → actief → afgestudeerd

- **Wachtrij**: bewaarde woorden wachten tot ze instromen. Op een kaart kun je *voorrang* geven.
- **Instroom**: het eerste level van de dag haalt er maximaal 4 uit (instelbaar op `/pad`), in willekeurige volgorde.
  **Rem**: een level heeft maximaal 16 ophaalvragen; staan er al veel herhalingen klaar, dan komen er minder nieuwe bij.
- **Herhalingen** gaan op volgorde van "het eerst vergeten" (laagste FSRS-retrievability); wat niet past schuift door.
- **Afstuderen**: als de FSRS-stabiliteit van *beide* sporen (betekenis en zelf gebruiken) ≥ 21 dagen is. Daarna
  komt een woord hooguit als korte **controle** terug (max. 2 per dag); vergeten → terug op het pad.
- **Eenheden** van 8 woorden, gevuld in volgorde van instroom; een eenheid is klaar (kroon) als alle woorden
  afgestudeerd zijn. Het pad staat op het startscherm van het level, na afloop en op `/pad`.
- Bij de overstap (eenmalig, `ensure_path_setup`) werden woorden die al geoefend waren actief; de rest ging de wachtrij in.

### Als app installeren (PWA)

Open https://woorden.jellebol.nl in Chrome op Android → menu → **App installeren** (iPhone: Safari → Deel →
**Zet op beginscherm**). De app opent schermvullend; css/js/fonts komen uit de cache van de service worker (`/sw.js`),
pagina's en je gegevens altijd van de server. Zonder internet zie je een nette offline-pagina.

**Delen naar Woordvondst** (Android, na installeren): selecteer tekst in je e-reader of browser → Delen →
*Woordvondst*. Eén woord opent direct het zoekresultaat; bij een zin tik je het woord aan dat je wilt bewaren, en de zin
staat daarna al ingevuld als boekzin. Statische bestanden krijgen `?v=<hash>` in de URL, zodat een deploy meteen
doorkomt. Iconen opnieuw maken: `powershell -File tools\make_icons.ps1`.

### Planning (FSRS)

| Wat je doet | FSRS-rating | Effect |
|---|---|---|
| Zelf opgehaald + **Wist ik** | Good | normaal interval |
| **Opnieuw** | Again | komt na ±10 minuten terug in dezelfde sessie, daarna kort interval |
| Goed gekozen na **Toon opties** | Hard | geslaagd, maar duidelijk korter interval: herkennen ≠ zelf ophalen |
| Fout gekozen, **Ik weet het niet** na opties, of **Gegokt** | Again | als vergeten |

Nieuwe kaarten komen de dag na het bewaren voor het eerst terug (een korte pauze maakt het eerste ophalen nuttiger).
Er is geen verplicht meerkeuzetraject: de hint is altijd optioneel.

### Meerkeuze zonder AI

1. Handmatig vastgezette afleiders op de kaart (de demoset heeft gecontroleerde opties per betekenis).
2. Anders automatisch: definities van andere woorden met dezelfde woordsoort, eerst uit je eigen kaarten, dan uit het
   woordenboek. Uitgesloten: hetzelfde woord, synoniemen volgens de bron, definities die veel inhoudswoorden delen met
   het juiste antwoord, en sterk afwijkende lengtes.
3. Geen drie veilige afleiders → geen **Toon opties**, alleen de open vraag.

### Boekzin en invulzinnen (volgende stap)

Bij het bewaren tik je het woord aan zoals het in de zin staat (`sentence_form`). Daardoor is de uitsparing altijd
correct, ook bij verbogen vormen. Invulzinnen worden een aparte "gebruik"-kaart met een eigen FSRS-planning, naast de
"betekenis"-kaart; het antwoord wordt goedgerekend tegen lemma + alle vormen uit het woordenboek + eigen varianten.

## Woordenboek

**Bron:** het Nederlandstalige WikiWoordenboek (nl.wiktionary.org), via de wiktextract-extractie van
[kaikki.org](https://kaikki.org/nlwiktionary/rawdata.html) (`raw-wiktextract-data.jsonl.gz`, ±130 MB, maandelijks
bijgewerkt). Licentie **CC BY-SA 4.0**: bij elke definitie staan bron en link naar de pagina, en op het zoekscherm de
licentie. Voor persoonlijk gebruik is dat voldoende; deel je je eigen kaarten ooit, dan vallen aangepaste definities
onder dezelfde licentie.

```bash
curl -LO https://kaikki.org/nlwiktionary/raw-wiktextract-data.jsonl.gz
flask --app woordvondst import-wiktionary raw-wiktextract-data.jsonl.gz     # ±20 s, vervangt het woordenboek
```

Resultaat (dump okt 2026): **192.000 lemma's, 235.000 betekenissen, 686.000 zoekvormen**, `woordenboek.sqlite` ±115 MB.

- **Verbogen vormen**: verwijspagina's (`dweepte` → `dwepen`, `ketterijen` → `ketterij`) en vervoegingstabellen worden
  zoekvormen. Een vorm kan naar meerdere lemma's wijzen (`gelaten` → *gelaten*, *gelaat*, *laten*).
- **Labels**: tags als *verouderd*, *figuurlijk*, *pejoratief*, *vulgair*, *scheldwoord*, *Belgisch-Nederlands* worden
  getoond. Vakgebieden (zoals "zangvogels") niet.
- **Formele definities**: de brontekst wordt licht opgeschoond (hoofdletter, punt, redactie-opmerkingen weg) en staat
  vooringevuld als *Mijn uitleg*; jij herschrijft hem in je eigen woorden. De originele brontekst blijft bewaard.
  Constructies staan als `~ met …` (de tilde is het woord zelf).
- **Ontbrekend**: zeldzame of oude woorden ontbreken soms of hebben alleen een synoniem als definitie ("Afvallige.").
  Dan maak je zelf een kaart of verduidelijk je de uitleg.
- Je kaarten bewaren een eigen kopie van de definitie; een nieuwe import raakt ze niet. Na een import worden kaarten
  opnieuw aan hun betekenis gekoppeld via woord + oorspronkelijke brondefinitie (voor de voorbeeldzin en afleiders).
- De handgeschreven demoset (`data/demo_dictionary.json`) wordt alleen gebruikt zolang er nog geen woordenboek is.

## Deploy op de VPS (Apache + certbot, systemd)

Op de server draait Apache op 80/443 met losse vhosts per subdomein en Let's Encrypt via certbot (zoals
`ideeen.jellebol.nl`). Woordvondst draait als systemd-service (gunicorn op `127.0.0.1:8095`) achter een Apache-proxy.
Geen Docker nodig.

**1. Eenmalig op de server**

```bash
adduser --system --group --home /opt/woordvondst woordvondst
mkdir -p /opt/woordvondst/{app/instance,data,backups}
python3 -m venv /opt/woordvondst/venv
```

**2. Code kopiëren**: `.\deploy\deploy.ps1` (vanaf Windows). Pakt de code in zonder `.venv`, `instance`, `.env` en
`data/raw`, maakt eerst een back-up, zet de code in `/opt/woordvondst/app` (vorige versie blijft als `app.old`),
installeert dependencies, draait databasemigraties één keer met de service gestopt (`deploy/migrate.sh`) en start de
service weer.

**3. Configuratie** in `/etc/woordvondst.env` (rechten `600`, eigenaar root; systemd leest hem als root):

```
WOORDVONDST_SECRET_KEY=<lange willekeurige string>
WOORDVONDST_PASSWORD_HASH=<uitvoer van hash-password, zonder aanhalingstekens>
WOORDVONDST_SECURE_COOKIE=1
WOORDVONDST_DB=/opt/woordvondst/data/woordvondst.sqlite
```

**4. Service en back-up activeren**

```bash
cp /opt/woordvondst/app/deploy/woordvondst*.{service,timer} /etc/systemd/system/
chmod +x /opt/woordvondst/app/deploy/backup.sh
systemctl daemon-reload
systemctl enable --now woordvondst woordvondst-backup.timer
curl -I http://127.0.0.1:8095/login
```

**5. Woordenboek importeren** (eenmalig, en later om bij te werken):

```bash
cd /opt/woordvondst && curl -sLo data/raw-wiktextract-data.jsonl.gz https://kaikki.org/nlwiktionary/raw-wiktextract-data.jsonl.gz
cd app && sudo -u woordvondst env $(cat /etc/woordvondst.env | xargs) ../venv/bin/flask --app woordvondst import-wiktionary ../data/raw-wiktextract-data.jsonl.gz
```

**6. Apache + HTTPS voor `woorden.jellebol.nl`**

1. DNS (bij Webawere): A-record `woorden` → `82.165.48.35`.
2. `cp app/deploy/apache-woorden.conf /etc/apache2/sites-available/woorden.conf && a2ensite woorden && systemctl reload apache2`
3. `certbot --apache -d woorden.jellebol.nl --redirect` (maakt `woorden-le-ssl.conf`; vernieuwt automatisch).

**Updaten**: `.\deploy\deploy.ps1`. De database staat in `/opt/woordvondst/data` en wordt niet overschreven.

## Back-ups

- Automatisch: elke nacht om 03:15 een consistente, gecontroleerde kopie (`sqlite3 .backup` + `integrity_check`) van
  je eigen gegevens als `/opt/woordvondst/backups/woordvondst-JJJJ-MM-DD.sqlite.gz` (±10 kB); 60 dagen bewaard.
  Het woordenboek zit er niet in: dat bouw je opnieuw op met `import-wiktionary` (stap 5).
- Handmatig: `sudo -u woordvondst /opt/woordvondst/app/deploy/backup.sh`
- **Op de pc**: de geplande taak *Woordvondst back-ups ophalen* draait `deploy\pull-backups.ps1` elke dag om 12:30
  (of zodra de pc aan is) en zet nieuwe back-ups in `D:\Backups\woordvondst` (log: `ophalen.log`). Handmatig:
  `.\deploy\pull-backups.ps1`; taak opnieuw aanmaken: `.\deploy\pull-backups.ps1 -Install`.

**Terugzetten**

```bash
systemctl stop woordvondst
cp /opt/woordvondst/data/woordvondst.sqlite /opt/woordvondst/data/woordvondst.sqlite.voor-herstel
gunzip -c /opt/woordvondst/backups/woordvondst-JJJJ-MM-DD.sqlite.gz > /opt/woordvondst/data/woordvondst.sqlite
rm -f /opt/woordvondst/data/woordvondst.sqlite-wal /opt/woordvondst/data/woordvondst.sqlite-shm
chown woordvondst: /opt/woordvondst/data/woordvondst.sqlite
systemctl start woordvondst
```
