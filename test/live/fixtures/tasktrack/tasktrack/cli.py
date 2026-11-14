import argparse
import os

from .models import Task, parse_due
from .storage import Store


def main(argv=None):
    p = argparse.ArgumentParser(prog="tasktrack")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("title")
    a.add_argument("--due")
    a.add_argument("--tag", action="append", default=[])
    l = sub.add_parser("list")
    l.add_argument("--page", type=int, default=1)
    d = sub.add_parser("done")
    d.add_argument("id", type=int)
    args = p.parse_args(argv)
    store = Store(os.environ.get("TASKTRACK_DB", "tasktrack.db"))
    owner = os.environ.get("USER", "me")
    if args.cmd == "add":
        tid = store.add(Task(None, args.title, owner, parse_due(args.due) if args.due else None, tags=args.tag))
        print(tid)
    elif args.cmd == "list":
        for t in store.list(owner, args.page):
            flag = "x" if t.done else ("!" if t.is_overdue() else " ")
            print(f"[{flag}] {t.id:4d} {t.title}")
    elif args.cmd == "done":
        print("ok" if store.complete(args.id) else "no such task")


if __name__ == "__main__":
    main()
