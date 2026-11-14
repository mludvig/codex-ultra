from tasktrack.models import Task
from tasktrack.storage import Store


def test_add_and_get(tmp_path):
    s = Store(str(tmp_path / "t.db"))
    tid = s.add(Task(None, "a", "bob"))
    assert s.get(tid).title == "a"


def test_complete(tmp_path):
    s = Store(str(tmp_path / "t.db"))
    tid = s.add(Task(None, "a", "bob"))
    assert s.complete(tid)
