"""Staub-Angriff: Form der Empfangstransaktion, Kampagne, Verknüpfung."""
from __future__ import annotations

import unittest

from core.staub_angriff import (
    KAMPAGNE_547,
    SIGNATUR_547,
    empfang_spur,
    markiere_staub,
)

MEMO = next(iter(SIGNATUR_547))


def _tx(werte: list[int], *, adressen=None, eingang=("aa", 0), coinjoin=False) -> dict:
    adressen = adressen or [f"fremd{i}" for i in range(len(werte))]
    return {
        "vin": [{"txid": eingang[0], "vout": eingang[1]}],
        "vout": [
            {"value": wert, "scriptPubKey": {"address": adresse}}
            for wert, adresse in zip(werte, adressen)
        ],
        "coinjoin": coinjoin,
    }


def _wert(vout: dict) -> int:
    return int(vout["value"])


def _adressen(vout: dict) -> list[str]:
    return [vout["scriptPubKey"]["address"]]


class TestSpur(unittest.TestCase):
    def test_zwanzig_gleiche_und_signatur(self):
        werte = [547] * 20
        adressen = [MEMO] + [f"a{i}" for i in range(19)]
        spur = empfang_spur(
            _tx(werte, adressen=adressen),
            547,
            wert_von=_wert,
            adressen_von=_adressen,
            coinjoin=False,
        )
        self.assertEqual(spur["gleiche"], 20)
        self.assertEqual(spur["signatur"], KAMPAGNE_547)
        self.assertEqual(spur["eingaenge"], [["aa", 0]])

    def test_signatur_ohne_zwang(self):
        spur = empfang_spur(
            _tx([547, 1000], adressen=[MEMO, "sonst"]),
            547,
            wert_von=_wert,
            adressen_von=_adressen,
            coinjoin=False,
        )
        self.assertEqual(spur["gleiche"], 1)
        self.assertEqual(spur["signatur"], KAMPAGNE_547)


class TestMarkierung(unittest.TestCase):
    def _empfang(self, **extra) -> dict:
        basis = {
            "txid": "staub",
            "vout": 0,
            "address": "bc1qmein",
            "value": 547,
            "staub_gleiche": 20,
            "staub_signatur": KAMPAGNE_547,
            "staub_coinjoin": False,
            "staub_eingaenge": [["fremd", 1]],
            "spent": False,
        }
        basis.update(extra)
        return basis

    def test_fremde_welle_wird_staub(self):
        zeilen = [self._empfang()]
        markiere_staub(zeilen)
        self.assertTrue(zeilen[0]["staub"])
        self.assertEqual(zeilen[0]["staub_kampagne"], KAMPAGNE_547)
        self.assertFalse(zeilen[0]["staub_verknuepft"])

    def test_zu_wenige_oder_eigener_eingang_oder_coinjoin(self):
        wenig = [self._empfang(staub_gleiche=19)]
        markiere_staub(wenig)
        self.assertFalse(wenig[0]["staub"])

        eigen = [self._empfang(
            txid="gross", vout=0, staub_eingaenge=[["gross", 0]],
        )]
        markiere_staub(eigen)
        self.assertFalse(eigen[0]["staub"])

        mix = [self._empfang(staub_coinjoin=True)]
        markiere_staub(mix)
        self.assertFalse(mix[0]["staub"])

    def test_signatur_allein_reicht_nicht(self):
        zeilen = [self._empfang(staub_gleiche=3)]
        markiere_staub(zeilen)
        self.assertFalse(zeilen[0]["staub"])
        self.assertEqual(zeilen[0]["staub_kampagne"], "")

    def test_verknuepft_nur_andere_adresse(self):
        staub = self._empfang(spent=True, spent_eingaenge=[["alt", 0], ["staub", 0]])
        andere = {
            "txid": "alt", "vout": 0, "address": "bc1qandere", "value": 5000,
        }
        gleiche = self._empfang(
            txid="rest", vout=1, address="bc1qmein", spent=True,
            spent_eingaenge=[["rest", 0]],
        )
        rest = {"txid": "rest", "vout": 0, "address": "bc1qmein", "value": 9000}
        markiere_staub([staub, andere, gleiche, rest])
        self.assertTrue(staub["staub_verknuepft"])
        self.assertFalse(gleiche["staub_verknuepft"])

    def test_alter_eintrag_ohne_spur_bleibt(self):
        alt = {"txid": "x", "vout": 0, "address": "a", "value": 1}
        markiere_staub([alt])
        self.assertNotIn("staub", alt)
