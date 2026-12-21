"""Harbor registry 的下载、缓存与查找。"""

import urllib.error
import urllib.request
from pathlib import Path

import pytest

from trackday.tasks import SourceError
from trackday.tasks.registry import (
    REGISTRY_COMMIT,
    DatasetEntry,
    RegistryTask,
    find_dataset,
    load_registry,
    registry_cache_path,
    registry_url,
)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "registry" / "minimal.json"
SHA_A = "1" * 40


@pytest.fixture
def cache_dir(tmp_path, monkeypatch) -> Path:
    """让 registry 指向本地的合成文件，缓存放进临时目录。"""
    monkeypatch.setenv("TRACKDAY_REGISTRY_URL", FIXTURE.as_uri())
    return tmp_path / "cache"


def test_default_url_is_pinned_to_a_commit(monkeypatch):
    monkeypatch.delenv("TRACKDAY_REGISTRY_URL", raising=False)
    url = registry_url()
    assert REGISTRY_COMMIT in url
    assert url.endswith("/registry.json")
    assert len(REGISTRY_COMMIT) == 40


def test_loads_and_caches(cache_dir):
    downloads = []

    def counting_downloader(url: str) -> bytes:
        downloads.append(url)
        with urllib.request.urlopen(url) as response:
            return response.read()

    registry = load_registry(cache_dir, downloader=counting_downloader)
    assert [item["name"] for item in registry] == ["ds-a", "ds-a", "loose"]
    assert registry_cache_path(cache_dir).is_file()
    assert len(downloads) == 1


def test_second_load_does_not_download(cache_dir):
    load_registry(cache_dir)

    def must_not_be_called(url: str) -> bytes:
        raise AssertionError("有缓存时不应该再下载")

    registry = load_registry(cache_dir, downloader=must_not_be_called)
    assert len(registry) == 3


def test_custom_url_and_default_url_use_different_cache_files(tmp_path, monkeypatch):
    monkeypatch.setenv("TRACKDAY_REGISTRY_URL", FIXTURE.as_uri())
    custom = registry_cache_path(tmp_path)
    monkeypatch.delenv("TRACKDAY_REGISTRY_URL")
    default = registry_cache_path(tmp_path)
    assert custom != default
    assert default.name == f"{REGISTRY_COMMIT}.json"
    assert default.parent == custom.parent == tmp_path / "registry"


def test_find_dataset_returns_tasks_with_their_pins(cache_dir):
    entry = find_dataset(load_registry(cache_dir), "ds-a", "1.0")
    url = "https://example.com/datasets.git"
    assert entry == DatasetEntry(
        name="ds-a",
        version="1.0",
        tasks=(
            RegistryTask("t1", url, SHA_A, "datasets/ds-a/t1"),
            RegistryTask("t2", url, SHA_A, "datasets/ds-a/t2"),
            RegistryTask("t3", url, "2" * 40, "datasets/ds-a/t3"),
        ),
    )


def test_unknown_version_lists_the_available_ones(cache_dir):
    registry = load_registry(cache_dir)
    with pytest.raises(SourceError, match="0.9"):
        find_dataset(registry, "ds-a", "2.0")
    with pytest.raises(SourceError, match="nope@1.0"):
        find_dataset(registry, "nope", "1.0")


def test_dataset_without_a_pinned_commit_is_rejected(cache_dir):
    registry = load_registry(cache_dir)
    with pytest.raises(SourceError, match="loose"):
        find_dataset(registry, "loose", "1.0")


def test_content_that_is_not_a_list_is_an_error(tmp_path, monkeypatch):
    bad = tmp_path / "bad.json"
    bad.write_text('{"name": "x"}', encoding="utf-8")
    monkeypatch.setenv("TRACKDAY_REGISTRY_URL", bad.as_uri())
    with pytest.raises(SourceError, match="列表"):
        load_registry(tmp_path / "cache")


def test_unreachable_url_retries_three_times_then_fails(tmp_path):
    attempts: list[str] = []
    sleeps: list[float] = []

    def refused(url: str) -> bytes:
        attempts.append(url)
        raise urllib.error.URLError("connection refused")

    with pytest.raises(SourceError) as excinfo:
        load_registry(tmp_path / "cache", downloader=refused, sleep=sleeps.append)
    assert len(attempts) == 3
    # 两次重试之间各等一次
    assert sleeps == [1, 2]
    assert "connection refused" in str(excinfo.value)
    assert not (tmp_path / "cache").exists()
