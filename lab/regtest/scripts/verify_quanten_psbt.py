#!/usr/bin/env python3
"""Prüft den PSBT-Knopf der Karte Quanten-Exposition gegen das Regtest-Labor.

Voraussetzung: Lab läuft (bitcoind, electrs) und ``lab-faucet`` ist gefüllt.
Jeder Fall baut sein eigenes Szenario aus echten Lab-Transaktionen (siehe
``quanten_lab.baue_szenario``): vier Wallet-Arten (segwit, nested, 2-aus-3-Multisig,
Taproot) plus ein Wallet mit 22 roten Adressen. Rot ist hier immer
„Adresse wiederverwendet nach einem Spend“, auch bei Nested SegWit und P2WSH.

| Fall | Modus | Erwartung |
|---|---|---|
| A | Adressweise | eine PSBT je roter Adresse (27), Gap-Warnung für das Wallet mit 22 PSBTs |
| B | Walletweise | eine PSBT je Wallet mit roten UTXOs (4), keine Gap-Warnung |

In beiden Fällen: Dateinamen ``<Wallet>_<n>.psbt`` fortlaufend, ZIP bei mehreren,
genau ein Output ohne Wechselgeld auf eine frische Empfangsadresse (/0/*) derselben
Wallet, nie Taproot, nie doppelt, RBF an, nLockTime = Höhe, Summe minus Gebühr.
Staub (30 004 sats) und das Taproot-Wallet werden gemeldet, die latenten UTXOs
(2 auf einer Adresse) nur erwähnt, nicht umgezogen. Electrum signiert unabhängig,
Core finalisiert und sendet. Danach sind alle umgezogenen UTXOs grün, rot bleiben
nur Staub und Taproot.

Aufruf: ``verify_quanten_psbt.py [--fall A|B] [--keep] [--ohne-electrum]``
"""
from __future__ import annotations

import argparse
import base64
import io
import sys
import zipfile

import quanten_lab as q
from infra_check import brauche, pinne_lab_env


def _soll_gruppen(sz: q.Szenario, modus: str) -> dict[tuple, set[str]]:
    """Erwartete PSBTs: Schlüssel (Wallet[, Adresse]) → Outpoints. Ohne Staub und Taproot."""
    gruppen: dict[tuple, set[str]] = {}
    for u in sz.utxos:
        if u.soll != "rot" or u.staub:
            continue
        schluessel = (u.wallet, u.adresse) if modus == "adresse" else (u.wallet,)
        gruppen.setdefault(schluessel, set()).add(u.key)
    return gruppen


