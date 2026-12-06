"""Quanten-Karte, Knopf „PSBT“: rote UTXOs auf frische Adressen umziehen.

``POST /api/tools/quanten-psbt`` — Regeln und Rechnung in ``core/psbt_umzug.py``.
Der Server rechnet den roten Bestand selbst neu (UTXO-Cache, Mempool, Verlauf);
vom Browser kommen nur Modus, Wallet-Filter und optional die Gebühr.
Signiert und sendet nichts, kein privater Schlüssel.
"""
from __future__ import annotations

import base64
import datetime
from typing import Any

#: Mehr rote UTXOs je Lauf baut die Karte nicht (Schutz vor Riesen-PSBTs).
_MAX_UTXOS_JE_PSBT = 500

#: BIP44-Gap-Limit: so viele unbenutzte Adressen in Folge findet eine Wiederherstellung.
GAP_LIMIT = 20


def _kurz(adresse: str) -> str:
    text = str(adresse or "")
    # Wie ``kuerze(adresse, 12, 8)`` in der Oberfläche: die Kopfzeile der
    # Quanten-Liste und die PSBT im Ergebnis zeigen dieselbe Adresse.
    return f"{text[:12]}…{text[-8:]}" if len(text) > 21 else text


class _Kette:
    """Core, Electrum, Roh-Transaktionen und Höhe — wie ``POST /api/psbt/erzeugen``."""

    def __init__(self, state: Any):
        from core.bitcoind_rpc import (
            stelle_core_client_bereit,
            stelle_utxo_core_client_bereit,
        )
        from server import _eigener_fulcrum_client

        self.state = state
        self._fulcrum = _eigener_fulcrum_client
        self.electrum = _eigener_fulcrum_client(state)
        env = state.env().values()
        self.core = None
        try:
            self.core = (
                stelle_core_client_bereit(env, timeout=10.0)
                or stelle_utxo_core_client_bereit(env, timeout=10.0)
            )
        except Exception:
            self.core = None
        self._roh: dict[str, bytes | None] = {}
        self.verlauf_geprueft = self.electrum is not None

    def frage(self, methode: str, params: list):
        fehler: Exception | None = None
        for _ in range(2):
            client = self._fulcrum(self.state)
            if client is None:
                raise RuntimeError("kein eigener Electrum-Server")
            try:
                return client.request(methode, params)
            except Exception as exc:  # zweiter Versuch auf frischer Verbindung
                fehler = exc
        raise fehler  # type: ignore[misc]

    def roh_tx(self, txid: str) -> bytes | None:
        if txid in self._roh:
            return self._roh[txid]
        roh = None
        if self.core is not None:
            try:
                hexa = self.core.call("getrawtransaction", [txid, False])
                roh = bytes.fromhex(hexa) if isinstance(hexa, str) else None
            except Exception:
                roh = None
        if roh is None and self.electrum is not None:
            try:
                hexa = self.frage("blockchain.transaction.get", [txid, False])
                roh = bytes.fromhex(hexa) if isinstance(hexa, str) else None
            except Exception:
                roh = None
        self._roh[txid] = roh
        return roh

    def hoehe(self) -> int | None:
        if self.core is not None:
            try:
                h = int((self.core.call("getblockchaininfo") or {}).get("blocks") or 0)
                if h:
                    return h
            except Exception:
                pass
        if self.electrum is not None:
            try:
                kopf = self.frage("blockchain.headers.subscribe", []) or {}
                return int(kopf.get("height") or 0) or None
            except Exception:
                return None
        return None

    def hat_history(self):
        if self.electrum is None:
            return None

        def pruefe(adresse: str) -> bool:
            from fulcrum import address_to_scripthash

            try:
                sh = address_to_scripthash(adresse)
                return bool(self.frage("blockchain.scripthash.get_history", [sh]) or [])
            except Exception:
                # Nicht prüfbar: Cache-Schätzung gilt, das Ergebnis sagt es.
                self.verlauf_geprueft = False
                return False

        return pruefe


