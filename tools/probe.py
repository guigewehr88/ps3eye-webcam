"""Fase 0 - sondagem do hardware e das dependencias.

Descobre o que a PS3 Eye realmente entrega nesta maquina antes de construir
qualquer coisa em cima. Cada secao e isolada: uma falha nao derruba o resto.

Saida deliberadamente em ASCII puro - o console do Windows usa cp1252 e
engasga com acentos quando a saida e redirecionada.
"""

import sys
import time
import traceback
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "probe_out"
OUT.mkdir(exist_ok=True)

results = {}


def section(name):
    print()
    print("=" * 70)
    print(f"  {name}")
    print("=" * 70)


def ok(msg):
    print(f"  [OK]   {msg}")


def fail(msg):
    print(f"  [FALHA] {msg}")


def info(msg):
    print(f"         {msg}")


# --------------------------------------------------------------------------
# 1. Enumerar fontes DirectShow por nome
# --------------------------------------------------------------------------
section("1. Fontes de video DirectShow")

cam_index = None
device_names = []
try:
    from pygrabber.dshow_graph import FilterGraph

    device_names = FilterGraph().get_input_devices()
    for i, name in enumerate(device_names):
        marker = ""
        if "ps3" in name.lower() or "eye" in name.lower():
            marker = "  <-- PS3 EYE"
            if cam_index is None:
                cam_index = i
        print(f"  [{i}] {name}{marker}")
    if cam_index is None:
        fail("nenhuma fonte com 'PS3'/'Eye' no nome")
    results["dshow_devices"] = device_names
    results["cam_index"] = cam_index
except Exception:
    fail("pygrabber nao funcionou")
    traceback.print_exc()

# --------------------------------------------------------------------------
# 2. Abrir a camera e medir resolucoes / FPS reais
# --------------------------------------------------------------------------
section("2. Captura: resolucoes e FPS reais")

