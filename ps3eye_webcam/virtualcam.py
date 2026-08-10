"""Saída para a OBS Virtual Camera.

É essa câmera virtual — não a PS3 Eye — que os aplicativos vão enxergar. O
filtro `PS3 Eye Universal` só existe no DirectShow, e Meet, Zoom e Teams usam
Media Foundation e o ignoram. A OBS Virtual Camera é aceita por praticamente
tudo, então ela é a ponte.
"""

from __future__ import annotations

import numpy as np


class VirtualCamError(Exception):
    """A câmera virtual não pôde ser aberta."""


class VirtualCam:
    """Envolve o pyvirtualcam, enviando frames BGR direto, sem conversão."""

    def __init__(self, width: int = 640, height: int = 480, fps: int = 30) -> None:
        self.width = width
        self.height = height
        self.fps = fps
        self._cam = None

    @property
    def is_running(self) -> bool:
        return self._cam is not None

    @property
    def device(self) -> str:
        return getattr(self._cam, "device", "")

    def start(self) -> None:
        """Abre a câmera virtual. Idempotente."""
        if self._cam is not None:
            return
        try:
            import pyvirtualcam
            from pyvirtualcam import PixelFormat

            self._cam = pyvirtualcam.Camera(
                width=self.width,
                height=self.height,
                fps=self.fps,
                fmt=PixelFormat.BGR,  # evita um cvtColor por frame
                print_fps=False,
            )
        except Exception as exc:
            raise VirtualCamError(
                "A câmera virtual não abriu.\n\n"
                f"Detalhe: {exc}\n\n"
                "Se esta é a primeira vez, abra o OBS Studio uma vez e clique em "
                "'Iniciar Câmera Virtual' para registrá-la no sistema. "
                "Se já usou antes, algum outro programa pode estar ocupando ela."
            ) from exc

    def send(self, frame: np.ndarray) -> None:
        """Publica um frame BGR. Tamanho diferente do configurado é reajustado."""
        if self._cam is None:
            return
        if frame.shape[0] != self.height or frame.shape[1] != self.width:
            import cv2

            frame = cv2.resize(frame, (self.width, self.height), interpolation=cv2.INTER_LINEAR)
        self._cam.send(frame)

    def stop(self) -> None:
        if self._cam is not None:
            try:
                self._cam.close()
            except Exception:
                pass
            self._cam = None
