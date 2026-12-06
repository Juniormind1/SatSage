/** Auswerten · Tools. Weitere Werkzeuge kommen als eigene Karte dazu. */

let toolsPruefLauf = 0;
let toolsLetztes = null;

function toolsErgebnis(text, art) {
  const el = $("#tools-meine-ergebnis");
  if (!el) return;
  el.className = "tools-ergebnis" + (art ? " tools-ergebnis-" + art : "");
  setzeText(el, text || "");
  el.hidden = !text;
}

function zeichneToolsStatus(status, wallet) {
  const bekannt = status === "meine" || status === "fremd"
    || status === "keine_wallets" || status === "checking"
    || status === "preparing" || status === "ungueltig";
  const effektiv = bekannt ? status : (status ? "ungueltig" : "");
  toolsLetztes = effektiv ? { status: effektiv, wallet: wallet || "" } : null;
  if (effektiv === "meine") toolsErgebnis(wallet || "", "meine");
  else if (effektiv === "fremd") toolsErgebnis(t("tools.notMine"), "fremd");
  else if (effektiv === "keine_wallets") toolsErgebnis(t("tools.noWallets"), "hinweis");
  else if (effektiv === "checking") toolsErgebnis(t("tools.checking"), "hinweis");
  else if (effektiv === "preparing") toolsErgebnis(t("tools.preparing"), "hinweis");
  else if (effektiv === "ungueltig") toolsErgebnis(t("tools.invalid"), "hinweis");
  else toolsErgebnis("", "");
}

async function pruefeIstDieMeine() {
  const feld = $("#tools-adresse");
  const knopf = $("#tools-meine");
  if (!feld || !knopf) return;
  const adresse = (feld.value || "").trim();
  const lauf = ++toolsPruefLauf;
  if (!adresse) {
    zeichneToolsStatus("ungueltig");
    feld.focus();
    return;
  }
  knopf.disabled = true;
  if (Zustand.contextBereit === false) {
    zeichneToolsStatus("preparing");
    knopf.disabled = false;
    return;
  }
  zeichneToolsStatus("checking");
  try {
    const daten = await api("/tools/adresse", {
      methode: "POST",
      daten: { address: adresse },
    });
    if (lauf !== toolsPruefLauf) return;
    zeichneToolsStatus(daten.status, daten.wallet);
  } catch (fehler) {
    if (lauf !== toolsPruefLauf) return;
    const status = fehler && fehler.status;
    if (status === 409) {
      zeichneToolsStatus("preparing");
      return;
    }
    toolsLetztes = null;
    toolsErgebnis((fehler && fehler.message) || t("common.netError"), "hinweis");
  } finally {
    if (lauf === toolsPruefLauf) knopf.disabled = false;
  }
}

function bindeTools() {
  const knopf = $("#tools-meine");
  const feld = $("#tools-adresse");
  if (!knopf || !feld || knopf.dataset.gebunden) return;
  knopf.dataset.gebunden = "1";
  knopf.addEventListener("click", pruefeIstDieMeine);
  feld.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    pruefeIstDieMeine();
  });
}

bindeTools();
window.addEventListener("satsage:lang", () => {
  if (toolsLetztes) {
    zeichneToolsStatus(toolsLetztes.status, toolsLetztes.wallet);
  }
  zeichneSchatzListe(schatzFunde);
  zeichneCacheListe(cacheTreffer);
  fuelleSchatzWallets();
});

let schatzJobId = null;
let schatzTimer = null;
let schatzLogStand = { index: 0, knoten: [], texte: [] };
let schatzFunde = [];
let schatzListeAnzeigen = false;
let schatzAb = 0;
let schatzBis = 500;

function schatzIndex(id, vorgabe) {
  const el = $(id);
  const roh = el ? String(el.value).trim() : "";
  if (roh === "") return vorgabe;
  const n = Number(roh);
  if (!Number.isInteger(n) || n < 0) return null;
  return n;
}

function scantxoutsetVerbunden() {
  const qs = Zustand.config?.sources || [];
  const utxo = qs.find((q) => q.key === "own_utxo_core");
  const core = qs.find((q) => q.key === "own_core");
  // Dieselbe Wahl wie der Server: eigener UTXO-Slot, sonst Lookup-Core.
  if (utxo && utxo.configured) return utxo.reachable === true;
  return Boolean(core && core.reachable === true);
}

function fuelleSchatzWallets() {
  const wahl = $("#tools-schatz-wallet");
  if (!wahl) return;
  const bisher = wahl.value || "*";
  const wallets = (Zustand.config && Zustand.config.wallets) || [];
  wahl.replaceChildren();
  const alle = document.createElement("option");
  alle.value = "*";
  alle.textContent = t("tools.treasureAll");
  wahl.append(alle);
  for (const wallet of wallets) {
    if (!wallet || !wallet.id) continue;
    const option = document.createElement("option");
    option.value = wallet.id;
    option.textContent = wallet.name || wallet.id;
    wahl.append(option);
  }
  wahl.value = [...wahl.options].some((o) => o.value === bisher) ? bisher : "*";
  wahl.disabled = Boolean(schatzJobId);
}

function aktualisiereSchatzKnopf() {
  const knopf = $("#tools-schatz");
  if (!knopf) return;
  const laeuft = Boolean(schatzJobId);
  // Aktiv lassen: die Suche ist fertig. Ob Core scantxoutset kann, prüft
  // der Start — ein grauer Knopf bei noch unbekannter Quelle wäre eine Sackgasse.
  knopf.disabled = laeuft;
  knopf.title = laeuft ? t("tools.treasureRunning") : t("tools.treasureTitle");
  const wahl = $("#tools-schatz-wallet");
  if (wahl) wahl.disabled = laeuft;
  const ab = $("#tools-schatz-ab");
  const bis = $("#tools-schatz-bis");
  if (ab) ab.disabled = laeuft;
  if (bis) bis.disabled = laeuft;
}

function schatzStatus(text) {
  const el = $("#tools-schatz-status");
  if (!el) return;
  setzeText(el, text || "");
  el.hidden = !text;
}

function leereSchatzListe() {
  schatzListeAnzeigen = false;
  schatzFunde = [];
  const liste = $("#tools-schatz-liste");
  if (liste) {
    liste.replaceChildren();
    liste.hidden = true;
  }
  schatzStatus("");
}

