"""
Bericht Sat-Geschichte: markierte Börsen-Einzahlungen mit walletbezogenem FiFo.

Keine Steuerberatung. V1: Veräußerungszeit = Chain-Zeit der Einzahlung;
Personendaten aus Einstellungen (Default: Donald Duck / Entenhausen).
On-Chain ergänzt Börsenhistorien und Kaufbelege, ersetzt sie nicht.
"""
from __future__ import annotations

import csv
import io
from datetime import datetime
from pathlib import Path
from typing import Mapping

from core import xpub_cache
from core import tax as tax_mod

#: Default-Platzhalter (Entenhausen), bis der Nutzer eigene Daten speichert.
#: Felder in _PERSON_OPTIONAL bleiben bei leerer .env leer (kein Fake-Default).
STEUER_PERSON = {
    "name": "Donald Duck",
    "steuernummer": "0/8/15",
    "anschrift": "Entenhausen",
    "email": "",
    "finanzamt": "",
    "finanzamt_anschrift": "",
    "sachbearbeiter": "",
}

_PERSON_ENV = {
    "name": "STEUER_PERSON_NAME",
    "steuernummer": "STEUER_PERSON_STEUERNUMMER",
    "anschrift": "STEUER_PERSON_ANSCHRIFT",
    "email": "STEUER_PERSON_EMAIL",
    "finanzamt": "STEUER_PERSON_FINANZAMT",
    "finanzamt_anschrift": "STEUER_PERSON_FINANZAMT_ANSCHRIFT",
    "sachbearbeiter": "STEUER_PERSON_SACHBEARBEITER",
}

#: Kein Donald-Duck-Fallback — nur anzeigen, wenn gesetzt.
_PERSON_OPTIONAL = frozenset({
    "email", "finanzamt", "finanzamt_anschrift", "sachbearbeiter",
})


def lese_steuer_person(werte: Mapping[str, str] | None = None) -> dict[str, str]:
    """
    Persönliche Daten für Berichte aus der .env, sonst Donald-Duck-Defaults.

    Leere Env-Werte fallen auf den jeweiligen Default zurück (nicht auf leer),
    außer den optionalen Feldern (E-Mail, Finanzamt, …) — die bleiben leer.
    """
    w = werte or {}
    out: dict[str, str] = {}
    for feld, env_key in _PERSON_ENV.items():
        roh = str(w.get(env_key) or "").strip()
        if roh:
            out[feld] = roh
        elif feld in _PERSON_OPTIONAL:
            out[feld] = ""
        else:
            out[feld] = str(STEUER_PERSON.get(feld) or "")
    return out

HINWEIS_SELBSTANZEIGE = (
    "Diese Unterlage ist ein Bericht zur Sat-Geschichte (On-Chain) und dient "
    "der Dokumentation von Zu- und Abflüssen. Sie ist keine Steuerberatung. "
    "Vollständigkeit für den betroffenen Zeitraum und die betroffenen "
    "Vorgänge liegt in der Verantwortung des Nutzers."
)

HINWEIS_FIFO = (
    "Verwendungsreihenfolge: walletbezogenes FiFo (älteste Anschaffungslose "
    "zuerst), vereinfachend aus dem lokalen Verlauf. Markierte Vorgänge "
    "werden in zeitlicher Reihenfolge verbraucht; nicht markierte Abgänge "
    "gelten hier nicht als Veräußerung und verbrauchen keine Lose."
)

HINWEIS_VERAEUSSERUNGSZEIT = (
    "Als Veräußerungszeitpunkt gilt in dieser Fassung die Blockzeit der "
    "on-chain-Einzahlung an die Börse. Ein späterer Trade auf der Börse "
    "kann der wirtschaftlich maßgebliche Zeitpunkt sein — ggf. belegen."
)

HINWEIS_HYPOTHESE = (
    "Hypothese „Was wäre wenn“: markierte offene UTXOs werden fiktiv zum "
    "Stichtag (Jahresende des Steuerjahres, bzw. heute wenn das Jahr noch "
    "läuft) als veräußert angenommen. Das ist keine tatsächliche Ausgabe — "
    "nur eine Durchrechnung der Haltedauer."
)

HINWEIS_BOERSE = (
    "Börsenbeleg: bestätigte Auszahlungen sind per FIFO je Börsenkonto bis "
    "zum Kauf oder zur Einzahlung zurückgerechnet. Die On-Chain-Anschaffung "
    "bleibt stehen. Wo die Historie nicht reicht, bleibt der Rest nur on-chain."
)


def hypothese_stichtag(jahr: int, *, jetzt: datetime | None = None) -> datetime:
    """Fiktive Veräußerungszeit für offene UTXOs."""
    jetzt = jetzt or datetime.now()
    if jahr < jetzt.year:
        return datetime(jahr, 12, 31, 23, 59, 59)
    if jahr > jetzt.year:
        return datetime(jahr, 12, 31, 23, 59, 59)
    return jetzt


def _utxo_schluessel(txid: str, vout: int) -> str:
    return f"utxo:{_norm_txid(txid)}:{int(vout)}"


def _parse_utxo_schluessel(wert: str) -> tuple[str, int] | None:
    text = (wert or "").strip()
    if text.startswith("utxo:"):
        text = text[5:]
    if ":" not in text:
        return None
    txid, _, rest = text.partition(":")
    try:
        return _norm_txid(txid), int(rest)
    except (TypeError, ValueError):
        return None


def _norm_txid(txid: str, *, strict: bool = False) -> str:
    """
    Kanonische 64-Hex-TxID.

    Akzeptiert auch ``txid:vout`` / ``utxo:txid:vout`` (Outpoint) — nur der
    Tx-Teil zählt. *strict=False*: ungültig → ``""``; *strict=True*: ValueError.
    """
    text = (txid or "").strip()
    if not text:
        return ""
    if text.lower().startswith("utxo:"):
        text = text[5:].strip()
    # Outpoint txid:vout → nur TxID (Report-Filter / Copy-Paste aus Liste)
    if ":" in text:
        links, _, rechts = text.partition(":")
        if rechts.isdigit() or (rechts and rechts.lstrip("-").isdigit()):
            text = links.strip()
    try:
        return xpub_cache._normalize_txid(text)
    except ValueError:
        if strict:
            raise
        return ""


def _wallet_name(utxo: dict, wallet) -> str:
    adresse = utxo.get("address") or ""
    if wallet:
        name = wallet.resolve_address(adresse)
        if name:
            return name
    return "unbekannt"


