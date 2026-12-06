"""Quanten-Exposition: steht der Pubkey schon on-chain oder erst beim Ausgeben?

Ein Angreifer mit einem Quantenrechner (Shor) bricht secp256k1, sobald der
Pubkey sichtbar ist. Der Skript-Typ des *Outputs* entscheidet, ob das ab
Anlage der Fall ist oder erst in dem Moment, in dem ausgegeben wird:

- ``p2pk`` und bare ``multisig`` schreiben den Pubkey direkt in den Output.
- ``p2tr`` schreibt den x-only Output-Key — ebenfalls ein Pubkey.
- ``p2pkh``, ``p2sh``, ``p2wpkh``, ``p2wsh`` zeigen nur einen Hash; der
  Pubkey erscheint erst im Witness des Spends.

Deshalb gibt es zwei Stufen: ``offen`` (ab Anlage) und ``beim_ausgeben``.
Nichts hier heilt eine Adresse — die Einordnung ist eine Auskunft, keine
Handlungsanweisung, und sie ersetzt keinen Audit.

Bewusst *nicht* geprüft: Adress-Wiederverwendung. Wer eine P2PKH-Adresse
zweimal benutzt, hat den Pubkey aus dem ersten Spend schon veröffentlicht;
das steht in keiner Output-Klassifikation. Der Hinweis gehört in die
Oberfläche, nicht in eine stille Annahme.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable

from embit.script import address_to_scriptpubkey

STUFE_OFFEN = "offen"
STUFE_BEIM_AUSGEBEN = "beim_ausgeben"
STUFE_UNKLAR = "unklar"

#: Anzeigereihenfolge; ``offen`` zuerst, weil es die dringendere Auskunft ist.
STUFEN = (STUFE_OFFEN, STUFE_BEIM_AUSGEBEN, STUFE_UNKLAR)

#: Deckel für die Liste im Ergebnis. Der Zähler ``weitere`` nennt den Rest.
LISTE_DECKEL = 500


def klassifiziere_script(spk: bytes) -> tuple[str, str]:
    """
    Skript-Typ und Expositionsstufe zu einem ``scriptPubKey``.

    Reine Bytes-Erkennung an den bekannten Vorlagen, ohne Konsens-Auslegung:
    was hier nicht passt, ist ``sonstiges``/``unklar`` statt geraten.
    """
    b = bytes(spk or b"")
    if len(b) == 25 and b[0] == 0x76 and b[1] == 0xA9 and b[2] == 0x14 \
            and b[23] == 0x88 and b[24] == 0xAC:
        return "p2pkh", STUFE_BEIM_AUSGEBEN
    if len(b) == 23 and b[0] == 0xA9 and b[1] == 0x14 and b[22] == 0x87:
        return "p2sh", STUFE_BEIM_AUSGEBEN
    if len(b) == 22 and b[0] == 0x00 and b[1] == 0x14:
        return "p2wpkh", STUFE_BEIM_AUSGEBEN
    if len(b) == 34 and b[0] == 0x00 and b[1] == 0x20:
        return "p2wsh", STUFE_BEIM_AUSGEBEN
    if len(b) == 34 and b[0] == 0x51 and b[1] == 0x20:
        return "p2tr", STUFE_OFFEN
    if len(b) == 35 and b[0] == 0x21 and b[34] == 0xAC:
        return "p2pk", STUFE_OFFEN
    if len(b) == 67 and b[0] == 0x41 and b[66] == 0xAC:
        return "p2pk", STUFE_OFFEN
    if len(b) >= 37 and 0x51 <= b[0] <= 0x60 and b[-1] == 0xAE:
        # bare Multisig: die Pubkeys stehen im Skript selbst.
        return "multisig", STUFE_OFFEN
    return "sonstiges", STUFE_UNKLAR


def klassifiziere_adresse(adresse: str) -> tuple[str, str]:
    """Wie :func:`klassifiziere_script`, nur über die Adresse. ``ValueError`` bei Unlesbarem."""
    # ``.data`` ist das nackte Skript; ``.serialize()`` stellt eine Längenangabe voran.
    spk = bytes(address_to_scriptpubkey(str(adresse or "")).data)
    return klassifiziere_script(spk)


def pruefe_adresse(text: str) -> dict:
    """
    Expositionsstufe einer einzelnen Adresse.

    ``status`` ist ``ok`` oder ``ungueltig``; bei ``ok`` stehen ``typ`` und
    ``stufe`` im Ergebnis. Keine Chain-Abfrage, keine Guthaben — nur der Typ.
    """
    from core.adresse_werkzeug import bereinige_bitcoin_adresse

    adresse = bereinige_bitcoin_adresse(text)
    if not adresse:
        return {"status": "ungueltig"}
    try:
        typ, stufe = klassifiziere_adresse(adresse)
    except Exception:
        return {"status": "ungueltig"}
    return {"status": "ok", "address": adresse, "typ": typ, "stufe": stufe}


def bestand(
    *,
    eintraege: Iterable[Any],
    lade_bestand: Callable[[str], list[dict] | None],
    on_progress: Callable[[str], None] | None = None,
    raise_if_cancelled: Callable[[], None] | None = None,
) -> dict:
    """
    Zählt den offenen Bestand aller Wallets nach Expositionsstufe.

    Quelle ist derselbe UTXO-Cache, den die Wallet-Ansicht zeigt — kein
    Netzzugriff, keine Neuberechnung. ``stufen`` ist nach :data:`STUFEN`
    sortiert, ``liste`` nach Stufe, dann Betrag absteigend.
    """
    wallets = list(eintraege or [])
    gesamt = max(1, len(wallets))
    summen: dict[str, dict] = {
        stufe: {"stufe": stufe, "anzahl": 0, "sats": 0} for stufe in STUFEN
    }
    liste: list[dict] = []
    offen_anzahl = 0
    offen_sats = 0

    def brich() -> None:
        if raise_if_cancelled:
            raise_if_cancelled()

    for nummer, eintrag in enumerate(wallets, start=1):
        brich()
        name = str(getattr(eintrag, "display_name", "") or "")
        wallet_id = ""
        try:
            wallet_id = str(eintrag.wallet_id() or "")
        except Exception:
            wallet_id = ""
        if on_progress:
            on_progress(f"Prüfe {name or wallet_id} ({nummer}/{gesamt})…")
        try:
            roh = lade_bestand(eintrag.analyse_schluessel) or []
        except Exception:
            continue
        for utxo in roh:
            if not isinstance(utxo, dict) or utxo.get("spending_pending"):
                continue
            sats = int(utxo.get("value") or 0)
            adresse = str(utxo.get("address") or "")
            if adresse:
                try:
                    typ, stufe = klassifiziere_adresse(adresse)
                except Exception:
                    typ, stufe = "sonstiges", STUFE_UNKLAR
            else:
                # Ohne Adresse (etwa bare P2PK-Ausgabe) ist der Typ aus dem
                # Cache nicht rekonstruierbar — als unklar führen, nicht raten.
                typ, stufe = "ohne_adresse", STUFE_UNKLAR
            eintrag_summe = summen[stufe]
            eintrag_summe["anzahl"] += 1
            eintrag_summe["sats"] += sats
            if stufe == STUFE_OFFEN:
                offen_anzahl += 1
                offen_sats += sats
            liste.append({
                "wallet": name,
                "wallet_id": wallet_id,
                "address": adresse,
                "value_sats": sats,
                "typ": typ,
                "stufe": stufe,
                "txid": str(utxo.get("txid") or ""),
                "vout": utxo.get("vout"),
            })

    rang = {stufe: i for i, stufe in enumerate(STUFEN)}
    liste.sort(key=lambda e: (rang.get(e["stufe"], 99), -int(e["value_sats"] or 0)))
    weitere = max(0, len(liste) - LISTE_DECKEL)
    if on_progress:
        on_progress(
            f"{offen_anzahl} UTXO mit offenem Pubkey, {offen_sats} sats."
            if offen_anzahl else "Kein offener Pubkey im Bestand.",
        )
    return {
        "wallets": len(wallets),
        "gesamt_anzahl": len(liste),
        "gesamt_sats": sum(int(e["value_sats"] or 0) for e in liste),
        "offen_anzahl": offen_anzahl,
        "offen_sats": offen_sats,
        "stufen": [summen[stufe] for stufe in STUFEN],
        "liste": liste[:LISTE_DECKEL],
        "weitere": weitere,
    }
