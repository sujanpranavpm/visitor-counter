# Live round (in person)

Everything needed to run this counter on a live camera in front of the organisers: the source forms it
accepts, the one config change for latency, a two-minute pre-flight, and what to do when the camera or
the network misbehaves.

Read this before the day, and again in the room. The pre-flight is the part that has to actually run.

## What is verified, and what is not

| Input | Status |
| --- | --- |
| `rtsp://` stream | **Measured.** 2026-11-28, mediamtx on loopback, H.265 2688×1520 at 25 fps: 937 frames read, 607 processed, **13.31 fps**, 2 visitors each with entry and exit, publisher killed 20 s in and restarted 8 s later with video time monotonic and both `face_id`s preserved. `benchmarks/rtsp_2026-11-28.log`. |
| Local camera (`0`, `camera:0`) | **Implemented and unit-tested, not yet run on a real device.** `tests/test_source.py` drives the real reader with a fake capture: device index parsing, latest-frame behaviour, monotonic timestamps, and the clear error for a missing device. The first real webcam run is on you, in the pre-flight. |
| Video file | Measured extensively: `RESULTS.md`. This is the fallback and it is the strongest evidence you have. |

The 13.31 fps figure is this laptop: 12 logical cores, `detector_workers: 4`, CPU only. A different
machine will give a different number — measure it, quote it, never quote 13.88–25.45 fps from the file
runs as if it were the live one.

## Sources you can pass to `--source`

```bash
# laptop / USB camera: the device index as an int
python run.py --source 0 --config config.live.json --out out/live

# same thing, explicit
python run.py --source camera:0 --config config.live.json --out out/live

# network camera
python run.py --source rtsp://user:pass@192.168.1.50:554/stream1 --config config.live.json --out out/live

# MJPEG over HTTP
python run.py --source http://192.168.1.50:8080/video --config config.live.json --out out/live

# fallback: the reference video, as if nothing else worked
python run.py --source data/record_20250620_190324.mp4 --config config.json --out out/live_file
```

Rules that matter at the venue:

- **Anything with `://` is a live stream. A bare number is a camera index.** A file named `0` is not a
  thing; if you ever need one, pass `./0`.
- **One process, one source.** Two cameras means two processes into two `--out` directories, not one
  merged count. Say that if asked instead of implying otherwise.
- **The output directory is the run.** Rerunning into the same `--out` continues it: known faces are
  loaded from `visitors.db`, so a returning visitor keeps their `face_id`. Use a fresh directory for a
  fresh demo (`out/live1`, `out/live2`) so the counts you show are the counts of that demo.
- **Exit codes**: `0` file finished, `1` runtime error (`error: …` on stderr), `2` bad config or path.

## Live time and what `video_time_s` means

On a file it is the frame's PTS. On a camera it is **monotonic seconds since the reader opened the
device**, because camera backends report `CAP_PROP_POS_MSEC` as a constant 0 or as an unreliable wall
clock. On RTSP it stays the stream's PTS, as before. The schema does not change; only the clock source
for a device.

So on a camera, "entry at 12.4 s" means 12.4 s after you pressed Enter, not an absolute time of day.
`created_at` in `visitors.db` and `events.jsonl` is the real wall clock, if anyone asks for the actual
moment.

## Config for the live round

One change from the submitted `config.json`: **lower the prefetch depth**.

```bash
python -c "import json;c=json.load(open('config.json'));c['prefetch_frames']=1;json.dump(c,open('config.live.json','w'),indent=2)"
```

Why: `prefetch_frames: 8` exists for files, where reading ahead keeps the decoder off the critical
path. On a live stream at 25 fps arriving and ~13 fps processed, those 8 frames are ~0.3 s of pure
queueing lag — the main contributor to the 1 500 ms p95 in the RTSP round. At depth 1 the counter
still skips to the latest frame (that is `LiveSource`, not the queue) and the lag the audience sees
drops to roughly one frame plus inference.

Leave everything else alone for the demo:

| Key | Live value | Why |
| --- | --- | --- |
| `prefetch_frames` | **1** | latency, above |
| `detection_frame_skip` | 2 | measured; 3 lost recall |
| `detector_workers` | 4 | measured best on 12 logical cores; on a smaller venue laptop, 2 is the safer start than 0 threads of a struggle — time a 60 s run before changing it |
| `min_face_px` | 32 | faces smaller than this are deliberately ignored — frame the entrance close |
| `det_input_size` | 640 | 320 was measured and rejected |
| `mirror_every` | 2 | side-on faces still get the mirrored retry, half as often |

**Do not tune on stage.** Measure for 60 s, read `metrics.json`, and only then change one key.

## Pre-flight (do this in the room, ~5 minutes)

