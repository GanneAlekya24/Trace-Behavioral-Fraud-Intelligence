# TRACE: submission guide (Team Trimitra)

## 1. Run it
```
pip install pandas numpy scikit-learn
python trace_poc.py        # writes cases.json + prints metrics
```
Open `trace_dashboard.html` (or the published link) to review ranked cases.

## 2. Architecture (matches slide 2)
| Stage | In the PoC |
|---|---|
| Data inputs | Synthetic transactions: account, device, recipient, amount, time |
| Features | Amount vs customer median, new device, international flag, 1-hour velocity |
| Graph signals | Accounts sharing a recipient or device (entity links) |
| Detection | IsolationForest anomaly score (60%) + link score (40%) |
| Case agent | Rank cases, attach reason codes and linked entities |
| Analyst + feedback | Dashboard Confirm / Dismiss (feedback stored in session only) |

## 3. Honest results (say this out loud)
Precision@25 = 100%, FPR = 0%, recall@25 = 50% on **synthetic** data with 3 injected rings.
This proves the pipeline works, **not** real-world accuracy. Real validation needs labelled bank data in a shadow-mode pilot.

## 4. 3-minute demo script
1. (20s) Problem: each transaction looks normal; the risk is in behavior + links.
2. (30s) Run `python trace_poc.py`; show the metrics.
3. (60s) Dashboard: open case 1. Point to the reason codes (amount multiple, new device, shared recipient) and linked entities.
4. (30s) Click Confirm: "analyst decisions feed back into thresholds."
5. (30s) Guardrails: read-only, human approval, audit trail. Close with the 4-phase rollout.

## 5. Likely judge questions
- **Why not just rules?** Rules miss new patterns; graph links catch coordinated rings.
- **Explainability?** Every alert has reason codes from the same features the model uses.
- **Real data?** Pilot in shadow mode; measure precision@K, FPR, investigation time, analyst agreement.
- **Limits?** Synthetic data, simple blend of scores; next step is a graph model (e.g., GNN) and real feedback retraining.

## 6. Next 24-hour upgrades (priority order)
1. Persist analyst feedback and retrain weights.
2. Add a network graph visual of linked accounts.
3. Swap in a public dataset (e.g., IEEE-CIS / PaySim) for credibility.
