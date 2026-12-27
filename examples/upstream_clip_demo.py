"""Independent synthetic raster falsifier: upstream clipping is not observable in final alpha.
This does not reproduce MoviePy or Aegisub; uses actual Pillow font rasterization.
"""
import hashlib,json,sys,tempfile,subprocess,os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, __version__ as pillow_version

W,H=320,180
SAFE=[20,20,300,160]
def sha(b):return hashlib.sha256(b).hexdigest()
def raster():
    font=ImageFont.truetype("DejaVuSans.ttf",40)
    good=Image.new("RGBA",(W,H))
    ImageDraw.Draw(good).text((60,60),"gyp jq",font=font,fill=(255,255,255,255))
    bounds=good.getchannel("A").getbbox()
    # Deliberately discard real bottom pixels *within* the safe rectangle.
    cut=bounds[3]-9
    clipped=good.copy()
    clipped.paste((0,0,0,0),(0,cut,W,H))
    outside=Image.new("RGBA",(W,H))
    outside.paste(good,(0,75))
    return good,clipped,outside,bounds,cut

def main():
    source = Path(__file__).resolve().parents[1] / "src"
    good,clipped,outside,bounds,cut=raster()
    mask_good=good.getchannel("A").tobytes()
    mask_clipped=clipped.getchannel("A").tobytes()
    lost=sum(a>0 and b==0 for a,b in zip(mask_good,mask_clipped))
    assert lost>0 and clipped.getbbox()!=good.getbbox()
    assert all(SAFE[0]<=x<SAFE[2] and SAFE[1]<=y<SAFE[3] for y in range(H) for x in range(W) if mask_good[y*W+x])
    source_id=sha(b"original synthetic text and intentional clip")
    env_id=sha(f"Pillow {pillow_version}; 320x180".encode())
    with tempfile.TemporaryDirectory(prefix="overlaywitness-upstream-clip-") as tmp:
        p=Path(tmp); rows={}
        for name,img,expected in (("intact",good,0),("upstream_clipped",clipped,0),("outside_safe_control",outside,1)):
            raw=img.tobytes(); f=p/(name+".rgba"); f.write_bytes(raw)
            manifest={"schema":1,"width":W,"height":H,"fps":{"num":60,"den":1},"frame_count":1,"source_sha256":source_id,"environment_sha256":env_id,
                   "pixel_format":"rgba8-straight-byte","policy":{"coverage":"observed-all","safe_rect":SAFE,"require_protect":False,"require_composite":False,"diagnostic_alpha":128,"composite_tolerance":0},
                   "states":[{"id":"caption","blank":False,"runs":[[0,1]]}],"observations":[{"frame":0,"state":"caption","source_sha256":source_id,"environment_sha256":env_id,"overlay":{"path":f.name,"sha256":sha(raw)}}]}
            m=p/(name+".json"); m.write_text(json.dumps(manifest))
            r=subprocess.run([sys.executable,"-m","overlaywitness","check",str(m)],cwd=p,env={**os.environ,"PYTHONPATH":str(source),"PYTHONDONTWRITEBYTECODE":"1"},capture_output=True,text=True,timeout=5)
            assert r.returncode==expected,(name,r.returncode,r.stdout,r.stderr)
            receipt=json.loads(r.stdout)
            rows[name]={"exit":r.returncode,"status":receipt["status"],"bbox":img.getchannel("A").getbbox(),"nonzero_alpha":sum(v>0 for v in img.getchannel("A").tobytes()),"outside_safe_pixels":receipt["observations"][0]["alpha"]["outside_safe_pixels"],"native_render_proven":receipt["native_render_proven"],"sha256":sha(raw)}
        assert rows["upstream_clipped"]["outside_safe_pixels"]==rows["intact"]["outside_safe_pixels"]==0
        assert rows["outside_safe_control"]["outside_safe_pixels"]>0
        print(json.dumps({"scope":"Actual Pillow raster; deliberate upstream clip, not MoviePy/Aegisub reproduction or native release proof","pillow_version":pillow_version,"safe_rect":SAFE,"lost_nonzero_alpha_pixels":lost,"clip_y":cut,"rows":rows,"same_received_raster_cannot_distinguish_intent":True,"note":"An uncropped reference is external evidence. Same observed clipped bytes could be intentional artwork. No new generic heuristic can recover missing content."},indent=2))
if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python -O; assertions verify the example.")
    main()
