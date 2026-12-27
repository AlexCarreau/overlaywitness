"""Render an original explanatory board from actual local VP9 decode receipts.

Requires existing Pillow, FFmpeg/ffprobe and current source. No external media.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from PIL import Image, ImageDraw, ImageFont

SOURCE = Path(__file__).resolve().parents[1] / "src"
FRAME = 3
W = H = 64


def cli(root, decoder):
    args=[sys.executable,"-m","overlaywitness","audit-overlay",str(root/"overlay.webm"),
          "--stream","--fps","60/1","--frames","12","--active-runs","2:5,7:10",
          "--safe","4,4,60,60","--decoder",decoder,"--output",str(root/decoder)]
    p=subprocess.run(args,capture_output=True,text=True,timeout=20,
                     env={**os.environ,"PYTHONPATH":str(SOURCE),"PYTHONDONTWRITEBYTECODE":"1"})
    q=json.loads(p.stdout)
    return p.returncode,q


def decode(root, decoder, ffmpeg):
    p=subprocess.run([ffmpeg,"-nostdin","-hide_banner","-v","error","-xerror","-threads","1",
                      "-filter_threads","1","-c:v",decoder,"-i",str(root/"overlay.webm"),
                      "-vf",f"select=eq(n\\,{FRAME})","-fps_mode","passthrough","-frames:v","1",
                      "-c:v","rawvideo","-pix_fmt","rgba","-threads","1","-f","rawvideo","pipe:1"],
                     capture_output=True,timeout=10,check=True)
    assert len(p.stdout)==W*H*4
    return p.stdout


def font(size,bold=False):
    return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",size)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--benchmark-receipt",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    a=ap.parse_args()
    if a.output.exists() or a.output.is_symlink():
        ap.error("output must not exist")
    ffmpeg=shutil.which("ffmpeg")
    if not ffmpeg or not shutil.which("ffprobe"):
        ap.error("existing FFmpeg and ffprobe required")
    benchmark=json.loads(a.benchmark_receipt.read_text())
    assert benchmark["frames"]==2700 and benchmark["frame_size"]==[1080,1920]
    assert benchmark["fps"]==60 and benchmark["status"]=="PASS"
    with tempfile.TemporaryDirectory(prefix="overlaywitness-hero-") as t:
        root=Path(t)
        graph="color=c=white@0.0:s=64x64:r=60,format=rgba,drawbox=x=12:y=20:w=20:h=20:t=fill:color=white@1:replace=1:enable='between(n,2,4)+between(n,7,9)'"
        subprocess.run([ffmpeg,"-nostdin","-hide_banner","-v","error","-threads","1",
                        "-filter_threads","1","-f","lavfi","-i",graph,"-frames:v","12",
                        "-c:v","libvpx-vp9","-threads","1","-lossless","1","-pix_fmt","yuva420p",
                        "-auto-alt-ref","0",str(root/"overlay.webm")],capture_output=True,check=True,timeout=15)
        examples=[]
        for decoder,expect in (("libvpx-vp9",0),("vp9",1)):
            rc,q=cli(root,decoder)
            assert rc==expect,(rc,q)
            raw=decode(root,decoder,ffmpeg)
            row=q["observations"][FRAME]
            assert hashlib.sha256(raw).hexdigest()==row["overlay_sha256"]
            examples.append((Image.frombytes("RGBA",(W,H),raw),q,row))

    board=Image.new("RGB",(1200,840),"#111a23"); d=ImageDraw.Draw(board)
    ink="#eaf1f5"; muted="#a4b5c3"; green="#43d6bb"; red="#ff796e"
    d.text((52,38),"OverlayWitness",font=font(58,True),fill=ink)
    d.text((55,108),"Frame-exact post-render alpha QA",font=font(26),fill=muted)
    d.text((55,151),"Same VP9 WebM · same frame index 3 · different decoder",font=font(20),fill=muted)
    for i,(frame,q,row) in enumerate(examples):
        x=52+i*558; y=199; color=green if q["status"]=="PASS" else red
        d.rounded_rectangle((x,y,x+536,y+416),radius=18,fill="#1d2935",outline="#344454",width=2)
        d.text((x+24,y+18),"Explicit libvpx decoder" if i==0 else "Native VP9 decoder",font=font(24,True),fill=ink)
        d.text((x+24,y+57),q["status"],font=font(30,True),fill=color)
        checker=Image.new("RGBA",(W,H),"#3b4b5a")
        c=ImageDraw.Draw(checker)
        for yy in range(0,H,8):
            for xx in range(0,W,8):
                if (xx//8+yy//8)%2 == 0: c.rectangle((xx,yy,xx+7,yy+7),fill="#546678")
        rendered=Image.alpha_composite(checker,frame).convert("RGB").resize((256,256),Image.Resampling.NEAREST)
        xx=x+24; yy=y+105
        board.paste(rendered,(xx,yy))
        d.rectangle((xx+16,yy+16,xx+239,yy+239),outline=color,width=3)
        alpha=row["alpha"]
        d.text((x+300,yy+15),str(alpha["visible_pixels"]),font=font(39,True),fill=color)
        d.text((x+300,yy+62),"visible pixels",font=font(17),fill=muted)
        d.text((x+300,yy+105),str(alpha["outside_safe_pixels"]),font=font(39,True),fill=color)
        d.text((x+300,yy+153),"outside safe",font=font(17),fill=muted)
        d.text((x+24,y+380),"Actual decoded RGBA over checkerboard · outline is the safe area",font=font(15),fill=muted)
    d.rounded_rectangle((52,637,1146,779),radius=16,fill="#193338",outline="#32615b",width=2)
    d.text((75,651),"45s synthetic 1080×1920 / 60fps stream proof",font=font(22,True),fill=ink)
    items=[(f"{benchmark['frames']:,}/{benchmark['frames']:,}","frames observed"),
           (f"{benchmark['decoded_bytes']/1024**3:.2f} GiB","decoded through pipe"),
           (f"{benchmark['receipt_bytes']/1000:.0f} KB","JSON receipt only")]
    for i,(value,label) in enumerate(items):
        x=75+353*i
        d.text((x,694),value,font=font(33,True),fill=green)
        d.text((x,739),label,font=font(17),fill=muted)
    d.text((55,798),"Earlier synthetic prototype benchmark; final decoder-error hardening retested at 120 native frames.",font=font(15),fill=muted)
    with a.output.open("xb") as f:board.save(f,format="PNG")


if __name__=="__main__":
    main()
