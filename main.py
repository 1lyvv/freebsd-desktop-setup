"""Bootstrap entry point so the tool runs straight from a checkout:

    python3 main.py [detect|plan|apply|doctor|status] [options]

Builds ``sys.path`` to include the bundled ``src/`` layout, then hands off
to the real CLI. Installed via pip (``freebsd-setup``) this module is not
used; ``freebsd_setup.cli:main`` is the entry point.
"""

import os
import sys

sys.path.insert(
    0,
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"),
)

from freebsd_setup.cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
