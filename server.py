#!/usr/bin/env python3
"""
Lokale Web-Oberfläche für SatSage.

Start:  python3 server.py

Bindet ausschließlich an 127.0.0.1 und verlangt für jeden API-Aufruf ein
Sitzungs-Token, das beim Start ausgegeben wird. Grund: Sobald XPUBs durch
einen Browser laufen, kann jede beliebige besuchte Webseite versuchen, mit
diesem Server zu sprechen. Das Token und die Host-Prüfung verhindern das.

Kein Framework — Standardbibliothek, wie der Rest des Projekts.
"""
from __future__ import annotations

import sys

# Tk-Splash-Kind: vor schweren Imports, damit das Fenster früh erscheint.
if __name__ == "__main__" and "--splash-only" in sys.argv:
    from httpserver.splash import lauf_splash_kind_einstieg

    raise SystemExit(lauf_splash_kind_einstieg(sys.argv))

import errno
import fnmatch
import hashlib
import hmac
import ipaddress
import json
import logging
import stat
import mimetypes
import os
import re
import secrets
import shutil
import socket
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlparse, urlsplit, urlunsplit, urlencode

try:
    from argon2 import PasswordHasher
    from argon2 import Type as ArgonType
except ImportError:
    PasswordHasher = None
    ArgonType = None

import analyze
import labels
import main
import sanctioned
from core import llm_anbindung as llm_mod
from core import llm_client as llm_chat
from core import llm_context as llm_ctx
from core import price as price_mod
from core import sanctions as sanctions_mod
from core import source as source_mod
from core import status_mail as status_mail_mod
from core import tax as tax_mod
from core import trace as trace_mod
from core import trace_cache
from core import utxos as utxos_mod
from core import wallets as wallets_mod
from core.bitcoind_rpc import rpc_credentials_from_env
from core import config as config_mod
from core.config import (
    BestaetigungNoetig,
    bloecke_nach_luecke,
    mempool_info,
    normalize_mempool_url,
    EnvFile,
    WalletEntry,
    read_wallets,
    write_wallets,
)
from core.jobs import (
    Cancelled,
    JobRegistry,
    JobQuotaExceeded,
    ScanQueue,
    ScanSchonGeplant,
    setze_fertig_hook,
)
from core.paths import resource_dir
import outbound_policy

WEB_DIR = resource_dir() / "web"
HANDBUCH_PFAD = resource_dir() / "doc" / "handbuch.html"
DEFAULT_PORT = 8730
BIND_HOST = "127.0.0.1"
SESSION_COOKIE = "satsage_session"
SESSION_TTL = 7 * 24 * 60 * 60
LOGIN_WINDOW = 15 * 60
LOGIN_MAX_FAILURES = 5
DEFAULT_MAX_PARALLEL_JOBS = 3
LOGGER = logging.getLogger("satsage.server")
_SENSITIVE_QUERY_KEYS = frozenset(("t", "token", "password", "secret", "key"))
# Branding for /login without opening the rest of the UI shell (H4).
LOGIN_PUBLIC_ASSETS = frozenset((
    "/img/sat-logo.png",
    "/img/logo-mark.png",
    "/img/favicon-32.png",
    "/img/apple-touch-icon.png",
))
LOGIN_PAGE_CSS = """
:root,html[data-theme=light]{
  color-scheme:light;
  --grund:#E7EAE7;--flaeche:#F7F9F6;--flaeche-2:#EDF0EC;--linie:#CBD2CD;
  --text:#18222A;--gedaempft:#5F6B74;--blass:#8A959C;
  --akzent:#B25834;--akzent-zart:#F1DDD3;--auf-akzent:#FFFFFF;
  --sans:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",sans-serif;
  --mono:ui-monospace,"JetBrains Mono",SFMono-Regular,Menlo,Consolas,monospace;
  --r:3px;
}
html[data-theme=dark]{
  color-scheme:dark;
  --grund:#1A1E22;--flaeche:#22272C;--flaeche-2:#2A3036;--linie:#3D464E;
  --text:#E8ECEB;--gedaempft:#A8B2B8;--blass:#8A949A;
  --akzent:#D7815A;--akzent-zart:#3A2318;--auf-akzent:#1A1008;
}
*{box-sizing:border-box}
html{color-scheme:light dark}
body{
  margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
  padding:24px;background:var(--grund);color:var(--text);font:14px/1.55 var(--sans);
  -webkit-font-smoothing:antialiased;
}
.karte{
  width:min(26rem,100%);background:var(--flaeche);border:1px solid var(--linie);
  border-radius:4px;padding:28px 26px;box-shadow:0 18px 48px rgba(24,34,42,.28);
}
.marke{display:flex;align-items:center;gap:12px;margin:0 0 22px}
.marke-logo{
  width:44px;height:44px;border-radius:10px;object-fit:contain;flex-shrink:0;
  box-shadow:0 0 0 1px var(--linie);background:#F0F3F0;
}
.marke-text{display:flex;flex-direction:column;gap:2px;line-height:1.15}
.marke-name{font-family:var(--mono);font-weight:700;letter-spacing:-.01em;font-size:18px}
.marke-zusatz{
  font-family:var(--mono);font-size:10px;letter-spacing:.08em;
  text-transform:lowercase;color:var(--blass);
}
h1{font-family:var(--mono);font-size:18px;margin:0 0 8px;font-weight:700}
h2{font-family:var(--mono);font-size:14px;margin:22px 0 8px;font-weight:700}
p{margin:0 0 12px;color:var(--gedaempft)}
.hinweis{
  margin:0 0 16px;padding:10px 12px;background:var(--flaeche-2);
  border:1px solid var(--linie);border-radius:var(--r);font-size:12px;color:var(--gedaempft);
}
label{display:block;margin:.85rem 0 .35rem;font-size:12px;color:var(--gedaempft)}
input{
  width:100%;padding:.65rem .7rem;border:1px solid var(--linie);border-radius:var(--r);
  background:var(--flaeche-2);color:var(--text);font:inherit;
}
input:focus{outline:2px solid var(--akzent);outline-offset:1px}
button{
  margin-top:1rem;width:100%;padding:.7rem .9rem;border:1px solid var(--akzent);
  border-radius:var(--r);background:var(--akzent);color:var(--auf-akzent);
  font-family:var(--mono);font-size:12px;font-weight:600;letter-spacing:.03em;cursor:pointer;
}
button:hover{filter:brightness(1.08)}
button:disabled{opacity:.65;cursor:wait;filter:none}
.meldung{
  margin:14px 0 0;padding:10px 12px;border-radius:var(--r);font-size:13px;line-height:1.45;
  border:1px solid var(--linie);background:var(--flaeche-2);color:var(--gedaempft);
}
.meldung[hidden]{display:none!important}
.meldung-krit{
  border-color:#c45c4a;background:rgba(196,92,74,.12);color:var(--text);font-weight:600;
}
.meldung-gut{
  border-color:#3d8f6e;background:rgba(61,143,110,.12);color:var(--text);
}
.meldung-warn{
  border-color:var(--akzent);background:var(--akzent-zart);color:var(--text);
}
.fuss{margin-top:18px;font-size:12px}
.fuss a{color:var(--akzent);text-decoration:none}
.fuss a:hover{text-decoration:underline}
.vergessen{
  margin:14px 0 0;padding:0;border:0;background:none;color:var(--gedaempft);
  font:inherit;font-size:12px;text-decoration:underline;cursor:pointer;
}
.vergessen:hover{color:var(--text)}
.folge{margin-top:16px;padding-top:14px;border-top:1px solid var(--linie)}
.folge p{color:var(--text)}
.folge-knopf{display:flex;gap:8px;margin-top:12px}
.folge-knopf button{margin-top:0;flex:1}
.folge-knopf .still{
  background:var(--flaeche-2);color:var(--text);border-color:var(--linie);
}
.geheim-zeile{position:relative;display:block}
.geheim-zeile input{padding-right:2.2rem}
.geheim-auge{
  position:absolute;right:2px;top:50%;transform:translateY(-50%);
  width:1.8rem;height:1.8rem;margin:0;padding:0;border:0;
  background:transparent;color:var(--gedaempft);
  display:inline-flex;align-items:center;justify-content:center;cursor:pointer;
}
.geheim-auge:hover{color:var(--text);filter:none}
.touchid{margin-top:.4rem}
.oder{margin:14px 0 0;text-align:center;font-size:12px;color:var(--blass)}
.oder[hidden],.touchid[hidden]{display:none!important}
.touchid-option{display:flex;align-items:center;gap:8px;margin:.85rem 0 0;cursor:pointer}
.touchid-option input{width:auto;margin:0}
.geheim-auge .auge-zu{display:none}
.geheim-auge[aria-pressed="true"] .auge-auf{display:none}
.geheim-auge[aria-pressed="true"] .auge-zu{display:block}
""".strip()

