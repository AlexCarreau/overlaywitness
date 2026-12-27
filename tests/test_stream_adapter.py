"""Private stream-mode regression tests on original transparent fixtures only."""
import json,os,random,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from test_video_adapter import rgba_sequence, FFMPEG, FFPROBE, SOURCE
from overlaywitness.core import EvidenceError, measure
from overlaywitness.stream_adapter import fast_measure, stream_decode


class ExactMeasure(unittest.TestCase):
    def test_randomized_exact_metric_parity(self):
        rng=random.Random(20261227)
        for i in range(200):
            w,h=rng.randint(1,31),rng.randint(1,27)
            a=bytes(rng.randrange(256) for _ in range(w*h*4))
            if i%3==0:
                a=bytes([0]*(w*h*4))
            m=None if i%2 else bytes(rng.choice((0,255)) for _ in range(w*h))
            x,y=rng.randrange(w),rng.randrange(h)
            safe=[x,y,rng.randint(x+1,w),rng.randint(y+1,h)]
            threshold=rng.choice((1,2,127,128,254,255))
            self.assertEqual(fast_measure(a,m,w,h,safe,threshold),measure(a,m,w,h,safe,threshold))

    def test_stream_timeout_no_partial_receipt(self):
        with tempfile.TemporaryDirectory() as tmp, patch("overlaywitness.stream_adapter.MAX_STREAM_TIME",0.1):
            with self.assertRaisesRegex(EvidenceError,"timed out"):
                stream_decode([sys.executable,"-c","import time;time.sleep(2)"],tmp,1,1,1,{0},[0,0,1,1],None)

    def test_stream_pipe_log_bound(self):
        with tempfile.TemporaryDirectory() as tmp, patch("overlaywitness.stream_adapter.MAX_CAPTURE_LOG",128):
            with self.assertRaisesRegex(EvidenceError,"log exceeded"):
                stream_decode([sys.executable,"-c","import sys;sys.stderr.write('x'*1024)"],tmp,1,1,1,{0},[0,0,1,1],None)


