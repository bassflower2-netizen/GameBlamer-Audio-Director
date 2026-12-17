# ElevenCreative-Übergabe (v1.0 RC4)

Der offizielle ElevenCreative-MCP-Server ist https://api.elevenlabs.io/v1/mcp-creative und verwendet OAuth mit Workspace-Autorisierung. Quelle: https://elevenlabs.io/docs/eleven-creative/mcp. Ein lokaler OAuth-Client ist in RC3 implementiert; die Live-Autorisierung mit deinem Workspace muss beim ersten Lauf bestätigt werden. Kein API-Fallback ohne ausdrückliche Freigabe.

Der Batchmaster speichert privat pro Produktionsbudget eine SQLite-Datenbank und die Audio-Assets. Der Cache-Key umfasst Provider, Modell, Stimme, Text/Prompt und Generierungsanzahl. Er enthält keine Zeitpositionen, sodass das gleiche Geräusch in beliebigen Szenen wiederverwendbar bleibt. Die Version unterstützt die Anfrageparameter für einzelne Generierungen; andere Modellparameter werden noch nicht angeboten.

## Automatischer Ablauf (GUI / CLI); manuelle Notfall-Wiederherstellung

1. Ledger einmal initialisieren (Beispiel: 3.000 Credits für Pilot). Bei erneuter Initialisierung darf das Budget nicht stillschweigend geändert werden.
2. Requests aus dem Plan ausgeben. Die Sprecher-IDs im Beispiel sind Platzhalter; vor echten Generierungen durch bestätigte Voice-IDs ersetzen.
3. Je Asset zuerst eine kostenlose Kostenschätzung über den verbundenen MCP anfordern (estimate_only, eine Variation). Keine Annahme eines Rabatts oder eines festen Preises.
4. Preis reservieren. Nur wenn state=reserved ist, besteht die lokale Freigabe für genau **eine** externe Generierung innerhalb der vereinbarten Produktionsgrenze. Bei state=cached vorhandene Datei verwenden. Bei pending abbrechen; offene Generierung anhand der Anbieterhistorie wiederfinden und nicht erneut auslösen.
5. Die externe Generierung auslösen, Status abfragen, tatsächlichen Preis und Generierungs-ID sichern und das erzeugte Audio herunterladen. Die lokale Reservierung ersetzt keine anbieterseitige Preisgarantie.
6. Audio und tatsächlichen Preis importieren und den reservierten Betrag abrechnen. Bei höherem tatsächlichem Preis wird die volle Belastung aufgezeichnet. Fehlt die Datei oder der tatsächliche Preis, Reservierung bestehen lassen. Es gibt bewusst noch keine Freigabe ungeklärter Reservierungen.
7. Asset-Manifest exportieren, Dauer messen, Timeline berechnen und automatisch mischen.

## CLI (keine Netzwerkaufrufe und keine Credits)

```sh
python -m audio_director.credits --root cache/pilot init 3000
python -m audio_director.credits --root cache/pilot requests private/plan.json
python -m audio_director.credits --root cache/pilot status
```

Nach *wirklich* bestätigter MCP-Kostenschätzung (25 ist nur ein Beispiel):

```sh
python -m audio_director.credits --root cache/pilot reserve private/plan.json rain 25
```

Die Ausgabe enthält den Cache-Key. Nach erfolgreicher Generierung mit tatsächlichem Preis und Anbieter-ID:

```sh
python -m audio_director.credits --root cache/pilot complete KEY private/rain.wav ACTUAL GENERATION_ID
python -m audio_director.credits --root cache/pilot manifest private/plan.json private/assets.json
```

Alle Beträge in status sind aus Gründen exakter Buchhaltung in Tausendstel Credits angegeben (25000 = 25 Credits). Die Budgetkontrolle gilt nur in diesem Ledger, nicht für separat ausgelöste Generierungen außerhalb davon. Cache-Verzeichnis unbedingt aufbewahren. Die GUI automatisiert diesen Ablauf einschließlich Download und OAuth. Ein vollständiger Live-Test mit realen Credits steht aus; die manuellen CLI-Befehle sind für Wiederherstellung und Diagnose gedacht.

Der OAuth-Client verwendet CIMD mit https://cdn.jsdelivr.net/gh/bassflower2-netizen/GameBlamer-Audio-Director@main/oauth-client-v3.json und dem festen Loopback-Redirect http://127.0.0.1:42173/callback. Wenn ElevenLabs keine CIMD-Unterstützung meldet, versucht das SDK DCR; bei Ablehnung stoppt der Client.

RC3 nutzt jsDelivr für das öffentlich zugängliche JSON-Dokument und prüft dessen Content-Type, Client-ID und Redirect-URI vor der Anmeldung. GitHub Raw liefert text/plain, das der ElevenLabs-Autorisierungsserver ablehnt.

RC4: Anbieterpreise dürfen beliebig viele Nachkommastellen haben. Reservierung und Abrechnung werden stets konservativ auf die nächste Tausendstel-Credit-Einheit aufgerundet; die Benutzer-Budgetgrenze bleibt exakt. Der angezeigte Verbrauch ist somit eine konservative Obergrenze für die gemeldeten Preise.
