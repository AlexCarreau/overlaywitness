# Changelog

## 0.2.1

- Add package-specific metadata, absolute documentation and upstream links, installation keywords and an end-to-end FFV1 synthetic PASS/FAIL quickstart. No audit or artifact semantics changed.

## 0.2.0

- Optional local `audit-overlay` command turns an isolated transparent video plus caller-declared CFR, frame count, active intervals and safe rectangle into measured alpha evidence.
- Archive mode creates v1 artifacts; stream mode decodes the original once, verifies global integer PTS and exact frame count/EOF, and retains schema 2 receipts without storing raw frames.
- Fail closed on unexpected decoded opacity, with explicit `--allow-opaque` override; retain the existing artifact verifier and PNG commands unchanged.
- Bounded local FFmpeg execution, exact source hash before/after capture, decoder/stream mapping and version provenance; no native, glyph, timing-content or accessibility certification.
- 28 additional regressions (101 total), including actual alpha decode, missed/late declared presence, unexpected opacity, timestamp/coverage, exact metric parity, and log-limit handling. FFmpeg tests require available local tools and codecs.

## 0.1.1

- Explicit strict RGBA8 PNG entries for image artifacts in manifest v1; file and decoded hashes remain distinct, no intermediate raw file.
- Count both clean and composite in decoded budget, and enforce a separate 2 GiB encoded read budget.
- Validate legal IHDR methods and bounded exact filtered scanline length/zlib end marker in both PNG paths, including Adam7.
- Preserve legacy raw records, coverage, and alpha policies; add 12 original direct-PNG CLI regression tests plus six reserved-method/exact scanline/Adam7 regressions shared across both commands.

## 0.1.0

- Verify overlay alpha outside declared safe regions and against optional per-frame protected masks.
- Validate exact disjoint frame-state partitions and distinguish observed-all from state-representative coverage.
- Check content hashes, explicit blank frames, observed-state contradictions, reused artifact paths, and optional same-draw composite consistency.
- Provide an optional bounded static RGBA8 PNG-to-raw adapter.
- Include a synthetic demo and CLI regression tests.

The verifier checks caller-supplied artifacts only; it does not authenticate rendering or certify final playback.
