"""Absender-Kette, Nachbarblock-Fenster und Automatch-Auswahl."""
from __future__ import annotations

import tempfile
import unittest
import unittest.mock

from core.boerse.eingang import (
    EingangInfo,
    blockzeit_abruf,
    cluster_txids,
    im_blockfenster,
)
from core.boerse.modell import Art, Buchung
from core.boerse.zuordnung import KettenEmpfang, ist_sicher, schlage_vor
from tests.fixtures import txid

T0 = 1_700_000_000
H = 800_000
A = txid("a1")
B = txid("b2")
C = txid("c3")
D = txid("d4")
E = txid("e5")
FREMD = txid("f6")
ANDERS = txid("99")


def _aus(ref: str, sats: int, zeit: int = T0) -> Buchung:
    return Buchung(
        konto="kraken",
        ref=ref,
        gruppe=None,
        zeit_ts=zeit,
        zeit_zone_belegt=True,
        art=Art.BTC_AUSGANG,
        sats=-abs(sats),
        gebuehr_sats=0,
        fiat=None,
        fiat_gebuehr=None,
        waehrung=None,
        kurs=None,
        txid=None,
        adresse=None,
        lightning=False,
        roh_typ="withdrawal",
        roh_subtyp=None,
        datei="x",
        zeile=2,
    )


def _empf(tx: str, sats: int) -> KettenEmpfang:
    return KettenEmpfang(txid=tx, vout=0, sats=sats, zeit_ts=T0 + 180, hoehe=H)


def _zeiten(hoehe: int):
    return {H - 1: T0 - 40, H: T0 + 180, H + 1: T0 + 500}.get(hoehe)


def _tx(tid: str):
    kette = {
        A: EingangInfo(frozenset([(FREMD, 0)]), frozenset()),
        B: EingangInfo(frozenset([(A, 1)]), frozenset()),
        C: EingangInfo(frozenset([(ANDERS, 0)]), frozenset()),
        D: EingangInfo(frozenset([(B, 2)]), frozenset()),
        E: EingangInfo(frozenset([(ANDERS, 1)]), frozenset()),
    }
    return kette.get(tid)


class BlockfensterTest(unittest.TestCase):
    def test_zwischen_nachbarbloecken(self):
        self.assertTrue(im_blockfenster(T0, T0 + 180, T0 - 40, T0 + 500))

    def test_ausserhalb(self):
        self.assertFalse(im_blockfenster(T0 - 10_000, T0 + 180, T0 - 40, T0 + 500))

    def test_ohne_nachbarn_unbekannt(self):
        self.assertIsNone(im_blockfenster(T0, T0 + 180, None, None))


class KetteTest(unittest.TestCase):
    def test_wechselgeld_verbindet_zwei(self):
        infos = {
            A: EingangInfo(frozenset([(FREMD, 0)]), frozenset()),
            B: EingangInfo(frozenset([(A, 1)]), frozenset()),
        }
        self.assertEqual(cluster_txids(infos), {A, B})

    def test_gleiche_inputadresse(self):
        infos = {
            A: EingangInfo(frozenset([(FREMD, 0)]), frozenset(["addr"])),
            C: EingangInfo(frozenset([(ANDERS, 0)]), frozenset(["addr"])),
        }
        self.assertEqual(cluster_txids(infos), {A, C})


