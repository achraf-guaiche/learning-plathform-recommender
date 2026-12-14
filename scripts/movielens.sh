#!/usr/bin/env bash
# Measures every algorithm on MovieLens, ratings of movies by real people, and writes reports/movielens.md.
#   scripts/movielens.sh
# The dataset (1 MB) is downloaded from GroupLens the first time, into data/, which git ignores. It never enters the
# database. Its terms: research only, no commercial use without permission, and its authors must be cited.
set -euo pipefail
cd "$(dirname "$0")/.."

url=https://files.grouplens.org/datasets/movielens/ml-latest-small.zip
folder=data/movielens
file=$folder/ml-latest-small.zip
run() { docker compose run --rm --no-deps -T "$@"; }

mkdir -p "$folder" reports
trap 'rm -f "$file.part" reports/movielens.md.part' EXIT
if [[ ! -f $file ]]; then
  echo "Downloading $url" >&2
  # In the container: its list of certificate authorities is the same on every computer.
  run api python -c 'import shutil, sys, urllib.request as u
with u.urlopen(sys.argv[1], timeout=60) as answer:
    shutil.copyfileobj(answer, sys.stdout.buffer)' "$url" > "$file.part"
  mv "$file.part" "$file"
fi
# The text model is kept there. Downloaded the first time (about 130 MB).
docker compose up -d --wait storage >&2
run -v "$PWD/$folder:/data:ro" api python -m app.movielens /data/ml-latest-small.zip > reports/movielens.md.part
mv reports/movielens.md.part reports/movielens.md
echo "Written: reports/movielens.md" >&2
