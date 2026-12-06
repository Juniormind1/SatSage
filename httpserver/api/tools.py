"""Kleine lokale Werkzeuge."""

from __future__ import annotations

from typing import Any


def api_tools_adresse(state: Any, payload: dict | None) -> dict:
    """Gehört die Adresse zu einem hinterlegten Wallet? Auch unbenutzt."""
    from core.adresse_werkzeug import pruefe_eigene_adresse
    from server import ApiError

    if not state.context_bereit():
        raise ApiError(
            409,
            "Wallets werden noch vorbereitet. Einen Moment.",
        )

    koerper = payload or {}
    return pruefe_eigene_adresse(
        state.wallet_ctx,
        str(koerper.get("address") or ""),
    )


def api_address_owner(state: Any, query: dict | None) -> dict:
    """
    Zieladresse fürs FIFO-Spend live prüfen (``GET /api/address/owner?addr=``).

    Gültig, im laufenden Netz, zu welchem Wallet? Nur Status und
    Wallet-Name — kein Schlüsselmaterial. Netz zur Laufzeit gelesen.
    """
    from core.adresse_werkzeug import pruefe_zieladresse
    from server import ApiError

    werte = (query or {}).get("addr") or [""]
    roh = str(werte[0] if isinstance(werte, (list, tuple)) else werte)
    if len(roh) > 200:
        raise ApiError(400, "Adresse zu lang.")
    if not state.context_bereit():
        raise ApiError(409, "Wallets werden noch vorbereitet. Einen Moment.")
    return pruefe_zieladresse(state.wallet_ctx, roh)


def _query_int(query: dict | None, name: str, standard: int) -> int:
    werte = (query or {}).get(name) or [""]
    roh = str(werte[0] if isinstance(werte, (list, tuple)) else werte).strip()
    try:
        return int(roh) if roh else standard
    except ValueError:
        from server import ApiError

        raise ApiError(400, f"„{name}“ ist keine ganze Zahl.")


def api_fee_suggestion(state: Any, query: dict | None) -> dict:
    """
    Gebührenvorschlag fürs FIFO-Spend (``GET /api/fee/suggestion?betrag=&inputs=``).

    ``estimatesmartfee`` (conf_target 1) am verbundenen Core, Regel in
    ``core/fee_vorschlag.py``. Ohne Schätzung 1 sat/vB mit ``quelle=fallback``.
    """
    from core.bitcoind_rpc import stelle_core_client_bereit, stelle_utxo_core_client_bereit
    from core.fee_vorschlag import gebuehr_vorschlag, schaetzung_holen
    from server import ApiError

    betrag = _query_int(query, "betrag", 0)
    inputs = _query_int(query, "inputs", 1)
    if betrag < 0 or betrag > 21_000_000 * 100_000_000:
        raise ApiError(400, "Betrag außerhalb des Bereichs.")
    if inputs < 1 or inputs > 10_000:
        raise ApiError(400, "Inputs außerhalb des Bereichs.")
    env = state.env().values()

    def fabrik():
        return (
            stelle_core_client_bereit(env, timeout=5.0)
            or stelle_utxo_core_client_bereit(env, timeout=5.0)
        )

    feerate, fehler = schaetzung_holen(fabrik)
    return gebuehr_vorschlag(feerate, betrag_sats=betrag, inputs=inputs, fehler=fehler)


