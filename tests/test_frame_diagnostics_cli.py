"""Exercise the optional module CLI; normal check remains the certification gate."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[1] / "src"
W = H = 8


def raster(points):
    data = bytearray(W * H * 4)
    for x, y, a in points:
        i = (y * W + x) * 4
        data[i:i+4] = bytes([130,90,50,a])
    return bytes(data)


def protected(points):
    data = bytearray(W * H)
    for x,y in points:
        data[y*W+x] = 255
    return bytes(data)


class FrameDiagnosticsCLI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = Path(self.tmp.name)
        self.m = {"schema":1,"width":W,"height":H,"frame_count":1,
                  "fps":{"num":60,"den":1},"source_sha256":"a"*64,"environment_sha256":"b"*64,
                  "pixel_format":"rgba8-straight-byte",
                  "policy":{"coverage":"observed-all","safe_rect":[0,0,W,H],"require_protect":True,
                            "require_composite":False,"diagnostic_alpha":128,"composite_tolerance":2},
                  "states":[{"id":"s","blank":False,"runs":[[0,1]]}],
                  "observations":[]}
        self.observation(0, "s", raster([(1,1,1)]), protected([(1,1)]))

    def tearDown(self):
        self.tmp.cleanup()

    def artifact(self,name,data):
        (self.p/name).write_bytes(data)
        return {"path":name,"sha256":hashlib.sha256(data).hexdigest()}

    def observation(self, frame,state,overlay,mask=None):
        o={"frame":frame,"state":state,
           "source_sha256":"a"*64,"environment_sha256":"b"*64,
           "overlay":self.artifact(f"{frame}.rgba",overlay)}
        if mask is not None:
            o["protect"]=self.artifact(f"{frame}.mask",mask)
        self.m["observations"].append(o)
        return o

    def replace_overlay(self, points):
        self.m["observations"][0]["overlay"] = self.artifact("0.rgba",raster(points))

    def command(self, command, expected, frame=None):
        f=self.p/"manifest.json"
        f.write_text(json.dumps(self.m),encoding="utf-8")
        args=[sys.executable,"-m","overlaywitness",command,str(f)]
        if frame is not None:
            args.append(str(frame))
        r=subprocess.run(args,env=dict(os.environ,PYTHONPATH=str(SRC),PYTHONDONTWRITEBYTECODE="1"),
                         capture_output=True,text=True,timeout=10)
        self.assertEqual(r.returncode,expected,r.stdout+r.stderr)
        self.assertEqual(r.stderr,"")
        result=json.loads(r.stdout)
        if expected==2:
            self.assertEqual(result["status"],"INVALID")
            self.assertNotIn("intersections",result)
        return result

    def explain(self, frame=0):
        result=self.command("explain-frame",0,frame)
        self.assertEqual(result["status"],"DIAGNOSTIC")
        self.assertEqual(result["coverage"],"not-certified")
        self.assertFalse(result["native_render_proven"])
        self.assertIn("other observations not hash-verified",result["scope"])
        return result

    def test_equal_previous_metrics_different_repair_locations(self):
        mask=protected([(x,y) for y in range(1,7) for x in range(1,7)])
        self.m["observations"][0]["protect"]=self.artifact("0.mask",mask)
        extremes=[(0,0,255),(7,7,255)]
        self.replace_overlay(extremes+[(1,1,1),(2,1,1),(1,2,1),(2,2,53)])
        a=self.explain()
        self.assertEqual(a["intersections"]["protected_mask"],
                         {"bounds":[1,1,3,3],"alpha_counts":[[1,3],[53,1]],"alpha_sum":56,"pixels":4})
        self.assertEqual(a["strict_selected_findings"],["protected-overlap"])
        baseline=self.command("check",1)
        self.assertNotIn("intersections",baseline["observations"][0])
        self.assertEqual(a["alpha"],baseline["observations"][0]["alpha"])
        self.replace_overlay(extremes+[(5,5,53),(6,5,53),(5,6,53),(6,6,53)])
        b=self.explain()
        self.assertEqual(a["alpha"],b["alpha"])
        self.assertEqual(b["intersections"]["protected_mask"],
                         {"bounds":[5,5,7,7],"alpha_counts":[[53,4]],"alpha_sum":212,"pixels":4})

    def test_alpha_one_counts_in_both_independent_regions(self):
        self.m["policy"]["safe_rect"]=[2,2,7,7]
        r=self.explain()
        want={"bounds":[1,1,2,2],"alpha_counts":[[1,1]],"alpha_sum":1,"pixels":1}
        self.assertEqual(r["intersections"]["protected_mask"],want)
        self.assertEqual(r["intersections"]["outside_safe"],want)
        self.assertEqual(r["alpha"]["protected_strong_pixels"],0)
        self.assertEqual(r["strict_selected_findings"],["outside-safe","protected-overlap"])
        self.assertEqual(self.command("check",1)["status"],"FAIL")

    def test_sparse_counts_sorted_and_threshold_is_diagnostic(self):
        self.replace_overlay([(1,1,255),(2,1,128),(3,1,1),(4,1,128)])
        self.m["observations"][0]["protect"]=self.artifact("0.mask",protected([(x,1) for x in range(1,5)]))
        r=self.explain()
        self.assertEqual(r["intersections"]["protected_mask"]["alpha_counts"],[[1,1],[128,2],[255,1]])
        self.assertEqual(r["intersections"]["protected_mask"]["alpha_sum"],512)
        self.assertEqual(r["alpha"]["protected_strong_pixels"],3)
        self.m["policy"]["diagnostic_alpha"]=255
        q=self.explain()
        self.assertEqual(q["intersections"],r["intersections"])
        self.assertEqual(q["alpha"]["protected_strong_pixels"],1)
        self.assertEqual(q["strict_selected_findings"],r["strict_selected_findings"])

    def test_blank_hidden_rgb_is_not_overlap(self):
        self.m["states"][0]["blank"]=True
        raw=bytearray(W*H*4);raw[4*(W+1):4*(W+1)+3]=bytes([255,255,255])
        self.m["observations"][0]["overlay"]=self.artifact("0.rgba",raw)
        r=self.explain()
        want={"bounds":None,"alpha_counts":[],"alpha_sum":0,"pixels":0}
        self.assertEqual(r["intersections"],{"outside_safe":want,"protected_mask":want})
        self.assertEqual(r["strict_selected_findings"],[])
        self.assertEqual(self.command("check",0)["status"],"PASS")

    def test_optional_missing_mask_is_unknown_not_zero(self):
        self.m["policy"]["require_protect"]=False
        del self.m["observations"][0]["protect"]
        r=self.explain()
        self.assertIsNone(r["intersections"]["protected_mask"])
        self.assertIsNone(r["alpha"]["protected_pixels"])
        self.assertEqual(r["intersections"]["outside_safe"]["pixels"],0)

    def test_nonoverlapping_nonempty_overlay(self):
        self.m["observations"][0]["protect"]=self.artifact("0.mask",protected([(7,7)]))
        r=self.explain()
        self.assertEqual(r["intersections"]["protected_mask"]["pixels"],0)
        self.assertIsNone(r["intersections"]["protected_mask"]["bounds"])
        self.assertEqual(r["strict_selected_findings"],[])
        self.command("check",0)

    def test_empty_active_is_local_finding(self):
        self.replace_overlay([])
        r=self.explain()
        self.assertEqual(r["strict_selected_findings"],["empty-active"])
        self.command("check",1)

    def test_blank_nonempty_is_local_finding(self):
        self.m["states"][0]["blank"]=True
        r=self.explain()
        self.assertIn("nonempty-blank",r["strict_selected_findings"])
        self.command("check",1)

    def test_composite_mismatch_keeps_same_tolerance_and_selected_scope(self):
        o=self.m["observations"][0]
        raw=(self.p/o["overlay"]["path"]).read_bytes()
        clean=bytes([20,40,60,255])*W*H
        composite=bytearray()
        for i in range(0,len(clean),4):
            a=raw[i+3]
            composite.extend([(raw[i+j]*a+clean[i+j]*(255-a)+127)//255 for j in range(3)]+[255])
        composite[0]+=4
        o["clean"]=self.artifact("clean.rgba",clean)
        o["composite"]=self.artifact("composite.rgba",composite)
        self.m["policy"]["require_composite"]=True
        r=self.explain()
        self.assertEqual(r["composite"],{"max_rgb_error":4,"pixels_over_tolerance":1,"tolerance":2})
        self.assertEqual(r["strict_selected_findings"],["protected-overlap","composite-mismatch"])
        self.assertEqual(r["composite"],self.command("check",1)["observations"][0]["composite"])
        self.m["policy"]["composite_tolerance"]=4
        self.command("explain-frame",2,0)

    def test_selected_tampered_overlay(self):
        (self.p/"0.rgba").write_bytes(bytes(W*H*4))
        self.assertIn("sha256",self.command("explain-frame",2,0)["error"])

    def test_selected_tampered_mask(self):
        (self.p/"0.mask").write_bytes(bytes(W*H))
        self.assertIn("sha256",self.command("explain-frame",2,0)["error"])

    def test_selected_tampered_optional_glyph(self):
        o=self.m["observations"][0]
        o["glyph"]=self.artifact("glyph.rgba",raster([(1,1,1)]))
        (self.p/"glyph.rgba").write_bytes(bytes(W*H*4))
        self.assertIn("sha256",self.command("explain-frame",2,0)["error"])

    def test_selected_nonbinary_mask_rejected(self):
        self.m["observations"][0]["protect"]=self.artifact("0.mask",bytes([1])+bytes(W*H-1))
        self.assertIn("binary",self.command("explain-frame",2,0)["error"])

    def test_required_missing_mask_invalid(self):
        del self.m["observations"][0]["protect"]
        self.command("explain-frame",2,0)

    def test_selected_missing_file_invalid(self):
        (self.p/"0.rgba").unlink()
        self.command("explain-frame",2,0)

    def test_unobserved_index_not_inferred(self):
        self.m["frame_count"]=2
        self.m["states"][0]["runs"]=[[0,2]]
        self.m["policy"]["coverage"]="state-representative"
        self.assertIn("not observed",self.command("explain-frame",2,1)["error"])
        self.explain(0)
        self.command("explain-frame",2,-1)
        self.command("explain-frame",2,2)

    def test_unselected_same_size_tamper_not_claimed_verified(self):
        self.m["frame_count"]=2
        self.m["states"][0]["runs"]=[[0,2]]
        self.observation(1,"s",raster([(1,1,1)]),protected([(1,1)]))
        (self.p/"1.rgba").write_bytes(bytes(W*H*4))
        r=self.explain(0)
        self.assertEqual(set(r["verified_selected_roles"]),{"overlay","protect"})
        self.command("check",2)

    def test_unselected_missing_file_fails_shared_preflight(self):
        self.m["frame_count"]=2
        self.m["states"][0]["runs"]=[[0,2]]
        self.observation(1,"s",raster([(1,1,1)]),protected([(1,1)]))
        (self.p/"1.rgba").unlink()
        self.command("explain-frame",2,0)

    def test_duplicate_observation_rejected(self):
        self.m["frame_count"]=2
        self.m["states"][0]["runs"]=[[0,2]]
        self.m["observations"].append(dict(self.m["observations"][0]))
        self.command("explain-frame",2,0)

    def test_unsafe_path_and_stale_identity(self):
        o=self.m["observations"][0]
        o["environment_sha256"]="c"*64
        self.command("explain-frame",2,0)
        o["environment_sha256"]="b"*64
        o["overlay"]["path"]="../0.rgba"
        self.command("explain-frame",2,0)

    def test_selected_png_verified_without_inference(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("optional PNG dependency unavailable")
        p=self.p/"frame.png";Image.frombytes("RGBA",(W,H),raster([(1,1,1)])).save(p)
        self.m["observations"][0]["overlay"]={"path":p.name,"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),"encoding":"png-rgba8"}
        r=self.explain()
        self.assertEqual(r["intersections"]["protected_mask"]["alpha_counts"],[[1,1]])
        self.assertIn("png_decoding",r["verified_selected_roles"]["overlay"])
        self.command("check",1)
        v=bytearray(p.read_bytes());v[-1]^=1;p.write_bytes(v)
        self.command("explain-frame",2,0)


if __name__=="__main__":
    unittest.main()
