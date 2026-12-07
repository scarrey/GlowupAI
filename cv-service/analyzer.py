"""
Skin photo analyzer — multi-model.

Modes:
  * Heuristic (default): a classical OpenCV baseline (face detection, lighting
    normalization, skin-region segmentation, blob/colour analysis). Works with
    no trained model so the feature is always available.
  * CNN: drop one or more trained models into the `model/` folder and the
    analyzer loads them ALL and merges their outputs. Each model is a
    `<name>.keras` (or `.h5`) paired with labels:
        - `<name>.labels.json`                (per-model labels), or
        - `labels.json`                       (for the default skin_model)
    A skin-type model (dry/normal/oily/…) sets the detected skin type; a
    concern/condition model (acne, pigmentation, …) overrides those score
    dimensions; an ordered-severity model maps to an acne score.

Output: 0-100 scores for acne, redness, dark_spots, texture, hydration, plus
face-detection flag, confidence, detected skin type and a detections list.
"""

import os
import glob
import json
import numpy as np
import cv2

_MODEL_DIR = os.environ.get("CV_MODEL_DIR", os.path.join(os.path.dirname(__file__), "model"))

DIMENSIONS = ["acne", "redness", "dark_spots", "texture", "hydration"]
HIGHER_IS_WORSE = {"acne", "redness", "dark_spots"}
SKIN_TYPE_WORDS = {"dry", "normal", "oily", "combination", "sensitive"}

# Maps concern/condition label keywords -> which score dimension they drive.
CONCERN_MAP = {
    "acne": "acne", "pimple": "acne", "pustule": "acne", "comedone": "acne", "papule": "acne",
    "redness": "redness", "rosacea": "redness", "red": "redness",
    "pigmentation": "dark_spots", "dark_spot": "dark_spots", "darkspot": "dark_spots",
    "spot": "dark_spots", "melasma": "dark_spots", "hyperpigment": "dark_spots",
    "wrinkle": "texture", "pore": "texture", "texture": "texture",
}

# ── lazy multi-model cache ────────────────────────────────────────────────
_models = None  # list of dicts: {name, model, labels}
_models_loaded = False


def _labels_for(model_file):
    base = os.path.splitext(os.path.basename(model_file))[0]
    candidates = [os.path.join(_MODEL_DIR, base + ".labels.json")]
    if base == "skin_model":
        candidates.append(os.path.join(_MODEL_DIR, "labels.json"))
    for c in candidates:
        if os.path.exists(c):
            try:
                with open(c) as f:
                    return [str(x).lower() for x in json.load(f)]
            except Exception:  # noqa: BLE001
                return None
    return None


def load_models():
    """Load every model in the model folder once. Returns a list (possibly empty)."""
    global _models, _models_loaded
    if _models_loaded:
        return _models
    _models_loaded = True
    _models = []
    files = sorted(glob.glob(os.path.join(_MODEL_DIR, "*.keras"))
                   + glob.glob(os.path.join(_MODEL_DIR, "*.h5")))
    if not files:
        print("[analyzer] No trained model found; using heuristic mode")
        return _models
    try:
        import tensorflow as tf  # imported lazily; only needed in CNN mode
    except Exception as e:  # noqa: BLE001
        print(f"[analyzer] TensorFlow unavailable ({e}); using heuristic mode")
        return _models
    for mf in files:
        try:
            model = tf.keras.models.load_model(mf)
            labels = _labels_for(mf)
            name = os.path.splitext(os.path.basename(mf))[0]
            _models.append({"name": name, "model": model, "labels": labels})
            print(f"[analyzer] Loaded model '{name}' labels={labels}")
        except Exception as e:  # noqa: BLE001
            print(f"[analyzer] Failed to load {mf}: {e}")
    return _models


def models_loaded():
    return len(load_models())


# ── face detection + preprocessing ────────────────────────────────────────
_face_cascade = cv2.CascadeClassifier(
    cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
)


