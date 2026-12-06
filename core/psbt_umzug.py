"""PSBT-Umzug: rote UTXOs auf frische Adressen derselben Wallet legen.

Reine Logik für den Knopf „PSBT“ der Quanten-Karte (Netz, HTTP und Cache
liefert ``httpserver/api/psbt_umzug.py``). Rot heißt „Pubkey schon in der
Chain“ (``core/quanten_exposition``). Ein Umzug auf eine frische Adresse
setzt die Exposition zurück: Der Pubkey erscheint erst, wenn die frische
Adresse selbst ausgegeben wird.

Festlegungen (Auftrag Maintainer 2026-12-06):

- Zwei Modi, kein „pro UTXO“: ``adresse`` (je Wallet und je roter Adresse
  eine PSBT mit allen roten UTXOs dieser Adresse) und ``wallet`` (je Wallet
  eine PSBT mit allen roten UTXOs). Nie mehrere Wallets in einer PSBT.
- Ein Output, kein Wechselgeld, an eine frische, unbenutzte Empfangsadresse
  (``/0/*``) derselben Wallet. Die Adresse wird reserviert (Index in
  ``psbt_umzug_reserviert.json`` im Cache-Verzeichnis, keine Adresse), auch
  für die nächste PSBT desselben Laufs und spätere Läufe.
- Ziel nie Taproot: Single-Sig in der Hülle des Wallets (P2WPKH; bei Nested
  oder Legacy deren Hülle, weil das Wallet nur diese Adressen beobachtet),
  Multisig P2WSH (bzw. P2SH-P2WSH). Eine reine Taproot-Wallet wird
  übersprungen und gemeldet.
- Staub: Ein UTXO bleibt draußen, wenn seine eigene Input-Gebühr über 0,1 %
  seines Werts liegt (Regel von „Staub aufräumen“, ``core/coin_auswahl``);
  danach fliegen je PSBT die kleinsten UTXOs, bis die Gesamtgebühr höchstens
  0,1 % der Summe ist und der Output mindestens die Staubgrenze erreicht.
- Dateiname ``<wallet>_<laufende Nummer>.psbt``. Die Nummer zählt je
  dateisicherem Wallet-Namen weiter, auch über Läufe hinweg.

Kein Schlüsselmaterial, kein Signieren, kein Senden.
"""
from __future__ import annotations

import io
import json
import math
import os
import re
import tempfile
import threading
import zipfile
from pathlib import Path
from typing import Callable, Iterable

from core import psbt_bau
from core.coin_auswahl import STAUB_SATS

STUFEN_ROT = ("offen", "schon_veroeffentlicht")
MODUS_ADRESSE = "adresse"
MODUS_WALLET = "wallet"
MODI = (MODUS_ADRESSE, MODUS_WALLET)

#: Gesamtgebühr höchstens 0,1 % des Betrags (wie „Staub aufräumen“).
DECKEL_PROMILLE = 1

#: Gründe, aus denen ein UTXO oder eine Wallet übersprungen wird.
GRUND_TAPROOT = "taproot"
GRUND_SKRIPTTYP = "skripttyp"
GRUND_UNBESTAETIGT = "unbestaetigt"
GRUND_NICHT_ABLEITBAR = "nicht_ableitbar"
GRUND_SCAN_TIEFE = "scan_tiefe"
GRUND_FEHLER = "fehler"

RESERVIERT_DATEI = "psbt_umzug_reserviert.json"

_SPERRE = threading.Lock()

_WINDOWS_RESERVIERT = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{i}" for i in range(1, 10)}
    | {f"lpt{i}" for i in range(1, 10)}
)


def ist_rot(stufe: str) -> bool:
    return str(stufe or "") in STUFEN_ROT


# ---------------------------------------------------------------------------
# Dateinamen
# ---------------------------------------------------------------------------

