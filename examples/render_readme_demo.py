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

if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    overview()
    coverage()