# Login ohne app.js: Form per fetch, Fehler im Dialog, Fortschritt bei Unlock.
LOGIN_PAGE_JS = r"""
(function () {
  var T = __LOGIN_T__;
  function safeNext() {
    try {
      var n = new URLSearchParams(location.search).get("next") || "/";
      if (n.charAt(0) !== "/" || n.indexOf("//") === 0) return "/";
      return n;
    } catch (e) {
      return "/";
    }
  }
  function $(sel, root) {
    return (root || document).querySelector(sel);
  }
  function setMsg(el, text, art) {
    if (!el) return;
    el.hidden = !text;
    el.textContent = text || "";
    el.className = "meldung" + (art ? " meldung-" + art : "");
  }
  function mapError(msg) {
    var s = String(msg || "");
    if (/falsch|wrong|incorrect|invalid password/i.test(s)) return T.passwort_falsch;
    if (/viele|rate|later|später|spaeter/i.test(s)) return T.zu_viele;
    if (/überein|ueberein|match|leer|empty/i.test(s)) return T.mismatch;
    return s || T.fehler;
  }
  async function postJson(url, body) {
    var res = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      referrerPolicy: "same-origin",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body || {}),
    });
    var data = {};
    try {
      data = await res.json();
    } catch (e) {
      data = {};
    }
    if (!res.ok) {
      var err = new Error((data && data.error) || res.statusText || T.fehler);
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }
  function touchIdCode(err) {
    return String((err && err.data && err.data.code) || "");
  }
  function touchIdText(err) {
    var code = touchIdCode(err);
    if (code === "cancelled") return T.touchid_abgebrochen;
    if (code === "failed") return T.touchid_fehlgeschlagen;
    if (code === "invalidated" || code === "not_found" || code === "stale" || code === "not_enrolled") {
      return T.touchid_aus;
    }
    if (code === "locked_out") return T.touchid_gesperrt;
    if (code === "busy") return T.touchid_belegt;
    if (code === "timeout") return T.touchid_zeit;
    if (err && err.status === 429) return T.zu_viele;
    return T.touchid_fehler;
  }
  function touchIdFaelltWeg(err) {
    var code = touchIdCode(err);
    return [
      "invalidated", "not_found", "stale", "not_enrolled",
      "not_available", "helper_missing", "remote",
    ].indexOf(code) >= 0;
  }
  function bindTouchId() {
    var knopf = $("#touchid-login");
    if (!knopf) return;
    var msg = $("#login-meldung");
    knopf.addEventListener("click", function () {
      knopf.disabled = true;
      setMsg(msg, T.touchid_warten, "warn");
      postJson("/api/auth/touchid", {})
        .then(function () {
          setMsg(msg, T.fertig, "gut");
          location.href = safeNext();
        })
        .catch(function (err) {
          setMsg(msg, touchIdText(err), "krit");
          if (touchIdFaelltWeg(err)) {
            knopf.hidden = true;
            var oder = $(".oder");
            if (oder) oder.hidden = true;
          } else {
            knopf.disabled = false;
          }
          var pw = $("#password");
          if (pw) pw.focus();
        });
    });
  }
  // Opt-in nach erfolgreichem Login: dasselbe Passwort, ein Touch-ID-Dialog.
  function touchIdAktivieren(msg, password) {
    var opt = $("#touchid-aktivieren");
    if (!opt || !opt.checked) return Promise.resolve(true);
    setMsg(msg, T.touchid_aktiviere, "warn");
    return postJson("/api/auth/touchid/enroll", { password: password })
      .then(function () {
        setMsg(msg, T.touchid_aktiv, "gut");
        return true;
      })
      .catch(function () {
        setMsg(msg, T.touchid_nicht_aktiviert, "warn");
        return new Promise(function (fertig) {
          setTimeout(function () { fertig(false); }, 3000);
        });
      });
  }
  function bindLogin(form) {
    if (!form) return;
    var msg = $("#login-meldung");
    var btn = form.querySelector('button[type="submit"]');
    var pw = form.querySelector("#password");
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var password = pw ? String(pw.value || "") : "";
      if (!password) {
        setMsg(msg, T.passwort_falsch, "krit");
        return;
      }
      if (btn) btn.disabled = true;
      setMsg(msg, T.pruefen, "warn");
      postJson("/api/auth/login", { password: password, phase: "auth" })
        .then(function (data) {
          var need =
            data &&
            (data.unlock_needed === true ||
              (data.env_scramble && data.env_scramble.locked));
          if (need) {
            setMsg(msg, T.entschluesseln, "gut");
            return postJson("/api/auth/login", {
              password: password,
              phase: "unlock",
            });
          }
          return data;
        })
        .then(function () {
          return touchIdAktivieren(msg, password);
        })
        .then(function (ok) {
          if (ok) setMsg(msg, T.fertig, "gut");
          location.href = safeNext();
        })
        .catch(function (err) {
          setMsg(msg, mapError(err && err.message), "krit");
          if (btn) btn.disabled = false;
          if (pw) {
            pw.focus();
            try {
              pw.select();
            } catch (e) {}
          }
        });
    });
  }
  function bindVergessen() {
    var oeffnen = $("#passwort-vergessen");
    var folge = $("#vergessen-folge");
    var nochmal = $("#vergessen-nochmal");
    var vonVorn = $("#vergessen-von-vorn");
    if (!oeffnen || !folge) return;
    var msg = $("#login-meldung");
    oeffnen.addEventListener("click", function () {
      folge.hidden = false;
      oeffnen.hidden = true;
      setMsg(msg, "", "");
    });
    if (nochmal) {
      nochmal.addEventListener("click", function () {
        folge.hidden = true;
        oeffnen.hidden = false;
        var pw = $("#password");
        if (pw) pw.focus();
      });
    }
    if (!vonVorn) return;
    vonVorn.addEventListener("click", function () {
      vonVorn.disabled = true;
      if (nochmal) nochmal.disabled = true;
      setMsg(msg, T.vergessen_laeuft, "warn");
      postJson("/api/auth/forgot", { confirm: "start-over" })
        .then(function () {
          setMsg(msg, T.vergessen_fertig, "gut");
          location.href = "/";
        })
        .catch(function (err) {
          setMsg(msg, mapError(err && err.message), "krit");
          vonVorn.disabled = false;
          if (nochmal) nochmal.disabled = false;
        });
    });
  }
  function bindSetup(form) {
    if (!form) return;
    var msg = $("#login-meldung");
    var btn = form.querySelector('button[type="submit"]');
    var a = form.querySelector("#new-password");
    var b = form.querySelector("#confirm-password");
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var password = a ? String(a.value || "") : "";
      var confirm = b ? String(b.value || "") : "";
      if (!password || password !== confirm) {
        setMsg(msg, T.mismatch, "krit");
        return;
      }
      if (btn) btn.disabled = true;
      setMsg(msg, T.einrichten, "warn");
      postJson("/api/auth/setup", { password: password, confirm: confirm })
        .then(function () {
          setMsg(msg, T.fertig, "gut");
          location.href = safeNext();
        })
        .catch(function (err) {
          setMsg(msg, mapError(err && err.message), "krit");
          if (btn) btn.disabled = false;
        });
    });
  }
  function bindAugen() {
    var knoepfe = document.querySelectorAll(".geheim-auge");
    for (var i = 0; i < knoepfe.length; i++) {
      (function (knopf) {
        knopf.addEventListener("click", function (ev) {
          ev.preventDefault();
          var zeile = knopf.parentNode;
          var feld = zeile ? zeile.querySelector("input") : null;
          if (!feld) return;
          var offen = feld.type === "password";
          feld.type = offen ? "text" : "password";
          knopf.setAttribute("aria-pressed", offen ? "true" : "false");
          knopf.setAttribute("aria-label", offen ? T.verbergen : T.anzeigen);
        });
      })(knoepfe[i]);
    }
  }
  bindLogin($("#login-form"));
  bindTouchId();
  bindSetup($("#setup-form"));
  bindVergessen();
  bindAugen();
})();
""".strip()


_LOOPBACK_HOSTS = frozenset(("127.0.0.1", "localhost", "::1"))

# AppState + Managed-Konstanten/-Helfer → httpserver.app_state (Re-Export).
from httpserver.app_state import (  # noqa: E402
    AppState,
    _MANAGED_MODI,
    _MANAGED_PLATTFORM,
    _NODE_MANAGED,
    _managed_by_from_env,
    _managed_mode,
)



def _env_setting(state: AppState | None, key: str) -> str:
    value = os.environ.get(key)
    if value is not None:
        return value.strip()
    if state is not None:
        try:
            return str(state.env().values().get(key, "") or "").strip()
        except (OSError, AttributeError):
            pass
    return ""


def _max_parallel_jobs(state=None, env_values=None) -> int:
    raw = os.environ.get("SATSAGE_MAX_PARALLEL_JOBS")
    if raw is None and env_values is not None:
        raw = env_values.get("SATSAGE_MAX_PARALLEL_JOBS")
    if raw is None and state is not None:
        raw = _env_setting(state, "SATSAGE_MAX_PARALLEL_JOBS")
    try:
        return max(1, min(int(str(raw or DEFAULT_MAX_PARALLEL_JOBS).strip()), 32))
    except (TypeError, ValueError):
        return DEFAULT_MAX_PARALLEL_JOBS


def _pruefe_env_modus(env_path: Path) -> None:
    """
    Sichert .env und Start-Backups (backup0–9, legacy .bak) gegen Mitlesen.

    POSIX: Dateimodus ``0600``. Unter **Windows** greift ``chmod`` faktisch
    nicht (``stat`` bleibt oft ``0666``) — Warnungen wären Dauer-Spam ohne
    Nutzen; NTFS-ACLs steuern den Zugriff. Deshalb hier still übersprungen.
    """
    if sys.platform == "win32":
        return

    from core.config import ENV_BACKUP_SLOTS, env_backup_path

    kandidaten = [env_path, env_path.with_suffix(env_path.suffix + ".bak")]
    for i in range(ENV_BACKUP_SLOTS):
        kandidaten.append(env_backup_path(env_path, i))
    for pfad in kandidaten:
        try:
            if not pfad.is_file() or not stat.S_ISREG(pfad.stat().st_mode):
                continue
            modus = stat.S_IMODE(pfad.stat().st_mode)
            if modus == 0o600:
                continue
            os.chmod(pfad, 0o600)
            neu = stat.S_IMODE(pfad.stat().st_mode)
            if neu != 0o600:
                # chmod wirkungslos (seltenes FS) — nicht jeden Start spammen
                continue
            # Nur stderr — LOGGER + print doppelte die Zeile in der Konsole.
            print(
                f"Warnung: Modus von {pfad.name} war {modus:04o}; auf 0600 korrigiert.",
                file=sys.stderr,
                flush=True,
            )
        except OSError as exc:
            LOGGER.warning("Konnte Modus von %s nicht prüfen/korrigieren: %s", pfad, exc)


def _redact_url(value: str) -> str:
    """Entfernt Geheimnisse aus Request-Zielen, bevor sie geloggt werden."""
    try:
        parsed = urlsplit(str(value or ""))
        pairs = []
        for key, values in parse_qs(parsed.query, keep_blank_values=True).items():
            pairs.extend((key, "[redigiert]" if key.lower() in _SENSITIVE_QUERY_KEYS else item) for item in values)
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(pairs), parsed.fragment))
    except (TypeError, ValueError):
        return "[ungültiges Request-Ziel]"


def _bind_host(bind: str | None = None, *, state=None, args=None) -> str:
    if bind is not None and str(bind).strip():
        return str(bind).strip()
    cli_bind = getattr(args, "bind", None) if args is not None else None
    if cli_bind:
        return str(cli_bind).strip()
    return _env_setting(state, "SATSAGE_BIND") or BIND_HOST


