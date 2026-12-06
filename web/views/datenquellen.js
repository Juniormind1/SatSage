/** Datenquellen-UI — aus app.js extrahiert (Modularisierung Slice 2).
 * Klassisches Script: nutzt Globals aus app.js (Zustand, api, t, $, …).
 * Kein import/export. Laden nach app.js; vor oder nach wallets.js ok
 * (oeffneVerwaltung in chrome_nav.js ruft zeichneDatenquellenAnsicht auf).
 */

/* --- nav-warn --- */
const DATENQUELLEN_NAV_WARNUNG =
  "Eigener Node weder per RPC noch per Electrum konfiguriert, " +
  t("ui.hard.2fd28d331d");

function hatPrivatenNode(quellen) {
  const liste = quellen || Zustand.config?.sources || [];
  return liste.some(
    (q) =>
      (q.key === "own_core" || q.key === "own_fulcrum") && q.configured,
  );
}

function aktualisiereDatenquellenNav() {
  const knopf = $("#nav-datenquellen");
  if (!knopf) return;
  const warnung = !hatPrivatenNode();
  knopf.classList.toggle("nav-warn", warnung);
  knopf.title = warnung ? DATENQUELLEN_NAV_WARNUNG : "";
}

/* --- view-boerse-kurs --- */
function zeichneLocalCoreHinweis() {
  const kasten = $("#local-core-hinweis");
  const text = $("#local-core-hinweis-text");
  const knopf = $("#local-core-uebernehmen");
  if (!kasten || !text) return;
  const stand = Zustand.config?.local_core;
  const zeigen = Boolean(stand?.needs_opt_in && stand?.hit);
  kasten.hidden = !zeigen;
  if (!zeigen) return;
  const hit = stand.hit;
  const art = hit.pruned ? t("ui.hard.fa3712d804") : t("ui.hard.4a3387f537");
  const p2p = hit.p2p_port || 8333;
  const p2pHinweis = hit.p2p_tcp_open === false
    ? " " + t("ui.hard.b29012adb2", { p2p })
    : " " + t("ui.hard.6d107a5813", { host: hit.host, p2p });
  text.textContent = t("ui.hard.fc5fef80c2", {
    host: hit.host,
    port: hit.port,
    chain: hit.chain || hit.network,
    art,
    blocks: Number(hit.blocks || 0).toLocaleString(formatLocale()),
    p2pHinweis,
  });
  if (knopf && !knopf.dataset.bound) {
    knopf.dataset.bound = "1";
    knopf.addEventListener("click", async () => {
      knopf.disabled = true;
      try {
        const antwort = await api("/source/local-core", { method: "POST", body: {} });
        if (antwort?.sources) {
          Zustand.config = {
            ...(Zustand.config || {}),
            sources: antwort.sources,
            local_core: antwort.local_core,
          };
        } else {
          await ladeConfig();
        }
        setzeQuellenPending(["own_core", "own_utxo_core"]);
        zeichneDatenquellenAnsicht();
        logZeile("Lokaler Bitcoin Core übernommen.");
        try {
          await testeEigenenNode($("#quelle-pruefen"));
        } catch (_) {
          /* Pille bleibt grau/rot bis zum nächsten Check */
        }
      } catch (fehler) {
        logZeile(String(fehler?.message || fehler), "krit");
      } finally {
        knopf.disabled = false;
      }
    });
  }
}

function zeichneDatenquellenAnsicht() {
  zeichneLocalCoreHinweis();
  zeichneQuellen(Zustand.config?.sources || []);
  zeichneMempoolStatus();
  ladeKursHistorie();
  ladeBoersenReports();
  ladeLabelStatus();
  ladeListenStatus();
  setzeEnvPfad(Zustand.config?.env_path);
  aktualisiereDatenquellenNav();
}

async function ladeBoersenReports() {
  const kasten = $("#boerse-status");
  const zusatz = $("#boerse-zusatz");
  if (!kasten) return;
  try {
    const stand = await api("/exchange-reports");
    zeichneBoersenReports(stand);
    await ladeBoersenZuordnungen();
  } catch (fehler) {
    kasten.replaceChildren();
    kasten.append(hinweisZeile(t("common.loadFailed", { msg: fehler.message })));
    if (zusatz) setzeText(zusatz, "");
  }
}

function zeichneBoersenReports(stand) {
  const kasten = $("#boerse-status");
  const zusatz = $("#boerse-zusatz");
  if (!kasten) return;
  kasten.replaceChildren();
  const liste = stand?.exchanges || [];
  const nAdr = Number(stand?.addresses || 0);
  const nTx = Number(stand?.txids || 0);
  if (zusatz) {
    setzeText(
      zusatz,
      liste.length
        ? `${liste.length} · ${formatZahl(nAdr)} Adr. · ${formatZahl(nTx)} Tx`
        : "",
    );
  }
  if (!liste.length) {
    kasten.append(hinweisZeile(t("sources.exchangeNone")));
    return;
  }
  for (const e of liste) {
    const zeile = document.createElement("div");
    zeile.className = "sanktions-zeile";
    zeile.append(pille("gut", e.name || e.slug || "?"));
    const text = document.createElement("span");
    if (Number(e.fassung) === 2) {
      text.textContent = t("sources.exchangeLineV2", {
        buchungen: formatZahl(e.buchungen || 0),
        quarantaene: formatZahl(e.quarantaene || 0),
        addresses: formatZahl(e.addresses || 0),
        txids: formatZahl(e.txids || 0),
      });
    } else {
      text.textContent = `${formatZahl(e.addresses || 0)} Adr. · ${formatZahl(e.txids || 0)} Tx`;
    }
    zeile.append(text);
    const knopf = document.createElement("button");
    knopf.type = "button";
    knopf.className = "stift papierkorb";
    knopf.textContent = "🗑";
    knopf.title = t("sources.exchangeRemoveTitle");
    knopf.setAttribute("aria-label", t("sources.exchangeRemove"));
    knopf.addEventListener("click", () => verwerfeBoersenReport(e.slug));
    zeile.append(knopf);
    kasten.append(zeile);
    if (e.v1_vorhanden && Number(e.fassung) === 2) {
      const alt = document.createElement("div");
      alt.className = "sanktions-zeile";
      const hinweis = document.createElement("span");
      hinweis.textContent = t("sources.exchangeV1Left");
      alt.append(hinweis);
      const v1 = document.createElement("button");
      v1.type = "button";
      v1.className = "stift knopf knopf-klein";
      v1.textContent = t("sources.exchangeRemoveV1");
      v1.addEventListener("click", () => verwerfeBoersenReport(e.slug, false, true));
      alt.append(v1);
      kasten.append(alt);
    }
  }
  if (liste.length > 1) {
    const alle = document.createElement("button");
    alle.type = "button";
    alle.className = "stift papierkorb";
    alle.textContent = "🗑";
    alle.title = t("sources.exchangeRemoveAll");
    alle.setAttribute("aria-label", t("sources.exchangeRemoveAll"));
    alle.addEventListener("click", () => verwerfeBoersenReport(null, true));
    kasten.append(alle);
  }
}

let _boerseCsv = "";
let _boerseTrades = "";

function starteBoersenCsvImport() {
  const feld = $("#boerse-csv-datei");
  if (feld) feld.click();
}

function starteBoersenTradesImport() {
  const feld = $("#boerse-csv-trades");
  if (feld) feld.click();
}

function _liesBoersenDatei(ereignis, art) {
  const datei = ereignis.target.files && ereignis.target.files[0];
  ereignis.target.value = "";
  if (!datei) return;
  const leser = new FileReader();
  leser.onload = async () => {
    const text = String(leser.result || "");
    if (art === "trades") _boerseTrades = text;
    else _boerseCsv = text;
    try {
      await zeigeBoersenVorschau();
    } catch (fehler) {
      meldung(fehler.message, "krit");
    }
  };
  leser.onerror = () => {
    meldung(t("common.fileUnreadable"), "krit");
  };
  leser.readAsText(datei);
}

function liesBoersenCsvDatei(ereignis) {
  _boerseTrades = "";
  _liesBoersenDatei(ereignis, "ledgers");
}

function liesBoersenTradesDatei(ereignis) {
  _liesBoersenDatei(ereignis, "trades");
}

function schliesseBoersenVorschau() {
  _boerseCsv = "";
  _boerseTrades = "";
  const kasten = $("#boerse-vorschau");
  if (!kasten) return;
  kasten.hidden = true;
  kasten.replaceChildren();
}

