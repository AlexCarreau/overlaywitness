"""Original tiny PNG fixtures and actual module CLI, optional Pillow dependency."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

SRC=Path(__file__).resolve().parents[1]/"src"

def chunk(tag,data):
    return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)

def png(raw, width=2, height=1, depth=8, color=6, extra=b""):
    # Small original sample encoded with PNG filters=0, no bundled assets.
    bpp={6:4,2:3}[color]*(depth//8)
    rows=b"".join(b"\x00"+raw[i*width*bpp:(i+1)*width*bpp] for i in range(height))
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",width,height,depth,color,0,0,0))+extra+chunk(b"IDAT",zlib.compress(rows))+chunk(b"IEND",b"")

def method_png(w,h,filtered,compression=0,filter_method=0,interlace=0,split=False):
    compressed=zlib.compress(filtered)
    idat=(chunk(b"IDAT",compressed[:3])+chunk(b"IDAT",compressed[3:])) if split else chunk(b"IDAT",compressed)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,6,compression,filter_method,interlace))+idat+chunk(b"IEND",b"")

def adam7_fixture(w,h):
    # Independent 8x8 pass-number table, not the decoder's step formula.
    grid=((1,6,4,6,2,6,4,6),(7,)*8,(5,6,5,6,5,6,5,6),(7,)*8,
          (3,6,4,6,3,6,4,6),(7,)*8,(5,6,5,6,5,6,5,6),(7,)*8)
    raw=bytes(v for y in range(h) for x in range(w) for v in ((x*29)%256,(y*31)%256,17,(x+y)%256 or 255))
    filtered=bytearray()
    for p in range(1,8):
        for y in range(h):
            row=b"".join(raw[(y*w+x)*4:(y*w+x+1)*4] for x in range(w) if grid[y%8][x%8]==p)
            if row: filtered.extend(b"\x00"+row)
    return method_png(w,h,filtered,interlace=1,split=True),raw

@unittest.skipUnless(importlib.util.find_spec("PIL"),"optional Pillow not installed")
class PNGCLI(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name)
        self.raw=bytes([24,100,200,1,0,0,0,255])
        self.original=png(self.raw)
        self.source=self.p/"f.png";self.source.write_bytes(self.original)
        self.out=self.p/"f.rgba"
    def tearDown(self):self.tmp.cleanup()
    def call(self,args):
        p=subprocess.run([sys.executable,"-m","overlaywitness",*args],
          env=dict(os.environ,PYTHONPATH=str(SRC),PYTHONDONTWRITEBYTECODE="1"),
          capture_output=True,text=True,timeout=10)
        return p.returncode,json.loads(p.stdout)
    def convert(self):
        return self.call(["png-to-rgba",str(self.source),str(self.out)])
    def test_exact_rgba_sha_and_checker_integration(self):
        rc,r=self.convert();self.assertEqual(rc,0);self.assertEqual(self.out.read_bytes(),self.raw)
        self.assertEqual(r["input_png_sha256"],hashlib.sha256(self.original).hexdigest())
        self.assertEqual(r["artifact"]["sha256"],hashlib.sha256(self.raw).hexdigest())
        self.assertFalse(r["native_render_proven"])
        self.assertEqual((r["width"],r["height"]),(2,1))
        H1,H2="1"*64,"2"*64
        m={"schema":1,"width":2,"height":1,"frame_count":1,"fps":{"num":60,"den":1},
           "source_sha256":H1,"environment_sha256":H2,"pixel_format":"rgba8-straight-byte",
           "policy":{"coverage":"observed-all","safe_rect":[1,0,2,1],"require_protect":False,"require_composite":False,
                     "diagnostic_alpha":128,"composite_tolerance":0},
           "states":[{"id":"active","blank":False,"runs":[[0,1]]}],
           "observations":[{"frame":0,"state":"active","source_sha256":H1,"environment_sha256":H2,"overlay":r["artifact"]}]}
        mf=self.p/"m.json";mf.write_text(json.dumps(m));rc,res=self.call(["check",str(mf)])
        self.assertEqual(rc,1);a=res["observations"][0]["alpha"]
        self.assertEqual((a["outside_safe_pixels"],a["outside_safe_max_alpha"],a["outside_safe_strong_pixels"]),(1,1,0))
    def test_output_exists_preserved(self):
        self.out.write_bytes(b"keep");rc,_=self.convert();self.assertEqual(rc,2);self.assertEqual(self.out.read_bytes(),b"keep")
    def test_non_rgba_rejected(self):
        self.source.write_bytes(png(bytes(6),color=2));rc,_=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
    def test_16_bit_rejected(self):
        self.source.write_bytes(png(bytes(16),depth=16));rc,_=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
    def test_corrupt_crc_rejected(self):
        off=self.original.index(b"IDAT")+4;b=bytearray(self.original);b[off]^=1;self.source.write_bytes(b)
        rc,_=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
    def test_iend_crc_rejected(self):
        b=bytearray(self.original);b[-1]^=1;self.source.write_bytes(b)
        rc,_=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
    def test_trailing_bytes_rejected(self):
        self.source.write_bytes(self.original+b"junk")
        rc,_=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
    def test_apng_control_rejected(self):
        self.source.write_bytes(png(self.raw,extra=chunk(b"acTL",struct.pack(">II",1,0))))
        rc,_=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
    def test_oversized_header_rejected(self):
        # Huge declared dimensions, tiny bytes; reject before decode.
        data=self.original
        header=chunk(b"IHDR",struct.pack(">IIBBBBB",90000,90000,8,6,0,0,0))
        self.source.write_bytes(data[:8]+header+data[33:])
        rc,r=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
        self.assertEqual(r["error"],"PNG dimensions exceed limit")
    def test_unknown_critical_chunk_rejected(self):
        self.source.write_bytes(png(self.raw,extra=chunk(b"ABCD",b"x")))
        rc,r=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
        self.assertEqual(r["error"],"unknown critical PNG chunk")
    def test_rgba_trns_rejected(self):
        self.source.write_bytes(png(self.raw,extra=chunk(b"tRNS",bytes(6))))
        rc,r=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
        self.assertEqual(r["error"],"tRNS forbidden for RGBA PNG")
    def test_duplicate_gamma_rejected(self):
        g=chunk(b"gAMA",struct.pack(">I",45455))
        self.source.write_bytes(png(self.raw,extra=g+g))
        rc,r=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
        self.assertEqual(r["error"],"duplicate singleton PNG chunk")
    def test_bad_chunk_reserved_bit_and_nonletter_rejected(self):
        for kind in (b"abca",b"a1CD"):
            with self.subTest(kind=kind):
                self.source.write_bytes(png(self.raw,extra=chunk(kind,b"x")))
                rc,r=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
                self.assertEqual(r["error"],"invalid PNG chunk name or reserved bit")
    def test_noncontiguous_idat_rejected(self):
        z=zlib.compress(b"\x00"+self.raw)
        self.source.write_bytes(self.original[:33]+chunk(b"IDAT",z[:3])+chunk(b"tEXt",b"key\0text")+
                                chunk(b"IDAT",z[3:])+chunk(b"IEND",b""))
        rc,r=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
        self.assertEqual(r["error"],"noncontiguous PNG IDAT")
    def test_contiguous_idat_valid(self):
        z=zlib.compress(b"\x00"+self.raw)
        self.source.write_bytes(self.original[:33]+chunk(b"IDAT",z[:3])+chunk(b"IDAT",z[3:])+chunk(b"IEND",b""))
        rc,_=self.convert();self.assertEqual(rc,0);self.assertEqual(self.out.read_bytes(),self.raw)
    def test_legal_ancillary_and_optional_palette(self):
        self.source.write_bytes(png(self.raw,extra=chunk(b"vpAg",b"x")+chunk(b"PLTE",bytes([10,20,30]))))
        rc,_=self.convert();self.assertEqual(rc,0);self.assertEqual(self.out.read_bytes(),self.raw)
    def test_non_png_rejected(self):
        self.source.write_bytes(b"unknown");rc,_=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
    def test_source_symlink_rejected(self):
        original=self.p/"real.png";self.source.rename(original);self.source.symlink_to(original)
        rc,_=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
    def test_reserved_ihdr_methods_rejected(self):
        for methods in ({"compression":1},{"filter_method":1},{"interlace":2}):
            with self.subTest(methods=methods):
                self.source.write_bytes(method_png(2,1,b"\x00"+self.raw,**methods))
                rc,r=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
                self.assertEqual(r["error"],"unsupported PNG IHDR method")
    def test_exact_filtered_length_and_zlib_end(self):
        for filtered in (b"\x00"+self.raw+b"\x00"+self.raw,b"\x00"+self.raw[:-1],
                         b"\x00"+self.raw+bytes(1_000_000)):
            with self.subTest(length=len(filtered)):
                self.source.write_bytes(method_png(2,1,filtered))
                rc,r=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
                self.assertIn("PNG IDAT decoded length",r["error"])
        compressed=zlib.compress(b"\x00"+self.raw)[:-1]
        self.source.write_bytes(self.original[:33]+chunk(b"IDAT",compressed)+chunk(b"IEND",b""))
        rc,r=self.convert();self.assertEqual(rc,2);self.assertFalse(self.out.exists())
    def test_valid_adam7_and_large_stream(self):
        for w,h in ((1,1),(1,9),(9,1),(9,10)):
            encoded,raw=adam7_fixture(w,h)
            self.source.write_bytes(encoded);rc,_=self.convert();self.assertEqual(rc,0)
            self.assertEqual(self.out.read_bytes(),raw);self.out.unlink()
        w,h=257,257;raw=bytes([9,8,7,1])*(w*h)
        self.source.write_bytes(png(raw,width=w,height=h));rc,_=self.convert();self.assertEqual(rc,0)
        self.assertEqual(self.out.read_bytes(),raw)
    def test_gamma_metadata_reported_no_transform(self):
        self.source.write_bytes(png(self.raw,extra=chunk(b"gAMA",struct.pack(">I",45455))))
        rc,r=self.convert();self.assertEqual(rc,0);self.assertEqual(self.out.read_bytes(),self.raw)
        self.assertIn("gamma",r["color_metadata_present"]);self.assertFalse(r["color_transform_applied"])

if __name__=="__main__":unittest.main()
