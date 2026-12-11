"""Render local narration at the scene timings measured by the demo build."""

import subprocess
import sys
import wave
from pathlib import Path

SAMPLE_RATE = 48_000
SAMPLE_WIDTH = 2
STREAM = {
    "replay": "Here's the same task as a dashboard. We're replaying Open U I Lang from Codex.",
    "live": "Here's the same task as a dashboard. The model is streaming Open U I Lang live.",
}
CUES: dict[str, tuple[tuple[float, str], ...]] = {
    "hook": ((0.35, "A service health report shouldn't take this much reading."),),
    "stream": (
        (8.70, "Watch the metric cards and the traffic chart take shape as the response arrives."),
    ),
    "state": (
        (0.60, "Switch from Traffic to Services. The table opens without another model call."),
    ),
    "tools": (
        (0.75, "Changing queues runs a Python query. The priority chart uses the same data."),
        (8.65, "Create Fix login timeout, and the new ticket appears in the refreshed table."),
    ),
    "code": (
        (0.35, "With Agent App, your agent yields text. Open U I Textual renders each chunk."),
    ),
    "inspect": ((0.10, "Inspect the tree."),),
    "proof": ((0.10, "All seventy-one pinned fixture cases passed."),),
    "end": ((0.20, "Try Open U I Textual. Install it with pip."),),
}


def sample_at(timestamp: str) -> int:
    clock, millis = timestamp.split(",")
    hours, minutes, seconds = map(int, clock.split(":"))
    whole_seconds = hours * 3600 + minutes * 60 + seconds
    return (whole_seconds * 1000 + int(millis)) * SAMPLE_RATE // 1000


def render(work: Path, mode: str, voice: str) -> None:
    timeline = [line.split("\t") for line in (work / "timeline.tsv").read_text().splitlines()]
    total = sample_at(timeline[-1][1])
    narration = bytearray(total * SAMPLE_WIDTH)
    for starts_at, ends_at, scene in timeline:
        cues = CUES[scene]
        if scene == "stream":
            cues = ((0.45, STREAM[mode]), *cues)

        scene_start = sample_at(starts_at)
        scene_end = sample_at(ends_at)
        for index, (offset, line) in enumerate(cues):
            start = scene_start + round(offset * SAMPLE_RATE)
            end = scene_end
            if index + 1 < len(cues):
                end = scene_start + round(cues[index + 1][0] * SAMPLE_RATE)
            clip = work / f"voice-{scene}-{index}.wav"
            rate = "185" if scene in {"inspect", "proof"} else "174"
            subprocess.run([
                "say", "-v", voice, "-r", rate, "--file-format=WAVE",
                "--data-format=LEI16@48000", "-o", str(clip), line,
            ], check=True)
            with wave.open(str(clip), "rb") as spoken:
                frames = spoken.getnframes()
                if not frames:
                    raise RuntimeError(f"The speech engine returned no audio for {scene}.")
                if start + frames > end:
                    raise RuntimeError(f"Narration for {scene} runs past its edit point.")
                clip_start = start * SAMPLE_WIDTH
                clip_end = (start + frames) * SAMPLE_WIDTH
                narration[clip_start:clip_end] = spoken.readframes(frames)
            print(f"{scene:8} {start / SAMPLE_RATE:6.2f}s – {(start + frames) / SAMPLE_RATE:6.2f}s")

    with wave.open(str(work / "narration.wav"), "wb") as output:
        output.setparams((1, SAMPLE_WIDTH, SAMPLE_RATE, 0, "NONE", "not compressed"))
        output.writeframes(narration)


if __name__ == "__main__":
    directory, demo_mode, voice_name = sys.argv[1:]
    render(Path(directory), demo_mode, voice_name)
