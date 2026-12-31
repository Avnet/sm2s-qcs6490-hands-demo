#!/usr/bin/env python3
"""Hands demo for the SM2S-QCS6490 example images, kernel 6.6 and 6.18.

Camera, drawing and display use the stock GStreamer elements of the image. The two models (palm
detector and hand key points) run on the processor through the TensorFlow Lite library that comes
with Qualcomm's GStreamer set. run.sh starts this program.

Usage: hands.py [camera device]   (the word mipi in place of a device: MIPI camera through libcamera)
Test options: --frames PATTERN reads numbered JPEG files in place of a camera (for example
/tmp/f%03d.jpg), --save FOLDER writes JPEG pictures in place of the display, --stats prints rates.
"""
import argparse
import ctypes
import glob
import math
import os
import signal
import subprocess
import sys
import threading
import time

import numpy as np
import gi

gi.require_version("Gst", "1.0")
gi.require_foreign("cairo")
from gi.repository import GLib, Gst  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(HERE, "data", "models")
TFLITE = "/opt/qcom/gst/lib/libtensorflowlite_c.so.2"

WIDTH, HEIGHT = 1280, 720
PALM_SIZE = 192
HAND_SIZE = 224
PALM_SCORE = 0.5
HAND_SCORE = 0.5
MAX_HANDS = 2
# With one hand in view the palm detector runs on every N-th frame to find a second hand.
SEARCH_EVERY = 6

LINES = ((0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10),
         (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18),
         (18, 19), (19, 20), (0, 17))
ROI_POINTS = (0, 1, 2, 3, 5, 6, 9, 10, 13, 14, 17, 18)


class Model:
    """One TensorFlow Lite model through the C interface of the library."""

    def __init__(self, lib, path, threads):
        self.lib = lib
        self.model = lib.TfLiteModelCreateFromFile(path.encode())
        if not self.model:
            raise RuntimeError("cannot load " + path)
        options = lib.TfLiteInterpreterOptionsCreate()
        lib.TfLiteInterpreterOptionsSetNumThreads(options, threads)
        self.interp = lib.TfLiteInterpreterCreate(self.model, options)
        lib.TfLiteInterpreterOptionsDelete(options)
        if not self.interp or lib.TfLiteInterpreterAllocateTensors(self.interp) != 0:
            raise RuntimeError("cannot prepare " + path)
        self.input = lib.TfLiteInterpreterGetInputTensor(self.interp, 0)
        self.outputs = []
        for i in range(lib.TfLiteInterpreterGetOutputTensorCount(self.interp)):
            t = lib.TfLiteInterpreterGetOutputTensor(self.interp, i)
            shape = tuple(lib.TfLiteTensorDim(t, d) for d in range(lib.TfLiteTensorNumDims(t)))
            name = (lib.TfLiteTensorName(t) or b"").decode()
            self.outputs.append((t, shape, name))

    def run(self, data):
        lib = self.lib
        data = np.ascontiguousarray(data, dtype=np.float32)
        if lib.TfLiteTensorCopyFromBuffer(self.input, data.ctypes.data, data.nbytes) != 0:
            raise RuntimeError("input size does not fit the model")
        if lib.TfLiteInterpreterInvoke(self.interp) != 0:
            raise RuntimeError("model run failed")
        results = []
        for t, shape, _name in self.outputs:
            out = np.empty(shape, dtype=np.float32)
            lib.TfLiteTensorCopyToBuffer(t, out.ctypes.data, out.nbytes)
            results.append(out)
        return results