async function zeigeBoersenVorschau() {
  const kasten = $("#boerse-vorschau");
  if (!kasten || !_boerseCsv) return;
  const nameFeldWert = (kasten.querySelector("#boerse-vorschau-name") || {}).value;
  const daten = { csv: _boerseCsv };
  if (_boerseTrades) daten.csv_trades = _boerseTrades;
  if (nameFeldWert) daten.name = String(nameFeldWert).trim();
  const vor = await api("/exchange-reports/vorschau", {
    methode: "POST",
    daten,
    timeoutMs: 60_000,
  });
  kasten.hidden = false;
  kasten.replaceChildren();
  const titel = document.createElement("p");
  titel.className = "meta";
  if (vor.erkannt) {
    titel.textContent = t("sources.exchangeRecognized", {
      boerse: vor.boerse || "?",
      variante: vor.variante || "?",
    });
  } else if (vor.v1) {
    titel.textContent = t("sources.exchangeUnknownFormat", {
      addresses: formatZahl(vor.addresses || 0),
      txids: formatZahl(vor.txids || 0),
    });
  } else {
    titel.textContent = t("sources.exchangeUnknownEmpty");
  }
  kasten.append(titel);
  if (vor.erkannt) {
    const counts = document.createElement("p");
    counts.textContent = t("sources.exchangeCounts", {
      buchungen: formatZahl(vor.buchungen || 0),
      quarantaene: formatZahl((vor.quarantaene || []).length),
    });
    kasten.append(counts);
    const arten = vor.nach_art || {};
    const artText = Object.keys(arten).sort().map((k) => `${k} ${arten[k]}`).join(", ");
    if (artText) {
      const artP = document.createElement("p");
      artP.className = "meta";
      artP.textContent = t("sources.exchangeArtCounts", { arten: artText });
      kasten.append(artP);
    }
    if ((vor.quarantaene || []).length) {
      const liste = document.createElement("ul");
      for (const q of vor.quarantaene) {
        const li = document.createElement("li");
        li.textContent = `${q.zeile}: ${q.grund}${q.roh_typ ? ` (${q.roh_typ})` : ""}`;
        liste.append(li);
      }
      kasten.append(liste);
    }
    if ((vor.saldo_luecken || []).length) {
      const luecke = document.createElement("p");
      luecke.textContent = t("sources.exchangeSaldoLuecken", {
        zeilen: (vor.saldo_luecken || []).join(", "),
      });
      kasten.append(luecke);
    }
    if (vor.schon_importiert) {
      const schon = document.createElement("p");
      schon.textContent = t("sources.exchangeAlready");
      kasten.append(schon);
    }
  }
  const label = document.createElement("label");
  label.className = "feld";
  const labText = document.createElement("span");
  labText.className = "feld-titel";
  labText.textContent = t("sources.exchangeNameLabel");
  const name = document.createElement("input");
  name.type = "text";
  name.id = "boerse-vorschau-name";
  name.value = String(nameFeldWert || vor.vorschlag_name || "").trim();
  label.append(labText, name);
  kasten.append(label);
  const knoepfe = document.createElement("div");
  knoepfe.className = "knopf-reihe";
  if (vor.erkannt && vor.boerse === "kraken") {
    const trades = document.createElement("button");
    trades.type = "button";
    trades.className = "knopf knopf-klein";
    trades.textContent = t("sources.exchangeAddTrades");
    trades.title = t("sources.exchangeTradesTitle");
    trades.addEventListener("click", starteBoersenTradesImport);
    knoepfe.append(trades);
  }
  const ok = document.createElement("button");
  ok.type = "button";
  ok.className = "knopf knopf-klein";
  ok.id = "boerse-vorschau-import";
  ok.textContent = t("sources.exchangeImportNow");
  ok.disabled = !vor.erkannt && !vor.v1;
  ok.addEventListener("click", () => importiereBoersenCsv(name.value));
  const ab = document.createElement("button");
  ab.type = "button";
  ab.className = "knopf knopf-klein";
  ab.textContent = t("sources.exchangeCancel");
  ab.addEventListener("click", schliesseBoersenVorschau);
  knoepfe.append(ok, ab);
  kasten.append(knoepfe);
}

async function importiereBoersenCsv(nameRoh) {
  const boerse = String(nameRoh || "").trim();
  if (!boerse) {
    meldung(t("sources.exchangePromptName"), "krit");
    return;
  }
  if (!_boerseCsv) return;
  try {
    const daten = { name: boerse, csv: _boerseCsv, ersetzen: false };
    if (_boerseTrades) daten.csv_trades = _boerseTrades;
    const ergebnis = await api("/exchange-reports/import", {
      methode: "POST",
      daten,
      timeoutMs: 120_000,
    });
    if (ergebnis && ergebnis.fassung === 2) {
      logZeile(t("sources.exchangeImportedV2", {
        name: ergebnis.name || boerse,
        neu: formatZahl(ergebnis.neu || 0),
        doppelt: formatZahl(ergebnis.doppelt || 0),
        konflikte: formatZahl(ergebnis.konflikte || 0),
        buchungen: formatZahl(ergebnis.buchungen || 0),
      }), true);
      meldung(t("sources.exchangeImportedV2", {
        name: ergebnis.name || boerse,
        neu: formatZahl(ergebnis.neu || 0),
        doppelt: formatZahl(ergebnis.doppelt || 0),
        konflikte: formatZahl(ergebnis.konflikte || 0),
        buchungen: formatZahl(ergebnis.buchungen || 0),
      }), "gut");
    } else {
      meldung(
        t("sources.exchangeImported", {
          name: ergebnis.name || boerse,
          addresses: formatZahl(ergebnis.addresses || 0),
          txids: formatZahl(ergebnis.txids || 0),
          btc: formatZahl(ergebnis.rows_btc || 0),
          total: formatZahl(ergebnis.rows_total || 0),
        }),
        "gut",
      );
    }
    schliesseBoersenVorschau();
    await ladeBoersenReports();
  } catch (fehler) {
    meldung(fehler.message, "krit");
  }
}

async function verwerfeBoersenReport(slug, alle = false, v1Auch = false) {
  try {
    const q = alle
      ? "all=1"
      : `slug=${encodeURIComponent(slug || "")}${v1Auch ? "&v1=1" : ""}`;
    await api(`/exchange-reports?${q}`, { methode: "DELETE" });
    await ladeBoersenReports();
  } catch (fehler) {
    meldung(fehler.message, "krit");
  }
}


async function ladeBoersenZuordnungen() {
  const kasten = $("#boerse-zuordnung");
  if (!kasten) return;
  try {
    const stand = await api("/exchange-reports/zuordnungen");
    zeichneBoersenZuordnungen(stand);
  } catch (fehler) {
    kasten.replaceChildren();
    kasten.append(hinweisZeile(t("common.loadFailed", { msg: fehler.message })));
  }
}


function boerseMethodeText(methode) {
  const key = "sources.exchangeMethod." + String(methode || "");
  const text = t(key);
  return text !== key ? text : String(methode || "");
}

function boerseStatusText(z) {
  if (z.status === "bestaetigt" && z.bestaetigt_durch === "auto") {
    return t("sources.exchangeStatus.auto");
  }
  if (z.status === "bestaetigt" && z.bestaetigt_durch === "automatch") {
    return t("sources.exchangeStatus.automatch");
  }
  if (z.status === "bestaetigt" && z.bestaetigt_durch === "txid_exakt") {
    return t("sources.exchangeStatus.txid");
  }
  const key = "sources.exchangeStatus." + String(z.status || "");
  const text = t(key);
  return text !== key ? text : String(z.status || "");
}

function formatZeitabstand(s) {
  if (s == null || s === "") return t("sources.exchangeNoTime");
  const wert = Number(s);
  if (!Number.isFinite(wert)) return t("sources.exchangeNoTime");
  const abs = Math.abs(wert);
  let dauer;
  if (abs < 60) dauer = t("sources.exchangeSeconds", { n: String(Math.round(abs)) });
  else if (abs < 3600) dauer = t("sources.exchangeMinutes", { n: String(Math.round(abs / 60)) });
  else if (abs < 86400) {
    const st = abs < 7200 ? (abs / 3600).toFixed(1).replace(".", ",") : String(Math.round(abs / 3600));
    dauer = t("sources.exchangeHours", { n: st });
  } else dauer = t("sources.exchangeDays", { n: String(Math.round(abs / 86400)) });
  return wert >= 0
    ? t("sources.exchangeLater", { time: dauer })
    : t("sources.exchangeEarlier", { time: dauer });
}

function zeichneBoersenZuordnungText(e, z) {
  const wrap = document.createElement("span");
  const name = document.createElement("strong");
  name.textContent = e.name || e.slug || "";
  wrap.append(name);
  const teile = [];
  if (z.auszahlung_datum) teile.push(z.auszahlung_datum);
  const sats = z.auszahlung_sats ?? z.sats_onchain;
  if (sats != null) {
    const btc = (Number(sats) / 1e8).toFixed(8).replace(/0+$/, "").replace(/\.$/, "").replace(".", ",");
    teile.push(`${btc} BTC`);
  }
  if (teile.length) wrap.append(document.createTextNode(" · " + teile.join(" · ") + " · "));
  else wrap.append(document.createTextNode(": "));

  if (z.txid) {
    const tx = document.createElement("span");
    tx.className = "mono";
    tx.textContent = z.txid_kurz || z.txid;
    if (typeof macheKopierbar === "function") macheKopierbar(tx, z.txid, "TxID");
    else tx.title = z.txid;
    wrap.append(tx);
  }
  if (z.wallet) wrap.append(document.createTextNode(` (${z.wallet})`));
  const meta = [];
  if (z.zeitabstand_s != null) meta.push(formatZeitabstand(z.zeitabstand_s));
  if (z.betrag_delta_sats != null) {
    const geb = z.gebuehr_sats ? t("sources.exchangeFee", { sats: String(z.gebuehr_sats) }) : "";
    meta.push(t("sources.exchangeDelta", { sats: String(z.betrag_delta_sats), fee: geb }));
  }
  meta.push(boerseMethodeText(z.methode));
  if (z.blockfenster === true) meta.push(t("sources.exchangeOneBlock"));
  if (z.eingang === "kette") meta.push(t("sources.exchangeSameSender"));
  meta.push(boerseStatusText(z));
  if (z.auto_grund && z.bestaetigt_durch === "auto") {
    const gkey = "sources.exchangeAutoGrund." + z.auto_grund;
    const g = t(gkey);
    meta.push(g !== gkey ? g : z.auto_grund);
  }
  wrap.append(document.createTextNode(" · " + meta.filter(Boolean).join(" · ")));
  return wrap;
}

let zuordnungLaeuft = false;
let zuordnungSicher = 0;

function setzeZuordnungWarten(an) {
  document.body.classList.toggle("zuordnung-laeuft", Boolean(an));
  const auffrischen = document.getElementById("boerse-zuordnung-refresh");
  const automatch = document.getElementById("boerse-zuordnung-automatch");
  if (auffrischen) auffrischen.disabled = Boolean(an);
  if (automatch) automatch.disabled = Boolean(an) || zuordnungSicher === 0;
}

async function mitZuordnungLauf(startText, taktText, arbeit, endeText, optionen = {}) {
  if (zuordnungLaeuft) return;
  zuordnungLaeuft = true;
  setzeZuordnungWarten(true);
  logZeile(startText);
  const beginn = Date.now();
  const takt = window.setInterval(async () => {
    const sek = Math.max(10, Math.round((Date.now() - beginn) / 1000));
    let zuweisungen = null;
    if (optionen.zuweisungen) {
      try {
        const stand = await api("/exchange-reports/zuordnungen/fortschritt", { timeoutMs: 4000 });
        if (stand && typeof stand.zuweisungen === "number") zuweisungen = stand.zuweisungen;
      } catch (_) { /* Sekunden bleiben, die Zahl fehlt in dieser Zeile */ }
    }
    logZeile(taktText(sek, zuweisungen));
  }, 10_000);
  try {
    const erg = await arbeit();
    window.clearInterval(takt);
    const text = typeof endeText === "function" ? endeText(erg) : endeText;
    if (text) logZeile(text);
  } catch (fehler) {
    window.clearInterval(takt);
    const msg = fehler?.message || String(fehler);
    logZeile(`Zuordnung fehlgeschlagen: ${msg}`, true);
    meldung(msg, "krit");
  } finally {
    window.clearInterval(takt);
    zuordnungLaeuft = false;
    setzeZuordnungWarten(false);
  }
}

