"""Optional selected-frame repair diagnostics; no change to verification policy."""
from .core import _preflight_manifest, compose, integer, measure, need, read_artifact


class _Intersection:
    """Fixed 256 counters and one half-open bbox, regardless of image size."""

    def __init__(self):
        self.hist = [0] * 256
        self.bounds = None

    def add(self, x, y, alpha):
        self.hist[alpha] += 1
        b = self.bounds
        if b is None:
            self.bounds = [x, y, x + 1, y + 1]
        else:
            b[0] = min(b[0], x)
            b[1] = min(b[1], y)
            b[2] = max(b[2], x + 1)
            b[3] = max(b[3], y + 1)

    def report(self):
        counts = [[a, n] for a, n in enumerate(self.hist) if a and n]
        return {
            "bounds": self.bounds,
            "alpha_counts": counts,
            "alpha_sum": sum(a * n for a, n in counts),
            "pixels": sum(n for _, n in counts),
        }


def _intersections(overlay, protect, width, safe):
    outside = _Intersection()
    protected = _Intersection() if protect is not None else None
    x0, y0, x1, y1 = safe
    for i, a in enumerate(overlay[3::4]):
        if not a:
            continue
        y, x = divmod(i, width)
        if not (x0 <= x < x1 and y0 <= y < y1):
            outside.add(x, y, a)
        if protected is not None and protect[i]:
            protected.add(x, y, a)
    return {
        "outside_safe": outside.report(),
        "protected_mask": protected.report() if protected is not None else None,
    }


def explain_frame(manifest_path, frame):
    """Verify hashes of only the selected observation and describe its overlap.

    Shared preflight checks every artifact declaration/path/size and requested
    coverage structure, but other observations' content is not hashed or
    decoded. Never claim a manifest PASS from this diagnostic.
    """
    c = _preflight_manifest(manifest_path)
    f = integer(frame, 0, c["n"] - 1)
    o = next((row for row in c["obs"] if row["frame"] == f), None)
    need(o is not None, "requested frame not observed")
    s = o["state"]
    w, h = c["w"], c["h"]
    verified = {}

    def get(role):
        data, info, raster_hash = read_artifact(
            c["root"], o[role], w * h * (1 if role == "protect" else 4),
            role, (w, h), c["artifact_sizes"][f, role])
        verified[role] = {
            "sha256": o[role]["sha256"],
            "decoded_sha256": raster_hash,
        }
        if info is not None:
            verified[role]["png_decoding"] = info
        return data

    overlay = get("overlay")
    protect = get("protect") if "protect" in o else None
    alpha = measure(overlay, protect, w, h, c["safe"], c["threshold"])
    intersections = _intersections(overlay, protect, w, c["safe"])
    findings = []
    if alpha["outside_safe_pixels"]:
        findings.append("outside-safe")
    if alpha["protected_pixels"]:
        findings.append("protected-overlap")
    if c["blank"][s] and alpha["visible_pixels"]:
        findings.append("nonempty-blank")
    if not c["blank"][s] and not alpha["visible_pixels"]:
        findings.append("empty-active")
    composite = None
    if "clean" in o:
        composite = compose(get("clean"), overlay, get("composite"), c["tolerance"])
        if composite["pixels_over_tolerance"]:
            findings.append("composite-mismatch")
    if "glyph" in o:
        # All selected role bytes are verified. Glyph overlap is covered by
        # check; this report localizes the actual full overlay, not glyph ink.
        get("glyph")
    return {
        "schema": 1,
        "status": "DIAGNOSTIC",
        "coverage": "not-certified",
        "scope": "selected observation artifact bytes only; other observations not hash-verified or decoded",
        "native_render_proven": False,
        "manifest_sha256": c["manifest_hash"],
        "source_sha256_claim": c["src"],
        "environment_sha256_claim": c["env"],
        "frame": f,
        "state": s,
        "declared_frame_count": c["n"],
        "policy": c["p"],
        "verified_selected_roles": verified,
        "alpha": alpha,
        "intersections": intersections,
        "composite": composite,
        "strict_selected_findings": findings,
    }
