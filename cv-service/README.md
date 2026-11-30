# GlowupAI — Computer Vision Microservice

Python microservice that analyzes an uploaded face photo and scores five
visible skin concerns from the proposal: **acne, redness, dark spots, texture,
hydration**. The Express backend calls this service on photo upload; results
are stored so users can track progress over time.

All processing is local — photos are never sent to a third-party image API
(a privacy requirement from the proposal).

## Two modes

1. **Heuristic mode (default)** — a classical OpenCV analyzer (face detection,
   lighting normalization, skin-region segmentation, blob/colour analysis).
   Runs with the light `requirements.txt` and works immediately, so the whole
   feature is demoable without a trained model.
2. **CNN mode** — if a trained Keras model exists at `model/skin_model.keras`, it
   is loaded and used instead. This is the MobileNetV2 transfer-learning model
   described in the proposal.

The service auto-detects which mode to use at startup.

## Run the service

```bash
cd cv-service
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 8000
```

Then point the backend at it:

```bash
# in GlowupAi-backend/.env
CV_SERVICE_URL=http://localhost:8000
```

### Endpoints
- `GET  /health` — status + whether a CNN model is loaded
- `POST /analyze` — JSON `{ "image_base64": "<data url or base64>" }`
- `POST /analyze-file` — multipart file upload

## Train the CNN model

Training runs on free GPU (Google Colab / Kaggle), **not** inside the web app —
the app only does inference.

### Easiest: the Colab notebook
Open **`cv-service/train_colab.ipynb`** in Google Colab
(colab.research.google.com → File → Upload notebook, or open it from GitHub).
It walks through everything below with one click per step.

### The files involved
| File | What it does |
|---|---|
| `train.py` | Builds & fine-tunes MobileNetV2; prints accuracy, F1, confusion matrix |
| `prepare_dataset.py` | Splits a raw `class-per-folder` dataset into `train/` + `val/` |
| `analyzer.py` | The inference code; auto-loads `model/skin_model.keras` if present |
| `model/skin_model.keras` | **Where your trained model goes** (gitignored) |

### Step 1 — Get a dataset (Kaggle)
1. Make a free account at https://www.kaggle.com
2. Search for a skin dataset, e.g. *"acne grading"*, *"skin type"*, *"dermnet"*.
3. On the dataset page, the URL is `kaggle.com/datasets/OWNER/NAME` — that
   `OWNER/NAME` is the **slug** you'll download.

### Step 2 — Get your Kaggle API key
1. Kaggle → your avatar → **Settings** → **API** → **Create New Token**.
2. A `kaggle.json` downloads. (The Colab notebook asks you to upload it;
   locally, put it at `~/.kaggle/kaggle.json`.)
3. Download:
   ```bash
   pip install kaggle
   kaggle datasets download -d OWNER/NAME -p raw --unzip
   ```

### Step 3 — Arrange, train, export (locally)
```bash
pip install -r requirements-train.txt
python prepare_dataset.py --src raw --out data --val-split 0.2
python train.py --data_dir data --epochs 15
```
This produces `model/skin_model.keras`.

### Step 4 — Plug it in
Put the downloaded `<name>.keras` and `<name>.labels.json` into
**`cv-service/model/`**, then restart the service. It logs
`Loaded model '<name>' labels=[...]` and switches to CNN mode automatically.

### Multiple models (recommended for full coverage)
The analyzer loads **every** model in `model/` and merges them, so you can train
one dataset per concern and drop them all in. In the notebook, set `RUN` (which
sets `MODEL_NAME` + the Kaggle slug) per run.

#### Recommended datasets (in priority order)

| Priority | `RUN` | Kaggle slug | Fills | Notes |
|---|---|---|---|---|
| ✅ done | `skintype` | `shakyadissanayake/oily-dry-and-normal-skin-types-dataset` | skin type | already trained |
| **1 (best)** | `concerns` | `shijo96john/facial-skin-acne-pigmentation-pores-wrinkles` | **dark_spots + texture** (+acne) | face photos; covers the most uncovered dimensions in one model |
| 2 | `acne` | `mgmitesh/skin-disease-detection-dataset` | **acne** | verify its `Classes:` output — if it's a broad multi-disease set, the acne signal may be weak |
| ⚠️ skip for now | `conditions` | `shubhamgoel27/dermnet` | — | ~19k medical **dermatology close-ups** (23 disease classes), not cosmetic selfies. Poor fit for selfie scoring and leans toward diagnosis, which conflicts with the "cosmetic estimate, not a diagnosis" disclaimer. Only add if you specifically want disease detection. |

These three (`skintype` + `concerns` + `acne`) together cover **acne, dark_spots,
texture, and skin type**. `redness` and `hydration` have no good public dataset
yet, so they keep the OpenCV heuristic baseline — which is fine.

#### How each model's labels map to score dimensions
Each produces `model/<name>.keras` + `model/<name>.labels.json`. The analyzer
(`analyzer.py`) reads the labels and decides automatically:

- **skin-type model** — labels contain an unambiguous skin-type word (`oily`,
  `dry`, `combination`, `sensitive`) or ≥2 skin-type words → sets the detected
  **skin type**. (A lone `normal`/`clear` class does **not** trigger this.)
- **concern/condition model** — any label matches a keyword in `CONCERN_MAP`
  (see below) → overrides those score dimensions. When several labels map to one
  dimension (e.g. `pores` + `wrinkles` → `texture`) the worst one wins.
- **ordered-severity model** — labels like `clear/mild/moderate/severe` or
  `grade_0…grade_n` → a single **acne** severity score.
- otherwise → ignored (keeps the heuristic baseline, so a mismatched model never
  injects noise).

`CONCERN_MAP` keyword → dimension (case-insensitive substring match):

| Keywords | Dimension | Direction |
|---|---|---|
| acne, pimple, pustule, papule, comedone, blackhead, whitehead, nodule, cyst, breakout, blemish | `acne` | higher = worse |
| redness, rosacea, erythema, red | `redness` | higher = worse |
| pigment(ation), hyperpigment, dark_spot, melasma, freckle, sunspot, age_spot, spot | `dark_spots` | higher = worse |
| wrinkle, fine_line, pore, scar, roughness, texture | `texture` | higher = **better** (problem prob is inverted) |

> **Important:** `texture` and `hydration` are *higher-is-better* scores, so a
> concern model's "problem present" probability is **inverted** for them
> (high wrinkle probability → low texture score). `acne`, `redness`, and
> `dark_spots` are *higher-is-worse* and map straight through.

#### After each training run — confirm the mapping
The notebook prints `Classes: [...]` (step 5). **Copy that line back to the
project.** If a class name isn't covered by `CONCERN_MAP` (e.g. a dataset calls
dark spots `"spots"` or `"discoloration"`), add the keyword to `CONCERN_MAP` in
`analyzer.py` so it maps to the right dimension. Then drop the two model files in
`model/` and restart the service — it logs `Loaded model '<name>' labels=[...]`.

Dimensions no model covers keep the OpenCV baseline estimate.
