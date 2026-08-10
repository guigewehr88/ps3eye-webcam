import os

import mediapipe as mp

print("versao:", mp.__version__)
print("top-level:", [n for n in dir(mp) if not n.startswith("_")])
try:
    from mediapipe.tasks.python import vision
    print("tasks.vision:", [n for n in dir(vision) if not n.startswith("_")])
except Exception as e:
    print("tasks import falhou:", e)

root = os.path.dirname(mp.__file__)
hits = []
for dp, dn, fn in os.walk(root):
    for f in fn:
        if f.endswith((".tflite", ".task", ".binarypb")):
            hits.append(os.path.join(dp, f).replace(root, "<mp>"))
print("modelos embutidos:", hits if hits else "NENHUM")
