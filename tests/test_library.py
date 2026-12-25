import io
import sys
import wave

import pytest

import glaslab
from glaslab import GlasLab, cli, downloader


def test_catalog_is_local_and_independent(tmp_path):
    client = GlasLab(tmp_path)
    catalog = client.voices()
    assert [v["id"] for v in catalog] == ["yavor", "niki", "ivo", "lora", "vera", "siyana"]
    assert all(set(v) == {"id", "name", "gender", "language"} for v in catalog)
    assert not list(tmp_path.iterdir())
    catalog.clear()
    assert len(glaslab.voices()) == 6


def test_offline_never_downloads(tmp_path, monkeypatch):
    monkeypatch.setattr(downloader, "_download", lambda *args: pytest.fail("unexpected network"))
    client = GlasLab(tmp_path, offline=True)
    with pytest.raises(RuntimeError, match="Липсващ"):
        client.generate("Проба", voice="yavor")
    with pytest.raises(ValueError):
        client.speak("Проба", output=tmp_path / "bad.mp4")
    with pytest.raises(ValueError):
        client.download("A5")


def test_integrity_and_reuse(tmp_path, monkeypatch):
    entry = {"path": "test/model", "url": "unused", "sha256": "0" * 64}
    monkeypatch.setattr(downloader, "_download", lambda url, dest: dest.write_bytes(b"wrong"))
    with pytest.raises(RuntimeError, match="контролна"):
        downloader._install(entry, tmp_path, False)
    target = tmp_path / entry["path"]
    assert not target.exists()
    target.write_bytes(b"cached")
    entry["sha256"] = downloader.digest(target)
    assert downloader._install(entry, tmp_path, True) == target


def test_download_selection(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr("glaslab.client.ensure_model", lambda name, *args: calls.append(name))
    client = GlasLab(tmp_path)
    client.download("siyana")
    assert calls == ["bgmtts3_fast"]
    calls.clear()
    client.download("ivo")
    assert calls == ["bgmtts2", "bgmtts"]
    calls.clear()
    client.download()
    assert len(set(calls)) == len(calls) == 4


def test_cli_catalog(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["glaslab", "voices"])
    cli.main()
    assert "Явор" in capsys.readouterr().out


@pytest.mark.integration
def test_offline_library(tmp_path):
    client = GlasLab(offline=True)
    dest = tmp_path / "sample.wav"
    assert client.speak("Добър ден!", voice="siyana", output=dest) == dest
    with wave.open(io.BytesIO(dest.read_bytes())) as f:
        assert f.getframerate() == 24000 and f.getnframes() > 5000
    assert client.generate("Добър ден!", voice="ivo", format="opus").startswith(b"OggS")
    assert list(client._engine.models) == ["bgmtts3_fast", "bgmtts2", "bgmtts"]


def test_release_models_match_catalog():
    from glaslab.voices import LOOKUP, MODEL_NAMES, VOICES

    assert len(LOOKUP) == len(VOICES)
    paths = [entry["path"] for entry in downloader.MANIFEST]
    assert len(set(paths)) == len(paths)
    assert {path.split("/")[0] for path in paths} == set(MODEL_NAMES)
    assert LOOKUP["ivo"].models == ("bgmtts2", "bgmtts")