function zeichneSchatzListe(funde) {
  const liste = $("#tools-schatz-liste");
  if (!liste) return;
  liste.replaceChildren();
  if (!schatzListeAnzeigen || Zustand.ansicht !== "tools" || !funde || !funde.length) {
    liste.hidden = true;
    return;
  }
  for (const fund of funde) {
    const li = document.createElement("li");
    const kette = Number(fund.chain) === 0
      ? t("tools.chainReceive")
      : t("tools.chainChange");
    const innerhalb = Number(fund.index) < Number(fund.fenster_bis);
    const werte = {
      amount: formatSats(fund.sats),
      wallet: fund.wallet || "",
      chain: kette,
      index: fund.index,
      until: Math.max(0, Number(fund.fenster_bis) - 1),
      from: fund.scan_ab ?? 0,
      address: kuerze(fund.address || ""),
    };
    li.textContent = innerhalb
      ? t("tools.treasureItemFrom", werte)
      : t("tools.treasureItem", werte);
    liste.append(li);
  }
  liste.hidden = false;
}

function schatzPollStop() {
  if (schatzTimer) clearInterval(schatzTimer);
  schatzTimer = null;
  schatzJobId = null;
  aktualisiereSchatzKnopf();
}

async function pruefeSchatzJob() {
  if (!schatzJobId) return;
  try {
    const job = await api("/jobs/" + schatzJobId);
    nimmLogZeilen(job, schatzLogStand);
    if (job.running) {
      schatzStatus(job.message || t("tools.treasureRunning"));
      return;
    }
    const funde = (job.result && job.result.funde) || [];
    if (job.status === "done" && funde.length) {
      const sats = Math.max(
        500,
        Number(job.result && job.result.sats) || 0,
      );
      if (typeof EmpfangPuls !== "undefined" && EmpfangPuls.flashOrangeB) {
        EmpfangPuls.flashOrangeB(sats);
      }
    }
    if (schatzListeAnzeigen && Zustand.ansicht === "tools" && job.status === "done") {
      schatzFunde = funde;
      zeichneSchatzListe(funde);
      schatzStatus(funde.length ? "" : t("tools.treasureEmpty", {
        from: schatzAb,
        to: schatzBis,
      }));
    } else if (Zustand.ansicht === "tools" && job.status !== "done") {
      schatzStatus(job.error || job.message || t("tools.treasureEmpty", {
        from: schatzAb,
        to: schatzBis,
      }));
    } else {
      schatzStatus("");
    }
    schatzPollStop();
  } catch (fehler) {
    schatzStatus((fehler && fehler.message) || t("common.netError"));
    schatzPollStop();
  }
}

function bindeSchatzJob(id) {
  schatzJobId = id;
  schatzLogStand = { index: 0, knoten: [], texte: [] };
  aktualisiereSchatzKnopf();
  if (schatzTimer) clearInterval(schatzTimer);
  schatzTimer = setInterval(pruefeSchatzJob, 1000);
  pruefeSchatzJob();
}

async function starteSchatzsuche() {
  const knopf = $("#tools-schatz");
  if (!knopf || knopf.disabled) return;
  const ab = schatzIndex("#tools-schatz-ab", 0);
  const bis = schatzIndex("#tools-schatz-bis", 500);
  if (ab == null || bis == null) {
    schatzStatus(t("tools.treasureIndexInvalid"));
    knopf.disabled = false;
    return;
  }
  if (bis < ab) {
    schatzStatus(t("tools.treasureIndexOrder"));
    knopf.disabled = false;
    return;
  }
  schatzAb = ab;
  schatzBis = bis;
  schatzListeAnzeigen = true;
  schatzFunde = [];
  zeichneSchatzListe([]);
  schatzStatus(t("tools.treasureRunning"));
  knopf.disabled = true;
  try {
    const wahl = $("#tools-schatz-wallet");
    const walletId = (wahl && wahl.value) || "*";
    const job = await api("/tools/schatzsuche", {
      methode: "POST",
      daten: { wallet_id: walletId, scan_ab: ab, scan_bis: bis },
    });
    bindeSchatzJob(job.id);
  } catch (fehler) {
    schatzStatus((fehler && fehler.message) || t("common.netError"));
    schatzPollStop();
  }
}

function merkeLaufendeSchatzsuche() {
  const jobs = Zustand.jobsNav?.jobs || [];
  const laufend = jobs.find((j) => j.kind === "schatzsuche" && j.running);
  if (!laufend || !laufend.id || schatzJobId) return;
  schatzListeAnzeigen = false;
  bindeSchatzJob(laufend.id);
}

let cacheJobId = null;
let cacheTimer = null;
let cacheLogStand = { index: 0, knoten: [], texte: [] };
let cacheTreffer = [];
let cacheListeAnzeigen = false;

function cacheKnopfStand() {
  const suche = $("#tools-cache");
  const abbruch = $("#tools-cache-abbruch");
  const laeuft = Boolean(cacheJobId);
  if (suche) suche.disabled = laeuft;
  if (abbruch) abbruch.hidden = !laeuft;
}

function cacheStatus(text) {
  const el = $("#tools-cache-status");
  if (!el) return;
  setzeText(el, text || "");
  el.hidden = !text;
}

/** Sat-Betrag plus Spot-Fiat der Kopfzeile; ohne Kurs nur sats/BTC. */
function toolsCacheBetrag(sats) {
  const basis = formatSatsBasis(Number(sats) || 0);
  const fiat = typeof formatEurAusSats === "function" ? formatEurAusSats(sats) : "";
  return fiat ? `${basis} (≈ ${fiat})` : basis;
}

function zeichneCacheListe(treffer) {
  const liste = $("#tools-cache-liste");
  if (!liste) return;
  liste.replaceChildren();
  if (!cacheListeAnzeigen || Zustand.ansicht !== "tools" || !treffer || !treffer.length) {
    liste.hidden = true;
    return;
  }
  for (const trefferEintrag of treffer) {
    const li = document.createElement("li");
    const knopf = document.createElement("button");
    knopf.type = "button";
    knopf.className = "knopf knopf-klein";
    const wo = trefferEintrag.spent || trefferEintrag.teil === "verlauf"
      ? t("tools.cacheSpent")
      : t("tools.cacheOpen");
    knopf.textContent = t("tools.cacheItem", {
      amount: toolsCacheBetrag(trefferEintrag.value_sats),
      wallet: trefferEintrag.wallet || "",
      wo,
      address: kuerze(trefferEintrag.address || trefferEintrag.key || ""),
    });
    knopf.addEventListener("click", () => oeffneCacheTreffer(trefferEintrag));
    li.append(knopf);
    liste.append(li);
  }
  liste.hidden = false;
}

