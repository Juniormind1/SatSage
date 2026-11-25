"""Logs der Börsenhistorie enthalten keine Fixture-Kennungen."""
from __future__ import annotations

import io
import logging
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from core.log_redaktion import (
    DATEI_NAME,
    LOGGER_NAME,
    ausnahme_text,
    datei_log_aus,
    get_logger,
    groessenordnung,
    kuerze_stack_pfad,
    kuerze_stack_pfade,
    redigiere,
    ref_hash,
    schreibe,
    schreibe_ausnahme,
    tag_iso,
)
from tests.fixtures import (
    BIP84_AS_XPUB,
    BIP84_RECEIVE_0,
    BIP84_RECEIVE_1,
    BIP84_ZPUB,
    txid,
)

ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = ROOT / "tests" / "fixtures" / "boerse"


def _marker() -> list[str]:
    werte = [
        BIP84_RECEIVE_0,
        BIP84_RECEIVE_1,
        BIP84_ZPUB,
        BIP84_AS_XPUB,
        txid("c1"),
        txid("ab"),
        "lnbc1synthetictestinvoice0001",
        "/Users/max/Downloads/kraken_ledgers.csv",
        r"C:\Users\max\Documents\strike.csv",
    ]
    # IDs und Adressen aus den synthetischen Fixtures.
    for pfad in FIXTURE_DIR.glob("*.csv"):
        text = pfad.read_text(encoding="utf-8")
        for zeile in text.splitlines():
            for teil in zeile.replace(",", " ").replace(";", " ").split():
                teil = teil.strip().strip('"')
                if not teil:
                    continue
                if (
                    teil.startswith(("LSYN", "TSYN", "CBSYN", "STSYN", "lnbc"))
                    or teil.startswith(("bc1", "tb1", "bcrt1"))
                    or (len(teil) == 64 and all(c in "0123456789abcdefABCDEF" for c in teil))
                ):
                    werte.append(teil)
    # Reihenfolge beibehalten, Duplikate raus.
    return list(dict.fromkeys(werte))


MARKEN = _marker()


def _enthalt_marke(text: str) -> list[str]:
    return [m for m in MARKEN if m and m in text]


