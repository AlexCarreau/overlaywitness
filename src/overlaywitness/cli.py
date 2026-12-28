"""Deterministic stdout receipt; only explicit requested artifact outputs are written."""
import argparse
import json
import sys
from .core import EvidenceError, verify


def main(argv=None):
    parser = argparse.ArgumentParser(prog="overlaywitness")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="verify one manifest and emit JSON on stdout")
    check.add_argument("manifest")
    explain = sub.add_parser("explain-frame", help="localize alpha overlap in one observed frame; diagnostics, not verification")
    explain.add_argument("manifest")
    explain.add_argument("frame", type=int)
    png = sub.add_parser("png-to-rgba", help="decode one RGBA8 PNG to a new raw artifact")
    png.add_argument("input")
    png.add_argument("output")
    audit = sub.add_parser("audit-overlay", help="decode a local transparent overlay with explicit expected timeline")
    audit.add_argument("input")
    audit.add_argument("--output", required=True)
    audit.add_argument("--fps", required=True)
    audit.add_argument("--frames", required=True, type=int)
    audit.add_argument("--active-runs", required=True)
    audit.add_argument("--safe", required=True)
    audit.add_argument("--protect-rect")
    audit.add_argument("--decoder")
    audit.add_argument("--stream", action="store_true", help="stream full decoded frames without retaining raw artifacts")
    audit.add_argument("--allow-opaque", action="store_true", help="allow intentionally opaque frames; no transparency guarantee")
    audit.add_argument("--ffmpeg", default="ffmpeg")
    audit.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            report = verify(args.manifest)
        elif args.command == "explain-frame":
            from .diagnostics import explain_frame
            report = explain_frame(args.manifest, args.frame)
        elif args.command == "audit-overlay":
            if args.stream:
                from .stream_adapter import audit_overlay_stream as capture
            else:
                from .video_adapter import audit_overlay as capture
            report = capture(args.input, args.output, args.fps, args.frames,
                                   args.active_runs, args.safe, args.protect_rect,
                                   args.decoder, args.ffmpeg, args.ffprobe,args.allow_opaque)
        else:
            from .png_adapter import png_to_rgba
            report = png_to_rgba(args.input,args.output)
        status = 1 if report["status"] == "FAIL" else 0
    except (EvidenceError, OSError, ValueError, OverflowError):
        # Only validation text is safe to expose, never OS path contents.
        e = sys.exc_info()[1]
        report = {"schema": 1, "status": "INVALID", "coverage": "not-certified",
                  "native_render_proven": False,
                  "error": str(e) if isinstance(e, EvidenceError) else "cannot read valid evidence"}
        status = 2
    print(json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=True))
    return status
