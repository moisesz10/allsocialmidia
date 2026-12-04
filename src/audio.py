import asyncio
import concurrent.futures
import logging
import os
import time
from typing import List

import edge_tts
from moviepy.editor import AudioFileClip

from src.interfaces import IAudioGenerator
from src.models import AudioResult, WordTiming

logger = logging.getLogger(__name__)

AVAILABLE_VOICES = {
    "pt-BR-AntonioNeural": "Antonio (PT-BR, Profundo & Sério)",
    "pt-BR-FranciscaNeural": "Francisca (PT-BR, Clara & Envolvente)",
    "pt-BR-ThalitaNeural": "Thalita (PT-BR, Jovem & Dinâmica)",
    "pt-BR-NicolauNeural": "Nicolau (PT-BR, Narrador Clássico)",
    "pt-BR-ValerioNeural": "Valério (PT-BR, Enérgico)",
    "en-US-ChristopherNeural": "Christopher (EN-US, Masculino)",
    "en-US-JennyNeural": "Jenny (EN-US, Feminino)",
    "es-ES-AlvaroNeural": "Alvaro (ES-ES, Masculino)",
}


def _run_coro_sync(coro):
    """Executa uma corrotina com segurança mesmo se já houver um event loop ativo."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


class EdgeTTSAudioGenerator(IAudioGenerator):
    """Gerador de áudio neural de alta qualidade com extração de minutagem por palavra."""

    def __init__(
        self,
        default_voice: str = "pt-BR-AntonioNeural",
        max_retries: int = 3,
        timeout_seconds: float = 60.0,
    ):
        self.default_voice = default_voice
        self.max_retries = max(1, max_retries)
        self.timeout_seconds = max(5.0, timeout_seconds)

    def generate(
        self,
        text: str,
        voice: str = "pt-BR-AntonioNeural",
        rate: str = "+5%",
        pitch: str = "+0Hz",
        output_audio: str = "output/temp_audio.mp3",
        output_subs: str = "output/temp_subs.srt",
    ) -> AudioResult:
        """Gera o áudio, salva o arquivo e extrai a minutagem de cada palavra."""
        clean_text = (text or "").strip()
        if not clean_text:
            raise ValueError("O texto para narração TTS não pode estar vazio.")

        chosen_voice = voice or self.default_voice
        os.makedirs(os.path.dirname(output_audio) or ".", exist_ok=True)
        os.makedirs(os.path.dirname(output_subs) or ".", exist_ok=True)

        temp_audio = f"{output_audio}.part"
        words_timing: List[WordTiming] = []
        last_err: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                words_timing = _run_coro_sync(
                    asyncio.wait_for(
                        self._generate_speech_async(
                            text=clean_text,
                            voice=chosen_voice,
                            rate=rate,
                            pitch=pitch,
                            audio_path=temp_audio,
                            srt_path=output_subs,
                        ),
                        timeout=self.timeout_seconds,
                    )
                )
                if not os.path.exists(temp_audio) or os.path.getsize(temp_audio) == 0:
                    raise RuntimeError("Arquivo de áudio gerado está vazio.")
                os.replace(temp_audio, output_audio)
                break
            except Exception as err:
                last_err = err
                if os.path.exists(temp_audio):
                    try:
                        os.remove(temp_audio)
                    except OSError:
                        pass
                logger.warning(
                    "Tentativa %d/%d de geração TTS falhou: %s",
                    attempt,
                    self.max_retries,
                    err,
                )
                if attempt < self.max_retries:
                    time.sleep(1.5 * attempt)
        else:
            raise RuntimeError(f"Falha ao gerar áudio Edge-TTS após {self.max_retries} tentativas: {last_err}")

        duration = 0.0
        if os.path.exists(output_audio):
            clip = None
            try:
                clip = AudioFileClip(output_audio)
                duration = float(clip.duration or 0.0)
            except Exception as err:
                logger.warning("Não foi possível ler duração via AudioFileClip: %s", err)
                if words_timing:
                    duration = words_timing[-1].end + 0.3
            finally:
                if clip is not None:
                    try:
                        clip.close()
                    except Exception:
                        pass

        if not words_timing and duration > 0:
            words_timing = self._estimate_word_timings(clean_text, 0.0, duration)

        return AudioResult(
            audio_path=output_audio,
            srt_path=output_subs,
            duration=duration,
            words=words_timing,
        )

    async def _generate_speech_async(
        self,
        text: str,
        voice: str,
        rate: str,
        pitch: str,
        audio_path: str,
        srt_path: str,
    ) -> List[WordTiming]:
        communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
        submaker = edge_tts.SubMaker()
        words_timing: List[WordTiming] = []

        with open(audio_path, "wb") as audio_file:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    audio_file.write(chunk["data"])
                elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                    try:
                        submaker.feed(chunk)
                    except Exception:
                        pass

                    start_sec = chunk["offset"] / 10_000_000.0
                    duration_sec = chunk["duration"] / 10_000_000.0

                    if chunk["type"] == "WordBoundary":
                        clean_word = chunk["text"].strip()
                        if clean_word:
                            words_timing.append(
                                WordTiming(
                                    word=clean_word,
                                    start=start_sec,
                                    end=start_sec + duration_sec,
                                )
                            )
                    elif chunk["type"] == "SentenceBoundary":
                        sentence_words = self._estimate_word_timings(chunk["text"], start_sec, duration_sec)
                        words_timing.extend(sentence_words)

        try:
            srt_content = submaker.get_srt()
            with open(srt_path, "w", encoding="utf-8") as srt_file:
                srt_file.write(srt_content)
        except Exception as err:
            logger.debug("Aviso ao salvar SRT do edge-tts: %s", err)

        return words_timing

    def _estimate_word_timings(self, text: str, start_sec: float, duration_sec: float) -> List[WordTiming]:
        """Interpola a minutagem de cada palavra dentro de uma frase falada proporcionalmente ao tamanho."""
        raw_words = text.strip().split()
        if not raw_words or duration_sec <= 0:
            return []

        total_chars = sum(max(1, len(w)) for w in raw_words)
        words: List[WordTiming] = []
        current_time = start_sec

        for word in raw_words:
            word_duration = (max(1, len(word)) / total_chars) * duration_sec
            words.append(
                WordTiming(
                    word=word,
                    start=round(current_time, 3),
                    end=round(current_time + word_duration, 3),
                )
            )
            current_time += word_duration

        return words