class RedaktionUnitTest(unittest.TestCase):
    def test_ref_hash_ist_stabil_und_kurz(self):
        a = ref_hash(BIP84_RECEIVE_0)
        b = ref_hash(BIP84_RECEIVE_0)
        self.assertEqual(a, b)
        self.assertRegex(a, r"^ref:[0-9a-f]{8}$")
        self.assertNotIn(BIP84_RECEIVE_0, a)

    def test_txid_gross_klein_gleiche_referenz(self):
        wert = txid("c1")
        self.assertEqual(ref_hash(wert), ref_hash(wert.upper()))

    def test_redigiere_entfernt_fixture_kennungen(self):
        roh = " ".join(MARKEN)
        aus = redigiere(roh)
        self.assertEqual(_enthalt_marke(aus), [], aus)

    def test_redigiere_ersetzt_durch_ref_hash(self):
        aus = redigiere(f"addr={BIP84_RECEIVE_0}")
        self.assertIn(ref_hash(BIP84_RECEIVE_0), aus)
        self.assertNotIn(BIP84_RECEIVE_0, aus)

    def test_pfade_und_dateinamen(self):
        for roh in (
            "Datei /Users/eva/Downloads/ledgers_geheim.csv gelesen",
            r"Import C:\Users\eva\Documents\coinbase.xlsx",
            "Quelle ~/private/strike_statement.csv",
            "nur ledgers_geheim.csv",
        ):
            aus = redigiere(roh)
            self.assertNotIn("eva", aus, roh)
            self.assertNotIn("ledgers_geheim", aus, aus)
            self.assertNotIn("strike_statement", aus, aus)
            self.assertNotIn("coinbase.xlsx", aus.lower() if "coinbase.xlsx" in roh.lower() else aus + "ok")

    def test_groessenordnung_kein_exakter_betrag(self):
        text = groessenordnung("0.01000000", einheit="BTC")
        self.assertIn("10^", text)
        self.assertNotIn("0.01000000", text)
        self.assertEqual(groessenordnung(0), "0")
        self.assertEqual(groessenordnung(None), "ohne Betrag")

    def test_tag_iso_nur_kalendertag(self):
        # 2024-07-01 10:00:00 UTC
        self.assertEqual(tag_iso(1719831600), "2024-07-01")
        self.assertNotIn("10:00", tag_iso(1719831600))
        self.assertEqual(tag_iso(None), "ohne Datum")

    def test_ausnahme_ohne_werte(self):
        try:
            raise ValueError(f"Zeile mit {BIP84_RECEIVE_0} und {txid('c1')}")
        except ValueError as exc:
            text = ausnahme_text(exc)
        self.assertIn("ValueError", text)
        self.assertIn("test_boerse_log_redaktion", text)
        self.assertRegex(
            text,
            r'File "tests/test_boerse_log_redaktion\.py", line \d+',
        )
        self.assertNotIn('File "ref:', text)
        self.assertEqual(_enthalt_marke(text), [], text)

    def test_stack_pfade_ohne_benutzer_mit_datei(self):
        faelle = (
            (
                "/home/runner/work/SatSage/SatSage/tests/test_boerse_log_redaktion.py",
                "tests/test_boerse_log_redaktion.py",
                ("runner", "/home/"),
            ),
            (
                "/Users/max/Projects/SatSage/core/log_redaktion.py",
                "core/log_redaktion.py",
                ("max", "/Users/"),
            ),
            (
                r"C:\Users\max\src\SatSage\core\log_redaktion.py",
                "core/log_redaktion.py",
                ("max", "C:\\Users", "C:/Users"),
            ),
            (
                "/tmp/_MEIabcdef/core/fifo.py",
                "<bundle>/core/fifo.py",
                (),
            ),
            (
                r"C:\Users\max\AppData\Local\Temp\_MEIxyz123\core\fifo.py",
                "<bundle>/core/fifo.py",
                ("max",),
            ),
            (
                "/home/runner/.local/lib/python3.11/site-packages/urllib3/util.py",
                "<site>/urllib3/util.py",
                ("runner", "/home/"),
            ),
            (
                "/Users/max/Library/Python/3.12/lib/python/site-packages/pip/_internal/main.py",
                "<site>/pip/_internal/main.py",
                ("max", "/Users/"),
            ),
            (
                "/usr/lib/python3.12/traceback.py",
                "<py>/traceback.py",
                (),
            ),
            (
                "<frozen importlib._bootstrap>",
                "<frozen importlib._bootstrap>",
                (),
            ),
        )
        for roh, erwartet, verboten in faelle:
            with self.subTest(roh=roh):
                aus = kuerze_stack_pfad(roh)
                self.assertEqual(aus, erwartet, roh)
                name = Path(erwartet.replace("\\", "/")).name if not erwartet.startswith("<frozen") else ""
                if name:
                    self.assertIn(name, aus)
                for wort in verboten:
                    self.assertNotIn(wort, aus, aus)
                self.assertNotIn("ref:", aus)

    def test_stack_text_ci_und_heimat_bleibt_lesbar(self):
        rahmen = (
            "Traceback (most recent call last):\n"
            '  File "{pfad}", line 121, in test_ausnahme_ohne_werte\n'
            '    raise ValueError("Zeile")\n'
            "ValueError: Zeile\n"
        )
        faelle = (
            "/home/runner/work/SatSage/SatSage/tests/test_boerse_log_redaktion.py",
            "/Users/max/Projects/SatSage/tests/test_boerse_log_redaktion.py",
            r"C:\Users\max\src\SatSage\tests\test_boerse_log_redaktion.py",
        )
        for pfad in faelle:
            with self.subTest(pfad=pfad):
                roh = rahmen.format(pfad=pfad)
                aus = redigiere(kuerze_stack_pfade(roh))
                self.assertIn('File "tests/test_boerse_log_redaktion.py", line 121', aus)
                self.assertNotIn('File "ref:', aus)
                self.assertNotIn("runner", aus)
                self.assertNotIn("max", aus)
                self.assertNotIn("/home/", aus)
                self.assertNotIn("/Users/", aus)
                self.assertNotIn("C:\\Users", aus)
                self.assertNotIn("C:/Users", aus)

    def test_stack_unter_simuliertem_github_actions_pfad(self):
        """Pfad-Injektion wie auf CI: Repo unter /home/runner/work/…."""
        with tempfile.TemporaryDirectory() as tmp:
            wurzel = Path(tmp) / "home" / "runner" / "work" / "SatSage" / "SatSage"
            datei = wurzel / "tests" / "test_boerse_log_redaktion.py"
            datei.parent.mkdir(parents=True)
            datei.write_text("# simuliert\n", encoding="utf-8")
            pfad = str(datei)
            self.assertIn("/home/runner/work/SatSage/SatSage/", pfad.replace("\\", "/"))
            aus = kuerze_stack_pfad(pfad, wurzel=wurzel)
            self.assertEqual(aus, "tests/test_boerse_log_redaktion.py")
            roh = (
                "Traceback (most recent call last):\n"
                f'  File "{pfad}", line 7, in test_ausnahme_ohne_werte\n'
                "    raise ValueError('x')\n"
            )
            text = redigiere(kuerze_stack_pfade(roh, wurzel=wurzel))
            self.assertIn('File "tests/test_boerse_log_redaktion.py", line 7', text)
            self.assertNotIn("runner", text)
            self.assertNotIn('File "ref:', text)

    def test_ausnahme_text_mit_injiziertem_ci_frame(self):
        try:
            raise ValueError(f"Zeile mit {BIP84_RECEIVE_0}")
        except ValueError as exc:
            roh = "".join(
                __import__("traceback").format_exception(type(exc), exc, exc.__traceback__)
            )
        echt = str(Path(__file__).resolve())
        ci = "/home/runner/work/SatSage/SatSage/tests/test_boerse_log_redaktion.py"
        self.assertIn(echt, roh)
        aus = redigiere(kuerze_stack_pfade(roh.replace(echt, ci)))
        self.assertIn('File "tests/test_boerse_log_redaktion.py"', aus)
        self.assertIn("ValueError", aus)
        self.assertNotIn("runner", aus)
        self.assertNotIn(BIP84_RECEIVE_0, aus)
        self.assertNotIn('File "ref:', aus)
        self.assertIn(ref_hash(BIP84_RECEIVE_0), aus)

    def test_schreibe_filtert_auch_unstrukturierte_werte(self):
        log = get_logger()
        with self.assertLogs(log, level="INFO") as cm:
            schreibe(
                "test_zeile",
                adresse=BIP84_RECEIVE_0,
                txid=txid("c1"),
                filename="kraken_ledgers.csv",
                sats=1_300_000,
                zeit_ts=1719831600,
            )
        gesamt = "\n".join(cm.output)
        self.assertEqual(_enthalt_marke(gesamt), [], gesamt)
        self.assertNotIn("kraken_ledgers.csv", gesamt)
        self.assertNotIn("1300000", gesamt)
        self.assertIn("2024-07-01", gesamt)
        self.assertIn("ref:", gesamt)


class ParserImportLogTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)

    def _lauf_und_log(self, funktion) -> str:
        buf = io.StringIO()
        log = get_logger()
        with redirect_stdout(buf), self.assertLogs(log, level="INFO") as cm:
            funktion()
        return "\n".join(cm.output) + "\n" + buf.getvalue()

    def _assert_sauber(self, text: str, quellen: dict | None = None) -> None:
        self.assertEqual(_enthalt_marke(text), [], text)
        if quellen is not None:
            roh = str(quellen)
            self.assertEqual(_enthalt_marke(roh), [], roh)
            self.assertNotIn("filename", roh)
            self.assertNotIn(".csv", roh)

    def test_kraken_import_log_ohne_marker(self):
        from core.boerse import kraken, speicher
        from core.exchange_reports import importiere_csv, vorschau

        text = (FIXTURE_DIR / "ledgers_grund.csv").read_text(encoding="utf-8")
        trades = (FIXTURE_DIR / "trades_grund.csv").read_text(encoding="utf-8")

        def lauf():
            vorschau(text, trades, name="Kraken", cache_dir=self.dir)
            importiere_csv(
                text, name="Kraken", filename="ledgers_geheim.csv",
                cache_dir=self.dir, csv_trades=trades,
            )

        logs = self._lauf_und_log(lauf)
        self._assert_sauber(logs, speicher.lies_quellen("kraken", self.dir))
        self.assertIn("kraken", logs.lower())
        self.assertRegex(logs, r"kauf|buchungen|nach_art")

    def test_coinbase_und_strike_import_log_ohne_marker(self):
        from core.boerse import speicher
        from core.exchange_reports import importiere_csv

        def lauf():
            importiere_csv(
                (FIXTURE_DIR / "coinbase_2024.csv").read_text(encoding="utf-8"),
                name="Coinbase", filename="cb_privat.csv", cache_dir=self.dir,
            )
            importiere_csv(
                (FIXTURE_DIR / "strike_eur.csv").read_text(encoding="utf-8"),
                name="Strike", filename="strike_privat.csv", cache_dir=self.dir,
            )

        logs = self._lauf_und_log(lauf)
        self._assert_sauber(logs, speicher.lies_quellen("coinbase", self.dir))
        self._assert_sauber(logs, speicher.lies_quellen("strike", self.dir))
        self.assertIn("coinbase", logs.lower())
        self.assertIn("strike", logs.lower())

    def test_zuordnung_log_ohne_marker_und_mit_kandidaten(self):
        from core.boerse import strike, zuordnung
        from core.boerse.zuordnung import KettenEmpfang

        text = (FIXTURE_DIR / "strike_eur.csv").read_text(encoding="utf-8")
        empfaenge = (
            KettenEmpfang(
                txid=txid("c1"), vout=0, sats=500_000,
                zeit_ts=1751364000, adresse=BIP84_RECEIVE_0,
            ),
        )

        def lauf():
            ergebnis = strike.parse(text, konto="strike")
            zuordnung.schlage_vor(ergebnis.buchungen, empfaenge)

        logs = self._lauf_und_log(lauf)
        self._assert_sauber(logs)
        self.assertIn("kandidaten", logs.lower())
        # Kein exakter Betrag zusammen mit einer Uhrzeit.
        self.assertNotIn("1751364000", logs)
        self.assertNotIn("0.00500000", logs)

    def test_vorschau_spalten_ohne_adresse(self):
        from core.exchange_reports import vorschau

        csv = (
            f"{BIP84_RECEIVE_0},menge,zeit\n"
            f"{txid('c1')},0.01,2024-07-01 10:00:00\n"
        )
        logs = self._lauf_und_log(lambda: vorschau(csv, name="X"))
        self._assert_sauber(logs)
        antwort = vorschau(csv, name="X")
        self.assertFalse(antwort.get("erkannt"))
        gebuendelt = str(antwort)
        self.assertEqual(_enthalt_marke(gebuendelt), [], gebuendelt)

    def test_api_fehlertext_ohne_marker(self):
        from httpserver.api.labels_sanctions_exchange import (
            api_exchange_reports_vorschau,
        )
        from types import SimpleNamespace
        from server import ApiError

        state = SimpleNamespace(exchange_reports_dir=self.dir)
        payload = {
            "name": "X",
            "csv": f"{BIP84_RECEIVE_0},{txid('c1')}\n1,2\n",
        }
        try:
            antwort = api_exchange_reports_vorschau(state, payload)
            text = str(antwort)
        except ApiError as exc:
            text = str(exc.message)
        self.assertEqual(_enthalt_marke(text), [], text)

    def test_boerse_log_schreibt_redigierte_zeile(self):
        from core.paths import setze_log_dir

        ziel = self.dir / "logs"
        setze_log_dir(ziel)
        self.addCleanup(lambda: setze_log_dir(None))
        log = logging.getLogger(LOGGER_NAME)
        setattr(log, "_satsage_boerse_datei", False)
        setattr(log, "_satsage_boerse_datei_aus", False)
        self.addCleanup(datei_log_aus)
        schreibe("zuordnung", slug="kraken", n_auszahlungen=3, n_empfaenge=0, n_luecken=3)
        datei = ziel / DATEI_NAME
        text = datei.read_text(encoding="utf-8")
        self.assertIn("zuordnung", text)
        self.assertIn("n_auszahlungen=3", text)
        self.assertIn("n_empfaenge=0", text)
        self.assertEqual(_enthalt_marke(text), [], text)

    def test_unerwartete_ausnahme_landet_redigiert_im_log(self):
        log = get_logger()
        with self.assertLogs(log, level="ERROR") as cm:
            try:
                raise RuntimeError(f"Import {BIP84_ZPUB} {BIP84_RECEIVE_0}")
            except RuntimeError as exc:
                schreibe_ausnahme("import_fehlgeschlagen", exc, filename="geheim.csv")
        gesamt = "\n".join(cm.output)
        self.assertEqual(_enthalt_marke(gesamt), [], gesamt)
        self.assertNotIn("geheim.csv", gesamt)
        self.assertIn("RuntimeError", gesamt)


if __name__ == "__main__":
    unittest.main()
