"""
Einstellungen fuer den Value x Quality Faktor-Screener.

Eigenstaendiges Submodul - liest bewusst NICHT die config.json des
Hauptprojekts, damit factor_screener/ isoliert und leicht entfernbar bleibt.
Hier drehst du an den Stellschrauben; kein anderer Code muss angefasst werden.
"""
from __future__ import annotations
from pathlib import Path

# --- Ordner -----------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
CACHE_DIR = BASE_DIR / "cache"     # zwischengespeicherte Rohdaten (schont Yahoo)
OUTPUT_DIR = BASE_DIR / "output"   # fertige Ranglisten als CSV

# --- Gewichte des Scores ----------------------------------------------------
# Value x Quality ist der Kern; Accruals und Issuance sind Qualitaets-Filter.
# Muessen zusammen 1.0 ergeben (wird beim Start geprueft).
WEIGHTS = {
    "quality":  0.35,   # Gross Profitability                         -> hoeher besser
    "value":    0.35,   # EV/EBIT                                      -> niedriger besser
    "accruals": 0.15,   # (Net Income - Operating Cash Flow) / Assets  -> niedriger besser
    "issuance": 0.15,   # Veraenderung der Aktienanzahl (Verwaesserung)-> niedriger besser
}

# Eine Aktie MUSS Quality und Value haben, sonst fliegt sie raus.
# Fehlende Filter (Accruals/Issuance) werden neutral (0.5) gewertet, nicht bestraft.
REQUIRE = ["quality", "value"]

# --- Netzwerk / Cache -------------------------------------------------------
SLEEP_BETWEEN_TICKERS = 0.4    # Sekunden Pause je Ticker (Yahoo drosselt sonst)
CACHE_TTL_HOURS = 24           # Rohdaten juenger als das werden wiederverwendet

# Wikipedia blockt anonyme Abfragen -> echte Browser-Kennung mitschicken.
HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 factor-screener/0.1"
    )
}


def check_weights() -> None:
    """Sicherstellen, dass die Gewichte 1.0 ergeben - sonst ist der Score verzerrt."""
    total = sum(WEIGHTS.values())
    if abs(total - 1.0) > 1e-6:
        raise ValueError(f"WEIGHTS muessen 1.0 ergeben, sind aber {total:.3f}")
