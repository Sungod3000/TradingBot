# Trading Research Workbench

> 🇬🇧 English version: [README.en.md](README.en.md)

**Eine schlanke, lokal laufende Umgebung für Aktien-Research — im Prinzip ein
vereinfachtes, quelloffenes TradingView für den eigenen PC.**

Kerzencharts, technische Indikatoren, Backtests von Handelsstrategien,
Nachrichten-Stimmung und KI-Kursprognosen — alles in einer Oberfläche im
Browser, alles auf deinem Rechner. Keine Anmeldung, kein Abo, kein API-Schlüssel
nötig.

Gebaut mit Streamlit (Oberfläche), Plotly (Charts), Backtrader (Backtests) und
SQLite (lokaler Zwischenspeicher). Der Code ist bewusst **verständlich,
hackbar und für Einsteiger nachvollziehbar** gehalten.

![Trading Research Workbench](docs/screenshot.png)

> ⚠️ **Wichtiger Hinweis:** Dieses Projekt ist eine Lern- und Forschungsumgebung.
> Es ist keine Anlageberatung, handelt nicht automatisch und ist nicht mit einem
> Broker verbunden. Kursprognosen von KI-Modellen sind interessant zum
> Experimentieren — aber keine Grundlage für echte Kaufentscheidungen.

---

## Was das Programm kann

Die Oberfläche besteht aus drei Reitern (Tabs), die sich eine gemeinsame
Seitenleiste für die Eingaben teilen.

### 📈 Chart-Tab

- Beliebiges Wertpapier auswählen — Aktien, ETFs, Indizes und Kryptowährungen,
  alles was Yahoo Finance kennt (z. B. `AAPL`, `SPY`, `BTC-USD`).
- Historische Kursdaten herunterladen; sie werden lokal in einer SQLite-Datei
  zwischengespeichert, damit der zweite Aufruf sofort geht.
- Technische Indikatoren zuschalten: SMA, EMA, RSI, MACD, Bollinger-Bänder,
  Momentum, Stochastik, ATR — Overlays direkt auf den Kerzen, Oszillatoren in
  eigenen Unterfenstern.
- Regelbasierte Strategien testen (SMA-Kreuzung, RSI-Rückkehr, MACD-Kreuzung).
- Ein- und Ausstiege werden als Dreiecke direkt in den Chart gezeichnet, dazu
  gibt es Rendite, Sharpe-Verhältnis, maximalen Rückgang, Trefferquote und eine
  vollständige Liste aller Trades.

### 📰 Signale-Tab

- Alternative Datenquellen zu selbst definierten Stichwortgruppen (festgelegt in
  `config.json`): Google-Trends-Suchinteresse (über `pytrends`) und
  Nachrichtenartikel (GDELT 2.0).
- Die Stimmung der Nachrichten wird **lokal** von einem Sprachmodell über Ollama
  bewertet (Standard: `llama3.2:3b`). Ergebnisse werden zwischengespeichert.

### 🔮 Prognose-Tab

- Auswahl eines KI-Zeitreihenmodells:
  - **Kronos** (NeoQuasar/Kronos-small) — ein auf Kerzendaten trainiertes Modell
  - **TimesFM 2.5** (google/timesfm-2.5-200m) — Googles Zeitreihen-Modell
  - **Naive-Drift** — eine einfache Basislinie zum Gegenrechnen
- Die Modellgewichte werden beim ersten Gebrauch von HuggingFace geladen
  (ca. 100 MB für Kronos, ca. 800 MB für TimesFM) und danach zwischengespeichert.
- **Vorhersage** zeichnet eine Prognose mit Unsicherheitsband über den bisherigen
  Kursverlauf.
- **Walk-Forward-Backtest** schiebt ein Trainings-/Testfenster durch die
  Vergangenheit und misst MAE, RMSE, MAPE und Richtungstrefferquote.

> Die KI-Modelle sind **optional**. Ohne sie funktioniert alles andere ganz
> normal; im Prognose-Tab bleibt dann die Naive-Drift-Basislinie übrig.

---

# 🚀 Installation — Schritt für Schritt

Diese Anleitung ist für **Windows 10/11** und setzt **keinerlei
Programmierkenntnisse** voraus. Du musst nichts kompilieren, kein Anaconda/Conda
installieren und keine Systembibliotheken einrichten.

