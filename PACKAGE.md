# OverlayWitness — frame-exact video overlay QA

Verify what actually survived an overlay render: subtitle safe areas, alpha leaks, protected-region overlap, and declared blank/active frame coverage. OverlayWitness is a local MIT-licensed command-line tool for video automation and CI. It does not render captions, infer intended glyphs, certify native capture, or reconstruct alpha from opaque MP4s.

![Measured original synthetic VP9 decoder comparison: correct decoded alpha passes, opaque native decode fails](https://raw.githubusercontent.com/AlexCarreau/overlaywitness/951249e443f919ec6a3c1d80a0f7ce14e83ff710/docs/stream-audit-hero.png)

## Install

Python 3.10 or newer; raw and streaming checks have no Python runtime dependencies. Streaming also requires installed FFmpeg and ffprobe. Strict RGBA8 PNG input is optional (Pillow 13; use Python 3.11 or newer).

```sh
python -m pip install https://github.com/AlexCarreau/overlaywitness/releases/download/v0.3.0/overlaywitness-0.3.0-py3-none-any.whl
overlaywitness --help
```

This wheel is distributed via GitHub Releases. The package is not published to PyPI. For optional PNG input, install the wheel with its PNG extra:

```sh
python -m pip install 'overlaywitness[png] @ https://github.com/AlexCarreau/overlaywitness/releases/download/v0.3.0/overlaywitness-0.3.0-py3-none-any.whl'
```

## Try it in an empty directory

Generate 12 original synthetic 64×64 RGBA frames at 60 fps using Python's standard library and existing FFmpeg with its FFV1 encoder. This command refuses to overwrite an existing video.

```sh
python - <<'PY'
import subprocess

frames = bytearray()
for f in range(12):
    for y in range(64):
        for x in range(64):
            visible = (2 <= f < 5 or 7 <= f < 10) and 12 <= x < 32 and 20 <= y < 40
            frames.extend((255, 255, 255, 255 if visible else 0))

subprocess.run([
    "ffmpeg", "-nostdin", "-v", "error", "-f", "rawvideo",
    "-pix_fmt", "rgba", "-s", "64x64", "-framerate", "60",
    "-i", "pipe:0", "-c:v", "ffv1", "-pix_fmt", "bgra",
    "-threads", "1", "-n", "overlay.mkv",
], input=frames, check=True, timeout=15)
PY

overlaywitness audit-overlay overlay.mkv --stream --fps 60/1 \
  --frames 12 --active-runs 2:5,7:10 --safe 4,4,60,60 --output pass-evidence

overlaywitness audit-overlay overlay.mkv --stream --fps 60/1 \
  --frames 12 --active-runs 3:5,7:10 --safe 4,4,60,60 --output fail-evidence
```

The first audit observes all 12 frames and exits **0**. The second deliberately declares an incorrect active interval and exits **1**: frame 2 is visibly active but declared blank. Each new output directory retains a compact JSON receipt. Exit **2** means incomplete, invalid or unsupported inputs, not a successful quality check.

Use the actual expected CFR, frame count, safe rectangle and active intervals for your own separately rendered transparent track. Active intervals are half-open. The default rejects fully opaque decoded frames. A suitable decoder must preserve alpha; the exact command is documented for WebM/VP9 as well. Streaming processes frames one at a time, not as a raw archive. Static protection rectangles are supported; for per-frame moving protection masks, use the existing manifest verifier.

## Locate a failed observed frame

```sh
overlaywitness explain-frame evidence.json 0
```

This selected-frame diagnostic localizes protected-mask and outside-safe intersections with exact nonzero alpha counts and half-open bounds. Exit 0 means a diagnostic was emitted, not a verification PASS. Run `check` for the full manifest's strict result; no policy or tolerance is relaxed.

[Selected-frame diagnostic guide](https://github.com/AlexCarreau/overlaywitness/blob/v0.3.0/docs/explain-frame.md)

## Scope and documentation

- [Full documentation and examples](https://github.com/AlexCarreau/overlaywitness)
- [Video audit modes, expected timeline, decoder controls and resource limits](https://github.com/AlexCarreau/overlaywitness/blob/951249e443f919ec6a3c1d80a0f7ce14e83ff710/docs/audit-overlay.md)
- [GitHub releases and verified wheel assets](https://github.com/AlexCarreau/overlaywitness/releases)
- [Changelog](https://github.com/AlexCarreau/overlaywitness/blob/main/CHANGELOG.md)
- [Issue tracker](https://github.com/AlexCarreau/overlaywitness/issues)

The audit's expected activity checks compare alpha presence against caller declarations, not semantic subtitle timing or intended text. It cannot detect pixels clipped before capture, certify legibility, or authenticate the origin of supplied artifacts. The artifact manifest checker and video capture audit have different scopes. Read coverage and findings, not just exit status. No network service, account, or GPU required for checks. MIT license.
