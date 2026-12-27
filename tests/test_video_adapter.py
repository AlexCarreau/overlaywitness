"""Actual FFmpeg smoke tests for optional audit-overlay. No media downloads."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "src"
FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def rgba_sequence(n=12, delay=0, missing=None, leak=False):
    data = bytearray()
    for f in range(n):
        active = (2+delay <= f < 5+delay or 7+delay <= f < 10+delay) and f != missing
        for y in range(64):
            for x in range(64):
                a = 255 if active and 12 <= x < 32 and 20 <= y < 40 else 0
                if leak and f == 3 and x == 0 and y == 0:
                    a = 1
                data.extend((255,255,255,a))
    return bytes(data)


@unittest.skipUnless(FFMPEG and FFPROBE, "existing FFmpeg and ffprobe required")
class CaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for mode in ("-encoders","-decoders"):
            r = subprocess.run([FFMPEG,"-hide_banner",mode],capture_output=True,text=True,timeout=5)
            if "libvpx-vp9" not in r.stdout:
                raise unittest.SkipTest("local libvpx-vp9 encoder and decoder required")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="overlaywitness-audit-test-")
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def encode(self, label, *, n=12, delay=0, missing=None, leak=False, rate=60,
               offset=None, duplicate_stream=False):
        raw = self.root/f"{label}.rgba"
        raw.write_bytes(rgba_sequence(n,delay,missing,leak))
        out = self.root/f"{label}.webm"
        command = [FFMPEG,"-nostdin","-hide_banner","-loglevel","error","-threads","1",
                   "-filter_threads","1","-f","rawvideo","-pix_fmt","rgba","-s","64x64",
                   "-framerate",str(rate),"-i",str(raw)]
        if duplicate_stream:
            command += ["-map","0:v","-map","0:v"]
        if offset is not None:
            command += ["-output_ts_offset",str(offset)]
        command += ["-c:v","libvpx-vp9","-threads","1","-lossless","1","-pix_fmt",
                    "yuva420p","-auto-alt-ref","0",str(out)]
        r = subprocess.run(command,capture_output=True,text=True,timeout=12)
        self.assertEqual(r.returncode,0,r.stderr)
        return out

    def audit(self, path, label="evidence", *, expected=0, decoder="libvpx-vp9",
              runs="2:5,7:10", safe="4,4,60,60", extra=()):
        out = self.root/label
        command=[sys.executable,"-m","overlaywitness","audit-overlay",str(path),
                 "--fps","60/1","--frames","12","--active-runs",runs,"--safe",safe,
                 "--output",str(out),"--ffmpeg",FFMPEG,"--ffprobe",FFPROBE]
        if decoder:
            command += ["--decoder",decoder]
        command += list(extra)
        r=subprocess.run(command,capture_output=True,text=True,timeout=20,
                         env={**os.environ,"PYTHONPATH":str(SOURCE),"PYTHONDONTWRITEBYTECODE":"1"})
        self.assertEqual(r.returncode,expected,(r.stdout,r.stderr))
        q=json.loads(r.stdout)
        self.assertEqual(q["status"],{0:"PASS",1:"FAIL",2:"INVALID"}[expected])
        if expected != 2:
            self.assertEqual(q["coverage"],"observed-all")
            self.assertFalse(q["native_render_proven"])
            self.assertEqual(json.loads((out/"receipt.json").read_text()),q)
            self.assertEqual(len(list(out.glob("frame-*.rgba"))),12)
            self.assertFalse((out/"decoded.raw").exists())
        return q,out

    def test_correct_capture_and_original_byte_parity(self):
        q,out=self.audit(self.encode("good"))
        self.assertEqual(q["capture"]["pts"],[0,17,33,50,67,83,100,117,133,150,167,183])
        self.assertEqual(q["capture"]["time_base"],"1/1000")
        self.assertEqual(q["observed_frames"],[[0,12]])
        self.assertEqual(b"".join((out/f"frame-{i:05d}.rgba").read_bytes() for i in range(12)),
                         rgba_sequence())
        # The existing v1 entry point can independently recheck generated evidence.
        r=subprocess.run([sys.executable,"-m","overlaywitness","check",str(out/"manifest.json")],
                         env={**os.environ,"PYTHONPATH":str(SOURCE),"PYTHONDONTWRITEBYTECODE":"1"},
                         capture_output=True,text=True,timeout=5)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(json.loads(r.stdout)["observations"],q["observations"])

    def test_one_frame_delay(self):
        q,_=self.audit(self.encode("late",delay=1),expected=1)
        self.assertEqual([(f["frame"],f["code"]) for f in q["findings"]],
                         [(2,"empty-active"),(5,"nonempty-blank"),(7,"empty-active"),(10,"nonempty-blank")])

    def test_missing_active_frame(self):
        q,_=self.audit(self.encode("missing",missing=3),expected=1)
        self.assertEqual([(f["frame"],f["code"]) for f in q["findings"]],[(3,"empty-active")])

    def test_one_pixel_safe_leak(self):
        q,_=self.audit(self.encode("leak",leak=True),expected=1)
        self.assertEqual([(f["frame"],f["code"]) for f in q["findings"]],[(3,"outside-safe")])
        self.assertEqual(q["observations"][3]["alpha"]["outside_safe_pixels"],1)

    def test_default_decoder_alpha_loss(self):
        # Native decoder behavior can change in other FFmpeg builds; force the
        # built-in VP9 decoder here rather than a platform-default selection.
        q,_=self.audit(self.encode("opaque"),expected=1,decoder="vp9")
        self.assertTrue(all(r["alpha"]["visible_pixels"]==4096 for r in q["observations"]))
        self.assertTrue(all(r["alpha"]["outside_safe_pixels"]==960 for r in q["observations"]))
        self.assertEqual(q["capture"]["fully_opaque_frames"],list(range(12)))
        self.assertTrue(any(w["code"]=="fully-opaque-decoded-frames" for w in q["warnings"]))

    def test_missing_decoded_frame_is_invalid(self):
        q,out=self.audit(self.encode("short",n=11),expected=2)
        self.assertIn("frame count",q["error"])
        self.assertFalse(out.exists())

    def test_extra_decoded_frame_is_invalid(self):
        q,out=self.audit(self.encode("long",n=13),expected=2)
        self.assertIn("frame count",q["error"])
        self.assertFalse(out.exists())

    def test_wrong_cfr_pts_is_invalid(self):
        q,out=self.audit(self.encode("rate",rate=30),expected=2)
        self.assertIn("PTS",q["error"])
        self.assertFalse(out.exists())

    def test_nonzero_start_is_invalid(self):
        q,out=self.audit(self.encode("shift",offset=0.2),expected=2)
        self.assertIn("nonzero initial PTS",q["error"])
        self.assertFalse(out.exists())

    def test_multiple_streams_are_invalid(self):
        q,out=self.audit(self.encode("multi",duplicate_stream=True),expected=2)
        self.assertIn("one video stream",q["error"])
        self.assertFalse(out.exists())

    def test_protected_rectangle_is_measured(self):
        q,_=self.audit(self.encode("protect"),expected=1,extra=("--protect-rect","16,20,20,30"))
        self.assertEqual([r["alpha"]["protected_pixels"] for r in q["observations"]],
                         [0,0,40,40,40,0,0,40,40,40,0,0])

    def test_refuse_existing_output_and_invalid_runs(self):
        path=self.encode("exists")
        out=self.root/"evidence";out.mkdir();(out/"sentinel").write_bytes(b"unchanged")
        self.audit(path,expected=2)
        self.assertEqual((out/"sentinel").read_bytes(),b"unchanged")
        self.assertEqual(list(out.iterdir()),[out/"sentinel"])
        q,new=self.audit(path,"overlap",expected=2,runs="2:6,5:10")
        self.assertIn("disjoint",q["error"]); self.assertFalse(new.exists())

    def test_unavailable_decoder_is_error_and_no_output(self):
        q,out=self.audit(self.encode("good"),expected=2,decoder="not-a-decoder")
        self.assertIn("FFmpeg",q["error"]);self.assertFalse(out.exists())

    def test_actual_duplicate_pts_rejected(self):
        out=self.root/"duplicate.webm"
        r=subprocess.run([FFMPEG,"-nostdin","-hide_banner","-loglevel","error",
                          "-threads","1","-filter_threads","1","-f","lavfi","-i",
                          "color=c=white@0:s=64x64:r=60,format=rgba",
                          "-vf",r"setpts=if(eq(N\,5)\,PTS-1\,PTS)","-frames:v","12",
                          "-fps_mode","passthrough","-c:v","libvpx-vp9","-threads","1",
                          "-lossless","1","-pix_fmt","yuva420p",str(out)],
                         capture_output=True,text=True,timeout=12)
        self.assertEqual(r.returncode,0,r.stderr)
        q,dest=self.audit(out,expected=2,runs="none")
        self.assertIn("duplicate or nonmonotonic",q["error"]);self.assertFalse(dest.exists())

    def test_capture_byte_and_frame_budget_preflight(self):
        out=self.root/"big.webm"
        r=subprocess.run([FFMPEG,"-nostdin","-hide_banner","-loglevel","error","-threads","1",
                          "-filter_threads","1","-f","lavfi","-i","color=c=white@0:s=512x512:r=60,format=rgba",
                          "-frames:v","1","-c:v","libvpx-vp9","-threads","1","-lossless","1",
                          "-pix_fmt","yuva420p",str(out)],capture_output=True,text=True,timeout=12)
        self.assertEqual(r.returncode,0,r.stderr)
        for label,frames,error in (("bytes","128","byte budget"),("frames","2049","frame count")):
            q,dest=self.audit(out,label,expected=2,runs="none",extra=("--frames",frames))
            self.assertIn(error,q["error"]);self.assertFalse(dest.exists())

    def test_bounded_subprocess_log_fails_closed(self):
        from unittest.mock import patch
        from overlaywitness.video_adapter import run
        from overlaywitness.core import EvidenceError
        with patch("overlaywitness.video_adapter.MAX_CAPTURE_LOG",128):
            with self.assertRaisesRegex(EvidenceError,"log exceeded"):
                run([sys.executable,"-c","print('x'*1024)"],3)

    def test_duplicate_and_coarse_pts_validator(self):
        # Exact parser-level guards beyond the actual above encoded controls.
        from overlaywitness.video_adapter import pts_rows
        from overlaywitness.core import EvidenceError
        from fractions import Fraction
        def log(base, pts):
            return f"config in time_base: {base}, frame_rate: 60/1\n" + "\n".join(
                f"n: {i} pts: {p} pts_time:0 s:64x64" for i,p in enumerate(pts))
        for base,pts in (("1/1000",[0,17,17]),("1/60",[0,1,2]),("1/1000",[0,17,34,50])):
            with self.subTest(base=base,pts=pts):
                with self.assertRaises(EvidenceError):
                    pts_rows(log(base,pts),3,64,64,Fraction(60,1))


if __name__ == "__main__":
    unittest.main()
