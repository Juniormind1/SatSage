#!/usr/bin/env python3
"""Prüft die Karte Quanten-Exposition gegen das Regtest-Labor.

Voraussetzung: Lab läuft (bitcoind, electrs) und ``generate_scenarios.py``
hat ``lab-faucet`` angelegt. Das Skript legt drei eigene Lab-Wallets an
(legacy, segwit, bech32m), finanziert sie aus dem Faucet und prüft daran
die Einordnung:

| Fall | Wallet | Erwartung |
|---|---|---|
| 1 | legacy (p2pkh) | Einzelfeld ``beim_ausgeben`` (nur Skript-Typ) |
| 2 | segwit (p2wpkh) | Einzelfeld ``beim_ausgeben`` (nur Skript-Typ) |
| 3 | bech32m (p2tr) | ``offen`` |
| 4 | Müll statt Adresse | ``ungueltig`` |
| 5 | Bestand | offen = genau das Taproot-UTXO; P2PKH und P2WPKH ``nicht_geprueft``, weil der Lauf keinen fertigen Verlauf hat |

Zweiter Teil (``quanten_lab.baue_szenario``, echte Spends, Electrs-Verlauf über
„Klären“): Wiederverwendung nach einem Spend ist **rot** auch bei Nested SegWit
(P2SH-P2WPKH) und 2-aus-3-Multisig (P2WSH), zwei UTXOs auf einer nie ausgegebenen
Adresse sind **latent**, ein einzelner UTXO bleibt grün, Taproot ist offen (rot).
Die Liste ist nach Adresse gruppiert: Kopfzeile = schlechteste Stufe, Summe, Anzahl.

Die Wallets heißen ``lab-quanten-pkh``, ``-wpkh``, ``-tr`` und stehen **nicht**
in ``WALLET_*`` der Lab-Env — geprüft wird gegen eine eigene Kopie.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import threading
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
HERE = SCRIPTS.parent
REPO = HERE.parents[1]
ENV_PATH = HERE / ".data" / ".regtest.env"

sys.path.insert(0, str(REPO))
sys.path.insert(0, str(SCRIPTS))

from infra_check import brauche, pinne_lab_env  # noqa: E402

FAUCET = "lab-faucet"
#: Beträge in sats, je Wallet ein UTXO. Reihenfolge = Tabelle im Docstring.
WALLETS = (
    ("lab-quanten-pkh", "legacy", "Lab Quanten pkh", 100_000),
    ("lab-quanten-wpkh", "bech32", "Lab Quanten wpkh", 300_000),
    ("lab-quanten-tr", "bech32m", "Lab Quanten tr", 200_000),
)
SCRIPT_TYPEN = {"legacy": "legacy", "bech32": "segwit", "bech32m": "taproot"}


def _rpc():
    from generate_scenarios import Rpc

    return Rpc(native=bool((__import__("os").environ.get("SATSAGE_LAB_NATIVE") or "").strip()))


def _wallet_vorhanden(rpc, name: str) -> bool:
    roh = rpc.json("listwallets")
    return name in roh


def _sicherstellen_wallet(rpc, name: str, adresstyp: str) -> str:
    """Wallet anlegen (falls nötig) und eine Empfangsadresse liefern."""
    if not _wallet_vorhanden(rpc, name):
        try:
            rpc.call("createwallet", name)
        except RuntimeError as exc:
            if "already exists" not in str(exc):
                raise
    return rpc.call("getnewaddress", "", adresstyp, wallet=name)


def _tpub(rpc, name: str, adresstyp: str) -> str:
    """Externer Deskriptor-Schlüssel (tpub) des passenden Adresstyps."""
    muster = {
        "legacy": re.compile(r"^pkh\("),
        "bech32": re.compile(r"^wpkh\("),
        "bech32m": re.compile(r"^tr\("),
    }[adresstyp]
    rows = rpc.json("listdescriptors", "false", wallet=name).get("descriptors", [])
    for row in rows:
        if row.get("internal"):
            continue
        desc = row.get("desc") or ""
        treffer = re.search(r"((?:tpub|vpub|upub)[A-Za-z0-9]+)", desc)
        if treffer and muster.search(desc):
            return treffer.group(1)
    raise RuntimeError(f"Kein Deskriptor für {name} ({adresstyp}) gefunden.")


def _bestand(rpc, wallet: str) -> list[dict]:
    """UTXOs einer Lab-Wallet, auch unbestätigt.

    Die Karte liest den Cache aus der Kette; ein UTXO im Mempool zählt dort
    ebenfalls. ``minconf 0`` hält Node-Sicht und Kartensicht deckungsgleich.
    """
    return rpc.json("listunspent", "0", wallet=wallet) or []


def _faucet_adresse(rpc) -> str:
    return rpc.call("getnewaddress", "", "bech32", wallet=FAUCET)


def _szenario_anlegen(rpc) -> dict[str, dict]:
    """Wallets anlegen, finanzieren, einen Block minen. Liefert Adressen je Name."""
    stand: dict[str, dict] = {}
    for name, adresstyp, anzeige, sats in WALLETS:
        adresse = _sicherstellen_wallet(rpc, name, adresstyp)
        stand[name] = {
            "adresse": adresse,
            "adresstyp": adresstyp,
            "anzeige": anzeige,
            "sats": sats,
            "tpub": _tpub(rpc, name, adresstyp),
        }
    # Ein Block zuerst: was aus einem früheren Lauf noch im Mempool liegt,
    # wäre sonst ein UTXO, den der Node (minconf) anders zählt als der Cache.
    rpc.call("generatetoaddress", "1", _faucet_adresse(rpc))
    offen = [n for n, d in stand.items() if not _bestand(rpc, n)]
    for name in offen:
        rpc.call(
            "sendtoaddress", stand[name]["adresse"],
            f"{stand[name]['sats'] / 100_000_000:.8f}", wallet=FAUCET,
        )
    if offen:
        rpc.call("generatetoaddress", "1", _faucet_adresse(rpc))
    else:
        print("  Wallets sind schon finanziert — kein zweiter Send.", flush=True)
    return stand


def _env_kopie(stand: dict[str, dict], ziel: Path) -> Path:
    """Lab-Env ohne Szenario-Wallets, mit den drei Quanten-Wallets."""
    zeilen = [
        z for z in ENV_PATH.read_text(encoding="utf-8").splitlines()
        if not z.strip().startswith("WALLET_")
    ]
    for index, (name, daten) in enumerate(stand.items()):
        zeilen += [
            f"WALLET_{index}_NAME={daten['anzeige']}",
            f"WALLET_{index}_XPUB={daten['tpub']}",
            f"WALLET_{index}_SCRIPT={SCRIPT_TYPEN[daten['adresstyp']]}",
            f"WALLET_{index}_MAX_ADDRESSES=20",
        ]
    ziel.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
    return ziel


def _api(port: int, token: str, pfad: str, *, methode: str = "GET", daten=None):
    import urllib.error
    import urllib.request

    koerper = json.dumps(daten).encode() if daten is not None else None
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{pfad}", data=koerper, method=methode,
    )
    req.add_header("Content-Type", "application/json")
    req.add_header("Host", f"127.0.0.1:{port}")
    req.add_header("X-Satsage-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=60) as antwort:
            return antwort.status, json.loads(antwort.read() or b"{}")
    except urllib.error.HTTPError as fehler:
        roh = fehler.read()
        try:
            return fehler.code, json.loads(roh or b"{}")
        except json.JSONDecodeError:
            return fehler.code, {"raw": roh.decode("utf-8", "replace")}


def _scan_cache(state, stand: dict[str, dict]) -> None:
    """Erst-Scan wie beim Verbinden einer Quelle — schreibt den UTXO-Cache."""
    import main
    from core import wallet_sync_engine
    from core.wallet_sync_engine import sammel_utxo_modus

    args = state.args_namespace()
    args.xpubs = [d["tpub"] for d in stand.values()]
    args.rescan = True
    werte = state.env().values()
    quelle, backend = main._setup_blockchain_client(args, werte)
    fetchers = main._build_blockchain_fetchers(
        quelle, backend, args, state.wallet_ctx,
        immutable_cache_dir=state.immutable_cache_dir,
    )
    max_by = {d["tpub"]: 20 for d in stand.values()}
    wallet_sync_engine.scanne_alle_xpubs_utxo(
        args.xpubs,
        fetchers["fetch_wallet_utxos"],
        state.cache_dir,
        quelle,
        max_addresses_for=lambda x: int(max_by.get(x) or 20),
        wallet=state.wallet_ctx,
        fulcrum=fetchers.get("fulcrum"),
        env=werte,
        immutable_cache_dir=state.immutable_cache_dir,
        start_height=getattr(args, "bip158_start", None),
    )
    print(f"  Scan über {sammel_utxo_modus(werte, fetchers.get('fulcrum'))} fertig.", flush=True)


def _fehler(text: str) -> int:
    print(f"FAIL {text}", file=sys.stderr)
    return 1


def _pruefe_adressen(port: int, token: str, stand: dict[str, dict]) -> int:
    erwartet = {
        "lab-quanten-pkh": ("p2pkh", "beim_ausgeben"),
        "lab-quanten-wpkh": ("p2wpkh", "beim_ausgeben"),
        "lab-quanten-tr": ("p2tr", "offen"),
    }
    for name, (typ, stufe) in erwartet.items():
        adresse = stand[name]["adresse"]
        status, koerper = _api(
            port, token, "/api/tools/quanten-adresse",
            methode="POST", daten={"address": adresse},
        )
        if status != 200 or koerper.get("status") != "ok":
            return _fehler(f"{name}: HTTP {status} {koerper}")
        if koerper.get("typ") != typ or koerper.get("stufe") != stufe:
            return _fehler(
                f"{name}: {koerper.get('typ')}/{koerper.get('stufe')}, "
                f"erwartet {typ}/{stufe}"
            )
        print(f"  OK  {name}: {typ} · {stufe}", flush=True)

    status, koerper = _api(
        port, token, "/api/tools/quanten-adresse",
        methode="POST", daten={"address": "keine-adresse"},
    )
    if status != 200 or koerper.get("status") != "ungueltig":
        return _fehler(f"Müll: HTTP {status} {koerper}")
    print("  OK  Müll: ungueltig", flush=True)

    return 0


def _pruefe_bestand(port: int, token: str, stand: dict[str, dict]) -> int:
    import time

    status, koerper = _api(
        port, token, "/api/tools/quanten-bestand",
        methode="POST", daten={"wallet_id": "*"},
    )
    if status != 202 or not koerper.get("id"):
        return _fehler(f"Bestand starten: HTTP {status} {koerper}")
    job_id = koerper["id"]

    ergebnis = None
    for _ in range(120):
        _, job = _api(port, token, f"/api/jobs/{job_id}")
        if not job.get("running"):
            ergebnis = job.get("result")
            if job.get("status") != "done":
                return _fehler(f"Bestand-Job {job.get('status')}: {job.get('error')}")
            break
        time.sleep(1)
    if ergebnis is None:
        return _fehler("Bestand-Job lief nach 120 s noch nicht durch.")
    # Frischer Cache: UTXO-Scan, kein fertiger Verlauf. P2PKH und P2WPKH
    # sind dann „nicht geprüft“, Taproot bleibt „offen“.
    rpc = _rpc()
    soll = {"offen": [0, 0], "nicht_geprueft": [0, 0]}
    for name, daten in stand.items():
        stufe = "offen" if daten["adresstyp"] == "bech32m" else "nicht_geprueft"
        for utxo in _bestand(rpc, name):
            soll[stufe][0] += 1
            soll[stufe][1] += int(round(float(utxo["amount"]) * 100_000_000))
    if ergebnis.get("wallets") != len(stand):
        return _fehler(
            f"Bestand: {ergebnis.get('wallets')} Wallets, erwartet {len(stand)}"
        )
    if (ergebnis.get("gesamt_anzahl"), ergebnis.get("gesamt_sats")) != (
        sum(v[0] for v in soll.values()), sum(v[1] for v in soll.values()),
    ):
        return _fehler(
            f"Gesamt: {ergebnis.get('gesamt_anzahl')} UTXO / "
            f"{ergebnis.get('gesamt_sats')} sats, Node sagt {soll}"
        )
    if ergebnis.get("offen_anzahl") != soll["offen"][0] or (
        ergebnis.get("offen_sats") != soll["offen"][1]
    ):
        return _fehler(
            f"offen: {ergebnis.get('offen_anzahl')} UTXO / "
            f"{ergebnis.get('offen_sats')} sats, erwartet {soll['offen']}"
        )
    stufen = {s["stufe"]: s for s in ergebnis.get("stufen") or []}
    spaeter = stufen.get("nicht_geprueft") or {}
    if (spaeter.get("anzahl"), spaeter.get("sats")) != tuple(soll["nicht_geprueft"]):
        return _fehler(
            f"nicht_geprueft: {spaeter}, erwartet {soll['nicht_geprueft']}"
        )
    oben = (ergebnis.get("liste") or [{}])[0]
    if oben.get("typ") != "p2tr" or oben.get("stufe") != "offen":
        return _fehler(f"Erste Listenzeile: {oben}")
    if oben.get("value_sats") != max(soll["offen"][1], 0) and soll["offen"][0] == 1:
        return _fehler(f"Taproot-Betrag in der Liste: {oben.get('value_sats')}")
    print(
        "  OK  Bestand: %d offen (%d sats), %d nicht geprüft (%d sats), "
        "Taproot zuerst" % (
            ergebnis["offen_anzahl"], ergebnis["offen_sats"],
            spaeter.get("anzahl", 0), spaeter.get("sats", 0),
        ),
        flush=True,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", action="store_true", help="Cache-Verzeichnis behalten")
    optionen = parser.parse_args()

    if not ENV_PATH.is_file():
        return _fehler(f"Lab-Env fehlt: {ENV_PATH}. Erst generate_scenarios.py.")
    fehlt = brauche("bitcoind", "electrs")
    if fehlt is not None:
        return fehlt

    rpc = _rpc()
    if not _wallet_vorhanden(rpc, FAUCET):
        return _fehler("Faucet-Wallet fehlt. Erst generate_scenarios.py.")
    print("Szenario anlegen (legacy, segwit, bech32m)…", flush=True)
    stand = _szenario_anlegen(rpc)

    tmp = tempfile.mkdtemp(prefix="satsage-quanten-")
    wurzel = Path(tmp)
    env_kopie = _env_kopie(stand, wurzel / ".env")
    for name in ("utxo_cache", "immutable_cache", "sanctioned_cache"):
        (wurzel / name).mkdir()

    pinne_lab_env(env_kopie)
    from http.server import ThreadingHTTPServer

    import server as satsage_server

    state = satsage_server.AppState(
        env_kopie, wurzel / "utxo_cache", wurzel / "immutable_cache",
        sanctions_dir=wurzel / "sanctioned_cache",
    )
    if not state.warte_auf_context(120):
        return _fehler("Wallet-Kontext wurde nicht bereit.")
    print("Erst-Scan über Electrs…", flush=True)
    _scan_cache(state, stand)

    satsage_server.Handler.state = state
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), satsage_server.Handler)
    port = httpd.server_address[1]
    threading.Thread(
        target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True,
    ).start()
    print(f"SatSage-API auf 127.0.0.1:{port}", flush=True)
    fehler = 1
    try:
        fehler = _pruefe_adressen(port, state.token, stand)
        if not fehler:
            fehler = _pruefe_bestand(port, state.token, stand)
    finally:
        httpd.shutdown()
        httpd.server_close()
        pinne_lab_env(ENV_PATH)
        if not optionen.keep:
            import shutil

            shutil.rmtree(wurzel, ignore_errors=True)
    if fehler:
        return fehler
    fehler = _pruefe_neue_stufen(optionen)
    if fehler:
        return fehler
    print("OK Quanten-Exposition: alle Fälle grün.", flush=True)
    return 0


def _pruefe_neue_stufen(optionen) -> int:
    """Rot nach Spend (Nested, P2WSH-Multisig), latent, Gruppen — gegen echte Lab-Spends."""
    import quanten_lab as q

    print("Zweiter Teil: rot nach Spend (Nested, Multisig), latent, Gruppen…", flush=True)
    welt = q.Welt()
    ss = None
    try:
        sz = q.baue_szenario(welt, viele=2)
        ss = q.SatSage(sz, behalten=optionen.keep)
        bestand = ss.abgleichen()
        rc = q.pruefe_stufen(bestand, sz)
        if rc:
            return rc
        je_name = {}
        for g in bestand["gruppen"]:
            je_name.setdefault(g["wallet"], []).append(g)
        nested = [u for u in sz.utxos if u.wallet == "Lab PSBT Nested" and u.soll == "rot"]
        multi = [u for u in sz.utxos if u.wallet == "Lab PSBT Multi" and u.soll == "rot"]
        ist = {u["txid"] + ":" + u["vout"].__str__(): u for u in q._alle_utxos(bestand)}
        for etikett, liste, typ in (("Nested SegWit", nested, "p2sh"), ("P2WSH-Multisig", multi, "p2wsh")):
            if len(liste) != 1:
                return q.fehler(f"{etikett}: Szenario hat {len(liste)} rote UTXOs")
            zeile = ist[liste[0].key]
            if zeile["stufe"] != "schon_veroeffentlicht" or zeile["typ"] != typ:
                return q.fehler(f"{etikett}: {zeile['typ']}/{zeile['stufe']}")
            print(f"  OK  {etikett}: nach Spend schon_veroeffentlicht (rot)", flush=True)
        latent = [g for g in bestand["gruppen"] if g["stufe"] == "latent"]
        if [(g["anzahl"], g["sats"]) for g in latent] != [(2, 200_019)]:
            return q.fehler(f"Latente Gruppen: {[(g['anzahl'], g['sats']) for g in latent]}")
        print("  OK  latent: eine Adresse mit 2 UTXOs (200019 sats), orange", flush=True)
        zwei_rot = [g for g in bestand["gruppen"] if g["wallet"] == "Lab PSBT Segwit"
                    and g["stufe"] == "schon_veroeffentlicht" and g["anzahl"] == 2]
        if len(zwei_rot) != 1 or zwei_rot[0]["sats"] != 310_012 + 320_017:
            return q.fehler("Gruppe mit zwei roten UTXOs auf einer Adresse fehlt")
        reihenfolge = [g["stufe"] for g in bestand["gruppen"]]
        rang = {s: i for i, s in enumerate(
            ["offen", "schon_veroeffentlicht", "latent", "nicht_geprueft", "unklar", "beim_ausgeben"])}
        if reihenfolge != sorted(reihenfolge, key=rang.get):
            return q.fehler("Gruppen sind nicht nach Stufe sortiert")
        print(f"  OK  {bestand['gruppen_gesamt']} Adressgruppen, Kopfzeile = schlechteste Stufe/Summe/Anzahl", flush=True)
        return 0
    except Exception as exc:  # noqa: BLE001
        return _fehler(f"Zweiter Teil: {type(exc).__name__}: {str(exc)[:300]}")
    finally:
        if ss is not None:
            ss.schliessen()
        welt.schliessen()


if __name__ == "__main__":
    raise SystemExit(main())
