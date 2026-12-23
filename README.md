# TRACE: Behavioral Fraud Intelligence (Team TRIMITRA)

Human-in-the-loop fraud platform: behavior + graph + ML scores, ranked cases, investigator feedback.
TRACE never blocks a transaction automatically.

## Architecture
```mermaid
flowchart LR
  SIM[Simulator<br/>plays the bank's payment system] -->|each payment| RP[(Redpanda<br/>topic: transactions)]
  RP --> ING[ingest<br/>validate + save]
  RP --> SC[scorer<br/>behaviour + graph + LightGBM<br/>+ 12 legacy rules + patterns]
  ING --> PG[(PostgreSQL<br/>payments, scores, cases,<br/>decisions, patterns, audit log)]
  SC --> PG
  SC -->|new alerts| TRI[triage agent<br/>cases + fraud rings]
  TRI --> PG
  TR[trainer<br/>retrain on request / weekly<br/>+ pattern discovery agent] --> PG
  TR --> MOD[(models/<br/>one folder per version)]
  MOD --> SC
  PG --> API[FastAPI<br/>JWT roles, PII masking]
  API --> INV[investigation agent<br/>tools + citations] --> GROQ[(Groq AI)]
  API --> WEB[Next.js website<br/>for investigators]
```
Plain text version: payments -> Redpanda -> ingest + scorer -> PostgreSQL -> API -> website. The trainer writes new model
versions; the scorer switches to them by itself. TRACE never blocks a payment: investigators decide.

## Layout
```
trace/
  docker-compose.yml        everything: postgres, redpanda, migrate, ingest, scorer, trainer, api, web
  .env.example              copy to .env
  backend/app/
    simulator/              Phase 1: synthetic data, live replay, demo attacks (cli: attack / clear-demo)
    ingest/                 Phase 2: stream consumer -> Postgres (schemas in backend/alembic)
    detection/              Phase 3: profiles, graph features, LightGBM+SHAP, rules, 0-100 score;
                            tuning.py (alert threshold), trainer.py (retraining worker)
    auth/                   Phase 4: users, passwords, login tokens
    cases/                  Phase 4: groups alerts into ranked cases as they arrive
    agents/                 Phase 5: investigate.py + tools.py (investigation agent), triage.py (fraud rings),
                            patterns.py (pattern discovery agent + approved patterns as a signal)
    feedback/               Phase 6: confirmed cases become fraud labels; model version comparison
    api/                    FastAPI; privacy.py masks personal data by role
  backend/tests/            pytest (backend) + ui/ (browser tests of key screens)
  frontend/                 Next.js + Tailwind + shadcn/ui
  data/                     generated CSVs (git-ignored)
  prototype/                earlier pitch PoC (kept for reference)
```

## What was decided against the original plan, and why
- **No Neo4j:** nothing read the graph back from it; NetworkX in Python computes all graph features. Saves ~1.2 GB of memory.
- **No MLflow:** every model version is saved in its own folder in `models/` with its scorecard (`evaluation.json`) and
  settings (`metadata.json`); `python -m app.detection.cli models` compares them. One less service to run.
