"""Staub-Angriff: gleicher Kleinbetrag an viele fremde Adressen.

Ein Empfang ist Staub, wenn derselbe Betrag in der Empfangstransaktion
mindestens zwanzigmal vorkommt, kein Eingang dem Wallet gehört und die
Transaktion kein CoinJoin ist. Eine bekannte Mitteilungsadresse setzt
dann nur den Kampagnennamen. Verknüpft ist der Staub, wenn er später
zusammen mit einer anderen eigenen Adresse ausgegeben wurde.
"""
from __future__ import annotations

import json
from typing import Callable

from core.paths import resource_dir

SCHWELLE = 20

_DATEI = resource_dir() / "data" / "staub_angreifer.json"


def _lade_signatur(pfad=_DATEI) -> tuple[str, frozenset[str]]:
    """Mitteilungsadressen aus der Datendatei. Die Absenderadresse wechselt."""
    try:
        daten = json.loads(pfad.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RuntimeError(f"Staub-Angreifer-Datei fehlt: {pfad}") from exc
    adressen = daten.get("adressen")
    if not isinstance(adressen, list) or not adressen:
        raise RuntimeError(f"Staub-Angreifer-Datei ohne Adressen: {pfad}")
    kampagne = str(daten.get("kampagne") or "").strip()
    if not kampagne:
        raise RuntimeError(f"Staub-Angreifer-Datei ohne Kampagne: {pfad}")
    return kampagne, frozenset(str(a) for a in adressen if a)


KAMPAGNE_547, SIGNATUR_547 = _lade_signatur()


def kampagne_fuer(adressen: set[str]) -> str:
    """Kampagnenname, wenn eine Mitteilungsadresse mitbezahlt wurde."""
    if adressen & SIGNATUR_547:
        return KAMPAGNE_547
    return ""


def empfang_spur(
    tx: dict,
    wert: int,
    *,
    wert_von: Callable[[dict], int],
    adressen_von: Callable[[dict], list[str]],
    coinjoin: bool,
) -> dict:
    """
    Form der Empfangstransaktion für einen Ausgang mit ``wert`` Satoshis.

    ``eingaenge`` sind Outpoints, keine Adressen. Ob sie dem Wallet gehören,
    entscheidet erst :func:`markiere_staub`, wenn alle Empfänge beisammen sind.
    """
    gleiche = 0
    gesehen: set[str] = set()
    for vout in tx.get("vout") or []:
        if not isinstance(vout, dict):
            continue
        try:
            betrag = int(wert_von(vout))
        except (TypeError, ValueError):
            betrag = 0
        if betrag == wert:
            gleiche += 1
        for adresse in adressen_von(vout) or []:
            if adresse:
                gesehen.add(str(adresse))
    return {
        "gleiche": gleiche,
        "signatur": kampagne_fuer(gesehen),
        "coinjoin": bool(coinjoin),
        "eingaenge": _eingaenge(tx),
    }


def _eingaenge(tx: dict) -> list[list]:
    """Outpoints der Eingänge, ohne Coinbase."""
    liste: list[list] = []
    for vin in tx.get("vin") or []:
        if not isinstance(vin, dict) or vin.get("is_coinbase"):
            continue
        txid = str(vin.get("txid") or "").lower()
        if not txid:
            continue
        try:
            vout = int(vin.get("vout") or 0)
        except (TypeError, ValueError):
            vout = 0
        liste.append([txid, vout])
    return liste


def _paar(roh) -> tuple[str, int] | None:
    if not isinstance(roh, (list, tuple)) or len(roh) < 2:
        return None
    txid = str(roh[0] or "").lower()
    if not txid:
        return None
    try:
        return txid, int(roh[1] or 0)
    except (TypeError, ValueError):
        return None


def markiere_staub(eintraege: list[dict]) -> None:
    """Setzt ``staub``, ``staub_kampagne`` und ``staub_verknuepft`` an Ort."""
    eigene: dict[tuple[str, int], str] = {}
    for eintrag in eintraege:
        if not isinstance(eintrag, dict):
            continue
        txid = str(eintrag.get("txid") or "").lower()
        if not txid:
            continue
        try:
            vout = int(eintrag.get("vout") or 0)
        except (TypeError, ValueError):
            continue
        eigene[(txid, vout)] = str(eintrag.get("address") or "")

    for eintrag in eintraege:
        if not isinstance(eintrag, dict) or "staub_gleiche" not in eintrag:
            continue
        try:
            gleiche = int(eintrag.get("staub_gleiche") or 0)
        except (TypeError, ValueError):
            gleiche = 0
        fremd = not any(
            paar in eigene
            for paar in (_paar(roh) for roh in (eintrag.get("staub_eingaenge") or []))
            if paar is not None
        )
        staub = (
            gleiche >= SCHWELLE
            and not eintrag.get("staub_coinjoin")
            and fremd
            and bool(str(eintrag.get("address") or "").strip())
        )
        eintrag["staub"] = staub
        eintrag["staub_kampagne"] = (
            str(eintrag.get("staub_signatur") or "") if staub else ""
        )
        eintrag["staub_verknuepft"] = False
        if not staub or not eintrag.get("spent"):
            continue
        meine = str(eintrag.get("address") or "")
        for roh in eintrag.get("spent_eingaenge") or []:
            paar = _paar(roh)
            if paar is None or paar not in eigene:
                continue
            andere = eigene[paar]
            if andere and andere != meine:
                eintrag["staub_verknuepft"] = True
                break
