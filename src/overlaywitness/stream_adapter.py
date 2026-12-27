"""Streaming local overlay audit. No retained raw-frame archive or v1 manifest claim."""
from __future__ import annotations

import hashlib
import json
import subprocess
import threading

from .core import EvidenceError, need, ranges
from .video_adapter import (MAX_CAPTURE_LOG, prepare_capture, pts_rows, write_json,
                            digest_file, opaque_policy, decoder_identity)

MAX_STREAM_BYTES = 32 * 1024**3
MAX_STREAM_FRAMES = 4096
MAX_STREAM_INPUT = 2 * 1024**3
MAX_STREAM_TIME = 900

NONZERO = bytes(int(v > 0) for v in range(256))


def fast_measure(overlay, protect, w, h, safe, threshold):
    """Exact core.measure semantics via bounded byte operations, not heuristic QA."""
    alpha = overlay[3::4]
    nonzero = alpha.translate(NONZERO)
    strong_table = bytes(int(v >= threshold) for v in range(256))
    strong = alpha.translate(strong_table)
    visible = nonzero.count(1)
    x0,y0,x1,y1 = safe
    outside = strong_outside = max_outside = 0
    bounds = None
    for y in range(h):
        start = y*w
        row = nonzero[start:start+w]
        left = row.find(b"\x01")
        if left >= 0:
            right = row.rfind(b"\x01")+1
            if bounds is None:
                bounds = [left,y,right,y+1]
            else:
                bounds = [min(bounds[0],left),bounds[1],max(bounds[2],right),y+1]
        segments = ((0,w),) if not y0 <= y < y1 else ((0,x0),(x1,w))
        for a,b in segments:
            if b > a:
                s,e = start+a,start+b
                count = nonzero[s:e].count(1)
                outside += count
                strong_outside += strong[s:e].count(1)
                if count:
                    max_outside = max(max_outside,max(alpha[s:e]))
    if protect is None:
        kept = strong_kept = max_kept = None
    else:
        need(len(protect)==len(alpha) and protect.count(0)+protect.count(255)==len(protect),
             "protect mask must be binary 0/255 and match dimensions")
        masked = (int.from_bytes(alpha,"little") & int.from_bytes(protect,"little")).to_bytes(len(alpha),"little")
        kept = masked.translate(NONZERO).count(1)
        strong_kept = masked.translate(strong_table).count(1)
        max_kept = max(masked,default=0)
    return {"visible_pixels":visible,"bounds":bounds,"outside_safe_pixels":outside,
            "outside_safe_strong_pixels":strong_outside,"outside_safe_max_alpha":max_outside,
            "protected_pixels":kept,"protected_strong_pixels":strong_kept,"protected_max_alpha":max_kept}


def mask_rectangle(rect,w,h):
    if rect is None:
        return None
    a,b,c,d = rect
    data = bytearray(w*h)
    for y in range(b,d):
        data[y*w+a:y*w+c] = b"\xff"*(c-a)
    return bytes(data)


