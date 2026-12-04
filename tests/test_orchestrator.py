import json
import os
import threading
from unittest.mock import MagicMock

from src.models import AudioResult, VideoConfig, YouTubeContentPackage
from src.orchestrator import SocialMediaVideoStudio


def _make_mock_studio(sample_script, sample_audio_result):
    script_gen = MagicMock()
    long_script = sample_script
    short_script = sample_script
    script_gen.generate.return_value = YouTubeContentPackage(short_script=short_script, long_script=long_script)

    audio_gen = MagicMock()
    audio_gen.generate.return_value = AudioResult(
        audio_path=sample_audio_result.audio_path,
        srt_path=sample_audio_result.srt_path,
        duration=1.2,
        words=sample_audio_result.words,
    )

    media_fetcher = MagicMock()
    media_fetcher.fetch_backgrounds.return_value = []

    video_comp = MagicMock()

    def fake_compose(script, audio, bg_files, config, output_path):
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "wb") as f:
            f.write(b"FAKE_MP4")
        return output_path

    video_comp.compose.side_effect = fake_compose
    return SocialMediaVideoStudio(script_gen, audio_gen, media_fetcher, video_comp)


def test_produce_single_video_preserves_aspect(sample_script, sample_audio_result, tmp_path):
    studio = _make_mock_studio(sample_script, sample_audio_result)
    cfg = VideoConfig(aspect_ratio="1:1", width=1080, height=1080)
    res = studio.produce_single_video(niche="stoic_philosophy", config=cfg, output_dir=str(tmp_path))

    assert os.path.exists(res.video_path)
    assert os.path.exists(res.metadata_path)
    composed_cfg = studio.video_comp.compose.call_args.kwargs["config"]
    assert composed_cfg.aspect_ratio == "1:1"
    assert composed_cfg.width == 1080
    assert composed_cfg.height == 1080


def test_produce_batch_handles_partial_failures_and_duplicates(sample_script, sample_audio_result, tmp_path):
    studio = _make_mock_studio(sample_script, sample_audio_result)

    call_idx = {"n": 0}

    def flaky_compose(script, audio, bg_files, config, output_path):
        call_idx["n"] += 1
        if call_idx["n"] == 3:  # 2nd item fails
            raise RuntimeError("Render crash")
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        with open(output_path, "wb") as f:
            f.write(b"FAKE_MP4")
        return output_path

    studio.video_comp.compose.side_effect = flaky_compose

    results = studio.produce_batch(
        count=3,
        niche="stoic_philosophy",
        custom_topics=["tema A", "tema B", "tema A"],  # 3rd is duplicate of 1st
        output_dir=str(tmp_path),
    )

    report = studio.last_batch_report
    assert report is not None
    assert report.completed_count == 1
    assert report.failed_count == 1
    assert report.skipped_count == 1
    assert len(results) == 2  # short + long from item 1
    assert os.path.exists(report.report_json_path)
    assert os.path.exists(report.schedule_csv_path)

    with open(report.report_json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    assert data["summary"]["completed"] == 1
    assert data["summary"]["failed"] == 1
    assert data["summary"]["skipped"] == 1


def test_produce_batch_cancellation_and_resume(sample_script, sample_audio_result, tmp_path):
    studio = _make_mock_studio(sample_script, sample_audio_result)
    cancel_event = threading.Event()
    cancel_event.set()

    studio.produce_batch(
        count=2,
        custom_topics=["t1", "t2"],
        output_dir=str(tmp_path),
        cancel_event=cancel_event,
    )
    assert studio.last_batch_report.cancelled_count == 2

    # Run 1 item, then resume same dir with 2 items -> item 1 skipped, item 2 completed
    batch_dir = os.path.join(tmp_path, "resumable_batch")
    studio.produce_batch(count=1, custom_topics=["t1"], resume_dir=batch_dir)
    assert studio.last_batch_report.completed_count == 1

    studio.produce_batch(count=2, custom_topics=["t1", "t2"], resume_dir=batch_dir)
    assert studio.last_batch_report.skipped_count == 1
    assert studio.last_batch_report.completed_count == 1