function oeffneCacheTreffer(treffer) {
  const key = String(treffer.key || "");
  if (!key) return;
  if (treffer.teil === "verlauf" || treffer.spent) {
    if (typeof zeigeHerkunftFuer === "function") {
      zeigeHerkunftFuer(key, {
        meta: {
          key,
          wallet: treffer.wallet || "",
          value_sats: treffer.value_sats ?? null,
          address: treffer.address || "",
          time_label: treffer.time_label || "",
        },
      });
    }
    return;
  }
  if (treffer.wallet_id && typeof zeigeWallet === "function") {
    zeigeWallet(treffer.wallet_id).catch(() => {});
  }
}

function cachePollStop() {
  if (cacheTimer) clearInterval(cacheTimer);
  cacheTimer = null;
  cacheJobId = null;
  cacheKnopfStand();
}

async function pruefeCacheJob() {
  if (!cacheJobId) return;
  try {
    const job = await api("/jobs/" + cacheJobId);
    nimmLogZeilen(job, cacheLogStand);
    if (job.running) {
      cacheStatus(job.message || t("tools.cacheRunning"));
      return;
    }
    const treffer = (job.result && job.result.treffer) || [];
    if (job.result && job.result.kurs_fehlt) {
      cacheStatus(t("header.filterNoRate", { currency: job.result.kurs_fehlt }));
      cachePollStop();
      return;
    }
    if (cacheListeAnzeigen && Zustand.ansicht === "tools" && job.status === "done") {
      cacheTreffer = treffer;
      zeichneCacheListe(treffer);
      cacheStatus(treffer.length ? "" : t("tools.cacheEmpty"));
    } else if (Zustand.ansicht === "tools" && job.status !== "done") {
      cacheStatus(job.error || job.message || t("tools.cacheEmpty"));
    } else {
      cacheStatus("");
    }
    cachePollStop();
  } catch (fehler) {
    cacheStatus((fehler && fehler.message) || t("common.netError"));
    cachePollStop();
  }
}

function bindeCacheJob(id) {
  cacheJobId = id;
  cacheLogStand = { index: 0, knoten: [], texte: [] };
  cacheKnopfStand();
  if (cacheTimer) clearInterval(cacheTimer);
  cacheTimer = setInterval(pruefeCacheJob, 1000);
  pruefeCacheJob();
}

async function starteCacheSuche() {
  const feld = $("#tools-cache-q");
  const knopf = $("#tools-cache");
  if (!feld || !knopf || knopf.disabled) return;
  const roh = (feld.value || "").trim();
  if (!roh) {
    feld.focus();
    return;
  }
  if (typeof ladeKurseBekannt === "function" && /(?:eur|usd|€|\$)/i.test(roh)) {
    await ladeKurseBekannt();
  }
  if (typeof parseKopfFilter === "function") {
    const vorher = parseKopfFilter(roh);
    if (vorher.kursFehlt || vorher.wartet) {
      cacheStatus(t("header.filterNoRate", {
        currency: vorher.kursFehlt || "EUR, USD",
      }));
      return;
    }
  }
  cacheListeAnzeigen = true;
  cacheTreffer = [];
  zeichneCacheListe([]);
  cacheStatus(t("tools.cacheRunning"));
  knopf.disabled = true;
  const daten = { q: roh, lang: uiSprache() };
  if (typeof parseKopfFilter === "function") {
    const f = parseKopfFilter(roh);
    if (f.afterTs != null) daten.q_nach = f.afterTs;
    if (f.beforeTs != null) daten.q_vor = f.beforeTs;
  }
  try {
    const job = await api("/tools/cache-suche", { methode: "POST", daten });
    bindeCacheJob(job.id);
  } catch (fehler) {
    cacheStatus((fehler && fehler.message) || t("common.netError"));
    cachePollStop();
  }
}

async function brichCacheSucheAb() {
  if (!cacheJobId) return;
  try {
    await api("/jobs/" + cacheJobId, { methode: "DELETE" });
  } catch (_) { /* Poll zeigt den Stand */ }
}

function merkeLaufendeCacheSuche() {
  const jobs = Zustand.jobsNav?.jobs || [];
  const laufend = jobs.find((j) => j.kind === "cache_suche" && j.running);
  if (!laufend || !laufend.id || cacheJobId) return;
  cacheListeAnzeigen = false;
  bindeCacheJob(laufend.id);
}

function bindeCacheSuche() {
  const knopf = $("#tools-cache");
  const feld = $("#tools-cache-q");
  const abbruch = $("#tools-cache-abbruch");
  if (!knopf || !feld || knopf.dataset.gebunden) return;
  knopf.dataset.gebunden = "1";
  knopf.addEventListener("click", starteCacheSuche);
  feld.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    starteCacheSuche();
  });
  if (abbruch) abbruch.addEventListener("click", brichCacheSucheAb);
  cacheKnopfStand();
}

bindeCacheSuche();

let txJobId = null;
let txTimer = null;
let txLogStand = { index: 0, knoten: [], texte: [] };
let txListeAnzeigen = false;

function txKnopfStand() {
  const suche = $("#tools-tx");
  const abbruch = $("#tools-tx-abbruch");
  const laeuft = Boolean(txJobId);
  if (suche) suche.disabled = laeuft;
  if (abbruch) abbruch.hidden = !laeuft;
}

function txStatus(text) {
  const el = $("#tools-tx-status");
  if (!el) return;
  setzeText(el, text || "");
  el.hidden = !text;
}

function zeigeTxErgebnis(daten) {
  if (!daten) {
    zeichneTxListe(null);
    return;
  }
  const quelle = daten.aus_cache ? t("tools.txFromCache") : t("tools.txFromNet");
  const n = (Number(daten.eigene_inputs) || 0) + (Number(daten.eigene_outputs) || 0);
  txStatus(n
    ? t("tools.txSummary", {
        eigeneIn: daten.eigene_inputs || 0,
        eigeneOut: daten.eigene_outputs || 0,
        quelle,
      })
    : `${t("tools.txNone")} · ${quelle}`);
  zeichneTxListe(daten);
}

