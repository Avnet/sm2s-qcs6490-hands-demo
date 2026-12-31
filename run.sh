#!/bin/sh
# Hands demo: palm detector, hand region step, 21 key points per hand with finger lines.
# Run install.sh once before the first start.
# Kernel 6.6 (Qualcomm's graphics driver): Qualcomm's GStreamer plugins, models on the GPU.
# Kernel 6.18 (Mesa): hands.py, models on the processor.
# Usage: run.sh [camera device, default: the first USB camera]
cd "$(dirname "$0")" || exit 1
D=$(pwd)/data; M=$D/models; L=$D/labels
[ -s "$M/hand_landmark.tflite" ] || { echo "Run ./install.sh first." >&2; exit 1; }
DEV=$1
if [ -z "$DEV" ]; then
    for d in /dev/v4l/by-id/usb-*-video-index0; do [ -e "$d" ] && { DEV=$d; break; }; done
fi
[ -n "$DEV" ] || { echo "No USB camera found." >&2; exit 1; }
Q="queue max-size-buffers=2 leaky=downstream"
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)} WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-wayland-0}
# Kernel 6.18: graphics on Mesa. Qualcomm's converter and overlay elements cannot cut out a turned
# hand region or draw onto the camera picture there, so a Python program does the work with the
# stock GStreamer elements. The models run on the processor.
[ -e /dev/kgsl-3d0 ] || exec python3 "$(pwd)/hands.py" "$DEV"
CAM="v4l2src io-mode=4 device=$DEV"
XF=qtivtransform; CONV="qtimlvconverter"; DELEGATE=gpu; OVERLAY="qtivoverlay"
SINK="waylandsink sync=false fullscreen=true"
exec qcom-gst gst-launch-1.0 -e \
  $CAM ! $XF flip-horizontal=true ! video/x-raw,format=NV12,width=1280,height=720,framerate=30/1 ! tee name=t1 \
  t1. ! $Q ! qtimetamux name=mux1 \
  t1. ! $Q ! $CONV ! qtimltflite delegate=$DELEGATE model=$M/palm_detection.tflite \
      ! qtimlpostprocess module=palmd results=2 labels=$L/palmd_labels.json settings=$L/palmd_settings.json ! text/x-raw ! mux1. \
  mux1. ! qtimetatransform module=roi-palmd ! tee name=t2 \
  t2. ! $Q ! qtimetamux name=mux2 \
  t2. ! $Q ! $CONV mode=roi-batch-non-cumulative ! qtimltflite delegate=$DELEGATE model=$M/hand_landmark.tflite \
      ! qtimlpostprocess module=hlandmark results=6 labels=$L/hlandmark_labels.json settings=$L/hlandmark_settings.json ! text/x-raw ! mux2. \
  mux2. ! $Q ! $OVERLAY ! $Q ! $SINK