function zeichneBoersenZuordnungen(stand) {
  const kasten = $("#boerse-zuordnung");
  if (!kasten) return;
  kasten.replaceChildren();
  const listen = stand?.exchanges || [];
  const titel = document.createElement("p");
  titel.className = "feld-titel";
  titel.textContent = t("sources.exchangeAssignTitle");
  kasten.append(titel);
  const auffrischen = document.createElement("button");
  auffrischen.type = "button";
  auffrischen.className = "knopf knopf-klein";
  auffrischen.id = "boerse-zuordnung-refresh";
  auffrischen.textContent = t("sources.exchangeAssignRefresh");
  auffrischen.disabled = zuordnungLaeuft;
  auffrischen.addEventListener("click", aktualisiereBoersenZuordnungen);
  const sicher = listen.reduce(
    (n, e) => n + (e.zuordnungen || []).filter((z) => z.sicher).length,
    0,
  );
  zuordnungSicher = sicher;
  const automatch = document.createElement("button");
  automatch.type = "button";
  automatch.className = "knopf knopf-klein";
  automatch.id = "boerse-zuordnung-automatch";
  automatch.disabled = zuordnungLaeuft || sicher === 0;
  automatch.title = t("sources.exchangeAutomatchTitle");
  automatch.textContent = sicher
    ? t("sources.exchangeAutomatchCount", { anzahl: formatZahl(sicher) })
    : t("sources.exchangeAutomatch");
  automatch.addEventListener("click", automatchBoersenZuordnungen);
  kasten.append(auffrischen, automatch);
  let irgendwelche = false;
  for (const e of listen) {
    for (const z of e.zuordnungen || []) {
      irgendwelche = true;
      const zeile = document.createElement("div");
      zeile.className = "sanktions-zeile boerse-zuordnung-zeile";
      if (z.bestaetigt_durch === "auto") zeile.classList.add("boerse-auto");
      const text = document.createElement("span");
      text.className = "boerse-zuordnung-text";
      text.append(zeichneBoersenZuordnungText(e, z));
      zeile.append(text);
      if (z.status === "vorschlag") {
        const ok = document.createElement("button");
        ok.type = "button";
        ok.className = "knopf knopf-klein";
        ok.textContent = t("sources.exchangeConfirm");
        ok.addEventListener("click", () => setzeBoersenZuordnung(e.slug, z, "bestaetigt"));
        const nein = document.createElement("button");
        nein.type = "button";
        nein.className = "knopf knopf-klein";
        nein.textContent = t("sources.exchangeReject");
        nein.addEventListener("click", () => setzeBoersenZuordnung(e.slug, z, "abgelehnt"));
        zeile.append(ok, nein);
      } else if (z.status === "bestaetigt") {
        const nein = document.createElement("button");
        nein.type = "button";
        nein.className = "knopf knopf-klein";
        nein.textContent = t("sources.exchangeReject");
        nein.addEventListener("click", () => setzeBoersenZuordnung(e.slug, z, "abgelehnt"));
        zeile.append(nein);
      }
      kasten.append(zeile);
    }
  }
  if (!irgendwelche) {
    kasten.append(hinweisZeile(t("sources.exchangeAssignNone")));
  }
}

async function aktualisiereBoersenZuordnungen() {
  await mitZuordnungLauf("Zuordnung startet…", (sek, n) => (
    typeof n === "number"
      ? `Zuordnung läuft noch, ${sek} s… · ${formatZahl(n)} Zuweisungen`
      : `Zuordnung läuft noch, ${sek} s…`
  ), async () => {
    const erg = await api("/exchange-reports/zuordnungen/vorschlagen", {
      methode: "POST",
      daten: {},
      timeoutMs: 120_000,
    });
    const luecken = (erg.exchanges || []).reduce((n, e) => n + (e.luecken || []).length, 0);
    const hop = (erg.exchanges || []).reduce((n, e) => n + (e.kein_hop || []).length, 0);
    const n = (erg.exchanges || []).reduce((s, e) => s + ((e.zuordnungen || []).length), 0);
    if (luecken) meldung(t("sources.exchangeLuecken", { anzahl: formatZahl(luecken) }), "info");
    if (hop) meldung(t("sources.exchangeKeinHop", { anzahl: formatZahl(hop) }), "info");
    await ladeBoersenZuordnungen();
    return n;
  }, (n) => `Zuordnung fertig: ${formatZahl(n || 0)} Zuweisungen.`, { zuweisungen: true });
}

async function automatchBoersenZuordnungen() {
  await mitZuordnungLauf("Automatch startet…", (sek) => `Automatch läuft noch, ${sek} s…`, async () => {
    const erg = await api("/exchange-reports/zuordnungen/automatch", {
      methode: "POST",
      daten: {},
      timeoutMs: 120_000,
    });
    const n = (erg.exchanges || []).reduce((s, e) => s + Number(e.bestaetigt || 0), 0);
    meldung(t("sources.exchangeAutomatchDone", { anzahl: formatZahl(n) }), n ? "gut" : "info");
    await ladeBoersenZuordnungen();
    return n;
  }, (n) => `Automatch fertig: ${formatZahl(n || 0)} bestätigt.`);
}

async function setzeBoersenZuordnung(slug, z, status) {
  try {
    await api("/exchange-reports/zuordnungen", {
      methode: "POST",
      daten: {
        slug,
        konto: z.konto,
        auszahlung_ref: z.auszahlung_ref,
        status,
        txid: z.txid,
        vout: z.vout,
        sats_onchain: z.sats_onchain,
        methode: z.methode,
      },
    });
    await ladeBoersenZuordnungen();
  } catch (fehler) {
    meldung(fehler.message, "krit");
  }
}

function zeichneKursHistorie(stand) {
  const kasten = $("#kurs-historie-status");
  if (!kasten) return;
  kasten.replaceChildren();
  const listen = stand?.histories || [];
  if (!listen.length) {
    kasten.append(hinweisZeile("Keine Kurs-Historie geladen."));
    return;
  }
  for (const h of listen) {
    const zeile = document.createElement("div");
    zeile.className = "sanktions-zeile";
    if (!h.ok) {
      zeile.append(pille("warn", h.currency || "?"));
      zeile.append(document.createTextNode(
        ` ${h.error || t("sources.rates.noFile")}`,
      ));
    } else {
      zeile.append(pille("gut", h.currency));
      const von = h.from || "?";
      const bis = h.to || "?";
      const tage = Number(h.days || 0).toLocaleString(formatLocale());
      const quelle = h.source === "bundle" ? t("sources.rates.bundled")
        : h.source === "cache" ? t("sources.rates.cache")
          : (h.source || "?");
      zeile.append(document.createTextNode(
        ` ${t("sources.rates.line", { days: tage, from: von, to: bis, source: quelle })}`,
      ));
    }
    kasten.append(zeile);
  }
}

async function ladeKursHistorie() {
  try {
    const stand = await api("/price/history");
    Zustand.kursHistorie = stand;
    zeichneKursHistorie(stand);
  } catch (fehler) {
    const kasten = $("#kurs-historie-status");
    if (kasten) {
      kasten.replaceChildren(hinweisZeile(
        /Token fehlt|token missing/i.test(fehler.message || "")
          ? t("history.priceTokenMissing")
          : `${t("sources.rates")}: ${übersetzeServerMeldung(fehler.message)}`,
      ));
    }
  }
}

async function starteKursHistorieSync() {
  logZeile(t("ui.hard.2db4778e8b"));
  try {
    const stand = await api("/price/history/sync", {
      methode: "POST",
      daten: {},
    });
    for (const zeile of stand.log || []) logZeile(zeile);
    Zustand.kursHistorie = {
      histories: stand.histories || [],
      price_history_opt_in: true,
    };
    zeichneKursHistorie(Zustand.kursHistorie);
    // Spot/Serie neu — frische Tage sollen Umrechnung und Kopfzeile sehen.
    Zustand.kursSerie = null;
    Zustand.kursWarnGeloggt = false;
    try {
      await Promise.all([ladeSpotkurs({ laut: false }), ladeKursSerie()]);
    } catch (_e) { /* Spot loggt selbst */ }
    meldung(
      stand.ok ? t("sources.ratesSyncDone") : t("sources.ratesSyncPartial"),
      stand.ok ? "gut" : "warn",
    );
  } catch (fehler) {
    meldung(fehler.message, "krit");
  }
}

let _kursImportWaehrung = "EUR";

function starteKursImport(waehrung) {
  _kursImportWaehrung = waehrung;
  const feld = $("#kurs-csv-datei");
  if (feld) feld.click();
}

function liesKursCsvDatei(ereignis) {
  const datei = ereignis.target.files && ereignis.target.files[0];
  ereignis.target.value = "";
  if (!datei) return;
  const waehrung = _kursImportWaehrung || "EUR";
  logZeile(t("ui.hard.86d64de416", { ccy: waehrung, name: datei.name }));
  const leser = new FileReader();
  leser.onload = async () => {
    try {
      const ergebnis = await api("/price/import", {
        methode: "POST",
        daten: {
          currency: waehrung,
          csv: String(leser.result || ""),
          filename: datei.name,
          ersetzen: false,
        },
      });
      const tage = Number(ergebnis.days || 0).toLocaleString(formatLocale());
      const neu = Number(ergebnis.imported || 0).toLocaleString(formatLocale());
      logZeile(
        `Kurs-CSV ${waehrung}: ${neu} Zeilen gelesen, ${tage} Tage im Cache`
        + (ergebnis.from && ergebnis.to
          ? ` (${ergebnis.from} – ${ergebnis.to}).`
          : "."),
        true,
      );
      meldung(t("ui.hard.ad9ac58e28", { ccy: waehrung }), "gut");
      Zustand.kursSerie = null;
      await Promise.all([ladeKursHistorie(), ladeKursSerie()]);
    } catch (fehler) {
      logZeile(t("ui.hard.0e8ba65bab", { msg: fehler.message }), true);
      meldung(fehler.message, "krit");
    }
  };
  leser.onerror = () => {
    logZeile(t("ui.hard.35e1e02ff2"), true);
    meldung(t("common.fileUnreadable"), "krit");
  };
  leser.readAsText(datei);
}

