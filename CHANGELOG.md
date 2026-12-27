# Changelog

## 0.1.0

- Verify overlay alpha outside declared safe regions and against optional per-frame protected masks.
- Validate exact disjoint frame-state partitions and distinguish observed-all from state-representative coverage.
- Check content hashes, explicit blank frames, observed-state contradictions, reused artifact paths, and optional same-draw composite consistency.
- Provide an optional bounded static RGBA8 PNG-to-raw adapter.
- Include a synthetic demo and CLI regression tests.

The verifier checks caller-supplied artifacts only; it does not authenticate rendering or certify final playback.
