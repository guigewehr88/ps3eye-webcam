"""Medição do microfone da PS3 Eye.

Somente leitura: nada aqui muda o dispositivo padrão do Windows nem roteia
áudio. O microfone já funciona nativamente (driver `usbaudio`) e é escolhido
dentro de cada aplicativo — o papel deste módulo é só te mostrar que ele está
captando antes da reunião começar.

Nota do hardware: o driver expõe 4 canais, mas só os canais 0 e 1 trazem sinal.
"""

from __future__ import annotations

import threading

import numpy as np

MIC_HINTS = ("usb camera", "ps3", "ps3eye", "eye")


class AudioError(Exception):
    """Problema ao acessar o microfone."""


def list_input_devices() -> list[dict]:
    """Todos os dispositivos de entrada, com nome, canais, taxa e API."""
    import sounddevice as sd

    devices = []
    for i, dev in enumerate(sd.query_devices()):
        if dev["max_input_channels"] > 0:
            devices.append({
                "index": i,
                "name": dev["name"],
                "channels": dev["max_input_channels"],
                "samplerate": int(dev["default_samplerate"]),
                "hostapi": sd.query_hostapis(dev["hostapi"])["name"],
            })
    return devices


def find_mic() -> dict:
    """Localiza o microfone da PS3 Eye, preferindo WASAPI.

    Há uma entrada do mesmo microfone por API de áudio (MME, DirectSound,
    WASAPI, WDM-KS). A do WASAPI é a de menor latência e a que reporta a taxa
    real de 48 kHz, então é a escolha certa quando existe.
    """
    candidates = [d for d in list_input_devices()
                  if any(h in d["name"].lower() for h in MIC_HINTS)]
    if not candidates:
        raise AudioError(
            "Microfone da PS3 Eye não encontrado.\n\n"
            "Ele aparece no Windows como 'Microfone (USB Camera-B4.09.24.1)'. "
            "Verifique se a câmera está conectada e se o acesso ao microfone "
            "está liberado em Privacidade e segurança > Microfone."
        )
    for dev in candidates:
        if "WASAPI" in dev["hostapi"]:
            return dev
    return candidates[0]


class MicMeter:
    """Lê o microfone continuamente só para calcular nível. Não grava nada."""

    def __init__(self, device: int | None = None) -> None:
        self.device_info = find_mic() if device is None or device < 0 else \
            next(d for d in list_input_devices() if d["index"] == device)
        self.index = self.device_info["index"]
        self.samplerate = self.device_info["samplerate"]
        # 2 canais bastam: os canais 3 e 4 do array vêm mudos neste driver.
        self.channels = min(self.device_info["channels"], 2)
        self._stream = None
        self._lock = threading.Lock()
        self._rms = 0.0
        self._peak = 0.0

    def _callback(self, indata, frames, time_info, status) -> None:
        block_rms = float(np.sqrt(np.mean(np.square(indata))))
        block_peak = float(np.max(np.abs(indata))) if indata.size else 0.0
        with self._lock:
            # Ataque rápido, decaimento lento: é como um VU meter se comporta,
            # e é o que deixa um pico curto visível para o olho humano.
            self._rms = max(block_rms, self._rms * 0.80)
            self._peak = max(block_peak, self._peak * 0.92)

    def start(self) -> None:
        if self._stream is not None:
            return
        import sounddevice as sd

        try:
            self._stream = sd.InputStream(
                device=self.index,
                channels=self.channels,
                samplerate=self.samplerate,
                blocksize=1024,
                dtype="float32",
                callback=self._callback,
            )
            self._stream.start()
        except Exception as exc:
            self._stream = None
            raise AudioError(f"Não foi possível abrir o microfone: {exc}") from exc

    @property
    def level(self) -> tuple[float, float]:
        """(rms, pico) do momento, ambos em 0..1."""
        with self._lock:
            return self._rms, self._peak

    def stop(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None


def record_and_play(device_index: int, samplerate: int, channels: int,
                    seconds: float = 5.0) -> float:
    """Grava alguns segundos e toca de volta. Devolve o pico da gravação.

    Bloqueia enquanto grava e toca, então quem chama precisa rodar isso fora da
    thread da interface.
    """
    import sounddevice as sd

    channels = max(1, min(channels, 2))
    recording = sd.rec(int(seconds * samplerate), samplerate=samplerate,
                       channels=channels, device=device_index, dtype="float32")
    sd.wait()
    peak = float(np.abs(recording).max()) if recording.size else 0.0
    sd.play(recording, samplerate)
    sd.wait()
    return peak
