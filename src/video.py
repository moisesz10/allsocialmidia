import logging
import os
import random
from typing import Any, List, Optional, Tuple

import numpy as np
import PIL.Image

# Compatibilidade Pillow 10+ com MoviePy 1.0.3
if not hasattr(PIL.Image, "ANTIALIAS"):
    PIL.Image.ANTIALIAS = PIL.Image.Resampling.LANCZOS  # type: ignore[attr-defined]

from moviepy.editor import (
    AudioFileClip,
    ColorClip,
    CompositeAudioClip,
    CompositeVideoClip,
    VideoClip,
    VideoFileClip,
    concatenate_videoclips,
)

from src.interfaces import IVideoComposer
from src.models import AudioResult, ScriptResult, VideoConfig
from src.subtitles import HormoziSubtitleRenderer, normalize_hex_color

logger = logging.getLogger(__name__)


def _close_clips(clips: List[Any]) -> None:
    """Fecha com segurança uma lista de clips MoviePy para evitar vazamento de memória/FDs."""
    for clip in clips:
        if clip is not None:
            try:
                clip.close()
            except Exception:
                pass


class MoviePyVideoComposer(IVideoComposer):
    """Compositor de vídeo avançado com suporte a B-Roll dinâmico, legendas Hormozi e BGM Ducking."""

    def compose(
        self,
        script: ScriptResult,
        audio: AudioResult,
        bg_files: List[str],
        config: VideoConfig,
        output_path: str,
    ) -> str:
        """Renderiza o vídeo final unindo mídia de apoio, locução, trilha sonora e legendas."""
        if not audio.audio_path or not os.path.exists(audio.audio_path):
            raise FileNotFoundError(f"Arquivo de áudio não encontrado: {audio.audio_path}")

        total_duration = float(audio.duration or 0.0)
        if total_duration <= 0.0:
            raise ValueError("Duração do áudio deve ser maior que zero.")

        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
        logger.info("Iniciando composição do vídeo (%s - %.1fs)...", config.aspect_ratio, total_duration)

        opened_clips: List[Any] = []
        final_video = None
        final_audio = None

        try:
            bg_clip, bg_opened = self._prepare_background(
                bg_files=bg_files,
                target_duration=total_duration,
                target_size=(config.width, config.height),
                darken_opacity=config.darken_opacity,
            )
            opened_clips.extend(bg_opened)
            opened_clips.append(bg_clip)

            subtitle_renderer = HormoziSubtitleRenderer(config)
            subtitle_clips = subtitle_renderer.create_subtitle_clips(
                words=audio.words,
                video_size=(config.width, config.height),
            )
            opened_clips.extend(subtitle_clips)

            extra_clips = []
            if config.progress_bar:
                progress_clip = self._create_progress_bar(
                    duration=total_duration,
                    width=config.width,
                    height=config.height,
                    color=normalize_hex_color(config.highlight_color),
                )
                extra_clips.append(progress_clip)
                opened_clips.append(progress_clip)

            all_visual_clips = [bg_clip] + extra_clips + subtitle_clips
            final_video = CompositeVideoClip(
                all_visual_clips,
                size=(config.width, config.height),
            ).set_duration(total_duration)

            final_audio, audio_opened = self._mix_audio(
                voice_audio_path=audio.audio_path,
                total_duration=total_duration,
                bgm_name=config.bgm_track,
                bgm_volume=config.bgm_volume,
            )
            opened_clips.extend(audio_opened)
            final_video = final_video.set_audio(final_audio)

            temp_output = f"{output_path}.part.mp4"
            logger.info("Renderizando arquivo final em %s...", output_path)
            final_video.write_videofile(
                temp_output,
                fps=config.fps,
                codec="libx264",
                audio_codec="aac",
                threads=4,
                preset="fast",
                logger=None,
            )
            os.replace(temp_output, output_path)
            logger.info("Vídeo gerado com sucesso: %s", output_path)
            return output_path
        finally:
            _close_clips([final_video, final_audio])
            _close_clips(opened_clips)

    def _prepare_background(
        self,
        bg_files: List[str],
        target_duration: float,
        target_size: Tuple[int, int],
        darken_opacity: float,
    ) -> Tuple[VideoClip, List[Any]]:
        target_w, target_h = target_size
        valid_files = [f for f in bg_files if f and os.path.exists(f) and os.path.getsize(f) > 0]
        opened: List[Any] = []

        if not valid_files:
            base_clip = ColorClip(size=target_size, color=(20, 20, 25)).set_duration(target_duration)
            return base_clip, []

        clip_segments: List[Any] = []
        segment_duration = 5.0
        remaining = target_duration
        file_idx = 0
        failed_files = set()

        while remaining > 0 and len(failed_files) < len(valid_files):
            dur = min(segment_duration, remaining)
            fpath = valid_files[file_idx % len(valid_files)]
            file_idx += 1

            if fpath in failed_files:
                continue

            try:
                raw_clip = VideoFileClip(fpath)
                opened.append(raw_clip)

                if not raw_clip.duration or raw_clip.duration <= 0:
                    raise ValueError("Clipe sem duração válida.")

                clip_dur = min(dur, raw_clip.duration)
                start_t = 0.0
                if raw_clip.duration > clip_dur + 1.0:
                    start_t = random.uniform(0, max(0.1, raw_clip.duration - clip_dur - 0.5))

                sub = raw_clip.subclip(start_t, start_t + clip_dur)
                scaled = self._crop_and_resize(sub, target_w, target_h)
                opened.extend([sub, scaled])
                clip_segments.append(scaled)
                remaining -= clip_dur
            except Exception as err:
                logger.warning("Arquivo de B-Roll inválido '%s' ignorado: %s", fpath, err)
                failed_files.add(fpath)

        if not clip_segments:
            base_clip = ColorClip(size=target_size, color=(20, 20, 25)).set_duration(target_duration)
            return base_clip, opened

        if len(clip_segments) == 1:
            bg_video = clip_segments[0]
        else:
            bg_video = concatenate_videoclips(clip_segments, method="compose")
            opened.append(bg_video)

        bg_video = bg_video.set_duration(target_duration)

        dark_overlay = (
            ColorClip(size=target_size, color=(0, 0, 0))
            .set_opacity(min(0.95, max(0.0, darken_opacity)))
            .set_duration(target_duration)
        )
        opened.append(dark_overlay)

        return CompositeVideoClip([bg_video, dark_overlay]), opened

    def _crop_and_resize(self, clip: Any, target_w: int, target_h: int) -> Any:
        w, h = clip.size
        target_ratio = target_w / target_h
        current_ratio = w / h

        if current_ratio > target_ratio:
            new_w = max(2, int(h * target_ratio))
            x_center = w / 2
            clip = clip.crop(x1=int(x_center - new_w / 2), width=new_w, y1=0, height=h)
        else:
            new_h = max(2, int(w / target_ratio))
            y_center = h / 2
            clip = clip.crop(x1=0, width=w, y1=int(y_center - new_h / 2), height=new_h)

        return clip.resize((target_w, target_h))

    def _mix_audio(
        self,
        voice_audio_path: str,
        total_duration: float,
        bgm_name: Optional[str],
        bgm_volume: float,
        ducking_factor: float = 0.45,
    ) -> Tuple[Any, List[Any]]:
        """Mixa locução com trilha sonora aplicando audio ducking durante a fala."""
        opened: List[Any] = []
        voice_clip = AudioFileClip(voice_audio_path)
        opened.append(voice_clip)

        bgm_clip = None
        if bgm_name:
            safe_name = os.path.basename(bgm_name)
            possible_paths = [
                os.path.join("assets/music", f"{safe_name}.wav"),
                os.path.join("assets/music", f"{safe_name}.mp3"),
                os.path.join("assets/music", safe_name),
            ]
            for p in possible_paths:
                if os.path.exists(p):
                    try:
                        raw_bgm = AudioFileClip(p)
                        opened.append(raw_bgm)
                        bgm_duration = float(raw_bgm.duration or 0.0)
                        if bgm_duration <= 0.0:
                            raise ValueError("Música sem duração válida.")
                        if bgm_duration < total_duration:
                            from moviepy.audio.fx.audio_loop import audio_loop

                            raw_bgm = audio_loop(raw_bgm, duration=total_duration)
                        else:
                            raw_bgm = raw_bgm.subclip(0, total_duration)
                        opened.append(raw_bgm)

                        bgm_clip = self._apply_ducking(
                            bgm_clip=raw_bgm,
                            voice_clip=voice_clip,
                            base_volume=bgm_volume,
                            ducking_factor=ducking_factor,
                        )
                        opened.append(bgm_clip)
                        break
                    except Exception as err:
                        logger.warning("Aviso ao carregar música '%s': %s", bgm_name, err)
                        break

        if bgm_clip is not None:
            composite = CompositeAudioClip([bgm_clip, voice_clip]).set_duration(total_duration)
            return composite, opened
        return voice_clip, opened

    def _apply_ducking(
        self,
        bgm_clip: Any,
        voice_clip: AudioFileClip,
        base_volume: float,
        ducking_factor: float,
    ) -> Any:
        """Atenua o volume da trilha de fundo quando há energia vocal detectada."""
        try:

            def duck_filter(get_frame, t):
                bgm_frame = get_frame(t)
                try:
                    voice_sample = voice_clip.get_frame(t)
                    rms = float(np.sqrt(np.mean(np.square(voice_sample))))
                    gain = base_volume * ducking_factor if rms > 0.01 else base_volume
                except Exception:
                    gain = base_volume * ducking_factor
                return bgm_frame * gain

            return bgm_clip.fl(duck_filter)
        except Exception:
            return bgm_clip.volumex(base_volume)

    def _create_progress_bar(self, duration: float, width: int, height: int, color: str) -> VideoClip:
        """Cria uma barra de progresso horizontal fina no rodapé do vídeo."""
        hex_val = color.lstrip("#")
        rgb = tuple(int(hex_val[i : i + 2], 16) for i in (0, 2, 4))
        bar_h = 6

        def make_frame(t):
            progress = min(1.0, max(0.0, t / duration))
            current_w = max(1, int(width * progress))
            frame = np.zeros((bar_h, width, 3), dtype=np.uint8)
            frame[:, :current_w, :] = rgb
            return frame

        return VideoClip(make_frame, duration=duration).set_position((0, height - bar_h)).set_duration(duration)
