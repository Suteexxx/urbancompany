"""One entry point for the whole pipeline.
  python run.py collect [web company-docs playstore appstore manual] [--max-queries 5]
  python run.py filter
  python run.py label [--sample-size 300] [--limit 50] [--workers 3] [--model llama-3.3-70b-versatile]
  python run.py golden-export
  python run.py golden-score [path/to/filled.csv]"""
import argparse
import sys

from dotenv_loader import load_env

load_env()


def need_keys(names, any_of=False):
    """Print a clear message and return False if required keys are missing."""
    from engine.keys import get_secret
    have = {n: bool(get_secret(n)) for n in names}
    ok = any(have.values()) if any_of else all(have.values())
    if not ok:
        missing = [n for n, h in have.items() if not h]
        print(f"\n!! Missing key(s): {', '.join(missing)}\n"
              "   Open the .env file in this folder and paste the key right after the '=' "
              "(no spaces, no quotes).\n   Then run:  python run.py diagnose")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["collect", "filter", "label", "golden-export", "golden-score", "diagnose"])
    ap.add_argument("rest", nargs="*")
    ap.add_argument("--sample-size", type=int)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--max-queries", type=int)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--model")
    a = ap.parse_args()
    import config
    if a.step == "collect":
        wanted = a.rest or ["web", "company-docs", "playstore", "appstore", "manual"]
        for s in wanted:
            print(f"== collecting {s}")
            try:
                if s in ("web", "company-docs"):
                    if not need_keys(["FIRECRAWL_API_KEY", "TAVILY_API_KEY"], any_of=True):
                        continue
                    from engine import web
                    if s == "web":
                        web.collect(max_queries=a.max_queries)
                    else:
                        web.collect_company_docs_web()
                elif s == "playstore":
                    from engine import collect_playstore as m; m.collect()
                elif s == "appstore":
                    from engine import collect_appstore as m; m.collect()
                elif s == "manual":
                    from engine import collect_manual as m; m.collect_forum_csv(); m.collect_company_docs()
            except Exception as e:     # one failing source must not stop the rest
                print(f"   !! {s} failed: {e}")
    elif a.step == "diagnose":
        from engine import diagnose; diagnose.run()
    elif a.step == "filter":
        from engine import filter_records
        if not filter_records.load_raw():
            print("No raw data found in data/raw/. Run:  python run.py collect web --max-queries 3")
            return 1
        filter_records.run()
    elif a.step == "label":
        if not need_keys(["GROQ_API_KEY"]):
            return 1
        from engine import label; label.run(a.sample_size or config.SAMPLE_SIZE, a.limit, workers=a.workers, model=a.model)
    elif a.step == "golden-export":
        from engine import golden; golden.export_golden()
    elif a.step == "golden-score":
        from engine import golden
        res = golden.score_golden(a.rest[0] if a.rest else None)
        print(f"overall agreement {res['overall_agreement']:.0%} on {res['records_scored']} records")


if __name__ == "__main__":
    sys.exit(main())
