# GameBlamer Audio Director

Universeller Hörspiel-Batchmaster für Windows ARM64 und x86-64. ChatGPT übernimmt die Hörspielregie, ElevenCreative soll Audio generieren; die lokale Audioverarbeitung benötigt weder LM Studio noch GPU.

## v0.1.0 — Produktionsplanung

- Versioniertes Produktionsformat und Audio-Director-Regieanweisungen.
- Timeline aus gemessenen Sprachlängen mit automatisch platzierten Geräusch-, Musik- und Atmosphären-Cues.
- Strikte Prüfungen auf fehlende Assets, falsche Sprecher, ungültige Cue-Anker und Szenengrenzen.
- Synthetisches Testbeispiel; keine Credits notwendig.

Python 3.10+ (keine externen Python-Pakete):

```sh
python -m unittest discover -s tests -v
python -m audio_director examples/plan.json examples/durations.json timeline.json
```

Die Ausgabe ist eine Audio-Timeline, noch kein hörbares Hörspiel. Nächste Schritte: Asset-Cache, sichere MCP-Generierung, FFmpeg-Mischer, WAV/MP3-Export, GUI und automatisierte Kapitelproduktion.

- [Produktionsformat](docs/production-format.md)
- [Audio Director Skill (Repository-Entwurf)](skill/SKILL.md)
- [Projektregeln](AGENTS.md)

Private Romantexte und Stimmprofile bleiben außerhalb des öffentlichen Projekts.
