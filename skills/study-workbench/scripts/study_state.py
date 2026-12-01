#!/usr/bin/env python3
"""Study progress state: questions, rubric grading, wrong-question pool, spaced review. Stdlib only.

State lives in one JSON file per study set: <dir>/<set>.json (default dir: ./.study).
The file holds standard answers, so never print it to the learner during a blind round;
use `show` (stems + rubric counts only) instead.

Commands (all accept --dir and --date YYYY-MM-DD for "today"):
  init     --set S --title T --source FILE [--chapters chapters.json]   create a set (auto-splits if no chapters file)
  add      --set S --file questions.json                               add questions (list or {"questions": [...]});
           refuses any rubric whose source_quote is not found verbatim in the source
  show     --set S [--chapter ch1] [--qid Q]                           blind-safe view: id, stem, rubric count
  grade    --set S --qid Q --checks JSON [--answer-file F] [--flag] [--peeked] [--contradiction TEXT ...]
           [--note TEXT] [--amend [--no-contradiction]]
           record a learning-round attempt; prints score; wrong -> pool (review tomorrow).
           --peeked marks only THIS question (the one being answered when the learner looked at the source).
           --contradiction records a statement that contradicts the source (讲错); repeatable. Any contradiction
           puts the question in the pool even when the ratio is >= 0.6 (stricter than the web app).
           --amend replaces the latest attempt (after an accepted appeal) and fixes the pool; it keeps the
           earlier contradictions unless new ones are given or --no-contradiction clears them.
  flag     --set S --qid Q                                             learner marks a question wrong by hand
  review   --set S --qid Q --checks JSON [--rating again|hard|good] [--answer-file F] [--contradiction TEXT ...]
           record a review attempt and move the card (SM-2); a contradiction makes the suggested rating "again"
  due      [--set S]                                                   cards due today (all sets if no --set)
  stats    [--set S]                                                   progress summary
  report   --set S                                                     Markdown recap + review plan

--checks is a JSON list: [{"rubric_id": "r1", "status": "full|partial|missed", "note": "..."}],
or an object {"checks": [...], "contradictions": ["..."]}.
Scoring is deterministic: full=1, partial=0.5, missed=0; ratio=score/rubric_count;
ratio < 0.6 or any contradiction => auto wrong; suggested review rating: any contradiction => again,
else >=0.85 good, >=0.6 hard, else again.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

STATUS_WEIGHT = {"full": 1.0, "partial": 0.5, "missed": 0.0}
WRONG_THRESHOLD = 0.6
GOOD_THRESHOLD = 0.85
RATING_QUALITY = {"again": 1, "hard": 3, "good": 5}
MIN_EF = 1.3
MASTERY_STREAK = 3
SCHEMA_VERSION = 1


# ---------------------------------------------------------------- io

def die(msg: str, code: int = 2):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def state_path(args) -> Path:
    return Path(args.dir) / f"{args.set}.json"


def load(args) -> dict:
    p = state_path(args)
    if not p.is_file():
        die(f"no study set '{args.set}' at {p} (run init first)")
    return json.loads(p.read_text(encoding="utf-8"))


def save(args, st: dict) -> None:
    p = state_path(args)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def today(args) -> date:
    return date.fromisoformat(args.date) if args.date else date.today()


def out(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def find_q(st: dict, qid: str) -> dict:
    for q in st["questions"]:
        if q["id"] == qid:
            return q
    die(f"unknown question id: {qid}")


def read_answer(args) -> str:
    if getattr(args, "answer_file", None):
        return Path(args.answer_file).read_text(encoding="utf-8").strip()
    return (getattr(args, "answer", None) or "").strip()


# ---------------------------------------------------------------- scoring + SM-2

def score(q: dict, checks_json: str, contradictions=None) -> dict:
    try:
        raw = json.loads(checks_json)
    except json.JSONDecodeError as e:
        die(f"--checks is not valid JSON: {e}")
    contra = list(contradictions or [])
    if isinstance(raw, dict):
        extra = raw.get("contradictions") or []
        if isinstance(extra, str):
            extra = [extra]
        contra += [str(x) for x in extra]
        raw = raw.get("checks", [])
    contra = [c.strip()[:300] for c in contra if str(c).strip()]
    by_id = {}
    for c in raw or []:
        status = str(c.get("status", "missed")).strip().lower()
        if status not in STATUS_WEIGHT:
            die(f"bad status '{status}' for {c.get('rubric_id')} (use full/partial/missed)")
        by_id[str(c.get("rubric_id"))] = {"rubric_id": str(c.get("rubric_id")), "status": status, "note": str(c.get("note", ""))[:300]}
    unknown = set(by_id) - {r["id"] for r in q["rubrics"]}
    if unknown:
        die(f"checks name rubrics that {q['id']} does not have: {sorted(unknown)}")
    aligned = [by_id.get(r["id"]) or {"rubric_id": r["id"], "status": "missed", "note": "未判定，按未答处理"} for r in q["rubrics"]]
    s = sum(STATUS_WEIGHT[c["status"]] for c in aligned)
    n = len(aligned)
    ratio = round(s / n, 4) if n else 0.0
    rating = "again" if contra else "good" if ratio >= GOOD_THRESHOLD else "hard" if ratio >= WRONG_THRESHOLD else "again"
    return {"checks": aligned, "score": s, "max_score": n, "ratio": ratio, "contradictions": contra,
            "auto_wrong": ratio < WRONG_THRESHOLD or bool(contra), "suggested_rating": rating}


def new_card(d: date) -> dict:
    return {"status": "active", "since": d.isoformat(), "repetition": 0, "interval_days": 1, "ease_factor": 2.5, "good_streak": 0,
            "next_review": (d + timedelta(days=1)).isoformat(), "last_reviewed": None, "history": []}


def reactivate(card: dict, d: date) -> dict:
    card.update(status="active", repetition=0, interval_days=1, good_streak=0, next_review=(d + timedelta(days=1)).isoformat())
    return card


def sm2(card: dict, rating: str, d: date) -> dict:
    q = RATING_QUALITY[rating]
    ef = max(MIN_EF, round(card["ease_factor"] + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)), 4))
    if q < 3:
        rep, interval, streak = 0, 1, 0
    else:
        rep = card["repetition"] + 1
        interval = 1 if rep == 1 else 3 if rep == 2 else max(1, round(card["interval_days"] * ef))
        if rating == "hard":
            interval = max(1, int(interval * 0.8)) if rep > 1 else 1
            streak = 0
        else:
            streak = card["good_streak"] + 1
    card.update(repetition=rep, interval_days=interval, ease_factor=ef, good_streak=streak,
                status="mastered" if streak >= MASTERY_STREAK else "active",
                next_review=(d + timedelta(days=interval)).isoformat(), last_reviewed=d.isoformat())
    card["history"].append({"date": d.isoformat(), "rating": rating, "next_review": card["next_review"]})
    return card


# ---------------------------------------------------------------- commands

def cmd_init(args):
    p = state_path(args)
    if p.exists() and not args.force:
        die(f"{p} already exists (use --force to overwrite)")
    src = Path(args.source)
    if not src.is_file():
        die(f"source not found: {src}")
    if args.chapters:
        data = json.loads(Path(args.chapters).read_text(encoding="utf-8"))
        chapters = data.get("chapters", data) if isinstance(data, dict) else data
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from split_chapters import split
        chapters = split(src.read_text(encoding="utf-8"))
    st = {"version": SCHEMA_VERSION, "set": args.set, "title": args.title, "source": str(src),
          "created": today(args).isoformat(), "chapters": chapters, "questions": [], "attempts": [], "cards": {}}
    save(args, st)
    out({"set": args.set, "state_file": str(p), "chapters": [{"id": c["id"], "title": c["title"], "chars": c.get("chars")} for c in chapters]})


def cmd_add(args):
    st = load(args)
    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    qs = data.get("questions", data) if isinstance(data, dict) else data
    chapter_ids = {c["id"] for c in st["chapters"]}
    existing = {q["id"] for q in st["questions"]}
    added = []
    for q in qs:
        for key in ("chapter", "stem", "standard_answer", "rubrics"):
            if not q.get(key):
                die(f"question missing '{key}': {json.dumps(q, ensure_ascii=False)[:120]}")
        chs = q["chapter"] if isinstance(q["chapter"], list) else [q["chapter"]]
        bad = [c for c in chs if c not in chapter_ids]
        if bad:
            die(f"unknown chapter id(s) {bad}; known: {sorted(chapter_ids)}")
        if not 2 <= len(q["rubrics"]) <= 6:
            die(f"question '{q['stem'][:30]}' has {len(q['rubrics'])} rubrics; use 2-6")
        if not q.get("id"):
            n = sum(1 for x in st["questions"] + added if x["chapter"] == q["chapter"]) + 1
            q["id"] = f"{chs[0] if len(chs) == 1 else 'mix'}-q{n}"
        if q["id"] in existing:
            die(f"duplicate question id {q['id']}")
        for i, r in enumerate(q["rubrics"], 1):
            r.setdefault("id", f"r{i}")
            if not r.get("source_quote"):
                die(f"{q['id']} {r['id']} has no source_quote (every rubric must cite the source)")
        existing.add(q["id"])
        added.append(q)
    src = Path(st["source"])
    if src.is_file():  # every rubric must quote the source verbatim (whitespace-insensitive)
        flat = "".join(src.read_text(encoding="utf-8").split())
        bad = [f"{q['id']} {r['id']}: {r['source_quote'][:40]}" for q in added for r in q["rubrics"]
               if "".join(r["source_quote"].split()) not in flat]
        if bad:
            die("source_quote not found verbatim in the source (fix the quote, nothing was added):\n  " + "\n  ".join(bad))
    else:
        print(f"warning: source {src} not found; quotes not verified", file=sys.stderr)
    st["questions"].extend(added)
    save(args, st)
    out({"added": [{"id": q["id"], "rubrics": len(q["rubrics"])} for q in added], "total": len(st["questions"])})


def cmd_show(args):
    st = load(args)
    rows = []
    for q in st["questions"]:
        chs = q["chapter"] if isinstance(q["chapter"], list) else [q["chapter"]]
        if args.chapter and args.chapter not in chs:
            continue
        if args.qid and q["id"] != args.qid:
            continue
        rows.append({"id": q["id"], "chapter": q["chapter"], "type": q.get("type", ""), "stem": q["stem"], "rubric_count": len(q["rubrics"])})
    out({"set": st["set"], "questions": rows})


def _record(args, st, q, mode):
    result = score(q, args.checks, getattr(args, "contradiction", None))
    d = today(args)
    rnd = 1 + max([a["round"] for a in st["attempts"] if a["qid"] == q["id"] and a["mode"] == "learn"] or [0]) if mode == "learn" else None
    attempt = {"qid": q["id"], "mode": mode, "round": rnd, "date": d.isoformat(), "answer": read_answer(args),
               "checks": result["checks"], "score": result["score"], "max_score": result["max_score"], "ratio": result["ratio"],
               "contradictions": result["contradictions"], "auto_wrong": result["auto_wrong"], "manual_wrong": bool(getattr(args, "flag", False)),
               "peeked": bool(getattr(args, "peeked", False)), "note": getattr(args, "note", "") or ""}
    st["attempts"].append(attempt)
    return result, attempt, d


def cmd_grade(args):
    st = load(args)
    q = find_q(st, args.qid)
    prev = None
    if args.amend:  # appeal / correction: replace the latest learning attempt instead of opening a new round
        idx = max([i for i, a in enumerate(st["attempts"]) if a["qid"] == q["id"] and a["mode"] == "learn"] or [-1])
        if idx < 0:
            die(f"--amend: {q['id']} has no learning attempt to amend")
        prev = st["attempts"].pop(idx)
        if not read_answer(args):
            args.answer = prev["answer"]
        args.flag = args.flag or prev["manual_wrong"]
        args.peeked = args.peeked or prev["peeked"]
        try:
            given = json.loads(args.checks)
        except json.JSONDecodeError:
            given = None
        new_contra = args.contradiction or (isinstance(given, dict) and "contradictions" in given)
        if not new_contra and not args.no_contradiction:  # an appeal on a rubric does not erase a 讲错 by itself
            args.contradiction = list(prev.get("contradictions") or [])
    result, attempt, d = _record(args, st, q, "learn")
    if prev:
        attempt["round"] = prev["round"]
        attempt["amended_from"] = {"score": prev["score"], "checks": prev["checks"]}
    wrong = attempt["auto_wrong"] or attempt["manual_wrong"] or attempt["peeked"]
    card = st["cards"].get(q["id"])
    if wrong:
        if not (prev and card):  # an amend that stays wrong keeps the existing card as it is
            st["cards"][q["id"]] = reactivate(card, d) if card else new_card(d)
    elif prev and card and not card["history"] and card.get("since") == prev["date"]:
        del st["cards"][q["id"]]  # the card existed only because of the amended verdict
    save(args, st)
    out({"qid": q["id"], "round": attempt["round"], "score": result["score"], "max_score": result["max_score"],
         "ratio": result["ratio"], "auto_wrong": result["auto_wrong"], "contradictions": attempt["contradictions"],
         "wrong_reasons": _wrong_reasons(attempt), "in_wrong_pool": wrong,
         "next_review": st["cards"][q["id"]]["next_review"] if wrong else None, "checks": result["checks"]})


def _wrong_reasons(a: dict) -> list:
    why = []
    if a["ratio"] < WRONG_THRESHOLD:
        why.append("低于 60%")
    if a.get("contradictions"):
        why.append("讲错（与原文矛盾）")
    if a["manual_wrong"]:
        why.append("手动标错")
    if a["peeked"]:
        why.append("作答前看了原文")
    return why


def cmd_flag(args):
    st = load(args)
    q = find_q(st, args.qid)
    d = today(args)
    card = st["cards"].get(q["id"])
    st["cards"][q["id"]] = reactivate(card, d) if card else new_card(d)
    for a in reversed(st["attempts"]):
        if a["qid"] == q["id"]:
            a["manual_wrong"] = True
            break
    save(args, st)
    out({"qid": q["id"], "in_wrong_pool": True, "next_review": st["cards"][q["id"]]["next_review"]})


def cmd_review(args):
    st = load(args)
    q = find_q(st, args.qid)
    if q["id"] not in st["cards"]:
        die(f"{q['id']} is not in the wrong-question pool")
    result, attempt, d = _record(args, st, q, "review")
    rating = args.rating or result["suggested_rating"]
    card = sm2(st["cards"][q["id"]], rating, d)
    attempt["rating"] = rating
    save(args, st)
    out({"qid": q["id"], "score": result["score"], "max_score": result["max_score"], "ratio": result["ratio"],
         "suggested_rating": result["suggested_rating"], "contradictions": result["contradictions"], "rating_used": rating, "card_status": card["status"],
         "next_review": card["next_review"] if card["status"] == "active" else None, "checks": result["checks"]})


def _sets(args):
    if args.set:
        return [load(args)]
    d = Path(args.dir)
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("*.json"))] if d.is_dir() else []


def cmd_due(args):
    d = today(args)
    rows = []
    for st in _sets(args):
        stems = {q["id"]: q["stem"] for q in st["questions"]}
        for qid, c in st["cards"].items():
            if c["status"] == "active" and date.fromisoformat(c["next_review"]) <= d:
                rows.append({"set": st["set"], "qid": qid, "stem": stems.get(qid, ""), "due": c["next_review"],
                             "overdue_days": (d - date.fromisoformat(c["next_review"])).days})
    rows.sort(key=lambda r: (-r["overdue_days"], r["set"], r["qid"]))
    out({"date": d.isoformat(), "due_count": len(rows), "due": rows})


def _set_stats(st, d):
    latest = {}
    for a in st["attempts"]:
        if a["mode"] == "learn":
            latest[a["qid"]] = a
    answered = len(latest)
    avg = round(sum(a["ratio"] for a in latest.values()) / answered, 3) if answered else None
    cards = st["cards"].values()
    upcoming = sorted({c["next_review"] for c in cards if c["status"] == "active"})
    return {"set": st["set"], "title": st["title"], "chapters": len(st["chapters"]), "questions": len(st["questions"]),
            "answered": answered, "avg_ratio_latest": avg,
            "pool_active": sum(1 for c in cards if c["status"] == "active"),
            "mastered": sum(1 for c in cards if c["status"] == "mastered"),
            "due_today": sum(1 for c in cards if c["status"] == "active" and date.fromisoformat(c["next_review"]) <= d),
            "next_review_dates": upcoming[:5]}


def cmd_stats(args):
    d = today(args)
    out({"date": d.isoformat(), "sets": [_set_stats(st, d) for st in _sets(args)]})


def _due_label(card: dict, d: date) -> str:
    if card["status"] != "active":
        return "-"
    nr = date.fromisoformat(card["next_review"])
    if nr < d:
        return f"{card['next_review']}（逾期 {(d - nr).days} 天）"
    return card["next_review"] + ("（今天）" if nr == d else "")


def _projection(card: dict) -> str:
    """Review dates if every remaining review is rated good, e.g. '12-03 → 12-06 掌握'."""
    if card["status"] == "mastered":
        return "已掌握"
    c = json.loads(json.dumps(card))
    days = []
    while c["status"] == "active" and len(days) < 8:
        d = date.fromisoformat(c["next_review"])
        days.append(d)
        sm2(c, "good", d)
    return " → ".join(x.strftime("%m-%d") for x in days) + " 掌握"


def cmd_report(args):
    st = load(args)
    d = today(args)
    s = _set_stats(st, d)
    qs = {q["id"]: q for q in st["questions"]}
    latest = {}
    for a in st["attempts"]:
        if a["mode"] == "learn":
            latest[a["qid"]] = a
    lines = [f"# 复盘：{st['title']}", "", f"日期：{d.isoformat()}　已答 {s['answered']}/{s['questions']} 题　"
             f"平均得分率 {'-' if s['avg_ratio_latest'] is None else format(s['avg_ratio_latest'], '.0%')}　错题池 {s['pool_active']}　已掌握 {s['mastered']}", ""]
    lines += ["## 各章得分", "", "| 章节 | 题数 | 已答 | 得分 | 得分率 |", "|---|---|---|---|---|"]
    groups = [(c["title"], [q for q in st["questions"] if q["chapter"] == c["id"]]) for c in st["chapters"]]
    mixed = [q for q in st["questions"] if isinstance(q["chapter"], list)]
    if mixed:
        groups.append(("跨章综合", mixed))
    for title, cq in groups:
        done = [latest[q["id"]] for q in cq if q["id"] in latest]
        sc, mx = sum(a["score"] for a in done), sum(a["max_score"] for a in done)
        rate = f"{sc / mx:.0%}" if mx else "-"
        lines.append(f"| {title} | {len(cq)} | {len(done)} | {sc:g}/{mx:g} | {rate} |")
    last_any = {}
    for a in st["attempts"]:
        last_any[a["qid"]] = a
    lines += ["", "## 错题池与复习计划", "", "| 题目 | 最近得分 | 入池原因 | 下次复习 | 之后每次都过关的话 |", "|---|---|---|---|---|"]
    for qid, c in sorted(st["cards"].items(), key=lambda kv: kv[1]["next_review"]):
        a = latest.get(qid)
        why = _wrong_reasons(a) if a else []
        la = last_any.get(qid)
        sc = f"{la['score']:g}/{la['max_score']:g}" + ("（复习）" if la["mode"] == "review" else "") if la else "-"
        stem = qs[qid]["stem"]
        stem = stem if len(stem) <= 30 else stem[:29] + "…"
        lines.append(f"| {qid}：{stem} | {sc} | {'、'.join(why) or '-'} | "
                     f"{_due_label(c, d)} | {_projection(c)} |")
    contra = [(qid, a["contradictions"]) for qid, a in latest.items() if a.get("contradictions")]
    if contra:
        lines += ["", "## 讲错（与原文矛盾）", ""] + [f"- {qid}：{'；'.join(c)}" for qid, c in contra]
    lines += ["", "复习规则：到期题闭卷重答 → 按采分点批改 → 得分率 ≥85% 记 good、60–85% 记 hard、<60% 或有讲错记 again（明天再来）。",
              "最后一列是之后每次都 good 时的复习日期；hard 会缩短间隔，again 回到明天。连续 3 次 good 视为掌握。"]
    print("\n".join(lines))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=".study", help="state directory (default ./.study)")
    ap.add_argument("--date", help="treat this YYYY-MM-DD as today (default: system date)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def p(name, need_set=True):
        sp = sub.add_parser(name)
        sp.add_argument("--set", required=need_set, help="study set slug, e.g. little-red-riding-hood")
        sp.add_argument("--dir", default=argparse.SUPPRESS)
        sp.add_argument("--date", default=argparse.SUPPRESS)
        return sp

    sp = p("init"); sp.add_argument("--title", required=True); sp.add_argument("--source", required=True)
    sp.add_argument("--chapters"); sp.add_argument("--force", action="store_true")
    sp = p("add"); sp.add_argument("--file", required=True)
    sp = p("show"); sp.add_argument("--chapter"); sp.add_argument("--qid")
    for name in ("grade", "review"):
        sp = p(name); sp.add_argument("--qid", required=True); sp.add_argument("--checks", required=True)
        sp.add_argument("--answer-file"); sp.add_argument("--answer")
        sp.add_argument("--contradiction", action="append", default=[], metavar="TEXT",
                        help="a statement in the answer that contradicts the source (讲错); repeatable; forces the wrong pool / again")
        if name == "grade":
            sp.add_argument("--flag", action="store_true", help="learner marks it wrong (蒙对/讲不顺)")
            sp.add_argument("--peeked", action="store_true", help="learner looked at the source while this question was the one being answered")
            sp.add_argument("--note")
            sp.add_argument("--amend", action="store_true", help="replace the latest learning attempt (appeal / grading fix)")
            sp.add_argument("--no-contradiction", action="store_true", help="with --amend: the appeal cleared every contradiction")
        else:
            sp.add_argument("--rating", choices=list(RATING_QUALITY))
    sp = p("flag"); sp.add_argument("--qid", required=True)
    p("due", need_set=False); p("stats", need_set=False); p("report")

    args = ap.parse_args(argv)
    {"init": cmd_init, "add": cmd_add, "show": cmd_show, "grade": cmd_grade, "flag": cmd_flag, "review": cmd_review,
     "due": cmd_due, "stats": cmd_stats, "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    main()
