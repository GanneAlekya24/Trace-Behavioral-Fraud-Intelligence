"""TRACE PoC: behavioral + graph fraud scoring on SYNTHETIC data (pipeline test only)."""
import json, random, numpy as np, pandas as pd
from sklearn.ensemble import IsolationForest
random.seed(7); np.random.seed(7)

# 1. Synthetic data: 400 customers, normal small domestic spend on own device
rows, T0 = [], 0
accts = [f"AC{i:04d}" for i in range(400)]
dev = {a: f"DV{i:04d}" for i, a in enumerate(accts)}
base = {a: np.random.lognormal(6.0, .5) for a in accts}   # typical amount
for a in accts:
    for _ in range(random.randint(8, 16)):
        rows.append(dict(acct=a, t=random.uniform(0, 720), amt=np.random.lognormal(np.log(base[a]), .4),
                         dev=dev[a], intl=int(random.random() < .02), rcpt=f"R{random.randint(0,300):04d}", fraud=0))
# 2. Inject 3 fraud rings: mule recipients shared, new shared devices, high-value intl bursts
for r in range(3):
    mules, rdev = [f"MULE{r}{k}" for k in range(2)], f"RINGDEV{r}"
    for a in random.sample(accts, 6):
        t = random.uniform(500, 700)
        for k in range(random.randint(2, 4)):
            rows.append(dict(acct=a, t=t + k * .2, amt=base[a] * random.uniform(8, 20), dev=rdev,
                             intl=1, rcpt=random.choice(mules), fraud=1))
# a few benign look-alikes (big legit purchase) to create realistic false positives
for a in random.sample(accts, 15):
    rows.append(dict(acct=a, t=random.uniform(300, 700), amt=base[a] * random.uniform(6, 12),
                     dev=dev[a], intl=0, rcpt=f"R{random.randint(0,300):04d}", fraud=0))
df = pd.DataFrame(rows).sort_values("t").reset_index(drop=True)

# 3. Behavioral features
g = df.groupby("acct")["amt"]
df["amt_ratio"] = df.amt / g.transform("median")
df["new_dev"] = (df.dev != df.acct.map(dev)).astype(int)
df["velocity"] = df.apply(lambda r: ((df.acct == r.acct) & (abs(df.t - r.t) < 1)).sum(), axis=1)

# 4. Graph features: accounts connected via shared device / recipient (entity links)
df["rcpt_accts"] = df.groupby("rcpt")["acct"].transform("nunique")
df["dev_accts"] = df.groupby("dev")["acct"].transform("nunique")
df["link_score"] = ((df.rcpt_accts - 1).clip(0, 5) + (df.dev_accts - 1).clip(0, 5)) / 10

# 5. Score: anomaly (IsolationForest) blended with graph links
F = ["amt_ratio", "new_dev", "intl", "velocity", "link_score"]
iso = IsolationForest(n_estimators=200, contamination=.05, random_state=7).fit(df[F])
a = -iso.score_samples(df[F]); a = (a - a.min()) / (a.max() - a.min())
df["score"] = (.6 * a + .4 * df.link_score / df.link_score.max()).round(3)

# 6. Reason codes (explainability)
def reasons(r):
    out = []
    if r.amt_ratio > 5: out.append(f"Amount {r.amt_ratio:.0f}x customer's typical spend")
    if r.new_dev: out.append("New / unrecognised device")
    if r.intl: out.append("International transfer")
    if r.velocity >= 3: out.append(f"{int(r.velocity)} transactions within 1 hour")
    if r.rcpt_accts > 1: out.append(f"Recipient shared by {int(r.rcpt_accts)} accounts")
    if r.dev_accts > 1: out.append(f"Device shared by {int(r.dev_accts)} accounts")
    return out or ["Low-signal anomaly"]
df["reasons"] = df.apply(reasons, axis=1)

# 7. Validation metrics (precision@K, FPR, analyst-time proxy)
rk = df.sort_values("score", ascending=False).reset_index(drop=True)
n_f = int(df.fraud.sum()); K = 25
p_at_k = rk.head(K).fraud.mean()
thr = rk.score.iloc[K - 1]; flagged = df[df.score >= thr]
fpr = ((flagged.fraud == 0).sum()) / (df.fraud == 0).sum()
metrics = dict(transactions=len(df), fraud_txns=n_f, k=K, precision_at_k=round(p_at_k, 3),
               recall_at_k=round(rk.head(K).fraud.sum() / n_f, 3), false_positive_rate=round(fpr, 4),
               review_reduction=f"{(1 - K / len(df)) * 100:.1f}% of txns need no review")
cases = [dict(rank=i + 1, acct=r.acct, device=r.dev, recipient=r.rcpt, amount=round(r.amt),
              score=r.score, reasons=r.reasons, label="fraud" if r.fraud else "legit")
         for i, r in rk.head(40).iterrows()]
json.dump(dict(metrics=metrics, cases=cases), open("cases.json", "w"), indent=1)
print(json.dumps(metrics, indent=1))