def sicherer_name(name: str) -> str:
    """Wallet-Name als Dateiname: Buchstaben, Ziffern, ``.``, ``_``, ``-``."""
    text = re.sub(r"[^\w.-]+", "-", str(name or "").strip(), flags=re.UNICODE)
    text = re.sub(r"_+", "_", text).strip("-._")[:60].strip("-._")
    if not text:
        return "wallet"
    if text.lower() in _WINDOWS_RESERVIERT:
        return "wallet-" + text
    return text


def dateiname(wallet_name: str, nummer: int) -> str:
    return f"{sicherer_name(wallet_name)}_{int(nummer)}.psbt"


# ---------------------------------------------------------------------------
# Reservierung frischer Empfangsindizes
# ---------------------------------------------------------------------------

class Reservierung:
    """
    Reservierte Empfangs-Indizes je Wallet und Datei-Zähler je Namen.

    Gespeichert wird nur der Index (keine Adresse, kein Schlüssel) in
    ``<cache_dir>/psbt_umzug_reserviert.json``; geschrieben wird atomar.
    ``None`` als *ordner* hält alles im Speicher (Tests).
    """

    def __init__(self, ordner: str | Path | None):
        self._pfad = Path(ordner) / RESERVIERT_DATEI if ordner else None
        self._wallets: dict[str, set[int]] = {}
        self._zaehler: dict[str, int] = {}
        self._laden()

    def _laden(self) -> None:
        if self._pfad is None or not self._pfad.is_file():
            return
        try:
            roh = json.loads(self._pfad.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(roh, dict):
            return
        for kennung, indizes in (roh.get("wallets") or {}).items():
            if isinstance(indizes, list):
                self._wallets[str(kennung)] = {
                    int(i) for i in indizes if isinstance(i, int) and i >= 0
                }
        for name, n in (roh.get("zaehler") or {}).items():
            if isinstance(n, int) and n >= 0:
                self._zaehler[str(name)] = n

    def speichern(self) -> None:
        if self._pfad is None:
            return
        daten = {
            "version": 1,
            "wallets": {k: sorted(v) for k, v in sorted(self._wallets.items())},
            "zaehler": dict(sorted(self._zaehler.items())),
        }
        self._pfad.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(
            prefix=RESERVIERT_DATEI + ".", dir=str(self._pfad.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(daten, f, indent=1)
            os.replace(tmp, self._pfad)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def indizes(self, kennung: str) -> set[int]:
        return set(self._wallets.get(str(kennung), ()))

    def reserviere(self, kennung: str, index: int) -> None:
        self._wallets.setdefault(str(kennung), set()).add(int(index))

    def naechste_nummer(self, wallet_name: str) -> int:
        schluessel = sicherer_name(wallet_name)
        self._zaehler[schluessel] = self._zaehler.get(schluessel, 0) + 1
        return self._zaehler[schluessel]


def sperre() -> threading.Lock:
    """Ein Umzug zur Zeit: sonst vergäben zwei Läufe denselben Index."""
    return _SPERRE


# ---------------------------------------------------------------------------
# Auswahl und Gruppierung
# ---------------------------------------------------------------------------

def gruppiere(utxos: Iterable[dict], modus: str) -> list[tuple[str | None, list[dict]]]:
    """
    ``[(adresse oder None, UTXOs)]`` einer Wallet, deterministisch sortiert.

    *utxos* tragen ``adresse``, ``change`` und ``index``. ``adresse``: eine
    Gruppe je Adresse (nach Pfad), ``wallet``: eine Gruppe für alle.
    """
    if modus not in MODI:
        raise ValueError(f"Modus {modus!r} unbekannt.")
    liste = sorted(
        utxos, key=lambda u: (u["change"], u["index"], u["txid"], u["vout"]),
    )
    if not liste:
        return []
    if modus == MODUS_WALLET:
        return [(None, liste)]
    gruppen: dict[str, list[dict]] = {}
    for u in liste:
        gruppen.setdefault(u["adresse"], []).append(u)
    return list(gruppen.items())


def staub_trennen(
    utxos: list[dict],
    *,
    input_typ: "str | float",
    ziel_spk: bytes,
    fee_milli: int,
) -> tuple[list[dict], list[dict]]:
    """
    Teilt in (Umzug, Staub) nach der 0,1-%-Regel.

    1. Jeder UTXO, dessen eigene Input-Gebühr über 0,1 % seines Werts liegt,
       ist Staub.
    2. Vom Rest fliegen die kleinsten, bis die Gesamtgebühr der PSBT höchstens
       0,1 % der Summe ist und der Output mindestens ``STAUB_SATS`` hat.
    *input_typ*: Skripttyp der Inputs (``segwit``/``nested``/``legacy``) oder
    die vbytes je Input bei Multisig (wie ``psbt_bau.vsize_tx``).
    """
    input_vb = (
        psbt_bau.VBYTES_INPUT_NACH_TYP[input_typ]
        if isinstance(input_typ, str) else float(input_typ)
    )
    eigene = psbt_bau.gebuehr_fuer(fee_milli, int(math.ceil(input_vb)))
    behalten: list[dict] = []
    staub: list[dict] = []
    for u in utxos:
        (staub if eigene * 1000 * DECKEL_PROMILLE > int(u["wert"]) else behalten).append(u)
    behalten.sort(key=lambda u: (u["wert"], u["txid"], u["vout"]))
    while behalten:
        summe = sum(int(u["wert"]) for u in behalten)
        vsize = psbt_bau.vsize_tx([input_typ] * len(behalten), [ziel_spk])
        gebuehr = psbt_bau.gebuehr_fuer(fee_milli, vsize)
        if gebuehr * 1000 * DECKEL_PROMILLE <= summe and summe - gebuehr >= STAUB_SATS:
            break
        staub.append(behalten.pop(0))
    behalten.sort(key=lambda u: (u["change"], u["index"], u["txid"], u["vout"]))
    return behalten, staub


def naechster_freier_empfang(
    adresse_an: Callable[[int], str],
    start: int,
    *,
    bekannt: Iterable[str],
    reserviert: Iterable[int],
    hat_history: Callable[[str], bool] | None = None,
    obergrenze: int,
    gap: int = 20,
    sperr_indizes: Iterable[int] = (),
) -> int:
    """
    Kleinster freier Empfangs-Index ab *start*.

    Frei heißt: nicht reserviert, nicht in *sperr_indizes* (z. B. die Adresse
    im Empfangs-Dock), nicht im Cache bekannt und, falls *hat_history* da ist,
    ohne Verlauf. Höchstens ``gap`` + 1 Kandidaten, unterhalb *obergrenze*
    (Scan-Tiefe des Wallets) — sonst ``IndexError``.
    """
    belegt = {int(i) for i in reserviert} | {int(i) for i in sperr_indizes}
    bekannt = set(bekannt)
    for i in range(max(0, int(start)), min(int(obergrenze), int(start) + gap + 1)):
        if i in belegt:
            continue
        adresse = adresse_an(i)
        if adresse in bekannt:
            continue
        if hat_history is not None and hat_history(adresse):
            continue
        return i
    raise IndexError("Keine freie Empfangsadresse innerhalb der Scan-Tiefe.")


# ---------------------------------------------------------------------------
# PSBT bauen und nachrechnen
# ---------------------------------------------------------------------------

def pruefe_umzug(
    psbt, *, eingaenge: list[psbt_bau.Eingang], ziel_spk: bytes,
    fee_milli: int, vsize: int, locktime: int,
) -> int:
    """Rechnet die gebaute PSBT neu nach; Rückgabe: Gebühr. Sonst ``PsbtFehler``."""
    tx = psbt.tx
    if len(tx.vout) != 1:
        raise psbt_bau.PsbtFehler("Umzug-PSBT braucht genau einen Output.")
    if tx.vout[0].script_pubkey.data != ziel_spk:
        raise psbt_bau.PsbtFehler("Output-Skript weicht vom Ziel ab.")
    if len(tx.vin) != len(eingaenge):
        raise psbt_bau.PsbtFehler("Inputs der PSBT weichen ab.")
    erwartet = {(e.txid, e.vout) for e in eingaenge}
    echt = {(bytes(v.txid).hex(), int(v.vout)) for v in tx.vin}
    if erwartet != echt:
        raise psbt_bau.PsbtFehler("Outpoints der PSBT weichen ab.")
    if any(int(v.sequence) != psbt_bau.RBF_SEQUENCE for v in tx.vin):
        raise psbt_bau.PsbtFehler("RBF fehlt.")
    if int(tx.locktime) != int(locktime):
        raise psbt_bau.PsbtFehler("nLockTime weicht ab.")
    summe = sum(e.wert for e in eingaenge)
    gebuehr = summe - int(tx.vout[0].value)
    if gebuehr < psbt_bau.gebuehr_fuer(fee_milli, vsize):
        raise psbt_bau.PsbtFehler("Gebühr unter der gewählten Rate.")
    for e, scope in zip(eingaenge, psbt.inputs):
        if scope.witness_utxo is not None and int(scope.witness_utxo.value) != e.wert:
            raise psbt_bau.PsbtFehler("Input-Betrag weicht ab.")
    return gebuehr


def baue_umzug(
    *,
    xpub: str,
    typ: str,
    herkunft: psbt_bau.Herkunft | None,
    multisig: "psbt_bau.MultisigPolitik | None",
    eingaenge: list[psbt_bau.Eingang],
    ziel_spk: bytes,
    ziel_index: int,
    fee_milli: int,
    locktime: int,
    rng=None,
) -> dict:
    """
    Eine Umzug-PSBT: alle *eingaenge* auf einen Output ``/0/ziel_index``.

    Gebühr = ``ceil(rate · vsize)`` aus den echten Skripten; der Output nimmt
    den Rest, es gibt kein Wechselgeld. Rückgabe: ``psbt_base64``, ``fee_sats``,
    ``vsize``, ``summe_sats``, ``output_sats``.
    """
    input_typ = multisig.input_vb if multisig is not None else typ
    vsize = psbt_bau.vsize_tx([input_typ] * len(eingaenge), [ziel_spk])
    gebuehr = psbt_bau.gebuehr_fuer(fee_milli, vsize)
    summe = sum(e.wert for e in eingaenge)
    out = summe - gebuehr
    if out < STAUB_SATS:
        raise psbt_bau.PsbtFehler("Output unter der Staubgrenze.")
    ausgang = psbt_bau.Ausgang(ziel_spk, out, "empfang", (0, int(ziel_index)))
    psbt, _ = psbt_bau.baue_psbt(
        xpub=xpub, typ=typ, herkunft=herkunft, eingaenge=eingaenge,
        ausgaenge=[ausgang], locktime=locktime, rng=rng, multisig=multisig,
    )
    gebuehr = pruefe_umzug(
        psbt, eingaenge=eingaenge, ziel_spk=ziel_spk, fee_milli=fee_milli,
        vsize=vsize, locktime=locktime,
    )
    return {
        "psbt_base64": psbt_bau.psbt_base64(psbt),
        "fee_sats": gebuehr,
        "vsize": vsize,
        "summe_sats": summe,
        "output_sats": out,
    }


def zip_aus_dateien(dateien: Iterable[tuple[str, bytes]]) -> bytes:
    """ZIP (Deflate) mit festem Zeitstempel — gleiche Eingabe, gleiche Bytes."""
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name, inhalt in dateien:
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            z.writestr(info, inhalt)
    return puffer.getvalue()
