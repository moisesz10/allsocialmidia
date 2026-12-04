import sys
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from src.cli import run_cli
from src.models import CommunityPost, YouTubeContentPackage
from src.web.app import JOBS, app


def test_cli_flags_dispatch(monkeypatch):
    mock_studio = MagicMock()
    mock_studio.produce_youtube_package.return_value = []

    monkeypatch.setattr(sys, "argv", ["main.py", "--niche", "motivation", "--count", "1", "--aspect-ratio", "16:9"])
    with patch("src.cli.build_studio", return_value=mock_studio):
        run_cli()

    mock_studio.produce_youtube_package.assert_called_once()
    kwargs = mock_studio.produce_youtube_package.call_args.kwargs
    assert kwargs["niche"] == "motivation"
    assert kwargs["config"].aspect_ratio == "16:9"
    assert kwargs["config"].width == 1920


def test_web_api_meta_and_generate_script(sample_script):
    client = TestClient(app)

    meta_resp = client.get("/api/meta")
    assert meta_resp.status_code == 200
    meta_data = meta_resp.json()
    assert "niches" in meta_data
    assert "voices" in meta_data

    fake_pkg = YouTubeContentPackage(
        short_script=sample_script,
        long_script=sample_script,
        community_post=CommunityPost(content="Pergunta?"),
    )
    with patch("src.web.app.GeminiScriptGenerator.generate", return_value=fake_pkg):
        gen_resp = client.post("/api/generate-script", json={"niche": "stoic_philosophy", "topic": "foco"})
    assert gen_resp.status_code == 200
    data = gen_resp.json()
    assert data["hook"] == sample_script.hook
    assert data["title"] == sample_script.title
    assert "long" in data


def test_web_api_job_not_found_and_cancel():
    client = TestClient(app)
    assert client.get("/api/jobs/nonexistent").status_code == 404

    JOBS["test_job_1"] = {"id": "test_job_1", "status": "processing", "progress": 10, "stage": "running"}
    resp = client.post("/api/jobs/test_job_1/cancel")
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelling"
    JOBS.pop("test_job_1", None)
