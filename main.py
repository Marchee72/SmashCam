"""Detección de objetos, personas, gesto de manos arriba, cara y emoción.

La fuente puede ser una webcam (índice), un archivo de video o una URL RTSP de
cualquier cámara IP: cv2.VideoCapture las acepta a todas con la misma firma.

    python main.py --source 0
    python main.py --source sample.mp4
    python main.py --source rtsp://127.0.0.1:8554/c400 --device intel:gpu
"""

import argparse
import json
import os
import sys
import threading
import time
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

# --- Perillas de calibración -------------------------------------------------
KPT_CONF = 0.5  # confianza mínima para creerle a un keypoint
HANDS_UP_FRAMES = 5  # frames seguidos con las manos arriba antes de disparar el evento
EMOTION_EVERY = 10  # correr el clasificador de emoción 1 de cada N frames por persona
FACE_PAD = 1.6  # cuánto agrandar el recuadro de cara derivado de los keypoints
PANEL_W = 300  # ancho del panel lateral de texto
PREROLL_SEC = 30.0  # segundos previos al gesto que se guardan en el clip
JPEG_QUALITY = 80  # calidad del buffer en memoria; 80 es ~40 KB por frame a 864x480
NON_PERSON = list(range(1, 80))  # las 80 clases COCO menos la 0, que es 'person'

# --- Índices de los 17 keypoints COCO ---------------------------------------
NOSE, L_EYE, R_EYE, L_EAR, R_EAR = 0, 1, 2, 3, 4
L_SHOULDER, R_SHOULDER = 5, 6
L_WRIST, R_WRIST = 9, 10
FACE_KPTS = (NOSE, L_EYE, R_EYE, L_EAR, R_EAR)


# --- Reglas sobre keypoints (kpts es un array (17, 3) de x, y, conf) ---------


def hands_up(kpts):
    """True si las dos muñecas están por encima de sus hombros (la Y crece hacia abajo)."""
    if any(kpts[i][2] < KPT_CONF for i in (L_WRIST, R_WRIST, L_SHOULDER, R_SHOULDER)):
        return False
    return (
        kpts[L_WRIST][1] < kpts[L_SHOULDER][1] and kpts[R_WRIST][1] < kpts[R_SHOULDER][1]
    )


def face_visible(kpts):
    """True si se ve la nariz y al menos un ojo."""
    return kpts[NOSE][2] >= KPT_CONF and (
        kpts[L_EYE][2] >= KPT_CONF or kpts[R_EYE][2] >= KPT_CONF
    )


def face_box(kpts, w, h):
    """Recuadro cuadrado de la cara derivado de nariz/ojos/orejas, recortado al frame.

    Devuelve (x1, y1, x2, y2) o None si no hay suficientes keypoints faciales.
    """
    pts = np.array([kpts[i][:2] for i in FACE_KPTS if kpts[i][2] >= KPT_CONF])
    if len(pts) < 2:
        return None
    cx, cy = pts.mean(axis=0)
    span = max(pts[:, 0].max() - pts[:, 0].min(), pts[:, 1].max() - pts[:, 1].min(), 20.0)
    half = span * FACE_PAD / 2
    x1, y1 = int(max(cx - half, 0)), int(max(cy - half, 0))
    x2, y2 = int(min(cx + half, w)), int(min(cy + half, h))
    return (x1, y1, x2, y2) if x2 - x1 > 10 and y2 - y1 > 10 else None


# --- Carga de modelos --------------------------------------------------------


def load(weights, device, task):
    """Carga los pesos. Para device intel:* usa la versión OpenVINO, exportándola una vez."""
    if not device.startswith("intel"):
        return YOLO(weights, task=task)
    ov = Path(weights).with_suffix("").as_posix() + "_openvino_model"
    if not Path(ov).exists():
        print(f"Exportando {weights} a OpenVINO (solo la primera vez)...")
        YOLO(weights).export(format="openvino")
    # sin task explícito Ultralytics adivina 'detect' para el modelo de pose
    return YOLO(ov, task=task)


FONT = cv2.FONT_HERSHEY_SIMPLEX


def build_panel(h, fps, obj_counts, people):
    """Panel lateral con el texto, para no taparle el video a las cajas.

    people es una lista de (track_id, manos_arriba, cara_visible, emoción|None).
    """
    panel = np.full((h, PANEL_W, 3), 28, np.uint8)
    y = 0

    def line(text, color=(235, 235, 235), scale=0.5, x=14, dy=21, thick=1):
        nonlocal y
        y += dy
        if y < h - 6:
            cv2.putText(panel, text, (x, y), FONT, scale, color, thick, cv2.LINE_AA)

    def header(text):
        nonlocal y
        y += 16
        cv2.line(panel, (14, y), (PANEL_W - 14, y), (70, 70, 70), 1)
        line(text, (130, 130, 130), 0.45, dy=18)

    line(f"{fps:.1f} FPS", (0, 230, 0), 0.7, dy=32, thick=2)

    header("OBJETOS")
    if not obj_counts:
        line("-", (110, 110, 110))
    for name, count in obj_counts.most_common(8):
        line(f"{name}  x{count}" if count > 1 else name, x=22)

    header(f"PERSONAS ({len(people)})")
    if not people:
        line("-", (110, 110, 110))
    for tid, hands, face, emotion in people:
        line(f"#{tid}", (255, 200, 90), 0.55, dy=24)
        line("MANOS ARRIBA" if hands else "manos abajo",
             (0, 255, 255) if hands else (110, 110, 110), x=26, dy=19)
        line(f"cara: {'si' if face else 'no'}",
             (0, 230, 0) if face else (110, 110, 110), x=26, dy=19)
        if emotion:
            line(emotion, (255, 170, 255), x=26, dy=19)

    return panel