def load_tflite():
    lib = ctypes.CDLL(TFLITE)
    p, i, s = ctypes.c_void_p, ctypes.c_int32, ctypes.c_size_t
    signatures = {
        "TfLiteModelCreateFromFile": (p, [ctypes.c_char_p]),
        "TfLiteInterpreterOptionsCreate": (p, []),
        "TfLiteInterpreterOptionsSetNumThreads": (None, [p, i]),
        "TfLiteInterpreterOptionsDelete": (None, [p]),
        "TfLiteInterpreterCreate": (p, [p, p]),
        "TfLiteInterpreterAllocateTensors": (i, [p]),
        "TfLiteInterpreterGetInputTensor": (p, [p, i]),
        "TfLiteInterpreterGetOutputTensorCount": (i, [p]),
        "TfLiteInterpreterGetOutputTensor": (p, [p, i]),
        "TfLiteInterpreterInvoke": (i, [p]),
        "TfLiteTensorNumDims": (i, [p]),
        "TfLiteTensorDim": (i, [p, i]),
        "TfLiteTensorName": (ctypes.c_char_p, [p]),
        "TfLiteTensorCopyFromBuffer": (i, [p, p, s]),
        "TfLiteTensorCopyToBuffer": (i, [p, p, s]),
    }
    for name, (restype, argtypes) in signatures.items():
        f = getattr(lib, name)
        f.restype, f.argtypes = restype, argtypes
    return lib


def palm_anchors():
    parts = []
    for stride, count in ((8, 2), (16, 6)):
        g = PALM_SIZE // stride
        ys, xs = np.mgrid[0:g, 0:g]
        c = np.stack([(xs + 0.5) / g, (ys + 0.5) / g], -1).reshape(-1, 1, 2)
        parts.append(np.repeat(c, count, axis=1).reshape(-1, 2))
    return np.concatenate(parts).astype(np.float32)


def turn(angle):
    return angle - 2 * math.pi * math.floor((angle + math.pi) / (2 * math.pi))


