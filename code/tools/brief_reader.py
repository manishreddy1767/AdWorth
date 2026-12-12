
import re
from pathlib import Path

from config import DATASET_DIR
from schemas.evidence import CampaignBrief


class BriefReader:
    def __init__(self, briefs_dir: Path | None = None):
        self.briefs_dir = (
            Path(briefs_dir)
            if briefs_dir is not None
            else Path(DATASET_DIR) / "campaign_briefs"
        )

        self.briefs: dict[str, CampaignBrief] = {}
        self._load_briefs()

    def _load_briefs(self):
        if not self.briefs_dir.is_dir():
            raise FileNotFoundError(self.briefs_dir)

        for path in sorted(self.briefs_dir.glob("*.md")):
            content = path.read_text(encoding="utf-8-sig")

            match = re.search(
                r"\b(campaign_\d+)\b",
                content,
            )

            if not match:
                raise ValueError(
                    f"Campaign ID missing in {path.name}"
                )

            campaign_id = match.group(1)

            if campaign_id in self.briefs:
                raise ValueError(
                    f"Duplicate campaign brief: {campaign_id}"
                )

            self.briefs[campaign_id] = CampaignBrief(
                campaign_id=campaign_id,
                filename=path.name,
                content=content,
            )

    def get(self, campaign_id: str) -> CampaignBrief:
        if campaign_id not in self.briefs:
            raise KeyError(
                f"Campaign brief not found: {campaign_id}"
            )

        return self.briefs[campaign_id]

    def count(self) -> int:
        return len(self.briefs)