def _rote_utxos(state: Any, entry: Any, kette: _Kette) -> tuple[list[dict], dict, bool, tuple[int, int]]:
    """Rote UTXOs einer Wallet (Server-Rechnung), Roh-Cache je Outpoint, latente (Anzahl, sats)."""
    from core.quanten_exposition import bestand
    from httpserver.api.tools import _quanten_verlauf
    from server import (
        ApiError,
        _mit_mempool_pending,
        utxos_mod,
    )
    from core import psbt_umzug

    schluessel = entry.analyse_schluessel
    gecacht = utxos_mod.load_cached_utxos(
        schluessel, state.cache_dir, immutable_cache_dir=state.immutable_cache_dir,
    )
    if gecacht is None:
        return [], {}, False, (0, 0)
    mempool_geprueft = False
    if kette.electrum is not None:
        # Zwei Versuche auf frischen Kopien: ein abgebrochener Abgleich darf
        # keine halb markierte Liste hinterlassen.
        for _ in range(2):
            try:
                gecacht, _ = _mit_mempool_pending(
                    state, [dict(u) for u in gecacht], {}, limit=None,
                    sort="datum", xpub=schluessel,
                )
                mempool_geprueft = True
                break
            except Exception:
                continue
        if not mempool_geprueft:
            raise ApiError(
                503,
                "Mempool-Abgleich mit dem eigenen Electrum-Server fehlgeschlagen "
                "— bitte erneut versuchen.",
            )
    roh = {
        f"{str(u.get('txid') or '').lower()}:{int(u.get('vout') or 0)}": u
        for u in gecacht if isinstance(u, dict)
    }
    ergebnis = bestand(
        eintraege=[entry],
        lade_bestand=lambda _s: gecacht,
        lade_verlauf=lambda s: _quanten_verlauf(state, s),
        deckel=None,
    )
    rot = [e for e in ergebnis["liste"] if psbt_umzug.ist_rot(e["stufe"])]
    latent = next(
        (z for z in ergebnis["stufen"] if z["stufe"] == "latent"), {"anzahl": 0, "sats": 0},
    )
    return rot, roh, mempool_geprueft, (int(latent["anzahl"]), int(latent["sats"]))


def api_tools_quanten_psbt(state: Any, payload: dict | None = None) -> dict:
    """
    Baut je Wallet PSBTs, die alle roten UTXOs auf frische Adressen umziehen.

    Körper: ``modus`` (``adresse`` oder ``wallet``), optional ``wallet_id``
    (``*`` = alle), optional ``fee`` (sat/vB; ohne gilt die Schätzung mit
    Puffer, sonst 1 sat/vB wie beim Netto-Maximum).

    Antwort: ``psbts`` (Dateiname, Wallet, Inputs, Summe, Gebühr, Base64),
    bei mehr als einer PSBT ``zip_base64``/``zip_datei``, ``staub`` (ausgelassene
    UTXOs), ``uebersprungen`` (Wallet oder UTXOs mit Grund) und ``je_wallet``.
    """
    from core import psbt_bau, psbt_umzug
    from core.derivation import chain_network
    from core.log_redaktion import ref_hash, schreibe
    from httpserver.api.psbt import _max_fee_text, _skripttyp
    from httpserver.empfang import _empfang_max_index
    from server import (
        ApiError,
        _cache_bekannt_adressen,
        _next_receive_index_from_cache,
    )

    if not state.context_bereit():
        raise ApiError(409, "Wallets werden noch vorbereitet. Einen Moment.")
    koerper = payload or {}
    modus = str(koerper.get("modus") or psbt_umzug.MODUS_ADRESSE).strip().lower()
    if modus not in psbt_umzug.MODI:
        raise ApiError(400, "„modus“ muss adresse oder wallet sein.")
    ziel = str(koerper.get("wallet_id") or "").strip()
    wallets = list(state.analyse_entries)
    if ziel and ziel != "*":
        wallets = [e for e in wallets if e.wallet_id() == ziel]
        if not wallets:
            raise ApiError(404, "Wallet nicht gefunden.")
    fee_roh = koerper.get("fee")
    if not str(fee_roh or "").strip():
        fee_roh = _max_fee_text(state)
    fee_milli = psbt_bau.fee_text_zu_milli(fee_roh)
    if fee_milli is None:
        raise ApiError(
            400,
            "Gebühr ungültig (sat/vB, mehr als 0 bis 10 000, höchstens 3 Nachkommastellen).",
        )

    if not psbt_umzug.sperre().acquire(blocking=False):
        raise ApiError(409, "Ein PSBT-Umzug läuft schon.")
    try:
        return _umzug(
            state, wallets, modus, fee_milli,
            ref_hash=ref_hash, schreibe=schreibe,
            chain_network=chain_network, skripttyp=_skripttyp,
            empfang_max_index=_empfang_max_index,
            cache_bekannt=_cache_bekannt_adressen,
            naechster_empfang=_next_receive_index_from_cache,
        )
    finally:
        psbt_umzug.sperre().release()


