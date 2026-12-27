"""Optional strict single-image PNG bridge; no Pillow dependency for core checker."""
from __future__ import annotations

import hashlib
import io
import struct
import zlib
from pathlib import Path

from .core import EvidenceError, MAX_PIXELS, need

MAX_PNG_BYTES = 64 * 1024**2
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def check_envelope(original):
    """Validate PNG framing/CRC, not decoding; Pillow handles sample decoding."""
    need(len(original) >= 33 and original[12:16] == b"IHDR", "PNG IHDR missing")
    need(struct.unpack_from(">I",original,8)[0] == 13, "invalid PNG IHDR length")
    w,h,depth,color=struct.unpack_from(">IIBB",original,16)
    need(w>0 and h>0 and w*h<=MAX_PIXELS, "PNG dimensions exceed limit")
    need(depth==8 and color==6, "PNG IHDR must be 8-bit RGBA")
    pos=8; idat=False; idat_ended=False
    singleton = {b"PLTE", b"gAMA", b"cHRM", b"iCCP", b"sRGB", b"sBIT",
                 b"pHYs", b"bKGD", b"tIME", b"eXIf", b"cICP", b"mDCV", b"cLLI"}
    before_idat = {b"PLTE", b"gAMA", b"cHRM", b"iCCP", b"sRGB", b"sBIT", b"pHYs", b"bKGD"}
    seen=set()
    while pos<len(original):
        need(pos+12<=len(original), "truncated PNG chunk")
        n=struct.unpack_from(">I",original,pos)[0]
        end=pos+12+n
        need(end<=len(original), "truncated PNG chunk")
        tag=original[pos+4:pos+8]
        need(all(65<=c<=90 or 97<=c<=122 for c in tag) and 65<=tag[2]<=90,
             "invalid PNG chunk name or reserved bit")
        need(tag[0]>=97 or tag in (b"IHDR",b"PLTE",b"IDAT",b"IEND"),
             "unknown critical PNG chunk")
        need(zlib.crc32(memoryview(original)[pos+4:pos+8+n])==struct.unpack_from(">I",original,pos+8+n)[0],
             "PNG chunk CRC mismatch")
        need(tag not in (b"acTL",b"fcTL",b"fdAT"), "animated PNG unsupported")
        need(tag != b"IHDR" or pos == 8, "duplicate PNG IHDR")
        need(tag != b"tRNS", "tRNS forbidden for RGBA PNG")
        if tag in singleton:
            need(tag not in seen, "duplicate singleton PNG chunk")
            seen.add(tag)
        if tag in before_idat:
            need(not idat, "PNG metadata chunk after IDAT")
        if tag == b"PLTE":
            need(n>0 and n<=768 and n%3==0, "invalid optional PNG palette")
        if tag == b"IDAT":
            need(not idat_ended, "noncontiguous PNG IDAT")
            idat=True
        elif idat:
            idat_ended=True
        if tag==b"IEND":
            need(n==0 and idat and end==len(original), "invalid PNG IEND or trailing data")
            return w,h
        pos=end
    raise EvidenceError("PNG IEND missing")


def png_to_rgba(input_path, output_path):
    try:
        import PIL
        from PIL import Image
    except ImportError as e:
        raise EvidenceError("optional PNG adapter requires Pillow; raw checker needs no dependency") from e
    src, dst = Path(input_path), Path(output_path)
    need(src.is_file() and not src.is_symlink(), "PNG input must be a regular non-symlink file")
    need(not dst.exists() and not dst.is_symlink(), "output already exists")
    need(src.stat().st_size <= MAX_PNG_BYTES, "PNG file too large")
    with src.open("rb") as f:
        original = f.read(MAX_PNG_BYTES + 1)
    need(len(original) <= MAX_PNG_BYTES and original.startswith(PNG_SIGNATURE), "invalid PNG signature or size")

    header_size=check_envelope(original)

    def check(im):
        need(im.format == "PNG" and im.mode == "RGBA", "PNG must be single-frame RGBA8")
        need(im.size==header_size, "decoded PNG dimensions mismatch")
        need(not getattr(im,"is_animated",False) and getattr(im,"n_frames",1)==1,
             "animated PNG unsupported")

    try:
        with Image.open(io.BytesIO(original)) as im:
            check(im); im.verify()
        with Image.open(io.BytesIO(original)) as im:
            check(im); im.load()
            w,h=im.size
            color_metadata=[k for k in ("icc_profile","gamma","srgb","chromaticity") if k in im.info]
            raw=im.tobytes()
    except EvidenceError:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise EvidenceError("PNG strict decode failed") from e
    need(len(raw) == w*h*4,"decoded RGBA byte length mismatch")
    original_hash=hashlib.sha256(original).hexdigest()
    raw_hash=hashlib.sha256(raw).hexdigest()
    created=False
    try:
        with dst.open("xb") as f:
            created=True
            f.write(raw)
        need(dst.stat().st_size == len(raw), "raw output byte length mismatch")
        with dst.open("rb") as f:
            need(hashlib.file_digest(f,"sha256").hexdigest()==raw_hash if hasattr(hashlib,"file_digest")
                 else hashlib.sha256(f.read()).hexdigest()==raw_hash,"raw output hash mismatch")
    except (OSError,EvidenceError):
        if created:
            dst.unlink(missing_ok=True)
        raise
    return {"schema":1,"status":"PASS","operation":"png-to-rgba","pixel_format":"rgba8-straight-byte",
            "width":w,"height":h,"input_png_sha256":original_hash,"input_png_bytes":len(original),
            "output_bytes":len(raw),"artifact":{"path":dst.name,"sha256":raw_hash},
            "decoder":{"name":"Pillow","version":PIL.__version__},
            "color_metadata_present":color_metadata,"color_transform_applied":False,
            "native_render_proven":False,
            "scope":"single caller-supplied PNG decoded to raw samples; no render or color-management proof"}
