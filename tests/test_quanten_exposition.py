"""Quanten-Exposition: Skript-Typ einordnen, Bestand nach Stufe zählen."""
import tempfile
import unittest
from pathlib import Path

from embit import ec
from embit.script import Script, p2pkh, p2sh, p2tr, p2wpkh, p2wsh

import main
from core.quanten_exposition import (
    LISTE_DECKEL,
    STUFE_BEIM_AUSGEBEN,
    STUFE_LATENT,
    STUFE_NICHT_GEPRUEFT,
    STUFE_OFFEN,
    STUFE_UNKLAR,
    STUFE_VEROEFFENTLICHT,
    bestand,
    gelbe_adressen,
    klassifiziere_adresse,
    klassifiziere_script,
    pruefe_adresse,
    stufe_mit_historie,
    wrapper_sicher,
)
from httpserver.api.tools import api_tools_quanten_adresse
from tests.fixtures import BIP84_RECEIVE_0
from tests.test_api import ApiTestBasis

_SCHLUESSEL = ec.PrivateKey(b"\x11" * 32).get_public_key()
_SCHLUESSEL_B = ec.PrivateKey(b"\x22" * 32).get_public_key()

P2PKH = p2pkh(_SCHLUESSEL).address()
P2WPKH_B = p2wpkh(_SCHLUESSEL_B).address()
P2SH = p2sh(p2wpkh(_SCHLUESSEL)).address()
P2WPKH = p2wpkh(_SCHLUESSEL).address()
P2WSH = p2wsh(Script(b"\x51")).address()
P2TR = p2tr(_SCHLUESSEL).address()


class _Eintrag:
    """Minimalform eines Wallet-Eintrags, wie analyse_entries ihn liefert."""

    def __init__(self, name: str, schluessel: str = "xpub-test"):
        self.display_name = name
        self.analyse_schluessel = schluessel

    def wallet_id(self) -> str:
        return "id-" + self.display_name


class _State:
    def __init__(self, wallet=None):
        self.wallet_ctx = wallet

    def context_bereit(self) -> bool:
        return True


class TestKlassifikation(unittest.TestCase):

    def test_adresstypen(self):
        faelle = {
            P2PKH: ("p2pkh", STUFE_BEIM_AUSGEBEN),
            P2SH: ("p2sh", STUFE_BEIM_AUSGEBEN),
            P2WPKH: ("p2wpkh", STUFE_BEIM_AUSGEBEN),
            P2WSH: ("p2wsh", STUFE_BEIM_AUSGEBEN),
            P2TR: ("p2tr", STUFE_OFFEN),
        }
        for adresse, erwartet in faelle.items():
            with self.subTest(adresse=adresse):
                self.assertEqual(klassifiziere_adresse(adresse), erwartet)

    def test_p2pk_und_bare_multisig_stehen_offen(self):
        """Beide schreiben den Pubkey direkt in den Output."""
        pub = _SCHLUESSEL.sec()
        p2pk_33 = bytes([0x21]) + pub + bytes([0xAC])
        self.assertEqual(
            klassifiziere_script(p2pk_33), ("p2pk", STUFE_OFFEN)
        )
        zweiter = ec.PrivateKey(b"\x22" * 32).get_public_key().sec()
        multisig = (
            bytes([0x51, 0x21]) + pub + bytes([0x21]) + zweiter
            + bytes([0x52, 0xAE])
        )
        self.assertEqual(
            klassifiziere_script(multisig), ("multisig", STUFE_OFFEN)
        )

    def test_unbekanntes_bleibt_unklar(self):
        self.assertEqual(
            klassifiziere_script(b"\x6a\x04test"), ("sonstiges", STUFE_UNKLAR)
        )
        self.assertEqual(
            klassifiziere_script(b""), ("sonstiges", STUFE_UNKLAR)
        )

    def test_pruefe_adresse_ungueltig(self):
        self.assertEqual(pruefe_adresse("keine-adresse")["status"], "ungueltig")
        self.assertEqual(pruefe_adresse("   ")["status"], "ungueltig")
        treffer = pruefe_adresse(P2TR)
        self.assertEqual(treffer["status"], "ok")
        self.assertEqual(treffer["stufe"], STUFE_OFFEN)
        self.assertEqual(treffer["typ"], "p2tr")
        # URI und Grossschreibung laufen durch dieselbe Bereinigung.
        self.assertEqual(
            pruefe_adresse("bitcoin:" + P2WPKH + "?amount=0.01")["address"],
            P2WPKH,
        )


    def test_netz_wird_nicht_gefiltert(self):
        """Die Karte prüft den Typ, nicht das Netz.

        Dieselbe Linie wie beim Adress-Werkzeug: eine gültige Adresse wird
        eingeordnet, auch wenn sie zu einem anderen Netz gehört. Ein Netzfilter
        hier würde eine Typauskunft mit einer Besitzprüfung verwechseln.
        """
        mainnet = "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4"
        treffer = pruefe_adresse(mainnet)
        self.assertEqual(treffer["status"], "ok")
        self.assertEqual(treffer["typ"], "p2wpkh")

    def test_api_adresse(self):
        main.set_chain_network("main")
        koerper = api_tools_quanten_adresse(_State(), {"address": P2WPKH})
        self.assertEqual(koerper["stufe"], STUFE_BEIM_AUSGEBEN)
        self.assertEqual(
            api_tools_quanten_adresse(_State(), {})["status"], "ungueltig"
        )


