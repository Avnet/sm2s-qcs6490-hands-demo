#!/bin/sh
# Hands demo: palm detector, hand region step, 21 key points per hand with finger lines.
# Run install.sh once before the first start.
# Usage: run.sh [camera device | mipi]     the Python program hands.py, on every example image.
#                                          Default: the first USB camera.
#        run.sh plugins [camera device]    Qualcomm's GStreamer plugin chain with the models on
#                                          the GPU. Only on the example images with kernel 6.6.
cd "$(dirname "$0")" || exit 1
D=$(pwd)/data; M=$D/models; L=$D/labels
[ -s "$M/hand_landmark.tflite" ] || { echo "Run ./install.sh first." >&2; exit 1; }
if [ "$1" != plugins ]; then
    [ -n "$1" ] && exec python3 "$(pwd)/hands.py" "$1"
    exec python3 "$(pwd)/hands.py"
fi
[ -e /dev/kgsl-3d0 ] || { echo "The plugin chain needs an example image with kernel 6.6. Start the demo with ./run.sh" >&2; exit 1; }
DEV=$2
if [ -z "$DEV" ]; then
    for d in /dev/v4l/by-id/usb-*-video-index0; do [ -e "$d" ] && { DEV=$d; break; }; done
fi
[ -n "$DEV" ] || { echo "No USB camera found." >&2; exit 1; }
Q="queue max-size-buffers=2 leaky=downstream"
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)} WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-wayland-0}
exec qcom-gst gst-launch-1.0 -e \
  v4l2src io-mode=4 device=$DEV ! qtivtransform flip-horizontal=true ! video/x-raw,format=NV12,width=1280,height=720,framerate=30/1 ! tee name=t1 \
  t1. ! $Q ! qtimetamux name=mux1 \
  t1. ! $Q ! qtimlvconverter ! qtimltflite delegate=gpu model=$M/palm_detection.tflite \
      ! qtimlpostprocess module=palmd results=2 labels=$L/palmd_labels.json settings=$L/palmd_settings.json ! text/x-raw ! mux1. \
  mux1. ! qtimetatransform module=roi-palmd ! tee name=t2 \
  t2. ! $Q ! qtimetamux name=mux2 \
  t2. ! $Q ! qtimlvconverter mode=roi-batch-non-cumulative ! qtimltflite delegate=gpu model=$M/hand_landmark.tflite \
      ! qtimlpostprocess module=hlandmark results=6 labels=$L/hlandmark_labels.json settings=$L/hlandmark_settings.json ! text/x-raw ! mux2. \
  mux2. ! $Q ! qtivoverlay ! $Q ! waylandsink sync=false fullscreen=true
