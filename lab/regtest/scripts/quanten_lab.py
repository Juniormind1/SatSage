#!/usr/bin/env python3
"""Gemeinsame Bausteine für die Quanten-Prüfer im Regtest-Labor.

Baut ein Szenario mit **echten** Lab-Transaktionen: Wallets mit Wegwerf-Schlüsseln
(segwit, nested, Taproot, 2-aus-3-Multisig), Adress-Wiederverwendung nach einem
Spend (rot), mehrere UTXOs auf einer ungenutzten Adresse (latent), einzelne
UTXOs (grün) und einen Staub-UTXO. Adressen leitet Bitcoin Core ab, nicht SatSage.
Ein Core-Spender-Wallet erzeugt die Spends. SatSage wird über dieselben HTTP-Wege
bedient wie die GUI (``/api/jobs/rescan-alle``, ``quanten-klaeren``,
``quanten-bestand``, ``quanten-psbt``).

Nur Regtest, nur Loopback. Schlüssel sind Wegwerfwerte dieses Laufs und werden
weder gedruckt noch geloggt.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
HERE = SCRIPTS.parent
REPO = HERE.parents[1]
ENV_PATH = HERE / ".data" / ".regtest.env"
FAUCET = "lab-faucet"
ELECTRUM_DIR = Path(os.environ.get("SATSAGE_ELECTRUM_DIR", "/workspace/_regtest_lab/tools"))

sys.path.insert(0, str(REPO))
sys.path.insert(0, str(SCRIPTS))


def fehler(text: str) -> int:
    print(f"FAIL {text}", file=sys.stderr)
    return 1


def lab_werte() -> dict[str, str]:
    werte: dict[str, str] = {}
    for zeile in ENV_PATH.read_text(encoding="utf-8").splitlines():
        if "=" in zeile and not zeile.lstrip().startswith("#"):
            k, v = zeile.split("=", 1)
            werte[k.strip()] = v.strip()
    return werte


class Core:
    """Minimaler JSON-RPC-Client für den Lab-bitcoind (Regtest, Loopback)."""

    def __init__(self) -> None:
        w = lab_werte()
        self.host = w.get("NODE_IP", "127.0.0.1")
        self.port = int(w.get("RPCPORT", "18443"))
        self.user = w.get("RPCUSER", "bitcoin")
        self.pw = w.get("RPCPASSWORD", "secret")
        if self.host not in ("127.0.0.1", "localhost"):
            raise RuntimeError("Nur Loopback.")

    def call(self, methode: str, *params, wallet: str | None = None):
        pfad = f"/wallet/{wallet}" if wallet else "/"
        koerper = json.dumps({"jsonrpc": "1.0", "id": "q", "method": methode, "params": list(params)}).encode()
        req = urllib.request.Request(f"http://{self.host}:{self.port}{pfad}", data=koerper)
        auth = base64.b64encode(f"{self.user}:{self.pw}".encode()).decode()
        req.add_header("Authorization", f"Basic {auth}")
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=120) as antwort:
                roh = json.loads(antwort.read())
        except urllib.error.HTTPError as exc:
            roh = json.loads(exc.read() or b"{}")
        if roh.get("error"):
            raise RuntimeError(f"RPC {methode}: {roh['error'].get('message')}")
        return roh["result"]


def electrs_hoehe() -> int | None:
    w = lab_werte()
    try:
        with socket.create_connection(
            (w.get("FULCRUM_HOST", "127.0.0.1"), int(w.get("FULCRUM_PORT", "50001"))), 3,
        ) as s:
            s.sendall(b'{"id":1,"method":"blockchain.headers.subscribe","params":[]}\n')
            puffer = b""
            while not puffer.endswith(b"\n"):
                teil = s.recv(65536)
                if not teil:
                    break
                puffer += teil
        return int(json.loads(puffer)["result"]["height"])
    except Exception:
        return None


def sat_btc(sats: int) -> str:
    return f"{sats / 100_000_000:.8f}"


@dataclass
class LabWallet:
    name: str
    art: str  # segwit | nested | taproot | multi
    schluessel: list[dict]  # je Konto: xprv, prefix, root_fp (Wegwerf)
    xpub: str = ""
    desc_oeffentlich: str = ""  # für SatSage (WALLET_n_DESC), nur multi
    core_desc: list[str] = field(default_factory=list)  # mit Privatschlüsseln, nur Lab
    adressen: list[str] = field(default_factory=list)  # /0/0 … /0/N

    @property
    def script_env(self) -> str:
        return {"segwit": "segwit", "nested": "nested", "taproot": "taproot"}[self.art]


@dataclass
class Utxo:
    wallet: str
    adresse: str
    sats: int
    txid: str
    vout: int
    soll: str  # rot | latent | gruen | taproot
    staub: bool = False

    @property
    def key(self) -> str:
        return f"{self.txid}:{self.vout}"


@dataclass
class Szenario:
    wallets: dict[str, LabWallet]
    utxos: list[Utxo]


class Welt:
    """Lab-Kette: Faucet, Spender, Mining, Wartezeit auf Electrs."""

    def __init__(self) -> None:
        self.core = Core()
        self.faucet_adresse = self.core.call("getnewaddress", "", "bech32", wallet=FAUCET)
        self.spender = f"lab-quanten-sp-{os.urandom(3).hex()}"
        self.core.call("createwallet", self.spender, False, True, "", False, True)

    def schliessen(self) -> None:
        try:
            self.core.call("unloadwallet", self.spender)
        except Exception:
            pass

    def mine(self, n: int = 1) -> None:
        self.core.call("generatetoaddress", n, self.faucet_adresse)
        ziel = int(self.core.call("getblockcount"))
        for _ in range(120):
            if electrs_hoehe() == ziel:
                return
            time.sleep(0.5)
        raise RuntimeError("Electrs holt die Kette nicht ein.")

    # --- Wallets -------------------------------------------------------
    def neues_wallet(self, name: str, art: str, anzahl: int = 40) -> LabWallet:
        from embit.bip32 import HDKey
        from embit.networks import NETWORKS

        net = NETWORKS["regtest"]

        def konto(pfad: str):
            root = HDKey.from_seed(os.urandom(32), version=net["xprv"])
            acct = root.derive(pfad)
            return {
                "xprv": acct.to_string(), "xpub": acct.to_public().to_string(),
                "prefix": pfad.replace("'", "h"), "root_fp": root.my_fingerprint.hex(),
                "acct_fp": acct.my_fingerprint.hex(),
            }

        if art == "multi":
            ks = [konto("m/48h/1h/0h/2h") for _ in range(3)]
            teile_pub = ",".join(
                f"[{k['root_fp']}/{k['prefix'][2:]}]{k['xpub']}/<0;1>/*" for k in ks
            )
            teile_kern = ",".join(f"{k['xpub']}/0/*" for k in ks)
            teile_prv = ",".join(
                f"[{k['root_fp']}/{k['prefix'][2:]}]{k['xprv']}/0/*" for k in ks
            )
            w = LabWallet(name, art, ks)
            w.desc_oeffentlich = f"wsh(sortedmulti(2,{teile_pub}))"
            adress_desc = f"wsh(sortedmulti(2,{teile_kern}))"
            w.core_desc = [f"wsh(sortedmulti(2,{teile_prv}))"]
        else:
            pfad = {"segwit": "m/84h/1h/0h", "nested": "m/49h/1h/0h", "taproot": "m/86h/1h/0h"}[art]
            k = konto(pfad)
            w = LabWallet(name, art, [k], xpub=k["xpub"])
            huelle = {"segwit": "wpkh({})", "nested": "sh(wpkh({}))", "taproot": "tr({})"}[art]
            adress_desc = huelle.format(f"{k['xpub']}/0/*")
            w.core_desc = [huelle.format(f"[{k['root_fp']}/{pfad[2:]}]{k['xprv']}/0/*")]
        info = self.core.call("getdescriptorinfo", adress_desc)
        w.adressen = self.core.call("deriveaddresses", info["descriptor"], [0, anzahl])
        importe = []
        for d in w.core_desc:
            # ``descriptor`` der Antwort ist öffentlich; für den Import zählt die
            # Prüfsumme der Eingabe, also des Deskriptors mit Privatschlüsseln.
            sicht = f"{d}#{self.core.call('getdescriptorinfo', d)['checksum']}"
            importe.append({"desc": sicht, "timestamp": "now", "range": [0, anzahl + 20], "active": False})
        ergebnis = self.core.call("importdescriptors", importe, wallet=self.spender)
        if not all(e.get("success") for e in ergebnis):
            raise RuntimeError(f"importdescriptors: {[e.get('error') for e in ergebnis]}")
        return w

    # --- Geld bewegen ---------------------------------------------------
    def fuettere(self, runde: dict[str, int]) -> dict[str, tuple[str, int]]:
        """Eine Tx aus dem Faucet, ein Output je Adresse. Gibt Adresse → (txid, vout)."""
        txid = self.core.call(
            "sendmany", "", {a: sat_btc(s) for a, s in runde.items()},
            wallet=FAUCET,
        )
        roh = self.core.call("getrawtransaction", txid, True)
        ort: dict[str, tuple[str, int]] = {}
        for o in roh["vout"]:
            a = o["scriptPubKey"].get("address")
            if a in runde:
                ort[a] = (txid, int(o["n"]))
        return ort

    def gib_aus(self, outpoints: list[tuple[str, int, int]]) -> str:
        """Spend aus dem Spender-Wallet an den Faucet. (txid, vout, sats) je Eingang."""
        summe = sum(s for _, _, s in outpoints)
        psbt = self.core.call(
            "walletcreatefundedpsbt",
            [{"txid": t, "vout": v} for t, v, _ in outpoints],
            [{self.faucet_adresse: sat_btc(summe)}],
            0,
            {"add_inputs": False, "subtractFeeFromOutputs": [0], "fee_rate": 1},
            True,
            wallet=self.spender,
        )["psbt"]
        fertig = self.core.call("walletprocesspsbt", psbt, True, "ALL", True, wallet=self.spender)
        if not fertig.get("complete"):
            raise RuntimeError("Spender konnte den Spend nicht vollständig signieren.")
        hexa = self.core.call("finalizepsbt", fertig["psbt"])["hex"]
        return self.core.call("sendrawtransaction", hexa)


def baue_szenario(welt: Welt, *, viele: int = 22) -> Szenario:
    """Wallets, Funding in Runden, Spends. Siehe Tabelle im Prüfer-Docstring."""
    S = welt.neues_wallet("Lab PSBT Segwit", "segwit")
    N = welt.neues_wallet("Lab PSBT Nested", "nested")
    M = welt.neues_wallet("Lab PSBT Multi", "multi")
    T = welt.neues_wallet("Lab PSBT Taproot", "taproot")
    V = welt.neues_wallet("Lab PSBT Viele", "segwit", anzahl=viele * 3 + 30)
    wallets = {w.name: w for w in (S, N, M, T, V)}

    # (wallet, index, betrag) je Runde. Eindeutige Beträge, damit jeder Outpoint
    # im Bericht wiederzuerkennen ist.
    runden: list[list[tuple[LabWallet, int, int]]] = [
        [(S, 0, 400_001), (S, 1, 600_002), (S, 2, 300_003), (S, 3, 30_004),
         (S, 4, 100_005), (S, 5, 200_006),
         (N, 0, 500_007), (N, 1, 250_008),
         (M, 0, 700_009), (M, 1, 150_010),
         (T, 0, 200_011)]
        + [(V, i, 120_000 + i) for i in range(viele)],
        [(S, 0, 300_010), (S, 1, 250_011), (S, 2, 310_012), (S, 3, 40_013),
         (S, 4, 100_014),
         (N, 0, 450_015), (M, 0, 650_016)]
        + [(V, i, 130_000 + i) for i in range(viele)],
        [(S, 2, 320_017)],
    ]
    fund: dict[tuple[str, int, int], Utxo] = {}
    for r in runden:
        ort = welt.fuettere({w.adressen[i]: b for w, i, b in r})
        for w, i, b in r:
            a = w.adressen[i]
            fund[(w.name, i, b)] = Utxo(w.name, a, b, ort[a][0], ort[a][1], "gruen")
    welt.mine()

    def ausgeben(*schluessel: tuple[str, int, int]) -> None:
        eingaenge = [(fund[k].txid, fund[k].vout, fund[k].sats) for k in schluessel]
        welt.gib_aus(eingaenge)
        for k in schluessel:
            del fund[k]

    ausgeben(("Lab PSBT Segwit", 0, 400_001), ("Lab PSBT Segwit", 1, 600_002),
             ("Lab PSBT Segwit", 2, 300_003), ("Lab PSBT Segwit", 3, 40_013))
    ausgeben(("Lab PSBT Nested", 0, 500_007))
    ausgeben(("Lab PSBT Multi", 0, 700_009))
    ausgeben(*[("Lab PSBT Viele", i, 120_000 + i) for i in range(viele)])
    welt.mine()

    def soll(name: str, i: int, b: int, wert: str, staub: bool = False) -> None:
        u = fund[(name, i, b)]
        u.soll, u.staub = wert, staub

    # Rot: Wiederverwendung nach Spend.
    soll("Lab PSBT Segwit", 0, 300_010, "rot")
    soll("Lab PSBT Segwit", 1, 250_011, "rot")
    soll("Lab PSBT Segwit", 2, 310_012, "rot")
    soll("Lab PSBT Segwit", 2, 320_017, "rot")
    soll("Lab PSBT Segwit", 3, 30_004, "rot", staub=True)
    soll("Lab PSBT Nested", 0, 450_015, "rot")
    soll("Lab PSBT Multi", 0, 650_016, "rot")
    for i in range(viele):
        soll("Lab PSBT Viele", i, 130_000 + i, "rot")
    # Latent: zwei UTXOs auf einer nie ausgegebenen Adresse.
    soll("Lab PSBT Segwit", 4, 100_005, "latent")
    soll("Lab PSBT Segwit", 4, 100_014, "latent")
    # Grün: ein UTXO, nie ausgegeben.
    soll("Lab PSBT Segwit", 5, 200_006, "gruen")
    soll("Lab PSBT Nested", 1, 250_008, "gruen")
    soll("Lab PSBT Multi", 1, 150_010, "gruen")
    # Taproot: Pubkey ab Anlage offen, wird nicht umgezogen.
    soll("Lab PSBT Taproot", 0, 200_011, "taproot")
    return Szenario(wallets, list(fund.values()))


# ---------------------------------------------------------------------------
# SatSage starten und bedienen (wie die GUI)
# ---------------------------------------------------------------------------

class SatSage:
    def __init__(self, szenario: Szenario, *, behalten: bool = False) -> None:
        from infra_check import pinne_lab_env

        self.szenario = szenario
        self.behalten = behalten
        self.wurzel = Path(tempfile.mkdtemp(prefix="satsage-quanten-"))
        env = self.wurzel / ".env"
        zeilen = [
            z for z in ENV_PATH.read_text(encoding="utf-8").splitlines()
            if not z.strip().startswith("WALLET_")
        ]
        for i, w in enumerate(szenario.wallets.values()):
            zeilen.append(f"WALLET_{i}_NAME={w.name}")
            if w.art == "multi":
                zeilen.append(f"WALLET_{i}_DESC={w.desc_oeffentlich}")
            else:
                zeilen += [f"WALLET_{i}_XPUB={w.xpub}", f"WALLET_{i}_SCRIPT={w.script_env}"]
            zeilen.append(f"WALLET_{i}_MAX_ADDRESSES=120")
        env.write_text("\n".join(zeilen) + "\n", encoding="utf-8")
        for n in ("utxo_cache", "immutable_cache", "sanctioned_cache"):
            (self.wurzel / n).mkdir()
        pinne_lab_env(env)
        from http.server import ThreadingHTTPServer

        import server as satsage_server

        self.state = satsage_server.AppState(
            env, self.wurzel / "utxo_cache", self.wurzel / "immutable_cache",
            sanctions_dir=self.wurzel / "sanctioned_cache",
        )
        if not self.state.warte_auf_context(120):
            raise RuntimeError("Wallet-Kontext wurde nicht bereit.")
        satsage_server.Handler.state = self.state
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), satsage_server.Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True,
        ).start()
        self.env_pfad = env

    def schliessen(self) -> None:
        from infra_check import pinne_lab_env

        self.httpd.shutdown()
        self.httpd.server_close()
        pinne_lab_env(ENV_PATH)
        if not self.behalten:
            shutil.rmtree(self.wurzel, ignore_errors=True)

    def api(self, pfad: str, methode: str = "GET", daten=None):
        koerper = json.dumps(daten).encode() if daten is not None else None
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api{pfad}", data=koerper, method=methode,
        )
        req.add_header("Content-Type", "application/json")
        req.add_header("Host", f"127.0.0.1:{self.port}")
        req.add_header("X-Satsage-Token", self.state.token)
        try:
            with urllib.request.urlopen(req, timeout=300) as antwort:
                return antwort.status, json.loads(antwort.read() or b"{}")
        except urllib.error.HTTPError as exc:
            roh = exc.read()
            try:
                return exc.code, json.loads(roh or b"{}")
            except json.JSONDecodeError:
                return exc.code, {"raw": roh.decode("utf-8", "replace")}

    def job(self, pfad: str, daten=None, *, warte: int = 300) -> dict:
        status, k = self.api(pfad, "POST", daten if daten is not None else {})
        if status != 202 or not k.get("id"):
            raise RuntimeError(f"{pfad}: HTTP {status} {k}")
        for _ in range(warte):
            _, j = self.api(f"/jobs/{k['id']}")
            if not j.get("running"):
                if j.get("status") != "done":
                    raise RuntimeError(f"{pfad}: Job {j.get('status')}: {j.get('error')}")
                return j.get("result") or {}
            time.sleep(1)
        raise RuntimeError(f"{pfad}: Job lief nach {warte} s noch.")

    def abgleichen(self) -> dict:
        """Erneuter Scan, Gelbe klären, Bestand. Wie die Knöpfe der GUI."""
        self.job("/jobs/rescan-alle")
        self.job("/tools/quanten-klaeren", {"wallet_id": "*"})
        return self.job("/tools/quanten-bestand", {"wallet_id": "*"})


AMPEL = {
    "offen": "rot", "schon_veroeffentlicht": "rot", "latent": "latent",
    "beim_ausgeben": "gruen", "nicht_geprueft": "gelb", "unklar": "gelb",
}


def pruefe_stufen(bestand: dict, szenario: Szenario, *, erwarte_neue: bool = True) -> int:
    """Jeder Szenario-UTXO hat die erwartete Ampel; Gruppen stimmen mit den UTXOs überein."""
    ist = {f"{u['txid']}:{u['vout']}": u for u in _alle_utxos(bestand)}
    rc = 0
    for u in szenario.utxos:
        zeile = ist.get(u.key)
        if zeile is None:
            rc |= fehler(f"{u.wallet}: UTXO {u.sats} sats fehlt im Bestand")
            continue
        ampel = AMPEL.get(zeile["stufe"], "?")
        soll = "rot" if u.soll == "taproot" else u.soll
        if ampel != soll:
            rc |= fehler(
                f"{u.wallet}: {u.sats} sats ist {zeile['stufe']} ({ampel}), erwartet {soll}"
            )
    for g in bestand.get("gruppen") or []:
        if g["anzahl"] != len(g["utxos"]) or g["sats"] != sum(x["value_sats"] for x in g["utxos"]):
            rc |= fehler("Gruppenkopf passt nicht zu den UTXOs der Gruppe")
    return rc


def _alle_utxos(bestand: dict) -> list[dict]:
    return [u for g in bestand.get("gruppen") or [] for u in g["utxos"]]


# ---------------------------------------------------------------------------
# Electrum als unabhängiger Signierer
# ---------------------------------------------------------------------------

def electrum_da() -> bool:
    return (ELECTRUM_DIR / "electrum-venv" / "bin" / "python").is_file() and (
        ELECTRUM_DIR / "Electrum-4.8.2"
    ).is_dir()


def electrum_signiere(psbt_b64: str, wallet: LabWallet) -> str:
    """Teilsignierte PSBT. Single-Sig: das Konto. Multisig: zwei der drei Co-Signer."""
    if wallet.art == "multi":
        keys = [
            {"xprv": k["xprv"], "prefix": k["prefix"], "root_fp": k["root_fp"]}
            for k in wallet.schluessel[:2]
        ]
    else:
        k = wallet.schluessel[0]
        # SatSage schreibt den Ursprung relativ zum Konto-Schlüssel, ohne Vorspann.
        keys = [{"xprv": k["xprv"], "prefix": "m", "root_fp": k["acct_fp"]}]
    erg = subprocess.run(
        [str(ELECTRUM_DIR / "electrum-venv" / "bin" / "python"), str(SCRIPTS / "electrum_sign_keys.py")],
        input=json.dumps({"psbt": psbt_b64, "keys": keys, "art": wallet.art, "schwelle": 2}), text=True, capture_output=True,
        timeout=120, env={**os.environ, "SATSAGE_ELECTRUM_DIR": str(ELECTRUM_DIR)},
    )
    if erg.returncode != 0:
        raise RuntimeError("Electrum-Signierer: " + (erg.stderr or "").strip().splitlines()[-1][:200])
    zeile = [z for z in (erg.stderr or "").splitlines() if z.startswith(("Signaturen", "DEBUG"))]
    if zeile:
        print(f"      Electrum: {' | '.join(zeile)} ({wallet.art})", flush=True)
    return erg.stdout.strip()
