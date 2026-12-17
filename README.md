# GameBlamer Audio Director

Universeller Hörspiel-Batchmaster für Windows ARM64 und x86-64. ChatGPT übernimmt die Hörspielregie, ElevenCreative soll Audio generieren; die lokale Audioverarbeitung benötigt weder LM Studio noch GPU.

## v0.3.0 — Produktionsplanung, Audiomischer und Credit-Schutz

- Versioniertes Produktionsformat und Audio-Director-Regieanweisungen.
- Timeline aus gemessenen Sprachlängen mit automatisch platzierten Geräusch-, Musik- und Atmosphären-Cues.
- Strikte Prüfungen auf fehlende Assets, falsche Sprecher, ungültige Cue-Anker und Szenengrenzen.
- Synthetische Tests; keine Credits notwendig.
- FFprobe misst Asset-Längen; FFmpeg rendert 48 kHz Stereo als 24-bit WAV oder 192 kbit/s MP3.
- Automatische Hintergrundabsenkung bei Sprache, Stereo-Balance, Cue-Randfades und Peak-Limiter.
- Persistenter Credit-Ledger und Audio-Cache mit SHA-256, Wiederaufnahme und Sperre für ungeklärte Generierungen.
- Export der ElevenCreative-Generierungsparameter; noch keine direkte MCP-Netzwerkverbindung im lokalen Batchmaster.

Python 3.10+ (keine externen Python-Pakete):

```sh
python -m unittest discover -s tests -v
python -m audio_director examples/plan.json examples/durations.json timeline.json
```

Für das Rendering müssen FFmpeg und FFprobe im PATH liegen (oder explizit per Option angegeben werden). Erstelle ein lokales Asset-Manifest, das Asset-IDs aus dem Plan auf bereits vorhandene Audiodateien abbildet (Pfade relativ zur Manifestdatei). Beispiel:

```json
{"intro":"audio/intro.wav","reply":"audio/reply.wav","rain":"audio/rain.wav","switch":"audio/switch.wav"}
```

```sh
python -m audio_director.probe private/assets.json private/durations.json
python -m audio_director private/plan.json private/durations.json private/timeline.json
python -m audio_director.mix private/timeline.json private/assets.json output/chapter.wav
python -m audio_director.mix private/timeline.json private/assets.json output/chapter.mp3
```

Der Mischer ist für Kapitel/Szenen vorgesehen und meldet zu lange Kommandozeilen, statt unkontrolliert große Renderaufträge zu starten. Er beschränkt Spitzen, bietet aber noch keine LUFS-Normalisierung, Hall-Modelle oder nahtlose Loop-Crossfades. Direkte Audioerzeugung, automatischer MCP-Transfer, GUI und automatische Kapitelproduktion stehen noch aus. Der lokale Cache und die Credit-Reservierung sind bereits implementiert; sie müssen vor jeder externen Generierung benutzt werden. Windows ARM64 wurde noch nicht getestet.

- [MCP-Übergabe und Credit-Schutz](docs/mcp-bridge.md)
- [Produktionsformat](docs/production-format.md)
- [Audio Director Skill (Repository-Entwurf)](skill/SKILL.md)
- [Projektregeln](AGENTS.md)

Private Romantexte und Stimmprofile bleiben außerhalb des öffentlichen Projekts.
