"""Testes das funções puras de imagem."""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ps3eye_webcam.processing import (  # noqa: E402
    apply_geometry, apply_tone, blur_background, composite, fit_cover, hex_to_bgr,
)


class TestTone(unittest.TestCase):
    def test_identidade_nao_altera_a_imagem(self):
        frame = np.random.randint(0, 256, (48, 64, 3), dtype=np.uint8)
        out = apply_tone(frame, gain=1.0, gamma=1.0)
        np.testing.assert_array_equal(out, frame)

    def test_gamma_menor_que_um_clareia(self):
        frame = np.full((8, 8, 3), 80, np.uint8)
        out = apply_tone(frame, gain=1.0, gamma=0.5)
        self.assertGreater(out.mean(), frame.mean())

    def test_gamma_maior_que_um_escurece(self):
        frame = np.full((8, 8, 3), 80, np.uint8)
        out = apply_tone(frame, gain=1.0, gamma=1.8)
        self.assertLess(out.mean(), frame.mean())

    def test_ganho_clareia_sem_estourar(self):
        frame = np.full((8, 8, 3), 100, np.uint8)
        out = apply_tone(frame, gain=2.0, gamma=1.0)
        self.assertGreater(out.mean(), frame.mean())
        self.assertLessEqual(out.max(), 255)

    def test_branco_permanece_branco_com_ganho(self):
        frame = np.full((4, 4, 3), 255, np.uint8)
        out = apply_tone(frame, gain=3.0, gamma=1.0)
        self.assertEqual(out.max(), 255)

    def test_balanco_de_branco_afeta_so_o_canal_pedido(self):
        frame = np.full((4, 4, 3), 100, np.uint8)
        out = apply_tone(frame, 1.0, 1.0, wb_red=1.0, wb_blue=0.5)
        self.assertLess(out[..., 0].mean(), frame[..., 0].mean())  # azul cai
        self.assertEqual(out[..., 1].mean(), frame[..., 1].mean())  # verde intacto


class TestGeometry(unittest.TestCase):
    def test_espelho_inverte_horizontalmente(self):
        frame = np.zeros((4, 4, 3), np.uint8)
        frame[:, 0] = 255
        out = apply_geometry(frame, mirror=True, rotate180=False)
        self.assertEqual(out[0, -1, 0], 255)
        self.assertEqual(out[0, 0, 0], 0)

    def test_rotacao_leva_canto_a_canto_oposto(self):
        frame = np.zeros((4, 4, 3), np.uint8)
        frame[0, 0] = 255
        out = apply_geometry(frame, mirror=False, rotate180=True)
        self.assertEqual(out[-1, -1, 0], 255)

    def test_sem_transformacao_devolve_o_mesmo(self):
        frame = np.random.randint(0, 256, (6, 6, 3), dtype=np.uint8)
        np.testing.assert_array_equal(
            apply_geometry(frame, False, False), frame)


class TestBackground(unittest.TestCase):
    def test_hex_para_bgr_inverte_a_ordem(self):
        self.assertEqual(hex_to_bgr("#ff0000"), (0, 0, 255))
        self.assertEqual(hex_to_bgr("#0000ff"), (255, 0, 0))

    def test_hex_invalido_vira_cinza(self):
        self.assertEqual(hex_to_bgr("nao-e-cor"), (128, 128, 128))

    def test_fit_cover_devolve_o_tamanho_exato(self):
        image = np.random.randint(0, 256, (100, 400, 3), dtype=np.uint8)
        out = fit_cover(image, 640, 480)
        self.assertEqual(out.shape, (480, 640, 3))

    def test_fit_cover_nao_distorce_imagem_estreita(self):
        image = np.random.randint(0, 256, (1000, 100, 3), dtype=np.uint8)
        out = fit_cover(image, 640, 480)
        self.assertEqual(out.shape, (480, 640, 3))

    def test_blur_preserva_o_formato(self):
        frame = np.random.randint(0, 256, (480, 640, 3), dtype=np.uint8)
        self.assertEqual(blur_background(frame, 20).shape, frame.shape)

    def test_blur_reduz_a_variacao_local(self):
        frame = np.random.randint(0, 256, (480, 640, 3), dtype=np.uint8)
        self.assertLess(blur_background(frame, 30).std(), frame.std())


class TestComposite(unittest.TestCase):
    def setUp(self):
        self.person = np.full((10, 10, 3), 200, np.uint8)
        self.background = np.full((10, 10, 3), 50, np.uint8)

    def test_mascara_cheia_devolve_so_a_pessoa(self):
        out = composite(self.person, self.background, np.ones((10, 10), np.float32))
        np.testing.assert_array_equal(out, self.person)

    def test_mascara_zerada_devolve_so_o_fundo(self):
        out = composite(self.person, self.background, np.zeros((10, 10), np.float32))
        np.testing.assert_array_equal(out, self.background)

    def test_meia_mascara_mistura_os_dois(self):
        out = composite(self.person, self.background, np.full((10, 10), 0.5, np.float32))
        self.assertEqual(out[0, 0, 0], 125)

    def test_mascara_por_regiao_separa_a_imagem(self):
        mask = np.zeros((10, 10), np.float32)
        mask[:, :5] = 1.0
        out = composite(self.person, self.background, mask)
        self.assertEqual(out[0, 0, 0], 200)
        self.assertEqual(out[0, 9, 0], 50)


if __name__ == "__main__":
    unittest.main(verbosity=2)