@unittest.skipUnless(FFMPEG and FFPROBE,"local FFmpeg required")
class StreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for mode in ("-encoders","-decoders"):
            r=subprocess.run([FFMPEG,"-hide_banner",mode],capture_output=True,text=True,timeout=5)
            if "libvpx-vp9" not in r.stdout:
                raise unittest.SkipTest("local libvpx-vp9 required")

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="overlaywitness-stream-test-")
        self.root=Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def encode(self,label,n=12,*,raw=None,rate=60,late_pts=False,w=64,h=64):
        if raw is None: raw=rgba_sequence(n)
        p=self.root/f"{label}.webm"
        args=[FFMPEG,"-nostdin","-hide_banner","-v","error","-threads","1","-filter_threads","1",
              "-f","rawvideo","-pix_fmt","rgba","-s",f"{w}x{h}","-framerate",str(rate),"-i","pipe:0"]
        if late_pts:
            args+=["-vf",f"setpts=if(eq(N\\,{n-1})\\,PTS+1\\,PTS)","-fps_mode","passthrough"]
        args+=["-c:v","libvpx-vp9","-threads","1","-lossless","1","-pix_fmt","yuva420p","-auto-alt-ref","0",str(p)]
        r=subprocess.run(args,input=raw,capture_output=True,timeout=30)
        self.assertEqual(r.returncode,0,r.stderr)
        return p

    def audit(self,p,label,expected=0,stream=True,frames=12,decoder="libvpx-vp9",runs="2:5,7:10",
              safe="4,4,60,60",extra=()):
        out=self.root/label
        args=[sys.executable,"-m","overlaywitness","audit-overlay",str(p),"--output",str(out),
              "--fps","60/1","--frames",str(frames),"--active-runs",runs,"--safe",safe,
              "--decoder",decoder,"--ffmpeg",FFMPEG,"--ffprobe",FFPROBE]
        if stream: args.append("--stream")
        args+=list(extra)
        r=subprocess.run(args,capture_output=True,text=True,timeout=45,
                         env={**os.environ,"PYTHONPATH":str(SOURCE),"PYTHONDONTWRITEBYTECODE":"1"})
        self.assertEqual(r.returncode,expected,(r.stdout,r.stderr))
        q=json.loads(r.stdout)
        self.assertEqual(q["status"],{0:"PASS",1:"FAIL",2:"INVALID"}[expected])
        if expected!=2:
            self.assertEqual(q,json.loads((out/"receipt.json").read_text()))
            self.assertFalse(q["native_render_proven"])
            self.assertEqual(q["observed_frames"],[[0,frames]])
            if stream:
                self.assertEqual(q["schema"],2)
                self.assertFalse(q["raw_artifacts_retained"])
                self.assertEqual([x.name for x in out.iterdir()],["receipt.json"])
        return q,out

    def test_stream_matches_archive_all_hashes_and_metrics(self):
        p=self.encode("good")
        archived,_=self.audit(p,"archive",stream=False,extra=("--protect-rect","16,10,20,18"))
        q,_=self.audit(p,"stream",extra=("--protect-rect","16,10,20,18"))
        self.assertEqual(q["decoded_bytes"],12*64*64*4)
        self.assertEqual([x["alpha"] for x in q["observations"]],[x["alpha"] for x in archived["observations"]])
        self.assertEqual([x["overlay_sha256"] for x in q["observations"]],[x["overlay_sha256"] for x in archived["observations"]])
        self.assertEqual([x["pts"] for x in q["observations"]],archived["capture"]["pts"])
        self.assertIn("libvpx-vp9",q["capture"]["stream_mapping"])
        self.assertEqual(q["capture"]["decode_error_policy"],"ffmpeg -xerror")
        self.assertRegex(q["capture"]["ffmpeg_version_sha256"],r"^[0-9a-f]{64}$")

    def test_opaque_gate_full_safe_all_active_archive_and_stream(self):
        # Actual VP9 alpha source: each frame has one active sample.
        frame=bytes([255,255,255,255])+bytes([255,255,255,0])*(64*64-1)
        p=self.encode("opaque",raw=frame*12)
        for stream in (False,True):
            self.audit(p,f"valid-{stream}",stream=stream,runs="all",safe="0,0,64,64")
            q,_=self.audit(p,f"strict-{stream}",expected=1,stream=stream,decoder="vp9",runs="all",safe="0,0,64,64")
            self.assertEqual([x["code"] for x in q["findings"]],["fully-opaque-decoded-frame"]*12)
            q,_=self.audit(p,f"allow-{stream}",stream=stream,decoder="vp9",runs="all",safe="0,0,64,64",extra=("--allow-opaque",))
            self.assertTrue(q["capture"]["allow_opaque"])
            self.assertTrue(any(w["code"]=="fully-opaque-decoded-frames" for w in q["warnings"]))

    def test_shift_missing_and_safe_leak_measured(self):
        for label,raw,expected in (
            ("late",rgba_sequence(delay=1),[(2,"empty-active"),(5,"nonempty-blank"),(7,"empty-active"),(10,"nonempty-blank")]),
            ("missing",rgba_sequence(missing=3),[(3,"empty-active")]),
            ("leak",rgba_sequence(leak=True),[(3,"outside-safe")])):
            q,_=self.audit(self.encode(label,raw=raw),label+"-report",expected=1)
            self.assertEqual([(x["frame"],x["code"]) for x in q["findings"]],expected)

    def test_late_pts_failure_no_certification(self):
        p=self.encode("latepts",late_pts=True)
        q,out=self.audit(p,"badpts",expected=2)
        self.assertIn("PTS",q["error"])
        self.assertFalse(out.exists())

    def test_exact_eof_missing_and_extra(self):
        for n in (11,13):
            p=self.encode(f"n{n}",n)
            q,out=self.audit(p,f"count-{n}",expected=2)
            self.assertIn("frame count",q["error"])
            self.assertFalse(out.exists())

    def test_2700_global_frame_coverage_without_raw_archive(self):
        frames=2700
        w=h=8
        raw=bytes([255,255,255,0])*(w*h)*frames
        p=self.encode("full-length",frames,raw=raw,w=w,h=h)
        q,out=self.audit(p,"long-report",frames=frames,runs="none",safe="0,0,8,8")
        self.assertEqual(q["observed_count"],2700)
        self.assertEqual([row["frame"] for row in q["observations"]],list(range(2700)))
        self.assertEqual(q["observations"][-1]["pts"],44983)
        self.assertLess((out/"receipt.json").stat().st_size,3*1024**2)

    def test_truncated_real_input_invalid_in_both_modes(self):
        p=self.encode("truncate")
        original=p.read_bytes()
        p.write_bytes(original[:len(original)//2])
        for stream in (False,True):
            q,out=self.audit(p,f"truncated-{stream}",expected=2,stream=stream)
            self.assertFalse(out.exists())
            self.assertEqual(q["coverage"],"not-certified")

    def test_stream_does_not_replace_output(self):
        p=self.encode("exists")
        dest=self.root/"exists-report";dest.mkdir();(dest/"sentinel").write_bytes(b"keep")
        self.audit(p,"exists-report",expected=2)
        self.assertEqual((dest/"sentinel").read_bytes(),b"keep")


if __name__=="__main__":unittest.main()
