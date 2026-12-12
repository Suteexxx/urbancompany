"""Central settings. Edit this file to change the case-study set-up."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def data_dir() -> Path:
    return Path(os.environ.get("UC_DATA_DIR", ROOT / "data"))


def raw_dir() -> Path: return data_dir() / "raw"
def processed_dir() -> Path: return data_dir() / "processed"
def manual_dir() -> Path: return data_dir() / "manual"
def golden_dir() -> Path: return data_dir() / "golden"


PRODUCT = "Urban Company"
BUSINESS_METRIC = "Repeat booking rate"
TARGET_USER = ("Satisfied light bookers (1 booking in the last 12 months) "
               "in family households")

SEED = 42
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
SAMPLE_SIZE = 600          # records sent to the LLM
MAX_PER_THREAD = 2         # at most this many records per thread
MIN_TEXT_CHARS = 30
GOLDEN_SIZE = 20

# ---- collection targets -------------------------------------------------------
# Web collection goes through Firecrawl (primary) and Tavily (backup) only.
WEB_RESULTS_PER_QUERY = 8
WEB_TARGETS = [
    {"source": "reddit", "domain": "reddit.com", "queries": [
        "urban company review experience", "urban company rebook again",
        "urban company vs local mechanic", "urban company AC service bangalore",
        "urban company salon at home mumbai", "urban company cleaning delhi",
        "urban company professional cancelled last minute",
        "urban company price increase surcharge", "instahelp urban company maid",
        "urban company hyderabad", "urban company pune", "urban company gurgaon noida"]},
    {"source": "youtube", "domain": "youtube.com", "queries": [
        "urban company honest review", "urban company AC service experience",
        "urban company vs local service"]},
    {"source": "quora", "domain": "quora.com", "queries": [
        "urban company service experience", "is urban company worth it repeat booking"]},
    {"source": "mouthshut", "domain": "mouthshut.com", "queries": ["urban company reviews"]},
    {"source": "trustpilot", "domain": "trustpilot.com", "queries": ["urban company reviews"]},
    {"source": "consumer_complaints", "domain": "consumercomplaints.in",
     "queries": ["urban company complaints"]},
    {"source": "web_other", "domain": None, "queries": [
        "why I stopped using urban company", "urban company vs local service provider India",
        "urban company professional quality inconsistent", "urban company refund rework complaint",
        "urban company same professional again booking"]},
]
# Public Urban Company investor documents (Firecrawl handles PDFs).
COMPANY_DOC_URLS = [
    "https://uc-investor-reports.s3.ap-southeast-1.amazonaws.com/Urban_Company_Shareholders'_Letter_and_Results_Q4_FY26.pdf",
    "https://uc-investor-reports.s3.ap-southeast-1.amazonaws.com/Urban_Company_Shareholders'_Letter_and_Results_Q2_FY27.pdf",
]
# Optional keyless sources (no API key needed). Remove from run.py defaults to skip.
# Verify this package id in the Play Store URL before running.
PLAY_PACKAGE = "com.urbanclap.urbanclap"
APPSTORE_SEARCH_TERM = "Urban Company"
APPSTORE_ID = None   # leave None to auto-resolve via the iTunes Search API