- **Groq instead of Anthropic** for the AI agents, because it has a free plan.
- **No Live demo page and no model page in the website** (the team's choice); demo attacks are sent from the terminal.
- **Charts are kept to the case and customer pages**; new pages use tables.

## Phase 1: run it
```
cd backend
pip install -r requirements.txt
python -m pytest -q                                   # all tests
python -m app.simulator.cli generate --out ../data    # ~10 s, 5,000 customers, 180 days
python -m app.simulator.cli replay --data ../data --sink stdout --speed 0 --limit 5
python -m app.simulator.cli replay --data ../data --sink kafka --speed 3600   # needs Phase 2 running
```
Files written to `data/`: customers, accounts, devices, merchants, transactions (what the bank sees),
ground_truth (answers, evaluation only), fraud_entities (mules, attacker devices/IPs), manifest.json.

## Phases 2 and 3: run it
First time (about 25 minutes, mostly waiting). Copy `.env.example` to `.env` first.
```
docker compose up -d --build          # databases, stream, table creation, ingest, scorer, api
cd backend
python -m app.ingest.cli load-reference --data ../data                      # customers, accounts, devices, merchants
python -m app.simulator.cli replay --data ../data --sink kafka --speed 0    # push 6 months into the stream
python -m app.ingest.cli stats                                              # repeat until transactions = 329,217 (~11 min)
python -m app.detection.cli seed-confirmations                              # fraud the bank already knows about
python -m app.detection.cli run                                             # train + score everything (~7 min)
docker compose restart scorer api                                           # pick up the new model
```
Then open http://localhost:8000/docs. After that, `docker compose up -d` alone brings everything back.
`python -m app.detection.cli report` reprints the TRACE-vs-rules scorecard.

Database tests need a separate, disposable database (the tests wipe it):
```
docker exec trace-postgres-1 psql -U trace -d trace -c "create database trace_test"
TEST_POSTGRES_URL=postgresql+psycopg://trace:trace@localhost:5432/trace_test python -m pytest -q
```
PowerShell: run `$env:TEST_POSTGRES_URL="postgresql+psycopg://trace:trace@localhost:5432/trace_test"` first, then pytest.

## Phase 4: web app
Set `JWT_SECRET` and `DEMO_PASSWORD` in `.env` first (`.env.example` explains both).
```
docker compose up -d --build
cd backend
python -m app.auth.cli seed-demo      # users: analyst, senior, admin (all use DEMO_PASSWORD)
```
Open http://localhost:3000. Every API endpoint except `/health` and login now needs a sign-in; in http://localhost:8000/docs,
call `/api/auth/login`, then paste the `access_token` into **Authorize**.
Roles are a ladder: analyst < senior investigator < admin. To work on the pages: `cd frontend && npm run dev` (stop the `web` container first).

## Phase 5 setup: AI key and live demo attacks
Get a free key at https://console.groq.com, set `GROQ_API_KEY` in `.env`, then `docker compose up -d`. Open a case and click **Ask the AI assistant**.
The report summarises evidence, innocent explanations and next steps. It only advises and cannot change a case.
Case evidence is sent to Groq without the customer's name or phone number. Very large cases are shortened to their riskiest alerts. Everything else works without a key.

### Live demo

Send a new fraud attack while the website is open. It goes through Redpanda, gets scored, and the new case appears on the
website within a few seconds.
```
docker compose exec api python -m app.simulator.cli attack                       # account takeover
docker compose exec api python -m app.simulator.cli attack --kind card_testing
docker compose exec api python -m app.simulator.cli attack --kind normal         # everyday payment, no alert
docker compose exec api python -m app.simulator.cli clear-demo                   # remove them all again
```

## Phase 5: the three AI agents
- **Investigation agent** (case page, "Ask the AI assistant"): the AI picks which tools to use (case alerts, customer
  profile, payment history, network, similar past cases, legacy rule hits). TRACE runs them and the AI writes a report in
  which every evidence point names the tool it came from. Made-up transaction ids or tools are removed. Needs `GROQ_API_KEY`.
- **Triage agent** (automatic): cases of different customers whose payments used the same device or IP address are linked
  into one fraud ring. Rings rank higher; the case page lists the other cases in the ring. Cases > "Fraud rings only".
- **Pattern discovery agent** (Patterns page, and after every retraining): groups suspicious payments that no known fraud
  type explains (HDBSCAN clustering) into "emerging pattern" cards. With a Groq key the AI writes each card's title from
  counted facts only. `python -m app.detection.cli patterns` runs it from the terminal.

## Phase 6: learn from decisions
- **Decisions become labels:** confirming a case labels its alerted payments as fraud.
- **Retraining:** admin > Settings > "Retrain now", or turn on weekly retraining. The `trainer` container trains a new
  version (about 7 minutes), saves it in `models/`, then looks for new patterns. The scorer switches to it by itself.
  New models score new payments; past alerts and cases stay as they were. From the terminal: `python -m app.detection.cli run`.
- **Threshold tuning:** admin > Settings shows alerts, fraud caught and false alerts for every threshold from 40 to 90,
  and sets the one in use (default 60). Applies to new payments within about 10 seconds.
- **Approved patterns become signals:** a senior investigator approves a pattern; new payments that look like it
  (and are already at least medium risk) get +20 risk and the reason "Looks like approved emerging pattern #N".
- **Rules gap page:** confirmed fraud caught by TRACE but missed by the rules, and the other way round, plus how
  often each of the 12 rules is right.
- Labels count for training only if the alerts are before 29 September 2026 (later data is kept for testing).

## Phase 7: production hardening
- **Audit log** (admin > Activity log): every decision, AI report, pattern decision, settings change, retraining and demo attack.
- **PII masking by role:** analysts see phone numbers as `XXXXXX1234` and no income; senior investigators and admins see
  everything. Done in the API, so hidden values never reach an analyst's browser. The AI never gets names or phone numbers.
- **Roles:** analyst (investigate, decide open cases), senior investigator (+ close escalated cases, approve patterns,
  see personal data), admin (+ settings, retraining, users, activity log).
- **Tests:** backend `pytest` (91 tests, see Phases 2 and 3); browser tests of key screens in `backend/tests/ui`
  (run with TRACE running: `TRACE_UI_URL=http://localhost:3000 python -m pytest tests/ui`, needs `pip install playwright pytest-playwright`).

## Demo script (about 8 minutes)
1. `docker compose up -d`, open http://localhost:3000, sign in as `analyst`.
2. **Overview:** alerts, open cases, investigation numbers. **Live feed:** every payment being scored.
3. **Cases:** riskiest first; open a case with a purple "Ring of N" badge. Show reasons, the network picture and the ring.
4. **AI report:** click "Ask the AI assistant". Point out the tool tags on each evidence point.
5. **Decide:** dismiss without a note (refused), then escalate with a note.
6. In a terminal: `docker compose exec api python -m app.simulator.cli attack`. A new-case notice appears within seconds.
7. Sign in as `senior`: **Patterns** > open a card > approve it. Show the phone number is now visible on the customer page.
8. **Rules gap:** TRACE caught 1,173 confirmed frauds the rules missed; the rules caught 8 TRACE missed.
9. Sign in as `admin`: **Settings** (threshold table, Retrain now) and **Activity log** (everything just done).
10. Clean up: `docker compose exec api python -m app.simulator.cli clear-demo`.

## How detection works
| Step | File | In plain words |
|---|---|---|
| Features | `detection/features.py` | 47 measurements per transaction, each compared with what was known *before* it happened |
| Graph refresh | `detection/graph_snapshot.py` | weekly: communities and PageRank over accounts, devices and IPs |
| Behaviour score | `scoring.py` (Isolation Forest) | how rare is this, compared with normal activity? |
| Graph score | `scoring.py` (points) | does this touch confirmed fraud or shared devices? |
| Model score | `scoring.py` (LightGBM) | does this look like fraud confirmed in the past? |
| Risk score | `scoring.py` | weighted blend, 0-100; 60 and above is an alert |
| Reasons | `reasons.py` | network facts first, then SHAP contributions, in plain English |
| Legacy rules | `rules.py` | 12 fixed-threshold rules, run beside TRACE |
| Scorecard | `evaluate.py` | TRACE vs rules on a period neither has seen |
| Live scoring | `live.py` | the same engine, fed by the stream |

What keeps the numbers honest:
- **No peeking.** Every transaction is measured before it is learned from. Training stops at a fixed date; the scorecard uses only later data.
- **No answer key.** Detection sees only the `fraud_confirmations` table: 85% of fraud, reported 3-14 days late. The `truth` schema is read only to create that simulated history and to mark the scorecard.
- **Known limits.** The data is synthetic and easier than real life: no honest customers share a device or IP, so shared-device signals look stronger here than they would in a bank.
  The final test period has no mule-ring activity; the early backtest covers it. Scores for dates before the test period include data the model was trained on.
