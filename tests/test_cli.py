"""All assertions exercise the published module CLI, not internal helper calls."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[1] / "src"
H1, H2 = "1"*64, "2"*64


def rgba(points=(), hidden=None, w=4, h=3):
    b = bytearray(w*h*4)
    for x,y,c in points:
        off=(y*w+x)*4;b[off:off+4]=bytes(c)
    if hidden:
        x,y=hidden;b[(y*w+x)*4:(y*w+x)*4+3]=b"\x19\x20\xaa"
    return bytes(b)


def write(p, name, data):
    (p/name).write_bytes(data)
    return {"path":name,"sha256":hashlib.sha256(data).hexdigest()}


class CLI(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.p=Path(self.tmp.name)
        self.active=rgba([(1,1,(255,20,0,255))])
        self.empty=rgba()
        self.m={"schema":1,"width":4,"height":3,"frame_count":3,
                "fps":{"num":60000,"den":1001},"source_sha256":H1,"environment_sha256":H2,
                "pixel_format":"rgba8-straight-byte",
                "policy":{"coverage":"observed-all","safe_rect":[1,1,3,2],"require_protect":True,
                          "require_composite":False,"diagnostic_alpha":128,"composite_tolerance":0},
                "states":[{"id":"A","blank":False,"runs":[[0,1],[2,3]]},
                          {"id":"blank","blank":True,"runs":[[1,2]]}],"observations":[]}
        for f in range(3):
            self.m["observations"].append({"frame":f,"state":"blank" if f==1 else "A",
                "source_sha256":H1,"environment_sha256":H2,
                "overlay":write(self.p,f"f{f}.rgba",self.empty if f==1 else self.active),
                "protect":write(self.p,f"f{f}.mask",bytes(12))})
    def tearDown(self):self.tmp.cleanup()
    def run_cli(self, expected, raw=None):
        file=self.p/"m.json";file.write_text(json.dumps(self.m) if raw is None else raw)
        env=dict(os.environ,PYTHONPATH=str(SRC),PYTHONDONTWRITEBYTECODE="1")
        p=subprocess.run([sys.executable,"-m","overlaywitness","check",str(file)],
                         env=env,capture_output=True,text=True,timeout=10)
        self.assertEqual(p.returncode,expected,p.stdout+p.stderr)
        self.assertEqual(p.stderr,"")
        return json.loads(p.stdout),p.stdout
    def obs(self,f):return next(o for o in self.m["observations"] if o["frame"]==f)
    def data(self,f,data,name="overlay"):
        self.obs(f)[name]=write(self.p,f"new{f}-{name}.raw",data)
    def codes(self,r):return {(x["frame"],x["code"]) for x in r["findings"]}
    def test_complete_disjoint_and_rational(self):
        r,x=self.run_cli(0)
        self.assertEqual(r["observed_frames"],[[0,3]]);self.assertEqual(r["unobserved_frames"],[])
        self.assertEqual(r["coverage"],"observed-all");self.assertFalse(r["native_render_proven"])
        self.assertEqual(r["fps"],{"num":60000,"den":1001});self.assertEqual(r["observations"][0]["alpha"]["bounds"],[1,1,2,2])
        self.assertEqual(x,self.run_cli(0)[1])
        self.m["observations"].reverse()
        rr,_=self.run_cli(0);self.assertNotEqual(r.pop("manifest_sha256"),rr.pop("manifest_sha256"))
        self.assertEqual(r,rr)
    def test_representatives_never_extrapolated(self):
        self.m["policy"]["coverage"]="state-representative";self.m["observations"].pop()
        r,_=self.run_cli(0);self.assertEqual(r["coverage"],"state-representative")
        self.assertEqual(r["unobserved_frames"],[[2,3]]);self.assertEqual(r["observed_count"],2)
        self.assertFalse(r["native_render_proven"])
    def test_exact_all_missing(self):
        self.m["observations"].pop();self.run_cli(2)
    def test_state_missing(self):
        self.m["policy"]["coverage"]="state-representative"
        self.m["observations"].pop(1);self.run_cli(2)
    def test_partition_gap(self):
        self.m["states"][0]["runs"].pop();self.run_cli(2)
    def test_overlapping_runs(self):
        self.m["states"][0]["runs"][0]=[0,2];self.run_cli(2)
    def test_duplicate_state(self):
        self.m["states"][1]["id"]="A";self.run_cli(2)
    def test_duplicate_observation(self):
        self.m["observations"][2]=dict(self.obs(0));self.run_cli(2)
    def test_wrong_state(self):
        self.obs(2)["state"]="blank";self.run_cli(2)
    def test_stale_source(self):
        self.obs(2)["source_sha256"]="3"*64;self.run_cli(2)
    def test_stale_environment(self):
        self.obs(2)["environment_sha256"]="3"*64;self.run_cli(2)
    def test_hidden_rgb_blank(self):
        self.data(1,rgba(hidden=(0,0)));r,_=self.run_cli(0)
        self.assertEqual(r["observations"][1]["alpha"]["visible_pixels"],0)
    def test_nonempty_blank(self):
        self.data(1,rgba([(1,1,(0,0,0,1))]));r,_=self.run_cli(1)
        self.assertIn((1,"nonempty-blank"),self.codes(r))
    def test_empty_active_same_state_contradiction(self):
        self.data(2,self.empty);r,_=self.run_cli(1)
        self.assertIn((2,"empty-active"),self.codes(r))
        self.assertIn((2,"observed-state-contradiction"),self.codes(r))
    def test_dark_shadow_threshold_and_glyph_independent(self):
        pix=[(1,1,(255,20,0,255)),(0,0,(0,0,0,1)),(1,0,(0,0,0,127)),(2,0,(0,0,0,128)),(3,0,(0,0,0,255))]
        for f in [0,2]:
            self.data(f,rgba(pix));self.data(f,self.active,"glyph")
        r,_=self.run_cli(1);a=r["observations"][0]["alpha"]
        self.assertEqual((a["outside_safe_pixels"],a["outside_safe_strong_pixels"],a["outside_safe_max_alpha"]),(4,2,255))
        self.assertEqual(r["observations"][0]["glyph"]["outside_safe_pixels"],0)
    def test_exact_mask_intersection_not_bbox(self):
        self.m["policy"]["safe_rect"]=[0,0,4,3]
        ov=rgba([(0,1,(255,0,0,255)),(3,1,(255,0,0,255))])
        for f in [0,2]:self.data(f,ov)
        # These protected pixels are inside the broad bounding box, but not alpha support.
        mask=bytearray(12);mask[5]=255;mask[6]=255
        self.data(0,mask,"protect");self.run_cli(0)
        mask[4]=255;self.data(0,mask,"protect")
        r,_=self.run_cli(1);self.assertEqual(r["observations"][0]["alpha"]["protected_pixels"],1)
    def test_nonbinary_mask(self):
        self.data(0,b"\x01"+bytes(11),"protect");self.run_cli(2)
    def test_required_mask_missing(self):
        del self.obs(0)["protect"];self.run_cli(2)
    def test_unknown_mask_reported_null(self):
        self.m["policy"]["require_protect"]=False;del self.obs(0)["protect"]
        r,_=self.run_cli(0);self.assertIsNone(r["observations"][0]["alpha"]["protected_pixels"])
    def test_truncated(self):
        self.data(0,self.active[:-1]);self.run_cli(2)
    def test_tamper_same_size(self):
        (self.p/"f0.rgba").write_bytes(self.empty);self.run_cli(2)
    def test_path_escape(self):
        self.obs(0)["overlay"]["path"]="../f0.rgba";self.run_cli(2)
    def test_symlink(self):
        (self.p/"link").symlink_to(self.p/"f0.rgba");self.obs(0)["overlay"]["path"]="link";self.run_cli(2)
    def test_duplicate_json_keys(self):
        self.run_cli(2,raw='{"schema":1,"schema":1}')
    def test_wrong_format(self):
        self.m["pixel_format"]="rgba8-premultiplied";self.run_cli(2)
    def test_noninteger_index(self):
        self.obs(0)["frame"]=0.0;self.run_cli(2)
    def test_composite_correct_and_wrong(self):
        self.m["policy"]["require_composite"]=True
        opaque=bytes([10,20,30,255])*12
        ov=rgba([(1,1,(200,100,0,128))])
        for f in [0,2]:self.data(f,ov)
        for f in range(3):
            expected=bytearray(opaque)
            if f!=1:expected[20:24]=bytes([105,60,15,255])
            self.data(f,opaque,"clean");self.data(f,expected,"composite")
        r,_=self.run_cli(0);self.assertEqual(r["observations"][0]["composite"]["max_rgb_error"],0)
        self.data(2,opaque,"composite");r,_=self.run_cli(1)
        self.assertIn((2,"composite-mismatch"),self.codes(r))
    def test_incomplete_composite_pair(self):
        self.data(0,self.empty,"clean");self.run_cli(2)
    def test_nonopaque_composite(self):
        self.data(0,self.empty,"clean");self.data(0,self.empty,"composite");self.run_cli(2)
    def test_reused_artifact_paths_diagnostic(self):
        self.obs(2)["overlay"]=dict(self.obs(0)["overlay"])
        self.obs(1)["protect"]=dict(self.obs(0)["protect"])
        self.obs(2)["protect"]=dict(self.obs(0)["protect"])
        r,_=self.run_cli(0);self.assertEqual(r["coverage"],"observed-all")
        self.assertFalse(r["native_render_proven"])
        groups=[(x["role"],x["frame_runs"]) for x in r["warnings"] if x["code"]=="artifact-path-reused"]
        self.assertEqual(groups,[("overlay",[[0,1],[2,3]]),("protect",[[0,3]])])
    def test_glyph_outside_overlay_warns_not_silent(self):
        self.data(0,rgba([(0,0,(0,0,0,255))]),"glyph")
        r,_=self.run_cli(0)
        self.assertEqual(r["findings"],[])
        self.assertEqual(r["observations"][0]["glyph_support_outside_overlay_pixels"],1)
        self.assertEqual([x["code"] for x in r["warnings"]],
                         ["glyph-diagnostic-overlap","glyph-support-outside-overlay"])
    def test_local_fix_does_not_exonerate_bad_neighbor(self):
        self.m["states"][0]["runs"]=[[0,1]]
        self.m["states"].append({"id":"neighbor","blank":False,"runs":[[2,3]]})
        self.obs(2)["state"]="neighbor"
        self.data(2,rgba([(1,1,(255,0,0,255)),(3,2,(0,0,0,1))]))
        r,_=self.run_cli(1)
        self.assertEqual(self.codes(r),{(2,"outside-safe")})


if __name__=="__main__":unittest.main()
