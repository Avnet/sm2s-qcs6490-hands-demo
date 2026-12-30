#!/bin/sh
# Hands only: palm detector, 21 key points per hand, gesture name. Qualcomm plugins, models on the GPU.
DEV=${1:-/dev/video0}; H=$HOME/hands; M=$H/models; L=$H/labels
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
  mux2. ! $Q ! qtivoverlay ! $Q ! waylandsink sync=false fullscreen=true $HANDS_EXTRA
