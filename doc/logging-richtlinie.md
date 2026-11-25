# Log-Richtlinie (Web-GUI + gespiegelter Strom)

**Stand:** 2026-09-15  
**Verankert in:** [`web/AGENTS.md`](../web/AGENTS.md) (UI-Konventionen)

## Zweck

Das Log baut **Vertrauen** und hilft bei der **Fehlersuche** — es ist kein Debug-Dump und keine Forensik-Konsole.

- **Erstnutzer:** genug sichtbare Erfolge (Tor startet, erste Peers, Header fertig), bevor sie XPUBs anvertrauen.
- **Alltag:** ruhig, wenn alles steht und das Tool arbeitsbereit ist.
- **Störung:** wieder gesprächig — klar, rechtzeitig, handlungsrelevant.

## Betriebsmodi

| Zustand | Log-Verhalten |
|---------|----------------|
| **Hochfahren / noch nicht bereit** | Gesprächig: nächsten Schritt **ankündigen**, bevor er startet (Tor, Peer-Suche, Header). Erste Erfolge melden. |
| **Arbeitsbereit** (eigene Quellen ok bzw. ≥ **3** Compact-Filter-Peers, Tip aktuell, keine kritische Privatsphäre-Verschlechterung) | **Sparsam:** keine Peer-Feier je neuem Host, kein wiederholtes „Header fertig“, kein Peer-Takt-Ritual. |
| **Problem** | Wieder gesprächig: Abbruch, Timeout, unter kritische Peer-Zahl, Auth/Bind-Thema, Fehler mit Ursache. |
| **Privatsphäre ändert sich** | Immer melden (z. B. Wechsel auf öffentliche Electrum, Opt-in, Verlust der privaten Quelle). |

## Kritische Schwellen (Orientierung)

- **Compact-Filter-Peers:** unter **3** → Log darf/ soll leben (Suche, Tor-Ankündigung, `Verbunden. Compact-Filter-Peer …`); ab **3** → Stille bei weiteren Peers, solange Tip und Betrieb ok.
- **Eigener Node (Electrs/Core):** Ausfall oder „konfiguriert, aber unerreichbar“ → sofort sichtbar.
- **Header-Tip:** unverändert → still; echter Nachzug → eine klare Zeile.

## Form

1. **Ankündigung vor der Arbeit** — nicht danach. Beispiel: *Clearnet ohne Treffer — versuche über Tor…* **bevor** SOCKS-Probe/Binary-Start.
2. **Ergebnis danach** — `Verbunden.…` / Fehler; nicht dieselbe Arbeitszeile wiederholen.
3. **„Moment noch“** nur nach ~90 s ohne neue Zeile (global), kein Job-Namen-Spam.
4. **Wallet-Aktionen:** Name nach der Uhrzeit.
5. **Ein Strom** (`on_log` / NDJSON) — nicht erst im fertigen JSON-Block.
6. **Terminal** bei offener GUI: Fortschritt primär in der Web-GUI; stdout nicht verdoppeln (Prozess-Steuerung / harte Fehler reichen).
7. **Lange Jobs (Start/Ende):** Schwere Vorgänge (`rescan`, `verlauf`, `trace`/`trace-alle`/`trace-tief`, Labels, Sanktionen, Header, Tip-Sync) schreiben greppbare Klammern ins Job-Log:
   - `JOB-START kind=… id=… lauf="…" at=YYYY-MM-DDThh:mm:ss · <Label>`
   - `JOB-ENDE kind=… id=… status=done|failed|cancelled elapsed_s=… dauer=… lauf="…" at=… · <Label>`
   `lauf` steht nur bei den sechs Vergleichsläufen und wird nicht übersetzt: `UTXOs` (Alle Wallets), `Bestand` (Neu scannen eines Wallets), `Herkunft` (Wallet-Knopf), `Historie`, `klären (grau)`, `klären (gelb)`. Die Dauer ist `elapsed_s` auf der `JOB-ENDE`-Zeile derselben `id`. `kind` allein trennt Grau, Gelb und Herkunft nicht.

## Nicht ins Log

- Erfolgreiche Wiederhol-Probes ohne Zustandsänderung  
- Jeder weitere Peer ab dem 4., wenn bereits ≥3 und Tip steht  
- Roh-i18n-Keys, Stacktraces für Normalnutzer (Detail nur wo nötig)  
- Secrets, XPUBs, Tokens, Seed-Hinweise  

## Börsenhistorie

`logs/boerse.log` neben der Datenwurzel (`log_dir()`). Logger `satsage.boerse`. Jede Zeile läuft durch `core.log_redaktion`: Kennungen werden zu `ref:` plus acht Hex-Zeichen, Beträge zu Größenordnungen. Ein Zuordnungslauf schreibt `zuordnung` und `zuordnung_gespeichert` mit Zählern (Auszahlungen, Empfänge, Vorschläge, Lücken). Keine TxIDs, keine Adressen, keine Dateinamen.

## Touch ID (macOS)

Eigene Datei `logs/touchid.log` (nur macOS), zusätzlich Logger `satsage.server.touchid`. Geschrieben wird über `core.touchid.log_event`, das nur Codes, Zahlen, `ja`/`nein`, Dauer, einen 8-Zeichen-Kopf des Account-Hashes und den Dateinamen des Hilfsprogramms durchlässt. Alles andere wird zu `<gefiltert>`. Die stderr-Zeile des Swift-Hilfsprogramms übernimmt es nur in ihrem eigenen Format `satsage-touchid: cmd=… code=… la=… osstatus=… domain_changed=…`. Nie ins Log: Passwort, Passwortlänge, Schlüsselbund-Inhalt, DomainState-Bytes, voller Account-Hash, Pfade mit Benutzernamen, Ausnahmetexte. Felder und Beispiele: [`testprotokoll-touchid-macos.md`](testprotokoll-touchid-macos.md) Abschnitt 4. Tests: `tests/test_touchid_log.py`.

## Für Assistenten / Reviews

Bei Änderungen an Verbindung, Peer-Takt, Header-Vorab, Tor, Quellen-Pillen: diese Richtlinie einhalten. Konkrete Merge-Härte zu Leaks/Seed: [`merge-dealbreakers.md`](merge-dealbreakers.md).