def api_tools_tx_beteiligung(state: Any, payload: dict | None = None) -> dict:
    """
    Prüft Inputs und Outputs einer Tx gegen die hinterlegten Wallets.

    Liegt die Tx samt Input-Vorgängern im Cache, Antwort sofort (200).
    Sonst Job: Cache zuerst, Electrs erst bei Lücke. 409, solange schon
    eine Analyse läuft.
    """
    from server import ApiError, main

    from core.tx_beteiligung import (
        analysiere_tx,
        anreichern_navigation,
        cache_deckt_analyse,
        parse_txid,
    )
    from core.xpub_cache import load_cached_tx

    if not state.context_bereit():
        raise ApiError(409, "Wallets werden noch vorbereitet. Einen Moment.")

    for job in state.jobs.list():
        if job.kind == "tx_beteiligung" and job.status == "running":
            raise ApiError(409, "Die Tx-Analyse läuft schon.")

    koerper = payload or {}
    roh = str(koerper.get("txid") or koerper.get("q") or "").strip()
    txid = parse_txid(roh)
    if not txid:
        raise ApiError(400, "Das ist keine Transaktions-ID.")

    cache_root = state.immutable_cache_dir
    wallet_ctx = state.wallet_ctx_fuer_ansicht()

    def mit_nav(ergebnis: dict) -> dict:
        wallets = [
            {
                "name": e.display_name,
                "id": e.wallet_id(),
                "schluessel": e.analyse_schluessel,
            }
            for e in state.analyse_entries
        ]
        return anreichern_navigation(
            ergebnis,
            wallets,
            lambda s: main.load_xpub_utxo_cache(s, state.cache_dir),
            lambda s: main.load_xpub_verlauf_cache(s, state.cache_dir),
        )

    def nur_cache(t: str):
        tx = load_cached_tx(t, cache_root)
        if tx is None:
            raise LookupError(t)
        return tx

    if cache_deckt_analyse(txid, cache_root):
        ergebnis = analysiere_tx(
            txid,
            get_tx=nur_cache,
            wallet=wallet_ctx,
            cache_root=cache_root,
        )
        ergebnis["aus_cache"] = True
        return mit_nav(ergebnis)

    from httpserver.api.trace import verlange_electrum_fuer_spur

    verlange_electrum_fuer_spur(state)

    def lauf(job):
        def fortschritt(text: str) -> None:
            job.progress(text, log=True)

        netz = []
        fetchers_gehalten: list = []

        def hole_netz():
            if netz:
                return netz[0]
            fortschritt("Verbinde mit Electrs…")
            args = state.args_namespace()
            quelle, backend = main._setup_blockchain_client(
                args, state.env().values(),
            )
            job.raise_if_cancelled()
            fetchers = main._build_blockchain_fetchers(
                quelle, backend, args, wallet_ctx,
                immutable_cache_dir=cache_root,
            )
            fetchers_gehalten.append(fetchers)
            netz.append(fetchers["get_tx"])
            return netz[0]

        def get_tx(t: str):
            cached = load_cached_tx(t, cache_root)
            if cached is not None:
                return cached
            return hole_netz()(t)

        try:
            ergebnis = analysiere_tx(
                txid,
                get_tx=get_tx,
                wallet=wallet_ctx,
                cache_root=cache_root,
                on_progress=fortschritt,
                raise_if_cancelled=job.raise_if_cancelled,
            )
            ergebnis["aus_cache"] = not netz
            ergebnis = mit_nav(ergebnis)
            n = int(ergebnis["eigene_inputs"]) + int(ergebnis["eigene_outputs"])
            job.progress(
                f"{n} eigene Zu-/Abgänge." if n else "Kein eigenes Wallet in dieser Tx.",
                log=True,
            )
            return ergebnis
        finally:
            for fetchers in fetchers_gehalten:
                schliessen = fetchers.get("close") if isinstance(fetchers, dict) else None
                if schliessen is not None:
                    try:
                        schliessen()
                    except Exception:
                        pass

    job = state.jobs.start(
        "tx_beteiligung",
        "Gezielte Tx-Analyse",
        lauf,
        meta={"art": "tx_beteiligung", "txid": txid},
    )
    return job.as_dict()


def api_tools_cache_suche(state: Any, payload: dict | None = None) -> dict:
    """
    Durchsucht UTXO- und Verlaufs-Cache aller Wallets.

    Dieselbe Grammatik wie der Kopf-Filter. Läuft als Job, weil ein großer
    Cache das Anreichern der Labels dauern lässt. 409, solange schon eine
    Suche läuft.
    """
    from server import ApiError

    from core.cache_suche import suche_cache

    for job in state.jobs.list():
        if job.kind == "cache_suche" and job.status == "running":
            raise ApiError(409, "Die Cache-Suche läuft schon.")

    koerper = payload or {}
    roh = str(koerper.get("q") or "").strip()
    if not roh:
        raise ApiError(400, "Bitte einen Suchtext eingeben.")
    nach_ts = koerper.get("q_nach")
    vor_ts = koerper.get("q_vor")
    lang = str(koerper.get("lang") or "de")

    def lauf(job):
        from server import main, utxos_mod

        def fortschritt(text: str) -> None:
            job.progress(text, log=True)

        ctx = state.wallet_ctx_fuer_ansicht()
        imm = state.immutable_cache_dir

        def anreichere(e: dict, *, verlauf: bool) -> dict:
            if verlauf:
                return utxos_mod.verlauf_eintrag_als_dict(
                    e, wallet=ctx, immutable_cache_dir=imm,
                )
            return utxos_mod.utxo_as_dict(
                e, wallet=ctx, immutable_cache_dir=imm,
            )

        ergebnis = suche_cache(
            eintraege=state.analyse_entries,
            roh=roh,
            lang=lang,
            lade_bestand=lambda s: main.load_xpub_utxo_cache(s, state.cache_dir),
            lade_verlauf=lambda s: main.load_xpub_verlauf_cache(s, state.cache_dir),
            anreichere_bestand=lambda e: anreichere(e, verlauf=False),
            anreichere_verlauf=lambda e: anreichere(e, verlauf=True),
            nach_ts=nach_ts,
            vor_ts=vor_ts,
            immutable_cache_dir=imm,
            on_progress=fortschritt,
            raise_if_cancelled=job.raise_if_cancelled,
        )
        if ergebnis.get("kurs_fehlt"):
            return ergebnis
        n = int(ergebnis["total"])
        job.progress(
            f"{n} Treffer." if n else "Keine Treffer im Cache.",
            log=True,
        )
        return ergebnis

    job = state.jobs.start(
        "cache_suche",
        "Gesamten Cache durchsuchen",
        lauf,
        meta={"art": "cache_suche", "q": roh},
    )
    return job.as_dict()


