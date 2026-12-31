# Hands demo for the SM2S-QCS6490 Ubuntu and Debian example images

A USB camera looks at a hand. The mirrored picture shows the palm box and the 21 key points of the
hand with the finger lines. Only hands are detected. No picture is stored and nothing leaves the board.

**First version, still in development.** For the example images with kernel 6.6 or 6.18.

The Python program `hands.py` runs the demo on all of them, with the stock GStreamer elements of
the image. The two models run on the processor through the TensorFlow Lite library that comes with
Qualcomm's GStreamer set: about 27 model runs a second with two hands in view, the picture stays at
the camera's rate. While a hand stays in view, its region for the next picture comes from its key
points.

On the images with kernel 6.6 the same steps also run as Qualcomm's GStreamer plugin chain with the
models on the GPU: `./run.sh plugins`. That chain does not work on the images with kernel 6.18
(graphics on Mesa).

## Basis

Qualcomm's hand pipeline from the sample `gst-gesture-recognition` in
[qualcomm/gst-plugins-imsdk](https://github.com/qualcomm/gst-plugins-imsdk): palm detector, hand region
step, key point model, overlay.
`hands.py` follows the same steps: palm detector, hand region turned to the hand's angle, key point
model.

## Install and start

```
./install.sh
./run.sh
```

`install.sh` needs internet and no administrator rights. It fetches Google's public
`gesture_recognizer.task` (float models) and unpacks the palm detector and the key point model from
it, and the label and settings files from Qualcomm's IM SDK documentation. All of it goes into `data/`.

`run.sh` takes the first USB camera. Give a device to pick another one: `./run.sh /dev/video2`.
On an image with libcamera (kernel 6.18) the word `mipi` in place of a device takes a MIPI camera:
`./run.sh mipi`. The camera's device tree must be selected first, see the image's notes on MIPI cameras.
Stop it with Ctrl-C in the terminal.

## Known limits

- Hold the hand about 1 m from the camera. A hand that fills much of the picture, or sits at the
  picture edge, gets a palm box but no finger lines.
- Point the camera away from the display, or the hand on the display is detected too.
- No gesture names yet, one camera.

## Licence

MIT, see `LICENSE`. The models and label files that `install.sh` fetches are not part of this
repository and come under the terms of their publishers.
