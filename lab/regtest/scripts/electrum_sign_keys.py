#!/usr/bin/env python3
"""Unabhängiger Signierer: Electrum signiert eine PSBT mit Wegwerf-Schlüsseln. REGTEST ONLY.

Läuft im Electrum-venv (``SATSAGE_ELECTRUM_DIR``, Standard
``/workspace/_regtest_lab/tools``), nicht im SatSage-venv. Liest JSON von stdin::

    {"psbt": "<base64>", "keys": [{"xprv": "tprv…", "prefix": "m/48h/1h/0h/2h",
                                    "root_fp": "aabbccdd"}]}

und schreibt die teilsignierte PSBT (base64, nicht finalisiert) nach stdout, die
Zahl neuer Signaturen nach stderr. Finalisiert wird unabhängig mit
``bitcoind finalizepsbt``. Schlüssel gehen nie über die Kommandozeile, nie in ein
Log und nie auf die Platte.
"""
import base64
import io
import json
import os
import sys

T = os.environ.get("SATSAGE_ELECTRUM_DIR", "/workspace/_regtest_lab/tools")
sys.path.insert(0, f"{T}/Electrum-4.8.2")
sys.path.insert(0, f"{T}/Electrum-4.8.2/packages")

from electrum import constants, keystore, util  # noqa: E402
from electrum.bip32 import BIP32Node  # noqa: E402

constants.BitcoinRegtest.set_as_network()
from electrum.transaction import PartialTransaction, tx_from_any  # noqa: E402

loop, stop_loop, th = util.create_and_start_event_loop()
try:
    auftrag = json.load(sys.stdin)
    tx = tx_from_any(auftrag["psbt"])
    assert isinstance(tx, PartialTransaction)
    # Electrum 4.8 liest aus der PSBT die Schlüssel, aber nicht den Skript-Typ.
    # Der Aufrufer nennt ihn; der Deskriptor entsteht aus den Pubkeys der PSBT.
    from electrum.descriptor import parse_descriptor

    huelle = {
        "segwit": "wpkh({0})", "nested": "sh(wpkh({0}))",
        "multi": "wsh(sortedmulti(%d,{0}))" % int(auftrag.get("schwelle", 2)),
    }[auftrag["art"]]
    for txin in tx.inputs():
        pubs = sorted(txin.bip32_paths.keys())
        txin.script_descriptor = parse_descriptor(
            huelle.format(",".join(p.hex() for p in pubs)),
        )
    vorher = sum(len(i.sigs_ecdsa) for i in tx.inputs())
    for k in auftrag["keys"]:
        # Direkt aus dem Konto-Schlüssel, ohne ``add_key_origin``: Das prüft, dass
        # die Tiefe des Schlüssels zum Vorspann passt. SatSage schreibt bei einem
        # Single-Sig-xpub den Ursprung aber relativ zum Konto selbst.
        knoten = BIP32Node.from_xkey(k["xprv"])
        ks = keystore.BIP32_KeyStore({
            "xprv": k["xprv"], "xpub": knoten.to_xpub(),
            "derivation": k["prefix"].replace("h", "'"),
            "root_fingerprint": k["root_fp"],
        })
        ks.sign_transaction(tx, None)
    if os.environ.get("SATSAGE_SIGN_DEBUG"):
        i0 = tx.inputs()[0]
        print(f"DEBUG inputs={len(tx.inputs())} pubkeys={len(i0.pubkeys)} paths={len(i0.bip32_paths)} "
              f"komplett={i0.is_complete()} utxo={i0.utxo is not None} "
              f"wert={i0.value_sats()} pfade={[ (v[0].hex(), v[1]) for v in i0.bip32_paths.values()][:2]}",
              file=sys.stderr)
    nachher = sum(len(i.sigs_ecdsa) for i in tx.inputs())
    print(f"Signaturen neu: {nachher - vorher}", file=sys.stderr)
    puffer = io.BytesIO()
    tx._serialize_psbt(puffer)
    print(base64.b64encode(puffer.getvalue()).decode())
finally:
    loop.call_soon_threadsafe(stop_loop.set_result, 1)
    th.join(timeout=5)