def api_tools_schatzsuche(state: Any, payload: dict | None = None) -> dict:
    """
    Startet scantxoutset jenseits des Suchfensters.

    409, wenn kein Core mit scantxoutset verbunden ist oder ein UTXO-Scan
    den Node gerade selbst mit scantxoutset belegt.
    """
    from server import ApiError

    from core.schatzsuche import core_fuer_scantxoutset, jage_verlorene_schaetze

    for job in state.jobs.list():
        if job.kind == "schatzsuche" and job.status == "running":
            raise ApiError(409, "Die Schatzsuche läuft schon.")
    laufend = state.scan_queue.snapshot().get("current") or {}
    if laufend.get("kind") == "rescan":
        raise ApiError(
            409,
            "Ein UTXO-Scan läuft. scantxoutset ist auf dem Node belegt.",
        )

    probe = core_fuer_scantxoutset(state.env().values())
    if probe is None:
        raise ApiError(
            409,
            "Keine verbundene Bitcoin-Core-Quelle mit scantxoutset.",
        )
    try:
        probe.close()
    except Exception:
        pass

    koerper = payload or {}
    try:
        from core.schatzsuche import (
            SCHATZ_AB_VORGABE,
            SCHATZ_BIS_VORGABE,
            schatz_index_grenzen,
        )

        ab_roh = koerper.get("scan_ab")
        bis_roh = koerper.get("scan_bis")
        scan_ab = (
            SCHATZ_AB_VORGABE
            if ab_roh is None or str(ab_roh).strip() == ""
            else int(str(ab_roh).strip())
        )
        scan_bis = (
            SCHATZ_BIS_VORGABE
            if bis_roh is None or str(bis_roh).strip() == ""
            else int(str(bis_roh).strip())
        )
        scan_ab, scan_bis = schatz_index_grenzen(scan_ab, scan_bis)
    except (TypeError, ValueError) as exc:
        text = str(exc)
        if text.startswith("Scan"):
            raise ApiError(400, text) from None
        raise ApiError(
            400, "Scan ab und Scan bis müssen ganze Zahlen ≥ 0 sein.",
        ) from None
    ziel = str(koerper.get("wallet_id") or "").strip()
    wallets = list(state.analyse_entries)
    if ziel and ziel != "*":
        wallets = [e for e in wallets if e.wallet_id() == ziel]
        if not wallets:
            raise ApiError(404, "Wallet nicht gefunden.")
    label = wallets[0].display_name if ziel and ziel != "*" and wallets else "alle Wallets"

    def lauf(job):
        def fortschritt(text: str, sofort: bool = False) -> None:
            if sofort:
                job.progress(text, log=True)
            else:
                job.progress(text, log=False)

        funde = jage_verlorene_schaetze(
            env=state.env().values(),
            wallets=wallets,
            wallet_ctx=state.wallet_ctx,
            cache_dir=state.cache_dir,
            scan_ab=scan_ab,
            scan_bis=scan_bis,
            on_log=lambda text: job.progress(text, log=True),
            on_progress=fortschritt,
            raise_if_cancelled=job.raise_if_cancelled,
        )
        n = len(funde)
        wort = "UTXO" if n == 1 else "UTXOs"
        job.progress(
            f"{n} {wort} im Scan von Index #{scan_ab} bis #{scan_bis}." if n else
            f"Kein UTXO im Scan von Index #{scan_ab} bis #{scan_bis}.",
            log=True,
        )
        return {
            "count": n,
            "funde": funde,
            "sats": max((int(f.get("sats") or 0) for f in funde), default=0),
        }

    job = state.jobs.start(
        "schatzsuche",
        f"Jäger der verlorene Schätze · {label}",
        lauf,
        meta={"art": "schatzsuche", "wallet_id": ziel or "*"},
    )
    return job.as_dict()


