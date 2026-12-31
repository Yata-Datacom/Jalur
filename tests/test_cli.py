"""jalur CLI（serve / check / version）自检测试。"""
from __future__ import annotations

from jalur_web import cli  # noqa: E402


def test_version_prints(capsys):
    assert cli.main(["version"]) == 0
    out = capsys.readouterr().out
    assert "Jalur" in out and "Python" in out


def test_check_passes_with_good_env(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("JALUR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("JALUR_SECRET_KEY", "s" * 64)
    monkeypatch.setenv("JALUR_ADMIN_TOKEN", "test-admin-token")
    assert cli.main(["check"]) == 0
    out = capsys.readouterr().out
    assert "自检通过" in out


def test_check_rejects_weak_secret(monkeypatch, tmp_path):
    monkeypatch.setenv("JALUR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("JALUR_SECRET_KEY", "change-this-in-production")
    monkeypatch.setenv("JALUR_ADMIN_TOKEN", "test-admin-token")
    assert cli.main(["check"]) == 1


def test_check_probes_running_server(monkeypatch, tmp_path):
    monkeypatch.setenv("JALUR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("JALUR_SECRET_KEY", "s" * 64)
    monkeypatch.setenv("JALUR_ADMIN_TOKEN", "test-admin-token")
    # 不存在的服务 → 探测失败应判红
    assert cli.main(["check", "--url", "http://127.0.0.1:1"]) == 1