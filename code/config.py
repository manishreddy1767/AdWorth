
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
CODE_DIR = ROOT_DIR / "code"

load_dotenv(ROOT_DIR / ".env")

DATASET_DIR = Path(
    os.getenv("ADWORTH_DATASET_DIR", str(ROOT_DIR / "dataset"))
).resolve()

REQUESTS_FILE = DATASET_DIR / "marketing_requests.csv"
SAMPLE_REQUESTS_FILE = DATASET_DIR / "sample_marketing_requests.csv"
SAMPLE_OUTPUT_FILE = DATASET_DIR / "sample_output.csv"

BRIEFS_DIR = DATASET_DIR / "campaign_briefs"
MEDIA_DIR = DATASET_DIR / "media"

OUTPUT_FILE = ROOT_DIR / "output.csv"
TRACE_DIR = CODE_DIR / "traces" / "scored_runs"
EVALUATION_DIR = CODE_DIR / "evaluation"

LLM_BASE_URL = os.getenv("LLM_BASE_URL")
LLM_API_KEY = os.getenv("LLM_API_KEY")
CAMPAIGN_MODEL = os.getenv("CAMPAIGN_MODEL")
EVALUATION_MODEL = os.getenv("EVALUATION_MODEL")
VISION_MODEL = os.getenv("VISION_MODEL")

MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "3"))
MAX_REPAIR_ATTEMPTS = int(os.getenv("ADWORTH_MAX_REPAIR_ATTEMPTS", "2"))
MAX_WORKERS = int(os.getenv("ADWORTH_MAX_WORKERS", "1"))

DATABASES = {
    "ads": DATASET_DIR / "ads.sqlite",
    "scopes": DATASET_DIR / "case_scopes.sqlite",
    "delivery": DATASET_DIR / "delivery_report.sqlite",
    "outcomes": DATASET_DIR / "outcome_reports.sqlite",
    "secondary": DATASET_DIR / "secondary_reports.sqlite",
    "limits": DATASET_DIR / "ad_limits.sqlite",
    "ab_tests": DATASET_DIR / "ab_tests.sqlite",
    "video_segments": DATASET_DIR / "video_segment_metrics.sqlite",
}

OUTPUT_COLUMNS = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]
