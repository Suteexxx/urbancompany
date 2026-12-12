# Urban Company repeat-booking discovery engine

An AI-assisted research pipeline + Streamlit dashboard. **Code does all counting;
the AI only labels single records and summarises evidence it is given.**

Business metric: repeat booking rate · Target user: satisfied light bookers
(1 booking in 12 months) in family households (edit in `config.py`).

## 0. One-time setup (Mac)
```bash
cd uc-discovery-engine
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # then open .env and paste your keys
python -m pytest -q             # all tests should pass
```
Keys you need (free tiers are enough to start):
| Key | Where | Used for |
|---|---|---|
| GROQ_API_KEY | console.groq.com | labelling + "Ask the engine" |
| FIRECRAWL_API_KEY | firecrawl.dev | primary web collection (search + scrape) |
| TAVILY_API_KEY | tavily.com | automatic backup if Firecrawl fails, is out of credits, or returns nothing |
Play Store / App Store collectors are optional and need no key.

## 1. Collect (Firecrawl first, Tavily as backup)
```bash
python run.py collect web --max-queries 3    # SMALL test first: watch credits and yield
python run.py collect                        # everything: web, company-docs, playstore, appstore, manual
python run.py collect web company-docs       # only Firecrawl/Tavily sources
```
Each query prints which provider answered, e.g. `firecrawl | 8 pages -> 41 chunks`.
The same log is shown in the dashboard (*Quality and evals*), so you can see honestly which sites
returned evidence. Targets (Reddit, Quora, MouthShut, Trustpilot, consumer-complaint sites,
YouTube pages, open web) are in `WEB_TARGETS` in `config.py`.
* Only public pages are fetched, through the providers' official APIs. Nothing logs in anywhere.
  Check each site's terms for your use. YouTube **comments** often do not render in scraped pages,
  and Reddit may return fewer comments than the site shows; expect uneven yield by site.
* A page is split into ~350-900 character **evidence chunks**; a chunk counts as "about Urban
  Company" if it, or its page title/body, names Urban Company.
* **Shareholder letters / transcripts**: `COMPANY_DOC_URLS` in `config.py` (Firecrawl reads the PDFs).
  You can also drop files into `data/manual/company_docs/`. Used only for triangulation.
* **Trustpilot / forums that block scraping**: put copies you may use in `data/manual/forums.csv`
  (`text,source,date,url,rating,thread_id`).

## 2. Filter, then label
```bash
python run.py filter                 # prints counts per source at every step
python run.py label --limit 20       # dry run on 20 records, check cost and output
python run.py label                  # full sample (default 600); safe to re-run, it resumes
```

## 3. Golden set (human check of the AI)
```bash
python run.py golden-export          # writes data/golden/golden_blind.csv (no AI labels inside)
# fill the empty field columns by hand using the codebook, WITHOUT looking at labels.jsonl
python run.py golden-score
```

## Troubleshooting
```bash
python run.py diagnose     # tests every key with one tiny call and prints the exact error
```
* `Missing key(s)` -> open `.env`, paste the key right after `=` (no spaces/quotes). Make sure the file is named exactly `.env`.
* `0 pages` for every query -> run `diagnose`; usually a key is missing/wrong or out of credits.
* Labelling slow -> `python run.py label --sample-size 250` (resumes), or add `--model llama-3.3-70b-versatile`, or `--workers 3` on a paid tier. Rate-limit waits are shown in the progress line and never lose a record.

## 4. Dashboard
```bash
streamlit run app.py
```

## 5. Deploy publicly (Streamlit Community Cloud)
```bash
git init && git add . && git commit -m "UC discovery engine"
# create an empty repo on github.com, then:
git branch -M main
git remote add origin https://github.com/<you>/uc-discovery-engine.git
git push -u origin main
```
Then share.streamlit.io -> New app -> pick the repo, main file `app.py`.
In **App settings > Secrets** paste `GROQ_API_KEY = "..."` (only needed for "Ask the engine").
`data/processed/` IS committed so the deployed app never re-collects.
`data/raw/`, `.env` and `.streamlit/secrets.toml` are git-ignored.

## How the two biases are handled
* **Unhappy people post more**: Play reviews are pulled per star; sampling is balanced across
  source x star bucket; records are re-weighted to the app's public star histogram (all raters)
  or by a manual discount; the ranking is re-run under five assumptions.
* **Silent leavers leave no trace**: cannot be counted, so the app reports the voice of people
  who did lapse, the share with no history signal, and an optional calibration against a
  company-reported non-repeat share you enter from a shareholder letter.
