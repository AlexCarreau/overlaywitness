"""Original synthetic renderer proof for OverlayWitness v0.1.1.
Requires Python 3.11+, local Chromium, Python Playwright, Pillow, and the installed v0.1.1 wheel.
No network, external media, private project or native-capture authenticity claim.
"""
import argparse
import base64
import hashlib
import importlib.metadata
import io
import json
import pathlib
import platform
import subprocess
import sys
import time
from PIL import Image
from playwright.sync_api import sync_playwright

W,H=360,640
HTML="""<!doctype html><meta charset="utf-8">
<title>Synthetic caption QA</title><canvas id="caption" width="360" height="640"></canvas>
<canvas id="protect" width="360" height="640"></canvas>"""
DRAW="""({frame,long})=>{
 const a=document.getElementById('caption'),m=document.getElementById('protect');
 const ctx=a.getContext('2d',{alpha:true}),mc=m.getContext('2d',{alpha:true});
 ctx.clearRect(0,0,a.width,a.height);mc.clearRect(0,0,m.width,m.height);
 ctx.font='700 26px sans-serif';ctx.textAlign='center';ctx.textBaseline='alphabetic';
 ctx.lineWidth=3;ctx.strokeStyle='rgba(20,25,35,0.9)';ctx.fillStyle='#f6f2d8';
 const text=long?'THIS EXTRA LONG SUBTITLE EXTENDS ACROSS THE FRAME':'Reveal the next frame.';
 ctx.strokeText(text,180,535);ctx.fillText(text,180,535);
 // A moving protection region same world coordinates as the caption.
 // Integer rectangle -> strictly binary mask. The text is unchanged in 12-frame test.
 const y=393+frame*14;mc.fillStyle='#ffffff';mc.fillRect(100,y,160,40);
 return {overlay:a.toDataURL('image/png'),mask:m.toDataURL('image/png'),
         text,measure:ctx.measureText(text).width,region:[100,y,260,y+40]};
}"""
def digest(b):return hashlib.sha256(b).hexdigest()
def bytes_png(url):
    prefix="data:image/png;base64,"
    assert url.startswith(prefix)
    return base64.b64decode(url[len(prefix):],validate=True)