function txZeileTeile(art, z) {
  const kopf = art === "in"
    ? t("tools.txInput", { n: z.n })
    : t("tools.txOutput", { n: z.n });
  const betrag = formatSats(z.value_sats || 0);
  let wer = t("tools.txForeign");
  if (z.coinbase) wer = t("tools.txCoinbase");
  else if (z.wallet) wer = z.wallet;
  const addr = z.address ? kuerze(z.address, 12, 8) : "";
  return { kopf, betrag, wer, addr };
}

function txZeileText(art, z) {
  const tle = txZeileTeile(art, z);
  return [tle.kopf, tle.betrag, tle.wer, tle.addr].filter(Boolean).join(" · ");
}

function oeffneTxBeteiligungZeile(z) {
  const wid = z && z.wallet_id;
  if (!wid) return;
  const key = String(z.key || "");
  if (z.ziel === "bestand" && key && typeof springeZuWalletUtxo === "function") {
    springeZuWalletUtxo(wid, key, z.address || "").then((ok) => {
      if (!ok && typeof zeigeWallet === "function") zeigeWallet(wid).catch(() => {});
    });
    return;
  }
  if (z.ziel === "verlauf" && key && typeof springeZuAusgegebenemUtxo === "function") {
    springeZuAusgegebenemUtxo(wid, key).then((ok) => {
      if (!ok && typeof zeigeWallet === "function") zeigeWallet(wid).catch(() => {});
    });
    return;
  }
  if (typeof zeigeWallet === "function") zeigeWallet(wid).catch(() => {});
}

function txZeileKnoten(art, z) {
  const li = document.createElement("li");
  if (z.eigen) li.className = "tools-tx-eigen";
  const tle = txZeileTeile(art, z);
  if (z.eigen && z.wallet_id && tle.wer) {
    const vor = [tle.kopf, tle.betrag].filter(Boolean).join(" · ");
    if (vor) li.append(vor, " · ");
    const knopf = document.createElement("button");
    knopf.type = "button";
    knopf.className = "ankunft-link";
    knopf.textContent = tle.wer;
    knopf.title = z.ziel === "uebersicht"
      ? t("tools.txOpenWallet")
      : t("tools.txOpenTree");
    knopf.addEventListener("click", () => oeffneTxBeteiligungZeile(z));
    li.append(knopf);
    if (tle.addr) li.append(" · ", tle.addr);
  } else {
    li.textContent = txZeileText(art, z);
  }
  return li;
}

function zeichneTxListe(daten) {
  const liste = $("#tools-tx-liste");
  if (!liste) return;
  liste.replaceChildren();
  if (!txListeAnzeigen || Zustand.ansicht !== "tools" || !daten) {
    liste.hidden = true;
    return;
  }
  const zeilen = [];
  for (const z of daten.inputs || []) zeilen.push(txZeileKnoten("in", z));
  for (const z of daten.outputs || []) zeilen.push(txZeileKnoten("out", z));
  if (!zeilen.length) {
    liste.hidden = true;
    return;
  }
  liste.append(...zeilen);
  liste.hidden = false;
}

function txPollStop() {
  if (txTimer) clearInterval(txTimer);
  txTimer = null;
  txJobId = null;
  txKnopfStand();
}

async function pruefeTxJob() {
  if (!txJobId) return;
  try {
    const job = await api("/jobs/" + txJobId);
    nimmLogZeilen(job, txLogStand);
    if (job.running) {
      txStatus(job.message || t("tools.txRunning"));
      return;
    }
    const daten = job.result || null;
    if (txListeAnzeigen && Zustand.ansicht === "tools" && job.status === "done" && daten) {
      zeigeTxErgebnis(daten);
    } else if (Zustand.ansicht === "tools" && job.status !== "done") {
      txStatus(job.error || job.message || t("common.netError"));
      zeichneTxListe(null);
    } else {
      txStatus("");
    }
    txPollStop();
  } catch (fehler) {
    txStatus((fehler && fehler.message) || t("common.netError"));
    txPollStop();
  }
}

function bindeTxJob(id) {
  txJobId = id;
  txLogStand = { index: 0, knoten: [], texte: [] };
  txKnopfStand();
  if (txTimer) clearInterval(txTimer);
  txTimer = setInterval(pruefeTxJob, 1000);
  pruefeTxJob();
}

async function starteTxAnalyse() {
  const feld = $("#tools-tx-q");
  const knopf = $("#tools-tx");
  if (!feld || !knopf || knopf.disabled) return;
  const roh = (feld.value || "").trim();
  if (!roh) {
    feld.focus();
    return;
  }
  txListeAnzeigen = true;
  zeichneTxListe(null);
  txStatus(t("tools.txRunning"));
  knopf.disabled = true;
  try {
    const antwort = await api("/tools/tx-beteiligung", {
      methode: "POST",
      daten: { txid: roh },
    });
    if (antwort && Array.isArray(antwort.inputs)) {
      zeigeTxErgebnis(antwort);
      knopf.disabled = false;
      return;
    }
    if (!antwort || !antwort.id) {
      txStatus(t("common.netError"));
      knopf.disabled = false;
      return;
    }
    bindeTxJob(antwort.id);
  } catch (fehler) {
    const status = fehler && fehler.status;
    txStatus(
      status === 400
        ? t("tools.txInvalid")
        : ((fehler && fehler.message) || t("common.netError")),
    );
    txPollStop();
  }
}

async function brichTxAnalyseAb() {
  if (!txJobId) return;
  try {
    await api("/jobs/" + txJobId, { methode: "DELETE" });
  } catch (_) { /* Poll zeigt den Stand */ }
}

function merkeLaufendeTxAnalyse() {
  const jobs = Zustand.jobsNav?.jobs || [];
  const laufend = jobs.find((j) => j.kind === "tx_beteiligung" && j.running);
  if (!laufend || !laufend.id || txJobId) return;
  txListeAnzeigen = false;
  bindeTxJob(laufend.id);
}

function bindeTxAnalyse() {
  const knopf = $("#tools-tx");
  const feld = $("#tools-tx-q");
  const abbruch = $("#tools-tx-abbruch");
  if (!knopf || !feld || knopf.dataset.gebunden) return;
  knopf.dataset.gebunden = "1";
  knopf.addEventListener("click", starteTxAnalyse);
  feld.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    starteTxAnalyse();
  });
  if (abbruch) abbruch.addEventListener("click", brichTxAnalyseAb);
  txKnopfStand();
}

