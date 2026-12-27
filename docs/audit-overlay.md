# Audit transparent overlay video

An optional local adapter for the unchanged v1 artifact verifier. It does **not** decode or reconstruct an alpha layer from an opaque finished film. Supply an already isolated transparent overlay video, intended zero-based frame count, rational CFR, intended active (nonblank) half-open runs, and caller-defined safe area.

From this source checkout, with Python 3.10+ and local FFmpeg/ffprobe installed:

```sh
PYTHONPATH=src python -m overlaywitness audit-overlay overlay.webm \
  --fps 60/1 --frames 12 --active-runs 2:5,7:10 \
  --safe 4,4,60,60 --decoder libvpx-vp9 --output evidence
```

The sample uses VP9 with alpha; select the decoder explicitly before input. Without `--decoder`, FFmpeg chooses its default decoder; some builds discard WebM alpha. Fully opaque decoded frames now fail the transparent-layer audit by default. The explicit --allow-opaque override is only for intentionally opaque frames; it does not guarantee transparency.
`--active-runs all` declares every frame active; `none` declares every frame blank. Optional `--protect-rect 16,20,20,30` adds a **caller-declared static** binary mask. For motion masks, per-glyph/composite checks, or representative scope use the existing manually supplied v1 manifest instead. No face, text or intent inference.

The command prints the normal JSON receipt with added capture provenance and saves `manifest.json`, `receipt.json` and one raw RGBA file for each frame in a **new output directory** (plus the optional static mask). It does not overwrite existing paths. Recheck the **base v1 artifact policy only** (not capture timing, decoder outcome or strict opacity policy) with:

```sh
PYTHONPATH=src python -m overlaywitness check evidence/manifest.json
```

- **0 PASS**: all expected decoded frame indices observed and supplied alpha satisfies declared policy.
- **1 FAIL**: actual findings, including nonempty blank frame, missing active alpha, out-of-safe support or protection overlap; evidence retained.
- **2 INVALID**: setup, decode, frame count, PTS/shape/coverage or evidence failure; no certification. Do not use shell argument errors as JSON receipts.

Capture expects exactly one local video stream, zero initial PTS, constant declared width/height, strictly monotonic presentation timestamps and no extra/missing frames. It passes timestamps through without frame-rate conversion; the actual `showinfo` decode-path integer PTS (not ffprobe nominal FPS) must be within **one decoder time-base tick** of frame index / declared FPS, with more than two ticks per frame. This explicitly tolerates WebM millisecond quantization but cannot conceal a one-frame shift on admitted inputs. Coarse timestamps, variable or nonzero-start timelines, and any unverified configuration are rejected. Inputs are trusted local files; this is not a sandbox for hostile media. Source hash and FFmpeg/version/decoder/PTS description detect accidental mismatches, not genuine capture identity. Safe-area PASS does not authenticate glyph content, pre-raster clipping, accessibility or visual quality. A full-frame safe rectangle and all-active declaration cannot establish whether a fully opaque layer was intended. In the actual VP9 decoder counterexample, the decoded opaque raster has full-frame support: audit-overlay returns FAIL due to fully-opaque-decoded-frame, whereas check manifest.json may PASS the base v1 artifact policy because all pixels fit inside the caller-declared full safe rectangle. These are different scopes. Re-run audit-overlay against the original input and same arguments for complete capture-specific verification.

Archive limits: local input ≤256 MiB, declared decoded budget (including one extra frame to detect excess) ≤128 MiB, ≤2048 frames, same existing 4,194,304-pixel per-frame cap. This bounds staged evidence, not a guarantee of FFmpeg's own decoder RSS; local FFmpeg runs single-threaded with 90 s decode timeout, probe/version 10/5 s timeouts, at most 8 MiB per stdout/stderr pipe. Disk-space preflight accounts for both raw staging and individual files. At 1080×1920 the archive cap admits only 15 expected frames per invocation; use stream mode below for complete short clips without a raw archive. No GPU/network/download or renderer launch. Future chunked original-index coverage would need a separately validated contract.

## Original 12-frame demo

With FFmpeg 7.1.6/libvpx encoder v1.15.0 available, create an original synthetic clip in an empty directory (will not overwrite):

```sh
python - <<'PY'
import subprocess
raw = bytearray()
for f in range(12):
    for y in range(64):
        for x in range(64):
            alpha = 255 if (2 <= f < 5 or 7 <= f < 10) and 12 <= x < 32 and 20 <= y < 40 else 0
            raw.extend((255,255,255,alpha))
subprocess.run(["ffmpeg","-nostdin","-v","error","-f","rawvideo","-pix_fmt","rgba",
                "-s","64x64","-framerate","60","-i","pipe:0",
                "-c:v","libvpx-vp9","-threads","1","-lossless","1","-pix_fmt","yuva420p",
                "-auto-alt-ref","0","-n","overlay.webm"],input=raw,check=True,timeout=15)
PY
```