def _anschaffung_los(
    utxo: dict,
    immutable_cache_dir: Path | None,
    *,
    anschaffung: str = tax_mod.STANDARD_ANSCHAFFUNG,
) -> tuple[datetime | None, str, bool, str, bool]:
    """
    (zeit, grundlage, untergrenze, externe_adresse_oder_leer, buendel).

    *buendel*: Datum ist die Blockzeit einer Tx mit gebündelten oder
    unauflösbaren Eingängen (Obergrenze, nie zu alt).
    """
    ingress = None
    if immutable_cache_dir:
        ingress = xpub_cache.load_utxo_ingress_cache(
            utxo.get("txid", ""), int(utxo.get("vout", 0)), immutable_cache_dir
        )
    from core import trace_cache

    kopf = trace_cache.kopf(
        utxo.get("txid", ""), int(utxo.get("vout", 0)), immutable_cache_dir,
    ) if immutable_cache_dir else None
    herkunft_voll = bool(kopf and kopf.get("vollstaendig") and not kopf.get("veraltet"))
    zeit, grundlage, untergrenze, _fb = tax_mod._anschaffung(
        utxo, ingress, anschaffung=anschaffung,
        herkunft_vollstaendig=herkunft_voll,
    )
    ext_addr = ""
    if ingress:
        if (
            tax_mod.parse_anschaffung(anschaffung) == tax_mod.ANSCHAFFUNG_AELTESTE
            and herkunft_voll
        ):
            ext_addr = str(
                ingress.get("external_oldest_address")
                or ingress.get("external_address")
                or ""
            )
        else:
            ext_addr = str(ingress.get("external_address") or "")
    buendel = bool(
        ingress
        and grundlage == tax_mod.GRUNDLAGE_HERKUNFT
        and not untergrenze
        and ingress.get("external_buendel_obergrenze")
    )
    return zeit, grundlage, untergrenze, ext_addr, buendel


def _baue_lose(
    utxos: list[dict],
    wallet,
    immutable_cache_dir: Path | None,
    *,
    anschaffung: str = tax_mod.STANDARD_ANSCHAFFUNG,
) -> dict[str, list[dict]]:
    """
    Anschaffungslose je Wallet, FiFo-bereit (älteste zuerst).

    Jeder Verlaufs-/UTXO-Eintrag ist ein Empfang = ein Los zur Anschaffungszeit.
    """
    lose: dict[str, list[dict]] = {}
    for utxo in utxos:
        zeit, grundlage, untergrenze, ext_addr, buendel = _anschaffung_los(
            utxo, immutable_cache_dir, anschaffung=anschaffung,
        )
        if zeit is None:
            continue
        name = _wallet_name(utxo, wallet)
        sats = int(utxo.get("value", 0))
        if sats <= 0:
            continue
        lose.setdefault(name, []).append({
            "wallet": name,
            "txid": _norm_txid(utxo.get("txid", "")),
            "vout": int(utxo.get("vout", 0)),
            "address": utxo.get("address") or "",
            "external_address": ext_addr,
            "anschaffung": zeit,
            "sats": sats,
            "rest": sats,
            "grundlage": grundlage,
            "untergrenze": untergrenze,
            "buendel": buendel,
        })
    for name in lose:
        lose[name].sort(key=lambda L: (L["anschaffung"], L["txid"], L["vout"]))
    return lose


def _netto_und_eigen(
    utxos: list[dict],
) -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
    netto, zurueck = tax_mod._abgang_je_transaktion(utxos)
    eingesetzt: dict[str, int] = {}
    for utxo in utxos:
        spender = utxo.get("spent_txid")
        if utxo.get("spent") and spender:
            eingesetzt[spender] = eingesetzt.get(spender, 0) + int(
                utxo.get("value", 0)
            )
    return netto, zurueck, eingesetzt


def _nach_spender(utxos: list[dict]) -> dict[str, list[dict]]:
    """
    Einträge je ausgebender Tx (normalisierte ``spent_txid``), Reihenfolge
    wie in *utxos*. Die Kandidatenliste fragt je Abfluss nach seinen Inputs;
    ohne Index ist das Abflüsse × Einträge (bei ~20 000 Verlaufszeilen
    Minuten statt Sekunden).
    """
    index: dict[str, list[dict]] = {}
    for utxo in utxos:
        index.setdefault(_norm_txid(utxo.get("spent_txid", "")), []).append(utxo)
    return index


def _inputs_fuer_txid(
    utxos: list[dict], txid: str, wallet,
    index: dict[str, list[dict]] | None = None,
) -> list[dict]:
    ziel = _norm_txid(txid)
    inputs = []
    for utxo in (utxos if index is None else index.get(ziel, [])):
        if not utxo.get("spent"):
            continue
        if _norm_txid(utxo.get("spent_txid", "")) != ziel:
            continue
        inputs.append({
            "txid": _norm_txid(utxo.get("txid", "")),
            "vout": int(utxo.get("vout", 0)),
            "address": utxo.get("address") or "",
            "wallet": _wallet_name(utxo, wallet),
            "value_sats": int(utxo.get("value", 0)),
            "spent_time_ts": utxo.get("spent_time_ts"),
        })
    inputs.sort(key=lambda i: (i["wallet"], i["txid"], i["vout"]))
    return inputs


def _abfluss_zeit(
    utxos: list[dict], spender: str,
    index: dict[str, list[dict]] | None = None,
) -> datetime | None:
    stempel = None
    ziel = _norm_txid(spender)
    for utxo in (utxos if index is None else index.get(ziel, [])):
        if _norm_txid(utxo.get("spent_txid", "")) != ziel:
            continue
        ts = utxo.get("spent_time_ts")
        if ts and (stempel is None or int(ts) < stempel):
            stempel = int(ts)
    if stempel is None:
        return None
    try:
        return datetime.fromtimestamp(stempel)
    except (ValueError, OSError, OverflowError):
        return None


def _wallet_anteile(
    utxos: list[dict], spender: str, wallet
) -> dict[str, int]:
    """Einsatz je Wallet in der ausgebenden Tx."""
    ziel = _norm_txid(spender)
    anteile: dict[str, int] = {}
    for utxo in utxos:
        if _norm_txid(utxo.get("spent_txid", "")) != ziel:
            continue
        name = _wallet_name(utxo, wallet)
        anteile[name] = anteile.get(name, 0) + int(utxo.get("value", 0))
    return anteile


def _offene_utxos(utxos: list[dict]) -> list[dict]:
    """Unspent Einträge — für Hypothese „Was wäre wenn ich die ausgebe“."""
    offen = []
    gesehen: set[str] = set()
    for utxo in utxos:
        if utxo.get("spent"):
            continue
        sats = int(utxo.get("value", 0) or 0)
        if sats <= 0:
            continue
        txid = _norm_txid(utxo.get("txid", ""))
        if not txid:
            continue
        vout = int(utxo.get("vout", 0))
        key = f"{txid}:{vout}"
        if key in gesehen:
            continue
        gesehen.add(key)
        offen.append(utxo)
    return offen


