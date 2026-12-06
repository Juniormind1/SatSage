"""GUI-Vorschau für Börsen-CSV: Zähler, kein Import ohne Vorschau."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

WURZEL = Path(__file__).resolve().parent.parent
WEB = WURZEL / "web"


class BoerseGuiTest(unittest.TestCase):
    def test_vorschau_elemente(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="boerse-vorschau"', html)
        self.assertIn('id="boerse-csv-trades"', html)
        js = (WEB / "views" / "datenquellen.js").read_text(encoding="utf-8")
        self.assertIn("function zeigeBoersenVorschau", js)
        self.assertIn('"/exchange-reports/vorschau"', js)
        self.assertIn("csv_trades", js)
        self.assertIn("function importiereBoersenCsv", js)
        # Kein direkter Import mehr ohne Vorschau: der Datei-Handler zeigt zuerst die Vorschau.
        self.assertIn("zeigeBoersenVorschau()", js)

    def test_locale_schluessel(self):
        keys = (
            "sources.exchangePreview",
            "sources.exchangeImportNow",
            "sources.exchangeCounts",
            "sources.exchangeRecognized",
            "sources.exchangeImportedV2",
            "sources.exchangeLineV2",
            "sources.exchangeAddTrades",
            "sources.exchangeRemoveV1",
        )
        for code in ("de", "en"):
            katalog = json.loads((WEB / "locales" / f"{code}.json").read_text(encoding="utf-8"))
            for key in keys:
                self.assertTrue(katalog.get(key), f"{code}: {key}")



    def test_zuordnung_und_erklaerung(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="boerse-zuordnung"', html)
        self.assertIn('id="zuordnung-auto"', html)
        js = (WEB / "views" / "datenquellen.js").read_text(encoding="utf-8")
        self.assertIn('"/exchange-reports/zuordnungen/vorschlagen"', js)
        self.assertIn('"/exchange-reports/zuordnungen/automatch"', js)
        self.assertIn("function automatchBoersenZuordnungen", js)
        self.assertIn("Zuordnung startet…", js)
        self.assertIn("läuft noch", js)
        self.assertIn("10_000", js)
        self.assertIn("Zuordnung fertig: ${formatZahl(n || 0)} Zuweisungen.", js)
        self.assertIn("zuordnung-laeuft", js)
        self.assertIn("cursor: wait", (WEB / "style.css").read_text(encoding="utf-8"))
        log = (WEB / "log_i18n.js").read_text(encoding="utf-8")
        self.assertIn("Matching starts…", log)
        self.assertIn("Matching finished.", log)
        self.assertIn("function setzeBoersenZuordnung", js)
        self.assertIn("function zeichneBoersenZuordnungText", js)
        self.assertIn("txid_kurz", js)
        self.assertIn("boerse-auto", js)
        fmt = (WEB / "format.js").read_text(encoding="utf-8")
        self.assertIn("function boerseErklaerungText", fmt)
        herkunft = (WEB / "views" / "herkunft.js").read_text(encoding="utf-8")
        self.assertIn("boerseErklaerungText", herkunft)
        self.assertIn("boerse-erklaerung", herkunft)
        # Keine Fristklasse an der Erklärung.
        idx = herkunft.index("boerseErklaerungText(utxo")
        ausschnitt = herkunft[idx:idx + 500]
        self.assertNotIn("knoten-frist", ausschnitt)
        steuer = (WEB / "views" / "steuerjahr.js").read_text(encoding="utf-8")
        self.assertIn("boerseErklaerungText(eintrag)", steuer)
        self.assertIn("boerse-erklaerung", steuer)

    def test_zuordnung_loeschen_in_der_danger_zone(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="zuordnung-leeren"', html)
        self.assertIn("Alle Exchange-Zuordnungen löschen", html)
        js = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertIn("Exchange-Zuordnungen löschen", (WEB / "locales" / "de.json").read_text(encoding="utf-8"))
        self.assertIn("function leereWalletZuordnungen", js)
        self.assertIn("function leereAlleZuordnungen", js)
        self.assertIn("/exchange-reports/zuordnungen?wallet=", js)
        self.assertIn('api("/exchange-reports/zuordnungen", { methode: "DELETE" })', js)
        self.assertIn("wallet-zuordnung-leeren", js)
        for code in ("de", "en"):
            katalog = json.loads((WEB / "locales" / f"{code}.json").read_text(encoding="utf-8"))
            for key in (
                "wallets.assignDelete",
                "wallets.assignClearAll",
                "wallets.assignNoReceives",
                "wallets.assignDeletedAll",
            ):
                self.assertTrue(katalog.get(key), f"{code}: {key}")

    def test_erklaerung_locale(self):
        for code in ("de", "en"):
            katalog = json.loads((WEB / "locales" / f"{code}.json").read_text(encoding="utf-8"))
            for key in ("sources.exchangeExplained", "sources.exchangeExplainedHint",
                        "sources.exchangeConfirm", "sources.exchangeAssignRefresh",
                        "sources.exchangeAutomatch", "sources.exchangeAutomatchDone",
                        "sources.exchangeStatus.auto", "sources.exchangeMethod.adresse",
                        "settings.assign.auto"):
                self.assertTrue(katalog.get(key), f"{code}: {key}")


if __name__ == "__main__":
    unittest.main()
