"""Собрать переносимую версию прототипа в один HTML-файл."""
import argparse
import base64
from pathlib import Path

PROTOTYPE = Path(__file__).resolve().parents[1] / "app/static/prototype"


def embedded(name: str, mime: str) -> str:
    data = base64.b64encode((PROTOTYPE / name).read_bytes()).decode("ascii")
    return f"data:{mime};base64,{data}"


def export(target: Path, *, offline: bool = True) -> None:
    html = (PROTOTYPE / "index.html").read_text()
    if offline:
        html = html.replace("<head>", '<head><meta name="local-copy" content="offline">')
    css = (PROTOTYPE / "guide.css").read_text().replace("./nunito.ttf", embedded("nunito.ttf", "font/ttf"))
    html = html.replace('<link rel="stylesheet" href="./guide.css">', f"<style>{css}</style>")
    scripts = []
    for name in ("catalog.js", "journey.js"):
        html = html.replace(f'<script src="./{name}" defer></script>', "")
        script = (PROTOTYPE / name).read_text().replace("./family.webp", embedded("family.webp", "image/webp"))
        scripts.append("<script>" + script.replace("</script", r"<\/script") + "</script>")
    license_text = (PROTOTYPE / "Nunito-OFL.txt").read_text()
    target.write_text(html.replace("</body>", "\n".join(scripts) + "</body>").replace("</html>", f"<!--\n{license_text}\n-->\n</html>"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    export(parser.parse_args().path)
