# Blender VSE: audit a transparent title strip before compositing
An original, reproducible integration example. Not a report of a Blender defect or evidence of external adoption.

Blender's Video Sequence Editor can render separately isolated text strips as RGBA PNG image sequences. OverlayWitness v0.2.1 checks the actual resulting alpha pixels against independently declared frame coverage, expected caption presence and a caller-defined safe area. It complements timeline/placement controls; it does not claim to replace Blender's preview or infer correct caption text.

![Measured clean title, empty active frame, and outside-safe title](blender-alpha-proof.png)

## Replay
Requirements already present on the tested Linux machine: Blender 4.3.2, Python 3.12.16, Pillow 13.0.0. No external media, fonts, network, GPU or new installs. The wrapper checks the exact published wheel SHA256 and uses its module entry point directly from the wheel zip without installing. Run from the repository root with an existing `blender` on PATH and Pillow installed in the Python environment. Use a new output directory.

```sh
curl -fL https://github.com/AlexCarreau/overlaywitness/releases/download/v0.2.1/overlaywitness-0.2.1-py3-none-any.whl -o overlaywitness-0.2.1-py3-none-any.whl
python examples/blender_vse/run_demo.py --wheel overlaywitness-0.2.1-py3-none-any.whl --output-dir replay
```

Wheel: https://github.com/AlexCarreau/overlaywitness/releases/download/v0.2.1/overlaywitness-0.2.1-py3-none-any.whl
SHA256: db4762da00f7e0d297903d9b8c43aaca19a553f73287e8888d9d14539c457809

The exact Blender command invoked by the wrapper (after it creates the two output directories and copies scripts) is:

```sh
blender -b --factory-startup -t 1 --python-exit-code 3 --python replay/render.py -- replay
```

The original test renders 12 native 180×320 RGBA8 PNG frames at 60 fps per case. The clean VSE title has 875 visible pixels in each frame. A synthetic deliberately faulty title timeline leaves frames 5–6 blank and moves the text below the authored safe rectangle on frames 7–12. The fault is injected by the fixture; it is not a reported Blender defect. Blender's exported filenames are one-based; OverlayWitness reports zero-based frame indices.

| Scope | Actual CLI | Result |
|---|---|---|
| Clean, 12/12 PNGs | 0 | PASS |
| Intentionally faulty, 12/12 PNGs | 1 | FAIL: missing expected active alpha on indices 4–5, 875 outside-safe pixels per index 6–11 |
| One observation deliberately omitted | 2 | INVALID, incomplete observed-all coverage |

The wrapper also runs the verifier directly with `python -m overlaywitness check replay/good.json` (wheel on PYTHONPATH). It saves independent input manifests and real JSON receipts. A project must establish independent expected active intervals and safe rectangles; deriving them from the faulty render itself would hide missing captions. Font rasterization and exact pixel counts can change between Blender builds.

## Supported scope / limitations
Only isolated VSE text-strip transparent PNG output was exercised, not arbitrary Blender scenes or final composited opaque footage. No claim of color-compositing correctness, glyph accuracy, clipping upstream of PNG export, audio sync, native capture authenticity, or automated semantic correctness. The CLI receipts correctly report native_render_proven=false. No platform safe-area standard is implied; the example rectangle was selected for the fixture. Use numeric frame indices and true straight alpha PNGs.

## Primary workflow documentation
- Blender animation image-sequence workflow: https://docs.blender.org/manual/en/latest/render/output/animation.html
- Blender RGBA output and naming: https://docs.blender.org/manual/en/latest/render/output/properties/output.html
- Blender VSE strip blending and timing API: https://docs.blender.org/api/4.4/bpy.types.Strip.html
The local 4.3.2 API and actual headless renderer were tested; newer documentation is linked for the concepts, not a claim to have tested newer Blender versions.
