"""Optional bounded decode-to-manifest adapter for transparent local video evidence.

Caller declares intended active frames and geometry; decoded content does not define intent.
No automatic codec selection, arbitrary final-video reconstruction, or native authentication.
"""
from __future__ import annotations

import hashlib
import json
from fractions import Fraction
from pathlib import Path
import re
import shutil
import subprocess
import threading

from .core import EvidenceError, MAX_PIXELS, need, verify

MAX_CAPTURE_BYTES = 128 * 1024**2
MAX_INPUT_BYTES = 256 * 1024**2
MAX_CAPTURE_FRAMES = 2048
MAX_CAPTURE_LOG = 8 * 1024**2


def rational(value, name):
    need(isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,6}/[1-9][0-9]{0,6}", value),
         f"{name} must be a positive num/den rational")
    f = Fraction(value)
    need(f.numerator <= 1_000_000 and f.denominator <= 1_000_000, f"{name} out of range")
    return f


def rectangle(value, width, height, name):
    need(isinstance(value, str) and re.fullmatch(r"[0-9]{1,7}(,[0-9]{1,7}){3}", value),
         f"{name} must be x0,y0,x1,y1 integers")
    a,b,c,d = [int(x) for x in value.split(",")]
    need(0 <= a < c <= width and 0 <= b < d <= height, f"{name} outside dimensions or empty")
    return [a,b,c,d]


def active_indices(value, n):
    if value == "all":
        return set(range(n))
    if value == "none":
        return set()
    need(isinstance(value, str) and len(value) <= 32768 and
         re.fullmatch(r"[0-9]{1,7}:[0-9]{1,7}(,[0-9]{1,7}:[0-9]{1,7})*", value),
         "active runs must be disjoint start:end pairs or all/none")
    result = set()
    prev = 0
    for run in value.split(","):
        a,b = [int(x) for x in run.split(":")]
        need(prev <= a < b <= n, "active runs must be sorted, disjoint and in range")
        result.update(range(a,b))
        prev = b
    return result