class TestBestand(unittest.TestCase):

    def setUp(self):
        main.set_chain_network("main")

    def _lauf(self, cache: dict, eintraege=None, verlauf=None):
        eintraege = eintraege or [_Eintrag("Cold Storage")]
        return bestand(
            eintraege=eintraege,
            lade_bestand=lambda s: cache.get(s),
            lade_verlauf=lambda s: None if verlauf is None else verlauf.get(s),
        )

    def _verlauf(self, adresse, txid="aa", vout=0, spent=False, extra=None, geplant=None):
        eintraege = [{
            "address": adresse, "txid": txid, "vout": vout, "spent": spent,
        }]
        if extra:
            eintraege.extend(extra)
        adressen = geplant if geplant is not None else [adresse]
        return {
            "eintraege": eintraege,
            "meta": {
                "incomplete": False,
                "planned_addresses": adressen,
                "scanned_addresses": [],
            },
        }

    def test_summen_und_reihenfolge(self):
        cache = {"xpub-test": [
            {"address": P2WPKH, "value": 1_000, "txid": "aa", "vout": 0},
            {"address": P2TR, "value": 5_000, "txid": "bb", "vout": 1},
            {"address": P2PKH, "value": 2_000, "txid": "cc", "vout": 0},
        ]}
        ergebnis = self._lauf(cache)
        self.assertEqual(ergebnis["gesamt_anzahl"], 3)
        self.assertEqual(ergebnis["gesamt_sats"], 8_000)
        self.assertEqual(ergebnis["offen_anzahl"], 1)
        self.assertEqual(ergebnis["offen_sats"], 5_000)
        self.assertTrue(ergebnis["historie_offen"])
        # Offene Ausgabe zuerst. Ohne Verlauf sind P2PKH und P2WPKH nicht geprüft.
        self.assertEqual(ergebnis["liste"][0]["txid"], "bb")
        self.assertEqual(ergebnis["liste"][0]["wallet"], "Cold Storage")
        self.assertEqual(ergebnis["liste"][0]["wallet_id"], "id-Cold Storage")
        stufen = {s["stufe"]: s for s in ergebnis["stufen"]}
        self.assertEqual(stufen[STUFE_OFFEN]["sats"], 5_000)
        self.assertEqual(stufen[STUFE_NICHT_GEPRUEFT]["anzahl"], 2)
        self.assertEqual(stufen[STUFE_BEIM_AUSGEBEN]["anzahl"], 0)

    def test_ohne_adresse_bleibt_unklar(self):
        """Eine bare P2PK-Ausgabe hat keine Adresse — nicht raten."""
        cache = {"xpub-test": [{"address": "", "value": 900, "txid": "dd"}]}
        ergebnis = self._lauf(cache)
        self.assertEqual(ergebnis["liste"][0]["stufe"], STUFE_UNKLAR)
        self.assertEqual(ergebnis["liste"][0]["typ"], "ohne_adresse")

    def test_pending_und_leerer_cache(self):
        cache = {"xpub-test": [
            {"address": P2WPKH, "value": 100, "spending_pending": True},
        ]}
        ergebnis = self._lauf(cache)
        self.assertEqual(ergebnis["gesamt_anzahl"], 0)
        leer = bestand(eintraege=[_Eintrag("Leer")], lade_bestand=lambda s: None)
        self.assertEqual(leer["gesamt_anzahl"], 0)
        self.assertEqual(leer["wallets"], 1)

    def test_deckel_gilt_fuer_adressgruppen(self):
        adressen = [
            p2tr(ec.PrivateKey((i + 1).to_bytes(32, "big")).get_public_key()).address()
            for i in range(LISTE_DECKEL + 7)
        ]
        cache = {"xpub-test": [
            {"address": a, "value": 1, "txid": f"{i:04x}", "vout": 0}
            for i, a in enumerate(adressen)
        ]}
        ergebnis = self._lauf(cache)
        self.assertEqual(len(ergebnis["gruppen"]), LISTE_DECKEL)
        self.assertEqual(ergebnis["gruppen_weitere"], 7)
        self.assertEqual(ergebnis["gruppen_gesamt"], LISTE_DECKEL + 7)
        self.assertEqual(len(ergebnis["liste"]), LISTE_DECKEL)
        self.assertEqual(ergebnis["weitere"], 7)
        self.assertEqual(ergebnis["offen_anzahl"], LISTE_DECKEL + 7)

    def test_mehrere_utxos_einer_adresse_sind_eine_gruppe(self):
        """Viele UTXOs auf einer Adresse zählen für den Deckel nur einmal."""
        cache = {"xpub-test": [
            {"address": P2TR, "value": 1, "txid": f"{i:04x}", "vout": 0}
            for i in range(LISTE_DECKEL + 7)
        ]}
        ergebnis = self._lauf(cache)
        self.assertEqual(len(ergebnis["gruppen"]), 1)
        self.assertEqual(ergebnis["gruppen"][0]["anzahl"], LISTE_DECKEL + 7)
        self.assertEqual(ergebnis["gruppen_weitere"], 0)
        self.assertEqual(ergebnis["weitere"], 0)

    def test_gruppen_kopfzeile_schlechteste_stufe_summe_anzahl(self):
        """Eine Adresse mit rotem und grünem UTXO ist als Gruppe rot."""
        cache = {"xpub-test": [
            {"address": P2WPKH, "value": 1_000, "txid": "a1", "vout": 0},
            {"address": P2WPKH, "value": 4_000, "txid": "a2", "vout": 1},
            {"address": P2WPKH_B, "value": 700, "txid": "b1", "vout": 0},
            {"address": P2TR, "value": 50, "txid": "t1", "vout": 0},
            {"address": "", "value": 9, "txid": "p1", "vout": 0},
            {"address": "", "value": 8, "txid": "p2", "vout": 1},
        ]}
        extra = [
            {"address": P2WPKH, "txid": "alt", "vout": 0, "spent": True},
            {"address": P2WPKH, "txid": "a1", "vout": 0, "spent": False},
            {"address": P2WPKH, "txid": "a2", "vout": 1, "spent": False},
            {"address": P2WPKH_B, "txid": "b1", "vout": 0, "spent": False},
            {"address": P2TR, "txid": "t1", "vout": 0, "spent": False},
        ]
        verlauf = {"xpub-test": self._verlauf(
            P2WPKH, txid="a1", extra=extra, geplant=[P2WPKH, P2WPKH_B, P2TR],
        )}
        ergebnis = self._lauf(cache, verlauf=verlauf)
        gruppen = ergebnis["gruppen"]
        je_adresse = {g["address"]: g for g in gruppen if g["address"]}
        g = je_adresse[P2WPKH]
        self.assertEqual(
            (g["stufe"], g["sats"], g["anzahl"], g["wallet"], g["typ"]),
            (STUFE_VEROEFFENTLICHT, 5_000, 2, "Cold Storage", "p2wpkh"),
        )
        # UTXOs der Gruppe: größter Betrag zuerst.
        self.assertEqual([u["txid"] for u in g["utxos"]], ["a2", "a1"])
        self.assertEqual(je_adresse[P2WPKH_B]["stufe"], STUFE_BEIM_AUSGEBEN)
        # Bare P2PK ohne Adresse: jeder Ausgang eine eigene Gruppe.
        ohne = [g for g in gruppen if not g["address"]]
        self.assertEqual(len(ohne), 2)
        # Rot vor Grün; innerhalb derselben Stufe die größere Summe zuerst.
        reihenfolge = [g["stufe"] for g in gruppen]
        self.assertEqual(reihenfolge, sorted(
            reihenfolge, key=lambda x: __import__(
                "core.quanten_exposition", fromlist=["STUFEN"]).STUFEN.index(x),
        ))
        self.assertEqual(
            sum(g["anzahl"] for g in gruppen), ergebnis["gesamt_anzahl"],
        )

    def test_gruppe_mit_latenten_utxos(self):
        cache = {"xpub-test": [
            {"address": P2WPKH, "value": 1_000, "txid": "a1", "vout": 0},
            {"address": P2WPKH, "value": 2_000, "txid": "a2", "vout": 1},
        ]}
        extra = [{"address": P2WPKH, "txid": "a2", "vout": 1, "spent": False}]
        verlauf = {"xpub-test": self._verlauf(
            P2WPKH, txid="a1", extra=extra, geplant=[P2WPKH],
        )}
        ergebnis = self._lauf(cache, verlauf=verlauf)
        self.assertEqual(len(ergebnis["gruppen"]), 1)
        g = ergebnis["gruppen"][0]
        self.assertEqual((g["stufe"], g["anzahl"], g["sats"]), (STUFE_LATENT, 2, 3_000))

    def test_fertiger_verlauf_bleibt_mild(self):
        cache = {"xpub-test": [
            {"address": P2WPKH, "value": 1_000, "txid": "aa", "vout": 0},
            {"address": P2SH, "value": 400, "txid": "sh", "vout": 0},
        ]}
        verlauf = {"xpub-test": self._verlauf(P2WPKH, geplant=[P2WPKH, P2SH])}
        verlauf["xpub-test"]["eintraege"].append({
            "address": P2SH, "txid": "sh", "vout": 0, "spent": False,
        })
        ergebnis = self._lauf(cache, verlauf=verlauf)
        stufen = {zeile["address"]: zeile["stufe"] for zeile in ergebnis["liste"]}
        self.assertEqual(stufen[P2WPKH], STUFE_BEIM_AUSGEBEN)
        self.assertEqual(stufen[P2SH], STUFE_BEIM_AUSGEBEN)
        self.assertFalse(ergebnis["historie_offen"])

    def test_frueherer_spend_wird_veroeffentlicht(self):
        cache = {"xpub-test": [
            {"address": P2WPKH, "value": 1_000, "txid": "neu", "vout": 0},
            {"address": P2PKH, "value": 2_000, "txid": "pkh", "vout": 1},
            {"address": P2SH, "value": 300, "txid": "sh", "vout": 0},
        ]}
        extra = [
            {"address": P2WPKH, "txid": "alt", "vout": 0, "spent": True},
            {"address": P2PKH, "txid": "altpkh", "vout": 0, "spent": True},
            {"address": P2SH, "txid": "altsh", "vout": 0, "spent": True},
            {"address": P2PKH, "txid": "pkh", "vout": 1, "spent": False},
            {"address": P2SH, "txid": "sh", "vout": 0, "spent": False},
        ]
        verlauf = {"xpub-test": self._verlauf(
            P2WPKH, txid="neu", extra=extra,
            geplant=[P2WPKH, P2PKH, P2SH],
        )}
        ergebnis = self._lauf(cache, verlauf=verlauf)
        stufen = {zeile["address"]: zeile["stufe"] for zeile in ergebnis["liste"]}
        self.assertEqual(stufen[P2WPKH], STUFE_VEROEFFENTLICHT)
        self.assertEqual(stufen[P2PKH], STUFE_VEROEFFENTLICHT)
        # Nested SegWit: das Redeem-Skript legt den Pubkey beim Spend offen.
        self.assertEqual(stufen[P2SH], STUFE_VEROEFFENTLICHT)
        self.assertFalse(ergebnis["historie_offen"])

    def test_p2wsh_multisig_nach_spend_rot(self):
        cache = {"xpub-test": [
            {"address": P2WSH, "value": 5_000, "txid": "neu", "vout": 0},
        ]}
        extra = [
            {"address": P2WSH, "txid": "alt", "vout": 0, "spent": True},
            {"address": P2WSH, "txid": "neu", "vout": 0, "spent": False},
        ]
        verlauf = {"xpub-test": self._verlauf(
            P2WSH, txid="alt", spent=True, extra=extra, geplant=[P2WSH],
        )}
        ergebnis = self._lauf(cache, verlauf=verlauf)
        self.assertEqual(ergebnis["liste"][0]["stufe"], STUFE_VEROEFFENTLICHT)

    def test_unsicherer_wrapper_nach_spend_ist_gelb(self):
        """P2WSH in einer Single-Sig-Wallet ist kein Wallet-Skript: nicht raten."""
        class _Single(_Eintrag):
            is_multisig = False
            script_type = "segwit"

        cache = {"xpub-test": [
            {"address": P2WSH, "value": 900, "txid": "neu", "vout": 0},
            {"address": P2SH, "value": 800, "txid": "sh", "vout": 0},
        ]}
        extra = [
            {"address": P2WSH, "txid": "alt", "vout": 0, "spent": True},
            {"address": P2WSH, "txid": "neu", "vout": 0, "spent": False},
            {"address": P2SH, "txid": "alts", "vout": 0, "spent": True},
            {"address": P2SH, "txid": "sh", "vout": 0, "spent": False},
        ]
        verlauf = {"xpub-test": self._verlauf(
            P2WSH, txid="alt", spent=True, extra=extra, geplant=[P2WSH, P2SH],
        )}
        ergebnis = self._lauf(cache, [_Single("Einzel")], verlauf)
        stufen = {z["address"]: z["stufe"] for z in ergebnis["liste"]}
        self.assertEqual(stufen[P2WSH], STUFE_UNKLAR)
        self.assertEqual(stufen[P2SH], STUFE_UNKLAR)
        self.assertTrue(wrapper_sicher("p2wpkh", _Single("x")))
        self.assertFalse(wrapper_sicher("p2wsh", _Single("x")))
        self.assertTrue(wrapper_sicher("p2wsh", _Eintrag("x")))

    def test_ohne_verlauf_sind_p2sh_und_p2wsh_nicht_geprueft(self):
        cache = {"xpub-test": [
            {"address": P2SH, "value": 300, "txid": "sh", "vout": 0},
            {"address": P2WSH, "value": 400, "txid": "ws", "vout": 0},
        ]}
        ergebnis = self._lauf(cache)
        for zeile in ergebnis["liste"]:
            self.assertEqual(zeile["stufe"], STUFE_NICHT_GEPRUEFT)

    def test_latent_mehrere_utxos_auf_unbenutzter_adresse(self):
        cache = {"xpub-test": [
            {"address": P2WPKH, "value": 1_000, "txid": "a1", "vout": 0},
            {"address": P2WPKH, "value": 2_000, "txid": "a2", "vout": 1},
            {"address": P2WPKH_B, "value": 700, "txid": "b1", "vout": 0},
        ]}
        extra = [
            {"address": P2WPKH, "txid": "a2", "vout": 1, "spent": False},
            {"address": P2WPKH_B, "txid": "b1", "vout": 0, "spent": False},
        ]
        verlauf = {"xpub-test": self._verlauf(
            P2WPKH, txid="a1", extra=extra, geplant=[P2WPKH, P2WPKH_B],
        )}
        ergebnis = self._lauf(cache, verlauf=verlauf)
        stufen = {z["txid"]: z["stufe"] for z in ergebnis["liste"]}
        self.assertEqual(stufen["a1"], STUFE_LATENT)
        self.assertEqual(stufen["a2"], STUFE_LATENT)
        self.assertEqual(stufen["b1"], STUFE_BEIM_AUSGEBEN)
        summen = {s["stufe"]: s for s in ergebnis["stufen"]}
        self.assertEqual(summen[STUFE_LATENT]["anzahl"], 2)
        self.assertEqual(summen[STUFE_LATENT]["sats"], 3_000)

    def test_latent_nie_ohne_fertigen_verlauf_und_nie_nach_spend(self):
        cache = {"xpub-test": [
            {"address": P2WPKH, "value": 1_000, "txid": "a1", "vout": 0},
            {"address": P2WPKH, "value": 2_000, "txid": "a2", "vout": 1},
        ]}
        ohne = self._lauf(cache)
        self.assertTrue(all(
            z["stufe"] == STUFE_NICHT_GEPRUEFT for z in ohne["liste"]
        ))
        extra = [
            {"address": P2WPKH, "txid": "a2", "vout": 1, "spent": False},
            {"address": P2WPKH, "txid": "alt", "vout": 0, "spent": True},
        ]
        verlauf = {"xpub-test": self._verlauf(
            P2WPKH, txid="a1", extra=extra, geplant=[P2WPKH],
        )}
        spaeter = self._lauf(cache, verlauf=verlauf)
        self.assertTrue(all(
            z["stufe"] == STUFE_VEROEFFENTLICHT for z in spaeter["liste"]
        ))

    def test_latent_reihenfolge_und_taproot_unberuehrt(self):
        self.assertTrue(
            __import__("core.quanten_exposition", fromlist=["STUFEN"]).STUFEN.index(STUFE_LATENT)
            > 1
        )
        self.assertEqual(stufe_mit_historie(
            "p2tr", STUFE_OFFEN, "x", frueher_ausgegeben=set(), luecke=False,
            auf_adresse=3,
        ), STUFE_OFFEN)
        self.assertEqual(stufe_mit_historie(
            "p2wpkh", STUFE_BEIM_AUSGEBEN, "x", frueher_ausgegeben=set(),
            luecke=False, auf_adresse=1,
        ), STUFE_BEIM_AUSGEBEN)

    def test_luecke_trifft_nur_den_fehlenden_ausgang(self):
        """Ein neuer UTXO ohne Verlaufszeile lässt die abgefragten Ausgänge stehen."""
        cache = {"xpub-test": [
            {"address": P2WPKH, "value": 1_000, "txid": "aa", "vout": 0},
            {"address": P2WPKH_B, "value": 700, "txid": "neu", "vout": 0},
            {"address": P2PKH, "value": 2_000, "txid": "fehlt", "vout": 0},
            {"address": P2TR, "value": 5_000, "txid": "tr", "vout": 0},
        ]}
        extra = [
            {"address": P2WPKH, "txid": "alt", "vout": 0, "spent": True},
            {"address": P2WPKH_B, "txid": "neu", "vout": 0, "spent": False},
        ]
        verlauf = {"xpub-test": self._verlauf(
            P2WPKH, extra=extra, geplant=[P2WPKH, P2WPKH_B, P2PKH, P2TR],
        )}
        ergebnis = self._lauf(cache, verlauf=verlauf)
        stufen = {zeile["txid"]: zeile["stufe"] for zeile in ergebnis["liste"]}
        self.assertEqual(stufen["aa"], STUFE_VEROEFFENTLICHT)
        self.assertEqual(stufen["neu"], STUFE_BEIM_AUSGEBEN)
        self.assertEqual(stufen["fehlt"], STUFE_NICHT_GEPRUEFT)
        self.assertEqual(stufen["tr"], STUFE_OFFEN)
        self.assertTrue(ergebnis["historie_offen"])

    def test_abgefragter_ausgang_ohne_spend_bleibt_mild(self):
        cache = {"xpub-test": [
            {"address": P2WPKH, "value": 800, "txid": "aa", "vout": 0},
        ]}
        verlauf = {"xpub-test": self._verlauf(P2WPKH)}
        ergebnis = self._lauf(cache, verlauf=verlauf)
        self.assertEqual(ergebnis["liste"][0]["stufe"], STUFE_BEIM_AUSGEBEN)
        self.assertFalse(ergebnis["historie_offen"])

    def test_unvollstaendiger_lauf_und_altes_format(self):
        cache = {"xpub-test": [
            {"address": P2PKH, "value": 100, "txid": "aa", "vout": 0},
        ]}
        abbruch = self._verlauf(P2PKH)
        abbruch["meta"]["incomplete"] = True
        ergebnis = self._lauf(cache, verlauf={"xpub-test": abbruch})
        self.assertEqual(ergebnis["liste"][0]["stufe"], STUFE_NICHT_GEPRUEFT)
        alt = {"eintraege": abbruch["eintraege"], "meta": {
            "incomplete": False, "planned_addresses": [], "scanned_addresses": [],
        }}
        ergebnis = self._lauf(cache, verlauf={"xpub-test": alt})
        self.assertEqual(ergebnis["liste"][0]["stufe"], STUFE_NICHT_GEPRUEFT)

    def test_abbruch_faerbt_nur_die_schon_abgefragte_adresse(self):
        cache = {"xpub-test": [
            {"address": P2WPKH, "value": 100, "txid": "aa", "vout": 0},
            {"address": P2PKH, "value": 200, "txid": "bb", "vout": 0},
        ]}
        verlauf = self._verlauf(P2WPKH, geplant=[P2WPKH, P2PKH])
        verlauf["meta"]["incomplete"] = True
        verlauf["meta"]["scanned_addresses"] = [P2WPKH]
        ergebnis = self._lauf(cache, verlauf={"xpub-test": verlauf})
        stufen = {zeile["address"]: zeile["stufe"] for zeile in ergebnis["liste"]}
        self.assertEqual(stufen[P2WPKH], STUFE_BEIM_AUSGEBEN)
        self.assertEqual(stufen[P2PKH], STUFE_NICHT_GEPRUEFT)
        self.assertEqual(gelbe_adressen(cache["xpub-test"], verlauf), [P2PKH])


