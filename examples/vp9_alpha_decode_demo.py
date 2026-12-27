"""Three-frame original VP9 alpha round-trip: measured artifact QA, not codec detection."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

WIDTH = HEIGHT = 64
FRAMES = 3
FPS = 60
SAFE = [4, 4, 60, 60]
FRAME_BYTES = WIDTH * HEIGHT * 4


def sha(data):
    return hashlib.sha256(data).hexdigest()


def source_frames():
    data = bytearray()
    for frame in range(FRAMES):
        for y in range(HEIGHT):
            for x in range(WIDTH):
                alpha = 255 if 10 + frame * 4 <= x < 30 + frame * 4 and 20 <= y < 40 else 0
                data.extend((255, 255, 255, alpha))
    return bytes(data)


def execute(command, cwd, env=None, allowed=(0,)):
    result = subprocess.run(
        command, cwd=cwd, env=env, capture_output=True, text=True, timeout=15
    )
    if result.returncode not in allowed:
        raise RuntimeError(f"{Path(command[0]).name} exited {result.returncode}: {result.stderr.strip()}")
    return result


def verify_frames(root, source_dir, label, reference, source_id, environment_id):
    actual = (root / f"{label}.raw").read_bytes()
    if len(actual) != FRAMES * FRAME_BYTES:
        raise RuntimeError(f"{label}: unexpected decoded frame count/size")
    observations = []
    alpha_matches = []
    for i in range(FRAMES):
        start = i * FRAME_BYTES
        data = actual[start : start + FRAME_BYTES]
        original = reference[start : start + FRAME_BYTES]
        path = f"{label}-{i}.rgba"
        (root / path).write_bytes(data)
        observations.append({
            "frame": i,
            "state": str(i),
            "source_sha256": source_id,
            "environment_sha256": environment_id,
            "overlay": {"path": path, "sha256": sha(data)},
        })
        alpha_matches.append(data[3::4] == original[3::4])
    manifest = {
        "schema": 1, "width": WIDTH, "height": HEIGHT, "frame_count": FRAMES,
        "fps": {"num": FPS, "den": 1},
        "source_sha256": source_id, "environment_sha256": environment_id,
        "pixel_format": "rgba8-straight-byte",
        "policy": {
            "coverage": "observed-all", "safe_rect": SAFE,
            "require_protect": False, "require_composite": False,
            "diagnostic_alpha": 128, "composite_tolerance": 0,
        },
        "states": [{"id": str(i), "blank": False, "runs": [[i, i + 1]]} for i in range(FRAMES)],
        "observations": observations,
    }
    path = root / f"{label}.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    result = execute(
        [sys.executable, "-m", "overlaywitness", "check", str(path)],
        cwd=root, env={**os.environ, "PYTHONPATH": str(source_dir), "PYTHONDONTWRITEBYTECODE": "1"},
        allowed=(0, 1),
    )
    receipt = json.loads(result.stdout)
    return {
        "exit": result.returncode, "status": receipt["status"],
        "outside_safe": [r["alpha"]["outside_safe_pixels"] for r in receipt["observations"]],
        "visible": [r["alpha"]["visible_pixels"] for r in receipt["observations"]],
        "alpha_matches_original": alpha_matches,
        "full_frame_bytes_equal": actual == reference,
        "native_render_proven": receipt["native_render_proven"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ffmpeg", default="ffmpeg", help="existing FFmpeg executable or path")
    parser.add_argument("--ffprobe", default="ffprobe", help="existing ffprobe executable or path")
    args = parser.parse_args()
    ffmpeg, ffprobe = shutil.which(args.ffmpeg), shutil.which(args.ffprobe)
    if not ffmpeg or not ffprobe:
        parser.error("FFmpeg and ffprobe must already be installed.")
    ffmpeg, ffprobe = str(Path(ffmpeg).resolve()), str(Path(ffprobe).resolve())
    source_dir = Path(__file__).resolve().parents[1] / "src"
    try:
        with tempfile.TemporaryDirectory(prefix="overlaywitness-vp9-alpha-") as temp:
            root = Path(temp)
            version = execute([ffmpeg, "-version"], root).stdout.splitlines()[0]
            for mode in ("-encoders", "-decoders"):
                available = execute([ffmpeg, "-hide_banner", mode], root).stdout
                if "libvpx-vp9" not in available:
                    raise RuntimeError("FFmpeg needs the libvpx-vp9 encoder and decoder.")
            reference = source_frames()
            (root / "source.raw").write_bytes(reference)
            prefix = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-threads", "1", "-filter_threads", "1"]
            encoded = execute(prefix + [
                "-loglevel", "info", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{WIDTH}x{HEIGHT}",
                "-framerate", str(FPS), "-i", "source.raw", "-c:v", "libvpx-vp9",
                "-threads", "1", "-lossless", "1", "-pix_fmt", "yuva420p",
                "-auto-alt-ref", "0", "-frames:v", str(FRAMES), "overlay.webm",
            ], root)
            libvpx_version = next((line.split("] ", 1)[1].strip() for line in encoded.stderr.splitlines()
                                   if line.startswith("[libvpx-vp9 @ ") and "] v" in line), None)
            probe = json.loads(execute([
                ffprobe, "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=pix_fmt:stream_tags=alpha_mode", "-of", "json", "overlay.webm",
            ], root).stdout)["streams"]
            for label, decoder in (("default", []), ("libvpx", ["-c:v", "libvpx-vp9"])):
                execute(prefix + decoder + [
                    "-i", "overlay.webm", "-f", "rawvideo", "-pix_fmt", "rgba",
                    "-threads", "1", f"{label}.raw",
                ], root)
            source_id = sha(reference)
            environment_id = sha(version.encode())
            rows = {
                label: verify_frames(root, source_dir, label, reference, source_id, environment_id)
                for label in ("source", "default", "libvpx")
            }
            print(json.dumps({
                "ffmpeg": version, "libvpx_encoder_version_reported": libvpx_version,
                "ffprobe_stream_metadata": probe,
                "scope": "caller-supplied decoded RGBA; metadata is descriptive, not proof of alpha or native capture",
                "rows": rows,
            }, indent=2))
            if not (
                [rows[key]["exit"] for key in ("source", "default", "libvpx")] == [0, 1, 0]
                and rows["default"]["visible"] == [WIDTH * HEIGHT] * FRAMES
                and rows["default"]["outside_safe"] == [960] * FRAMES
                and rows["libvpx"]["visible"] == [400] * FRAMES
                and rows["libvpx"]["full_frame_bytes_equal"]
                and rows["libvpx"]["alpha_matches_original"] == [True] * FRAMES
            ):
                raise RuntimeError("Expected example differs on this FFmpeg build; inspect the measured receipt above.")
    except (OSError, subprocess.SubprocessError, RuntimeError, ValueError, IndexError, KeyError) as error:
        parser.exit(2, f"VP9 demo could not reproduce the expected experiment: {error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
