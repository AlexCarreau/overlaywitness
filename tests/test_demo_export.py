"""Actual opt-in reusable synthetic fixture generator and checker entry points."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
DEMO=ROOT/"examples/synthetic_demo.py"
ENV=dict(os.environ,PYTHONDONTWRITEBYTECODE="1",PYTHONPATH=str(ROOT/"src"))

def command(args,cwd):
    return subprocess.run([sys.executable,*map(str,args)],cwd=cwd,env=ENV,
                          capture_output=True,text=True,timeout=15)

class DemoExport(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def export(self,target):
        return command([DEMO,"--output-dir",target],self.root)
    def snapshot(self,target):
        return {p.relative_to(target).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                for p in target.rglob("*") if p.is_file()}
    def test_default_four_demo_outcomes_no_files(self):
        p=command([DEMO],self.root)
        self.assertEqual(p.returncode,0,p.stderr)
        rows=[json.loads(x) for x in p.stdout.splitlines()]
        self.assertEqual([(r["exit"],r["observed_count"]) for r in rows],[(0,3),(1,8),(1,8),(0,8)])
        self.assertFalse(any(r["native_render_proven"] for r in rows))
        self.assertEqual(list(self.root.iterdir()),[])
    def test_export_new_directory_and_actual_cli(self):
        target=self.root/"new fixture dir";p=self.export(target)
        self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(json.loads(p.stdout)["status"],"generated")
        expected={"overlay.rgba","protect-0.mask","protect-1.mask","protect-2.mask",
                  "safe.json","representative.json","observed-all.json","README.txt"}
        self.assertEqual(set(self.snapshot(target)),expected)
        for f in range(3):
            raw=(target/f"protect-{f}.mask").read_bytes()
            self.assertEqual(len(raw),64*96);self.assertTrue(set(raw)<={0,255})
        results=[]
        for name,status in (("safe.json",0),("representative.json",0),("observed-all.json",1)):
            m=json.loads((target/name).read_text())
            for row in m["observations"]:
                for key in ("overlay","protect"):
                    art=row[key];self.assertFalse(Path(art["path"]).is_absolute())
                    self.assertEqual(hashlib.sha256((target/art["path"]).read_bytes()).hexdigest(),art["sha256"])
            p=command(["-m","overlaywitness","check",target/name],self.root)
            self.assertEqual(p.returncode,status,p.stdout+p.stderr);results.append(json.loads(p.stdout))
        safe,rep,all_frames=results
        self.assertEqual(safe["coverage"],"observed-all");self.assertEqual(safe["observed_count"],1)
        self.assertEqual(rep["unobserved_frames"],[[1,3]]);self.assertEqual(rep["coverage"],"state-representative")
        self.assertEqual(all_frames["coverage"],"observed-all")
        self.assertEqual({(x["frame"],x["code"]) for x in all_frames["findings"]},{(1,"protected-overlap"),(2,"protected-overlap")})
        metrics=[r["alpha"] for r in all_frames["observations"]]
        self.assertEqual([m["outside_safe_pixels"] for m in metrics],[0,0,0])
        self.assertEqual([(m["protected_pixels"],m["protected_strong_pixels"],m["protected_max_alpha"]) for m in metrics],
                         [(0,0,0),(10,10,255),(1,0,1)])
        self.assertTrue(any(w["code"]=="artifact-path-reused" for w in all_frames["warnings"]))
    def test_refuse_existing_empty_and_nonempty_output(self):
        target=self.root/"existing";target.mkdir()
        self.assertEqual(self.export(target).returncode,2);self.assertEqual(list(target.iterdir()),[])
        (target/"keep").write_bytes(b"user owns this");old=self.snapshot(target)
        self.assertEqual(self.export(target).returncode,2);self.assertEqual(self.snapshot(target),old)
        new=self.root/"generated";self.assertEqual(self.export(new).returncode,0);prior=self.snapshot(new)
        self.assertEqual(self.export(new).returncode,2);self.assertEqual(self.snapshot(new),prior)
    def test_refuse_file_symlink_and_missing_parent(self):
        target=self.root/"file";target.write_bytes(b"keep")
        self.assertEqual(self.export(target).returncode,2);self.assertEqual(target.read_bytes(),b"keep")
        alias=self.root/"alias";alias.symlink_to(target)
        self.assertEqual(self.export(alias).returncode,2);self.assertTrue(alias.is_symlink());self.assertEqual(target.read_bytes(),b"keep")
        dangling=self.root/"dangling";dangling.symlink_to(self.root/"absent")
        self.assertEqual(self.export(dangling).returncode,2);self.assertTrue(dangling.is_symlink())
        self.assertEqual(self.export(self.root/"missing"/"target").returncode,2);self.assertFalse((self.root/"missing").exists())
