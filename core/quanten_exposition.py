"""Quanten-Exposition: steht der Pubkey schon on-chain oder erst beim Ausgeben?

Ein Angreifer mit einem Quantenrechner (Shor) bricht secp256k1, sobald der
Pubkey sichtbar ist. Der Skript-Typ des *Outputs* entscheidet, ob das ab
Anlage der Fall ist oder erst in dem Moment, in dem ausgegeben wird:

- ``p2pk`` und bare ``multisig`` schreiben den Pubkey direkt in den Output.
- ``p2tr`` schreibt den x-only Output-Key — ebenfalls ein Pubkey.
- ``p2pkh``, ``p2sh``, ``p2wpkh``, ``p2wsh`` zeigen nur einen Hash; der
  Pubkey erscheint erst im Witness des Spends.

Der Bestand liest zusätzlich den vorhandenen Verlauf, ohne neue Netzabfrage.
Ein früherer Spend derselben Adresse stuft den heutigen UTXO auf
``schon_veroeffentlicht``. Das gilt für P2PKH und P2WPKH (der Pubkey steht im
Witness bzw. in der scriptSig), für P2SH (Nested SegWit, P2SH-Multisig: das
Redeem-Skript legt die Schlüssel offen) und für P2WSH (das Witness-Skript legt
alle Schlüssel offen). Ist der Wrapper nicht sicher bestimmbar (ein P2WSH in
einer Single-Sig-Wallet, ein P2SH in einer Wallet, die keines erzeugt), bleibt
es ``unklar`` (gelb), statt zu raten.

``latent``: Eine Hash-Adresse ohne früheren Spend, auf der mehr als ein UTXO
liegt. Der Pubkey ist noch verborgen, aber der erste Teil-Spend dieser Adresse
würde ihn für alle übrigen UTXOs offenlegen. Orange, zwischen Rot und Gelb.
Nur mit fertigem Verlauf: ohne ihn bliebe offen, ob schon ein Spend lief.

Fehlt die Verlaufsdatei, werden unbelegte Hash-UTXOs dieses Wallets
``nicht_geprueft``. Sonst gilt das nur für den Ausgang, dessen
Adresse noch nicht abgefragt wurde oder der im Verlauf fehlt. Ein
abgebrochener Lauf färbt nur die noch nicht abgefragten Adressen gelb.
Ein belegter früherer Spend bleibt ``schon_veroeffentlicht``, Taproot und
P2PK bleiben ``offen``.

Nichts hier heilt eine Adresse. Die Einordnung ist eine Auskunft, keine
Handlungsanweisung, und sie ersetzt keinen Audit. Adressen jenseits der
Suchlücke liegen nicht im Cache und fehlen deshalb auch hier.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable

from embit.script import address_to_scriptpubkey

STUFE_OFFEN = "offen"
STUFE_VEROEFFENTLICHT = "schon_veroeffentlicht"
STUFE_LATENT = "latent"
STUFE_NICHT_GEPRUEFT = "nicht_geprueft"
STUFE_UNKLAR = "unklar"
STUFE_BEIM_AUSGEBEN = "beim_ausgeben"

#: Rot zuerst, dann Orange (latent), Gelb, Grün zuletzt. Gleich dringliche
#: Stufen stehen nebeneinander; der Text der Zeile nennt den Grund.
STUFEN = (
    STUFE_OFFEN,
    STUFE_VEROEFFENTLICHT,
    STUFE_LATENT,
    STUFE_NICHT_GEPRUEFT,
    STUFE_UNKLAR,
    STUFE_BEIM_AUSGEBEN,
)

#: Hier legt ein normaler Spend den Pubkey offen: scriptSig (P2PKH), Witness
#: (P2WPKH), Redeem-Skript (P2SH: Nested SegWit, Multisig) oder Witness-Skript
#: (P2WSH: alle Schlüssel der Multisig).
TYPEN_PUBKEY_BEIM_SPEND = frozenset({"p2pkh", "p2wpkh", "p2sh", "p2wsh"})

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


def _utxos_je_adresse(utxos: list[dict]) -> dict[str, int]:
    """Wie viele offene UTXOs liegen auf jeder Adresse?"""
    zaehler: dict[str, int] = {}
    for utxo in utxos:
        adresse = str(utxo.get("address") or "").strip()
        if adresse:
            zaehler[adresse] = zaehler.get(adresse, 0) + 1
    return zaehler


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


def _verlauf_meta(verlauf: dict) -> dict:
    meta = verlauf.get("meta")
    return meta if isinstance(meta, dict) else {}


def _adressmenge(meta: dict, feld: str) -> set[str]:
    return {
        str(adresse).strip()
        for adresse in (meta.get(feld) or [])
        if str(adresse or "").strip()
    }


def vertrauens_adressen(meta: dict) -> set[str]:
    """Adressen, deren Verlaufsabfrage für die Karte zählt.

    Ein fertiger Lauf vertraut der geplanten Liste. Ein abgebrochener Lauf
    vertraut nur den Adressen, die schon abgefragt wurden.
    """
    if meta.get("incomplete"):
        return _adressmenge(meta, "scanned_addresses")
    return _adressmenge(meta, "planned_addresses")


def historie_luecke(utxos: list[dict], verlauf: dict | None) -> bool:
    """
    Gilt der Verlauf für kein UTXO dieses Wallets?

    Nur ohne Datei. Ein Wallet ohne UTXO hat keine Lücke. Fehlende einzelne
    Ausgänge entscheidet :func:`ausgang_ungeprueft`.
    """
    if not utxos:
        return False
    return not isinstance(verlauf, dict)


def ausgang_ungeprueft(
    utxo: dict, eintraege: list[dict], vertraut: set[str],
) -> bool:
    """Dieser Ausgang wurde nicht abgefragt oder steht nicht im Verlauf."""
    if _outpoint(utxo) not in {_outpoint(eintrag) for eintrag in eintraege}:
        return True
    adresse = str(utxo.get("address") or "").strip()
    return bool(adresse and adresse not in vertraut)


def wrapper_sicher(typ: str, eintrag: Any = None) -> bool:
    """
    Legt ein Spend dieser Adresse in diesem Wallet sicher einen Pubkey offen?

    P2PKH und P2WPKH ja. P2SH und P2WSH nur, wenn das Wallet solche Skripte
    erzeugt: P2WSH nur bei Multisig, P2SH bei Multisig und Nested SegWit.
    Nur ein ausdrücklicher Widerspruch macht es unsicher; fehlt die Angabe
    am Eintrag, zählt die Adresse allein.
    """
    if typ == "p2wsh":
        return getattr(eintrag, "is_multisig", None) is not False
    if typ == "p2sh":
        if getattr(eintrag, "is_multisig", None):
            return True
        art = str(getattr(eintrag, "script_type", "") or "").lower()
        return art not in ("legacy", "segwit", "taproot")
    return True


def stufe_mit_historie(
    typ: str,
    skript_stufe: str,
    adresse: str,
    *,
    frueher_ausgegeben: set[str],
    luecke: bool,
    sicher: bool = True,
    auf_adresse: int = 1,
) -> str:
    """
    Skript-Stufe, danach Verlauf.

    Ein früherer Spend macht den UTXO rot (``schon_veroeffentlicht``), bei
    unsicherem Wrapper gelb (``unklar``). Ohne Spend und mit fertigem Verlauf
    ist eine Adresse mit mehr als einem UTXO ``latent``.
    """
    if skript_stufe != STUFE_BEIM_AUSGEBEN:
        return skript_stufe
    if typ not in TYPEN_PUBKEY_BEIM_SPEND:
        return skript_stufe
    if adresse in frueher_ausgegeben:
        return STUFE_VEROEFFENTLICHT if sicher else STUFE_UNKLAR
    if luecke:
        return STUFE_NICHT_GEPRUEFT
    if int(auf_adresse) >= 2:
        return STUFE_LATENT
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
    on_progress: Callable[[str], None] | None = None,
    raise_if_cancelled: Callable[[], None] | None = None,
    deckel: int | None = LISTE_DECKEL,
) -> dict:
    """
    Zählt den offenen Bestand aller Wallets nach Expositionsstufe.

    Quelle sind UTXO-Cache und, wo vorhanden, der Verlauf. Kein Netzzugriff.
    ``historie_offen`` ist wahr, sobald ein Wallet keine brauchbare
    Verlaufsdatei hat oder ein einzelner Ausgang darin fehlt.
    ``stufen`` folgt :data:`STUFEN`. ``gruppen`` fasst die UTXOs je Wallet und
    Adresse zusammen (schlechteste Stufe, Summe, Anzahl, ``utxos``), sortiert
    nach Stufe, dann Summe; ``liste`` ist dieselbe Auswahl als flache Liste.
    *deckel* zählt Adressgruppen (Standard :data:`LISTE_DECKEL`); ``None``
    liefert alle — der PSBT-Umzug rechnet seine roten UTXOs damit selbst nach.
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
        verlauf_eintraege = []
        geplant: set[str] = set()
        if isinstance(verlauf, dict):
            verlauf_eintraege = [
                zeile for zeile in (verlauf.get("eintraege") or [])
                if isinstance(zeile, dict)
            ]
            geplant = vertrauens_adressen(_verlauf_meta(verlauf))
        datei_luecke = historie_luecke(roh, verlauf)
        if datei_luecke:
            historie_offen = True
        frueher = adressen_mit_frueherem_spend(roh, verlauf_eintraege)
        je_adresse = _utxos_je_adresse(roh)
        for utxo in roh:
            luecke = datei_luecke or ausgang_ungeprueft(
                utxo, verlauf_eintraege, geplant,
            )
            sats = int(utxo.get("value") or 0)
            adresse = str(utxo.get("address") or "")
            typ, skript_stufe = _typ_und_stufe(adresse)
            stufe = stufe_mit_historie(
                typ, skript_stufe, adresse.strip(),
                frueher_ausgegeben=frueher, luecke=luecke,
                sicher=wrapper_sicher(typ, eintrag),
                auf_adresse=je_adresse.get(adresse.strip(), 1),
            )
            if stufe == STUFE_NICHT_GEPRUEFT:
                historie_offen = True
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
    alle_gruppen = _gruppiere_nach_adresse(liste, rang)
    grenze = len(alle_gruppen) if deckel is None else int(deckel)
    gruppen = alle_gruppen[:grenze]
    sichtbar = [u for g in gruppen for u in g["utxos"]]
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
        #: Die UTXOs der angezeigten Adressgruppen, gleiche Reihenfolge.
        "liste": sichtbar,
        "weitere": len(liste) - len(sichtbar),
        #: Eine Gruppe je (Wallet, Adresse); bei „Adressweise“ genau eine PSBT.
        "gruppen": gruppen,
        "gruppen_gesamt": len(alle_gruppen),
        "gruppen_weitere": max(0, len(alle_gruppen) - len(gruppen)),
    }