bindeTxAnalyse();

function bindeSchatzKnopf() {
  const knopf = $("#tools-schatz");
  if (!knopf || knopf.dataset.gebunden) return;
  knopf.dataset.gebunden = "1";
  knopf.addEventListener("click", starteSchatzsuche);
  for (const id of ["#tools-schatz-ab", "#tools-schatz-bis"]) {
    const feld = $(id);
    if (!feld) continue;
    feld.addEventListener("keydown", (e) => {
      if (e.key !== "Enter") return;
      e.preventDefault();
      starteSchatzsuche();
    });
  }
  fuelleSchatzWallets();
  aktualisiereSchatzKnopf();
}

bindeSchatzKnopf();

/* ---------- Quanten-Exposition -------------------------------------------
   Zwei Wege in einer Karte: der Bestand aller Wallets nach Expositionsstufe
   (Job, UTXO-Cache und vorhandener Verlauf) und eine einzelne Adresse
   (synchron, nur der Skript-Typ). Rot: Pubkey schon in der Chain. Gelb:
   Verlauf reicht nicht oder der Typ ist unklar. Grün: erst beim Ausgeben. */

let quantenJobId = null;
let quantenTimer = null;
let quantenLogStand = { index: 0, knoten: [], texte: [] };
let quantenListeAnzeigen = false;
let quantenPhase = "";
let quantenWarteschlange = "";
let quantenKlaerWallet = "";

function fuelleQuantenWallets() {
  const wahl = $("#tools-quanten-wallet");
  if (!wahl) return;
  const bisher = wahl.value || "*";
  const wallets = (Zustand.config && Zustand.config.wallets) || [];
  wahl.replaceChildren();
  const alle = document.createElement("option");
  alle.value = "*";
  alle.textContent = t("tools.treasureAll");
  wahl.append(alle);
  for (const wallet of wallets) {
    if (!wallet || !wallet.id) continue;
    const option = document.createElement("option");
    option.value = wallet.id;
    option.textContent = wallet.name || wallet.id;
    wahl.append(option);
  }
  wahl.value = [...wahl.options].some((o) => o.value === bisher) ? bisher : "*";
  wahl.disabled = Boolean(quantenJobId);
}

function quantenStatus(text) {
  const el = $("#tools-quanten-status");
  if (!el) return;
  setzeText(el, text || "");
  el.hidden = !text;
}

function quantenEinzelErgebnis(text, art) {
  const el = $("#tools-quanten-einzel-ergebnis");
  if (!el) return;
  el.className = "tools-ergebnis" + (art ? " tools-ergebnis-" + art : "");
  setzeText(el, text || "");
  el.hidden = !text;
}

function quantenAmpel(stufe) {
  if (stufe === "offen" || stufe === "schon_veroeffentlicht") return "rot";
  if (stufe === "latent") return "orange";
  if (stufe === "beim_ausgeben") return "gruen";
  return "gelb";
}

function quantenStufenName(stufe) {
  if (stufe === "offen") return t("tools.quantumOpen");
  if (stufe === "schon_veroeffentlicht") return t("tools.quantumPublished");
  if (stufe === "latent") return t("tools.quantumLatent");
  if (stufe === "nicht_geprueft") return t("tools.quantumUnchecked");
  if (stufe === "beim_ausgeben") return t("tools.quantumPending");
  return t("tools.quantumUnclear");
}

function quantenKnopfStand() {
  const knopf = $("#tools-quanten");
  const klaeren = $("#tools-quanten-klaeren");
  const abbruch = $("#tools-quanten-abbruch");
  const psbt = $("#tools-quanten-psbt");
  const laeuft = Boolean(quantenJobId) || Boolean(quantenWarteschlange);
  if (knopf) knopf.disabled = laeuft;
  if (klaeren) klaeren.disabled = laeuft;
  if (psbt) psbt.disabled = laeuft || quantenPsbtLaeuft;
  if (abbruch) abbruch.hidden = !laeuft;
  const wahl = $("#tools-quanten-wallet");
  if (wahl) wahl.disabled = laeuft;
}

function quantenZeile(daten) {
  const li = document.createElement("li");
  li.className = "quanten-" + quantenAmpel(daten.stufe);
  const knopf = document.createElement("button");
  knopf.type = "button";
  knopf.className = "ankunft-link";
  knopf.textContent = t("tools.quantumItem", {
    amount: formatSats(daten.value_sats || 0),
    wallet: daten.wallet || "",
    typ: daten.typ || "",
    stage: quantenStufenName(daten.stufe),
    address: kuerze(daten.address || "", 12, 8),
  });
  const key = daten.txid ? daten.txid + ":" + daten.vout : "";
  knopf.addEventListener("click", () => {
    if (!daten.wallet_id || !key) return;
    if (typeof springeZuWalletUtxo === "function") {
      springeZuWalletUtxo(daten.wallet_id, key, daten.address || "").then((ok) => {
        if (!ok && typeof zeigeWallet === "function") {
          zeigeWallet(daten.wallet_id).catch(() => {});
        }
      });
    }
  });
  li.append(knopf);
  return li;
}

/** Kopfzeile je Adresse. Bei einem UTXO genügt die Zeile selbst, sonst klappt die Gruppe auf. */
function quantenGruppe(gruppe) {
  const utxos = gruppe.utxos || [];
  if (utxos.length === 1) return quantenZeile(utxos[0]);
  const li = document.createElement("li");
  li.className = "quanten-" + quantenAmpel(gruppe.stufe) + " quanten-gruppe";
  const details = document.createElement("details");
  const kopf = document.createElement("summary");
  kopf.textContent = t("tools.quantumGroup", {
    amount: formatSats(gruppe.sats || 0),
    wallet: gruppe.wallet || "",
    typ: gruppe.typ || "",
    stage: quantenStufenName(gruppe.stufe),
    address: kuerze(gruppe.address || "", 12, 8),
    n: gruppe.anzahl || utxos.length,
  });
  const innen = document.createElement("ul");
  innen.className = "tools-quanten-unterliste";
  innen.append(...utxos.map(quantenZeile));
  details.append(kopf, innen);
  li.append(details);
  const erster = utxos[0] || {};
  const sprung = document.createElement("button");
  sprung.type = "button";
  sprung.className = "ankunft-link quanten-sprung";
  sprung.textContent = t("tools.quantumJump");
  sprung.addEventListener("click", () => {
    const key = erster.txid ? erster.txid + ":" + erster.vout : "";
    if (!gruppe.wallet_id || !key) return;
    if (typeof springeZuWalletUtxo === "function") {
      springeZuWalletUtxo(gruppe.wallet_id, key, gruppe.address || "").then((ok) => {
        if (!ok && typeof zeigeWallet === "function") {
          zeigeWallet(gruppe.wallet_id).catch(() => {});
        }
      });
    }
  });
  li.append(sprung);
  return li;
}

