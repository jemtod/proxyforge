import json

import pytest

from proxyforge.config import DEFAULT_SOURCES, Config


def test_missing_config_uses_defaults_without_writing(tmp_path):
    path = tmp_path / "config.json"
    assert Config.load(path) == Config()
    assert not path.exists()


def test_save_load_round_trip(tmp_path):
    path = tmp_path / "config.json"
    config = Config(timeout=3.5, concurrency=12, active_sources=[])
    config.save(path)
    assert Config.load(path) == config
    assert not path.with_suffix(".json.tmp").exists()


@pytest.mark.parametrize("changes", [
    {"timeout": 0}, {"timeout": True}, {"timeout": float("nan")},
    {"timeout": 301}, {"concurrency": 0}, {"concurrency": 1001},
    {"concurrency": True}, {"concurrency": 1.5}, {"test_url": "ftp://host"},
    {"test_url": "https://"}, {"test_url": "https://host:99999"},
    {"test_url": "https://user:secret@host"}, {"test_url": "https://host/a b"},
    {"active_sources": "source_a"}, {"active_sources": ["source_a", "source_a"]},
    {"active_sources": [""]}, {"active_sources": [2]},
    {"cache_ttl_seconds": -1}, {"cache_ttl_seconds": 86401},
    {"cache_ttl_seconds": True}, {"cache_ttl_seconds": 1.5},
])
def test_invalid_settings(changes):
    with pytest.raises(ValueError):
        Config(**changes)


@pytest.mark.parametrize("content", ["{broken", "[]", '{"unexpected": 1}',
                                          '{"concurrency": 0}'])
def test_invalid_file_is_not_overwritten(tmp_path, content):
    path = tmp_path / "config.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="tidak valid"):
        Config.load(path)
    assert path.read_text(encoding="utf-8") == content


def test_partial_config_uses_other_defaults(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"timeout": 5}), encoding="utf-8")
    assert Config.load(path) == Config(timeout=5)


def test_default_source_lists_are_independent():
    first, second = Config(), Config()
    first.active_sources.clear()
    assert second.active_sources == list(DEFAULT_SOURCES)


def test_saved_source_choices_are_not_changed_by_new_defaults(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"active_sources": ["source_a"]}', encoding="utf-8")
    assert Config.load(path).active_sources == ["source_a"]
