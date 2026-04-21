#!/usr/bin/env python3
"""Stage analysis artifacts so the conversion engine can load them."""

from __future__ import annotations

import argparse
import shutil
import sys
import zipfile
from pathlib import Path


def _copy_directory(source: Path, destination: Path, replace: bool) -> Path:
    target = destination / source.name
    if target.exists():
        if replace:
            shutil.rmtree(target)
        else:
            raise FileExistsError(
                f"{target} already exists. Use --replace to overwrite."
            )

    shutil.copytree(source, target)
    return target


def _extract_zip(source: Path, destination: Path, replace: bool) -> Path:
    target = destination / source.stem
    if target.exists():
        if replace:
            shutil.rmtree(target)
        else:
            raise FileExistsError(
                f"{target} already exists. Use --replace to overwrite."
            )

    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(source, "r") as archive:
        archive.extractall(target)

    return target


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Stage analysis artifacts for the conversion engine."
    )
    parser.add_argument(
        "--source",
        "-s",
        required=True,
        help="Path to the uploaded folder or zip archive.",
    )
    parser.add_argument(
        "--destination",
        "-d",
        default="analysis_inputs",
        help="Directory (relative to the repo root) where artifacts are staged.",
    )
    parser.add_argument(
        "--replace",
        "-r",
        action="store_true",
        help="Overwrite any existing staged directory with the same name.",
    )
    args = parser.parse_args()

    source = Path(args.source).expanduser()
    if not source.exists():
        parser.error(f"Source path does not exist: {source}")

    destination = Path(args.destination).expanduser()
    destination.mkdir(parents=True, exist_ok=True)

    try:
        if source.is_dir():
            staged = _copy_directory(source, destination, replace=args.replace)
        elif zipfile.is_zipfile(source):
            staged = _extract_zip(source, destination, replace=args.replace)
        else:
            parser.error(
                f"Unsupported source type. Provide a directory or a zip archive."
            )
    except FileExistsError as exc:
        parser.error(str(exc))

    print(f"Staged artifacts: {staged}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
