/** Wallets-/UTXO-UI — aus app.js extrahiert (Modularisierung Slice 2).
 * Klassisches Script: nutzt Globals aus app.js (Zustand, api, t, $, …).
 * Kein import/export. Laden: nach app.js, vor herkunft.js (herkunft ruft
 * zeigeWallet / setzeUtxoTraceDaten / herkunftTiefLaeuftFuer auf).
 */

/* --- empfang-lernstoff --- */
function zeichneEmpfangLernstoff(thema) {
  if (!thema || !thema.url) return;
  EmpfangPuls.stop();
  // Flüchtigkeit: Empfangsadresse entwerten, bevor Lern-QR erscheint.
  const leer = $("#empfang-leer");
  const inhalt = $("#empfang-inhalt");
  if (leer) leer.hidden = true;
  if (!inhalt) return;
  inhalt.hidden = false;
  const pane = $("#empfang-pane");
  if (pane) {
    pane.classList.add("empfang-pane--lern");
    pane.classList.remove("empfang-pane--puls");
  }

  const qr = $("#empfang-qr");
  if (qr) {
    const svg = empfangQrSvg(thema.url);
    qr.replaceChildren();
    if (svg) qr.insertAdjacentHTML("afterbegin", svg);
    qr.title = t("dock.empfangLernClick");
    qr.classList.add("kopierbar");
    qr.classList.remove("empfang-qr--puls");
  }
  setzeText(
    $("#empfang-wallet"),
    t("dock.empfangLernstoff", { topic: thema.stichwort || thema.id }),
  );
  const adresse = $("#empfang-adresse");
  if (adresse) {
    adresse.replaceChildren();
    adresse.textContent = thema.url;
    adresse.title = t("dock.empfangLernClick");
    adresse.classList.add("kopierbar");
  }
  setzeText($("#empfang-index"), "");
  setzeText($("#empfang-quelle"), thema.titel || "");
  const zurueck = $("#empfang-lern-zurueck");
  if (zurueck) zurueck.hidden = false;
  Zustand.empfang = {
    wallet_id: Zustand.walletId,
    address: "",
    index: 0,
    lern: true,
    url: thema.url,
  };
}

/* --- empfang-core --- */
function empfangAnimDebugAn() {
  try {
    return new URLSearchParams(location.search).get("animdebug") === "1"
      || localStorage.getItem("empfangAnimDebug") === "1";
  } catch (_) {
    return false;
  }
}

function stoppeEmpfangPoll() {
  if (Zustand.empfangTimer) {
    clearInterval(Zustand.empfangTimer);
    Zustand.empfangTimer = null;
  }
}

function setzeEmpfangPoll() {
  stoppeEmpfangPoll();
  // Bei Animations-Debug keinen Empfangs-Poll — sonst überschreibt er die Demos.
  if (empfangAnimDebugAn()) return;
  Zustand.empfangTimer = setInterval(() => {
    const pane = $("#empfang-pane");
    if (!pane || pane.offsetParent === null) return;
    if (!Zustand.walletId) return;
    ladeEmpfang(Zustand.walletId, { still: true }).catch(() => {});
  }, EMPFANG_POLL_MS);
}

function zeichneEmpfangLeer(text, { puls = false } = {}) {
  // Puls weiterlaufen lassen, wenn wir ohnehin wieder atmen sollen.
  if (!puls) EmpfangPuls.stop();
  const leer = $("#empfang-leer");
  const inhalt = $("#empfang-inhalt");
  if (!puls) {
    const qr = $("#empfang-qr");
    if (qr) {
      qr.replaceChildren();
      qr.removeAttribute("title");
      qr.classList.remove("empfang-qr--puls");
    }
  }
  const adresse = $("#empfang-adresse");
  if (adresse) {
    adresse.replaceChildren();
    adresse.textContent = "";
    adresse.removeAttribute("title");
    adresse.classList.remove("kopierbar", "kopierbar-ok", "kopierbar-fehl");
  }
  if (!puls) {
    setzeText($("#empfang-wallet"), "");
    setzeText($("#empfang-index"), "");
    const quelle = $("#empfang-quelle");
    if (quelle) {
      quelle.textContent = "";
      quelle.classList.remove("empfang-quelle--warn");
      quelle.removeAttribute("title");
    }
  }
  const hinweis = $("#empfang-hinweis");
  if (hinweis) {
    hinweis.hidden = true;
    hinweis.textContent = "";
    hinweis.classList.remove("empfang-hinweis--warn");
  }
  const zurueck = $("#empfang-lern-zurueck");
  if (zurueck) zurueck.hidden = true;
  const pane = $("#empfang-pane");
  if (pane && !puls) {
    pane.classList.remove("empfang-pane--lern", "empfang-pane--puls");
  }
  Zustand.empfang = null;

  if (puls) {
    EmpfangPuls.start();
    return;
  }
  if (leer) {
    leer.hidden = false;
    leer.textContent = text || t("dock.empfangEmpty");
  }
  if (inhalt) inhalt.hidden = true;
}

function zeichneEmpfangReadOnly(walletName, { puls = false } = {}) {
  // Während Tip/Scan: Atem statt statischem „Read-only“ — der Bestand
  // läuft noch, auch wenn kein QR kommt.
  const text = puls
    ? t("dock.empfangSyncing")
    : t("dock.empfangReadOnly");
  zeichneEmpfangLeer(text, { puls });
  const leer = $("#empfang-leer");
  if (leer && !puls && walletName) {
    leer.textContent = t("dock.empfangReadOnly");
  }
}

/**
 * Empfangspanel im „beschäftigt“-Zustand: QR weg, Atem an.
 * Gilt für UTXO-Scan, Historie, Tip-Nachzug, Herkunft und klären —
 * auch Read-only-Wallets.
 */
function zeichneEmpfangBeschaeftigt(walletId) {
  // Laufender Atem bleibt. Ein neuer Log-Tick darf den Takt nicht zurücksetzen.
  if (
    typeof EmpfangPuls !== "undefined"
    && EmpfangPuls.laeuft()
    && Zustand.empfang
    && Zustand.empfang.puls
  ) {
    return;
  }
  const walletMeta = (Zustand.config?.wallets || []).find((w) => w.id === walletId);
  Zustand.lernThema = null;
  if (walletMeta && walletMeta.read_only) {
    zeichneEmpfangReadOnly(walletMeta.name, { puls: true });
  } else {
    zeichneEmpfangLeer(t("dock.empfangPuls"), { puls: true });
  }
  Zustand.empfang = {
    wallet_id: walletId || "",
    address: "",
    index: 0,
    puls: true,
  };
}

function empfangSonderAtemLaeuft() {
  if (typeof EmpfangPuls === "undefined") return false;
  if (EmpfangPuls.istIncoming && EmpfangPuls.istIncoming()) return true;
  if (EmpfangPuls.istOrangeB && EmpfangPuls.istOrangeB()) return true;
  return false;
}

function zeichneEmpfang(daten, { zahlung = false } = {}) {
  // Konfetti/Incoming oder Orange-₿ (UTXO-Fund): QR merken, Animation nicht killen.
  if (empfangSonderAtemLaeuft()) {
    Zustand._empfangNachIncoming = { daten, zahlung: Boolean(zahlung) };
    if (daten && daten.wallet_id) {
      Zustand.empfangByWallet[daten.wallet_id] = daten;
    }
    return;
  }
  EmpfangPuls.stop();
  if (daten && daten.read_only) {
    zeichneEmpfangReadOnly(daten.wallet_name);
    Zustand.empfang = {
      wallet_id: daten.wallet_id,
      address: "",
      index: daten.index,
      read_only: true,
    };
    if (daten.wallet_id) {
      Zustand.empfangByWallet[daten.wallet_id] = daten;
    }
    return;
  }

  const leer = $("#empfang-leer");
  const inhalt = $("#empfang-inhalt");
  if (!inhalt) return;
  if (leer) leer.hidden = true;
  inhalt.hidden = false;
  const pane = $("#empfang-pane");
  if (pane) pane.classList.remove("empfang-pane--lern", "empfang-pane--puls");
  const zurueck = $("#empfang-lern-zurueck");
  if (zurueck) zurueck.hidden = true;

  const qr = $("#empfang-qr");
  if (qr) {
    const svg = empfangQrSvg(daten.address);
    qr.replaceChildren();
    if (svg) {
      qr.insertAdjacentHTML("afterbegin", svg);
    } else {
      qr.textContent = t("dock.empfangQrFehlt");
    }
  }

  setzeText($("#empfang-wallet"), daten.wallet_name || "");
  const adresse = $("#empfang-adresse");
  if (adresse) {
    adresse.replaceChildren();
    const kurz = String(daten.address || "");
    adresse.textContent = kurz;
    macheKopierbar(adresse, kurz, "Adresse");
  }
  setzeText(
    $("#empfang-index"),
    t("dock.empfangIndex", { n: daten.index }),
  );
  setzeEmpfangQuelle(daten.source);

  // Cache-Warnung nur in #empfang-quelle (setzeEmpfangQuelle) — nicht noch
  // einmal in #empfang-hinweis (war doppelte Zeile „Schätzung aus Cache …“).
  const hinweis = $("#empfang-hinweis");
  if (hinweis) {
    if (zahlung) {
      hinweis.hidden = false;
      hinweis.textContent = t("dock.empfangZahlung");
      hinweis.classList.remove("empfang-hinweis--warn");
    } else if (!hinweis.hidden && Zustand.empfang?.address === daten.address) {
      /* Zahlungshinweis bleibt kurz stehen, bis Adresse wechselt */
    } else {
      hinweis.hidden = true;
      hinweis.textContent = "";
      hinweis.classList.remove("empfang-hinweis--warn");
    }
  }
  Zustand.empfang = {
    wallet_id: daten.wallet_id,
    address: daten.address,
    index: daten.index,
    read_only: false,
  };
  if (daten.wallet_id) {
    Zustand.empfangByWallet[daten.wallet_id] = daten;
  }
}

/** Tip-/Start-Aktualisierung betrifft dieses Wallet. */
function tipSyncLaeuftFuer(walletId) {
  if (!walletId) return false;
  return walletSyncLaeuftFuer(walletId);
}

function jobIstAktiv(job) {
  if (!job) return false;
  return Boolean(
    job.running
    || job.status === "running"
    || job.status === "queued"
    || job.queue_status === "queued",
  );
}

/**
 * Scan über alle Wallets: Massen-Herkunft („klären“), Sammel-Verlauf
 * und der UTXO-Lauf „Alle Wallets“. Atem unabhängig vom offenen Wallet.
 */
function empfangGlobalerScanLaeuft() {
  if (Zustand.contextBereit === false) return true;
  if (Zustand.herkunftAlleLaeuft || Zustand.verlaufAlleLaeuft) return true;
  if (
    Zustand.rescanJob
    && String(Zustand.scanWalletId) === "alle"
    && Zustand.scanArt === "utxo"
  ) {
    return true;
  }
  const jobs = Zustand.jobsNav?.jobs || [];
  return jobs.some((job) => {
    if (!jobIstAktiv(job) || job.meta?.still) return false;
    if (job.kind === "trace-alle") return true;
    return job.kind === "verlauf" && Boolean(job.meta?.alle);
  });
}

/**
 * Empfang noch unsicher: UTXO-Scan, Historie, Tip-Nachzug, Wallet-Herkunft
 * oder ein globaler Scan (klären / Sammel-Verlauf).
 */
function empfangScanLaeuftFuer(walletId) {
  if (empfangGlobalerScanLaeuft()) return true;
  // „Alter klären“ ist ein Einzel-Trace, kein Scan-Job. Atmen, solange er läuft.
  if (Zustand.traceJobs && Zustand.traceJobs.size > 0) return true;
  if (!walletId) return false;
  if (
    Zustand.herkunftTiefWalletId
    && String(Zustand.herkunftTiefWalletId) === String(walletId)
  ) {
    return true;
  }
  if (herkunftTiefLaeuftFuer(walletId)) return true;
  if (
    Zustand.rescanJob
    && Zustand.scanWalletId === walletId
    && (Zustand.scanArt === "utxo" || Zustand.scanArt === "verlauf")
  ) {
    return true;
  }
  return tipSyncLaeuftFuer(walletId);
}

/** QR-Atem an, solange für das offene Wallet (oder global) ein Scan läuft. */
function stoesseEmpfangScanPuls() {
  if (empfangSonderAtemLaeuft()) return;
  const wid = Zustand.walletId || "";
  if (!empfangScanLaeuftFuer(wid)) return;
  zeichneEmpfangBeschaeftigt(wid);
}

/** Job in der Nav nicht mehr als laufend führen, damit der QR-Atem endet. */
function merkeScanJobBeendet(jobId) {
  if (!jobId) return;
  const jobs = Zustand.jobsNav?.jobs || [];
  for (const job of jobs) {
    if (!job || job.id !== jobId) continue;
    job.running = false;
    if (job.status === "running" || job.status === "queued") job.status = "done";
  }
  const cur = Zustand.jobsNav?.scan_pipeline?.current;
  if (cur && cur.job_id === jobId) {
    Zustand.jobsNav.scan_pipeline.current = null;
  }
}

/** Atem aus und Empfangsadresse zurück, sobald kein Scan mehr läuft. */
function loeseEmpfangScanPuls() {
  if (empfangSonderAtemLaeuft()) return;
  const wid = Zustand.walletId || "";
  if (empfangScanLaeuftFuer(wid)) return;
  const atmet = Boolean(Zustand.empfang && Zustand.empfang.puls)
    || (typeof EmpfangPuls !== "undefined" && EmpfangPuls.laeuft());
  if (!atmet) return;
  if (wid) {
    ladeEmpfang(wid).catch(() => {});
    return;
  }
  if (typeof EmpfangPuls !== "undefined") EmpfangPuls.stop();
}

async function ladeEmpfang(walletId, { still = false } = {}) {
  if (Zustand.contextBereit === false) {
    zeichneEmpfangLeer(t("dock.empfangPuls"), { puls: true });
    return null;
  }
  if (!walletId) {
    zeichneEmpfangLeer();
    return null;
  }

  const walletMeta = (Zustand.config?.wallets || []).find((w) => w.id === walletId);
  const scanLaeuft = empfangScanLaeuftFuer(walletId);

  // TxIN/Orange-₿: weder Poll noch zeigeWallet darf QR/Animation ersetzen.
  if (empfangSonderAtemLaeuft()) {
    return Zustand.empfangByWallet[walletId] || Zustand.empfang || null;
  }

  // Animation läuft: Poll nicht mit Adresse erschlagen —
  // * Scan/Sync-Puls: nur überspringen solange Scan wirklich läuft
  // * Ereignis-Atem (Konfetti/…): Zustand.empfang.puls ist nicht gesetzt
  if (still && typeof EmpfangPuls !== "undefined" && EmpfangPuls.laeuft()) {
    if (scanLaeuft) return null;
    if (!(Zustand.empfang && Zustand.empfang.puls)) return null;
  }

  // Scan/Sync hat Vorrang vor Lern-QR und Read-only-Text — Atem bis „gerade eben“.
  if (scanLaeuft) {
    zeichneEmpfangBeschaeftigt(walletId);
    return null;
  }

  // Scan-Puls hing nach Scan-Ende (stale tipSync) → stoppen und Adresse holen.
  // Konfetti/Sonderatem nicht anfassen (kein empfang.puls).
  if (
    typeof EmpfangPuls !== "undefined"
    && EmpfangPuls.laeuft()
    && Zustand.empfang
    && Zustand.empfang.puls
  ) {
    EmpfangPuls.stop();
  }

  // Lern-QR (Hover/Klick) nicht durch Poll/Cache überschreiben — nur ohne Scan.
  if (still && Zustand.lernThema && lernhinweiseAn() && Zustand.empfang?.lern) {
    return null;
  }

  // Flüchtigkeit: bei Kontextwechsel QR/Adresse sofort ungültig — ohne
  // Scan-Herzschlag (der nur bei echtem Scan/Sync startet, s. oben).
  const gleicherWallet = Zustand.empfang && Zustand.empfang.wallet_id === walletId
    && !Zustand.empfang.lern;

  if (walletMeta && walletMeta.read_only) {
    zeichneEmpfangReadOnly(walletMeta.name);
  } else if (!still || !gleicherWallet) {
    zeichneEmpfangLeer(t("dock.empfangLade"), { puls: false });
  }
  // still + gleiches Wallet (Poll): sichtbaren QR stehen lassen, bis neue
  // Antwort da ist — Adresse gehört noch zu diesem Wallet.

  Zustand.empfangLadeGen = (Zustand.empfangLadeGen || 0) + 1;
  const gen = Zustand.empfangLadeGen;
  try {
    const daten = await api(`/wallets/${walletId}/empfang`);
    if (gen !== Zustand.empfangLadeGen || Zustand.walletId !== walletId) {
      return null;
    }
    // Scan kann während dem Request gestartet haben — Cache-QR unterdrücken.
    if (empfangScanLaeuftFuer(walletId)) {
      zeichneEmpfangBeschaeftigt(walletId);
      return null;
    }
    // Index-Sprung = gezeigte Adresse wurde benutzt (oft Mempool).
    // Reihenfolge: Konfetti auf *alter* Adresse → Wallet-Update → neuer QR
    // erst nach Ende der Animation (nicht vorher umspringen).
    const prevEmp = Zustand.empfangByWallet[walletId]
      || (Zustand.empfang?.wallet_id === walletId ? Zustand.empfang : null);
    const prevIdx = prevEmp && Number.isFinite(Number(prevEmp.index))
      ? Number(prevEmp.index)
      : null;
    const neuIdx = Number(daten.index);
    const indexSprung = prevIdx != null && Number.isFinite(neuIdx) && neuIdx > prevIdx;

    if (indexSprung) {
      return starteEmpfangSprungMitKonfetti(walletId, daten, prevEmp);
    }

    Zustand.empfangByWallet[walletId] = daten;
    Zustand.empfang = daten;
    if (spieleQueuedIncomingFlash(walletId)) {
      return daten;
    }
    zeichneEmpfang(daten, { zahlung: false });
    return daten;
  } catch (fehler) {
    if (gen !== Zustand.empfangLadeGen) return null;
    if (empfangScanLaeuftFuer(walletId)) {
      zeichneEmpfangBeschaeftigt(walletId);
      return null;
    }
    if (!still) {
      zeichneEmpfangLeer(fehler.message || t("dock.empfangFehler"));
    }
    return null;
  }
}

function dockChatAn() {
  return Boolean(document.querySelector(".buehne")?.classList.contains("chat-an"));
}

function setzeEmpfangSpaltePct(spalten, startPct, startX, clientX) {
  const breite = spalten.getBoundingClientRect().width;
  if (breite < 40) return;
  // Nach rechts ziehen → QR-Spalte schmaler, bis das Quadrat an beide Ränder stößt.
  const delta = ((startX - clientX) / breite) * 100;
  const minPct = Math.max(4, (64 / breite) * 100);
  const pct = Math.min(48, Math.max(minPct, startPct + delta));
  spalten.style.setProperty("--dock-empfang-pct", `${Math.round(pct)}%`);
}

function merkeCssVar(schluessel, wert) {
  if (!wert) return;
  try {
    localStorage.setItem(schluessel, wert);
  } catch (_) {
    /* gleichgültig */
  }
}

function macheDockSpalter() {
  const spalter = $("#dock-spalter");
  const spalten = document.querySelector(".dock-spalten");
  if (!spalter || !spalten) return;

  try {
    const gemerkt = localStorage.getItem(DOCK_SPALTE_MERKER);
    if (gemerkt) spalten.style.setProperty("--dock-log-pct", gemerkt);
  } catch (_) {
    /* ohne Speicher bleibt Vorgabe */
  }

  let startX = 0;
  let startPct = 40;
  let zieht = false;
  let ziehtEmpfang = false;

  const beenden = (ereignis) => {
    if (!zieht) return;
    zieht = false;
    try {
      spalter.releasePointerCapture(ereignis.pointerId);
    } catch (_) {
      /* Capture war schon weg */
    }
    if (ziehtEmpfang) {
      merkeCssVar(
        EMPFANG_SPALTE_MERKER,
        getComputedStyle(spalten).getPropertyValue("--dock-empfang-pct").trim(),
      );
    } else {
      merkeCssVar(
        DOCK_SPALTE_MERKER,
        getComputedStyle(spalten).getPropertyValue("--dock-log-pct").trim(),
      );
    }
    ziehtEmpfang = false;
  };

  spalter.addEventListener("pointerdown", (ereignis) => {
    if (ereignis.button !== 0) return;
    const buehne = document.querySelector(".buehne");
    if (!buehne || !buehne.classList.contains("log-an")) return;
    zieht = true;
    ziehtEmpfang = !dockChatAn();
    startX = ereignis.clientX;
    if (ziehtEmpfang) {
      const roh = getComputedStyle(spalten).getPropertyValue("--dock-empfang-pct").trim();
      startPct = Number.parseFloat(roh) || 28;
    } else {
      const roh = getComputedStyle(spalten).getPropertyValue("--dock-log-pct").trim();
      startPct = Number.parseFloat(roh) || 40;
    }
    spalter.setPointerCapture(ereignis.pointerId);
    ereignis.preventDefault();
  });
  spalter.addEventListener("pointermove", (ereignis) => {
    if (!zieht) return;
    if (ziehtEmpfang) {
      setzeEmpfangSpaltePct(spalten, startPct, startX, ereignis.clientX);
      return;
    }
    const breite = spalten.getBoundingClientRect().width;
    if (breite < 40) return;
    const delta = ((ereignis.clientX - startX) / breite) * 100;
    // Platz für Assistent + Empfangs-QR lassen.
    const pct = Math.min(70, Math.max(15, startPct + delta));
    spalten.style.setProperty("--dock-log-pct", `${Math.round(pct)}%`);
  });
  spalter.addEventListener("pointerup", beenden);
  spalter.addEventListener("pointercancel", beenden);
}

/** Empfangs-QR horizontal relativ zum Assistenten (LLM) ziehbar. */
function macheEmpfangSpalter() {
  const spalter = $("#empfang-spalter");
  const spalten = document.querySelector(".dock-spalten");
  if (!spalter || !spalten) return;

  try {
    const gemerkt = localStorage.getItem(EMPFANG_SPALTE_MERKER);
    if (gemerkt) spalten.style.setProperty("--dock-empfang-pct", gemerkt);
  } catch (_) {
    /* ohne Speicher bleibt Vorgabe */
  }

  let startX = 0;
  let startPct = 22;
  let zieht = false;

  const beenden = (ereignis) => {
    if (!zieht) return;
    zieht = false;
    try {
      spalter.releasePointerCapture(ereignis.pointerId);
    } catch (_) {
      /* Capture war schon weg */
    }
    merkeCssVar(
      EMPFANG_SPALTE_MERKER,
      getComputedStyle(spalten).getPropertyValue("--dock-empfang-pct").trim(),
    );
  };

  spalter.addEventListener("pointerdown", (ereignis) => {
    if (ereignis.button !== 0) return;
    zieht = true;
    startX = ereignis.clientX;
    const roh = getComputedStyle(spalten)
      .getPropertyValue("--dock-empfang-pct")
      .trim();
    startPct = Number.parseFloat(roh) || 22;
    spalter.setPointerCapture(ereignis.pointerId);
    ereignis.preventDefault();
  });
  spalter.addEventListener("pointermove", (ereignis) => {
    if (!zieht) return;
    setzeEmpfangSpaltePct(spalten, startPct, startX, ereignis.clientX);
  });
  spalter.addEventListener("pointerup", beenden);
  spalter.addEventListener("pointercancel", beenden);
}

/* --- wallet-view-scans --- */
// ---------------------------------------------------------------------------
// Wallet-Ansicht
// ---------------------------------------------------------------------------

/**
 * Geschätzte Quelle nur für die Scan-/Sync-Leiste (nicht für Cache-GETs).
 * Tip-Nachzug bevorzugt BIP-158, wenn Peers da sind.
 */
function quellKeyFuerLadehinweis(job) {
  if (job?.meta?.source) return job.meta.source;
  const liste = Zustand.config?.sources || [];
  const nach = {};
  for (const q of liste) nach[q.key] = q;
  const erreichbar = (key) => {
    const q = nach[key];
    if (!q || !q.configured) return false;
    return q.reachable === true || (q.peer_count || 0) > 0;
  };
  if (job?.kind === "wallet_sync") {
    if (erreichbar("bip158")) return "bip158";
    if (erreichbar("own_fulcrum")) return "own_fulcrum";
    if (erreichbar("own_core")) return "own_core";
  }
  for (const key of [
    "own_fulcrum", "own_core", "bip158", "public_onion", "clearnet",
  ]) {
    if (erreichbar(key)) return key;
  }
  return autoQuelle(liste)?.key || null;
}

function ladeHinweisVonQuelle(key) {
  switch (key) {
    case "own_fulcrum":
    case "public_onion":
    case "clearnet":
      return t("common.loadingFromElectrum");
    case "own_core":
      return t("common.loadingFromCore");
    case "bip158":
      return t("common.loadingFromP2P");
    default:
      return t("common.loadingFromCache");
  }
}

/**
 * Wallet-Überschrift in der großen Schrift: Name, optional
 * (sats bzw. BTC, ≈ Fiat zum Spotkurs) in derselben Zeile.
 * sats === undefined: nur der Name.
 */
function setzeWalletTitel(wallet, sats) {
  const el = $("#wallet-titel");
  if (!el) return;
  const base = (wallet && wallet.name) || t("common.wallet");
  if (sats === undefined) {
    setzeText(el, base);
    return;
  }
  const basis = formatSatsBasis(Number(sats) || 0);
  const fiat = formatEurAusSats(Number(sats) || 0);
  const klammer = fiat ? `${basis}, ≈ ${fiat}` : basis;
  setzeText(el, `${base} (${klammer})`);
}

/**
 * Lot-Anteile aller aktuellen UTXOs dieses Wallets.
 * Ohne Herkunft (ungeprüft / ohne Lot-Felder) zählt der ganze Betrag grau.
 */
function walletLotMischungAusEvents(events) {
  const acc = { gruen: 0, orange: 0, grau: 0 };
  for (const e of events || []) {
    const wert = Math.max(0, Math.floor(Number(e.value_sats) || 0));
    const hatLot = e.sats_gruen !== null && e.sats_gruen !== undefined;
    if (!hatLot || e.geprueft === false) {
      acc.grau += wert;
      continue;
    }
    acc.gruen += Math.max(0, Math.floor(Number(e.sats_gruen) || 0));
    acc.orange += Math.max(0, Math.floor(Number(e.sats_orange) || 0));
    acc.grau += Math.max(0, Math.floor(Number(e.sats_grau) || 0));
  }
  return acc.gruen + acc.orange + acc.grau > 0 ? acc : null;
}

function setzeWalletLotDonut(mischung) {
  const punkt = $("#wallet-lot");
  if (!punkt) return;
  if (!mischung || typeof setzeLotDonut !== "function") {
    if (typeof entferneLotDonut === "function") entferneLotDonut(punkt);
    punkt.hidden = true;
    punkt.setAttribute("aria-hidden", "true");
    return;
  }
  setzeLotDonut(punkt, mischung);
  const da = punkt.classList.contains("lot-donut");
  punkt.hidden = !da;
  if (da) punkt.removeAttribute("aria-hidden");
  else punkt.setAttribute("aria-hidden", "true");
}

/** Ring links vom Namen: Steuer-Lots, sonst der ganze Bestand grau. */
function aktualisiereWalletLotDonut() {
  const id = Zustand.walletId;
  const stand = Zustand.fifoSpend;
  if (
    id
    && stand
    && String(stand.walletId || "") === String(id)
    && stand.zustand === "fertig"
  ) {
    const mix = walletLotMischungAusEvents(stand.events);
    if (mix) {
      setzeWalletLotDonut(mix);
      return;
    }
  }
  const daten = Zustand._walletUtxoDaten;
  const grau = daten && daten.has_cache
    ? Math.max(0, Math.floor(Number(daten.total_sats) || 0))
    : 0;
  if (grau > 0) {
    setzeWalletLotDonut({ gruen: 0, orange: 0, grau });
    return;
  }
  setzeWalletLotDonut(null);
}

/**
 * Fallende Zeichen in der großen Karte, solange der Bestand mit UTXOs
 * aus dem Cache kommt. Leerer Cache und „keine UTXOs“ bleiben bei ihrer
 * Hinweis-Karte — die ist schnell da und sagt schon das Richtige.
 * Kurze Antworten blenden den Regen nicht auf.
 */
const WALLET_WARTE_VERZUG_MS = 220;
const WALLET_WARTE_LATEIN = "0123456789ABCDEF";
const WALLET_WARTE_KANA = "ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖﾗﾘﾙﾚﾛﾜﾝ";
let walletWarteGen = 0;
let walletWarteTimer = 0;
let walletWarteRahmen = 0;
let walletWarteBeobachter = null;

function walletHatSchonUtxos(wallet) {
  return Number(wallet && wallet.utxo_count) > 0;
}

function walletWarteSchrift() {
  const kandidaten = [
    "Hiragino Sans",
    "Hiragino Kaku Gothic ProN",
    "Yu Gothic",
    "Yu Gothic UI",
    "MS Gothic",
    "Noto Sans CJK JP",
    "Noto Sans JP",
  ];
  if (document.fonts && document.fonts.check) {
    for (const name of kandidaten) {
      try {
        if (document.fonts.check(`16px "${name}"`)) {
          return { font: `"${name}", sans-serif`, kana: true };
        }
      } catch (_) { /* unbekannter Schriftname */ }
    }
  }
  return {
    font: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
    kana: false,
  };
}

function walletWarteAus() {
  walletWarteGen += 1;
  if (walletWarteTimer) {
    clearTimeout(walletWarteTimer);
    walletWarteTimer = 0;
  }
  if (walletWarteRahmen) {
    cancelAnimationFrame(walletWarteRahmen);
    walletWarteRahmen = 0;
  }
  if (walletWarteBeobachter) {
    walletWarteBeobachter.disconnect();
    walletWarteBeobachter = null;
  }
  const kasten = $("#wallet-warte");
  if (kasten) kasten.hidden = true;
}

