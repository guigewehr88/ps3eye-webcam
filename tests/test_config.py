"""Testes de persistência dos ajustes."""

import json
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ps3eye_webcam import config  # noqa: E402


class TestConfig(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_dir, self._orig_path = config.CONFIG_DIR, config.CONFIG_PATH
        config.CONFIG_DIR = Path(self._tmp.name)
        config.CONFIG_PATH = Path(self._tmp.name) / "config.json"

    def tearDown(self):
        config.CONFIG_DIR, config.CONFIG_PATH = self._orig_dir, self._orig_path
        self._tmp.cleanup()

    def test_ida_e_volta_preserva_os_valores(self):
        settings = config.Settings(gain=1.7, bg_mode="blur", mirror=False)
        config.save(settings)
        self.assertEqual(asdict(config.load()), asdict(settings))

    def test_arquivo_ausente_cai_nos_padroes(self):
        self.assertEqual(asdict(config.load()), asdict(config.Settings()))

    def test_json_corrompido_cai_nos_padroes(self):
        config.CONFIG_PATH.write_text("{ isto nao e json", encoding="utf-8")
        self.assertEqual(asdict(config.load()), asdict(config.Settings()))

    def test_campo_desconhecido_e_ignorado(self):
        config.CONFIG_PATH.write_text(
            json.dumps({"gain": 2.0, "campo_que_nao_existe": 123}), encoding="utf-8")
        self.assertEqual(config.load().gain, 2.0)

    def test_valores_fora_de_faixa_sao_corrigidos(self):
        config.CONFIG_PATH.write_text(
            json.dumps({"gain": 99.0, "gamma": -5.0, "bg_mode": "invalido"}),
            encoding="utf-8")
        loaded = config.load()
        self.assertLessEqual(loaded.gain, 4.0)
        self.assertGreaterEqual(loaded.gamma, 0.3)
        self.assertEqual(loaded.bg_mode, "off")

    def test_diretorio_inexistente_e_criado_ao_salvar(self):
        config.CONFIG_DIR = Path(self._tmp.name) / "sub" / "dir"
        config.CONFIG_PATH = config.CONFIG_DIR / "config.json"
        config.save(config.Settings(gain=1.3))
        self.assertTrue(config.CONFIG_PATH.exists())
        self.assertEqual(config.load().gain, 1.3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
