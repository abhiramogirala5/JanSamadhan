# JanSamadhan text intelligence

This local FastAPI service implements the text module from the design review. The
existing Express API remains the entry point for web and WhatsApp complaints.
The Python service has no database credentials. It does not assign departments,
process images or combine image scores with location.

## Run on Windows

Use Python 3.12 and PowerShell in `CRM\text_intelligence`. For an existing trained
workspace, skip installation and training and start with the server command.
For a fresh checkout, run the following.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cu126
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python prepare_data.py
.\.venv\Scripts\python train.py --output artifacts/baseline
.\.venv\Scripts\python expand.py
```

For CPU use, replace `cu126` with `cpu` and pass `--device cpu` to training.
The first run downloads the datasets and pinned model checkpoints. Allow
several GB of disk space for PyTorch and the model cache. A second run can use
`$env:HF_HUB_OFFLINE='1'` when the checkpoints are cached. Use a single worker.

```powershell
.\.venv\Scripts\python -m uvicorn api:app --host 127.0.0.1 --port 8001
```

Keep the service private. It has no authentication and accepts complaint text.
In another terminal in `CRM\backend`, start Express with the service enabled.

```powershell
Invoke-RestMethod http://127.0.0.1:8001/health
$env:TEXT_INTELLIGENCE_URL = 'http://127.0.0.1:8001'
$env:PORT = '5000'
npm start
```

Start the React app in a third terminal in `CRM\frontend`. Express uses 5000,
the [CLIP service](../backend/clip_service/start_clip_service.bat) uses 5001,
and the text service uses 8001. If Express already uses 5001, give CLIP a
different `CLIP_PORT` and set the matching `CLIP_SERVICE_URL` in Express.

```powershell
$env:VITE_API_URL = 'http://127.0.0.1:5000/api'
$env:VITE_BACKEND_URL = 'http://127.0.0.1:5000'
npm run dev
```

The same URL may be set in the backend's local `.env`. Omit the setting to keep
the existing classifier. If the service times out or returns invalid results,
Express uses the existing logic. This works with or without
`USE_ENHANCED_CLASSIFICATION=true`. Existing Gemini and hosted Hugging Face settings
are independent. Disable them if running entirely offline.

## Calls and integration

Send JSON with `Content-Type: application/json`. Open
[interactive API docs](http://127.0.0.1:8001/docs) after startup.

| Route | Example JSON body | Returned data |
| --- | --- | --- |
| POST /classify | `{"text":"हमारी गली में पानी नहीं आ रहा है"}` | Category, priority, separate confidence scores and per-label probabilities |
| POST /embed | `{"texts":["No water for two days"]}` | Model name, dimension and normalized 384-dimensional E5 vectors for the vision team |
| POST /similarity | `{"text":"Street lamp is out","candidates":["बत्ती नहीं जल रही","A water pipe burst"]}` | Cosine scores in input order and zero-based best_index |
| GET /health | No body | Loaded model revisions, device and adaptation epochs |

Each text must contain 1–6,000 characters. Each batch accepts 1–32 texts. Models
use the first 256 tokens. Both encoders use attention-mask-aware mean pooling and
L2 normalization. The [E5 encoder](https://huggingface.co/intfloat/multilingual-e5-small)
uses the same `query: ` prefix for both sides of a comparison.

The local classifier uses the concatenated [IndicBERTv2](https://huggingface.co/ai4bharat/IndicBERTv2-MLM-only)
and E5 vectors. Training updates IndicBERT's last transformer block with category
and priority supervision for two epochs by default. The temporary linear heads
are discarded. Two independent XGBoost classifiers learn the category and
priority. The priority model also gets four binary indicators for multilingual
hazard, electrical or structural danger, urgency and duration expressions.
`--epochs 0` keeps IndicBERT frozen. The XGBoost JSON models, adapted
block and metadata are in `artifacts/`. Stop the server before retraining or
use a different `--output` folder and set `TEXT_ARTIFACTS` before restarting.

Express exposes the raw prediction in `text_prediction` on preview and in
`auto_detection.text_prediction` on submission. In standard and WhatsApp mode
the model can replace an unknown or less confident category at 0.60 or higher.
A priority score of at least 0.65 can raise urgency. In enhanced mode the
existing hybrid vote and optional Gemini validation participate. Uncertain
predictions and conflicts are flagged for review in the timeline. Scores and
cutoffs are experimental and uncalibrated.

The existing web submission duplicate check compares reports from the past 30
days, within 500 metres and in the same category. With this service enabled,
cosine scores at or above `TEXT_SIMILARITY_THRESHOLD` (default 0.93) contribute
text evidence to the combined CLIP, location and text score. On text service
failure the prior token-overlap check runs. Without the [CLIP database columns](../backend/clip_service/migration_add_clip_embedding.sql),
the controller falls back to text and GPS matching. Validate the threshold against local
incident pairs before enabling automatic linking in a live deployment.

## Data and attribution

`prepare_data.py` pins the source files by revision and SHA-256. It creates an
ignored local CSV, removes exact normalized repeats and masks common contact
patterns. Public descriptions can still contain names and addresses. Keep the
raw and prepared data private and review before sharing. The data sources have
their own licenses.

| Source | How it is used |
| --- | --- |
| [CivicComp-HiEn](https://github.com/MeenalSinha/CivicAI#dataset), Tripathi, Mathew and Shariefullah, 2026, derived from Bengaluru BBMP reports via OpenCity, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) | Extract the quoted English, Hindi or Hinglish input from the instruction. Map five issue types to CRM labels, filter inconsistent examples, keep one report per known landmark, cap each category at 250 and hold out every fifth selected record. Priority comes from the supplied output. |
| [CivicDex](https://huggingface.co/datasets/JadeSamLee/civicdex), JadeSamLee, MIT | Use raw Tamil, Tanglish and mixed-language complaints, follow-ups and escalations. Map supported service labels and retain low, medium or high urgency. Preserve validation and test splits and remove matching English glosses from training. The full 600-row source marks 538 examples as synthetic or synthetic-realistic. |
| [Original examples](data/demo.csv) | 93 synthetic examples including Telugu. These supply all training examples for parks, education, law enforcement, noise pollution and other. |
| [Nandi synthetic complaints](https://huggingface.co/datasets/LatentAILabs/nandi-grievance-synthetic), LatentAILabs, Apache 2.0 | 312 additional category training records across 13 language labels. Hospital issues map to health, pensions, Aadhaar and passport issues to public services. Keep 232 matching test examples separate. Exclude the incompatible P1–P3 urgency scale. |
| [Public Grievance Dataset](https://huggingface.co/datasets/hackermango/Public_Grievance_Dataset), hackermango, MIT | Keep 66 distinct problem sentences from 12,500 templated reports. Exclude the department, service label, location, follow-up language and priority, which can depend on the omitted context. |
| [CivicDex adapted split](https://huggingface.co/datasets/JadeSamLee/civicdex), JadeSamLee, MIT | Add 41 unique training examples with matching labels after excluding existing IDs, glosses and repeats. |

The public labels are imperfect. Some reports have no explicit urgency, and
translated or near-duplicate complaints may remain despite filtering. The project
needs independently reviewed local data, particularly for critical cases and
underrepresented classes. The [IndicNLP and iNLTK news datasets](https://indicnlp.ai4bharat.org/pages/indicnlp-resources/)
use topic labels. [DPIL](https://www.amrita.edu/publication/shared-task-on-detecting-paraphrases-in-indian-languages-dpil-an-overview/)
and [Samanantar](https://indicnlp.ai4bharat.org/samanantar/) provide paraphrases
or translations. [NYC 311](https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2020-to-Present/erm2-nwe9/about_data/)
uses a different service taxonomy. The two selected Indian civic datasets more
directly match the complaint inputs and labels needed here.

For your own UTF-8 CSV use `--data data/reviewed.csv`. Include `complaint_text`,
`category`, `priority` and optionally `split` (train, val, test, defaults to train).
Use every label listed in `models.py` in the training partition. Assign translations
and reports of the same incident to one partition before training. Keep
identifiers, private contact details and other metadata out of the input text.

## Verification

```powershell
.\.venv\Scripts\python evaluate_similarity.py
$env:RUN_MODEL_TESTS = '1'
.\.venv\Scripts\python -m unittest -v
node --test ../backend/tests/textIntelligence.test.js
```

Omit `RUN_MODEL_TESTS` for offline unit tests without downloaded weights.
Training writes accuracy, macro F1 over represented classes, training counts and
critical recall where available to `artifacts/metadata.json`. The CivicDex test
subset only covers seven categories and medium/high urgency. The similarity
benchmark ranks held-out English descriptions for their matching original
requests. Identifying the same physical incident requires a separate duplicate benchmark.

### Expanded model and comparison

The two-epoch baseline used 1,190 training examples (755 BBMP, 342 CivicDex and
93 original examples) on a 4 GB RTX 3050. `expand.py` reuses its fine-tuned
IndicBERT block, recomputes embeddings and refits XGBoost with 1,609 examples for
category and 1,231 for priority. It compares predictions against the baseline on
the same partitions. It writes separate weights and metrics under `artifacts/`
and preserves the baseline under `artifacts/baseline/`. Stop the service before
replacing the active models. For a separate experiment use `--output artifacts/trial`.
To serve the original model set `$env:TEXT_ARTIFACTS = 'artifacts/baseline'`.

Results below measure the Python models before Express rules, the hybrid vote or Gemini.

| Partition | Examples | Category accuracy | Category macro F1 | Priority accuracy | Priority macro F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline validation (8 categories, 4 priorities) | 234 | 86.8% | 0.762 | 82.9% | 0.743 |
| Expanded validation | 234 | 88.9% | 0.820 | 83.8% | 0.748 |
| Baseline CivicDex test (7 categories, 2 priorities) | 48 | 72.9% | 0.742 | 70.8% | 0.661 |
| Expanded CivicDex test | 48 | 83.3% | 0.845 | 72.9% | 0.679 |
| Baseline Nandi test (2 categories) | 232 | 10.8% | 0.212 | — | — |
| Expanded Nandi test | 232 | 92.7% | 0.930 | — | — |

Both priority models identified 18 of the 31 validation examples marked critical.
Nandi tests synthetic health and public services data only. Its scores do not
measure full coverage across the 14 categories.
Treat its predictions as suggestions for review. The original and revised runs
both reported the same test partition. Use a fresh, independently labeled
holdout for a final project benchmark. Scores can change with library versions
or GPU operations.

For 47 CivicDex queries against 46 distinct English glosses, multilingual-E5
ranked the supplied translation first 44 times (93.6%) and in the top three
47 times (100%). Mean paired cosine was 0.928. In particular, the default
duplicate threshold can miss genuine cross-language matches.

### Application checks on the expanded model

Local Chrome testing used React, Express and FastAPI with a temporary citizen
account and in-memory complaint storage. Login, Telugu, Hindi and English live
previews, rapid edits with responses arriving out of order, filing and the
ticket detail page passed. The WhatsApp webhook ran against a simulated
sender. Two identical reports about 22 metres apart linked to the same issue.
Another report roughly 3 km away stayed separate. The checks did not exercise
live Supabase writes, message delivery, external map tiles or Gemini.

One hand-written example for each category produced 13 matching final labels.
This small check only demonstrates the examples tried. A generic request for help
finding the right office was classified as public services and flagged for
review. A report of concrete falling from a cracked wall received low priority.
Keep human review for hazards and collect independently labeled local examples
before relying on the priority model for operational decisions.
