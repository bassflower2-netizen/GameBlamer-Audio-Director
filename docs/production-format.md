# Produktionsformat 1.0

JSON UTF-8. Zeit in Sekunden; kompilierte Timeline in absoluten Millisekunden. Das Format trennt kreative Entscheidungen von tatsächlichen Audio-Dateilängen.

- `version`: "1.0".
- `voices`: Sprecher-ID auf Voice-Referenz (lokal verwalten; im Beispiel Platzhalter).
- `assets`: Asset-ID auf Objekt mit `kind` (speech, sfx, ambience, music), `prompt` (bei speech ausschließlich der zu sprechende Text mit zulässiger Sprecherregie), bei speech `speaker`.
- `scenes`: chronologisch geordnete Szenen mit eindeutiger ID, optional `lead_in_s` und `tail_s`.
- `lines`: geordnete Sprachereignisse mit ID, Asset-ID und optional `pause_before_s`, `gain_db`, `pan`, `effect` (radio, pa, room).
- `cues`: Geräusch-/Musikereignisse mit ID, Asset-ID, `anchor` (scene.start, scene.end oder LINE_ID.start/end), optional `offset_s`, `until` (Endanker), `loop`, `gain_db`, `pan`. Nur Ambience/Musik darf loopen. Ohne until dauert das Ereignis so lange wie das Asset, sonst wird es am Endanker begrenzt. Alle Ereignisse müssen innerhalb der Szene liegen.
- Messmanifest: separates JSON-Objekt Asset-ID auf gemessene Audiodauer in Sekunden.

Sprache wird nacheinander gesetzt. Geräusche und Musik dürfen parallel laufen und richten sich nach den tatsächlich erzeugten Sprachlängen, nicht nach erfundenen Zeitmarken. Gain ist eine Mixanweisung, noch keine Lautheitsmessung. Pan -1 bis +1. Version 1.0 RC1 rendert WAV/MP3 anhand eines lokalen Asset-Manifests mit FFmpeg, mit kapitelweiter Lautheitsnormalisierung und einfachen Sprach-Effekten.

Siehe [Beispiel](../examples/plan.json).
