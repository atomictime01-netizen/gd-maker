r"""Copy a song into Geometry Dash's song folder so a generated level plays it (decision D-008, option A).

The level's .gdlvl sets custom song ID ``--id`` (k45). The game looks for that song as
``%LOCALAPPDATA%\GeometryDash\<id>.mp3`` [REPORTED GDDocs; gdforge does this]. This script puts your audio there,
converted to real MP3 (FFmpeg), with safety rails:

- refuses while Geometry Dash is running;
- never overwrites a file it did not create itself (it keeps a list in %LOCALAPPDATA%\gdmaker\installed_songs.json);
  if a file with that ID already exists and isn't ours, it stops and tells you;
- does nothing unless you pass --yes (without it, it only says what it would do).

In the game, turn on "No Song Limit" (options) so the game doesn't delete the file when its song cache is full,
and don't press "Download" for this song in the level page (that would fetch whatever Newgrounds has for the ID).

Usage:  .venv\Scripts\python.exe scripts\install_song.py "<audio file>" --id 1600001 [--yes]
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def gd_running() -> bool:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq GeometryDash.exe"], capture_output=True, text=True)
    return "GeometryDash.exe" in out.stdout


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("audio", type=Path)
    ap.add_argument("--id", type=int, required=True)
    ap.add_argument("--yes", action="store_true", help="actually write the file")
    args = ap.parse_args()
    local = Path(os.environ["LOCALAPPDATA"])
    dest = local / "GeometryDash" / f"{args.id}.mp3"
    owned_file = local / "gdmaker" / "installed_songs.json"
    owned = json.loads(owned_file.read_text(encoding="utf-8")) if owned_file.exists() else {}

    print(f"song:        {args.audio}")
    print(f"destination: {dest}")
    if not dest.parent.is_dir():
        print("Geometry Dash's data folder was not found. Is the game installed on this PC?")
        return 1
    if dest.exists() and str(args.id) not in owned:
        print(f"STOP: {dest.name} already exists and was not created by gd-maker. Pick another --id "
              "(and the same ID in configs\\generate_easy.json), or move that file yourself.")
        return 1
    if gd_running():
        print("STOP: close Geometry Dash first.")
        return 1
    if not args.yes:
        print("Dry run: nothing written. Add --yes to install.")
        return 0
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print("ffmpeg is not on PATH")
        return 1
    tmp = dest.with_suffix(".gdmaker.tmp.mp3")
    proc = subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(args.audio), "-vn", "-codec:a", "libmp3lame",
                           "-q:a", "2", str(tmp)], capture_output=True, text=True)
    if proc.returncode != 0:
        print("ffmpeg failed:", proc.stderr[-500:])
        return 1
    os.replace(tmp, dest)
    owned[str(args.id)] = {"source": str(args.audio)}
    owned_file.parent.mkdir(parents=True, exist_ok=True)
    owned_file.write_text(json.dumps(owned, indent=1), encoding="utf-8")
    print(f"installed {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
