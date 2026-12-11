#!/usr/bin/env bash
# Builds the demo catalog and loads it into the running stack, through the admin API.
#   scripts/demo-catalog.sh
# Needs: the stack running (docker compose up --wait) and the test accounts (python -m app.seed).
# Running it again adds nothing; it also removes the sample entries without files of earlier versions.
set -euo pipefail
cd "$(dirname "$0")/.."

FFMPEG="jrottenberg/ffmpeg:7.1-ubuntu2404@sha256:292a972c60356abd651d9a4f9c808c13e7473f65ad400b7eb99215f4e571931d"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
python_run=(docker compose run --rm --no-deps -T -u "$(id -u):$(id -g)"
  -v "$PWD/scripts/demo:/demo:ro" -v "$work:/out" api python /demo/build.py)

"${python_run[@]}" prepare /out

# 640x360 H.264 and AAC, moov first so that playback starts before the end of the download.
# The clock on screen makes seeking and resuming easy to check.
docker run --rm -u "$(id -u):$(id -g)" -v "$work:/out" --entrypoint bash "$FFMPEG" -c '
  set -euo pipefail
  font=/usr/share/fonts/truetype/dejavu/DejaVuSans
  while IFS=$'"'"'\t'"'"' read -r name seconds hue tone size; do
    ffmpeg -nostdin -hide_banner -loglevel error -y \
      -f lavfi -i "color=c=0x14242b:s=640x360:r=24:d=$seconds" \
      -f lavfi -i "sine=frequency=$tone:sample_rate=44100:duration=$seconds" \
      -f lavfi -i "color=c=0x7cc7e6:s=640x8:r=24:d=$seconds" \
      -filter_complex "[0]hue=h=$hue[bg];[bg][2]overlay=x=-W+W*t/$seconds:y=0,
        drawtext=fontfile=$font-Bold.ttf:textfile=/out/$name.title.txt:fontcolor=white:fontsize=$size:x=(w-tw)/2:y=h/2-50,
        drawtext=fontfile=$font.ttf:textfile=/out/$name.sub.txt:fontcolor=0xa3b5bd:fontsize=18:x=(w-tw)/2:y=h/2,
        drawtext=fontfile=$font.ttf:textfile=/out/clock.txt:fontcolor=white:fontsize=22:x=(w-tw)/2:y=h-60[v];
        [1]volume=0.05[a]" \
      -map "[v]" -map "[a]" -c:v libx264 -preset veryfast -crf 30 -pix_fmt yuv420p \
      -c:a aac -b:a 64k -movflags +faststart "/out/$name.mp4"
  done < /out/videos.tsv
'
echo "$(find "$work" -name "*.mp4" | wc -l) videos rendered"

"${python_run[@]}" load /out
