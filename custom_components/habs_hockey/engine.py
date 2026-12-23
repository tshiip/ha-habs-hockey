import os, time, threading, subprocess, select, collections
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
import numpy as np
from .detector import Banner
from .live_frames import LiveFrames
from . import calibration, game_clock
from .playlist import Catalog
from .output import origin, route


def playlist_url():
    alias = output_alias
    return origin(base) + alias[0] if alias else base + "/hockey.m3u"


lock = threading.RLock()
active = None
events = collections.deque(maxlen=40)


def event(kind, name, **fields):
    events.append(dict(event=kind, feed=name, **fields))


def schedule(stream):
    def fire():
        with lock:
            if active is stream and not stream.test and settings["enabled"]:
                notify(stream.name, stream.layout)

    if settings["enabled"]:
        timer = threading.Timer(settings["trigger_ms"] / 1000, fire)
        timer.daemon = True
        timer.start()


class Stream:
    def __init__(self, name, url):
        self.name = name
        self.layout = None
        self.started = time.monotonic()
        self.last_out = self.last_frame = self.last_read = self.first_out = None
        self.samples = collections.deque(maxlen=20)
        self.clock = url is None
        self.timing = calibration.Timing() if self.clock else None
        self.sync = None
        self.comparison = None
        self.video_ms = settings["video_ms"]
        cmd = [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-threads",
            "2",
            "-filter_threads",
            "1",
        ]
        self.test = url in fixtures
        self.live_frames = None if self.clock or self.test else LiveFrames()

        if self.test:
            cmd += ["-re", "-i", url]
        elif url:
            cmd += [
                "-analyzeduration",
                os.getenv("ANALYZE_US", "300000"),
                "-probesize",
                os.getenv("PROBE_BYTES", "524288"),
                "-rw_timeout",
                "12000000",
                "-protocol_whitelist",
                "http,https,tcp,tls,crypto",
                "-i",
                url,
            ]
        else:
            cmd += [
                "-f", "rawvideo", "-pixel_format", "gray",
                "-video_size", "640x360", "-framerate", "10", "-i", "pipe:0",
            ]
        cmd += ["-map", "0:v:0", "-map", "0:a?"]
        cmd += (
            ["-c", "copy"]
            if url
            else [
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-tune",
                "zerolatency",
                "-g",
                "10", "-pix_fmt", "yuv420p", "-muxrate", "1500k",
            ]
        )
        cmd += [
            "-max_interleave_delta",
            "250000",
            "-flush_packets",
            "1",
            "-muxdelay",
            "0",
            "-f",
            "mpegts",
            "pipe:1",
        ]
        r, w = os.pipe()
        if url:
            cmd += [
                "-map",
                "0:v:0",
                "-vf",
                game_clock.FILTER,
                "-pix_fmt",
                "bgr24",
                "-threads",
                "1",
                "-f",
                "rawvideo",
                f"pipe:{w}",
            ]
        try:
            self.proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE if self.clock else None,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                pass_fds=(w,),
                bufsize=0,
            )
        except Exception:
            os.close(r)
            raise
        finally:
            os.close(w)
        self.pipe = os.fdopen(r, "rb")
        if self.clock:
            self.pipe.close()
            threading.Thread(target=calibration.feed, args=(self.proc, self.timing), daemon=True).start()

    def detect(self):
        detector = Banner()
        size = 288 * 93 * 3
        clock = game_clock.GameClock()
        with self.pipe:
            while True:
                frame = self.pipe.read(size)
                while frame and len(frame) < size:
                    part = self.pipe.read(size-len(frame))
                    if not part:
                        return
                    frame += part
                if len(frame) != size:
                    return
                if active is not self:
                    return
                image = np.frombuffer(frame, np.uint8).reshape(93, 288, 3)
                tile = image[:57]

                now = time.monotonic()
                rd, kind = detector.update(now, tile)
                if not self.test:
                    value = game_clock.read_any(image[57:], clock.templates, rd[0] if rd else None)
                    clock.update(now, value)
                    self.sync = (clock.seen, clock.target, clock.crossed, tuple(clock.history))
                with lock:
                    if active is not self:
                        return
                    self.last_frame = time.monotonic()
                    self.samples.append(self.last_frame)
                    if rd:
                        self.last_read = self.last_frame
                    if self.layout != detector.reader.active:
                        self.layout = detector.reader.active
                        event("layout", self.name, layout=self.layout)
                    if kind == "animation":
                        if self.test:
                            notify(self.name, self.layout, True)
                        else:
                            schedule(self)

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc.stdout.close()


