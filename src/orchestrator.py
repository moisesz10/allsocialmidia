import csv
import dataclasses
import hashlib
import json
import logging
import os
import threading
import time
from datetime import datetime
from typing import Callable, Dict, List, Optional, Set

from src.interfaces import IAudioGenerator, IMediaFetcher, IScriptGenerator, IVideoComposer
from src.models import (
    BatchItemResult,
    BatchReport,
    JobStatus,
    ProductionJobResult,
    ScriptResult,
    VideoConfig,
    YouTubeContentPackage,
)

logger = logging.getLogger(__name__)


def _topic_fingerprint(niche: str, topic: Optional[str], index: int) -> str:
    """Gera identificador determinístico para evitar duplicidade e permitir retomada."""
    raw = f"{niche}::{(topic or '').strip().lower()}::{index}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


class SocialMediaVideoStudio:
    """Orquestrador principal e Estúdio de Produção de Vídeos para Mídias Sociais."""

    def __init__(
        self,
        script_gen: IScriptGenerator,
        audio_gen: IAudioGenerator,
        media_fetcher: IMediaFetcher,
        video_comp: IVideoComposer,
    ):
        self.script_gen = script_gen
        self.audio_gen = audio_gen
        self.media_fetcher = media_fetcher
        self.video_comp = video_comp
        self.last_batch_report: Optional[BatchReport] = None

    def _render_script_unit(
        self,
        script: ScriptResult,
        v_type: str,
        package_folder: str,
        voice: str,
        voice_rate: str,
        config: VideoConfig,
        notify: Callable[[str, int], None],
        percent_start: int,
        preserve_aspect: bool = False,
    ) -> ProductionJobResult:
        """Executa áudio, B-Roll, composição e empacotamento para um roteiro."""
        logger.info("Produzindo unidade '%s' | Título: %s", v_type.upper(), script.title)

        if preserve_aspect:
            current_config = dataclasses.replace(config)
        else:
            is_short = script.video_type == "short"
            current_config = dataclasses.replace(
                config,
                aspect_ratio="9:16" if is_short else "16:9",
                width=1080 if is_short else 1920,
                height=1920 if is_short else 1080,
            )

        notify(f"Gerando áudio ({v_type})...", percent_start + 5)
        audio_path = os.path.join(package_folder, f"narration_{v_type}.mp3")
        srt_path = os.path.join(package_folder, f"subtitles_{v_type}.srt")
        audio_result = self.audio_gen.generate(
            text=script.full_text,
            voice=voice,
            rate=voice_rate,
            output_audio=audio_path,
            output_subs=srt_path,
        )

        notify(f"Buscando B-Roll ({v_type})...", percent_start + 15)
        orientation = "landscape" if current_config.aspect_ratio == "16:9" else "portrait"
        bg_files = self.media_fetcher.fetch_backgrounds(
            keywords=script.b_roll_keywords,
            count=3,
            orientation=orientation,
        )

        notify(f"Renderizando vídeo ({v_type})...", percent_start + 25)
        final_video_path = os.path.join(package_folder, f"final_video_{v_type}.mp4")
        self.video_comp.compose(
            script=script,
            audio=audio_result,
            bg_files=bg_files,
            config=current_config,
            output_path=final_video_path,
        )

        notify(f"Empacotando metadados ({v_type})...", percent_start + 35)
        metadata_path = os.path.join(package_folder, f"post_metadata_{v_type}.json")
        copy_path = os.path.join(package_folder, f"social_copy_{v_type}.txt")

        metadata_dict = {
            "title": script.title,
            "niche": script.niche,
            "topic": script.topic,
            "hook": script.hook,
            "full_text": script.full_text,
            "description": script.description,
            "hashtags": script.hashtags,
            "video_type": script.video_type,
            "duration_seconds": round(audio_result.duration, 2),
            "voice": voice,
            "aspect_ratio": current_config.aspect_ratio,
        }

        with open(metadata_path, "w", encoding="utf-8") as f:
            json.dump(metadata_dict, f, ensure_ascii=False, indent=2)

        with open(copy_path, "w", encoding="utf-8") as f:
            f.write(f"📌 TÍTULO:\n{script.title}\n\n📝 COPY:\n{script.description}\n\n🎙️ TEXTO:\n{script.full_text}\n")

        return ProductionJobResult(
            video_path=final_video_path,
            script=script,
            duration=audio_result.duration,
            metadata_path=metadata_path,
        )

    def produce_single_video(
        self,
        niche: str = "stoic_philosophy",
        topic: Optional[str] = None,
        voice: str = "pt-BR-AntonioNeural",
        voice_rate: str = "+5%",
        config: Optional[VideoConfig] = None,
        output_dir: str = "output",
        progress_callback: Optional[Callable[[str, int], None]] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> ProductionJobResult:
        """Produz um único vídeo respeitando o aspect_ratio configurado."""

        def notify(stage: str, percent: int):
            if progress_callback:
                progress_callback(stage, percent)

        if cancel_event and cancel_event.is_set():
            raise InterruptedError("Produção cancelada antes de iniciar.")

        config = config or VideoConfig()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        video_folder = os.path.join(output_dir, f"video_{timestamp}")
        os.makedirs(video_folder, exist_ok=True)

        notify("Gerando roteiro com IA...", 10)
        package: YouTubeContentPackage = self.script_gen.generate(niche=niche, topic=topic)
        chosen_script = package.long_script if config.aspect_ratio == "16:9" else package.short_script

        if cancel_event and cancel_event.is_set():
            raise InterruptedError("Produção cancelada pelo usuário.")

        result = self._render_script_unit(
            script=chosen_script,
            v_type=chosen_script.video_type,
            package_folder=video_folder,
            voice=voice,
            voice_rate=voice_rate,
            config=config,
            notify=notify,
            percent_start=20,
            preserve_aspect=True,
        )
        notify("Vídeo finalizado com sucesso!", 100)
        return result

    def produce_youtube_package(
        self,
        niche: str = "stoic_philosophy",
        topic: Optional[str] = None,
        voice: str = "pt-BR-AntonioNeural",
        voice_rate: str = "+5%",
        config: Optional[VideoConfig] = None,
        output_dir: str = "output",
        progress_callback: Optional[Callable[[str, int], None]] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> List[ProductionJobResult]:
        """Executa o pipeline completo de produção de um pacote YouTube (Short + Longo)."""

        def notify(stage: str, percent: int):
            if progress_callback:
                progress_callback(stage, percent)
            logger.info("[%d%%] %s", percent, stage)

        if cancel_event and cancel_event.is_set():
            raise InterruptedError("Produção cancelada antes de iniciar.")

        config = config or VideoConfig()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        package_folder = os.path.join(output_dir, f"package_{timestamp}")
        os.makedirs(package_folder, exist_ok=True)

        notify("Gerando pacote estratégico de roteiros com IA...", 10)
        package: YouTubeContentPackage = self.script_gen.generate(niche=niche, topic=topic)

        if cancel_event and cancel_event.is_set():
            raise InterruptedError("Produção cancelada após geração do roteiro.")

        short_result = self._render_script_unit(
            script=package.short_script,
            v_type="short",
            package_folder=package_folder,
            voice=voice,
            voice_rate=voice_rate,
            config=config,
            notify=notify,
            percent_start=10,
            preserve_aspect=False,
        )

        if cancel_event and cancel_event.is_set():
            raise InterruptedError("Produção cancelada após renderização do Short.")

        long_result = self._render_script_unit(
            script=package.long_script,
            v_type="long",
            package_folder=package_folder,
            voice=voice,
            voice_rate=voice_rate,
            config=config,
            notify=notify,
            percent_start=50,
            preserve_aspect=False,
        )

        notify("Pacote YouTube finalizado com sucesso!", 100)
        return [short_result, long_result]

    def produce_batch(
        self,
        count: int = 3,
        niche: str = "stoic_philosophy",
        custom_topics: Optional[List[str]] = None,
        voice: str = "pt-BR-AntonioNeural",
        voice_rate: str = "+5%",
        config: Optional[VideoConfig] = None,
        output_dir: str = "output",
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        cancel_event: Optional[threading.Event] = None,
        resume_dir: Optional[str] = None,
        max_item_retries: int = 1,
    ) -> List[ProductionJobResult]:
        """Gera uma esteira de múltiplos vídeos em lote com rastreamento, retomada e relatório."""
        batch_timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        batch_dir = resume_dir or os.path.join(output_dir, f"batch_{batch_timestamp}")
        os.makedirs(batch_dir, exist_ok=True)

        manifest_path = os.path.join(batch_dir, "batch_manifest.json")
        completed_fingerprints: Set[str] = set()
        if os.path.exists(manifest_path):
            try:
                with open(manifest_path, "r", encoding="utf-8") as mf:
                    manifest_data = json.load(mf)
                    completed_fingerprints = set(manifest_data.get("completed_fingerprints", []))
            except Exception as err:
                logger.warning("Não foi possível ler manifesto de retomada: %s", err)

        report = BatchReport(
            batch_id=os.path.basename(batch_dir),
            output_dir=batch_dir,
            total_requested=count,
        )

        results: List[ProductionJobResult] = []
        csv_rows: List[Dict[str, str]] = []
        seen_topics: Set[str] = set()

        logger.info("Iniciando produção em lote: %d itens | Destino: %s", count, batch_dir)

        for i in range(count):
            topic = custom_topics[i] if custom_topics and i < len(custom_topics) else None

            if cancel_event and cancel_event.is_set():
                logger.warning("Lote cancelado no item %d/%d.", i + 1, count)
                report.items.append(
                    BatchItemResult(
                        index=i + 1, topic=topic, status=JobStatus.CANCELLED, error="Cancelado pelo usuário"
                    )
                )
                continue

            fp = _topic_fingerprint(niche, topic, i)
            if fp in completed_fingerprints:
                logger.info("Item %d/%d já concluído anteriormente (pulando duplicidade).", i + 1, count)
                report.items.append(BatchItemResult(index=i + 1, topic=topic, status=JobStatus.SKIPPED))
                continue

            if topic:
                norm_topic = topic.strip().lower()
                if norm_topic in seen_topics:
                    logger.warning("Tópico duplicado detectado no lote ('%s'), pulando item %d.", topic, i + 1)
                    report.items.append(
                        BatchItemResult(
                            index=i + 1,
                            topic=topic,
                            status=JobStatus.SKIPPED,
                            error="Tópico duplicado no mesmo lote",
                        )
                    )
                    continue
                seen_topics.add(norm_topic)

            if progress_callback:
                progress_callback(i + 1, count, f"Iniciando vídeo {i + 1}/{count}")

            item_result = BatchItemResult(index=i + 1, topic=topic, status=JobStatus.RUNNING)
            last_err: Optional[str] = None

            for attempt in range(1, max(1, max_item_retries) + 1):
                item_result.attempts = attempt
                try:
                    package_results = self.produce_youtube_package(
                        niche=niche,
                        topic=topic,
                        voice=voice,
                        voice_rate=voice_rate,
                        config=config,
                        output_dir=batch_dir,
                        cancel_event=cancel_event,
                    )
                    item_result.outputs = package_results
                    item_result.status = JobStatus.COMPLETED
                    results.extend(package_results)

                    completed_fingerprints.add(fp)
                    self._save_manifest(manifest_path, completed_fingerprints)

                    for result in package_results:
                        csv_rows.append(
                            {
                                "video_id": f"video_{i + 1:02d}_{result.script.video_type}",
                                "titulo": result.script.title,
                                "nicho": result.script.niche,
                                "duracao_segundos": f"{result.duration:.1f}",
                                "legenda_post": result.script.description.replace("\n", " "),
                                "hashtags": " ".join(result.script.hashtags),
                                "caminho_arquivo_video": result.video_path,
                            }
                        )
                    last_err = None
                    break
                except InterruptedError as cancel_err:
                    item_result.status = JobStatus.CANCELLED
                    item_result.error = str(cancel_err)
                    last_err = None
                    break
                except Exception as err:
                    last_err = str(err)
                    logger.error("Falha no item %d/%d (tentativa %d): %s", i + 1, count, attempt, err)
                    if attempt < max_item_retries:
                        time.sleep(1.0)

            if last_err is not None:
                item_result.status = JobStatus.FAILED
                item_result.error = last_err

            report.items.append(item_result)

            if i < count - 1 and not (cancel_event and cancel_event.is_set()):
                time.sleep(1)

        schedule_csv = os.path.join(batch_dir, "cronograma_publicacoes.csv")
        with open(schedule_csv, "w", newline="", encoding="utf-8") as csvfile:
            fieldnames = [
                "video_id",
                "titulo",
                "nicho",
                "duracao_segundos",
                "legenda_post",
                "hashtags",
                "caminho_arquivo_video",
            ]
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(csv_rows)

        report.schedule_csv_path = schedule_csv
        report_json = os.path.join(batch_dir, "batch_report.json")
        report.report_json_path = report_json
        self._save_batch_report(report, report_json)
        self.last_batch_report = report

        logger.info(
            "Lote %s finalizado | Concluídos: %d | Falhas: %d | Cancelados: %d | Pulados: %d",
            report.batch_id,
            report.completed_count,
            report.failed_count,
            report.cancelled_count,
            report.skipped_count,
        )
        return results

    def _save_manifest(self, path: str, completed_fingerprints: Set[str]) -> None:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"completed_fingerprints": sorted(completed_fingerprints)}, f, indent=2)

    def _save_batch_report(self, report: BatchReport, path: str) -> None:
        payload = {
            "batch_id": report.batch_id,
            "output_dir": report.output_dir,
            "total_requested": report.total_requested,
            "summary": {
                "completed": report.completed_count,
                "failed": report.failed_count,
                "pending": report.pending_count,
                "cancelled": report.cancelled_count,
                "skipped": report.skipped_count,
            },
            "schedule_csv_path": report.schedule_csv_path,
            "items": [
                {
                    "index": item.index,
                    "topic": item.topic,
                    "status": item.status.value,
                    "attempts": item.attempts,
                    "error": item.error,
                    "outputs": [o.video_path for o in item.outputs],
                }
                for item in report.items
            ],
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