/* --- quellen-ui --- */
/**
 * Hoch-private Quelle verdrängt mäßig/gering (Auto-Vorrang), solange sie
 * nicht nachweislich unerreichbar ist.
 */
function quelleHochVerdraengt(quellen) {
  return (quellen || []).some(
    (q) => q && q.privacy === "hoch" && q.configured && q.reachable !== false,
  );
}

/**
 * Farbe der Erläuterungsnotiz unter einer Datenquelle.
 * - grün: konfiguriert und Privatsphäre hoch
 * - grau: nicht konfiguriert; Liste geladen aber unverbunden; oder mäßig/gering
 *   und von einer Hoch-Privatsphäre-Quelle verdrängt
 * - gelb: mäßig/gering mit bestehender und genutzter Verbindung
 */
function quelleNotizKlasse(quelle, quellen) {
  if (!quelle.configured) return "quelle-notiz notiz-inaktiv";
  if (quelle.privacy === "hoch") return "quelle-notiz notiz-hoch";
  // Nur gelb bei echter, genutzter Verbindung — geladene Liste allein bleibt grau.
  if (quelle.reachable !== true || quelleHochVerdraengt(quellen)) {
    return "quelle-notiz notiz-inaktiv";
  }
  return "quelle-notiz";
}

/**
 * Privatsphäre-Pille: mäßig/gering erst bei genutzter Verbindung färben.
 */
function quellePrivacyStufe(quelle, quellen) {
  if (!quelle.configured) return "neutral";
  if (quelle.privacy === "hoch") return "gut";
  if (quelle.reachable !== true || quelleHochVerdraengt(quellen)) {
    return "neutral";
  }
  return ({ "mäßig": "warn", gering: "krit" }[quelle.privacy] || "neutral");
}

/**
 * Gelbe „Verbindung im Aufbau…“-Pille nur während eines echten Checks
 * für Quellen, die der Check gerade anfasst — nicht bei idle reachable=null
 * und nicht bei öffentlich, wenn P2P/Eigen Vorrang hat oder Opt-in aus ist.
 */
function quelleZeigtVerbindungsaufbau(quelle, quellen) {
  if (!quelle || !quelle.configured) return false;
  if (!Zustand.peerCheckLaeuft) return false;
  if (quelle.reachable === true || quelle.reachable === false) return false;
  if (quelle.key === "public_onion" || quelle.key === "clearnet") {
    if (!Zustand.config?.oeffentliche_electrum) return false;
    if (quelleHochVerdraengt(quellen)) return false;
    // Gewählte Zeile allein: die andere Familie wird nicht mitgeprüft.
    const art = String(Zustand.oeffentlicheArt || "");
    if (art === "onion" && quelle.key !== "public_onion") return false;
    if (art === "clearnet" && quelle.key !== "clearnet") return false;
  }
  return true;
}

function liesEingabeWert(eingabe) {
  return eingabe.type === "checkbox"
    ? (eingabe.checked ? "true" : "false")
    : String(eingabe.value ?? "");
}

function setzeEingabeWert(eingabe, wert) {
  if (eingabe.type === "checkbox") {
    eingabe.checked = wert === "true" || wert === "1";
  } else {
    eingabe.value = wert;
  }
}

/**
 * Electrs-Verbindung steht, die übrige Quellenprüfung läuft noch.
 * Das offene Formular übernimmt TLS sofort. Port nur, wenn der Nutzer
 * ihn nicht gerade selbst ändert. Sonst schreibt Übernehmen den alten Port
 * über den Treffer.
 */
function wendeElectrsFormularStand(felder) {
  const werte = {};
  for (const [key, wert] of Object.entries(felder || {})) {
    if (wert == null) continue;
    werte[key] = String(wert);
  }
  if (!Object.keys(werte).length) return;
  const sources = Zustand.config && Zustand.config.sources;
  if (Array.isArray(sources)) {
    Zustand.config.sources = sources.map((q) => {
      if (!q || q.key !== "own_fulcrum" || !Array.isArray(q.felder)) return q;
      return {
        ...q,
        felder: q.felder.map((f) => (
          Object.prototype.hasOwnProperty.call(werte, f.key)
            ? { ...f, value: werte[f.key] }
            : f
        )),
      };
    });
  }
  const form = document.querySelector(
    '#quellen-liste [data-quelle-key="own_fulcrum"] .quelle-formular',
  );
  if (!form || form.hidden) return;
  for (const eingabe of form.querySelectorAll("[data-key]")) {
    const key = eingabe.dataset.key;
    if (!Object.prototype.hasOwnProperty.call(werte, key)) continue;
    const aktuell = liesEingabeWert(eingabe);
    const server = eingabe.dataset.serverValue ?? "";
    if (key !== "FULCRUM_SSL" && aktuell !== server) continue;
    setzeEingabeWert(eingabe, werte[key]);
    eingabe.dataset.serverValue = liesEingabeWert(eingabe);
  }
}

/**
 * Offene Bearbeitungsformulare überstehen das Neuzeichnen der Liste.
 * Geänderte Felder (noch nicht übernommen) bleiben, inklusive Fokus.
 * Unberührte Felder übernehmen den neuen Serverstand.
 */
function merkeOffeneQuellenFormulare() {
  const offen = new Map();
  for (const form of document.querySelectorAll("#quellen-liste .quelle-formular")) {
    if (form.hidden) continue;
    const key = form.closest("[data-quelle-key]")?.dataset.quelleKey;
    if (!key) continue;
    const werte = {};
    let fokus = "";
    let selectionStart = null;
    let selectionEnd = null;
    const aktiv = document.activeElement;
    for (const eingabe of form.querySelectorAll("[data-key]")) {
      const feldKey = eingabe.dataset.key;
      if (!feldKey) continue;
      const wert = liesEingabeWert(eingabe);
      const server = eingabe.dataset.serverValue ?? "";
      if (wert !== server) werte[feldKey] = wert;
      if (eingabe === aktiv) {
        fokus = feldKey;
        if (typeof eingabe.selectionStart === "number") {
          selectionStart = eingabe.selectionStart;
          selectionEnd = eingabe.selectionEnd;
        }
      }
    }
    offen.set(key, { werte, fokus, selectionStart, selectionEnd });
  }
  return offen;
}

function stelleQuellenFokusWiederHer(form, gemerkt) {
  if (!gemerkt || !gemerkt.fokus || !form) return;
  let ziel = null;
  for (const eingabe of form.querySelectorAll("[data-key]")) {
    if (eingabe.dataset.key === gemerkt.fokus) {
      ziel = eingabe;
      break;
    }
  }
  if (!ziel || ziel.disabled) return;
  if (typeof ziel.focus === "function") ziel.focus();
  if (
    gemerkt.selectionStart != null
    && typeof ziel.setSelectionRange === "function"
  ) {
    try {
      ziel.setSelectionRange(gemerkt.selectionStart, gemerkt.selectionEnd);
    } catch (_) {
      /* Zahl- oder Auswahlfeld hat keine Textauswahl */
    }
  }
}

