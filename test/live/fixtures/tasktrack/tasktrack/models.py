from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional


@dataclass
class Task:
    id: Optional[int]
    title: str
    owner: str
    due: Optional[datetime] = None
    done: bool = False
    tags: list = field(default_factory=list)

    def is_overdue(self, now: Optional[datetime] = None) -> bool:
        now = now or datetime.now()
        return self.due is not None and not self.done and self.due < now

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "owner": self.owner,
            "due": self.due.isoformat() if self.due else None,
            "done": self.done,
            "tags": self.tags,
        }


def parse_due(s: str) -> datetime:
    """Parse YYYY-MM-DD or full ISO timestamps."""
    if len(s) == 10:
        return datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(s)