def _hypothese_utxo_kandidaten(
    utxos: list[dict],
    jahr: int,
    *,
    wallet=None,
    immutable_cache_dir: Path | None = None,
) -> list[dict]:
    stichtag = hypothese_stichtag(jahr)
    liste = []
    for utxo in _offene_utxos(utxos):
        zeit, grundlage, untergrenze, ext_addr, buendel = _anschaffung_los(
            utxo, immutable_cache_dir
        )
        txid = _norm_txid(utxo.get("txid", ""))
        vout = int(utxo.get("vout", 0))
        name = _wallet_name(utxo, wallet)
        sats = int(utxo.get("value", 0))
        anschaffung = ""
        if zeit is not None:
            anschaffung = zeit.strftime("%d.%m.%Y")
        liste.append({
            "id": _utxo_schluessel(txid, vout),
            "txid": txid,
            "vout": vout,
            "address": utxo.get("address") or "",
            "wallet": name,
            "value_sats": sats,
            "anschaffung_datum": anschaffung,
            "external_address": ext_addr,
            "grundlage": tax_mod._grundlage_label(grundlage, untergrenze, buendel=buendel)
            if zeit is not None else "unbekannt",
            "stichtag": stichtag.strftime("%d.%m.%Y"),
            "stichtag_ts": int(stichtag.timestamp()),
            "hypothese": True,
            "ausgewaehlt": False,
        })
    liste.sort(key=lambda k: (
        -(k["value_sats"] or 0), k["wallet"], k["txid"], k["vout"],
    ))
    return liste


def _verlauf_ueberblick(utxos: list[dict], jahr: int) -> dict:
    """Kurzstatistik, ob/wieviel Verlaufsdaten im Jahr stecken."""
    jahresbeginn = datetime(jahr, 1, 1)
    jahresende = datetime(jahr, 12, 31, 23, 59, 59)
    empfang = 0
    abgang = 0
    hat_spent = False
    for utxo in utxos:
        if utxo.get("spent"):
            hat_spent = True
            wann = None
            ts = utxo.get("spent_time_ts")
            if ts:
                try:
                    wann = datetime.fromtimestamp(int(ts))
                except (ValueError, OSError, OverflowError):
                    wann = None
            if wann and jahresbeginn <= wann <= jahresende:
                abgang += 1
        status = utxo.get("status") or {}
        ts = status.get("block_time") or utxo.get("block_time")
        if ts:
            try:
                wann = datetime.fromtimestamp(int(ts))
            except (ValueError, OSError, OverflowError, TypeError):
                continue
            if jahresbeginn <= wann <= jahresende and not utxo.get("spent"):
                empfang += 1
            elif jahresbeginn <= wann <= jahresende:
                empfang += 1
    return {
        "vorhanden": hat_spent or any(
            not u.get("spent") and (u.get("status") or {}).get("block_time")
            for u in utxos
        ),
        "hat_ausgaben": hat_spent,
        "empfaenge_im_jahr": empfang,
        "abgaenge_im_jahr": abgang,
        "offen_utxos": len(_offene_utxos(utxos)),
    }


def kandidaten(
    utxos: list[dict],
    jahr: int,
    *,
    wallet=None,
    immutable_cache_dir: Path | None = None,
    txid: str | None = None,
) -> dict:
    """
    Auswahl für den Bericht Sat-Geschichte.

    *abfluesse*: Netto-Abgänge des Jahres (Verlauf).
    *utxos*: offene UTXOs als Hypothese „Was wäre wenn“.
    *verlauf*: Kurzüberblick, ob Verlaufsdaten da sind.
    """
    netto, zurueck, eingesetzt = _netto_und_eigen(utxos)
    jahresbeginn = datetime(jahr, 1, 1)
    jahresende = datetime(jahr, 12, 31, 23, 59, 59)
    hinweis_txid = ""
    if txid and str(txid).strip():
        # Nutzer-Filter: ungültige ID → ValueError (API → 400, kein 500).
        hinweis_txid = _norm_txid(str(txid).strip(), strict=True)

    liste = []
    je_spender = _nach_spender(utxos)
    for spender, betrag in sorted(netto.items(), key=lambda kv: kv[0]):
        wann = _abfluss_zeit(utxos, spender, je_spender)
        if wann is None or not (jahresbeginn <= wann <= jahresende):
            continue
        eigen = tax_mod._ist_eigenuebertrag(
            eingesetzt.get(spender, 0), betrag, zurueck.get(spender, 0),
        )
        if betrag <= 0 and not eigen:
            continue
        inputs = _inputs_fuer_txid(utxos, spender, wallet, je_spender)
        wallets = sorted({i["wallet"] for i in inputs})
        ausgewaehlt = bool(hinweis_txid and spender == hinweis_txid)
        liste.append({
            "id": spender,
            "txid": spender,
            "abgang_datum": wann.strftime("%d.%m.%Y"),
            "abgang_zeit": wann.strftime("%H:%M:%S"),
            "abgang_ts": int(wann.timestamp()),
            "netto_sats": max(0, betrag),
            "eigenuebertrag": eigen,
            "wallets": wallets,
            "input_count": len(inputs),
            "inputs": inputs if ausgewaehlt or hinweis_txid == spender else [],
            "ausgewaehlt": ausgewaehlt,
            "hypothese": False,
        })

    liste.sort(key=lambda k: k["abgang_ts"])
    hypothese = _hypothese_utxo_kandidaten(
        utxos, jahr, wallet=wallet, immutable_cache_dir=immutable_cache_dir,
    )
    return {
        "jahr": jahr,
        "txid_hinweis": hinweis_txid,
        "kandidaten": liste,
        "abfluesse": liste,
        "utxos": hypothese,
        "verlauf": _verlauf_ueberblick(utxos, jahr),
        "stichtag_hypothese": hypothese_stichtag(jahr).strftime("%d.%m.%Y"),
        "hinweise": [
            HINWEIS_SELBSTANZEIGE,
            tax_mod.HINWEIS_ONCHAIN,
            "Keine Vorauswahl: nur markierte Abflüsse bzw. Hypothese-UTXOs "
            "gehen in den Report.",
            HINWEIS_HYPOTHESE,
        ],
        "person": lese_steuer_person(),
    }


def _fifo_verbrauch(
    lose_wallet: list[dict],
    menge: int,
    veraeusserung: datetime,
    haltefrist_jahre: int,
) -> tuple[list[dict], int]:
    """Verbraucht *menge* sats FiFo. Liefert (lose_zeilen, ungedeckt)."""
    rest = menge
    zeilen = []
    for los in lose_wallet:
        if rest <= 0:
            break
        if los["rest"] <= 0:
            continue
        if los["anschaffung"] > veraeusserung:
            continue
        nehmen = min(los["rest"], rest)
        los["rest"] -= nehmen
        rest -= nehmen
        frist_ende, erfuellt, _neu = tax_mod.haltefrist_entscheidung(
            los["anschaffung"], veraeusserung, haltefrist_jahre, None,
        )
        zeilen.append({
            "wallet": los["wallet"],
            "anschaffung_datum": los["anschaffung"].strftime("%d.%m.%Y"),
            "anschaffung_zeit": los["anschaffung"].strftime("%H:%M:%S"),
            "anschaffung_ts": int(los["anschaffung"].timestamp()),
            "sats": nehmen,
            "address": los["address"],
            "external_address": los["external_address"],
            "lot_txid": los["txid"],
            "lot_vout": los["vout"],
            "grundlage": tax_mod._grundlage_label(
                los["grundlage"], los["untergrenze"],
                buendel=bool(los.get("buendel")),
            ),
            "haltedauer_tage": max(
                0, (veraeusserung - los["anschaffung"]).days
            ),
            "frist_erfuellt": erfuellt,
            "frist_ende": (
                frist_ende.strftime("%d.%m.%Y") if frist_ende else ""
            ),
        })
    return zeilen, rest


