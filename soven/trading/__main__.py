"""
python -m soven.trading night    research, tests, paper orders, desk/brief.md
python -m soven.trading check    fills, stops and limits (every 4 hours)
python -m soven.trading brief    print the latest brief
python -m soven.trading kill "why"   stop every order (delete desk/KILL to resume)
"""

import argparse
import sys

from . import chief
from .desk import Desk, LimitsError


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m soven.trading", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("night", "check", "brief", "kill"))
    parser.add_argument("reason", nargs="?", default="stopped by hand")
    args = parser.parse_args(argv)
    desk = Desk()
    try:
        if args.command == "night":
            print(chief.night(desk))
        elif args.command == "check":
            print(chief.check(desk))
        elif args.command == "kill":
            desk.kill(args.reason)
            print(f"Stopped. Delete {desk.kill_file} to resume.")
        else:
            path = desk.folder / "brief.md"
            print(path.read_text(encoding="utf-8") if path.exists() else "No brief yet.")
    except LimitsError as error:
        desk.kill(str(error))
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
