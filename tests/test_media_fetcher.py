import os
from unittest.mock import MagicMock, patch

from src.media_fetcher import SmartMediaFetcher, _is_safe_media_url


def test_is_safe_media_url():
    assert _is_safe_media_url("https://videos.pexels.com/video-files/123.mp4") is True
    assert _is_safe_media_url("http://videos.pexels.com/video-files/123.mp4") is False
    assert _is_safe_media_url("https://evil.example.com/payload.mp4") is False
    assert _is_safe_media_url(None) is False


def test_fetch_backgrounds_local_fallback(tmp_path):
    bg_dir = os.path.join(tmp_path, "backgrounds")
    os.makedirs(bg_dir, exist_ok=True)
    local_mp4 = os.path.join(bg_dir, "clip1.mp4")
    with open(local_mp4, "wb") as f:
        f.write(b"FAKE_VIDEO_DATA")

    fetcher = SmartMediaFetcher(pexels_api_key=None, local_dir=bg_dir)
    files = fetcher.fetch_backgrounds(["stoic"], count=1)
    assert files == [local_mp4]


def test_fetch_backgrounds_pexels_mocked(tmp_path):
    bg_dir = os.path.join(tmp_path, "backgrounds")
    search_resp = MagicMock()
    search_resp.status_code = 200
    search_resp.json.return_value = {
        "videos": [
            {
                "id": 999,
                "video_files": [
                    {"quality": "hd", "width": 1080, "link": "https://videos.pexels.com/video-files/999.mp4"}
                ],
            }
        ]
    }

    dl_resp = MagicMock()
    dl_resp.status_code = 200
    dl_resp.iter_content.return_value = [b"MP4_BYTES_12345"]
    dl_resp.__enter__ = MagicMock(return_value=dl_resp)
    dl_resp.__exit__ = MagicMock(return_value=False)

    with patch("src.media_fetcher.requests.get", side_effect=[search_resp, dl_resp]):
        fetcher = SmartMediaFetcher(pexels_api_key="valid_pexels_key", local_dir=bg_dir)
        files = fetcher.fetch_backgrounds(["ocean"], count=1)

    assert len(files) == 1
    assert files[0].endswith("pexels_999.mp4")
    assert os.path.exists(files[0])


def test_fetch_backgrounds_rejects_unsafe_url(tmp_path):
    bg_dir = os.path.join(tmp_path, "backgrounds")
    os.makedirs(bg_dir, exist_ok=True)
    local_mp4 = os.path.join(bg_dir, "safe_local.mp4")
    with open(local_mp4, "wb") as f:
        f.write(b"LOCAL")

    search_resp = MagicMock()
    search_resp.status_code = 200
    search_resp.json.return_value = {
        "videos": [
            {
                "id": 111,
                "video_files": [{"quality": "hd", "width": 1080, "link": "http://insecure.bad.com/vid.mp4"}],
            }
        ]
    }

    with patch("src.media_fetcher.requests.get", return_value=search_resp):
        fetcher = SmartMediaFetcher(pexels_api_key="valid_pexels_key", local_dir=bg_dir)
        files = fetcher.fetch_backgrounds(["ocean"], count=1)

    assert files == [local_mp4]
