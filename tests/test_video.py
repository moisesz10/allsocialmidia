import os

import pytest

from src.models import AudioResult
from src.video import MoviePyVideoComposer


def test_compose_missing_audio_raises(sample_script, sample_video_config, tmp_path):
    composer = MoviePyVideoComposer()
    bad_audio = AudioResult(audio_path=os.path.join(tmp_path, "missing.wav"), srt_path="", duration=1.0)
    with pytest.raises(FileNotFoundError):
        composer.compose(sample_script, bad_audio, [], sample_video_config, os.path.join(tmp_path, "out.mp4"))


def test_compose_zero_duration_raises(sample_script, sample_audio_result, sample_video_config, tmp_path):
    composer = MoviePyVideoComposer()
    sample_audio_result.duration = 0.0
    with pytest.raises(ValueError, match="Duração"):
        composer.compose(sample_script, sample_audio_result, [], sample_video_config, os.path.join(tmp_path, "out.mp4"))


def test_compose_handles_corrupt_broll_and_renders_mp4(
    sample_script, sample_audio_result, sample_video_config, tmp_path
):
    corrupt_bg = os.path.join(tmp_path, "corrupt.mp4")
    with open(corrupt_bg, "wb") as f:
        f.write(b"NOT_A_VALID_MP4")

    output_mp4 = os.path.join(tmp_path, "final.mp4")
    composer = MoviePyVideoComposer()
    result_path = composer.compose(
        script=sample_script,
        audio=sample_audio_result,
        bg_files=[corrupt_bg],
        config=sample_video_config,
        output_path=output_mp4,
    )
    assert result_path == output_mp4
    assert os.path.exists(output_mp4)
    assert os.path.getsize(output_mp4) > 0