class ZuordnungMitEingangTest(unittest.TestCase):
    def test_fremder_einzeltreffer_wird_quarantaene(self):
        lauf = schlage_vor(
            [_aus("1", 1000), _aus("2", 2000), _aus("3", 3000)],
            [_empf(A, 1000), _empf(B, 2000), _empf(C, 3000)],
            blockzeit_fn=_zeiten,
            tx_fn=_tx,
        )
        nach_ref = {z.auszahlung_ref: z for z in lauf.zuordnungen}
        self.assertEqual(set(nach_ref), {"1", "2"})
        self.assertTrue(nach_ref["1"].blockfenster)
        self.assertEqual(nach_ref["1"].eingang, "kette")
        self.assertTrue(ist_sicher(nach_ref["1"], _aus("1", 1000)))
        self.assertFalse(ist_sicher(nach_ref["1"], _aus("1", 999)))
        gruende = [q.get("grund") for q in lauf.quarantaene]
        self.assertIn("anderer Absender", gruende)
        self.assertEqual(
            [q.get("ref") for q in lauf.quarantaene if q.get("grund") == "anderer Absender"],
            ["3"],
        )

    def test_mehrere_kandidaten_nur_der_in_der_kette(self):
        lauf = schlage_vor(
            [_aus("1", 1000), _aus("2", 2000), _aus("4", 4000)],
            [_empf(A, 1000), _empf(B, 2000), _empf(D, 4000), _empf(E, 4000)],
            blockzeit_fn=_zeiten,
            tx_fn=_tx,
        )
        vier = [z for z in lauf.zuordnungen if z.auszahlung_ref == "4"]
        self.assertEqual(len(vier), 1)
        self.assertEqual(vier[0].txid, D)
        self.assertEqual(vier[0].eingang, "kette")
        self.assertTrue(vier[0].blockfenster)
        self.assertTrue(ist_sicher(vier[0], _aus("4", 4000)))

    def test_ohne_nachbarzeit_kein_automatch(self):
        lauf = schlage_vor(
            [_aus("1", 1000, zeit=T0 - 10_000)],
            [_empf(A, 1000)],
            blockzeit_fn=_zeiten,
            tx_fn=_tx,
        )
        self.assertEqual(len(lauf.zuordnungen), 1)
        self.assertFalse(lauf.zuordnungen[0].blockfenster)
        self.assertFalse(ist_sicher(lauf.zuordnungen[0], _aus("1", 1000, zeit=T0 - 10_000)))


class LibbitcoinBlockzeitTest(unittest.TestCase):
    def test_pfad_nur_header_zur_hoehe(self):
        from core.libbitcoin_native import _PFAD

        self.assertIsNotNone(_PFAD.fullmatch("block/height/800000/header"))
        self.assertIsNone(_PFAD.fullmatch("block/height/800000"))
        self.assertIsNone(_PFAD.fullmatch("block/hash/ab/header"))

    def test_sitzung_liest_timestamp(self):
        from core.libbitcoin_native import NativeSitzung

        sitzung = NativeSitzung("127.0.0.1", 8180, 1.0, None)
        sitzung.grund = ""

        def holen(pfad, datenformat="json"):
            self.assertEqual(pfad, "block/height/800000/header")
            self.assertEqual(datenformat, "json")
            return {"height": 800000, "timestamp": 1_700_000_100}

        sitzung._holen = holen
        self.assertEqual(sitzung.blockzeit(800000), 1_700_000_100)

    def test_libbitcoin_vor_electrs(self):
        class Client:
            def __init__(self):
                self.hoehen = []

            def request(self, method, params):
                self.hoehen.append(params[0])
                raise AssertionError("Electrs sollte nicht gefragt werden")

        client = Client()
        with tempfile.TemporaryDirectory() as tmp:
            with unittest.mock.patch(
                "core.libbitcoin_native.versuche_blockzeit",
                return_value=1_700_000_100,
            ):
                abruf = blockzeit_abruf(tmp, client)
                self.assertEqual(abruf(H), 1_700_000_100)
                self.assertEqual(abruf(H), 1_700_000_100)
        self.assertEqual(client.hoehen, [])


class ElectrsBlockzeitTest(unittest.TestCase):
    def test_fehlender_header_fragt_electrs_einmal(self):
        class Client:
            def __init__(self):
                self.hoehen = []

            def request(self, method, params):
                self.hoehen.append(params[0])
                raw = bytearray(80)
                raw[68:72] = int(50_000 + params[0]).to_bytes(4, "little")
                return raw.hex()

        client = Client()
        with tempfile.TemporaryDirectory() as tmp:
            abruf = blockzeit_abruf(tmp, client)
            self.assertEqual(abruf(H), 50_000 + H)
            self.assertEqual(abruf(H), 50_000 + H)
            self.assertEqual(client.hoehen, [H])
            nochmal = blockzeit_abruf(tmp, None)
            self.assertEqual(nochmal(H), 50_000 + H)


if __name__ == "__main__":
    unittest.main()
