"""Deterministic stdout receipt; only explicit PNG output path can be written."""
import argparse
import json
import sys
from .core import EvidenceError, verify


def main(argv=None):
    parser = argparse.ArgumentParser(prog="overlaywitness")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="verify one manifest and emit JSON on stdout")
    check.add_argument("manifest")
    png = sub.add_parser("png-to-rgba", help="decode one RGBA8 PNG to a new raw artifact")
    png.add_argument("input")
    png.add_argument("output")
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            report = verify(args.manifest)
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
