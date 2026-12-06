"""Absender-Kette und Nachbarblock-Fenster für die Zuordnung.

Die Kette entsteht nur aus engen, eindeutigen Treffern: ein Output der
Transaktion A ist Input der Transaktion B, oder beide geben dieselbe
Input-Adresse aus. Beides bleibt an Transaktionen, die an die eigenen
xPubs zahlen. Fremde Wallets werden nicht weiterverfolgt.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# Blockzeitstempel dürfen ein paar Minuten neben der Wanduhr liegen.
_SLACK_S = 120
# Obergrenze für Vorgänger-Abrufe, nur um die Input-Adresse zu lesen.
_MAX_VORGAENGER = 80


@dataclass(frozen=True)
class EingangInfo:
    """Inputs einer Transaktion, die an ein eigenes xPub zahlt."""

    outpoints: frozenset[tuple[str, int]]
    adressen: frozenset[str]


def im_blockfenster(
    buchung_ts: int | None,
    block_ts: int | None,
    prev_ts: int | None,
    next_ts: int | None,
) -> bool | None:
    """Ob die Börsenzeit zwischen vorherigem und folgendem Block liegt.

    None, wenn die Nachbarzeiten fehlen. Dann ist der Abstand nicht
    als ein Block belegt.
    """
    if buchung_ts is None or block_ts is None:
        return None
    if prev_ts is None and next_ts is None:
        return None
    unten = prev_ts if prev_ts is not None else block_ts
    oben = next_ts if next_ts is not None else block_ts
    lo = min(int(unten), int(block_ts)) - _SLACK_S
    hi = max(int(oben), int(block_ts)) + _SLACK_S
    return lo <= int(buchung_ts) <= hi


def verbunden(txid_a: str, a: EingangInfo, txid_b: str, b: EingangInfo) -> bool:
    """Gleicher Absender: Wechselgeld-Outpoint oder dieselbe Input-Adresse."""
    a_id = txid_a.lower()
    b_id = txid_b.lower()
    if any(prev == b_id for prev, _vout in a.outpoints):
        return True
    if any(prev == a_id for prev, _vout in b.outpoints):
        return True
    return bool(a.adressen and b.adressen and (a.adressen & b.adressen))


def cluster_txids(infos: dict[str, EingangInfo]) -> set[str]:
    """Txids, die in einer Kette von mindestens zwei Transaktionen liegen."""
    ids = [tid.lower() for tid in infos]
    parent = {tid: tid for tid in ids}

    def find(txid: str) -> str:
        while parent[txid] != txid:
            parent[txid] = parent[parent[txid]]
            txid = parent[txid]
        return txid

    def union(links: str, rechts: str) -> None:
        wurzel_l = find(links)
        wurzel_r = find(rechts)
        if wurzel_l != wurzel_r:
            parent[wurzel_r] = wurzel_l

    for i, links in enumerate(ids):
        for rechts in ids[i + 1:]:
            if verbunden(links, infos[links], rechts, infos[rechts]):
                union(links, rechts)
    gruppen: dict[str, list[str]] = {}
    for tid in ids:
        gruppen.setdefault(find(tid), []).append(tid)
    return {tid for gruppe in gruppen.values() if len(gruppe) >= 2 for tid in gruppe}


def eingang_status(
    txid: str,
    info: EingangInfo | None,
    infos: dict[str, EingangInfo],
    cluster: set[str],
) -> str:
    """kette, fremd oder unbekannt. Ohne Kette bleibt jeder Treffer unbekannt."""
    if info is None or not cluster:
        return "unbekannt"
    tid = txid.lower()
    if tid in cluster:
        return "kette"
    for andere in cluster:
        if verbunden(tid, info, andere, infos[andere]):
            return "kette"
    return "fremd"


def eingang_aus_tx(tx: dict, adresse_von) -> EingangInfo:
    """Liest Inputs. ``adresse_von(prev_txid, vout)`` darf None liefern."""
    outpoints: set[tuple[str, int]] = set()
    adressen: set[str] = set()
    for vin in tx.get("vin") or []:
        if not isinstance(vin, dict):
            continue
        if vin.get("is_coinbase") or ("coinbase" in vin and "txid" not in vin):
            continue
        prev = str(vin.get("txid") or "").strip().lower()
        if len(prev) != 64:
            continue
        try:
            vout = int(vin["vout"])
        except (KeyError, TypeError, ValueError):
            continue
        outpoints.add((prev, vout))
        adr = _adresse_am_vin(vin)
        if not adr and adresse_von is not None:
            try:
                adr = adresse_von(prev, vout)
            except Exception:
                adr = None
        if adr:
            adressen.add(str(adr))
    return EingangInfo(frozenset(outpoints), frozenset(adressen))


def _adresse_am_vin(vin: dict) -> str | None:
    prevout = vin.get("prevout")
    if not isinstance(prevout, dict):
        return None
    spk = prevout.get("scriptPubKey")
    quelle = spk if isinstance(spk, dict) else prevout
    adr = quelle.get("address") if isinstance(quelle, dict) else None
    if adr:
        return str(adr)
    adressen = quelle.get("addresses") if isinstance(quelle, dict) else None
    if isinstance(adressen, list) and adressen:
        return str(adressen[0])
    return None


def _vout_adresse(tx: dict | None, vout: int) -> str | None:
    if not isinstance(tx, dict):
        return None
    for ausgang in tx.get("vout") or []:
        if not isinstance(ausgang, dict):
            continue
        try:
            n = int(ausgang.get("n", -1))
        except (TypeError, ValueError):
            continue
        if n != int(vout):
            continue
        spk = ausgang.get("scriptPubKey")
        if isinstance(spk, dict) and spk.get("address"):
            return str(spk["address"])
    return None


def blockzeit_abruf(cache_root: Path | str, client=None):
    """Blockzeit zur Höhe: Header-Cache, eigener libbitcoin, sonst Electrs."""
    from core.fulcrum_history import _fetch_block_header_hex, _timestamp_from_block_header
    from core.libbitcoin_native import versuche_blockzeit
    from core.xpub_cache import block_time_for_height, save_cached_block_time

    wurzel = Path(cache_root)
    mem: dict[int, int | None] = {}

    def abruf(hoehe: int) -> int | None:
        try:
            h = int(hoehe)
        except (TypeError, ValueError):
            return None
        if h <= 0:
            return None
        if h in mem:
            return mem[h]
        lokal = block_time_for_height(h, wurzel)
        if lokal is not None:
            mem[h] = lokal
            return lokal
        zeit = None
        quelle = None
        if client is not None:
            try:
                zeit = versuche_blockzeit(client, h)
            except Exception:
                zeit = None
            if zeit is not None:
                quelle = "libbitcoin"
            else:
                try:
                    kopf = _fetch_block_header_hex(client, h)
                    if kopf:
                        zeit = _timestamp_from_block_header(kopf)
                        quelle = "electrs"
                except Exception:
                    zeit = None
            if zeit is not None and quelle:
                try:
                    save_cached_block_time(h, zeit, wurzel, quelle)
                except Exception:
                    pass
        mem[h] = zeit
        return zeit

    return abruf


def eingang_abruf(cache_root: Path | str, client=None):
    """Inputs einer eigenen Empfangstransaktion, Cache vor Electrs."""
    from core.fulcrum_history import fetch_tx_fulcrum
    from core.xpub_cache import load_cached_tx

    wurzel = Path(cache_root)
    tx_mem: dict[str, dict | None] = {}
    rest = [_MAX_VORGAENGER]

    def lade_tx(txid: str) -> dict | None:
        key = txid.strip().lower()
        if key in tx_mem:
            return tx_mem[key]
        tx = load_cached_tx(key, wurzel)
        if tx is None and client is not None:
            try:
                tx = fetch_tx_fulcrum(client, key, enrich_block_info=False)
            except Exception:
                tx = None
        tx_mem[key] = tx if isinstance(tx, dict) else None
        return tx_mem[key]

    def adresse_von(prev: str, vout: int) -> str | None:
        tx = tx_mem.get(prev) or load_cached_tx(prev, wurzel)
        if tx is None and client is not None and rest[0] > 0:
            rest[0] -= 1
            tx = lade_tx(prev)
        return _vout_adresse(tx, vout)

    def abruf(txid: str) -> EingangInfo | None:
        tx = lade_tx(txid)
        if tx is None:
            return None
        return eingang_aus_tx(tx, adresse_von)

    return abruf
