# One paid trend-research trial, approved by the owner with a US$0.50 cap.
# Worst case: 3 searches ($0.03) + 150k tokens in ($0.30) + 2.5k out ($0.03).
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, ".")
from anthropic import Anthropic

from soven import usage
from soven.content import audio
from soven.settings import settings
from soven.web import ClaudeWebSearch

MODEL = "claude-sonnet-5-5"
client = Anthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=300.0, max_retries=0)
search = ClaudeWebSearch(client=client, model=MODEL, uses=3)
seen = {}


def ask(question):
    found = search.ask(question, max_tokens=2500)
    seen.update(text=found.text, links=found.links)
    return found


out = Path("trial.jsonl")
try:
    kept = audio.research(ask, out, date.today().isoformat())
    print("KEPT", json.dumps(kept, ensure_ascii=False))
finally:
    print("ANSWER", json.dumps(seen, ensure_ascii=False)[:6000])
    for path in Path(usage.FOLDER).glob("*.jsonl"):
        for line in path.read_text().splitlines():
            if '"web_search"' in line and date.today().isoformat() in line:
                print("COST", line)
