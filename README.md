README
 · MD
# Urban Company repeat-booking discovery engine
 
An AI-assisted research pipeline and Streamlit dashboard that reads public customer feedback about Urban Company, labels it with a fixed codebook, and ranks opportunities that could raise the **repeat booking rate**.
 
**Core rule: code does all counting; the AI only labels one record at a time.** Every AI label must pass quality gates in code before it is counted.
 
- Business metric: repeat booking rate
- Target user: satisfied light bookers (1 booking in the last 12 months) in family households
- Research questions (Q1-Q8): what customers expect after a booking, how they decide a service is needed, who they turn to next, why they rebook or stop, what they do outside the app, what separates returners from leavers, how segments differ, and what needs go unmet.
 
> Research tool, not investment advice. Quotes are unverified claims from public posts.
 
---
 
## Architecture
 
```mermaid
flowchart TD
    subgraph S["1. Sources (public pages and endpoints only)"]
        W["Web pages: Reddit, Quora, MouthShut, Trustpilot, complaint sites, YouTube pages"]
        P["Google Play reviews"]
        A["App Store reviews"]
        M["Manual CSV and company PDFs"]
    end
 
    W -->|Firecrawl API| F{"Firecrawl OK?"}
    F -- yes --> RAW
    F -- "error, no credits, or empty" --> T["Tavily API (backup)"] --> RAW
    P --> RAW
    A --> RAW
    M --> RAW
 
    RAW[("data/raw/*.jsonl")] --> FIL["2. Filter: dedupe, about Urban Company, experience signal, min length"]
    FIL --> FJ[("data/processed/filtered.jsonl")]
    FJ --> SAM["3. Stratified sample: fixed seed, max 2 per thread, source x star bucket"]
    SAM --> LLM["4. AI labelling: Groq gpt-oss-120b, one record at a time"]
    LLM --> G{"5. Quality gates in code"}
    G -- pass --> LAB[("labels.jsonl")]
    G -- "fail: one retry" --> LLM
    G -- "fail twice" --> EXC[("exclusions.jsonl")]
    LAB --> AN["6. Analysis in pandas: counts, comparisons, scores, bootstrap"]
    AN --> APP["7. Streamlit dashboard (reads data/processed only)"]
    GOLD["Golden set: 20 hand-labelled records"] -. "checks the AI" .-> LAB
    DOCS["Shareholder letters and transcripts"] -. "triangulation only" .-> APPflowchart TD
    subgraph S["1. Sources (public pages and endpoints only)"]
        W["Web pages: Reddit, Quora, MouthShut, Trustpilot, complaint sites, YouTube pages"]
        P["Google Play reviews"]
        A["App Store reviews"]
        M["Manual CSV and company PDFs"]
    end

    W -->|Firecrawl API| F{"Firecrawl OK?"}
    F -- yes --> RAW
    F -- "error, no credits, or empty" --> T["Tavily API (backup)"] --> RAW
    P --> RAW
    A --> RAW
    M --> RAW

    RAW[("data/raw/*.jsonl")] --> FIL["2. Filter: dedupe, about Urban Company, experience signal, min length"]
    FIL --> FJ[("data/processed/filtered.jsonl")]
    FJ --> SAM["3. Stratified sample: fixed seed, max 2 per thread, source x star bucket"]
    SAM --> LLM["4. AI labelling: Groq gpt-oss-120b, one record at a time"]
    LLM --> G{"5. Quality gates in code"}
    G -- pass --> LAB[("labels.jsonl")]
    G -- "fail: one retry" --> LLM
    G -- "fail twice" --> EXC[("exclusions.jsonl")]
    LAB --> AN["6. Analysis in pandas: counts, comparisons, scores, bootstrap"]
    AN --> APP["7. Streamlit dashboard (reads data/processed only)"]
    GOLD["Golden set: 20 hand-labelled records"] -. "checks the AI" .-> LAB
    DOCS["Shareholder letters and transcripts"] -. "triangulation only" .-> APP
```
 
### Layers
 
| Layer | Files | Job |
|---|---|---|
| Configuration | `config.py`, `.env` (git-ignored), `engine/keys.py` | Targets, sample size, model name; API keys come from environment or `st.secrets`, never from code |
| Collection | `engine/web.py`, `engine/collect_playstore.py`, `engine/collect_appstore.py`, `engine/collect_manual.py` | Fetch public text. Firecrawl is primary, Tavily is the automatic backup. Every query logs which provider answered |
| Filtering | `engine/filter_records.py` | Dedupe, keep posts about Urban Company that describe an experience, print counts per source at every step |
| Codebook | `codebook.py` | 15 fields, each tied to one research question, each with a closed list of allowed values |
| Labelling | `engine/label.py`, `engine/llm.py` | Stratified sample, Groq call, JSON label plus a supporting quote, one retry |
| Quality gates | `engine/gates.py` | Schema, exact-quote and logic checks on every label |
| Analysis | `engine/analysis.py` | All counts, bias weights, continuers vs at-risk, opportunity scores, bootstrap stability |
| Evaluation | `engine/golden.py` | Blind golden set and field-level AI-vs-human agreement |
| Q&A | `engine/ask.py` | Answers a question only from matched evidence, with a counts-based fallback if the AI fails |
| Dashboard | `app.py` | Eight tabs of charts and tables |
| Operations | `run.py`, `engine/diagnose.py` | One entry point; `diagnose` tests each API key |
 
### Data layout
 
