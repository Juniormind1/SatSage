#!/usr/bin/env python3
"""Legt eine Lab-Env mit Quanten-Wallets an und füllt deren UTXO-Cache.

Nur für den GUI-Durchklick von Hand: schreibt ``.data/.quanten.env`` und
``.data/quanten_cache/``, damit die Karte etwas zu zeigen hat. Nicht Teil der
CI-Prüfung (das ist ``verify_quanten_exposition.py``).
"""
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
HERE = SCRIPTS.parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(SCRIPTS))

import verify_quanten_exposition as v  # noqa: E402
from infra_check import pinne_lab_env  # noqa: E402

ZIEL_ENV = HERE / ".data" / ".quanten.env"
CACHE = HERE / ".data" / "quanten_cache"


def main() -> int:
    rpc = v._rpc()
    stand = v._szenario_anlegen(rpc)
    # Die Szenario-Wallets zusätzlich mitnehmen, damit die Oberfläche auch
    # SegWit-Bestand aus den Lab-Szenarien zeigt.
    zeilen = [
        z for z in v.ENV_PATH.read_text(encoding="utf-8").splitlines()
        if not z.strip().startswith("WALLET_")
    ]
    index = 0
    for name, daten in stand.items():
        zeilen += [
            f"WALLET_{index}_NAME={daten['anzeige']}",
            f"WALLET_{index}_XPUB={daten['tpub']}",
            f"WALLET_{index}_SCRIPT={v.SCRIPT_TYPEN[daten['adresstyp']]}",
            f"WALLET_{index}_MAX_ADDRESSES=20",
        ]
        index += 1
    for i, (xpub, skript) in enumerate(_szenario_wallets(rpc)):
        zeilen += [
            f"WALLET_{index}_NAME=Lab Szenario {i}",
            f"WALLET_{index}_XPUB={xpub}",
            f"WALLET_{index}_SCRIPT={skript}",
            f"WALLET_{index}_MAX_ADDRESSES=400",
        ]
        index += 1
    ZIEL_ENV.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    for name in ("utxo_cache", "immutable_cache", "sanctioned_cache"):
        (CACHE / name).mkdir(parents=True, exist_ok=True)

    pinne_lab_env(ZIEL_ENV)
    import server as satsage_server

    state = satsage_server.AppState(
        ZIEL_ENV, CACHE / "utxo_cache", CACHE / "immutable_cache",
        sanctions_dir=CACHE / "sanctioned_cache",
    )
    if not state.warte_auf_context(180):
        print("FAIL Wallet-Kontext nicht bereit.")
        return 1
    alle = dict(stand)
    for i, eintrag in enumerate(state.analyse_entries):
        alle[f"extra-{i}"] = {
            "tpub": eintrag.analyse_schluessel,
            "adresstyp": "bech32",
            "anzeige": eintrag.display_name,
            "sats": 0,
        }
    v._scan_cache(state, alle)
    print(f"Env: {ZIEL_ENV}\nCache: {CACHE}")
    return 0


def _szenario_wallets(rpc):
    """(tpub, script) der vier Szenario-Wallets aus der Lab-Env."""
    treffer = []
    for zeile in v.ENV_PATH.read_text(encoding="utf-8").splitlines():
        if zeile.startswith("WALLET_") and zeile.split("=", 1)[0].endswith("_XPUB"):
            index = zeile.split("_", 2)[1]
            skript = "segwit"
            for z in v.ENV_PATH.read_text(encoding="utf-8").splitlines():
                if z.startswith(f"WALLET_{index}_SCRIPT="):
                    skript = z.split("=", 1)[1].strip()
            treffer.append((zeile.split("=", 1)[1].strip(), skript))
    return treffer


if __name__ == "__main__":
    raise SystemExit(main())
