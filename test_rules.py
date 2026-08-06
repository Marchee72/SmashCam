"""Self-check de las reglas sobre keypoints y del volcado de clips.

Correr: python test_rules.py
"""

import tempfile
from pathlib import Path

import cv2
import numpy as np

from main import (
    L_EYE,
    L_SHOULDER,
    L_WRIST,
    NOSE,
    R_EYE,
    R_SHOULDER,
    R_WRIST,
    face_box,
    face_visible,
    hands_up,
    save_clip,
)


def persona(overrides=None):
    """Persona de pie mirando a cámara, brazos abajo. Todos los keypoints con conf 0.9."""
    k = np.zeros((17, 3), dtype=float)
    k[:, 2] = 0.9
    base = {
        NOSE: (100, 50),
        L_EYE: (92, 45),
        R_EYE: (108, 45),
        3: (85, 50),  # oreja izq
        4: (115, 50),  # oreja der
        L_SHOULDER: (80, 100),
        R_SHOULDER: (120, 100),
        L_WRIST: (75, 200),  # muñecas abajo
        R_WRIST: (125, 200),
    }
    for i, (x, y) in base.items():
        k[i][:2] = (x, y)
    for i, val in (overrides or {}).items():
        k[i] = val
    return k


# --- manos arriba ---
assert not hands_up(persona()), "brazos abajo no es manos arriba"

arriba = persona({L_WRIST: (75, 20, 0.9), R_WRIST: (125, 20, 0.9)})
assert hands_up(arriba), "las dos muñecas sobre los hombros sí es manos arriba"

una = persona({L_WRIST: (75, 20, 0.9)})
assert not hands_up(una), "una sola mano no cuenta"

dudoso = persona({L_WRIST: (75, 20, 0.2), R_WRIST: (125, 20, 0.9)})
assert not hands_up(dudoso), "keypoint con confianza baja no cuenta"

justo = persona({L_WRIST: (75, 100, 0.9), R_WRIST: (125, 100, 0.9)})
assert not hands_up(justo), "muñeca a la misma altura del hombro no es 'arriba'"

# --- cara visible ---
assert face_visible(persona())

sin_nariz = persona({NOSE: (100, 50, 0.1)})
assert not face_visible(sin_nariz), "sin nariz no hay cara"

un_ojo = persona({R_EYE: (108, 45, 0.1)})
assert face_visible(un_ojo), "con un solo ojo alcanza (cara de perfil)"

sin_ojos = persona({L_EYE: (92, 45, 0.1), R_EYE: (108, 45, 0.1)})
assert not face_visible(sin_ojos)

# --- recuadro de la cara ---
box = face_box(persona(), 640, 480)
assert box is not None
x1, y1, x2, y2 = box
assert x1 < 100 < x2 and y1 < 50 < y2, f"la cara debe contener nariz y ojos: {box}"
assert x2 - x1 == y2 - y1, "el recuadro es cuadrado cuando entra entero en el frame"

pegado = persona({NOSE: (5, 5, 0.9), L_EYE: (2, 2, 0.9), R_EYE: (9, 2, 0.9)})
box = face_box(pegado, 640, 480)
assert box is None or (box[0] >= 0 and box[1] >= 0), "recortado al frame, sin negativos"

nada = np.zeros((17, 3))
assert face_box(nada, 640, 480) is None, "sin keypoints faciales no hay recuadro"

# --- volcado del clip de pre-roll ---
frames = []
for i in range(20):
    img = np.full((48, 64, 3), i * 10, np.uint8)
    frames.append((i * 0.1, cv2.imencode(".jpg", img)[1].tobytes()))  # 10 FPS reales

destino = Path(tempfile.mkdtemp()) / "clip.mp4"
save_clip(frames, destino)
assert destino.exists() and destino.stat().st_size > 0, "el clip tiene que quedar escrito"

cap = cv2.VideoCapture(str(destino))
assert cap.isOpened(), "el mp4 escrito tiene que poder abrirse"
leidos = 0
while cap.read()[0]:
    leidos += 1
fps_leido = cap.get(cv2.CAP_PROP_FPS)
cap.release()
assert leidos == len(frames), f"faltan frames en el clip: {leidos} de {len(frames)}"
# 19 intervalos de 0.1 s para 20 frames: 20/1.9 = 10.5 FPS
assert 9 < fps_leido < 12, f"el FPS sale del tiempo real, no de un nominal: {fps_leido}"

save_clip([], destino.with_name("vacio.mp4"))  # buffer vacío no debe explotar

print("ok")
