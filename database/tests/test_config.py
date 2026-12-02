"""Tests for the optional local settings file."""
import json

import config


def _write_settings(root, payload):
    instance = root / "instance"
    instance.mkdir()
    path = instance / "local_settings.json"
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_missing_local_settings_file_is_ignored(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BASE_DIR", str(tmp_path))
    assert config._load_local_settings() == {}


def test_local_settings_reads_uppercase_keys(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BASE_DIR", str(tmp_path))
    _write_settings(tmp_path, {"LLM_API_KEY": "test-key", "lowercase": "ignored"})

    assert config._load_local_settings() == {"LLM_API_KEY": "test-key"}


def test_invalid_local_settings_file_is_ignored(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BASE_DIR", str(tmp_path))
    _write_settings(tmp_path, "{not valid json")

    assert config._load_local_settings() == {}


def test_local_settings_must_be_an_object(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "BASE_DIR", str(tmp_path))
    _write_settings(tmp_path, ["not", "an", "object"])

    assert config._load_local_settings() == {}
