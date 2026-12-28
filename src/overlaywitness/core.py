"""Bounded artifact verification; source identity and rendering remain caller claims."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import stat

MAX_MANIFEST = 8 * 1024 * 1024
MAX_PIXELS = 4_194_304
MAX_FRAMES = 100_000
MAX_TOTAL_BYTES = 2 * 1024**3
HEX = re.compile(r"[0-9a-f]{64}\Z")


class EvidenceError(ValueError):
    pass


def need(ok, message):
    if not ok:
        raise EvidenceError(message)


def obj(x, required, optional=()):
    need(isinstance(x, dict), "expected object")
    need(set(required) <= set(x) <= set(required) | set(optional), "invalid object fields")
    return x


def integer(x, low, high):
    need(type(x) is int and low <= x <= high, "invalid integer")
    return x


def digest(x):
    need(isinstance(x, str) and HEX.fullmatch(x) is not None, "invalid sha256")
    return x


def boolean(x):
    need(type(x) is bool, "invalid boolean")
    return x


def key(x):
    need(isinstance(x, str) and 0 < len(x) <= 128, "invalid state key")
    return x


def unique_pairs(items):
    result = {}
    for k, v in items:
        need(k not in result, "duplicate JSON key")
        result[k] = v
    return result


def read_manifest(path):
    need(path.is_file() and not path.is_symlink(), "manifest must be regular file")
    need(path.stat().st_size <= MAX_MANIFEST, "manifest too large")
    with path.open("rb") as f:
        raw = f.read(MAX_MANIFEST + 1)
    need(len(raw) <= MAX_MANIFEST, "manifest too large")
    try:
        return (json.loads(raw, object_pairs_hook=unique_pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(EvidenceError("invalid JSON constant"))),
                hashlib.sha256(raw).hexdigest())
    except (UnicodeError, json.JSONDecodeError, RecursionError) as e:
        raise EvidenceError("invalid JSON") from e


def artifact_spec(root, record, expected, role):
    obj(record, ("path", "sha256"), ("encoding",))
    encoding = record.get("encoding", "raw")
    need("encoding" not in record or encoding == "png-rgba8", "unsupported artifact encoding")
    need(role != "protect" or encoding == "raw", "protect mask must be raw bytes")
    h = digest(record["sha256"])
    path = record["path"]
    need(isinstance(path, str) and 0 < len(path) <= 512 and "\\" not in path and "\x00" not in path,
         "invalid artifact path")
    bits = path.split("/")
    need(all(b not in ("", ".", "..") for b in bits) and not Path(path).is_absolute(), "unsafe artifact path")
    p = root
    for b in bits:
        p /= b
        need(not p.is_symlink(), "symbolic artifact paths forbidden")
    need(p.resolve().is_relative_to(root), "artifact escaped root")
    need(p.is_file() and stat.S_ISREG(p.stat().st_mode), "artifact not regular file")
    size = p.stat().st_size
    if encoding == "png-rgba8":
        from .png_adapter import MAX_PNG_BYTES
        need(0 < size <= MAX_PNG_BYTES, "PNG file too large or empty")
    else:
        need(size == expected, "artifact byte length mismatch")
    return p, size, encoding, h


def read_artifact(root, record, expected, role, dimensions, declared_size):
    p, size, encoding, h = artifact_spec(root, record, expected, role)
    need(size == declared_size, "artifact size changed after preflight")
    with p.open("rb") as f:
        data = f.read(size + 1)
    need(len(data) == size, "artifact byte length mismatch")
    need(hashlib.sha256(data).hexdigest() == h, "artifact sha256 mismatch")
    if encoding == "raw":
        return data, None, h
    from .png_adapter import decode_rgba_png
    raw, info = decode_rgba_png(data, expected_size=dimensions)
    need(len(raw) == expected, "decoded RGBA byte length mismatch")
    return raw, info, info["decoded_rgba_sha256"]


def ranges(indices):
    """Sorted integer indices -> disjoint half-open runs."""
    out = []
    for i in sorted(indices):
        if out and out[-1][1] == i:
            out[-1][1] += 1
        else:
            out.append([i, i + 1])
    return out


def partition(rows, n):
    need(isinstance(rows, list) and 0 < len(rows) <= n, "invalid state list")
    state_at = [None] * n
    blank = {}
    for row in rows:
        obj(row, ("id", "blank", "runs"))
        s = key(row["id"])
        need(s not in blank, "duplicate state id")
        blank[s] = boolean(row["blank"])
        need(isinstance(row["runs"], list) and 0 < len(row["runs"]) <= n, "invalid state runs")
        for run in row["runs"]:
            need(isinstance(run, list) and len(run) == 2, "invalid frame run")
            a = integer(run[0], 0, n - 1)
            b = integer(run[1], a + 1, n)
            for i in range(a, b):
                need(state_at[i] is None, "overlapping frame runs")
                state_at[i] = s
    need(all(s is not None for s in state_at), "frame partition has gaps")
    return state_at, blank


def measure(overlay, protect, w, h, safe, threshold):
    x0, y0, x1, y1 = safe
    visible = outside = strong_outside = keep = strong_keep = max_outside = max_keep = 0
    bounds = None
    if protect is not None:
        need(all(v in (0, 255) for v in protect), "protect mask must be binary 0/255")
    for i, a in enumerate(overlay[3::4]):
        if not a:
            continue
        visible += 1
        y, x = divmod(i, w)
        if bounds is None:
            bounds = [x, y, x+1, y+1]
        else:
            bounds[0] = min(bounds[0], x); bounds[1] = min(bounds[1], y)
            bounds[2] = max(bounds[2], x+1); bounds[3] = max(bounds[3], y+1)
        if not (x0 <= x < x1 and y0 <= y < y1):
            outside += 1; strong_outside += int(a >= threshold); max_outside = max(max_outside, a)
        if protect is not None and protect[i]:
            keep += 1; strong_keep += int(a >= threshold); max_keep = max(max_keep, a)
    return {"visible_pixels": visible, "bounds": bounds,
            "outside_safe_pixels": outside, "outside_safe_strong_pixels": strong_outside,
            "outside_safe_max_alpha": max_outside,
            "protected_pixels": keep if protect is not None else None,
            "protected_strong_pixels": strong_keep if protect is not None else None,
            "protected_max_alpha": max_keep if protect is not None else None}


def compose(clean, overlay, composite, tolerance):
    """Opaque underlay + straight RGBA source-over in byte-space, round nearest."""
    max_error = over = 0
    for i in range(0, len(clean), 4):
        a = overlay[i+3]
        need(clean[i+3] == 255 and composite[i+3] == 255, "clean/composite must be opaque")
        d = max(abs((overlay[i+j]*a+clean[i+j]*(255-a)+127)//255-composite[i+j]) for j in range(3))
        max_error = max(max_error, d)
        over += int(d > tolerance)
    return {"max_rgb_error": max_error, "pixels_over_tolerance": over, "tolerance": tolerance}


def _preflight_manifest(manifest_path):
    """Validate structure, coverage declaration and artifact specs; hash no artifacts yet."""
    path = Path(manifest_path)
    m, manifest_hash = read_manifest(path)
    root = path.resolve().parent
    obj(m, ("schema", "width", "height", "frame_count", "fps", "source_sha256", "environment_sha256",
            "pixel_format", "policy", "states", "observations"))
    need(type(m["schema"]) is int and m["schema"] == 1, "unsupported schema")
    need(m["pixel_format"] == "rgba8-straight-byte", "unsupported pixel format")
    w, h = integer(m["width"], 1, MAX_PIXELS), integer(m["height"], 1, MAX_PIXELS)
    need(w*h <= MAX_PIXELS, "pixel limit exceeded")
    n = integer(m["frame_count"], 1, MAX_FRAMES)
    fps = obj(m["fps"], ("num", "den"))
    integer(fps["num"], 1, 1_000_000); integer(fps["den"], 1, 1_000_000)
    src, env = digest(m["source_sha256"]), digest(m["environment_sha256"])
    p = obj(m["policy"], ("coverage", "safe_rect", "require_protect", "require_composite",
                         "diagnostic_alpha", "composite_tolerance"))
    need(p["coverage"] in ("observed-all", "state-representative"), "invalid coverage policy")
    safe = p["safe_rect"]
    need(isinstance(safe, list) and len(safe)==4, "invalid safe rectangle")
    a,b=integer(safe[0],0,w-1), integer(safe[1],0,h-1)
    integer(safe[2],a+1,w); integer(safe[3],b+1,h)
    req_keep, req_comp = boolean(p["require_protect"]), boolean(p["require_composite"])
    threshold = integer(p["diagnostic_alpha"],1,255)
    tolerance = integer(p["composite_tolerance"],0,2)
    state_at, blank = partition(m["states"], n)
    obs = m["observations"]
    need(isinstance(obs,list) and len(obs) <= n, "invalid observation list")

    # Validate structure, identity and complete requested coverage before expensive reads.
    seen = set(); covered_states = set(); declared_bytes = 0
    declared_encoded_bytes = 0
    artifact_sizes = {}; any_png = False; path_claims = {}
    for o in obs:
        obj(o, ("frame","state","source_sha256","environment_sha256","overlay"),
            ("protect","glyph","clean","composite"))
        f = integer(o["frame"],0,n-1)
        need(f not in seen, "duplicate observed frame")
        seen.add(f); s=key(o["state"])
        need(s == state_at[f], "observation state mismatch")
        covered_states.add(s)
        need(digest(o["source_sha256"]) == src and digest(o["environment_sha256"]) == env,
             "stale source/environment identity")
        need(not req_keep or "protect" in o, "required protect mask missing")
        need(("clean" in o) == ("composite" in o), "clean/composite pair incomplete")
        need(not req_comp or "clean" in o, "required composite pair missing")
        # Count every decoded role (including BOTH clean and composite) even
        # when compressed or path-reused. The separate encoded budget bounds I/O.
        for role in ("overlay","protect","glyph","clean","composite"):
            if role not in o:
                continue
            expected = w*h*(1 if role == "protect" else 4)
            declared_bytes += expected
            need(declared_bytes <= MAX_TOTAL_BYTES, "total artifact read budget exceeded")
            artifact = o[role]
            path2, size2, encoding, h2 = artifact_spec(root, artifact, expected, role)
            any_png |= encoding == "png-rgba8"
            claim = (encoding, h2)
            key2 = artifact["path"]
            need(key2 not in path_claims or path_claims[key2] == claim, "conflicting artifact path claims")
            path_claims[key2] = claim
            artifact_sizes[f,role] = size2
            declared_encoded_bytes += size2
            need(declared_encoded_bytes <= MAX_TOTAL_BYTES, "total encoded artifact read budget exceeded")
    coverage = "observed-all" if len(seen)==n else ("state-representative" if covered_states==set(blank) else "partial")
    if p["coverage"] == "observed-all":
        need(coverage == "observed-all", "incomplete observed-all coverage")
    else:
        need(coverage != "partial", "missing state observation")
    return {"m":m,"manifest_hash":manifest_hash,"root":root,"w":w,"h":h,"n":n,
            "fps":fps,"src":src,"env":env,"p":p,"safe":safe,"threshold":threshold,
            "tolerance":tolerance,"blank":blank,"obs":obs,"seen":seen,"coverage":coverage,
            "declared_bytes":declared_bytes,"declared_encoded_bytes":declared_encoded_bytes,
            "artifact_sizes":artifact_sizes,"any_png":any_png}


def verify(manifest_path):
    c = _preflight_manifest(manifest_path)
    root,w,h,n = c["root"],c["w"],c["h"],c["n"]
    fps,src,env,p = c["fps"],c["src"],c["env"],c["p"]
    safe,threshold,tolerance = c["safe"],c["threshold"],c["tolerance"]
    blank,obs,seen,coverage = c["blank"],c["obs"],c["seen"],c["coverage"]
    declared_bytes,declared_encoded_bytes = c["declared_bytes"],c["declared_encoded_bytes"]
    artifact_sizes,any_png,manifest_hash = c["artifact_sizes"],c["any_png"],c["manifest_hash"]
    state_raster = {}
    findings = []
    warnings = []
    artifact_paths = {}
    rows = []
    for o in sorted(obs,key=lambda x:x["frame"]):
        f,s=o["frame"],o["state"]
        png_info = {}
        def get(role):
            data, info, decoded_hash = read_artifact(root,o[role],w*h*(1 if role == "protect" else 4),
                                                   role,(w,h),artifact_sizes[f,role])
            if info is not None:
                png_info[role] = info
            return data, decoded_hash
        ov,raster_hash=get("overlay")
        mask=get("protect")[0] if "protect" in o else None
        d=measure(ov,mask,w,h,safe,threshold)
        row={"frame":f,"state":s,"overlay_sha256":o["overlay"]["sha256"],"alpha":d,"glyph":None,"composite":None}
        for role in ("overlay","protect","glyph","clean","composite"):
            if role in o:
                # Only verified records are published; later invalid reads abort all certification.
                obj(o[role], ("path","sha256"), ("encoding",))
                need(isinstance(o[role]["path"],str), "invalid artifact path")
                artifact_paths.setdefault((role,o[role]["path"]), []).append(f)
        def finding(code):
            findings.append({"frame":f,"state":s,"code":code})
        if d["outside_safe_pixels"]: finding("outside-safe")
        if d["protected_pixels"]: finding("protected-overlap")
        if blank[s] and d["visible_pixels"]: finding("nonempty-blank")
        if not blank[s] and not d["visible_pixels"]: finding("empty-active")
        # Exact raw bytes (even hidden RGB): contradiction invalidates same-state reuse;
        # this is conservative, not proof unobserved frames match.
        if s in state_raster and state_raster[s] != raster_hash: finding("observed-state-contradiction")
        else: state_raster[s]=raster_hash
        if "glyph" in o:
            glyph,_=get("glyph")
            row["glyph"]=measure(glyph,mask,w,h,safe,threshold)
            row["glyph_sha256"]=o["glyph"]["sha256"]
            row["glyph_support_outside_overlay_pixels"]=sum(1 for g,u in zip(glyph[3::4],ov[3::4]) if g and not u)
            if row["glyph"]["outside_safe_pixels"] or row["glyph"]["protected_pixels"]:
                warnings.append({"code":"glyph-diagnostic-overlap","frame":f,"state":s,
                                 "outside_safe_pixels":row["glyph"]["outside_safe_pixels"],
                                 "protected_pixels":row["glyph"]["protected_pixels"]})
            if row["glyph_support_outside_overlay_pixels"]:
                warnings.append({"code":"glyph-support-outside-overlay","frame":f,"state":s,
                                 "pixels":row["glyph_support_outside_overlay_pixels"]})
        if "protect" in o:
            row["protect_sha256"]=o["protect"]["sha256"]
        if "clean" in o:
            c,_=get("clean")
            v,_=get("composite")
            row["composite"]=compose(c,ov,v,tolerance)
            row["clean_sha256"]=o["clean"]["sha256"];row["composite_sha256"]=o["composite"]["sha256"]
            if row["composite"]["pixels_over_tolerance"]: finding("composite-mismatch")
            del c,v
        if "glyph" in o:
            del glyph
        if png_info:
            row["png_decoding"] = png_info
        rows.append(row)
        del ov,mask
    for (role,path), frames in sorted(artifact_paths.items()):
        if len(frames)>1:
            warnings.append({"code":"artifact-path-reused","role":role,"path":path,
                             "frame_count":len(frames),"frame_runs":ranges(frames),
                             "message":"same supplied artifact path; not independent capture evidence"})
    result = {"schema":1,"status":"FAIL" if findings else "PASS","coverage":coverage,
            "requested_coverage":p["coverage"],"native_render_proven":False,
            "manifest_sha256":manifest_hash,"policy":p,"declared_artifact_bytes":declared_bytes,
            "scope":"caller-supplied artifact bytes only; unobserved frames are not measured",
            "source_sha256_claim":src,"environment_sha256_claim":env,
            "frame_count":n,"fps":fps,"observed_frames":ranges(seen),
            "unobserved_frames":ranges(set(range(n))-seen),"observed_count":len(seen),
            "state_count":len(blank),"findings":findings,"warnings":warnings,"observations":rows}
    if any_png:
        result["declared_encoded_artifact_bytes"] = declared_encoded_bytes
    return result
