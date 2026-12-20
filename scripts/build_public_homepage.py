"""Build the static GH Pages landing page from the local Morrow homepage."""

from base64 import b64encode
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "src" / "ui"
DOCS = ROOT / "docs"

logo = b64encode((UI / "morrow-logo.png").read_bytes()).decode("ascii")
logo_url = f"data:image/png;base64,{logo}"
css = (UI / "editorial.css").read_text(encoding="utf-8")
home = (UI / "home.html").read_text(encoding="utf-8")

DOCS.mkdir(exist_ok=True)
(DOCS / ".nojekyll").write_text("", encoding="utf-8")
(DOCS / "index.html").write_text(
    f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="Morrow is an open-source, local-first document search tool for Windows.">
  <title>Morrow — Local document search</title>
  <link rel="icon" href="{logo_url}" type="image/png">
  <style>
{css}
:root {{ --morrow-logo: url("{logo_url}"); }}
body {{ margin: 0; background: var(--morrow-paper); }}
  </style>
</head>
<body>
{home}
</body>
</html>
""",
    encoding="utf-8",
)
