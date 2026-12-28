"""Retrieval over the clinic's curated, versioned knowledge sources."""
import re
from datetime import date

from sqlalchemy.orm import Session

from ..models import KnowledgeSource
from ..services import rows

_STOP = set("the and for with from that this has have are was were not patient days day weeks week reports reported "
            "recorded complaint history since past".split())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in _STOP}


def retrieve(db: Session, query: str, limit: int = 4) -> list[dict]:
    """Keyword match, which is transparent and needs no external service. Only active sources are used."""
    wanted, scored = _words(query), []
    for s in rows(db, KnowledgeSource, KnowledgeSource.status == "active"):
        score = 3 * len(wanted & _words(s.keywords + " " + s.title)) + len(wanted & _words(s.content))
        if wanted & _words(s.keywords + " " + s.title):
            scored.append((score, s))
    scored.sort(key=lambda x: (-x[0], x[1].title))
    return [{"ref": f"K{i}", "id": s.id, "title": s.title, "publisher": s.publisher, "version": s.version,
             "published_on": str(s.published_on or ""), "content": s.content, "approved": s.approved,
             "review_overdue": bool(s.review_date and s.review_date < date.today())}
            for i, (_, s) in enumerate(scored[:limit], 1)]