1. **Find the device index.** Run `python -c "import cv2;print([(i, cv2.VideoCapture(i).isOpened()) for i in range(4)])"` and note which index opens. On most Windows laptops the built-in camera is `0`; a USB camera is usually the next index. If nothing opens, it is the OS permission: **Windows → Settings → Privacy & security → Camera → "Let desktop apps access your camera"**. That switch has cost more demos than any bug.
2. **60-second live run**, in a terminal you can stop:

   ```bash
   python run.py --source 0 --config config.live.json --out out/preflight
   ```

   Walk in front of the camera, wait for the `entry` line in `events.log`, walk out, wait for `exit`.
   Ctrl+C. Confirm `metrics.json` exists and the run exited cleanly (pending events written).
3. **Read the scorecard numbers you will quote**:

   ```bash
   python -c "import json;m=json.load(open('out/preflight/metrics.json'));print({k:m[k] for k in ('frames_processed','fps','latency_ms_p50','latency_ms_p95')})"
   ```

   `fps` is what the pipeline processed; `latency_ms_p95` is read-to-finished per frame. On this
   laptop's RTSP round it was 13.31 fps and 1 500 ms; expect a 720p camera to be at least that fast and
   a 4K one to be slower.
4. **Check the outputs exist**, because these are what the brief asks for: `events.jsonl`, `events.log`,
   `visitors.db`, and a crop per event under `logs/entries|exits/<date>/`.
5. **Dashboard up**: `python dashboard.py --out out/preflight` (defaults to `127.0.0.1:8765`). It is
   read-only, shows aggregate counts and recent error lines, never crops or embeddings.
6. **Have the file run ready** in a second terminal, already tested today, in case the camera or the
   network dies while they are watching.

## Fallbacks, in the order to reach for them

1. **Camera index wrong or busy** — close Zoom/Teams/browser tabs that hold the camera; try the next
   index. Exclusive access is the usual cause of `cannot open camera 0`.
2. **OS permission** — the Windows privacy switch above; also check the laptop's physical camera
   shutter/shortcut key.
3. **RTSP camera on their LAN** — put the laptop on the same network, get the exact URL from them
   (path differs per vendor: `/stream1`, `/h264`, `/live/ch0`…), and if frames are missing or tearing,
   force TCP:

   ```bash
   OPENCV_FFMPEG_CAPTURE_OPTIONS="rtsp_transport;tcp" python run.py --source "rtsp://…" --config config.live.json --out out/live
   ```

   A drop is survivable by design: reconnect once a second, identity kept, video time monotonic. Do not
   restart the process for a 5-second outage; say what it is doing and let it reconnect.
4. **HDMI capture stick** — it appears as a camera device, so it uses the same `--source 0/1/2` path.
   Pick the capture device's index, not the built-in camera's.
5. **No camera and no working network** — run the reference video (`config.json`, not the live config)
   and be explicit that the live path is the measured RTSP round in `benchmarks/rtsp_2026-11-28.log`.
   Never present a file run as a live run.
6. **Their machine, not yours** — install with `pip install -r requirements.txt`, confirm the models
   are in `models/` (both `.onnx` files are committed), run the 60 s pre-flight there, and quote *that*
   machine's `metrics.json`. Do not promise 13 fps on hardware you have not timed.

## Failure messages you may see, and what they mean

| Message | Meaning | Fix |
| --- | --- | --- |
| `error: cannot open camera 0: no device at that index, it is in use by another program, or the OS camera permission is off` | the device did not open | step 1 above; close the app holding it |
| `error: cannot open video <path>` | a file path that is not a file | quote it, or use `./0` if the name looks numeric |
| `error: model file for 'detector' not found: …` | models missing | `python scripts/download_models.py` |
| `method DESCRIBE failed: 404 Not Found` (repeating, from OpenCV) | the RTSP path has no publisher | URL path is wrong, or the camera stream is off — this is the reconnect loop working, not a crash |
| `Could not find ref with POC …` (HEVC) | the stream was cut mid-GOP | harmless; the decoder recovers on the next keyframe |

## What this does, in one sentence, if a judge asks

It counts **unique visitors** by face: each face is embedded, matched against a persistent gallery in
`visitors.db`, and an `entry`/`exit` pair is written with a saved crop the first time that person is
seen and when they leave — with the same `face_id` after a reconnect, a restart or a camera reboot. It
does not do age, gender, emotion, named watchlists, or multi-camera aggregation.

## The 60-second demo, if you get a screen

1. Start the run; say the source (camera index or RTSP URL) and the config knob you lowered.
2. Walk in: `entry face N`, crop appears in the log/dashboard.
3. Walk out: `exit face N`.
4. Walk back in: **same N** — that is the whole point (gallery, not a frame counter).
5. Ctrl+C: shows a clean shutdown with `metrics.json` written.
6. Open `metrics.json`: fps and p95 on that machine, live, measured. Then the fallback file run if
   asked for the scorecard.
