"""Print what Home Assistant's ai_task needs to be imported, for the tests.

Home Assistant installs an integration's requirements when it loads it, which
tests do not. Read from the installed Home Assistant, so the versions always
are the ones it pins:

    pip install $(python scripts/ai_task_requirements.py)
"""

import json
from importlib.util import find_spec
from pathlib import Path

components = Path(find_spec("homeassistant").origin).parent / "components"
manifest = json.loads((components / "conversation" / "manifest.json").read_text(encoding="utf-8"))
print(*manifest["requirements"])