function zeichneQuantenListe(daten) {
  const liste = $("#tools-quanten-stufen");
  if (!liste) return;
  liste.replaceChildren();
  if (!quantenListeAnzeigen || Zustand.ansicht !== "tools" || !daten) {
    liste.hidden = true;
    return;
  }
  const zeilen = (daten.gruppen || []).map(quantenGruppe);
  liste.append(...zeilen);
  liste.hidden = !zeilen.length;
}

function quantenSummenText(daten) {
  if (!daten || !daten.gesamt_anzahl) return t("tools.quantumEmpty");
  const teile = [t("tools.quantumSummary", {
    total: daten.gesamt_anzahl,
    amount: formatSats(daten.gesamt_sats || 0),
    wallets: daten.wallets || 0,
  })];
  for (const stufe of daten.stufen || []) {
    if (!stufe.anzahl) continue;
    teile.push(`${quantenStufenName(stufe.stufe)}: ${stufe.anzahl} · ${formatSats(stufe.sats || 0)}`);
  }
  if (daten.gruppen_weitere) teile.push(t("tools.quantumMoreGroups", { n: daten.gruppen_weitere }));
  if (daten.historie_offen) teile.push(t("tools.quantumHistoryGap"));
  return teile.join(" — ");
}

function zeichneQuantenErgebnis(daten) {
  quantenStatus(quantenSummenText(daten));
  zeichneQuantenListe(daten);
}

function quantenPollStop() {
  if (quantenTimer) clearInterval(quantenTimer);
  quantenTimer = null;
  quantenJobId = null;
  quantenWarteschlange = "";
  quantenKnopfStand();
}

function quantenWalletWahl() {
  const wahl = $("#tools-quanten-wallet");
  return (wahl && wahl.value) || "*";
}

async function folgeQuantenWarteschlange() {
  if (quantenPhase === "abbruch") {
    quantenPollStop();
    return;
  }
  let nav;
  try {
    nav = await api("/jobs?recent_s=3");
  } catch (fehler) {
    quantenStatus((fehler && fehler.message) || t("common.netError"));
    return;
  }
  if (quantenPhase === "abbruch") {
    quantenPollStop();
    return;
  }
  const pipe = (nav && nav.scan_pipeline) || {};
  const aktuell = pipe.current || null;
  const wartet = (pipe.queued || []).some((eintrag) => (
    eintrag.queue_id === quantenWarteschlange
  ));
  const unserVerlauf = Boolean(
    aktuell
    && aktuell.kind === "verlauf"
    && (!quantenKlaerWallet || aktuell.wallet_id === quantenKlaerWallet)
  );
  if (unserVerlauf && aktuell.job_id) {
    quantenWarteschlange = "";
    quantenPhase = "verlauf";
    bindeQuantenJob(aktuell.job_id);
    return;
  }
  if (wartet) {
    quantenStatus(t("tools.quantumClarifyRunning"));
    return;
  }
  quantenPhase = "";
  quantenPollStop();
  starteQuantenBestand();
}

async function pruefeQuantenJob() {
  if (quantenWarteschlange) {
    await folgeQuantenWarteschlange();
    return;
  }
  if (!quantenJobId) return;
  try {
    const job = await api("/jobs/" + quantenJobId);
    nimmLogZeilen(job, quantenLogStand);
    if (job.running) {
      if (quantenPhase === "klaeren" && job.result) {
        zeichneQuantenListe(job.result);
      }
      quantenStatus(
        job.message
        || (quantenPhase === "klaeren" || quantenPhase === "verlauf"
          ? t("tools.quantumClarifyRunning")
          : t("tools.quantumRunning")),
      );
      return;
    }
    if (quantenPhase === "klaeren") {
      const daten = job.result || null;
      quantenPhase = "";
      quantenPollStop();
      if (job.status === "done" && daten) zeichneQuantenErgebnis(daten);
      else if (job.status !== "cancelled") {
        quantenStatus(job.error || job.message || t("common.netError"));
      }
      return;
    }
    if (quantenPhase === "abbruch") {
      quantenPollStop();
      return;
    }
    if (quantenPhase === "verlauf") {
      const fertig = job.status === "done";
      const fehlertext = job.error || job.message || t("common.netError");
      quantenPhase = "";
      quantenPollStop();
      if (fertig) starteQuantenBestand();
      else {
        quantenStatus(fehlertext);
        zeichneQuantenListe(null);
      }
      return;
    }
    const daten = job.result || null;
    if (quantenListeAnzeigen && Zustand.ansicht === "tools" && job.status === "done" && daten) {
      zeichneQuantenErgebnis(daten);
    } else if (Zustand.ansicht === "tools" && job.status !== "done") {
      quantenStatus(job.error || job.message || t("common.netError"));
      zeichneQuantenListe(null);
    } else {
      quantenStatus("");
    }
    quantenPollStop();
  } catch (fehler) {
    quantenStatus((fehler && fehler.message) || t("common.netError"));
    quantenPollStop();
  }
}

function bindeQuantenJob(id) {
  quantenJobId = id;
  quantenLogStand = { index: 0, knoten: [], texte: [] };
  quantenKnopfStand();
  if (quantenTimer) clearInterval(quantenTimer);
  quantenTimer = setInterval(pruefeQuantenJob, 1000);
  pruefeQuantenJob();
}

