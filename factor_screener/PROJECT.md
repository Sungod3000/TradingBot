# factor_screener — Value × Quality Fundamentals-Screener (US + EU)

Eigenständiges Submodul in TradingBot. Rankt Aktien nach einem kombinierten
**Value × Quality**-Score aus freien Fundamentaldaten (yfinance). Berührt die
bestehenden Module des Hauptprojekts nicht und ist jederzeit löschbar
(einfach den Ordner `factor_screener/` entfernen).

## Warum genau diese vier Kennzahlen

Aus der eigenen Strategie-Recherche (`Stock-Research/stock`): fast alle
„Strategien" reduzieren sich auf wenige echte Faktoren; Technik-Signale und die
meisten Proxys tragen nichts Eigenes bei. Übrig bleibt ein fundamentaler Kern,
der auf freien Daten baubar ist:

| Faktor | Kennzahl | Richtung | Herkunft |
|---|---|---|---|
| **Quality** | Gross Profitability = (Umsatz − COGS) / Assets | höher besser | Report `quality`/`profitability-investment` (einziger als „specialty worth real study" markiert) |
| **Value** | EV / EBIT | niedriger besser | Report `value` — **kein** rohes P/B (laut Report die Falle) |
| **Accruals** | (Net Income − Operating Cash Flow) / Assets | niedriger besser | Report `accruals` — als Qualitäts-Filter, nicht Standalone |
| **Issuance** | YoY-Änderung der Aktienanzahl | niedriger besser | Report `buybacks-issuance` — Netto-Verwässerung |

Value × Quality ist im Kern die **Magic Formula**, gehärtet mit zwei
Qualitäts-Filtern (Accruals, Issuance). Gewichte in `config.py`.

## Aufbau (kleine, getrennte Dateien)

```
factor_screener/
  config.py        Gewichte, Cache-TTL, Netzwerk-Einstellungen
  universe.py      Ticker-Listen: S&P 500 + EURO STOXX 50 (Wikipedia)
  data_source.py   austauschbare Datenschicht (yfinance) -> RawFinancials
  metrics.py       RawFinancials -> die 4 Faktoren (währungsneutrale Ratios)
  scoring.py       querschnittliche Perzentil-Ränge + gewichteter Score
  screener.py      Orchestrierung: Universum -> Daten (Cache) -> Score -> CSV
  run.py           CLI-Einstieg
  cache/           Rohdaten-Cache (metrics_cache.csv), gitignored
  output/          fertige Ranglisten als CSV, gitignored
```

Datenfluss: `universe → data_source → metrics → scoring → screener → CSV`.

## Benutzung

```bash
cd factor_screener
pip install -r ../requirements.txt      # yfinance, pandas, requests, lxml
python run.py                           # S&P 500
python run.py --universe eu             # EURO STOXX 50
python run.py --universe all            # beide
python run.py --limit 30                # schneller Test (erste 30)
python run.py --refresh                 # Cache ignorieren, frisch holen
```

Ergebnis landet in `output/screen_<universe>_<datum>.csv` mit Einzel-Rängen je
Faktor (`quality_pct`, `value_pct`, …) plus Gesamt-`score` — man sieht also,
**warum** ein Ticker oben steht.

## Bewusste Design-Entscheidungen

- **Aus Statements gerechnet, nicht aus `yfinance .info`.** `.info` liefert bei
  EU-Tickern oft leere Felder (z.B. market_cap = None bei SAP.DE). Der Umweg
  über die Statements verbessert die EU-Abdeckung.
- **Währungsneutral.** Alle vier Faktoren sind Ratios → US (USD) und EU (EUR)
  sind ohne Wechselkurs vergleichbar.
- **Negatives/fehlendes EBIT → nicht rankbar.** Firmen ohne positives EBIT
  fallen raus (EV/EBIT wäre sinnlos). Beispiel-Testlauf: Ford aussortiert.
- **Banken/Versicherer fallen raus.** Sie haben keine COGS und kein sinnvolles
  EBIT → Gross Profitability und EV/EBIT sind nicht definiert. Im EU-Testlauf
  wurden entsprechend BNP, BBVA, Allianz etc. aussortiert. Für Financials
  bräuchte es eigene Kennzahlen (das ist bewusst nicht dieser Screener).
- **Score ist RELATIV.** Perzentil-Ränge gelten nur innerhalb eines Laufs, nicht
  über die Zeit.

## Grenzen / offen (Phase 2)

- **Nur Live-Snapshot, kein Backtest.** Dieser Screener rankt, was heute
  existiert — korrekt und ohne Survivorship-Problem. Ein *Backtest* braucht
  aber (a) Point-in-Time-Daten (Kennzahlen erst ab Filing-Datum) und
  (b) survivorship-freie Daten inkl. delisteter Firmen. yfinance kann beides
  nicht. Kandidaten: **EODHD** oder **FMP** (US + EU, delisted). Die
  austauschbare `data_source.py` ist genau dafür vorbereitet.
- STOXX Europe 600 statt nur EURO STOXX 50 wäre ein größeres EU-Universum.
- Small-Caps: laut Recherche lebt der Edge dort am stärksten — aktuell nur
  Large-Cap-Indizes.

## Konfiguration (Ist-Stand)

Alles in `config.py`. Aktuelle Werte:

```python
WEIGHTS = {
    "quality":  0.35,   # Gross Profitability          -> hoeher besser
    "value":    0.35,   # EV/EBIT                       -> niedriger besser
    "accruals": 0.15,   # (Net Income - OCF) / Assets   -> niedriger besser
    "issuance": 0.15,   # YoY-Aktienzahl (Verwaesserung)-> niedriger besser
}                       # muessen zusammen 1.0 ergeben (check_weights())

REQUIRE = ["quality", "value"]   # ohne diese fliegt die Aktie raus;
                                 # fehlende Filter (accruals/issuance) = neutral 0.5

SLEEP_BETWEEN_TICKERS = 0.4      # s Pause je Ticker (Yahoo drosselt sonst)
CACHE_TTL_HOURS       = 24       # juengere Rohdaten werden wiederverwendet
```

Stellschrauben-Logik: Value×Quality ist der Kern (je 0.35), Accruals und
Issuance sind nur Feinjustierung (je 0.15). Wer reiner „billig+profitabel"
will (Magic-Formula-Stil), setzt accruals/issuance auf 0 und quality/value auf
je 0.5.

## UI-Tab-Integration (Handoff für Claude Code)

**Ziel:** ein neuer Tab „Faktor-Screener" in der bestehenden Streamlit-UI,
zusätzlich zum vorhandenen „Screener"-Tab (der die alte Logik nutzt).

**Wie die UI aufgebaut ist:**
- `ui.py` → `render()` baut `st.tabs(TAB_LABELS)`. `TAB_LABELS` steht ~Zeile 54,
  das Entpacken der Tabs + die `with tab_x:`-Blöcke ~Zeile 1457.
- Die eigentlichen Tab-Render-Funktionen liegen in `ui_research.py`
  (`screener_tab`, `fundamentals_tab`, `ranking_tab` …), Muster:
  `_controls()` + `_results()`, Zustand über `st.session_state`.
- Hausregeln (aus `PythonProjects/CLAUDE.md`): ⓘ-Tooltip am Tab-Titel,
  Fortschrittsbalken für Läufe > 1 s, einzeilige Status-Zeile.

**Schritt 1 — Packaging (WICHTIG, sonst Import-Kollision):**
Die Submodul-Dateien heißen `config.py`, `scoring.py` — genau wie im
Hauptprojekt. Beim Import aus der UI würde das kollidieren. Sauberste Lösung:
`factor_screener/` als echtes Paket mit **relativen Imports** betreiben.
- In `data_source.py`, `metrics.py`, `scoring.py`, `screener.py`, `universe.py`
  die flachen Imports (`import config`, `from metrics import compute`) auf
  relative umstellen: `from . import config`, `from .metrics import compute`.
- `run.py` dann per `python -m factor_screener.run` starten (nicht mehr
  `python run.py` aus dem Ordner).
- Danach aus der UI sauber importierbar:
  `from factor_screener import screener, scoring, universe, config`.

**Schritt 2 — Tab registrieren (`ui.py`):**
- `TAB_LABELS` (~Z. 54): `"Faktor-Screener"` ergänzen.
- Tab-Entpacken (~Z. 1457): `tab_factor` hinzufügen.
- Block ergänzen: `with tab_factor: ui_factor.factor_screener_tab(cfg)`.

**Schritt 3 — Tab-Funktion** (neue Datei `ui_factor.py` neben `ui_research.py`,
hält die UI vom Rechenkern getrennt). Paste-fertiges Gerüst:

```python
import streamlit as st
from factor_screener import screener, scoring, config

def factor_screener_tab(cfg: dict) -> None:
    ss = st.session_state
    st.markdown("#### Faktor-Screener — Value × Quality ⓘ",
                help="Rankt US/EU-Aktien nach Gross Profitability, EV/EBIT, "
                     "Accruals und Net-Issuance. Freie Yahoo-Daten, Live-Snapshot.")
    st.caption("Kein Backtest — rankt, was heute existiert. Score ist relativ "
               "innerhalb eines Laufs.")

    uni = st.selectbox("Universum", ["sp500", "eu", "all"], index=0)
    limit = st.number_input("Limit (0 = alle)", min_value=0, value=0, step=10)
    refresh = st.checkbox("Cache ignorieren (frisch holen)", value=False)

    if st.button("Screen starten"):
        bar = st.progress(0.0, text="Lade Universum …")
        # Für echten Fortschritt screener.gather() um einen Callback erweitern,
        # oder vorerst screener.run() aufrufen und Balken danach auf 1.0 setzen.
        ranked = screener.run(uni, limit=(limit or None), refresh=refresh)
        bar.progress(1.0, text="Fertig")
        ss["factor_ranked"] = ranked

    ranked = ss.get("factor_ranked")
    if ranked is not None and not ranked.empty:
        cols = ["rank", "score", "quality", "value", "accruals", "issuance"]
        st.dataframe(ranked[[c for c in cols if c in ranked.columns]],
                     use_container_width=True)
        st.download_button("CSV herunterladen", ranked.to_csv().encode(),
                           file_name=f"factor_screen_{uni}.csv", mime="text/csv")
```

**Optional (bessere UX):** Gewichts-Slider (quality/value/accruals/issuance) im
Tab, die `config.WEIGHTS` zur Laufzeit überschreiben und `scoring.score_frame()`
neu rechnen lassen — Rohdaten kommen dann aus dem Cache, das Re-Scoring ist
sofort. Für den einzeiligen Status/Fortschritt `screener.gather()` um einen
`progress_cb(i, n, ticker)`-Parameter erweitern.

## Status

- [x] Datenquelle getestet (US + EU liefern Fundamentals)
- [x] Universum-Loader (S&P 500, EURO STOXX 50)
- [x] 4 Kennzahlen + Perzentil-Scoring
- [x] Cache (zweiter Lauf in Sekunden)
- [x] End-to-End-Testlauf validiert (12 gemischte Ticker, plausible Rangfolge)
- [ ] Voller Lauf über gesamtes Universum (lokal beim User)
- [ ] **UI-Tab „Faktor-Screener" in Streamlit einbauen** (Anleitung oben, → Claude Code)
- [ ] Phase 2: Point-in-Time-Backtest mit survivorship-freier Quelle

_Zuletzt aktualisiert: 2026-07-15. Educational use, keine Anlageberatung._
