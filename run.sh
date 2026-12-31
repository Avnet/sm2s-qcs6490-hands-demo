#!/bin/sh
# Hands demo: palm detector, hand region step, 21 key points per hand with finger lines.
# Qualcomm's GStreamer plugins. Run install.sh once before the first start.
# Kernel 6.6 (Qualcomm's graphics driver): models on the GPU. Kernel 6.18 (Mesa): models on the processor.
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
if [ -e /dev/kgsl-3d0 ]; then
    CAM="v4l2src io-mode=4 device=$DEV"
    XF=qtivtransform; CONV="qtimlvconverter"; DELEGATE=gpu; OVERLAY="qtivoverlay"
    SINK="waylandsink sync=false fullscreen=true"
else
    # No OpenCL on Mesa, so the models run on the processor. The camera's frames are unpacked on
    # the processor before the first Qualcomm element, and the picture goes to the desktop as BGRx.
    if v4l2-ctl -d "$DEV" --list-formats 2>/dev/null | grep -q MJPG; then
        CAM="v4l2src device=$DEV ! image/jpeg,width=1280,height=720,framerate=30/1 ! jpegdec ! videoconvert ! video/x-raw,format=NV12"
    else
        CAM="v4l2src device=$DEV ! videoconvert ! video/x-raw,format=NV12"
    fi
    XF="qtivtransform engine=fcv"; CONV="qtimlvconverter engine=fcv"; DELEGATE=xnnpack; OVERLAY="qtivoverlay engine=fcv"
    SINK="videoconvert ! video/x-raw,format=BGRx ! waylandsink sync=false fullscreen=true"
fi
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