**Zwingend nötig ist nur Python.** Alles Weitere erledigt die mitgelieferte
`install.bat`.

### Die Reihenfolge im Überblick

Arbeite die Schritte einfach von oben nach unten ab.

| # | Schritt | Nötig? | Dauer |
|---|---|---|---|
| **1** | [Visual Studio Code](#schritt-1-visual-studio-code-installieren) | empfohlen | ~3 Min. |
| **2** | [Python](#schritt-2-python-installieren) | **zwingend** | ~3 Min. |
| **3** | [Projekt herunterladen](#schritt-3-das-projekt-herunterladen) | **zwingend** | ~2 Min. |
| **4** | [`install.bat` ausführen](#schritt-4-installbat-ausführen) | **zwingend** | ~5 Min. |
| **5** | [Programm starten](#schritt-5-das-programm-starten) | **zwingend** | sofort |
| **6** | [Git — für einfache Updates](#schritt-6-git-installieren--für-einfache-updates) | optional | ~5 Min. |
| **7** | [Ollama — für Nachrichten-Stimmung](#schritt-7-ollama--für-die-nachrichten-stimmung) | optional | ~5 Min. |
| **8** | [KI-Prognosemodelle](#schritt-8-die-ki-prognosemodelle) | optional | 10–30 Min. |

**Nach Schritt 5 läuft das Programm bereits vollständig.** Die Schritte 6 bis 8
schalten Komfort und Zusatzfunktionen frei und können jederzeit später kommen.

Für die Schritte 1–5 rechne mit etwa **10–15 Minuten**, das meiste davon
Wartezeit beim Herunterladen.

---

## Schritt 1: Visual Studio Code installieren

*Empfohlen, aber nicht zwingend — überspringen geht.*

VS Code ist ein kostenloser Text-Editor für Programmcode. Zwei Gründe, warum er
gleich am Anfang steht:

1. Du willst früher oder später in `config.json` schauen (Standard-Wertpapier,
   Zeiträume, Startkapital …). Der Windows-Editor stellt solche Dateien
   unübersichtlich dar, VS Code färbt sie ein und zeigt Fehler an.
2. Der **Git-Installer in Schritt 6 fragt nach einem Editor** — wenn VS Code
   schon da ist, hast du dort die bequeme Antwort parat.

### ➡️ [Visual Studio Code herunterladen (Windows)](https://code.visualstudio.com/sha/download?build=stable&os=win32-x64-user)

Oder über die reguläre Seite: https://code.visualstudio.com/download

**Installation:**

1. Heruntergeladene `.exe` doppelklicken.
2. Lizenz annehmen, **Weiter**.
3. Bei den Zusatzaufgaben empfehle ich diese Haken:
   ```
   ☑ "Mit Code öffnen"-Aktion zum Kontextmenü von Windows-Explorer-Dateien hinzufügen
   ☑ "Mit Code öffnen"-Aktion zum Kontextmenü von Windows-Explorer-Verzeichnissen hinzufügen
   ☑ Zu PATH hinzufügen
   ```
   Damit kannst du jeden Ordner per Rechtsklick → **„Mit Code öffnen"** öffnen.
4. **Installieren**, dann **Fertigstellen**.

**Empfohlene Erweiterung für Python:**

1. VS Code öffnen.
2. Links in der Leiste auf das Symbol mit den vier Quadraten klicken
   (Erweiterungen) — oder `Strg + Umschalt + X`.
3. Oben `Python` eintippen.
4. Bei der Erweiterung **„Python" von Microsoft** auf **Install** klicken.

> Das Projekt selbst lädst du erst in Schritt 3 herunter. Danach kannst du den
> Ordner `TradingBot` jederzeit per Rechtsklick → **„Mit Code öffnen"**
> aufmachen. Die interessanteste Datei zum Anpassen ist `config.json` — dort
> stehen Standard-Wertpapier, Zeiträume, Indikator-Einstellungen, Startkapital
> für Backtests und die Stichwortgruppen für den Signale-Tab.

---

## Schritt 2: Python installieren

### Welche Version?

👉 **Empfohlen: Python 3.13.14**

**Direkter Download-Link (Windows, 64-Bit — das haben über 99 % aller PCs):**

### ➡️ [python-3.13.14-amd64.exe herunterladen](https://www.python.org/ftp/python/3.13.14/python-3.13.14-amd64.exe)

<sub>Falls du ein Windows-Gerät mit ARM-Prozessor hast (z. B. Surface Pro X oder ein
Snapdragon-Notebook): [python-3.13.14-arm64.exe](https://www.python.org/ftp/python/3.13.14/python-3.13.14-arm64.exe)</sub>

**Warum genau 3.13 und nicht die allerneueste Version?**
Genau diese Version ist mit diesem Projekt vollständig getestet worden. Python
3.14 gibt es zwar schon und es würde voraussichtlich auch laufen — aber bei ganz
frischen Python-Versionen hinken manche Zusatzpakete ein paar Monate hinterher.
3.13 ist der „langweilige, zuverlässige" Stand, und genau den willst du hier.
Ältere Versionen als 3.10 funktionieren **nicht**.

### Die Installation — und die eine Sache, die man nicht vergessen darf

1. Lade die Datei über den Link oben herunter und **doppelklicke** sie.

2. 🛑 **STOPP — das ist der wichtigste Moment der ganzen Anleitung.**

   Ganz **unten** im ersten Fenster des Installers sind zwei Kästchen. Setze
   einen Haken bei:

   ```
   ☑ Add python.exe to PATH
   ```

   (auf Deutsch manchmal „Python zu PATH hinzufügen")

   **Warum ist das so wichtig?** „PATH" ist die Liste der Orte, an denen Windows
   nach Programmen sucht. Ohne diesen Haken ist Python zwar installiert, aber
   Windows findet es nicht — und `install.bat` bricht mit der Meldung ab, dass
   kein Python gefunden wurde. Das ist mit Abstand der häufigste Fehler.

   Der Haken ist standardmäßig **nicht** gesetzt. Du musst ihn aktiv setzen.

3. Klicke dann auf **Install Now**.

4. Am Ende erscheint eventuell ein Knopf **„Disable path length limit"** —
   falls ja, klicke ihn an. Das erspart später Probleme mit langen Ordnernamen.

5. **Schließe** das Fenster mit **Close**.

### Prüfen, ob es geklappt hat

1. Drücke die **Windows-Taste**, tippe `cmd` und drücke **Enter**.
   Es öffnet sich ein schwarzes Fenster (die „Eingabeaufforderung").

2. Tippe dort genau das hier ein und drücke Enter:

   ```
   python --version
   ```

3. **Richtig** sieht so aus:

   ```
   Python 3.13.14
   ```

   ✅ Passt — weiter mit Schritt 3.

   **Falsch** ist alles andere, insbesondere:
   - `'python' ist nicht als interner oder externer Befehl ... erkannt`
   - der Microsoft Store öffnet sich

   In beiden Fällen: siehe [Problembehebung](#problembehebung) ganz unten,
   Punkt 1 und 2. Das ist schnell behoben.

---

## Schritt 3: Das Projekt herunterladen

Wir laden das Projekt als **ZIP-Datei** herunter — das braucht keine
zusätzliche Software und geht am schnellsten.

> 💡 Es gibt noch einen zweiten Weg, das Projekt zu holen: mit **Git**. Der
> lohnt sich, weil du Updates später mit einem einzigen Befehl bekommst statt
> jedes Mal ein neues ZIP zu entpacken. Weil Git aber selbst erst installiert
> werden will, steht er als [Schritt 6](#schritt-6-git-installieren--für-einfache-updates)
> weiter unten — **du kannst jederzeit später umsteigen.**

1. Gehe auf die Projektseite:
   **https://github.com/Sungod3000/TradingBot**

2. Klicke auf den grünen Knopf **`< > Code`** (rechts oben über der Dateiliste).

3. Klicke im aufklappenden Menü ganz unten auf **`Download ZIP`**.

4. Die Datei `TradingBot-main.zip` landet in deinem Download-Ordner.

5. 🛑 **Wichtig — zwei Dinge:**

   **a) Blockierung aufheben.** Windows markiert Dateien aus dem Internet als
   „gesperrt". Mache einen **Rechtsklick auf die ZIP-Datei → Eigenschaften**.
   Falls unten ein Kästchen **„Zulassen"** (englisch „Unblock") auftaucht, setze
   den Haken und klicke **OK**. Falls kein Kästchen da ist: alles gut, weiter.

   **b) Wirklich entpacken.** Windows kann in ZIP-Dateien hineinschauen, als
   wären es normale Ordner — aber darin läuft das Programm **nicht**. Mache einen
   **Rechtsklick auf die ZIP-Datei → „Alle extrahieren…" → Extrahieren**.

6. Verschiebe den entpackten Ordner an einen vernünftigen Ort, zum Beispiel:

   ```
   C:\Projekte\TradingBot
   ```

   💡 **Tipp:** Am besten **keinen** Ordner nehmen, der von OneDrive, Dropbox
   oder Google Drive synchronisiert wird. Die Synchronisierung kann sich mit den
   vielen kleinen Dateien der Installation in die Quere kommen.


## Schritt 4: `install.bat` ausführen

1. Öffne den Projektordner im Windows-Explorer. Du solltest darin unter anderem
   diese Dateien sehen:

   ```
   app.py
   install.bat      ← die hier
   start.bat
   requirements.txt
   ```

2. **Doppelklicke auf `install.bat`.**

3. Falls ein blaues Fenster erscheint mit
   **„Der Computer wurde durch Windows geschützt"**:
   Das ist normal bei heruntergeladenen Dateien und kein Grund zur Sorge.
   Klicke auf **„Weitere Informationen"** und dann auf **„Trotzdem ausführen"**.

4. Jetzt läuft die Installation. Sie meldet sich in fünf Schritten:

   ```
   [1/5] Looking for Python 3.10+ ...
   [2/5] Preparing virtual environment in .venv\ ...
   [3/5] Updating pip ...
   [4/5] Installing core packages (a few minutes on first run) ...
   [5/5] Verifying the installation ...
   ```

   Der Abschnitt `[4/5]` dauert am längsten (ein paar Minuten) — da werden rund 200 MB an
   Paketen geladen. Viel Text, der durchrauscht, ist völlig normal.

5. **Zwischenfrage:** Irgendwann wirst du gefragt:

   ```
   Install the AI forecast models now? [y/N]:
   ```

   Das sind die KI-Prognosemodelle. Sie laden **ca. 2,5 GB** herunter und dauern
   entsprechend lange.

   👉 **Empfehlung beim ersten Mal: einfach Enter drücken** (das bedeutet „nein").
   Das Programm funktioniert komplett — nur der Prognose-Tab nutzt dann die
   einfache Basislinie statt der KI. Du kannst die Modelle **jederzeit später**
   nachinstallieren, siehe unten.

   Wenn du sie sofort willst: `y` tippen und Enter.

6. Am Ende muss dort stehen:

   ```
   All required components loaded successfully.

   ===============================================================
     Setup complete.

     Start the app by double-clicking:  start.bat
   ===============================================================
   ```

   ✅ Geschafft. Fenster mit einer beliebigen Taste schließen.

> **Was ist da gerade passiert?** `install.bat` hat im Projektordner einen
> versteckten Unterordner `.venv` angelegt — eine sogenannte „virtuelle
> Umgebung". Das ist eine abgeschottete Mini-Python-Installation nur für dieses
> Projekt. Vorteil: Es wird **nichts** an deinem System-Python verändert, und
> wenn du den Projektordner löschst, ist auch wirklich alles wieder weg.

---

## Schritt 5: Das Programm starten

**Doppelklick auf `start.bat`.**

Es öffnet sich ein schwarzes Fenster, und nach ein paar Sekunden startet dein
Browser automatisch mit der Adresse:

```
http://localhost:8520
```

Falls der Browser nicht von selbst aufgeht: einfach die Adresse oben von Hand
in den Browser tippen.

### Wichtig zum Betrieb

- 🛑 **Das schwarze Fenster muss offen bleiben, solange du das Programm
  benutzt.** Es *ist* der Server. Schließt du es, ist die Seite im Browser tot.
- **Beenden:** Fenster schließen oder `Strg + C` darin drücken.
- **Beim nächsten Mal:** einfach wieder `start.bat` doppelklicken. Schritt 1–4
  brauchst du nie wieder.

💡 **Tipp:** Rechtsklick auf `start.bat` → **„Senden an" → „Desktop (Verknüpfung
erstellen)"**. Dann hast du einen Startknopf direkt auf dem Desktop.

---

## Schritt 6: Git installieren — für einfache Updates

*Optional. Ab hier läuft das Programm bereits.*

Bisher hast du das Projekt als ZIP. Für ein Update müsstest du jedes Mal ein
neues ZIP laden, entpacken und deine `config.json` umkopieren. Mit **Git** wird
daraus **ein einziger Befehl**.

> **Was ist Git überhaupt?** Ein Programm, das Dateiänderungen mitschreibt —
> eine Art unendliche Versionshistorie für Ordner. GitHub ist die Webseite, auf
> der solche Ordner liegen. Du brauchst Git nur zum *Herunterladen* und
> *Aktualisieren*; von der Versionsverwaltung selbst musst du nichts verstehen.

### 6a: Git installieren

**Download (wählt automatisch die richtige Variante für deinen PC):**

### ➡️ [Git für Windows herunterladen](https://git-scm.com/download/win)

<sub>Direkter Link zur aktuellen Version (Stand dieser Anleitung, 64-Bit):
[Git-2.55.0.3-64-bit.exe](https://github.com/git-for-windows/git/releases/download/v2.55.0.windows.3/Git-2.55.0.3-64-bit.exe)
· Immer neueste: [releases/latest](https://github.com/git-for-windows/git/releases/latest)</sub>

Doppelklicke die heruntergeladene Datei. Der Installer hat **viele** Seiten mit
technischen Fragen — **die meisten kannst du einfach mit „Next" bestätigen**.
Diese vier sind aber wichtig:

**① „Choosing the default editor used by Git"**

🛑 Das ist die wichtigste Seite. Voreingestellt ist **Vim** — ein Editor, aus dem
Einsteiger ohne Anleitung nicht wieder herauskommen (kein Menü, Schließen nur
über kryptische Tastenkürzel).

Klappe die Liste auf und wähle:
- **„Use Visual Studio Code as Git's default editor"** — falls du Schritt 1
  gemacht hast, **oder**
- **„Use Notepad as Git's default editor"** — der schlichte Windows-Editor. Tut
  es völlig und kann nicht schiefgehen.

**② „Adjusting the name of the initial branch in new repositories"**

Wähle **„Override the default branch name for new repositories"** und lasse
`main` stehen. Dieses Projekt nutzt genau einen Branch namens `main`.

**③ „Adjusting your PATH environment"**

Lass die **mittlere, bereits ausgewählte** Option stehen:
**„Git from the command line and also from 3rd-party software"**.
Damit funktioniert `git` in der normalen Eingabeaufforderung.

**④ „Configuring the line ending conversions"**

Lass die **erste, bereits ausgewählte** Option stehen:
**„Checkout Windows-style, commit Unix-style line endings"**.
Das ist auf Windows die richtige Einstellung.

Alles Weitere: **Next** durchklicken, dann **Install**, dann **Finish**.

**Prüfen, ob es geklappt hat:**

Neues Eingabeaufforderungs-Fenster öffnen (Windows-Taste → `cmd` → Enter) und
eintippen:

```cmd
git --version
```

Richtig sieht so aus:

```
git version 2.55.0.windows.3
```

Kommt stattdessen „nicht als interner oder externer Befehl … erkannt", war es
Punkt ③ — Git noch einmal installieren und dort die mittlere Option wählen.
Und: **das Fenster muss nach der Installation neu geöffnet worden sein.**

### 6b: Vom ZIP-Ordner auf eine Git-Version umsteigen

Du holst das Projekt einmalig neu — diesmal mit Git. Der alte ZIP-Ordner darf
danach weg.

```cmd
:: 1. Dorthin wechseln, wo das Projekt landen soll
cd /d C:\Projekte

:: (Falls es den Ordner noch nicht gibt:  mkdir C:\Projekte  )

:: 2. Projekt holen — legt automatisch den Unterordner "TradingBot" an
git clone https://github.com/Sungod3000/TradingBot.git

:: 3. Hineinwechseln
cd TradingBot
```

Damit der neue Ordner nicht bei null anfängt:

1. Kopiere deine **`config.json`** aus dem alten ZIP-Ordner in den neuen
   (überschreibt die mitgelieferte) — dann sind deine Einstellungen wieder da.
2. Führe im neuen Ordner einmal **`install.bat`** aus.
3. Danach kannst du den alten ZIP-Ordner löschen.

> Den Ordner `.venv` musst du **nicht** mitkopieren — `install.bat` baut ihn neu.
> Wenn du willst, kannst du auch `data/` mitnehmen; das ist nur der
> Kurs-Zwischenspeicher und füllt sich sonst von selbst wieder.

### 6c: Ab jetzt: Updates holen

Eingabeaufforderung im Projektordner öffnen:

```cmd
cd /d C:\Projekte\TradingBot
git pull
```

Fertig — der neueste Stand ist da. Danach einmal `install.bat` ausführen, falls
neue Pakete dazugekommen sind (schadet nie, dauert bei unverändertem Stand nur
Sekunden).

**Wenn `git pull` meckert**, weil du selbst etwas geändert hast (typischerweise
`config.json`), gibt es zwei einfache Wege:

```cmd
:: Variante 1: eigene Änderungen beiseitelegen, aktualisieren, zurückholen
git stash
git pull
git stash pop

:: Variante 2: eigene Änderungen verwerfen und exakt den GitHub-Stand nehmen
git checkout -- .
git pull
```

> ⚠️ Variante 2 wirft deine Änderungen **unwiderruflich** weg. Wenn du an
> `config.json` hängst: vorher eine Kopie davon auf den Desktop legen.

**Ohne Git aktualisieren** geht natürlich weiterhin: neues ZIP laden, entpacken,
und deine `config.json` aus dem alten Ordner in den neuen kopieren.

---

## Schritt 7: Ollama — für die Nachrichten-Stimmung

*Optional.*

Nur nötig, wenn du im **Signale-Tab** die Stimmungsbewertung von Nachrichten
nutzen willst. Der Rest des Programms läuft auch ohne.

1. Ollama herunterladen und installieren: **https://ollama.com/download**
2. Danach in der Eingabeaufforderung ein kleines Sprachmodell holen:

   ```cmd
   ollama pull llama3.2:3b
   ```

Das Modell läuft komplett lokal — es werden keine Daten irgendwohin geschickt.

---

## Schritt 8: Die KI-Prognosemodelle

*Optional.*

Falls du bei [Schritt 4](#schritt-4-installbat-ausführen) „nein" gesagt hast und
die KI-Modelle jetzt doch möchtest:

**Der einfache Weg:** Doppelklick auf `install.bat`, und bei der Frage nach den
KI-Modellen diesmal `y` tippen.

**Der direkte Weg** (überspringt die Nachfrage) — Eingabeaufforderung im
Projektordner öffnen und eingeben:

```cmd
install.bat ai
```

Rechne mit **ca. 2,5 GB Download** und je nach Verbindung 10–30 Minuten. Beim
allerersten *Benutzen* eines Modells werden dann noch einmal die eigentlichen
Modellgewichte geladen (100–800 MB), die danach dauerhaft zwischengespeichert
sind.

---

## Für Fortgeschrittene: Installation von Hand, Befehl für Befehl

`install.bat` macht genau das hier — falls du es lieber selbst kontrollierst
oder nachvollziehen willst, was passiert.

### Windows (Eingabeaufforderung)

```cmd
:: 1. In den Projektordner wechseln (Pfad anpassen!)
cd /d C:\Projekte\TradingBot

:: 2. Virtuelle Umgebung anlegen
py -3.13 -m venv .venv

:: 3. Virtuelle Umgebung aktivieren
::    (danach steht (.venv) am Anfang der Zeile)
.venv\Scripts\activate

:: 4. Paketverwaltung aktualisieren
python -m pip install --upgrade pip

:: 5. Die eigentlichen Pakete installieren
pip install -r requirements.txt

:: 6. Optional: die KI-Modelle dazu
pip install -r requirements-ai.txt

:: 7. Installation überprüfen
python scripts\verify_install.py

:: 8. Programm starten
streamlit run app.py --server.port 8520
```

### Windows (PowerShell)

Identisch, nur die Aktivierung in Befehl 3 lautet:

```powershell
.venv\Scripts\Activate.ps1
```

Falls PowerShell das mit einer Meldung über die „Ausführungsrichtlinie"
verweigert, hilft einmalig:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

### macOS / Linux

Dieselben Pakete, nur andere Pfadtrenner:

```bash
cd /pfad/zum/TradingBot
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt      # bzw. requirements-ai.txt für die KI-Modelle
python scripts/verify_install.py
streamlit run app.py --server.port 8520
```

---

## Problembehebung

### 1. `'python' ist nicht als interner oder externer Befehl … erkannt`

Der PATH-Haken bei der Python-Installation wurde vergessen. Das ist der mit
Abstand häufigste Fehler.

**Lösung (der bequeme Weg):**
1. Windows-Taste → `Apps hinzufügen oder entfernen` → Python 3.13 suchen.
2. Auf die drei Punkte → **Ändern** (Modify).
3. **Next** → Haken bei **„Add Python to environment variables"** setzen.
4. **Install** → fertig.
5. **Alle** schwarzen Fenster schließen und ein neues öffnen (wichtig — der PATH
   wird nur beim Start eines Fensters gelesen).

**Alternative:** Python einfach noch einmal über den Link oben installieren und
diesmal den Haken setzen. Das überschreibt sauber.

### 2. Beim Tippen von `python` öffnet sich der Microsoft Store

Windows bringt eine Platzhalter-Datei mit, die den Store öffnet. Sie steht im
PATH vor dem echten Python.

**Lösung:**
1. Windows-Taste → `App-Ausführungsaliase` eintippen und öffnen.
2. Die Schalter für **`python.exe`** und **`python3.exe`** auf **Aus** stellen.
3. Neues Eingabeaufforderungs-Fenster öffnen und `python --version` erneut testen.

### 3. `install.bat` sagt „Python 3.10 or newer was not found"

Siehe Punkt 1 und 2 — es ist praktisch immer eine dieser beiden Ursachen.
Prüfe mit `python --version` in einem **neu geöffneten** Fenster.

### 4. Das Fenster blitzt nur kurz auf und verschwindet sofort

Dann bricht das Skript sehr früh ab und du kannst die Meldung nicht lesen.
So machst du sie sichtbar:

1. Windows-Taste → `cmd` → Enter.
2. In den Projektordner wechseln und die Datei von dort starten:
   ```cmd
   cd /d C:\Projekte\TradingBot
   install.bat
   ```
Jetzt bleibt die Fehlermeldung stehen.

### 5. „Der Computer wurde durch Windows geschützt" (blaues Fenster)

Normale SmartScreen-Warnung bei heruntergeladenen Dateien.
**„Weitere Informationen"** → **„Trotzdem ausführen"**.

Vorbeugen: schon die **ZIP-Datei** vor dem Entpacken per Rechtsklick →
Eigenschaften → **„Zulassen"** freigeben.

### 6. Installation bricht mittendrin ab (Netzwerk-/Download-Fehler)

Meistens eine abgerissene Verbindung. **Einfach `install.bat` noch einmal
ausführen** — bereits geladene Pakete bleiben erhalten, es macht dort weiter, wo
es aufgehört hat.

Bei Firmen-PCs mit Proxy oder VPN kann die Verbindung zu `pypi.org` blockiert
sein — dann hilft nur das Firmennetz zu verlassen oder die IT zu fragen.

### 7. „Port 8520 is already in use" / Seite lädt nicht

Entweder läuft das Programm noch in einem anderen Fenster, oder ein anderes
Programm belegt den Port.

**Lösung:** Alle schwarzen Fenster des Projekts schließen und neu starten.
Hilft das nicht, öffne `start.bat` in VS Code (oder Editor) und ändere oben die
Zeile:

```
set "PORT=8520"
```

zum Beispiel auf `8521`. Die Adresse im Browser lautet dann entsprechend
`http://localhost:8521`.

### 8. Es kommen keine Kursdaten / Fehler beim Laden

Die Daten kommen live von Yahoo Finance. Prüfe:
- Besteht überhaupt eine Internetverbindung?
- Ist das Kürzel richtig geschrieben? (`AAPL`, nicht `Apple`)
- Yahoo drosselt bei sehr vielen Abfragen kurzzeitig — ein paar Minuten warten.

### 9. Ganz von vorn anfangen

Lösche einfach den Unterordner **`.venv`** im Projektordner (er ist versteckt —
im Explorer unter „Ansicht" die ausgeblendeten Elemente einschalten) und führe
`install.bat` erneut aus. Deine Einstellungen in `config.json` bleiben davon
unberührt.

---

## Architektur

Kleine Dateien, klar abgegrenzte Aufgaben, keine tiefen Abstraktionen.

| Datei | Aufgabe |
|---|---|
| `app.py` | Streamlit-Einstiegspunkt |
| `ui.py` | Seitenleiste + Reiter (Chart / Signale / Prognose) |
| `chart.py` | Aufbau der Plotly-Kerzencharts |
| `data_loader.py` | Datenquellen-Adapter (yfinance, Alpha Vantage) mit Zwischenspeicher |
| `indicators.py` | Indikator-Berechnung auf Basis von TA-Lib |
| `strategy.py` | Backtrader-Strategieklassen (regelbasiert) |
| `backtest.py` | Backtrader-Adapter — einzige Datei, die Backtrader importiert |
| `trends_loader.py` | Google Trends über `pytrends`, mit SQLite-Zwischenspeicher |
| `news_loader.py` | Nachrichtenabruf über GDELT 2.0, mit Zwischenspeicher |
| `sentiment.py` | Stimmungsbewertung per Ollama, mit Zwischenspeicher |
| `forecast.py` | KI-Zeitreihen-Verteiler + Basislinie + Walk-Forward-Auswertung |
| `database.py` | SQLite-Zwischenspeicher (Kurse, Trends, News, Stimmung) |
| `config.py` | Konfiguration laden/speichern |
| `config.json` | Alle Voreinstellungen (Wertpapiere, Zeiträume, Kapital, Gebühren …) |
| `smoke_test.py` | Schnelltest der Logik ohne Oberfläche |
| `install.bat` | Einrichtung per Doppelklick — legt `.venv\` an und installiert alles |
| `start.bat` | Starter — richtet beim ersten Mal auch automatisch ein |
| `requirements.txt` | Kern-Abhängigkeiten (reines pip, fertige Pakete) |
| `requirements-ai.txt` | Optionale Abhängigkeiten der KI-Modelle |
| `scripts/verify_install.py` | Selbsttest nach der Installation |

Backtrader liegt hinter `backtest.run()`, das ein einfaches `BacktestResult`
zurückgibt — die Engine ließe sich also austauschen, ohne den Rest anzufassen.

---

## Konfiguration

Alles Einstellbare steht in **`config.json`**: Indikator-Perioden,
Strategie-Schwellen, Standard-Wertpapier und -Zeitraum, Startkapital und
Gebühren für Backtests sowie die Stichwortgruppen des Signale-Tabs.

Für Alpha Vantage als zweite Datenquelle muss die Umgebungsvariable gesetzt
sein, die unter `data.alpha_vantage_api_key_env` steht (standardmäßig
`ALPHAVANTAGE_API_KEY`).

---

## Projektrichtung

- [`PROJECT.md`](PROJECT.md) — Projektphilosophie, MVP-Ziele und ausdrückliche
  Nicht-Ziele
- [`ARCHITECTURE.md`](ARCHITECTURE.md) — Karte der zehn Module mit Reifegrad je
  Funktion

Kurzfassung:

- **Ziel:** ein vereinfachter, visueller, hackbarer TradingView-Ersatz für
  lokales Research.
- **Nicht das Ziel:** Live-Handel, Broker-Anbindung, Microservices — alles, was
  man für einen Hochfrequenzhandel bauen würde.

---

## Status

- **Chart-Tab** — vollständig funktionsfähig (Kerzen, Indikator-Overlays, drei
  regelbasierte Strategien mit Ein-/Ausstiegsmarkierungen und Kennzahlen).
- **Signale-Tab** — Google Trends, GDELT-Nachrichten und Ollama-Stimmung sind in
  der Oberfläche verdrahtet und werden in SQLite zwischengespeichert.
- **Prognose-Tab** — Oberfläche steht; Kronos und TimesFM sind angebunden, die
  Naive-Drift-Basislinie dient als Vergleichsmaßstab.

Auf der Roadmap: Parametersuche, Mehrfach-Wertpapier-Läufe, vectorbt für schnelle
Parameterstudien und weitere ML-Erweiterungen.
