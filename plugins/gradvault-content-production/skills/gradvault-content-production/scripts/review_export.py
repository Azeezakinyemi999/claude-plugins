"""Export registered text with the original heading hierarchy to a new review folder."""
import argparse
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # no __pycache__ in the skill folder

from gvlib import curriculum, registry  # noqa: E402
from gvlib.manifest import Workspace  # noqa: E402


def export(root, source_id, folder):
    ws = Workspace(root.resolve())
    record = ws.load()["sources"][source_id]
    if record["status"] != "active":
        raise ValueError("Select an active source")
    lines = registry.text_of(ws, record).splitlines()
    if record["kind"] == "docx":
        for heading in curriculum.outline(ws, source_id):
            if not heading["ref"]:
                raise ValueError("A heading has no source line. Check the original outline.")
            index = int(heading["ref"].rsplit(":L", 1)[1]) - 1
            if lines[index] != "## " + heading["title"]:
                raise ValueError("Heading differs from the extraction. Check the source before review.")
            lines[index] = "#" * max(1, heading["level"]) + " " + heading["title"]
    folder.mkdir(mode=0o700, exist_ok=False)
    path = folder / "course.md"
    with path.open("x", encoding="utf-8") as output:
        output.write("\n".join(lines) + "\n")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("source_id")
    parser.add_argument("new_folder", type=Path)
    options = parser.parse_args()
    print(export(options.workspace, options.source_id, options.new_folder))