class Hands:
    """Palm detector, hand region and key points for one picture at a time."""

    def __init__(self, width, height, threads):
        lib = load_tflite()
        self.palm = Model(lib, os.path.join(MODELS, "palm_detection.tflite"), threads)
        self.hand = Model(lib, os.path.join(MODELS, "hand_landmark.tflite"), threads)
        self.w, self.h = width, height
        self.anchors = palm_anchors()
        self.regs = next(k for k, o in enumerate(self.palm.outputs) if o[1][-1] == 18)
        self.scores = next(k for k, o in enumerate(self.palm.outputs) if o[1][-1] == 1)
        self.tracked = []
        self.frame_no = 0
        # The picture is fitted into the square palm input with bars above and below.
        self.scale = PALM_SIZE / max(width, height)
        self.pw, self.ph = round(width * self.scale), round(height * self.scale)
        self.px, self.py = (PALM_SIZE - self.pw) // 2, (PALM_SIZE - self.ph) // 2
        step = 1 / self.scale
        xs = (np.arange(self.pw) + 0.5) * step - 0.5
        ys = (np.arange(self.ph) + 0.5) * step - 0.5
        self.taps = []
        for dy in (-0.25, 0.25):
            for dx in (-0.25, 0.25):
                xi = np.clip(np.rint(xs + dx * step), 0, width - 1).astype(np.intp)
                yi = np.clip(np.rint(ys + dy * step), 0, height - 1).astype(np.intp)
                self.taps.append((yi[:, None], xi[None, :]))
        u = (np.arange(HAND_SIZE, dtype=np.float32) + 0.5) / HAND_SIZE - 0.5
        self.u, self.v = u[None, :], u[:, None]

    def find_palms(self, frame):
        small = np.zeros((self.ph, self.pw, 3), np.float32)
        for yi, xi in self.taps:
            small += frame[yi, xi, 2::-1]
        tensor = np.zeros((1, PALM_SIZE, PALM_SIZE, 3), np.float32)
        tensor[0, self.py:self.py + self.ph, self.px:self.px + self.pw] = small / (4 * 255.0)
        out = self.palm.run(tensor)
        raw = out[self.regs].reshape(-1, 18)
        score = 1 / (1 + np.exp(-np.clip(out[self.scores].reshape(-1), -50, 50)))
        keep = np.nonzero(score > PALM_SCORE)[0]
        if keep.size == 0:
            return []
        raw, score, anchors = raw[keep], score[keep], self.anchors[keep]
        # Box centre, box size and seven palm points, all in picture pixels.
        pts = raw.reshape(-1, 9, 2).copy()
        pts[:, 0] += anchors * PALM_SIZE
        pts[:, 2:] += anchors[:, None, :] * PALM_SIZE
        pts[:, 0, 0] -= self.px
        pts[:, 0, 1] -= self.py
        pts[:, 2:, 0] -= self.px
        pts[:, 2:, 1] -= self.py
        pts /= self.scale
        left, right = pts[:, 0, 0] - pts[:, 1, 0] / 2, pts[:, 0, 0] + pts[:, 1, 0] / 2
        top, bottom = pts[:, 0, 1] - pts[:, 1, 1] / 2, pts[:, 0, 1] + pts[:, 1, 1] / 2
        area = (right - left) * (bottom - top)
        order = list(np.argsort(-score))
        palms = []
        while order and len(palms) < MAX_HANDS:
            a = order[0]
            iw = np.minimum(right[a], right[order]) - np.maximum(left[a], left[order])
            ih = np.minimum(bottom[a], bottom[order]) - np.maximum(top[a], top[order])
            inter = np.clip(iw, 0, None) * np.clip(ih, 0, None)
            same = inter / (area[a] + area[order] - inter + 1e-6) > 0.3
            group = [o for o, s in zip(order, same) if s]
            weight = score[group][:, None, None]
            palms.append((pts[group] * weight).sum(0) / weight.sum())
            order = [o for o, s in zip(order, same) if not s]
        rois = []
        for p in palms:
            (cx, cy), (w, h) = p[0], p[1]
            rot = turn(math.pi / 2 - math.atan2(-(p[4, 1] - p[2, 1]), p[4, 0] - p[2, 0]))
            cx += 0.5 * h * math.sin(rot)
            cy -= 0.5 * h * math.cos(rot)
            rois.append((float(cx), float(cy), float(max(w, h) * 2.6), rot))
        return rois

    def key_points(self, frame, roi):
        cx, cy, size, rot = roi
        c, s = math.cos(rot), math.sin(rot)
        x = np.rint(cx + size * (self.u * c - self.v * s)).astype(np.intp)
        y = np.rint(cy + size * (self.u * s + self.v * c)).astype(np.intp)
        inside = (x >= 0) & (x < self.w) & (y >= 0) & (y < self.h)
        crop = frame[np.clip(y, 0, self.h - 1), np.clip(x, 0, self.w - 1), 2::-1]
        crop = crop.astype(np.float32) / 255.0
        crop[~inside] = 0
        out = self.hand.run(crop[None])
        points = present = None
        for (_t, shape, name), data in zip(self.hand.outputs, out):
            if shape[-1] == 63 and points is None and np.abs(data).max() > 2:
                points = data.reshape(21, 3)
            elif shape[-1] == 1 and present is None:
                present = float(data.reshape(-1)[0])
        if points is None or present is None or present < HAND_SCORE:
            return None
        pu = points[:, 0] / HAND_SIZE - 0.5
        pv = points[:, 1] / HAND_SIZE - 0.5
        return np.stack([cx + size * (pu * c - pv * s), cy + size * (pu * s + pv * c)], 1)

    @staticmethod
    def roi_from_points(p):
        tx = ((p[5, 0] + p[13, 0]) / 2 + p[9, 0]) / 2
        ty = ((p[5, 1] + p[13, 1]) / 2 + p[9, 1]) / 2
        rot = turn(math.pi / 2 - math.atan2(-(ty - p[0, 1]), tx - p[0, 0]))
        c, s = math.cos(rot), math.sin(rot)
        q = p[list(ROI_POINTS)]
        mid = (q.min(0) + q.max(0)) / 2
        d = q - mid
        rx = d[:, 0] * c + d[:, 1] * s
        ry = -d[:, 0] * s + d[:, 1] * c
        mx, my = (rx.max() + rx.min()) / 2, (ry.max() + ry.min()) / 2
        w, h = rx.max() - rx.min(), ry.max() - ry.min()
        cx = mx * c - my * s + mid[0] + 0.1 * h * s
        cy = mx * s + my * c + mid[1] - 0.1 * h * c
        return (float(cx), float(cy), float(max(w, h) * 2.0), rot)

    def process(self, frame):
        """Returns a list of hands, each as (region, 21 points in picture pixels)."""
        self.frame_no += 1
        rois = list(self.tracked)
        if not rois or (len(rois) < MAX_HANDS and self.frame_no % SEARCH_EVERY == 0):
            for new in self.find_palms(frame):
                if all(math.hypot(new[0] - r[0], new[1] - r[1]) > 0.5 * max(new[2], r[2])
                       for r in rois):
                    rois.append(new)
        hands, self.tracked = [], []
        for roi in rois[:MAX_HANDS]:
            points = self.key_points(frame, roi)
            if points is None:
                continue
            nxt = self.roi_from_points(points)
            if nxt[2] < 16 or not (0 <= nxt[0] < self.w and 0 <= nxt[1] < self.h):
                continue
            if any(math.hypot(nxt[0] - t[0], nxt[1] - t[1]) < 0.3 * max(nxt[2], t[2])
                   for t in self.tracked):
                continue
            hands.append((roi, points))
            self.tracked.append(nxt)
        return hands


