"""Original synthetic geometry only. Runs the actual CLI against tiny manifests."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

SRC=Path(__file__).resolve().parents[1]/"src"
W,H=64,96
SRC_ID,ENV_ID="1"*64,"2"*64


def art(shadow=False, blank=False):
    b=bytearray(W*H*4)
    if not blank:
        # An invented opaque stepped pattern, not a font or private design.
        for y in range(70,76):
            for x in range(20,44):
                if (x+y)%7!=0:
                    i=(y*W+x)*4;b[i:i+4]=bytes((224,210,158,255))
        if shadow:
            i=(77*W+20)*4;b[i:i+4]=bytes((0,0,0,1))
    return bytes(b)


def file_record(directory,name,data):
    (directory/name).write_bytes(data)
    return {"path":name,"sha256":hashlib.sha256(data).hexdigest()}


def main():
    with tempfile.TemporaryDirectory() as d:
        base=Path(d);files={
            "clear":file_record(base,"clear.rgba",art()),
            "shadow":file_record(base,"shadow.rgba",art(shadow=True)),
            "blank":file_record(base,"blank.rgba",art(blank=True)),
        }
        manifest={"schema":1,"width":W,"height":H,"frame_count":8,
          "fps":{"num":60,"den":1},"source_sha256":SRC_ID,"environment_sha256":ENV_ID,
          "pixel_format":"rgba8-straight-byte",
          "policy":{"coverage":"state-representative","safe_rect":[8,8,56,77],
                    "require_protect":False,"require_composite":False,
                    "diagnostic_alpha":128,"composite_tolerance":0},
          "states":[{"id":"title","blank":False,"runs":[[0,2],[5,6]]},
                    {"id":"neighbor","blank":False,"runs":[[2,5]]},
                    {"id":"blank","blank":True,"runs":[[6,8]]}],"observations":[]}
        state=("title","title","neighbor","neighbor","neighbor","title","blank","blank")
        def run(label,frames,kinds,coverage,expected):
            manifest["policy"]["coverage"]=coverage
            manifest["observations"]=[{"frame":f,"state":state[f],"source_sha256":SRC_ID,
                "environment_sha256":ENV_ID,"overlay":files[kinds[f]]} for f in frames]
            path=base/"evidence.json";path.write_text(json.dumps(manifest))
            proc=subprocess.run([sys.executable,"-m","overlaywitness","check",str(path)],
                capture_output=True,text=True,timeout=15,env=dict(os.environ,PYTHONPATH=str(SRC),PYTHONDONTWRITEBYTECODE="1"))
            assert proc.returncode==expected,proc.stdout+proc.stderr
            r=json.loads(proc.stdout)
            result={"case":label,"exit":proc.returncode,"status":r["status"],"coverage":r["coverage"],
                    "observed_count":r["observed_count"],"unobserved_frames":r["unobserved_frames"],
                    "native_render_proven":r["native_render_proven"],"findings":r["findings"],
                    "warning_codes":sorted(x["code"] for x in r["warnings"])}
            print(json.dumps(result,sort_keys=True,separators=(",",":")))
        run("representatives only (not full proof)",[0,2,6],["clear"]*6+["blank"]*2,"state-representative",0)
        run("exact observations reveal shadow and missing paint",range(8),
            ["clear","blank","clear","shadow","clear","clear","blank","blank"],"observed-all",1)
        run("all title states repaired; neighbor still leaks",range(8),
            ["clear","clear","shadow","shadow","shadow","clear","blank","blank"],"observed-all",1)
        run("all measured pixels now safe",range(8),
            ["clear"]*6+["blank"]*2,"observed-all",0)


if __name__=="__main__":main()
