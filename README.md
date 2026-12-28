# OverlayWitness

**Catch caption collisions and missing overlays before shipping rendered video.**

Frame-exact, local QA for transparent subtitle and overlay tracks. Keep your existing renderer, editor and CI; add a verification step after rendering.

[Get v0.3.0][release] · [Quickstart](#quickstart) · [Technical guide](docs/workflows.md) · [CLI reference](docs/audit-overlay.md)

> Input matters: use a separately exported transparent overlay track or RGBA/PNG evidence. A final opaque MP4 cannot reveal the original alpha.

[![Actual FFmpeg/libass synthetic proof: one sampled frame passes; auditing all 12 frames reveals a caption collision on frames 6–9.](docs/caption-collision-proof.png)](docs/ffmpeg-alpha-demo.mp4)

*The same rendered caption, moving protected region. A single-frame check passed. Full coverage detected four overlapping frames. [Watch the actual 16-second proof](docs/ffmpeg-alpha-demo.mp4). Original synthetic evidence, not a production-video benchmark.*

## What it catches

- **Safe-area leaks:** visible pixels outside your declared subtitle or overlay bounds.
- **Protected-region collisions:** alpha overlap with a region you mark as important.
- **Missing or unexpected overlays:** blank/active frame intervals that don't match your declaration.
- **Incomplete coverage or bad decoding:** missing frames, invalid timestamps and alpha lost to an opaque decoder.

## Quickstart

Python 3.10+ · FFmpeg and ffprobe for transparent video · No Python runtime dependencies for raw or streaming checks.

Try the local CLI in an empty directory. These three commands install the [released wheel][release], create 12 synthetic transparent frames and audit every frame.

```sh
python -m pip install https://github.com/AlexCarreau/overlaywitness/releases/download/v0.3.0/overlaywitness-0.3.0-py3-none-any.whl

ffmpeg -v error -f lavfi \
  -i "nullsrc=s=64x64:r=60,format=rgba,geq=r=255:g=255:b=255:a='255*(between(N,2,4)+between(N,7,9))*between(X,12,31)*between(Y,20,39)'" \
  -frames:v 12 -c:v ffv1 -pix_fmt bgra -threads 1 -n overlay.mkv

overlaywitness audit-overlay overlay.mkv --stream --fps 60/1 \
  --frames 12 --active-runs 2:5,7:10 --safe 4,4,60,60 --output evidence
```

**Expected:** PASS, all 12 frames observed, zero findings. The JSON receipt is written to `evidence/receipt.json`.

Try a negative control: run the last command with `--active-runs 3:5,7:10 --output bad-evidence`. It fails because frame 2 is visible but declared blank.

## How it works

1. **Export** the actual transparent overlay from your renderer, separately from the opaque composite.
2. **Declare** the expected frame rate, frame count, active intervals and safe/protected regions.
3. **Verify** decoded pixels and coverage. Read the JSON receipt or enforce exit status in CI.

| Exit | Meaning |
| :--- | :--- |
| `0` | Requested evidence passes |
| `1` | Measured finding |
| `2` | Invalid, incomplete or unsupported evidence |

## Locate a failed frame

```sh
overlaywitness explain-frame evidence.json 0
```

For one observed manifest frame, see the localized intersection bounds and exact sparse alpha counts. Exit 0 means diagnostics were produced, **not** a verification PASS. Run `check` for the authoritative result. [Read the diagnostic guide](docs/explain-frame.md).

## Works alongside your stack

- **FFmpeg / libass:** [actual transparent subtitle integration](docs/workflows.md#optional-real-ffmpeglibass-subtitle-example-current-main).
- **ProRes 4444:** [audit a transparent caption MOV](examples/prores4444/README.md).
- **Blender VSE:** [measured transparent title-strip PNG audit](examples/blender_vse/README.md).
- **Chromium / Canvas:** [actual browser overlay example](docs/workflows.md#optional-real-browser-overlay-example-current-main).
- **RGBA / strict PNG evidence:** [manifest workflows and moving protection masks](docs/workflows.md#manifest-v1).

Streaming audits support separate alpha video and static protected rectangles. Use the manifest verifier for moving per-frame masks. PNG decoding requires the optional Pillow dependency. A native Remotion adapter is not verified.

## Scope and limits

OverlayWitness measures supplied pixels, not intended text, semantic timing, readability, audio sync, face locations or the authenticity of a render. It cannot detect pixels clipped before capture or reconstruct alpha from an opaque export. A PASS applies only to declared policy and observed evidence.

[Full workflows, examples, benchmark receipts and limitations →](docs/workflows.md)

## Project

[MIT license](LICENSE) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Issues](https://github.com/AlexCarreau/overlaywitness/issues)

The v0.3.0 release adds optional selected-frame repair diagnostics; the existing strict verification policy is unchanged. Distributed through GitHub Releases (not PyPI). No service account, upload, or GPU is required to run the checks.

[release]: https://github.com/AlexCarreau/overlaywitness/releases/tag/v0.3.0
