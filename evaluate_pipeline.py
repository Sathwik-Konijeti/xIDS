"""End-to-end xIDS evaluation. Run from the repo root. Does not modify any model file.

    python evaluate_pipeline.py                  # validation set only
    python evaluate_pipeline.py --test           # run once, after choices are frozen
"""
import argparse

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import classification_report, f1_score
from sklearn.model_selection import train_test_split

NORMAL = "Normal Traffic"

p = argparse.ArgumentParser()
p.add_argument("--data", default="data/cicids2017_cleaned.csv")
p.add_argument("--models", default="backend/models")
p.add_argument("--fpr", type=float, default=0.01, help="target false-positive rate for Isolation Forest")
p.add_argument("--test", action="store_true", help="also score the held-out test set")
p.add_argument("--skip-check", action="store_true", help="skip the training-split match check")
a = p.parse_args()

scaler = joblib.load(f"{a.models}/scaler.pkl")
iso = joblib.load(f"{a.models}/isolation_forest.pkl")
xgb = joblib.load(f"{a.models}/xgb_model.pkl")
le = joblib.load(f"{a.models}/label_encoder.pkl")
features = list(scaler.feature_names_in_)

df = pd.read_csv(a.data)
X = df[features]  # enforces the training feature order
y = df["Attack Type"].to_numpy()
codes = le.transform(y)

# same splits as the notebook
X_tv, X_test, y_tv, y_test, c_tv, _ = train_test_split(
    X, y, codes, test_size=0.2, random_state=42, stratify=codes)
X_train, X_val, y_train, y_val = train_test_split(
    X_tv, y_tv, test_size=0.2, random_state=42, stratify=c_tv)

if not a.skip_check and not np.allclose(X_train.mean().to_numpy(), scaler.mean_, rtol=1e-6):
    raise SystemExit("Training split does not match the saved scaler (different CSV or row order). "
                     "Results would be contaminated; stopping.")


def predict(frame):
    z = scaler.transform(frame)
    cls = le.inverse_transform(xgb.predict(z))
    return cls, iso.score_samples(z)  # lower score = more anomalous


val_cls, val_score = predict(X_val)
# threshold comes from VALIDATION benign flows only
threshold = np.quantile(val_score[y_val == NORMAL], a.fpr)


def report(name, truth, cls, score):
    attack = truth != NORMAL
    old_flag = score < iso.offset_
    new_flag = score < threshold
    old = np.where(old_flag, cls, NORMAL)

    print(f"\n{'=' * 20} {name} {'=' * 20}")
    for label, pred in [("OLD: Isolation Forest gates XGBoost", old),
                        ("NEW: XGBoost on every flow", cls)]:
        alerts = pred != NORMAL
        print(f"\n--- {label}")
        print(f"macro F1:            {f1_score(truth, pred, average='macro'):.4f}")
        print(f"attacks detected:    {alerts[attack].mean():.4f}")
        print(f"benign false alarms: {alerts[~attack].mean():.4%} ({alerts[~attack].sum()} flows)")
        print(classification_report(truth, pred, digits=4, zero_division=0))

    low = new_flag & (cls == NORMAL)
    print(f"--- Anomaly queue (threshold {threshold:.4f}, target FPR {a.fpr:.2%})")
    print(f"benign flows above threshold:     {new_flag[~attack].mean():.4%}")
    print(f"attacks flagged by Forest alone:  {new_flag[attack].mean():.4f}")
    print(f"low-priority queue size:          {low.sum()}")
    print(f"missed attacks rescued by queue:  {(low & attack).sum()} of {((cls == NORMAL) & attack).sum()}")
    print(f"old default threshold benign FPR: {old_flag[~attack].mean():.4%}")


report("VALIDATION", y_val, val_cls, val_score)
if a.test:
    report("TEST", y_test, *predict(X_test))

# exact-duplicate leakage check (model features only)
hashes = pd.util.hash_pandas_object(X, index=False)
train_h = set(hashes.loc[X_train.index])
print("\nExact feature duplicates shared with training:")
for name, part in [("validation", X_val), ("test", X_test)]:
    print(f"  {name}: {hashes.loc[part.index].isin(train_h).mean():.4%}")
