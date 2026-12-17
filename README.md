# GameBlamer Audio Director 1.0 RC4

Desktop-Batchmaster für Windows ARM64 und x64. Produziert Hörspiele aus von ChatGPT erstellten JSON-Regieplänen: Stimmen, geräuschsynchronisierte Szenen, Musik, Mischautomatik und Export. Kein LM Studio, keine GPU, keine separate Sprachmodell-API.

## Schnellstart

1. Python 3.10+ passend zur Rechnerarchitektur installieren (3.12 empfohlen). FFmpeg inkl. FFprobe in PATH bereitstellen.
2. ZIP vollständig entpacken und **Start.cmd** doppelklicken. Beim ersten Start werden die Python-Abhängigkeiten in einer privaten virtuellen Umgebung installiert.
3. Produktionsplan auswählen (bei der privaten GameBlamer-Ausgabe ist der ARC-RAIDERS-Pilot enthalten). Mehrere Kapitel können nacheinander verarbeitet werden.
4. Cache, Ausgabe und Budget angeben. Der Cache gehört zu einem Budget und sollte niemals gelöscht werden, wenn die Produktion weitergeführt wird.
5. Optional „Verbindung testen“ drücken (0 Credits). Anschließend „Kosten prüfen & produzieren“ drücken, im Browser einmalig ElevenLabs autorisieren und den vom MCP gemeldeten Preis bestätigen.
6. Im Ausgabeordner erscheinen pro Kapitel chapter.wav, chapter.mp3, asset_manifest.json und timeline.json.

Während der Verarbeitung keine Dateien im Cache verschieben. Ein Stopp beendet die Produktion am nächsten sicheren Arbeitspunkt. Ausstehende Provider-Runs werden beim nächsten Start abgefragt, nicht neu gestartet. Wenn ein Start vor Rückgabe der Run-ID abbrach, muss der Auftrag in ElevenLabs geprüft werden.

## Voraussetzungen und Installation

- Windows 10/11, Python 3.10+ mit Tkinter; native ARM64- oder x64-Version. Für den OAuth-Client und die Installation der Abhängigkeiten Internet.
- FFmpeg und FFprobe. Beispielsweise mit Windows Package Manager: `winget install --id Gyan.FFmpeg -e` (Paketverfügbarkeit und Architektur prüfen; ansonsten passenden Build von https://ffmpeg.org/download.html einsetzen). Anschließend neu gestartetes Terminal: `ffmpeg -version` und `ffprobe -version`.
- OAuth-Zugriff auf den gewünschten ElevenLabs-Workspace. Die Anwendung nutzt nur ElevenCreative MCP, keinen heimlichen kostenpflichtigen REST-Fallback. Der Rabatt wird nicht angenommen; es gilt der gemeldete Preis.
- Python-Pakete: `pip install -r requirements.txt`; alternativ direkt `python -m audio_director.gui`.

## Romanregie

ChatGPT adaptiert den Roman in Kapitelpläne, erkennt Sprecher, definiert Stimmen, emotionale Regie, Musik und Geräusche. Die Oberfläche hat eine Schaltfläche „Regieauftrag für ChatGPT“, die den passenden Auftrag und die Formatspezifikation kopiert. Den Roman mitsamt Auftrag in ChatGPT laden, die JSON-Pläne speichern und in den Batchmaster laden. Die lokale Anwendung analysiert Romanprosa **nicht** eigenständig; kein Modell und keine zusätzlichen API-Kosten hierfür. Beim ARC-RAIDERS-Pilot ist die Adaption bereits erledigt.

## Was integriert ist

- MCP-Client mit OAuth, Tool-Erkennung, Kostenschätzung, Freigabe, Start, Statusabfrage, Download und Abrechnung.
- SQLite-Ledger und SHA-256-Audio-Cache, sichere Wiederaufnahme, budgetorientierte Sperren.
- FFprobe misst die tatsächlichen Audiodauern; zeitliche Anker folgen realen Dialoglängen.
- Automatischer Szenenmix: Stereo-Panorama, Hintergrundabsenkung, Looping, einfache Funk-/Lautsprechereffekte und Peak-Limiter; kapitelweiter Loudness-Zielwert -16 LUFS, True-Peak-Ziel -1.5 dBTP.
- Export in 48 kHz WAV (24 Bit) und MP3 (192 kbit/s).

## Status / Einschränkungen

RC4: Die vollständige Kette ist mit simuliertem Anbieter und echter lokaler Audioverarbeitung getestet. Live-OAuth, tatsächliche MCP-Antworten und Kosten auf dem eigenen Workspace sind noch durch einen ersten Pilotlauf zu bestätigen. Bei unerwarteten Antworten, fehlender Kostenschätzung oder nicht zugänglichem Modell stoppt die Software ohne automatischen erneuten Generierungsversuch. Windows ARM64 ist Zielplattform, wurde aber noch nicht auf physischer Hardware geprüft. Eine echte Audio-Hörprobe bleibt nötig, besonders Stimmen und Musik. Das finale Mastering verwendet eine einzelne Loudnorm-Passage, keine garantierte Broadcast-Zertifizierung. Automatisches inhaltliches Roman-Casting geschieht in ChatGPT, nicht im lokalen Programm.

## CLI und Tests

```sh
python -m unittest discover -s tests -v
python -m audio_director.cli private/plan.json output/pilot --cache cache/pilot --budget 3000
```

Zum kostenfreien Rendern eines eigenen vorhandenen Asset-Manifests: `--local-assets private/assets.json`.

Siehe [Produktionsformat](docs/production-format.md), [MCP-Übergabe](docs/mcp-bridge.md), [Regie-Skill](skill/SKILL.md) und [Projektregeln](AGENTS.md). Private Romaninhalte und Stimmzuordnungen bleiben außerhalb des öffentlichen Repositorys.

RC3 veröffentlicht ein OAuth Client-Metadatendokument (CIMD) im öffentlichen Repository und nutzt den festen lokalen Callback-Port 42173. Keine Schlüssel oder Romantexte im Metadatendokument. Fehlermeldungen zeigen die eigentlichen verschachtelten Ursachen ohne URLs und Anmeldetoken.

RC3 nutzt jsDelivr für das öffentlich zugängliche JSON-Dokument und prüft dessen Content-Type, Client-ID und Redirect-URI vor der Anmeldung. GitHub Raw liefert text/plain, das der ElevenLabs-Autorisierungsserver ablehnt.

RC4: Anbieterpreise dürfen beliebig viele Nachkommastellen haben. Reservierung und Abrechnung werden stets konservativ auf die nächste Tausendstel-Credit-Einheit aufgerundet; die Benutzer-Budgetgrenze bleibt exakt. Der angezeigte Verbrauch ist somit eine konservative Obergrenze für die gemeldeten Preise.
