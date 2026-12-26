"""Entry point for both desktop and private worker."""

import sys
from pathlib import Path

if __name__ == "__main__":
    if sys.flags.isolated:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    from voicecloner.config import setup

    setup()
    if sys.argv[1:] in (["--worker"], ["--voice"]):
        from voicecloner.worker import main

        sys.exit(main(persistent=sys.argv[1] == "--voice"))
    else:
        from voicecloner.ui import main
    sys.exit(main())