function starteWalletWarteRegen(kasten, gen) {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const leinwand = $("#wallet-warte-leinwand");
  if (!leinwand || !leinwand.getContext) return;
  const ctx = leinwand.getContext("2d", { alpha: false });
  if (!ctx) return;
  const schrift = walletWarteSchrift();
  const zeichen = schrift.kana
    ? WALLET_WARTE_KANA + WALLET_WARTE_LATEIN
    : WALLET_WARTE_LATEIN;
  const stil = getComputedStyle(kasten);
  const grund = (stil.getPropertyValue("--warte-grund") || "#14181c").trim();
  // Zeichen wie der Text der grünen Pillen. Das Status-Label bleibt --warte-kopf.
  const kopf = (stil.getPropertyValue("--gut") || "#2C7460").trim();
  const zell = 18;
  let spalten = [];
  let breite = 0;
  let hoehe = 0;

  const messe = () => {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(1, kasten.clientWidth);
    const h = Math.max(1, kasten.clientHeight);
    leinwand.width = Math.floor(w * dpr);
    leinwand.height = Math.floor(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    breite = w;
    hoehe = h;
    const n = Math.max(1, Math.ceil(w / zell));
    spalten = Array.from({ length: n }, () => ({
      y: Math.random() * (h / zell),
      v: 0.08 + Math.random() * 0.14,
    }));
    ctx.fillStyle = grund;
    ctx.fillRect(0, 0, w, h);
  };
  messe();
  if (typeof ResizeObserver === "function") {
    walletWarteBeobachter = new ResizeObserver(() => {
      if (gen !== walletWarteGen) return;
      messe();
    });
    walletWarteBeobachter.observe(kasten);
  }

  const tick = () => {
    if (gen !== walletWarteGen) return;
    if (kasten.hidden || Zustand.ansicht !== "wallet") {
      walletWarteRahmen = 0;
      return;
    }
    ctx.fillStyle = "rgba(20, 24, 28, 0.16)";
    ctx.fillRect(0, 0, breite, hoehe);
    ctx.font = `15px ${schrift.font}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillStyle = kopf;
    for (let i = 0; i < spalten.length; i++) {
      const s = spalten[i];
      const glyph = zeichen[Math.floor(Math.random() * zeichen.length)];
      ctx.globalAlpha = 0.45 + Math.random() * 0.55;
      ctx.fillText(glyph, i * zell + zell / 2, s.y * zell);
      s.y += s.v;
      if (s.y * zell > hoehe && Math.random() > 0.96) {
        s.y = -Math.random() * 8;
        s.v = 0.08 + Math.random() * 0.14;
      }
    }
    ctx.globalAlpha = 1;
    walletWarteRahmen = requestAnimationFrame(tick);
  };
  walletWarteRahmen = requestAnimationFrame(tick);
}

function walletWarteAn() {
  const kasten = $("#wallet-warte");
  if (!kasten) return;
  walletWarteAus();
  const gen = walletWarteGen;
  walletWarteTimer = setTimeout(() => {
    walletWarteTimer = 0;
    if (gen !== walletWarteGen) return;
    if (Zustand.ansicht !== "wallet") return;
    setzeText($("#wallet-warte-text"), t("common.loadingFromCache"));
    kasten.hidden = false;
    starteWalletWarteRegen(kasten, gen);
  }, WALLET_WARTE_VERZUG_MS);
}

async function zeigeWallet(walletId, { ohneEmpfang = false } = {}) {
  Zustand.walletId = walletId;
  Zustand.walletLadeGen = (Zustand.walletLadeGen || 0) + 1;
  const ladeGen = Zustand.walletLadeGen;
  zeigeAnsicht("wallet");
  // Während TxIN/Orange-₿ / Empfang-Sprung-Konfetti nicht neu laden.
  if (
    !ohneEmpfang
    && !empfangSonderAtemLaeuft()
    && Zustand._empfangSprungInArbeit !== String(walletId)
  ) {
    ladeEmpfang(walletId).catch(() => {});
  }

  const wallet = (Zustand.config?.wallets || []).find((w) => w.id === walletId);
  setzeWalletTitel(wallet);
  if (typeof setzeWalletLotDonut === "function") setzeWalletLotDonut(null);
  // Erst Cache (schnell), Mempool-Pending danach im Hintergrund.
  setzeText($("#wallet-meta"), t("common.loadingFromCache"));
  $("#adress-liste").hidden = true;
  $("#wallet-leer").hidden = true;
  // Regen nur, wenn die Nav schon UTXOs kennt. Sonst bleibt die Fläche
  // kurz leer, bis „noch kein Cache“ oder „keine unspent UTXOs“ steht.
  if (walletHatSchonUtxos(wallet)) walletWarteAn();
  else walletWarteAus();

  // Seitenweise (ISSUES P2): Adressgruppen kommen seitenweise vom Server,
  // gefiltert über alle Seiten; die Seitengröße ersetzt „Top 10/25/Alle“.
  // Anfragen des vorigen Wallets freigeben — ihr Ergebnis zeigt keiner mehr.
  if (Zustand.walletQuelle?.abbrechen) Zustand.walletQuelle.abbrechen();
  const quelle = walletSeitenQuelle(walletId, "bestand");
  Zustand.walletQuelle = quelle;
  try {
    const daten = await api(
      `/wallets/${walletId}/utxos?${walletListenParameter("bestand", 0, quelle.groesse, quelle.q)}&mempool=0`,
    );
    if (Zustand.walletId !== walletId || Zustand.walletLadeGen !== ladeGen) return;
    // „Bereits ausgegeben“ hängt zeichneUtxos nach, sobald der Bestand
    // noch auf die Verlaufsdatei wartet. Ein zweiter Paint (Mempool,
    // Scan-Ende) darf diese Antwort nicht verwerfen.
    zeichneUtxos(daten, wallet, { ...bestandSeitenAuszug(daten), offset: 0 });
  } catch (fehler) {
    if (Zustand.walletId !== walletId || Zustand.walletLadeGen !== ladeGen) return;
    zeigeLeer(t("wallet.loadFailed", { msg: fehler.message }), "");
    setzeText($("#wallet-meta"), "");
  }
  aktualisiereScanAnzeige();

  // Während des Starts wartet der Mempool-Abgleich serverseitig auf alle
  // Wallets und hielte so lange eine Browser-Verbindung. Er kommt nach dem
  // Start, und nur für das dann offene Wallet.
  if (!walletMempoolErlaubt()) {
    Zustand.walletMempoolNachStart = walletId;
    return;
  }
  Zustand.walletMempoolNachStart = null;

  // Pending über eigenen Electrs — blockiert den Erst-Paint nicht.
  // Dieselbe Liste noch einmal zu zeichnen lässt die Donuts flackern.
  // Neu malen nur, wenn der Mempool-Stand die Zeilen ändert.
  quelle.seite(0)
    .then((seite) => {
      if (Zustand.walletId !== walletId || Zustand.walletLadeGen !== ladeGen) return;
      if (Zustand.walletQuelle !== quelle) return;
      if (walletListeGleich(daten, seite.antwort)) {
        merkeWalletPending(seite.antwort, wallet);
        return;
      }
      zeichneUtxos(seite.antwort, wallet, seite);
      aktualisiereScanAnzeige();
    })
    .catch(() => {});
}

/** Was der Mempool an einer Zeile ändert. */
function walletUtxoStand(utxo) {
  if (!utxo) return "";
  return [
    utxo.key || "",
    utxo.spending_pending ? "1" : "0",
    utxo.receive_pending ? "1" : "0",
    utxo.spent ? "1" : "0",
    utxo.value_sats ?? "",
  ].join(":");
}

function walletGruppenStand(daten) {
  const gruppen = (daten && daten.addresses) || [];
  return gruppen.map((gruppe) => (
    (gruppe.utxos || []).map(walletUtxoStand).join(",")
  )).join("|");
}

/** Cache-Liste und Mempool-Nachzug zeigen dieselben Zeilen. */
function walletListeGleich(vorher, nachher) {
  if (!vorher || !nachher) return false;
  if (Number(vorher.total_count) !== Number(nachher.total_count)) return false;
  if (Number(vorher.total_sats) !== Number(nachher.total_sats)) return false;
  return walletGruppenStand(vorher) === walletGruppenStand(nachher);
}

/** Pending-Zahlen in die Meta-Zeile, ohne die Adressliste neu zu malen. */
function merkeWalletPending(daten, wallet) {
  if (!daten || !wallet || !wallet.id) return;
  const pendOut = Number(daten.pending_spending_count || 0);
  const pendIn = Number(daten.pending_receive_count || 0);
  const internOut = daten.pending_spending_internal ?? (daten.utxos || []).some(
    (u) => u && u.spending_pending && u.spending_internal,
  );
  if (typeof meldePendingAenderung === "function") {
    meldePendingAenderung(wallet.id, pendIn, pendOut, { internOut });
  }
}

/** Anfrage-Parameter der Wallet-Liste (Seite, Sortierung, Kopf-Filter). */
function walletListenParameter(teil, offset, limit, filter = "") {
  const p = new URLSearchParams(filter);
  p.set("seite", "1");
  p.set("teil", teil);
  // Ausgegeben: dieselbe Darstellung wie in der Herkunft (Volumen/Alter).
  p.set("modus", teil === "verlauf" ? (Zustand.traceSort || "volume-desc") : "gruppen");
  p.set("sort", $("#sort-wahl")?.value || "betrag");
  p.set("offset", String(offset));
  p.set("limit", String(limit));
  p.set("lang", uiSprache());
  // Ausgegeben kommt aus dem Verlaufs-Cache. Der Mempool-Check gehört zum
  // Bestand (Hintergrund nach dem Erst-Paint), nicht zum Aufklappen.
  if (teil === "verlauf") p.set("mempool", "0");
  // Bestand zuerst aus der UTXO-Datei. Die Verlaufs-Summen holt
  // holeVerlaufStand, sobald die Verlaufsdatei dieses Wallets gelesen ist.
  // Blättern und der Mempool-Nachzug behalten einen schon bekannten Verlauf.
  else p.set("verlauf", "0");
  return p.toString();
}

/**
 * Verlaufs-Summen nach dem UTXO-Paint. Liest nur die Verlaufsdatei.
 * Ein schon gezeichnetes UTXO-Bild bleibt stehen; Meta-Zeile und
 * „Bereits ausgegeben“ ziehen nach. Noch keine Zeilen: einmal ganz zeichnen,
 * damit ein Wallet nur mit Historie nicht auf „nie gescannt“ stehen bleibt.
 */
function holeVerlaufStand(walletId, ladeGen, versuch = 0) {
  const id = String(walletId || "");
  if (!id) return;
  // Ein Paint, der den vorigen ersetzt, solange die Datei noch lädt,
  // startet keine zweite Lesung. Die laufende Antwort gilt für den
  // wartenden Bestand derselben Wallet.
  if (!Zustand._verlaufStandLauf) Zustand._verlaufStandLauf = {};
  if (Zustand._verlaufStandLauf[id]) return;
  const token = {};
  Zustand._verlaufStandLauf[id] = token;
  const sprache = typeof uiSprache === "function" ? uiSprache() : "de";
  api(
    `/wallets/${id}/utxos?seite=1&teil=verlaufstand&mempool=0&lang=${sprache}`,
  )
    .then((stand) => {
      try {
        if (!Zustand._verlaufStandLauf || Zustand._verlaufStandLauf[id] !== token) return;
        const hat = Boolean(stand && stand.hat_verlauf);
        const verlauf = (stand && stand.verlauf) || {
          total_count: 0,
          total_sats: 0,
          pending_count: 0,
          shown_count: 0,
          utxos: [],
          addresses: [],
        };
        if (hat) {
          if (!Zustand.verlaufNachWallet) Zustand.verlaufNachWallet = {};
          Zustand.verlaufNachWallet[id] = {
            hat_verlauf: true,
            verlauf,
            wallet_id: id,
          };
        }
        const aktuell = Zustand._walletUtxoDaten;
        const payloadId = String((aktuell && aktuell.wallet_id) || "");
        const offen = Zustand.ansicht === "wallet"
          && String(Zustand.walletId || "") === id
          && aktuell
          && (!payloadId || payloadId === id);
        if (!offen) return;
        const gleicheGen = Zustand.walletLadeGen === ladeGen;
        const wartet = aktuell.verlauf_ausstehend === true;
        // Neu gezeichnet, Verlauf aber noch nicht da: die Antwort gehört
        // zu diesem Bild. Nur eine schon fertige neuere Lesung bleibt stehen.
        if (!gleicheGen && !wartet) return;
        aktuell.hat_verlauf = hat;
        aktuell.verlauf = verlauf;
        aktuell.verlauf_ausstehend = false;
        const wallet = (Zustand.config?.wallets || []).find((w) => w.id === id) || null;
        const liste = $("#adress-liste");
        const sichtbar = Boolean(liste && !liste.hidden && Number(aktuell.total_count) > 0);
        if (!sichtbar) {
          zeichneUtxos(aktuell, wallet, Zustand._walletUtxoSeite);
          return;
        }
        setzeWalletBestandtext(aktuell, wallet, Zustand._walletUtxoSeite);
        setzeWalletAusgegeben(aktuell, Zustand._walletUtxoSeite);
      } catch (_) {
        /* Anzeigefehler nicht als fehlgeschlagene Lesung wiederholen. */
      }
    })
    .catch(() => {
      if (Zustand._verlaufStandLauf && Zustand._verlaufStandLauf[id] === token) {
        delete Zustand._verlaufStandLauf[id];
      }
      if (
        versuch < 1
        && Zustand.walletLadeGen === ladeGen
        && String(Zustand.walletId || "") === id
      ) {
        holeVerlaufStand(id, ladeGen, versuch + 1);
      }
    })
    .finally(() => {
      if (Zustand._verlaufStandLauf && Zustand._verlaufStandLauf[id] === token) {
        delete Zustand._verlaufStandLauf[id];
      }
    });
}

/**
 * Mempool-Abgleich (Pending über Electrs) erst, wenn der Start fertig ist.
 * Vorher wartet der Server dafür auf den Kontext aller Wallets.
 */
function walletMempoolErlaubt() {
  return Zustand.contextBereit !== false;
}

/**
 * Start fertig: Mempool-Markierungen für das jetzt offene Wallet nachholen.
 * Wallets, die während des Starts nur kurz offen waren, holt das nicht nach.
 */
function holeWalletMempoolNachStart() {
  if (!walletMempoolErlaubt()) return false;
  const offen = Zustand.walletMempoolNachStart;
  Zustand.walletMempoolNachStart = null;
  if (!offen || Zustand.ansicht !== "wallet" || Zustand.walletId !== offen) return false;
  ladeWalletSeitenNeu();
  return true;
}

/** Seitenquelle der Wallet-Ansicht; Pending über den eigenen Electrs. */
function walletSeitenQuelle(walletId, teil) {
  const filter = kopfFilterParameter().toString();
  const abbruch = new AbortController();
  const quelle = neueSeitenQuelle({
    groesse: pagerGroesse(teil === "verlauf" ? "ausgegeben" : "wallet"),
    laden: (o, l) => {
      let p = walletListenParameter(teil, o, l, filter);
      // Blättern/Filtern während des Starts: nur Cache (s. walletMempoolErlaubt).
      if (teil !== "verlauf" && !walletMempoolErlaubt()) p += "&mempool=0";
      return api(`/wallets/${walletId}/utxos?${p}`, { signal: abbruch.signal });
    },
    auszug: teil === "verlauf" ? verlaufSeitenAuszug : bestandSeitenAuszug,
  });
  quelle.q = filter;
  quelle.abbrechen = () => abbruch.abort();
  return quelle;
}

/** Filter/Seitengröße geändert: erste Seite neu, ohne die Ansicht zu leeren. */
function ladeWalletSeitenNeu() {
  const walletId = Zustand.walletId;
  if (Zustand.ansicht !== "wallet" || !walletId) return;
  const wallet = (Zustand.config?.wallets || []).find((w) => w.id === walletId);
  if (Zustand.walletQuelle?.abbrechen) Zustand.walletQuelle.abbrechen();
  const quelle = walletSeitenQuelle(walletId, "bestand");
  Zustand.walletQuelle = quelle;
  quelle.seite(0)
    .then((seite) => {
      if (Zustand.walletId !== walletId || Zustand.walletQuelle !== quelle) return;
      zeichneUtxos(seite.antwort, wallet, seite);
    })
    .catch(() => {});
}

/**
 * „Bereits ausgegeben“ dieses Wallets aufklappen und das UTXO in seinem
 * Herkunftsbaum zeigen. Der Abschnitt ist seitenweise — der Sprung filtert
 * auf den Schlüssel, damit die Zeile auf der ersten Seite liegt.
 */
async function springeZuAusgegebenemUtxo(walletId, key) {
  if (!walletId || !key) return false;
  if (Zustand.ansicht !== "wallet" || Zustand.walletId !== walletId) {
    await zeigeWallet(walletId, { ohneEmpfang: true });
  }
  if (Zustand.walletId !== walletId) return false;
  // Hintergrund-Nachzug der Wallet-Ansicht darf die eingesetzte Zeile
  // nicht wieder zuklappen.
  Zustand.walletLadeGen = (Zustand.walletLadeGen || 0) + 1;

  const block = $("#wallet-ausgegeben")?.querySelector(".ausgegeben-block");
  const inhalt = block?.querySelector(".ausgegeben-inhalt");
  const kopf = block?.querySelector(".adress-kopf");
  if (!block || !inhalt || typeof api !== "function") return false;

  const p = new URLSearchParams();
  p.set("seite", "1");
  p.set("teil", "verlauf");
  p.set("modus", "volume-desc");
  p.set("sort", "betrag");
  p.set("offset", "0");
  p.set("limit", "25");
  p.set("mempool", "0");
  p.set("lang", typeof uiSprache === "function" ? uiSprache() : "de");
  p.set("q", key);
  let antwort;
  try {
    antwort = await api(`/wallets/${encodeURIComponent(walletId)}/utxos?${p}`);
  } catch (fehler) {
    return false;
  }
  if (Zustand.walletId !== walletId) return false;
  const seite = typeof verlaufSeitenAuszug === "function"
    ? verlaufSeitenAuszug(antwort)
    : { art: "utxos", items: [], total: 0 };
  inhalt.replaceChildren();
  if (typeof fuelleTraceSeite === "function") fuelleTraceSeite(inhalt, seite);
  inhalt.dataset.gezeichnet = "ja";
  if (typeof setzeKlapp === "function") {
    setzeKlapp(kopf, kopf && kopf.querySelector(".klapp"), inhalt, true);
  } else {
    inhalt.hidden = false;
  }

  let wurzel = inhalt.querySelector(
    `.utxo-wurzel[data-key="${CSS.escape(key)}"]`,
  );
  if (!wurzel) {
    const gruppe = inhalt.querySelector(".adress-gruppe");
    if (gruppe?.baueUtxos) gruppe.baueUtxos();
    wurzel = inhalt.querySelector(
      `.utxo-wurzel[data-key="${CSS.escape(key)}"]`,
    );
  }
  if (!wurzel) return false;
  const gruppe = wurzel.closest(".adress-gruppe");
  if (gruppe?.klappeAuf) gruppe.klappeAuf();
  if (wurzel.oeffneHerkunft) wurzel.oeffneHerkunft();
  wurzel.classList.add("herkunft-sprung");
  wurzel.scrollIntoView({ behavior: "smooth", block: "center" });
  setTimeout(() => wurzel.classList.remove("herkunft-sprung"), 2400);
  return true;
}

/**
 * Bestand dieses Wallets: die UTXO-Zeile aufklappen.
 * Dort sitzen „Scan neu“ und „Herkunftslücken schließen“.
 */
async function springeZuWalletUtxo(walletId, key, adresse = "") {
  if (!walletId || !key || typeof zeigeWallet !== "function") return false;
  if (Zustand.ansicht !== "wallet" || Zustand.walletId !== walletId) {
    await zeigeWallet(walletId, { ohneEmpfang: true });
  }
  if (Zustand.walletId !== walletId) return false;
  // zeigeWallet startet danach noch den Mempool-Nachzug. Dessen Generation
  // merken, sonst malt er die ungefilterte Liste über die gesprungene Zeile.
  const sperre = Zustand.walletLadeGen;

  const p = new URLSearchParams();
  p.set("seite", "1");
  p.set("teil", "bestand");
  p.set("modus", "gruppen");
  p.set("sort", "betrag");
  p.set("offset", "0");
  p.set("limit", "25");
  p.set("mempool", "0");
  p.set("lang", typeof uiSprache === "function" ? uiSprache() : "de");
  // Volle txid:vout trifft den Filter oft nicht (Kurzform, Adresse, Betrag).
  // Erst die Adresse, dann die Kurzform, dann der volle Schlüssel.
  const suche = [adresse, key.length > 16 ? `${key.slice(0, 12)}…${key.slice(-8)}` : "", key]
    .map((s) => String(s || "").trim())
    .filter((s, i, alle) => s && alle.indexOf(s) === i);
  let antwort = null;
  for (const q of suche) {
    p.set("q", q);
    try {
      const probe = await api(`/wallets/${encodeURIComponent(walletId)}/utxos?${p}`);
      const items = (typeof bestandSeitenAuszug === "function"
        ? bestandSeitenAuszug(probe).items
        : probe.addresses) || [];
      const trifft = items.some((g) => (g.utxos || []).some((u) => u.key === key));
      antwort = probe;
      if (trifft) break;
    } catch (_) {
      antwort = null;
    }
  }
  if (!antwort || Zustand.walletId !== walletId || Zustand.walletLadeGen !== sperre) {
    return false;
  }
  const seite = typeof bestandSeitenAuszug === "function"
    ? { ...bestandSeitenAuszug(antwort), offset: 0 }
    : null;
  const wallet = (Zustand.config?.wallets || []).find((w) => w.id === walletId);
  zeichneUtxos(antwort, wallet, seite);

  const koerper = $("#adress-koerper");
  let zeile = koerper?.querySelector(
    `.utxo-zeile[data-key="${CSS.escape(key)}"]`,
  );
  if (!zeile) return false;
  const gruppe = zeile.closest(".adress-gruppe");
  const inhalt = gruppe?.querySelector(".adress-utxos");
  const kopf = gruppe?.querySelector(".adress-kopf");
  if (inhalt && kopf && typeof setzeKlapp === "function") {
    setzeKlapp(kopf, kopf.querySelector(".klapp"), inhalt, true);
  }
  haengeLueckenSchliessenAn(zeile, key);
  zeile.classList.add("herkunft-sprung");
  zeile.scrollIntoView({ behavior: "smooth", block: "center" });
  setTimeout(() => zeile.classList.remove("herkunft-sprung"), 2400);
  return true;
}

/** „Herkunftslücken schließen“ neben „Scan neu“, wenn die Zeile noch keinen Baum hat. */
function haengeLueckenSchliessenAn(zeile, key) {
  if (!zeile || zeile.querySelector(".luecken-aus-plot")) return;
  const knopf = document.createElement("button");
  knopf.type = "button";
  knopf.className = "trace-link luecken-aus-plot";
  knopf.textContent = t("trace.folgeLuecken");
  knopf.title = t("trace.folgeLueckenTitle");
  knopf.addEventListener("click", (ereignis) => {
    ereignis.preventDefault();
    ereignis.stopPropagation();
    if (!window.confirm(t("trace.folgeLueckenConfirm"))) return;
    if (typeof zeigeHerkunftFuer === "function") {
      Zustand.traceVervollstaendigen = { key, buendel: true };
      zeigeHerkunftFuer(key, { neu: true });
    }
  });
  const scan = zeile.querySelector(".trace-link");
  if (scan) scan.insertAdjacentElement("afterend", knopf);
  else zeile.append(knopf);
}

/** Andere Seite der Adressgruppen; „Bereits ausgegeben“ bleibt stehen. */
async function zeigeWalletSeite(offset) {
  const quelle = Zustand.walletQuelle;
  if (!quelle) return;
  const seite = await quelle.seite(offset);
  if (Zustand.walletQuelle !== quelle) return;
  const koerper = $("#adress-koerper");
  koerper.replaceChildren();
  Zustand._walletUtxoSeite = seite;
  for (const gruppe of seite.items) koerper.append(zeichneAdressGruppe(gruppe));
  koerper.append(walletPager(seite));
  wendeKopfFilterAn();
  if (typeof aktualisiereFifoAuswahlListe === "function") aktualisiereFifoAuswahlListe();
}

function walletPager(seite) {
  return zeichnePager({
    total: seite.total,
    offset: seite.offset,
    groesse: Zustand.walletQuelle ? Zustand.walletQuelle.groesse : pagerGroesse("wallet"),
    ansicht: "wallet",
    onSeite: (o) => zeigeWalletSeite(o).catch(() => {}),
    onGroesse: () => ladeWalletSeitenNeu(),
  });
}

function zeigeLeer(titel, text) {
  walletWarteAus();
  const kasten = $("#wallet-leer");
  kasten.replaceChildren();
  const stark = document.createElement("strong");
  stark.textContent = titel;
  kasten.append(stark);
  if (text) kasten.append(document.createTextNode(text));
  kasten.hidden = false;
  $("#adress-liste").hidden = true;
  $("#sanktions-karte").hidden = true;
  if (typeof aktualisiereWalletLotDonut === "function") aktualisiereWalletLotDonut();
}

/**
 * Ein neuer Bestand ohne Verlauf übernimmt den schon gelesenen Verlauf
 * desselben Wallets. Sonst würde Blättern oder der Mempool-Nachzug die
 * Zeile „bereits ausgegeben“ wieder leer räumen.
 *
 * Der vorige Paint kann selbst noch warten (Mempool kam vor der
 * Verlaufsdatei). Dann gilt der zuletzt gelesene Stand dieser Wallet,
 * die Summen holt holeVerlaufStand danach neu.
 */
function verlaufErgaenzen(daten) {
  if (!daten || daten.verlauf_ausstehend !== true) return;
  const id = String(daten.wallet_id || "");
  if (!id) return;
  const alt = Zustand._walletUtxoDaten;
  const altPasst = Boolean(
    alt
    && alt.verlauf_ausstehend !== true
    && String(alt.wallet_id || "") === id
    && alt.hat_verlauf,
  );
  const gemerkt = Zustand.verlaufNachWallet && Zustand.verlaufNachWallet[id];
  const quelle = altPasst ? alt : (gemerkt && gemerkt.hat_verlauf ? gemerkt : null);
  if (!quelle) return;
  daten.hat_verlauf = true;
  daten.verlauf = quelle.verlauf;
  // Gemerkter Stand kann von vor dem letzten Historie-Lauf sein.
  // Ausstehend lassen, damit die frischen Summen nachgezogen werden.
  if (altPasst) daten.verlauf_ausstehend = false;
}

/** Meta-Zeile der Wallet-Ansicht, inklusive „bereits ausgegeben“, sobald bekannt. */
function setzeWalletBestandtext(daten, wallet, seite = null) {
  const hatVerlauf = Boolean(daten && daten.hat_verlauf);
  const teile = [];
  // UTXO-Datei und Verlauf sind getrennte Caches. Historie allein füllt
  // den Verlauf; „kein UTXO-Cache“ darf dann nicht die Verlaufs-Zeit anhängen.
  const utxoDatei = Boolean(daten && daten.has_cache);
  const cacheDa = utxoDatei || hatVerlauf;
  if (utxoDatei) {
    const utxoListe = daten.utxos || [];
    setzeWalletTitel(wallet, daten.total_sats);
    teile.push(`${daten.total_count} UTXO`);
    if (!seite && daten.shown_count < daten.total_count) {
      teile.push(
        `angezeigt: ${daten.shown_count} · ${formatSatsGemeinsam(daten.shown_sats, utxoListe)}`,
      );
    }
    const pendOut = Number(daten.pending_spending_count || 0);
    const pendIn = Number(daten.pending_receive_count || 0);
    if (wallet && wallet.id) {
      // Seitenweise zählt der Server über den ganzen Bestand.
      const internOut = daten.pending_spending_internal ?? (daten.utxos || []).some(
        (u) => u && u.spending_pending && u.spending_internal,
      );
      meldePendingAenderung(wallet.id, pendIn, pendOut, { internOut });
    }
    if (pendOut > 0 || pendIn > 0) {
      const bits = [];
      if (pendOut > 0) bits.push(t("wallet.metaPendingOut", { n: pendOut }));
      if (pendIn > 0) bits.push(t("wallet.metaPendingIn", { n: pendIn }));
      teile.push(bits.join(", "));
    }
  } else {
    teile.push(t("ui.hard.d22bed085a"));
  }
  if (hatVerlauf && daten.verlauf) {
    const pendingN = Number(daten.verlauf.pending_count || daten.pending_spends || 0);
    teile.push(
      daten.verlauf.total_count
        ? t("wallet.metaSpent", { n: daten.verlauf.total_count })
          + (pendingN > 0 ? ` · ${t("wallet.spentPendingCount", { n: pendingN })}` : "")
        : t("wallet.metaHistoryNoSpends"),
    );
  }
  const staubN = Number(daten.staub_anzahl || 0);
  if (staubN > 0) {
    const verknuepftN = Number(daten.staub_verknuepft_anzahl || 0);
    teile.push(
      t("wallet.metaDust", { n: staubN })
      + (verknuepftN > 0 ? ` · ${t("wallet.metaDustLinked", { n: verknuepftN })}` : ""),
    );
  }
  if (wallet) {
    teile.push(t("wallet.metaScript", {
      label: scriptTypLabel(wallet.script_type, wallet.script_type_label),
    }));
  }
  const alter = walletAlter(wallet);
  if (alter) teile.push(alter);
  if (utxoDatei && wallet && wallet.has_cache && Number(wallet.utxo_count) > 0) {
    const frisch = cacheFrische(wallet);
    if (frisch.lang && frisch.stufe !== "leer") teile.push(frisch.lang);
  } else if (cacheDa && wallet && wallet.cache_mtime && !utxoDatei) {
    teile.push(t("wallet.metaHistoryAge", {
      alter: cacheAlterText(wallet.cache_mtime),
    }));
  }
  setzeText($("#wallet-meta"), teile.join(" · "));
  const metaEl = $("#wallet-meta");
  if (metaEl) {
    if (utxoDatei && wallet && wallet.has_cache && Number(wallet.utxo_count) > 0) {
      const frisch = cacheFrische(wallet);
      metaEl.title = frisch.title || "";
      metaEl.dataset.fresh = frisch.stufe || "";
    } else {
      metaEl.title = "";
      delete metaEl.dataset.fresh;
    }
  }
}

/** Abschnitt „Bereits ausgegeben“. Ohne bekannten Verlauf bleibt er leer. */
function setzeWalletAusgegeben(daten, seite = null) {
  const ausgegeben = $("#wallet-ausgegeben");
  if (!ausgegeben) return;
  ausgegeben.replaceChildren();
  if (!daten || !daten.hat_verlauf) return;
  const verlaufWalletId = daten.wallet_id || Zustand.walletId;
  ausgegeben.append(zeichneAusgegeben(daten, seite ? {
    quelle: () => walletSeitenQuelle(verlaufWalletId, "verlauf"),
  } : null));
}

function zeichneUtxos(daten, wallet, seite = null) {
  walletWarteAus();
  verlaufErgaenzen(daten);
  // Bestand aus verlauf=0. Die Gruppe „Bereits ausgegeben“ kommt aus
  // der Verlaufsdatei. Jeder solche Paint fragt nach, nicht nur der
  // erste in zeigeWallet — sonst bleibt sie leer, wenn der Mempool
  // oder das Scan-Ende dazwischen neu zeichnet.
  if (daten && daten.verlauf_ausstehend === true) {
    holeVerlaufStand(daten.wallet_id || Zustand.walletId, Zustand.walletLadeGen);
  }
  // Für Kopf-Filter: Ausgegeben-Block lazy nachzeichnen.
  Zustand._walletUtxoDaten = daten || null;
  Zustand._walletUtxoSeite = seite;
  const hatVerlauf = Boolean(daten.hat_verlauf);
  const hatUtxos = Boolean(daten.has_cache && daten.total_count);

  // Verlaufsdatei noch nicht gelesen und noch keine UTXO-Zeile: nicht
  // „nie gescannt“ oder „keine UTXOs“ behaupten. Die UTXOs selbst, sobald
  // die UTXO-Datei sie hergibt, zeichnet der Zweig darunter sofort.
  if (daten.verlauf_ausstehend === true && !hatUtxos) {
    const sanktion = $("#sanktions-karte");
    if (sanktion) sanktion.hidden = true;
    $("#adress-liste").hidden = true;
    $("#wallet-leer").hidden = true;
    if (daten.has_cache) setzeWalletTitel(wallet, daten.total_sats || 0);
    else setzeWalletTitel(wallet);
    setzeText($("#wallet-meta"), t("common.loadingFromCache"));
    const metaWarten = $("#wallet-meta");
    if (metaWarten) {
      metaWarten.title = "";
      delete metaWarten.dataset.fresh;
    }
    aktualisiereKopfFilterFuerAnsicht();
    return;
  }

  if (!daten.has_cache && !hatVerlauf) {
    zeigeLeer(
      t("wallet.emptyNoCache"),
      t("wallet.emptyNoCacheHint"),
    );
    setzeText($("#wallet-meta"), t("wallet.metaNeverScanned"));
    const metaLeer = $("#wallet-meta");
    if (metaLeer) {
      metaLeer.title = "";
      delete metaLeer.dataset.fresh;
    }
    setzeWalletTitel(wallet);
    aktualisiereKopfFilterFuerAnsicht();
    return;
  }
  if (daten.has_cache && !hatUtxos && !hatVerlauf) {
    zeigeLeer(
      t("wallet.emptyNoUtxo"),
      t("wallet.emptyNoUtxoHint"),
    );
    setzeText($("#wallet-meta"), t("wallet.metaZeroCache"));
    const metaNull = $("#wallet-meta");
    if (metaNull) {
      metaNull.title = "";
      delete metaNull.dataset.fresh;
    }
    setzeWalletTitel(wallet, 0);
    aktualisiereKopfFilterFuerAnsicht();
    return;
  }

  setzeWalletBestandtext(daten, wallet, seite);

  zeichneSanktionsBefund(daten.sanctions);

  const gruppen = seite ? seite.items : (daten.addresses || []);
  // UTXOs, nicht Adressen: eine Adresse kann mehrere UTXOs tragen. Die
  // Sortierung steht sichtbar im Sortier-Feld daneben (mit Tooltip).
  setzeText(
    $("#adress-zusatz"),
    hatUtxos
      ? t("wallet.utxoCount", { count: formatZahl(Number(daten.total_count) || 0) })
      : t("wallet.addressCountNoBalance"),
  );
  aktualisiereFifoSpend(hatUtxos ? (daten.wallet_id || (wallet && wallet.id) || Zustand.walletId) : null);

  const koerper = $("#adress-koerper");
  koerper.replaceChildren();
  if (hatUtxos) {
    for (const gruppe of gruppen) {
      koerper.append(zeichneAdressGruppe(gruppe));
    }
    if (seite) koerper.append(walletPager(seite));
  } else {
    koerper.append(hinweisZeile(
      daten.has_cache
        ? t("wallet.noSpendsHint")
        : t("wallet.noScanSpentBelow"),
    ));
  }

  setzeWalletAusgegeben(daten, seite);

  $("#wallet-leer").hidden = true;
  $("#adress-liste").hidden = false;
  aktualisiereKopfFilterFuerAnsicht();
  wendeKopfFilterAn();
  if (typeof aktualisiereFifoAuswahlListe === "function") aktualisiereFifoAuswahlListe();
  if (typeof aktualisiereWalletLotDonut === "function") aktualisiereWalletLotDonut();
}

/* --- wallet-fifo-spend --- */
// ---------------------------------------------------------------------------
// FIFO-Spend (Schritt 1: nur Anzeige, PSBT folgt)
//
// Keine Losbuchhaltung: Die grünen sats kommen aus derselben Steuerjahr-
// Auswertung wie Scorecards und Lot-Ringe (core/tax.py, laufendes Jahr =
// Stand heute), gefiltert auf dieses Wallet. Erst lots=0 (Punkte), dann
// derselbe NDJSON-Strom /api/tax/lots wie das Steuerjahr — die Zeile und
// der Wallet-Lot-Donut ziehen während eines Herkunfts-Laufs nach. Läuft
// das Steuerjahr schon für dasselbe Jahr, teilen sich beide den Strom.
// Je UTXO zählt der aktuelle Trace; ohne ausgewerteten Baum nicht grün.
// ---------------------------------------------------------------------------

/** Lesart aus den Einstellungen: ``aelteste`` = offensiv, sonst defensiv. */
function fifoSpendModus() {
  const steuer = typeof steuerEinstellungen === "function" ? steuerEinstellungen() : {};
  return steuer && steuer.anschaffung === "aelteste" ? "offensiv" : "defensiv";
}

/** ``txid:vout`` in Kleinschrift — Trace, Steuer und Wallet-Liste schreiben es gleich. */
function fifoUtxoKey(obj) {
  if (!obj) return "";
  const roh = obj.key || (obj.txid !== undefined ? `${obj.txid}:${Number(obj.vout) || 0}` : "");
  return String(roh || "").trim().toLowerCase();
}

/**
 * Grüne sats eines Wallets aus den Zeitstrahl-Punkten der Steuerauswertung.
 *
 * defensiv: ganze UTXOs ohne grauen und ohne orangen Lot-Anteil.
 * offensiv: die grünen Lot-Anteile (je UTXO höchstens sein Betrag), auch aus
 *   grün/gelb gemischten UTXOs — deren Gelb geht ins Wechselgeld.
 * UTXOs mit grauem Anteil zählen in keinem Modus (nie Input).
 * Punkte ohne Lot-Anteile (kein Baum) und Neuvermögen zählen nicht.
 * *pending*: Schlüssel der UTXOs, die gerade im Mempool ausgegeben werden.
 * Ihr grüner Anteil fällt heraus und steht in ``abzug``.
 */
function fifoGrueneSats(events, walletId, pending) {
  const aus = {
    defensiv: 0, offensiv: 0, anzahl: 0, ohneHerkunft: 0,
    abzug: { defensiv: 0, offensiv: 0, anzahl: 0 },
  };
  const id = String(walletId || "");
  if (!id) return aus;
  const unterwegs = new Set();
  for (const k of pending || []) {
    const key = String(k || "").trim().toLowerCase();
    if (key) unterwegs.add(key);
  }
  for (const e of events || []) {
    if (!e || String(e.wallet_id || "") !== id) continue;
    aus.anzahl += 1;
    const imMempool = unterwegs.size > 0 && unterwegs.has(fifoUtxoKey(e));
    if (imMempool) aus.abzug.anzahl += 1;
    if (e.sats_gruen === null || e.sats_gruen === undefined) {
      if (!imMempool) aus.ohneHerkunft += 1;
      continue;
    }
    if (e.neuvermoegen) continue;
    const wert = Math.max(0, Math.floor(Number(e.value_sats) || 0));
    const gruen = Math.min(wert, Math.max(0, Math.floor(Number(e.sats_gruen) || 0)));
    // Ein UTXO mit grauem Anteil ist nie Input (beide Modi) — auch sein
    // grüner Teil zählt nicht. Offensiv zählt der grüne Teil grün/gelb
    // gemischter UTXOs (Gelb kommt im Wechselgeld zurück, core/coin_auswahl.py).
    if (Number(e.sats_grau) > 0) continue;
    const ganz = gruen > 0 && !(Number(e.sats_orange) > 0);
    const ziel = imMempool ? aus.abzug : aus;
    ziel.offensiv += gruen;
    if (ganz) ziel.defensiv += wert;
  }
  return aus;
}

/**
 * Mempool-Ausgaben dieses Wallets aus der Wallet-Antwort.
 *
 * ``pending_spending_keys`` gilt für den ganzen Bestand. Fehlt das Feld
 * (älterer Server), bleiben nur die markierten Zeilen der Seite; reichen die
 * nicht an ``pending_spending_count``, ist der Stand unvollständig.
 */
function fifoPendingInfo(daten) {
  const keys = new Set();
  if (!daten) return { keys, vollstaendig: true };
  if (Array.isArray(daten.pending_spending_keys)) {
    for (const k of daten.pending_spending_keys) {
      const key = String(k || "").trim().toLowerCase();
      if (key) keys.add(key);
    }
  } else {
    const zeilen = [...(daten.utxos || [])];
    for (const g of daten.addresses || []) zeilen.push(...((g && g.utxos) || []));
    for (const u of zeilen) {
      if (u && u.spending_pending) {
        const key = fifoUtxoKey(u);
        if (key) keys.add(key);
      }
    }
  }
  const erwartet = Number(daten.pending_spending_count || 0);
  return { keys, vollstaendig: keys.size >= erwartet };
}

/** Jahr/Frist/Stichtag wie ``ladeSteuerjahr`` — daran hängt der Server-Cache. */
function fifoSpendJahrAbfrage() {
  const steuer = typeof steuerEinstellungen === "function" ? steuerEinstellungen() : {};
  const jahr = String(new Date().getFullYear());
  const frist = steuer.haltefrist_jahre ?? 1;
  return (
    `?jahr=${encodeURIComponent(jahr)}&frist=${encodeURIComponent(frist)}` +
    `&stichtag=${encodeURIComponent(steuer.stichtag || "")}`
  );
}

/** Dieselbe Abfrage wie die Steuerjahr-Ansicht, lots=0: Bäume kommen im Strom. */
function fifoSpendAbfrage() {
  const p = new URLSearchParams();
  p.set("seite", "1");
  p.set("teil", "alle");
  p.set("limit", "0");
  p.set("limit_abgaenge", "0");
  p.set("lang", typeof uiSprache === "function" ? uiSprache() : "de");
  p.set("lots", "0");
  return `${fifoSpendJahrAbfrage()}&${p}`;
}

/** Bestandsschlüssel: neuer Scan ändert Zahl/Saldo, ein Herkunfts-Lauf nicht. */
function fifoSpendBestandKey() {
  const d = Zustand._walletUtxoDaten;
  if (!d) return "";
  return `${Number(d.total_count) || 0}|${Number(d.total_sats) || 0}`;
}

/**
 * Steuerjahr-Stand desselben Jahres. Events sind dieselben Objekte — der
 * Lots-Strom der Scorecards färbt sie in-place, die FIFO-Zeile zeichnet mit.
 */
function fifoSpendAusSteuer() {
  const daten = Zustand.steuer;
  if (!daten || !daten.zeitstrahl || !Array.isArray(daten.zeitstrahl.events)) {
    return null;
  }
  if (String(daten._abfrage || "") !== fifoSpendJahrAbfrage()) return null;
  return daten;
}

function fifoSpendSteuerStromPasst() {
  const daten = fifoSpendAusSteuer();
  return Boolean(daten && !daten.lots_fertig);
}

/** Alte Lot-Anteile behalten, solange lots=0 sie noch nicht mitliefert. */
function fifoSpendEventsAus(alle, walletId, vorher) {
  const id = String(walletId || "");
  const neu = (alle || []).filter((e) => e && String(e.wallet_id || "") === id);
  if (!vorher || !vorher.length) return neu;
  const alt = new Map();
  for (const e of vorher) {
    const k = fifoUtxoKey(e);
    if (k) alt.set(k, e);
  }
  for (const e of neu) {
    if (e.sats_gruen !== null && e.sats_gruen !== undefined) continue;
    const altE = alt.get(fifoUtxoKey(e));
    if (!altE || altE.sats_gruen === null || altE.sats_gruen === undefined) continue;
    e.sats_gruen = altE.sats_gruen;
    e.sats_orange = altE.sats_orange;
    e.sats_grau = altE.sats_grau;
    if ("erfuellt" in altE) e.erfuellt = altE.erfuellt;
    if ("sats_ohne_datum" in altE) e.sats_ohne_datum = altE.sats_ohne_datum;
    if ("neuvermoegen" in altE) e.neuvermoegen = altE.neuvermoegen;
  }
  return neu;
}

function fifoSpendLotUiPlanen() {
  if (Zustand.fifoSpendLotUiTimer) return;
  Zustand.fifoSpendLotUiTimer = setTimeout(() => {
    Zustand.fifoSpendLotUiTimer = null;
    if (Zustand.fifoSpend) zeichneFifoSpend(Zustand.fifoSpend);
  }, 80);
}

function fifoSpendLotUiSofort() {
  if (Zustand.fifoSpendLotUiTimer) {
    clearTimeout(Zustand.fifoSpendLotUiTimer);
    Zustand.fifoSpendLotUiTimer = null;
  }
  if (Zustand.fifoSpend) zeichneFifoSpend(Zustand.fifoSpend);
}

/** Eine NDJSON-Lot-Zeile in die FIFO-Events (Scorecard und eigener Strom). */
function fifoSpendLotUebernehmen(zeile) {
  const stand = Zustand.fifoSpend;
  if (!stand || !stand.events || !zeile || !zeile.key) return false;
  const key = fifoUtxoKey(zeile);
  const event = stand.events.find((e) => e && fifoUtxoKey(e) === key);
  if (!event) return false;
  event.erfuellt = Boolean(zeile.erfuellt);
  event.sats_gruen = zeile.sats_gruen;
  event.sats_orange = zeile.sats_orange;
  event.sats_grau = zeile.sats_grau;
  event.sats_ohne_datum = zeile.sats_ohne_datum;
  if ("neuvermoegen" in zeile) event.neuvermoegen = Boolean(zeile.neuvermoegen);
  return true;
}

function fifoSpendLotsAbbrechen() {
  if (Zustand.fifoSpendLotsAbbruch) {
    try { Zustand.fifoSpendLotsAbbruch.abort(); } catch (_) { /* schon weg */ }
    Zustand.fifoSpendLotsAbbruch = null;
  }
}

function fifoSpendTraceLaeuft() {
  if (Zustand.herkunftAlleLaeuft) return true;
  if (Zustand.traceJobs && Zustand.traceJobs.size > 0) return true;
  if (typeof herkunftTiefLaeuftFuer === "function"
      && herkunftTiefLaeuftFuer(Zustand.walletId)) {
    return true;
  }
  return false;
}

/** Nach einem fertigen Lots-Lauf: neu ziehen, sobald der Trace weitere Bäume legt. */
function fifoSpendLotsNachziehenWennTrace() {
  const stand = Zustand.fifoSpend;
  if (!stand || stand.zustand !== "fertig") return;
  if (stand.lots_fertig !== true) return;
  if (!fifoSpendTraceLaeuft()) return;
  if (fifoSpendSteuerStromPasst()) return;
  stand.lots_fertig = false;
  starteFifoSpendLots(stand);
}

function fifoSpendLotsNimm(stand, obj) {
  if (!obj || Zustand.fifoSpend !== stand) return;
  if (obj.done) {
    if (!obj.error) {
      stand.lots_fertig = true;
      stand.zustand = "fertig";
      fifoSpendLotUiSofort();
    }
    return;
  }
  if (obj.key && fifoSpendLotUebernehmen(obj)) fifoSpendLotUiPlanen();
}

async function fifoSpendLotsLesen(antwort, stand) {
  if (!antwort || !antwort.body) return;
  const leser = antwort.body.getReader();
  const decoder = new TextDecoder();
  let puffer = "";
  const nimm = (zeile) => {
    try { fifoSpendLotsNimm(stand, JSON.parse(zeile)); } catch (_) { /* halbe Zeile */ }
  };
  while (true) {
    const gelesen = await leser.read();
    if (gelesen.done) break;
    puffer += decoder.decode(gelesen.value, { stream: true });
    const zeilen = puffer.split("\n");
    puffer = zeilen.pop();
    for (const zeile of zeilen) {
      if (zeile.trim()) nimm(zeile);
    }
  }
  if (puffer.trim()) nimm(puffer);
}

/** Eigener Lots-Strom, wenn das Steuerjahr nicht schon dasselbe Jahr zieht. */
function starteFifoSpendLots(stand) {
  if (!stand || Zustand.fifoSpend !== stand) return;
  if (fifoSpendSteuerStromPasst()) return;
  fifoSpendLotsAbbrechen();
  const ctrl = new AbortController();
  Zustand.fifoSpendLotsAbbruch = ctrl;
  const abfrage = fifoSpendJahrAbfrage();
  const kopf = {
    ...(typeof tokenKopf === "function" ? tokenKopf() : {}),
    ...(typeof sprachKopf === "function" ? sprachKopf() : {}),
    Accept: "application/x-ndjson",
  };
  fetch(`/api/tax/lots${abfrage}`, {
    credentials: "same-origin",
    referrerPolicy: "same-origin",
    headers: kopf,
    signal: ctrl.signal,
  }).then((antwort) => {
    if (Zustand.fifoSpend !== stand || !antwort || !antwort.ok) return null;
    return fifoSpendLotsLesen(antwort, stand);
  }).catch(() => {
    /* Abbruch / Netz — der nächste Trace-Tick oder das Öffnen holt nach */
  }).finally(() => {
    if (Zustand.fifoSpendLotsAbbruch === ctrl) Zustand.fifoSpendLotsAbbruch = null;
  });
}

/** Eine laufende lots=0-Auswertung teilen sich alle Wallets. */
function holeFifoSpendAuswertung(abfrage) {
  const lauf = Zustand.fifoSpendLauf;
  if (lauf && lauf.abfrage === abfrage) return lauf.promise;
  const promise = api(`/tax${abfrage}`).finally(() => {
    if (Zustand.fifoSpendLauf && Zustand.fifoSpendLauf.promise === promise) {
      Zustand.fifoSpendLauf = null;
    }
  });
  Zustand.fifoSpendLauf = { abfrage, promise };
  return promise;
}

function fifoSpendAusAntwortUebernehmen(stand, antwort) {
  const alle = (antwort && antwort.zeitstrahl && antwort.zeitstrahl.events) || [];
  stand.events = fifoSpendEventsAus(alle, stand.walletId, stand.events);
  stand.lots_fertig = Boolean(antwort && antwort.lots_fertig);
  stand.zustand = "fertig";
}

/**
 * Leiste neu zeichnen und bei Bedarf nachladen.
 *
 * *walletId* null: Leiste weg (kein Bestand). Ohne Argument: das offene
 * Wallet (Einstellung geändert, Sprache gewechselt). Der Mempool-Abzug
 * rechnet bei jedem Zeichnen neu aus der gerade gezeigten Wallet-Antwort.
 * Herkunfts-Zwischenstände ändern den Bestandsschlüssel nicht — der Lots-
 * Strom läuft weiter und ``fifoSpendLotsNachziehenWennTrace`` holt nach.
 */
function aktualisiereFifoSpend(walletId) {
  const leiste = $("#fifo-spend");
  if (!leiste) return;
  if (walletId === undefined) {
    // Außerhalb der Wallet-Ansicht nichts holen: zeigeWallet zeichnet beim
    // Zurückkommen ohnehin neu, mit der dann gültigen Lesart.
    if (Zustand.ansicht !== "wallet" || leiste.hidden) return;
  }
  const id = walletId === undefined ? Zustand.walletId : walletId;
  const stand = Zustand.fifoSpend || null;
  if (!id) {
    leiste.hidden = true;
    fifoZielZeigen(false);
    fifoSpendLotsAbbrechen();
    return;
  }
  leiste.hidden = false;
  const modus = fifoSpendModus();
  const abfrage = fifoSpendAbfrage();
  const schluessel = `${id}|${abfrage}|${modus}|${fifoSpendBestandKey()}`;
  // Anderes Wallet: Betrag sofort leeren — er gehört zum vorigen Wallet.
  if (!stand || stand.walletId !== id) {
    const feld = $("#fifo-spend-betrag");
    if (feld) feld.value = "";
    const fiat = $("#fifo-spend-fiat");
    if (fiat) fiat.value = "";
  }
  if (stand && stand.schluessel === schluessel && stand.zustand !== "start") {
    zeichneFifoSpend(stand);
    return;
  }
  const neu = {
    schluessel, walletId: id, modus, zustand: "laedt",
    events: stand && stand.walletId === id ? stand.events : null,
    werte: null, fehler: "", lots_fertig: false,
  };
  Zustand.fifoSpend = neu;
  // Während des Starts wartet die Auswertung auf den Wallet-Kontext und
  // hielte eine Verbindung. holeWalletMempoolNachStart zeichnet danach neu.
  if (typeof walletMempoolErlaubt === "function" && !walletMempoolErlaubt()) {
    neu.zustand = "start";
    zeichneFifoSpend(neu);
    return;
  }
  zeichneFifoSpend(neu);
  const steuer = fifoSpendAusSteuer();
  if (steuer) {
    fifoSpendAusAntwortUebernehmen(neu, steuer);
    zeichneFifoSpend(neu);
    if (!neu.lots_fertig) starteFifoSpendLots(neu);
    return;
  }
  holeFifoSpendAuswertung(abfrage)
    .then((antwort) => {
      if (Zustand.fifoSpend !== neu) return;
      fifoSpendAusAntwortUebernehmen(neu, antwort);
      zeichneFifoSpend(neu);
      if (!neu.lots_fertig) starteFifoSpendLots(neu);
    })
    .catch((fehler) => {
      if (Zustand.fifoSpend !== neu) return;
      neu.events = null;
      neu.zustand = "fehler";
      neu.fehler = (fehler && fehler.message) || String(fehler || "");
      zeichneFifoSpend(neu);
    });
}

/** Schmales geschütztes Leerzeichen (U+202F) als Gruppentrenner der Satcomma-Schreibweise. */
const FIFO_SATCOMMA_LUECKE = "\u202F";
/** Spotkurs älter als ein Tag gilt in der FIFO-Spend-Zeile als veraltet. */
const FIFO_KURS_MAX_ALTER_MS = 24 * 60 * 60 * 1000;

/**
 * Satcomma nur für die FIFO-Spend-Zeile: BTC mit allen 8 Nachkommastellen,
 * Nachkommastellen 2-3-3 gruppiert, ganze BTC in 3er-Gruppen, Trenner U+202F.
 * Dezimalzeichen nach UI-Sprache (de ``,``, en ``.``). Exakt, ohne Rundung.
 * Die übrige App behält ``formatSatsBasis``.
 */
function formatSatcomma(sats, sprache) {
  const lang = String(
    sprache || (typeof uiSprache === "function" ? uiSprache() : "de") || "de",
  ).toLowerCase();
  const dezimal = lang.startsWith("en") ? "." : ",";
  const n = Math.max(0, Math.round(Number(sats) || 0));
  const ganz = String(Math.floor(n / 1e8)).replace(/\B(?=(\d{3})+(?!\d))/g, FIFO_SATCOMMA_LUECKE);
  const rest = String(n % 1e8).padStart(8, "0");
  const nachkomma = [rest.slice(0, 2), rest.slice(2, 5), rest.slice(5, 8)].join(FIFO_SATCOMMA_LUECKE);
  return `${ganz}${dezimal}${nachkomma} BTC`;
}

/** Satcomma, dazu der Spot-Fiatwert, falls ein Kurs da ist. */
function fifoBetragMitFiat(sats) {
  const fiat = typeof formatEurAusSats === "function" ? formatEurAusSats(Number(sats) || 0) : null;
  return fiat ? `${fifoBetragText(sats)} ≈ ${fiat}` : fifoBetragText(sats);
}

/** true, wenn *feld* gerade den Tastaturfokus hat. */
function fifoFeldFokus(feld) {
  return typeof document !== "undefined" && !!feld && document.activeElement === feld;
}

/**
 * Spotkurs für die FIFO-Spend-Zeile: ``ok``, ``kein`` oder ``veraltet``
 * (Tagesdatum vor heute, Zeitstempel älter als ein Tag, oder Historie-Warnung).
 */
function fifoKursStand() {
  const kurs = Zustand.kurs;
  if (!kurs || !(Number(kurs.amount) > 0)) return { zustand: "kein", kurs: null };
  const heute = new Date().toISOString().slice(0, 10);
  let veraltet = false;
  if (kurs.day && String(kurs.day) < heute) veraltet = true;
  const ts = Number(kurs.time);
  if (!veraltet && Number.isFinite(ts) && ts > 0) {
    const ms = ts > 1e12 ? ts : ts * 1000;
    if (Date.now() - ms > FIFO_KURS_MAX_ALTER_MS) veraltet = true;
  }
  if (!veraltet && kurs.warning && !(kurs.day && String(kurs.day) >= heute)) {
    veraltet = true;
  }
  return { zustand: veraltet ? "veraltet" : "ok", kurs };
}

/** Fiat-Zahl zum Spotkurs, sonst null. */
function fifoSatsZuFiatZahl(sats) {
  const stand = fifoKursStand();
  if (stand.zustand === "kein") return null;
  return (Math.max(0, Number(sats) || 0) / 1e8) * Number(stand.kurs.amount);
}

/** Ganze sats aus einer Fiat-Zahl zum Spotkurs, sonst null. */
function fifoFiatZuSats(zahl) {
  const stand = fifoKursStand();
  if (stand.zustand === "kein") return null;
  const kurs = Number(stand.kurs.amount);
  if (!(kurs > 0) || !Number.isFinite(zahl) || zahl < 0) return null;
  const sats = Math.round((Number(zahl) * 1e8) / kurs);
  if (!Number.isFinite(sats) || sats < 0 || sats > FIFO_MAX_SATS) return null;
  return sats;
}

/**
 * Fiat-Eingabe: Leerzeichen zählen nicht, genau ein Komma oder Punkt als
 * Dezimalzeichen, höchstens 2 Nachkommastellen, optional €/EUR/$/USD.
 */
function fifoFiatZuZahl(roh) {
  let text = String(roh ?? "").replace(/[\s\u00A0\u2007\u2009\u202F]+/g, "");
  if (!text) return { leer: true };
  text = text.replace(/(€|eur|\$|usd)$/i, "");
  if (!text) return { leer: true };
  if (!/[0-9]/.test(text) || !/^[0-9]*[.,]?[0-9]*$/.test(text)) return { fehler: "format" };
  const teile = text.split(/[.,]/);
  const nachkomma = teile.length > 1 ? teile[1] : "";
  if (nachkomma.length > 2) return { fehler: "format" };
  const zahl = Number(`${teile[0] || "0"}.${nachkomma}`);
  if (!Number.isFinite(zahl) || zahl < 0) return { fehler: "format" };
  return { zahl };
}

/** Fiat-Zahl fürs Eingabefeld (immer 2 Nachkommastellen, Locale-Trenner). */
function fifoFiatFeldText(zahl) {
  if (!Number.isFinite(zahl)) return "";
  const locale = typeof formatLocale === "function" ? formatLocale() : "de-DE";
  return zahl.toLocaleString(locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/** Betrag in der FIFO-Spend-Zeile (Anzeige und Tooltip). */
function fifoBetragText(sats) {
  return formatSatcomma(sats);
}

/** Zieladresse ist ein hinterlegtes eigenes Wallet (grünes Status-Label). */
function fifoZielEigenesWallet() {
  return (Zustand.fifoZielErgebnis || {}).status === "meine";
}

/**
 * Bestätigter Gesamtsaldo dieses Wallets in sats, ohne Mempool-Ausgaben.
 * Quelle: Zeitstrahl-Punkte (alle Farben), Fallback ``total_sats``.
 */
function fifoSpendGesamtSaldo(stand) {
  const pending = fifoPendingInfo(Zustand._walletUtxoDaten).keys;
  let summe = 0;
  let n = 0;
  for (const e of (stand && stand.events) || []) {
    const key = fifoUtxoKey(e);
    if (pending.has(key)) continue;
    const wert = Math.max(0, Math.floor(Number(e.value_sats) || 0));
    if (!wert) continue;
    summe += wert;
    n += 1;
  }
  if (n > 0) return summe;
  const daten = Zustand._walletUtxoDaten;
  const total = Number(daten && daten.total_sats);
  return Number.isFinite(total) && total > 0 ? total : 0;
}

/** Grünes Maximum ohne Gebühr (Summe der grünen Beiträge), exakt in sats; null = keiner. */
function fifoSpendBrutto(stand) {
  if (!stand || stand.zustand !== "fertig" || !stand.werte || stand.unvollstaendig) return null;
  if (fifoZielEigenesWallet()) return fifoSpendGesamtSaldo(stand);
  return Number(stand.werte[stand.modus]) || 0;
}

/**
 * Höchstbetrag fürs Eingabefeld, exakt in sats; null = gerade keiner.
 *
 * Netto: grünes Maximum minus Gebühr bei der aktuellen Rate (Gebührenfeld,
 * sonst Schätzung) — vom Server (``POST /api/psbt/max``), derselben Rechnung
 * wie die PSBT. Der angezeigte Wert lässt sich also genau so senden, +1 nicht.
 * Solange der Server noch rechnet oder nicht erreichbar ist: das Brutto-
 * Maximum (der Tooltip sagt es).
 */
function fifoSpendMax(stand) {
  const brutto = fifoSpendBrutto(stand);
  if (brutto === null) return null;
  const netto = fifoNettoAktuell(stand);
  return netto ? Math.min(brutto, Number(netto.max_netto_sats) || 0) : brutto;
}

/** Eingaben, von denen das Netto-Maximum abhängt. */
function fifoNettoSchluessel(stand) {
  const ziel = Zustand.fifoZielErgebnis || {};
  const adresse = ["meine", "fremd", "keine_wallets", "sanktioniert"].includes(ziel.status) ? (ziel.address || "") : "";
  const pending = [...fifoPendingInfo(Zustand._walletUtxoDaten).keys].sort().join(",");
  // Brutto mit: Lot-Patches ändern den Schlüssel nicht, die Gebühr muss nach.
  return [stand && stand.schluessel, fifoSpendBrutto(stand), Zustand.fifoZielFeeMilli || "", adresse, pending].join("|");
}

/** Fertiges Netto-Maximum zum aktuellen Stand, sonst null. */
function fifoNettoAktuell(stand) {
  const netto = Zustand.fifoNetto;
  if (!stand || !netto || netto.zustand !== "fertig" || netto.schluessel !== fifoNettoSchluessel(stand)) {
    return null;
  }
  return netto;
}

/** Wartezeit, bevor eine geänderte Gebühr/Adresse das Netto-Maximum neu holt. */
const FIFO_NETTO_ENTPRELLEN_MS = 250;

/** Netto-Maximum beim Server holen, wenn sich Stand, Gebühr oder Ziel geändert haben. */
function planeFifoNetto() {
  const stand = Zustand.fifoSpend;
  if (fifoSpendBrutto(stand) === null) return;
  const schluessel = fifoNettoSchluessel(stand);
  const alt = Zustand.fifoNetto;
  if (alt && alt.schluessel === schluessel) return;
  const lauf = { schluessel, zustand: "laedt" };
  Zustand.fifoNetto = lauf;
  clearTimeout(Zustand.fifoNettoTimer);
  Zustand.fifoNettoTimer = setTimeout(() => {
    const ziel = Zustand.fifoZielErgebnis || {};
    const koerper = { wallet_id: String(stand.walletId || "") };
    if (Zustand.fifoZielFeeMilli > 0) koerper.fee = fifoMilliText(Zustand.fifoZielFeeMilli);
    if (["meine", "fremd", "keine_wallets", "sanktioniert"].includes(ziel.status) && ziel.address) {
      koerper.adresse = ziel.address;
    }
    Promise.resolve()
      .then(() => api("/psbt/max", { methode: "POST", daten: koerper }))
      .then((v) => {
        if (Zustand.fifoNetto !== lauf) return;
        if (v && v.status === "max" && Number.isFinite(Number(v.max_netto_sats))) {
          lauf.max_netto_sats = Number(v.max_netto_sats);
          lauf.max_netto_fee_sats = Number(v.max_netto_fee_sats) || 0;
          lauf.max_netto_inputs = Number(v.max_netto_inputs) || 0;
          lauf.sat_vb = v.sat_vb;
          lauf.zustand = "fertig";
        } else {
          lauf.zustand = "fehler";
        }
      })
      .catch((fehler) => {
        if (Zustand.fifoNetto !== lauf) return;
        lauf.zustand = "fehler";
        lauf.fehler = (fehler && fehler.message) || String(fehler || "");
      })
      .then(() => {
        if (Zustand.fifoNetto === lauf && Zustand.fifoSpend === stand) zeichneFifoSpend(stand);
      });
  }, FIFO_NETTO_ENTPRELLEN_MS);
}

/** Text, Tooltip und Eingabegrenze aus dem gemerkten Stand. */
function zeichneFifoSpend(stand) {
  const text = $("#fifo-spend-text");
  const feld = $("#fifo-spend-betrag");
  if (!text || !stand) return;
  stand.unvollstaendig = false;
  if (stand.zustand === "fertig") {
    const mempool = fifoPendingInfo(Zustand._walletUtxoDaten);
    stand.unvollstaendig = !mempool.vollstaendig;
    stand.werte = fifoGrueneSats(stand.events, stand.walletId, mempool.keys);
  }
  const max = fifoSpendMax(stand);
  let zahl = "—";
  if (max !== null) zahl = fifoBetragText(max);
  else if (stand.zustand === "laedt" || stand.zustand === "start") zahl = "…";
  const eigen = fifoZielEigenesWallet();
  const schluessel = eigen
    ? "wallet.fifoSpendOwn"
    : (stand.modus === "offensiv" ? "wallet.fifoSpendOffensive" : "wallet.fifoSpendDefensive");
  setzeText(text, t(schluessel, { n: zahl }));
  text.dataset.modus = stand.modus;
  text.dataset.eigen = eigen ? "1" : "";
  text.dataset.zustand = max !== null ? "fertig" : (stand.unvollstaendig ? "fehler" : stand.zustand);
  let titel;
  if (max !== null) {
    const teile = [
      t(eigen
        ? "wallet.fifoSpendTitleOwn"
        : (stand.modus === "offensiv"
          ? "wallet.fifoSpendTitleOffensive"
          : "wallet.fifoSpendTitleDefensive"), { betrag: fifoBetragMitFiat(max) }),
      t("wallet.fifoSpendTitleExact", { sats: formatZahl(max) }),
      t("wallet.fifoSpendTitleBasis"),
    ];
    const netto = fifoNettoAktuell(stand);
    if (netto) {
      teile.push(t(eigen ? "wallet.fifoSpendTitleNetOwn" : "wallet.fifoSpendTitleNet", {
        fee: formatZahl(netto.max_netto_fee_sats || 0),
        rate: formatZahl(netto.sat_vb || 0),
        inputs: netto.max_netto_inputs || 0,
        brutto: formatZahl(fifoSpendBrutto(stand) || 0),
      }));
    } else {
      teile.push(t("wallet.fifoSpendTitleGross"));
    }
    const abzug = stand.werte.abzug;
    if (abzug && abzug.anzahl > 0) {
      teile.push(t("wallet.fifoSpendTitleMempool", {
        count: abzug.anzahl,
        betrag: fifoBetragText(abzug[stand.modus]),
      }));
    }
    if (stand.werte.ohneHerkunft > 0) {
      teile.push(t("wallet.fifoSpendTitleUnchecked", { count: stand.werte.ohneHerkunft }));
    }
    titel = teile.join("\n");
  } else if (stand.unvollstaendig) {
    titel = t("wallet.fifoSpendMempoolIncompleteTitle");
  } else if (stand.zustand === "start") {
    titel = t("wallet.fifoSpendWaitStartTitle");
  } else if (stand.zustand === "fehler") {
    titel = t("wallet.fifoSpendUnavailableTitle", { msg: stand.fehler || "?" });
  } else {
    titel = t("wallet.fifoSpendLoadingTitle");
  }
  text.title = titel;
  if (feld) {
    feld.disabled = max === null;
    if (max !== null) {
      feld.dataset.max = String(max);
    } else {
      delete feld.dataset.max;
      feld.title = "";
    }
    // Sprache gewechselt / neu gezeichnet: nicht fokussierte Eingabe neu setzen.
    if (!fifoFeldFokus(feld)) fifoBetragNeuSchreiben(feld);
    pruefeFifoSpendBetrag();
  }
  zeichneFifoSpendGruenFiat(max);
  zeichneFifoSpendFiatEinheit(max);
  zeichneFifoSpendMaxKnopf(max);
  const fiatFeld = $("#fifo-spend-fiat");
  if (fiatFeld && !fifoFeldFokus(fiatFeld) && !fifoFeldFokus(feld)) {
    schreibeFifoSpendFiatAusSats();
  }
  planeFifoNetto();
  if (typeof aktualisiereWalletLotDonut === "function") aktualisiereWalletLotDonut();
}

/** Knopf „max“ nur bei Zieladresse eines eigenen Wallets, zwischen Sat- und Fiat-Feld. */
function zeichneFifoSpendMaxKnopf(max) {
  const knopf = $("#fifo-spend-max");
  if (!knopf) return;
  const an = fifoZielEigenesWallet() && max !== null && max > 0;
  knopf.hidden = !an;
  knopf.disabled = !an;
  knopf.title = t("wallet.fifoSpendMaxButtonTitle");
}

/** Gesamtsaldo minus Gebühr ins Sat-Feld — nur bei eigenem Wallet-Ziel. */
function fifoSpendMaxEintragen() {
  if (!fifoZielEigenesWallet()) return;
  const max = fifoSpendMax(Zustand.fifoSpend);
  if (max === null || !(max > 0)) return;
  const feld = $("#fifo-spend-betrag");
  if (!feld || feld.disabled) return;
  const bisher = fifoBetragZuSats(feld.value);
  const einheit = bisher.einheit === "btc" ? "btc" : "sats";
  feld.value = fifoBetragFeldText(max, einheit);
  formatiereFifoSpendBetrag();
}

/** EUR der grünen ausgebbaren sats neben der Summe; ohne/veralteter Kurs als Hinweis. */
function zeichneFifoSpendGruenFiat(max) {
  const el = $("#fifo-spend-gruen-fiat");
  if (!el) return;
  if (max === null) {
    el.hidden = true;
    setzeText(el, "");
    el.title = "";
    el.dataset.zustand = "";
    return;
  }
  el.hidden = false;
  const stand = fifoKursStand();
  if (stand.zustand === "kein") {
    setzeText(el, t("wallet.fifoSpendNoRate"));
    el.dataset.zustand = "kein";
    el.title = t("wallet.fifoSpendNoRateTitle");
    return;
  }
  const fiat = typeof formatEurAusSats === "function" ? formatEurAusSats(max) : "";
  if (stand.zustand === "veraltet") {
    const tag = stand.kurs.day || "";
    setzeText(el, fiat
      ? `≈ ${fiat} · ${t("wallet.fifoSpendStaleRate")}`
      : t("wallet.fifoSpendStaleRate"));
    el.dataset.zustand = "veraltet";
    el.title = t("wallet.fifoSpendStaleRateTitle", { stand: tag || "?" });
    return;
  }
  setzeText(el, fiat ? `≈ ${fiat}` : "");
  el.dataset.zustand = "ok";
  el.title = "";
}

/** Einheit und Sperre des Fiat-Felds: €/$, „kein Kurs“, „veralteter Kurs“. */
function zeichneFifoSpendFiatEinheit(max) {
  const label = $("#fifo-spend-fiat-einheit");
  const feld = $("#fifo-spend-fiat");
  if (!label || !feld) return;
  const stand = fifoKursStand();
  const satSperre = max === null;
  feld.disabled = satSperre || stand.zustand === "kein";
  feld.classList.toggle("veraltet", stand.zustand === "veraltet");
  label.dataset.zustand = stand.zustand;
  if (stand.zustand === "kein") {
    setzeText(label, t("wallet.fifoSpendNoRate"));
    const titel = t("wallet.fifoSpendNoRateTitle");
    label.title = titel;
    feld.title = titel;
    return;
  }
  const w = String((stand.kurs && stand.kurs.currency) || (typeof fiatWaehrung === "function" ? fiatWaehrung() : "EUR")).toUpperCase();
  if (stand.zustand === "veraltet") {
    setzeText(label, t("wallet.fifoSpendStaleRate"));
    const titel = t("wallet.fifoSpendStaleRateTitle", { stand: (stand.kurs && stand.kurs.day) || "?" });
    label.title = titel;
    feld.title = titel;
    return;
  }
  setzeText(label, w === "USD" ? t("wallet.fifoSpendUnitUsd") : t("wallet.fifoSpendUnitEur"));
  label.title = "";
  feld.title = t("wallet.fifoSpendFiatTitle", { waehrung: w });
}

/** Fiat-Feld aus dem Sat-Feld füllen — nur Anzeige, keine Coin-Auswahl. */
function schreibeFifoSpendFiatAusSats() {
  const fiatFeld = $("#fifo-spend-fiat");
  const satFeld = $("#fifo-spend-betrag");
  if (!fiatFeld || fifoFeldFokus(fiatFeld)) return;
  if (fifoKursStand().zustand === "kein") {
    fiatFeld.value = "";
    return;
  }
  const p = fifoBetragZuSats(satFeld && satFeld.value);
  if (p.leer) {
    fiatFeld.value = "";
    return;
  }
  if (p.fehler || p.sats === undefined) return;
  const zahl = fifoSatsZuFiatZahl(p.sats);
  fiatFeld.value = zahl === null ? "" : fifoFiatFeldText(zahl);
}

/** Ganze sats in 3er-Gruppen mit U+202F (``12 345 678``), ohne Einheit. */
function fifoSatsGruppiert(sats) {
  const n = Math.max(0, Math.round(Number(sats) || 0));
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, FIFO_SATCOMMA_LUECKE);
}

/**
 * Feldtext ohne Einheit — die erkannte Einheit steht als Label daneben.
 * ``sats``: ``12 345 678``; ``btc``: Satcomma ``1,01 000 000`` (Dezimalzeichen
 * nach UI-Sprache).
 */
function fifoBetragFeldText(sats, einheit, sprache) {
  if (einheit === "sats") return fifoSatsGruppiert(sats);
  return formatSatcomma(sats, sprache).replace(/ BTC$/, "");
}

/** Höchstens 21 Mio. BTC — hält die sats im sicheren Ganzzahlbereich. */
const FIFO_MAX_SATS = 21000000 * 1e8;

/**
 * Eingabe im Betragsfeld exakt in ganze sats, ohne Gleitkomma-Rundung.
 *
 * Regeln, unabhängig von der UI-Sprache:
 * - Leerzeichen jeder Art (auch U+202F und U+00A0) zählen nicht.
 * - Ohne ``,`` und ohne ``.``: ganze sats (``12 345 678`` = 12 345 678 sats).
 * - Mit ``,`` oder ``.``: BTC. Genau EIN Trenner, er ist das Dezimalzeichen;
 *   zwei oder mehr (``1.000,5``, ``1.000.000``) sind ungültig — es werden
 *   keine Tausenderpunkte geraten. Höchstens 8 Nachkommastellen, mehr ist
 *   ungültig (keine Rundung).
 * - Eine angehängte Einheit „sats“/„sat“ bzw. „BTC“ (eingefügt) legt die
 *   Einheit fest; „sats“ mit Trenner ist ungültig.
 * - Sonst nur Ziffern: kein Vorzeichen, kein Exponent; höchstens 21 Mio. BTC.
 *
 * Ganz- und Nachkommateil werden als Zeichenketten getrennt und als ganze
 * Zahlen zusammengesetzt. Die eigene Ausgabe (``fifoBetragFeldText``) wird
 * in beiden Einheiten und beiden Sprachen wieder gelesen.
 * Rückgabe: ``{ leer: true }`` oder ``{ einheit: "sats"|"btc", sats }`` bzw.
 * ``{ einheit, fehler: "format" }``.
 */
function fifoBetragZuSats(roh) {
  let text = String(roh ?? "").replace(/[\s\u00A0\u2007\u2009\u202F]+/g, "");
  if (!text) return { leer: true };
  let einheit = /[.,]/.test(text) ? "btc" : "sats";
  const angehaengt = text.match(/(sats?|btc)$/i);
  if (angehaengt) {
    einheit = angehaengt[1].toLowerCase() === "btc" ? "btc" : "sats";
    text = text.slice(0, -angehaengt[1].length);
  }
  const fehler = { einheit, fehler: "format" };
  if (!/[0-9]/.test(text)) return fehler;
  if (einheit === "sats") {
    if (!/^[0-9]+$/.test(text)) return fehler;
    const ziffern = text.replace(/^0+/, "") || "0";
    if (ziffern.length > 16 || Number(ziffern) > FIFO_MAX_SATS) return fehler;
    return { einheit, sats: Number(ziffern) };
  }
  if (!/^[0-9]*[.,]?[0-9]*$/.test(text)) return fehler;
  const [ganzRoh, nachkomma = ""] = text.split(/[.,]/);
  if (nachkomma.length > 8) return fehler;
  const ganz = ganzRoh.replace(/^0+/, "") || "0";
  if (ganz.length > 8 || Number(ganz) > 21000000) return fehler;
  const sats = Number(ganz) * 1e8 + Number(nachkomma.padEnd(8, "0"));
  if (sats > FIFO_MAX_SATS) return fehler;
  return { einheit, sats };
}

/**
 * Prüft die Eingabe gegen 0 < sats ≤ max.
 * Status ``leer`` (nicht rot), ``ok``, ``format`` oder ``bereich``.
 * Ohne max (gesperrt) zählt nur das Format.
 */
function fifoSpendBetragPruefen(roh, max) {
  const p = fifoBetragZuSats(roh);
  if (p.leer) return { status: "leer", sats: null, einheit: null };
  if (p.fehler) return { status: "format", sats: null, einheit: p.einheit };
  const grenze = max === null || max === undefined ? null : Number(max);
  if (p.sats <= 0 || (grenze !== null && p.sats > grenze)) {
    return { status: "bereich", sats: p.sats, einheit: p.einheit };
  }
  return { status: "ok", sats: p.sats, einheit: p.einheit };
}

/** Nur leer oder 0 < sats ≤ max ist gültig. */
function fifoSpendBetragGueltig(roh, max) {
  const status = fifoSpendBetragPruefen(roh, max).status;
  return status === "leer" || status === "ok";
}

/**
 * Markiert das Feld und zeigt die erkannte Einheit live daneben. Der gültige
 * Betrag liegt in ganzen sats für die PSBT bereit.
 */
function pruefeFifoSpendBetrag() {
  const feld = $("#fifo-spend-betrag");
  if (!feld) return;
  const max = fifoSpendMax(Zustand.fifoSpend);
  const erg = fifoSpendBetragPruefen(feld.value, max);
  const ok = erg.status === "leer" || erg.status === "ok";
  feld.classList.toggle("ungueltig", !ok);
  Zustand.fifoSpendBetragSats = erg.status === "ok" ? erg.sats : null;
  if (erg.status === "ok") feld.dataset.sats = String(erg.sats);
  else delete feld.dataset.sats;
  const label = $("#fifo-spend-einheit");
  if (label) {
    setzeText(label, erg.einheit === "btc"
      ? t("wallet.fifoSpendUnitBtc")
      : (erg.einheit === "sats" ? t("wallet.fifoSpendUnitSats") : ""));
    label.dataset.einheit = erg.einheit || "";
  }
  const grenze = max === null
    ? "—"
    : `${fifoBetragText(max)} (${fifoSatsGruppiert(max)} sats)`;
  if (ok) {
    feld.removeAttribute("aria-invalid");
    if (max !== null) {
      const teile = [t("wallet.fifoSpendAmountTitle", { max: grenze })];
      if (erg.status === "ok") {
        teile.push(t("wallet.fifoSpendAmountSats", {
          sats: fifoSatsGruppiert(erg.sats), btc: fifoBetragText(erg.sats),
        }));
      }
      feld.title = teile.join("\n");
    }
  } else {
    feld.setAttribute("aria-invalid", "true");
    feld.title = t(erg.status === "bereich"
      ? "wallet.fifoSpendAmountInvalidRange"
      : "wallet.fifoSpendAmountInvalidFormat", { max: grenze });
  }
  aktualisiereFifoPsbtKnopf();
  planeFifoFeeVorschlag();
}

/** Lesbare Eingabe in ihrer Einheit neu schreiben (sats gruppiert, BTC Satcomma). */
function fifoBetragNeuSchreiben(feld) {
  const p = fifoBetragZuSats(feld.value);
  if (p.sats !== undefined) feld.value = fifoBetragFeldText(p.sats, p.einheit);
}

/** Beim Verlassen und mit Enter: Sat-Feld formatieren, dann EUR daraus setzen. */
function formatiereFifoSpendBetrag() {
  const feld = $("#fifo-spend-betrag");
  if (!feld) return;
  fifoBetragNeuSchreiben(feld);
  pruefeFifoSpendBetrag();
  if (!fifoFeldFokus($("#fifo-spend-fiat"))) schreibeFifoSpendFiatAusSats();
}

/**
 * Fiat-Feld nur auf Format prüfen. Keine Coin-Auswahl — die hängt am Sat-Feld.
 */
function pruefeFifoSpendFiat() {
  const feld = $("#fifo-spend-fiat");
  if (!feld) return;
  const p = fifoFiatZuZahl(feld.value);
  const ok = !p.fehler;
  feld.classList.toggle("ungueltig", !ok);
  if (ok) feld.removeAttribute("aria-invalid");
  else feld.setAttribute("aria-invalid", "true");
}

/**
 * Beim Verlassen des Fiat-Felds: in ganze sats umrechnen, ins Sat-Feld
 * schreiben. Spend und Coin-Auswahl lesen nur das Sat-Feld.
 */
function formatiereFifoSpendFiat() {
  const fiatFeld = $("#fifo-spend-fiat");
  const satFeld = $("#fifo-spend-betrag");
  if (!fiatFeld || !satFeld) return;
  const p = fifoFiatZuZahl(fiatFeld.value);
  if (p.leer) {
    fiatFeld.value = "";
    pruefeFifoSpendFiat();
    return;
  }
  if (p.fehler) {
    pruefeFifoSpendFiat();
    return;
  }
  if (!(p.zahl > 0)) {
    fiatFeld.classList.toggle("ungueltig", true);
    fiatFeld.setAttribute("aria-invalid", "true");
    return;
  }
  const sats = fifoFiatZuSats(p.zahl);
  if (sats === null) {
    pruefeFifoSpendFiat();
    return;
  }
  const bisher = fifoBetragZuSats(satFeld.value);
  const einheit = bisher.einheit === "btc" ? "btc" : "sats";
  satFeld.value = fifoBetragFeldText(sats, einheit);
  formatiereFifoSpendBetrag();
}

// --- Ziel-Zeile: „Senden ▸/▾“ klappt auf, Zieladresse live, Gebühr, „PSBT“ erzeugt die Datei ---

/** Netznamen fürs Tooltip. */
function fifoNetzName(netz) {
  const namen = { main: "Mainnet", test: "Testnet", regtest: "Regtest", signet: "Signet" };
  return namen[String(netz || "")] || String(netz || "?");
}

/** Ziel-Zeile sichtbar? (Senden ▾). */
function fifoZielZeileOffen() {
  const zeile = $("#fifo-spend-ziel");
  return Boolean(zeile && !zeile.hidden);
}

/** Ziel-Zeile auf- oder zuklappen; der Knopf trägt aria-expanded. */
function fifoZielZeigen(offen) {
  const zeile = $("#fifo-spend-ziel");
  const knopf = $("#fifo-spend-psbt");
  if (zeile) zeile.hidden = !offen;
  if (knopf) {
    // Aufklapp-Dreieck: ▸ zu, ▾ auf — Text und aria-expanded schalten gemeinsam.
    knopf.setAttribute("aria-expanded", offen ? "true" : "false");
    setzeText(knopf, t(offen ? "wallet.fifoSpendPsbtExpanded" : "wallet.fifoSpendPsbtOpen"));
  }
  zeigeFifoPsbtErgebnis(Zustand.fifoPsbtErgebnis || null);
  if (offen) {
    const wahl = $("#fifo-ziel-strategie");
    if (wahl) wahl.value = fifoStrategie();
    const adresse = $("#fifo-ziel-adresse");
    if (adresse && typeof adresse.focus === "function") adresse.focus();
    planeFifoFeeVorschlag();
  }
  if (typeof aktualisiereFifoAuswahlListe === "function") aktualisiereFifoAuswahlListe();
}

/**
 * „Senden ▸“ mit gültigem Betrag (0 < sats ≤ max). Ohne grünen Betrag, aber
 * mit Gesamtsaldo: die Zeile geht trotzdem auf, damit eine eigene
 * Wallet-Adresse das Maximum auf den Bestand heben kann. Wird der Betrag
 * leer oder im Format ungültig, klappt die Ziel-Zeile zu — außer das Ziel
 * ist schon ein eigenes Wallet. Adresse und Gebühr bleiben stehen.
 */
function aktualisiereFifoPsbtKnopf() {
  const knopf = $("#fifo-spend-psbt");
  if (!knopf) return;
  const zeile = $("#fifo-spend-ziel");
  const stand = Zustand.fifoSpend;
  const max = fifoSpendMax(stand);
  const feld = $("#fifo-spend-betrag");
  const pruef = fifoSpendBetragPruefen(feld && feld.value, max);
  const eigen = fifoZielEigenesWallet();
  const gesamt = fifoSpendGesamtSaldo(stand);
  const gruen = stand && stand.werte ? Number(stand.werte[stand.modus]) || 0 : 0;
  const ohneGruenZumEigenen = pruef.status === "leer" && max !== null && gruen <= 0 && gesamt > 0;
  const bereit = (Zustand.fifoSpendBetragSats !== null && Zustand.fifoSpendBetragSats !== undefined
    && max !== null) || ohneGruenZumEigenen;
  knopf.disabled = !bereit;
  const offen = Boolean(zeile && !zeile.hidden);
  const zuklappen = !bereit && offen && pruef.status !== "bereich" && !eigen;
  if (zuklappen) fifoZielZeigen(false);
  // Nach einem Sprachwechsel setzt data-i18n wieder „▸“ — hier zum Zustand passend.
  setzeText(knopf, t(zeile && !zeile.hidden ? "wallet.fifoSpendPsbtExpanded" : "wallet.fifoSpendPsbtOpen"));
  let titel;
  if (!bereit) {
    titel = t(ohneGruenZumEigenen || (max === 0 && gesamt > 0)
      ? "wallet.fifoSpendPsbtNeedsOwnAddress"
      : "wallet.fifoSpendPsbtNeedsAmount");
  } else {
    titel = t(zeile && !zeile.hidden ? "wallet.fifoSpendPsbtClose" : "wallet.fifoSpendPsbtOpenTitle");
  }
  knopf.title = titel;
  const huelle = $("#fifo-spend-psbt-huelle");
  if (huelle) huelle.title = titel;
  // Status-Label neben der Adresse in der aktuellen Sprache nachziehen.
  if (Zustand.fifoZielErgebnis) zeigeFifoZielAdresse(Zustand.fifoZielErgebnis, true);
  aktualisiereFifoPsbtErzeugen();
}

function fifoZielUmschalten() {
  const knopf = $("#fifo-spend-psbt");
  const zeile = $("#fifo-spend-ziel");
  if (!knopf || knopf.disabled || !zeile) return;
  fifoZielZeigen(zeile.hidden);
  aktualisiereFifoPsbtKnopf();
}

/** Wartezeit nach dem letzten Tastendruck, bevor der Server die Adresse prüft. */
const FIFO_ZIEL_ENTPRELLEN_MS = 300;

/**
 * Farbe, Status-Label und Tooltip der Zieladresse aus der Server-Antwort.
 * grün = eigenes Wallet (Label: Wallet-Name), gelb = gültig im laufenden
 * Netz, aber fremd („extern“, bei bekannter Börse deren Name), rot = keine
 * Adresse („ungültig“), falsches Netz („falsches Netz“) oder Sanktionsliste
 * (Bezeichnung). Leer = kein Label; prüfend = „…“.
 * Der Tooltip beginnt mit der vollen Adresse — das Feld kann schmaler sein.
 */
function zeigeFifoZielAdresse(erg, ohneMaximum) {
  const feld = $("#fifo-ziel-adresse");
  if (!feld) return;
  const status = (erg && erg.status) || "";
  let zustand = "";
  let label = "";
  let titel = t("wallet.fifoTargetAddressTitle");
  if (status === "meine") {
    zustand = "gruen";
    label = erg.wallet || "?";
    titel = t("wallet.fifoTargetMine", { wallet: erg.wallet || "?" });
  } else if (status === "sanktioniert") {
    zustand = "rot";
    label = String((erg && erg.sanction) || "").trim() || t("wallet.fifoTargetStatusSanctioned");
    titel = t("wallet.fifoTargetSanctioned", { label: label });
  } else if (status === "fremd" || status === "keine_wallets") {
    zustand = "gelb";
    const boerse = String((erg && erg.exchange) || "").trim();
    label = boerse || t("wallet.fifoTargetStatusExternal");
    titel = boerse
      ? t("wallet.fifoTargetExchange", { exchange: boerse, netz: fifoNetzName(erg.netz) })
      : t("wallet.fifoTargetExternal", { netz: fifoNetzName(erg.netz) });
  } else if (status === "falsches_netz") {
    zustand = "rot";
    label = t("wallet.fifoTargetStatusWrongNetwork");
    titel = t("wallet.fifoTargetWrongNetwork", {
      adressNetz: (erg.adress_netze || []).map(fifoNetzName).join(" / ") || "?",
      netz: fifoNetzName(erg.netz),
    });
  } else if (status === "ungueltig") {
    zustand = "rot";
    label = t("wallet.fifoTargetStatusInvalid");
    titel = t("wallet.fifoTargetInvalid");
  } else if (status === "pruefe") {
    zustand = "pruefe";
    label = t("wallet.fifoTargetStatusChecking");
    titel = t("wallet.fifoTargetChecking");
  } else if (status === "fehler") {
    titel = t("wallet.fifoTargetUnavailable", { msg: (erg && erg.msg) || "?" });
  }
  feld.dataset.zustand = zustand;
  if (zustand === "rot") feld.setAttribute("aria-invalid", "true");
  else feld.removeAttribute("aria-invalid");
  const adresse = String(feld.value || "").trim();
  feld.title = adresse && status ? `${adresse}\n${titel}` : titel;
  const marke = $("#fifo-ziel-status");
  if (marke) {
    marke.textContent = label;
    marke.dataset.zustand = zustand;
    marke.title = label ? titel : "";
  }
  aktualisiereFifoPsbtErzeugen();
  // Zieltyp (P2WPKH/P2TR/P2WSH) ändert die Gebühr und damit das Netto-Maximum.
  // Eigenes Wallet hebt das eingebbare Maximum auf den Gesamtsaldo.
  if (!ohneMaximum) {
    planeFifoNetto();
    if (Zustand.fifoSpend) zeichneFifoSpend(Zustand.fifoSpend);
  }
}

/** Entprellt: erst nach der Tipp-Pause fragen; späte Antworten verwerfen. */
function pruefeFifoZielAdresse() {
  const feld = $("#fifo-ziel-adresse");
  if (!feld) return;
  clearTimeout(Zustand.fifoZielTimer);
  const roh = String(feld.value || "").trim();
  const lauf = (Zustand.fifoZielLauf || 0) + 1;
  Zustand.fifoZielLauf = lauf;
  if (!roh) {
    Zustand.fifoZielErgebnis = null;
    zeigeFifoZielAdresse(null);
    return;
  }
  zeigeFifoZielAdresse({ status: "pruefe" }, true);
  Zustand.fifoZielTimer = setTimeout(async () => {
    let erg;
    try {
      erg = await api(`/address/owner?addr=${encodeURIComponent(roh)}`);
    } catch (fehler) {
      erg = { status: "fehler", msg: (fehler && fehler.message) || String(fehler || "") };
    }
    if (Zustand.fifoZielLauf !== lauf) return;
    Zustand.fifoZielErgebnis = erg;
    zeigeFifoZielAdresse(erg);
  }, FIFO_ZIEL_ENTPRELLEN_MS);
}

/**
 * Gebühr in sat/vB: Komma oder Punkt, höchstens 3 Nachkommastellen,
 * mehr als 0 bis 10 000. Rückgabe in milli-sat/vB (ganzzahlig) oder null.
 */
function fifoFeeZuMilli(roh) {
  const text = String(roh ?? "").replace(/[\s\u00A0\u202F]+/g, "").replace(/sat\/?vb$/i, "");
  if (!/^[0-9]*[.,]?[0-9]*$/.test(text) || !/[0-9]/.test(text)) return null;
  const [ganz, nach = ""] = text.split(/[.,]/);
  if (nach.length > 3) return null;
  const milli = Number(ganz || "0") * 1000 + Number(nach.padEnd(3, "0"));
  return milli > 0 && milli <= 10000 * 1000 ? milli : null;
}

function pruefeFifoZielFee() {
  const feld = $("#fifo-ziel-fee");
  if (!feld) return;
  const leer = !String(feld.value || "").trim();
  const milli = leer ? null : fifoFeeZuMilli(feld.value);
  const ok = leer || milli !== null;
  feld.classList.toggle("ungueltig", !ok);
  if (ok) feld.removeAttribute("aria-invalid");
  else feld.setAttribute("aria-invalid", "true");
  const feeAlt = Zustand.fifoZielFeeMilli;
  Zustand.fifoZielFeeMilli = milli;
  aktualisiereFifoPsbtErzeugen();
  if (feeAlt !== milli) planeFifoNetto();
  if (!ok) {
    feld.title = t("wallet.fifoTargetFeeInvalid");
    return;
  }
  const teile = [];
  const vorschlag = Zustand.fifoFeeVorschlag;
  if (Zustand.fifoFeeLaedt) teile.push(t("wallet.fifoTargetFeeLoading"));
  else if (vorschlag) teile.push(fifoFeeVorschlagText(vorschlag));
  if (feld.dataset.vonHand === "1") teile.push(t("wallet.fifoTargetFeeOwn"));
  teile.push(t("wallet.fifoTargetFeeTitle"));
  feld.title = teile.join("\n");
}

/** Auswahl-Strategien (``core/coin_auswahl.STRATEGIEN``), erste = Standard. */
const FIFO_STRATEGIEN = ["wechselgeld", "gebuehr", "aelteste", "staub"];

/** Gespeicherte Strategie aus der Konfiguration (``FIFO_STRATEGIE``). */
function fifoStrategie() {
  const roh = String((Zustand.config && Zustand.config.fifo_strategie) || "").trim().toLowerCase();
  return FIFO_STRATEGIEN.includes(roh) ? roh : FIFO_STRATEGIEN[0];
}

/** Dropdown neu gewählt: merken, speichern, Vorschlag mit neuer Input-Zahl holen. */
function fifoStrategieWechsel() {
  const wahl = $("#fifo-ziel-strategie");
  if (!wahl) return Promise.resolve();
  const neu = FIFO_STRATEGIEN.includes(wahl.value) ? wahl.value : FIFO_STRATEGIEN[0];
  if (Zustand.config) Zustand.config.fifo_strategie = neu;
  wahl.title = t("wallet.fifoStrategyTitle");
  planeFifoFeeVorschlag();
  return api("/config/fifo-strategie", { methode: "PUT", daten: { fifo_strategie: neu } })
    .catch((fehler) => {
      wahl.title = [t("wallet.fifoStrategySaveFailed", { msg: (fehler && fehler.message) || "?" }),
        t("wallet.fifoStrategyTitle")].join("\n");
    });
}

/**
 * Körper für ``POST /api/psbt/auswahl``: die Zeitstrahl-Punkte dieses Wallets
 * (nur Beträge und Lot-Anteile) plus Mempool-Schlüssel. Welche UTXOs zulässig
 * sind und welche Kombination gewinnt, entscheidet ``core/coin_auswahl.py``.
 */
function fifoAuswahlKoerper(stand, sats) {
  const utxos = [];
  const id = String((stand && stand.walletId) || "");
  for (const e of (stand && stand.events) || []) {
    if (!e || (id && String(e.wallet_id || "") !== id)) continue;
    utxos.push({
      key: fifoUtxoKey(e), txid: e.txid, vout: e.vout, value_sats: e.value_sats,
      sats_gruen: e.sats_gruen, sats_orange: e.sats_orange, sats_grau: e.sats_grau,
      neuvermoegen: !!e.neuvermoegen, time_ts: e.time_ts,
    });
  }
  const pending = [...fifoPendingInfo(Zustand._walletUtxoDaten).keys];
  return {
    betrag: sats,
    modus: (stand && stand.modus) === "offensiv" ? "offensiv" : "defensiv",
    strategie: fifoStrategie(),
    utxos,
    pending,
    eigenes_ziel: fifoZielEigenesWallet(),
    // Nur für die vbytes (Multisig-Inputs sind größer) — kein Bestand vom Server.
    wallet_id: id,
  };
}

/** Tooltip-Zeilen zur Coin-Auswahl: Inputs, Wechselgeld, Staub. */
function fifoAuswahlText(v) {
  if (!v || !v.status) return [];
  if (v.status === "keine_kandidaten") return [t("wallet.fifoTargetSelectionNone")];
  if (v.status === "nicht_gedeckt") {
    return [t("wallet.fifoTargetSelectionShort", { gruen: formatZahl(v.gruen_verfuegbar_sats || 0) })];
  }
  if (v.status !== "ok") return [];
  const namen = { wechselgeld: "Change", gebuehr: "Fee", aelteste: "Oldest", staub: "Dust" };
  const werte = {
    inputs: v.anzahl_inputs, gruen: formatZahl(v.summe_gruen_sats),
    wechsel: formatZahl(v.wechselgeld_sats),
    strategie: t(`wallet.fifoStrategy${namen[v.strategie] || "Change"}`),
  };
  const zeilen = [t(v.ohne_wechselgeld ? "wallet.fifoTargetSelectionNoChange" : "wallet.fifoTargetSelection", werte)];
  if (v.wechselgeld_nicht_gruen_sats > 0) {
    zeilen.push(t("wallet.fifoTargetSelectionNonGreen", {
      n: v.gemischte_inputs || 0, sats: formatZahl(v.wechselgeld_nicht_gruen_sats),
    }));
  }
  if (v.ohne_wechselgeld && v.staub_in_gebuehr_sats > 0) {
    zeilen.push(t("wallet.fifoTargetSelectionDustFee", { staub: formatZahl(v.staub_in_gebuehr_sats) }));
  }
  if (v.staub_wechselgeld) zeilen.push(t("wallet.fifoTargetSelectionDustKept"));
  if (v.aufraeumen_anzahl > 0) {
    zeilen.push(t("wallet.fifoTargetSelectionCleanup", {
      n: v.aufraeumen_anzahl, sats: formatZahl(v.aufraeumen_sats),
    }));
  }
  if (v.aufraeumen_begrenzt) zeilen.push(t("wallet.fifoTargetSelectionCleanupLimited"));
  if (v.methode === "greedy") zeilen.push(t("wallet.fifoTargetSelectionGreedy"));
  return zeilen;
}

/** Tooltip-Zeile zum Vorschlag (Schätzung, Deckel oder Fallback) samt Auswahl. */
function fifoFeeVorschlagText(v) {
  if (!v) return "";
  let zeile;
  if (v.quelle === "schaetzung") {
    zeile = t("wallet.fifoTargetFeeSuggested", {
      rate: formatZahl(v.sat_vb), schaetzung: formatZahl(v.schaetzung_sat_vb),
      vsize: formatZahl(v.vsize), inputs: v.anzahl_inputs ?? v.inputs,
      outputs: v.outputs ?? 2, fee: formatZahl(v.fee_sats),
    });
  } else if (v.quelle === "deckel") {
    zeile = t("wallet.fifoTargetFeeCapped", {
      rate: formatZahl(v.rate_ohne_deckel), fee: formatZahl(v.fee_ohne_deckel),
      vsize: formatZahl(v.vsize),
    });
  } else {
    zeile = t("wallet.fifoTargetFeeFallback", { grund: v.grund || "?" });
  }
  return [zeile, ...fifoAuswahlText(v)].join("\n");
}

/** Wartezeit, bevor ein geänderter Betrag einen neuen Vorschlag holt. */
const FIFO_FEE_ENTPRELLEN_MS = 400;

/**
 * Gebührenvorschlag holen, wenn die Ziel-Zeile offen und der Betrag gültig
 * ist. Ein von Hand gesetzter Wert wird nie überschrieben; erst ein leeres
 * Feld nimmt wieder den Vorschlag.
 */
function planeFifoFeeVorschlag() {
  const zeile = $("#fifo-spend-ziel");
  const sats = Zustand.fifoSpendBetragSats;
  if (!zeile || zeile.hidden || !(sats > 0)) return;
  const stand = Zustand.fifoSpend || {};
  const koerper = fifoAuswahlKoerper(stand, sats);
  // Neu fragen bei anderem Betrag, Modus, Wallet oder Bestand (inkl. Mempool).
  const schluessel = [sats, koerper.modus, koerper.strategie, stand.walletId || "", koerper.utxos.length,
    koerper.pending.slice().sort().join(","), koerper.eigenes_ziel ? "1" : "0"].join("|");
  if (Zustand.fifoFeeSchluessel === schluessel) return;
  Zustand.fifoFeeSchluessel = schluessel;
  clearTimeout(Zustand.fifoFeeTimer);
  const lauf = (Zustand.fifoFeeLauf || 0) + 1;
  Zustand.fifoFeeLauf = lauf;
  Zustand.fifoFeeLaedt = true;
  pruefeFifoZielFee();
  Zustand.fifoFeeTimer = setTimeout(async () => {
    let v;
    try {
      v = await api("/psbt/auswahl", { methode: "POST", daten: koerper });
    } catch (fehler) {
      v = { quelle: "fallback", sat_vb: 1, grund: (fehler && fehler.message) || String(fehler || "") };
    }
    if (Zustand.fifoFeeLauf !== lauf) return;
    Zustand.fifoFeeLaedt = false;
    Zustand.fifoFeeVorschlag = v;
    const feld = $("#fifo-ziel-fee");
    if (feld && feld.dataset.vonHand !== "1" && v && v.sat_vb) {
      feld.value = String(v.sat_vb);
      feld.dataset.vorschlag = "1";
    }
    pruefeFifoZielFee();
    if (typeof aktualisiereFifoAuswahlListe === "function") aktualisiereFifoAuswahlListe();
  }, FIFO_FEE_ENTPRELLEN_MS);
}

/**
 * Anteil jedes ausgewählten Inputs am Zielbetrag: die Coin-Auswahl liefert
 * die Inputs bereits älteste zuerst. Grün (``sats_gruen``) füllt nacheinander
 * den Betrag an die Zieladresse; Rest (Gebühr, Wechselgeld) steht nicht in
 * der UTXO-Zeile.
 */
function fifoZielAnteile(inputs, betrag) {
  let rest = Math.max(0, Math.floor(Number(betrag) || 0));
  const aus = [];
  for (const inp of inputs || []) {
    const gruen = Math.max(0, Math.floor(Number(inp && inp.sats_gruen) || 0));
    const ziel = Math.min(gruen, rest);
    rest -= ziel;
    aus.push({ input: inp, ziel_sats: ziel });
  }
  return aus;
}

/** Fertige Coin-Auswahl zur offenen Ziel-Zeile, sonst null. */
function fifoAuswahlAktuell() {
  if (!fifoZielZeileOffen()) return null;
  const v = Zustand.fifoFeeVorschlag;
  if (!v || v.status !== "ok" || !Array.isArray(v.inputs)) return null;
  if (!(Zustand.fifoSpendBetragSats > 0)) return null;
  // Erste Antwort abwarten; eine schon gezeigte Vorschau bleibt während des
  // Nachladens stehen (Strategiewechsel), statt kurz die ganze Liste zu zeigen.
  if (Zustand.fifoFeeLaedt && !Zustand.fifoAuswahlListeAktiv) return null;
  return v;
}

/** UTXO der aktuellen Wallet-Seite zum Schlüssel. */
function fifoUtxoAusBestand(key) {
  const k = String(key || "");
  if (!k) return null;
  const daten = Zustand._walletUtxoDaten;
  if (!daten) return null;
  const trifft = (u) => u && fifoUtxoKey(u) === k;
  for (const u of daten.utxos || []) {
    if (trifft(u)) return u;
  }
  for (const g of daten.addresses || []) {
    for (const u of (g && g.utxos) || []) {
      if (trifft(u)) return u;
    }
  }
  const seite = Zustand._walletUtxoSeite;
  for (const g of (seite && seite.items) || []) {
    if (trifft(g)) return g;
    for (const u of (g && g.utxos) || []) {
      if (trifft(u)) return u;
    }
  }
  return null;
}

/** Zeilen-Objekt: Bestand, sonst Steuer-Punkt, sonst die Auswahl-Antwort. */
function fifoUtxoFuerAuswahl(input) {
  const key = fifoUtxoKey(input);
  const bestand = fifoUtxoAusBestand(key);
  if (bestand) return bestand;
  const stand = Zustand.fifoSpend;
  for (const e of (stand && stand.events) || []) {
    if (fifoUtxoKey(e) !== key) continue;
    return {
      key: e.key || key,
      txid: e.txid,
      vout: e.vout,
      value_sats: e.value_sats,
      address: e.address,
      time_label: e.datum,
      block_time: e.time_ts,
    };
  }
  return {
    key,
    txid: input && input.txid,
    vout: input && input.vout,
    value_sats: input && input.value_sats,
    block_time: input && input.time_ts,
  };
}

/** UTXO-Saldo durch die Sats an die Zieladresse ersetzen (grün). */
function setzeFifoUtxoZielBetrag(zeile, sats) {
  if (!zeile) return;
  const betrag = zeile.querySelector(":scope > .betrag");
  if (!betrag) return;
  betrag.classList.add("fifo-betrag-gruen");
  const n = Math.max(0, Math.floor(Number(sats) || 0));
  if (typeof setzeSatsBetrag === "function") setzeSatsBetrag(betrag, n);
  else betrag.textContent = typeof formatSats === "function" ? formatSats(n) : String(n);
  betrag.title = t("wallet.fifoUtxoToDestTitle", {
    sats: typeof formatZahl === "function" ? formatZahl(n) : String(n),
  });
}

/** Eine Zeile unter den Inputs: Wechselgeld in Gelb. */
function zeichneFifoChangeZeile(sats) {
  const zeile = document.createElement("div");
  zeile.className = "utxo-zeile fifo-change-zeile";
  zeile.dataset.rolle = "wechsel";
  const n = Math.max(0, Math.floor(Number(sats) || 0));
  const betrag = document.createElement("span");
  betrag.className = "betrag fifo-betrag-gelb";
  if (typeof setzeSatsBetrag === "function") setzeSatsBetrag(betrag, n);
  else betrag.textContent = typeof formatSats === "function" ? formatSats(n) : String(n);
  betrag.title = t("wallet.fifoChangeRowTitle", {
    sats: typeof formatZahl === "function" ? formatZahl(n) : String(n),
  });
  const name = document.createElement("span");
  name.className = "fifo-change-label";
  name.textContent = t("wallet.fifoChangeRow");
  zeile.append(betrag, name);
  return zeile;
}

/** ``#adress-koerper`` durch die ausgewählten Inputs ersetzen; Pager weg. */
function zeichneFifoAuswahlListe(v) {
  const koerper = $("#adress-koerper");
  if (!koerper || typeof zeichneUtxoZeile !== "function") return;
  const anteile = fifoZielAnteile(v.inputs, Zustand.fifoSpendBetragSats);
  const liste = document.createElement("div");
  liste.className = "fifo-auswahl-liste";
  for (const a of anteile) {
    const zeile = zeichneUtxoZeile(fifoUtxoFuerAuswahl(a.input));
    setzeFifoUtxoZielBetrag(zeile, a.ziel_sats);
    liste.append(zeile);
  }
  liste.append(zeichneFifoChangeZeile(v.wechselgeld_sats));
  koerper.replaceChildren(liste);
  Zustand.fifoAuswahlListeAktiv = true;
  const zusatz = $("#adress-zusatz");
  if (zusatz) {
    setzeText(zusatz, t("wallet.utxoCount", {
      count: typeof formatZahl === "function" ? formatZahl(anteile.length) : String(anteile.length),
    }));
  }
}

/** Bestand inkl. Pager, wie vor der Sende-Vorschau. */
function stelleWalletUtxoListeWiederHer() {
  if (typeof zeichneUtxos !== "function") return;
  const daten = Zustand._walletUtxoDaten;
  if (!daten) return;
  const id = Zustand.walletId;
  const wallet = ((Zustand.config && Zustand.config.wallets) || []).find(
    (w) => String(w.id) === String(id),
  );
  zeichneUtxos(daten, wallet, Zustand._walletUtxoSeite);
}

/**
 * Offene Ziel-Zeile + fertige Auswahl: nur die Inputs, Ziel-Sats grün,
 * Change gelb. Sonst die normale UTXO-Liste. Kopf-Filter folgt der Zeile.
 */
function aktualisiereFifoAuswahlListe() {
  if (typeof aktualisiereKopfFilterFuerAnsicht === "function") {
    aktualisiereKopfFilterFuerAnsicht();
  }
  const v = fifoAuswahlAktuell();
  if (v) {
    zeichneFifoAuswahlListe(v);
    return;
  }
  if (Zustand.fifoAuswahlListeAktiv) {
    Zustand.fifoAuswahlListeAktiv = false;
    stelleWalletUtxoListeWiederHer();
  }
}

/** Tippen im Gebührenfeld: ab jetzt eigener Wert — leer heißt zurück zum Vorschlag. */
function fifoFeeEingabe() {
  const feld = $("#fifo-ziel-fee");
  if (!feld) return;
  const leer = !String(feld.value || "").trim();
  feld.dataset.vonHand = leer ? "" : "1";
  delete feld.dataset.vorschlag;
  // Nicht sofort zurückschreiben, damit Löschen geht — fifoFeeVerlassen füllt nach.
  pruefeFifoZielFee();
}

/** Leeres Gebührenfeld beim Verlassen wieder mit dem Vorschlag füllen. */
function fifoFeeVerlassen() {
  const feld = $("#fifo-ziel-fee");
  const v = Zustand.fifoFeeVorschlag;
  if (!feld || String(feld.value || "").trim() || !v || !v.sat_vb) return;
  feld.value = String(v.sat_vb);
  feld.dataset.vonHand = "";
  feld.dataset.vorschlag = "1";
  pruefeFifoZielFee();
}

// --- „PSBT“: Server baut die PSBT (BIP174 v0) neu aus eigenem Bestand, Datei-Download ---

/** Wallet der FIFO-Zeile aus der Konfiguration (Name). */
function fifoAktuellesWallet() {
  const id = String((Zustand.fifoSpend && Zustand.fifoSpend.walletId) || Zustand.walletId || "");
  return ((Zustand.config && Zustand.config.wallets) || []).find((w) => String(w.id) === id) || null;
}

/** Warum „PSBT“ gesperrt ist (Katalog-Schlüssel) — null heißt bereit. */
function fifoPsbtSperre() {
  // Multisig (wsh/sh-wsh sortedmulti) baut der Server wie Single-Sig; was er
  // nicht kann (Taproot, Miniscript), meldet er mit Grund.
  const sats = Zustand.fifoSpendBetragSats;
  if (!(sats > 0) || fifoSpendMax(Zustand.fifoSpend) === null) return "wallet.fifoSpendPsbtNeedsAmount";
  const ziel = Zustand.fifoZielErgebnis;
  if (!ziel || !["meine", "fremd", "keine_wallets", "sanktioniert"].includes(ziel.status)) return "wallet.fifoPsbtNeedsAddress";
  if (!(Zustand.fifoZielFeeMilli > 0)) return "wallet.fifoPsbtNeedsFee";
  if (Zustand.fifoPsbtLaeuft) return "wallet.fifoPsbtBusy";
  return null;
}

/** Eingaben, zu denen ein gezeigtes Ergebnis gehört — ändert sich eine, verschwindet es. */
function fifoPsbtSchluessel() {
  const stand = Zustand.fifoSpend || {};
  const ziel = Zustand.fifoZielErgebnis || {};
  return [stand.walletId || "", Zustand.fifoSpendBetragSats || "", ziel.address || "",
    Zustand.fifoZielFeeMilli || "", fifoStrategie()].join("|");
}

/** „PSBT“ freigeben oder sperren; Tooltip nennt den Grund. */
function aktualisiereFifoPsbtErzeugen() {
  const knopf = $("#fifo-ziel-psbt");
  if (!knopf) return;
  const sperre = fifoPsbtSperre();
  knopf.disabled = sperre !== null;
  const titel = t(sperre || "wallet.fifoSpendPsbtTitle");
  knopf.title = titel;
  const huelle = $("#fifo-ziel-psbt-huelle");
  if (huelle) huelle.title = titel;
  const alt = Zustand.fifoPsbtErgebnis;
  if (alt && !Zustand.fifoPsbtLaeuft && alt.schluessel !== fifoPsbtSchluessel()) {
    Zustand.fifoPsbtErgebnis = null;
    zeigeFifoPsbtErgebnis(null);
  }
}

/** milli-sat/vB als Text mit Punkt — der Server liest ihn wie das Feld. */
function fifoMilliText(milli) {
  const n = Math.max(0, Math.floor(Number(milli) || 0));
  const rest = n % 1000;
  return rest ? `${Math.floor(n / 1000)}.${String(rest).padStart(3, "0").replace(/0+$/, "")}` : String(n / 1000);
}

/**
 * Körper für ``POST /api/psbt/erzeugen``: nur Wunsch und Ziel. Bestand,
 * Lot-Anteile, Mempool, Maximum und Auswahl rechnet der Server selbst.
 */
function fifoPsbtKoerper() {
  const stand = Zustand.fifoSpend || {};
  const ziel = Zustand.fifoZielErgebnis || {};
  const feld = $("#fifo-ziel-adresse");
  return {
    wallet_id: String(stand.walletId || ""),
    betrag: Zustand.fifoSpendBetragSats,
    adresse: ziel.address || String((feld && feld.value) || "").trim(),
    fee: fifoMilliText(Zustand.fifoZielFeeMilli),
    strategie: fifoStrategie(),
    modus: stand.modus === "offensiv" ? "offensiv" : "defensiv",
    lang: typeof uiSprache === "function" ? uiSprache() : "de",
  };
}

/** ``<wallet>-<yyyymmdd-hhmm>.psbt`` in lokaler Zeit; Sonderzeichen werden „-“. */
function fifoPsbtDateiname(name, jetzt) {
  const d = jetzt || new Date();
  const z = (n) => String(n).padStart(2, "0");
  const stempel = `${d.getFullYear()}${z(d.getMonth() + 1)}${z(d.getDate())}-${z(d.getHours())}${z(d.getMinutes())}`;
  const sauber = String(name || "").trim().replace(/[^\p{L}\p{N}._-]+/gu, "-").replace(/^[-.]+|-+$/g, "");
  return `${sauber || "wallet"}-${stempel}.psbt`;
}

/** Base64 → Binärdatei herunterladen (kein Server-Pfad, kein Zwischenspeicher). */
function fifoPsbtHerunterladen(b64, dateiname) {
  const roh = atob(b64);
  const bytes = new Uint8Array(roh.length);
  for (let i = 0; i < roh.length; i += 1) bytes[i] = roh.charCodeAt(i);
  const url = URL.createObjectURL(new Blob([bytes], { type: "application/octet-stream" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = dateiname;
  a.rel = "noopener";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** Kurze Übersicht: Inputs, Outputs mit Farbe und Grün/Gelb-Anteil, Gebühr, RBF. */
function fifoPsbtZusammenfassung(erg, datei) {
  const zeilen = [t(erg.ohne_wechselgeld ? "wallet.fifoPsbtSummaryNoChange" : "wallet.fifoPsbtSummary", {
    datei: datei || "", inputs: (erg.inputs || []).length, fee: formatZahl(erg.fee_sats),
    rate: formatZahl(erg.sat_vb), vsize: formatZahl(erg.vsize),
  })];
  for (const o of erg.outputs || []) {
    const farbe = o.farbe === "gruen"
      ? (o.wallet || t("wallet.fifoPsbtOwnWallet"))
      : t("wallet.fifoTargetStatusExternal");
    zeilen.push(t(o.rolle === "wechsel" ? "wallet.fifoPsbtOutputChange" : "wallet.fifoPsbtOutputTarget", {
      betrag: formatZahl(o.value_sats), adresse: o.adresse || "", farbe,
      gruen: formatZahl(o.sats_gruen), gelb: formatZahl(o.sats_gelb),
    }));
  }
  zeilen.push(t("wallet.fifoPsbtRbf", { locktime: erg.locktime || 0 }));
  if (erg.multisig) {
    zeilen.push(t("wallet.fifoPsbtMultisigInfo", {
      m: erg.multisig.m, n: erg.multisig.n,
      fps: (erg.multisig.fingerprints || []).join(", "),
    }));
  }
  if (erg.herkunft && erg.herkunft.quelle === "xpub") zeilen.push(t("wallet.fifoPsbtFingerprintXpub"));
  if (erg.mempool_geprueft === false) zeilen.push(t("wallet.fifoPsbtMempoolUnchecked"));
  return zeilen;
}

/** Text für Antworten ohne PSBT (Auswahl nicht möglich). */
function fifoPsbtStatusText(erg) {
  const v = erg || {};
  if (v.status === "ueber_max") return t("wallet.fifoPsbtOverMax", { max: formatZahl(v.max_sats || 0) });
  if (v.status === "unzulaessig") return t("wallet.fifoPsbtNotEligible");
  const auswahl = fifoAuswahlText(v);
  return auswahl.length ? auswahl[0] : t("wallet.fifoPsbtFailed", { msg: v.status || "?" });
}

/** Ergebnis-Kasten unter der Ziel-Zeile (nur sichtbar, wenn die Zeile offen ist). */
function zeigeFifoPsbtErgebnis(e) {
  const kasten = $("#fifo-psbt-ergebnis");
  const text = $("#fifo-psbt-text");
  if (!kasten || !text) return;
  const zeile = $("#fifo-spend-ziel");
  const kopieren = $("#fifo-psbt-kopieren");
  if (!e || (zeile && zeile.hidden)) {
    kasten.hidden = true;
    return;
  }
  let zeilen;
  let zustand;
  if (e.laedt) {
    zeilen = [t("wallet.fifoPsbtBusy")];
    zustand = "laedt";
  } else if (e.fehler) {
    zeilen = [t("wallet.fifoPsbtFailed", { msg: e.fehler })];
    zustand = "fehler";
  } else if (e.erg && e.erg.status === "ok") {
    zeilen = fifoPsbtZusammenfassung(e.erg, e.datei);
    zustand = "ok";
  } else {
    zeilen = [fifoPsbtStatusText(e.erg)];
    zustand = "fehler";
  }
  kasten.hidden = false;
  kasten.dataset.zustand = zustand;
  text.textContent = zeilen.join("\n");
  if (kopieren) {
    kopieren.hidden = zustand !== "ok";
    kopieren.textContent = t("wallet.fifoPsbtCopy");
  }
}

/** Klick auf „PSBT“: erzeugen lassen, Datei herunterladen, Übersicht zeigen. */
function fifoPsbtErzeugen() {
  if (fifoPsbtSperre() !== null) return Promise.resolve();
  const ziel = Zustand.fifoZielErgebnis || {};
  if (ziel.status === "sanktioniert") {
    const label = String(ziel.sanction || "").trim() || t("wallet.fifoTargetStatusSanctioned");
    if (!globalThis.confirm(t("wallet.fifoPsbtSanctionConfirm", { label }))) return Promise.resolve();
  }
  const koerper = fifoPsbtKoerper();
  const schluessel = fifoPsbtSchluessel();
  const wallet = fifoAktuellesWallet();
  Zustand.fifoPsbtLaeuft = true;
  Zustand.fifoPsbtErgebnis = { schluessel, laedt: true };
  aktualisiereFifoPsbtErzeugen();
  zeigeFifoPsbtErgebnis(Zustand.fifoPsbtErgebnis);
  return api("/psbt/erzeugen", { methode: "POST", daten: koerper })
    .then((erg) => {
      let datei = "";
      if (erg && erg.status === "ok" && erg.psbt_base64) {
        datei = fifoPsbtDateiname(erg.wallet || (wallet && wallet.name), new Date());
        fifoPsbtHerunterladen(erg.psbt_base64, datei);
      }
      Zustand.fifoPsbtErgebnis = { schluessel, erg, datei };
    })
    .catch((fehler) => {
      Zustand.fifoPsbtErgebnis = { schluessel, fehler: (fehler && fehler.message) || String(fehler || "") };
    })
    .finally(() => {
      Zustand.fifoPsbtLaeuft = false;
      zeigeFifoPsbtErgebnis(Zustand.fifoPsbtErgebnis);
      aktualisiereFifoPsbtErzeugen();
    });
}

/** Base64 der zuletzt erzeugten PSBT in die Zwischenablage. */
function fifoPsbtKopieren() {
  const e = Zustand.fifoPsbtErgebnis;
  const knopf = $("#fifo-psbt-kopieren");
  const b64 = e && e.erg && e.erg.psbt_base64;
  if (!b64 || !knopf) return Promise.resolve(false);
  return Promise.resolve(kopiereInZwischenablage(b64)).then((ok) => {
    knopf.textContent = t(ok ? "wallet.fifoPsbtCopied" : "wallet.fifoPsbtCopyFailed");
    return ok;
  });
}

function bindeFifoSpend() {
  const feld = $("#fifo-spend-betrag");
  if (!feld || feld.dataset.gebunden) return;
  feld.dataset.gebunden = "1";
  feld.addEventListener("input", pruefeFifoSpendBetrag);
  feld.addEventListener("blur", formatiereFifoSpendBetrag);
  feld.addEventListener("keydown", (ev) => {
    if (ev.key !== "Enter" || ev.isComposing) return;
    ev.preventDefault();
    formatiereFifoSpendBetrag();
  });
  const fiat = $("#fifo-spend-fiat");
  if (fiat) {
    fiat.addEventListener("input", pruefeFifoSpendFiat);
    fiat.addEventListener("blur", formatiereFifoSpendFiat);
    fiat.addEventListener("keydown", (ev) => {
      if (ev.key !== "Enter" || ev.isComposing) return;
      ev.preventDefault();
      formatiereFifoSpendFiat();
    });
  }
  const maxKnopf = $("#fifo-spend-max");
  if (maxKnopf) maxKnopf.addEventListener("click", fifoSpendMaxEintragen);
  // „Senden ▸/▾“ klappt nur die Ziel-Zeile auf — keine PSBT, keine Unterschrift, kein Versand.
  const knopf = $("#fifo-spend-psbt");
  if (knopf) knopf.addEventListener("click", fifoZielUmschalten);
  const adresse = $("#fifo-ziel-adresse");
  if (adresse) adresse.addEventListener("input", pruefeFifoZielAdresse);
  const strategie = $("#fifo-ziel-strategie");
  if (strategie) {
    strategie.value = fifoStrategie();
    strategie.addEventListener("change", fifoStrategieWechsel);
  }
  const fee = $("#fifo-ziel-fee");
  if (fee) {
    fee.addEventListener("input", fifoFeeEingabe);
    fee.addEventListener("blur", fifoFeeVerlassen);
  }
  // „PSBT“: Server baut die PSBT ohne Unterschrift; nichts geht ins Netz.
  const erzeugen = $("#fifo-ziel-psbt");
  if (erzeugen) erzeugen.addEventListener("click", fifoPsbtErzeugen);
  const kopieren = $("#fifo-psbt-kopieren");
  if (kopieren) kopieren.addEventListener("click", fifoPsbtKopieren);
  if (adresse) zeigeFifoZielAdresse(null);
  if (fee) pruefeFifoZielFee();
  aktualisiereFifoPsbtKnopf();
}

if (typeof document !== "undefined" && document.addEventListener) {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bindeFifoSpend);
  } else {
    bindeFifoSpend();
  }
}

/**
 * Zeigt den Abgleich gegen die Sanktionslisten.
 *
 * Drei Zustände, die sich deutlich unterscheiden müssen: nicht geprüft
 * (keine Listen im Cache), geprüft ohne Treffer, geprüft mit Treffer.
 * „Nichts gefunden“ und „nicht nachgesehen“ dürfen sich nie gleich anfühlen.
 */
function platziereSanktionsKarte(oben) {
  const karte = $("#sanktions-karte");
  const liste = $("#adress-liste");
  if (!karte || !liste) return;
  if (oben) {
    liste.before(karte);
  } else {
    liste.after(karte);
  }
}

function zeichneSanktionsBefund(befund) {
  const karte = $("#sanktions-karte");
  if (!befund) {
    karte.hidden = true;
    return;
  }
  karte.hidden = false;
  platziereSanktionsKarte(Boolean(befund.treffer && befund.treffer.length));

  const kasten = $("#sanktions-befund");
  kasten.replaceChildren();

  const zeile = document.createElement("div");
  zeile.className = "sanktions-zeile";

  if (!befund.geprueft) {
    zeile.append(pille("warn", t("sanctions.notChecked")));
    const text = document.createElement("span");
    text.textContent = befund.grund;
    zeile.append(text);
    setzeText($("#sanktions-zusatz"), "");
  } else if (befund.treffer.length === 0) {
    zeile.append(pille("gut", t("sanctions.noHit")));
    const text = document.createElement("span");
    text.textContent = t("wallet.sanctionsChecked", { count: befund.geprueft_count });
    zeile.append(text);
    setzeText($("#sanktions-zusatz"), "");
  } else {
    zeile.append(pille("krit", t("sanctions.hits", { count: befund.treffer.length })));
    const text = document.createElement("span");
    text.textContent =
      `${formatSats(befund.flagged_sats)} auf gelisteten Adressen.`;
    zeile.append(text);
    setzeText($("#sanktions-zusatz"), t("common.pleaseCheck"));
  }

  const vorbehalt = document.createElement("span");
  vorbehalt.className = "vorbehalt";
  vorbehalt.textContent = t("sanctions.selfCheckHint");
  zeile.append(vorbehalt);
  kasten.append(zeile);

  if (befund.treffer.length > 0) {
    const liste = document.createElement("div");
    liste.className = "treffer-liste";
    for (const treffer of befund.treffer) {
      const eintrag = document.createElement("div");
      eintrag.className = "treffer";

      const adresse = document.createElement("span");
      adresse.className = "mono";
      adresse.textContent = kuerze(treffer.address, 16, 8);
      macheKopierbar(adresse, treffer.address, "Adresse");
      eintrag.append(adresse);

      if (treffer.person) {
        const person = document.createElement("span");
        person.textContent = treffer.person;
        eintrag.append(person);
      }
      const grund = document.createElement("span");
      grund.className = "treffer-grund";
      grund.textContent = [
        treffer.grund,
        (treffer.quellen || []).join(", "),
        treffer.gelistet_am ? `gelistet ${treffer.gelistet_am}` : "",
      ].filter(Boolean).join(" · ");
      eintrag.append(grund);

      liste.append(eintrag);
    }
    kasten.append(liste);
  }
}

/** Haltedauer als Balken: gefüllt = Frist erreicht. */
function haltedauerAnzeige(tage, fristTage = 365) {
  const huelle = document.createElement("span");
  huelle.className = "haltedauer";

  if (tage === null || tage === undefined) {
    const text = document.createElement("span");
    text.className = "halte-text";
    text.textContent = "—";  // neutral dash, no translation needed
    huelle.append(text);
    return huelle;
  }

  const anteil = Math.max(0, Math.min(1, tage / fristTage));
  const voll = tage >= fristTage;

  const balken = document.createElement("span");
  balken.className = voll ? "halte-balken voll" : "halte-balken";
  const fuellung = document.createElement("span");
  fuellung.style.width = `${anteil * 100}%`;
  balken.append(fuellung);

  const text = document.createElement("span");
  text.className = voll ? "halte-text voll" : "halte-text";
  text.textContent = formatHaltedauer(tage);

  huelle.append(balken, text);
  huelle.title = voll
    ? t("scan.hard.2e18213140", { tage })
    : `${tage} von ${fristTage} Tagen bis zur Jahresfrist`;
  return huelle;
}

/** Pfeil und aria-expanded an den Inhalt koppeln. */
function setzeKlapp(kopf, klapp, inhalt, auf) {
  inhalt.hidden = !auf;
  if (klapp) klapp.textContent = auf ? "▾" : "▸";
  if (kopf) kopf.setAttribute("aria-expanded", String(auf));
}

function zeichneAdressGruppe(gruppe) {
  const block = document.createElement("div");
  block.className = "adress-gruppe";
  block.dataset.address = gruppe.address || "";
  const gLabels = kopfFilterLabelText(gruppe);
  if (gLabels) block.dataset.filterLabels = gLabels;

  const kopf = document.createElement("button");
  kopf.type = "button";
  kopf.className = "adress-kopf";

  const klapp = document.createElement("span");
  klapp.className = "klapp";
  klapp.setAttribute("aria-hidden", "true");

  const adresse = document.createElement("span");
  adresse.className = "mono";
  adresse.textContent = kuerze(gruppe.address, 16, 8);
  macheKopierbar(adresse, gruppe.address, "Adresse");

  const anzahl = document.createElement("span");
  anzahl.className = "adress-zahl";
  anzahl.textContent =
    gruppe.utxo_count === 1 ? "1 UTXO" : `${gruppe.utxo_count} UTXOs`;

  const betrag = document.createElement("span");
  betrag.className = "betrag adress-betrag";
  setzeSatsBetrag(betrag, gruppe.total_sats, {
    gemeinsam: gruppe.utxos || [],
  });

  const ring = zeichneAdressLotDonut(gruppe);
  kopf.append(klapp);
  if (ring) kopf.append(ring);
  kopf.append(adresse, anzahl);
  if (gruppe.utxos.some((u) => u.flagged)) {
    kopf.append(pille("krit", t("trace.listed")));
  }
  haengeGruppenJuengsteAn(kopf, gruppe);
  kopf.append(betrag);

  const inhalt = document.createElement("div");
  inhalt.className = "adress-utxos";
  for (const utxo of gruppe.utxos) {
    inhalt.append(zeichneUtxoZeile(utxo));
  }
  // Oberste Ebene bleibt zu — die Liste selbst ist Cache, aber die
  // Adressen sind die Übersicht, nicht der Inhalt.
  setzeKlapp(kopf, klapp, inhalt, false);
  if (ring) ring.hidden = false;

  kopf.addEventListener("click", () => {
    setzeKlapp(kopf, klapp, inhalt, inhalt.hidden);
    // Zugeklappt zeigt der Ring die Mischung der UTXOs. Aufgeklappt hat
    // jede Zeile ihren eigenen Ring, der im Kopf wäre doppelt.
    if (ring) ring.hidden = !inhalt.hidden;
  });

  // Der Verweis sitzt neben dem Knopf, nicht darin: Ein Link in einem Button
  // wäre ungültiges HTML und für Bildschirmleser eine Zumutung.
  const kopfzeile = document.createElement("div");
  kopfzeile.className = "kopf-mit-verweis";
  kopfzeile.append(kopf);
  const extern = mempoolVerweis("address", gruppe.address);
  if (extern) kopfzeile.append(extern);

  block.dataset.address = gruppe.address || "";
  block.append(kopfzeile, inhalt);
  return block;
}

/**
 * Ein Donut für die zugeklappte Adresse. Mehrere UTXOs mischen sich
 * nach ihrem Betrag in denselben Ring.
 */
function zeichneAdressLotDonut(gruppe) {
  const utxos = (gruppe.utxos || []).filter((u) => u && u.verfolgt && u.key);
  if (!utxos.length || typeof ladeLotDonutZugeklappt !== "function") return null;
  const punkt = document.createElement("span");
  punkt.className = "knoten-punkt knoten-eigen adress-lot-donut";
  punkt.setAttribute("aria-hidden", "true");
  const teile = [];
  let offen = utxos.length;
  const mische = () => {
    if (offen > 0) return;
    if (typeof lotMischungGewichtet !== "function"
      || typeof setzeLotDonut !== "function") return;
    const mischung = lotMischungGewichtet(teile);
    if (mischung) setzeLotDonut(punkt, mischung);
  };
  for (const utxo of utxos) {
    ladeLotDonutZugeklappt(punkt, null, utxo.key, (mischung) => {
      teile.push({ mischung, gewicht: Number(utxo.value_sats) || 0 });
      offen -= 1;
      mische();
    });
  }
  return punkt;
}

function staubPille(utxo) {
  if (!utxo || !utxo.staub) return null;
  const verknuepft = Boolean(utxo.staub_verknuepft);
  const text = verknuepft
    ? t("wallet.dustPillLinked")
    : (utxo.staub_kampagne === "547-welle"
      ? t("wallet.dustPillCampaign")
      : t("wallet.dustPill"));
  const marke = pille(verknuepft ? "krit" : "warn", text);
  marke.title = verknuepft
    ? t("wallet.dustPillLinkedTitle")
    : t("wallet.dustPillTitle", { n: utxo.staub_gleiche || 0 });
  return marke;
}

/** Unix-Sekunden für Kopf-Filter (Ausgabe bevorzugt, sonst Ankunft). */
function utxoEreignisTs(utxo) {
  if (!utxo) return 0;
  if (utxo.spent || utxo.spent_pending) {
    const st = Number(
      utxo.spent_time_ts
      || utxo.spent_block_time
      || (utxo.status && utxo.status.spent_time_ts)
      || 0,
    );
    if (st > 0) return st;
  }
  const bt = Number(utxo.block_time || 0);
  if (bt > 0) return bt;
  if (utxo.time_label) {
    const m = String(utxo.time_label).match(
      /(\d{1,2})\.(\d{1,2})\.(\d{2,4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?/,
    );
    if (m) {
      let y = Number(m[3]);
      if (m[3].length <= 2) y += 2000;
      const d = new Date(
        y, Number(m[2]) - 1, Number(m[1]),
        Number(m[4] || 0), Number(m[5] || 0), Number(m[6] || 0),
      );
      if (!Number.isNaN(d.getTime())) return Math.floor(d.getTime() / 1000);
    }
  }
  const js = Number(utxo.juengste_sats_ts || 0);
  return js > 0 ? js : 0;
}

/** Suchtext für Kopf-Filter: Mix-Formen + Börsennamen (Kraken, Wasabi, …). */
function kopfFilterLabelText(utxoOderGruppe) {
  if (!utxoOderGruppe || typeof utxoOderGruppe !== "object") return "";
  const teile = [];
  if (utxoOderGruppe.staub) {
    teile.push("Staub");
    if (utxoOderGruppe.staub_kampagne) teile.push(String(utxoOderGruppe.staub_kampagne));
    if (utxoOderGruppe.staub_verknuepft) teile.push("verknüpft");
  }
  const mix = utxoOderGruppe.mix_arten
    || (utxoOderGruppe.utxos ? mixArtenDerGruppe(utxoOderGruppe) : []);
  for (const k of mix || []) {
    if (!k) continue;
    teile.push(String(k));
    teile.push(MIX_ICON_KURZ[k] || "");
    const soft = softTxClassLabel({ tx_class: k });
    if (soft) teile.push(soft);
  }
  const txc = utxoOderGruppe.tx_class;
  if (txc) {
    teile.push(String(txc));
    teile.push(MIX_ICON_KURZ[txc] || "");
    const soft = softTxClassLabel({ tx_class: txc });
    if (soft) teile.push(soft);
  }
  let boerse = utxoOderGruppe.boerse_namen;
  if (!boerse && utxoOderGruppe.utxos) {
    boerse = boerseNamenDerGruppe(utxoOderGruppe).namen;
  }
  for (const n of boerse || []) {
    if (n) teile.push(String(n));
  }
  // „davon … an Kraken“: Ziele der Ausgabetransaktion, nicht die Herkunft.
  for (const ziel of utxoOderGruppe.exchange_spends || []) {
    const name = ziel && String(ziel.name || "").trim();
    if (name) teile.push(name);
  }
  // Einzel-Label-Objekte (falls am Root)
  const ein = boerseNameAusKnoten(utxoOderGruppe);
  if (ein) teile.push(ein);
  return teile.filter(Boolean).join(" ");
}

function setzeUtxoTraceDaten(el, utxo) {
  if (!el || !utxo) return;
  if (utxo.key) el.dataset.key = utxo.key;
  el.dataset.verfolgtVollstaendig = utxoHatVollenHerkunftstrace(utxo) ? "1" : "0";
  el.dataset.verfolgt = utxo.verfolgt ? "1" : "0";
  if (utxo.value_sats != null && utxo.value_sats !== "") {
    el.dataset.valueSats = String(utxo.value_sats);
  }
  if (utxo.address) el.dataset.address = String(utxo.address);
  if (utxo.hold_days != null && utxo.hold_days !== "") {
    el.dataset.holdDays = String(utxo.hold_days);
  }
  if (utxo.block_height != null && utxo.block_height !== "") {
    el.dataset.blockHeight = String(utxo.block_height);
  }
  if (utxo.time_label) el.dataset.timeLabel = String(utxo.time_label);
  if (utxo.spent_txid) el.dataset.spentTxid = String(utxo.spent_txid);
  else delete el.dataset.spentTxid;
  if (utxo.juengste_sats_ts) {
    el.dataset.juengsteSatsTs = String(utxo.juengste_sats_ts);
  } else {
    delete el.dataset.juengsteSatsTs;
  }
  const ets = utxoEreignisTs(utxo);
  if (ets > 0) el.dataset.eventTs = String(ets);
  else delete el.dataset.eventTs;
  const labels = kopfFilterLabelText(utxo);
  if (labels) el.dataset.filterLabels = labels;
  else delete el.dataset.filterLabels;
}

function zeichneUtxoZeile(utxo) {
  const zeile = document.createElement("div");
  zeile.className = "utxo-zeile";
  if (utxo.spending_pending) zeile.classList.add("spending-pending-zeile");
  if (utxo.receive_pending) zeile.classList.add("receive-pending-zeile");
  setzeUtxoTraceDaten(zeile, utxo);

  const betrag = document.createElement("span");
  betrag.className = "betrag";
  {
    const atTs = tsAusBewertungsObjekt(utxo);
    if (atTs) setzeSatsBetrag(betrag, utxo.value_sats, { atTs });
    else betrag.textContent = formatSats(utxo.value_sats);
  }

  const kennung = document.createElement("span");
  kennung.className = "mono zart";
  kennung.textContent = kuerze(utxo.key, 12, 8);
  macheKopierbar(kennung, utxo.key, t("common.copyArtUtxo"));

  const zeit = document.createElement("span");
  zeit.className = "zart zahl";
  const ankunft = document.createElement("button");
  ankunft.type = "button";
  ankunft.className = "ankunft-link";
  ankunft.textContent = formatAnkunft(utxo);
  ankunft.title = utxo.receive_pending
    ? t("trace.receivePendingTitle")
    : t("trace.arrivalTitle");
  ankunft.addEventListener("click", () => zeigeHerkunftFuer(utxo.key));
  zeit.append(ankunft);
  if (utxo.block_height) {
    const hoehe = document.createElement("span");
    hoehe.textContent = ` · Block ${utxo.block_height.toLocaleString(formatLocale())}`;
    zeit.append(hoehe);
  }

  const punkt = document.createElement("span");
  punkt.className = "knoten-punkt knoten-eigen";
  punkt.setAttribute("aria-hidden", "true");
  zeile.append(punkt, betrag, kennung, zeit, haltedauerAnzeige(utxo.hold_days));
  if (utxo.verfolgt && utxo.key && typeof ladeLotDonutZugeklappt === "function") {
    ladeLotDonutZugeklappt(zeile, null, utxo.key);
  }

  if (utxo.flagged) {
    zeile.append(pille("krit", "gelistet"));
  }
  const staubMarke = staubPille(utxo);
  if (staubMarke) zeile.append(staubMarke);

  // Mempool: Ausgabe unterwegs (eigener Electrs).
  if (utxo.spending_pending && !utxo.spent && !utxo.spent_pending) {
    const marke = document.createElement("span");
    marke.className = "verfolgt-marke spending-pending";
    marke.textContent = t("trace.spendingPending");
    marke.title = t("trace.spendingPendingTitle");
    if (utxo.spent_txid) {
      macheKopierbar(marke, utxo.spent_txid, "Ausgaben-TxID");
    }
    zeile.append(marke);
  }

  // Mempool: eigener Empfang noch unbestätigt.
  if (utxo.receive_pending && !utxo.spending_pending) {
    const marke = document.createElement("span");
    marke.className = "verfolgt-marke receive-pending";
    marke.textContent = t("trace.receivePending");
    marke.title = t("trace.receivePendingTitle");
    zeile.append(marke);
  }

  // Herkunft unvollständig (rot) — Abbruch, Lücken, fehlende Prevouts.
  if (utxo.verfolgt && utxoHerkunftUnvollstaendig(utxo)) {
    const marke = document.createElement("span");
    marke.className = "verfolgt-marke unvollstaendig";
    const wann = utxo.verfolgt_ts
      ? formatKurzdatum(utxo.verfolgt_ts * 1000)
      : "";
    marke.textContent = wann
      ? t("trace.incompleteWhen", { wann })
      : t("trace.incomplete");
    marke.title = t("trace.incompleteTitle");
    zeile.append(marke);
    if (typeof haengeVervollstaendigenAn === "function") {
      haengeVervollstaendigenAn(marke, utxo);
    }
  }

  const juengste = juengsteSatsMarke(utxo);
  if (juengste) zeile.append(juengste);
  else {
    const klaeren = alterKlaerenKnopf(utxo);
    if (klaeren) zeile.append(klaeren);
  }

  // Woher der letzte externe Zufluss kam, sofern die Herkunft schon
  // ermittelt und die Adresse zuzuordnen ist.
  // Ingress = Zufluss von außen (Börse→Wallet → grün).
  const herkunft = labelMarke(utxo.herkunft_label, { herkunft: true, zufluss: true });
  if (herkunft) zeile.append(herkunft);

  const neu = document.createElement("button");
  neu.type = "button";
  neu.className = "trace-link";
  neu.textContent = t("trace.rescan");
  neu.title = t("trace.rescanTitle");
  neu.addEventListener("click", (e) => {
    e.stopPropagation();
    zeigeHerkunftFuer(utxo.key, { neu: true });
  });
  zeile.append(neu);
  if (typeof blendeAlterKlaerenUndScan === "function") {
    blendeAlterKlaerenUndScan(zeile);
  } else if (typeof blendeScanNeuNebenVervollstaendigen === "function") {
    blendeScanNeuNebenVervollstaendigen(zeile);
  }

  const extern = mempoolVerweis("tx", utxo.txid);
  if (extern) zeile.append(extern);

  return zeile;
}

// ---------------------------------------------------------------------------
// Wallet-Scans (UTXO-Bestand und Verlauf)
// ---------------------------------------------------------------------------

function scanArtName(art = Zustand.scanArt) {
  return art === "verlauf" ? t("wallet.historyScan") : t("wallet.utxoScan");
}

function scanWalletName() {
  const id = Zustand.scanWalletId;
  const wallet = (Zustand.config?.wallets || []).find((w) => w.id === id);
  return wallet?.name || Zustand.scanWalletName || t("wallet.otherWallet");
}

function walletNameZu(id) {
  return (Zustand.config?.wallets || []).find((w) => w.id === id)?.name || "";
}

function scanZielWalletId() {
  if (Zustand.scanWalletId) return String(Zustand.scanWalletId);
  const cur = scanPipeline().current;
  if (cur && cur.wallet_id) return String(cur.wallet_id);
  return "";
}

const ALLE_WALLETS_SCAN_ID = "alle";

function scanBetrifftDieseAnsicht() {
  if (Zustand.ansicht !== "wallet" || !Zustand.walletId) return false;
  const ziel = scanZielWalletId();
  return Boolean(ziel) && ziel === String(Zustand.walletId);
}

/** „Alle Wallets: UTXOs“ schreibt auch das offene Wallet. */
function scanIstAlleWallets() {
  return scanZielWalletId() === ALLE_WALLETS_SCAN_ID;
}

/** Sammelscan schreibt jedes Wallet. Die offene Ansicht danach neu laden. */
function scanTrifftOffeneWallet(scanId) {
  if (Zustand.ansicht !== "wallet" || !Zustand.walletId || !scanId) return false;
  return String(Zustand.walletId) === String(scanId)
    || String(scanId) === ALLE_WALLETS_SCAN_ID;
}

/** „für „Name““ nur, wenn der Scan nicht das gerade offene Wallet ist. */
function scanZielAnhang(ziel) {
  if (!ziel || scanBetrifftOffenesWallet(ziel.id)) return "";
  const name = ziel.name || walletNameZu(ziel.id);
  return name ? ` für „${name}“` : "";
}

function scanBetrifftOffenesWallet(id) {
  return Boolean(
    id
    && Zustand.ansicht === "wallet"
    && String(Zustand.walletId) === String(id),
  );
}

function scanPipeline() {
  return Zustand.jobsNav?.scan_pipeline || { current: null, queued: [] };
}

function scanArtVonKind(kind) {
  return kind === "verlauf" ? "verlauf" : "utxo";
}

function schonGeplant(ziel) {
  if (!ziel || !ziel.id) return false;
  const artKind = ziel.art === "verlauf" ? "verlauf" : "rescan";
  const pipe = scanPipeline();
  const cur = pipe.current;
  if (
    cur
    && cur.wallet_id === ziel.id
    && (cur.kind === artKind || scanArtVonKind(cur.kind) === ziel.art)
  ) {
    // Pipeline-Eintrag nur zählen, wenn der Job noch aktiv ist.
    if (!cur.job_id || jobNochAktiv(cur.job_id)) return true;
  }
  if (
    Zustand.rescanJob
    && Zustand.scanWalletId === ziel.id
    && Zustand.scanArt === ziel.art
    && jobNochAktiv(Zustand.rescanJob)
  ) {
    return true;
  }
  return (pipe.queued || []).some(
    (q) => q.wallet_id === ziel.id && q.kind === artKind,
  );
}

function schlangeText() {
  const q = scanPipeline().queued || [];
  if (!q.length) return "";
  const liste = q.map((s) => {
    const art = s.kind === "verlauf" ? "Verlauf" : "UTXO";
    const name = s.wallet_name || s.label || s.wallet_id;
    return `„${name}“ (${art})`;
  }).join(", ");
  return ` Dann: ${liste}`;
}

function herkunftTiefLaeuftFuer(walletId) {
  if (!walletId) return false;
  const jobs = Zustand.jobsNav?.jobs || [];
  return jobs.some((job) => (
    job.running
    && job.kind === "trace-tief"
    && job.meta?.wallet_id === walletId
  ));
}

/** „Aktualisieren“ bleibt sichtbar — auch bei „Wallets immer aktuell halten“. */
function setzeTipSyncSichtbarkeit() {
  const tipSync = $("#tip-sync-knopf");
  if (!tipSync) return;
  tipSync.hidden = false;
}

function i18nTitel(el) {
  // dataset.titel würde den deutschen HTML-Titel festnageln. Der Schlüssel
  // bleibt, die sichtbare Sprache kommt aus dem aktuellen Katalog.
  const key = el && el.getAttribute("data-i18n-title");
  if (key) {
    const text = t(key);
    if (text && text !== key) return text;
  }
  return (el && el.title) || "";
}

function setzeWalletScanGesperrt() {
  const rescan = $("#rescan-knopf");
  const verlauf = $("#verlauf-knopf");
  const alleUtxos = $("#utxos-alle-knopf");
  const tipSync = $("#tip-sync-knopf");
  const tief = $("#herkunft-tief-knopf");
  const wid = Zustand.walletId;
  // UTXO/Verlauf nur sperren, wenn wirklich dieses Portfolio scannt/wartet —
  // nicht wegen fremdem Wallet, stale rescanJob oder globalem Tip-Nachzug.
  const utxoGeplant = Boolean(wid && schonGeplant({ id: wid, art: "utxo" }));
  const verlaufGeplant = Boolean(wid && schonGeplant({ id: wid, art: "verlauf" }));
  const tipLaeuft = Boolean(wid && walletSyncLaeuftFuer(wid));
  const tiefLaeuft = Boolean(wid && herkunftTiefLaeuftFuer(wid));
  if (rescan) {
    rescan.disabled = utxoGeplant;
    rescan.title = rescan.disabled
      ? t("nav.jobAlreadyRunning")
      : i18nTitel(rescan);
  }
  if (verlauf) {
    verlauf.disabled = verlaufGeplant;
    verlauf.title = verlauf.disabled
      ? t("nav.jobAlreadyRunning")
      : i18nTitel(verlauf);
  }
  if (alleUtxos) {
    const alleGeplant = schonGeplant({ id: ALLE_WALLETS_SCAN_ID, art: "utxo" });
    alleUtxos.disabled = alleGeplant;
    alleUtxos.title = alleUtxos.disabled
      ? t("nav.jobAlreadyRunning")
      : i18nTitel(alleUtxos);
  }
  if (tipSync) {
    setzeTipSyncSichtbarkeit();
    const hatCache = (Zustand.config?.wallets || []).some(
      (w) => w.id === wid && w.has_cache,
    );
    tipSync.disabled = Boolean(tipLaeuft || !hatCache || !wid);
    tipSync.title = tipLaeuft
      ? t("nav.jobAlreadyRunning")
      : (!hatCache ? t("wallet.tipSyncNeedCache") : i18nTitel(tipSync));
  }
  if (tief) {
    const klaerenLaeuft = Boolean(Zustand.herkunftAlleLaeuft);
    tief.disabled = Boolean(tiefLaeuft || klaerenLaeuft || !wid);
    tief.title = (tiefLaeuft || klaerenLaeuft)
      ? t("nav.jobAlreadyRunning")
      : i18nTitel(tief);
  }
}

function aktualisiereScanAnzeige(stand) {
  const leiste = $("#rescan-lauf");
  if (!leiste) return;
  const pipe = scanPipeline();
  const hatScan = Boolean(Zustand.rescanJob || pipe.current || (pipe.queued || []).length);
  if (!hatScan) {
    leiste.hidden = true;
    leiste.classList.remove("hinweis-fremd");
    Zustand.scanSchritt = "";
    setzeWalletScanGesperrt();
    return;
  }
  leiste.hidden = false;
  if (stand) Zustand.scanSchritt = stand;
  const art = scanArtName();
  const name = scanWalletName();
  const quelleHinweis = ladeHinweisVonQuelle(
    quellKeyFuerLadehinweis(Zustand.rescanJob || {
      kind: pipe.current?.kind,
      meta: pipe.current?.meta || { source: pipe.current?.source },
    }),
  );
  const schritt = stand || Zustand.scanSchritt || quelleHinweis;
  const danach = schlangeText();
  if (!Zustand.rescanJob && !pipe.current) {
    leiste.classList.remove("hinweis-fremd");
    setzeText($("#rescan-text"), (danach || "").trim() || t("common.runningEllipsis"));
  } else if (scanIstAlleWallets() && Zustand.ansicht === "wallet" && Zustand.walletId) {
    // Der Lauf heißt „alle“, trifft aber genau diese Ansicht. „Nicht für
    // dieses Wallet“ wäre falsch und die Warnfarbe auch.
    leiste.classList.remove("hinweis-fremd");
    setzeText(
      $("#rescan-text"),
      t("wallet.allWalletsScanStatus", { art, schritt, danach }),
    );
  } else if (scanBetrifftDieseAnsicht()) {
    // Das Wallet ist schon gewählt — den Namen nicht noch einmal nennen.
    leiste.classList.remove("hinweis-fremd");
    setzeText($("#rescan-text"), `${art} · ${schritt}${danach}`);
  } else {
    leiste.classList.add("hinweis-fremd");
    setzeText(
      $("#rescan-text"),
      name
        ? t("ui.hard.a7e393ac49", { name, art, schritt, danach })
        : `${art} · ${schritt}${danach}`,
    );
  }
  setzeWalletScanGesperrt();
}

function nimmJobLog(job) {
  if (!Zustand.scanLogStand) {
    Zustand.scanLogStand = { index: 0, knoten: [], texte: [] };
  }
  // scanLogIndex bleibt Spiegel von stand.index (ältere Aufrufer/Reset).
  Zustand.scanLogStand.index = Zustand.scanLogIndex || 0;
  nimmLogZeilen(job, Zustand.scanLogStand, scanWalletName());
  Zustand.scanLogIndex = Zustand.scanLogStand.index;
}

/** Job-Log in den Log-Bereich, mit eigenem Zähler — nicht den des Wallet-Scans. */
function nimmJobLogAb(job, stand, wallet) {
  nimmLogZeilen(job, stand, wallet);
}

function stelleScanAn(art) {
  if (!Zustand.walletId) return;
  const ziel = {
    id: Zustand.walletId,
    name: walletNameZu(Zustand.walletId),
    art,
  };
  if (schonGeplant(ziel)) {
    logZeile(
      `${scanArtName(art)}${scanZielAnhang(ziel)} läuft schon oder wartet.`,
      undefined,
      ziel.name,
    );
    setzeWalletScanGesperrt();
    return;
  }
  starteScanFuer(ziel);
}

/**
 * BIP-158-Startdatum fragen, wenn das Wallet kein First-seen hat und der
 * UTXO-Scan über Compact Filter laufen wird (oder dorthin fällt).
 *
 * Früher: nur wenn autoQuelle() === bip158. autoQuelle nimmt aber die erste
 * *konfigurierte* Quelle (z. B. eigenen Electrum-Host), auch wenn der nicht
 * erreichbar ist und der Scan real über P2P geht — dann fehlte der Dialog.
 */
function brauchtBip158Startdatum(walletId) {
  const wallet = (Zustand.config?.wallets || []).find((w) => w.id === walletId);
  if (!wallet || wallet.first_seen_height) return false;

  const liste = Zustand.config?.sources || [];
  const nach = {};
  for (const q of liste) nach[q.key] = q;

  const bip = nach.bip158;
  if (!bip || !bip.configured) return false;

  // Eigener Node wirklich verbunden → Gap-Scan ohne BIP-158-Geburtstag.
  for (const key of ["own_fulcrum", "own_core"]) {
    const q = nach[key];
    if (q && q.configured && q.reachable === true) return false;
  }
  return true;
}

function p2pScanStartHoehe() {
  const liste = Zustand.config?.sources || [];
  const bip = liste.find((q) => q && q.key === "bip158");
  const n = Number(bip && bip.start_height);
  if (!Number.isInteger(n) || n < 0) return 481824;
  return n;
}

function p2pScanGapLimit() {
  const liste = Zustand.config?.sources || [];
  const bip = liste.find((q) => q && q.key === "bip158");
  const n = Number(bip && bip.gap_limit);
  if (!Number.isInteger(n) || n < 1) return 100;
  return n > 10000 ? 10000 : n;
}

function scanDialogEnterBlur(feld) {
  return (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    e.stopPropagation();
    feld.blur();
  };
}

async function scanDialogDatumNachHoehe(datumFeld, hoeheFeld) {
  if (!datumFeld || !hoeheFeld || typeof p2pScanZeitUmrechnen !== "function") {
    return;
  }
  const roh = String(datumFeld.value || "").trim();
  if (!roh) return;
  if (datumFeld.dataset.savedValue === roh) return;
  Zustand._p2pDatumLauf = (Zustand._p2pDatumLauf || 0) + 1;
  const lauf = Zustand._p2pDatumLauf;
  datumFeld.disabled = true;
  try {
    const ergebnis = await p2pScanZeitUmrechnen({ datum: roh });
    if (lauf !== Zustand._p2pDatumLauf) return;
    const n = Number(ergebnis && ergebnis.height);
    if (!Number.isInteger(n) || n < 0) {
      meldung(t("sources.bip158DateInvalid"), "krit");
      return;
    }
    hoeheFeld.value = String(n);
    hoeheFeld.dataset.savedValue = String(n);
    if (typeof merkeP2pScanDatum === "function") merkeP2pScanDatum(n, roh);
    datumFeld.dataset.savedValue = roh;
  } catch (fehler) {
    meldung(fehler.message, "krit");
  } finally {
    if (datumFeld.isConnected) datumFeld.disabled = false;
  }
}

async function scanDialogHoeheNachDatum(hoeheFeld, datumFeld) {
  if (!hoeheFeld || !datumFeld || typeof p2pScanZeitUmrechnen !== "function") {
    return;
  }
  const roh = String(hoeheFeld.value || "").trim();
  if (!roh) return;
  const n = Number(roh);
  if (!Number.isFinite(n) || n < 0 || !Number.isInteger(n)) {
    meldung(t("sources.bip158StartInvalid"), "krit");
    return;
  }
  if (hoeheFeld.dataset.savedValue === String(n) && datumFeld.value) return;
  hoeheFeld.dataset.savedValue = String(n);
  try {
    const ergebnis = await p2pScanZeitUmrechnen({ hoehe: n });
    if (ergebnis && ergebnis.date) {
      if (typeof merkeP2pScanDatum === "function") {
        merkeP2pScanDatum(n, ergebnis.date);
      }
      datumFeld.value = ergebnis.date;
      datumFeld.dataset.savedValue = ergebnis.date;
    }
  } catch (_) { /* Höhe gilt trotzdem. */ }
}

async function vorschlagScanDatum() {
  const hoehe = p2pScanStartHoehe();
  const gap = p2pScanGapLimit();
  let datum = "";
  if (typeof p2pScanDatumCache === "function") {
    const cached = p2pScanDatumCache()[String(hoehe)];
    if (cached) datum = cached;
  }
  if (!datum && typeof p2pScanZeitUmrechnen === "function") {
    try {
      const ergebnis = await p2pScanZeitUmrechnen({ hoehe });
      if (ergebnis && ergebnis.date) {
        datum = ergebnis.date;
        if (typeof merkeP2pScanDatum === "function") {
          merkeP2pScanDatum(hoehe, datum);
        }
      }
    } catch (_) { /* Hinweis trägt die Höhe. */ }
  }
  return { datum, hoehe, gap };
}

async function frageScanDatum(wallet) {
  const dlg = $("#scan-datum-dialog");
  const datum = $("#scan-datum-feld");
  const hoehe = $("#scan-hoehe-feld");
  const gap = $("#scan-gap-feld");
  const hinweis = $("#scan-datum-hinweis");
  const ok = $("#scan-datum-ok");
  const abbruch = $("#scan-datum-abbruch");
  const vorschlag = await vorschlagScanDatum(wallet);
  const hoeheText = typeof formatZahl === "function"
    ? formatZahl(vorschlag.hoehe)
    : String(vorschlag.hoehe);
  return new Promise((resolve) => {
    hoehe.value = String(vorschlag.hoehe);
    hoehe.dataset.savedValue = String(vorschlag.hoehe);
    datum.value = vorschlag.datum || "";
    datum.dataset.savedValue = vorschlag.datum || "";
    if (!vorschlag.datum && typeof fuelleBip158DatumFeld === "function") {
      fuelleBip158DatumFeld(datum, vorschlag.hoehe);
    }
    gap.value = String(vorschlag.gap);
    gap.dataset.savedValue = String(vorschlag.gap);
    hinweis.textContent = t("dialog.scanDate.hintSource", { n: hoeheText });
    dlg.hidden = false;
    datum.focus();

    let geschlossen = false;
    let umrechnung = Promise.resolve();
    const onDatumBlur = () => {
      umrechnung = umrechnung.then(() => scanDialogDatumNachHoehe(datum, hoehe));
    };
    const onHoeheChange = () => {
      umrechnung = umrechnung.then(() => scanDialogHoeheNachDatum(hoehe, datum));
    };
    const onGapChange = () => {
      const roh = String(gap.value || "").trim();
      if (!roh) {
        gap.value = gap.dataset.savedValue || "100";
        return;
      }
      const n = Number(roh);
      if (!Number.isInteger(n) || n < 1 || n > 10000) {
        meldung(t("sources.bip158GapInvalid"), "krit");
        gap.value = gap.dataset.savedValue || "100";
        return;
      }
      gap.dataset.savedValue = String(n);
    };
    const onDatumEnter = scanDialogEnterBlur(datum);
    const onHoeheEnter = scanDialogEnterBlur(hoehe);
    const onGapEnter = scanDialogEnterBlur(gap);

    const fertig = (wert) => {
      if (geschlossen) return;
      geschlossen = true;
      ok.removeEventListener("click", onOk);
      abbruch.removeEventListener("click", onAbbruch);
      dlg.removeEventListener("keydown", onTaste);
      datum.removeEventListener("blur", onDatumBlur);
      datum.removeEventListener("keydown", onDatumEnter);
      hoehe.removeEventListener("change", onHoeheChange);
      hoehe.removeEventListener("keydown", onHoeheEnter);
      gap.removeEventListener("change", onGapChange);
      gap.removeEventListener("keydown", onGapEnter);
      dlg.hidden = true;
      resolve(wert);
    };
    const onOk = () => {
      umrechnung.then(() => {
        const hoeheN = Number(String(hoehe.value || "").trim());
        if (!Number.isInteger(hoeheN) || hoeheN < 0) {
          meldung(t("sources.bip158StartInvalid"), "krit");
          return;
        }
        const gapN = Number(String(gap.value || "").trim());
        if (!Number.isInteger(gapN) || gapN < 1 || gapN > 10000) {
          meldung(t("sources.bip158GapInvalid"), "krit");
          return;
        }
        fertig({
          datum: String(datum.value || "").trim(),
          hoehe: hoeheN,
          gap: gapN,
        });
      });
    };
    const onAbbruch = () => fertig(undefined);
    const onTaste = (ev) => {
      if (ev.key === "Escape") onAbbruch();
      if (ev.key === "Enter" && ev.target === ok) onOk();
    };
    datum.addEventListener("blur", onDatumBlur);
    datum.addEventListener("keydown", onDatumEnter);
    hoehe.addEventListener("change", onHoeheChange);
    hoehe.addEventListener("keydown", onHoeheEnter);
    gap.addEventListener("change", onGapChange);
    gap.addEventListener("keydown", onGapEnter);
    ok.addEventListener("click", onOk);
    abbruch.addEventListener("click", onAbbruch);
    dlg.addEventListener("keydown", onTaste);
  });
}

/**
 * Nach neuem Wallet: UTXO-Scan / Verlauf / manuell.
 * @returns {Promise<"utxo"|"verlauf"|"manuell">}
 */
function frageWalletScanWahl(wallet) {
  return new Promise((resolve) => {
    const dlg = $("#wallet-scan-wahl");
    const titel = $("#wallet-scan-wahl-titel");
    const text = $("#wallet-scan-wahl-text");
    const utxo = $("#wallet-scan-utxo");
    const verlauf = $("#wallet-scan-verlauf");
    const manuell = $("#wallet-scan-manuell");
    const name = (wallet && wallet.name) || "Wallet";
    titel.textContent = t("dialog.walletScan.titleNamed", { name });
    text.textContent = t("dialog.walletScan.body");
    dlg.hidden = false;
    utxo.focus();

    const fertig = (wahl) => {
      utxo.removeEventListener("click", onUtxo);
      verlauf.removeEventListener("click", onVerlauf);
      manuell.removeEventListener("click", onManuell);
      dlg.removeEventListener("keydown", onTaste);
      dlg.hidden = true;
      resolve(wahl);
    };
    const onUtxo = () => fertig("utxo");
    const onVerlauf = () => fertig("verlauf");
    const onManuell = () => fertig("manuell");
    const onTaste = (ev) => {
      if (ev.key === "Escape") {
        ev.preventDefault();
        onManuell();
      }
      if (ev.key === "Enter") {
        ev.preventDefault();
        onUtxo();
      }
    };
    utxo.addEventListener("click", onUtxo);
    verlauf.addEventListener("click", onVerlauf);
    manuell.addEventListener("click", onManuell);
    dlg.addEventListener("keydown", onTaste);
  });
}

async function nachNeuemWalletScannen(neuWallets) {
  if (!neuWallets || !neuWallets.length) return;
  for (const wallet of neuWallets) {
    const wahl = await frageWalletScanWahl(wallet);
    if (wahl === "utxo" || wahl === "verlauf") {
      await starteScanFuer({
        id: wallet.id,
        name: wallet.name,
        art: wahl,
      });
    } else {
      meldung(
        `„${wallet.name}“ gespeichert. Scans später in der Wallet-Ansicht.`,
        "gut",
      );
    }
  }
}

function starteRescan() {
  stelleScanAn("utxo");
}

function starteVerlaufsscan() {
  stelleScanAn("verlauf");
}

/** Alle Wallets: ein Lauf. P2P nur gemeinsam, sonst der schnellste Bestandsweg. */
async function starteUtxosAlle() {
  const ziel = {
    id: ALLE_WALLETS_SCAN_ID,
    name: t("wallet.allWalletsName"),
    art: "utxo",
  };
  if (schonGeplant(ziel)) {
    logZeile(t("nav.jobAlreadyRunning"), undefined, ziel.name);
    setzeWalletScanGesperrt();
    return;
  }
  logZeile(t("wallet.allWalletsUtxosStarted"), undefined, ziel.name);
  const knopf = $("#utxos-alle-knopf");
  if (knopf) knopf.disabled = true;
  try {
    const job = await api("/jobs/rescan-alle", { methode: "POST", daten: {} });
    if (job.queue_status === "queued" || job.status === "queued") {
      logZeile(
        `${t("wallet.allWalletsName")} in die Warteschlange.`,
        undefined,
        ziel.name,
      );
      await ladeJobsNav();
      setzeWalletScanGesperrt();
      return;
    }
    bindeWalletScanJob(job, ziel);
    logZeile(
      "Browser darf geschlossen werden — Server und Scan laufen im Terminal weiter.",
      undefined,
      ziel.name,
    );
    await ladeJobsNav();
  } catch (fehler) {
    if (fehler && fehler.status === 409) {
      logZeile(fehler.message || t("nav.jobAlreadyRunning"), true, ziel.name);
      setzeWalletScanGesperrt();
      await ladeJobsNav();
      return;
    }
    if (knopf) knopf.disabled = false;
    logZeile(fehler.message || String(fehler), true, ziel.name);
    beendeRescan("", true);
  }
}

/** Inkrementell bis Chain-Tip — kein Fullscan (anders als UTXO-Scan). */
async function starteTipSync() {
  const wid = Zustand.walletId;
  if (!wid) return;
  const wallet = (Zustand.config?.wallets || []).find((w) => w.id === wid);
  if (!wallet || !wallet.has_cache) {
    meldung(t("wallet.tipSyncNeedCache"), "warn");
    return;
  }
  if (walletSyncLaeuftFuer(wid)) {
    meldung(t("nav.jobAlreadyRunning"), "warn");
    return;
  }
  const knopf = $("#tip-sync-knopf");
  if (knopf) knopf.disabled = true;
  logZeile(
    t("wallet.tipSyncStarted", { name: wallet.name || wid }),
    undefined,
    wallet.name,
  );
  try {
    const antwort = await api("/jobs/wallet-sync", {
      methode: "POST",
      daten: { wallet_id: wid },
    });
    const jobId = antwort.job_id || antwort.job?.id;
    if (Zustand.config) {
      Zustand.config.wallet_sync_job_id = jobId;
    }
    folgeWalletSyncJob(jobId, antwort.job || { meta: { wallet_ids: [wid] } });
    stoesseEmpfangScanPuls();
    await ladeJobsNav();
    setzeWalletScanGesperrt();
    zeichneNav();
  } catch (fehler) {
    meldung(fehler.message || String(fehler), "krit");
    logZeile(fehler.message || String(fehler), true, wallet.name);
    setzeWalletScanGesperrt();
  }
}

async function starteScanFuer(ziel) {
  if (
    ziel.art === "verlauf"
    && typeof electrumSpurBlockiert === "function"
    && electrumSpurBlockiert()
  ) {
    return;
  }
  if (ziel.art === "utxo" && brauchtBip158Startdatum(ziel.id)) {
    const wallet = (Zustand.config?.wallets || []).find((w) => w.id === ziel.id);
    const wahl = await frageScanDatum(wallet);
    if (wahl === undefined) return;
    if (wahl) {
      ziel.scan_ab = wahl.datum || "";
      ziel.start_height = wahl.hoehe;
      ziel.gap_limit = wahl.gap;
    }
  }

  if (schonGeplant(ziel)) {
    logZeile(
      `${scanArtName(ziel.art)}${scanZielAnhang(ziel)} läuft schon oder wartet.`,
      undefined,
      ziel.name,
    );
    setzeWalletScanGesperrt();
    return;
  }

  logZeile(
    `Starte ${scanArtName(ziel.art)}${scanZielAnhang(ziel)}…`,
    undefined,
    ziel.name,
  );
  if (ziel.scan_ab) {
    logZeile(
      `BIP-158 nicht vor ${ziel.scan_ab.split("-").reverse().join(".")}.`,
      undefined,
      ziel.name,
    );
  } else if (ziel.start_height != null) {
    const hoeheText = typeof formatZahl === "function"
      ? formatZahl(ziel.start_height)
      : String(ziel.start_height);
    logZeile(`BIP-158 ab Block ${hoeheText}.`, undefined, ziel.name);
  }

  try {
    const job = ziel.art === "verlauf"
      ? await api("/verlauf", { methode: "POST", daten: { wallet_id: ziel.id } })
      : await api("/jobs/rescan", {
          methode: "POST",
          daten: {
            wallet_id: ziel.id,
            scan_ab: ziel.scan_ab || "",
            start_height: ziel.start_height,
            gap_limit: ziel.gap_limit,
          },
        });

    if (job.queue_status === "queued" || job.status === "queued") {
      logZeile(
        `${scanArtName(ziel.art)}${scanZielAnhang(ziel)} in die Warteschlange.`,
        undefined,
        ziel.name,
      );
      await ladeJobsNav();
      return;
    }

    bindeWalletScanJob(job, ziel);
    logZeile(
      "Browser darf geschlossen werden — Server und Scan laufen im Terminal weiter.",
      undefined,
      ziel.name,
    );
    await ladeJobsNav();
  } catch (fehler) {
    if (fehler && fehler.status === 409) {
      logZeile(fehler.message || t("nav.jobAlreadyRunning"), true, ziel.name);
      setzeWalletScanGesperrt();
      await ladeJobsNav();
      return;
    }
    beendeRescan(`${scanArtName(ziel.art)} fehlgeschlagen: ${fehler.message}`, true);
  }
}

function bindeWalletScanJob(job, ziel) {
  Zustand.scanWalletId = ziel.id;
  Zustand.scanWalletName = ziel.name || walletNameZu(ziel.id);
  Zustand.scanArt = ziel.art;
  Zustand.scanUtxoZahl = null;
  Zustand.scanUtxoJeWallet = {};
  merkeScanFundJob(job.id);
  Zustand.scanRefreshUm = 0;
  Zustand.scanRefreshLaeuft = false;
  Zustand.scanLogIndex = 0;
  Zustand.scanLogStand = { index: 0, knoten: [], texte: [] };
  // Pending-Baseline neu: Scan-Ende/Refresh darf kein „In steigt“-Konfetti
  // für schon vorhandene Mempool-Txs auslösen.
  if (ziel.id) {
    Zustand.pendingByWallet[ziel.id] = { in: 0, out: 0, seen: false };
  }
  Zustand.rescanJob = job.id;
  nimmJobLog(job);
  aktualisiereScanAnzeige(job.message || "wird gestartet…");
  zeichneNav();
  // Empfangs-Pane: Herzschlag, wenn dieses Wallet gescannt wird oder der
  // UTXO-Lauf alle Wallets läuft (Lern-QR weichen).
  const pulsWallet = Zustand.walletId === ziel.id
    ? ziel.id
    : (String(ziel.id) === ALLE_WALLETS_SCAN_ID ? Zustand.walletId : "");
  if (pulsWallet) {
    Zustand.lernThema = null;
    EmpfangPuls.stop();
    ladeEmpfang(pulsWallet).catch(() => {});
  }
  if (Zustand.rescanTimer) clearInterval(Zustand.rescanTimer);
  Zustand.rescanTimer = setInterval(pruefeWalletScan, 900);
}

/** Während UTXO-Scan: Cache-Zwischenstand höchstens alle ~2,5 s in die GUI. */
const SCAN_REFRESH_MS = 2500;

/**
 * Neuer Scan: schon gefeierte UTXOs vergessen.
 * Derselbe Job (Nav hängt sich erneut an) behält die Menge.
 */
function merkeScanFundJob(jobId) {
  const id = String(jobId || "");
  if (!id || Zustand.scanFundJobId === id) return;
  Zustand.scanFundJobId = id;
  Zustand.scanFundKeys = new Set();
}

/**
 * Jeder in diesem Scan neu gefundene UTXO spielt seinen eigenen Ka-Ching,
 * auch wenn er nicht zum gerade offenen Wallet gehört.
 * Mempool-Ka-Ching bleibt davon unberührt und gilt weiter nur fürs offene Wallet.
 * Mehrere Funde in einem Poll (Electrs liefert den Stand auf einmal) laufen
 * nacheinander, sonst ersetzt das zweite Konfetti das erste.
 */
function spieleScanFunde(job) {
  const liste = job && job.result && job.result.entdeckt;
  if (!Array.isArray(liste)) return;
  merkeScanFundJob(job && (job.id || job.job_id));
  if (!Zustand.scanFundKeys) Zustand.scanFundKeys = new Set();
  if (!Zustand.scanKaChing) Zustand.scanKaChing = [];
  for (const fund of liste) {
    if (!fund || !fund.key) continue;
    const key = String(fund.key);
    if (Zustand.scanFundKeys.has(key)) continue;
    Zustand.scanFundKeys.add(key);
    const sats = Number(fund.value_sats);
    Zustand.scanKaChing.push(Number.isFinite(sats) ? sats : undefined);
  }
  pumpeScanKaChing();
}

function pumpeScanKaChing() {
  if (Zustand.scanKaChingLaeuft) return;
  const warteschlange = Zustand.scanKaChing || [];
  if (!warteschlange.length) return;
  if (typeof EmpfangPuls === "undefined" || !EmpfangPuls.flashIncoming) {
    Zustand.scanKaChing = [];
    return;
  }
  const sats = warteschlange.shift();
  Zustand.scanKaChingLaeuft = true;
  const scanLaeuft = typeof empfangScanLaeuftFuer === "function"
    && empfangScanLaeuftFuer(Zustand.walletId || "");
  EmpfangPuls.flashIncoming(Zustand.walletId || "", sats, {
    halteDanach: warteschlange.length > 0 || scanLaeuft,
    onDone: () => {
      Zustand.scanKaChingLaeuft = false;
      pumpeScanKaChing();
    },
  });
}

async function erfrischeScanZwischenstand(scanId, utxoZahl) {
  if (Zustand.scanRefreshLaeuft) return;
  const vorher = Zustand.scanUtxoZahl;
  const gestiegen = utxoZahl != null && (vorher == null || utxoZahl > vorher);
  if (!gestiegen && vorher != null) return;
  const jetzt = Date.now();
  if (jetzt - Zustand.scanRefreshUm < SCAN_REFRESH_MS && vorher != null) return;

  Zustand.scanRefreshLaeuft = true;
  Zustand.scanRefreshUm = jetzt;
  if (utxoZahl != null) Zustand.scanUtxoZahl = utxoZahl;
  try {
    await ladeConfig();
    if (scanTrifftOffeneWallet(scanId)) {
      await zeigeWallet(Zustand.walletId);
    } else if (
      Zustand.ansicht === "steuerjahr"
      && typeof ladeSteuerjahr === "function"
    ) {
      // Dotplot liest den UTXO-Cache. Der Sammelscan schreibt ihn je Block;
      // ohne diesen Zug bliebe der Plot leer, bis man die Ansicht neu öffnet.
      zeichneNav();
      await ladeSteuerjahr({ fensterBehalten: true });
    } else {
      zeichneNav();
    }
  } catch (_) {
    zeichneNav();
  } finally {
    Zustand.scanRefreshLaeuft = false;
  }
}

/**
 * Mempool-Pending → QR-Animation — nur für das *aktuell gewählte* Wallet.
 *
 * Konfetti **nur** wenn ``pending_receive`` steigt (neue TxIN im Mempool).
 * Nicht bei UTXO-Scan, Cache-Aufbau oder Empfangsadress-Sprung allein.
 *
 * Während Tip-Sync/Scan ist ``empfangScanLaeuftFuer`` true — dann merken wir
 * den Incoming und spielen Ka-Ching nach Sync-Ende nach (sonst: QR springt,
 * Konfetti fehlt).
 *
 * * In → Konfetti
 * * In+Out gleichzeitig (Self) → nur Konfetti
 * * internOut: Spend an eigenes Wallet → Konfetti
 * * sonst Out → OH NO!
 */
function merkeQueuedIncomingFlash(walletId) {
  if (!walletId) return;
  Zustand._queuedIncomingFlash = { walletId: String(walletId), um: Date.now() };
}

function holeQueuedIncomingFlash(walletId) {
  const q = Zustand._queuedIncomingFlash;
  if (!q || String(q.walletId) !== String(walletId)) return null;
  if (Date.now() - (q.um || 0) > 120000) {
    Zustand._queuedIncomingFlash = null;
    return null;
  }
  Zustand._queuedIncomingFlash = null;
  return q;
}

/**
 * Empfangs-Index ist weitergesprungen (Adresse benutzt) → Wallet-UTXOs inkl.
 * Mempool-Pending neu laden. Gedrosselt, damit Polls nicht fluten.
 */
function frischeWalletNachEmpfangSprung(walletId) {
  if (!walletId || Zustand.walletId !== walletId) return;
  if (Zustand.ansicht !== "wallet") return;
  if (typeof empfangScanLaeuftFuer === "function" && empfangScanLaeuftFuer(walletId)) {
    return;
  }
  const jetzt = Date.now();
  if (
    Zustand._lastEmpfangSprungRefreshUm
    && jetzt - Zustand._lastEmpfangSprungRefreshUm < 2500
  ) {
    return;
  }
  Zustand._lastEmpfangSprungRefreshUm = jetzt;
  // zeigeWallet: zweiter Request mit Mempool — Pending sichtbar.
  // Empfang nicht erneut anstoßen (ohneEmpfang), sonst QR-Loop / Animation-Kill.
  Promise.resolve(zeigeWallet(walletId, { ohneEmpfang: true })).catch(() => {});
}

/**
 * Mempool/History hat die gezeigte Adresse benutzt.
 * 1) Alter QR bleibt · 2) Konfetti · 3) Wallet-Update · 4) neuer QR nach Animation.
 */
function starteEmpfangSprungMitKonfetti(walletId, neueDaten, alterEmpfang) {
  // Schon in Konfetti: nur neueren Empfangsstand merken.
  if (Zustand._empfangSprungInArbeit === String(walletId)) {
    Zustand._pendingEmpfangNachKonfetti = {
      walletId: String(walletId),
      daten: neueDaten,
    };
    return neueDaten;
  }
  Zustand._pendingEmpfangNachKonfetti = { walletId: String(walletId), daten: neueDaten };
  Zustand._empfangSprungInArbeit = String(walletId);

  // Alten QR behalten (nicht neueDaten speichern/zeichnen).
  if (alterEmpfang && alterEmpfang.address) {
    Zustand.empfangByWallet[walletId] = alterEmpfang;
    Zustand.empfang = alterEmpfang;
    if (!empfangSonderAtemLaeuft()) {
      zeichneEmpfang(alterEmpfang, { zahlung: false });
    }
  }

  frischeWalletNachEmpfangSprung(walletId);

  const zeigeNeuenQr = () => {
    const pending = Zustand._pendingEmpfangNachKonfetti;
    Zustand._pendingEmpfangNachKonfetti = null;
    Zustand._empfangSprungInArbeit = null;
    if (!pending || String(pending.walletId) !== String(Zustand.walletId)) return;
    Zustand.empfangByWallet[pending.walletId] = pending.daten;
    Zustand.empfang = pending.daten;
    zeichneEmpfang(pending.daten, { zahlung: false });
  };

  const jetzt = Date.now();
  if (
    Zustand._lastIncomingFlashUm
    && jetzt - Zustand._lastIncomingFlashUm <= 4000
  ) {
    // Debounce: kein zweites Konfetti — neuen QR trotzdem nachziehen.
    zeigeNeuenQr();
    return neueDaten;
  }
  Zustand._lastIncomingFlashUm = jetzt;
  Zustand._queuedIncomingFlash = null;
  EmpfangPuls.flashIncoming(walletId, undefined, {
    halteDanach: false,
    onDone: zeigeNeuenQr,
  });
  return neueDaten;
}

/** Nach Tip-Sync/Scan: gemerktes Mempool-Incoming als Ka-Ching nachholen. */
function spieleQueuedIncomingFlash(walletId) {
  if (!walletId || Zustand.walletId !== walletId) return false;
  if (Zustand._empfangSprungInArbeit === String(walletId)) return false;
  if (typeof empfangScanLaeuftFuer === "function" && empfangScanLaeuftFuer(walletId)) {
    return false;
  }
  if (!holeQueuedIncomingFlash(walletId)) return false;
  const jetzt = Date.now();
  if (
    Zustand._lastIncomingFlashUm
    && jetzt - Zustand._lastIncomingFlashUm <= 4000
  ) {
    return false;
  }
  Zustand._lastIncomingFlashUm = jetzt;
  EmpfangPuls.flashIncoming(walletId, undefined, {
    halteDanach: false,
    onDone: () => {
      if (Zustand.walletId !== walletId) return;
      const pending = Zustand._pendingEmpfangNachKonfetti;
      if (pending && String(pending.walletId) === String(walletId)) {
        Zustand._pendingEmpfangNachKonfetti = null;
        Zustand.empfangByWallet[walletId] = pending.daten;
        Zustand.empfang = pending.daten;
        zeichneEmpfang(pending.daten, { zahlung: false });
        return;
      }
      ladeEmpfang(walletId, { still: true }).catch(() => {});
    },
  });
  return true;
}

function meldePendingAenderung(walletId, pendIn, pendOut, { internOut = false } = {}) {
  if (!walletId) return;
  const prev = Zustand.pendingByWallet[walletId] || { in: 0, out: 0 };
  const neuIn = Number(pendIn) || 0;
  const neuOut = Number(pendOut) || 0;
  Zustand.pendingByWallet[walletId] = { in: neuIn, out: neuOut };
  // Baseline ohne Animation: erster Stand, Scan/Refresh, Wallet-Wechsel.
  // Nur *Anstieg* nach gesehenem Stand = echte neue Mempool-Tx.
  const scanLaeuft = typeof empfangScanLaeuftFuer === "function"
    && empfangScanLaeuftFuer(walletId);
  if (prev.seen && Zustand.walletId === walletId) {
    const inNeu = neuIn > prev.in;
    const outNeu = neuOut > prev.out;
    const jetzt = Date.now();
    const darfIncoming = () => {
      if (
        Zustand._lastIncomingFlashUm
        && jetzt - Zustand._lastIncomingFlashUm <= 4000
      ) {
        return false;
      }
      Zustand._lastIncomingFlashUm = jetzt;
      return true;
    };
    const starteIncoming = () => {
      if (scanLaeuft) {
        // Tip-Sync läuft oft parallel: QR wird geschärft, Konfetti sonst verschluckt.
        merkeQueuedIncomingFlash(walletId);
        return;
      }
      if (!darfIncoming()) return;
      EmpfangPuls.flashIncoming(walletId, undefined, {
        halteDanach: false,
        onDone: () => {
          // Nach Konfetti: nächste freie Adresse holen (ohne erneuten Flash).
          if (Zustand.walletId === walletId) {
            ladeEmpfang(walletId).catch(() => {});
          }
        },
      });
    };
    if (inNeu && outNeu) {
      // Self-Send im selben Wallet: nur Konfetti.
      starteIncoming();
    } else if (inNeu) {
      starteIncoming();
    } else if (outNeu) {
      if (internOut) {
        // Interner Transfer (z. B. Cash+Carry → Bitkey): nur Konfetti, kein OH NO.
        starteIncoming();
      } else if (!scanLaeuft) {
        EmpfangPuls.flashOhNo();
      }
    }
  }
  Zustand.pendingByWallet[walletId].seen = true;
}

async function pruefeWalletScan() {
  if (!Zustand.rescanJob) return;
  const art = scanArtName();
  const scanId = Zustand.scanWalletId;
  try {
    const job = await api(`/jobs/${Zustand.rescanJob}`);
    nimmJobLog(job);
    aktualisiereScanAnzeige(job.message);
    if (job.running) {
      if (Zustand.scanArt === "utxo") {
        spieleScanFunde(job);
        const zahl = job.result?.utxo_count;
        const je = job.result?.utxo_je_wallet;
        let jeAnders = false;
        if (je && typeof je === "object" && !Array.isArray(je)) {
          jeAnders = JSON.stringify(je) !== JSON.stringify(Zustand.scanUtxoJeWallet || {});
          Zustand.scanUtxoJeWallet = je;
        }
        if (typeof zahl === "number") {
          await erfrischeScanZwischenstand(scanId, zahl);
        }
        if (jeAnders) zeichneNav();
        if (Array.isArray(job.result?.neu) && typeof zeichneScanPunkte === "function") {
          zeichneScanPunkte(job.result.neu);
        }
      }
      return;
    }

    // Letzter Stand: Electrs meldet die Funde oft erst ganz am Ende.
    if (Zustand.scanArt === "utxo") spieleScanFunde(job);

    if (job.status === "done") {
      beendeRescan("");
      Zustand.traceListe = null;
      pagerCachesVerwerfen();
      await ladeConfig();
      if (scanTrifftOffeneWallet(scanId)) {
        await zeigeWallet(Zustand.walletId);
      } else if (
        Zustand.ansicht === "steuerjahr"
        && typeof ladeSteuerjahr === "function"
      ) {
        zeichneNav();
        await ladeSteuerjahr({ fensterBehalten: true });
      } else {
        zeichneNav();
      }
      await ladeJobsNav();
    } else if (job.status === "cancelled") {
      // Abbruch: Zwischenstand bleibt im Cache — Liste einmal nachziehen.
      beendeRescan(`${art} abgebrochen.`, false);
      await erfrischeWalletNachScan(scanId);
      await ladeJobsNav();
    } else {
      // Fehler: Zwischenstand trotzdem zeigen, Meldung ins Log.
      const meldung = job.error || `${art} fehlgeschlagen.`;
      const name = Zustand.scanWalletName;
      beendeRescan(meldung, true);
      logZeile(meldung, true, name || undefined);
      await erfrischeWalletNachScan(scanId);
      await ladeJobsNav();
    }
  } catch (fehler) {
    beendeRescan(fehler.message, true);
    await ladeJobsNav();
  }
}

async function erfrischeWalletNachScan(scanId) {
  try {
    await ladeConfig();
    if (scanTrifftOffeneWallet(scanId)) {
      await zeigeWallet(Zustand.walletId);
    } else {
      zeichneNav();
    }
  } catch (_) {
    zeichneNav();
  }
}

function beendeRescan(_meldung, _istFehler = false) {
  clearInterval(Zustand.rescanTimer);
  Zustand.rescanTimer = null;
  const scanId = Zustand.scanWalletId;
  Zustand.rescanJob = null;
  Zustand.scanArt = null;
  Zustand.scanWalletId = null;
  Zustand.scanWalletName = "";
  Zustand.scanSchritt = "";
  Zustand.scanUtxoZahl = null;
  Zustand.scanUtxoJeWallet = {};
  Zustand.scanRefreshUm = 0;
  Zustand.scanRefreshLaeuft = false;
  if (scanId) {
    Zustand.pendingByWallet[scanId] = { in: 0, out: 0, seen: false };
  }
  EmpfangPuls.stop();
  const leiste = $("#rescan-lauf");
  const pipe = scanPipeline();
  if (leiste && !pipe.current && !(pipe.queued || []).length) {
    leiste.hidden = true;
    leiste.classList.remove("hinweis-fremd");
  }
  setzeWalletScanGesperrt();
  // Wallet-Inhalt kommt vom Cache-Zwischenstand (Caller refreshed) —
  // hier keine Leer-Meldung mehr, die gefundene UTXOs verdecken würde.
  zeichneNav();
  const offen = Zustand.walletId;
  const pulsEnde = scanId && offen && (
    String(scanId) === String(offen)
    || String(scanId) === ALLE_WALLETS_SCAN_ID
  );
  if (pulsEnde && !Zustand.lernThema) {
    ladeEmpfang(offen).catch(() => {});
  }
}

/* --- zeigeMultisig --- */
/**
 * Stellt eine Multisig-Wallet schreibgeschützt dar.
 *
 * Anlegen und Ändern geschieht in der .env — hier fehlt der Editor für
 * Cosigner und Schwellwert. Sichtbar sein muss sie trotzdem: Sonst wüsste
 * niemand, dass sie konfiguriert ist, und ein Speichern sähe aus, als hätte
 * die Oberfläche sie verloren.
 */
function zeigeMultisig(zeile, wallet, typWahl, ergebnisFeld) {
  typWahl.disabled = true;
  typWahl.title = t("ui.hard.dff0e41104");
  const pruefen = zeile.querySelector(".pruefen");
  if (pruefen) pruefen.disabled = true;

  const xpubFeld = zeile.querySelector(".xpub-anzeige");
  if (xpubFeld) {
    xpubFeld.textContent =
      `${t("wallets.thresholdOf", { m: wallet.threshold ?? "?", n: wallet.cosigner_count })} · ` +
      (wallet.xpubs_masked || []).join(", ");
  }

  if (ergebnisFeld) {
    ergebnisFeld.textContent =
      "Multisig: gespeichert und hier sichtbar. Bestände und Herkunft werden " +
      "dafür noch nicht ermittelt.";
  }
}

/* --- wallet-verwaltung-cache --- */
function zeichneWalletVerwaltung() {
  const liste = $("#wallet-liste");
  if (!liste) return;
  liste.replaceChildren();

  const vorlage = $("#vorlage-wallet");
  Zustand.entwurf.forEach((wallet, index) => {
    const fragment = vorlage.content.cloneNode(true);
    const zeile = fragment.querySelector(".wallet-zeile");

    const name = zeile.querySelector(".wallet-name");
    name.value = wallet.name;
    const haken = zeile.querySelector(".name-uebernehmen");
    const aktualisiereKnopf = () => {
      if (haken) haken.disabled = !walletZeileGeaendert(wallet);
    };
    name.addEventListener("input", () => {
      wallet.name = name.value;
      aktualisiereKnopf();
    });
    name.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && walletZeileGeaendert(wallet)) {
        e.preventDefault();
        speichereWallets(false);
      }
    });
    if (haken) {
      haken.addEventListener("click", () => speichereWallets(false));
      aktualisiereKnopf();
    }

    zeile.querySelector(".prefix-marker").textContent = wallet.prefix || "?";

    const cache = zeile.querySelector(".cache-pille");
    if (wallet.is_new) {
      cache.className = "pille pille-warn";
      cache.textContent = t("wallets.newBadge");
    } else if (wallet.export_import === "complete") {
      // Sparrow/Wasabi: alle Export-Adressen zugeordnet.
      cache.className = "pille pille-gut";
      cache.textContent = t("wallets.importedOk");
      const teile = [
        t("wallets.importedOkTitle"),
        Number(wallet.utxo_count) > 0 ? `${wallet.utxo_count} UTXO` : "",
        Number(wallet.export_verlauf_n) > 0
          ? `${wallet.export_verlauf_n} Tx`
          : "",
        walletAlter(wallet),
      ];
      cache.title = teile.filter(Boolean).join(" · ");
    } else if (wallet.export_import === "partial") {
      // Sparrow/Wasabi: noch Einträge ohne Adresse.
      cache.className = "pille pille-warn";
      cache.textContent = t("wallets.importedPartial");
      cache.title = t("wallets.importedPartialTitle", {
        ohne: wallet.export_ohne_adresse || 0,
        n: wallet.export_verlauf_n || 0,
      });
    } else if (wallet.has_cache) {
      cache.className = "pille pille-gut";
      const hinweis = cacheHinweis(wallet);
      const nUtxo = Number(wallet.utxo_count) || 0;
      cache.textContent = hinweis || (nUtxo ? `${nUtxo} UTXO` : t("wallets.importedOk"));
      cache.title = [hinweis, walletAlter(wallet)].filter(Boolean).join(" · ");
    } else {
      cache.className = "pille pille-warn";
      cache.textContent = t("wallet.noCache");
    }

    zeile.querySelector(".xpub-anzeige").textContent =
      wallet.is_new ? wallet.xpub : wallet.xpub_masked;

    const typ = zeile.querySelector(".typ-wahl");
    for (const eintrag of Zustand.config.script_types) {
      const option = document.createElement("option");
      option.value = eintrag.value;
      option.textContent = scriptTypLabel(eintrag.value, eintrag.label);
      typ.append(option);
    }
    typ.value = wallet.script_type;
    typ.addEventListener("change", () => {
      wallet.script_type = typ.value;
      aktualisiereKnopf();
    });

    const tiefe = zeile.querySelector(".tiefe-wahl");
    tiefe.value = wallet.max_addresses;
    tiefe.addEventListener("change", () => {
      wallet.max_addresses = Math.max(2, parseInt(tiefe.value, 10) || 50);
      tiefe.value = wallet.max_addresses;
      aktualisiereKnopf();
    });

    const nurLesen = zeile.querySelector(".read-only-wahl");
    if (nurLesen) {
      nurLesen.checked = Boolean(wallet.read_only);
      nurLesen.addEventListener("change", () => {
        wallet.read_only = Boolean(nurLesen.checked);
        aktualisiereKnopf();
      });
    }

    const ergebnisFeld = zeile.querySelector(".probe-ergebnis");
    zeile.querySelector(".pruefen").addEventListener("click", (ereignis) => {
      pruefeSkripttyp(wallet, ergebnisFeld, ereignis.currentTarget);
    });

    // Multisig lässt sich hier nicht bearbeiten: Cosigner, Schwellwert und
    // Skripttyp stehen in der .env. Änderbar sind Name und Scan-Tiefe; alles
    // andere wird angezeigt und unverändert zurückgeschickt.
    if (wallet.is_multisig) {
      zeigeMultisig(zeile, wallet, typ, ergebnisFeld);
    }

    zeile.querySelector(".entfernen").addEventListener("click", () => {
      const nameHint = wallet.name || wallet.xpub_masked || t("wallets.thisWallet");
      const ok = window.confirm(
        t("wallets.confirmRemove", { name: nameHint }),
      );
      if (!ok) return;
      Zustand.entwurf.splice(index, 1);
      // Name merken — speichereWallets loggt „Lösche …“ / „Löschen beendet“.
      speichereWallets(false, false, null, [nameHint]);
    });

    liste.append(fragment);
  });
  if (window.SatSageI18n) window.SatSageI18n.applyDom(liste);
  ladeGefahrWallets();

  if (Zustand.entwurf.length === 0) {
    const leer = document.createElement("div");
    leer.className = "wallet-zeile";
    leer.style.color = "var(--blass)";
    leer.textContent = t("wallets.emptyList");
    liste.append(leer);
  }

  setzeText(
    $("#wallet-anzahl"),
    t("wallets.keyCountOrder", { count: Zustand.entwurf.length })
  );
  setzeEnvPfad(Zustand.config?.env_path);
  ladeUnreferenziertenCache();
  ladeCacheDashboard();
}

function setzeZeileAktualisieren(zeile, wallet) {
  if (!zeile || !zeile.querySelector) return;
  const knopf = zeile.querySelector(".name-uebernehmen");
  if (knopf) knopf.disabled = !walletZeileGeaendert(wallet);
}

/**
 * Zeile über „Speichern“: Cache von Wallets, die nicht mehr in der .env stehen.
 * Nur sichtbar, wenn es wirklich etwas zu löschen gibt — Aufräumen, kein Danger.
 */
async function ladeUnreferenziertenCache() {
  const kasten = $("#cache-unreferenziert");
  if (!kasten) return;
  try {
    const stand = await api("/cache/unreferenziert");
    zeichneUnreferenziertenCache(stand);
  } catch (_) {
    kasten.hidden = true;
  }
}

function zeichneUnreferenziertenCache(stand) {
  const kasten = $("#cache-unreferenziert");
  const text = $("#cache-unreferenziert-text");
  const knopf = $("#cache-unreferenziert-loeschen");
  if (!kasten || !text || !knopf) return;

  const bytes = Number(stand?.bytes || 0);
  const dateien = Number(stand?.dateien || 0);
  if (!stand?.vorhanden || dateien <= 0 || bytes < 0) {
    kasten.hidden = true;
    return;
  }

  const mb = Number(stand.groesse_mb || 0);
  const mbText = Number.isFinite(mb)
    ? `${mb.toLocaleString(formatLocale(), {
        minimumFractionDigits: mb >= 0.1 || mb === 0 ? 1 : 3,
        maximumFractionDigits: 3,
      })} MB`
    : (stand.groesse_label || "0 MB");
  const n = Number(stand.kennungen || 0);
  const was = n === 1
    ? t("ui.hard.1ec1e4421a")
    : `${n || "?"} entfernten Wallets`;
  text.textContent =
    `Cache von ${was} liegt noch auf der Platte (${mbText}, ${dateien} Dateien) — ` +
    `die Oberfläche nutzt ihn nicht mehr.`;
  knopf.textContent = t("wallets.clearUnreferenced", { size: mbText });
  kasten.hidden = false;
}

async function loescheUnreferenziertenCache() {
  const knopf = $("#cache-unreferenziert-loeschen");
  if (knopf) knopf.disabled = true;
  try {
    const ergebnis = await api("/cache/unreferenziert", { methode: "DELETE" });
    const label = ergebnis.groesse_label || "0 MB";
    const n = ergebnis.dateien || 0;
    const text = n
      ? t("ui.hard.92f53adbad", { label, n })
      : t("ui.hard.0b2ff9302a");
    meldung(text, "gut");
    logZeile(text);
    zeichneUnreferenziertenCache({ vorhanden: false, dateien: 0, bytes: 0 });
    await ladeCacheDashboard();
  } catch (fehler) {
    meldung(t("ui.hard.2ce465fdb1", { msg: fehler.message }), "krit");
  } finally {
    if (knopf) knopf.disabled = false;
    await ladeUnreferenziertenCache();
  }
}

async function ladeCacheDashboard() {
  const karte = $("#cache-dashboard");
  if (!karte) return;
  const meldungEl = $("#cache-dash-meldung");
  try {
    const stand = await api("/cache/stats");
    zeichneCacheDashboard(stand);
    if (meldungEl) meldungEl.hidden = true;
  } catch (fehler) {
    if (meldungEl) {
      setzeText(meldungEl, t("wallets.cacheDashError", { error: fehler.message }));
      meldungEl.hidden = false;
    }
  }
}

function _cacheDashKachel(titel, wert, meta, ampel) {
  const kachel = document.createElement("div");
  kachel.className = "cache-dash-kachel";
  const tEl = document.createElement("div");
  tEl.className = "titel";
  tEl.textContent = titel;
  const wEl = document.createElement("div");
  wEl.className = "wert" + (ampel === "warn" || ampel === "krit" ? ` ${ampel}` : "");
  wEl.textContent = wert;
  kachel.append(tEl, wEl);
  if (meta) {
    const m = document.createElement("div");
    m.className = "meta";
    m.textContent = meta;
    kachel.append(m);
  }
  return kachel;
}

function zeichneCacheDashboard(stand) {
  const zusatz = $("#cache-dash-zusatz");
  const platte = $("#cache-dash-platte");
  const balken = $("#cache-dash-balken");
  const kacheln = $("#cache-dash-kacheln");
  const wallets = $("#cache-dash-wallets");
  if (!platte || !balken || !kacheln || !wallets) return;

  if (zusatz) {
    setzeText(zusatz, t("wallets.cacheDashSum", { size: stand.summe_label || "0 MB" }));
  }

  platte.replaceChildren();
  const ampel = document.createElement("span");
  const platteStand = stand.platte || {};
  ampel.className = `cache-dash-ampel ${platteStand.ampel || ""}`;
  const text = document.createElement("span");
  if (platteStand.free_bytes == null) {
    text.textContent = t("wallets.cacheDashDiskUnknown");
  } else {
    const pct = Math.round((Number(platteStand.free_ratio) || 0) * 1000) / 10;
    text.textContent = t("wallets.cacheDashDisk", {
      free: platteStand.free_label || "—",
      total: platteStand.total_label || "—",
      pct,
    });
  }
  platte.append(ampel, text);
  if (platteStand.write_blocked) {
    const warn = document.createElement("span");
    warn.className = "meta";
    warn.textContent = t("wallets.cacheDashDiskBlocked");
    platte.append(warn);
  }

  const utxoB = Number(stand.utxo_cache?.bytes || 0);
  const immB = Number(stand.immutable_cache?.bytes || 0);
  const sankB = Number(stand.sanctioned_cache?.bytes || 0);
  const sumB = Math.max(1, utxoB + immB + sankB);
  balken.replaceChildren();
  const segs = [
    ["seg-utxo", utxoB],
    ["seg-immutable", immB],
    ["seg-sanctioned", sankB],
  ];
  for (const [cls, bytes] of segs) {
    if (bytes <= 0) continue;
    const seg = document.createElement("span");
    seg.className = cls;
    seg.style.flex = String(bytes / sumB);
    seg.title = `${cls.replace("seg-", "")}: ${format_dateigroesse_client(bytes)}`;
    balken.append(seg);
  }

  const flatAmpel = stand.tx?.ampel || stand.utxo_ingress?.ampel || "gut";
  kacheln.replaceChildren(
    _cacheDashKachel(
      t("wallets.cacheDashTileUtxo"),
      stand.utxo_cache?.groesse_label || "0 MB",
      t("wallets.cacheDashFiles", { n: formatZahl(stand.utxo_cache?.dateien || 0) }),
    ),
    _cacheDashKachel(
      t("wallets.cacheDashTileImmutable"),
      stand.immutable_cache?.groesse_label || "0 MB",
      t("wallets.cacheDashFiles", { n: formatZahl(stand.immutable_cache?.dateien || 0) }),
    ),
    _cacheDashKachel(
      t("wallets.cacheDashTileTx"),
      stand.tx?.groesse_label || "0 MB",
      `${t("wallets.cacheDashFiles", { n: formatZahl(stand.tx?.dateien || 0) })} · ${t("wallets.cacheDashSchwelle", { n: formatZahl(stand.tx?.schwelle || 10000) })}`,
      flatAmpel,
    ),
    _cacheDashKachel(
      t("wallets.cacheDashTileIngress"),
      stand.utxo_ingress?.groesse_label || "0 MB",
      t("wallets.cacheDashFiles", { n: formatZahl(stand.utxo_ingress?.dateien || 0) }),
      flatAmpel,
    ),
    _cacheDashKachel(
      t("wallets.cacheDashTileHeaders"),
      stand.p2p_headers?.groesse_label || "0 MB",
      stand.p2p_headers?.tip != null
        ? t("wallets.cacheDashHeaderTip", { tip: formatZahl(stand.p2p_headers.tip) })
        : "—",
    ),
    _cacheDashKachel(
      t("wallets.cacheDashTileSanctions"),
      stand.sanctioned_cache?.groesse_label || "0 MB",
      t("wallets.cacheDashFiles", { n: formatZahl(stand.sanctioned_cache?.dateien || 0) }),
    ),
    _cacheDashKachel(
      t("wallets.cacheDashTileExternal"),
      stand.external_addresses?.groesse_label || "0 MB",
      stand.external_addresses?.vorhanden ? "JSON" : "—",
    ),
    _cacheDashKachel(
      t("wallets.cacheDashTilePrice"),
      stand.btc_price?.groesse_label || "0 MB",
      t("wallets.cacheDashFiles", { n: formatZahl(stand.btc_price?.dateien || 0) }),
    ),
  );

  wallets.replaceChildren();
  const liste = Array.isArray(stand.wallets) ? stand.wallets : [];
  if (liste.length === 0) {
    const leer = document.createElement("p");
    leer.className = "meta";
    leer.textContent = t("wallets.cacheDashEmpty");
    wallets.append(leer);
    return;
  }

  const tabelle = document.createElement("table");
  const kopf = document.createElement("tr");
  const spalten = [
    ["wallets.cacheDashColWallet", false],
    ["wallets.cacheDashColUtxo", true],
    ["wallets.cacheDashColSats", true],
    ["wallets.cacheDashColTip", true],
    ["wallets.cacheDashColGap", true],
    ["wallets.cacheDashColVerlauf", true],
    ["wallets.cacheDashColHerkunft", true],
    ["wallets.cacheDashColSize", true],
  ];
  for (const [key, zahl] of spalten) {
    const th = document.createElement("th");
    if (zahl) th.className = "zahl";
    th.textContent = t(key);
    kopf.append(th);
  }
  tabelle.append(kopf);

  for (const w of liste) {
    const zeile = document.createElement("tr");
    const name = document.createElement("td");
    name.textContent = w.wallet_name || w.wallet_id || "—";
    zeile.append(name);

    const zelle = (text, zahl = true) => {
      const td = document.createElement("td");
      if (zahl) td.className = "zahl mono";
      td.textContent = text;
      zeile.append(td);
    };

    zelle(formatZahl(w.utxo_count || 0));
    zelle(formatSats(w.total_sats || 0));
    if (w.tip_lag == null) zelle("—");
    else if (Number(w.tip_lag) <= 0) zelle(t("wallets.cacheDashLagOk"));
    else zelle(t("wallets.cacheDashLag", { n: formatZahl(w.tip_lag) }));

    if (w.scan_end_index == null || !w.max_addresses) zelle("—");
    else zelle(`${formatZahl(w.scan_end_index)}/${formatZahl(w.max_addresses)}`);

    zelle(formatZahl(w.verlauf_count || 0));

    if (w.herkunft_referenzen) {
      const pct = Math.round((Number(w.herkunft_ratio) || 0) * 100);
      zelle(`${formatZahl(w.herkunft_treffer || 0)}/${formatZahl(w.herkunft_referenzen)} (${pct} %)`);
    } else {
      zelle("—");
    }
    zelle(w.groesse_label || "0 MB");
    tabelle.append(zeile);
  }
  wallets.append(tabelle);
}

function format_dateigroesse_client(bytes) {
  const n = Number(bytes) || 0;
  if (n <= 0) return "0 MB";
  const mb = n / (1024 * 1024);
  // Ab 1000 MB → GB, max. 2 Nachkommastellen; Tausendertrenner per Locale.
  if (mb >= 1000) {
    const gb = n / (1024 * 1024 * 1024);
    return `${gb.toLocaleString(formatLocale(), {
      maximumFractionDigits: 2,
    })} GB`;
  }
  if (mb >= 0.1) {
    return `${mb.toLocaleString(formatLocale(), {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    })} MB`;
  }
  if (n >= 1024) {
    const kb = n / 1024;
    return `${kb.toLocaleString(formatLocale(), {
      minimumFractionDigits: 1,
      maximumFractionDigits: 1,
    })} KB`;
  }
  return `${n} B`;
}

/* --- wallet-import-export --- */
function oeffneDeskriptorImport() {
  $("#deskriptor-datei").click();
}

function liesDeskriptorDatei(ereignis) {
  const datei = ereignis.target.files && ereignis.target.files[0];
  ereignis.target.value = "";
  if (!datei) return;
  const leser = new FileReader();
  leser.onload = () => {
    $("#neuer-deskriptor").value = String(leser.result || "");
    pruefeDeskriptor();
  };
  leser.onerror = () => {
    const kasten = $("#deskriptor-befund");
    kasten.hidden = false;
    kasten.replaceChildren(hinweisZeile(t("common.fileUnreadable")));
  };
  leser.readAsText(datei);
}

/** Gewählte Pfade in der Sparrow/Wasabi-Suchliste. */
function walletExportGewaehltePfade() {
  const liste = $("#wallet-export-liste");
  if (!liste) return [];
  return [...liste.querySelectorAll('input[type="checkbox"]:checked:not(:disabled)')]
    .map((el) => el.value)
    .filter(Boolean);
}

/** Knopf-Text: Datei(en) vs. Wallet(s) je nach Checkbox-Auswahl. */
function aktualisiereWalletExportImportKnopf() {
  const knopf = $("#sparrow-import");
  if (!knopf) return;
  const n = walletExportGewaehltePfade().length;
  if (n > 0) {
    knopf.textContent = t("wallets.exportImportWallets");
    knopf.title = t("wallets.exportImportWalletsTitle");
    knopf.dataset.i18n = "wallets.exportImportWallets";
    knopf.dataset.i18nTitle = "wallets.exportImportWalletsTitle";
  } else {
    knopf.textContent = t("wallets.exportImportFile");
    knopf.title = t("wallets.exportImportTitle");
    knopf.dataset.i18n = "wallets.exportImportFile";
    knopf.dataset.i18nTitle = "wallets.exportImportTitle";
  }
}

/**
 * Ein Knopf: mit Checkbox-Auswahl → Wallet-Pfade importieren,
 * sonst Datei-Dialog.
 */
function oeffneSparrowImport() {
  const pfade = walletExportGewaehltePfade();
  if (pfade.length) {
    starteWalletExportImportAuswahl(false);
    return;
  }
  const feld = $("#sparrow-dateien");
  if (feld) feld.click();
}

function liesSparrowDateien(ereignis) {
  const liste = ereignis.target.files;
  ereignis.target.value = "";
  if (!liste || !liste.length) return;
  starteSparrowImport(Array.from(liste));
}

/** Letzte Suchtreffer (Pfad → Meta) für den Import-Knopf. */
let _walletExportTreffer = [];

/**
 * Wallet-Export-Suche als normales JSON (kein NDJSON-Stream).
 *
 * Die Suche ist lokal und schnell; NDJSON ohne Content-Length/Chunked
 * endet unter WebKit oft mit „Load failed“, obwohl die Log-Zeilen schon da
 * waren. logs[] kommt mit der Antwort und wird hier ins GUI-Log geschrieben.
 */
async function holeWalletExportSuche() {
  return api("/config/wallet-export-suchen", {
    methode: "POST",
    daten: {},
    timeoutMs: 60_000,
  });
}

async function starteWalletExportSuche() {
  const kasten = $("#sparrow-befund");
  const fund = $("#wallet-export-fund");
  const liste = $("#wallet-export-liste");
  if (kasten) {
    kasten.hidden = false;
    kasten.replaceChildren(hinweisZeile(t("wallets.exportSearching")));
  }
  logZeile(t("wallets.exportSearching"));
  try {
    const antwort = await holeWalletExportSuche();
    _walletExportTreffer = antwort.wallets || [];
    for (const z of antwort.logs || []) {
      if (z) logZeile(String(z));
    }
    zeichneWalletExportListe(_walletExportTreffer);
    if (fund) fund.hidden = false;
    const n = _walletExportTreffer.length;
    const imp = Number(antwort.importable || 0);
    const text = n
      ? t("wallets.exportSearchDone", { n, imp })
      : t("wallets.exportSearchEmpty");
    if (kasten) kasten.replaceChildren(hinweisZeile(text));
    logZeile(`Wallet-Suche: ${text}`);
    aktualisiereWalletExportImportKnopf();
  } catch (fehler) {
    _walletExportTreffer = [];
    if (liste) liste.replaceChildren();
    if (fund) fund.hidden = true;
    if (kasten) {
      kasten.replaceChildren(
        hinweisZeile(fehler.message || t("wallets.exportFailed")),
      );
    }
    meldung(fehler.message || t("wallets.exportFailed"), "krit");
    aktualisiereWalletExportImportKnopf();
  }
}

function zeichneWalletExportListe(treffer) {
  const liste = $("#wallet-export-liste");
  if (!liste) return;
  liste.replaceChildren();
  // Server sortiert bereits: importierbar → locked, jeweils A–Z.
  // Client-seitig nochmals absichern.
  const sortiert = [...(treffer || [])].sort((a, b) => {
    const ai = a && a.importable ? 0 : 1;
    const bi = b && b.importable ? 0 : 1;
    if (ai !== bi) return ai - bi;
    const an = String((a && a.name) || "").toLowerCase();
    const bn = String((b && b.name) || "").toLowerCase();
    if (an < bn) return -1;
    if (an > bn) return 1;
    return 0;
  });
  for (const w of sortiert) {
    const zeile = document.createElement("div");
    zeile.className = "export-zeile";
    if (w.locked) zeile.classList.add("export-gesperrt");
    if (!w.importable) zeile.classList.add("export-blockiert");

    const label = document.createElement("label");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.value = w.path || "";
    cb.disabled = !w.importable;
    cb.dataset.exportId = w.id || "";
    // Default unchecked: Nutzer wählt ausdrücklich, was importiert wird.
    cb.checked = false;
    cb.addEventListener("change", aktualisiereWalletExportImportKnopf);
    label.append(cb);

    const name = document.createElement("span");
    name.className = "export-name";
    name.textContent = w.name || w.path || "?";
    name.title = w.path || "";
    label.append(name);

    if (w.locked) {
      const lock = document.createElement("span");
      lock.className = "export-schloss";
      lock.textContent = "🔒";
      lock.title = t("wallets.exportLockTitle");
      label.append(lock);
    }

    if (w.reason && (!w.importable || w.locked)) {
      const grund = document.createElement("span");
      grund.className = "export-grund";
      grund.textContent = w.reason;
      grund.title = w.importable
        ? t("wallets.exportLockTitle")
        : t("wallets.exportBlockedTitle");
      label.append(grund);
    }

    // Herkunft rechtsbündig (Wasabi / Specter / Electrum / Core / …)
    const herkunft = document.createElement("span");
    herkunft.className = "export-herkunft";
    herkunft.textContent = w.origin_label
      || (w.app
        ? String(w.app).charAt(0).toUpperCase() + String(w.app).slice(1)
        : "");
    herkunft.title = w.path || herkunft.textContent || "";
    label.append(herkunft);

    zeile.append(label);
    liste.append(zeile);
  }
  aktualisiereWalletExportImportKnopf();
}

async function starteWalletExportImportAuswahl(bestaetigt = false) {
  const kasten = $("#sparrow-befund");
  const knopf = $("#sparrow-import");
  const pfade = walletExportGewaehltePfade();
  if (!pfade.length) {
    if (kasten) {
      kasten.hidden = false;
      kasten.replaceChildren(hinweisZeile(t("wallets.exportNoSelection")));
    }
    return;
  }
  if (knopf) knopf.disabled = true;
  if (kasten) {
    kasten.hidden = false;
    kasten.replaceChildren(hinweisZeile(t("wallets.exportImporting")));
  }
  logZeile(t("ui.hard.ddad9af15b", { n: pfade.length }));
  try {
    const antwort = await api("/config/wallet-export-import-pfade", {
      methode: "POST",
      daten: { paths: pfade, confirm: bestaetigt },
      timeoutMs: 180_000,
    });
    await nachWalletExportErfolg(antwort);
    try {
      await starteWalletExportSuche();
    } catch (_) {
      /* Suche optional nachziehen */
    }
  } catch (fehler) {
    if (fehler && fehler.status === 409 && !bestaetigt) {
      const ok = window.confirm(
        `${fehler.message || ""}\n\n${t("wallets.saveAnyway")}?`,
      );
      if (ok) {
        if (knopf) knopf.disabled = false;
        await starteWalletExportImportAuswahl(true);
        return;
      }
    }
    const msg = (fehler && fehler.message) || t("wallets.exportFailed");
    if (kasten) {
      kasten.replaceChildren(hinweisZeile(msg));
    }
    meldung(msg, "krit");
    logZeile(`Wallet-Export: ${msg}`, true);
  } finally {
    if (knopf) knopf.disabled = false;
    aktualisiereWalletExportImportKnopf();
  }
}

/** Nach Import: alphabetisch erstes importiertes Wallet öffnen. */
async function wechsleZuImportiertemWallet(antwort) {
  let zielId = "";
  const liste = Array.isArray(antwort?.wallets) ? antwort.wallets : [];
  if (liste.length) {
    const sortiert = [...liste].sort((a, b) => {
      const an = String((a && a.name) || "").toLowerCase();
      const bn = String((b && b.name) || "").toLowerCase();
      if (an < bn) return -1;
      if (an > bn) return 1;
      return String((a && a.id) || "").localeCompare(String((b && b.id) || ""));
    });
    zielId = sortiert[0]?.id || "";
  }
  if (!zielId && antwort?.wallet_id) zielId = antwort.wallet_id;
  if (!zielId && Array.isArray(antwort?.wallet_ids) && antwort.wallet_ids[0]) {
    zielId = antwort.wallet_ids[0];
  }
  if (!zielId) return;
  // Config kann IDs frisch haben — Prefer Matching aus config.
  const cfg = (Zustand.config?.wallets || []).find((w) => w.id === zielId);
  if (!cfg && (Zustand.config?.wallets || []).length) {
    const names = new Set(
      liste.map((w) => String((w && w.name) || "").toLowerCase()).filter(Boolean),
    );
    const treffer = (Zustand.config.wallets || [])
      .filter((w) => names.has(String(w.name || "").toLowerCase()))
      .sort((a, b) => String(a.name || "").localeCompare(String(b.name || ""), undefined, { sensitivity: "base" }));
    if (treffer[0]?.id) zielId = treffer[0].id;
  }
  try {
    await zeigeWallet(zielId);
  } catch (fehler) {
    logZeile(
      `Wallet-Export: Wechsel zur Ansicht fehlgeschlagen — ${fehler.message || fehler}`,
      true,
    );
  }
}

async function nachWalletExportErfolg(antwort) {
  const kasten = $("#sparrow-befund");
  const fmt = antwort.format
    ? t("wallets.exportFormat", { format: antwort.format })
    : "";
  const teile = [
    antwort.already_present
      ? t("wallets.exportAlreadyPresent", { name: antwort.name || "", format: fmt })
      : t("wallets.exportSaved", { name: antwort.name || "", format: fmt }),
    t("wallets.exportCounts", {
      utxo: antwort.utxo_count || 0,
      verlauf: antwort.verlauf_count || 0,
    }),
  ];
  if (antwort.wallets_added > 1) {
    teile.push(`${antwort.wallets_added} Wallets`);
  }
  if (antwort.erste_adresse) {
    teile.push(t("wallets.exportFirstAddr", { addr: antwort.erste_adresse }));
  }
  for (const h of antwort.hinweise || []) {
    if (h) teile.push(String(h));
  }
  // Erfolg sofort sichtbar — Config-Reload darf die Meldung nicht blockieren.
  if (kasten) {
    kasten.hidden = false;
    kasten.replaceChildren(hinweisZeile(teile.join(" · ")));
  }
  meldung(teile[0], "ok");
  const fmtLog = antwort.format ? ` · ${antwort.format}` : "";
  logZeile(
    `Wallet-Export${fmtLog}: ${antwort.name || "?"} · ${antwort.utxo_count || 0} UTXO · ${antwort.verlauf_count || 0} Tx`,
  );
  try {
    await ladeConfig();
    Zustand.entwurf = (Zustand.config?.wallets || []).map((w) => ({ ...w }));
    zeichneEinstellungen();
  } catch (fehler) {
    logZeile(
      `Wallet-Export: Import ok, Ansicht nicht aktualisiert — ${fehler.message || fehler}`,
      true,
    );
  }
  try {
    ladeCacheDashboard();
  } catch (_) {
    /* optional */
  }
  await ggfAdressenNachziehenNachExport(antwort);
  await wechsleZuImportiertemWallet(antwort);
}

/**
 * Nach Wallet-Export: Adressen per Electrs nachziehen.
 * ≤100 Tx automatisch, >100 mit Nachfrage.
 * Indexer konfiguriert aber noch nicht da (Tor): Job startet und wartet.
 * Ohne konfigurierten Indexer: klare Log-Zeile, kein stiller Abbruch.
 */
async function ggfAdressenNachziehenNachExport(antwort) {
  const meta = antwort && antwort.address_nachziehen;
  if (!meta) return;
  const n = Number(meta.pending_txids || 0);
  const name = meta.name || antwort.name || "?";
  if (n <= 0) return;

  const indexerDa = Boolean(meta.indexer_configured);
  if (!indexerDa) {
    logZeile(
      t("wallets.exportAddrNeedsIndexer", { name, n }),
      true,
    );
    return;
  }

  if (meta.needs_confirm) {
    logZeile(t("wallets.exportAddrAskLog", { name, n }));
    const ok = window.confirm(
      t("wallets.exportAddrConfirm", { name, n, max: meta.auto_max || 100 }),
    );
    if (!ok) {
      logZeile(t("wallets.exportAddrSkipped", { name, n }));
      return;
    }
  } else if (meta.auto_start) {
    if (!meta.electrs) {
      logZeile(t("wallets.exportAddrIndexerPending", { name, n }));
    } else {
      logZeile(t("wallets.exportAddrAutoLog", { name, n }));
    }
  } else {
    return;
  }

  try {
    // Job wartet intern auf Tor — API-Timeout länger als Bootstrap-Rest.
    const job = await api("/config/wallet-export-adressen-nachziehen", {
      methode: "POST",
      daten: { wallet_id: meta.wallet_id },
      timeoutMs: 60_000,
    });
    logZeile(
      t("wallets.exportAddrJobStarted", {
        name,
        n,
        id: (job && job.id) || "?",
      }),
    );
    if (job && job.id) {
      folgeExportAdressenJob(job.id, name, meta.wallet_id || antwort.wallet_id);
    }
  } catch (fehler) {
    const msg = (fehler && fehler.message) || String(fehler);
    logZeile(
      t("wallets.exportAddrJobFailed", { msg }),
      true,
    );
    if (/Indexer|Electrs|Fulcrum|Tor/i.test(msg)) {
      logZeile(t("wallets.exportAddrNeedsIndexer", { name, n }), true);
    }
  }
}

/** Job-Log „Adressen nachziehen“ in den GUI-Log-Bereich spiegeln. */
function folgeExportAdressenJob(jobId, walletName, walletId) {
  if (!jobId) return;
  if (!Zustand.exportAddrLogStand) {
    Zustand.exportAddrLogStand = { index: 0, knoten: [], texte: [] };
  }
  const stand = Zustand.exportAddrLogStand;
  // Neuer Job → Log-Stand zurücksetzen
  if (Zustand.exportAddrJob !== jobId) {
    stand.index = 0;
    stand.knoten = [];
    stand.texte = [];
    Zustand.exportAddrJob = jobId;
  }
  if (Zustand.exportAddrTimer) {
    clearInterval(Zustand.exportAddrTimer);
    Zustand.exportAddrTimer = null;
  }

  const tick = async () => {
    try {
      const job = await api(`/jobs/${jobId}`);
      nimmLogZeilen(job, stand, walletName || "");
      if (job.running || job.status === "running" || job.status === "queued") {
        return;
      }
      clearInterval(Zustand.exportAddrTimer);
      Zustand.exportAddrTimer = null;
      Zustand.exportAddrJob = null;
      if (job.status === "done") {
        const st = job.result || {};
        const quelle = st.quelle === "cache"
          ? t("wallets.exportAddrQuelleCache")
          : st.quelle === "electrs-batch"
            ? t("wallets.exportAddrQuelleBatch")
            : st.quelle === "electrs"
              ? t("wallets.exportAddrQuelleElectrs")
              : "";
        logZeile(
          t("wallets.exportAddrJobDone", {
            name: walletName || "?",
            filled: st.filled || 0,
            failed: st.failed || 0,
          }) + (quelle ? ` · ${quelle}` : ""),
        );
        try {
          ladeCacheDashboard();
        } catch (_) {
          /* optional */
        }
        // Pille grün/gelb „importiert“ + Wallet-Ansicht aktualisieren.
        try {
          await ladeConfig();
          Zustand.entwurf = (Zustand.config?.wallets || []).map((w) => ({ ...w }));
          if (Zustand.ansicht === "wallets") {
            zeichneWalletVerwaltung();
          }
        } catch (_) {
          /* Config optional */
        }
        const wid = walletId || (job.meta && job.meta.wallet_id) || "";
        if (wid && Zustand.ansicht === "wallet" && Zustand.walletId === wid) {
          try {
            await zeigeWallet(wid, { ohneEmpfang: true });
          } catch (_) {
            /* Ansicht optional */
          }
        }
      } else if (job.status === "cancelled") {
        logZeile(t("wallets.exportAddrJobCancelled", { name: walletName || "?" }));
      } else if (job.error) {
        logZeile(
          t("wallets.exportAddrJobFailed", { msg: job.error }),
          true,
        );
      }
    } catch (fehler) {
      clearInterval(Zustand.exportAddrTimer);
      Zustand.exportAddrTimer = null;
      logZeile(
        t("wallets.exportAddrJobFailed", {
          msg: (fehler && fehler.message) || String(fehler),
        }),
        true,
      );
    }
  };
  tick();
  Zustand.exportAddrTimer = setInterval(tick, 900);
}

/** Wallet-Export-Dateien als Klartext lesen (kein Base64 — große CSVs frieren sonst ein). */
function dateiAlsText(datei) {
  return new Promise((resolve, reject) => {
    const maxBytes = 25 * 1024 * 1024;
    if (datei && typeof datei.size === "number" && datei.size > maxBytes) {
      reject(new Error(
        t("wallets.exportFileTooLarge", {
          name: datei.name || "?",
          mb: Math.ceil(datei.size / (1024 * 1024)),
        }),
      ));
      return;
    }
    const leser = new FileReader();
    leser.onload = () => resolve(String(leser.result || ""));
    leser.onerror = () => reject(new Error(t("common.fileUnreadable")));
    leser.readAsText(datei);
  });
}

async function dateienAlsTextImportPayload(dateiListe) {
  const files = [];
  for (const datei of dateiListe) {
    const text = await dateiAlsText(datei);
    files.push({ name: datei.name || "export", text });
  }
  return { files };
}

async function starteSparrowImport(dateiListe, bestaetigt = false) {
  const kasten = $("#sparrow-befund");
  const knopf = $("#sparrow-import");
  if (knopf) knopf.disabled = true;
  if (kasten) {
    kasten.hidden = false;
    kasten.replaceChildren(hinweisZeile(t("wallets.exportImporting")));
  }
  const namen = (dateiListe || []).map((d) => d.name || "?").join(", ");
  logZeile(`Wallet-Export: lese ${dateiListe.length} Datei(en) — ${namen}`);
  try {
    let payload;
    try {
      payload = await dateienAlsTextImportPayload(dateiListe);
    } catch (fehler) {
      throw new Error(fehler.message || t("common.fileUnreadable"));
    }
    const files = (payload && payload.files) || [];
    if (!files.length) {
      throw new Error(t("wallets.exportNoFiles"));
    }
    logZeile(`Wallet-Export: sende ${files.length} Datei(en) an Server…`);
    const antwort = await api("/config/wallet-export-import", {
      methode: "POST",
      daten: { files, confirm: bestaetigt },
      timeoutMs: 180_000,
    });
    await nachWalletExportErfolg(antwort);
  } catch (fehler) {
    if (fehler && fehler.status === 409 && !bestaetigt) {
      const ok = window.confirm(
        `${fehler.message || ""}\n\n${t("wallets.saveAnyway")}?`,
      );
      if (ok) {
        if (knopf) knopf.disabled = false;
        await starteSparrowImport(dateiListe, true);
        return;
      }
    }
    const msg = (fehler && fehler.message) || t("wallets.exportFailed");
    if (kasten) {
      kasten.replaceChildren(hinweisZeile(msg));
    }
    meldung(msg, "krit");
    logZeile(`Wallet-Export: ${msg}`, true);
  } finally {
    if (knopf) knopf.disabled = false;
  }
}

function uebernimmDeskriptor(treffer) {
  const nameFeld = $("#neuer-deskriptor-name");
  const name = (nameFeld && nameFeld.value.trim()) || "";
  const multisig = !!treffer.is_multisig;
  Zustand.entwurf.push({
    descriptor: treffer.descriptor,
    name,
    prefix: (treffer.xpubs_masked && treffer.xpubs_masked[0]
      ? String(treffer.xpubs_masked[0]).slice(0, 4)
      : treffer.script_type || "?"
    ).toLowerCase(),
    script_type: treffer.script_type,
    script_type_label: treffer.script_type_label,
    max_addresses: 50,
    read_only: false,
    origin: "descriptor",
    has_cache: false,
    utxo_count: 0,
    is_new: true,
    is_multisig: multisig,
    threshold: multisig ? treffer.threshold : null,
    cosigner_count: treffer.cosigner_count,
    xpubs_masked: treffer.xpubs_masked,
    xpub_masked: (!multisig && treffer.xpubs_masked && treffer.xpubs_masked[0])
      || "",
  });
  if (nameFeld) nameFeld.value = "";
  zeichneEinstellungen();
  // Sofort in die .env — kein zweiter Klick unten.
  speichereWallets(false);
}

function fuegeWalletHinzu() {
  const feld = $("#neuer-xpub");
  const nameFeld = $("#neuer-name");
  const xpub = feld.value.trim();
  if (!xpub) return;
  const name = (nameFeld && nameFeld.value.trim()) || "";

  // Wasabi WPKH-Policy / Output-Deskriptor versehentlich im XPUB-Feld:
  // denselben Importweg nutzen wie beim Deskriptor-Kasten.
  // RegExp als String: ein Literal mit `\(` würde die Klammerbilanz der
  // statischen JS-Prüfung (ohne Regex-Literale) falsch negativ machen.
  if (new RegExp("\\b(sh|wsh|tr|wpkh|pkh|combo)\\s*\\(", "i").test(xpub)) {
    const deskFeld = $("#neuer-deskriptor");
    const deskName = $("#neuer-deskriptor-name");
    if (deskFeld) deskFeld.value = xpub;
    if (deskName && name) deskName.value = name;
    feld.value = "";
    if (nameFeld) nameFeld.value = "";
    pruefeDeskriptor();
    return;
  }

  Zustand.entwurf.push({
    xpub,
    xpub_voll: xpub,
    xpub_masked: xpub,
    name,
    prefix: xpub.slice(0, 4).toLowerCase(),
    script_type: "auto",
    max_addresses: 50,
    read_only: false,
    origin: "xpub",
    has_cache: false,
    utxo_count: 0,
    is_new: true,
  });
  feld.value = "";
  if (nameFeld) nameFeld.value = "";
  zeichneEinstellungen();
  // Sofort speichern: „Hinzufügen“ heißt hinzufügen, nicht vormerken.
  speichereWallets(false);
}