| Folder | Contents | In git? |
|---|---|---|
| `data/raw/` | Collected records as JSONL, plus `web_log.json` | No |
| `data/manual/` | Hand-supplied CSVs and company PDFs | No |
| `data/processed/` | `filtered.jsonl`, `labels.jsonl`, `exclusions.jsonl`, `gate_stats.json`, `funnel.json`, `web_log.json`, `play_histogram.json` | **Yes**, so the deployed app never re-collects |
| `data/golden/` | Blind golden-set CSV | Yes |
 
---
 
## How labels are made trustworthy
 
**Codebook (15 fields).** The AI may only choose values from closed lists.
 
| Research question | Fields |
|---|---|
| Q1 Expectation after booking | `post_booking_expectation` |
| Q2 Why and when a need arises | `need_trigger` |
| Q3 Who they turn to next | `turn_to_next` |
| Q4 Why rebook or stop | `rebook_driver`, `drop_trigger` |
| Q5 Behaviour outside the app | `outside_app_channel` |
| Q6 Returners vs leavers | `rebook_status`, `continuation_risk` (0-3), `journey_stage`, `customer_tenure` |
| Q7 Segments | `service_category`, `city`, `household_type`, `discovery_channel` |
| Q8 Unmet needs | `unmet_need` |
 
**Three gates on every label** (`engine/gates.py`). A failed label gets one retry with the error message, then is excluded and logged.
 
1. **Schema:** every field present, every value from the codebook, risk is an integer 0-3.
2. **Grounding:** the supporting quote must appear word for word in the record.
3. **Consistency:** six logic rules, for example a lapsed customer must have risk 2 or 3, and a customer who continued multiple times must have risk 0 or 1.
 
**Golden set.** `python run.py golden-export` draws 20 records without any AI label; you label them by hand; `python run.py golden-score` reports agreement and Cohen's kappa per field and lists every disagreement.
 
## How the opportunity score works
 
```
score = reach x closeness to stopping x first-year weight x controllability
```
 
scaled so the top opportunity = 100.
 
| Factor | Meaning | Computed as |
|---|---|---|
| Reach | how common the need is | bias-weighted share of records naming it |
| Closeness to stopping | how near those people are to leaving | mean `continuation_risk` / 3 |
| First-year weight | how early in the relationship | 1.0 first booking, 0.7 second to third, 0.3 long-term, 0.6 unclear |
| Controllability | how much the company can change it | human judgement 0-1, editable in the sidebar |
 
The ranking is stress-tested with 200 bootstrap resamples and under five bias assumptions.
 
## How the two biases are handled
 
- **Unhappy people post more.** Play Store reviews are collected per star; sampling is balanced across source and star bucket; records can be re-weighted to the app's public star histogram (all raters) or by a manual discount; the ranking is re-run under five weightings.
- **Customers who left silently leave no trace.** They cannot be counted, so the dashboard reports the share of people who describe having lapsed, the share with no booking-history signal, and an optional calibration against a company-reported non-repeat share.
 
## Dashboard tabs
 
Opportunity areas · Research questions · Continuers vs at-risk · Segments · Ask the engine · Evidence explorer · Quality and evals · How it works
 
---
 
## Tech stack
 
Python 3.11+, Streamlit, pandas, NumPy, Plotly, scikit-learn, requests · **Groq** (`openai/gpt-oss-120b`) for labelling · **Firecrawl** and **Tavily** for web collection · pytest for tests.
 
## Repository structure
 
```
urbancompany/
├── app.py                     # Streamlit dashboard
├── config.py                  # targets, sample size, model
├── codebook.py                # fixed fields and allowed values
├── run.py                     # CLI: collect, filter, label, golden-export, golden-score, diagnose
├── dotenv_loader.py           # reads .env without extra dependencies
├── requirements.txt
├── pytest.ini
├── .env.example               # key names only; the real .env is git-ignored
├── .streamlit/secrets.toml.example
├── engine/
│   ├── common.py  keys.py  llm.py  web.py
│   ├── collect_playstore.py  collect_appstore.py  collect_manual.py
│   ├── filter_records.py  label.py  gates.py
│   ├── analysis.py  golden.py  ask.py  diagnose.py
├── tests/                     # gates, scoring, pipeline, web fallback, app
└── data/
    ├── raw/        (ignored)
    ├── manual/     (ignored)
    ├── processed/  (committed: the dashboard reads this)
    └── golden/
```
 
## Run locally
 
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # add GROQ_API_KEY, FIRECRAWL_API_KEY, TAVILY_API_KEY
python run.py diagnose          # tests every key
python run.py collect web --max-queries 3
python run.py filter
python run.py label --sample-size 250
streamlit run app.py
```
 
## Deploy (Streamlit Community Cloud, free)
 
1. Push this repo to GitHub.
2. Go to share.streamlit.io, sign in with GitHub, choose **New app**.
3. Repository `urbancompany`, branch `main`, main file `app.py`.
4. In **Advanced settings > Secrets** add `GROQ_API_KEY = "..."` (used only by "Ask the engine").
5. Deploy. The app reads the committed `data/processed/` files and never re-collects.
 
## Security
 
- `.env` and `.streamlit/secrets.toml` are git-ignored. Keys are read from environment variables or `st.secrets`.
- Only public pages are fetched. Nothing logs in to any site, and no author names or account data are stored.
 
## Limitations
 
- Public posts over-represent complaints; silent lapsers are invisible.
- Segment fields (city, household type) are often not stated, so segment splits are directional.
- All labels come from one model; the golden set measures how far to trust them.
- Controllability is a judgement call and moves the ranking.
- User claims about prices, no-shows and refunds are unverified.