function zeichneQuellen(quellen) {
  const behaelter = $("#quellen-liste");
  if (!behaelter) return;
  const formularOffen = merkeOffeneQuellenFormulare();
  behaelter.replaceChildren();
  const liste = quellen || [];

  for (const quelle of liste) {
    if (quelle.ausgeblendet) continue;
    const bridgeManaged = start9BridgeManaged(quelle);
    const block = document.createElement("div");
    block.dataset.quelleKey = quelle.key || "";
    const zeile = document.createElement("div");
    zeile.className = "quelle-zeile";
    if (!quelle.configured) zeile.classList.add("nicht-konfiguriert");

    const rang = document.createElement("span");
    rang.className = "quelle-rang";
    rang.textContent = quelle.rank;

    const name = document.createElement("span");
    name.className = "quelle-name";
    const anzeigename = quelleName(quelle);
    name.textContent = anzeigename;

    const detail = document.createElement("span");
    detail.className = "quelle-detail";
    detail.textContent = quelleDetail(quelle);

    const rechts = document.createElement("span");
    rechts.className = "quelle-rechts";

    if (quelle.configured && quelle.reachable === true) {
      rechts.append(pille("gut", t("sources.reachable")));
    } else if (quelle.configured && quelle.reachable === false) {
      rechts.append(pille("krit", t("sources.unreachable")));
    } else if (quelleZeigtVerbindungsaufbau(quelle, liste)) {
      rechts.append(pille("warn", t("sources.connecting")));
    }
    // Sonst keine Status-Pille: Liste geladen, aber gerade nicht genutzt
    // (z. B. öffentlich nach „P2P / kappen“) → grau über Notiz/Privatsphäre.
    rechts.append(pille(quellePrivacyStufe(quelle, liste), privacyLabel(quelle.privacy)));

    const formular = document.createElement("div");
    formular.className = "quelle-formular";
    formular.hidden = true;

    if (quelle.editierbar) {
      const stift = document.createElement("button");
      stift.type = "button";
      stift.className = "stift";
      stift.textContent = "✎";
      stift.title = bridgeManaged
        ? t("sources.start9BridgeHint")
        : t("sources.editTitle", { name: anzeigename });
      stift.disabled = bridgeManaged;
      stift.setAttribute("aria-expanded", "false");
      stift.addEventListener("click", () => {
        const auf = formular.hidden;
        if (auf && formular.childElementCount === 0) {
          formular.append(quellenFormular(quelle, formular));
        }
        formular.hidden = !auf;
        stift.setAttribute("aria-expanded", String(auf));
      });
      if (formularOffen.has(quelle.key)) {
        const gemerkt = formularOffen.get(quelle.key);
        const form = quellenFormular(quelle, formular, gemerkt);
        formular.append(form);
        formular.hidden = false;
        stift.setAttribute("aria-expanded", "true");
        stelleQuellenFokusWiederHer(form, gemerkt);
      }
      rechts.append(stift);
    }

    // Papierkorb für eigene Nodes hier; P2P erst hinter „Verbinden“
    // (gleiche Reihenfolge wie Electrum: Aktion, dann 🗑).
    if (quelle.verwerfbar && quelle.key !== "bip158") {
      const korb = document.createElement("button");
      korb.type = "button";
      korb.className = "stift papierkorb";
      korb.textContent = "🗑";
      korb.title = bridgeManaged
        ? t("sources.start9BridgeHint")
        : t("sources.discardTitle", { name: anzeigename });
      korb.disabled = bridgeManaged;
      korb.addEventListener("click", () => verwerfeQuelle(quelle));
      rechts.append(korb);
    }

    if (quelle.laden_url && quelle.laden_filter) {
      const laden = document.createElement("button");
      laden.type = "button";
      laden.className = "knopf knopf-klein";
      laden.textContent = t("sources.connect");
      laden.title = t("sources.connectPublicTitle");
      laden.addEventListener("click", () => verbindeOeffentlicheElectrum(quelle, laden));
      rechts.append(laden);
      // Papierkorb hinter dem Verbinden-Knopf: nur die Serverliste, nicht Opt-in.
      if (quelle.configured) {
        const listeKorb = document.createElement("button");
        listeKorb.type = "button";
        listeKorb.className = "stift papierkorb";
        listeKorb.textContent = "🗑";
        listeKorb.title = t("sources.clearListTitle", { name: anzeigename });
        listeKorb.addEventListener("click", () => loescheElectrumListe(quelle));
        rechts.append(listeKorb);
      }
    }

    if (quelle.key === "bip158") {
      const datum = document.createElement("input");
      datum.type = "date";
      datum.className = "quelle-start-datum";
      datum.min = "2009-01-03";
      datum.title = t("sources.bip158DateTitle");
      datum.disabled = bridgeManaged;

      const hoehe = document.createElement("input");
      hoehe.type = "number";
      hoehe.className = "quelle-start-hoehe";
      hoehe.min = "0";
      hoehe.step = "1";
      hoehe.inputMode = "numeric";
      hoehe.placeholder = t("sources.bip158StartPlaceholder");
      hoehe.title = t("sources.bip158StartTitle");
      hoehe.disabled = bridgeManaged;
      const startWert = quelle.start_height != null
        ? String(quelle.start_height)
        : "";
      hoehe.value = startWert;
      hoehe.dataset.savedValue = startWert;
      hoehe.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          hoehe.blur();
        }
      });
      hoehe.addEventListener("change", () => speichereBip158StartHoehe(hoehe, datum));

      datum.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          datum.blur();
        }
      });
      // Erst beim Verlassen — type=date feuert change schon beim Tippen.
      datum.addEventListener("blur", () => speichereBip158ScanDatum(datum, hoehe));
      fuelleBip158DatumFeld(datum, startWert);

      rechts.append(
        quelleScanFeld(t("sources.bip158DateLabel"), datum),
        quelleScanFeld(t("sources.bip158StartLabel"), hoehe),
      );

      const verbinden = document.createElement("button");
      verbinden.type = "button";
      verbinden.className = "knopf knopf-klein";
      verbinden.textContent = t("sources.connect");
      verbinden.title = t("sources.connectP2pTitle");
      verbinden.disabled = bridgeManaged;
      verbinden.addEventListener("click", () => verbindeP2p(quelle, verbinden));
      rechts.append(verbinden);

      const abgleich = document.createElement("button");
      abgleich.type = "button";
      abgleich.className = "knopf knopf-klein";
      abgleich.textContent = t("sources.checkP2pWalks");
      abgleich.title = t("sources.checkP2pWalksTitle");
      abgleich.disabled = bridgeManaged;
      abgleich.addEventListener("click", () => starteP2pWalkAbgleich(abgleich));
      rechts.append(abgleich);
      if (quelle.verwerfbar) {
        const korb = document.createElement("button");
        korb.type = "button";
        korb.className = "stift papierkorb";
        korb.textContent = "🗑";
        korb.title = bridgeManaged
          ? t("sources.start9BridgeHint")
          : t("sources.disableP2pTitle");
        korb.disabled = bridgeManaged;
        korb.addEventListener("click", () => verwerfeQuelle(quelle));
        rechts.append(korb);
      }
    }

    zeile.append(rang, name, detail, rechts);

    const notizText = quelleNotiz(quelle);
    if (notizText) {
      const notiz = document.createElement("span");
      notiz.className = quelleNotizKlasse(quelle, liste);
      notiz.textContent = notizText;
      zeile.append(notiz);
    }
    if (bridgeManaged) {
      const hinweis = document.createElement("span");
      hinweis.className = "quelle-notiz notiz-inaktiv";
      hinweis.textContent = t("sources.start9BridgeHint");
      zeile.append(hinweis);
    }

    block.append(zeile, formular);
    behaelter.append(block);
  }
}

async function verwerfeQuelle(quelle) {
  const ok = window.confirm(
    quelle.key === "bip158"
      ? t("sources.confirmDisableP2p")
      : t("sources.confirmDiscard", { name: quelleName(quelle) }),
  );
  if (!ok) return;
  merkeQuellenAenderung();
  try {
    const ergebnis = await api(`/config/source/${encodeURIComponent(quelle.key)}`, {
      methode: "DELETE",
    });
    // P2P-Papierkorb bricht Header/Scan-Jobs serverseitig ab — UI mitziehen.
    if (quelle.key === "bip158") {
      const cancelled = Array.isArray(ergebnis.cancelled_jobs)
        ? ergebnis.cancelled_jobs
        : [];
      if (
        Zustand.rescanJob
        && (cancelled.includes(Zustand.rescanJob) || cancelled.length)
      ) {
        beendeRescan(t("sources.p2pJobsCancelled"), false);
      }
      if (cancelled.length) {
        meldung(t("sources.p2pJobsCancelled"), "warn");
      }
      await ladeJobsNav();
    }
    // Zuerst Server-Antwort (P2P-Schalter aus), dann Config — sonst hält
    // uebernehmeQuellenErreichbarkeit kurz den alten „an“-Stand.
    if (Zustand.config && Array.isArray(ergebnis.sources)) {
      Zustand.config.sources = ergebnis.sources;
    }
    await ladeConfig();
    // Nach ladeConfig nochmals DELETE-Stand für bip158 erzwingen, falls Merge
    // reachable/peers aus Altlasten mischt — configured kommt aus .env.
    if (Array.isArray(ergebnis.sources)) {
      const nach = Object.create(null);
      for (const q of ergebnis.sources) {
        if (q && q.key) nach[q.key] = q;
      }
      Zustand.config.sources = (Zustand.config.sources || []).map((q) => {
        const frisch = nach[q.key];
        if (!frisch) return q;
        if (q.key === "bip158" || !frisch.configured) {
          return {
            ...frisch,
            reachable: frisch.configured ? q.reachable : null,
            peer_count: frisch.configured ? (q.peer_count || 0) : 0,
            peer_hosts: frisch.configured ? (q.peer_hosts || []) : [],
          };
        }
        return q;
      });
    }
    merkeQuellenAenderung();
    zeichneDatenquellenAnsicht();
    zeichneKopfStatus(Zustand.config.sources);
    meldung(
      quelle.key === "bip158"
        ? t("sources.p2pDisabled")
        : t("sources.discarded", { name: quelleName(quelle) }),
      "warn",
    );
    // Node-Check nachziehen (nächste Quelle), P2P nicht wieder „an“ malen.
    pruefeNodeStatus();
  } catch (fehler) {
    meldung(fehler.message, "krit");
  }
}

/**
 * „Verbinden“ holt die Liste, wenn sie fehlt oder älter als einen Tag ist,
 * fragt die Freigabe und prüft danach nur diese Server-Art.
 * Ohne Ja bleibt alles unverbunden.
 */
async function verbindeOeffentlicheElectrum(quelle, knopf) {
  const vorher = knopf.textContent;
  knopf.disabled = true;
  knopf.textContent = t("common.loadingEllipsis");
  Zustand._oeffentlichVerbindenLaeuft = true;
  Zustand._oeffentlichWahl = quelle.laden_filter;
  Zustand.oeffentlicheArt = quelle.laden_filter;
  try {
    if (!Zustand.config?.oeffentliche_electrum) {
      const erlaubt = await frageOeffentlicheElectrum();
      if (!erlaubt || !Zustand.config?.oeffentliche_electrum) return;
    }
    // Familie festlegen, bevor irgendein Check Clearnet und Onion mischt.
    await api("/source/oeffentlich", {
      methode: "POST",
      daten: { erlauben: true, art: quelle.laden_filter },
    });
    const liste = await api("/config/electrum-servers", {
      methode: "POST",
      daten: { filter: quelle.laden_filter, verbinden: true },
    });
    if (Array.isArray(liste.sources) && Zustand.config) {
      Zustand.config.sources = liste.sources;
    }
    if (liste.refreshed) {
      meldung(übersetzeLogText(liste.message || t("sources.listAdopted")), "gut");
    }
    await testeEigenenNode(knopf);
  } catch (fehler) {
    meldung(fehler.message, "krit");
  } finally {
    Zustand._oeffentlichVerbindenLaeuft = false;
    Zustand._oeffentlichWahl = "";
    if (knopf.isConnected) {
      knopf.disabled = false;
      knopf.textContent = vorher;
    }
  }
}

function quelleScanFeld(labelText, eingabe) {
  const wrap = document.createElement("label");
  wrap.className = "quelle-scan-feld";
  if (eingabe.title) wrap.title = eingabe.title;
  const text = document.createElement("span");
  text.className = "quelle-scan-label";
  text.textContent = labelText;
  wrap.append(text, eingabe);
  return wrap;
}

function p2pScanDatumCache() {
  if (!Zustand._p2pScanDatumNachHoehe) {
    Zustand._p2pScanDatumNachHoehe = Object.create(null);
  }
  return Zustand._p2pScanDatumNachHoehe;
}

function merkeP2pScanDatum(hoehe, datum) {
  const h = String(hoehe || "").trim();
  const d = String(datum || "").trim();
  if (!h || !d) return;
  p2pScanDatumCache()[h] = d;
}

async function p2pScanZeitUmrechnen({ hoehe, datum }) {
  const params = new URLSearchParams();
  if (hoehe != null && hoehe !== "") params.set("hoehe", String(hoehe));
  else if (datum) params.set("datum", String(datum));
  else return null;
  return api(`/p2p/scan-zeit?${params.toString()}`);
}

