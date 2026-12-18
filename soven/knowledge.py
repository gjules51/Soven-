"""
SOVEN knowledge: what each channel's agents have learned, kept for good.

GitHub wipes its machines after every job, so the agents' memory lives in
the repository: stats/knowledge/<channel>.jsonl, saved by the workflow at
the end of each run (like the stats). Nothing here needs a server.

Three kinds of entries:
    lesson      what the results taught: why the best posts beat the worst
                (written by Claude from the channel's own numbers, never
                guessed without numbers)
    finding     something research found on the web worth reusing
    workaround  a problem a run hit and how it got around it, so the next
                run tries the working route first

Every agent prompt can include note(): the strongest recent lessons and
findings. Old, weak entries beyond MAX_ENTRIES leave the working file but
are never lost: they move to stats/knowledge/<channel>-archive.jsonl. A new
lesson that says the same as an old one strengthens it instead of being
added twice, so the working file stays small and sharp.

    python -m soven.knowledge averageklips      # print what a channel knows
"""

import json
import re
import sys
from datetime import date as date_type, datetime, timezone
from pathlib import Path

from soven.web import is_real

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FOLDER = PROJECT_ROOT / "stats" / "knowledge"

KINDS = ("lesson", "finding", "workaround")
MAX_ENTRIES = 150
SAME = 0.6             # word overlap that counts as the same point
MIN_SCORED_FOR_LESSONS = 6
LESSON_EVERY_DAYS = 2  # distil lessons again after this many days


def _words(text: str) -> set[str]:
    stop = {"the", "a", "an", "of", "and", "to", "in", "is", "it", "that", "for", "with",
            "on", "are", "be", "this", "than", "more", "posts", "videos", "video"}
    return {w for w in re.findall(r"[a-z']+", (text or "").lower()) if w not in stop}


def _same(a: str, b: str) -> bool:
    wa, wb = _words(a), _words(b)
    return bool(wa and wb) and len(wa & wb) / len(wa | wb) >= SAME