def _gruppiere_nach_adresse(liste: list[dict], rang: dict[str, int]) -> list[dict]:
    """
    Fasst die UTXOs je (Wallet, Adresse) zusammen.

    Kopfzeile: schlechteste Stufe der UTXOs, Summe, Anzahl. Ein Ausgang ohne
    Adresse (bare P2PK) bleibt eine Gruppe für sich. Die UTXOs einer Gruppe
    stehen nach Betrag absteigend, die Gruppen nach Stufe, dann Summe.
    """
    gruppen: dict[tuple, dict] = {}
    for utxo in liste:
        adresse = str(utxo.get("address") or "").strip()
        schluessel = (
            (utxo["wallet_id"], adresse) if adresse
            else (utxo["wallet_id"], "", utxo["txid"], utxo["vout"])
        )
        gruppe = gruppen.get(schluessel)
        if gruppe is None:
            gruppe = gruppen[schluessel] = {
                "wallet": utxo["wallet"],
                "wallet_id": utxo["wallet_id"],
                "address": adresse,
                "typ": utxo["typ"],
                "stufe": utxo["stufe"],
                "sats": 0,
                "anzahl": 0,
                "utxos": [],
            }
        gruppe["utxos"].append(utxo)
        gruppe["anzahl"] += 1
        gruppe["sats"] += int(utxo["value_sats"] or 0)
        if rang.get(utxo["stufe"], 99) < rang.get(gruppe["stufe"], 99):
            gruppe["stufe"] = utxo["stufe"]
    ergebnis = list(gruppen.values())
    for g in ergebnis:
        g["utxos"].sort(key=lambda e: -int(e["value_sats"] or 0))
    ergebnis.sort(key=lambda g: (rang.get(g["stufe"], 99), -g["sats"]))
    return ergebnis