function fuelleBip158DatumFeld(datumFeld, hoeheWert) {
  if (!datumFeld) return;
  const h = String(hoeheWert || "").trim();
  if (!h) {
    datumFeld.value = "";
    datumFeld.dataset.savedValue = "";
    return;
  }
  const cached = p2pScanDatumCache()[h];
  if (cached) {
    datumFeld.value = cached;
    datumFeld.dataset.savedValue = cached;
    return;
  }
  const lauf = (Zustand._p2pDatumLauf = (Zustand._p2pDatumLauf || 0) + 1);
  p2pScanZeitUmrechnen({ hoehe: h }).then((ergebnis) => {
    if (lauf !== Zustand._p2pDatumLauf) return;
    if (!datumFeld.isConnected) return;
    const iso = ergebnis && ergebnis.date;
    if (!iso) return;
    merkeP2pScanDatum(h, iso);
    datumFeld.value = iso;
    datumFeld.dataset.savedValue = iso;
  }).catch(() => {});
}

/** P2P-Zeile: Datum → Höhe umrechnen, nur die Höhe speichern. */
async function speichereBip158ScanDatum(datumFeld, hoeheFeld) {
  if (!datumFeld || datumFeld.disabled || !hoeheFeld) return;
  const roh = String(datumFeld.value || "").trim();
  if (!roh) return;
  if (datumFeld.dataset.savedValue === roh) return;
  Zustand._p2pDatumLauf = (Zustand._p2pDatumLauf || 0) + 1;
  datumFeld.disabled = true;
  try {
    const ergebnis = await p2pScanZeitUmrechnen({ datum: roh });
    const n = Number(ergebnis && ergebnis.height);
    if (!Number.isInteger(n) || n < 0) {
      meldung(t("sources.bip158DateInvalid"), "krit");
      return;
    }
    hoeheFeld.value = String(n);
    merkeP2pScanDatum(n, roh);
    datumFeld.dataset.savedValue = roh;
  } catch (fehler) {
    meldung(fehler.message, "krit");
    return;
  } finally {
    if (datumFeld.isConnected) datumFeld.disabled = false;
  }
  await speichereBip158StartHoehe(hoeheFeld, datumFeld, { datumSchonGesetzt: true });
}

/** P2P-Zeile: Start­höhe speichern (kein Stift-Dialog mehr). */
async function speichereBip158StartHoehe(eingabe, datumFeld, optionen) {
  if (!eingabe || eingabe.disabled) return;
  const roh = String(eingabe.value || "").trim();
  if (!roh) return;
  const n = Number(roh);
  if (!Number.isFinite(n) || n < 0 || !Number.isInteger(n)) {
    meldung(t("sources.bip158StartInvalid"), "krit");
    return;
  }
  const vorher = eingabe.dataset.savedValue;
  const nurDatum = optionen && optionen.datumSchonGesetzt;
  if (!nurDatum && datumFeld && datumFeld.isConnected) {
    try {
      const ergebnis = await p2pScanZeitUmrechnen({ hoehe: n });
      if (ergebnis && ergebnis.date) {
        merkeP2pScanDatum(n, ergebnis.date);
        datumFeld.value = ergebnis.date;
        datumFeld.dataset.savedValue = ergebnis.date;
      }
    } catch (_) {
      /* Höhe gilt trotzdem; Datum bleibt leer oder alt. */
    }
  }
  if (vorher != null && vorher === String(n)) return;
  eingabe.disabled = true;
  merkeQuellenAenderung();
  try {
    const ergebnis = await api("/config/source", {
      methode: "PUT",
      daten: {
        source: "bip158",
        values: { BIP158_START_HEIGHT: String(n) },
      },
    });
    merkeQuellenAenderung();
    await ladeConfig();
    if (Array.isArray(ergebnis.sources) && Zustand.config) {
      Zustand.config.sources = ergebnis.sources;
    }
    eingabe.dataset.savedValue = String(n);
    zeichneQuellen(Zustand.config?.sources || ergebnis.sources || []);
    meldung(t("sources.bip158StartSaved", { n }), "gut");
  } catch (fehler) {
    meldung(fehler.message, "krit");
    eingabe.disabled = false;
  }
}

function beobachteP2pWalk(jobId) {
  const timer = setInterval(async () => {
    try {
      const job = await api(`/jobs/${jobId}`);
      if (job.running) return;
      clearInterval(timer);
      const stand = job.result || {};
      const ent = stand.entdeckung || {};
      const entText = ent.ok
        ? `${ent.gefunden}/${ent.soll}`
        : `${ent.gefunden ?? "?"}/${ent.soll ?? "?"}, fehlend ${ent.fehlend ?? "?"}`;
      if (job.status === "done" && stand.ok) {
        meldung(
          t("sources.checkP2pWalksDone", { n: stand.verglichen, g: stand.gesamt }),
          "gut",
        );
      } else if (job.status === "done") {
        meldung(
          t("sources.checkP2pWalksDiff", {
            e: entText,
            n: stand.verglichen, g: stand.gesamt, d: stand.abweichungen,
          }),
          "krit",
        );
      } else if (job.status === "cancelled") {
        meldung(t("sources.checkP2pWalksCancelled"), "warn");
      } else {
        meldung(job.error || t("sources.checkP2pWalksFailed"), "krit");
      }
    } catch (_) {
      clearInterval(timer);
    }
  }, 1500);
}

/** Reiner P2P-Walk gegen gespeicherte Electrs-Herkunft. */
async function starteP2pWalkAbgleich(knopf) {
  const vorher = knopf.textContent;
  knopf.disabled = true;
  knopf.textContent = t("common.loadingEllipsis");
  try {
    const ergebnis = await api("/p2p/walk-abgleich", { methode: "POST" });
    meldung(t("sources.checkP2pWalksStarted", { n: ergebnis.utxos || 0 }), "gut");
    await ladeJobsNav();
    if (ergebnis.job_id) beobachteP2pWalk(ergebnis.job_id);
  } catch (fehler) {
    meldung(fehler.message, "krit");
  } finally {
    knopf.disabled = false;
    knopf.textContent = vorher;
  }
}

/** P2P-Zeile: „Verbinden“ schaltet Compact Filter ein (früher Checkbox). */
async function verbindeP2p(quelle, knopf) {
  const vorher = knopf.textContent;
  knopf.disabled = true;
  knopf.textContent = t("common.loadingEllipsis");
  const hatteOeffentlich = oeffentlicheElectrumNochAktiv();
  merkeQuellenAenderung();
  try {
    const ergebnis = await api("/config/source", {
      methode: "PUT",
      daten: { source: "bip158", values: { BIP158_P2P: "true" } },
    });
    merkeQuellenAenderung();
    await ladeConfig();
    const pending = Array.isArray(ergebnis.pending_sources)
      && ergebnis.pending_sources.length
      ? ergebnis.pending_sources
      : quellenPendingKeysNachSave("bip158");
    setzeQuellenPending(pending);
    zeichneQuellen(Zustand.config?.sources || ergebnis.sources || []);
    meldung(t("sources.appliedTesting"), "warn");
    try {
      const stand = await testeEigenenNode($("#quelle-pruefen"));
      meldung(
        t("sources.appliedResult", { stand: stand.label }),
        stand.gut ? "gut" : "krit",
      );
      if (hatteOeffentlich && p2pQuelleVerbunden()) {
        await frageP2pPrivatsphaereKappen();
      }
    } catch (testFehler) {
      meldung(t("sources.appliedTestFailed", { msg: testFehler.message }), "krit");
    }
  } catch (fehler) {
    meldung(fehler.message, "krit");
    knopf.disabled = false;
    knopf.textContent = vorher;
  }
}

async function loescheElectrumListe(quelle) {
  const ok = window.confirm(
    t("sources.confirmClearList", { name: quelleName(quelle) }),
  );
  if (!ok) return;
  merkeQuellenAenderung();
  try {
    const ergebnis = await api(`/config/source/${encodeURIComponent(quelle.key)}`, {
      methode: "DELETE",
    });
    merkeQuellenAenderung();
    await ladeConfig();
    zeichneQuellen(ergebnis.sources || Zustand.config.sources);
    meldung(t("sources.listCleared", { name: quelleName(quelle) }), "warn");
    pruefeNodeStatus();
  } catch (fehler) {
    meldung(fehler.message, "krit");
  }
}

function baueQuellenFeld(feld, quelle, gemerkt, bridgeManaged, extraKlasse, hinweisAlsTitel) {
  const zeile = document.createElement("label");
  zeile.className = extraKlasse ? `feld-zeile ${extraKlasse}` : "feld-zeile";

  const titel = document.createElement("span");
  titel.className = "feld-titel";
  titel.textContent = quelleFeldLabel(feld, quelle.key);

  let eingabe;
  if (feld.typ === "checkbox") {
    eingabe = document.createElement("input");
    eingabe.type = "checkbox";
    eingabe.checked = feld.value === "true" || feld.value === "1";
    eingabe.className = "feld-checkbox";
  } else if (feld.typ === "schalter") {
    eingabe = document.createElement("select");
    for (const [wert, text] of [["true", t("common.yes")], ["false", t("common.no")]]) {
      const option = document.createElement("option");
      option.value = wert;
      option.textContent = text;
      eingabe.append(option);
    }
    eingabe.value = feld.value === "true" ? "true" : "false";
  } else if (feld.typ === "liste") {
    eingabe = document.createElement("textarea");
    eingabe.rows = 4;
    eingabe.className = "mono";
    eingabe.value = feld.value;
  } else {
    eingabe = document.createElement("input");
    const zahl = feld.typ === "zahl";
    eingabe.type = feld.typ === "geheim" ? "password" : (zahl ? "number" : "text");
    eingabe.className = "mono";
    eingabe.value = feld.value;
    eingabe.autocomplete = "off";
    if (feld.typ === "geheim") {
      eingabe.placeholder = feld.gesetzt ? t("common.passwordKept") : "";
    }
    if (zahl) {
      eingabe.min = feld.key === "UTXO_SCAN_GAP_LIMIT" ? String(ELECTRS_GAP_MIN) : "1";
      eingabe.max = "10000";
      eingabe.step = "1";
      eingabe.inputMode = "numeric";
    }
  }
  eingabe.dataset.key = feld.key;
  eingabe.dataset.serverValue = liesEingabeWert(eingabe);
  const roh = gemerkt && gemerkt.werte;
  if (roh && Object.prototype.hasOwnProperty.call(roh, feld.key)) {
    setzeEingabeWert(eingabe, roh[feld.key]);
  }
  if (bridgeManaged) eingabe.disabled = true;
  if (feld.typ === "checkbox") zeile.append(eingabe, titel);
  else zeile.append(titel, eingabe);
  if (feld.typ === "geheim" && typeof haengeGeheimAuge === "function") {
    haengeGeheimAuge(eingabe);
  }

  const hinweisText = quelleFeldHinweis(feld, quelle.key);
  if (hinweisText) {
    if (feld.typ === "checkbox" || hinweisAlsTitel) {
      zeile.title = hinweisText;
    } else {
      const hinweis = document.createElement("span");
      hinweis.className = "feld-hinweis";
      hinweis.textContent = hinweisText;
      zeile.append(hinweis);
    }
  }
  return { zeile, eingabe };
}

