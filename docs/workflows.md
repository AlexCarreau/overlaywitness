# OverlayWitness: workflows and technical reference

[← Overview and quickstart](../README.md)

Commands below assume the repository root as the working directory.

**Audit what actually survived the render, not just what the timeline said should happen.**

OverlayWitness is a local MIT-licensed CLI for **transparent video overlay QA, subtitle safe-area checks, caption alpha leaks, and exact frame coverage**. It detects out-of-safe pixels, overlap with caller-defined protected regions, and mismatches between expected blank/active intervals and decoded alpha. It does not infer intended text, audio sync, face locations, or native render identity from opaque videos.

![Actual synthetic VP9 decoder comparison: the correct decode passes; the opaque native-decode output fails.](stream-audit-hero.png)

The comparison is measured from the same original synthetic alpha-video file with two decoder paths. A separate earlier prototype run ([benchmark receipt](stream-benchmark-45s.json)) streamed a 45-second, 1080×1920, 60fps synthetic FFV1 overlay: **2,700/2,700** frames observed, **20.86 GiB** decoded through the pipe without storing raw frames, 0 findings, and a 978,840-byte JSON receipt; audit time 143.877s on one CPU. The decoder-error hardening build was [retested at 120 native frames](stream-benchmark-120.json); the final log-guard fix passed the full 101-test suite. Synthetic fixture, not a production-speed or visual-quality guarantee.

### One command for a transparent output track (v0.2.0)

```sh
overlaywitness audit-overlay overlay.mkv \
  --stream --fps 60/1 --frames 2700 --active-runs 300:900,1200:2100 \
  --safe 60,80,960,1600 --protect-rect 900,1200,920,1300 --output evidence
```

Declare the original expected CFR, frame count, active half-open intervals and safe rectangle; the adapter decodes the original track once, verifies integer PTS/EOF and every supplied frame, and writes a compact JSON receipt. Frame presence/absence is checked against your declaration, **not semantic timing**. All-active content that is wrong but still visible can pass. Use independently rendered alpha, not an opaque final MP4. Existing `check` and strict PNG/raw evidence workflows remain unchanged.

