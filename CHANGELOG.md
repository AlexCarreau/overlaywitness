# Changelog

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