def _vorgang_aus_abfluss(
    *,
    wann: datetime,
    spender: str,
    betrag: int,
    eigen: bool,
    utxos: list[dict],
    lose: dict[str, list[dict]],
    wallet,
    haltefrist_jahre: int,
    luecken: list[str],
) -> dict:
    anteile = _wallet_anteile(utxos, spender, wallet)
    einsatz_summe = sum(anteile.values()) or 1
    alle_lose: list[dict] = []
    ungedeckt = 0
    verteilt = 0
    items = sorted(anteile.items(), key=lambda kv: -kv[1])
    for i, (wname, einsatz) in enumerate(items):
        if i < len(items) - 1:
            teil = int(betrag * einsatz / einsatz_summe)
        else:
            teil = betrag - verteilt
        verteilt += teil
        if teil <= 0:
            continue
        zeilen, rest = _fifo_verbrauch(
            lose.get(wname, []), teil, wann, haltefrist_jahre,
        )
        alle_lose.extend(zeilen)
        ungedeckt += rest
        if rest:
            luecken.append(
                f"Wallet {wname}: {rest} sats der Tx {_norm_txid(spender)} "
                f"ohne FiFo-Los (Verlauf/Herkunft unvollständig)."
            )
    if eigen:
        luecken.append(
            f"Tx {_norm_txid(spender)} wirkt wie Eigenübertrag "
            f"(Netto {betrag} sats) — bitte Auswahl prüfen."
        )
    juengstes = (
        max(alle_lose, key=lambda z: z["anschaffung_ts"]) if alle_lose else None
    )
    return {
        "txid": _norm_txid(spender),
        "hypothese": False,
        "abgang_datum": wann.strftime("%d.%m.%Y"),
        "abgang_zeit": wann.strftime("%H:%M:%S"),
        "netto_sats": betrag,
        "eigenuebertrag": eigen,
        "wallets": sorted(anteile.keys()),
        "inputs": _inputs_fuer_txid(utxos, spender, wallet),
        "lose": alle_lose,
        "ungedeckt_sats": ungedeckt,
        "summe_juengstes_anschaffung_datum": (
            juengstes["anschaffung_datum"] if juengstes else ""
        ),
        "summe_juengstes_anschaffung_zeit": (
            juengstes["anschaffung_zeit"] if juengstes else ""
        ),
        "summe_juengstes_quelle": (
            (juengstes.get("external_address") or juengstes.get("address") or "")
            if juengstes else ""
        ),
        "summe_alle_lose_frist_erfuellt": (
            all(z["frist_erfuellt"] for z in alle_lose) if alle_lose else False
        ),
    }


def _vorgang_aus_hypothese_utxo(
    utxo: dict,
    *,
    stichtag: datetime,
    wallet,
    immutable_cache_dir: Path | None,
    haltefrist_jahre: int,
    anschaffung: str = tax_mod.STANDARD_ANSCHAFFUNG,
) -> dict:
    """Ein offener UTXO als fiktive Veräußerung zum Stichtag (eigene Anschaffung)."""
    zeit, grundlage, untergrenze, ext_addr, buendel = _anschaffung_los(
        utxo, immutable_cache_dir, anschaffung=anschaffung,
    )
    sats = int(utxo.get("value", 0))
    name = _wallet_name(utxo, wallet)
    txid = _norm_txid(utxo.get("txid", ""))
    vout = int(utxo.get("vout", 0))
    alle_lose: list[dict] = []
    ungedeckt = sats
    if zeit is not None and zeit <= stichtag:
        frist_ende, erfuellt, _neu = tax_mod.haltefrist_entscheidung(
            zeit, stichtag, haltefrist_jahre, None,
        )
        alle_lose.append({
            "wallet": name,
            "anschaffung_datum": zeit.strftime("%d.%m.%Y"),
            "anschaffung_zeit": zeit.strftime("%H:%M:%S"),
            "anschaffung_ts": int(zeit.timestamp()),
            "sats": sats,
            "address": utxo.get("address") or "",
            "external_address": ext_addr,
            "lot_txid": txid,
            "lot_vout": vout,
            "grundlage": tax_mod._grundlage_label(grundlage, untergrenze, buendel=buendel),
            "haltedauer_tage": max(0, (stichtag - zeit).days),
            "frist_erfuellt": erfuellt,
            "frist_ende": frist_ende.strftime("%d.%m.%Y") if frist_ende else "",
        })
        ungedeckt = 0
    juengstes = alle_lose[0] if alle_lose else None
    return {
        "txid": _utxo_schluessel(txid, vout),
        "hypothese": True,
        "abgang_datum": stichtag.strftime("%d.%m.%Y"),
        "abgang_zeit": stichtag.strftime("%H:%M:%S"),
        "netto_sats": sats,
        "eigenuebertrag": False,
        "wallets": [name],
        "inputs": [{
            "txid": txid,
            "vout": vout,
            "address": utxo.get("address") or "",
            "wallet": name,
            "value_sats": sats,
            "spent_time_ts": int(stichtag.timestamp()),
        }],
        "lose": alle_lose,
        "ungedeckt_sats": ungedeckt,
        "summe_juengstes_anschaffung_datum": (
            juengstes["anschaffung_datum"] if juengstes else ""
        ),
        "summe_juengstes_anschaffung_zeit": (
            juengstes["anschaffung_zeit"] if juengstes else ""
        ),
        "summe_juengstes_quelle": (
            (juengstes.get("external_address") or juengstes.get("address") or "")
            if juengstes else ""
        ),
        "summe_alle_lose_frist_erfuellt": (
            all(z["frist_erfuellt"] for z in alle_lose) if alle_lose else False
        ),
    }


def _boerse_kontext(explizit):
    """Gespeicherte Börsenimporte, oder None wenn keine Historie da ist.

    ``False`` lädt nichts. Ein übergebenes Objekt wird unverändert genutzt.
    """
    if explizit is False:
        return None
    if explizit is not None:
        return explizit
    try:
        from core.boerse import speicher
        from core.boerse.overlay import BoerseKontext
        from core.paths import exchange_dir

        wurzel = exchange_dir()
        if not speicher.v2_slugs(wurzel):
            return None
        kontext = BoerseKontext(wurzel)
        kontext.lade()
        return kontext
    except Exception:
        return None


def _spur_baum(txid: str, vout: int, cache: Path | None):
    if cache is None or not txid:
        return None
    try:
        from core import trace_cache

        geladen = trace_cache.laden(txid, int(vout), cache)
    except (OSError, ValueError, TypeError):
        return None
    baum = (geladen or {}).get("baum") or {}
    if not baum.get("found") or not baum.get("root"):
        return None
    return baum


