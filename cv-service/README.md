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
one dataset per concern and drop them all in. In the notebook, set `MODEL_NAME`
per run, e.g.:

| MODEL_NAME | Dataset | What it adds |
|---|---|---|
| `skintype` | oily/dry/normal | Detected skin type |
| `acne` | acne / skin-condition dataset | Acne score |
| `concerns` | pigmentation/pores/wrinkles | Dark-spots / texture scores |

Each produces `model/<name>.keras` + `model/<name>.labels.json`. The analyzer
interprets each by its labels:
- **skin-type** labels (dry/normal/oily/…) → sets the detected skin type
- **concern** labels (acne/pigmentation/pores/…) → override those score dimensions
- **ordered severity** labels (clear/mild/moderate/severe) → an acne score

Dimensions no model covers keep the OpenCV baseline estimate.