def _umzug(
    state, wallets, modus, fee_milli, *, ref_hash, schreibe, chain_network,
    skripttyp, empfang_max_index, cache_bekannt, naechster_empfang,
) -> dict:
    from core import psbt_bau, psbt_umzug
    from core.coin_auswahl import FesteRate
    from core.quanten_exposition import klassifiziere_adresse
    from server import ApiError
    from core.psbt_bau import Pfade

    kette = _Kette(state)
    reservierung = psbt_umzug.Reservierung(state.cache_dir)
    netz = chain_network()
    hoehe = kette.hoehe()
    locktime = int(hoehe) if hoehe and int(hoehe) > 0 else 0

    psbts: list[dict] = []
    dateien: list[tuple[str, bytes]] = []
    staub: list[dict] = []
    uebersprungen: list[dict] = []
    rot_gesamt = 0
    latent_anzahl = 0
    latent_sats = 0
    warnungen: list[dict] = []
    #: Mit eigenem Electrum-Server gleicht jede Wallet den Mempool ab (sonst 503).
    mempool_geprueft = kette.electrum is not None

    def ueberspringe(name: str, grund: str, utxos: list[dict], text: str = "") -> None:
        eintrag = {
            "wallet": name, "grund": grund, "anzahl": len(utxos),
            "sats": sum(int(u["wert"]) for u in utxos),
        }
        if text:
            eintrag["text"] = text
        uebersprungen.append(eintrag)

    for entry in wallets:
        name = str(entry.display_name or "")
        kennung = entry.wallet_id()
        rot, roh, _, latent = _rote_utxos(state, entry, kette)
        latent_anzahl += latent[0]
        latent_sats += latent[1]
        if not rot:
            continue
        rot_gesamt += len(rot)
        utxos = []
        for e in rot:
            raw = roh.get(f"{str(e['txid']).lower()}:{int(e['vout'] or 0)}") or {}
            utxos.append({
                "txid": str(e["txid"]).lower(), "vout": int(e["vout"] or 0),
                "wert": int(e["value_sats"]), "adresse": str(e["address"]),
                "typ": e["typ"], "raw": raw,
            })
        unbestaetigt = [u for u in utxos if not psbt_bau._bestaetigt(u["raw"])]
        utxos = [u for u in utxos if u not in unbestaetigt]
        if unbestaetigt:
            ueberspringe(name, psbt_umzug.GRUND_UNBESTAETIGT, unbestaetigt)

        multisig = None
        herkunft = None
        typ = None
        try:
            if entry.is_multisig:
                multisig = psbt_bau.MultisigPolitik(entry.descriptor)
                typ = multisig.typ
            else:
                typ = skripttyp(entry, [{"address": u["adresse"]} for u in utxos], netz)
                if typ is None:
                    nur_tr = utxos and all(u["typ"] == "p2tr" for u in utxos)
                    ueberspringe(
                        name,
                        psbt_umzug.GRUND_TAPROOT if nur_tr else psbt_umzug.GRUND_SKRIPTTYP,
                        utxos,
                    )
                    continue
                herkunft = psbt_bau.herkunft_fuer(entry.xpub, entry.descriptor)
        except psbt_bau.PsbtFehler as exc:
            taproot = "Taproot" in str(exc)
            ueberspringe(
                name,
                psbt_umzug.GRUND_TAPROOT if taproot else psbt_umzug.GRUND_SKRIPTTYP,
                utxos,
            )
            continue
        except Exception:
            ueberspringe(name, psbt_umzug.GRUND_SKRIPTTYP, utxos)
            continue

        bekannt, scan_end = cache_bekannt(state, entry)
        max_index = max(int(entry.max_addresses or 0), int(scan_end or 0)) + 100
        if multisig is not None:
            pfade = Pfade(multisig, typ, netz, max_index)
            input_typ: Any = multisig.input_vb

            def spk_an(i: int, _m=multisig):
                return _m.ableiten(0, i).spk
        else:
            from embit.bip32 import HDKey

            hd = HDKey.from_string(entry.xpub)
            pfade = Pfade(hd, typ, netz, max_index)
            input_typ = typ

            def spk_an(i: int, _hd=hd, _t=typ):
                return psbt_bau.ableiten(_hd, _t, 0, i)[1]

        def adresse_an(i: int, _s=spk_an) -> str:
            spk = _s(i)
            return spk.address(netz) if netz is not None else spk.address()

        # UTXOs dem Pfad zuordnen; was nicht ableitbar ist, wird gemeldet.
        abgeleitet = []
        offen_tr = []
        fremd = []
        for u in utxos:
            pfad = pfade.finde(u["adresse"])
            if pfad is None:
                (offen_tr if u["typ"] == "p2tr" else fremd).append(u)
                continue
            abgeleitet.append({**u, "change": pfad[0], "index": pfad[1]})
        if offen_tr:
            ueberspringe(name, psbt_umzug.GRUND_TAPROOT, offen_tr)
        if fremd:
            ueberspringe(name, psbt_umzug.GRUND_NICHT_ABLEITBAR, fremd)
        if len(abgeleitet) > _MAX_UTXOS_JE_PSBT * 10:
            raise ApiError(400, "Zu viele rote UTXOs für einen Lauf.")

        probe_spk = spk_an(0).data
        obergrenze = int(empfang_max_index(entry, state))
        dock = state.empfang_cache.get(kennung) or {}
        sperr = [int(dock["index"])] if isinstance(dock.get("index"), int) else []
        try:
            start = int(naechster_empfang(state, entry, max_index=obergrenze))
        except Exception:
            start = 0
        hat_history = kette.hat_history()

        for quelle_adresse, gruppe in psbt_umzug.gruppiere(abgeleitet, modus):
            behalten, aus = psbt_umzug.staub_trennen(
                gruppe, input_typ=input_typ, ziel_spk=probe_spk, fee_milli=fee_milli,
            )
            for u in aus:
                staub.append({
                    "wallet": name, "wert_sats": u["wert"],
                    "adresse": _kurz(u["adresse"]), "typ": u["typ"],
                })
            if not behalten:
                continue
            if len(behalten) > _MAX_UTXOS_JE_PSBT:
                ueberspringe(
                    name, psbt_umzug.GRUND_FEHLER, behalten,
                    f"mehr als {_MAX_UTXOS_JE_PSBT} Inputs in einer PSBT",
                )
                continue
            reserviert = reservierung.indizes(kennung)
            try:
                index = psbt_umzug.naechster_freier_empfang(
                    adresse_an, max(start, max(reserviert) + 1 if reserviert else 0),
                    bekannt=bekannt, reserviert=reserviert, hat_history=hat_history,
                    obergrenze=obergrenze, sperr_indizes=sperr,
                )
            except IndexError:
                ueberspringe(name, psbt_umzug.GRUND_SCAN_TIEFE, behalten)
                continue
            ziel_spk = spk_an(index).data
            eingaenge = [
                psbt_bau.Eingang(
                    u["txid"], u["vout"], u["wert"], u["change"], u["index"],
                    kette.roh_tx(u["txid"]),
                )
                for u in behalten
            ]
            try:
                bau = psbt_umzug.baue_umzug(
                    xpub=entry.xpub, typ=typ, herkunft=herkunft, multisig=multisig,
                    eingaenge=eingaenge, ziel_spk=ziel_spk, ziel_index=index,
                    fee_milli=fee_milli, locktime=locktime,
                )
            except psbt_bau.PsbtFehler as exc:
                ueberspringe(name, psbt_umzug.GRUND_FEHLER, behalten, str(exc))
                continue
            reservierung.reserviere(kennung, index)
            # Gap-Limit: Reservierte, nie benutzte Adressen vor der nächsten
            # benutzten. Mehr als ``gap`` davon, und eine Wiederherstellung aus
            # dem Seed findet die späteren Coins womöglich nicht.
            res_ab = [i for i in reservierung.indizes(kennung) if i >= start]
            unbenutzt = (max(res_ab) - start + 1) if res_ab else 0
            if unbenutzt > GAP_LIMIT and name not in {w["wallet"] for w in warnungen}:
                warnungen.append({
                    "wallet": name, "grund": "gap", "unbenutzt": unbenutzt,
                    "gap": GAP_LIMIT,
                })
            nummer = reservierung.naechste_nummer(name)
            datei = psbt_umzug.dateiname(name, nummer)
            psbts.append({
                "datei": datei, "wallet": name, "wallet_id": kennung,
                "nummer": nummer, "inputs": len(eingaenge),
                "adressen": len({u["adresse"] for u in behalten}),
                "quelle": _kurz(quelle_adresse) if quelle_adresse else "",
                "summe_sats": bau["summe_sats"], "output_sats": bau["output_sats"],
                "fee_sats": bau["fee_sats"], "vsize": bau["vsize"],
                "psbt_base64": bau["psbt_base64"],
            })
            dateien.append((datei, base64.b64decode(bau["psbt_base64"])))
        reservierung.speichern()

    je_wallet: dict[str, int] = {}
    for p in psbts:
        je_wallet[p["wallet"]] = je_wallet.get(p["wallet"], 0) + 1
    antwort: dict = {
        "status": "ok" if psbts else ("keine_rote" if not rot_gesamt else "nichts_gebaut"),
        "modus": modus,
        "sat_vb": FesteRate(int(fee_milli)).sat_vb,
        "rbf": True,
        "locktime": locktime,
        "mempool_geprueft": bool(mempool_geprueft),
        "adresse_geprueft": bool(kette.verlauf_geprueft),
        "rot_anzahl": rot_gesamt,
        "psbts": psbts,
        "je_wallet": [{"wallet": w, "anzahl": n} for w, n in je_wallet.items()],
        "staub": staub,
        "uebersprungen": uebersprungen,
        "latent_anzahl": latent_anzahl,
        "latent_sats": latent_sats,
        "warnungen": warnungen,
    }
    if len(dateien) > 1:
        stempel = datetime.datetime.now().strftime("%Y%m%d-%H%M")
        antwort["zip_datei"] = f"quanten-umzug-{stempel}.zip"
        antwort["zip_base64"] = base64.b64encode(
            psbt_umzug.zip_aus_dateien(dateien)
        ).decode("ascii")
    schreibe(
        "quanten_psbt",
        modus=modus, wallets=len(wallets), rot=rot_gesamt, psbts=len(psbts),
        staub=len(staub), uebersprungen=len(uebersprungen), latent=latent_anzahl,
        gap_warnungen=len(warnungen),
        sat_vb=antwort["sat_vb"], mempool_geprueft=bool(mempool_geprueft),
        wallet_refs=",".join(sorted({ref_hash(p["wallet_id"]) for p in psbts})),
    )
    return antwort
