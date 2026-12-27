"""Original synthetic geometry only. Runs the actual CLI against tiny manifests."""
import argparse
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


def export_protected_fixture(directory):
    """Create a new reusable demo directory without replacing existing paths."""
    base=Path(directory)
    base.mkdir()  # exclusive: existing file, directory or symlink is an error
    def new_file(name,data):
        with (base/name).open("xb") as f:
            f.write(data)
        return {"path":name,"sha256":hashlib.sha256(data).hexdigest()}
    def mask(box):
        x0,y0,x1,y1=box  # half-open bounds, 255 means protected
        data=bytearray(W*H)
        for y in range(y0,y1):
            data[y*W+x0:y*W+x1]=bytes([255])*(x1-x0)
        return bytes(data)
    # Same exact overlay in all three frames, including a nearly invisible
    # alpha=1 pixel. Enlarge the example safe rect to include it, so that
    # only the moving protected region, not the safe area, can fail.
    overlay=new_file("overlay.rgba",art(shadow=True))
    masks=[new_file(f"protect-{f}.mask",mask(box)) for f,box in enumerate(
        ((18,60,54,68),(20,70,24,73),(20,77,21,78)))]
    def observation(f):
        return {"frame":f,"state":"same-overlay","source_sha256":SRC_ID,
            "environment_sha256":ENV_ID,"overlay":overlay,"protect":masks[f]}
    manifest={"schema":1,"width":W,"height":H,"frame_count":3,
        "fps":{"num":60,"den":1},"source_sha256":SRC_ID,"environment_sha256":ENV_ID,
        "pixel_format":"rgba8-straight-byte","policy":{"coverage":"state-representative",
        "safe_rect":[8,8,56,78],"require_protect":True,"require_composite":False,
        "diagnostic_alpha":128,"composite_tolerance":0},
        "states":[{"id":"same-overlay","blank":False,"runs":[[0,3]]}],
        "observations":[observation(0)]}
    def manifest_file(name):
        new_file(name,(json.dumps(manifest,indent=2)+"\n").encode("utf-8"))
    manifest_file("representative.json")
    manifest["policy"]["coverage"]="observed-all"
    manifest["observations"]=[observation(f) for f in range(3)]
    manifest_file("observed-all.json")
    # A one-frame complete passing example, distinct from a sampled result.
    manifest["frame_count"]=1
    manifest["states"][0]["runs"]=[[0,1]]
    manifest["observations"]=[observation(0)]
    manifest_file("safe.json")
    new_file("README.txt",(
        "Original synthetic RGBA and raw binary-mask artifacts, not native capture.\n"
        "Use overlaywitness check <manifest.json> from an installed CLI.\n"
        "safe.json: observed-all 1/1, PASS.\n"
        "representative.json: 1/3, PASS only for the representative; frames 1 and 2 unobserved.\n"
        "observed-all.json: 3/3, FAIL because the moving protected regions overlap visible alpha.\n"
        "The same overlay bytes are reused deliberately; masks are one byte per pixel, 0 or 255.\n"
        "Exit 0 means the requested scope passes, not that a renderer is proven.\n"
    ).encode("utf-8"))
    print(json.dumps({"status":"generated","directory":str(base),
        "manifests":{"safe.json":"expected PASS","representative.json":"expected state-representative PASS",
                     "observed-all.json":"expected FAIL"}},sort_keys=True))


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


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir",type=Path,help="create a NEW directory of reusable protected-region demo artifacts")
    args=parser.parse_args()
    if args.output_dir is None:
        main()
    else:
        try:
            export_protected_fixture(args.output_dir)
        except OSError as e:
            parser.exit(2,f"Could not create fixture output: {e}\n")
