"""PSBT-Umzug der Quanten-Karte: Gruppierung, Reservierung, Ziel, Staub, Dateinamen.

Alle Schlüssel und Transaktionen sind erfunden (feste Test-Seeds nur hier).
Der Server-Pfad ``_umzug`` läuft mit Attrappen für Cache, Kette und Wallets;
die Rechnung selbst (``core/psbt_umzug.py``, ``core/psbt_bau.py``) ist echt.
"""
from __future__ import annotations

import base64
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from embit import script as escript
from embit.bip32 import HDKey
from embit.networks import NETWORKS
from embit.psbt import PSBT
from embit.transaction import Transaction, TransactionInput, TransactionOutput

from core import psbt_bau as pb
from core import psbt_umzug as pu
from core.quanten_exposition import klassifiziere_script
from httpserver.api import psbt_umzug as api

NET = NETWORKS["main"]
FEE_MILLI = 1000  # 1 sat/vB


def _konto(seed: int) -> tuple[HDKey, HDKey]:
    root = HDKey.from_seed(bytes([seed]) * 32, version=NET["xprv"])
    prv = root.derive("m/84h/0h/0h")
    return root, prv


def _funding(spk, wert: int, nr: int):
    tx = Transaction(
        vin=[TransactionInput(bytes([nr % 250 + 1]) * 32, nr)],
        vout=[TransactionOutput(wert, spk)],
    )
    return tx.txid().hex(), tx.serialize()


class _Welt:
    """Wallets mit roten UTXOs und eine Attrappen-Kette für ``_umzug``."""

    def __init__(self, cache_dir: str):
        self.cache_dir = cache_dir
        self.empfang_cache: dict = {}
        self.wallets: list = []
        self.rot: dict[str, list[dict]] = {}
        self.roh: dict[str, bytes] = {}
        self.bekannt: dict[str, set] = {}
        self.latent: dict[str, tuple[int, int]] = {}
        self._nr = 0

    def single(self, name: str, seed: int, belegung: dict[int, list[int]]):
        """*belegung*: Empfangs-Index → Beträge der roten UTXOs auf dieser Adresse."""
        root, prv = _konto(seed)
        hd = HDKey.from_string(prv.to_public().to_string())
        eintrag = SimpleNamespace(
            display_name=name, xpub=hd.to_string(), descriptor="", max_addresses=100,
            is_multisig=False, typ="segwit", root=root, konto=prv,
            wallet_id=lambda n=name: "id-" + n,
        )
        self._belege(eintrag, belegung, lambda i: escript.p2wpkh(hd.derive([0, i]).key))
        return eintrag

    def multi(self, name: str, belegung: dict[int, list[int]]):
        roots = [HDKey.from_seed(bytes([40 + i]) * 32, version=NET["xprv"]) for i in range(3)]
        konten = [r.derive("m/48h/0h/0h/2h") for r in roots]
        teile = [
            f"[{r.my_fingerprint.hex()}/48h/0h/0h/2h]{k.to_public().to_string()}/<0;1>/*"
            for r, k in zip(roots, konten)
        ]
        desc = f"wsh(sortedmulti(2,{','.join(teile)}))"
        politik = pb.MultisigPolitik(desc)
        eintrag = SimpleNamespace(
            display_name=name, xpub="", descriptor=desc, max_addresses=100,
            is_multisig=True, typ=politik.typ, wallet_id=lambda n=name: "id-" + n,
        )
        self._belege(eintrag, belegung, lambda i: politik.ableiten(0, i).spk)
        return eintrag

    def _belege(self, eintrag, belegung, spk_an):
        liste = []
        adressen = set()
        for index, betraege in belegung.items():
            spk = spk_an(index)
            adresse = spk.address(NET)
            adressen.add(adresse)
            for wert in betraege:
                self._nr += 1
                txid, roh = _funding(spk, wert, self._nr)
                self.roh[txid] = roh
                liste.append({
                    "txid": txid, "vout": 0, "value_sats": wert, "address": adresse,
                    "typ": "p2wpkh" if not eintrag.is_multisig else "p2wsh",
                    "stufe": "schon_veroeffentlicht",
                })
        self.rot[eintrag.wallet_id()] = liste
        self.bekannt[eintrag.wallet_id()] = adressen
        self.wallets.append(eintrag)

    def lauf(self, modus: str, **extra):
        kette = SimpleNamespace(
            electrum=None, verlauf_geprueft=False,
            roh_tx=lambda t: self.roh.get(t), hoehe=lambda: 850_000,
            hat_history=lambda: None,
        )
        state = SimpleNamespace(cache_dir=self.cache_dir, empfang_cache=self.empfang_cache)

        def rote(_state, entry, _kette):
            return (
                list(self.rot[entry.wallet_id()]), {}, True,
                self.latent.get(entry.wallet_id(), (0, 0)),
            )

        def skripttyp(entry, _utxos, _netz):
            return entry.typ if entry.typ in pb.UNTERSTUETZTE_SKRIPTE else None

        with mock.patch.object(api, "_Kette", lambda _s: kette), \
                mock.patch.object(api, "_rote_utxos", rote):
            return api._umzug(
                state, self.wallets, modus, extra.get("fee_milli", FEE_MILLI),
                ref_hash=lambda x: "ref", schreibe=lambda *a, **k: None,
                chain_network=lambda: NET, skripttyp=skripttyp,
                empfang_max_index=lambda e, s: 100,
                cache_bekannt=lambda s, e: (self.bekannt[e.wallet_id()], 0),
                naechster_empfang=lambda s, e, max_index: extra.get("start", 0),
            )


