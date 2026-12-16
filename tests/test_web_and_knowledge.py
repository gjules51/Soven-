"""Web research (with its workarounds) and the agents' kept knowledge."""

from datetime import date

from soven import knowledge as kn
from soven import web


class FailingClaude:
    def ask(self, question):
        raise RuntimeError("web search tool unavailable")


def wiki_json(url):
    if "list=search" in url:
        return {"query": {"search": [{"title": "Stoicism"}]}}
    return {"query": {"pages": {"1": {"extract": "Stoicism is a school of philosophy.\n"
                                                 "== References ==\nlots of refs"}}}}


def test_search_falls_back_to_wikipedia_and_says_why(monkeypatch):
    monkeypatch.delenv("SOVEN_WEB_OFF", raising=False)
    found = web.WebResearcher(claude=FailingClaude(), fetch_json=wiki_json).search("stoicism")
    assert found.ok and found.route == "wikipedia" and "References" not in found.text
    assert found.tried and "web search tool unavailable" in found.tried[0]
    assert found.links == ["https://en.wikipedia.org/wiki/Stoicism"]


def test_search_never_raises_when_everything_is_down(monkeypatch):
    monkeypatch.delenv("SOVEN_WEB_OFF", raising=False)

    def down(url):
        raise OSError("network down")
    found = web.WebResearcher(claude=FailingClaude(), fetch_json=down).search("x")
    assert not found.ok and len(found.tried) == 2


def test_web_off_switch():
    found = web.WebResearcher(claude=FailingClaude(), fetch_json=wiki_json).search("x")
    assert not found.ok and "SOVEN_WEB_OFF" in found.tried[0]       # tests run with it on


def test_wikiquote_drops_disputed_and_misattributed():
    def fetch(url):
        return {"query": {"pages": {"1": {"extract": "Real quote.\n== Disputed ==\nFake one.\n"
                                                     "== Misattributed ==\nAlso fake."}}}}
    assert web.wikiquote("Seneca", fetch) == "Real quote."


def test_missing_page_is_empty():
    assert web.wikipedia("Nope", lambda url: {"query": {"pages": {"-1": {"missing": ""}}}}) == ""


def test_mock_text_is_never_real():
    assert not web.is_real("[MOCK AI RESPONSE] hello") and not web.is_real("  ")
    assert web.is_real("A real answer.")


def test_html_to_text():
    page = "<html><script>x()</script><p>Hello <b>world</b></p><p>Two &amp; three</p></html>"
    assert web.html_to_text(page) == "Hello world\nTwo & three"


def test_knowledge_strengthens_repeats_and_feeds_prompts(tmp_path):
    k = kn.Knowledge("ch", tmp_path, today=date(2026, 12, 9))
    assert k.add("lesson", "Story videos opened mid-action held viewers twice as long.")
    assert not k.add("lesson", "Story videos opened mid-action held viewers twice as long!")
    assert k.top("lesson")[0]["strength"] == 2
    assert not k.add("lesson", "[MOCK AI RESPONSE] nonsense lesson here")
    assert not k.add("rumour", "Not a kind of entry we keep here.")
    k.add("workaround", "Wikiquote was down; videos were written without quotes.")
    note = k.note()
    assert "LESSONS FROM THIS CHANNEL'S OWN RESULTS" in note and "Wikiquote was down" in note


def test_knowledge_stays_small(tmp_path, monkeypatch):
    monkeypatch.setattr(kn, "MAX_ENTRIES", 5)
    k = kn.Knowledge("ch", tmp_path, today=date(2026, 12, 9))
    for text in ["Stoic quotes trend on Mondays", "Camus absurdism gets long comments",
                 "Nietzsche titles draw young viewers", "Musashi duel stories hold attention",
                 "Seneca exile clips earn shares", "Plato cave animation performs well",
                 "Laozi water metaphor resonates calmly", "Pascal boredom angle surprises people",
                 "Thoreau cabin footage relaxes audiences"]:
        k.add("finding", text)
    assert len(k.entries()) == 5


def test_lessons_are_distilled_from_real_numbers_only(tmp_path):
    scored = [{"title": f"t{n}", "score": n, "views": n * 100, "retention": 0.5} for n in range(8)]

    class Router:
        prompts = []

        def route(self, task, prompt):
            self.prompts.append(prompt)
            return '["Titles that name the thinker get more views than abstract titles."]'

    k = kn.Knowledge("ch", tmp_path, today=date(2026, 12, 9))
    router = Router()
    assert k.distil(router, scored[:3], str) == 0              # too few posts with stats
    assert k.distil(router, scored, lambda v: v["title"]) == 1
    assert "BEST" in router.prompts[0] and "views 700" in router.prompts[0]
    assert k.distil(router, scored, lambda v: v["title"]) == 0  # not due again until 2 days later
    later = kn.Knowledge("ch", tmp_path, today=date(2026, 12, 12))
    assert later.lessons_due()


def test_distil_ignores_a_failing_or_fake_model(tmp_path):
    scored = [{"title": f"t{n}", "score": n} for n in range(8)]

    class Mock:
        def route(self, task, prompt):
            return '[MOCK AI RESPONSE] ["fake lesson about things"]'
    assert kn.Knowledge("ch", tmp_path).distil(Mock(), scored, str) == 0
    assert kn.Knowledge("ch", tmp_path).distil(object(), scored, str) == 0


def test_web_tools_register_with_the_soven_registry():
    from soven.tool_registry import ToolRegistry
    registry = ToolRegistry()
    web.register(registry, web.WebResearcher(claude=FailingClaude(), fetch_json=wiki_json))
    assert {"web_search", "web_fetch", "wikipedia", "wikiquote"} <= set(registry.list_tools())
