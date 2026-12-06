"""Quanten-Exposition: steht der Pubkey schon on-chain oder erst beim Ausgeben?

Ein Angreifer mit einem Quantenrechner (Shor) bricht secp256k1, sobald der
Pubkey sichtbar ist. Der Skript-Typ des *Outputs* entscheidet, ob das ab
Anlage der Fall ist oder erst in dem Moment, in dem ausgegeben wird:

- ``p2pk`` und bare ``multisig`` schreiben den Pubkey direkt in den Output.
- ``p2tr`` schreibt den x-only Output-Key — ebenfalls ein Pubkey.
- ``p2pkh``, ``p2sh``, ``p2wpkh``, ``p2wsh`` zeigen nur einen Hash; der
  Pubkey erscheint erst im Witness des Spends.

Der Bestand liest zusätzlich den vorhandenen Verlauf, ohne neue Netzabfrage.
Ein früherer Spend derselben P2PKH- oder P2WPKH-Adresse stuft den heutigen
UTXO auf ``schon_veroeffentlicht``. P2SH und P2WSH bleiben ``beim_ausgeben``:
der Spend legt ein Skript offen, nicht zwingend einen einzelnen Pubkey.

Fehlt der Verlauf oder reicht er nicht, werden unbelegte P2PKH- und
P2WPKH-UTXOs dieses Wallets ``nicht_geprueft``. Ein belegter früherer Spend
bleibt ``schon_veroeffentlicht``, Taproot und P2PK bleiben ``offen``.

Nichts hier heilt eine Adresse. Die Einordnung ist eine Auskunft, keine
Handlungsanweisung, und sie ersetzt keinen Audit. Adressen jenseits der
Suchlücke liegen nicht im Cache und fehlen deshalb auch hier.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable

from embit.script import address_to_scriptpubkey

STUFE_OFFEN = "offen"
STUFE_VEROEFFENTLICHT = "schon_veroeffentlicht"
STUFE_NICHT_GEPRUEFT = "nicht_geprueft"
STUFE_UNKLAR = "unklar"
STUFE_BEIM_AUSGEBEN = "beim_ausgeben"

#: Rot zuerst, dann Gelb, Grün zuletzt. Gleich dringliche Stufen stehen
#: nebeneinander; der Text der Zeile nennt den Grund.
STUFEN = (
    STUFE_OFFEN,
    STUFE_VEROEFFENTLICHT,
    STUFE_NICHT_GEPRUEFT,
    STUFE_UNKLAR,
    STUFE_BEIM_AUSGEBEN,
)

#: Nur hier legt ein normaler Spend den Pubkey offen.
TYPEN_PUBKEY_BEIM_SPEND = frozenset({"p2pkh", "p2wpkh"})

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


def _outpoint(eintrag: dict) -> str:
    return (
        f"{str(eintrag.get('txid') or '').lower()}:"
        f"{int(eintrag.get('vout') or 0)}"
    )


def _offene_utxos(roh: list[dict] | None) -> list[dict]:
    return [
        utxo for utxo in (roh or [])
        if isinstance(utxo, dict) and not utxo.get("spending_pending")
    ]


def adressen_mit_frueherem_spend(
    utxos: list[dict], eintraege: list[dict],
) -> set[str]:
    """Adressen, deren Verlauf einen Spend eines anderen Outpoints kennt."""
    aktuell = {_outpoint(utxo) for utxo in utxos}
    treffer: set[str] = set()
    for eintrag in eintraege:
        if not isinstance(eintrag, dict) or not eintrag.get("spent"):
            continue
        adresse = str(eintrag.get("address") or "").strip()
        if not adresse or _outpoint(eintrag) in aktuell:
            continue
        treffer.add(adresse)
    return treffer


def historie_luecke(
    utxos: list[dict],
    verlauf: dict | None,
    ist_wechselgeld: Callable[[str], bool] | None = None,
) -> bool:
    """
    Reicht der vorhandene Verlauf nicht für die milden Stufen?

    Keine Datei, abgebrochener Lauf, heutiger UTXO nicht im Verlauf, Adresse
    nicht in der abgefragten Liste (auch das alte Format ohne diesen Stand)
    oder belegte Change-Kette ohne jeden Spend. Ein Wallet ohne UTXO hat
    keine Lücke.
    """
    if not utxos:
        return False
    if not isinstance(verlauf, dict):
        return True
    eintraege = [
        eintrag for eintrag in (verlauf.get("eintraege") or [])
        if isinstance(eintrag, dict)
    ]
    meta = verlauf.get("meta") if isinstance(verlauf.get("meta"), dict) else {}
    if meta.get("incomplete"):
        return True
    geplant = {
        str(adresse).strip()
        for adresse in (meta.get("planned_addresses") or [])
        if str(adresse or "").strip()
    }
    if not geplant:
        return True
    bekannt = {_outpoint(eintrag) for eintrag in eintraege}
    for utxo in utxos:
        if _outpoint(utxo) not in bekannt:
            return True
        adresse = str(utxo.get("address") or "").strip()
        if adresse and adresse not in geplant:
            return True
    if any(eintrag.get("spent") for eintrag in eintraege):
        return False
    if ist_wechselgeld is None:
        return False
    adressen = {
        str(utxo.get("address") or "").strip() for utxo in utxos
    }
    adressen.update(
        str(eintrag.get("address") or "").strip() for eintrag in eintraege
    )
    adressen.discard("")
    for adresse in adressen:
        try:
            if ist_wechselgeld(adresse):
                return True
        except Exception:
            continue
    return False


def stufe_mit_historie(
    typ: str,
    skript_stufe: str,
    adresse: str,
    *,
    frueher_ausgegeben: set[str],
    luecke: bool,
) -> str:
    """Skript-Stufe, danach Verlauf. P2SH und P2WSH bleiben mild."""
    if skript_stufe != STUFE_BEIM_AUSGEBEN:
        return skript_stufe
    if typ not in TYPEN_PUBKEY_BEIM_SPEND:
        return skript_stufe
    if adresse in frueher_ausgegeben:
        return STUFE_VEROEFFENTLICHT
    if luecke:
        return STUFE_NICHT_GEPRUEFT
    return skript_stufe


def _typ_und_stufe(adresse: str) -> tuple[str, str]:
    if not adresse:
        return "ohne_adresse", STUFE_UNKLAR
    try:
        return klassifiziere_adresse(adresse)
    except Exception:
        return "sonstiges", STUFE_UNKLAR


def bestand(
    *,
    eintraege: Iterable[Any],
    lade_bestand: Callable[[str], list[dict] | None],
    lade_verlauf: Callable[[str], dict | None] | None = None,
    ist_wechselgeld: Callable[[str, str], bool] | None = None,
    on_progress: Callable[[str], None] | None = None,
    raise_if_cancelled: Callable[[], None] | None = None,
) -> dict:
    """
    Zählt den offenen Bestand aller Wallets nach Expositionsstufe.

    Quelle sind UTXO-Cache und, wo vorhanden, der Verlauf. Kein Netzzugriff.
    ``historie_offen`` ist wahr, sobald ein Wallet die Daumenregeln trifft.
    ``stufen`` folgt :data:`STUFEN`, ``liste`` der Stufe, dann dem Betrag.
    """
    wallets = list(eintraege or [])
    gesamt = max(1, len(wallets))
    summen: dict[str, dict] = {
        stufe: {"stufe": stufe, "anzahl": 0, "sats": 0} for stufe in STUFEN
    }
    liste: list[dict] = []
    offen_anzahl = 0
    offen_sats = 0
    historie_offen = False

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
        schluessel = str(getattr(eintrag, "analyse_schluessel", "") or "")
        if on_progress:
            on_progress(f"Prüfe {name or wallet_id} ({nummer}/{gesamt})…")
        try:
            roh = _offene_utxos(lade_bestand(schluessel))
        except Exception:
            continue
        verlauf = None
        if lade_verlauf is not None:
            try:
                verlauf = lade_verlauf(schluessel)
            except Exception:
                verlauf = None
        wechsel = None
        if ist_wechselgeld is not None:
            def wechsel(adresse: str, _schluessel: str = schluessel) -> bool:
                return bool(ist_wechselgeld(_schluessel, adresse))
        verlauf_eintraege = []
        if isinstance(verlauf, dict):
            verlauf_eintraege = [
                zeile for zeile in (verlauf.get("eintraege") or [])
                if isinstance(zeile, dict)
            ]
        luecke = historie_luecke(roh, verlauf, wechsel)
        if luecke:
            historie_offen = True
        frueher = adressen_mit_frueherem_spend(roh, verlauf_eintraege)
        for utxo in roh:
            sats = int(utxo.get("value") or 0)
            adresse = str(utxo.get("address") or "")
            typ, skript_stufe = _typ_und_stufe(adresse)
            stufe = stufe_mit_historie(
                typ, skript_stufe, adresse.strip(),
                frueher_ausgegeben=frueher, luecke=luecke,
            )
            summen[stufe]["anzahl"] += 1
            summen[stufe]["sats"] += sats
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
        "historie_offen": historie_offen,
        "stufen": [summen[stufe] for stufe in STUFEN],
        "liste": liste[:LISTE_DECKEL],
        "weitere": weitere,
    }
