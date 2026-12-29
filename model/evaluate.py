"""Walk-forward evaluation of the draft win-probability model on 2026 games.

For each month of 2026, train on all earlier games and predict that month.
Compares: blue-side base rate, team strength only (Elo), draft only, and Elo + draft.
"""
from __future__ import annotations

import json
import pathlib

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from features import build

DRAFT = ["champ_strength_diff", "pocket_diff"]
MODELS = {
    "elo_only": ["elo_diff"],
    "draft_only": DRAFT,
    "elo_plus_draft": ["elo_diff"] + DRAFT,
}


def fit(train, cols):
    m = make_pipeline(StandardScaler(), LogisticRegression(C=0.05, max_iter=1000))
    m.fit(train[cols], train["blue_won"])
    return m


def walk_forward(df):
    test_months = sorted(df.loc[df.scheduled_start >= "2026-01-01", "scheduled_start"].dt.to_period("M").unique())
    out = []
    for month in test_months:
        start = month.to_timestamp()
        end = (month + 1).to_timestamp()
        train = df[df.scheduled_start < start]
        test = df[(df.scheduled_start >= start) & (df.scheduled_start < end)].copy()
        test["p_base"] = train["blue_won"].mean()
        for name, cols in MODELS.items():
            test[f"p_{name}"] = fit(train, cols).predict_proba(test[cols])[:, 1]
        out.append(test)
    return pd.concat(out)


def metrics(y, p):
    return {"accuracy": float(np.mean((p > 0.5) == y)), "log_loss": float(log_loss(y, p, labels=[0, 1])),
            "brier": float(brier_score_loss(y, p)), "auc": float(roc_auc_score(y, p)) if p.std() > 0 else 0.5}


def bootstrap_acc(y, p, n=2000, seed=7):
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(y), (n, len(y)))
    accs = ((p[idx] > 0.5) == y[idx]).mean(axis=1)
    return [float(np.percentile(accs, 2.5)), float(np.percentile(accs, 97.5))]


def calibration(y, p, bins=(0, .35, .45, .55, .65, 1.0)):
    rows = []
    for lo, hi in zip(bins[:-1], bins[1:]):
        m = (p >= lo) & (p < hi)
        if m.sum():
            rows.append({"bin": f"{lo:.2f}-{hi:.2f}", "games": int(m.sum()),
                         "predicted": round(float(p[m].mean()), 3), "actual": round(float(y[m].mean()), 3)})
    return rows


if __name__ == "__main__":
    df = build()
    preds = walk_forward(df)
    y = preds["blue_won"].to_numpy()
    report = {"test_games": int(len(preds)), "blue_win_rate_2026": round(float(y.mean()), 3), "models": {}}
    for name in ["base"] + list(MODELS):
        p = preds[f"p_{name}"].to_numpy()
        r = metrics(y, p)
        r["accuracy_95ci"] = bootstrap_acc(y, p)
        report["models"][name] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()}
    report["calibration_elo_plus_draft"] = calibration(y, preds["p_elo_plus_draft"].to_numpy())

    # Final model on all data: coefficients (per 1 standard deviation of each feature)
    final = fit(df, MODELS["elo_plus_draft"])
    lr = final.named_steps["logisticregression"]
    report["coefficients_per_sd"] = dict(zip(MODELS["elo_plus_draft"], [round(float(c), 3) for c in lr.coef_[0]]))
    report["intercept"] = round(float(lr.intercept_[0]), 3)
    print(json.dumps(report, indent=2))
    pathlib.Path(__file__).with_name("report.json").write_text(json.dumps(report, indent=2))
