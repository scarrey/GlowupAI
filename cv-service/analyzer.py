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
# Dimensions where a HIGH score means a worse result (more acne = higher = worse).
# The remaining dimensions (texture, hydration) are "higher is better".
HIGHER_IS_WORSE = {"acne", "redness", "dark_spots"}

# Skin-type ("what kind of skin") and concern ("what's wrong with it") are two
# different model families. "normal" belongs to both vocabularies, so on its own it
# never marks a model as a skin-type classifier — an unambiguous word (oily/dry/…)
# or two distinct skin-type words are required (see interpret()).
SKIN_TYPE_WORDS = {"dry", "normal", "oily", "combination", "sensitive"}
SKIN_TYPE_STRONG = {"dry", "oily", "combination", "sensitive"}

# Ordered-severity vocabularies (clear < mild < moderate < severe, grade_0…grade_n)
# collapse to a single acne/overall severity score. The label order must sort into
# ascending severity — which the usual clear/mild/moderate/severe and grade_N / level_N
# names do under the alphabetical ordering Keras assigns class folders.
SEVERITY_WORDS = {"mild", "moderate", "severe"}

# Maps concern/condition label keywords -> which score dimension they drive.
# Matching is case-insensitive substring ("pigment" matches "hyperpigmentation").
# Keys are tried in insertion order, so list more specific keywords first.
CONCERN_MAP = {
    # → acne
    "acne": "acne", "pimple": "acne", "pustule": "acne", "papule": "acne",
    "comedone": "acne", "blackhead": "acne", "whitehead": "acne",
    "nodule": "acne", "cyst": "acne", "breakout": "acne", "blemish": "acne",
    # → redness
    "redness": "redness", "rosacea": "redness", "erythema": "redness", "red": "redness",
    # → dark_spots (pigmentation / discolouration)
    "hyperpigment": "dark_spots", "pigmentation": "dark_spots", "pigment": "dark_spots",
    "dark_spot": "dark_spots", "darkspot": "dark_spots", "blackspot": "dark_spots",
    "melasma": "dark_spots", "freckle": "dark_spots", "sunspot": "dark_spots",
    "age_spot": "dark_spots", "spot": "dark_spots",
    # → texture (surface: pores, wrinkles, lines, scars)
    "wrinkle": "texture", "fine_line": "texture", "fineline": "texture",
    "pore": "texture", "scar": "texture", "roughness": "texture", "texture": "texture",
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


def heuristic_scores(bgr):
    mask = _skin_mask(bgr)
    skin_px = mask > 0
    total = max(1, int(skin_px.sum()))
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    L, A, B = lab[:, :, 0], lab[:, :, 1], lab[:, :, 2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)

    a_skin = A[skin_px]
    redness = _clip((np.mean(a_skin) - 128) * 4.0) if a_skin.size else 0.0
    lap_var = cv2.Laplacian(gray, cv2.CV_64F).var()
    roughness = _clip(lap_var / 8.0)
    texture = _clip(100.0 - roughness)
    blur = cv2.GaussianBlur(gray, (0, 0), sigmaX=7)
    diff = cv2.absdiff(gray, blur)
    spots = (diff > 18) & skin_px
    acne = _clip((int(spots.sum()) / total) * 600.0)
    l_skin_mean = np.mean(L[skin_px]) if skin_px.any() else np.mean(L)
    dark = (L < (l_skin_mean - 20)) & skin_px
    dark_spots = _clip((int(dark.sum()) / total) * 400.0)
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


def _concern_dim_for(label):
    """Return the score dimension a single concern label drives, or None."""
    key = next((m for m in CONCERN_MAP if m in label), None)
    return CONCERN_MAP[key] if key else None


def _is_skin_type(words, has_concern):
    """A model is a skin-type classifier only if it has an unambiguous skin-type
    label (or two distinct ones) and no concern labels — so a concern set that
    merely contains a 'normal'/'clear' class is not mistaken for one."""
    if has_concern:
        return False
    return bool(words & SKIN_TYPE_STRONG) or len(words & SKIN_TYPE_WORDS) >= 2


def _is_severity(labels, words):
    """Ordered-severity scale (clear/mild/moderate/severe, grade_N, level_N)."""
    if len(labels) < 2:
        return False
    if SEVERITY_WORDS & words:
        return True
    return any(("grade" in l) or ("level" in l) for l in labels)


def interpret(entry, bgr):
    """Run one model and return (score_overrides, extra)."""
    pred = _predict(entry["model"], bgr)
    labels = entry["labels"]
    overrides, extra = {}, {}

    # Regression model that directly outputs the 5 dimensions (no labels, width == 5)
    if labels is None and pred.size == len(DIMENSIONS):
        return {d: round(_clip(float(pred[i]) * 100.0), 1) for i, d in enumerate(DIMENSIONS)}, extra

    if not labels or len(labels) != pred.size:
        return overrides, extra

    top = int(np.argmax(pred))
    top_label, conf = labels[top], float(pred[top])
    extra["detection"] = {"model": entry["name"], "label": top_label, "confidence": round(conf, 2)}

    words = set(labels)
    concern_dims = [_concern_dim_for(l) for l in labels]
    has_concern = any(concern_dims)

    # ── skin-type model (oily / dry / normal / …) ──
    if _is_skin_type(words, has_concern):
        extra["skin_type"] = {"label": top_label, "confidence": round(conf, 2)}
        return overrides, extra

    # ── concern/condition model (acne, pigmentation, pores, wrinkles, …) ──
    if has_concern:
        # Collect the "problem present" probability per dimension. When several
        # labels map to one dimension (e.g. pores + wrinkles → texture) the worst
        # concern wins rather than the last one silently overwriting the others.
        badness = {}
        for p, dim in zip(pred, concern_dims):
            if dim:
                badness[dim] = max(badness.get(dim, 0.0), float(p))
        for dim, p in badness.items():
            # texture/hydration are "higher is better", so a high problem
            # probability must map to a LOW score (invert); acne/redness/dark_spots
            # are "higher is worse", so it maps straight through.
            score = p * 100.0 if dim in HIGHER_IS_WORSE else (1.0 - p) * 100.0
            overrides[dim] = round(_clip(score), 1)
        return overrides, extra

    # ── ordered-severity model (clear < mild < moderate < severe → acne) ──
    if _is_severity(labels, words):
        overrides["acne"] = round(_clip(float(np.dot(pred, np.linspace(0, 100, pred.size)))), 1)
        return overrides, extra

    # Unknown label vocabulary: keep the heuristic baseline rather than inject noise.
    return overrides, extra


def analyze(bgr):
    crop, face_found = preprocess(bgr)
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

    metrics = {
        d: {"score": scores[d], "label": label_for(d, scores[d]), "higher_is_better": d not in HIGHER_IS_WORSE}
        for d in DIMENSIONS
    }
    overall = np.mean([(100 - scores[d]) if d in HIGHER_IS_WORSE else scores[d] for d in DIMENSIONS])

    result = {
        "mode": mode,
        "models": [m["name"] for m in models],
        "face_detected": bool(face_found),
        "confidence": round(float(confidence), 2),
        "overall_score": round(float(overall), 1),
        "metrics": metrics,
        "disclaimer": "This is an automated cosmetic estimate, not a medical diagnosis.",
        "low_confidence": confidence < 0.4,
    }
    if extra_skin_type:
        result["skin_type"] = extra_skin_type
    if detections:
        result["detections"] = detections
    return result