class TestKlaerenSchreibtNurDieAdresse(unittest.TestCase):

    def test_fertiger_verlauf_behaelt_die_anderen_adressen(self):
        from core.quanten_exposition import schreibe_geklaerte_adresse
        from core.xpub_cache import (
            load_xpub_verlauf_cache,
            load_xpub_verlauf_scan_meta,
            save_xpub_verlauf_cache,
        )

        with tempfile.TemporaryDirectory() as tmp:
            wurzel = Path(tmp)
            save_xpub_verlauf_cache(
                "xpub-test",
                [{"address": P2WPKH, "txid": "aa", "vout": 0, "spent": False}],
                wurzel,
                planned_addresses=[P2WPKH],
                scanned_addresses=[],
                incomplete=False,
            )
            schreibe_geklaerte_adresse(
                "xpub-test",
                P2PKH,
                [{"txid": "bb", "vout": 0, "spent": True}],
                wurzel,
            )
            meta = load_xpub_verlauf_scan_meta("xpub-test", wurzel)
            eintraege = load_xpub_verlauf_cache("xpub-test", wurzel) or []
            self.assertFalse(meta["incomplete"])
            self.assertEqual(set(meta["planned_addresses"]), {P2WPKH, P2PKH})
            self.assertEqual(
                {(e["address"], e["txid"]) for e in eintraege},
                {(P2WPKH, "aa"), (P2PKH, "bb")},
            )

    def test_abriss_wird_weitergegeben(self):
        def abbruch():
            raise RuntimeError("abgebrochen")

        with self.assertRaises(RuntimeError):
            bestand(
                eintraege=[_Eintrag("X")],
                lade_bestand=lambda s: [],
                raise_if_cancelled=abbruch,
            )


