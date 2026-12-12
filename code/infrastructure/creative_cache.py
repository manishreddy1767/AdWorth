
import hashlib
import json
import os
import tempfile
from pathlib import Path

from filelock import FileLock

from config import ROOT_DIR
from schemas.creative_analysis import CreativeAnalysis


class CreativeCache:

    CACHE_VERSION = "1.0"

    def __init__(self, cache_dir=None):

        self.cache_dir = Path(
            cache_dir or ROOT_DIR / "creative_cache"
        )

        self.cache_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

    @staticmethod
    def file_hash(path):

        digest = hashlib.sha256()

        with Path(path).open("rb") as file:

            for chunk in iter(
                lambda: file.read(1024 * 1024),
                b"",
            ):
                digest.update(chunk)

        return digest.hexdigest()

    def make_key(
        self,
        media_path,
        model,
        settings=None,
    ):

        payload = {
            "file_hash": self.file_hash(media_path),
            "model": model,
            "cache_version": self.CACHE_VERSION,
            "settings": settings or {},
        }

        encoded = json.dumps(
            payload,
            sort_keys=True,
        ).encode("utf-8")

        return hashlib.sha256(
            encoded
        ).hexdigest()

    def get_path(self, key):

        if (
            len(key) != 64
            or any(
                character not in "0123456789abcdef"
                for character in key
            )
        ):
            raise ValueError("Invalid cache key")

        return self.cache_dir / f"{key}.json"

    def get(self, key):

        path = self.get_path(key)

        if not path.exists():
            return None

        try:

            data = json.loads(
                path.read_text(encoding="utf-8")
            )

            if data.get("version") != self.CACHE_VERSION:
                return None

            return CreativeAnalysis.model_validate(
                data["analysis"]
            )

        except (ValueError, KeyError, OSError):

            return None

    def put(self, key, analysis):

        path = self.get_path(key)

        analysis = CreativeAnalysis.model_validate(
            analysis
        )

        payload = {
            "version": self.CACHE_VERSION,
            "analysis": analysis.model_dump(mode="json"),
        }

        lock = FileLock(str(path) + ".lock")

        with lock:

            temporary_path = None

            try:

                with tempfile.NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    dir=self.cache_dir,
                    delete=False,
                    suffix=".tmp",
                ) as file:

                    temporary_path = Path(file.name)

                    json.dump(
                        payload,
                        file,
                        ensure_ascii=False,
                        indent=2,
                        allow_nan=False,
                    )

                os.replace(
                    temporary_path,
                    path,
                )

            finally:

                if (
                    temporary_path
                    and temporary_path.exists()
                ):
                    temporary_path.unlink()

    def count(self):

        return len(
            list(self.cache_dir.glob("*.json"))
        )