**Latest release:** [v0.3.0](https://github.com/AlexCarreau/overlaywitness/releases/tag/v0.3.0) adds optional [selected-frame repair diagnostics](explain-frame.md). The strict manifest and video audit policies are unchanged. v0.2.1 was a packaging/documentation update.

## Install a published CLI (no source checkout)

In an existing Python virtual environment, install the v0.3.0 wheel directly from GitHub Releases (not PyPI):

```sh
python -m pip install https://github.com/AlexCarreau/overlaywitness/releases/download/v0.3.0/overlaywitness-0.3.0-py3-none-any.whl
overlaywitness --help
```

The **v0.3.0** wheel provides `explain-frame`, `audit-overlay` and the existing artifact commands with unchanged strict audit behavior. Raw and streaming checks have no installed Python dependency; streaming requires existing local FFmpeg/ffprobe. PNG input requires the optional Pillow dependency below. The v0.3.0 wheel was tested in a clean offline Linux/Python 3.12 virtual environment, including a synthetic selected-frame diagnostic and authoritative check. The v0.2.1 wheel also passed the synthetic streaming quickstart. See [PACKAGE.md](../PACKAGE.md) for the copyable quickstart. For runnable source demos, use the next section.

## Run without installing anything

Python 3.10+ (tested core on Python 3.12 with standard library only; optional PNG adapter requires Python 3.11+ for Pillow 13 and was tested with preinstalled Pillow 13). Download and extract the **Source code** archive from the [v0.3.0 release](https://github.com/AlexCarreau/overlaywitness/releases/tag/v0.3.0), or use a source checkout. From that directory:

```sh
PYTHONDONTWRITEBYTECODE=1 python examples/synthetic_demo.py
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python -m unittest discover -s tests -v
```

To check your own manifest (once you have created it and its artifacts), run `PYTHONPATH=src python -m overlaywitness check evidence.json`. The source-tree module entry is the tested CLI. Packaging declares an equivalent `overlaywitness` command; the source-tree command needs no installation. Optional PNG tests skip if Pillow is unavailable. All inputs in the example/tests are original synthetic fixtures; the demo creates small files in a temporary directory, runs the CLI and deletes its own temporary inputs. The v0.1.1 tag has 73 baseline tests; v0.2.0 source has 101 tests including actual local FFmpeg integration and parity controls. They exercise actual CLI and demo entry points in separate Python subprocesses; the optional FFmpeg tests need existing local FFmpeg/ffprobe and libvpx support. Tested locally with Python 3.12.16 and Pillow 13.0.0 (for the optional adapter). The installed console script was also smoke-tested on Linux/Python 3.12 in an isolated offline environment without Pillow; raw checks work and PNG commands fail clearly until the optional dependency is installed. Cross-platform installation is not verified.

Exit 0 = requested scope passes, 1 = measured findings, 2 = malformed/incomplete/unsupported evidence. One deterministic JSON receipt on stdout for `check`; redirect explicitly if desired. **Read both status and coverage**, never use exit 0 alone to claim a film passed.

## Install the CLI (optional)

In an existing Python virtual environment, from the extracted source directory:

```sh
python -m pip install .
overlaywitness --help
```

For direct PNG evidence and the PNG-to-RGBA bridge, install the optional Pillow dependency instead:

```sh
python -m pip install '.[png]'
```

Installing the v0.3.0 source checkout provides `explain-frame` and `audit-overlay`; local FFmpeg/ffprobe are optional external executables required only for that command. Installing from source may download build requirements and optional dependencies. For an offline source install with setuptools >=77 and wheel already available in the environment, use `python -m pip install --no-build-isolation --no-index --no-deps .`. The installed CLI and the offline source-copy install were verified on Linux/Python 3.12; other platforms have not been verified. The demo above needs no installation.

## Export a reusable demo fixture

On v0.2.0, v0.2.1, v0.3.0, or current `main` (not in the v0.1.1 tagged source archive), create actual, copyable example manifests and raw overlay/protection artifacts in a **new directory**:

```sh
python examples/synthetic_demo.py --output-dir own-fixture
PYTHONPATH=src python -m overlaywitness check own-fixture/safe.json
PYTHONPATH=src python -m overlaywitness check own-fixture/representative.json
PYTHONPATH=src python -m overlaywitness check own-fixture/observed-all.json
```

The last command intentionally exits 1: the same overlay is safe in the first frame, but moving protected regions overlap it in later frames (including one faint alpha=1 pixel). `safe.json` checks one complete frame; `representative.json` passes only its sampled scope and lists two unobserved frames. Existing output paths are refused, not overwritten. Generation itself is not a release check. Without `--output-dir`, the original four-case temporary demo above is unchanged.

![Actual moving-protection synthetic demo: sampled frame passes; full coverage reveals ten overlapping protected pixels in frame 1 and one faint pixel in frame 2.](launch-evidence.png)

This image visualizes the measured CLI receipts, not a screenshot of a video renderer. All three frames reuse the identical overlay bytes. Blue marks the supplied moving protection mask; the red ring marks the alpha=1 finding. Reproduce the graphic (optional Pillow and DejaVu Sans system fonts) with `python examples/render_readme_demo.py`.

### Optional real-browser overlay example (current main)

[`examples/browser_overlay_demo.py`](../examples/browser_overlay_demo.py) renders a synthetic Canvas caption and moving protected-region masks using local Chromium, then checks them with the installed **v0.1.1 wheel**. It captures 12 actual caption PNGs and a separate overlong caption, rather than constructing alpha arrays manually.

From a current `main` checkout, in the virtual environment with the released wheel installed:

```sh
python -m pip install "playwright==1.62.0" "Pillow==13.0.0"
python examples/browser_overlay_demo.py --chromium /path/to/chromium --output-dir browser-demo
```

Point to an existing Chromium executable (or headless shell); the script does not download a browser or access external pages. Tested on Linux/Python 3.12.16, Playwright 1.62.0, Pillow 13.0.0 and Chromium 158.0.8127.2. Font rasterization and exact pixel counts may vary elsewhere. Use a new output directory. Expected CLI exits: safe first frame **0**, representative **0** (1/12 checked), fully observed **1** (moving mask overlap), long caption **1** (outside-safe alpha). The example itself exits successfully when these expected cases match. This is a short, original synthetic renderer integration, not proof of any native capture or an entire film.

### Optional real FFmpeg/libass subtitle example (current main)

[Watch the 16-second measured demo (silent MP4)](ffmpeg-alpha-demo.mp4). The animation slows down the original 12-frame sequence for explanation; the pixel counts come from actual CLI receipts, not mock-ups.

[`examples/ffmpeg_overlay_demo.py`](../examples/ffmpeg_overlay_demo.py) uses FFmpeg's `ass` filter to render a white ASS caption on transparent RGBA and a separate `geq` filter to generate a moving protection mask. It checks exact frame PTS and names, captures 12 caption PNGs plus one overlong caption, and runs the released **v0.1.1 wheel** on four manifests.

From a current `main` checkout, in a virtual environment with the released wheel installed, use an existing FFmpeg build with libass and alpha support, and DejaVu Sans available to libass/fontconfig:

```sh
python -m pip install "Pillow==13.0.0"
python examples/ffmpeg_overlay_demo.py --ffmpeg "$(command -v ffmpeg)" --output-dir ffmpeg-demo
```

Tested on Linux/Python 3.12.16, FFmpeg 7.1.6 (libass), Pillow 13.0.0. The script installs nothing, requires a new output directory, and verifies these four expected outcomes (the demo exits successfully only if they match):

| Manifest | CLI exit | Measured example |
|---|---:|---|
| Safe first frame | 0 | No violation in 1/1 frame |
| Representative | 0 | 1/12 observed; indices `[1,12)` unobserved |
| Observed all | 1 | Protected overlap in frames 6–9: 332, 1366, 1366, 806 pixels |
| Overlong subtitle | 1 | 539 pixels outside safe area |

Exact pixel counts depend on font rasterization/build. Raw FFmpeg alpha is retained; when nonwhite visible RGB indicates possible premultiplication, the example makes a white alpha-only support image and verifies every alpha byte is identical. It **does not** prove color compositing, original/native capture, or whole-film coverage. Source/environment hashes describe the supplied example inputs, not authenticity.

For an existing CI job with the dependencies already installed, the command above is a small integration smoke test. For your own actual evidence, use the same CLI independently and require the coverage you intend:

```sh
# CI step: checks all supplied frame indices in the observed-all manifest
# This particular example intentionally exits 1; real CI should use your own manifest.
overlaywitness check ffmpeg-demo/observed-all.json
```

Review evidence and findings in the saved JSON receipts, not the exit code alone. No hosted CI workflow is enabled by this example.

### Upstream clipping limitation (current main)

A pre-cropped subtitle may pass even with missing descenders. The [original synthetic falsifier](../examples/upstream_clip_demo.py) renders text using Pillow, deliberately removes its bottom pixels, and checks both versions with the same CLI. Run it from a current `main` checkout with Pillow 13 and DejaVu Sans available:

```sh
python examples/upstream_clip_demo.py
```

On the tested Linux/Python 3.12/Pillow 13.0.0 setup, the intact caption passed (1,449 nonzero-alpha pixels), and the deliberately clipped one also passed (1,142 remaining pixels; **307 lost**). A separate outside-safe control failed (872 outside-safe pixels). Other font/build combinations may produce different counts. All three are actual CLI results, not a MoviePy/Aegisub reproduction. To check missing glyphs, use an uncropped reference or an independent renderer/layout/text-content check; changing the safe-area threshold cannot restore missing evidence.

### Optional VP9 alpha decode round-trip (current main)

Container metadata is not proof of transparency. [This original three-frame example](../examples/vp9_alpha_decode_demo.py) encodes a moving 64×64 RGBA square as lossless VP9 WebM, decodes it twice, then checks all three frames using OverlayWitness. From a current `main` checkout, with existing FFmpeg/ffprobe and the libvpx-vp9 encoder/decoder available:

```sh
python examples/vp9_alpha_decode_demo.py
```

On Linux with FFmpeg 7.1.6 (libvpx encoder reported v1.15.0), ffprobe reported `yuv420p` and `alpha_mode=1`. The original passed; the default decoder produced 4,096 opaque pixels per frame and **FAIL** (960 outside-safe pixels per frame). Selecting `-c:v libvpx-vp9` before the input preserved the original RGBA bytes for all three frames and **PASS** (400 visible pixels per frame). The demo reports actual measurements and exits nonzero if its expected experiment differs on another build. It creates and removes its own temporary files without installing anything. This checks caller-supplied decoded rasters, not arbitrary encoded video, native authentication, or visual legibility. See [FFmpeg.wasm's decoder FAQ](https://github.com/ffmpegwasm/ffmpeg.wasm/blob/main/apps/website/docs/faq.md#how-do-i-decode-a-webm-video-with-transparency) for the known decoder behavior.

## Transparent video audit and streaming (v0.2.0)

See the [exact commands, scope, limits, and synthetic replay](audit-overlay.md). Stream mode retains compact schema 2 receipts, not raw archives; the existing v1 manifest verifier and PNG bridge retain their semantics. A v1 artifact recheck does not reproduce capture-specific PTS/decoder/opacity gates. To reproduce an audit, rerun it against the original source and same declared policy.

## Manifest v1

A strict JSON object; unknown and duplicate fields rejected. A reusable example is generated by `examples/synthetic_demo.py --output-dir NEW_DIRECTORY`. The root is the manifest directory; files must be relative regular files below it without symlink/traversal. This is a trusted local-artifact format, not an adversarial filesystem sandbox.

| Field | Meaning |
|---|---|
| `schema` | Integer 1 |
| `width`, `height`, `frame_count` | Positive integers, exact native dimensions/indices |
| `fps` | Object `{"num":60000,"den":1001}`; rational metadata, no timestamp rounding |
| `source_sha256`, `environment_sha256` | Lowercase 64-character hex **caller claims**, repeated per observation to reject accidental stale receipts |
| `pixel_format` | Exact string `rgba8-straight-byte` |
| `policy` | Exact fields below |
| `states` | Nonempty list of `{"id":"cue7/highlight1","blank":false,"runs":[[0,1],[4,9]]}` objects. All integer half-open runs across every state partition [0,frame_count) exactly once. An ID claims identical observed overlay bytes, not equal text. A repeated state can cover noncontiguous runs. Explicit `blank:true` permits zero alpha. |
| `observations` | Each unique `frame` index, matching `state`, repeated `source_sha256` and `environment_sha256`, and required `overlay` artifact record. Optional `protect`, `glyph`, `clean`, `composite` records. Clean and composite supplied together. |

Artifact record `{"path":"frame0002.rgba","sha256":"<64 lowercase hex>"}` retains its v0.1.0 raw semantics. Overlay, glyph, clean and composite may alternatively be strict static RGBA8 PNG records:

```json
{"path":"frame0002.png","sha256":"<64 lowercase hex of exact PNG file bytes>","encoding":"png-rgba8"}
```

Raw means row-major unpadded **RGBA8 straight-alpha** with exactly width × height × 4 bytes. PNG is explicit, never inferred from suffix or magic. The only accepted explicit encoding is `png-rgba8`; omit encoding for raw. Protect is still one byte/pixel binary raw only. PNG requires the optional Pillow dependency even for `check`, the same strict decoder as the bridge below, matches manifest width and height before decoding, and never writes intermediate files. Raw-only manifests still need no Pillow. PNG receipts retain exact file SHA in the existing role hash and add per-role `png_decoding` with decoded RGBA SHA, decoder version, dimensions and color metadata presence. State consistency compares exact decoded bytes (including hidden RGB), not differently compressed PNG container bytes. Mixed raw/PNG states can therefore agree. This verifier does not execute or trust a renderer; do not infer independent renders from either hash.

Optional single-image bridge, if Pillow 13 is already available:

```sh
PYTHONPATH=src python -m overlaywitness png-to-rgba overlay.png overlay.rgba
```

This accepts only static, true RGBA 8-bit PNG (not indexed/RGB, APNG, 16-bit or JPEG), validates bounded PNG chunk framing/CRC, ASCII chunk names and reserved bit, known critical chunks, singleton metadata, RGBA tRNS exclusion, legal IHDR compression/filter/interlace methods, contiguous IDAT, and exact bounded zlib filtered scanline length (including Adam7 and zlib end marker), then Pillow verify/decode. Trailing compressed padding after the completed stream is ignored per [PNG 3 §11.2.3](https://www.w3.org/TR/png-3/#11IDAT), never interpreted as extra output. Inflated chunks are bounded at 64 KiB; extra inflated bytes reject immediately. It accepts legal unknown ancillary chunks and optional RGBA palette but does not perform a full PNG conformance or security audit. It then writes a **new** output file (never overwrite). JSON reports PNG input and raw output hashes, exact size/dimensions, decoder version, and an artifact record whose basename is suitable when the raw file is beside your manifest. Caller must use its correct relative path otherwise. It reports color metadata presence, applies no ICC/gamma/color transform, and does not prove original/native capture, alpha composition, or color accuracy. Input ≤64 MiB and existing pixel cap. Raw checker remains dependency-free; optional package extra `png` only, no Pillow bundled. Protect mask is one byte/pixel, row-major, exactly 0/255; a nonzero mask pixel is protected. Clean/composite raw RGBA8 images must be opaque. No implicit color transformation, crop, scaling, VFR remapping or premultiplied conversion.

Policy example:

```json
{"coverage":"observed-all","safe_rect":[8,8,56,77],
 "require_protect":true,"require_composite":true,
 "diagnostic_alpha":128,"composite_tolerance":1}
```

Use caller-selected project framing, not this example as platform policy. Rectangle and all reported bounds are half-open `[x0,y0,x1,y1]`, top-left origin. Strict violation = any alpha > 0 outside safe or overlapping supplied protect mask, **regardless of diagnostic threshold**. Separate glyph metrics are diagnostic only and never waive an overlay failure. If glyph support extends outside the full overlay, or independently lies outside safe/protect, the receipt emits warnings with counts: investigate isolation mismatch, not silently assert a clean glyph. These warnings do not create a strict composited-overlay failure by themselves. Missing optional protect/composite/glyph is explicitly null, not a tested zero. Require them when the workflow needs them. Full-frame opaque alpha can indicate genuinely full support or a caller error; blank checks and compositing help but cannot prove intent.

Same-draw recomposition is restricted to declared straight-alpha RGBA byte-space, opaque underlay and round-to-nearest integer source-over `(foreground*alpha + background*(255-alpha) + 127)//255`. Compare max RGB error and pixel count above explicit tolerance (allowed range 0–2); mismatch is failure. This is deliberately not ICC/linear-light/premultiplied/blend-mode support, and does not prove common source just because composites agree.

## Coverage grades

![Actual original synthetic-demo coverage: three of eight representative frames pass while five are unobserved; all eight observations reveal failures.](frame-coverage-demo.png)

The chart is generated from the actual CLI receipt of `examples/synthetic_demo.py`, not a simulated user interface. Both illustrations can be regenerated with `python examples/render_readme_demo.py` when optional Pillow is available.


- **observed-all:** every original index appears once, exact hashes and format verified, actual measured pixels only. This is an artifact coverage result, not proof which renderer actually captured them.
- **state-representative:** at least one actual observation per declared state, but some original indices unobserved. Report includes exact observed and unobserved runs/count. Measurements are not expanded into implied per-frame truth. For equal state IDs with conflicting observed raw rasters, fail (conservatively even when only hidden RGB differs); use distinct state IDs for genuinely changing visuals. A declaration of identical state is not proof that an actual renderer behaved deterministically. Repeated input artifact paths are flagged by role with exact half-open observed-index runs and count; an observed-all receipt may still reuse the same supplied file for several indices, so it must not be interpreted as evidence of separately rendered images. Different paths/hashes also do not authenticate native capture.
- **not-certified:** invalid or incomplete requested evidence, exit 2; no partial PASS. A source-only partition without pixels is not observed coverage.

Review warnings as well as measured findings before CI acceptance; exit 0 alone is not a release gate. Warning paths are local filenames, so sanitize receipts before sharing externally. The exact manifest hash and observation artifact hashes are in the receipt; this detects mismatched inputs, not forged evidence, proof of creation, ownership, or trustworthy timestamps. `native_render_proven` is always false. Caller must check independent native capture identity, output decoder, frame delivery, visual comprehension, sound sync and rights. No auto-fix, platform UI certification, rendering, reading private project data, network or external process invocation by the verifier. Only explicit PNG output path is written.

Resource limits: manifest ≤8 MiB, image ≤4,194,304 pixels, ≤100,000 declared indices, total declared decoded artifact bytes ≤2 GiB and total encoded file bytes ≤2 GiB (each role and occurrence counts, including both clean and composite; compressed PNG or reused path does not bypass either cap). PNG file size ≤64 MiB each. One observation at a time, one PNG decode at a time, no whole-film RGBA cache. The cap counts all declared reads, not just distinct files; PNG manifests additionally report encoded read bytes. Path/size checks precede decoding, but the tool is not race-proof. Python scalar measurement is deliberately simple, not production-speed benchmarked. Current implementation stores JSON rows/state maps in RAM; do not apply to untrusted massive inputs. The caller must separately bound runtime/output and respect local resource limits. File checks are not race-proof against concurrent local modifications.

## Existing tools and differentiation

[OpenReelio](https://github.com/openreelio/openreelio/blob/13993f3f824081f1d83204aa0c08f0288ce8e075/src-tauri/src/core/render/caption_measure.rs) already measures real libass alpha, glyph/decoration extents and honest sample coverage. [KinoCut](https://github.com/KyaniteLabs/kinocut/blob/9b6a049c8b8282defe78cc07770b9876541674bc/kinocut/subtitle_ink_probe.py) already measures caption ink and animation samples using its backend. Prefer those for their editor workflows. Our narrower goal is checking externally produced arbitrary transparent overlay artifacts and explicitly exhaustive integer-frame coverage vs merely caller-claimed state equivalence, independent of renderer. [Remotion #9473](https://github.com/remotion-dev/remotion/issues/9473) is a real example of sporadic missing text despite successful render, a reason not to equate representative samples with every rendered frame. No claim of uniqueness or external validated demand.

Original implementation and synthetic fixtures; no code copied from the referenced projects. MIT license, see `LICENSE`. See `CONTRIBUTING.md` for reproducible synthetic bug reports and local verification. No third-party artwork, clips, fonts, voices, or production datasets included.
