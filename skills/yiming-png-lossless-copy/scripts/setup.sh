#!/bin/bash
# Install isolated runtime. Use only when the user wants the dependencies installed.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="${PNG_COPY_RUNTIME:-$HOME/.local/share/png-lossless-copy/2.0.0}"
mkdir -p "$root"
if [[ ! -x "$root/env/bin/python" ]]; then
  uv --no-config venv --python 3.11 "$root/env"
fi
uv --no-config pip install --only-binary :all: --python "$root/env/bin/python" -r "$here/requirements.txt"
if [[ ! -f "$root/package/bin/exiftool" ]] && ! command -v exiftool >/dev/null; then
  npm pack exiftool-vendored.pl@13.69.0 --pack-destination "$root" --ignore-scripts --silent
  tar -xzf "$root/exiftool-vendored.pl-13.69.0.tgz" -C "$root" package/bin
fi
"$root/env/bin/python" -B -c 'import c2pa, PIL, pillow_heif'
ffmpeg -version | head -1
