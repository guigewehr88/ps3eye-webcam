"""Janela de controle da PS3 Eye.

Três threads, com a câmera virtual isolada da interface:

    [captura]   camera.read()  ->  slot de 1 frame
    [pipeline]  processa, envia para a câmera virtual  ->  slot de preview
    [Tk]        desenha o preview a ~15 fps

Os slots guardam apenas o frame mais recente e descartam o anterior. Se o
preview travar, a câmera virtual continua fluindo: numa reunião, o que sai
importa mais do que o que você vê.
"""

from __future__ import annotations

import queue
import threading
import time
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk

import cv2
import numpy as np
from PIL import Image, ImageTk

from . import config
from .audio import AudioError, MicMeter, record_and_play
from .camera import Camera, CameraError
from .processing import Pipeline
from .segmentation import SegmentationUnavailable, Segmenter
from .virtualcam import VirtualCam, VirtualCamError

PREVIEW_WIDTH = 512
MODES = {
    "640x480 @ 30fps": (640, 480, 30),
    "640x480 @ 60fps": (640, 480, 60),
    "320x240 @ 60fps": (320, 240, 60),
}


class Slot:
    """Guarda o valor mais recente. Escritas rápidas demais sobrescrevem as antigas."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._value = None

    def set(self, value) -> None:
        with self._lock:
            self._value = value

    def get(self):
        with self._lock:
            return self._value


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("PS3 Eye — Webcam Virtual")
        self.resizable(False, False)

        self.settings = config.load()
        self.camera = Camera(self.settings.width, self.settings.height, self.settings.fps)
        self.vcam = VirtualCam(self.settings.width, self.settings.height, self.settings.fps)
        self.pipeline = Pipeline(segmenter=None)
        self.mic: MicMeter | None = None

        self._raw = Slot()
        self._preview = Slot()
        self._running = True
        self._pending_mode: tuple[int, int, int] | None = None
        self._open_panel = False
        self._cam_fps = 0.0
        self._pipe_ms = 0.0
        self._cam_status = "iniciando..."
        self._photo = None
        self._sliders: dict[str, tuple] = {}
        self._seg_error = ""
        self._last_frame_time: float | None = None
        # As threads de trabalho nunca tocam em widgets: empilham funções aqui e
        # o laço do Tk as executa. Chamar Tkinter de outra thread é oficialmente
        # não suportado e falha de forma imprevisível.
        self._ui_queue: queue.Queue = queue.Queue()

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        threading.Thread(target=self._capture_loop, daemon=True).start()
        threading.Thread(target=self._pipeline_loop, daemon=True).start()
        threading.Thread(target=self._load_segmenter, daemon=True).start()
        self._start_mic()
        self.after(66, self._tick)

    def _post(self, func) -> None:
        """Agenda algo para rodar na thread da interface. Seguro de qualquer thread."""
        self._ui_queue.put(func)

    def _drain_ui_queue(self) -> None:
        while True:
            try:
                func = self._ui_queue.get_nowait()
            except queue.Empty:
                return
            try:
                func()
            except tk.TclError:
                return  # janela já fechando

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        root = ttk.Frame(self, padding=8)
        root.grid(row=0, column=0, sticky="nsew")

        self.preview_label = ttk.Label(root, background="#111111")
        self.preview_label.grid(row=0, column=0, rowspan=2, sticky="nw", padx=(0, 10))

        panel = ttk.Frame(root)
        panel.grid(row=0, column=1, sticky="nw")

        self._build_video_section(panel)
        self._build_image_section(panel)
        self._build_background_section(panel)
        self._build_audio_section(panel)

        self.status = ttk.Label(root, text="", relief="sunken", anchor="w", padding=(6, 3))
        self.status.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))

    def _slider(self, parent, row, label, lo, hi, initial, setter, fmt="{:.2f}", key=None):
        """Slider com rótulo e valor ao lado.

        Registra a variável em self._sliders para que "Restaurar padrões" consiga
        mover o slider de volta, e não apenas alterar o valor por baixo dele.
        """
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=1)
        var = tk.DoubleVar(value=initial)
        value_label = ttk.Label(parent, text=fmt.format(initial), width=6, anchor="e")

        def on_change(_evt=None):
            value = var.get()
            value_label.config(text=fmt.format(value))
            setter(value)

        scale = ttk.Scale(parent, from_=lo, to=hi, variable=var,
                          orient="horizontal", length=150, command=on_change)
        scale.grid(row=row, column=1, sticky="ew", padx=4)
        value_label.grid(row=row, column=2, sticky="e")
        if key is not None:
            self._sliders[key] = (var, on_change)
        return var

    def _build_video_section(self, parent) -> None:
        box = ttk.LabelFrame(parent, text="Vídeo", padding=6)
        box.grid(row=0, column=0, sticky="ew", pady=(0, 6))

        ttk.Label(box, text="Modo").grid(row=0, column=0, sticky="w")
        current = f"{self.settings.width}x{self.settings.height} @ {self.settings.fps}fps"
        self.mode_var = tk.StringVar(value=current if current in MODES else "640x480 @ 30fps")
        combo = ttk.Combobox(box, textvariable=self.mode_var, values=list(MODES),
                             state="readonly", width=18)
        combo.grid(row=0, column=1, columnspan=2, sticky="ew", padx=4, pady=2)
        combo.bind("<<ComboboxSelected>>", self._on_mode_change)

        self.mirror_var = tk.BooleanVar(value=self.settings.mirror)
        ttk.Checkbutton(box, text="Espelhar", variable=self.mirror_var,
                        command=lambda: setattr(self.settings, "mirror", self.mirror_var.get())
                        ).grid(row=1, column=0, columnspan=2, sticky="w")

        self.rot_var = tk.BooleanVar(value=self.settings.rotate180)
        ttk.Checkbutton(box, text="Girar 180°", variable=self.rot_var,
                        command=lambda: setattr(self.settings, "rotate180", self.rot_var.get())
                        ).grid(row=2, column=0, columnspan=2, sticky="w")

        ttk.Button(box, text="Painel do driver", command=self._request_driver_panel
                   ).grid(row=3, column=0, columnspan=3, sticky="ew", pady=(4, 0))

    def _build_image_section(self, parent) -> None:
        box = ttk.LabelFrame(parent, text="Imagem", padding=6)
        box.grid(row=1, column=0, sticky="ew", pady=(0, 6))

        self._slider(box, 0, "Ganho", 0.3, 3.0, self.settings.gain,
                     lambda v: setattr(self.settings, "gain", v), key="gain")
        self._slider(box, 1, "Gamma", 0.4, 2.0, self.settings.gamma,
                     lambda v: setattr(self.settings, "gamma", v), key="gamma")
        self._slider(box, 2, "Vermelho", 0.5, 2.0, self.settings.wb_red,
                     lambda v: setattr(self.settings, "wb_red", v), key="wb_red")
        self._slider(box, 3, "Azul", 0.5, 2.0, self.settings.wb_blue,
                     lambda v: setattr(self.settings, "wb_blue", v), key="wb_blue")
        ttk.Button(box, text="Restaurar padrões", command=self._reset_image
                   ).grid(row=4, column=0, columnspan=3, sticky="ew", pady=(4, 0))

    def _build_background_section(self, parent) -> None:
        box = ttk.LabelFrame(parent, text="Fundo", padding=6)
        box.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        self.bg_box = box

        self.bg_var = tk.StringVar(value=self.settings.bg_mode)
        modes = [("Desligado", "off"), ("Desfoque", "blur"),
                 ("Imagem", "image"), ("Cor sólida", "color")]
        row = ttk.Frame(box)
        row.grid(row=0, column=0, columnspan=3, sticky="w")
        for i, (text, value) in enumerate(modes):
            ttk.Radiobutton(row, text=text, value=value, variable=self.bg_var,
                            command=self._on_bg_mode).grid(row=i // 2, column=i % 2, sticky="w")

        self._slider(box, 1, "Desfoque", 1, 60, self.settings.blur_strength,
                     lambda v: setattr(self.settings, "blur_strength", int(v)), "{:.0f}")
        self._slider(box, 2, "Borda", 0, 41, self.settings.feather,
                     lambda v: setattr(self.settings, "feather", int(v)), "{:.0f}")
        self._slider(box, 3, "Estabilidade", 0.0, 0.9, self.settings.mask_smooth,
                     lambda v: setattr(self.settings, "mask_smooth", v))
        self._slider(box, 4, "Sensibilidade", 0.1, 0.9, self.settings.threshold,
                     lambda v: setattr(self.settings, "threshold", v))

        buttons = ttk.Frame(box)
        buttons.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(4, 0))
        ttk.Button(buttons, text="Escolher imagem...", command=self._choose_image
                   ).grid(row=0, column=0, sticky="ew")
        ttk.Button(buttons, text="Cor...", command=self._choose_color
                   ).grid(row=0, column=1, sticky="ew", padx=(4, 0))

        self.seg_status = ttk.Label(box, text="carregando modelo...", foreground="#888888")
        self.seg_status.grid(row=6, column=0, columnspan=3, sticky="w", pady=(3, 0))

    def _build_audio_section(self, parent) -> None:
        box = ttk.LabelFrame(parent, text="Microfone", padding=6)
        box.grid(row=3, column=0, sticky="ew", pady=(0, 6))

        self.vu = tk.Canvas(box, width=190, height=16, background="#1c1c1c",
                            highlightthickness=0)
        self.vu.grid(row=0, column=0, columnspan=2, sticky="ew")
        self._vu_bar = self.vu.create_rectangle(0, 0, 0, 16, fill="#3fbf5f", width=0)
        self._vu_peak = self.vu.create_rectangle(0, 0, 0, 16, fill="#e0e0e0", width=0)

        self.mic_label = ttk.Label(box, text="procurando microfone...",
                                   foreground="#888888", wraplength=190)
        self.mic_label.grid(row=1, column=0, columnspan=2, sticky="w", pady=(3, 0))

        self.test_button = ttk.Button(box, text="Gravar 5s e ouvir", command=self._test_mic)
        self.test_button.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(4, 0))

        control = ttk.Frame(parent)
        control.grid(row=4, column=0, sticky="ew")
        self.cam_button = ttk.Button(control, text="Iniciar câmera virtual",
                                     command=self._toggle_vcam)
        self.cam_button.grid(row=0, column=0, sticky="ew")
        control.columnconfigure(0, weight=1)

    # -------------------------------------------------------------- ações

    def _on_mode_change(self, _evt=None) -> None:
        self._pending_mode = MODES[self.mode_var.get()]

    def _reset_image(self) -> None:
        defaults = config.Settings()
        for name in ("gain", "gamma", "wb_red", "wb_blue"):
            value = getattr(defaults, name)
            setattr(self.settings, name, value)
            var, on_change = self._sliders[name]
            var.set(value)
            on_change()

    def _on_bg_mode(self) -> None:
        mode = self.bg_var.get()
        if mode != "off" and self.pipeline.segmenter is None:
            self.bg_var.set("off")
            self.settings.bg_mode = "off"
            detail = self._seg_error or "O modelo ainda está carregando, tente de novo em instantes."
            messagebox.showwarning(
                "Fundo indisponível",
                f"{detail}\n\nO resto do programa continua funcionando normalmente.")
            return
        if mode == "image" and not self.settings.bg_image_path:
            self._choose_image()
            if not self.settings.bg_image_path:
                self.bg_var.set("off")
                mode = "off"
        self.settings.bg_mode = mode

    def _choose_image(self) -> None:
        path = filedialog.askopenfilename(
            title="Imagem de fundo",
            filetypes=[("Imagens", "*.jpg *.jpeg *.png *.bmp *.webp"), ("Todos", "*.*")])
        if path:
            self.settings.bg_image_path = path
            self.settings.bg_mode = "image"
            self.bg_var.set("image")

    def _choose_color(self) -> None:
        _rgb, hex_color = colorchooser.askcolor(color=self.settings.bg_color,
                                                title="Cor do fundo")
        if hex_color:
            self.settings.bg_color = hex_color
            self.settings.bg_mode = "color"
            self.bg_var.set("color")

    def _request_driver_panel(self) -> None:
        """O painel roda na thread de captura: é ela que detém o objeto COM."""
        self._open_panel = True

    def _toggle_vcam(self) -> None:
        if self.vcam.is_running:
            self.vcam.stop()
            self.cam_button.config(text="Iniciar câmera virtual")
            return
        try:
            self.vcam.width, self.vcam.height = self.settings.width, self.settings.height
            self.vcam.fps = self.settings.fps
            self.vcam.start()
            self.cam_button.config(text="Parar câmera virtual")
        except VirtualCamError as exc:
            messagebox.showerror("Câmera virtual", str(exc))

    def _start_mic(self) -> None:
        try:
            self.mic = MicMeter(self.settings.mic_device)
            self.mic.start()
            name = self.mic.device_info["name"]
            self.mic_label.config(
                text=f"{name}\n{self.mic.channels}ch @ {self.mic.samplerate}Hz",
                foreground="")
        except (AudioError, StopIteration) as exc:
            self.mic = None
            self.mic_label.config(text=str(exc).split("\n")[0], foreground="#c04040")
            self.test_button.state(["disabled"])

    def _test_mic(self) -> None:
        if self.mic is None:
            return
        self.test_button.state(["disabled"])
        self.test_button.config(text="gravando 5s...")
        mic = self.mic

        def run():
            # A stream do medidor precisa sair do caminho: o driver USB não
            # entrega o mesmo dispositivo para duas streams ao mesmo tempo.
            mic.stop()
            try:
                peak = record_and_play(mic.index, mic.samplerate, mic.channels, 5.0)
                message = (f"Pico da gravação: {peak:.3f}\n\n" +
                           ("Sinal muito fraco — verifique se o microfone certo está "
                            "selecionado e se não está mudo." if peak < 0.01
                            else "Microfone captando bem."))
            except Exception as exc:
                message = f"Falha no teste: {exc}"
            finally:
                try:
                    mic.start()
                except AudioError:
                    pass
            self._post(lambda: self._test_done(message))

        threading.Thread(target=run, daemon=True).start()

    def _test_done(self, message: str) -> None:
        self.test_button.state(["!disabled"])
        self.test_button.config(text="Gravar 5s e ouvir")
        messagebox.showinfo("Teste do microfone", message)

    def _load_segmenter(self) -> None:
        """Carrega o modelo fora da thread da interface: leva ~1s."""
        try:
            segmenter = Segmenter()
        except SegmentationUnavailable as exc:
            self._seg_error = str(exc)
            self._post(lambda: self.seg_status.config(
                text="modelo indisponível", foreground="#c04040"))
            return
        self.pipeline.segmenter = segmenter
        self._post(lambda: self.seg_status.config(text="modelo pronto", foreground="#3f8f4f"))

    # ------------------------------------------------------------ threads

    def _capture_loop(self) -> None:
        backoff = 0.5
        while self._running:
            if not self.camera.is_open:
                try:
                    self.camera.open()
                    self._cam_status = f"{self.camera.name}"
                    backoff = 0.5
                except CameraError as exc:
                    self._cam_status = str(exc).split("\n")[0]
                    time.sleep(backoff)
                    backoff = min(backoff * 2, 5.0)
                    continue

            if self._pending_mode is not None:
                width, height, fps = self._pending_mode
                self._pending_mode = None
                self.settings.width, self.settings.height, self.settings.fps = width, height, fps
                try:
                    self.camera.set_mode(width, height, fps)
                except CameraError as exc:
                    self._cam_status = str(exc).split("\n")[0]
                if self.vcam.is_running:  # a câmera virtual tem tamanho fixo
                    self.vcam.stop()
                    self.vcam.width, self.vcam.height, self.vcam.fps = width, height, fps
                    try:
                        self.vcam.start()
                    except VirtualCamError:
                        self._post(lambda: self.cam_button.config(
                            text="Iniciar câmera virtual"))

            if self._open_panel:
                self._open_panel = False
                self.camera.open_driver_panel()

            frame = self.camera.read()
            if frame is None:
                self._cam_status = "sinal perdido, reconectando..."
                self.camera.release()
                time.sleep(0.3)
                continue

            self._raw.set(frame)
            now = time.perf_counter()
            previous = self._last_frame_time
            if previous is not None:
                delta = now - previous
                if delta > 0:
                    self._cam_fps = self._cam_fps * 0.9 + (1.0 / delta) * 0.1
            self._last_frame_time = now

    def _pipeline_loop(self) -> None:
        last_processed = None
        while self._running:
            frame = self._raw.get()
            if frame is None or frame is last_processed:
                time.sleep(0.002)
                continue
            last_processed = frame

            started = time.perf_counter()
            try:
                output = self.pipeline.process(frame, self.settings)
            except Exception:
                output = frame  # um erro no fundo não pode derrubar a imagem
            self._pipe_ms = self._pipe_ms * 0.9 + (time.perf_counter() - started) * 1000 * 0.1

            if self.vcam.is_running:
                try:
                    self.vcam.send(output)
                except Exception:
                    self.vcam.stop()
                    self._post(lambda: self.cam_button.config(
                        text="Iniciar câmera virtual"))
            self._preview.set(output)

    # --------------------------------------------------------------- loop Tk

    def _tick(self) -> None:
        if not self._running:
            return

        self._drain_ui_queue()

        frame = self._preview.get()
        if frame is not None:
            height, width = frame.shape[:2]
            scale = PREVIEW_WIDTH / width
            small = cv2.resize(frame, (PREVIEW_WIDTH, int(height * scale)),
                               interpolation=cv2.INTER_AREA)
            image = Image.fromarray(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
            self._photo = ImageTk.PhotoImage(image)
            self.preview_label.config(image=self._photo)

        if self.mic is not None:
            rms, peak = self.mic.level
            width = int(self.vu.winfo_width() or 190)
            # Escala logarítmica: a linear deixa fala normal quase invisível.
            level = min(1.0, (np.log10(max(rms, 1e-5)) + 3.0) / 3.0)
            peak_pos = min(1.0, (np.log10(max(peak, 1e-5)) + 3.0) / 3.0)
            self.vu.coords(self._vu_bar, 0, 0, width * level, 16)
            self.vu.coords(self._vu_peak, width * peak_pos - 2, 0, width * peak_pos, 16)
            self.vu.itemconfig(self._vu_bar,
                               fill="#d04040" if level > 0.92 else "#3fbf5f")

        vcam_text = f"virtual: {self.vcam.device}" if self.vcam.is_running else "virtual: parada"
        seg_text = f" | fundo {self.pipeline.last_seg_ms:.1f}ms" \
            if self.pipeline.last_seg_ms else ""
        self.status.config(
            text=f"{self._cam_status} | {self._cam_fps:.0f} fps | "
                 f"pipeline {self._pipe_ms:.1f}ms{seg_text} | {vcam_text}")

        self.after(66, self._tick)

    def _on_close(self) -> None:
        self._running = False
        self.settings.mirror = self.mirror_var.get()
        self.settings.rotate180 = self.rot_var.get()
        config.save(self.settings)
        time.sleep(0.1)
        self.vcam.stop()
        self.camera.release()
        if self.mic is not None:
            self.mic.stop()
        if self.pipeline.segmenter is not None:
            self.pipeline.segmenter.close()
        self.destroy()


def main() -> None:
    App().mainloop()


if __name__ == "__main__":
    main()
