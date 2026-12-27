"""Render README illustrations from original synthetic inputs and real CLI receipts.
Requires the optional Pillow dependency; no external images, fonts or network.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont
from synthetic_demo import art, file_record, W, H, SRC, SRC_ID, ENV_ID

OUT = Path(__file__).resolve().parents[1] / "docs"
BG = "#101925"
CARD = "#192634"
TEXT = "#ecf3f9"
MUTED = "#a9bfd0"
GREEN = "#50d6a3"
RED = "#ff8f8f"
BLUE = "#77bdf8"
LINE = "#365166"

def font(size):
    return ImageFont.load_default(size=size)

def label(draw, xy, text, size=20, color=TEXT):
    draw.text(xy, text, font=font(size), fill=color)

def cli(directory, raw):
    artifact=file_record(directory,"case.rgba",raw)
    manifest={"schema":1,"width":W,"height":H,"frame_count":1,
        "fps":{"num":60,"den":1},"source_sha256":SRC_ID,"environment_sha256":ENV_ID,
        "pixel_format":"rgba8-straight-byte","policy":{"coverage":"observed-all",
        "safe_rect":[8,8,56,77],"require_protect":False,"require_composite":False,
        "diagnostic_alpha":128,"composite_tolerance":0},
        "states":[{"id":"synthetic","blank":False,"runs":[[0,1]]}],
        "observations":[{"frame":0,"state":"synthetic","source_sha256":SRC_ID,
        "environment_sha256":ENV_ID,"overlay":artifact}]}
    path=directory/"evidence.json";path.write_text(json.dumps(manifest))
    run=subprocess.run([sys.executable,"-m","overlaywitness","check",str(path)],
        capture_output=True,text=True,timeout=15,env=dict(os.environ,PYTHONPATH=str(SRC),PYTHONDONTWRITEBYTECODE="1"))
    assert run.returncode in (0,1),run.stdout+run.stderr
    return run.returncode,json.loads(run.stdout)

def picture(raw):
    base=Image.new("RGBA",(W,H),"#5b6978");d=ImageDraw.Draw(base)
    for y in range(0,H,8):
        for x in range(0,W,8):
            if (x//8+y//8)%2==0:d.rectangle((x,y,x+7,y+7),fill="#738294")
    base=Image.alpha_composite(base,Image.frombytes("RGBA",(W,H),raw))
    return base.convert("RGB").resize((W*3,H*3),Image.Resampling.NEAREST)

def overview():
    canvas=Image.new("RGB",(760,548),BG);d=ImageDraw.Draw(canvas)
    label(d,(24,16),"One pixel can fail an overlay",33)
    label(d,(25,57),"Original synthetic RGBA fixture | actual CLI measurement",20,MUTED)
    with tempfile.TemporaryDirectory() as directory:
        directory=Path(directory)
        for x,raw,heading in ((20,art(),"A / safe"),(390,art(shadow=True),"B / faint overflow")):
            rc,r=cli(directory,raw);a=r["observations"][0]["alpha"]
            assert (rc,a["outside_safe_pixels"],a["outside_safe_max_alpha"])==((0,0,0) if x==20 else (1,1,1))
            color=GREEN if not rc else RED
            d.rounded_rectangle((x,92,x+350,515),radius=16,fill=CARD,outline=LINE,width=2)
            label(d,(x+16,104),heading,25)
            px=x+79;py=149;canvas.paste(picture(raw),(px,py))
            d.rectangle((px+24,py+24,px+56*3-1,py+77*3-1),outline=BLUE,width=2)
            if rc:
                # Alpha=1 pixel is nearly invisible; red ring is an annotation.
                mx,my=px+20*3+1,py+77*3+1
                d.ellipse((mx-10,my-10,mx+10,my+10),outline=RED,width=3)
                d.line((mx+10,my,mx+42,my+18),fill=RED,width=3)
                label(d,(mx+40,my+12),"alpha=1",19,RED)
            label(d,(x+15,447),f"{r['status']}  |  exit {rc}",24,color)
            label(d,(x+15,481),f"Outside: {a['outside_safe_pixels']} px",20,TEXT)
    label(d,(24,521),"Blue = safe rectangle   |   Red circle = diagnostic annotation",17,MUTED)
    canvas.save(OUT/"overlay-alpha-demo.png",optimize=True)

def coverage():
    run=subprocess.run([sys.executable,str(Path(__file__).with_name("synthetic_demo.py"))],
        capture_output=True,text=True,timeout=15,env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1"),check=True)
    rows=[json.loads(s) for s in run.stdout.splitlines()]
    representative,exhaustive=rows[:2]
    assert representative["observed_count"]==3 and representative["status"]=="PASS"
    assert exhaustive["observed_count"]==8 and exhaustive["status"]=="FAIL"
    canvas=Image.new("RGB",(760,337),BG);d=ImageDraw.Draw(canvas)
    label(d,(24,17),"A representative is not every frame",30)
    label(d,(24,58),"Actual 8-frame synthetic demo receipts",20,MUTED)
    for y,r,heading in ((91,representative,"Representative"),(190,exhaustive,"All observed")):
        d.rounded_rectangle((20,y,740,y+87),radius=13,fill=CARD,outline=LINE)
        label(d,(34,y+10),heading,22)
        label(d,(34,y+43),f"{r['observed_count']}/8  |  {r['status']}",24,GREEN if r["status"]=="PASS" else RED)
        missing={i for lo,hi in r["unobserved_frames"] for i in range(lo,hi)}
        failed={f["frame"] for f in r["findings"]}
        for i in range(8):
            x=286+i*54;fill=BG if i in missing else RED if i in failed else GREEN
            fg=MUTED if i in missing else BG
            d.rounded_rectangle((x,y+17,x+44,y+62),radius=7,fill=fill,outline=LINE if i in missing else fill,width=2)
            label(d,(x+16,y+28),str(i),22,fg)
    label(d,(24,287),"Green = measured | dark = unobserved | red = finding",19,MUTED)
    label(d,(24,310),"Native capture authenticity is not proven.",17,MUTED)
    canvas.save(OUT/"frame-coverage-demo.png",optimize=True)

def launch_card():
    """Visualize actual protected-region fixture receipts; no native render claim."""
    from synthetic_demo import export_protected_fixture
    from contextlib import redirect_stdout
    import io
    with tempfile.TemporaryDirectory(prefix="ow-launch-card-") as tmp:
        p=Path(tmp)/"fixture"
        with redirect_stdout(io.StringIO()):
            export_protected_fixture(p)
        reports={}
        for name,expected in [("representative",0),("observed-all",1)]:
            result=subprocess.run([sys.executable,"-m","overlaywitness","check",str(p/(name+".json"))],
                capture_output=True,text=True,timeout=15,
                env=dict(os.environ,PYTHONPATH=str(SRC),PYTHONDONTWRITEBYTECODE="1"))
            assert result.returncode==expected,result.stdout+result.stderr
            reports[name]=json.loads(result.stdout)
        rep,full=reports["representative"],reports["observed-all"]
        assert rep["observed_count"]==1 and rep["unobserved_frames"]==[[1,3]]
        assert full["observed_count"]==3 and [o["alpha"]["protected_pixels"] for o in full["observations"]]==[0,10,1]
        assert full["observations"][2]["alpha"]["protected_max_alpha"]==1
        c=Image.new("RGB",(1200,675),"#101820");d=ImageDraw.Draw(c)
        fonts=Path(os.environ.get("OVERLAYWITNESS_DEJAVU_FONTS","/usr/share/fonts/truetype/dejavu"))
        F=fonts/"DejaVuSans.ttf";B=fonts/"DejaVuSans-Bold.ttf";M=fonts/"DejaVuSansMono.ttf"
        color="#f4f8fb";muted="#b3c8d1";green="#74e2b1";red="#ff9b9c";blue="#9ad5ff";line="#344550";card="#172630"
        def t(x,y,s,z=24,fill=color,b=False,m=False):
            d.text((x,y),s,fill=fill,font=ImageFont.truetype(str(M if m else B if b else F),z))
        t(40,24,"OVERLAYWITNESS",23,blue,True);t(845,26,"MIT  /  PYTHON CLI",21,muted,True)
        t(38,69,"A clean frame can hide the next failure.",43,color,True)
        t(41,126,"Same overlay bytes. Moving protected regions. Actual CLI evidence.",25,muted)
        overlay=Image.frombytes("RGBA",(64,96),(p/"overlay.rgba").read_bytes())
        for i,o in enumerate(full["observations"]):
            x=40+380*i
            d.rounded_rectangle((x,181,x+360,503),radius=15,fill=card,outline=line,width=2)
            t(x+15,193,"FRAME "+str(i),19,muted,True)
            a=o["alpha"];good=a["protected_pixels"]==0
            t(x+230,193,"PASS" if good else "FAIL",24,green if good else red,True)
            vis=Image.new("RGBA",(64,96),"#50626d");v=ImageDraw.Draw(vis)
            for j in range(0,96,8):
                for k in range(0,64,8):
                    if (j//8+k//8)%2==0:v.rectangle((k,j,k+7,j+7),fill="#657680")
            vis=Image.alpha_composite(vis,overlay)
            # Mask highlights are annotations of actual mask support.
            mask=Image.frombytes("L",(64,96),(p/f"protect-{i}.mask").read_bytes())
            tint=Image.new("RGBA",(64,96),(70,190,240,124));tint.putalpha(mask.point(lambda n:124 if n else 0))
            vis=Image.alpha_composite(vis,tint)
            px,py=x+116,230
            c.paste(vis.convert("RGB").resize((128,192),Image.Resampling.NEAREST),(px,py))
            bx0,by0,bx1,by1=mask.getbbox()
            d.rectangle((px+2*bx0,py+2*by0,px+2*bx1-1,py+2*by1-1),outline=blue,width=2)
            if i==2:
                cx,cy=px+41,py+155
                d.ellipse((cx-12,cy-12,cx+12,cy+12),outline=red,width=3)
                d.line((cx+12,cy,cx+49,cy-17),fill=red,width=2)
                t(cx+42,cy-37,"alpha=1",16,red,True)
            n=a["protected_pixels"]
            t(x+15,432,f"{n} protected pixel"+("s" if n!=1 else ""),23,green if good else red,True)
            t(x+15,467,f"Outside safe area: {a['outside_safe_pixels']} px",19,muted)
        t(40,515,"1/3 sampled  →  PASS",30,green,True)
        t(432,515,"3/3 observed  →  FAIL",30,red,True)
        t(40,559,"python examples/synthetic_demo.py --output-dir own-fixture",23,blue,m=True)
        t(40,603,"Synthetic data • blue = protected-region annotation • not native render proof",20,muted)
        t(40,635,"github.com/AlexCarreau/overlaywitness",22,color,True)
        c.save(OUT/"launch-evidence.png",optimize=True)


if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    overview()
    coverage()
    launch_card()
