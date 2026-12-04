import os
import struct
import wave

import pytest

from src.models import AudioResult, ScriptResult, VideoConfig, WordTiming


@pytest.fixture
def sample_script() -> ScriptResult:
    return ScriptResult(
        niche="stoic_philosophy",
        topic="controle emocional",
        hook="Você controla sua mente.",
        body="Não reaja ao caos externo. Mantenha a calma.",
        cta="Inscreva-se no canal.",
        full_text="Você controla sua mente. Não reaja ao caos externo. Mantenha a calma. Inscreva-se no canal.",
        title="Controle Emocional",
        description="Aprenda a manter a calma. #estoicismo",
        video_type="short",
        hashtags=["#estoicismo", "#foco"],
        b_roll_keywords=["statue", "storm"],
    )


@pytest.fixture
def sample_video_config() -> VideoConfig:
    return VideoConfig(
        aspect_ratio="9:16",
        width=360,
        height=640,
        fps=10,
        bgm_track=None,
        progress_bar=True,
    )


@pytest.fixture
def temp_wav_file(tmp_path) -> str:
    """Cria um arquivo WAV válido de 0.6 segundos para testes sem dependências externas."""
    wav_path = os.path.join(tmp_path, "sample.wav")
    sample_rate = 16000
    duration_sec = 0.6
    num_frames = int(sample_rate * duration_sec)
    with wave.open(wav_path, "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = b"".join(struct.pack("<h", 1000 if (i % 100 < 50) else -1000) for i in range(num_frames))
        wf.writeframes(frames)
    return wav_path


@pytest.fixture
def sample_audio_result(temp_wav_file, tmp_path) -> AudioResult:
    srt_path = os.path.join(tmp_path, "subs.srt")
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write("1\n00:00:00,000 --> 00:00:00,500\nVocê controla\n")
    return AudioResult(
        audio_path=temp_wav_file,
        srt_path=srt_path,
        duration=0.6,
        words=[
            WordTiming(word="Você", start=0.0, end=0.25),
            WordTiming(word="controla", start=0.25, end=0.55),
        ],
    )