class Demo:
    def __init__(self, args):
        self.args = args
        self.lock = threading.Lock()
        self.result = []
        self.hands = None
        self.runs = 0
        self.shown = 0
        self.busy = 0.0
        self.mark = time.monotonic()
        self.loop = GLib.MainLoop()
        self.pipeline = Gst.parse_launch(self.description())
        self.pipeline.get_by_name("draw").connect("draw", self.on_draw)
        self.pipeline.get_by_name("ai").connect("new-sample", self.on_sample)
        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::error", self.on_error)
        bus.connect("message::eos", lambda *_: self.loop.quit())
        for sig in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, self.on_signal)

    def description(self):
        a = self.args
        if a.frames:
            source = ("multifilesrc location=%s caps=image/jpeg,framerate=30/1 ! jpegdec "
                      "! identity sync=true" % a.frames)
        elif a.device == "mipi":
            if Gst.ElementFactory.find("libcamerasrc") is None:
                sys.exit("This image has no libcamera element for a MIPI camera.")
            source = "libcamerasrc ! video/x-raw,width=%d,height=%d" % (WIDTH, HEIGHT)
        else:
            formats = subprocess.run(["v4l2-ctl", "-d", a.device, "--list-formats"],
                                     capture_output=True, text=True).stdout
            if "MJPG" in formats:
                source = ("v4l2src device=%s ! image/jpeg,width=1280,height=720,framerate=30/1 "
                          "! jpegdec" % a.device)
            else:
                source = "v4l2src device=%s ! videoconvert ! videoscale" % a.device
        if a.save:
            os.makedirs(a.save, exist_ok=True)
            sink = ("videoconvert ! video/x-raw,format=I420 ! jpegenc "
                    "! multifilesink location=%s/out%%04d.jpg" % a.save)
        else:
            sink = "videoconvert ! waylandsink sync=false fullscreen=true"
        return (source + " ! videoconvert ! videoflip method=horizontal-flip "
                "! video/x-raw,format=BGRx,width=%d,height=%d ! tee name=t " % (WIDTH, HEIGHT) +
                "t. ! queue max-size-buffers=2 leaky=downstream ! cairooverlay name=draw ! " + sink +
                " t. ! queue max-size-buffers=1 leaky=downstream "
                "! appsink name=ai emit-signals=true max-buffers=1 drop=true sync=false")

    def on_sample(self, sink):
        sample = sink.emit("pull-sample")
        if sample is None:
            return Gst.FlowReturn.OK
        buf = sample.get_buffer()
        ok, info = buf.map(Gst.MapFlags.READ)
        if not ok:
            return Gst.FlowReturn.OK
        try:
            if self.hands is None:
                self.hands = Hands(WIDTH, HEIGHT, self.args.threads)
            h = self.hands
            frame = np.frombuffer(info.data, np.uint8, h.w * h.h * 4).reshape(h.h, h.w, 4)
            start = time.monotonic()
            result = h.process(frame)
            self.busy += time.monotonic() - start
        finally:
            buf.unmap(info)
        with self.lock:
            self.result = result
        self.runs += 1
        if self.args.stats and time.monotonic() - self.mark >= 5:
            span = time.monotonic() - self.mark
            print("model runs %.1f a second, %.1f ms each, picture %.1f a second, hands %d"
                  % (self.runs / span, 1000 * self.busy / max(self.runs, 1), self.shown / span,
                     len(result)), flush=True)
            self.runs, self.shown, self.busy, self.mark = 0, 0, 0.0, time.monotonic()
        return Gst.FlowReturn.OK

    def on_draw(self, _overlay, cr, _timestamp, _duration):
        self.shown += 1
        with self.lock:
            result = self.result
        for (cx, cy, size, rot), points in result:
            cr.save()
            cr.translate(cx, cy)
            cr.rotate(rot)
            cr.rectangle(-size / 2, -size / 2, size, size)
            cr.restore()
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.55)
            cr.set_line_width(2)
            cr.stroke()
            cr.set_line_width(4)
            cr.set_source_rgb(0.10, 0.85, 0.35)
            for a, b in LINES:
                cr.move_to(points[a, 0], points[a, 1])
                cr.line_to(points[b, 0], points[b, 1])
            cr.stroke()
            cr.set_source_rgb(1.0, 0.25, 0.20)
            for x, y in points:
                cr.arc(x, y, 6, 0, 2 * math.pi)
                cr.fill()

    def on_error(self, _bus, message):
        err, detail = message.parse_error()
        print("Error: %s" % err.message, file=sys.stderr)
        if self.args.stats and detail:
            print(detail, file=sys.stderr)
        self.loop.quit()

    def on_signal(self):
        self.loop.quit()
        return GLib.SOURCE_REMOVE

    def run(self):
        self.pipeline.set_state(Gst.State.PLAYING)
        try:
            self.loop.run()
        finally:
            self.pipeline.set_state(Gst.State.NULL)


def main():
    parser = argparse.ArgumentParser(description="Hands demo")
    parser.add_argument("device", nargs="?", help="camera device or the word mipi, default: the first USB camera")
    parser.add_argument("--frames", help="numbered JPEG files in place of a camera")
    parser.add_argument("--save", help="folder for JPEG pictures in place of the display")
    parser.add_argument("--stats", action="store_true", help="print rates every 5 seconds")
    parser.add_argument("--threads", type=int, default=4, help="processor threads for the models")
    args = parser.parse_args()
    if not os.path.isfile(os.path.join(MODELS, "hand_landmark.tflite")):
        sys.exit("Run ./install.sh first.")
    if not os.path.isfile(TFLITE):
        sys.exit("This image has no " + TFLITE)
    if not args.frames and not args.device:
        found = sorted(glob.glob("/dev/v4l/by-id/usb-*-video-index0"))
        if not found:
            sys.exit("No USB camera found.")
        args.device = found[0]
    os.environ.setdefault("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid())
    os.environ.setdefault("WAYLAND_DISPLAY", "wayland-0")
    Gst.init(None)
    Demo(args).run()


if __name__ == "__main__":
    main()