Use the first command from this checkout (adjust the input/output paths if fixture created elsewhere). Expected 12/12 observed, active support 400 pixels only at 2–4 and 7–9, decoded PTS 0,17,33,50,67,83,100,117,133,150,167,183 at time base 1/1000. On the installed Linux FFmpeg build `--decoder vp9` instead yields FAIL (opaque full-frame support outside safe and nonempty blank intervals). Another build may differ; inspect actual receipt.

Version 0.2.0 adds this adapter. Existing v1/check and png-to-rgba remain unchanged; an archive recheck does not rerun capture-specific validation.

## Full-short streaming mode

Use the same caller-declared expected count, CFR, safe rectangle and active runs with `--stream`:

```sh
PYTHONPATH=src python -m overlaywitness audit-overlay overlay.mkv \
  --stream --fps 60/1 --frames 2700 --active-runs 300:900,1200:2100 \
  --safe 60,80,960,1600 --protect-rect 900,1200,920,1300 --output full-audit
```

This mode decodes the original stream **once** without rebasing chunks, resampling or writing intermediate raw frames. It measures one RGBA frame at a time and emits schema 2 JSON with global frame/PTS, exact frame digests, explicit expected presence/absence, geometry measurements and findings. The sole retained output is `receipt.json`. Because no raw archive is retained, the v1 `check manifest.json` recheck is unavailable in this mode. Reproduce via the same encoded source and capture instructions, or use short archive mode for independently recheckable raw artifacts.

The actual full stream runs FFmpeg with `-xerror` and records the stream mapping, linked-library versions and full FFmpeg version-output hash. It must finish successfully with exactly the declared frame count, exact complete raw frame reads, and validated global integer PTS/dimensions. Missing, extra, duplicate, nonmonotonic, too-coarse or unexplained timestamps invalidate the entire capture; no partial PASS. A source change during capture also invalidates it. This verifies **presence/absence intervals**, not arbitrary content timing or exact intended glyphs/animation. For all-active expected intervals, a swapped/delayed but still present glyph can pass; use caller-supplied reference frame/state comparison for that separate question.

Both archive and stream modes now fail on fully opaque decoded frames by default. `--allow-opaque` explicitly overrides only that gate for intentional full-frame layers; this does not assert transparency, and all other safety/presence checks still apply. The archive's generated v1 manifest can recheck the original artifact policy; decoder PTS and opacity-policy results belong to the audit receipt, not the unchanged core v1 checker.

Streaming limits: at most 2 GiB encoded input, 4,096 frames, 32 GiB decoded bytes including one extra frame sentinel, 4,194,304 pixels/frame, 15-minute decode watchdog, and at most 8 MiB capture log. The adapter retains one frame buffer and bounded metric/receipt data, not the full decoded stream; the FFmpeg decoder has its own allocations. New output requires 16 MiB available storage for bounded JSON and no raw archive. The 1080×1920 45s×60 synthetic experiment processes 2700 frames / 22,394,880,000 declared decoded bytes (20.86 GiB through a pipe, not stored). This is not a guarantee for complex production codecs or hardware. The existing 128 MiB archive cap is unchanged.

To reproduce native synthetic benchmark (original generated invisible background + visible rectangle in two intervals) with FFmpeg FFV1 support, a disposable output directory, and adequate CPU time:

```sh
ffmpeg -nostdin -hide_banner -v error -threads 1 -filter_threads 1 \
  -f lavfi -i "color=c=white@0.0:s=1080x1920:r=60,format=rgba,drawbox=x=300:y=1400:w=500:h=60:t=fill:color=white@1:replace=1:enable='between(n,300,899)+between(n,1200,2099)'" \
  -frames:v 2700 -c:v ffv1 -pix_fmt bgra -threads 1 -n overlay.mkv
```

Then invoke the stream-mode command above. No network, GPU or external media. This fixture has 1,500 active and 1,200 blank frames; 30,000 visible pixels on each active frame. See the [measured earlier prototype 2700-frame receipt](stream-benchmark-45s.json) and [decoder-error hardening 120-frame receipt](stream-benchmark-120.json). Reproduce the product graphic with optional Pillow and DejaVu Sans fonts: `python examples/render_stream_audit_hero.py --benchmark-receipt docs/stream-benchmark-45s.json --output hero.png` from the checkout. It exercises a simple native resolution codec path, not all possible footage.
