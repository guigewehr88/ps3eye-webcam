"""Descobre o formato exato de saida do ImageSegmenter antes de escrever o modulo."""
import time
from pathlib import Path

import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks.python import vision, BaseOptions

ROOT = Path(__file__).resolve().parent.parent
MODEL = ROOT / "models" / "selfie_segmenter.tflite"

opts = vision.ImageSegmenterOptions(
    base_options=BaseOptions(model_asset_path=str(MODEL)),
    running_mode=vision.RunningMode.VIDEO,
    output_category_mask=True,
    output_confidence_masks=True,
)

img_path = ROOT / "probe_out" / "frame.jpg"
bgr = cv2.imread(str(img_path))
if bgr is None:
    bgr = np.full((480, 640, 3), 128, np.uint8)
print("entrada:", bgr.shape)

for infer_w, infer_h in [(256, 256), (256, 192), (160, 120)]:
    with vision.ImageSegmenter.create_from_options(opts) as seg:
        small = cv2.resize(bgr, (infer_w, infer_h))
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

        res = seg.segment_for_video(mp_img, 0)
        cms = res.confidence_masks
        print(f"\n--- inferencia em {infer_w}x{infer_h} ---")
        print("n confidence_masks:", len(cms) if cms else 0)
        for i, m in enumerate(cms or []):
            a = m.numpy_view()
            print(f"  mask[{i}] shape={a.shape} dtype={a.dtype} "
                  f"min={a.min():.3f} max={a.max():.3f} media={a.mean():.3f}")
        if res.category_mask is not None:
            cm = res.category_mask.numpy_view()
            print(f"  category_mask shape={cm.shape} dtype={cm.dtype} "
                  f"valores={np.unique(cm)}")

        t0 = time.perf_counter()
        for i in range(30):
            seg.segment_for_video(mp_img, i + 1)
        ms = (time.perf_counter() - t0) / 30 * 1000
        print(f"  tempo: {ms:.2f} ms/frame -> {1000/ms:.0f} fps teorico")

# salva visualizacao com a melhor config
with vision.ImageSegmenter.create_from_options(opts) as seg:
    small = cv2.resize(bgr, (256, 256))
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    res = seg.segment_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), 0)
    m = res.confidence_masks[-1].numpy_view()
    full = cv2.resize(m, (bgr.shape[1], bgr.shape[0]))
    blurred = cv2.GaussianBlur(bgr, (0, 0), 12)
    a = np.clip((full - 0.3) / 0.4, 0, 1)[..., None]
    out = (bgr * a + blurred * (1 - a)).astype(np.uint8)
    cv2.imwrite(str(ROOT / "probe_out" / "mask.png"), (full * 255).astype(np.uint8))
    cv2.imwrite(str(ROOT / "probe_out" / "blur_preview.jpg"), out)
    print("\nsalvos: probe_out/mask.png e probe_out/blur_preview.jpg")
