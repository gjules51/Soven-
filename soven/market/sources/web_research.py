"""Public web research through SOVEN's existing soven.web researcher
(Claude web search, then Wikipedia). Discovery only."""

from soven.market.limits import SourceError
from soven.market.sources.base import Document, SourceAdapter, SourceResult
from soven.web import WebResearcher, web_off


class WebResearchAdapter(SourceAdapter):
    name = "web_research"
    access = "web"
    paid = True

    def __init__(self, researcher=None, budget=None, cost=0.15):
        self.researcher = researcher or WebResearcher()
        self.budget = budget
        self.cost = cost       # rough upper estimate for one searched answer

    def status(self):
        if web_off():
            return False, "web lookups are off (SOVEN_WEB_OFF)"
        return True, "Claude web search (ANTHROPIC_API_KEY), else Wikipedia"

    def collect(self, query):
        if self.budget:
            self.budget.spend(self.name, self.cost)
        finding = self.researcher.search(
            f"Which specific products are consumers in {query.market} buying now: "
            f"{query.text}? Name the products and cite sources.")
        result = SourceResult(errors=list(finding.tried))
        if not finding.ok:
            raise SourceError("web research failed: " + "; ".join(finding.tried or ["no answer"]))
        # the text is a summary, so cite it as one rather than as a single page
        ref = (f"{finding.route} summary citing " + ", ".join(finding.links[:5])
               if finding.links else f"{finding.route} summary without links")
        result.documents.append(Document(ref, finding.route, finding.text))
        return result
