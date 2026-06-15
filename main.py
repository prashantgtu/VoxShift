"""
VoxShift Video - entry point.

Run with:
    python main.py
"""

import sys
import traceback
from pathlib import Path

LOG_PATH = Path.home() / ".voxshift_video" / "error.log"


def main():
    from voxshift_video.app import VoxShiftVideoApp

    app = VoxShiftVideoApp()
    app.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        tb = traceback.format_exc()
        LOG_PATH.write_text(tb, encoding="utf-8")
        print(tb, file=sys.stderr)
        print(f"\nAn error occurred. Details saved to: {LOG_PATH}")
        try:
            input("\nPress Enter to exit...")
        except Exception:
            pass