def health(s, now):
    if s is None:
        return dict(state="Idle", playback="Idle", scanning=False, ready=False)
    playing = s.last_out is not None and now - s.last_out < 4
    scanning = s.last_frame is not None and now - s.last_frame < 2
    fresh = s.last_read is not None and now - s.last_read < 5
    preview = s.test
    ready = bool(playing and scanning and fresh and s.layout and not preview)
    playback = (
        "Streaming" if playing else ("Stalled" if s.last_out is not None else "Loading")
    )
    if not playing:
        state = playback
    elif s.clock:
        state = "Calibration clock"
    elif not scanning:
        state = "Waiting for frames" if not s.samples else "Scanner stalled"
    elif preview:
        state = "Test preview only"
    elif ready:
        state = "Ready for goals" if settings["enabled"] else "Ready · events off"
    elif s.layout:
        state = "Waiting for scoreboard"
    else:
        state = "Scanning for Montreal scoreboard"
    fps = (
        (len(s.samples) - 1) / max(0.001, s.samples[-1] - s.samples[0])
        if scanning and len(s.samples) > 1
        else 0
    )
    return dict(
        state=state,
        playback=playback,
        scanning=scanning,
        ready=ready,
        broadcaster={
            "stack": "TSN · stacked",
            "wide": "TSN · horizontal",
            "sn": "Sportsnet",
        }.get(s.layout),
        fps=round(fps, 1),
        scoreboard_visible=fresh,
        clock=s.clock,
        startup_ms=round((s.first_out - s.started) * 1000) if s.first_out else None,
        elapsed=round(now - s.started),
        last_frame_ms=round((now - s.last_frame) * 1000) if s.last_frame else None,
    )


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, data, mime="text/plain", code=200):
        if isinstance(data, str):
            data = data.encode()
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        global active
        path = urlsplit(self.path).path
        path, stream_prefix = route(path, prefix, output_alias)
        if path is None:
            return self.reply("Missing", code=404)
        stream_base = origin(base) + stream_prefix
        if path == "/calibration.m3u":
            return self.reply(
                '#EXTM3U\n#EXTINF:-1 group-title="Habs Hockey",Calibration UTC\n'
                + stream_base + "/clock.ts\n",
                "audio/x-mpegurl",
            )
        if path == "/clock.ts":
            name, url = "Clock", None
        elif path in tests:
            name, url = "Test", tests[path]
        elif path == "/hockey.m3u" or path.startswith("/live/"):
            try:
                items = catalog.load(path == "/hockey.m3u")
            except RuntimeError:
                return self.reply("Check M3U source and channel filter", code=503)
            if path == "/hockey.m3u":
                lines = ["#EXTM3U"]
                for key, label, _, epg, group in items.values():
                    lines.extend(
                        [
                            f'#EXTINF:-1 tvg-id="{epg}" group-title="{group}",{label}',
                            f"{stream_base}/live/{key}.ts",
                        ]
                    )
                lines.extend(
                    [
                        '#EXTINF:-1 group-title="Habs Hockey",Calibration UTC',
                        stream_base + "/clock.ts",
                    ]
                )
                if tests:
                    lines.extend(
                        [
                            '#EXTINF:-1 group-title="Habs Hockey",Habs replay (test only)',
                            stream_base + "/test/goal.ts",
                        ]
                    )
                return self.reply("\n".join(lines) + "\n", "application/x-mpegURL")
            key = path[6:].removesuffix(".ts")
            if key not in items:
                return self.reply("Refresh playlist", code=404)
            _, name, url, _, _ = items[key]
        else:
            return self.reply("Missing", code=404)
        if self.command == "HEAD":
            self.send_response(200)
            self.send_header("Content-Type", "video/mp2t")
            self.end_headers()
            return
        with lock:
            if active:
                active.close()
            active = None
            s = Stream(name, url)
            active = s
            event("open", name)
            if not s.clock:
                threading.Thread(target=s.detect, daemon=True).start()
        try:
            self.connection.settimeout(5)
            sent = eof = False
            pending = collections.deque()
            queued = 0
            while active is s:
                now = time.monotonic()
                if pending and pending[0][0] <= now:
                    due, data = pending.popleft()
                    queued -= len(data)
                    if not sent:
                        self.send_response(200)
                        self.send_header("Content-Type", "video/mp2t")
                        self.end_headers()
                        sent = True
                        with lock:
                            event(
                                "playback_started",
                                s.name,
                                buffer_ms=round((now - due) * 1000 + s.video_ms),
                            )
                    self.wfile.write(data)
                    s.last_out = time.monotonic()
                    if s.timing:
                        s.timing.written(data, s.last_out)
                    elif s.live_frames:
                        s.live_frames.written(data)
                    if s.first_out is None:
                        s.first_out = s.last_out
                    continue
                if eof and not pending:
                    break
                timeout = min(1, pending[0][0] - now) if pending else 1
                ready = select.select(
                    [self.connection] if eof else [s.proc.stdout, self.connection],
                    [],
                    [],
                    timeout,
                )[0]
                if self.connection in ready:
                    break
                if s.proc.stdout not in ready:
                    if not sent and time.monotonic() - s.started > 30:
                        break
                    continue
                data = s.proc.stdout.read(65536)
                if not data:
                    eof = True
                    continue
                queued += len(data)
                if queued > 64 * 1024 * 1024:
                    break
                pending.append((time.monotonic() + s.video_ms / 1000, data))
            if not sent:
                self.reply("Feed unavailable", code=502)
        except (OSError, ValueError):
            pass
        finally:
            with lock:
                if active is s:
                    s.close()
                    active = None
                    event("idle", name)


