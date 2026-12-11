"""Build the 1080p caption overlays, end card, and timecoded caption track."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT, FPS = 1920, 1080, 30
BACKGROUND = "#131624"
FOREGROUND = "#f3f5ff"
ACCENT = "#aabdff"
LABEL_COLOR = "#b6bfd7"
SANS = (
    "/System/Library/Fonts/Avenir Next.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)
MONO = (
    "/System/Library/Fonts/Menlo.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
)


def font(size: int, *, mono: bool = False, bold: bool = False) -> ImageFont.FreeTypeFont:
    family = MONO if mono else SANS
    override = os.environ.get("DEMO_MONO_FONT" if mono else "DEMO_SANS_FONT")
    path = override or next((name for name in family if Path(name).is_file()), None)
    if path is None:
        raise RuntimeError("Set DEMO_SANS_FONT and DEMO_MONO_FONT to local fonts.")
    index = 2 if bold and path == SANS[0] else 0
    return ImageFont.truetype(path, size, index=index)


def overlay(label: str, caption: str, detail: str, output: Path) -> None:
    image = Image.new("RGBA", (WIDTH, HEIGHT))
    if not caption:
        image.save(output)
        return
    draw = ImageDraw.Draw(image)
    draw.line((128, 59, 1792, 59), fill="#30384f", width=2)
    draw.ellipse((129, 27, 142, 40), fill=ACCENT)
    draw.text((158, 33), label.upper(), fill=FOREGROUND, font=font(23, mono=True), anchor="lm")
    draw.text((1792, 33), detail, fill=LABEL_COLOR, font=font(21, mono=True), anchor="rm")
    caption_font = font(48, bold=True)
    text_width = draw.textlength(caption, font=caption_font)
    if text_width > WIDTH - 180:
        caption_font = font(int(48 * (WIDTH - 180) / text_width), bold=True)
        text_width = draw.textlength(caption, font=caption_font)
    edge = int((WIDTH - text_width) / 2) - 31
    draw.rounded_rectangle((edge, 986, WIDTH - edge, 1066), radius=19, fill=(5, 8, 17, 218))
    draw.text((WIDTH // 2, 1024), caption, fill=FOREGROUND, font=caption_font, anchor="mm")
    image.save(output)


def end_card(output: Path) -> None:
    light = Image.new("RGB", (240, 135))
    pixels = light.load()
    assert pixels is not None
    for y in range(light.height):
        for x in range(light.width):
            glow = max(0.0, 1 - ((x - 168) / 158) ** 2 - ((y - 34) / 122) ** 2)
            pixels[x, y] = (int(15 + 15 * glow), int(19 + 15 * glow), int(32 + 35 * glow))
    image = light.resize((WIDTH, HEIGHT), Image.Resampling.BICUBIC)
    draw = ImageDraw.Draw(image)
    draw.line((118, 107, 1802, 107), fill="#445377", width=2)
    draw.line((118, 962, 1802, 962), fill="#445377", width=2)
    draw.rounded_rectangle(
        (884, 196, 1036, 315), radius=25, fill="#222f54", outline=ACCENT, width=2
    )
    draw.text((960, 251), ">_", fill=ACCENT, font=font(51, mono=True), anchor="mm")
    draw.text((960, 414), "openui-textual", fill=FOREGROUND, font=font(122, bold=True), anchor="mm")
    draw.text(
        (960, 523), "Generative UI for Python agents. No JavaScript.",
        fill=LABEL_COLOR, font=font(43), anchor="mm",
    )
    draw.rounded_rectangle(
        (550, 630, 1370, 738), radius=18, fill="#11192b", outline="#445377", width=2
    )
    draw.text(
        (960, 681), "pip install openui-textual", fill=ACCENT,
        font=font(36, mono=True), anchor="mm",
    )
    draw.text(
        (960, 859), "Built for @openuidev · Burn The Chat", fill=FOREGROUND,
        font=font(31), anchor="mm",
    )
    image.save(output)


def timestamp(frame: int) -> str:
    millis = round(frame * 1000 / FPS)
    seconds, millis = divmod(millis, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def captions(directory: Path) -> None:
    offset = 0
    entries = []
    timeline = []
    layers = ["ffconcat version 1.0"]
    clips = ["ffconcat version 1.0"]
    minimum_seconds = {
        "hook": 4, "stream": 13, "state": 7, "tools": 11,
        "code": 6, "inspect": 1.5, "proof": 3, "end": 4,
    }
    for line in (directory / "scenes.tsv").read_text(encoding="utf-8").splitlines():
        name, label, caption, detail = line.split("\t")
        result = subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=nb_frames",
            "-of", "json", str(directory / f"{name}.mp4"),
        ])
        count = int(json.loads(result)["streams"][0]["nb_frames"])
        if count < minimum_seconds[name] * FPS:
            raise RuntimeError(f"The {name} clip is too short ({count / FPS:.2f}s).")
        start, end = timestamp(offset), timestamp(offset + count)
        if name == "stream":
            (directory / "stream-span.txt").write_text(f"{offset} {count}\n", encoding="utf-8")
        if caption:
            entries.append(f"{len(entries) + 1}\n{start} --> {end}\n{caption}\n")
        layer = f"caption-{name}.png"
        overlay(label, caption, detail, directory / layer)
        layers.extend((f"file '{layer}'", "option framerate 30", f"duration {count / FPS:.9f}"))
        clips.extend((f"file '{name}.mp4'", f"duration {count / FPS:.9f}"))
        timeline.append(f"{start}\t{end}\t{name}")
        offset += count
    layers.extend((f"file '{layer}'", "option framerate 30"))
    if not 55 * FPS <= offset <= 75 * FPS:
        raise RuntimeError(f"The assembled cut runs {offset / FPS:.2f}s.")
    (directory / "captions.srt").write_text("\n".join(entries), encoding="utf-8")
    (directory / "timeline.tsv").write_text("\n".join(timeline) + "\n", encoding="utf-8")
    (directory / "overlays.ffconcat").write_text("\n".join(layers) + "\n", encoding="utf-8")
    (directory / "clips.ffconcat").write_text("\n".join(clips) + "\n", encoding="utf-8")
    (directory / "duration.txt").write_text(f"{offset / FPS:.9f}\n", encoding="utf-8")


if __name__ == "__main__":
    action, *args = sys.argv[1:]
    if action == "end":
        end_card(Path(args[0]))
    elif action == "captions":
        captions(Path(args[0]))
    elif action == "gif-offset":
        span = Path(args[0]) / "stream-span.txt"
        start, count = map(int, span.read_text(encoding="utf-8").split())
        offset = float(args[1])
        if offset < 0 or (offset + 7) * FPS > count:
            raise SystemExit("The seven-second GIF must fit inside the streaming scene.")
        print(f"{start / FPS + offset:.9f}")
    else:
        raise SystemExit(f"Unknown frame command: {action}")