def _haenge_boerse_belege(
    vorgaenge: list[dict],
    *,
    cache: Path | None,
    haltefrist_jahre: int,
    kontext,
) -> bool:
    """Hängt Kaufzeilen an On-Chain-Lose. On-Chain-Felder bleiben."""
    if kontext is None:
        return False
    from core.boerse.bericht import los_als_zeile, lose_fuer_empfang

    getroffen = False
    for vg in vorgaenge:
        try:
            bezug = datetime.strptime(
                f"{vg.get('abgang_datum')} {vg.get('abgang_zeit')}",
                "%d.%m.%Y %H:%M:%S",
            )
        except (TypeError, ValueError):
            continue
        for los in vg.get("lose") or []:
            txid = str(los.get("lot_txid") or "")
            try:
                vout = int(los.get("lot_vout") or 0)
                sats = int(los.get("sats") or 0)
            except (TypeError, ValueError):
                continue
            try:
                direkt = kontext.lose_fuer_outpoint(txid, vout)
            except Exception:
                direkt = ()
            baum = None if direkt else _spur_baum(txid, vout, cache)
            try:
                roh = lose_fuer_empfang(txid, vout, sats, kontext, baum=baum)
            except Exception:
                roh = ()
            if not roh:
                continue
            zeilen = [
                los_als_zeile(
                    eintrag,
                    bezug=bezug,
                    haltefrist_jahre=haltefrist_jahre,
                    stichtag=None,
                    pnl=False,
                    kurs_am=None,
                )
                for eintrag in roh
            ]
            los["boerse_lose"] = zeilen
            los["boerse_erklaert_sats"] = sum(int(z["sats"]) for z in zeilen)
            getroffen = True
    return getroffen


def auswerten(
    utxos: list[dict],
    jahr: int,
    txids: list[str],
    *,
    haltefrist_jahre: int = 1,
    anschaffung: str = tax_mod.STANDARD_ANSCHAFFUNG,
    wallet=None,
    immutable_cache_dir: Path | None = None,
    utxo_keys: list[str] | None = None,
    boerse_kontext=None,
) -> dict:
    """
    Report für markierte Abfluss-TxIDs und/oder Hypothese-UTXOs.

    *utxo_keys*: ``txid:vout`` oder ``utxo:txid:vout`` — offene UTXOs,
    fiktiv zum Jahresende (bzw. heute) veräußert.

    *anschaffung*: wie ``tax.auswerten`` — ``juengste`` oder ``aelteste``.
    """
    modus = tax_mod.parse_anschaffung(anschaffung)
    gewaehlt = {_norm_txid(t) for t in txids if t and not str(t).startswith("utxo:")}
    # Auch irrtümlich in txids gelandete utxo:-Keys mitnehmen.
    roh_keys = list(utxo_keys or [])
    for t in txids or []:
        if str(t).startswith("utxo:"):
            roh_keys.append(str(t))
    hypothese_keys: list[tuple[str, int]] = []
    gesehen_h: set[str] = set()
    for roh in roh_keys:
        geparst = _parse_utxo_schluessel(roh)
        if not geparst:
            continue
        marke = f"{geparst[0]}:{geparst[1]}"
        if marke in gesehen_h:
            continue
        gesehen_h.add(marke)
        hypothese_keys.append(geparst)

    if not gewaehlt and not hypothese_keys:
        return {
            "jahr": jahr,
            "vorgaenge": [],
            "hinweise": [
                HINWEIS_SELBSTANZEIGE,
                tax_mod.HINWEIS_ONCHAIN,
                "Keine Transaktion und kein UTXO ausgewählt.",
            ],
            "person": lese_steuer_person(),
            "erstellt": datetime.now().strftime("%d.%m.%Y %H:%M"),
            "haltefrist_jahre": haltefrist_jahre,
            "methode": "FiFo (walletbezogen)",
        }

    netto, zurueck, eingesetzt = _netto_und_eigen(utxos)
    lose = _baue_lose(
        utxos, wallet, immutable_cache_dir, anschaffung=modus,
    )
    stichtag = hypothese_stichtag(jahr)

    vorgang_meta = []
    je_spender = _nach_spender(utxos) if gewaehlt else None
    for spender in gewaehlt:
        wann = _abfluss_zeit(utxos, spender, je_spender)
        if wann is None:
            continue
        betrag = netto.get(spender, 0)
        eigen = tax_mod._ist_eigenuebertrag(
            eingesetzt.get(spender, 0), betrag, zurueck.get(spender, 0),
        )
        vorgang_meta.append((wann, spender, max(0, betrag), eigen))
    vorgang_meta.sort(key=lambda x: x[0])

    vorgaenge = []
    hinweise = [
        HINWEIS_SELBSTANZEIGE,
        tax_mod.HINWEIS_ONCHAIN,
        HINWEIS_FIFO,
        HINWEIS_VERAEUSSERUNGSZEIT,
    ]
    if hypothese_keys:
        hinweise.append(HINWEIS_HYPOTHESE)
    luecken: list[str] = []

    for wann, spender, betrag, eigen in vorgang_meta:
        vorgaenge.append(_vorgang_aus_abfluss(
            wann=wann,
            spender=spender,
            betrag=betrag,
            eigen=eigen,
            utxos=utxos,
            lose=lose,
            wallet=wallet,
            haltefrist_jahre=haltefrist_jahre,
            luecken=luecken,
        ))

    index = {
        f"{_norm_txid(u.get('txid', ''))}:{int(u.get('vout', 0))}": u
        for u in _offene_utxos(utxos)
    }
    for txid, vout in sorted(hypothese_keys, key=lambda kv: kv):
        utxo = index.get(f"{txid}:{vout}")
        if utxo is None:
            luecken.append(
                f"Hypothese-UTXO {txid}:{vout} nicht (mehr) als offen gefunden."
            )
            continue
        vorgaenge.append(_vorgang_aus_hypothese_utxo(
            utxo,
            stichtag=stichtag,
            wallet=wallet,
            immutable_cache_dir=immutable_cache_dir,
            haltefrist_jahre=haltefrist_jahre,
            anschaffung=modus,
        ))

    if luecken:
        hinweise.extend(luecken)

    if _haenge_boerse_belege(
        vorgaenge,
        cache=immutable_cache_dir,
        haltefrist_jahre=haltefrist_jahre,
        kontext=_boerse_kontext(boerse_kontext),
    ):
        hinweise.append(HINWEIS_BOERSE)

    methode = "FiFo (walletbezogen)"
    if hypothese_keys and gewaehlt:
        methode = "FiFo (Abflüsse) + Hypothese offene UTXOs"
    elif hypothese_keys:
        methode = "Hypothese: offene UTXOs zum Stichtag"

    return {
        "jahr": jahr,
        "vorgaenge": vorgaenge,
        "hinweise": hinweise,
        "person": lese_steuer_person(),
        "erstellt": datetime.now().strftime("%d.%m.%Y %H:%M"),
        "haltefrist_jahre": haltefrist_jahre,
        "methode": methode,
        "ausgewaehlte_txids": sorted(gewaehlt),
        "ausgewaehlte_utxos": [
            f"{t}:{v}" for t, v in sorted(hypothese_keys)
        ],
        "stichtag_hypothese": stichtag.strftime("%d.%m.%Y"),
    }


