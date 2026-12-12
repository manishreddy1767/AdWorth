
import base64
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

import cv2
from PIL import Image

from config import DATASET_DIR
from schemas.evidence import EvidenceBundle


@dataclass
class VisualFrame:
    timestamp_ms: int | None
    image_data_url: str


@dataclass
class CreativeAsset:
    ad_id: str
    ad_source: str
    brand: str

    ad_copy: str
    cta: str

    media_type: str = "text"
    media_path: str | None = None

    duration_ms: int | None = None

    frames: list[VisualFrame] = field(default_factory=list)
    segments: list[dict] = field(default_factory=list)

    warnings: list[str] = field(default_factory=list)


class CreativeInspector:

    IMAGE_EXTENSIONS = {
        ".jpg", ".jpeg", ".png", ".webp"
    }

    VIDEO_EXTENSIONS = {
        ".mp4", ".mov", ".avi", ".webm"
    }

    def __init__(
        self,
        dataset_dir=DATASET_DIR,
        image_size=768,
        max_frames=12,
    ):

        self.dataset_dir = Path(dataset_dir).resolve()
        self.image_size = image_size
        self.max_frames = max_frames

    def resolve_media(self, media_path):

        if not media_path:
            return None

        relative = Path(media_path)

        if relative.parts and relative.parts[0] == "dataset":
            relative = Path(*relative.parts[1:])

        candidates = [
            self.dataset_dir / relative,
            self.dataset_dir / "media" / relative,
        ]

        for candidate in candidates:

            path = candidate.resolve()

            if not path.is_relative_to(self.dataset_dir):
                continue

            if path.is_file():
                return path

        return None

    def encode_image(self, image):

        image = image.convert("RGB")

        image.thumbnail(
            (self.image_size, self.image_size)
        )

        buffer = BytesIO()

        image.save(
            buffer,
            format="JPEG",
            quality=85,
        )

        encoded = base64.b64encode(
            buffer.getvalue()
        ).decode("ascii")

        return "data:image/jpeg;base64," + encoded

    def inspect_image(self, path):

        with Image.open(path) as image:

            return VisualFrame(
                timestamp_ms=None,
                image_data_url=self.encode_image(image),
            )

    def inspect_video(self, path, segments):

        capture = cv2.VideoCapture(str(path))

        try:

            if not capture.isOpened():
                raise ValueError("Unable to open video")

            fps = capture.get(cv2.CAP_PROP_FPS)

            frame_count = int(
                capture.get(cv2.CAP_PROP_FRAME_COUNT)
            )

            if fps <= 0 or frame_count <= 0:
                raise ValueError("Invalid video metadata")

            duration_ms = int(
                frame_count / fps * 1000
            )

            last_frame_ms = int(
                (frame_count - 1) / fps * 1000
            )

            timestamps = [
                0,
                1000,
                3000,
                last_frame_ms,
            ]

            # Prioritize reported engagement windows.
            ranked_segments = sorted(
                segments,
                key=lambda segment: (
                    segment["dropoff_pct"] or 0
                ),
                reverse=True,
            )

            for segment in ranked_segments:

                start = segment["segment_start_ms"]
                end = segment["segment_end_ms"]

                timestamps.extend([
                    start,
                    (start + end) // 2,
                    end,
                ])

            # Add evenly distributed video coverage.
            for index in range(self.max_frames):

                timestamps.append(
                    int(
                        last_frame_ms * index
                        / max(1, self.max_frames - 1)
                    )
                )

            timestamps = list(dict.fromkeys(
                min(last_frame_ms, max(0, value))
                for value in timestamps
            ))

            timestamps = sorted(
                timestamps[:self.max_frames]
            )

            frames = []

            for timestamp in timestamps:

                frame_index = min(
                    frame_count - 1,
                    round(timestamp * fps / 1000),
                )

                capture.set(
                    cv2.CAP_PROP_POS_FRAMES,
                    frame_index,
                )

                success, frame = capture.read()

                if not success:
                    continue

                rgb = cv2.cvtColor(
                    frame,
                    cv2.COLOR_BGR2RGB,
                )

                actual_index = max(
                    0,
                    capture.get(
                        cv2.CAP_PROP_POS_FRAMES
                    ) - 1,
                )

                frames.append(
                    VisualFrame(
                        timestamp_ms=round(
                            actual_index / fps * 1000
                        ),
                        image_data_url=self.encode_image(
                            Image.fromarray(rgb)
                        ),
                    )
                )

            return duration_ms, frames

        finally:

            capture.release()

    def analyze_segments(self, evidence, ad_id):

        cutoff = evidence.request.as_of.isoformat()

        delivery_ids = {
            delivery["delivery_id"]
            for delivery in evidence.deliveries
            if delivery["ad_id"] == ad_id
        }

        latest = {}

        for segment in evidence.video_segments:

            if segment["delivery_id"] not in delivery_ids:
                continue

            if segment["reported_on"] > cutoff:
                continue

            key = (
                segment["delivery_id"],
                segment["segment_start_ms"],
                segment["segment_end_ms"],
            )

            if (
                key not in latest
                or segment["reported_on"]
                > latest[key]["reported_on"]
            ):

                latest[key] = segment

        results = []

        for segment in latest.values():

            starts = segment["playbacks_at_start"]
            ends = segment["playbacks_at_end"]

            dropoff = None
            retention = None

            if starts > 0:

                retention = ends / starts * 100
                dropoff = (starts - ends) / starts * 100

            results.append({
                **segment,
                "retention_pct": retention,
                "dropoff_pct": dropoff,
            })

        return sorted(
            results,
            key=lambda item: (
                item["delivery_id"],
                item["segment_start_ms"],
            ),
        )

    def inspect(
        self,
        evidence: EvidenceBundle,
        ad_id: str,
        include_frames: bool = True,
    ) -> CreativeAsset:

        ads = evidence.ads + evidence.peer_ads

        ad = next(
            (item for item in ads
             if item["ad_id"] == ad_id),
            None,
        )

        if ad is None:
            raise KeyError(f"Unknown advertisement: {ad_id}")

        asset = CreativeAsset(
            ad_id=ad_id,
            ad_source=ad["ad_source"],
            brand=ad["brand"] or "",
            ad_copy=ad["ad_copy"] or "",
            cta=ad["cta"] or "",
            media_path=ad["media_path"] or None,
        )

        asset.segments = self.analyze_segments(
            evidence,
            ad_id,
        )

        if not asset.media_path:
            return asset

        path = self.resolve_media(
            asset.media_path
        )

        if path is None:

            asset.media_type = "unavailable"

            asset.warnings.append(
                "Referenced media file was not found"
            )

            return asset

        extension = path.suffix.lower()

        try:

            if extension in self.IMAGE_EXTENSIONS:

                asset.media_type = "image"

                if include_frames:

                    asset.frames.append(
                        self.inspect_image(path)
                    )

            elif extension in self.VIDEO_EXTENSIONS:

                asset.media_type = "video"

                if include_frames:

                    duration, frames = self.inspect_video(
                        path,
                        asset.segments,
                    )

                    asset.duration_ms = duration
                    asset.frames = frames

                    if not frames:

                        asset.warnings.append(
                            "No video frames decoded"
                        )

            else:

                asset.media_type = "unsupported"

                asset.warnings.append(
                    f"Unsupported media format: {extension}"
                )

        except Exception as error:

            asset.warnings.append(
                f"Media inspection failed: {error}"
            )

        return asset

    def inspect_all(
        self,
        evidence: EvidenceBundle,
        include_peers: bool = False,
        include_frames: bool = False,
    ):

        ads = list(evidence.ads)

        if include_peers:
            ads.extend(evidence.peer_ads)

        return [
            self.inspect(
                evidence,
                ad["ad_id"],
                include_frames,
            )
            for ad in ads
        ]
