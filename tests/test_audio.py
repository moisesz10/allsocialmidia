import os
from unittest.mock import MagicMock, patch

import pytest

from src.audio import EdgeTTSAudioGenerator


def test_audio_empty_text_raises():
    gen = EdgeTTSAudioGenerator()
    with pytest.raises(ValueError, match="vazio"):
        gen.generate(text="   ")


def test_estimate_word_timings():
    gen = EdgeTTSAudioGenerator()
    words = gen._estimate_word_timings("Olá mundo estoico", start_sec=1.0, duration_sec=3.0)
    assert len(words) == 3
    assert words[0].word == "Olá"
    assert words[0].start == 1.0
    assert words[-1].end <= 4.01


def test_audio_generate_mocked_edge_tts(tmp_path):
    class FakeCommunicate:
        def __init__(self, **kwargs):
            pass

        async def stream(self):
            yield {"type": "audio", "data": b"FAKE_MP3_BYTES"}
            yield {"type": "WordBoundary", "offset": 0, "duration": 3_000_000, "text": "Olá"}
            yield {"type": "WordBoundary", "offset": 3_500_000, "duration": 4_000_000, "text": "mundo"}

    class FakeSubMaker:
        def feed(self, chunk):
            pass

        def get_srt(self):
            return "1\n00:00:00,000 --> 00:00:00,750\nOlá mundo\n"

    out_audio = os.path.join(tmp_path, "out.mp3")
    out_subs = os.path.join(tmp_path, "out.srt")

    with (
        patch("src.audio.edge_tts.Communicate", FakeCommunicate),
        patch("src.audio.edge_tts.SubMaker", FakeSubMaker),
        patch("src.audio.AudioFileClip", side_effect=RuntimeError("mock audio")),
    ):
        gen = EdgeTTSAudioGenerator(max_retries=1)
        result = gen.generate(text="Olá mundo", output_audio=out_audio, output_subs=out_subs)

    assert os.path.exists(out_audio)
    assert os.path.exists(out_subs)
    assert len(result.words) == 2
    assert result.words[0].word == "Olá"
    assert result.duration > 0


def test_audio_retries_and_cleans_partial_file(tmp_path):
    class FailingCommunicate:
        def __init__(self, **kwargs):
            pass

        async def stream(self):
            yield {"type": "audio", "data": b"partial"}
            raise RuntimeError("network drop")

    out_audio = os.path.join(tmp_path, "fail.mp3")
    out_subs = os.path.join(tmp_path, "fail.srt")

    with (
        patch("src.audio.edge_tts.Communicate", FailingCommunicate),
        patch("src.audio.time.sleep", MagicMock()),
    ):
        gen = EdgeTTSAudioGenerator(max_retries=2)
        with pytest.raises(RuntimeError, match="Falha ao gerar áudio Edge-TTS"):
            gen.generate(text="Teste falha", output_audio=out_audio, output_subs=out_subs)

    assert not os.path.exists(out_audio)
    assert not os.path.exists(f"{out_audio}.part")