/** Grenzen wie ``UTXO_SCAN_GAP_MIN``/``_MAX`` in core/wallet_sync_engine.py. */
const ELECTRS_GAP_MIN = 100;
const ELECTRS_GAP_MAX = 10000;

/** Leer = Vorgabe 100 (Zeile fällt aus der .env), sonst ganze Zahl 100…10.000. */
function electrsGapGueltig(roh) {
  const text = String(roh ?? "").trim();
  if (!text) return true;
  if (!/^\d+$/.test(text)) return false;
  const n = Number(text);
  return n >= ELECTRS_GAP_MIN && n <= ELECTRS_GAP_MAX;
}

function haengeQuellenFussAn(form, eingaben, quelle, behaelter, bridgeManaged) {
  const fuss = document.createElement("div");
  fuss.className = "formular-fuss";

  const meldungsfeld = document.createElement("span");
  meldungsfeld.className = "feld-hinweis";

  const abbrechen = document.createElement("button");
  abbrechen.type = "button";
  abbrechen.className = "knopf knopf-klein";
  abbrechen.textContent = t("common.close");
  abbrechen.addEventListener("click", () => {
    behaelter.hidden = true;
  });

  const speichern = document.createElement("button");
  speichern.type = "button";
  speichern.className = "knopf knopf-klein knopf-primaer";
  speichern.textContent = t("common.apply");
  speichern.disabled = bridgeManaged;
  speichern.addEventListener("click", async () => {
    meldungsfeld.textContent = "";
    const gapEingabe = eingaben.get("UTXO_SCAN_GAP_LIMIT");
    // badInput: Buchstaben im Zahlenfeld liefern sonst value "" (= Vorgabe).
    const gapKaputt = gapEingabe
      && ((gapEingabe.validity && gapEingabe.validity.badInput)
        || !electrsGapGueltig(gapEingabe.value));
    if (gapKaputt) {
      meldungsfeld.textContent = t("sources.electrsGapInvalid");
      gapEingabe.focus();
      return;
    }
    speichern.disabled = true;
    const werte = {};
    for (const [key, eingabe] of eingaben) {
      const zeile = eingabe.closest(".feld-zeile");
      if (eingabe.dataset.nurSichtbar === "1" && zeile && zeile.hidden) {
        continue;
      }
      werte[key] = eingabe.type === "checkbox"
        ? (eingabe.checked ? "true" : "false")
        : eingabe.value;
    }
    // Checks, die vor dem Speichern losliefen, haben den Host noch nicht.
    merkeQuellenAenderung();
    try {
      const ergebnis = await api("/config/source", {
        methode: "PUT",
        daten: { source: quelle.key, values: werte },
      });
      // Checks, die während des Speicherns die alte .env gelesen haben.
      merkeQuellenAenderung();
      await ladeConfig();
      // Alte grüne Pille verwerfen: grau bis der neue Connect steht.
      // Electrum: IP und Onion gelten beide als frisch — der Check probiert
      // beide, auch wenn vorher nur die IP stand und keine Verbindung da war.
      const pending = Array.isArray(ergebnis.pending_sources)
        && ergebnis.pending_sources.length
        ? ergebnis.pending_sources
        : quellenPendingKeysNachSave(quelle.key);
      setzeQuellenPending(pending);
      zeichneQuellen(Zustand.config?.sources || ergebnis.sources || []);
      meldung(t("sources.appliedTesting"), "warn");
      try {
        // Vierfach-Probe nur hier, und nur wenn die Angaben neu sind.
        const vierfach = quelle.key === "own_fulcrum" && eigeneElectrumFelderNeu(eingaben);
        // jubel:true — Staub nach jedem erfolgreichen Indexer-Übernehmen.
        const stand = await testeEigenenNode($("#quelle-pruefen"), { jubel: true, vierfach });
        if (vierfach) {
          for (const [key, eingabe] of eingaben) {
            if (key.startsWith("FULCRUM_")) {
              eingabe.dataset.serverValue = liesEingabeWert(eingabe);
            }
          }
        }
        meldung(
          t("sources.appliedResult", { stand: stand.label }),
          stand.gut
            || standHatHochPrivateVerbindung(stand, Zustand.config?.sources)
            ? "gut"
            : "krit",
        );
      } catch (testFehler) {
        meldung(t("sources.appliedTestFailed", { msg: testFehler.message }), "krit");
      }
    } catch (fehler) {
      meldungsfeld.textContent = fehler.message;
    } finally {
      if (speichern.isConnected) speichern.disabled = false;
    }
  });

  fuss.append(meldungsfeld, abbrechen, speichern);
  form.append(fuss);
}

function istOnionAdresse(roh) {
  let text = String(roh || "").trim();
  const tiefer = text.toLowerCase();
  for (const prefix of ["https://", "http://"]) {
    if (tiefer.startsWith(prefix)) {
      text = text.slice(prefix.length);
      break;
    }
  }
  const slash = text.indexOf("/");
  if (slash >= 0) text = text.slice(0, slash);
  const at = text.lastIndexOf("@");
  if (at >= 0) text = text.slice(at + 1);
  const colon = text.lastIndexOf(":");
  if (colon >= 0 && !text.toLowerCase().endsWith(".onion")) {
    const port = text.slice(colon + 1);
    if (/^\d+$/.test(port)) text = text.slice(0, colon);
  }
  return text.toLowerCase().endsWith(".onion");
}

function electrsQuellenFormular(quelle, behaelter, gemerkt) {
  const form = document.createElement("div");
  form.className = "electrs-formular";
  const bridgeManaged = start9BridgeManaged(quelle);
  const eingaben = new Map();
  const nachKey = new Map();
  for (const feld of quelle.felder) nachKey.set(feld.key, feld);

  const nimm = (key, extraKlasse) => {
    const feld = nachKey.get(key);
    if (!feld) return null;
    const { zeile, eingabe } = baueQuellenFeld(
      feld, quelle, gemerkt, bridgeManaged, extraKlasse, true,
    );
    eingaben.set(feld.key, eingabe);
    nachKey.delete(key);
    return zeile;
  };

  const reiheHost = document.createElement("div");
  reiheHost.className = "electrs-reihe";
  const hostZeile = nimm("FULCRUM_HOST");
  if (hostZeile) reiheHost.append(hostZeile);
  const proxyZeile = nimm("FULCRUM_TOR_PROXY");
  const proxyEingabe = eingaben.get("FULCRUM_TOR_PROXY");
  if (proxyEingabe) proxyEingabe.dataset.nurSichtbar = "1";
  if (proxyZeile) reiheHost.append(proxyZeile);
  const hostEingabe = eingaben.get("FULCRUM_HOST");
  const zeigeProxy = () => {
    if (!proxyZeile) return;
    proxyZeile.hidden = !(hostEingabe && istOnionAdresse(hostEingabe.value));
  };
  if (hostEingabe) hostEingabe.addEventListener("input", zeigeProxy);
  zeigeProxy();
  if (reiheHost.childElementCount) form.append(reiheHost);

  const reihePort = document.createElement("div");
  reihePort.className = "electrs-reihe-port";
  const port = nimm("FULCRUM_PORT");
  if (port) reihePort.append(port);
  const tls = nimm("FULCRUM_SSL", "feld-zeile-check");
  if (tls) reihePort.append(tls);
  if (reihePort.childElementCount) form.append(reihePort);

  // Gap-Limit der UTXO-Suche (.env UTXO_SCAN_GAP_LIMIT). Hinweis sichtbar,
  // nicht nur als Tooltip: höher findet mehr, scannt aber langsamer.
  const reiheGap = document.createElement("div");
  reiheGap.className = "electrs-reihe-gap";
  const gap = nimm("UTXO_SCAN_GAP_LIMIT");
  if (gap) {
    reiheGap.append(gap);
    const hinweis = document.createElement("p");
    hinweis.className = "electrs-gap-hinweis";
    hinweis.textContent = t("sources.electrsGapHint");
    reiheGap.append(hinweis);
  }
  if (reiheGap.childElementCount) form.append(reiheGap);

  for (const feld of nachKey.values()) {
    const { zeile, eingabe } = baueQuellenFeld(feld, quelle, gemerkt, bridgeManaged);
    eingaben.set(feld.key, eingabe);
    form.append(zeile);
  }

  haengeQuellenFussAn(form, eingaben, quelle, behaelter, bridgeManaged);
  return form;
}

/** Baut das Bearbeitungsformular einer Datenquelle. */
function quellenFormular(quelle, behaelter, gemerkt) {
  if (quelle.key === "own_fulcrum") {
    return electrsQuellenFormular(quelle, behaelter, gemerkt);
  }
  const form = document.createElement("div");
  const bridgeManaged = start9BridgeManaged(quelle);
  const eingaben = new Map();

  for (const feld of quelle.felder) {
    const { zeile, eingabe } = baueQuellenFeld(feld, quelle, gemerkt, bridgeManaged);
    eingaben.set(feld.key, eingabe);
    form.append(zeile);
  }

  haengeQuellenFussAn(form, eingaben, quelle, behaelter, bridgeManaged);
  return form;
}