class Knowledge:

    def __init__(self, channel: str, folder=None, today=None):
        self.channel = channel
        self.path = Path(folder or FOLDER) / f"{channel}.jsonl"
        self.today = today

    def _today(self) -> str:
        return (self.today or datetime.now(timezone.utc).date()).isoformat()

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        rows = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
        return rows

    @property
    def archive_path(self) -> Path:
        return self.path.with_name(f"{self.channel}-archive.jsonl")

    def _save(self, rows: list[dict]) -> None:
        # Keep the strongest, then the newest; the rest go to the archive.
        ranked = sorted(rows, key=lambda r: (r.get("strength", 1), r.get("date", "")),
                        reverse=True)
        rows, retired = ranked[:MAX_ENTRIES], ranked[MAX_ENTRIES:]
        if retired:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.archive_path, "a", encoding="utf-8") as handle:
                for row in retired:
                    handle.write(json.dumps({**row, "archived": self._today()},
                                            ensure_ascii=False) + "\n")
        rows.sort(key=lambda r: r.get("date", ""))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                             encoding="utf-8")

    def add(self, kind: str, text: str, evidence: str = "", source: str = "") -> bool:
        """Add a point; if the same point is already known, strengthen it.
        Returns True when it was new."""

        text = " ".join(str(text or "").split())
        if kind not in KINDS or not is_real(text) or len(text) < 12:
            return False
        rows = self.entries()
        for row in rows:
            if row.get("kind") == kind and _same(row.get("text", ""), text):
                row["strength"] = row.get("strength", 1) + 1
                row["date"] = self._today()
                if evidence:
                    row["evidence"] = evidence[:300]
                self._save(rows)
                return False
        rows.append({"date": self._today(), "kind": kind, "text": text[:400],
                     "evidence": evidence[:300], "source": source[:200], "strength": 1})
        self._save(rows)
        return True

    def top(self, kind: str, limit: int = 6) -> list[dict]:
        rows = [r for r in self.entries() if r.get("kind") == kind]
        return sorted(rows, key=lambda r: (r.get("strength", 1), r.get("date", "")),
                      reverse=True)[:limit]

    def note(self, lessons=6, findings=4, workarounds=3) -> str:
        """What this channel knows, for an agent's prompt."""

        parts = []
        if self.top("lesson", lessons):
            parts.append("LESSONS FROM THIS CHANNEL'S OWN RESULTS (follow them):\n" + "\n".join(
                f"- {r['text']}" for r in self.top("lesson", lessons)))
        if self.top("finding", findings):
            parts.append("RESEARCH FINDINGS WORTH USING:\n" + "\n".join(
                f"- {r['text']}" for r in self.top("finding", findings)))
        if self.top("workaround", workarounds):
            parts.append("KNOWN PROBLEMS AND WHAT WORKED:\n" + "\n".join(
                f"- {r['text']}" for r in self.top("workaround", workarounds)))
        return "\n\n".join(parts)

    # ---------- learning from results ----------

    def lessons_due(self) -> bool:
        latest = [r.get("date", "") for r in self.entries() if r.get("kind") == "lesson"
                  and r.get("source") == "results"]
        if not latest:
            return True
        last = date_type.fromisoformat(max(latest))
        return (date_type.fromisoformat(self._today()) - last).days >= LESSON_EVERY_DAYS

    def distil(self, router, scored: list[dict], describe, channel_about: str = "") -> int:
        """Ask Claude why the best posts beat the worst ones, from the real
        numbers, and keep its lessons. Returns how many were new. Never
        raises: a failure here must not cost the run its other learning."""

        try:
            return self._distil(router, scored, describe, channel_about)
        except Exception as error:
            print(f"[{self.channel}] lessons skipped: {error}")
            return 0

    def _distil(self, router, scored, describe, channel_about) -> int:
        if router is None or len(scored) < MIN_SCORED_FOR_LESSONS or not self.lessons_due():
            return 0
        ranked = sorted(scored, key=lambda v: -(v.get("score") or 0))
        half = max(3, min(8, len(ranked) // 3))
        best, worst = ranked[:half], ranked[-half:]
        known = "\n".join(f"- {r['text']}" for r in self.top("lesson", 10)) or "- (none yet)"

        def lines(videos):
            return "\n".join(f"- {describe(v)} | views {v.get('views', 0)}, "
                             f"watched {round((v.get('retention') or 0) * 100)}%, "
                             f"score {round(v.get('score') or 0, 2)}" for v in videos)

        prompt = f"""You are the analytics agent for {channel_about or self.channel}.
Below are this channel's best and worst recent short videos, with real numbers.

BEST
{lines(best)}

WORST
{lines(worst)}

ALREADY KNOWN
{known}

Write 2-4 lessons that explain the difference and that the writers can act
on in the next videos (about subjects, titles, the opening line, length,
structure or tone). Each lesson is one sentence, specific, and supported by
the numbers above. Do not repeat what is already known unless the numbers
now contradict it; then say what changed. If the numbers show no real
difference, reply with an empty list.

Reply with ONLY a JSON array of strings."""
        try:
            reply = router.route("reasoning", prompt)
        except Exception:
            return 0
        if not is_real(reply):
            return 0
        match = re.search(r"\[.*\]", reply, re.DOTALL)
        try:
            lessons = json.loads(match.group(0)) if match else []
        except ValueError:
            return 0
        evidence = f"{len(scored)} posts with stats, best {len(best)} vs worst {len(worst)}"
        return sum(self.add("lesson", str(text), evidence, "results")
                   for text in lessons if isinstance(text, str))


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    for channel in argv or ["averageklips", "lost-sheep"]:
        print(f"== {channel} ==")
        print(Knowledge(channel).note(20, 20, 20) or "(nothing learned yet)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
