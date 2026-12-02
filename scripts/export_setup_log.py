"""Export the merged setup log as a labelled, read-only-in-workflow snapshot."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
LOG = "docs/coursework-setup-log.md"
MARKER = re.compile(
    r"\A<!-- CO3219 setup-log snapshot; commit=([0-9a-f]{40}); exported=[^\n]+ -->\n\n"
)


def git(*args):
    return subprocess.check_output(
        ["git", "-C", str(ROOT), *args], text=True, stderr=subprocess.PIPE
    )


def export(destination, replace_existing=False):
    destination = destination.expanduser().resolve()
    if destination.is_relative_to(ROOT):
        raise ValueError("Export outside the repository; its setup log is authoritative.")
    commit = git("rev-parse", "--verify", "origin/main^{commit}").strip()
    body = git("show", f"{commit}:{LOG}")
    if destination.exists() and not replace_existing:
        previous = destination.read_text()
        match = MARKER.match(previous)
        if match is None:
            raise ValueError(
                "Existing file is not a recognised snapshot. Reconcile its entries "
                "into the Git log, then use --replace-existing."
            )
        original = git("show", f"{match.group(1)}:{LOG}")
        if previous[match.end():] != original:
            raise ValueError(
                "Snapshot has local edits. Preserve them in the Git log before "
                "using --replace-existing."
            )
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    header = (
        f"<!-- CO3219 setup-log snapshot; commit={commit}; exported={timestamp} -->\n\n"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(header + body)
    print(f"Exported origin/main at {commit[:12]} to {destination}")
    print("Snapshot only. Upload manually; copy evidence assets separately if needed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--replace-existing", action="store_true",
                        help="Replace an existing copy after reconciling its entries into Git.")
    args = parser.parse_args()
    try:
        export(args.destination, args.replace_existing)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Export stopped: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