cap = None
frame = None
try:
    import cv2
    import numpy as np

    if cam_index is None:
        fail("sem indice de camera, pulando")
    else:
        cap = cv2.VideoCapture(cam_index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            fail(f"nao abriu a camera no indice {cam_index}")
            cap = None
        else:
            ok(f"camera aberta no indice {cam_index}")
            modes = [(640, 480, 30), (640, 480, 60), (640, 480, 75),
                     (320, 240, 60), (320, 240, 120), (320, 240, 187)]
            results["modes"] = {}
            for w, h, fps in modes:
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
                cap.set(cv2.CAP_PROP_FPS, fps)
                aw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                ah = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                # descarta os primeiros frames: a troca de modo leva um tempo
                for _ in range(5):
                    cap.read()
                n, t0 = 0, time.perf_counter()
                while n < 60:
                    got, f = cap.read()
                    if not got:
                        break
                    n += 1
                    frame = f
                dt = time.perf_counter() - t0
                real = n / dt if dt > 0 else 0
                tag = f"{w}x{h}@{fps}"
                got_str = f"{aw}x{ah}"
                status = "ok" if (aw, ah) == (w, h) else f"virou {got_str}"
                print(f"  pedido {tag:>14}  ->  real {real:6.1f} fps   ({status})")
                results["modes"][tag] = {"real_fps": round(real, 1), "size": got_str}
except Exception:
    fail("erro na captura")
    traceback.print_exc()

# --------------------------------------------------------------------------
# 3. Quais controles do sensor sao realmente gravaveis
# --------------------------------------------------------------------------
section("3. Controles expostos pelo filtro DirectShow")

if cap is not None:
    import cv2

    props = [
        ("EXPOSURE", cv2.CAP_PROP_EXPOSURE),
        ("AUTO_EXPOSURE", cv2.CAP_PROP_AUTO_EXPOSURE),
        ("GAIN", cv2.CAP_PROP_GAIN),
        ("BRIGHTNESS", cv2.CAP_PROP_BRIGHTNESS),
        ("CONTRAST", cv2.CAP_PROP_CONTRAST),
        ("SATURATION", cv2.CAP_PROP_SATURATION),
        ("HUE", cv2.CAP_PROP_HUE),
        ("GAMMA", cv2.CAP_PROP_GAMMA),
        ("SHARPNESS", cv2.CAP_PROP_SHARPNESS),
        ("WB_TEMPERATURE", cv2.CAP_PROP_WB_TEMPERATURE),
        ("AUTO_WB", cv2.CAP_PROP_AUTO_WB),
        ("FOURCC", cv2.CAP_PROP_FOURCC),
    ]
    results["controls"] = {}
    for name, prop in props:
        try:
            cur = cap.get(prop)
            if name == "FOURCC":
                code = int(cur)
                cc = "".join(chr((code >> (8 * i)) & 0xFF) for i in range(4))
                print(f"  {name:<16} = {cc}")
                results["controls"][name] = cc
                continue
            # testa gravabilidade mexendo um pouco e restaurando
            probe_val = cur + 1 if cur is not None else 1
            cap.set(prop, probe_val)
            after = cap.get(prop)
            writable = abs(after - cur) > 1e-6
            cap.set(prop, cur)
            print(f"  {name:<16} = {cur:>10.2f}   {'GRAVAVEL' if writable else 'somente leitura'}")
            results["controls"][name] = {"value": cur, "writable": writable}
        except Exception as e:
            print(f"  {name:<16} erro: {e}")

    if frame is not None:
        import cv2
        path = OUT / "frame.jpg"
        cv2.imwrite(str(path), frame)
        ok(f"frame salvo em {path}  (shape={frame.shape}, media={frame.mean():.1f}/255)")
        results["frame_mean"] = float(frame.mean())
else:
    fail("camera indisponivel, pulando")

# --------------------------------------------------------------------------
# 4. MediaPipe - segmentacao de fundo
# --------------------------------------------------------------------------
section("4. MediaPipe (segmentacao de fundo)")

try:
    import mediapipe as mp
    import numpy as np

    ok(f"mediapipe {mp.__version__} importado")
    seg = mp.solutions.selfie_segmentation.SelfieSegmentation(model_selection=1)
    ok("modelo Selfie Segmentation carregado (API legada)")

    test = frame if frame is not None else np.zeros((480, 640, 3), np.uint8)
    import cv2
    rgb = cv2.cvtColor(test, cv2.COLOR_BGR2RGB)
    seg.process(rgb)  # primeira chamada inclui warmup
    t0 = time.perf_counter()
    for _ in range(20):
        out = seg.process(rgb)
    ms = (time.perf_counter() - t0) / 20 * 1000
    cov = float((out.segmentation_mask > 0.5).mean() * 100)
    ok(f"inferencia: {ms:.1f} ms/frame  ({1000/ms:.0f} fps teorico)")
    info(f"mascara cobre {cov:.1f}% da imagem")
    results["mediapipe_ms"] = round(ms, 1)
except Exception:
    fail("mediapipe nao funcionou")
    traceback.print_exc()

# --------------------------------------------------------------------------
# 5. OBS Virtual Camera
# --------------------------------------------------------------------------
section("5. OBS Virtual Camera (saida)")

try:
    import pyvirtualcam
    import numpy as np

    with pyvirtualcam.Camera(width=640, height=480, fps=30, print_fps=False) as vcam:
        ok(f"camera virtual aberta: {vcam.device}  ({vcam.native_fmt})")
        f = np.zeros((480, 640, 3), np.uint8)
        t0 = time.perf_counter()
        for i in range(30):
            f[:] = (i * 8) % 255
            vcam.send(f)
            vcam.sleep_until_next_frame()
        ok(f"30 frames enviados em {time.perf_counter()-t0:.2f}s")
        results["virtualcam"] = vcam.device
except Exception:
    fail("camera virtual nao abriu")
    traceback.print_exc()

# --------------------------------------------------------------------------
# 6. Microfone
# --------------------------------------------------------------------------
section("6. Microfone da PS3 Eye")

try:
    import sounddevice as sd
    import numpy as np

    mic_idx = None
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0:
            hostapi = sd.query_hostapis(d["hostapi"])["name"]
            mark = ""
            name_l = d["name"].lower()
            if ("usb" in name_l or "ps3" in name_l or "eye" in name_l) and mic_idx is None:
                mic_idx = i
                mark = "  <-- CANDIDATO"
            print(f"  [{i}] {d['name'][:45]:<45} ch={d['max_input_channels']} "
                  f"{int(d['default_samplerate'])}Hz [{hostapi}]{mark}")

    if mic_idx is None:
        fail("nenhum microfone USB encontrado")
    else:
        dev = sd.query_devices(mic_idx)
        ch = min(dev["max_input_channels"], 4)
        sr = int(dev["default_samplerate"])
        info(f"gravando 3s de [{mic_idx}] {dev['name']} ({ch}ch @ {sr}Hz)...")
        rec = sd.rec(int(3 * sr), samplerate=sr, channels=ch, device=mic_idx, dtype="float32")
        sd.wait()
        rms = float(np.sqrt((rec ** 2).mean()))
        peak = float(np.abs(rec).max())
        ok(f"gravado. RMS={rms:.5f}  pico={peak:.4f}")
        if peak < 1e-4:
            fail("SILENCIO ABSOLUTO - mic mudo ou sem permissao")
        elif peak < 0.01:
            info("nivel muito baixo - pode ser normal em ambiente quieto")
        else:
            ok("microfone captando som")
        for c in range(ch):
            info(f"canal {c}: pico={np.abs(rec[:, c]).max():.4f}")
        results["mic"] = {"index": mic_idx, "name": dev["name"], "rms": rms, "peak": peak}
except Exception:
    fail("erro no microfone")
    traceback.print_exc()

# --------------------------------------------------------------------------
if cap is not None:
    cap.release()

section("RESUMO")
for k, v in results.items():
    print(f"  {k}: {v}")
print()
