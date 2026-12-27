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
    def test_gamma_metadata_reported_no_transform(self):
        self.source.write_bytes(png(self.raw,extra=chunk(b"gAMA",struct.pack(">I",45455))))
        rc,r=self.convert();self.assertEqual(rc,0);self.assertEqual(self.out.read_bytes(),self.raw)
        self.assertIn("gamma",r["color_metadata_present"]);self.assertFalse(r["color_transform_applied"])

if __name__=="__main__":unittest.main()