async function ladeListenStatus() {
  const kasten = $("#listen-status");
  try {
    const status = await api("/sanctions");
    kasten.replaceChildren();

    const zeile = document.createElement("div");
    zeile.className = "sanktions-zeile";
    if (!status.vorhanden) {
      zeile.append(pille("warn", t("sanctions.noLists")));
      const text = document.createElement("span");
      text.textContent = t("sanctions.noListsHint");
      zeile.append(text);
      setzeText($("#listen-zusatz"), "");
    } else {
      zeile.append(pille("gut", t("common.loaded")));
      const text = document.createElement("span");
      text.textContent = t("sanctions.counts", {
        addresses: status.adressen.toLocaleString(formatLocale()),
        entities: status.entitaeten.toLocaleString(formatLocale()),
      });
      zeile.append(text);
      setzeText(
        $("#listen-zusatz"),
        status.stand ? t("sanctions.asOf", { when: formatZeitpunkt(status.stand) }) : ""
      );
    }

    const vorbehalt = document.createElement("span");
    vorbehalt.className = "vorbehalt";
    // Backend liefert DE-Hinweise; UI-Keys decken die bekannten ab.
    const hinweise = (status.hinweise || []).map((h) => {
      if (/Zahl je Quelle|count per source/i.test(h)) return t("sanctions.hintMultiList");
      if (/Fehler und veralten|errors and go stale/i.test(h)) return t("sanctions.hintFallible");
      return h;
    });
    vorbehalt.textContent = hinweise.join(" ");
    zeile.append(vorbehalt);
    kasten.append(zeile);

    if (status.quellen && status.quellen.length > 0) {
      const liste = document.createElement("div");
      liste.className = "quellen-liste";
      for (const quelle of status.quellen) {
        const eintrag = document.createElement("div");
        eintrag.className = "quelle-eintrag";
        const name = document.createElement("span");
        name.textContent = quelle.name;
        const anzahl = document.createElement("span");
        anzahl.textContent = quelle.adressen.toLocaleString(formatLocale());
        eintrag.append(name, anzahl);
        liste.append(eintrag);
      }
      kasten.append(liste);
    }
  } catch (fehler) {
    kasten.replaceChildren();
    const zeile = document.createElement("div");
    zeile.className = "sanktions-zeile";
    zeile.textContent = t("sanctions.statusUnavailable", { msg: fehler.message });
    kasten.append(zeile);
  }
}

async function aktualisiereListen() {
  const knopf = $("#listen-update");
  knopf.disabled = true;
  const imp = $("#listen-import");
  if (imp) imp.disabled = true;
  $("#listen-lauf").hidden = false;
  const abbruchKnopf = $("#listen-abbruch");
  if (abbruchKnopf) {
    abbruchKnopf.hidden = false;
    abbruchKnopf.disabled = false;
  }
  setzeText($("#listen-text"), t("common.downloadStarting"));

  const fertig = (meldung) => {
    clearInterval(timer);
    knopf.disabled = false;
    if (imp) imp.disabled = false;
    $("#listen-lauf").hidden = true;
    if (abbruchKnopf) abbruchKnopf.hidden = true;
    if (meldung) meldungListen(meldung);
    ladeListenStatus();
  };

  let jobId = null;
  let timer = null;
  if (abbruchKnopf) {
    abbruchKnopf.onclick = async () => {
      abbruchKnopf.disabled = true;
      setzeText($("#listen-text"), t("common.abortRequested"));
      if (jobId) {
        try {
          await api(`/jobs/${jobId}`, { methode: "DELETE" });
        } catch (_) {
          /* schon beendet */
        }
      }
    };
  }
  try {
    const job = await api("/sanctions/update", { methode: "POST", daten: {} });
    jobId = job.id;
  } catch (fehler) {
    fertig(`Aktualisierung fehlgeschlagen: ${fehler.message}`);
    return;
  }

  timer = setInterval(async () => {
    try {
      const job = await api(`/jobs/${jobId}`);
      setzeText($("#listen-text"), übersetzeLogText(job.message || t("common.runningEllipsis")));
      if (job.running) return;
      if (job.status === "cancelled") {
        fertig(t("common.cancelled"));
        return;
      }
      fertig(job.status === "done" ? "" : (übersetzeServerMeldung(job.error) || t("common.failed")));
    } catch (fehler) {
      fertig(fehler.message);
    }
  }, 1200);
}

/* --- mempool-status --- */
function zeichneMempoolStatus() {
  const instanz = Zustand.config?.mempool || {};
  const managed = sourcesFullyManaged();
  const kasten = document.getElementById(managed ? "mempool-status-managed" : "mempool-status");
  if (!kasten) return;
  kasten.replaceChildren();
  const stufen = {
    keine: ["warn", t("sources.detail.notSet")],
    lokal: ["gut", t("sources.ownNetwork")],
    oeffentlich: ["warn", t("sources.mempool.publicReachable")],
    fremd: ["krit", t("sources.mempool.publicService")],
  };
  const [art, beschriftung] = stufen[instanz.stufe] || stufen.keine;
  kasten.append(pille(art, beschriftung));
  const hinweisKey = {
    lokal: "sources.mempool.local",
    fremd: "sources.mempool.publicKnown",
    oeffentlich: "sources.mempool.publicOther",
  }[instanz.stufe];
  const text = document.createElement("span");
  text.textContent = hinweisKey ? t(hinweisKey) : (instanz.hinweis || "");
  kasten.append(text);
  const feld = document.getElementById(managed ? "mempool-url-managed" : "mempool-url");
  if (feld) feld.value = instanz.url || "";
}

/* --- mempool-save --- */
function mempoolUrlWirktOeffentlich(roh) {
  let text = String(roh || "").trim();
  if (!text) return false;
  try {
    // Kein /…/-Literal mit // — sonst stolpert der Klammer-Check in tests/test_web_js.
    if (!(text.startsWith("http://") || text.startsWith("https://"))) {
      text = `https://${text}`;
    }
    const u = new URL(text);
    const host = String(u.hostname || "").toLowerCase();
    if (!host) return false;
    if (host === "localhost" || host.endsWith(".localhost")) return false;
    if (host.endsWith(".onion")) return false;
    if (
      host.endsWith(".local")
      || host.endsWith(".lan")
      || host.endsWith(".internal")
      || host.endsWith(".home")
      || host.endsWith(".home.arpa")
      || host.endsWith(".test")
      || host.endsWith(".example")
      || host.endsWith(".invalid")
    ) {
      return false;
    }
    if (
      /^127\./.test(host)
      || /^10\./.test(host)
      || /^192\.168\./.test(host)
      || /^172\.(1[6-9]|2\d|3[01])\./.test(host)
    ) {
      return false;
    }
    // Hostname ohne Punkt → typisch LAN-Kurzname.
    if (!host.includes(".")) return false;
    return true;
  } catch (_) {
    return false;
  }
}

async function speichereMempool() {
  const managed = sourcesFullyManaged();
  const knopf = document.getElementById(managed ? "mempool-speichern-managed" : "mempool-speichern");
  if (!knopf) return;
  knopf.disabled = true;
  try {
    const feld = document.getElementById(managed ? "mempool-url-managed" : "mempool-url");
    const url = feld ? String(feld.value || "").trim() : "";
    let publicOptIn = false;
    if (url && mempoolUrlWirktOeffentlich(url)) {
      const ok = window.confirm(
        t("sources.mempool.publicConfirm"),
      );
      if (!ok) {
        // Abbruch: nicht speichern, Eingabe leeren.
        if (feld) feld.value = "";
        return;
      }
      publicOptIn = true;
    }
    await api("/config/mempool", {
      methode: "PUT",
      daten: { url, public_opt_in: publicOptIn },
    });
    await ladeConfig();
    zeichneMempoolStatus();
    zeichneKopfStatus(Zustand.config?.quellen || []);
    Zustand.traceListe = null;
    pagerCachesVerwerfen();
    verwerfeGezeichneteVerweise();
    meldung(t("sources.explorerSaved"), "gut");
  } catch (fehler) {
    meldung(t("settings.notSaved", { msg: fehler.message }), "krit");
  } finally {
    knopf.disabled = false;
  }
}

function eigeneElectrumFelderNeu(eingaben) {
  for (const [key, eingabe] of eingaben) {
    if (!key.startsWith("FULCRUM_")) continue;
    const jetzt = liesEingabeWert(eingabe);
    const vorher = eingabe.dataset.serverValue ?? "";
    if (String(jetzt) !== String(vorher)) return true;
  }
  return false;
}

/* --- node-test --- */
async function testeEigenenNode(knopf, opts = {}) {
  const vorher = knopf ? knopf.textContent : "";
  if (knopf) {
    knopf.disabled = true;
    knopf.textContent = t("common.testing");
  }
  if (eigenerNode(Zustand.config?.sources) || knopf) {
    logZeile(t("ui.hard.7c5b3235d4"));
  }
  const epoch = Zustand.quellenEpoch || 0;
  Zustand.peerCheckLaeuft = true;
  // Sofort „Verbindung im Aufbau…“ in Datenquellen, solange der Check läuft.
  if ($("#quellen-liste")?.childElementCount) {
    zeichneQuellen(Zustand.config?.sources || []);
  }
  try {
    const ergebnis = await apiSourceCheck({ vierfach: Boolean(opts.vierfach) });
    if ((Zustand.quellenEpoch || 0) !== epoch) {
      return peerStatusAusQuellen(Zustand.config?.sources || []);
    }
    const stand = nimmPeerStand(ergebnis, false);
    // Staub bei jedem erfolgreichen Speichern/Test einer hoch-privaten
    // Verbindung (Indexer/P2P) — auch nach IP-/Software-Wechsel.
    // Öffentliches Electrum: nie. Stiller Poll: nie.
    const bewusst = Boolean(knopf) || Boolean(opts.jubel);
    if (
      bewusst
      && standHatHochPrivateVerbindung(
        stand,
        Zustand.config?.sources || ergebnis.sources,
      )
    ) {
      jubelDatenquelleErfolg();
    }
    return stand;
  } finally {
    Zustand.peerCheckLaeuft = false;
    if ($("#quellen-liste")?.childElementCount) {
      zeichneQuellen(Zustand.config?.sources || []);
    }
    if (knopf) {
      knopf.disabled = false;
      knopf.textContent = vorher || "Eigenen Node testen";
    }
  }
}

async function pruefeNodeStatus() {
  try {
    await testeEigenenNode();
  } catch (_) {
    /* Kopfzeile bleibt beim letzten Stand — kein rotes Aufblitzen bei Netzfehlern zum eigenen Server. */
  }
}

