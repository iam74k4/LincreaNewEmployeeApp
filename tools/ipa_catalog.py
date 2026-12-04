"""互換用: 回を探す処理は src/examapp/contentimport/catalog.py に移した。

    python3 tools/ipa_catalog.py --sources src/examapp/data/ipa_sources.json --imported imported.json
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from examapp.contentimport.catalog import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