def start(cfg, source, callback):
    global settings, catalog, base, prefix, notify, tests, fixtures, output_alias
    output_alias = cfg.get("output_alias")
    notify = callback
    settings = dict(
        allowance_ms=cfg.get("allowance_ms", 2000), video_ms=cfg["video_ms"], trigger_ms=cfg["trigger_ms"], enabled=cfg["enabled"]
    )
    catalog = Catalog(source, cfg.get("playlist_url"))
    base = cfg["public_url"].rstrip("/")
    prefix = urlsplit(base).path
    tests = {
        "/test/" + key + ".ts": str(source.parent / (key + ".mp4"))
        for key in ("goal",)
        if (source.parent / (key + ".mp4")).is_file()
    }
    fixtures = set(tests.values())
    server = ThreadingHTTPServer((cfg["bind"], cfg["port"]), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def stop(server):
    global active
    server.shutdown()
    with lock:
        old = active
        active = None
    if old:
        old.close()
    server.server_close()


def replay(path):
    """Scan a bounded local clip without taking the live viewer's slot."""
    if not path.is_file():
        raise FileNotFoundError(path)
    raw = subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-threads",
            "2",
            "-filter_threads",
            "1",
            "-protocol_whitelist",
            "file",
            "-i",
            str(path),
            "-t",
            "60",
            "-an",
            "-vf",
            "fps=4,crop=iw*0.51:ih*0.18:0:0:exact=1,scale=288:57:flags=area",
            "-pix_fmt",
            "bgr24",
            "-threads",
            "1",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        capture_output=True,
        timeout=90,
        check=True,
    ).stdout
    reader = Banner()
    for i, tile in enumerate(np.frombuffer(raw, np.uint8).reshape(-1, 57, 288, 3)):
        if reader.update(100 + i / 4, tile)[1] == "animation":
            return reader.reader.active
    return None
