#!/bin/sh
# Prepares the hands demo on the SM2S-QCS6490 Ubuntu or Debian example image (kernel 6.6 or 6.18).
# Needs internet. Needs no administrator rights: everything goes into the folder data/ here.
# It prints every step. Run it again at any time, finished steps are skipped.
set -e
cd "$(dirname "$0")"
D=$(pwd)/data
command -v qcom-gst >/dev/null || { echo "This image has no qcom-gst. The demo needs the example image with kernel 6.6 (revision l or later) or with kernel 6.18 (revision h or later)." >&2; exit 1; }
mkdir -p "$D/models" "$D/labels"
if [ -s "$D/models/hand_landmark.tflite" ] && [ -s "$D/models/palm_detection.tflite" ]; then
    echo "have   hand models in $D/models"
else
    echo "fetch  gesture_recognizer.task from Google's model storage and unpack the hand models"
    python3 - "$D/models" <<'PY'
import io, sys, urllib.request, zipfile
out = sys.argv[1]
url = ("https://storage.googleapis.com/mediapipe-models/gesture_recognizer/"
       "gesture_recognizer/float16/latest/gesture_recognizer.task")
z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(url).read()))
h = zipfile.ZipFile(io.BytesIO(z.read("hand_landmarker.task")))
g = zipfile.ZipFile(io.BytesIO(z.read("hand_gesture_recognizer.task")))
open(out + "/palm_detection.tflite", "wb").write(h.read("hand_detector.tflite"))
for n in g.namelist():
    open(out + "/" + n, "wb").write(g.read(n))
open(out + "/hand_landmark.tflite", "wb").write(h.read("hand_landmarks_detector.tflite"))
PY
fi
for n in palmd_labels palmd_settings hlandmark_labels hlandmark_settings gesture_labels; do
    f=$D/labels/$n.json
    [ -s "$f" ] && { echo "have   $f"; continue; }
    echo "fetch  https://imsdkdocs.qualcomm.com/labels/$n.json"
    curl -fL --retry 3 -s -A "Mozilla/5.0" -o "$f.part" "https://imsdkdocs.qualcomm.com/labels/$n.json"
    mv "$f.part" "$f"
done
echo "Done. Start the demo with ./run.sh"