def _verlauf_teile(
    utxos: list[dict], verlauf: dict | None,
) -> tuple[list[dict], set[str], bool]:
    eintraege: list[dict] = []
    vertraut: set[str] = set()
    if isinstance(verlauf, dict):
        eintraege = [
            zeile for zeile in (verlauf.get("eintraege") or [])
            if isinstance(zeile, dict)
        ]
        vertraut = vertrauens_adressen(_verlauf_meta(verlauf))
    return eintraege, vertraut, historie_luecke(utxos, verlauf)


def gelbe_adressen(utxos: list[dict] | None, verlauf: dict | None) -> list[str]:
    """Adressen der Ausgänge, die noch „nicht geprüft“ sind. Reihenfolge stabil."""
    roh = _offene_utxos(utxos)
    eintraege, vertraut, datei_luecke = _verlauf_teile(roh, verlauf)
    frueher = adressen_mit_frueherem_spend(roh, eintraege)
    je_adresse = _utxos_je_adresse(roh)
    gesehen: list[str] = []
    for utxo in roh:
        luecke = datei_luecke or ausgang_ungeprueft(utxo, eintraege, vertraut)
        adresse = str(utxo.get("address") or "").strip()
        typ, skript_stufe = _typ_und_stufe(adresse)
        stufe = stufe_mit_historie(
            typ, skript_stufe, adresse,
            frueher_ausgegeben=frueher, luecke=luecke,
            auf_adresse=je_adresse.get(adresse, 1),
        )
        if stufe == STUFE_NICHT_GEPRUEFT and adresse and adresse not in gesehen:
            gesehen.append(adresse)
    return gesehen


