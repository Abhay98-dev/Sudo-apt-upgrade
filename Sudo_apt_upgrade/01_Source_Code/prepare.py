"""Verify the submitted source snapshot and reconstruct CivicAI's standard paths."""

import argparse
import hashlib
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent


def runtime_path(path):
    folder, *parts = path.parts
    if folder == "Database":
        return Path("backend" if parts[0] == "migrations" else "infrastructure", *parts)
    if folder == "Other_Files":
        return Path(*parts)
    if folder in ("Frontend", "Backend"):
        return Path(folder.lower(), *parts)
    raise ValueError(f"Unexpected folder {folder}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New destination or existing tree for --check")
    parser.add_argument("--check", action="store_true", help="Compare to an existing checkout")
    args = parser.parse_args()
    target = args.directory.resolve()
    files = {}
    for row in (HERE / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        digest, name = row.split("  ", 1)
        path = Path(name)
        source = HERE / path
        if ".." in path.parts or not source.resolve().is_relative_to(HERE):
            parser.error(f"Invalid path {name}")
        dest = target / runtime_path(path)
        if dest in files or hashlib.sha256(source.read_bytes()).hexdigest() != digest:
            parser.error(f"Duplicate or modified submission file {name}")
        files[dest] = source
    if not files:
        parser.error("Empty submission")
    if not args.check:
        if target.exists() or target.is_relative_to(HERE):
            parser.error("Choose a new directory outside 01_Source_Code")
        target.mkdir(parents=True)
        for dest, source in files.items():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
            if dest.suffix == ".sh":
                dest.chmod(0o755)
    for dest, source in files.items():
        if not dest.is_file() or dest.read_bytes() != source.read_bytes():
            parser.error(f"Runtime file differs or is missing: {dest}")
    print(f"Verified {len(files)} source files in {target}")


if __name__ == "__main__":
    main()