def digest_file(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def exe(value, name):
    found = shutil.which(value)
    need(found is not None, f"{name} executable not found")
    return str(Path(found).resolve())


def run(command, timeout, cwd=None):
    # Read each pipe in bounded chunks. A decoder that emits excessive logs
    # cannot allocate an unbounded Python buffer or silently pass.
    streams = {"stdout": bytearray(), "stderr": bytearray()}
    failures = []
    try:
        p = subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as e:
        raise EvidenceError("FFmpeg/ffprobe execution failed") from e

    def reader(name, pipe):
        try:
            with pipe:
                while True:
                    block = pipe.read(65536)
                    if not block:
                        return
                    buf = streams[name]
                    if len(buf) + len(block) > MAX_CAPTURE_LOG:
                        failures.append("decoder/probe log exceeded bounded receipt size")
                        p.kill()
                        return
                    buf.extend(block)
        except OSError:
            failures.append("decoder/probe log read failed")
            p.kill()

    readers = [threading.Thread(target=reader, args=(name, pipe), daemon=True)
               for name,pipe in (("stdout",p.stdout),("stderr",p.stderr))]
    for t in readers:
        t.start()
    try:
        p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        failures.append("FFmpeg/ffprobe execution timed out")
    finally:
        for t in readers:
            t.join(5)
    need(all(not t.is_alive() for t in readers),"decoder/probe log drain failed")
    need(not failures, failures[0] if failures else "")
    need(p.returncode == 0, "FFmpeg/ffprobe reported a failure")
    return (streams["stdout"].decode("utf-8", errors="replace"),
            streams["stderr"].decode("utf-8", errors="replace"))

def pts_rows(log, n, w, h, fps):
    # showinfo logs PTS on the same decode path that emits the actual raw frames.
    configs = re.findall(r"config in time_base:\s*(\d+/\d+),\s*frame_rate:", log)
    need(len(configs) == 1, "missing or ambiguous decoder time base")
    time_base = rational(configs[0], "decoder time base")
    tick_interval = Fraction(1,1) / fps / time_base
    need(tick_interval > 2, "decoder time base too coarse for unambiguous frame identity")
    rows = [(int(i), int(p), int(x), int(y)) for i,p,x,y in re.findall(
        r"\bn:\s*(\d+)\s+pts:\s*(-?\d+)\s+pts_time:.*?\bs:(\d+)x(\d+)", log)]
    need(len(rows) == n, "decoded frame count differs from expected")
    previous = None
    for i, (index, pts, width, height) in enumerate(rows):
        need(index == i, "missing, duplicate, or reset decoded frame index")
        need((width,height) == (w,h), "decoded dimensions changed")
        need((i != 0 or pts == 0), "nonzero initial PTS unsupported")
        need(previous is None or previous < pts, "duplicate or nonmonotonic decoded PTS")
        # Container timestamps may be quantized (e.g. WebM has 1ms ticks).
        # Allow at most one decoder tick; never one entire frame.
        need(abs(Fraction(pts,1) - i*tick_interval) <= 1,
             "frame PTS deviates from declared CFR by more than one decoder tick")
        previous = pts
    return time_base, [row[1] for row in rows]


def decoder_identity(log, stream_index):
    entries=re.findall(r"^[ \t]*Stream #([0-9]+):([0-9]+) -> #([0-9]+):([0-9]+) \((.+)\)[ \t]*$",log,re.MULTILINE)
    need(len(entries)==1,"missing or ambiguous decoder stream mapping")
    source_id,idx,output_id,output_idx,mapping=entries[0]
    need((source_id,int(idx),output_id,output_idx)==("0",stream_index,"0","0"),
         "unexpected decoder stream mapping")
    libvpx=next(iter(re.findall(r"^\[libvpx(?:-vp9)? @ [^\]]+\][ \t]+(v[0-9][^\r\n ]*)",log,re.MULTILINE)),None)
    return {"stream_mapping":f"Stream #0:{idx} -> #0:0 ({mapping})",
            "libvpx_version_reported":libvpx}


def write_json(path, obj, created):
    with path.open("x", encoding="utf-8") as fp:
        created.append(path)
        json.dump(obj, fp, sort_keys=True, separators=(",",":"), ensure_ascii=True)
        fp.write("\n")


def prepare_capture(input_path, output_path, fps_text, frames, runs, safe_text,
                    protect_text, decoder, ffmpeg, ffprobe, *, max_frames=MAX_CAPTURE_FRAMES,
                    max_input=MAX_INPUT_BYTES,max_bytes=MAX_CAPTURE_BYTES,stream_mode=False):
    fps = rational(fps_text, "fps")
    need(type(frames) is int and 0 < frames <= max_frames, "frame count exceeds capture limit")
    active = active_indices(runs, frames)
    source = Path(input_path)
    need(source.is_file() and not source.is_symlink(), "input must be a regular non-symlink local file")
    source = source.resolve()
    before_size = source.stat().st_size
    need(0 < before_size <= max_input, "input file exceeds capture limit or is empty")
    output = Path(output_path).absolute()
    need(output.parent.is_dir() and not output.exists() and not output.is_symlink(),
         "output must be a new directory with an existing parent")
    ffmpeg, ffprobe = exe(ffmpeg,"FFmpeg"), exe(ffprobe,"ffprobe")
    need(decoder is None or re.fullmatch(r"[A-Za-z0-9_-]{1,64}",decoder) is not None,
         "invalid decoder name")
    probe_text,_ = run([ffprobe,"-v","error","-protocol_whitelist","file,pipe",
                        "-select_streams","v","-show_entries",
                        "stream=index,width,height,time_base,start_pts,codec_name:format=format_name",
                        "-of","json",str(source)],10)
    try:
        probe = json.loads(probe_text)
        streams = probe["streams"]
        format_name = probe["format"]["format_name"]
    except (KeyError,ValueError,TypeError) as e:
        raise EvidenceError("invalid video probe") from e
    need(isinstance(streams,list) and len(streams)==1, "exactly one video stream is required")
    need(isinstance(format_name,str) and set(format_name.split(",")) <=
         {"mov","mp4","m4a","3gp","3g2","mj2","matroska","webm","avi","nut"},
         "unsupported video container for local capture")
    stream = streams[0]
    w,h = stream.get("width"),stream.get("height")
    need(type(w) is int and type(h) is int and w>0 and h>0 and w*h<=MAX_PIXELS,
         "invalid or excessive video dimensions")
    safe = rectangle(safe_text,w,h,"safe rectangle")
    protect = rectangle(protect_text,w,h,"protected rectangle") if protect_text is not None else None
    per_frame = w*h*4
    capture_max = per_frame*(frames+1)
    need(capture_max <= max_bytes, "decoded capture byte budget exceeded; audit a smaller original segment")
    disk_needed = 16*1024**2 if stream_mode else 2*capture_max + w*h + 8*1024**2
    need(shutil.disk_usage(output.parent).free >= disk_needed,"insufficient free space for bounded evidence")
    source_hash = digest_file(source)
    version_info,_ = run([ffmpeg,"-version"],5)
    version = version_info.splitlines()[0] if version_info else ""
    library_versions=[line.strip() for line in version_info.splitlines() if re.match(r"^lib(?:av|sw|postproc)",line)]
    version_hash=hashlib.sha256(version_info.encode()).hexdigest()
    need(bool(version), "FFmpeg version unavailable")
    return {"fps":fps,"active":active,"source":source,"before_size":before_size,
            "output":output,"ffmpeg":ffmpeg,"stream":stream,"w":w,"h":h,"safe":safe,
            "protect":protect,"source_hash":source_hash,"version":version,
            "ffmpeg_version_sha256":version_hash,"ffmpeg_linked_libraries":library_versions,
            "per_frame":per_frame,"capture_max":capture_max}


def opaque_policy(receipt, opaque_frames, allow_opaque):
    if not opaque_frames:
        return
    receipt["warnings"].append({"code":"fully-opaque-decoded-frames","frames":opaque_frames,
        "message":"fully opaque decoded frames; explicit allow-opaque bypasses transparency gate only"})
    if not allow_opaque:
        receipt["findings"].extend({"frame":i,"state":f"frame-{i}","code":"fully-opaque-decoded-frame"}
                                   for i in opaque_frames)
        receipt["status"]="FAIL"


def audit_overlay(input_path, output_path, fps_text, frames, runs, safe_text,
                  protect_text=None, decoder=None, ffmpeg="ffmpeg", ffprobe="ffprobe",allow_opaque=False):
    c=prepare_capture(input_path,output_path,fps_text,frames,runs,safe_text,
                      protect_text,decoder,ffmpeg,ffprobe)
    fps,active,source,before_size,output,ffmpeg,stream,w,h,safe,protect,source_hash,version,per_frame,capture_max=(
        c[key] for key in ("fps","active","source","before_size","output","ffmpeg","stream","w","h",
                          "safe","protect","source_hash","version","per_frame","capture_max"))
    output.mkdir(mode=0o700)  # exclusive; never replace an existing directory
    created = []
    raw_path = output / "decoded.raw"
    try:
        with raw_path.open("xb"):
            created.append(raw_path)
        args = [ffmpeg,"-nostdin","-hide_banner","-v","info","-xerror","-threads","1",
                "-filter_threads","1","-protocol_whitelist","file,pipe","-copyts"]
        if decoder is not None:
            args += ["-c:v",decoder]
        args += ["-i",str(source),"-map","0:v:0","-an","-sn","-dn",
                 "-vf","showinfo","-fps_mode","passthrough","-frames:v",str(frames+1),
                 "-c:v","rawvideo","-pix_fmt","rgba","-threads","1",
                 "-f","rawvideo","-fs",str(capture_max),"-y",str(raw_path)]
        _,log = run(args,90,cwd=output)
        time_base,pts = pts_rows(log,frames,w,h,fps)
        need(raw_path.stat().st_size == frames*per_frame, "decoded raw byte count differs from expected")
        need(source.stat().st_size == before_size and digest_file(source)==source_hash,
             "input changed during capture")
        identity = {"ffmpeg":version,"ffmpeg_version_sha256":c["ffmpeg_version_sha256"],
                    "ffmpeg_linked_libraries":c["ffmpeg_linked_libraries"],
                    **decoder_identity(log,stream["index"]),"decode_error_policy":"ffmpeg -xerror",
                    "decoder":decoder or "default",
                    "source_codec":stream.get("codec_name"),"time_base":f"{time_base.numerator}/{time_base.denominator}",
                    "fps":f"{fps.numerator}/{fps.denominator}","width":w,"height":h,
                    "pts":pts,"frame_count":frames}
        env_hash = hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(",",":")).encode()).hexdigest()
        mask_record = None
        if protect:
            a,b,c,d = protect
            data = bytearray(w*h)
            for y in range(b,d):
                data[y*w+a:y*w+c] = b"\xff"*(c-a)
            name = output / "protect.mask"
            with name.open("xb") as f:
                created.append(name)
                f.write(data)
            mask_record = {"path":name.name,"sha256":hashlib.sha256(data).hexdigest()}
        observations=[]
        opaque_frames=[]
        with raw_path.open("rb") as f:
            for i in range(frames):
                data=f.read(per_frame)
                need(len(data)==per_frame,"truncated decoded frame")
                name=output / f"frame-{i:05d}.rgba"
                with name.open("xb") as g:
                    created.append(name)
                    g.write(data)
                if data[3::4].count(255)==w*h:
                    opaque_frames.append(i)
                o={"frame":i,"state":f"frame-{i}","source_sha256":source_hash,
                   "environment_sha256":env_hash,"overlay":{"path":name.name,"sha256":hashlib.sha256(data).hexdigest()}}
                if mask_record:
                    o["protect"]=mask_record
                observations.append(o)
        raw_path.unlink()
        states=[{"id":f"frame-{i}","blank":i not in active,"runs":[[i,i+1]]} for i in range(frames)]
        manifest={
            "schema":1,"width":w,"height":h,"frame_count":frames,
            "fps":{"num":fps.numerator,"den":fps.denominator},
            "source_sha256":source_hash,"environment_sha256":env_hash,"pixel_format":"rgba8-straight-byte",
            "policy":{"coverage":"observed-all","safe_rect":safe,"require_protect":bool(protect),
                      "require_composite":False,"diagnostic_alpha":128,"composite_tolerance":0},
            "states":states,"observations":observations,
        }
        manifest_path=output/"manifest.json"
        write_json(manifest_path,manifest,created)
        receipt=verify(manifest_path)
        receipt["operation"]="audit-overlay"
        receipt["capture"]={**identity,"source_file_sha256":source_hash,
                            "pts_tolerance_ticks":1,"expected_active_runs":runs,
                            "fully_opaque_frames":opaque_frames,"allow_opaque":allow_opaque,
                            "capture_scope":"decoded local video frames; caller-supplied intended alpha activity; no native or semantic proof",
                            "manifest":"manifest.json"}
        opaque_policy(receipt,opaque_frames,allow_opaque)
        path=output/"receipt.json"
        write_json(path,receipt,created)
        return receipt
    except Exception:
        # Remove only files created in our exclusive new directory. No existing
        # file is overwritten and no other path is traversed or recursively deleted.
        for path in reversed(created):
            path.unlink(missing_ok=True)
        output.rmdir()
        raise
