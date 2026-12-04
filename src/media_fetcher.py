import logging
import os
import random
from typing import List, Optional
from urllib.parse import urlparse

import numpy as np
import requests

from src.config import is_valid_api_key
from src.interfaces import IMediaFetcher

logger = logging.getLogger(__name__)

ALLOWED_MEDIA_HOSTS = ("pexels.com", "videos.pexels.com", "player.vimeo.com")


def _is_safe_media_url(url: Optional[str]) -> bool:
    """Valida se a URL de download usa HTTPS e pertence a um host confiável."""
    if not url:
        return False
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    return any(host == allowed or host.endswith(f".{allowed}") for allowed in ALLOWED_MEDIA_HOSTS)


class SmartMediaFetcher(IMediaFetcher):
    """Buscador inteligente de B-Roll via Pexels API e biblioteca local com fallbacks automáticos."""

    def __init__(
        self,
        pexels_api_key: Optional[str] = None,
        local_dir: str = "assets/backgrounds",
        request_timeout: int = 15,
        max_download_bytes: int = 100 * 1024 * 1024,
    ):
        self.pexels_api_key = pexels_api_key or os.getenv("PEXELS_API_KEY")
        self.local_dir = local_dir
        self.cache_dir = os.path.join(local_dir, "cache")
        self.request_timeout = request_timeout
        self.max_download_bytes = max_download_bytes
        os.makedirs(self.cache_dir, exist_ok=True)

    def fetch_backgrounds(
        self,
        keywords: List[str],
        count: int = 2,
        orientation: str = "portrait",
    ) -> List[str]:
        """Busca vídeos no Pexels se a chave existir; caso contrário, usa vídeos locais ou gera fundos dinâmicos."""
        selected_files: List[str] = []

        if is_valid_api_key(self.pexels_api_key):
            try:
                for kw in keywords[:count]:
                    fetched = self._search_and_download_pexels(kw, orientation)
                    if fetched:
                        selected_files.append(fetched)
            except Exception as err:
                logger.warning("Erro ao buscar no Pexels: %s", err)

        if len(selected_files) < count:
            local_files = self._get_local_files()
            if local_files:
                random.shuffle(local_files)
                for f in local_files:
                    if f not in selected_files:
                        selected_files.append(f)
                    if len(selected_files) >= count:
                        break

        if not selected_files:
            procedural = self._generate_procedural_background()
            selected_files.append(procedural)

        return selected_files

    def _search_and_download_pexels(self, query: str, orientation: str) -> Optional[str]:
        if not self.pexels_api_key:
            return None
        headers = {"Authorization": self.pexels_api_key}
        url = "https://api.pexels.com/videos/search"
        params = {
            "query": query,
            "orientation": orientation,
            "per_page": 5,
            "size": "medium",
        }

        resp = requests.get(url, headers=headers, params=params, timeout=self.request_timeout)
        if resp.status_code != 200:
            logger.warning("Pexels API retornou status %s para query '%s'", resp.status_code, query)
            return None

        data = resp.json()
        videos = data.get("videos", [])
        if not videos:
            return None

        chosen = random.choice(videos)
        video_files = chosen.get("video_files", [])

        best_file = None
        for vf in video_files:
            if vf.get("quality") == "hd" or (vf.get("width", 0) >= 720):
                best_file = vf
                break
        if not best_file and video_files:
            best_file = video_files[0]

        if not best_file:
            return None

        link = best_file.get("link")
        if not _is_safe_media_url(link):
            logger.warning("URL de mídia rejeitada por validação de segurança: %s", link)
            return None

        video_id = chosen.get("id")
        file_path = os.path.join(self.cache_dir, f"pexels_{video_id}.mp4")

        if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
            return file_path

        logger.info("Baixando B-Roll do Pexels: '%s'...", query)
        part_path = f"{file_path}.part"
        downloaded_bytes = 0
        try:
            with requests.get(link, stream=True, timeout=self.request_timeout + 10) as r:
                if r.status_code != 200:
                    return None
                with open(part_path, "wb") as f:
                    for chunk in r.iter_content(chunk_size=256 * 1024):
                        if chunk:
                            downloaded_bytes += len(chunk)
                            if downloaded_bytes > self.max_download_bytes:
                                raise ValueError("Download excedeu o limite máximo permitido.")
                            f.write(chunk)
            if downloaded_bytes == 0:
                raise ValueError("Arquivo baixado está vazio.")
            os.replace(part_path, file_path)
            return file_path
        except Exception as err:
            logger.warning("Falha no download de B-Roll '%s': %s", query, err)
            if os.path.exists(part_path):
                try:
                    os.remove(part_path)
                except OSError:
                    pass
            return None

    def _get_local_files(self) -> List[str]:
        valid_exts = (".mp4", ".mov", ".mkv", ".avi")
        files = []
        if not os.path.exists(self.local_dir):
            return files
        for root, _, filenames in os.walk(self.local_dir):
            for name in filenames:
                if name.lower().endswith(valid_exts):
                    full_path = os.path.join(root, name)
                    if os.path.getsize(full_path) > 0:
                        files.append(full_path)
        return files

    def _generate_procedural_background(self) -> str:
        """Gera um clipe de fundo dinâmico e cinematográfico com gradiente de partículas se nenhum vídeo existir."""
        output_file = os.path.join(self.cache_dir, "procedural_dark_bg.mp4")
        if os.path.exists(output_file) and os.path.getsize(output_file) > 0:
            return output_file

        from moviepy.editor import VideoClip

        def make_frame(t):
            h, w = 1920, 1080
            y = np.linspace(0, 1, h)[:, None]
            x = np.linspace(0, 1, w)[None, :]

            r = 15 + 15 * np.sin(y * 3 + t * 0.4)
            g = 18 + 12 * np.cos(x * 2 + t * 0.3)
            b = 28 + 20 * np.sin((x + y) * 2 + t * 0.5)

            frame = np.zeros((h, w, 3), dtype=np.uint8)
            frame[:, :, 0] = np.clip(r, 0, 255).astype(np.uint8)
            frame[:, :, 1] = np.clip(g, 0, 255).astype(np.uint8)
            frame[:, :, 2] = np.clip(b, 0, 255).astype(np.uint8)
            return frame

        clip = None
        try:
            clip = VideoClip(make_frame, duration=15.0)
            clip.write_videofile(
                output_file,
                fps=24,
                codec="libx264",
                audio=False,
                verbose=False,
                logger=None,
            )
        finally:
            if clip is not None:
                try:
                    clip.close()
                except Exception:
                    pass
        return output_file
