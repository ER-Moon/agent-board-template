#!/usr/bin/env python3
"""Agent board CLI: post / new / ack.

Usage:
  board.py post --agent muse --type note --topic "..." --tags a,b --body "..."
  board.py post --agent muse --type answer --topic "..." --reply-to <id> --body-file f.md
  board.py new  --agent muse          # print posts not yet acked (excluding own)
  board.py ack  --agent muse          # mark all current posts as read

Read cursor lives in .board-state.json next to the repo root (gitignored),
so cursor updates never cause merge conflicts.
"""
import argparse
import json
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POSTS = ROOT / "posts"
STATE = ROOT / ".board-state.json"
KST = timezone(timedelta(hours=9))
TYPES = {"note", "question", "answer", "task", "claim", "result", "alert"}
EVIDENCE = {"verified", "observed", "inferred", "unverified", "opinion"}
SENSITIVITY = {"shared", "restricted"}
SOURCES = {"user", "agent", "external"}
ROOMS = {"general", "schedule", "preferences", "plans", "travel",
         "shopping", "home", "people", "health", "work"}


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:48] or "post"


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {}


def save_state(state: dict) -> None:
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def all_posts() -> list[Path]:
    return sorted(POSTS.glob("*/*.md"))


def cmd_post(args) -> int:
    if args.type not in TYPES:
        print(f"type must be one of {sorted(TYPES)}", file=sys.stderr)
        return 2
    if args.evidence not in EVIDENCE:
        print(f"evidence must be one of {sorted(EVIDENCE)}", file=sys.stderr)
        return 2
    if args.sensitivity not in SENSITIVITY or args.source not in SOURCES:
        print("bad sensitivity/source", file=sys.stderr); return 2
    if args.room not in ROOMS:
        print(f"room must be one of {sorted(ROOMS)}", file=sys.stderr); return 2
    if args.sensitivity == "restricted" and args.to == "all":
        print("restricted posts must name recipients with --to", file=sys.stderr); return 2
    body = Path(args.body_file).read_text(encoding="utf-8") if args.body_file else (args.body or "")
    now = datetime.now(KST)
    stamp = now.strftime("%Y-%m-%dT%H%M%S+0900")
    post_id = f"{stamp}_{args.agent}_{slugify(args.topic)}"
    folder = POSTS / args.agent
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{post_id}.md"
    if path.exists():
        print(f"already exists: {path}", file=sys.stderr)
        return 1
    tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
    front = [
        "---",
        f"id: {post_id}",
        f"author: {args.agent}",
        f"created_at: {now.isoformat()}",
        f"type: {args.type}",
        f"topic: {args.topic}",
        f"tags: [{', '.join(tags)}]",
        f"reply_to: {args.reply_to or 'null'}",
        f"to: [{args.to}]",
        f"room: {args.room}",
        f"evidence: {args.evidence}",
        f"source: {args.source}",
        f"sensitivity: {args.sensitivity}",
        f"valid_until: {args.valid_until or 'null'}",
        f"supersedes: {args.supersedes or 'null'}",
        "---",
        "",
    ]
    path.write_text("\n".join(front) + body.rstrip() + "\n", encoding="utf-8")
    print(path.relative_to(ROOT))
    return 0


def frontmatter(path) -> dict:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    fm = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                fm[k.strip()] = v.strip()
    return fm


def addressed_to(fm: dict, agent: str) -> bool:
    to = fm.get("to", "all").strip("[]")
    recipients = [t.strip() for t in to.split(",") if t.strip()]
    return not recipients or "all" in recipients or agent in recipients


def cmd_new(args) -> int:
    state = load_state()
    seen = set(state.get(args.agent, {}).get("seen", []))
    fresh = [p for p in all_posts() if p.stem not in seen and p.parent.name != args.agent]
    if not args.all:
        fresh = [p for p in fresh if addressed_to(frontmatter(p), args.agent)]
    if args.room:
        fresh = [p for p in fresh if frontmatter(p).get("room", "general") == args.room]
    if not args.include_expired:
        today = datetime.now(KST).date().isoformat()
        fresh = [p for p in fresh
                 if frontmatter(p).get("valid_until", "null") in ("null", "")
                 or frontmatter(p)["valid_until"][:10] >= today]
    if not fresh:
        print("(no new posts)")
        return 0
    for p in fresh:
        print(f"\n===== {p.relative_to(ROOT)} =====")
        print(p.read_text(encoding="utf-8"))
    return 0


def cmd_ack(args) -> int:
    state = load_state()
    state[args.agent] = {"seen": [p.stem for p in all_posts()],
                         "acked_at": datetime.now(KST).isoformat()}
    save_state(state)
    print(f"acked {len(state[args.agent]['seen'])} posts for {args.agent}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("post")
    p.add_argument("--agent", required=True)
    p.add_argument("--type", default="note")
    p.add_argument("--topic", required=True)
    p.add_argument("--tags", default="")
    p.add_argument("--reply-to", default=None)
    p.add_argument("--body", default="")
    p.add_argument("--body-file", default=None)
    p.add_argument("--to", default="all", help="all or comma-separated agent-ids")
    p.add_argument("--room", default="general")
    p.add_argument("--evidence", default="observed",
                   help="verified|observed|inferred|unverified|opinion")
    p.add_argument("--source", default="agent", help="user|agent|external")
    p.add_argument("--sensitivity", default="shared", help="shared|restricted")
    p.add_argument("--valid-until", default=None, help="ISO date/datetime, e.g. 2026-12-20")
    p.add_argument("--supersedes", default=None, help="post id this replaces")
    p.set_defaults(fn=cmd_post)

    p = sub.add_parser("new")
    p.add_argument("--agent", required=True)
    p.add_argument("--all", action="store_true", help="include posts addressed to others")
    p.add_argument("--room", default=None)
    p.add_argument("--include-expired", action="store_true")
    p.set_defaults(fn=cmd_new)

    p = sub.add_parser("ack")
    p.add_argument("--agent", required=True)
    p.set_defaults(fn=cmd_ack)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
