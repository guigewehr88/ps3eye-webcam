"""Persistência dos ajustes do usuário."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("APPDATA", str(Path.home()))) / "ps3eye-webcam"
CONFIG_PATH = CONFIG_DIR / "config.json"


@dataclass
class Settings:
    """Todos os ajustes ajustáveis pela janela, com padrões sensatos para a PS3 Eye."""

    # captura
    width: int = 640
    height: int = 480
    fps: int = 30

    # correção de imagem (por software: o filtro DirectShow não expõe o sensor)
    gain: float = 1.15
    gamma: float = 0.85
    wb_red: float = 1.0
    wb_blue: float = 1.0

    # geometria
    mirror: bool = True
    rotate180: bool = False

    # fundo
    seg_enabled: bool = True
    bg_mode: str = "off"  # off | blur | image | color
    blur_strength: int = 18
    bg_image_path: str = ""
    bg_color: str = "#20635c"
    feather: int = 9
    mask_smooth: float = 0.5
    threshold: float = 0.5

    # áudio
    mic_device: int = -1  # -1 = detecção automática

    def clamped(self) -> "Settings":
        """Corrige valores fora de faixa vindos de um JSON editado à mão."""
        self.gain = min(max(self.gain, 0.2), 4.0)
        self.gamma = min(max(self.gamma, 0.3), 3.0)
        self.wb_red = min(max(self.wb_red, 0.4), 2.5)
        self.wb_blue = min(max(self.wb_blue, 0.4), 2.5)
        self.blur_strength = int(min(max(self.blur_strength, 1), 60))
        self.feather = int(min(max(self.feather, 0), 41))
        self.mask_smooth = min(max(self.mask_smooth, 0.0), 0.95)
        self.threshold = min(max(self.threshold, 0.05), 0.95)
        if self.bg_mode not in ("off", "blur", "image", "color"):
            self.bg_mode = "off"
        return self


def load() -> Settings:
    """Lê o config do disco. Qualquer problema cai nos padrões, sem quebrar o app."""
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        known = {f.name for f in fields(Settings)}
        return Settings(**{k: v for k, v in raw.items() if k in known}).clamped()
    except (OSError, ValueError, TypeError):
        return Settings()


def save(settings: Settings) -> None:
    """Grava o config. Falha de escrita não pode derrubar a webcam no meio de uma reunião."""
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump(asdict(settings), fh, indent=2)
    except OSError:
        pass
