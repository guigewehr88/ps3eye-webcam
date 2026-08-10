"""Sobe a janela de verdade por alguns segundos e verifica a cadeia completa.

Faz o que um teste unitario nao alcanca: monta a interface, roda as tres threads,
liga a camera virtual, ativa o desfoque de fundo e salva o frame que saiu do
outro lado. Se este script termina com OK, o caminho camera -> pipeline ->
camera virtual esta funcionando de ponta a ponta.
"""

import sys
import time
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ps3eye_webcam.app import App  # noqa: E402

OUT = ROOT / "probe_out"
OUT.mkdir(exist_ok=True)

app = App()
app.settings.bg_mode = "off"

deadline = time.time() + 4.0
while time.time() < deadline:
    app.update()
    time.sleep(0.01)

frame_sem_fundo = app._preview.get()
print(f"preview sem fundo: {'OK' if frame_sem_fundo is not None else 'VAZIO'}")
if frame_sem_fundo is not None:
    cv2.imwrite(str(OUT / "app_sem_fundo.jpg"), frame_sem_fundo)

# liga a camera virtual e o desfoque
app._toggle_vcam()
app.settings.bg_mode = "blur"
app.bg_var.set("blur")

deadline = time.time() + 6.0
while time.time() < deadline:
    app.update()
    time.sleep(0.01)

frame_com_blur = app._preview.get()
print(f"preview com desfoque: {'OK' if frame_com_blur is not None else 'VAZIO'}")
if frame_com_blur is not None:
    cv2.imwrite(str(OUT / "app_com_blur.jpg"), frame_com_blur)

print(f"camera virtual ativa: {app.vcam.is_running}  ({app.vcam.device})")
print(f"fps da camera:        {app._cam_fps:.1f}")
print(f"pipeline:             {app._pipe_ms:.1f} ms/frame")
print(f"segmentacao:          {app.pipeline.last_seg_ms:.1f} ms/frame")
print(f"microfone:            {app.mic.device_info['name'] if app.mic else 'INDISPONIVEL'}")
if app.mic:
    print(f"nivel do mic:         rms={app.mic.level[0]:.4f} pico={app.mic.level[1]:.4f}")
print(f"status:               {app._cam_status}")
print(f"modelo:               {'carregado' if app.pipeline.segmenter else 'NAO CARREGADO'}")

falhas = []
if frame_sem_fundo is None or frame_com_blur is None:
    falhas.append("preview vazio")
if not app.vcam.is_running:
    falhas.append("camera virtual nao ligou")
if app.pipeline.segmenter is None:
    falhas.append("modelo nao carregou")
if app._cam_fps < 10:
    falhas.append(f"fps baixo demais ({app._cam_fps:.1f})")

app._on_close()

print()
if falhas:
    print("FALHAS: " + ", ".join(falhas))
    sys.exit(1)
print("OK - cadeia completa funcionando")