async function starteQuantenKlaeren() {
  const knopf = $("#tools-quanten-klaeren");
  if (!knopf || knopf.disabled) return;
  if (typeof electrumSpurBlockiert === "function" && electrumSpurBlockiert()) return;
  const walletId = quantenWalletWahl();
  quantenKlaerWallet = walletId === "*" ? "" : walletId;
  quantenListeAnzeigen = true;
  quantenStatus(t("tools.quantumClarifyRunning"));
  knopf.disabled = true;
  try {
    const job = await api("/tools/quanten-klaeren", {
      methode: "POST",
      daten: { wallet_id: walletId },
    });
    if (!job || !job.id) {
      quantenStatus(t("common.netError"));
      quantenKnopfStand();
      return;
    }
    quantenPhase = "klaeren";
    bindeQuantenJob(job.id);
  } catch (fehler) {
    quantenStatus((fehler && fehler.message) || t("common.netError"));
    quantenPhase = "";
    quantenPollStop();
  }
}

async function starteQuantenBestand() {
  const knopf = $("#tools-quanten");
  if (!knopf || knopf.disabled) return;
  quantenPhase = "";
  quantenListeAnzeigen = true;
  zeichneQuantenListe(null);
  quantenStatus(t("tools.quantumRunning"));
  knopf.disabled = true;
  try {
    const walletId = quantenWalletWahl();
    const job = await api("/tools/quanten-bestand", {
      methode: "POST",
      daten: { wallet_id: walletId },
    });
    if (!job || !job.id) {
      quantenStatus(t("common.netError"));
      quantenKnopfStand();
      return;
    }
    bindeQuantenJob(job.id);
  } catch (fehler) {
    quantenStatus((fehler && fehler.message) || t("common.netError"));
    quantenPollStop();
  }
}

async function brichQuantenBestandAb() {
  const id = quantenJobId || quantenWarteschlange;
  if (!id) return;
  quantenPhase = "abbruch";
  try {
    await api("/jobs/" + id, { methode: "DELETE" });
  } catch (_) { /* Poll zeigt den Stand */ }
  quantenPollStop();
}

function merkeLaufendenQuantenBestand() {
  const jobs = Zustand.jobsNav?.jobs || [];
  const laufend = jobs.find((j) => j.kind === "quanten_bestand" && j.running);
  if (!laufend || !laufend.id || quantenJobId) return;
  quantenListeAnzeigen = false;
  bindeQuantenJob(laufend.id);
}

async function pruefeQuantenAdresseEinzeln() {
  const feld = $("#tools-quanten-adresse");
  const knopf = $("#tools-quanten-einzel");
  if (!feld || !knopf) return;
  const adresse = (feld.value || "").trim();
  if (!adresse) {
    quantenEinzelErgebnis("");
    feld.focus();
    return;
  }
  knopf.disabled = true;
  try {
    const daten = await api("/tools/quanten-adresse", {
      methode: "POST",
      daten: { address: adresse },
    });
    if (!daten || daten.status !== "ok") {
      quantenEinzelErgebnis(t("tools.invalid"), "hinweis");
      return;
    }
    quantenEinzelErgebnis(t("tools.quantumAddressResult", {
      typ: daten.typ || "",
      stage: quantenStufenName(daten.stufe),
    }), "quanten-" + quantenAmpel(daten.stufe));
  } catch (fehler) {
    const status = fehler && fehler.status;
    quantenEinzelErgebnis(
      status === 409
        ? t("tools.preparing")
        : ((fehler && fehler.message) || t("common.netError")),
      "hinweis",
    );
  } finally {
    knopf.disabled = false;
  }
}

/* ---------- Quanten-Karte: Knopf „PSBT“ -------------------------------------
   Rote UTXOs auf frische Adressen umziehen. Der Server rechnet Bestand, Mempool,
   Staub und Zieladressen selbst; der Browser schickt nur den Modus (Wallet- oder
   Adressweise) und lädt die fertigen Dateien herunter (eine .psbt, mehrere als ZIP). */

let quantenPsbtLaeuft = false;

/** Dialog mit drei Knöpfen. Rückgabe: "wallet", "adresse" oder null (Cancel/Escape). */
function frageQuantenPsbtModus() {
  return new Promise((resolve) => {
    const dlg = $("#quanten-psbt-dialog");
    const walletweise = $("#quanten-psbt-walletweise");
    const adressweise = $("#quanten-psbt-adressweise");
    const abbruch = $("#quanten-psbt-cancel");
    if (!dlg || !walletweise || !adressweise || !abbruch) {
      resolve(null);
      return;
    }
    dlg.hidden = false;
    adressweise.focus();
    const fertig = (wahl) => {
      walletweise.removeEventListener("click", onWallet);
      adressweise.removeEventListener("click", onAdresse);
      abbruch.removeEventListener("click", onAbbruch);
      dlg.removeEventListener("keydown", onTaste);
      dlg.hidden = true;
      resolve(wahl);
    };
    const onWallet = () => fertig("wallet");
    const onAdresse = () => fertig("adresse");
    const onAbbruch = () => fertig(null);
    const onTaste = (ev) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        fertig(null);
      } else if (ev.key === "Enter" && ev.target === dlg) {
        // Enter ohne fokussierten Knopf: Standard Adressweise.
        ev.preventDefault();
        fertig("adresse");
      }
    };
    walletweise.addEventListener("click", onWallet);
    adressweise.addEventListener("click", onAdresse);
    abbruch.addEventListener("click", onAbbruch);
    dlg.addEventListener("keydown", onTaste);
  });
}

function zeigeQuantenPsbtErgebnis(text) {
  const dlg = $("#quanten-psbt-ergebnis-dialog");
  const feld = $("#quanten-psbt-ergebnis-text");
  const ok = $("#quanten-psbt-ergebnis-ok");
  if (!dlg || !feld || !ok) {
    quantenStatus(text);
    return;
  }
  feld.textContent = text;
  dlg.hidden = false;
  ok.focus();
  const zu = () => {
    ok.removeEventListener("click", zu);
    dlg.removeEventListener("keydown", onTaste);
    dlg.hidden = true;
  };
  const onTaste = (ev) => {
    if (ev.key !== "Escape" && ev.key !== "Enter") return;
    ev.preventDefault();
    zu();
  };
  ok.addEventListener("click", zu);
  dlg.addEventListener("keydown", onTaste);
}

