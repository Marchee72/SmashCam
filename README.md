# Visión por IP

Detecta objetos y personas desde cualquier fuente de video (webcam, archivo o cámara IP
por RTSP), y sobre cada persona: si levanta las manos, si se le ve la cara, y qué
emoción tiene.

## Instalación

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Python 3.11 y no 3.14: las ruedas de onnxruntime/openvino todavía no están para 3.14.

## Uso

```powershell
.venv\Scripts\python.exe main.py --source 0                      # webcam
.venv\Scripts\python.exe main.py --source video.mp4              # archivo
.venv\Scripts\python.exe main.py --source rtsp://user:pass@ip/…  # cámara IP
```

La ventana muestra el video con las cajas, el esqueleto y el número de cada persona, y
un panel a la derecha con el texto: FPS, objetos detectados con su cantidad, y por
persona si tiene las manos arriba, si se le ve la cara y qué emoción. El texto va al
panel a propósito: encima del video se pisa con las cajas y no se lee.

`q` cierra la ventana. Los eventos se van escribiendo en `events.jsonl`.

Cuando alguien levanta las manos se guarda un clip con los **30 segundos previos** al
gesto en `clips/`, y el nombre del archivo queda en el evento para poder correlacionarlo:

```powershell
.venv\Scripts\python.exe main.py --source 0 --preroll 15   # 15 segundos en vez de 30
.venv\Scripts\python.exe main.py --source 0 --preroll 0    # no grabar nada
```

Flags: `--device intel:gpu` (acelera con la GPU Intel vía OpenVINO, exporta los modelos
la primera vez), `--preroll` (segundos de clip, 0 lo apaga), `--clips-dir`,
`--no-objects`, `--no-pose`, `--no-emotion`, `--headless`, `--conf`, `--imgsz`.

Medido en un Core Ultra 7 258V con Arc 140V, 640x480 con 3 personas en cuadro:
**7.2 FPS en CPU → 22.1 FPS con `--device intel:gpu`**. Solo pose (`--no-objects
--no-emotion`) llega a 50 FPS, así que si necesitás más velocidad, apagá lo que no uses
antes de tocar otra cosa.

Las perillas de calibración (confianza mínima de keypoints, cuántos frames seguidos
hacen falta para el gesto, cada cuánto se recalcula la emoción, `PREROLL_SEC` y
`JPEG_QUALITY`) están como constantes arriba de `main.py`.

## Cómo funciona

Un solo modelo de pose resuelve tres cosas: detecta personas, da los 17 keypoints para
el gesto, y los keypoints de la cara (nariz, ojos, orejas) sirven para saber si se ve la
cara y para recortarla y pasarla al clasificador de emoción. En paralelo corre un
detector de objetos con las 80 clases de COCO.

Modelos: YOLO26n y YOLO26n-pose (`ultralytics`, licencia AGPL-3.0), emoción con
`hsemotion-onnx` (8 clases).

El clip previo sale de un buffer en RAM: cada frame crudo se codifica a JPEG apenas se
lee (~1 MB por segundo a 864x480; los mismos frames sin comprimir serían casi 30 veces
más) y el buffer se poda por timestamp, así que se autocalibra al FPS real en vez de
depender de un valor nominal. Al disparar el gesto se vuelca a mp4 en un hilo aparte: son
1-2 segundos de trabajo y sería justo el peor momento para congelar el loop. El clip
guarda el video limpio, sin cajas ni esqueleto. Un cooldown del mismo largo que el
pre-roll evita clips casi idénticos cuando varias personas levantan la mano a la vez.

## Test

```powershell
.venv\Scripts\python.exe test_rules.py
```

## Cámaras Xiaomi (C400)

La C400 no expone RTSP: solo habla con la nube de Mi Home. Se la traduce con
[go2rtc](https://go2rtc.org/internal/xiaomi/), que soporta el protocolo CS2 de Xiaomi
(modelos `chuangmi.camera.039a04` de 2022 y `039c04` de 2024).

Bajá el binario de go2rtc a `tools/`, arrancalo desde la raíz del repo, abrí
http://localhost:1984 → **Add** → **Xiaomi**, logueate con tu cuenta Mi y elegí la
cámara. Eso escribe el token en `go2rtc.yaml`; después agregás el stream a mano:

```yaml
streams:
  c400: xiaomi://<account_id>:<region>@<ip>?did=<did>&model=chuangmi.camera.039a04
```

go2rtc la republica en `rtsp://127.0.0.1:8554/c400`, que entra en `--source` como
cualquier otra cámara. `go2rtc.yaml` está en `.gitignore` porque lleva el token.

Probado y funcionando: **864x480 a 24 FPS**, ~1 segundo de retraso, sin acumular lag.
`main.py` ya fuerza `rtsp_transport=tcp` y buffer de 1 frame para las fuentes RTSP, así
que no hace falta configurar nada.

Los primeros frames de una fuente RTSP salen grises hasta que llega un keyframe (verás
`hevc: Could not find ref with POC 0` en consola). Es normal, dura menos de un segundo.

El endpoint de snapshot de go2rtc (`/api/frame.jpeg`) tira 500 sin ffmpeg instalado. No
importa: OpenCV trae su propio decoder y lee el RTSP igual.