def _wechselgeld_adressen(schluessel: str, wallets: list, cache_dir) -> set[str]:
    """Change-Adressen bis zum Scan-Ende, sonst bis zur halben Wallet-Tiefe."""
    from core.derivation import derive_addresses_at_index

    eintrag = next(
        (e for e in wallets if getattr(e, "analyse_schluessel", None) == schluessel),
        None,
    )
    ende = 0
    try:
        from server import main

        roh = main.load_xpub_cache_entry(schluessel, cache_dir) or {}
        ende = int(roh.get("scan_end_index") or 0)
    except Exception:
        ende = 0
    haelfte = 1
    if eintrag is not None:
        haelfte = max(1, int(getattr(eintrag, "max_addresses", 0) or 0) // 2)
    tiefe = min(10_000, max(ende, haelfte, 1))
    menge: set[str] = set()
    for index in range(tiefe):
        try:
            menge.update(derive_addresses_at_index(schluessel, 1, index))
        except Exception:
            break
    return menge


def api_tools_quanten_adresse(state: Any, payload: dict | None) -> dict:
    """
    Quanten-Exposition einer einzelnen Adresse: Skript-Typ und Stufe.

    Synchron und ohne Chain-Abfrage — nur der Typ des Outputs. 409 wie beim
    Adress-Werkzeug, solange die Wallets noch vorbereitet werden.
    """
    from core.quanten_exposition import pruefe_adresse
    from server import ApiError

    if not state.context_bereit():
        raise ApiError(
            409,
            "Wallets werden noch vorbereitet. Einen Moment.",
        )
    koerper = payload or {}
    return pruefe_adresse(str(koerper.get("address") or ""))


def api_tools_quanten_bestand(state: Any, payload: dict | None = None) -> dict:
    """
    Zählt den offenen Bestand aller Wallets nach Quanten-Exposition.

    Rechnet über UTXO-Cache und vorhandenen Verlauf, nicht über das Netz.
    Läuft als Job, weil Cache und Labels großer Wallets dauern. 409, solange
    ein solcher Lauf schon läuft.
    """
    from server import ApiError

    from core.quanten_exposition import bestand

    for job in state.jobs.list():
        if job.kind == "quanten_bestand" and job.status == "running":
            raise ApiError(409, "Die Bestandsprüfung läuft schon.")

    koerper = payload or {}
    ziel = str(koerper.get("wallet_id") or "").strip()
    wallets = list(state.analyse_entries)
    if ziel and ziel != "*":
        wallets = [e for e in wallets if e.wallet_id() == ziel]
        if not wallets:
            raise ApiError(404, "Wallet nicht gefunden.")
    label = (
        wallets[0].display_name
        if ziel and ziel != "*" and wallets
        else "alle Wallets"
    )

    def lauf(job):
        from server import main

        def fortschritt(text: str) -> None:
            job.progress(text, log=True)

        wechsel_cache: dict[str, set[str]] = {}

        def ist_wechselgeld(schluessel: str, adresse: str) -> bool:
            if schluessel not in wechsel_cache:
                wechsel_cache[schluessel] = _wechselgeld_adressen(
                    schluessel, wallets, state.cache_dir,
                )
            return adresse in wechsel_cache[schluessel]

        def lade_verlauf(schluessel: str) -> dict | None:
            eintraege = main.load_xpub_verlauf_cache(
                schluessel, state.cache_dir,
            )
            if eintraege is None:
                return None
            return {
                "eintraege": eintraege,
                "meta": main.load_xpub_verlauf_scan_meta(
                    schluessel, state.cache_dir,
                ),
            }

        return bestand(
            eintraege=wallets,
            lade_bestand=lambda s: main.load_xpub_utxo_cache(s, state.cache_dir),
            lade_verlauf=lade_verlauf,
            ist_wechselgeld=ist_wechselgeld,
            on_progress=fortschritt,
            raise_if_cancelled=job.raise_if_cancelled,
        )

    job = state.jobs.start(
        "quanten_bestand",
        f"Quanten-Exposition · {label}",
        lauf,
        meta={"art": "quanten_bestand", "wallet_id": ziel or "*"},
    )
    return job.as_dict()