def write_artifact(base,name,raw,encoding=None):
    p=base/name
    with p.open('xb') as f:f.write(raw)
    a={"path":name,"sha256":digest(raw)}
    if encoding:a["encoding"]=encoding
    return a
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--chromium',type=pathlib.Path,required=True,help='path to an existing Chromium executable or headless shell')
    ap.add_argument('--output-dir',type=pathlib.Path,required=True,help='new directory for PNGs, masks, manifests and receipts; never overwrites')
    args=ap.parse_args()
    if not __debug__:
        ap.error("Run without Python -O; this demo uses assertions to verify expected cases.")
    if not args.chromium.is_file():
        ap.error("Chromium executable not found; the script never downloads a browser.")
    version_probe = subprocess.run(
        [sys.executable, "-I", "-c", "import importlib.metadata as m; print(m.version('overlaywitness'))"],
        capture_output=True, text=True, timeout=8,
    )
    wheel_version = version_probe.stdout.strip()
    if version_probe.returncode != 0 or wheel_version != "0.1.1":
        ap.error("Install the released OverlayWitness v0.1.1 wheel in this virtual environment.")
    base=args.output_dir.resolve()
    try:
        base.mkdir()
    except OSError as exc:
        ap.error(f"Could not create a new output directory: {exc}")
    started=time.monotonic();sid=digest((HTML+DRAW).encode())
    with args.chromium.open("rb") as binary:
        browser_sha=hashlib.file_digest(binary,"sha256").hexdigest()
    captures=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=str(args.chromium.resolve()),headless=True,timeout=10000,
                                   args=['--disable-background-networking','--disable-sync','--disable-component-update',
                                         '--renderer-process-limit=1'])
        try:
            version=browser.version
            context=browser.new_context(viewport={"width":W,"height":H},device_scale_factor=1)
            context.route('**/*',lambda route: route.abort())
            page=context.new_page()
            errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            page.set_content(HTML,wait_until='domcontentloaded',timeout=5000)
            for frame in range(13):
                d=page.evaluate(DRAW,{"frame":frame if frame<12 else 0,"long":frame==12})
                png=bytes_png(d['overlay']);maskpng=bytes_png(d['mask'])
                with Image.open(io.BytesIO(maskpng)) as im:
                    assert im.mode=='RGBA' and im.size==(W,H)
                    mask=im.getchannel('A').tobytes()
                assert set(mask)<={0,255} and sum(v==255 for v in mask)==160*40
                overlay=write_artifact(base,f'overlay-{frame:02}.png',png,'png-rgba8')
                protect=write_artifact(base,f'protect-{frame:02}.mask',mask)
                write_artifact(base,f'mask-render-{frame:02}.png',maskpng)
                captures.append({'frame':frame,'overlay':overlay,'protect':protect,
                                 'text':d['text'],'text_measured_px':d['measure'],'protected_rect':d['region']})
            assert not errors,errors
            context.close()
        finally:
            browser.close()
    env_id=digest((browser_sha+version+'viewport=360x640@1;canvas2d').encode())
    # One state is justified by the observed identical overlay bytes, not by the mask.
    assert len({c['overlay']['sha256'] for c in captures[:12]})==1
    def run(name,frames,total,coverage,expected):
        obs=[{'frame':n if total>1 else 0,'state':'caption','source_sha256':sid,'environment_sha256':env_id,
              'overlay':captures[n]['overlay'],'protect':captures[n]['protect']} for n in frames]
        m={'schema':1,'width':W,'height':H,'frame_count':total,'fps':{'num':60,'den':1},
           'source_sha256':sid,'environment_sha256':env_id,'pixel_format':'rgba8-straight-byte',
           'policy':{'coverage':coverage,'safe_rect':[24,40,336,590],'require_protect':True,
                     'require_composite':False,'diagnostic_alpha':128,'composite_tolerance':0},
           'states':[{'id':'caption','blank':False,'runs':[[0,total]]}],'observations':obs}
        path=base/(name+'.json');path.write_text(json.dumps(m,indent=2)+'\n')
        p=subprocess.run([sys.executable,'-I','-m','overlaywitness','check',str(path)],
                         text=True,capture_output=True,timeout=8,cwd=base)
        assert p.returncode==expected,(name,p.returncode,p.stdout,p.stderr)
        r=json.loads(p.stdout);assert not r['native_render_proven']
        (base/(name+'.receipt.json')).write_text(json.dumps(r,indent=2)+'\n')
        return {'manifest':name,'exit':p.returncode,'status':r['status'],'observed':r['observed_count'],
                'unobserved':r['unobserved_frames'],'outside_safe_pixels':[o['alpha']['outside_safe_pixels'] for o in r['observations']],
                'protected_overlap_pixels':[o['alpha']['protected_pixels'] for o in r['observations']],
                'findings':r['findings'],'native_render_proven':r['native_render_proven']}
    rows=[run('safe-first',[0],1,'observed-all',0),
          run('representative',[0],12,'state-representative',0),
          run('observed-all',list(range(12)),12,'observed-all',1),
          run('long-subtitle',[12],1,'observed-all',1)]
    assert rows[0]['outside_safe_pixels']==[0] and rows[0]['protected_overlap_pixels']==[0]
    assert rows[1]['unobserved']==[[1,12]]
    assert rows[2]['outside_safe_pixels']==[0]*12 and rows[2]['protected_overlap_pixels'][0]==0
    assert any(n>0 for n in rows[2]['protected_overlap_pixels'][1:])
    assert rows[3]['outside_safe_pixels'][0]>0
    receipt={'browser_version':version,'browser_executable_sha256':browser_sha,'source_sha256':sid,
             'environment_sha256':env_id,'duration_seconds':round(time.monotonic()-started,3),
             'actual_browser_draws':13,'dimensions':[W,H],'network':'local set_content; external page requests blocked',
             'python_version':platform.python_version(),'overlaywitness_version':wheel_version,
             'playwright_version':importlib.metadata.version('playwright'),'pillow_version':importlib.metadata.version('Pillow'),
             'scope':'synthetic browser canvas caption PNG and browser mask PNG, no actual video/native proof',
             'captures':captures,'rows':rows}
    (base/'browser-proof-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps({k:v for k,v in receipt.items() if k!='captures'},indent=2))
if __name__=='__main__':main()
