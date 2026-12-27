"""Original synthetic FFmpeg/libass subtitle alpha example for OverlayWitness v0.1.1.
Requires a local FFmpeg build with libass, Python 3.11+, Pillow and the installed wheel.
No external media, downloads, private content, or native-capture authentication claim.
"""
import argparse
import hashlib
import importlib.metadata
import json
import pathlib
import platform
import re
import subprocess
import sys
import time

from PIL import Image

W, H, FPS, N = 360, 640, 60, 12
ASS=r"""[Script Info]
ScriptType: v4.00+
PlayResX: 360
PlayResY: 640
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Demo,DejaVu Sans,26,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:01.00,Demo,,0,0,0,,{\q2\an5\pos(180,520)}"""
MASK_FILTER="geq=lum='if(between(X,100,259)*between(Y,393+14*N,432+14*N),255,0)',showinfo"
SAFE = [24, 40, 336, 590]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write_new(path, data):
    with path.open('xb') as f:
        f.write(data)


def write_json(path, obj):
    write_new(path, (json.dumps(obj, indent=2) + '\n').encode())


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--ffmpeg',type=pathlib.Path,required=True,help='path to an existing FFmpeg executable')
    ap.add_argument('--output-dir',type=pathlib.Path,required=True,help='new evidence directory')
    args=ap.parse_args()
    if not __debug__:
        ap.error("Run without Python -O; this demo verifies with assertions.")
    exe=args.ffmpeg.resolve()
    if not exe.is_file():
        ap.error("FFmpeg executable not found; the script never installs anything.")
    version=subprocess.run([sys.executable,'-I','-c',"import importlib.metadata as m; print(m.version('overlaywitness'))"],
        timeout=8,capture_output=True,text=True)
    if version.returncode or version.stdout.strip() != '0.1.1':
        ap.error("Install OverlayWitness v0.1.1 in this virtual environment.")
    # Check the actual filter option, not the build's configure flags.
    # The real render calls below remain the deciding capability test.
    try:
        exe_version = subprocess.run(
            [str(exe), '-version'], capture_output=True, text=True,
            timeout=5, check=True,
        ).stdout.splitlines()[0]
        helptext = subprocess.run(
            [str(exe), '-hide_banner', '-h', 'filter=ass'],
            capture_output=True, text=True, timeout=5, check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError, IndexError) as e:
        ap.error(f"Could not start FFmpeg: {e}")
    if not re.search(r'^\s+alpha\s+<boolean>', helptext, re.MULTILINE):
        ap.error("FFmpeg needs the libass 'ass' filter with alpha support.")
    base = args.output_dir.resolve()
    try:
        base.mkdir()
    except OSError as e:
        ap.error(f"Could not create new output directory: {e}")
    start = time.monotonic()
    caption=(ASS+"Reveal the next frame.\n").encode('utf-8')
    long=(ASS+"THIS EXTRA LONG SUBTITLE EXTENDS ACROSS THE FRAME\n").encode('utf-8')
    write_new(base/'caption.ass', caption)
    write_new(base/'long.ass', long)
    commands=[]
    def ff(label,argv,count):
        cmd=[str(exe),'-hide_banner','-nostdin','-v','info','-filter_threads','1']+argv
        p=subprocess.run(cmd,cwd=base,capture_output=True,text=True,timeout=15)
        write_new(base/f'{label}.ffmpeg.log',p.stderr.encode())
        assert p.returncode==0,(label,p.stderr[-3000:])
        # showinfo records filter output index, integer PTS and time.
        rows=[{'frame':int(a),'pts':int(b),'pts_time_seconds':float(c)}
              for a,b,c in re.findall(r'\bn:\s*(\d+)\s+pts:\s*(-?\d+)\s+pts_time:\s*([\d.eE+-]+)',p.stderr)]
        assert [r['frame'] for r in rows]==list(range(count)),(label,rows)
        assert [r['pts'] for r in rows]==list(range(count))
        assert all(abs(r['pts_time_seconds']-r['frame']/60)<1e-5 for r in rows)
        commands.append({'label':label,'arguments':cmd[1:],'pts':rows})
    for label,count in [('caption',N),('long',1)]:
        ff(label,['-f','lavfi','-i',f'color=c=black@0.0:s={W}x{H}:r={FPS},format=rgba',
            '-vf',f'ass={label}.ass:alpha=1,showinfo','-frames:v',str(count),
            '-c:v','png','-pix_fmt','rgba','-threads','1','-fps_mode','passthrough',
            '-frame_pts','1',f'{label}-%02d.png'],count)
    ff('mask',['-f','lavfi','-i',f'nullsrc=s={W}x{H}:r={FPS},format=gray',
        '-vf',MASK_FILTER,'-frames:v',str(N),'-c:v','rawvideo','-pix_fmt','gray','-threads','1',
        '-f','rawvideo','protect-sequence.raw'],N)
    assert {p.name for p in base.glob('caption-*.png')}=={f'caption-{f:02}.png' for f in range(N)}
    assert {p.name for p in base.glob('long-*.png')}=={'long-00.png'}
    mask_sequence=(base/'protect-sequence.raw').read_bytes()
    assert len(mask_sequence)==W*H*N
    source_id=sha(caption+long+MASK_FILTER.encode())
    environment_id=sha((exe_version+';360x640@60;libass alpha=1').encode())
    captures=[]
    def artifact(name):
        original=(base/name).read_bytes()
        with Image.open(base/name) as im:
            assert im.mode=='RGBA' and im.size==(W,H)
            alpha=im.getchannel('A')
            assert alpha.getextrema()==(0,255)
            a = alpha.tobytes()
            rgb = im.tobytes()
            nonwhite = 0
            partial = 0
            for j,v in enumerate(a):
                if v:
                    if v < 255:
                        partial += 1
                    if rgb[4*j:4*j+3] != b'\xff\xff\xff':
                        nonwhite += 1
            assert partial>0,'Expected real antialiased alpha edges'
            # The source is monochrome white. Some libass/FFmpeg builds blend RGB over
            # transparent black; straight-alpha color cannot be assumed from PNG alone.
            # If needed, explicitly canonicalize *only color* to white with the original alpha.
            # This is an alpha-support mask NOT valid for a color-compositing proof.
            if nonwhite:
                target='alpha-'+name
                im2 = Image.new('RGBA', (W, H), (255, 255, 255, 0))
                im2.putalpha(alpha)
                with (base/target).open('xb') as fp:
                    im2.save(fp, format='PNG')
                with Image.open(base/target) as check:
                    assert check.getchannel('A').tobytes() == a
            else:
                target=name
            data=(base/target).read_bytes()
        item={'path':target,'sha256':sha(data),'encoding':'png-rgba8'}
        captures.append({'original':name,'original_png_sha256':sha(original),'alpha_sha256':sha(a),
            'partial_alpha_pixels':partial,'visible_nonwhite_rgb_pixels':nonwhite,
            'target':target,'target_sha256':item['sha256'],'color_policy':'canonical white alpha-only' if nonwhite else 'original white PNG'})
        return item
    obs = []
    mask_hashes = []
    for f in range(N):
        mask=mask_sequence[f*W*H:(f+1)*W*H]
        assert set(mask)=={0,255} and mask.count(255)==160*40
        im=Image.frombytes('L',(W,H),mask)
        assert im.getbbox()==(100,393+14*f,260,433+14*f)
        name = f'protect-{f:02}.mask'
        write_new(base/name, mask)
        mask_hashes.append(sha(mask))
        obs.append({'frame':f,'state':'caption','source_sha256':source_id,'environment_sha256':environment_id,
                    'overlay':artifact(f'caption-{f:02}.png'),'protect':{'path':name,'sha256':sha(mask)}})
    assert len(set(mask_hashes))==N
    assert len({o['overlay']['sha256'] for o in obs})==1,'Stable caption expected'
    long_obs={'frame':0,'state':'long','source_sha256':source_id,'environment_sha256':environment_id,
        'overlay':artifact('long-00.png'),'protect':obs[0]['protect']}
    def check(name,observations,total,coverage,state,expected):
        manifest={'schema':1,'width':W,'height':H,'fps':{'num':FPS,'den':1},'frame_count':total,
            'source_sha256':source_id,'environment_sha256':environment_id,'pixel_format':'rgba8-straight-byte',
            'policy':{'coverage':coverage,'safe_rect':SAFE,'require_protect':True,'require_composite':False,
                'diagnostic_alpha':128,'composite_tolerance':0},
            'states':[{'id':state,'blank':False,'runs':[[0,total]]}],'observations':observations}
        path = base/(name+'.json')
        write_json(path, manifest)
        p=subprocess.run([sys.executable,'-I','-m','overlaywitness','check',str(path)],
            cwd=base,capture_output=True,text=True,timeout=10)
        assert p.returncode==expected,(name,p.returncode,p.stdout,p.stderr)
        rep = json.loads(p.stdout)
        assert not rep['native_render_proven']
        write_json(base/(name+'.receipt.json'),rep)
        return {'manifest':name,'exit':p.returncode,'status':rep['status'],'observed':rep['observed_count'],
            'unobserved':rep['unobserved_frames'],'outside_safe_pixels':[x['alpha']['outside_safe_pixels'] for x in rep['observations']],
            'protected_overlap_pixels':[x['alpha']['protected_pixels'] for x in rep['observations']],
            'findings':rep['findings'],'native_render_proven':rep['native_render_proven']}
    rows=[check('safe-first',[obs[0]],1,'observed-all','caption',0),
          check('representative',[obs[0]],N,'state-representative','caption',0),
          check('observed-all',obs,N,'observed-all','caption',1),
          check('long-subtitle',[long_obs],1,'observed-all','long',1)]
    assert rows[0]['outside_safe_pixels']==[0] and rows[0]['protected_overlap_pixels']==[0]
    assert rows[1]['unobserved']==[[1,N]]
    assert rows[2]['outside_safe_pixels']==[0]*N and any(rows[2]['protected_overlap_pixels'][1:])
    assert rows[3]['outside_safe_pixels'][0]>0
    receipt={'scope':'Actual libass rendered synthetic subtitle alpha; no native-capture or color-compositing proof.',
        'ffmpeg':exe_version,'python':platform.python_version(),'pillow':importlib.metadata.version('Pillow'),
        'overlaywitness':'0.1.1','source_sha256':source_id,'environment_sha256':environment_id,
        'actual_libass_png_draws':N+1,'actual_ffmpeg_binary_mask_frames':N,'frame_size':[W,H],
        'fps':FPS,'commands':commands,'captures':captures,'rows':rows,
        'elapsed_seconds':round(time.monotonic()-start,3)}
    write_json(base/'ffmpeg-demo-receipt.json',receipt)
    print(json.dumps({k:v for k,v in receipt.items() if k not in ('commands','captures')},indent=2))


if __name__ == '__main__':
    main()