def stream_decode(args, output, frames, w, h, active, safe, protect):
    """Single original decode; one exact RGBA frame buffer, bounded stderr, global rows."""
    size=w*h*4
    log=bytearray()
    errors=[]
    rows=[]
    findings=[]
    opaque=[]
    try:
        p=subprocess.Popen(args,cwd=output,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    except OSError as e:
        raise EvidenceError("FFmpeg execution failed") from e

    def collect_log():
        try:
            with p.stderr:
                while True:
                    data=p.stderr.read(65536)
                    if not data:
                        return
                    if len(log)+len(data)>MAX_CAPTURE_LOG:
                        errors.append("decoder log exceeded bounded receipt size")
                        p.kill()
                        return
                    log.extend(data)
        except OSError:
            errors.append("decoder log read failed")
            p.kill()

    def on_timeout():
        if p.poll() is None:
            errors.append("stream decode timed out")
            p.kill()

    worker=threading.Thread(target=collect_log,daemon=True)
    timer=threading.Timer(MAX_STREAM_TIME,on_timeout)
    timer.daemon=True
    worker.start()
    timer.start()
    failure=None
    try:
        with p.stdout:
            frame=bytearray(size)
            view=memoryview(frame)
            for i in range(frames):
                filled=0
                while filled<size:
                    n=p.stdout.readinto(view[filled:])
                    if not n:
                        break
                    filled+=n
                if filled!=size:
                    need(not errors,errors[0] if errors else "")
                    raise EvidenceError("decoded frame count differs from expected or truncated frame")
                d=fast_measure(frame,protect,w,h,safe,128)
                state=f"frame-{i}"
                def finding(code):
                    findings.append({"frame":i,"state":state,"code":code})
                if d["outside_safe_pixels"]: finding("outside-safe")
                if d["protected_pixels"]: finding("protected-overlap")
                if i not in active and d["visible_pixels"]: finding("nonempty-blank")
                if i in active and not d["visible_pixels"]: finding("empty-active")
                if frame[3::4].count(255)==w*h: opaque.append(i)
                rows.append({"frame":i,"state":state,"expected_blank":i not in active,
                             "overlay_sha256":hashlib.sha256(frame).hexdigest(),"alpha":d})
            need(not p.stdout.read(1),"decoded frame count differs from expected (extra data)")
        p.wait(timeout=5)
        need(not errors,errors[0] if errors else "")
        need(p.returncode==0,"FFmpeg reported a decode failure")
    except EvidenceError as e:
        failure=e
    except (OSError,subprocess.SubprocessError) as e:
        failure=EvidenceError("FFmpeg stream failed or timed out")
        failure.__cause__=e
    finally:
        timer.cancel()
        if p.poll() is None:
            p.kill()
            p.wait()
        worker.join(5)
    need(not worker.is_alive(),"decoder log drain failed")
    need(not errors,errors[0] if errors else "")
    if failure is not None:
        raise failure
    return rows,findings,opaque,log.decode("utf-8",errors="replace")


def audit_overlay_stream(input_path, output_path, fps_text, frames, runs, safe_text,
                         protect_text=None, decoder=None, ffmpeg="ffmpeg", ffprobe="ffprobe",
                         allow_opaque=False):
    c=prepare_capture(input_path,output_path,fps_text,frames,runs,safe_text,protect_text,
                      decoder,ffmpeg,ffprobe,max_frames=MAX_STREAM_FRAMES,
                      max_input=MAX_STREAM_INPUT,max_bytes=MAX_STREAM_BYTES,stream_mode=True)
    source,output=c["source"],c["output"]
    w,h,fps=c["w"],c["h"],c["fps"]
    protect=mask_rectangle(c["protect"],w,h)
    output.mkdir(mode=0o700)
    created=[]
    try:
        args=[c["ffmpeg"],"-nostdin","-hide_banner","-v","info","-xerror","-threads","1",
              "-filter_threads","1","-protocol_whitelist","file,pipe","-copyts"]
        if decoder is not None:
            args+=["-c:v",decoder]
        args+=["-i",str(source),"-map","0:v:0","-an","-sn","-dn","-vf","showinfo",
               "-fps_mode","passthrough","-frames:v",str(frames+1),
               "-c:v","rawvideo","-pix_fmt","rgba","-threads","1","-f","rawvideo","pipe:1"]
        rows,findings,opaque,log=stream_decode(args,output,frames,w,h,c["active"],c["safe"],protect)
        time_base,pts=pts_rows(log,frames,w,h,fps)
        need(source.stat().st_size==c["before_size"] and digest_file(source)==c["source_hash"],
             "input changed during capture")
        for row,stamp in zip(rows,pts):
            row["pts"]=stamp
        identity={"ffmpeg":c["version"],"ffmpeg_version_sha256":c["ffmpeg_version_sha256"],
                  "ffmpeg_linked_libraries":c["ffmpeg_linked_libraries"],
                  **decoder_identity(log,c["stream"]["index"]),"decode_error_policy":"ffmpeg -xerror",
                  "decoder":decoder or "default",
                  "source_codec":c["stream"].get("codec_name"),
                  "time_base":f"{time_base.numerator}/{time_base.denominator}",
                  "fps":f"{fps.numerator}/{fps.denominator}","width":w,"height":h,
                  "pts_tolerance_ticks":1,"frame_count":frames,
                  "source_file_sha256":c["source_hash"],"fully_opaque_frames":opaque,
                  "expected_active_runs":runs,"allow_opaque":allow_opaque}
        result={"schema":2,"operation":"audit-overlay-stream","status":"FAIL" if findings else "PASS",
                "coverage":"observed-all","requested_coverage":"observed-all","native_render_proven":False,
                "source_file_sha256":c["source_hash"],"source_file_bytes":c["before_size"],
                "width":w,"height":h,"fps":{"num":fps.numerator,"den":fps.denominator},
                "frame_count":frames,"observed_count":frames,"observed_frames":[[0,frames]],"unobserved_frames":[],
                "decoded_bytes":frames*w*h*4,"raw_artifacts_retained":False,
                "scope":"single streamed decode; caller-declared alpha presence/absence and geometry; no raw archive, native or semantic proof",
                "policy":{"safe_rect":c["safe"],"protect_rect":c["protect"],"expected_active_runs":runs,
                          "allow_opaque":allow_opaque,"diagnostic_alpha":128},
                "capture":identity,"environment_sha256_claim":hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(",",":")).encode()).hexdigest(),
                "findings":findings,"warnings":[],"observations":rows}
        opaque_policy(result,opaque,allow_opaque)
        write_json(output/"receipt.json",result,created)
        return result
    except Exception:
        for path in reversed(created):
            path.unlink(missing_ok=True)
        output.rmdir()
        raise
