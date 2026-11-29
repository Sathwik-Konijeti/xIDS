"""Send real test-set rows through /ingest. Run from the xIDS repo root.
Uses a temporary SQLite database and stubs Claude and AbuseIPDB (no network, no cost)."""
import argparse
import os
import sys
import tempfile

p = argparse.ArgumentParser()
p.add_argument("--data", default="data/cicids2017_cleaned.csv")
p.add_argument("--per-class", type=int, default=100)
a = p.parse_args()

tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{tmp}/test.db"
os.environ["ANTHROPIC_API_KEY"] = "unused"
sys.path.insert(0, os.path.abspath("backend"))

import pandas as pd
from fastapi.testclient import TestClient
from sklearn.model_selection import train_test_split

import main
import routes.ingest as ingest
from database import SessionLocal
from models import Alert

ingest.generate_explanation = lambda **kwargs: "stub explanation"
ingest.check_ip = lambda ip, db: {"abuse_score": None}

df = pd.read_csv(a.data)
codes = df["Attack Type"].astype("category").cat.codes
_, test = train_test_split(df, test_size=0.2, random_state=42, stratify=codes)

client = TestClient(main.app)
print(f"{'class':<16}{'sent':>6}{'correct':>9}{'wrong':>7}")
expected_alerts = 0
for name, group in test.groupby("Attack Type"):
    rows = group.sample(min(a.per_class, len(group)), random_state=1)
    want = "benign" if name == "Normal Traffic" else name
    correct = 0
    for row in rows.drop(columns="Attack Type").to_dict("records"):
        r = client.post("/ingest", json={"features": row})
        r.raise_for_status()
        got = r.json()["attack_type"]
        correct += got == want
        expected_alerts += got != "benign"
    print(f"{name:<16}{len(rows):>6}{correct:>9}{len(rows) - correct:>7}")

stored = SessionLocal().query(Alert).count()
flow = test.drop(columns="Attack Type").iloc[0].to_dict()
first = client.post("/ingest", json={"features": flow}).json()
second = client.post("/ingest", json={"features": dict(sorted(flow.items()))}).json()
same = all(first[k] == second[k] for k in ("attack_type", "confidence_score", "anomaly_score"))
flow.pop(next(iter(flow)))
bad = client.post("/ingest", json={"features": flow}).status_code

print(f"\nalerts stored matches attack predictions: {stored == expected_alerts} ({stored})")
print(f"feature order makes no difference:        {same}")
print(f"missing feature rejected:                 {bad == 422} (status {bad})")