def save_clip(frames, path):
    """Escribe un mp4 desde el buffer de pre-roll: [(t, jpeg_bytes), ...] en orden.

    El FPS sale del tiempo real transcurrido y no de un valor nominal: la detección corre
    más lento que la cámara, así que el clip tiene que reproducirse a la velocidad a la
    que se vio, no a la que la fuente dice emitir.
    """
    if not frames:
        return
    span = frames[-1][0] - frames[0][0]
    fps = len(frames) / span if span > 0 else 15.0

    def decode(buf):
        return cv2.imdecode(np.frombuffer(buf, np.uint8), cv2.IMREAD_COLOR)

    h, w = decode(frames[0][1]).shape[:2]
    # mp4v viene en la rueda de opencv-python; avc1 necesita openh264 aparte
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for _, buf in frames:
        writer.write(decode(buf))
    writer.release()


def log_event(fh, **kw):
    kw = {"ts": datetime.now(timezone.utc).isoformat(), **kw}
    line = json.dumps(kw, ensure_ascii=False)
    fh.write(line + "\n")
    fh.flush()
    print(line)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", default="0", help="índice de webcam, archivo o URL RTSP")
    ap.add_argument("--device", default="cpu", help="cpu | intel:gpu | 0 (cuda)")
    ap.add_argument("--conf", type=float, default=0.4)
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--objects-model", default="yolo26n.pt")
    ap.add_argument("--pose-model", default="yolo26n-pose.pt")
    ap.add_argument("--events", default="events.jsonl")
    ap.add_argument(
        "--preroll",
        type=float,
        default=PREROLL_SEC,
        help="segundos previos a guardar al detectar manos arriba (0 = no grabar)",
    )
    ap.add_argument("--clips-dir", default="clips")
    ap.add_argument("--no-objects", action="store_true")
    ap.add_argument("--no-pose", action="store_true")
    ap.add_argument("--no-emotion", action="store_true")
    ap.add_argument("--headless", action="store_true", help="no abrir ventana")
    args = ap.parse_args()

    source = int(args.source) if args.source.isdigit() else args.source
    if isinstance(source, str) and source.startswith("rtsp"):
        # UDP pierde paquetes y rompe el decode de HEVC; TCP es más confiable
        os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")

    # DirectShow para webcams en Windows: MSMF (el default) tarda segundos en abrir
    cap = (
        cv2.VideoCapture(source, cv2.CAP_DSHOW)
        if isinstance(source, int) and sys.platform == "win32"
        else cv2.VideoCapture(source)
    )
    if not cap.isOpened():
        sys.exit(f"No pude abrir la fuente: {args.source}")
    # buffer de 1: si la detección va más lenta que la cámara, preferimos perder frames
    # antes que acumular retraso hasta quedar viendo el pasado
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    obj_model = None if args.no_objects else load(args.objects_model, args.device, "detect")
    pose_model = None if args.no_pose else load(args.pose_model, args.device, "pose")

    fer = None
    if pose_model and not args.no_emotion:
        from hsemotion_onnx.facial_emotions import HSEmotionRecognizer

        fer = HSEmotionRecognizer(model_name="enet_b0_8_best_afew")

    # ponytail: estos dicts crecen con cada track_id nuevo y nunca se podan. Son unos
    # bytes por persona vista, irrelevante hasta que corras semanas seguidas; si algún
    # día importa, podalos con los ids presentes en el frame.
    hands_streak = defaultdict(int)  # track_id -> frames seguidos con manos arriba
    hands_active = set()  # track_ids que ya dispararon el evento (para no repetirlo)
    emotions = {}  # track_id -> (etiqueta, frame en que se calculó)
    frame_times = deque(maxlen=30)
    fps = 0.0
    n = 0

    if args.preroll > 0:
        Path(args.clips_dir).mkdir(exist_ok=True)
    preroll = deque()  # (t, jpeg_bytes) de los últimos args.preroll segundos
    clip_threads = []
    last_clip = float("-inf")

    with open(args.events, "a", encoding="utf-8") as events:
        while True:
            t0 = time.perf_counter()
            ok, frame = cap.read()
            if not ok:
                break
            n += 1
            h, w = frame.shape[:2]

            # buffer de pre-roll sobre el frame crudo, antes de dibujarle nada encima.
            # Se poda por timestamp en vez de por un maxlen calculado con el FPS: así se
            # autocalibra solo cuando la carga cambia y el FPS real se mueve.
            if args.preroll > 0:
                ok_enc, jpg = cv2.imencode(
                    ".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY]
                )
                if ok_enc:
                    preroll.append((t0, jpg.tobytes()))
                while preroll and t0 - preroll[0][0] > args.preroll:
                    preroll.popleft()

            annotated = frame.copy()

            obj_counts = Counter()
            people = []

            if obj_model:
                res = obj_model.predict(
                    frame,
                    conf=args.conf,
                    imgsz=args.imgsz,
                    device=args.device,
                    # si el modelo de pose ya dibuja las personas, que este no las repita
                    classes=None if args.no_pose else NON_PERSON,
                    verbose=False,
                )[0]
                annotated = res.plot(img=annotated, conf=False)
                obj_counts.update(
                    res.names[int(c)] for c in res.boxes.cls.cpu().numpy()
                )

            if pose_model:
                res = pose_model.track(
                    frame,
                    conf=args.conf,
                    imgsz=args.imgsz,
                    device=args.device,
                    persist=True,
                    # bytetrack en vez del botsort default: este no intenta compensar el
                    # movimiento de la cámara, que en una cámara fija solo tira warnings
                    tracker="bytetrack.yaml",
                    verbose=False,
                )[0]
                # labels=False: el detector de objetos ya rotula "person" y el detalle
                # de cada persona va al panel, alcanza con el esqueleto y el #id
                annotated = res.plot(img=annotated, labels=False, conf=False)

                boxes = res.boxes
                kpts_all = (
                    res.keypoints.data.cpu().numpy() if res.keypoints is not None else []
                )
                for i, kpts in enumerate(kpts_all):
                    tid = (
                        int(boxes.id[i])
                        if boxes is not None and boxes.id is not None
                        else i
                    )
                    # gesto: manos arriba, con histéresis para que no parpadee
                    if hands_up(kpts):
                        hands_streak[tid] += 1
                    else:
                        hands_streak[tid] = 0
                        hands_active.discard(tid)
                    hands = hands_streak[tid] >= HANDS_UP_FRAMES
                    if hands and tid not in hands_active:
                        hands_active.add(tid)
                        name = None
                        # el cooldown evita clips casi idénticos cuando dos personas
                        # levantan la mano a la vez, o una la baja y la vuelve a subir
                        if preroll and t0 - last_clip >= args.preroll:
                            last_clip = t0
                            name = f"hands_up_{tid}_{datetime.now():%Y%m%d-%H%M%S}.mp4"
                            # en un hilo: volcar 30 s tarda 1-2 s y ahí se congelaría el
                            # loop justo en el momento interesante. list() saca una foto
                            # del deque; las tuplas son inmutables, el hilo lee tranquilo
                            th = threading.Thread(
                                target=save_clip,
                                args=(list(preroll), Path(args.clips_dir) / name),
                                daemon=True,
                            )
                            th.start()
                            clip_threads.append(th)
                        log_event(events, event="hands_up", track_id=tid, clip=name)

                    # cara y emoción
                    face = face_visible(kpts)
                    if face:
                        box = face_box(kpts, w, h)
                        if fer and box:
                            last = emotions.get(tid)
                            if last is None or n - last[1] >= EMOTION_EVERY:
                                x1, y1, x2, y2 = box
                                crop = cv2.cvtColor(
                                    frame[y1:y2, x1:x2], cv2.COLOR_BGR2RGB
                                )
                                label, _ = fer.predict_emotions(crop, logits=False)
                                if last is None or last[0] != label:
                                    log_event(
                                        events,
                                        event="emotion",
                                        track_id=tid,
                                        value=label,
                                    )
                                emotions[tid] = (label, n)
                            cv2.rectangle(annotated, box[:2], box[2:], (0, 255, 255), 1)
                    else:
                        emotions.pop(tid, None)

                    people.append(
                        (tid, hands, face, emotions[tid][0] if tid in emotions else None)
                    )

                    # solo el número sobre la caja; el detalle va al panel lateral
                    if boxes is not None:
                        x1, y1 = boxes.xyxy[i][:2].cpu().numpy().astype(int)
                        cv2.putText(
                            annotated,
                            f"#{tid}",
                            (x1, max(y1 - 8, 18)),
                            FONT,
                            0.6,
                            (255, 200, 90),
                            2,
                            cv2.LINE_AA,
                        )

            if n > 1:  # el primer frame incluye la compilación del modelo, no cuenta
                frame_times.append(time.perf_counter() - t0)
            fps = len(frame_times) / sum(frame_times) if frame_times else 0.0

            if args.headless:
                if n % 30 == 0:
                    print(f"frame {n} — {fps:.1f} FPS")
            else:
                panel = build_panel(annotated.shape[0], fps, obj_counts, people)
                cv2.imshow("vision", np.hstack([annotated, panel]))
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break

    # los threads son daemon: sin este join, salir con 'q' recién disparado el gesto deja
    # el mp4 truncado
    for th in clip_threads:
        th.join()
    cap.release()
    cv2.destroyAllWindows()
    print(f"{n} frames procesados a {fps:.1f} FPS. Eventos en {args.events}")


if __name__ == "__main__":
    main()
