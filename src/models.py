from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


class JobStatus(str, Enum):
    """Estados padronizados de execução para tarefas e itens de lote."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


@dataclass
class CommunityPost:
    """Postagem para a aba Comunidade do YouTube."""

    content: str
    poll_options: Optional[List[str]] = None
    image_prompt: Optional[str] = None


@dataclass
class WordTiming:
    """Representa a minutagem de uma palavra individual falada."""

    word: str
    start: float
    end: float


@dataclass
class ScriptResult:
    """Representa o roteiro completo estruturado com metadados para mídias sociais."""

    niche: str
    topic: str
    hook: str
    body: str
    cta: str
    full_text: str
    title: str
    description: str
    video_type: str = "short"  # "short" ou "long"
    hashtags: List[str] = field(default_factory=list)
    b_roll_keywords: List[str] = field(default_factory=list)


@dataclass
class YouTubeContentPackage:
    """Pacote contendo o roteiro do vídeo curto e do vídeo longo, além do post na comunidade."""

    short_script: ScriptResult
    long_script: ScriptResult
    community_post: Optional[CommunityPost] = None


@dataclass
class AudioResult:
    """Resultado do processamento de áudio com timestamps precisos."""

    audio_path: str
    srt_path: str
    duration: float
    words: List[WordTiming] = field(default_factory=list)


@dataclass
class VideoConfig:
    """Configurações visuais e sonoras de composição do vídeo."""

    aspect_ratio: str = "9:16"  # "9:16", "16:9", "1:1"
    width: int = 1080
    height: int = 1920
    fps: int = 30
    font_path: str = "assets/fonts/Anton-Regular.ttf"
    font_size: int = 80
    highlight_color: str = "#FFE600"  # Amarelo Neon
    text_color: str = "#FFFFFF"
    stroke_color: str = "#000000"
    stroke_width: int = 6
    chunk_size: int = 2  # Quantidade de palavras visíveis por vez
    bgm_track: Optional[str] = "dark_stoic"  # Nome da faixa em assets/music
    bgm_volume: float = 0.15
    darken_opacity: float = 0.45
    zoom_effect: bool = True
    progress_bar: bool = True


@dataclass
class ProductionJobResult:
    """Relatório final de produção de um vídeo."""

    video_path: str
    script: ScriptResult
    duration: float
    metadata_path: str


@dataclass
class BatchItemResult:
    """Resultado individual de um item dentro de um lote de produção."""

    index: int
    topic: Optional[str]
    status: JobStatus
    outputs: List[ProductionJobResult] = field(default_factory=list)
    error: Optional[str] = None
    attempts: int = 1


@dataclass
class BatchReport:
    """Relatório consolidado de execução em lote."""

    batch_id: str
    output_dir: str
    total_requested: int
    items: List[BatchItemResult] = field(default_factory=list)
    schedule_csv_path: Optional[str] = None
    report_json_path: Optional[str] = None

    @property
    def completed_count(self) -> int:
        return sum(1 for item in self.items if item.status == JobStatus.COMPLETED)

    @property
    def failed_count(self) -> int:
        return sum(1 for item in self.items if item.status == JobStatus.FAILED)

    @property
    def pending_count(self) -> int:
        return sum(1 for item in self.items if item.status == JobStatus.PENDING)

    @property
    def cancelled_count(self) -> int:
        return sum(1 for item in self.items if item.status == JobStatus.CANCELLED)

    @property
    def skipped_count(self) -> int:
        return sum(1 for item in self.items if item.status == JobStatus.SKIPPED)