def _btc(sats: int) -> str:
    return f"{sats / 1e8:.8f}".replace(".", ",")


def _wallet_namen_im_report(report: dict) -> list[str]:
    namen: list[str] = []
    for vg in report.get("vorgaenge") or []:
        namen.extend(vg.get("wallets") or [])
        for los in vg.get("lose") or []:
            namen.append(los.get("wallet") or "")
        for inp in vg.get("inputs") or []:
            namen.append(inp.get("wallet") or "")
    return namen


def _hat_boerse(report: dict) -> bool:
    return any(
        los.get("boerse_lose")
        for vg in report.get("vorgaenge") or []
        for los in vg.get("lose") or []
    )


def _fiat_de(wert: object) -> str:
    if wert is None or wert == "":
        return ""
    return str(wert).replace(".", ",")


def _boerse_art(zeile: dict) -> str:
    if zeile.get("hinweis") == "einzahlung_ohne_kaufpreis":
        return "Einzahlung ohne Kaufpreis"
    art = zeile.get("kauf_art")
    if art == "kauf":
        return "Kauf"
    if art == "btc_eingang":
        return "Einzahlung"
    return str(art or "")


def _deckungstext(los: dict) -> str:
    erklaert = int(los.get("boerse_erklaert_sats") or 0)
    gesamt = int(los.get("sats") or 0)
    return (
        f"Davon durch die Börsenhistorie erklärt: {_btc(erklaert)} BTC "
        f"von {_btc(gesamt)} BTC."
    )


def als_csv(report: dict, *, wallet_ersatz: str | None = None) -> bytes:
    puffer = io.StringIO()
    w = csv.writer(puffer, delimiter=";", quoting=csv.QUOTE_MINIMAL,
                   lineterminator="\r\n")
    person = report["person"]
    w.writerow(["Bericht Sat-Geschichte"])
    w.writerow(["Name", person.get("name") or ""])
    w.writerow(["Steuernummer", person.get("steuernummer") or ""])
    w.writerow(["Anschrift", person.get("anschrift") or ""])
    if person.get("email"):
        w.writerow(["E-Mail", person["email"]])
    if person.get("finanzamt"):
        w.writerow(["Finanzamt", person["finanzamt"]])
    if person.get("finanzamt_anschrift"):
        w.writerow(["Finanzamt Anschrift", person["finanzamt_anschrift"]])
    if person.get("sachbearbeiter"):
        w.writerow(["Sachbearbeiter", person["sachbearbeiter"]])
    w.writerow(["Steuerjahr", report["jahr"]])
    w.writerow(["Methode", report["methode"]])
    w.writerow(["Haltefrist Jahre", report["haltefrist_jahre"]])
    w.writerow(["Erstellt am", report["erstellt"]])
    w.writerow(["Quelle", "SatSage, lokale Blockchain-/Cache-Auswertung"])
    w.writerow([])
    for h in tax_mod.hinweise_fuer_bericht(
        report.get("hinweise"), _wallet_namen_im_report(report), wallet_ersatz,
    ):
        w.writerow(["Hinweis", h])
    w.writerow([])

    for vg in report["vorgaenge"]:
        w.writerow([
            (
                "Vorgang Hypothese-UTXO"
                if vg.get("hypothese")
                else "Vorgang Einzahl-/Veräußerungs-Tx"
            ),
            vg["txid"],
        ])
        w.writerow([
            "Stichtag" if vg.get("hypothese") else "Einzahlung/Abgang Datum",
            vg["abgang_datum"],
            "Uhrzeit", vg["abgang_zeit"],
            "Netto sats", vg["netto_sats"],
            "Netto BTC", _btc(vg["netto_sats"]),
        ])
        w.writerow([
            "Summenzeile: jüngstes FiFo-Anschaffungsdatum der verbrauchten Lose",
            vg["summe_juengstes_anschaffung_datum"],
            vg["summe_juengstes_anschaffung_zeit"],
            "Quelle/Adresse",
            vg["summe_juengstes_quelle"],
            "Alle Lose außerhalb Haltefrist",
            "ja" if vg["summe_alle_lose_frist_erfuellt"] else "nein",
        ])
        w.writerow([
            "FiFo-Los Anschaffung", "Uhrzeit", "Wallet", "Adresse Empfang",
            "Externe Quelle", "Betrag BTC", "Betrag sats", "Haltedauer Tage",
            "Frist erfüllt", "Grundlage", "Los-TxID", "Los-Output",
        ])
        for los in vg["lose"]:
            w.writerow([
                los["anschaffung_datum"], los["anschaffung_zeit"],
                tax_mod.wallet_fuer_bericht(los["wallet"], wallet_ersatz),
                los["address"], los["external_address"],
                _btc(los["sats"]), los["sats"], los["haltedauer_tage"],
                "ja" if los["frist_erfuellt"] else "nein",
                los["grundlage"], los["lot_txid"], los["lot_vout"],
            ])
        if any(los.get("boerse_lose") for los in vg["lose"]):
            w.writerow([
                "Börsenkauf", "Kaufdatum", "Uhrzeit", "Börse", "Art",
                "Betrag BTC", "Betrag sats", "Einzelkaufpreis", "Kaufkosten",
                "Währung", "On-Chain-Los", "Output",
            ])
            for los in vg["lose"]:
                for zeile in los.get("boerse_lose") or []:
                    w.writerow([
                        "Börsenkauf",
                        zeile.get("datum") or "",
                        zeile.get("zeit") or "",
                        zeile.get("boerse") or "",
                        _boerse_art(zeile),
                        _btc(int(zeile.get("sats") or 0)),
                        zeile.get("sats") or 0,
                        _fiat_de(zeile.get("einzelpreis")),
                        _fiat_de(zeile.get("kosten")),
                        zeile.get("waehrung") or "",
                        los["lot_txid"],
                        los["lot_vout"],
                    ])
                if los.get("boerse_lose"):
                    w.writerow([
                        "Börsenkauf Deckung",
                        _deckungstext(los),
                        los["lot_txid"],
                        los["lot_vout"],
                    ])
        if vg["inputs"]:
            w.writerow([
                "On-Chain-Inputs der Einzahl-Tx", "Wallet", "Adresse",
                "Betrag sats", "Input-TxID", "Output",
            ])
            for inp in vg["inputs"]:
                w.writerow([
                    "",
                    tax_mod.wallet_fuer_bericht(inp["wallet"], wallet_ersatz),
                    inp["address"], inp["value_sats"],
                    inp["txid"], inp["vout"],
                ])
        w.writerow([])

    return b"\xef\xbb\xbf" + puffer.getvalue().encode("utf-8")


