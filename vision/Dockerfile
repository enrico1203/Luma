# Visione della webcam dell'hub, tutta sull'hub: movimento, persone, volti, mani, gesti, clip.
# Modelli di MediaPipe (Apache 2.0): EfficientDet-Lite0, BlazeFace, riconoscimento dei gesti.
FROM python:3.14-slim AS modelli
ARG M=https://storage.googleapis.com/mediapipe-models
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
 && mkdir /models && cd /models \
 && curl -fsSLO $M/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task \
 && curl -fsSLO $M/object_detector/efficientdet_lite0/int8/1/efficientdet_lite0.tflite \
 && curl -fsSLO $M/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite \
 && printf '%s\n' \
    "97952348cf6a6a4915c2ea1496b4b37ebabc50cbbf80571435643c455f2b0482  gesture_recognizer.task" \
    "0720bf247bd76e6594ea28fa9c6f7c5242be774818997dbbeffc4da460c723bb  efficientdet_lite0.tflite" \
    "b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f  blaze_face_short_range.tflite" \
  | sha256sum -c

FROM python:3.14-slim
# ffmpeg scrive le clip; le altre librerie servono a OpenCV e MediaPipe anche senza schermo.
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg libxcb1 libgl1 libegl1 libgles2 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/* \
 && pip install --no-cache-dir --root-user-action=ignore mediapipe==1.4.0 numpy==2.5.5 opencv-contrib-python==5.1.0.95
COPY --from=modelli /models /models
COPY vision/luma_vision.py /app/
# MediaPipe e OpenCV scrivono piccole cache nella cartella di casa.
ENV HOME=/tmp
USER nobody
CMD ["python", "-u", "/app/luma_vision.py"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8094/health')"]
