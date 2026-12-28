# Localize a failing overlay frame

Run the strict verifier first, then inspect a specific observed index from its findings. For a source checkout (the installed CLI uses the same arguments):

```sh
PYTHONPATH=src python -m overlaywitness check evidence.json
PYTHONPATH=src python -m overlaywitness explain-frame evidence.json 0
```

Replace `0` with the zero-based observed index to inspect. This is a diagnostic command, **not a verification or PASS**. Exit 0 means a diagnostic JSON report was emitted, even when it describes strict findings. Exit 2 means invalid evidence. `check` remains authoritative for the full manifest's strict PASS/FAIL/INVALID and exit 0/1/2; diagnostic thresholds and compositor tolerance do not change.

## What the report means

The command shares normal manifest structure, path/size and coverage preflight. It verifies each declared artifact SHA256 for the selected observation, including optional clean/composite/glyph data, and decodes selected RGBA/PNG via the existing verifier. Other observations' file declarations are preflighted, but their contents are **not** hash-verified or decoded. A missing observed index is invalid, never inferred from a declared state or representative frame.

The JSON contains `status: "DIAGNOSTIC"`, `coverage: "not-certified"`, `native_render_proven: false`, manifest SHA256, caller source/environment claims, selected frame/state, declared policy, and `verified_selected_roles` with exact artifact hashes (and decoded hashes/PNG details when available). It returns the existing `alpha` summary, optional same-draw single-layer `composite` metric, and `strict_selected_findings` for local alpha/composite/blank checks. It cannot check cross-frame state contradictions, whole-film coverage or glyph-specific warnings: use `check` for those.

Each `intersections` entry, `outside_safe` and `protected_mask`, contains:

- `bounds`: localized half-open `[x0,y0,x1,y1]` in original pixel coordinates; null for no intersection.
- `alpha_counts`: sparse sorted `[alpha_byte, pixel_count]` pairs, including every positive alpha down to 1; zero is excluded.
- `alpha_sum`: exact sum of those byte values, not a visibility score or waiver.
- `pixels`: count of nonzero-alpha intersection pixels.

Regions are independent and can overlap, so do not sum their counts as distinct pixels. The protected entry describes the one caller-supplied binary mask (including its union if disjoint regions were encoded in the same mask); absent mask returns null, not zero. No new named mask or threshold policy is introduced.

## Concrete original synthetic example

An 8×8 overlay has the same overall bbox, four overlapping alpha pixels, maximum alpha 53 and zero strong pixels at `diagnostic_alpha=128` in both cases:

| Actual intersection | Case A | Case B |
|---|---:|---:|
| Local bbox | [1,1,3,3] | [5,5,7,7] |
| Sparse alpha counts | [[1,3],[53,1]] | [[53,4]] |
| Alpha sum | 56 | 212 |
| Strict protected-overlap finding | yes | yes |

These are two intentionally synthetic fixtures; there is no claim of a real renderer, viewer perception or production approval. Both existing `check` results correctly fail. This report helps locate and distinguish repairs, not excuse faint shadows or relax alpha>0 enforcement.

For a same-draw, single straight RGBA source-over comparison, the existing tolerance still accepts only 0–2 RGB byte error; an injected four-unit difference fails the original compositor check. Successive separately rounded draw operations need not match a separately flattened overlay: the report does not certify that different compositing pipelines are equivalent. No inference about native capture authenticity, clip fidelity or script correctness.

Replay the tiny CLI tests from source:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -p 'test_frame_diagnostics_cli.py' -v
```
