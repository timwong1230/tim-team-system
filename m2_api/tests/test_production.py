import os

import pytest


@pytest.mark.parametrize("env", [
    {"M2_STAGING_DATABASE_URL": "dbname=m2_staging"},
    {"M2_STAGING_PASSWORD": "x"},
    {"M2_LOCAL_HTTP": "1"},
    {"M2_DATABASE_URL": ""},
    {"M2_DATABASE_URL": "dbname=m2_staging"},
    {"M2_DATABASE_URL": "dbname=postgres"},
])
def test_production_rejects_unsafe_config(monkeypatch, env, tmp_path):
    from m2_api import production

    monkeypatch.delenv("M2_STAGING_DATABASE_URL", raising=False)
    monkeypatch.delenv("M2_STAGING_PASSWORD", raising=False)
    monkeypatch.delenv("M2_LOCAL_HTTP", raising=False)
    monkeypatch.setenv("M2_DATABASE_URL", "dbname=m2_prod")
    for key, value in env.items():
        if value:
            monkeypatch.setenv(key, value)
        else:
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(production, "ROOT", tmp_path)
    (tmp_path / "web" / ".next").mkdir(parents=True)
    (tmp_path / "web" / ".next" / "BUILD_ID").write_text("test")
    with pytest.raises(RuntimeError):
        production.configure()


def test_production_accepts_dedicated_database(monkeypatch, tmp_path):
    from m2_api import production

    monkeypatch.delenv("M2_STAGING_DATABASE_URL", raising=False)
    monkeypatch.delenv("M2_STAGING_PASSWORD", raising=False)
    monkeypatch.delenv("M2_LOCAL_HTTP", raising=False)
    monkeypatch.setenv("M2_DATABASE_URL", "dbname=m2_prod user=app")
    monkeypatch.delenv("M2_API_ORIGIN", raising=False)
    monkeypatch.delenv("M2_API_PORT", raising=False)
    monkeypatch.setattr(production, "ROOT", tmp_path)
    (tmp_path / "web" / ".next").mkdir(parents=True)
    (tmp_path / "web" / ".next" / "BUILD_ID").write_text("test")
    production.configure()
    assert os.environ["M2_API_ORIGIN"] == "http://127.0.0.1:8020"


def test_production_honours_api_port(monkeypatch, tmp_path):
    from m2_api import production

    monkeypatch.delenv("M2_STAGING_DATABASE_URL", raising=False)
    monkeypatch.delenv("M2_STAGING_PASSWORD", raising=False)
    monkeypatch.delenv("M2_LOCAL_HTTP", raising=False)
    monkeypatch.setenv("M2_DATABASE_URL", "dbname=m2_prod user=app")
    monkeypatch.setenv("M2_API_PORT", "8120")
    monkeypatch.delenv("M2_API_ORIGIN", raising=False)
    monkeypatch.setattr(production, "ROOT", tmp_path)
    (tmp_path / "web" / ".next").mkdir(parents=True)
    (tmp_path / "web" / ".next" / "BUILD_ID").write_text("test")
    production.configure()
    assert os.environ["M2_API_ORIGIN"] == "http://127.0.0.1:8120"
