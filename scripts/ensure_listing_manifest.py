"""Supply the manifest requested by Quarto category links when no listings exist."""
import os
from pathlib import Path

output = Path(os.environ["QUARTO_PROJECT_OUTPUT_DIR"])
manifest = output / "listings.json"
# Never replace a manifest that Quarto generated from real listings.
if not manifest.exists():
    manifest.write_text("[]\n", encoding="utf-8")
