"""Собрать Worker с интерфейсом семейного кабинета и миграциями D1."""
import argparse
import json
import shutil
import tempfile
from pathlib import Path

from scripts.export_prototype import export

SOURCE = Path(__file__).resolve().parents[1] / "hosting/sites"


def build(target: Path) -> None:
    server = target / "server"
    server.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        planner = Path(tmp) / "planner.html"
        export(planner, offline=False)
        html = json.dumps(planner.read_text(), ensure_ascii=False)
    worker = (SOURCE / "worker.mjs").read_text()
    (server / "index.js").write_text(worker + "\nconst FAMILY_HTML = " + html + ";\n")
    shutil.copytree(SOURCE / "drizzle", target / "drizzle", dirs_exist_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    build(parser.parse_args().target)