def _ist_local_only(state=None) -> bool:
    """Ob der Listener tatsächlich nur über Loopback erreichbar ist.

    Hinter Umbrels ``app_proxy`` bindet SatSage an ``0.0.0.0`` und ist aus
    dem ganzen LAN erreichbar — die Fußzeile darf dann nicht das Gegenteil
    behaupten.
    """
    try:
        return ipaddress.ip_address(_bind_host(state=state)).is_loopback
    except ValueError:
        return False


#: Die Anmeldeseite wird vom Server gerendert und erreicht die Kataloge unter
#: ``web/locales/`` nicht. Sie ist außerdem das Erste, was ein Nutzer aus dem
#: App Store sieht — sie darf nicht einsprachig sein.
_LOGIN_TEXTE = {
    "de": {
        "titel": "SatSage – Anmeldung",
        "anmelden": "Anmelden",
        "passwort": "Passwort",
        "passwort_eingeben": "Bitte Passwort eingeben.",
        "willkommen": "Willkommen",
        "noch_kein_passwort": (
            "Noch kein Passwort — unten einrichten, "
            "oder mit Token von der Konsole öffnen."
        ),
        "ersteinrichtung": "Ersteinrichtung",
        "nur_loopback": "Ohne Passwort ist die Einrichtung nur über Loopback möglich.",
        "neues_passwort": "Neues Passwort",
        "wiederholen": "Wiederholen",
        "passwort_setzen": "Passwort setzen",
        "anzeigen": "Anzeigen",
        "verbergen": "Verbergen",
        "status_pruefen": "Status prüfen",
        "passwort_vergessen": "Passwort vergessen",
        "vergessen_titel": "Passwort vergessen",
        "vergessen_text": (
            "Du wirst alles ganz von vorne einrichten müssen, "
            "wenn es dir nicht mehr einfällt. Wallets, Knoten und "
            "die verschlüsselte Konfiguration sind dann weg."
        ),
        "von_vorn": "Von vorn anfangen",
        "nochmal": "Ich denk nochmal nach",
        "hinweis_start9": (
            "Passwort aus den Einstellungen, kein StartOS-Passwort."
        ),
        "hinweis_umbrel": "Umbrel zeigt dieses Passwort in den App-Details von SatSage an.",
        # Client-JS (Login-Dialog, kein app.js)
        "passwort_falsch": "Passwort falsch.",
        "pruefen": "Passwort wird geprüft…",
        "entschluesseln": "Passwort korrekt — Entschlüsselung läuft…",
        "fertig": "Bereit — öffne SatSage…",
        "einrichten": "Passwort wird gesetzt und Konfiguration geschützt…",
        "zu_viele": "Zu viele Fehlversuche. Später erneut versuchen.",
        "mismatch": "Passwörter stimmen nicht überein oder sind leer.",
        "fehler": "Anmeldung fehlgeschlagen.",
        "vergessen_laeuft": "Konfiguration wird verworfen…",
        "vergessen_fertig": "Neu anfangen — öffne SatSage…",
        # Touch ID (nur macOS, nur Loopback)
        "touchid_login": "Mit Touch ID entsperren",
        "touchid_oder": "oder mit Passwort",
        "touchid_aktivieren": "Nach der Anmeldung Touch ID für diesen Mac aktivieren",
        "touchid_warten": "Bitte Finger auf den Touch-ID-Sensor legen…",
        "touchid_aktiviere": "Touch ID wird aktiviert — bitte Finger auflegen…",
        "touchid_aktiv": "Touch ID ist aktiv — öffne SatSage…",
        "touchid_nicht_aktiviert": (
            "Touch ID wurde nicht aktiviert. In den Einstellungen nachholbar."
        ),
        "touchid_abgebrochen": "Touch ID abgebrochen. Bitte Passwort eingeben.",
        "touchid_fehlgeschlagen": (
            "Fingerabdruck nicht erkannt. Nochmal versuchen oder Passwort eingeben."
        ),
        "touchid_aus": (
            "Touch ID ist aus (Passwort oder Fingerabdrücke geändert). "
            "Bitte Passwort eingeben."
        ),
        "touchid_gesperrt": "Touch ID ist gesperrt. Bitte Passwort eingeben.",
        "touchid_belegt": "Ein Touch-ID-Dialog läuft bereits.",
        "touchid_zeit": (
            "Touch ID nicht rechtzeitig bestätigt. Nochmal versuchen oder Passwort eingeben."
        ),
        "touchid_fehler": "Touch ID nicht möglich. Bitte Passwort eingeben.",
    },
    "en": {
        "titel": "SatSage – Sign in",
        "anmelden": "Sign in",
        "passwort": "Password",
        "passwort_eingeben": "Please enter your password.",
        "willkommen": "Welcome",
        "noch_kein_passwort": (
            "No password yet — set one below, "
            "or open with the token from the console."
        ),
        "ersteinrichtung": "First-time setup",
        "nur_loopback": "Without a password, setup is only possible over loopback.",
        "neues_passwort": "New password",
        "wiederholen": "Repeat",
        "passwort_setzen": "Set password",
        "anzeigen": "Show",
        "verbergen": "Hide",
        "status_pruefen": "Check status",
        "passwort_vergessen": "Forgot password",
        "vergessen_titel": "Forgot password",
        "vergessen_text": (
            "You will have to set everything up from scratch "
            "if you cannot remember it. Wallets, node, and the "
            "encrypted configuration will be gone."
        ),
        "von_vorn": "Start over",
        "nochmal": "Let me think again",
        "hinweis_start9": (
            "Password from SatSage settings, not a StartOS password."
        ),
        "hinweis_umbrel": "Umbrel shows this password in the SatSage app details.",
        "passwort_falsch": "Wrong password.",
        "pruefen": "Checking password…",
        "entschluesseln": "Password correct — decrypting…",
        "fertig": "Ready — opening SatSage…",
        "einrichten": "Setting password and protecting configuration…",
        "zu_viele": "Too many failed attempts. Try again later.",
        "mismatch": "Passwords do not match or are empty.",
        "fehler": "Sign-in failed.",
        "vergessen_laeuft": "Discarding configuration…",
        "vergessen_fertig": "Starting over — opening SatSage…",
        "touchid_login": "Unlock with Touch ID",
        "touchid_oder": "or with your password",
        "touchid_aktivieren": "Turn on Touch ID for this Mac after signing in",
        "touchid_warten": "Place your finger on the Touch ID sensor…",
        "touchid_aktiviere": "Turning on Touch ID — place your finger…",
        "touchid_aktiv": "Touch ID is on — opening SatSage…",
        "touchid_nicht_aktiviert": (
            "Touch ID was not turned on. You can do it later in Settings."
        ),
        "touchid_abgebrochen": "Touch ID cancelled. Please enter your password.",
        "touchid_fehlgeschlagen": (
            "Fingerprint not recognised. Try again or enter your password."
        ),
        "touchid_aus": (
            "Touch ID is off (password or fingerprints changed). "
            "Please enter your password."
        ),
        "touchid_gesperrt": "Touch ID is locked. Please enter your password.",
        "touchid_belegt": "A Touch ID prompt is already open.",
        "touchid_zeit": (
            "Touch ID was not confirmed in time. Try again or enter your password."
        ),
        "touchid_fehler": "Touch ID not possible. Please enter your password.",
    },
}


def _login_js_texte(t: dict) -> dict:
    """Untermenge der Login-Texte für das eingebettete Anmelde-Skript."""
    keys = (
        "passwort_falsch",
        "pruefen",
        "entschluesseln",
        "fertig",
        "einrichten",
        "zu_viele",
        "mismatch",
        "fehler",
        "vergessen_laeuft",
        "vergessen_fertig",
        "anzeigen",
        "verbergen",
        "touchid_warten",
        "touchid_aktiviere",
        "touchid_aktiv",
        "touchid_nicht_aktiviert",
        "touchid_abgebrochen",
        "touchid_fehlgeschlagen",
        "touchid_aus",
        "touchid_gesperrt",
        "touchid_belegt",
        "touchid_zeit",
        "touchid_fehler",
    )
    return {k: t[k] for k in keys if k in t}


def _sprache_aus_accept_language(header: str | None) -> str | None:
    """Beste unterstützte Sprache aus einem ``Accept-Language``-Header.

    Unterstützt werden nur ``de`` und ``en``. ``*`` zählt nicht als Treffer,
    weil sich daraus keine Absicht ablesen lässt, und ``q=0`` heißt
    ausdrücklich „nicht akzeptabel“. Ohne Treffer ``None``.
    """
    beste: tuple[float, str] | None = None
    for eintrag in str(header or "").split(","):
        tag, _, parameter = eintrag.strip().partition(";")
        tag = tag.strip().lower()
        if tag.startswith("en"):
            code = "en"
        elif tag.startswith("de"):
            code = "de"
        else:
            continue
        gewicht = 1.0
        for param in parameter.split(";"):
            name, _, wert = param.partition("=")
            if name.strip().lower() == "q":
                try:
                    gewicht = float(wert.strip())
                except ValueError:
                    gewicht = 0.0
        if gewicht <= 0:
            continue
        if beste is None or gewicht > beste[0]:
            beste = (gewicht, code)
    return beste[1] if beste else None