def preprocess(bgr):
    """Detect and crop the face, normalize lighting. Returns (crop, face_found)."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    faces = _face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(80, 80))
    face_found = len(faces) > 0
    if face_found:
        x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
        pad = int(0.1 * w)
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = min(bgr.shape[1], x + w + pad), min(bgr.shape[0], y + h + pad)
        crop = bgr[y0:y1, x0:x1]
    else:
        h, w = bgr.shape[:2]
        s = int(min(h, w) * 0.8)
        cy, cx = h // 2, w // 2
        crop = bgr[max(0, cy - s // 2):cy + s // 2, max(0, cx - s // 2):cx + s // 2]

    lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    l = clahe.apply(l)
    crop = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)
    return crop, face_found


def _skin_mask(bgr):
    ycrcb = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb)
    lower = np.array([0, 133, 77], dtype=np.uint8)
    upper = np.array([255, 173, 127], dtype=np.uint8)
    return cv2.inRange(ycrcb, lower, upper)


def _clip(v, lo=0.0, hi=100.0):
    return float(max(lo, min(hi, v)))


def assess_quality(crop, face_found):
    """Detect outlier conditions (makeup, bad lighting, no face) that make the
    analysis unreliable. Scans the whole face crop so heavy makeup — whose
    pixels fall outside the natural skin-colour range — is still measured.
    Returns (warnings, makeup_likely). Heuristic: a dedicated makeup classifier
    would be more robust (noted as future work)."""
    warnings = []
    makeup_likely = False
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    S = hsv[:, :, 1].astype(np.float32).ravel()
    V = hsv[:, :, 2].astype(np.float32).ravel()
    if S.size > 0:
        # Makeup (blush / lipstick / eyeshadow) shows as strongly saturated,
        # vivid regions that a bare-skin face does not have much of.
        high_sat_frac = float((S > 150).mean())
        if high_sat_frac > 0.12:
            makeup_likely = True
            warnings.append(
                "Possible makeup detected — blush, lipstick or foundation can be misread "
                "as redness or spots. For accurate results, upload a clean, bare-skin photo."
            )
        meanV = float(V.mean())
        if meanV < 70:
            warnings.append("Photo looks dark — use even, natural lighting facing a window.")
        elif meanV > 220:
            warnings.append("Photo looks over-exposed — avoid harsh or direct light and flash.")
    if not face_found:
        warnings.append("No clear face detected — use a front-facing photo that fills the frame.")
    return warnings, makeup_likely


def heuristic_scores(bgr):
    mask = _skin_mask(bgr)
    skin_px = mask > 0
    total = max(1, int(skin_px.sum()))
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    L, A, B = lab[:, :, 0], lab[:, :, 1], lab[:, :, 2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    # Recalibrated to be less over-sensitive — clean skin should score low,
    # not saturate to "significant". These are a rough baseline; trained models
    # override the dimensions they cover.
    a_skin = A[skin_px]
    redness = _clip((np.mean(a_skin) - 132) * 3.0) if a_skin.size else 0.0
    lap_var = cv2.Laplacian(gray, cv2.CV_64F).var()
    roughness = _clip(lap_var / 10.0)
    texture = _clip(100.0 - roughness)
    blur = cv2.GaussianBlur(gray, (0, 0), sigmaX=7)
    diff = cv2.absdiff(gray, blur)
    spots = (diff > 26) & skin_px
    acne = _clip((int(spots.sum()) / total) * 320.0)
    l_skin_mean = np.mean(L[skin_px]) if skin_px.any() else np.mean(L)
    dark = (L < (l_skin_mean - 30)) & skin_px
    dark_spots = _clip((int(dark.sum()) / total) * 220.0)
    evenness = _clip(100.0 - (np.std(L[skin_px]) if skin_px.any() else np.std(L)) * 2.0)
    hydration = _clip(0.6 * evenness + 0.4 * texture)
    return {
        "acne": round(acne, 1), "redness": round(redness, 1),
        "dark_spots": round(dark_spots, 1), "texture": round(texture, 1),
        "hydration": round(hydration, 1),
    }


def label_for(dim, score):
    if dim in HIGHER_IS_WORSE:
        return "minimal" if score < 25 else "mild" if score < 50 else "moderate" if score < 75 else "significant"
    return "poor" if score < 25 else "fair" if score < 50 else "good" if score < 75 else "excellent"


# ── model interpretation ──────────────────────────────────────────────────
def _predict(model, bgr):
    # preprocessing (Rescaling to [-1,1]) is baked into the trained model, so
    # feed the raw resized RGB image in [0,255].
    img = cv2.resize(bgr, (224, 224))
    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB).astype(np.float32)
    return np.array(model.predict(np.expand_dims(img, 0), verbose=0)[0]).flatten()


def interpret(entry, bgr):
    """Run one model and return (score_overrides, extra)."""
    pred = _predict(entry["model"], bgr)
    labels = entry["labels"]
    overrides, extra = {}, {}

    # Model that directly regresses the 5 dimensions
    if labels is None and pred.size == len(DIMENSIONS):
        return {d: round(_clip(float(pred[i]) * 100.0), 1) for i, d in enumerate(DIMENSIONS)}, extra

    if labels and len(labels) == pred.size:
        top = int(np.argmax(pred))
        top_label, conf = labels[top], float(pred[top])
        extra["detection"] = {"model": entry["name"], "label": top_label, "confidence": round(conf, 2)}

        if set(labels) & SKIN_TYPE_WORDS:               # skin-type model
            extra["skin_type"] = {"label": top_label, "confidence": round(conf, 2)}
            return overrides, extra

        hit = False                                      # concern/condition model
        for i, lab in enumerate(labels):
            key = next((m for m in CONCERN_MAP if m in lab), None)
            if key:
                overrides[CONCERN_MAP[key]] = round(_clip(float(pred[i]) * 100.0), 1)
                hit = True
        if hit:
            return overrides, extra

        overrides["acne"] = round(_clip(float(np.dot(pred, np.linspace(0, 100, pred.size)))), 1)  # severity
        return overrides, extra

    return overrides, extra


def analyze(bgr):
    crop, face_found = preprocess(bgr)

    # Reject images that are not a face/skin photo (e.g. a document, object, or
    # screenshot) instead of scoring them. A real selfie has a detected face or
    # a high fraction of skin-coloured pixels; a non-skin image has neither.
    skin_fraction = float((_skin_mask(bgr) > 0).mean())
    if not face_found and skin_fraction < 0.12:
        return {
            "valid": False,
            "face_detected": False,
            "skin_fraction": round(skin_fraction, 3),
            "reason": "This doesn't look like a face photo. Please upload a clear, "
                      "front-facing selfie with your face filling the frame (no filters).",
            "disclaimer": "This is an automated cosmetic estimate, not a medical diagnosis.",
        }

    warnings, makeup_likely = assess_quality(crop, face_found)
    models = load_models()
    scores = heuristic_scores(crop)
    extra_skin_type = None
    detections = []

    if models:
        mode = "cnn"
        confidence = 0.85 if face_found else 0.5
        for entry in models:
            try:
                overrides, extra = interpret(entry, crop)
                scores.update(overrides)
                if extra.get("skin_type"):
                    extra_skin_type = extra["skin_type"]
                if extra.get("detection"):
                    detections.append(extra["detection"])
            except Exception as e:  # noqa: BLE001
                print(f"[analyzer] model '{entry['name']}' failed: {e}")
    else:
        mode = "heuristic"
        confidence = 0.6 if face_found else 0.35

    # Outlier conditions make the result unreliable — lower confidence so the
    # UI flags it rather than presenting it as definitive (proposal mitigation).
    if makeup_likely:
        confidence *= 0.55
    if warnings and not makeup_likely:
        confidence *= 0.8
    confidence = max(0.15, confidence)

    metrics = {
        d: {"score": scores[d], "label": label_for(d, scores[d]), "higher_is_better": d not in HIGHER_IS_WORSE}
        for d in DIMENSIONS
    }
    overall = np.mean([(100 - scores[d]) if d in HIGHER_IS_WORSE else scores[d] for d in DIMENSIONS])

    result = {
        "valid": True,
        "mode": mode,
        "models": [m["name"] for m in models],
        "face_detected": bool(face_found),
        "skin_fraction": round(skin_fraction, 3),
        "confidence": round(float(confidence), 2),
        "overall_score": round(float(overall), 1),
        "metrics": metrics,
        "disclaimer": "This is an automated cosmetic estimate, not a medical diagnosis.",
        "low_confidence": confidence < 0.4,
        "warnings": warnings,
        "makeup_likely": makeup_likely,
        "reliable": (not makeup_likely) and len(warnings) == 0 and confidence >= 0.4,
    }
    if extra_skin_type:
        result["skin_type"] = extra_skin_type
    if detections:
        result["detections"] = detections
    return result
