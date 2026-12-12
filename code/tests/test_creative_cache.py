
import sys
from pathlib import Path

import pytest

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1]),
)

from infrastructure.creative_cache import CreativeCache
from schemas.creative_analysis import CreativeAnalysis


def make_analysis():

    return CreativeAnalysis(
        media_type="image",
        description="Advertisement showing a product",
        brands=["Example Brand"],
        visible_text=["Shop now"],
        calls_to_action=["Shop now"],
    )


def test_cache_miss(tmp_path):

    cache = CreativeCache(tmp_path / "cache")

    assert cache.get("a" * 64) is None


def test_cache_write_and_read(tmp_path):

    cache = CreativeCache(tmp_path / "cache")

    key = "a" * 64

    cache.put(key, make_analysis())

    result = cache.get(key)

    assert result is not None
    assert result.media_type == "image"
    assert result.brands == ["Example Brand"]


def test_cache_persistence(tmp_path):

    directory = tmp_path / "cache"

    first = CreativeCache(directory)

    first.put("b" * 64, make_analysis())

    second = CreativeCache(directory)

    assert second.get("b" * 64) is not None


def test_identical_media_same_key(tmp_path):

    cache = CreativeCache(tmp_path / "cache")

    first = tmp_path / "first.jpg"
    second = tmp_path / "second.jpg"

    first.write_bytes(b"same media")
    second.write_bytes(b"same media")

    assert cache.make_key(
        first,
        "model-a",
    ) == cache.make_key(
        second,
        "model-a",
    )


def test_modified_media_changes_key(tmp_path):

    cache = CreativeCache(tmp_path / "cache")

    media = tmp_path / "image.jpg"

    media.write_bytes(b"original")

    first = cache.make_key(media, "model-a")

    media.write_bytes(b"modified")

    second = cache.make_key(media, "model-a")

    assert first != second


def test_model_changes_key(tmp_path):

    cache = CreativeCache(tmp_path / "cache")

    media = tmp_path / "image.jpg"

    media.write_bytes(b"media")

    assert cache.make_key(
        media,
        "model-a",
    ) != cache.make_key(
        media,
        "model-b",
    )


def test_settings_change_key(tmp_path):

    cache = CreativeCache(tmp_path / "cache")

    media = tmp_path / "image.jpg"

    media.write_bytes(b"media")

    assert cache.make_key(
        media,
        "model-a",
        {"max_frames": 8},
    ) != cache.make_key(
        media,
        "model-a",
        {"max_frames": 12},
    )


def test_corrupted_cache(tmp_path):

    cache = CreativeCache(tmp_path / "cache")

    key = "c" * 64

    cache.get_path(key).write_text(
        "invalid json",
        encoding="utf-8",
    )

    assert cache.get(key) is None


def test_invalid_cache_key(tmp_path):

    cache = CreativeCache(tmp_path / "cache")

    with pytest.raises(ValueError):

        cache.get_path("../secret")


def test_cache_count(tmp_path):

    cache = CreativeCache(tmp_path / "cache")

    cache.put("a" * 64, make_analysis())
    cache.put("b" * 64, make_analysis())

    assert cache.count() == 2