class ApiError(Exception):
    """Fehler mit HTTP-Status und Meldung für die Oberfläche."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def _normalisiere_host(value: str) -> str:
    raw = str(value or "").strip().split(",", 1)[0].strip().lower()
    if raw.startswith("["):
        ende = raw.find("]")
        if ende > 0:
            raw = raw[1:ende]
    elif raw.count(":") == 1:
        raw = raw.partition(":")[0]
    try:
        return ipaddress.ip_address(raw).compressed.lower()
    except ValueError:
        return raw.rstrip(".")


def _host_pattern_ok(host: str, pattern: str) -> bool:
    pattern = _normalisiere_host(pattern)
    if not pattern:
        return False
    if pattern.startswith("*."):
        suffix = pattern[1:]
        return host.endswith(suffix) and host != suffix[1:]
    if pattern.startswith("."):
        return host.endswith(pattern) and host != pattern[1:]
    return host == pattern or fnmatch.fnmatchcase(host, pattern)


def _host_allowlist(state) -> list[str]:
    values = []
    process_value = os.environ.get("SATSAGE_HOST_ALLOWLIST")
    if process_value is not None:
        values.append(process_value)
    if state is not None:
        # Eine verschlüsselte .env ohne Schlüssel darf den Host-Check nicht
        # umwerfen. Sonst kommt weder Login noch „Passwort vergessen“ an.
        # StartOS trägt die Allowlist ohnehin in der Daemon-Umgebung.
        try:
            from core import env_scramble as sc

            if not sc.is_env_scrambled(state.env_path) or sc.get_session_key() is not None:
                values.append(state.env().values().get("SATSAGE_HOST_ALLOWLIST", ""))
        except (OSError, AttributeError, Exception):
            pass
    return [item.strip() for value in values for item in str(value or "").split(",") if item.strip()]


# Auth-Helfer + Passwort-APIs: Domänenmodul (Modularisierung Slice 1).
# Früh re-exportiert — Bootstrap/Login nutzen die Namen vor dem späten API-Fassaden-Block.
# Scramble/Unlock/Bootstrap-Passwort → httpserver.scramble (Re-Export darunter).
from httpserver.api.auth_session import (  # noqa: E402
    _auth_file,
    _clear_password_hash,
    _hash_password,
    _password_hash,
    _password_is_set,
    _verify_password,
    _write_password_hash,
)


from httpserver.scramble import (  # noqa: E402
    _env_scramble_erlaubt,
    _env_scramble_status,
    _scramble_change_password,
    _scramble_discard_locked,
    _scramble_disable_for_password,
    _scramble_enable_for_password,
    _scramble_unlock,
    _seed_managed_password,
    starte_passwort_drop_wache,
    _unlock_needed_after_auth,
)


def _client_ip(handler) -> str:
    try:
        return str(handler.client_address[0])
    except (AttributeError, IndexError):
        return "unknown"


def _basic_authorization(headers) -> tuple[str, str] | None:
    """``Authorization: Basic …`` → ``(user, password)``, sonst ``None``."""
    raw = str(headers.get("Authorization") or "").strip()
    scheme, _, token = raw.partition(" ")
    if scheme.lower() != "basic" or not token.strip():
        return None
    import base64

    try:
        decoded = base64.b64decode(token.strip(), validate=True).decode("utf-8")
    except (ValueError, UnicodeError):
        return None
    user, sep, password = decoded.partition(":")
    if not sep:
        return None
    return user, password


def _start9_proxy_authenticated(state, headers) -> bool:
    """StartOS-Web-UI ohne Konsolen-Token.

    Die Adresse im Log ist ``127.0.0.1`` im Container. Der Browser kommt über
    den Proxy und hat kein ``?t=``. Solange die ``.env`` im Klartext liegt,
    gibt es kein Passwort — die Oberfläche bleibt offen. Ist sie scrambled,
    zählt nur das App-Passwort, nicht der Proxy.
    """
    del headers
    if getattr(state, "managed_by", None) != "start9":
        return False
    if _env_setting(state, "SATSAGE_TRUST_PROXY") != "1":
        return False
    return not _password_is_set(state)




# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


def _eigene_adressen(state: AppState) -> set | None:
    """
    Die derzeit bekannten eigenen Adressen — Grundlage jeder Intern/Extern-
    Unterscheidung. None, solange kein gültiges Wallet konfiguriert ist; dann
    lässt sich über gespeicherte Bäume weder „aktuell" noch „veraltet" sagen.
    """
    ctx = state.wallet_ctx_fuer_ansicht()
    return set(ctx.address_to_wallet) if ctx else None


def _ordner_leeren(pfad: Path, *, behalten: tuple[str, ...] = ()) -> int:
    """Löscht den Inhalt, behält den Ordner. Rückgabe: entfernte Einträge."""
    if not pfad.is_dir():
        return 0
    anzahl = 0
    for kind in list(pfad.iterdir()):
        # Wallet-Alter bleibt: die älteste Transaktion ändert sich nicht.
        if kind.is_file() and kind.name.endswith("_alter.json"):
            continue
        if kind.name in behalten:
            continue
        if kind.is_dir():
            shutil.rmtree(kind)
        else:
            kind.unlink()
        anzahl += 1
    return anzahl


def _header_pfad(state: AppState) -> Path:
    from core.p2p import p2p_headers_path

    return p2p_headers_path(state.immutable_cache_dir)


def _header_tip(state: AppState) -> int | None:
    from core.p2p import header_datei_tip

    return header_datei_tip(_header_pfad(state))


def _datei_loeschen(pfad: Path | None) -> int:
    if pfad is None or not pfad.is_file():
        return 0
    pfad.unlink()
    return 1


def _datei_groesse(pfad: Path | None) -> int:
    if pfad is None or not pfad.is_file():
        return 0
    try:
        return int(pfad.stat().st_size)
    except OSError:
        return 0


def _format_de_zahl(wert: float, *, max_nk: int = 2) -> str:
    """
    Deutsche Zahl: Punkt als Tausendertrenner, Komma als Dezimal.
    Höchstens *max_nk* Nachkommastellen, trailing zeros weg.
    """
    if max_nk < 0:
        max_nk = 0
    gerundet = round(float(wert), max_nk)
    if max_nk == 0:
        ganz = int(gerundet)
        return f"{ganz:,}".replace(",", ".")
    # Feste NK, dann Nullen am Ende streichen (1,50 → 1,5; 1,00 → 1).
    roh = f"{gerundet:.{max_nk}f}"
    if "." in roh:
        ganz_s, nk_s = roh.split(".", 1)
        nk_s = nk_s.rstrip("0")
    else:
        ganz_s, nk_s = roh, ""
    try:
        ganz_fmt = f"{int(ganz_s):,}".replace(",", ".")
    except ValueError:
        ganz_fmt = ganz_s
    if nk_s:
        return f"{ganz_fmt},{nk_s}"
    return ganz_fmt


def format_dateigroesse(bytes_anzahl: int) -> str:
    """
    Lesbare Cache-/Dateigröße.

    Ab 1000 MB → GB (max. 2 Nachkommastellen). Darunter MB/KB/B wie bisher
    (MB mit 1 NK). Tausendertrenner bei großen Zahlen.
    """
    n = int(bytes_anzahl or 0)
    if n <= 0:
        return "0 MB"
    mb = n / (1024 * 1024)
    if mb >= 1000:
        gb = n / (1024 * 1024 * 1024)
        return f"{_format_de_zahl(gb, max_nk=2)} GB"
    if mb >= 0.1:
        return f"{_format_de_zahl(mb, max_nk=1)} MB"
    if n >= 1024:
        kb = n / 1024
        return (
            f"{_format_de_zahl(kb, max_nk=1)} KB "
            f"({_format_de_zahl(mb, max_nk=3)} MB)"
        )
    return f"{n} B ({_format_de_zahl(mb, max_nk=3)} MB)"


# Local-Core / Managed-Config → httpserver.local_core (Re-Export unten).

def _ui_lang_aus_env(werte: dict) -> str:
    """``de`` oder ``en`` aus UI_LANG; Default Deutsch (CLI/Terminal)."""
    roh = str((werte or {}).get("UI_LANG") or "").strip().lower()
    if roh.startswith("en"):
        return "en"
    return "de"


def _ui_lang_fuer_web(
    werte: dict,
    accept_language: str | None = None,
    client_lang: str | None = None,
) -> str:
    """``de`` oder ``en`` für die Weboberfläche.

    Schickt der Browser seine angezeigte Sprache mit (``X-Satsage-Lang``),
    gilt diese: Servertexte wie Haftungsabsatz und Steuerhinweise müssen zur
    Oberfläche passen, und die Wahl im Browser (``localStorage``) kann von
    ``UI_LANG`` abweichen — etwa nach einer Neuinstallation, die die
    ``.env`` ersetzt, den Browserspeicher aber nicht.

    Sonst gewinnt eine ausdrückliche Wahl (``UI_LANG``). Ohne sie entscheidet
    der Browser über ``Accept-Language`` — umbrelOS reicht seine eigene
    Spracheinstellung nicht an Apps durch, das ist also das einzige Signal.
    Gibt auch der nichts her, ist Englisch die Vorgabe: die Web-GUI hat im
    App Store internationales Publikum. Die Terminal-Steuerung bleibt davon
    unberührt und antwortet weiter auf Deutsch.
    """
    from core import i18n

    client = i18n.client_lang(client_lang)
    if client:
        return client
    roh = str((werte or {}).get("UI_LANG") or "").strip().lower()
    if roh.startswith("en"):
        return "en"
    if roh.startswith("de"):
        return "de"
    return _sprache_aus_accept_language(accept_language) or "en"


def _pfad_unter(kind: Path, eltern: Path) -> bool:
    try:
        kind.relative_to(eltern)
        return True
    except (ValueError, TypeError):
        return False


def _payload_bool(payload: dict, *keys, default: bool | None = None) -> bool | None:
    """Erstes gesetztes Bool-Feld aus *payload*; None wenn keines der Keys da ist."""
    for key in keys:
        if key not in payload:
            continue
        roh = payload.get(key)
        if isinstance(roh, str):
            return roh.strip().lower() in ("1", "true", "ja", "yes", "on")
        return bool(roh)
    return default


def _wallet_watch_status() -> dict:
    try:
        from core import wallet_watch

        return wallet_watch.wallet_watch_status()
    except Exception:
        return {"running": False}


def _loesche_source_stand(state: AppState, *keys: str) -> None:
    """sources_last für geänderte Quellen leeren — sonst bleibt die Pille grün."""
    if not keys or not getattr(state, "sources_last", None):
        return
    keyset = {str(k) for k in keys}
    neu: list = []
    for eintrag in state.sources_last:
        if not isinstance(eintrag, dict):
            continue
        if str(eintrag.get("key") or "") in keyset:
            d = dict(eintrag)
            d["reachable"] = None
            d["error"] = ""
            d["peer_count"] = 0
            d["peer_hosts"] = []
            d["software"] = ""
            d["software_raw"] = ""
            neu.append(d)
        else:
            neu.append(eintrag)
    state.sources_last = neu


# Electrs-Verbindungsentsorgung + Wallet-Tip-Sync → httpserver.wallet_sync (Re-Export unten).

# Empfang-/Mempool-Helfer → httpserver.empfang (Re-Export unten).
# Import-Payload → httpserver.import_payload (Re-Export unten).
# Historie-Nachzug → httpserver.historie_nachzug (Re-Export unten).
# TLS-Auto / P2P → httpserver.tls_p2p (Re-Export unten).
# Local-Core / Managed-Config → httpserver.local_core (Re-Export unten).


from httpserver.steuer import (  # noqa: E402
    _alle_gecachten_utxos,
    _alle_gecachten_verlaeufe,
    _selbstanzeige_report,
    _steuer_auswertung,
    _steuer_grundlage,
    _steuer_verlauf_ohne_phantom_unspent,
    _utxo_schluessel,
)


from httpserver.trace_helpers import (  # noqa: E402
    _ingress_veraltet,
    _stop_before_ts_aus_payload,
    _trace_ein_utxo_tief,
    _trace_offen_basis,
    _trace_offen_steuer,
    _trace_offen_tief,
    _utxos_fuer_trace,
    _wallet_name_fuer_utxo,
)


# Job-API: Domänenmodul (Modularisierung Slice 1). Öffentliche Namen bleiben.
from httpserver.api.auth_session import (  # noqa: E402
    api_delete_app_password,
    api_save_app_password,
    api_unlock_env,
)


from httpserver.api.config_ui import (  # noqa: E402
    api_config,
    api_save_hinweis_onchain,
    api_save_lernhinweise_plebs,
    api_save_llm,
    api_save_start_sync,
    api_save_status_mail,
    api_save_ui_lang,
    api_save_fifo_strategie,
    api_save_ui_theme,
    api_save_zuordnung,
    registriere_status_mail_hook,
    _ui_theme_aus_env,
)


from httpserver.api.jobs import (  # noqa: E402
    api_cancel_job,
    api_job,
    api_jobs,
)


from httpserver.api.p2p_walk import api_p2p_walk_abgleich  # noqa: E402


from httpserver.logbereich import api_logbereich  # noqa: E402


from httpserver.api.source import (  # noqa: E402
    api_clear_source,
    api_header_vorab,
    api_lade_electrum_server,
    api_local_core_accept,
    api_oeffentliche_electrum,
    api_rescan,
    api_rescan_alle,
    api_mempool_probe,
    api_p2p_scan_zeit,
    api_save_mempool,
    api_save_source,
    api_source_status,
)


from httpserver.api.wallets import (  # noqa: E402
    api_alle_utxos,
    api_cache_wallet_leeren,
    api_cache_wallet_zeilen,
    api_deskriptor_pruefen,
    api_lab_faucet_senden,
    api_probe,
    api_save_wallets,
    api_sparrow_import,
    api_wallet_empfang,
    api_wallet_export_adressen_nachziehen,
    api_wallet_export_import,
    api_wallet_export_import_pfade,
    api_wallet_export_suchen,
    api_wallet_tip_sync,
    api_wallet_utxos,
    api_wallets_cache_vorschau,
)


from httpserver.api.trace import (  # noqa: E402
    api_trace,
    api_trace_alle,
    api_trace_gespeichert,
    api_trace_knoten,
    api_trace_pfad,
    api_verlauf,
)


from httpserver.api.tax import (  # noqa: E402
    api_save_bericht_wallet,
    api_save_steuer,
    api_save_steuer_person,
    api_selbstanzeige_kandidaten,
    api_tax,
    api_tax_herkunftsnetz,
)


from httpserver.api.psbt import api_psbt_auswahl, api_psbt_erzeugen, api_psbt_max  # noqa: E402
from httpserver.api.psbt_umzug import api_tools_quanten_psbt  # noqa: E402
from httpserver.api.tools import (  # noqa: E402
    api_address_owner,
    api_fee_suggestion,
    api_tools_adresse,
    api_tools_cache_suche,
    api_tools_quanten_adresse,
    api_tools_quanten_bestand,
    api_tools_quanten_klaeren,
    api_tools_schatzsuche,
    api_tools_tx_beteiligung,
)


from httpserver.api.labels_sanctions_exchange import (  # noqa: E402
    api_exchange_reports,
    api_exchange_reports_import,
    api_exchange_reports_vorschau,
    api_exchange_reports_loesche,
    api_exchange_zuordnungen,
    api_exchange_zuordnungen_loeschen,
    api_exchange_zuordnungen_fortschritt,
    api_exchange_zuordnungen_vorschlagen,
    api_exchange_zuordnungen_automatch,
    api_exchange_zuordnung_setzen,
    api_labels,
    api_labels_import,
    api_labels_update,
    api_labels_verwerfen,
    api_sanctions,
    api_sanctions_check,
    api_sanctions_check_ergebnis,
    api_sanctions_check_verwerfen,
    api_sanctions_import,
    api_sanctions_update,
    _sanctions_get_tx_pool,
)


from httpserver.api.price_llm_lab import (  # noqa: E402
    api_llm_chat,
    api_llm_context,
    api_llm_status,
    api_price,
    api_price_bekannt,
    api_price_history,
    api_price_history_sync,
    api_price_import,
    _llm_werkzeug,
)


from httpserver.api.utxos_cache import (  # noqa: E402
    api_cache_leeren,
    api_cache_stats,
    api_cache_unreferenziert,
    api_cache_unreferenziert_loeschen,
    _aktive_cache_kennungen,
    _aktive_utxo_refs,
    _cache_baum_stats,
    _cache_datei_kennung,
    _cache_datei_stats,
    _cache_kennung_hat_dateien,
    _cache_utxo_schluessel,
    _platte_cache_stats,
    _unreferenzierte_cache_pfade,
    _unreferenzierter_cache_bericht,
    _utxo_refs_aus_datei,
    _wallet_cache_belegung,
    _wallet_cache_loeschen,
    _wallet_cache_loeschen_kennung,
    _wallet_cache_pfade,
    _wallet_cache_pfade_kennung,
    _wallet_cache_umfang,
)


from httpserver.wallet_export import (  # noqa: E402
    _INDEXER_WARTE_S,
    _INDEXER_WARTE_SCHRITT_S,
    _electrum_indexer,
    _entfernte_wallets,
    _export_adresse_familie,
    _export_adressen_fuer_wallet,
    _export_adressen_nachziehen_meta,
    _export_eintraege_fuer_wallet,
    _export_script_familie,
    _indexer_konfiguriert,
    _wallet_export_anlegen_und_cache,
    _wallets_aus_payload,
    _wallets_config_gesperrt,
    _warte_auf_eigenen_indexer,
)




from httpserver.empfang import (  # noqa: E402
    _adresse_hat_history,
    _cache_bekannt_adressen,
    _eigener_fulcrum_client,
    _empfang_antwort,
    _empfang_aus_cache_schaetzung,
    _empfang_electrum_client,
    _empfang_finalize,
    _empfang_gehoert_zu_wallet,
    _empfang_max_index,
    _merke_own_fulcrum_client,
    _mit_mempool_pending,
    _naechste_freie_empfang_electrs,
    _next_receive_index_from_cache,
    _oeffentlicher_fulcrum_fuer_empfang,
    _query_flag,
    _schaerfe_empfang_nach_sync,
    _seed_wallet_ctx_aus_caches,
    _sortierung,
    _verlauf_anhang_fuer_xpub,
    _verlaufs_anhang,
)



from httpserver.import_payload import (  # noqa: E402
    _dateien_aus_import_payload,
)


from httpserver.historie_nachzug import (  # noqa: E402
    starte_historie_nachzug_taeglich,
)


from httpserver.tls_p2p import (  # noqa: E402
    _breche_p2p_jobs_ab,
    _live_p2p_peers,
    _persist_tls_auto,
)


from httpserver.local_core import (  # noqa: E402
    _BRIDGE_QUELLEN,
    _BRIDGE_SCHLUESSEL,
    _apply_local_core_runtime,
    _datenquellen_config_gesperrt,
    _discover_local_core_cached,
    _local_core_hint_logged,
    _local_core_probe_cache,
    _local_core_runtime_logged,
    _local_core_status_for_api,
    _log_local_core_hint_once,
    _managed_hint,
    _specter_labels_for_api,
)



from httpserver.wallet_sync import (  # noqa: E402
    _tip_sync_abbrechen,
    _verwerfe_electrs_verbindungen,
    starte_wallet_aktualisierung,
    tip_sync_laeuft,
)


from httpserver.api.health import (  # noqa: E402
    api_health,
)

from httpserver.handler_auth import HandlerAuthMixin  # noqa: E402
from httpserver.handler_static import HandlerStaticMixin  # noqa: E402
from httpserver.handler_download import HandlerDownloadMixin  # noqa: E402
from httpserver.handler_sse import HandlerSseMixin  # noqa: E402

from httpserver.splash import (  # noqa: E402
    _splash_bei_browser,
    _splash_laden,
    _splash_schliessen,
    _splash_start,
    _splash_text,
    _splash_timeout_wache,
    lauf_splash_kind_einstieg,
)
from httpserver.main_cli import (  # noqa: E402
    _http_debug_log,
    _http_loop_bis_strg_c,
    _httpd_binden,
    _konsole_auf_utf8,
    _oeffne_browser_sicher,
    _port_belegt_errno,
    build_argumente,
    main_cli,
)



# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


def _client_weg(exc: BaseException | None) -> bool:
    """Browser/Tab zu — Verbindung weg; kein Fehler fürs Terminal."""
    if exc is None:
        return False
    if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
        return True
    if isinstance(exc, ConnectionError):
        return True
    if isinstance(exc, OSError):
        win = getattr(exc, "winerror", None)
        if win in (10053, 10054):  # WSAECONNABORTED / WSAECONNRESET
            return True
        if exc.errno in (
            errno.EPIPE,
            errno.ECONNRESET,
            getattr(errno, "ECONNABORTED", -1),
        ):
            return True
    return False


def _shutdown_rauschen(exc: BaseException | None) -> bool:
    """Fehler beim Server-Ende / Client-Weg — nicht ins Terminal speien."""
    if _client_weg(exc):
        return True
    if isinstance(exc, RuntimeError):
        msg = str(exc).lower()
        if "interpreter shutdown" in msg or "cannot schedule new futures" in msg:
            return True
    return False


def _server_faehrt_runter(state) -> bool:
    return bool(getattr(state, "_shutting_down", False))


class QuietThreadingHTTPServer(ThreadingHTTPServer):
    """Unterdrückt Tracebacks bei Client-Abbruch und Server-Shutdown.

    Request-Threads sind Daemon-Threads, ``server_close`` joined sie nicht.
    Sonst hält eine hängende Electrum-Probe (oder SSE) den Prozess nach
    Taste 3 / Strg+C fest — ``ThreadingMixIn`` wartet standardmäßig auf
    jeden Request-Thread, und Ctrl-C kommt dort unter Windows nicht durch.
    """

    daemon_threads = True
    block_on_close = False

    def handle_error(self, request, client_address) -> None:
        err = sys.exc_info()[1]
        if _shutdown_rauschen(err):
            return
        super().handle_error(request, client_address)


class Handler(
    HandlerAuthMixin,
    HandlerStaticMixin,
    HandlerDownloadMixin,
    HandlerSseMixin,
    BaseHTTPRequestHandler,
):
    server_version = "SatSage"
    sys_version = ""

    state: AppState = None  # wird beim Start gesetzt

    # -- Hilfen -------------------------------------------------------------

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self._emit_cookies()
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:",
            )
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except Exception as exc:
            if _client_weg(exc):
                return
            raise

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False, indent=1).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _fehler(self, status: int, message: str) -> None:
        try:
            self._json(status, {"error": message})
        except Exception as exc:
            if _shutdown_rauschen(exc):
                return
            raise

    def _body(self, *, max_bytes: int = 1_000_000) -> dict:
        laenge = int(self.headers.get("Content-Length") or 0)
        if laenge <= 0:
            return {}
        if laenge > max_bytes:
            raise ApiError(413, "Anfrage zu groß.")
        try:
            raw = self.rfile.read(laenge).decode("utf-8")
            if (self.headers.get("Content-Type") or "").split(";", 1)[0].lower() == "application/x-www-form-urlencoded":
                return {key: values[-1] for key, values in parse_qs(raw, keep_blank_values=True).items()}
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise ValueError("JSON-Objekt erwartet")
            return value
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
            raise ApiError(400, f"Ungültiges JSON: {exc}") from exc

    def _redirect(self, location: str) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self._emit_cookies()
        self.end_headers()

    # -- Verteiler ----------------------------------------------------------

    def do_GET(self):
        self._verarbeite("GET")

    def do_POST(self):
        self._verarbeite("POST")

    def do_PUT(self):
        self._verarbeite("PUT")

    def do_DELETE(self):
        self._verarbeite("DELETE")

    def _verarbeite(self, methode: str):
        self._pending_cookie = None
        self._pending_cookies = None
        if _server_faehrt_runter(self.state):
            return
        if not self._host_ok():
            self._fehler(403, "Ungültiger Host-Header.")
            return
        zerlegt = urlparse(self.path)
        pfad = unquote(zerlegt.path)
        query = parse_qs(zerlegt.query, keep_blank_values=True)
        if methode == "GET" and pfad in ("/login", "/login.html"):
            # Passwortseite ist schon die GUI — Splash nicht bis nach dem Login halten.
            _splash_bei_browser()
            self._login_page()
            return
        if pfad == "/api/health" and methode == "GET":
            self._json(200, api_health(self.state))
            return
        # Logo/Favicon für die Login-Seite — ohne die übrige UI-Shell freizugeben.
        if methode == "GET" and pfad in LOGIN_PUBLIC_ASSETS:
            self._statisch(pfad)
            return
        if self._auth_api(methode, pfad):
            return
        auth_ok = self._auth_ok(query)
        if auth_ok:
            _splash_bei_browser()
        if not self._csrf_ok(methode):
            self._fehler(403, "Origin/Referer fehlt oder ist nicht erlaubt.")
            return
        try:
            if pfad.startswith("/api/"):
                if not auth_ok:
                    self._fehler(403, "Anmeldung erforderlich.")
                    return
                if pfad in ("/api/tax/export.csv", "/api/tax/bericht.html"):
                    self._download(pfad, query)
                    return
                if pfad in ("/api/tax/selbstanzeige/bericht.html", "/api/tax/selbstanzeige/export.csv"):
                    # POST: Auswahl im JSON-Körper — über Seiten hinweg kann sie
                    # für eine URL zu lang werden (ISSUES P2).
                    if methode not in ("GET", "HEAD", "POST"):
                        self._fehler(405, "Methode nicht erlaubt.")
                        return
                    self._download_selbstanzeige(pfad, query)
                    return
                if (pfad == "/api/source/status" and methode == "GET" and self._will_ndjson() and query.get("check", ["0"])[0] in ("1", "true", "ja")):
                    self._stream_source_status(query)
                    return
                if pfad == "/api/boot-log" and methode == "GET" and self._will_ndjson():
                    self._stream_boot_log()
                    return
                if pfad == "/api/tax/lots" and methode == "GET":
                    self._stream_tax_lots(query)
                    return
                # Wallet-Suche: bewusst normales JSON (logs[] in der Antwort).
                # NDJSON-Stream endete unter WebKit mit „Load failed“.
                self._json(*self._api(methode, pfad, query))
                return
            if methode == "GET" and pfad in ("/handbuch.html", "/handbuch"):
                if _password_is_set(self.state) and not auth_ok:
                    _splash_bei_browser()
                    self._redirect("/login?next=/handbuch.html")
                else:
                    self._sende_handbuch()
                return
            if methode == "GET":
                if _password_is_set(self.state) and not auth_ok:
                    # Auch Loopback: gesetztes Passwort → Login, nicht nur ?t=.
                    # Der Browser ist offen (sonst käme der GET nicht) — Splash weg,
                    # bevor die Passwortseite darunter liegt.
                    _splash_bei_browser()
                    next_pfad = pfad or "/"
                    if next_pfad == "/":
                        self._redirect("/login?next=/")
                    else:
                        self._redirect("/login?next=" + next_pfad)
                else:
                    # Ohne Passwort: Token (?t=) in der URL belassen — die Web-GUI
                    # liest es clientseitig und entfernt es per history.replaceState.
                    self._statisch(pfad)
                return
            self._fehler(405, "Methode nicht erlaubt.")
        except JobQuotaExceeded as exc:
            self._fehler(429, str(exc))
        except ApiError as exc:
            if exc.status >= 500:
                LOGGER.exception("API-Fehler: %s", _redact_url(self.path))
            self._fehler(exc.status, exc.message)
        except Exception as exc:
            from core.bitcoind_rpc import RpcAllowlistError

            if isinstance(exc, RpcAllowlistError):
                # Dealbreaker T14: klar melden (Flag + ERROR-Log sind gesetzt).
                self._fehler(403, str(exc))
                return
            if _shutdown_rauschen(exc) or _server_faehrt_runter(self.state):
                return
            LOGGER.exception("API-Fehler: %s", _redact_url(self.path))
            try:
                self._fehler(500, "Interner Serverfehler.")
            except Exception as exc2:
                if _shutdown_rauschen(exc2):
                    return
                raise

    def _api(self, methode: str, pfad: str, query: dict) -> tuple[int, dict]:
        state = self.state
        teile = [t for t in pfad.split("/") if t][1:]  # ohne 'api'
        # Nur ein mitgeschickter Header zählt. Ein fehlender Header ist kein
        # leerer String — sonst würde die deutsche Vorgabe für Aufrufer ohne
        # Sprachkontext (Export, Tests) auf die englische Web-Vorgabe kippen.
        accept_language = (
            self.headers.get("Accept-Language")
            if "Accept-Language" in self.headers else None
        )
        client_lang = (
            self.headers.get("X-Satsage-Lang")
            if "X-Satsage-Lang" in self.headers else None
        )

        if teile == ["config"] and methode == "GET":
            return 200, api_config(
                state, query, accept_language, client_lang,
            )
        if teile == ["config", "wallets"] and methode == "PUT":
            return 200, api_save_wallets(state, self._body())
        if teile == ["config", "wallets", "cache-vorschau"] and methode == "POST":
            return 200, api_wallets_cache_vorschau(state, self._body())
        if teile == ["config", "source"] and methode == "PUT":
            return 200, api_save_source(state, self._body())
        if (
            len(teile) == 3
            and teile[0] == "config"
            and teile[1] == "source"
            and methode == "DELETE"
        ):
            return 200, api_clear_source(state, teile[2])
        if teile == ["config", "electrum-servers"] and methode == "POST":
            return 200, api_lade_electrum_server(state, self._body())
        if teile == ["config", "mempool"] and methode == "PUT":
            return 200, api_save_mempool(state, self._body())
        if teile == ["config", "mempool", "probe"] and methode == "GET":
            return 200, api_mempool_probe(state)
        if teile == ["config", "start-sync"] and methode == "PUT":
            return 200, api_save_start_sync(state, self._body())
        if teile == ["config", "app-password"] and methode == "PUT":
            # Proxy-Anmeldung endet mit dem Hash. Die Sitzung muss im selben
            # Antwort-Cookie stehen, sonst fällt der nächste Aufruf auf
            # „Token fehlt“.
            payload = api_save_app_password(state, self._body())
            self._login_succeeded()
            return 200, payload
        if teile == ["config", "app-password"] and methode == "POST":
            # Löschen per POST (Body); DELETE+Body bricht in manchen Browsern ab.
            body = self._body()
            aktion = str(body.get("action") or body.get("op") or "").strip().lower()
            if aktion in ("delete", "remove", "clear", "loeschen", "löschen"):
                payload = api_delete_app_password(state, body)
                self._login_succeeded()
                return 200, payload
            raise ApiError(400, "Unbekannte app-password-Aktion.")
        if teile == ["config", "app-password"] and methode == "DELETE":
            payload = api_delete_app_password(state, self._body())
            self._login_succeeded()
            return 200, payload
        if teile == ["config", "unlock-env"] and methode == "POST":
            return 200, api_unlock_env(state, self._body())
        if teile == ["config", "ui-lang"] and methode == "PUT":
            return 200, api_save_ui_lang(state, self._body())
        if teile == ["config", "ui-theme"] and methode == "PUT":
            return 200, api_save_ui_theme(state, self._body())
        if teile == ["config", "fifo-strategie"] and methode == "PUT":
            return 200, api_save_fifo_strategie(state, self._body())
        if teile == ["config", "lernhinweise-plebs"] and methode == "PUT":
            return 200, api_save_lernhinweise_plebs(state, self._body())
        if teile == ["config", "steuer"] and methode == "PUT":
            return 200, api_save_steuer(state, self._body())
        if teile == ["config", "zuordnung"] and methode == "PUT":
            return 200, api_save_zuordnung(state, self._body())
        if teile == ["config", "person"] and methode == "PUT":
            return 200, api_save_steuer_person(state, self._body())
        if teile == ["config", "bericht-wallet"] and methode == "PUT":
            return 200, api_save_bericht_wallet(state, self._body())
        if teile == ["config", "hinweis-onchain"] and methode == "PUT":
            return 200, api_save_hinweis_onchain(state, self._body())
        if teile == ["config", "llm"] and methode == "PUT":
            return 200, api_save_llm(state, self._body())
        if teile == ["config", "status-mail"] and methode == "PUT":
            return 200, api_save_status_mail(state, self._body())
        if teile == ["wallets", "probe"] and methode == "POST":
            return 200, api_probe(state, self._body())
        if len(teile) == 3 and teile[0] == "wallets" and teile[2] == "utxos" and methode == "GET":
            return 200, api_wallet_utxos(state, teile[1], query)
        if len(teile) == 3 and teile[0] == "wallets" and teile[2] == "empfang" and methode == "GET":
            return 200, api_wallet_empfang(state, teile[1])
        if teile == ["lab", "faucet-senden"] and methode == "POST":
            return 200, api_lab_faucet_senden(state, self._body())
        if teile == ["utxos"] and methode == "GET":
            return 200, api_alle_utxos(state, query)
        if teile == ["sanctions"] and methode == "GET":
            return 200, api_sanctions(state, query)
        if teile == ["sanctions", "update"] and methode == "POST":
            return 202, api_sanctions_update(state, self._body())
        if teile == ["sanctions", "import"] and methode == "POST":
            # Bis ~55 MB Base64 (Voll-ZIP Labels-ähnlich; Sanktionen meist kleiner).
            return 200, api_sanctions_import(
                state, self._body(max_bytes=60 * 1024 * 1024)
            )
        if teile == ["sanctions", "check"] and methode == "POST":
            return 202, api_sanctions_check(state, self._body())
        if teile == ["sanctions", "check"] and methode == "GET":
            return 200, api_sanctions_check_ergebnis(state, query)
        if teile == ["sanctions", "check"] and methode == "DELETE":
            return 200, api_sanctions_check_verwerfen(state)
        if teile == ["labels"] and methode == "GET":
            return 200, api_labels(state, query)
        if teile == ["labels"] and methode == "POST":
            return 200, api_labels_update(state, self._body())
        if teile == ["labels", "import"] and methode == "POST":
            # Vollbestand ~37 MB → Base64 ~50 MB.
            return 200, api_labels_import(
                state, self._body(max_bytes=80 * 1024 * 1024)
            )
        if teile == ["labels"] and methode == "DELETE":
            return 200, api_labels_verwerfen(state, query)
        if teile == ["exchange-reports"] and methode == "GET":
            return 200, api_exchange_reports(state, query)
        if teile == ["exchange-reports", "vorschau"] and methode == "POST":
            return 200, api_exchange_reports_vorschau(
                state, self._body(max_bytes=45 * 1024 * 1024)
            )
        if teile == ["exchange-reports", "import"] and methode == "POST":
            return 200, api_exchange_reports_import(
                state, self._body(max_bytes=45 * 1024 * 1024)
            )
        if teile == ["exchange-reports"] and methode == "DELETE":
            return 200, api_exchange_reports_loesche(state, query)
        if teile == ["exchange-reports", "zuordnungen"] and methode == "GET":
            return 200, api_exchange_zuordnungen(state, query)
        if teile == ["exchange-reports", "zuordnungen"] and methode == "DELETE":
            return 200, api_exchange_zuordnungen_loeschen(state, query)
        if teile == ["exchange-reports", "zuordnungen", "fortschritt"] and methode == "GET":
            return 200, api_exchange_zuordnungen_fortschritt(state, query)
        if teile == ["exchange-reports", "zuordnungen", "vorschlagen"] and methode == "POST":
            return 200, api_exchange_zuordnungen_vorschlagen(state, self._body())
        if teile == ["exchange-reports", "zuordnungen", "automatch"] and methode == "POST":
            return 200, api_exchange_zuordnungen_automatch(state, self._body())
        if teile == ["exchange-reports", "zuordnungen"] and methode == "POST":
            return 200, api_exchange_zuordnung_setzen(state, self._body())
        if teile == ["source", "status"] and methode == "GET":
            return 200, api_source_status(state, query)
        if teile == ["logbereich"] and methode == "POST":
            return 200, api_logbereich(state, self._body(max_bytes=256 * 1024))
        if teile == ["source", "oeffentlich"] and methode == "POST":
            return 200, api_oeffentliche_electrum(state, self._body())
        if teile == ["source", "local-core"] and methode == "POST":
            return 200, api_local_core_accept(state, self._body())
        if teile == ["llm", "status"] and methode == "GET":
            return 200, api_llm_status(state, query)
        if teile == ["price"] and methode == "GET":
            return 200, api_price(state, query)
        if teile == ["price", "bekannt"] and methode == "GET":
            return 200, api_price_bekannt(state, query)
        if teile == ["price", "history"] and methode == "GET":
            return 200, api_price_history(state, query)
        if teile == ["price", "history", "sync"] and methode == "POST":
            return 200, api_price_history_sync(state, self._body())
        if teile == ["price", "import"] and methode == "POST":
            return 200, api_price_import(state, self._body())
        if teile[:2] == ["llm", "context"]:
            if methode != "GET":
                raise ApiError(405, "Nur Lesen — der Assistent startet keine Jobs.")
            return 200, api_llm_context(state, teile[2:], query)
        if teile == ["llm", "chat"] and methode == "POST":
            return 200, api_llm_chat(state, self._body())
        if teile == ["address", "owner"] and methode == "GET":
            return 200, api_address_owner(state, query)
        if teile == ["fee", "suggestion"] and methode == "GET":
            return 200, api_fee_suggestion(state, query)
        if teile == ["psbt", "auswahl"] and methode == "POST":
            return 200, api_psbt_auswahl(state, self._body(max_bytes=8 * 1024 * 1024))
        if teile == ["psbt", "erzeugen"] and methode == "POST":
            return 200, api_psbt_erzeugen(state, self._body(max_bytes=64 * 1024))
        if teile == ["psbt", "max"] and methode == "POST":
            return 200, api_psbt_max(state, self._body(max_bytes=64 * 1024))
        if teile == ["tools", "adresse"] and methode == "POST":
            return 200, api_tools_adresse(state, self._body())
        if teile == ["tools", "cache-suche"] and methode == "POST":
            return 202, api_tools_cache_suche(state, self._body())
        if teile == ["tools", "tx-beteiligung"] and methode == "POST":
            antwort = api_tools_tx_beteiligung(state, self._body())
            return (202, antwort) if antwort.get("id") else (200, antwort)
        if teile == ["tools", "schatzsuche"] and methode == "POST":
            return 202, api_tools_schatzsuche(state, self._body())
        if teile == ["tools", "quanten-adresse"] and methode == "POST":
            return 200, api_tools_quanten_adresse(state, self._body())
        if teile == ["tools", "quanten-bestand"] and methode == "POST":
            return 202, api_tools_quanten_bestand(state, self._body())
        if teile == ["tools", "quanten-klaeren"] and methode == "POST":
            return 202, api_tools_quanten_klaeren(state, self._body())
        if teile == ["tools", "quanten-psbt"] and methode == "POST":
            return 200, api_tools_quanten_psbt(state, self._body())
        if teile == ["tax"] and methode == "GET":
            return 200, api_tax(
                state, query, accept_language, client_lang,
            )
        if teile == ["tax", "herkunftsnetz"] and methode == "GET":
            return 200, api_tax_herkunftsnetz(
                state, query, accept_language, client_lang,
            )
        if teile == ["tax", "selbstanzeige", "kandidaten"] and methode == "GET":
            return 200, api_selbstanzeige_kandidaten(state, query)
        if teile == ["trace", "alle"] and methode == "POST":
            return 202, api_trace_alle(state, self._body())
        if teile == ["trace"] and methode == "POST":
            body = api_trace(state, self._body())
            # Cache-Hit: 200 sofort. Live-Job: 202 Accepted.
            return (200 if body.get("from_cache") else 202), body
        if teile == ["trace"] and methode == "GET":
            return 200, api_trace_gespeichert(state, query)
        if teile == ["trace", "knoten"] and methode == "GET":
            return 200, api_trace_knoten(state, query)
        if teile == ["trace", "pfad"] and methode == "GET":
            return 200, api_trace_pfad(state, query)
        if teile == ["config", "deskriptor"] and methode == "POST":
            return 200, api_deskriptor_pruefen(state, self._body())
        if teile == ["config", "sparrow-import"] and methode == "POST":
            return 200, api_sparrow_import(state, self._body())
        if teile == ["config", "wallet-export-import"] and methode == "POST":
            return 200, api_wallet_export_import(state, self._body())
        if teile == ["config", "wallet-export-suchen"] and methode == "POST":
            # NDJSON-Stream läuft in _verarbeite (nicht hier), sonst doppelte Antwort.
            return 200, api_wallet_export_suchen(state)
        if teile == ["config", "wallet-export-import-pfade"] and methode == "POST":
            return 200, api_wallet_export_import_pfade(state, self._body())
        if teile == ["config", "wallet-export-adressen-nachziehen"] and methode == "POST":
            return 200, api_wallet_export_adressen_nachziehen(state, self._body())
        if teile == ["verlauf"] and methode == "POST":
            return 202, api_verlauf(state, self._body())
        if teile == ["cache", "unreferenziert"] and methode == "GET":
            return 200, api_cache_unreferenziert(state)
        if teile == ["cache", "unreferenziert"] and methode == "DELETE":
            return 200, api_cache_unreferenziert_loeschen(state)
        if teile == ["cache", "stats"] and methode == "GET":
            return 200, api_cache_stats(state)
        if teile == ["cache", "wallets"] and methode == "GET":
            return 200, api_cache_wallet_zeilen(state)
        if teile == ["cache"] and methode == "DELETE":
            return 200, api_cache_leeren(state)
        if len(teile) == 2 and teile[0] == "cache" and methode == "DELETE":
            return 200, api_cache_wallet_leeren(state, teile[1])
        if teile == ["headers"] and methode == "POST":
            return 202, api_header_vorab(state)
        if teile == ["p2p", "scan-zeit"] and methode == "GET":
            return 200, api_p2p_scan_zeit(state, query)
        if teile == ["p2p", "walk-abgleich"] and methode == "POST":
            return 202, api_p2p_walk_abgleich(state)
        if teile == ["jobs", "rescan"] and methode == "POST":
            return 202, api_rescan(state, self._body())
        if teile == ["jobs", "rescan-alle"] and methode == "POST":
            return 202, api_rescan_alle(state)
        if teile == ["gui-bereit"] and methode == "POST":
            # Oberfläche kann „Aktualisieren“ — Start-Nachzug darf loslegen.
            state.merke_gui_bereit()
            return 200, {"ok": True}
        if teile == ["jobs", "wallet-sync"] and methode == "POST":
            return 202, api_wallet_tip_sync(state, self._body())
        if teile == ["jobs"] and methode == "GET":
            return 200, api_jobs(state, query)
        if len(teile) == 2 and teile[0] == "jobs" and methode == "GET":
            return 200, api_job(state, teile[1])
        if len(teile) == 2 and teile[0] == "jobs" and methode == "DELETE":
            return 200, api_cancel_job(state, teile[1])

        raise ApiError(404, f"Unbekannter Endpunkt: {methode} {pfad}")

    def log_message(self, format, *args):  # noqa: A002
        """Keine Zugriffsprotokolle — die Pfade enthalten Wallet-Kennungen."""


def wende_datenpfade_an(args) -> None:
    """Übernimmt --data-dir / SATSAGE_DATA_DIR und optionale Einzelpfade."""
    from core import paths as pfade

    data_dir = getattr(args, "data_dir", None)
    if data_dir:
        pfade.setze_data_dir(data_dir)
    pfade.aktualisiere_modulkonstanten()
    # Immer setzen, auch auf None: sonst bleibt ein vorheriger Testlauf stehen.
    pfade.setze_log_dir(getattr(args, "log_dir", None))
    pfade.setze_exchange_dir(getattr(args, "exchange_dir", None))


def build_state(args) -> AppState:
    # Damit main._load_dotenv() dieselbe Datei sieht wie --env / AppState.
    wende_datenpfade_an(args)
    if args.env:
        main.ENV_FILE = Path(args.env)
    if args.cache_dir:
        main.UTXO_CACHE_DIR = Path(args.cache_dir)
    if args.immutable_cache_dir:
        # fulcrum._block_time_for_height liest global IMMUTABLE_CACHE_DIR —
        # sonst Mainnet-Header-Zeiten auf Regtest-Höhen (Alter nur 1T/377T).
        main.IMMUTABLE_CACHE_DIR = Path(args.immutable_cache_dir)
    state = AppState(
        env_path=Path(args.env or main.ENV_FILE),
        cache_dir=Path(args.cache_dir or main.UTXO_CACHE_DIR),
        immutable_cache_dir=Path(args.immutable_cache_dir or main.IMMUTABLE_CACHE_DIR),
        # Ohne eigene Angabe das Verzeichnis der Listen. Vorher stand hier
        # None — dann lieferte check_ergebnis_pfad() ebenfalls None, und das
        # Ergebnis des minutenlangen Prüflaufs wurde weder geschrieben noch
        # gelesen. Still, und deshalb lange unbemerkt.
        sanctions_dir=(
            Path(args.sanctions_dir) if args.sanctions_dir
            else sanctioned.SANCTIONED_CACHE_DIR
        ),
        label_dir=Path(args.label_dir) if args.label_dir else None,
        exchange_reports_dir=(
            Path(args.exchange_dir) if getattr(args, "exchange_dir", None)
            else None
        ),
    )
    _seed_managed_password(state)
    registriere_status_mail_hook(state)
    return state


class EingebetteterServer:
    """
    Hintergrund-HTTP für Einbettung (Specter-iframe o. ä.).

    Läuft im selben Prozess als Daemon-Thread — kein Multiprocessing.
    """

    def __init__(
        self,
        *,
        state: AppState,
        httpd: ThreadingHTTPServer,
        thread: threading.Thread,
        bind: str,
        port: int,
    ):
        self.state = state
        self.httpd = httpd
        self.thread = thread
        self.bind = bind
        self.port = port

    @property
    def token(self) -> str:
        return self.state.token

    @property
    def url(self) -> str:
        return f"http://{self.bind}:{self.port}/?t={self.token}"

    def stop(self) -> None:
        try:
            self.httpd.shutdown()
        finally:
            self.httpd.server_close()


def _port_erreichbar(bind: str, port: int, *, timeout: float = 0.2) -> bool:
    """True, wenn unter *bind*:*port* schon etwas annimmt (Windows: SO_REUSEADDR)."""
    if int(port) <= 0:
        return False
    try:
        with socket.create_connection((bind, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def starte_im_hintergrund(
    state: AppState | None = None,
    *,
    port: int = DEFAULT_PORT,
    bind: str | None = None,
    args=None,
    header_vorab: bool = False,
) -> EingebetteterServer:
    """
    Startet die Web-GUI in einem Daemon-Thread.

    Bevorzugt *port*; ist er belegt, nimmt der Server einen freien Port
    (``0``). Kein Browser-Autostart — der Aufrufer liefert die URL weiter
    (iframe / neuer Tab).
    """
    if state is None:
        if args is None:
            args = build_argumente().parse_args([])
        state = build_state(args)

    bind = _bind_host(bind, state=state, args=args)
    Handler.state = state

    ziel = int(port)
    # HTTPServer.allow_reuse_address ist unter Windows oft wirkungslos gegen
    # „Port belegt“ — erst verbinden, dann ggf. auf Port 0 ausweichen.
    if ziel > 0 and _port_erreichbar(bind, ziel):
        ziel = 0
    try:
        httpd = QuietThreadingHTTPServer((bind, ziel), Handler)
    except OSError:
        httpd = QuietThreadingHTTPServer((bind, 0), Handler)

    tatsaechlich = int(httpd.server_address[1])
    thread = threading.Thread(
        target=httpd.serve_forever,
        kwargs={"poll_interval": 0.05},
        daemon=True,
        name="satsage-webgui",
    )
    thread.start()

    try:
        _log_local_core_hint_once(state)
    except Exception:
        pass

    if header_vorab:
        starte_header_vorab(state)

    return EingebetteterServer(
        state=state,
        httpd=httpd,
        thread=thread,
        bind=bind,
        port=tatsaechlich,
    )


#: Mindestabstand zwischen Header-Tip-Checks (Peer schon am Tip → idle).
HEADER_VORAB_COOLDOWN_S = 15 * 60


def starte_header_vorab(state: AppState, *, nur_wenn_leer: bool = False) -> None:
    """
    Block-Header ab SegWit im Hintergrund.

    Unabhängig von eingetragenen Wallets. ``nur_wenn_leer``: nur wenn die
    Datei fehlt oder nur der SegWit-Anker da ist.

    Ohne ``nur_wenn_leer``: Tip-Nachzug höchstens alle
    ``HEADER_VORAB_COOLDOWN_S`` (kein Spam durch Peer-Takt / Job-Poll).
    """
    from bip158_scanner import vorab_block_header
    from core.jobs import Fortschritt, herzschlag
    from core.p2p import SEGWIT_HEIGHT, header_cache_leer, header_datei_tip

    from core.chain_sources import p2p_utxo_entdeckung_frei

    env = state.env().values()
    if env.get("BIP158_P2P", "1").strip().lower() in ("0", "false", "nein", "off"):
        return
    if state.header_job_id:
        laufend = state.jobs.get(state.header_job_id)
        if laufend is not None and laufend.status == "running":
            return

    tip_vor = header_datei_tip(_header_pfad(state))
    cache_ok = tip_vor is not None and tip_vor > SEGWIT_HEIGHT
    if nur_wenn_leer and not header_cache_leer(
        _header_pfad(state), start_height=SEGWIT_HEIGHT,
    ):
        return
    # Gefüllter Cache: Cooldown — sonst Peer-Takt alle paar Sekunden.
    if cache_ok and time.monotonic() < float(
        getattr(state, "header_vorab_naechstes", 0.0) or 0.0
    ):
        return
    if cache_ok and nur_wenn_leer:
        return
    # Herkunft bleibt zu. Header nur, wenn P2P den UTXO-Bestand trägt.
    if not p2p_utxo_entdeckung_frei(env):
        return

    label = (
        "Block-Header Tip-Nachzug"
        if cache_ok
        else "Block-Header ab SegWit"
    )

    def lauf(job):
        stand = Fortschritt(job)
        halt = threading.Event()
        threading.Thread(
            target=herzschlag, args=(stand, halt), daemon=True,
        ).start()
        try:
            def log(text: str) -> None:
                job.raise_if_cancelled()
                stand.phase(text)
                print(text, flush=True)

            tip = vorab_block_header(
                env,
                cache_dir=state.cache_dir,
                immutable_dir=state.immutable_cache_dir,
                on_log=log,
            )
            # Auch bei unverändertem Tip: lange Pause bis zum nächsten Check.
            state.header_vorab_naechstes = (
                time.monotonic() + HEADER_VORAB_COOLDOWN_S
            )
            job.message = (
                f"Header bis Block {tip:,}.".replace(",", ".")
                if tip else "Header-Vorab ohne Tip."
            )
            return {"tip": tip}
        finally:
            halt.set()
            stand.close()

    # Cooldown schon vor Start setzen — parallele API-Calls starten sonst
    # dutzende Jobs, bevor der erste finished_at hat.
    if cache_ok:
        state.header_vorab_naechstes = time.monotonic() + HEADER_VORAB_COOLDOWN_S
    job = state.jobs.start("headers", label, lauf)
    state.header_job_id = job.id


if __name__ == "__main__":
    raise SystemExit(main_cli())