def schreibe_geklaerte_adresse(
    xpub: str,
    adresse: str,
    neu: list[dict],
    cache_dir,
) -> None:
    """Mischt die Historie einer Adresse in den Verlauf, ohne andere zu verwerfen.

    Ein fertiger Verlauf nimmt die Adresse in die geplante Liste auf.
    Ein abgebrochener Lauf merkt sie nur als schon abgefragt.
    """
    from pathlib import Path

    from core.wallet_sync_engine import _markiere_staub
    from core.xpub_cache import (
        _merge_verlauf_eintraege,
        load_xpub_verlauf_cache,
        load_xpub_verlauf_scan_meta,
        save_xpub_verlauf_cache,
    )

    ziel = str(adresse or "").strip()
    if not ziel:
        return
    frisch: list[dict] = []
    for eintrag in neu or []:
        if not isinstance(eintrag, dict):
            continue
        zeile = dict(eintrag)
        zeile["address"] = ziel
        frisch.append(zeile)
    wurzel = Path(cache_dir)
    alt = load_xpub_verlauf_cache(xpub, wurzel) or []
    meta = load_xpub_verlauf_scan_meta(xpub, wurzel)
    eintraege = _merge_verlauf_eintraege(alt, frisch)
    _markiere_staub(eintraege)
    if meta.get("incomplete"):
        gescannt = set(meta.get("scanned_addresses") or [])
        gescannt.add(ziel)
        save_xpub_verlauf_cache(
            xpub,
            eintraege,
            wurzel,
            scanned_addresses=sorted(gescannt),
            incomplete=True,
        )
        return
    geplant = set(meta.get("planned_addresses") or [])
    geplant.add(ziel)
    save_xpub_verlauf_cache(
        xpub,
        eintraege,
        wurzel,
        planned_addresses=sorted(geplant),
        scanned_addresses=[],
        incomplete=False,
    )
