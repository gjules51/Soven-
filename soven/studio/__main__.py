"""python -m soven.studio <channel> [options]  (see soven/studio/__init__.py)"""

import argparse
import sys

CHANNELS = ("averageklips", "lost-sheep")


def list_agents() -> int:
    from soven.agent_registry import AgentRegistry
    from soven.studio import averageklips, lost_sheep

    registry = AgentRegistry()
    averageklips.build(connect=False, router=object()).register(registry)
    lost_sheep.build(connect=False, router=object()).register(registry)
    for agent_id, info in registry.get_agent_information().items():
        print(f"{agent_id:28} {info['description']}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m soven.studio",
                                     description="Run one channel's agents")
    parser.add_argument("channel", choices=CHANNELS + ("agents",))
    parser.add_argument("--list", action="store_true", help="only show what would be made")
    parser.add_argument("--build", action="store_true", help="make videos, don't post")
    parser.add_argument("--now", action="store_true", help="post right away (test)")
    parser.add_argument("--count", type=int, help="make this many instead of the plan")
    parser.add_argument("--date", help="YYYY-MM-DD, default today (UTC)")
    parser.add_argument("--long", action="store_true", help="lost-sheep: also the long video")
    parser.add_argument("--privacy", default="public",
                        choices=["public", "unlisted", "private"], help="YouTube privacy")
    args = parser.parse_args(argv)

    if args.channel == "agents":
        return list_agents()
    if args.channel == "averageklips":
        from soven.studio import averageklips
        return averageklips.main(args)
    from soven.studio import lost_sheep
    return lost_sheep.main(args)


if __name__ == "__main__":
    sys.exit(main())
