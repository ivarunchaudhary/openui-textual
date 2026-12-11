#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
export DEMO_ROOT="$PWD"
export PATH="${DEMO_VENV:-$PWD/.venv}/bin:$PATH"
export LC_ALL=en_US.UTF-8
unset OPENAI_API_KEY THESYS_API_KEY

mode=${DEMO_MODE:-replay}
work=${DEMO_WORKDIR:-$(mktemp -d "${TMPDIR:-/tmp}/burnthechat.XXXXXX")}
mkdir -p "$work"
work=$(cd "$work" && pwd)
stream_seconds=${DEMO_STREAM_SECONDS:-16}

case "$mode" in
    live)
        export DEMO_BASE_URL=${DEMO_BASE_URL:-http://127.0.0.1:8765/v1}
        export DEMO_MODEL=${DEMO_MODEL:-qwen2.5-0.5b-instruct}
        stream_start=${DEMO_STREAM_START:-0}
        gif_start=${DEMO_GIF_START:-2}
        stream_detail="LIVE MODEL STREAM"
        ;;
    replay)
        stream_start=${DEMO_STREAM_START:-2}
        gif_start=${DEMO_GIF_START:-8}
        stream_detail="Replayed from real model output."
        ;;
    *) echo "Set DEMO_MODE to live or replay." >&2; exit 2 ;;
esac

for command in vhs ffmpeg ffprobe python openui-textual; do
    command -v "$command" >/dev/null || { echo "Missing $command" >&2; exit 1; }
done
python -c 'import PIL, pytest'
openui-textual check demo/dashboard.oui
python demo/conformance.py > "$work/conformance.log"

capture() {
    if [[ ${DEMO_REUSE_TAPES:-0} != 1 ]] ||
        ! ffprobe -v error "$work/raw-$1.mp4" >/dev/null 2>&1; then
        vhs "demo/$1.tape" -o "$work/raw-$1.mp4"
    fi
}

for tape in hook "stream-$mode" state tools code inspect proof; do
    capture "$tape"
done

# The terminal keeps its proportions, with room for the header and bottom caption.
picture='fps=30,scale=1664:936:flags=lanczos,pad=1920:1080:128:66:color=0x131624,setsar=1'
normalize() {
    local name=$1 tape=$2 start=$3 stop=$4
    ffmpeg -hide_banner -loglevel error -y -ss "$start" -i "$work/raw-$tape.mp4" \
        -f lavfi -i anullsrc=r=48000:cl=stereo -t "$stop" -shortest \
        -map 0:v:0 -map 1:a:0 -vf "$picture" \
        -c:v libx264 -preset fast -crf 16 -pix_fmt yuv420p -c:a aac "$work/$name.mp4"
}

normalize hook hook 0 5
normalize stream "stream-$mode" "$stream_start" "$stream_seconds"
normalize state state 0 8
normalize tools tools 0 14
normalize code code 0 8
normalize inspect inspect 0 2
normalize proof proof 0 4.2

python demo/frames.py end "$work/end.png"
ffmpeg -hide_banner -loglevel error -y -loop 1 -framerate 30 -i "$work/end.png" \
    -f lavfi -i anullsrc=r=48000:cl=stereo -t 4 -c:v libx264 -preset fast -crf 16 \
    -pix_fmt yuv420p -c:a aac "$work/end.mp4"

{
    printf '%s\t%s\t%s\t%s\n' hook 'Production health' \
        'AI agents still answer like this.' 'TEXT ANSWER'
    printf '%s\t%s\t%s\t%s\n' stream 'Streaming UI' \
        'Now they answer with real UI. Streaming. Pure Python.' "$stream_detail"
    printf '%s\t%s\t%s\t%s\n' state 'Traffic and services' \
        'Live state. No extra model call.' 'KEYBOARD NAVIGATION'
    printf '%s\t%s\t%s\t%s\n' tools 'Support desk' \
        'Queries and mutations call your own Python functions.' 'LOCAL PYTHON TOOLS'
    printf '%s\t%s\t%s\t%s\n' code 'AgentApp' \
        'Drop it into any Python agent.' 'PYTHON EMBEDDING'
    printf '%s\t%s\t%s\t%s\n' inspect 'Stream inspector' \
        'Inspect the program, component tree, and diagnostics.' 'OPENUI LANG'
    printf '%s\t%s\t%s\t%s\n' proof 'Conformance' \
        'Passes the pinned OpenUI conformance suite (59/59 + 12/12).' 'OPENUI LANG 1.0'
    printf '%s\t%s\t%s\t%s\n' end '' '' ''
} > "$work/scenes.tsv"

python demo/frames.py captions "$work"

voice=${DEMO_VOICE:-Samantha}
if [[ $voice == off ]]; then
    audio_input=(-f lavfi -i anullsrc=r=48000:cl=stereo)
    audio_filter=anull
else
    python demo/voiceover.py "$work" "$mode" "$voice"
    audio_input=(-i "$work/narration.wav")
    audio_filter='loudnorm=I=-16:TP=-1.5:LRA=7,apad'
fi

duration=$(cat "$work/duration.txt")
ffmpeg -hide_banner -loglevel error -y -f concat -safe 0 -i "$work/clips.ffconcat" \
    -f concat -safe 0 -i "$work/overlays.ffconcat" "${audio_input[@]}" \
    -filter_complex '[0:v][1:v]overlay=0:0[out]' -map '[out]' -map 2:a:0 \
    -t "$duration" -r 30 -c:v libx264 -preset fast -crf 18 -pix_fmt yuv420p \
    -af "$audio_filter" -ar 48000 -c:a aac -b:a 128k -movflags +faststart "$work/burnthechat-demo.mp4"

gif_at=$(python demo/frames.py gif-offset "$work" "$gif_start")
ffmpeg -hide_banner -loglevel error -y -ss "$gif_at" -i "$work/burnthechat-demo.mp4" -t 7 \
    -filter_complex 'fps=12,scale=1120:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse' \
    -loop 0 "$work/streaming.gif"

bytes=$(wc -c < "$work/streaming.gif")
if (( bytes >= 10000000 )); then
    echo "The streaming GIF exceeds 10 MB." >&2
    exit 1
fi
cp "$work/burnthechat-demo.mp4" "$work/streaming.gif" docs/media/
echo "Wrote docs/media/burnthechat-demo.mp4 and docs/media/streaming.gif"
echo "Caption timing and intermediate captures are in $work"
