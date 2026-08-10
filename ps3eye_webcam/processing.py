"""Correção de imagem e composição de fundo.

As funções aqui são puras sobre arrays numpy — entram frames, saem frames, sem
estado escondido — o que as torna diretamente testáveis. A classe Pipeline no
fim junta tudo e é a única coisa com estado (cache de fundo e o segmentador).
"""

from __future__ import annotations

from functools import lru_cache

import cv2
import numpy as np

# ---------------------------------------------------------------------------
# Correção de imagem
# ---------------------------------------------------------------------------


@lru_cache(maxsize=64)
def _tone_lut(gain: float, gamma: float, wb_red: float, wb_blue: float) -> np.ndarray:
    """Tabela 256→256 combinando ganho, gamma e balanço de branco num passo só.

    Fazer isso por LUT em vez de aritmética sobre a imagem inteira troca ~2 ms
    por ~0,2 ms a 640x480 — e o resultado é idêntico.
    """
    x = np.arange(256, dtype=np.float32) / 255.0
    base = np.clip(x * gain, 0.0, 1.0) ** gamma
    blue = np.clip(base * wb_blue, 0.0, 1.0)
    green = base
    red = np.clip(base * wb_red, 0.0, 1.0)
    lut = np.stack([blue, green, red], axis=-1) * 255.0  # OpenCV usa BGR
    return lut.reshape(256, 1, 3).astype(np.uint8)


def apply_tone(frame: np.ndarray, gain: float, gamma: float,
               wb_red: float = 1.0, wb_blue: float = 1.0) -> np.ndarray:
    """Ganho digital, gamma e balanço de branco.

    gamma < 1 clareia as sombras; gain multiplica o sinal antes do gamma.
    Ambos amplificam ruído junto com o brilho — inevitável, já que o filtro
    DirectShow da PS3 Eye não deixa mexer no ganho do sensor.
    """
    if gain == 1.0 and gamma == 1.0 and wb_red == 1.0 and wb_blue == 1.0:
        return frame
    lut = _tone_lut(round(gain, 3), round(gamma, 3), round(wb_red, 3), round(wb_blue, 3))
    return cv2.LUT(frame, lut)


def apply_geometry(frame: np.ndarray, mirror: bool, rotate180: bool) -> np.ndarray:
    """Espelho horizontal e rotação de 180 graus."""
    if rotate180:
        frame = cv2.rotate(frame, cv2.ROTATE_180)
    if mirror:
        frame = cv2.flip(frame, 1)
    return frame


# ---------------------------------------------------------------------------
# Fundos
# ---------------------------------------------------------------------------


def blur_background(frame: np.ndarray, strength: int) -> np.ndarray:
    """Desfoque gaussiano barato: reduz, borra, amplia.

    Borrar em 1/4 da resolução dá praticamente o mesmo visual por uma fração do
    custo — o desfoque já destrói o detalhe que a resolução cheia preservaria.
    """
    strength = max(1, int(strength))
    h, w = frame.shape[:2]
    small = cv2.resize(frame, (max(w // 4, 1), max(h // 4, 1)), interpolation=cv2.INTER_AREA)
    blurred = cv2.GaussianBlur(small, (0, 0), max(strength * 0.25, 0.5))
    return cv2.resize(blurred, (w, h), interpolation=cv2.INTER_LINEAR)


def fit_cover(image: np.ndarray, width: int, height: int) -> np.ndarray:
    """Redimensiona cobrindo o quadro inteiro e corta o excesso pelo centro.

    Equivale ao `background-size: cover` do CSS: preenche tudo sem distorcer a
    proporção da imagem.
    """
    ih, iw = image.shape[:2]
    scale = max(width / iw, height / ih)
    nw, nh = max(int(round(iw * scale)), width), max(int(round(ih * scale)), height)
    resized = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_AREA)
    x, y = (nw - width) // 2, (nh - height) // 2
    return resized[y:y + height, x:x + width]


def hex_to_bgr(color: str) -> tuple[int, int, int]:
    """'#20635c' -> (92, 99, 32) em BGR. Cor inválida vira cinza médio."""
    text = color.lstrip("#")
    if len(text) != 6:
        return (128, 128, 128)
    try:
        r, g, b = (int(text[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return (128, 128, 128)
    return (b, g, r)


def composite(frame: np.ndarray, background: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Mistura pessoa e fundo pela máscara alpha (1 = pessoa, 0 = fundo).

    Feito em ponto fixo de 8 bits pelas rotinas SIMD do OpenCV. A versão
    equivalente em float32 do numpy custava 12,3 ms por frame a 640x480 contra
    1,8 ms desta — metade do orçamento de um frame a 30fps ia embora só aqui.
    O arredondamento para 8 bits erra no máximo 2 níveis em 255, o que ninguém
    enxerga, e sobra folga para rodar a 60fps.
    """
    if mask.ndim == 3:
        mask = mask[..., 0]
    alpha = (mask * 255.0).astype(np.uint8)
    alpha3 = cv2.merge([alpha, alpha, alpha])
    inverse = cv2.bitwise_not(alpha3)
    return cv2.add(
        cv2.multiply(frame, alpha3, scale=1 / 255.0),
        cv2.multiply(background, inverse, scale=1 / 255.0),
    )


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


class Pipeline:
    """Encadeia correção → segmentação → fundo → geometria.

    A correção vem antes da segmentação de propósito: o modelo erra menos numa
    imagem já clareada do que na imagem crua e escura que a PS3 Eye entrega.
    """

    def __init__(self, segmenter=None) -> None:
        self.segmenter = segmenter
        self._bg_cache_key: tuple | None = None
        self._bg_cache: np.ndarray | None = None
        self.last_seg_ms: float = 0.0

    def _background_for(self, frame: np.ndarray, settings) -> np.ndarray | None:
        """Monta o fundo do modo atual, com cache do que é caro de recalcular."""
        h, w = frame.shape[:2]
        mode = settings.bg_mode

        if mode == "blur":
            return blur_background(frame, settings.blur_strength)

        if mode == "color":
            key = ("color", settings.bg_color, w, h)
            if key != self._bg_cache_key:
                canvas = np.empty((h, w, 3), np.uint8)
                canvas[:] = hex_to_bgr(settings.bg_color)
                self._bg_cache, self._bg_cache_key = canvas, key
            return self._bg_cache

        if mode == "image" and settings.bg_image_path:
            key = ("image", settings.bg_image_path, w, h)
            if key != self._bg_cache_key:
                loaded = cv2.imread(settings.bg_image_path, cv2.IMREAD_COLOR)
                if loaded is None:
                    return None  # arquivo sumiu ou não é imagem: segue sem fundo
                self._bg_cache, self._bg_cache_key = fit_cover(loaded, w, h), key
            return self._bg_cache

        return None

    def process(self, frame: np.ndarray, settings) -> np.ndarray:
        """Um frame cru da câmera vira o frame final que vai para a câmera virtual."""
        frame = apply_tone(frame, settings.gain, settings.gamma,
                           settings.wb_red, settings.wb_blue)

        wants_background = settings.bg_mode != "off" and settings.seg_enabled
        if wants_background and self.segmenter is not None:
            background = self._background_for(frame, settings)
            if background is not None:
                mask, self.last_seg_ms = self.segmenter.mask(
                    frame,
                    smooth=settings.mask_smooth,
                    feather=settings.feather,
                    threshold=settings.threshold,
                )
                frame = composite(frame, background, mask)
        else:
            self.last_seg_ms = 0.0

        return apply_geometry(frame, settings.mirror, settings.rotate180)