/** Base64 → Datei herunterladen (kein Server-Pfad, wie der FIFO-Spend-Export). */
function quantenPsbtHerunterladen(b64, dateiname, typ) {
  const roh = atob(b64);
  const bytes = new Uint8Array(roh.length);
  for (let i = 0; i < roh.length; i += 1) bytes[i] = roh.charCodeAt(i);
  const url = URL.createObjectURL(new Blob([bytes], { type: typ || "application/octet-stream" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = dateiname;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

function quantenPsbtErgebnisText(erg, datei) {
  const zeilen = [];
  const psbts = erg.psbts || [];
  const summe = psbts.reduce((a, p) => a + (p.summe_sats || 0), 0);
  const inputs = psbts.reduce((a, p) => a + (p.inputs || 0), 0);
  const gebuehr = psbts.reduce((a, p) => a + (p.fee_sats || 0), 0);
  zeilen.push(t("tools.quantumPsbtSaved", {
    n: psbts.length, datei, amount: formatSats(summe), inputs,
    fee: formatSats(gebuehr), rate: erg.sat_vb,
  }));
  for (const w of erg.je_wallet || []) {
    zeilen.push(t("tools.quantumPsbtPerWallet", { wallet: w.wallet, n: w.anzahl }));
  }
  // Adressweise: eine PSBT je Kopfzeile der Quanten-Liste, gleiche Adresse.
  if (erg.modus === "adresse") {
    for (const p of psbts) {
      if (!p.quelle) continue;
      zeilen.push(t("tools.quantumPsbtGroupLine", {
        address: p.quelle, wallet: p.wallet, n: p.inputs, datei: p.datei,
      }));
    }
  }
  const staub = erg.staub || [];
  if (staub.length) {
    zeilen.push("", t("tools.quantumPsbtDustHead", { n: staub.length }));
    for (const u of staub.slice(0, 20)) {
      zeilen.push(t("tools.quantumPsbtDustLine", {
        amount: formatSats(u.wert_sats || 0), wallet: u.wallet, address: u.adresse,
      }));
    }
    if (staub.length > 20) zeilen.push(t("tools.quantumMore", { n: staub.length - 20 }));
  }
  const skip = erg.uebersprungen || [];
  if (skip.length) {
    zeilen.push("", t("tools.quantumPsbtSkipHead", {
      n: skip.reduce((a, s) => a + (s.anzahl || 0), 0),
    }));
    for (const s of skip) {
      zeilen.push(t("tools.quantumPsbtSkipLine", {
        wallet: s.wallet, n: s.anzahl, amount: formatSats(s.sats || 0),
        reason: t("tools.quantumPsbtSkip." + s.grund) + (s.text ? " (" + s.text + ")" : ""),
      }));
    }
  }
  for (const w of erg.warnungen || []) {
    if (w.grund === "gap") {
      zeilen.push("", t("tools.quantumPsbtGap", { wallet: w.wallet, n: w.unbenutzt, gap: w.gap }));
    }
  }
  if (erg.latent_anzahl) {
    zeilen.push("", t("tools.quantumPsbtLatent", {
      n: erg.latent_anzahl, amount: formatSats(erg.latent_sats || 0),
    }));
  }
  zeilen.push("", t("tools.quantumPsbtTiming"));
  if (!erg.mempool_geprueft || erg.adresse_geprueft === false) {
    zeilen.push(t("tools.quantumPsbtUnchecked"));
  }
  return zeilen.join("\n");
}

async function starteQuantenPsbt() {
  const knopf = $("#tools-quanten-psbt");
  if (!knopf || knopf.disabled || quantenPsbtLaeuft) return;
  const modus = await frageQuantenPsbtModus();
  if (!modus) return;
  quantenPsbtLaeuft = true;
  knopf.disabled = true;
  quantenStatus(t("tools.quantumPsbtRunning"));
  try {
    const erg = await api("/tools/quanten-psbt", {
      methode: "POST",
      daten: { modus, wallet_id: quantenWalletWahl() },
    });
    if (!erg || erg.status === "keine_rote") {
      quantenStatus(t("tools.quantumPsbtNone"));
      return;
    }
    if (erg.status !== "ok" || !(erg.psbts || []).length) {
      quantenStatus("");
      zeigeQuantenPsbtErgebnis(
        t("tools.quantumPsbtNothingBuilt") + "\n\n" + quantenPsbtErgebnisText({ ...erg, psbts: [] }, "").split("\n").slice(1).join("\n"),
      );
      return;
    }
    let datei;
    if (erg.psbts.length === 1) {
      datei = erg.psbts[0].datei;
      quantenPsbtHerunterladen(erg.psbts[0].psbt_base64, datei);
    } else {
      datei = erg.zip_datei;
      quantenPsbtHerunterladen(erg.zip_base64, datei, "application/zip");
    }
    quantenStatus("");
    zeigeQuantenPsbtErgebnis(quantenPsbtErgebnisText(erg, datei));
  } catch (fehler) {
    quantenStatus((fehler && fehler.message) || t("common.netError"));
  } finally {
    quantenPsbtLaeuft = false;
    quantenKnopfStand();
  }
}

function bindeQuanten() {
  const knopf = $("#tools-quanten");
  const klaeren = $("#tools-quanten-klaeren");
  const einzeln = $("#tools-quanten-einzel");
  const feld = $("#tools-quanten-adresse");
  const abbruch = $("#tools-quanten-abbruch");
  if (knopf && !knopf.dataset.gebunden) {
    knopf.dataset.gebunden = "1";
    knopf.addEventListener("click", starteQuantenBestand);
  }
  if (klaeren && !klaeren.dataset.gebunden) {
    klaeren.dataset.gebunden = "1";
    klaeren.addEventListener("click", starteQuantenKlaeren);
  }
  if (abbruch && !abbruch.dataset.gebunden) {
    abbruch.dataset.gebunden = "1";
    abbruch.addEventListener("click", brichQuantenBestandAb);
  }
  const psbt = $("#tools-quanten-psbt");
  if (psbt && !psbt.dataset.gebunden) {
    psbt.dataset.gebunden = "1";
    psbt.addEventListener("click", starteQuantenPsbt);
  }
  if (einzeln && feld && !einzeln.dataset.gebunden) {
    einzeln.dataset.gebunden = "1";
    einzeln.addEventListener("click", pruefeQuantenAdresseEinzeln);
    feld.addEventListener("keydown", (e) => {
      if (e.key !== "Enter") return;
      e.preventDefault();
      pruefeQuantenAdresseEinzeln();
    });
  }
  fuelleQuantenWallets();
  quantenKnopfStand();
}

bindeQuanten();
window.addEventListener("satsage:lang", () => {
  fuelleQuantenWallets();
  quantenKnopfStand();
});
