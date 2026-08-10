"""Testes de integração — exigem a PS3 Eye conectada.

Cada teste pula sozinho quando o recurso não está disponível, para que a suíte
continue rodando numa máquina sem a câmera plugada.
"""

import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ps3eye_webcam import camera as camera_mod  # noqa: E402
from ps3eye_webcam.config import Settings  # noqa: E402
from ps3eye_webcam.processing import Pipeline  # noqa: E402
from ps3eye_webcam.segmentation import SegmentationUnavailable, Segmenter  # noqa: E402
from ps3eye_webcam.virtualcam import VirtualCam, VirtualCamError  # noqa: E402


def camera_disponivel() -> bool:
    try:
        camera_mod.find_device()
        return True
    except camera_mod.CameraError:
        return False


class TestCamera(unittest.TestCase):
    @unittest.skipUnless(camera_disponivel(), "PS3 Eye não conectada")
    def test_abre_e_entrega_frames_no_tamanho_pedido(self):
        cam = camera_mod.Camera(640, 480, 30)
        cam.open()
        try:
            frame = cam.read()
            self.assertIsNotNone(frame)
            self.assertEqual(frame.shape, (480, 640, 3))
            self.assertEqual(cam.actual_mode, (640, 480))
        finally:
            cam.release()

    def test_dica_inexistente_levanta_erro_com_lista(self):
        with self.assertRaises(camera_mod.CameraError) as ctx:
            camera_mod.find_device(("camera-que-nao-existe-xyz",))
        self.assertIn("Câmeras disponíveis", str(ctx.exception))


class TestSegmenter(unittest.TestCase):
    def test_mascara_tem_o_tamanho_do_frame_e_faixa_valida(self):
        try:
            segmenter = Segmenter()
        except SegmentationUnavailable as exc:
            self.skipTest(str(exc))
        try:
            frame = np.random.randint(0, 256, (480, 640, 3), dtype=np.uint8)
            mask, elapsed_ms = segmenter.mask(frame)
            self.assertEqual(mask.shape, (480, 640))
            self.assertGreaterEqual(mask.min(), 0.0)
            self.assertLessEqual(mask.max(), 1.0)
            self.assertLess(elapsed_ms, 100.0, "segmentação lenta demais para tempo real")
        finally:
            segmenter.close()

    def test_timestamps_crescentes_permitem_varios_frames(self):
        try:
            segmenter = Segmenter()
        except SegmentationUnavailable as exc:
            self.skipTest(str(exc))
        try:
            frame = np.random.randint(0, 256, (240, 320, 3), dtype=np.uint8)
            for _ in range(5):
                mask, _ = segmenter.mask(frame)
                self.assertEqual(mask.shape, (240, 320))
        finally:
            segmenter.close()


class TestVirtualCam(unittest.TestCase):
    def test_envia_frames_sem_erro(self):
        vcam = VirtualCam(640, 480, 30)
        try:
            vcam.start()
        except VirtualCamError as exc:
            self.skipTest(str(exc))
        try:
            frame = np.zeros((480, 640, 3), np.uint8)
            for i in range(30):
                frame[:] = (i * 8) % 255
                vcam.send(frame)
            self.assertTrue(vcam.is_running)
        finally:
            vcam.stop()

    def test_frame_de_tamanho_errado_e_reajustado(self):
        vcam = VirtualCam(640, 480, 30)
        try:
            vcam.start()
        except VirtualCamError as exc:
            self.skipTest(str(exc))
        try:
            vcam.send(np.zeros((240, 320, 3), np.uint8))  # não pode levantar
        finally:
            vcam.stop()


class TestPipeline(unittest.TestCase):
    def test_pipeline_sem_segmentador_apenas_corrige_a_imagem(self):
        pipeline = Pipeline(segmenter=None)
        settings = Settings(bg_mode="blur", mirror=False, rotate180=False)
        frame = np.full((480, 640, 3), 100, np.uint8)
        out = pipeline.process(frame, settings)
        self.assertEqual(out.shape, frame.shape)

    def test_fundo_de_cor_solida_troca_o_que_nao_e_pessoa(self):
        try:
            segmenter = Segmenter()
        except SegmentationUnavailable as exc:
            self.skipTest(str(exc))
        try:
            pipeline = Pipeline(segmenter=segmenter)
            settings = Settings(bg_mode="color", bg_color="#ff0000", seg_enabled=True,
                                gain=1.0, gamma=1.0, mirror=False)
            frame = np.full((480, 640, 3), 100, np.uint8)
            out = pipeline.process(frame, settings)
            self.assertEqual(out.shape, frame.shape)
            self.assertGreater(pipeline.last_seg_ms, 0.0)
        finally:
            segmenter.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
