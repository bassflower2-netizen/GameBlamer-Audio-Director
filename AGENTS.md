# GameBlamer Audio Director — Projektregeln

## Ziel
Ein universeller Hörspiel-Batchmaster, der aus einem Roman ein fertig abgemischtes deutschsprachiges Hörspiel mit individuellen Stimmen, synchronisierten Geräuschen, Atmosphären und Musik produziert. Keine manuelle Platzierung von Audiospuren.

## Architektur
- ChatGPT übernimmt Adaption, Sprecherregie und Sounddesign und liefert versionierte JSON-Produktionspläne.
- ElevenCreative MCP ist der bevorzugte Audiogenerator. Direkte lokale MCP-Anbindung und Aktionsrabatt sind zunächst zu verifizieren; keine stillschweigende Umstellung auf kostenpflichtige Alternativen.
- Python und FFmpeg übernehmen lokale, deterministische Timeline, Mehrspur-Mix, Stereo-Panorama, Ducking, Mastering und WAV-/MP3-Export.
- Zielplattformen: Windows ARM64 und x86-64. Kein LM Studio, kein lokales LLM, keine GPU-Pflicht.
- Cache, persistente Produktionsstände und Wiederaufnahme nach Unterbrechungen sind Pflicht. Keine unbeabsichtigten Doppelgenerierungen.

## Produktionsregeln
- Handlung und Figuren der Vorlage unverändert respektieren; akustische Adaption statt redundanter Beschreibung.
- Stimmen verbindlich zu Figuren zuordnen. Wiederkehrende Geräusche und musikalische Motive konsistent halten.
- Sprache hat im Mix Priorität; Geräusche und Musik dürfen Dialoge nicht verdecken.
- Pilot: 3–5 Minuten; Qualitätskontrolle vor Serienproduktion.
- Vor kostenpflichtigen Generierungen Preis ermitteln und Budget prüfen. Pilotbudget höchstens 3000 Credits; unklare Kosten oder unbestätigte Rabattbedingungen ausdrücklich kennzeichnen.

## Datenschutz und Tests
- Öffentliches Repository: keine Romantexte, privaten Stimmprofile, API-Schlüssel, Zugangstoken oder privaten Produktionsdateien committen.
- Tests mit synthetischen Beispielen und simulierten Generatoren; keine echten Audiogenerierungen in CI.
- Erst lokale/automatisierte Tests, dann gezielte manuelle Hörprobe. Nicht implementierte Funktionen eindeutig kennzeichnen.
