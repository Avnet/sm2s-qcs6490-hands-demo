# Hands demo for the SM2S-QCS6490 Ubuntu and Debian example images

A USB camera looks at a hand. The mirrored picture shows the palm box and the 21 key points of the
hand with the finger lines. Only hands are detected. No picture is stored and nothing leaves the board.

**First version, still in development.** For the example images with kernel 6.6 or 6.18, which
carry Qualcomm's GStreamer plugins. Under kernel 6.6 the models run on the GPU. Under kernel 6.18
(graphics on Mesa, no OpenCL) they run on the processor, and `run.sh` picks that by itself.

## Basis

Qualcomm's hand pipeline from the sample `gst-gesture-recognition` in
[qualcomm/gst-plugins-imsdk](https://github.com/qualcomm/gst-plugins-imsdk): palm detector, hand region
step, key point model, overlay.

## Install and start

```
./install.sh
./run.sh
```

`install.sh` needs internet and no administrator rights. It fetches Google's public
`gesture_recognizer.task` (float models) and unpacks the palm detector and the key point model from
it, and the label and settings files from Qualcomm's IM SDK documentation. All of it goes into `data/`.

`run.sh` takes the first USB camera. Give a device to pick another one: `./run.sh /dev/video2`.
Stop it with Ctrl-C in the terminal.

## Known limits

- Hold the hand about 1 m from the camera. A hand that fills much of the picture, or sits at the
  picture edge, gets a palm box but no finger lines.
- Point the camera away from the display, or the hand on the display is detected too.
- No gesture names yet, one camera.

## Licence

MIT, see `LICENSE`. The models and label files that `install.sh` fetches are not part of this
repository and come under the terms of their publishers.
