"""Reads a short clip, picks frames at a steady interval, and groups flagged frames into events."""
import io
import math
from collections.abc import Iterator
from pathlib import Path

import av
from PIL import Image

MAX_SECONDS = 60
MAX_PIXELS = 3840 * 2160  # 4K


class BadVideo(ValueError):
    """The clip cannot be used. The message is safe to show to the user."""


def _open(path: Path):
    """Only the two expected file types are tried. FFmpeg also knows playlist types that can open other files."""
    with open(path, "rb") as file:
        start = file.read(12)
    kind = "mov" if start[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free") else \
        "matroska" if start[:4] == b"\x1a\x45\xdf\xa3" else None
    if not kind:
        raise BadVideo("This file is not an MP4, MOV or WebM video.")
    container = av.open(str(path), format=kind)
    if not container.streams.video or not container.streams.video[0].codec_context:
        container.close()
        raise BadVideo("This file has no readable video in it.")
    return container


def clip_facts(path: Path) -> dict:
    """Length, frame count and size. Refuses clips that are damaged, too long or too large."""
    try:
        with _open(path) as container:
            stream = container.streams.video[0]
            width, height = stream.codec_context.width, stream.codec_context.height
            # The length written in the file can be missing or wrong, so it is measured
            times = [packet.pts for packet in container.demux(stream) if packet.pts is not None]
            if not times or not width or not height:
                raise BadVideo("This video could not be read. It may be damaged.")
            seconds = float((max(times) - min(times)) * stream.time_base)
    except (av.FFmpegError, OSError):
        raise BadVideo("This video could not be read. It may be damaged.") from None
    if width * height > MAX_PIXELS:
        raise BadVideo("This video is larger than 4K. Use a smaller one.")
    if seconds > MAX_SECONDS + 0.5:
        raise BadVideo(f"This video is {seconds:.0f} seconds long. The limit is {MAX_SECONDS} seconds.")
    return {"seconds": seconds, "frames": len(times), "width": width, "height": height}


def sampled_frames(path: Path, every_ms: int) -> Iterator[tuple[int, bytes]]:
    """The first frame at or after each interval, as (milliseconds from the start, PNG)."""
    due, first = 0, None
    try:
        with _open(path) as container:
            stream = container.streams.video[0]
            stream.codec_context.thread_count = 2  # the free server offers at most 2 cores
            for frame in container.decode(stream):
                if frame.pts is None:
                    continue
                now = float(frame.pts * stream.time_base) * 1000
                first = now if first is None else first
                now -= first
                if now < due - 0.5:  # rounding
                    continue
                yield round(now), _png(frame)
                due = (math.floor((now + 0.5) / every_ms) + 1) * every_ms
    except (av.FFmpegError, OSError):
        raise BadVideo("This video stopped being readable partway. It may be damaged.") from None


def _png(frame) -> bytes:
    image = frame.to_image()
    if frame.rotation:  # phones store clips sideways with a tag
        image = image.rotate(frame.rotation, expand=True)
    image.thumbnail((1024, 1024), Image.Resampling.BILINEAR)
    out = io.BytesIO()
    image.save(out, "PNG", compress_level=1)
    return out.getvalue()


def find_events(frames: list[dict]) -> list[dict]:
    """Flagged frames next to each other, joined into one event with its start, end and highest score."""
    events, running = [], None
    for frame in frames:
        if not frame["is_anomaly"]:
            running = None
            continue
        now, score = frame["timestamp_ms"], frame["score"]
        if running is None:
            running = {"start_ms": now, "end_ms": now, "peak_ms": now, "peak_score": score, "frames": 0}
            events.append(running)
        running["frames"] += 1
        running["end_ms"] = now
        if score > running["peak_score"]:
            running.update(peak_ms=now, peak_score=score)
    return events
