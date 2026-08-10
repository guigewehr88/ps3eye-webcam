"""Máscara de pessoa via MediaPipe ImageSegmenter.

O modelo (`selfie_segmenter.tflite`) roda em resolução reduzida e a máscara é
ampliada de volta: medido nesta máquina, 8,7 ms/frame a 256x192 contra 10,2 ms
a 256x256, com qualidade equivalente para 640x480.
"""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np

MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "selfie_segmenter.tflite"
INFER_SIZE = (256, 192)  # 4:3, igual ao quadro da PS3 Eye


class SegmentationUnavailable(Exception):
    """MediaPipe ou o arquivo de modelo não estão disponíveis."""


class Segmenter:
    """Produz uma máscara alpha (1 = pessoa, 0 = fundo) do tamanho do frame."""

    def __init__(self, model_path: Path | str = MODEL_PATH) -> None:
        model_path = Path(model_path)
        if not model_path.exists():
            raise SegmentationUnavailable(
                f"Modelo de segmentação não encontrado em:\n{model_path}\n\n"
                "Rode tools/download_model.py para baixá-lo."
            )
        try:
            from mediapipe.tasks.python import BaseOptions
            from mediapipe.tasks.python import vision
            import mediapipe as mp
        except ImportError as exc:
            raise SegmentationUnavailable(f"mediapipe não pôde ser importado: {exc}") from exc

        self._mp = mp
        options = vision.ImageSegmenterOptions(
            base_options=BaseOptions(model_asset_path=str(model_path)),
            running_mode=vision.RunningMode.VIDEO,
            output_category_mask=False,
            output_confidence_masks=True,
        )
        self._segmenter = vision.ImageSegmenter.create_from_options(options)
        self._prev_mask: np.ndarray | None = None
        self._timestamp = 0

    def mask(self, frame: np.ndarray, smooth: float = 0.5,
             feather: int = 9, threshold: float = 0.5) -> tuple[np.ndarray, float]:
        """Máscara float32 (H, W) em 0..1 e o custo em ms.

        `smooth` é a média móvel exponencial entre frames: sem ela o contorno
        pisca a cada quadro, o que incomoda muito mais que uma borda imprecisa.
        """
        started = time.perf_counter()
        h, w = frame.shape[:2]

        small = cv2.resize(frame, INFER_SIZE, interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)

        # O modo VIDEO exige timestamps estritamente crescentes.
        self._timestamp += 1
        result = self._segmenter.segment_for_video(image, self._timestamp)
        raw = np.asarray(result.confidence_masks[-1].numpy_view(), dtype=np.float32)
        if raw.ndim == 3:
            raw = raw[..., 0]

        # Suavização temporal na resolução pequena: mais barato e igualmente eficaz.
        if smooth > 0 and self._prev_mask is not None and self._prev_mask.shape == raw.shape:
            raw = self._prev_mask * smooth + raw * (1.0 - smooth)
        self._prev_mask = raw

        full = cv2.resize(raw, (w, h), interpolation=cv2.INTER_LINEAR)

        # Empurra a máscara para 0 ou 1 em torno do limiar, deixando só uma
        # faixa estreita de transição — depois o feather amacia essa faixa.
        full = np.clip((full - threshold) * 6.0 + 0.5, 0.0, 1.0)

        if feather >= 3:
            k = int(feather) | 1  # o kernel gaussiano precisa ser ímpar
            full = cv2.GaussianBlur(full, (k, k), 0)

        return full, (time.perf_counter() - started) * 1000.0

    def close(self) -> None:
        try:
            self._segmenter.close()
        except Exception:
            pass
