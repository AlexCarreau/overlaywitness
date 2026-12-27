"""Direct PNG manifest regressions; original tiny synthetic fixtures only."""
import hashlib, importlib.util, json, os, struct, subprocess, sys, tempfile, unittest
from pathlib import Path
from test_png_cli import png, chunk, method_png, adam7_fixture

SRC=Path(__file__).resolve().parents[1]/"src"
H1,H2="1"*64,"2"*64

@unittest.skipUnless(importlib.util.find_spec("PIL"),"optional Pillow not installed")
class PNGManifestCLI(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name)
        self.raw=bytes([9,8,7,0,20,30,40,255]);self.scope=[1,0,2,1]
        self.m={"schema":1,"width":2,"height":1,"frame_count":1,"fps":{"num":60,"den":1},
          "source_sha256":H1,"environment_sha256":H2,"pixel_format":"rgba8-straight-byte",
          "policy":{"coverage":"observed-all","safe_rect":self.scope,"require_protect":False,
            "require_composite":False,"diagnostic_alpha":128,"composite_tolerance":0},
          "states":[{"id":"a","blank":False,"runs":[[0,1]]}],"observations":[]}
        self.o={"frame":0,"state":"a","source_sha256":H1,"environment_sha256":H2,
                "overlay":self.art("image.png",png(self.raw),True)}
        self.m["observations"].append(self.o)
    def tearDown(self):self.tmp.cleanup()
    def art(self,name,data,encoded=False):
        (self.p/name).write_bytes(data)
        a={"path":name,"sha256":hashlib.sha256(data).hexdigest()}
        if encoded:a["encoding"]="png-rgba8"
        return a
    def run_cli(self,expected):
        path=self.p/"manifest.json";path.write_text(json.dumps(self.m))
        before={x.name for x in self.p.iterdir()}
        p=subprocess.run([sys.executable,"-m","overlaywitness","check",str(path)],
           capture_output=True,text=True,timeout=15,env=dict(os.environ,PYTHONPATH=str(SRC),PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(p.returncode,expected,p.stdout+p.stderr);self.assertEqual(p.stderr,"")
        self.assertEqual(before,{x.name for x in self.p.iterdir()})
        return json.loads(p.stdout)
    def double(self,other):
        self.m["frame_count"]=2;self.m["states"][0]["runs"]=[[0,2]]
        self.m["observations"].append(dict(self.o,frame=1,overlay=other))
    def test_exact_png_matches_raw_and_receipt_hashes(self):
        p=self.run_cli(0);r=p["observations"][0];info=r["png_decoding"]["overlay"]
        self.assertEqual(r["overlay_sha256"],self.o["overlay"]["sha256"])
        self.assertEqual(info["decoded_rgba_sha256"],hashlib.sha256(self.raw).hexdigest())
        self.assertNotEqual(r["overlay_sha256"],info["decoded_rgba_sha256"])
        self.assertEqual(p["declared_artifact_bytes"],8);self.assertEqual(p["declared_encoded_artifact_bytes"],(self.p/"image.png").stat().st_size)
        self.assertFalse(info["color_transform_applied"]);self.assertFalse(p["native_render_proven"])
        self.o["overlay"]=self.art("image.raw",self.raw);q=self.run_cli(0)
        self.assertEqual(r["alpha"],q["observations"][0]["alpha"]);self.assertNotIn("png_decoding",q["observations"][0])
    def test_same_decoded_art_different_container_and_raw(self):
        self.double(self.art("different.png",png(self.raw,extra=chunk(b"tEXt",b"key\0label")),True))
        self.assertEqual(self.run_cli(0)["observed_count"],2)
        self.m["observations"][1]["overlay"]=self.art("different.raw",self.raw);self.run_cli(0)
    def test_hidden_rgb_contradiction_still_fails(self):
        self.double(self.art("diff.png",png(bytes([0,0,0,0])+self.raw[4:]),True))
        self.assertIn("observed-state-contradiction",{x["code"] for x in self.run_cli(1)["findings"]})
    def test_strict_alpha_and_mask(self):
        self.o["overlay"]=self.art("outside.png",png(bytes([9,8,7,1])+self.raw[4:]),True)
        self.o["protect"]=self.art("mask.raw",bytes([0,255]));self.m["policy"]["require_protect"]=True
        r=self.run_cli(1)["observations"][0]["alpha"]
        self.assertEqual((r["outside_safe_pixels"],r["outside_safe_strong_pixels"],r["protected_pixels"]),(1,0,1))
    def test_png_mask_and_ambiguous_encoding_rejected(self):
        self.o["protect"]=self.art("mask.png",png(self.raw),True);self.run_cli(2);del self.o["protect"]
        for value in (None,"PNG","raw",True):
            with self.subTest(value=value):
                self.o["overlay"]["encoding"]=value;self.run_cli(2)
        del self.o["overlay"]["encoding"];self.run_cli(2)
    def test_wrong_file_hash_and_wrong_dimensions_rejected(self):
        self.o["overlay"]["sha256"]="0"*64;self.run_cli(2)
        self.o["overlay"]=self.art("swapped.png",png(self.raw,width=1,height=2),True);self.run_cli(2)
    def test_strict_malformed_png_with_correct_hash(self):
        for malformed in (png(bytes(6),color=2),png(self.raw,extra=chunk(b"ABCD",b"x")),
                          png(self.raw)+b"junk",png(self.raw,extra=chunk(b"acTL",struct.pack(">II",1,0)))):
            with self.subTest(length=len(malformed)):
                self.o["overlay"]=self.art("bad.png",malformed,True);self.run_cli(2)
    def test_path_escape_symlink_conflicting_same_path(self):
        real=dict(self.o["overlay"])
        self.o["overlay"]["path"]="../image.png";self.run_cli(2)
        (self.p/"alias.png").symlink_to(self.p/"image.png")
        self.o["overlay"]=dict(real,path="alias.png");self.run_cli(2)
        self.o["overlay"]=real;self.double(dict(real,sha256="0"*64));self.run_cli(2)
    def test_png_optional_roles_exact_composite_and_glyph_metadata(self):
        clean=bytes([100,100,100,255]*2);composite=clean[:4]+self.raw[4:]
        self.o.update(clean=self.art("clean.png",png(clean),True),
                      composite=self.art("comp.png",png(composite),True),
                      glyph=self.art("glyph.png",png(self.raw),True))
        self.m["policy"]["require_composite"]=True
        r=self.run_cli(0);self.assertEqual(set(r["observations"][0]["png_decoding"]),{"overlay","glyph","clean","composite"})
        self.assertEqual(r["observations"][0]["composite"]["max_rgb_error"],0)
        self.assertEqual(r["declared_artifact_bytes"],32)
        self.o["composite"]=self.art("bad-comp.png",png(clean),True);self.run_cli(1)
    def test_direct_reserved_ihdr_methods(self):
        for methods in ({"compression":1},{"filter_method":1},{"interlace":2}):
            with self.subTest(methods=methods):
                self.o["overlay"]=self.art("bad-method.png",method_png(2,1,b"\x00"+self.raw,**methods),True)
                self.assertEqual(self.run_cli(2)["error"],"unsupported PNG IHDR method")
    def test_direct_exact_filtered_length(self):
        for filtered in (b"\x00"+self.raw+b"\x00"+self.raw,b"\x00"+self.raw[:-1],b"\x00"+self.raw+bytes(1_000_000)):
            with self.subTest(length=len(filtered)):
                self.o["overlay"]=self.art("bad-size.png",method_png(2,1,filtered),True)
                self.assertIn("PNG IDAT decoded length",self.run_cli(2)["error"])
    def test_direct_valid_adam7(self):
        encoded,raw=adam7_fixture(9,10)
        self.m.update(width=9,height=10);self.m["policy"]["safe_rect"]=[0,0,9,10]
        self.o["overlay"]=self.art("adam7.png",encoded,True)
        info=self.run_cli(0)["observations"][0]["png_decoding"]["overlay"]
        self.assertEqual(info["decoded_rgba_sha256"],hashlib.sha256(raw).hexdigest())
    def test_original_timeline_coverage_never_inferred(self):
        self.m["frame_count"]=5;self.m["states"][0]["runs"]=[[0,5]]
        self.o["frame"]=3;self.run_cli(2)
        self.m["policy"]["coverage"]="state-representative"
        r=self.run_cli(0);self.assertEqual(r["unobserved_frames"],[[0,3],[4,5]]);self.assertFalse(r["native_render_proven"])
    def many(self,count):
        self.m["frame_count"]=count;self.m["states"][0]["runs"]=[[0,count]]
        self.m["observations"]=[dict(self.o,frame=f) for f in range(count)]
    def test_both_composite_roles_count_toward_decoded_budget(self):
        # A tiny compressed 1024x1024 artifact repeatedly claimed. No huge raw file
        # or decode necessary: 171*3*4MiB exceeds 2GiB, old two-role count would not.
        self.m.update(width=1024,height=1024)
        a=self.art("large.png",png(bytes(4*1024*1024),width=1024,height=1024),True)
        self.o.update(overlay=a,clean=a,composite=a);self.many(171)
        r=self.run_cli(2);self.assertEqual(r["error"],"total artifact read budget exceeded")
    def test_encoded_read_budget_counts_reused_paths(self):
        # 1 MB metadata padded PNG: repeat 2150 claims, but only ~1 MB stored.
        a=self.art("padded.png",png(self.raw,extra=chunk(b"vpAg",bytes(1_000_000))),True)
        self.o["overlay"]=a;self.many(2150)
        r=self.run_cli(2);self.assertEqual(r["error"],"total encoded artifact read budget exceeded")
