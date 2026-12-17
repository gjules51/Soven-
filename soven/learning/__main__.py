"""
    python -m soven.learning run [channel ...]           the daily learning review
    python -m soven.learning status                      mode, last runs, open proposals
    python -m soven.learning approve <channel> <id>      put a proposed decision in force
    python -m soven.learning rollback <channel> <id>     undo an applied decision
"""

import sys

from soven import learning
from soven.learning import decisions, store


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    command = argv[0] if argv else "run"
    now = store.now_utc()
    if command == "run":
        from soven.learning import daily
        return daily.main(argv[1:])
    if command == "status":
        from soven.learning import runs
        print(f"Mode: {learning.mode()}")
        for run in runs.recent(5):
            print(f"  run {run.get('started', '?')}: {run.get('status', 'started, never finished')}")
        for channel in store.CHANNELS:
            for decision in decisions.all_decisions(channel).values():
                if decision["status"] == "proposed":
                    print(f"  {channel} {decision['id']}: {decision['why']}")
        return 0
    if command in ("approve", "rollback") and len(argv) == 3:
        channel, decision_id = argv[1], argv[2]
        try:
            if command == "approve":
                done = decisions.apply(channel, decision_id, now, by="user")
                print(f"Applied {decision_id}: {done['key']} = {done['after']}")
            else:
                done = decisions.rollback(channel, decision_id, now)
                print(f"Rolled back {decision_id}: {done['key']} is back to {done['before']}")
        except (KeyError, ValueError) as error:
            print(f"Not done: {error}")
            return 1
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
