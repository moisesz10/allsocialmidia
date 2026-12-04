from src.models import VideoConfig, WordTiming
from src.subtitles import HormoziSubtitleRenderer, normalize_hex_color


def test_normalize_hex_color():
    assert normalize_hex_color("#00ff66") == "#00ff66"
    assert normalize_hex_color("invalid", "#FFE600") == "#FFE600"


def test_subtitle_renderer_empty_words():
    renderer = HormoziSubtitleRenderer(VideoConfig(width=360, height=640))
    assert renderer.create_subtitle_clips([], (360, 640)) == []
    assert renderer.create_subtitle_clips([WordTiming("   ", 0.0, 0.2)], (360, 640)) == []


def test_subtitle_renderer_creates_clips():
    cfg = VideoConfig(width=360, height=640, font_size=32, chunk_size=2, highlight_color="bad_hex")
    renderer = HormoziSubtitleRenderer(cfg)
    assert renderer.highlight_color == "#FFE600"

    words = [
        WordTiming("Foco", 0.0, 0.2),
        WordTiming("total", 0.2, 0.5),
        WordTiming("sempre", 0.5, 0.9),
    ]
    clips = renderer.create_subtitle_clips(words, (360, 640))
    try:
        assert len(clips) == 3
        assert clips[0].start == 0.0
        assert clips[2].start == 0.5
    finally:
        for c in clips:
            c.close()
