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


def scanline_bytes(w,h,interlace):
    # RGBA8 has four bytes per pixel, plus one filter byte per nonempty
    # pass row. W3C PNG 3, sections 8.1, 9 and 10.2.
    if not interlace:
        return h*(1+4*w)
    total=0
    for x,y,dx,dy in ((0,0,8,8),(4,0,8,8),(0,4,4,8),(2,0,4,4),
                       (0,2,2,4),(1,0,2,2),(0,1,1,2)):
        pw=max(0,(w-x+dx-1)//dx)
        ph=max(0,(h-y+dy-1)//dy)
        if pw and ph:
            total+=ph*(1+4*pw)
    return total


def check_envelope(original, expected_size=None):
    """Validate framing, CRC and bounded exact filtered data length, not samples."""
    need(len(original) >= 33 and original[12:16] == b"IHDR", "PNG IHDR missing")
    need(struct.unpack_from(">I",original,8)[0] == 13, "invalid PNG IHDR length")
    w,h,depth,color,compression,filter_method,interlace=struct.unpack_from(">IIBBBBB",original,16)
    need(w>0 and h>0 and w*h<=MAX_PIXELS, "PNG dimensions exceed limit")
    need(depth==8 and color==6, "PNG IHDR must be 8-bit RGBA")
    need(compression==0 and filter_method==0 and interlace in (0,1), "unsupported PNG IHDR method")
    need(expected_size is None or (w,h)==expected_size, "PNG dimensions differ from manifest")
    remaining=scanline_bytes(w,h,interlace)
    decoder=zlib.decompressobj()
    # Never allocate unbounded inflated data. 64KiB compressed and output
    # slices, and stop at the first extra byte. Pillow still decodes samples.
    def accept(data):
        nonlocal remaining
        for start in range(0,len(data),65536):
            if decoder.eof:
                break  # PNG 3 §11.2.3 recommends ignoring trailing compressed padding.
            part=data[start:start+65536]
            while True:
                try:
                    decoded=decoder.decompress(part,min(65536,remaining+1))
                except zlib.error as e:
                    raise EvidenceError("invalid PNG IDAT zlib stream") from e
                need(len(decoded)<=remaining, "PNG IDAT decoded length exceeds scanlines")
                remaining-=len(decoded)
                if decoder.eof:
                    break
                part=decoder.unconsumed_tail
                # Empty input drains any buffered output after max_length.
                if not part and not decoded:
                    break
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
            accept(memoryview(original)[pos+8:pos+8+n])
        elif idat:
            idat_ended=True
        if tag==b"IEND":
            need(n==0 and idat and end==len(original), "invalid PNG IEND or trailing data")
            need(decoder.eof and remaining==0, "PNG IDAT decoded length or zlib end mismatch")
            return w,h
        pos=end
    raise EvidenceError("PNG IEND missing")


def decode_rgba_png(original, expected_size=None):
    """Decode one bounded, exact RGBA8 PNG in memory; no files written."""
    try:
        import PIL
        from PIL import Image
    except ImportError as e:
        raise EvidenceError("optional PNG adapter requires Pillow; raw checker needs no dependency") from e
    need(len(original) <= MAX_PNG_BYTES and original.startswith(PNG_SIGNATURE), "invalid PNG signature or size")
    header_size=check_envelope(original, expected_size)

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
    return raw, {"encoding":"png-rgba8","decoded_rgba_sha256":hashlib.sha256(raw).hexdigest(),
                 "decoder":{"name":"Pillow","version":PIL.__version__},
                 "color_metadata_present":color_metadata,"color_transform_applied":False,
                 "width":w,"height":h,"decoded_bytes":len(raw)}


def png_to_rgba(input_path, output_path):
    src, dst = Path(input_path), Path(output_path)
    need(src.is_file() and not src.is_symlink(), "PNG input must be a regular non-symlink file")
    need(not dst.exists() and not dst.is_symlink(), "output already exists")
    need(src.stat().st_size <= MAX_PNG_BYTES, "PNG file too large")
    with src.open("rb") as f:
        original = f.read(MAX_PNG_BYTES + 1)
    raw, info = decode_rgba_png(original)
    w,h = info["width"],info["height"]
    raw_hash=info["decoded_rgba_sha256"]
    original_hash=hashlib.sha256(original).hexdigest()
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
            "decoder":info["decoder"],
            "color_metadata_present":info["color_metadata_present"],"color_transform_applied":False,
            "native_render_proven":False,
            "scope":"single caller-supplied PNG decoded to raw samples; no render or color-management proof"}
