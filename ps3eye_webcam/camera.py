"""Captura da PS3 Eye pelo filtro DirectShow `PS3 Eye Universal`.

O dispositivo é aberto por NOME, nunca por índice fixo: os índices do DirectShow
mudam quando outras câmeras entram ou saem do sistema, e abrir a câmera errada
é um jeito silencioso de estragar uma reunião.
"""

from __future__ import annotations

import cv2
import numpy as np

DEVICE_HINTS = ("ps3 eye", "ps3eye", "playstation eye")


class CameraError(Exception):
    """Problema ao localizar ou abrir a câmera."""


def list_devices() -> list[str]:
    """Nomes de todas as fontes de vídeo DirectShow, na ordem em que o OpenCV as indexa."""
    try:
        from pygrabber.dshow_graph import FilterGraph

        return list(FilterGraph().get_input_devices())
    except Exception as exc:  # pygrabber depende de COM; se falhar, seguimos sem nomes
        raise CameraError(f"não foi possível listar as câmeras do sistema: {exc}") from exc


def find_device(hints: tuple[str, ...] = DEVICE_HINTS) -> tuple[int, str]:
    """Localiza a PS3 Eye entre as fontes DirectShow.

    Retorna (índice, nome). Levanta CameraError com a lista completa de
    dispositivos quando não encontra — sem isso, diagnosticar vira adivinhação.
    """
    devices = list_devices()
    for i, name in enumerate(devices):
        low = name.lower()
        if any(h in low for h in hints):
            return i, name
    listed = "\n".join(f"  [{i}] {n}" for i, n in enumerate(devices)) or "  (nenhuma)"
    raise CameraError(
        "A PS3 Eye não foi encontrada entre as câmeras do sistema.\n\n"
        f"Câmeras disponíveis:\n{listed}\n\n"
        "Verifique se ela está conectada e se o driver PS3 Eye Universal está instalado."
    )


class Camera:
    """Uma câmera DirectShow aberta, com troca de modo e reconexão."""

    def __init__(self, width: int = 640, height: int = 480, fps: int = 30) -> None:
        self.width = width
        self.height = height
        self.fps = fps
        self.index: int | None = None
        self.name: str = ""
        self._cap: cv2.VideoCapture | None = None

    @property
    def is_open(self) -> bool:
        return self._cap is not None and self._cap.isOpened()

    def open(self) -> None:
        """Abre a câmera no modo configurado. Idempotente."""
        self.release()
        self.index, self.name = find_device()
        cap = cv2.VideoCapture(self.index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            raise CameraError(
                f"A câmera '{self.name}' foi encontrada mas não abriu.\n\n"
                "Normalmente isso significa que outro programa já está usando ela — "
                "OBS, Teams, Zoom, Discord ou o navegador. Feche o outro programa e tente de novo."
            )
        self._cap = cap
        self._apply_mode()

        # Descarta os primeiros frames: a troca de modo leva um instante e os
        # primeiros quadros costumam vir pretos ou no modo antigo.
        for _ in range(5):
            cap.read()

    def _apply_mode(self) -> None:
        cap = self._cap
        if cap is None:
            return
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_FPS, self.fps)

    def set_mode(self, width: int, height: int, fps: int) -> None:
        """Troca resolução/FPS. Reabre a câmera, que é o único jeito confiável no DirectShow."""
        self.width, self.height, self.fps = width, height, fps
        if self.is_open:
            self.open()

    @property
    def actual_mode(self) -> tuple[int, int]:
        if self._cap is None:
            return (0, 0)
        return (
            int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        )

    def read(self) -> np.ndarray | None:
        """Um frame BGR, ou None se a leitura falhou (USB caiu, câmera sumiu)."""
        if self._cap is None:
            return None
        ok, frame = self._cap.read()
        if not ok or frame is None or frame.size == 0:
            return None
        return frame

    def open_driver_panel(self) -> bool:
        """Abre o painel de propriedades nativo do driver.

        O filtro DirectShow da PS3 Eye não expõe exposição/ganho via OpenCV
        (todos os CAP_PROP retornam -1), mas o painel próprio do driver costuma
        dar acesso a eles. É a única via de controle de hardware que temos.
        """
        if self._cap is None:
            return False
        try:
            return bool(self._cap.set(cv2.CAP_PROP_SETTINGS, 1))
        except cv2.error:
            return False

    def release(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None