def _tx(psbt_b64: str) -> PSBT:
    return PSBT.parse(base64.b64decode(psbt_b64))


class TestGruppierung(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        w = _Welt(self.tmp.name)
        # 12 rote UTXOs, 3 Wallets, 5 Adressen
        w.single("Alpha", 1, {0: [200_000, 300_000, 400_000], 1: [250_000, 350_000]})
        w.single("Beta", 2, {0: [500_000, 600_000], 3: [210_000, 220_000]})
        w.multi("Multi", {2: [700_000, 800_000, 900_000]})
        self.welt = w

    def test_adressweise_ergibt_fuenf_psbts(self):
        erg = self.welt.lauf(pu.MODUS_ADRESSE)
        self.assertEqual(erg["status"], "ok")
        self.assertEqual(len(erg["psbts"]), 5)
        self.assertEqual(
            sorted((p["wallet"], p["inputs"]) for p in erg["psbts"]),
            [("Alpha", 2), ("Alpha", 3), ("Beta", 2), ("Beta", 2), ("Multi", 3)],
        )
        self.assertEqual(
            {x["wallet"]: x["anzahl"] for x in erg["je_wallet"]},
            {"Alpha": 2, "Beta": 2, "Multi": 1},
        )

    def test_quelle_entspricht_der_kopfzeile_der_quanten_liste(self):
        """Adressweise: eine PSBT je Adressgruppe, gleiche Kurzform wie die UI."""
        erg = self.welt.lauf(pu.MODUS_ADRESSE)
        rote = {u["address"] for lst in self.welt.rot.values() for u in lst}
        kurz = {a[:12] + "…" + a[-8:] for a in rote}
        self.assertEqual({p["quelle"] for p in erg["psbts"]}, kurz)
        self.assertEqual(erg["modus"], "adresse")
        wallet = self.welt.lauf(pu.MODUS_WALLET)
        self.assertTrue(all(p["quelle"] == "" for p in wallet["psbts"]))

    def test_walletweise_ergibt_drei_psbts(self):
        erg = self.welt.lauf(pu.MODUS_WALLET)
        self.assertEqual(len(erg["psbts"]), 3)
        self.assertEqual(
            sorted((p["wallet"], p["inputs"]) for p in erg["psbts"]),
            [("Alpha", 5), ("Beta", 4), ("Multi", 3)],
        )

    def test_nie_mehrere_wallets_in_einer_psbt(self):
        for modus in pu.MODI:
            with self.subTest(modus=modus):
                erg = _Welt.lauf(self._frisch(), modus)
                for p in erg["psbts"]:
                    roh = {u["txid"] for u in self.welt.rot[p["wallet_id"]]}
                    psbt = _tx(p["psbt_base64"])
                    for vin in psbt.tx.vin:
                        self.assertIn(bytes(vin.txid).hex(), roh)

    def _frisch(self):
        w = _Welt(self.tmp.name + "/frisch-" + str(id(object())))
        Path(w.cache_dir).mkdir(parents=True, exist_ok=True)
        w.single("Alpha", 1, {0: [200_000, 300_000, 400_000], 1: [250_000, 350_000]})
        w.single("Beta", 2, {0: [500_000, 600_000], 3: [210_000, 220_000]})
        w.multi("Multi", {2: [700_000, 800_000, 900_000]})
        return w

    def test_ein_output_kein_wechselgeld_summe_minus_gebuehr(self):
        erg = self.welt.lauf(pu.MODUS_ADRESSE)
        for p in erg["psbts"]:
            psbt = _tx(p["psbt_base64"])
            self.assertEqual(len(psbt.tx.vout), 1)
            self.assertEqual(int(psbt.tx.vout[0].value), p["output_sats"])
            self.assertEqual(p["summe_sats"] - p["output_sats"], p["fee_sats"])
            self.assertGreaterEqual(p["fee_sats"], p["vsize"])  # 1 sat/vB
            self.assertTrue(all(v.sequence == pb.RBF_SEQUENCE for v in psbt.tx.vin))
            self.assertEqual(int(psbt.tx.locktime), 850_000)

    def test_ziel_nie_taproot_nie_doppelt_nie_quelle(self):
        erg = self.welt.lauf(pu.MODUS_ADRESSE)
        ziele = []
        quellen = {a for s in self.welt.bekannt.values() for a in s}
        for p in erg["psbts"]:
            spk = _tx(p["psbt_base64"]).tx.vout[0].script_pubkey.data
            typ, _ = klassifiziere_script(spk)
            self.assertIn(typ, ("p2wpkh", "p2wsh"))
            ziele.append(spk)
            adresse = escript.Script(spk).address(NET)
            self.assertNotIn(adresse, quellen)
        self.assertEqual(len(set(ziele)), len(ziele))

    def test_output_traegt_pfad_der_empfangskette(self):
        erg = self.welt.lauf(pu.MODUS_ADRESSE)
        for p in erg["psbts"]:
            scope = _tx(p["psbt_base64"]).outputs[0]
            if p["wallet"] == "Multi":
                self.assertTrue(scope.witness_script is not None)
                pfade = [list(d.derivation) for d in scope.bip32_derivations.values()]
            else:
                pfade = [list(d.derivation) for d in scope.bip32_derivations.values()]
            self.assertTrue(pfade)
            for pf in pfade:
                self.assertEqual(pf[-2], 0)  # /0/* — nie Wechselkette

    def test_single_sig_psbt_ist_signierbar(self):
        erg = self.welt.lauf(pu.MODUS_WALLET)
        alpha = next(p for p in erg["psbts"] if p["wallet"] == "Alpha")
        psbt = _tx(alpha["psbt_base64"])
        # Der Konto-Schlüssel passt zum Fingerprint des XPUB in der PSBT (ohne Deskriptor-Origin).
        self.assertEqual(psbt.sign_with(self.welt.wallets[0].konto), 5)

    def test_reservierung_gilt_ueber_laeufe(self):
        e1 = self.welt.lauf(pu.MODUS_ADRESSE)
        e2 = self.welt.lauf(pu.MODUS_ADRESSE)
        z1 = {_tx(p["psbt_base64"]).tx.vout[0].script_pubkey.data for p in e1["psbts"]}
        z2 = {_tx(p["psbt_base64"]).tx.vout[0].script_pubkey.data for p in e2["psbts"]}
        self.assertEqual(len(z1), 5)
        self.assertEqual(len(z2), 5)
        self.assertFalse(z1 & z2, "reservierte Adresse wurde noch einmal vergeben")
        # Nummern laufen weiter, Namen bleiben eindeutig.
        namen1 = sorted(p["datei"] for p in e1["psbts"])
        namen2 = sorted(p["datei"] for p in e2["psbts"])
        self.assertEqual(namen1, ["Alpha_1.psbt", "Alpha_2.psbt", "Beta_1.psbt", "Beta_2.psbt", "Multi_1.psbt"])
        self.assertEqual(namen2, ["Alpha_3.psbt", "Alpha_4.psbt", "Beta_3.psbt", "Beta_4.psbt", "Multi_2.psbt"])
        res = pu.Reservierung(self.tmp.name)
        self.assertEqual(len(res.indizes("id-Alpha")), 4)
        # Gespeichert sind nur Indizes — keine Adresse, kein Schlüssel.
        text = (Path(self.tmp.name) / pu.RESERVIERT_DATEI).read_text(encoding="utf-8")
        self.assertNotIn("bc1", text)
        self.assertNotIn("xpub", text)

    def test_dock_adresse_und_bekannte_werden_uebersprungen(self):
        self.welt.empfang_cache["id-Alpha"] = {"index": 0}
        hd_alpha = HDKey.from_string(self.welt.wallets[0].xpub)
        bekannt = self.welt.bekannt["id-Alpha"]
        bekannt.add(escript.p2wpkh(hd_alpha.derive([0, 1]).key).address(NET))
        erg = self.welt.lauf(pu.MODUS_WALLET)
        alpha = next(p for p in erg["psbts"] if p["wallet"] == "Alpha")
        scope = _tx(alpha["psbt_base64"]).outputs[0]
        index = list(scope.bip32_derivations.values())[0].derivation[-1]
        self.assertEqual(index, 2)  # 0 = Dock, 1 = bekannt

    def test_zip_bei_mehreren_nicht_bei_einer(self):
        erg = self.welt.lauf(pu.MODUS_ADRESSE)
        self.assertIn("zip_base64", erg)
        z = zipfile.ZipFile(io.BytesIO(base64.b64decode(erg["zip_base64"])))
        self.assertEqual(sorted(z.namelist()), sorted(p["datei"] for p in erg["psbts"]))
        for p in erg["psbts"]:
            self.assertEqual(z.read(p["datei"]), base64.b64decode(p["psbt_base64"]))
        w = _Welt(self.tmp.name + "/eins")
        Path(w.cache_dir).mkdir()
        w.single("Solo", 9, {0: [300_000]})
        solo = w.lauf(pu.MODUS_ADRESSE)
        self.assertEqual(len(solo["psbts"]), 1)
        self.assertNotIn("zip_base64", solo)


class TestLatentUndGap(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.welt = _Welt(self.tmp.name)

    def test_latente_werden_gemeldet_aber_nicht_umgezogen(self):
        e = self.welt.single("Alpha", 1, {0: [500_000, 400_000]})
        self.welt.latent[e.wallet_id()] = (3, 123_000)
        erg = self.welt.lauf(pu.MODUS_ADRESSE)
        self.assertEqual(erg["latent_anzahl"], 3)
        self.assertEqual(erg["latent_sats"], 123_000)
        self.assertEqual(sum(p["inputs"] for p in erg["psbts"]), 2)

    def test_gap_warnung_ab_mehr_als_20_unbenutzten(self):
        self.welt.single("Viele", 2, {i: [500_000] for i in range(22)})
        erg = self.welt.lauf(pu.MODUS_ADRESSE, start=22)
        self.assertEqual(len(erg["psbts"]), 22)
        self.assertEqual(len(erg["warnungen"]), 1)
        w = erg["warnungen"][0]
        self.assertEqual((w["wallet"], w["grund"], w["gap"]), ("Viele", "gap", 20))
        self.assertGreater(w["unbenutzt"], 20)

    def test_keine_gap_warnung_bei_wenigen(self):
        self.welt.single("Wenige", 3, {i: [500_000] for i in range(5)})
        erg = self.welt.lauf(pu.MODUS_ADRESSE)
        self.assertEqual(erg["warnungen"], [])

    def test_walletweise_erzeugt_keine_gap(self):
        self.welt.single("Viele", 2, {i: [500_000] for i in range(22)})
        erg = self.welt.lauf(pu.MODUS_WALLET, start=22)
        self.assertEqual(len(erg["psbts"]), 1)
        self.assertEqual(erg["warnungen"], [])


class TestStaub(unittest.TestCase):

    def test_staub_wird_ausgelassen_und_gemeldet(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = _Welt(tmp)
            # 68 vB Input bei 1 sat/vB: unter 68 000 sats kostet der Umzug > 0,1 %.
            w.single("Alpha", 1, {0: [300_000, 5_000, 60_000]})
            erg = w.lauf(pu.MODUS_ADRESSE)
            self.assertEqual(len(erg["psbts"]), 1)
            self.assertEqual(erg["psbts"][0]["inputs"], 1)
            self.assertEqual(sorted(s["wert_sats"] for s in erg["staub"]), [5_000, 60_000])
            self.assertTrue(all(s["wallet"] == "Alpha" for s in erg["staub"]))

    def test_nur_staub_gibt_keine_psbt(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = _Welt(tmp)
            w.single("Alpha", 1, {0: [5_000, 9_000]})
            erg = w.lauf(pu.MODUS_ADRESSE)
            self.assertEqual(erg["status"], "nichts_gebaut")
            self.assertEqual(erg["psbts"], [])
            self.assertEqual(len(erg["staub"]), 2)
            self.assertFalse(Path(tmp, pu.RESERVIERT_DATEI).exists() and pu.Reservierung(tmp).indizes("id-Alpha"))

    def test_hoehere_rate_zieht_mehr_staub(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = _Welt(tmp)
            w.single("Alpha", 1, {0: [300_000, 1_000_000]})
            billig = w.lauf(pu.MODUS_ADRESSE)
            self.assertEqual(billig["staub"], [])
            teuer = _Welt(tmp + "/t")
            Path(teuer.cache_dir).mkdir()
            teuer.single("Alpha", 1, {0: [300_000, 1_000_000]})
            erg = teuer.lauf(pu.MODUS_ADRESSE, fee_milli=5000)  # 68·5 = 340 sat > 0,1 % von 300 000
            self.assertEqual([s["wert_sats"] for s in erg["staub"]], [300_000])

    def test_gesamtgebuehr_deckel_der_psbt(self):
        ziel = escript.p2wpkh(HDKey.from_seed(b"\x05" * 32).key).data
        def utxos(wert):
            return [
                {"txid": "a" * 64, "vout": i, "wert": wert, "adresse": "x",
                 "change": 0, "index": 0}
                for i in range(3)
            ]

        # Jeder für sich knapp über der Input-Grenze, zusammen mit Output-Anteil zu teuer:
        # der Deckel gilt auch für die ganze PSBT, dann fliegen die kleinsten.
        behalten, staub = pu.staub_trennen(utxos(70_000), input_typ="segwit", ziel_spk=ziel, fee_milli=1000)
        self.assertEqual((behalten, len(staub)), ([], 3))
        behalten, staub = pu.staub_trennen(utxos(120_000), input_typ="segwit", ziel_spk=ziel, fee_milli=1000)
        self.assertEqual((len(behalten), staub), (3, []))
        gemischt = utxos(120_000)
        gemischt[0]["wert"] = 70_000
        gemischt[1]["wert"] = 70_000
        behalten, staub = pu.staub_trennen(gemischt, input_typ="segwit", ziel_spk=ziel, fee_milli=1000)
        gebuehr = pb.gebuehr_fuer(1000, pb.vsize_tx(["segwit"] * len(behalten), [ziel]))
        self.assertLessEqual(gebuehr * 1000, sum(x["wert"] for x in behalten))
        self.assertEqual(len(behalten) + len(staub), 3)


class TestZielUndTaproot(unittest.TestCase):

    def test_taproot_wallet_wird_uebersprungen(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = _Welt(tmp)
            e = w.single("Tr", 3, {0: [300_000]})
            e.typ = "taproot"
            for u in w.rot["id-Tr"]:
                u["typ"] = "p2tr"
            erg = w.lauf(pu.MODUS_ADRESSE)
            self.assertEqual(erg["psbts"], [])
            self.assertEqual(erg["uebersprungen"][0]["grund"], pu.GRUND_TAPROOT)
            self.assertEqual(erg["uebersprungen"][0]["anzahl"], 1)

    def test_taproot_wird_nie_ziel(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = _Welt(tmp)
            w.single("Alpha", 1, {0: [300_000]})
            erg = w.lauf(pu.MODUS_WALLET)
            spk = _tx(erg["psbts"][0]["psbt_base64"]).tx.vout[0].script_pubkey.data
            self.assertNotEqual(klassifiziere_script(spk)[0], "p2tr")

    def test_freier_index_regeln(self):
        adr = lambda i: f"a{i}"  # noqa: E731
        self.assertEqual(
            pu.naechster_freier_empfang(adr, 0, bekannt={"a0"}, reserviert={1}, obergrenze=50, sperr_indizes={2}),
            3,
        )
        self.assertEqual(
            pu.naechster_freier_empfang(
                adr, 0, bekannt=set(), reserviert=set(), obergrenze=50,
                hat_history=lambda a: a in {"a0", "a1"},
            ),
            2,
        )
        with self.assertRaises(IndexError):
            pu.naechster_freier_empfang(adr, 0, bekannt=set(), reserviert=set(range(100)), obergrenze=10)


class TestDateinamen(unittest.TestCase):

    def test_namen(self):
        self.assertEqual(pu.dateiname("Sparwallet", 1), "Sparwallet_1.psbt")
        self.assertEqual(pu.dateiname("Mein Wallet / Ä:ö*", 12), "Mein-Wallet-Ä-ö_12.psbt")
        self.assertEqual(pu.dateiname("", 3), "wallet_3.psbt")
        self.assertEqual(pu.dateiname("CON", 1), "wallet-CON_1.psbt")
        self.assertEqual(pu.dateiname("../../etc", 2), "etc_2.psbt")
        self.assertNotIn("/", pu.dateiname("a/b\\c", 1))

    def test_zaehler_je_dateisicherem_namen(self):
        r = pu.Reservierung(None)
        self.assertEqual([r.naechste_nummer("A b"), r.naechste_nummer("A-b"), r.naechste_nummer("X")], [1, 2, 1])


class TestOberflaeche(unittest.TestCase):

    def test_knopf_dialog_und_route(self):
        wurzel = Path(__file__).resolve().parent.parent
        html = (wurzel / "web" / "index.html").read_text(encoding="utf-8")
        for stelle in (
            'id="tools-quanten-psbt"', 'id="quanten-psbt-dialog"',
            'id="quanten-psbt-walletweise"', 'id="quanten-psbt-adressweise"',
            'id="quanten-psbt-cancel"', 'id="quanten-psbt-ergebnis-dialog"',
        ):
            self.assertIn(stelle, html)
        # Default Adressweise: hervorgehoben und fokussiert.
        i = html.index('id="quanten-psbt-adressweise"')
        self.assertIn("knopf-primaer", html[i - 60:i + 120])
        self.assertIn("autofocus", html[i:i + 200])
        js = (wurzel / "web" / "views" / "tools.js").read_text(encoding="utf-8")
        self.assertIn('api("/tools/quanten-psbt"', js)
        # Quanten-Liste nach Adresse gruppiert, Gruppe klappt auf, ein UTXO nicht.
        self.assertIn("(daten.gruppen || []).map(quantenGruppe)", js)
        self.assertIn('document.createElement("details")', js)
        self.assertIn("if (utxos.length === 1) return quantenZeile(utxos[0]);", js)
        self.assertIn("tools.quantumPsbtGroupLine", js)
        server = (wurzel / "server.py").read_text(encoding="utf-8")
        self.assertIn('["tools", "quanten-psbt"]', server)
        import json

        de = json.loads((wurzel / "web" / "locales" / "de.json").read_text(encoding="utf-8"))
        self.assertEqual(
            de["dialog.quantumPsbt.body"],
            "Alle roten UTXOs werden auf frische Adressen umgezogen, so dass sie "
            "anschließend grün wären. Soll Walletweise konsolidiert werden oder Adresseweise?",
        )
        self.assertEqual(
            (de["dialog.quantumPsbt.wallet"], de["dialog.quantumPsbt.address"], de["dialog.quantumPsbt.cancel"]),
            ("Walletweise", "Adressweise", "Cancel"),
        )


if __name__ == "__main__":
    unittest.main()
