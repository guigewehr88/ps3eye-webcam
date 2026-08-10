"""Baixa o modelo de segmentacao do repositorio oficial de modelos do MediaPipe.

O mediapipe 1.0 nao embute mais nenhum modelo no pacote, entao este arquivo
precisa ser buscado separadamente. Sao ~244 KB.
"""

import urllib.request
from pathlib import Path

URL = ("https://storage.googleapis.com/mediapipe-models/image_segmenter/"
       "selfie_segmenter/float16/latest/selfie_segmenter.tflite")
DEST = Path(__file__).resolve().parent.parent / "models" / "selfie_segmenter.tflite"

if __name__ == "__main__":
    if DEST.exists():
        print(f"ja existe: {DEST} ({DEST.stat().st_size / 1024:.1f} KB)")
    else:
        DEST.parent.mkdir(parents=True, exist_ok=True)
        print(f"baixando de {URL}")
        urllib.request.urlretrieve(URL, DEST)
        print(f"salvo em {DEST} ({DEST.stat().st_size / 1024:.1f} KB)")
