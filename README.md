# Hands demo for the SM2S-QCS6490 Ubuntu and Debian example images

A USB camera looks at a hand. The mirrored picture shows the palm box and the 21 key points of the
hand with the finger lines. Only hands are detected. No picture is stored and nothing leaves the board.

**First version, still in development.** For the example images with kernel 6.6, which carry
Qualcomm's GStreamer plugins. The models run on the GPU.

## Basis

Qualcomm's hand pipeline from the sample `gst-gesture-recognition` in
[qualcomm/gst-plugins-imsdk](https://github.com/qualcomm/gst-plugins-imsdk): palm detector, hand region
step, key point model, overlay.

## Models and labels

- Google's public `gesture_recognizer.task` (float models). Unpack it, then unpack `hand_landmarker.task`
  inside it. Save `hand_detector.tflite` as `~/hands/models/palm_detection.tflite` and
  `hand_landmarks_detector.tflite` as `~/hands/models/hand_landmark.tflite`.
- `palmd_labels.json`, `palmd_settings.json`, `hlandmark_labels.json`, `hlandmark_settings.json` from
  Qualcomm's IM SDK documentation into `~/hands/labels`.

## Start

```
./run-hands.sh /dev/video0
```

## Known limits

- Hold the hand about 1 m from the camera. A hand that fills much of the picture, or sits at the
  picture edge, gets a palm box but no finger lines.
- Point the camera away from the display, or the hand on the display is detected too.
- No install script yet, no gesture names yet, one camera.
