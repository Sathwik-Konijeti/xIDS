# xIDS: Explainable Intrusion Detection System

A full-stack intrusion detection prototype that classifies network flows with machine learning, explains confident attack detections with SHAP feature attribution, generates plain English analyst summaries via the Anthropic Claude API, and presents everything through a SOC-style dashboard.

This is a lab and portfolio project, not a production NDR product.

![xIDS Dashboard](docs/dashboard.png)

---

## What it does

Ingests network flow records via a REST API and classifies each one with XGBoost. Predicted attacks are stored in PostgreSQL as alerts and displayed in a React dashboard with role-based access.

---

## Detection pipeline

1. XGBoost scores every flow into one of 7 classes. Predicted attacks become alerts.
2. Attacks with confidence of 0.70 or higher get the top 5 SHAP features, a Claude summary, and an AbuseIPDB check when a source IP is given.
3. Isolation Forest scores (trained on benign traffic) are recorded but do not affect alerts.

---

## Results

Held-out test set (504,151 flows), random stratified split.

| Metric | Value |
|---|---|
| Macro F1 | 0.9691 |
| Attacks flagged as any attack type | 99.86% |
| Benign false alarm rate | 0.072% (303 flows) |
| Bots recall (weakest class) | 75.1% |

An earlier design used Isolation Forest to gate XGBoost. On the same test set it scored 0.4077 macro F1 and detected 60.49% of attacks, so the gate was removed.

Reproduce with `python evaluate_pipeline.py --test`. `python test_ingest.py` sends sample test flows through `/ingest` (also needs `pip install httpx`). Both need the dataset (see Local setup, step 4).

---

## Limitations

- Random split: related flows may appear in both training and test data.
- CICIDS2017 has [documented flow construction and labeling errors](https://lirias.kuleuven.be/retrieve/713070).
- Dependence on Destination Port has not been tested.
- Performance on unseen attack types and real networks is unknown.
- `/ingest` has no authentication. Do not expose this prototype to untrusted networks.

---

## Tech stack

| Layer | Tool |
|---|---|
| Backend | FastAPI, Python 3.13 |
| Auth | JWT (python-jose), bcrypt (passlib) |
| Database | PostgreSQL 16, SQLAlchemy 2.0 |
| ML | scikit-learn 1.8.0, XGBoost 3.2.0 |
| Explainability | SHAP 0.51.0 (TreeSHAP) |
| LLM | Anthropic Claude API (claude-sonnet-4-6) |
| Threat Intel | AbuseIPDB with PostgreSQL TTL cache |
| Frontend | React, Vite, TailwindCSS, Recharts |

---

## Dataset

CICIDS2017 — 2,520,751 network flow records, 52 features, 7 attack classes.

| Attack Type | Count |
|---|---|
| Normal Traffic | 2,095,057 |
| DoS | 193,745 |
| DDoS | 128,014 |
| Port Scanning | 90,694 |
| Brute Force | 9,150 |
| Web Attacks | 2,143 |
| Bots | 1,948 |

---

## Project structure

```
xIDS/
├── offline_training.ipynb       # model training, evaluation, SHAP analysis
├── evaluate_pipeline.py         # old vs current pipeline evaluation
├── test_ingest.py               # end-to-end check of POST /ingest
├── backend/
│   ├── main.py                  # FastAPI app entry point
│   ├── auth.py                  # JWT, bcrypt, role checker
│   ├── database.py              # SQLAlchemy engine and session
│   ├── models.py                # PostgreSQL table definitions
│   ├── schemas.py               # Pydantic request/response schemas
│   ├── requirements.txt
│   ├── models/                  # trained model files
│   ├── routes/                  # ingest, alerts, auth, stats
│   └── services/                # detection, llm_service, threat_intel
└── frontend/
    └── src/                     # pages, components, API client
```

---

## Local setup

### Prerequisites

- Python 3.13
- Node.js 18+
- PostgreSQL 16
- Anthropic API key
- AbuseIPDB API key

### 1. Clone and set up environment

```bash
git clone https://github.com/Sathwik-Konijeti/xIDS.git
cd xIDS
python3 -m venv venv
source venv/bin/activate
pip install -r backend/requirements.txt
```

### 2. Configure environment

Create `backend/.env`:

```
DATABASE_URL=postgresql://xids_user:yourpassword@localhost:5432/xids_db
SECRET_KEY=a_long_random_string
ANTHROPIC_API_KEY=your_key
ABUSEIPDB_API_KEY=your_key
```

### 3. Set up PostgreSQL

```bash
createdb xids_db
psql -d xids_db -c "CREATE USER xids_user WITH PASSWORD 'yourpassword';"
psql -d xids_db -c "GRANT ALL PRIVILEGES ON DATABASE xids_db TO xids_user;"
psql -U your_superuser -d xids_db -c "GRANT ALL PRIVILEGES ON SCHEMA public TO xids_user;"
```

### 4. Models

Trained model files are included in `backend/models/`. To retrain, download [CICIDS2017: Cleaned & Preprocessed](https://www.kaggle.com/datasets/ericanacletoribeiro/cicids2017-cleaned-and-preprocessed) to `data/cicids2017_cleaned.csv`, install `jupyter optuna matplotlib seaborn`, and run `offline_training.ipynb`.

### 5. Start backend

```bash
cd backend
uvicorn main:app --reload
```

### 6. Start frontend

```bash
cd frontend
npm install
npm run dev
```

### 7. Create admin user

```bash
cd backend
python3 -c "
from database import SessionLocal
from models import User
from auth import hash_password
db = SessionLocal()
db.add(User(username='admin', hashed_password=hash_password('yourpassword'), role='admin'))
db.commit()
print('done')
"
```

---

## API routes

| Method | Route | Access | Description |
|---|---|---|---|
| POST | /ingest | No authentication | Ingest a flow and run detection |
| POST | /auth/token | Public | Login, returns JWT |
| POST | /auth/users | Admin | Create user |
| GET | /alerts | Analyst, Admin | List alerts with filters |
| GET | /alerts/{id} | Analyst, Admin | Alert detail |
| POST | /alerts/{id}/feedback | Analyst, Admin | Submit TP/FP/Suspicious |
| GET | /stats | All roles | Summary counts |
| GET | /health | Public | Health check |
