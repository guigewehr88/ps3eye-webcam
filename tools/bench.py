"""Mede o custo de cada estagio do pipeline e compara implementacoes de composicao."""

import sys
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ps3eye_webcam.processing import (  # noqa: E402
    apply_geometry, apply_tone, blur_background, composite,
)
from ps3eye_webcam.segmentation import Segmenter  # noqa: E402

N = 100
frame = cv2.imread(str(ROOT / "probe_out" / "frame.jpg"))
if frame is None:
    frame = np.random.randint(0, 256, (480, 640, 3), dtype=np.uint8)
bg = np.random.randint(0, 256, (480, 640, 3), dtype=np.uint8)
mask = np.clip(np.random.rand(480, 640).astype(np.float32), 0, 1)


def bench(label, fn, n=N):
    fn()  # aquecimento
    t0 = time.perf_counter()
    for _ in range(n):
        fn()
    ms = (time.perf_counter() - t0) / n * 1000
    print(f"  {label:<34} {ms:7.2f} ms")
    return ms


print("estagios do pipeline (640x480):")
t_tone = bench("apply_tone (LUT)", lambda: apply_tone(frame, 1.15, 0.85, 1.0, 1.0))
t_blur = bench("blur_background (forca 18)", lambda: blur_background(frame, 18))
t_comp = bench("composite (numpy float32)", lambda: composite(frame, bg, mask))
t_geom = bench("apply_geometry (espelho)", lambda: apply_geometry(frame, True, False))

seg = Segmenter()
t_seg = bench("segmenter.mask", lambda: seg.mask(frame), 50)
seg.close()

print(f"\n  TOTAL medido: {t_tone + t_blur + t_comp + t_geom + t_seg:.2f} ms")

# ---------------------------------------------------------------------------
print("\ncomposicao - implementacoes alternativas:")


def comp_numpy():
    a = mask[..., None]
    return (frame.astype(np.float32) * a + bg.astype(np.float32) * (1.0 - a)).astype(np.uint8)


def comp_cv_uint8():
    """Ponto fixo em uint8 com as rotinas SIMD do OpenCV."""
    m = (mask * 255).astype(np.uint8)
    m3 = cv2.merge([m, m, m])
    inv = cv2.bitwise_not(m3)
    return cv2.add(cv2.multiply(frame, m3, scale=1 / 255.0),
                   cv2.multiply(bg, inv, scale=1 / 255.0))


def comp_cv_float():
    """Float32, mas com as operacoes do OpenCV em vez de numpy."""
    a3 = cv2.merge([mask, mask, mask])
    f = frame.astype(np.float32)
    b = bg.astype(np.float32)
    return cv2.add(cv2.multiply(f, a3), cv2.multiply(b, cv2.subtract(1.0, a3))).astype(np.uint8)


b_numpy = bench("numpy float32 (atual)", comp_numpy)
b_uint8 = bench("cv2 uint8 ponto fixo", comp_cv_uint8)
b_float = bench("cv2 float32", comp_cv_float)

ref = comp_numpy().astype(np.int16)
for label, fn in (("cv2 uint8", comp_cv_uint8), ("cv2 float32", comp_cv_float)):
    diff = np.abs(fn().astype(np.int16) - ref)
    print(f"  diferenca max vs numpy - {label:<14}: {diff.max()} niveis "
          f"(media {diff.mean():.3f})")

print(f"\n  ganho do uint8 sobre numpy: {b_numpy / b_uint8:.2f}x")

# ---------------------------------------------------------------------------
print("\ndesfoque - fatores de reducao:")
for div in (2, 4, 6, 8):
    def blur(d=div):
        h, w = frame.shape[:2]
        small = cv2.resize(frame, (w // d, h // d), interpolation=cv2.INTER_AREA)
        blurred = cv2.GaussianBlur(small, (0, 0), max(18 * 0.25 * (4 / d), 0.5))
        return cv2.resize(blurred, (w, h), interpolation=cv2.INTER_LINEAR)
    bench(f"reducao 1/{div}", blur)
