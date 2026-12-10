"""Encode real Drawing Review capture frames as the README screenshot and 20-second GIF."""

import argparse
import shutil
from pathlib import Path

from PIL import Image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", required=True, type=Path)
    parser.add_argument("--output", default=Path("docs/media"), type=Path)
    args = parser.parse_args()
    frames = []
    for stage in range(5):
        with Image.open(args.frames / f"stage-{stage}.png") as source:
            frames.append(source.convert("RGB").quantize(colors=128))
    if len({frame.size for frame in frames}) != 1:
        raise SystemExit("Capture dimensions differ")
    args.output.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(args.frames / "stage-4.png", args.output / "application-screenshot.png")
    target = args.output / "pipeline.gif"
    frames[0].save(
        target,
        save_all=True,
        append_images=frames[1:],
        duration=[2000, 4000, 4000, 5000, 5000],
        loop=0,
        optimize=True,
        disposal=2,
    )
    with Image.open(target) as result:
        durations = []
        for index in range(result.n_frames):
            result.seek(index)
            durations.append(result.info["duration"])
        if len(durations) != 5 or sum(durations) != 20000:
            raise SystemExit("GIF timing verification failed")
        print({"frames": result.n_frames, "duration_ms": sum(durations), "size": result.size})


if __name__ == "__main__":
    main()