class TestOberflaeche(unittest.TestCase):

    def test_karte_und_katalog(self):
        wurzel = Path(__file__).resolve().parent.parent
        html = (wurzel / "web" / "index.html").read_text(encoding="utf-8")
        for stelle in (
            'data-i18n="tools.quantumHeading"',
            'id="tools-quanten"',
            'id="tools-quanten-klaeren"',
            'id="tools-quanten-adresse"',
            'id="tools-quanten-einzel"',
            'id="tools-quanten-wallet"',
            'id="tools-quanten-stufen"',
            'tools-quanten-liste',
        ):
            self.assertIn(stelle, html)
        for sprache in ("de", "en"):
            katalog = (wurzel / "web" / "locales" / f"{sprache}.json").read_text(
                encoding="utf-8"
            )
            for schluessel in (
                "tools.quantumHeading",
                "tools.quantumGrenze",
                "tools.quantumSummary",
                "tools.quantumItem",
                "tools.quantumPublished",
                "tools.quantumUnchecked",
                "tools.quantumHistoryGap",
                "tools.quantumClarify",
                "tools.quantumClarifyTitle",
            ):
                self.assertIn(schluessel, katalog)
        # Die Karte steht zwischen Adress-Werkzeug und Cache-Suche.
        self.assertLess(
            html.index('id="tools-meine"'), html.index('id="tools-quanten"')
        )
        self.assertLess(
            html.index('id="tools-quanten"'), html.index('id="tools-cache"')
        )
        # Fuenf Werkzeuge im Kopftext, nicht mehr vier.
        self.assertIn("Fünf getrennte Werkzeuge", html)
        js = (wurzel / "web" / "views" / "tools.js").read_text(encoding="utf-8")
        self.assertIn("starteQuantenKlaeren", js)
        self.assertIn('api("/tools/quanten-klaeren"', js)
        self.assertIn('quantenPhase === "klaeren" && job.result', js)


class TestQuantenApi(ApiTestBasis):
    """Dieselbe Strecke wie der Browser: echter Server, echter Token."""

    def test_einzeladresse(self):
        status, koerper = self.anfrage(
            "/api/tools/quanten-adresse",
            methode="POST",
            daten={"address": BIP84_RECEIVE_0},
        )
        self.assertEqual(status, 200)
        self.assertEqual(koerper["status"], "ok")
        self.assertEqual(koerper["typ"], "p2wpkh")
        self.assertEqual(koerper["stufe"], STUFE_BEIM_AUSGEBEN)

    def test_bestand_laeuft_als_job(self):
        status, koerper = self.anfrage(
            "/api/tools/quanten-bestand",
            methode="POST",
            daten={"wallet_id": "*"},
        )
        self.assertEqual(status, 202)
        self.assertIn("id", koerper)


if __name__ == "__main__":
    unittest.main()