def fall(modus: str, optionen) -> int:
    from core import psbt_umzug

    name = "A Adressweise" if modus == "adresse" else "B Walletweise"
    print(f"\n=== Fall {name} ===", flush=True)
    welt = q.Welt()
    ss = None
    try:
        print("Szenario aus echten Lab-Transaktionen…", flush=True)
        sz = q.baue_szenario(welt)
        ss = q.SatSage(sz, behalten=optionen.keep)
        vorher = ss.abgleichen()
        rc = q.pruefe_stufen(vorher, sz)
        if rc:
            return rc
        rot0 = sum(1 for u in sz.utxos if u.soll in ("rot", "taproot"))
        print(f"  OK  Ausgangslage: {rot0} rote, 2 latente, 3 grüne UTXOs wie gebaut", flush=True)

        status, erg = ss.api("/tools/quanten-psbt", "POST",
                             {"modus": modus, "wallet_id": "*", "fee": "1"})
        if status != 200 or erg.get("status") != "ok":
            return q.fehler(f"PSBT-API: HTTP {status} {str(erg)[:300]}")
        soll = _soll_gruppen(sz, modus)
        psbts = erg["psbts"]
        if len(psbts) != len(soll):
            return q.fehler(f"{len(psbts)} PSBTs, erwartet {len(soll)}")
        print(f"  OK  {len(psbts)} PSBTs ({modus}weise)", flush=True)

        if not erg.get("mempool_geprueft") or not erg.get("adresse_geprueft"):
            return q.fehler("Mempool/Verlauf der Zieladressen wurden nicht geprüft")
        if erg["sat_vb"] != 1 or not erg["rbf"]:
            return q.fehler(f"Rate/RBF: {erg['sat_vb']} / {erg['rbf']}")

        # --- Dateinamen, ZIP --------------------------------------------
        je_wallet: dict[str, list[dict]] = {}
        for p in psbts:
            je_wallet.setdefault(p["wallet"], []).append(p)
        for wname, liste in je_wallet.items():
            namen = sorted(p["datei"] for p in liste)
            erwartet = sorted(psbt_umzug.dateiname(wname, i) for i in range(1, len(liste) + 1))
            if namen != erwartet:
                return q.fehler(f"Dateinamen {wname}: {namen[:3]}…, erwartet {erwartet[:3]}…")
        if len(psbts) > 1:
            roh = base64.b64decode(erg["zip_base64"])
            with zipfile.ZipFile(io.BytesIO(roh)) as z:
                if sorted(z.namelist()) != sorted(p["datei"] for p in psbts):
                    return q.fehler("ZIP-Inhalt passt nicht zu den PSBT-Dateien")
                for p in psbts:
                    if z.read(p["datei"]) != base64.b64decode(p["psbt_base64"]):
                        return q.fehler(f"ZIP-Datei {p['datei']} weicht von der PSBT ab")
        print("  OK  Dateinamen fortlaufend je Wallet, ZIP stimmt", flush=True)

        # --- gemeldet: Staub, Taproot, latent, Gap -----------------------
        staub = erg["staub"]
        if [(s["wallet"], s["wert_sats"]) for s in staub] != [("Lab PSBT Segwit", 30_004)]:
            return q.fehler(f"Staub: {staub}")
        tr = [s for s in erg["uebersprungen"] if s["grund"] == "taproot"]
        if [(s["wallet"], s["anzahl"], s["sats"]) for s in tr] != [("Lab PSBT Taproot", 1, 200_011)]:
            return q.fehler(f"Taproot-Wallet nicht gemeldet: {erg['uebersprungen']}")
        if len(erg["uebersprungen"]) != 1:
            return q.fehler(f"Unerwartet übersprungen: {erg['uebersprungen']}")
        if (erg["latent_anzahl"], erg["latent_sats"]) != (2, 200_019):
            return q.fehler(f"Latente: {erg['latent_anzahl']} / {erg['latent_sats']}")
        gap = [w["wallet"] for w in erg["warnungen"] if w["grund"] == "gap"]
        if modus == "adresse" and gap != ["Lab PSBT Viele"]:
            return q.fehler(f"Gap-Warnung erwartet für Viele, bekam {erg['warnungen']}")
        if modus == "wallet" and erg["warnungen"]:
            return q.fehler(f"Walletweise darf nicht warnen: {erg['warnungen']}")
        print(f"  OK  gemeldet: 1 Staub, Taproot-Wallet übersprungen, 2 latente nicht umgezogen"
              f"{', Gap-Warnung (22 PSBTs)' if gap else ', keine Gap-Warnung'}", flush=True)

        # --- jede PSBT nachrechnen (Core) --------------------------------
        hoehe = int(welt.core.call("getblockcount"))
        genutzt = {u.adresse for u in sz.utxos}
        ziele: set[str] = set()
        wert_je_utxo = {u.key: u.sats for u in sz.utxos}
        quell_adressen = {u.key: u.adresse for u in sz.utxos}
        eingaenge_gesamt = 0
        for p in psbts:
            d = welt.core.call("decodepsbt", p["psbt_base64"])
            tx = d["tx"]
            ops = {f"{i['txid']}:{i['vout']}" for i in tx["vin"]}
            w = sz.wallets[p["wallet"]]
            passend = [k for k, v in soll.items() if k[0] == p["wallet"] and v == ops]
            if len(passend) != 1:
                return q.fehler(f"{p['datei']}: Eingänge entsprechen keiner erwarteten Gruppe")
            if any(i["sequence"] != 0xFFFFFFFD for i in tx["vin"]):
                return q.fehler(f"{p['datei']}: RBF (0xfffffffd) fehlt")
            if tx["locktime"] != hoehe:
                return q.fehler(f"{p['datei']}: nLockTime {tx['locktime']}, Höhe {hoehe}")
            if len(tx["vout"]) != 1:
                return q.fehler(f"{p['datei']}: {len(tx['vout'])} Outputs, erwartet genau 1")
            summe_in = sum(wert_je_utxo[k] for k in ops)
            out_sats = round(tx["vout"][0]["value"] * 100_000_000)
            if out_sats != p["output_sats"] or summe_in - out_sats != p["fee_sats"]:
                return q.fehler(f"{p['datei']}: Betrag {summe_in} - {p['fee_sats']} != {out_sats}")
            if p["fee_sats"] < p["vsize"] or p["fee_sats"] > p["vsize"] * 1.2 + 2:
                return q.fehler(f"{p['datei']}: Gebühr {p['fee_sats']} bei {p['vsize']} vB")
            ziel = tx["vout"][0]["scriptPubKey"]["address"]
            if ziel in ziele:
                return q.fehler(f"Zieladresse doppelt vergeben: {p['datei']}")
            ziele.add(ziel)
            if ziel not in w.adressen:
                return q.fehler(f"{p['datei']}: Ziel ist keine /0/*-Adresse des Wallets")
            if ziel in genutzt or ziel in {quell_adressen[k] for k in ops}:
                return q.fehler(f"{p['datei']}: Ziel nicht frisch")
            if "bcrt1p" in ziel:
                return q.fehler(f"{p['datei']}: Taproot-Ziel")
            erwartete_art = {"segwit": "bcrt1q", "multi": "bcrt1q", "nested": "2"}[w.art]
            if not ziel.startswith(erwartete_art):
                return q.fehler(f"{p['datei']}: Zieltyp {ziel[:6]} bei {w.art}")
            if p["quelle"] and modus == "adresse":
                a = quell_adressen[next(iter(ops))]
                if p["quelle"] != a[:12] + "…" + a[-8:]:
                    return q.fehler(f"{p['datei']}: Kopfzeilen-Adresse stimmt nicht")
            eingaenge_gesamt += len(ops)
        print(f"  OK  {len(psbts)} PSBTs: 1 Output, kein Wechselgeld, RBF, nLockTime={hoehe}, "
              "Summe − Gebühr, Ziel frisch, nie Taproot, keines doppelt", flush=True)

        # Zweiter Lauf vor dem Senden: reservierte Ziele werden nicht noch einmal vergeben.
        if modus == "adresse":
            status, zweit = ss.api("/tools/quanten-psbt", "POST",
                                   {"modus": modus, "wallet_id": "*", "fee": "1"})
            if status != 200 or len(zweit["psbts"]) != len(psbts):
                return q.fehler("Zweiter Lauf lieferte keine vergleichbaren PSBTs")
            ziele2 = {
                welt.core.call("decodepsbt", p["psbt_base64"])["tx"]["vout"][0]["scriptPubKey"]["address"]
                for p in zweit["psbts"]
            }
            if ziele2 & ziele:
                return q.fehler("Reservierte Zieladresse wurde im zweiten Lauf noch einmal vergeben")
            nummern = {(p["wallet"], p["nummer"]) for p in psbts + zweit["psbts"]}
            if len(nummern) != len(psbts) * 2:
                return q.fehler("Dateinummern laufen nicht fortlaufend über die Läufe")
            print("  OK  zweiter Lauf: andere Ziele, Nummern laufen weiter", flush=True)

        # --- signieren (Electrum), finalisieren und senden (Core) ---------
        electrum = q.electrum_da() and not optionen.ohne_electrum
        if not electrum:
            print("  HINWEIS Electrum fehlt oder abgeschaltet: signiert nur das Core-Spender-Wallet.", flush=True)
        gebuehren = 0
        for p in psbts:
            w = sz.wallets[p["wallet"]]
            if electrum:
                signiert = q.electrum_signiere(p["psbt_base64"], w)
            else:
                signiert = welt.core.call("walletprocesspsbt", p["psbt_base64"], True, "ALL", True,
                                          wallet=welt.spender)["psbt"]
            fin = welt.core.call("finalizepsbt", signiert)
            if not fin.get("complete"):
                return q.fehler(f"{p['datei']}: nicht vollständig signiert")
            ok = welt.core.call("testmempoolaccept", [fin["hex"]])[0]
            if not ok.get("allowed"):
                return q.fehler(f"{p['datei']}: Mempool lehnt ab: {ok.get('reject-reason')}")
            welt.core.call("sendrawtransaction", fin["hex"])
            gebuehren += p["fee_sats"]
        welt.mine()
        print(f"  OK  {len(psbts)} Transaktionen {'mit Electrum' if electrum else 'mit Core'} "
              "signiert, gesendet, bestätigt", flush=True)

        # --- danach: alles grün außer Staub und Taproot ------------------
        nachher = ss.abgleichen()
        alle = q._alle_utxos(nachher)
        rot = {f"{u['txid']}:{u['vout']}" for u in alle if q.AMPEL[u["stufe"]] == "rot"}
        erwartet_rot = {u.key for u in sz.utxos if u.staub or u.soll == "taproot"}
        if rot != erwartet_rot:
            return q.fehler(f"Nach dem Umzug rot: {len(rot)}, erwartet nur Staub+Taproot ({len(erwartet_rot)})")
        latent = [u for u in alle if q.AMPEL[u["stufe"]] == "latent"]
        if len(latent) != 2:
            return q.fehler(f"Latente nach dem Umzug: {len(latent)}")
        neue = [u for u in alle if u["address"] in ziele]
        if len(neue) != len(psbts) or any(u["stufe"] != "beim_ausgeben" for u in neue):
            return q.fehler(f"Neue UTXOs: {len(neue)}, nicht alle grün")
        if sorted(u["value_sats"] for u in neue) != sorted(p["output_sats"] for p in psbts):
            return q.fehler("Beträge der neuen UTXOs stimmen nicht mit den PSBT-Outputs")
        sum0 = sum(u["value_sats"] for u in q._alle_utxos(vorher))
        sum1 = sum(u["value_sats"] for u in alle)
        if sum0 - gebuehren != sum1:
            return q.fehler(f"Summe {sum0} − Gebühren {gebuehren} != {sum1}")
        if any(g["anzahl"] != 1 for g in nachher["gruppen"] if g["address"] in ziele):
            return q.fehler("Zieladresse mit mehr als einem UTXO")
        print(f"  OK  danach: {len(neue)} neue UTXOs grün, rot nur Staub + Taproot, "
              f"2 latente unverändert, Summe {sum0} − {gebuehren} Gebühr = {sum1} sats", flush=True)

        # Ein zweiter Knopfdruck findet nichts mehr zum Umziehen (Staub und Taproot bleiben).
        status, nochmal = ss.api("/tools/quanten-psbt", "POST", {"modus": modus, "wallet_id": "*", "fee": "1"})
        if status != 200 or nochmal["psbts"]:
            return q.fehler(f"Nach dem Umzug noch PSBTs: {len(nochmal.get('psbts', []))}")
        print("  OK  zweiter Knopfdruck baut nichts mehr", flush=True)
        print(f"=== Fall {name}: grün ===", flush=True)
        return 0
    except Exception as exc:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        return q.fehler(f"Fall {name}: {type(exc).__name__}: {str(exc)[:300]}")
    finally:
        if ss is not None:
            ss.schliessen()
        welt.schliessen()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fall", choices=("A", "B"), help="nur einen Fall")
    parser.add_argument("--keep", action="store_true", help="Cache-Verzeichnis behalten")
    parser.add_argument("--ohne-electrum", action="store_true", help="nur Core signiert (kein unabhängiger Signierer)")
    optionen = parser.parse_args()
    if not q.ENV_PATH.is_file():
        return q.fehler(f"Lab-Env fehlt: {q.ENV_PATH}. Erst generate_scenarios.py.")
    fehlt = brauche("bitcoind", "electrs")
    if fehlt is not None:
        return fehlt
    pinne_lab_env(q.ENV_PATH)
    rc = 0
    if optionen.fall in (None, "A"):
        rc |= fall("adresse", optionen)
    if optionen.fall in (None, "B"):
        rc |= fall("wallet", optionen)
    if rc == 0:
        fall_text = {"A": "Fall A (adressweise)", "B": "Fall B (walletweise)"}
        gelaufen = [fall_text[optionen.fall]] if optionen.fall else list(fall_text.values())
        print(f"\nOK Quanten-PSBT: {' und '.join(gelaufen)} grün.", flush=True)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