def _css_str(text: str) -> str:
    """String für CSS ``content: "…"`` — keine HTML-Entities (brechen CSS)."""
    return (
        str(text or "")
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", " ")
        .replace("\r", " ")
        .replace("</", "<\\/")
    )


def als_html(
    report: dict,
    *,
    immutable_cache_dir: Path | str | None = None,
    theme: str | None = None,
    wallet_ersatz: str | None = None,
    lang: str | None = None,
) -> bytes:
    """HTML-Bericht; ``lang="en"`` liefert die englische Fassung."""
    from core import herkunft_bericht as hb

    person = report["person"]
    esc = tax_mod._html_escape
    theme_name = hb.normalize_bericht_theme(theme)
    vorgang_html = []
    # Hop-Ketten für alle FiFo-Lose (und Hypothese-UTXOs als Los).
    hop_eintraege: list[dict] = []
    gesehen: set[str] = set()
    for vg in report.get("vorgaenge") or []:
        for los in vg.get("lose") or []:
            key = f"{los.get('lot_txid')}:{los.get('lot_vout')}"
            if key in gesehen:
                continue
            gesehen.add(key)
            hop_eintraege.append({
                "txid": los.get("lot_txid") or "",
                "vout": los.get("lot_vout", 0),
                "wallet": los.get("wallet") or "",
                "address": los.get("address") or "",
                "value_sats": los.get("sats"),
            })
    hop_abschnitt = hb.abschnitt_hop_ketten(
        hop_eintraege,
        immutable_cache_dir=immutable_cache_dir,
        ueberschrift="Herkunftsnachweis (on-chain Hop-Kette der Lose)",
        wallet_ersatz=wallet_ersatz,
    )
    hop_css = hb.HOP_KETTE_CSS if hop_abschnitt else ""

    for vg in report["vorgaenge"]:
        los_zeilen = "".join(
            "<tr>"
            f"<td>{esc(los['anschaffung_datum'])} {esc(los['anschaffung_zeit'])}</td>"
            f"<td>{esc(tax_mod.wallet_fuer_bericht(los['wallet'], wallet_ersatz))}</td>"
            f"<td class='mono voll'>{esc(los['address'])}</td>"
            f"<td class='mono voll'>{esc(los['external_address'] or '—')}</td>"
            f"<td class='r mono'>{_btc(los['sats'])}</td>"
            f"<td class='r'>{los['haltedauer_tage']}</td>"
            f"<td>{'ja' if los['frist_erfuellt'] else '<b>nein</b>'}</td>"
            f"<td class='klein'>{esc(los['grundlage'])}</td>"
            f"<td class='mono voll'>{esc(los['lot_txid'])}:{los['lot_vout']}</td>"
            "</tr>"
            for los in vg["lose"]
        )
        input_zeilen = "".join(
            "<tr>"
            f"<td>{esc(tax_mod.wallet_fuer_bericht(i['wallet'], wallet_ersatz))}</td>"
            f"<td class='mono voll'>{esc(i['address'])}</td>"
            f"<td class='r'>{i['value_sats']}</td>"
            f"<td class='mono voll'>{esc(i['txid'])}:{i['vout']}</td>"
            "</tr>"
            for i in vg["inputs"]
        )
        titel = (
            "Hypothese: offener UTXO (fiktive Veräußerung)"
            if vg.get("hypothese")
            else "Einzahl-/Veräußerungs-Transaktion"
        )
        boerse_zeilen = "".join(
            "<tr>"
            f"<td>{esc(zeile.get('datum') or '')} {esc(zeile.get('zeit') or '')}</td>"
            f"<td>{esc(zeile.get('boerse') or '')}</td>"
            f"<td>{esc(_boerse_art(zeile))}</td>"
            f"<td class='r mono'>{_btc(int(zeile.get('sats') or 0))}</td>"
            f"<td class='r mono'>{esc(_fiat_de(zeile.get('einzelpreis')))}</td>"
            f"<td class='r mono'>{esc(_fiat_de(zeile.get('kosten')))}</td>"
            f"<td>{esc(zeile.get('waehrung') or '')}</td>"
            f"<td class='mono voll'>{esc(los['lot_txid'])}:{los['lot_vout']}</td>"
            "</tr>"
            for los in vg["lose"]
            for zeile in los.get("boerse_lose") or []
        )
        deckung = "".join(
            f"<li>{esc(_deckungstext(los))} "
            f"<span class='mono voll'>{esc(los['lot_txid'])}:{los['lot_vout']}</span></li>"
            for los in vg["lose"]
            if los.get("boerse_lose")
        )
        boerse_block = ""
        if boerse_zeilen:
            boerse_block = f"""
  <h3>Börsenkäufe (Börsenbeleg, FIFO je Konto)</h3>
  <p class="klein">Die On-Chain-Anschaffung oben bleibt unverändert.
  Die Tabelle nennt die Käufe und Einzahlungen, die diese Lose laut
  Börsenhistorie erklären.</p>
  <table>
    <thead><tr>
      <th>Kauf</th><th>Börse</th><th>Art</th><th class="r">BTC</th>
      <th class="r">Einzelkaufpreis</th><th class="r">Kaufkosten</th>
      <th>Währung</th><th>On-Chain-Los</th>
    </tr></thead>
    <tbody>{boerse_zeilen}</tbody>
  </table>
  <ul class="klein">{deckung}</ul>
"""
        vorgang_html.append(f"""
<section class="vorgang">
  <h2>{esc(titel)}</h2>
  <p class="mono voll">{esc(vg['txid'])}</p>
  <p>
    {"Stichtag" if vg.get("hypothese") else "Abgang"}
    {esc(vg['abgang_datum'])} {esc(vg['abgang_zeit'])} ·
    Netto {_btc(vg['netto_sats'])} BTC ({vg['netto_sats']} sats) ·
    Wallets: {esc(', '.join(tax_mod.wallets_fuer_bericht(vg['wallets'], wallet_ersatz) or ['—']))}
  </p>
  <p class="summe">
    <strong>Summenzeile (FiFo):</strong>
    Jüngstes Anschaffungsdatum der verbrauchten Lose:
    <strong>{esc(vg['summe_juengstes_anschaffung_datum'] or '—')}
    {esc(vg['summe_juengstes_anschaffung_zeit'])}</strong>
    · Quelle/Adresse:
    <span class="mono voll">{esc(vg['summe_juengstes_quelle'] or '—')}</span>
    · Alle Lose außerhalb Haltefrist:
    <strong>{'ja' if vg['summe_alle_lose_frist_erfuellt'] else 'nein'}</strong>
  </p>
  <h3>FiFo-Lose (Anschaffung → dieser Abgang)</h3>
  <table>
    <thead><tr>
      <th>Anschaffung</th><th>Wallet</th><th>Adresse Empfang</th>
      <th>Externe Quelle</th><th class="r">BTC</th><th class="r">Tage</th>
      <th>Frist</th><th>Grundlage</th><th>Los (Tx:vout)</th>
    </tr></thead>
    <tbody>{los_zeilen or '<tr><td colspan="9">Keine Lose zugeordnet.</td></tr>'}</tbody>
  </table>
  {boerse_block}
  <h3>On-Chain-Inputs dieser Einzahl-Tx</h3>
  <table>
    <thead><tr>
      <th>Wallet</th><th>Adresse</th><th class="r">sats</th><th>Outpoint</th>
    </tr></thead>
    <tbody>{input_zeilen or '<tr><td colspan="4">Keine Inputs im Cache.</td></tr>'}</tbody>
  </table>
</section>
""")

    hinweise = "".join(
        f"<li>{esc(h)}</li>"
        for h in tax_mod.hinweise_fuer_bericht(
            report.get("hinweise"),
            _wallet_namen_im_report(report),
            wallet_ersatz,
        )
    )
    kopf_teile = [
        person.get("name") or "",
        f"Steuernummer {person.get('steuernummer') or ''}",
        person.get("anschrift") or "",
    ]
    if person.get("email"):
        kopf_teile.append(person["email"])
    kopf_text = " · ".join(t for t in kopf_teile if t)
    fuss_text = (
        f"{person.get('name') or ''} · {person.get('steuernummer') or ''} · "
        f"Bericht Sat-Geschichte {report['jahr']}"
    )
    # CSS content: eigene Escapes — HTML-&quot; zerstört @page-Strings.
    kopf_css = _css_str(f"{kopf_text} · {report['erstellt']}")
    fuss_css = _css_str(fuss_text)

    theme_css = hb.BERICHT_THEME_CSS
    html = f"""<!DOCTYPE html>
<html lang="de" data-theme="{theme_name}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="{theme_name}">
<title>Bericht Sat-Geschichte {report['jahr']} — {esc(person.get('name') or '')}</title>
<style>
  {theme_css}
  body {{ font-family: Georgia, "Times New Roman", serif; color: var(--fg);
         max-width: 22cm; margin: 1.5cm auto; line-height: 1.45;
         padding: 0 12px; background: var(--bg); }}
  h1 {{ font-size: 18pt; margin: 0 0 6pt; color: var(--fg); }}
  h2 {{ font-size: 13pt; margin: 22pt 0 6pt; color: var(--fg); }}
  h3 {{ font-size: 11pt; margin: 14pt 0 4pt; color: var(--fg); }}
  .unter, .klein {{ color: var(--muted); font-size: 9pt; }}
  .summe {{ background: var(--panel); padding: 8pt 10pt;
            border-left: 3px solid var(--line); color: var(--fg); }}
  table {{ border-collapse: collapse; width: 100%; font-size: 8.5pt; margin: 6pt 0 12pt;
           color: var(--fg); }}
  th {{ text-align: left; border-bottom: 1.5px solid var(--line); padding: 3pt 5pt 3pt 0;
        font-size: 7.5pt; text-transform: uppercase; letter-spacing: .04em;
        color: var(--fg); }}
  td {{ border-bottom: 1px solid var(--line-soft); padding: 3pt 5pt 3pt 0;
        vertical-align: top; }}
  .r {{ text-align: right; }}
  .mono {{ font-family: "Courier New", Courier, monospace; }}
  .voll {{ word-break: break-all; overflow-wrap: anywhere; }}
  .stammdaten {{ margin: 0 0 16pt; font-size: 10pt; color: var(--fg); }}
  .stammdaten dt {{ font-weight: bold; float: left; width: 9em; clear: left; }}
  .stammdaten dd {{ margin: 0 0 2pt 9em; }}
  .hinweise {{ margin-top: 20pt; padding-top: 10pt; border-top: 1px solid var(--line);
               font-size: 8.5pt; color: var(--muted); }}
  .bildschirm-kopf {{
    font-size: 9pt; color: var(--muted); border-bottom: 1px solid var(--line-mid);
    padding-bottom: 6pt; margin-bottom: 12pt;
  }}
  .leer {{ padding: 16pt; background: var(--panel2); border: 1px solid var(--line-soft);
           color: var(--fg); }}
  {hop_css}
  @media print {{
    body {{ margin: 0; max-width: none; padding: 0; }}
    .vorgang {{ page-break-inside: avoid; }}
    .bildschirm-kopf {{ display: none; }}
    @page {{
      margin: 2cm 1.5cm 2.2cm 1.5cm;
      @top-center {{
        content: "{kopf_css}";
        font-size: 8pt; color: #333;
      }}
      @bottom-center {{
        content: "{fuss_css} · Seite " counter(page);
        font-size: 8pt; color: #333;
      }}
    }}
  }}
</style></head><body>

<div class="bildschirm-kopf">{esc(kopf_text)} · erstellt {esc(report['erstellt'])}</div>

<h1>Bericht Sat-Geschichte</h1>
<p class="unter">Steuerjahr {report['jahr']} · {esc(report['methode'])} ·
Haltefrist {report['haltefrist_jahre']} Jahr(e) · erstellt {esc(report['erstellt'])}</p>

<dl class="stammdaten">
  <dt>Name</dt><dd>{esc(person.get('name') or '')}</dd>
  <dt>Steuernummer</dt><dd>{esc(person.get('steuernummer') or '')}</dd>
  <dt>Anschrift</dt><dd>{esc(person.get('anschrift') or '')}</dd>
  {f"<dt>E-Mail</dt><dd>{esc(person['email'])}</dd>" if person.get('email') else ''}
  {f"<dt>Finanzamt</dt><dd>{esc(person['finanzamt'])}</dd>" if person.get('finanzamt') else ''}
  {f"<dt>FA-Anschrift</dt><dd>{esc(person['finanzamt_anschrift'])}</dd>" if person.get('finanzamt_anschrift') else ''}
  {f"<dt>Sachbearbeiter</dt><dd>{esc(person['sachbearbeiter'])}</dd>" if person.get('sachbearbeiter') else ''}
</dl>

{''.join(vorgang_html) if vorgang_html else '<p class="leer"><strong>Keine Vorgänge in diesem Report.</strong><br>TxID passt nicht zum gewählten Steuerjahr, oder FiFo fand keine Lose im Cache. Bitte Jahr prüfen, Abfluss ankreuzen oder „Aktualisieren“.</p>'}

{hop_abschnitt}

<div class="hinweise"><ul>{hinweise}</ul>
<p>Erzeugt mit SatSage aus lokal vorliegenden Wallet-/Cache-Daten.
TxIDs und Adressen sind vollständig angegeben. {"Herkunft: on-chain Hop-Kette; bestätigte Börsenauszahlungen zusätzlich als Börsenbeleg (FIFO je Konto, Einzelkaufpreis je Los). Die On-Chain-Anschaffung bleibt stehen." if _hat_boerse(report) else """Herkunft: on-chain Hop-Kette
(keine Börsenbelege)."""} PDF: Im Browser „Drucken → Als PDF sichern“.</p></div>

</body></html>
"""
    if str(lang or "").strip().lower().startswith("en"):
        from core.selbstanzeige_en import uebersetze_html

        html = uebersetze_html(html)
    return html.encode("utf-8")
