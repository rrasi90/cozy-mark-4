#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Next-aircraft program tool.

Commands:
  check                          validate baseline freeze, requirements, backlog, variants
  status                         print baseline / targets / backlog / variants summary
  new-variant --name SLUG [...]  scaffold the next numbered variant from TEMPLATE
  show-backlog [--status S]      list research cards (one line each)

Run from the repository root or anywhere:
  python new_aircraft/tools/program.py status
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROG = ROOT / "new_aircraft"
BASE = PROG / "baseline"
VARIANTS = PROG / "variants"
TEMPLATE = VARIANTS / "TEMPLATE"

VARIANT_STATUSES = ["draft", "in_progress", "measured", "accepted", "rejected", "reference"]


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def variant_dirs():
    out = []
    if not VARIANTS.exists():
        return out
    for d in sorted(VARIANTS.iterdir()):
        if d.is_dir() and d.name != "TEMPLATE" and re.match(r"^\d{3}-[a-z0-9-]+$", d.name):
            out.append(d)
    return out


def load_variants():
    res = []
    for d in variant_dirs():
        p = d / "variant.json"
        if p.exists():
            res.append((d, load(p)))
        else:
            res.append((d, None))
    return res


def cmd_check(_args):
    errors = []
    passes = []

    def need(path, label):
        if not Path(path).exists():
            errors.append("missing " + label + ": " + str(Path(path).relative_to(ROOT)))
            return False
        return True

    # --- required docs ---
    for rel, label in [
        ("new_aircraft/README.md", "program README"),
        ("new_aircraft/PROGRAM_PLAN_FA.md", "program plan"),
        ("new_aircraft/RESEARCH_EXECUTION_PLAN_FA.md", "research execution plan"),
        ("new_aircraft/RESEARCH_BACKLOG_FA.md", "research backlog doc"),
        ("new_aircraft/EXTERIOR_RESEARCH_FA.md", "exterior research plan"),
        ("new_aircraft/research/README.md", "research storage policy"),
        ("new_aircraft/research/TEMPLATE.json", "research note template"),
        ("new_aircraft/baseline/BASELINE_FA.md", "baseline card"),
        ("new_aircraft/decisions/0000-freeze-cozy-baseline.md", "ADR-0000"),
        ("new_aircraft/decisions/0001-start-next-aircraft-program.md", "ADR-0001"),
        ("new_aircraft/decisions/0002-confirm-new-aircraft-goals.md", "ADR-0002"),
        ("new_aircraft/decisions/0003-name-cozy-rr.md", "ADR-0003"),
        ("new_aircraft/decisions/0004-avant-garde-design-research.md", "ADR-0004"),
        ("new_aircraft/variants/README.md", "variants README"),
        ("new_aircraft/variants/TEMPLATE/variant.json", "variant template"),
        ("new_aircraft/variants/TEMPLATE/README.md", "variant README template"),
    ]:
        if need(ROOT / rel, label):
            passes.append("exists " + label)

    # --- baseline ---
    base_path = BASE / "baseline.json"
    spec_path = BASE / "baseline_spec.json"
    if not need(base_path, "baseline.json") or not need(spec_path, "baseline_spec.json"):
        return finish(passes, errors)
    b = load(base_path)
    if b.get("schema") != "new-aircraft-baseline/1":
        errors.append("baseline.json schema mismatch")
    if b.get("baseline_id") != "cozy-mk4-v1":
        errors.append("baseline_id must be cozy-mk4-v1")
    for key, meta in b.get("source_files", {}).items():
        p = ROOT / meta["path"]
        if not p.exists():
            errors.append("baseline source missing: " + meta["path"])
            continue
        if sha256(p) != meta["sha256"]:
            if key == "design_spec_snapshot":
                errors.append("baseline_spec snapshot hash mismatch (frozen file was edited!)")
            else:
                errors.append(
                    "baseline source drifted: " + meta["path"] +
                    " — do not edit baseline sources for new-aircraft work; "
                    "record an ADR and re-freeze with make_baseline.py --force if intentional")
    if not errors:
        passes.append("baseline cozy-mk4-v1 frozen hashes match")
    anchors = b.get("anchors", {})
    for k in ("geometry_weights", "cg_stability", "cruise_range_cases", "takeoff_model"):
        if k not in anchors:
            errors.append("baseline anchors missing: " + k)

    # --- requirements ---
    req_path = PROG / "requirements.json"
    if need(req_path, "requirements.json"):
        r = load(req_path)
        if r.get("schema") != "new-aircraft-requirements/1":
            errors.append("requirements.json schema mismatch")
        if r.get("baseline_id") != b.get("baseline_id"):
            errors.append("requirements baseline_id does not match baseline")
        if not r.get("objectives"):
            errors.append("requirements.json has no objectives")
        if not r.get("constraints"):
            errors.append("requirements.json has no constraints")
        passes.append("requirements.json valid (status=%s)" % str(r.get("status", "?")).split()[0])

    # --- backlog ---
    bl_path = PROG / "research_backlog.json"
    if need(bl_path, "research_backlog.json"):
        bl = load(bl_path)
        if bl.get("schema") != "new-aircraft-research-backlog/1":
            errors.append("research_backlog.json schema mismatch")
        cats = {c["code"] for c in bl.get("categories", [])}
        allowed_status = set(bl.get("status_values", []))
        allowed_prio = set(bl.get("priority_values", []))
        seen = set()
        for card in bl.get("cards", []):
            cid = card.get("id", "?")
            for field in ("id", "category", "title_fa", "question_fa", "method_fa",
                          "metric_fa", "priority", "status"):
                if not card.get(field):
                    errors.append("backlog card %s missing %s" % (cid, field))
            if cid in seen:
                errors.append("duplicate backlog card id: " + cid)
            seen.add(cid)
            if card.get("category") not in cats:
                errors.append("card %s has unknown category %s" % (cid, card.get("category")))
            if card.get("status") not in allowed_status:
                errors.append("card %s has invalid status %s" % (cid, card.get("status")))
            if card.get("priority") not in allowed_prio:
                errors.append("card %s has invalid priority %s" % (cid, card.get("priority")))
            if not isinstance(card.get("evidence"), list):
                errors.append("card %s evidence must be a list" % cid)
        passes.append("research backlog valid (%d cards, %d categories)" % (len(seen), len(cats)))

    # --- research notes (compact JSON, optional until first study) ---
    rdir = PROG / "research"
    if rdir.exists():
        notes = 0
        for rp in sorted(rdir.rglob("*.json")):
            if rp.name == "TEMPLATE.json":
                continue
            notes += 1
            rel = rp.relative_to(ROOT).as_posix()
            try:
                note = json.loads(rp.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append("research note invalid JSON: %s (%s)" % (rel, exc))
                continue
            if note.get("schema") != "cozy-rr-research/1":
                errors.append("research note schema mismatch: " + rel)
            if rp.stat().st_size > 100 * 1024:
                errors.append("research note too large (>100 KB): " + rel)
        passes.append("research notes valid (%d notes, policy/template present)" % notes)

    # --- variants ---
    vlist = load_variants()
    ids = [d.name for d, _ in vlist]
    all_ids = set(ids)
    if not vlist:
        errors.append("no variants found (expected 001-cozy-copy)")
    for d, v in vlist:
        rel = d.relative_to(ROOT).as_posix()
        if v is None:
            errors.append(rel + ": missing variant.json")
            continue
        if v.get("schema") != "new-aircraft-variant/1":
            errors.append(rel + ": schema mismatch")
        if v.get("id") != d.name:
            errors.append(rel + ": id != folder name")
        num = int(d.name[:3])
        parent = v.get("parent")
        if parent != "baseline":
            if parent not in all_ids:
                errors.append(rel + ": unknown parent " + str(parent))
            elif int(parent[:3]) >= num:
                errors.append(rel + ": parent must be an older variant or baseline")
        if v.get("status") not in VARIANT_STATUSES:
            errors.append(rel + ": invalid status " + str(v.get("status")))
        for field in ("title_fa", "hypothesis_fa"):
            if not isinstance(v.get(field), str) or not v.get(field).strip():
                errors.append(rel + ": missing " + field)
        if not isinstance(v.get("changes"), list):
            errors.append(rel + ": changes must be a list")
        if not isinstance(v.get("research_cards"), list):
            errors.append(rel + ": research_cards must be a list")
        m = v.get("metrics")
        if not isinstance(m, dict) or m.get("compare_to") != parent or "verdict" not in m:
            errors.append(rel + ": metrics must have compare_to=parent and verdict")
        if not (d / "README.md").exists():
            errors.append(rel + ": missing README.md")
    if vlist and not errors:
        passes.append("variants valid: " + ", ".join(ids))

    return finish(passes, errors)


def finish(passes, errors):
    for p in passes:
        print("PASS " + p)
    for e in errors:
        print("FAIL " + e)
    ok = not errors
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def cmd_status(_args):
    b = load(BASE / "baseline.json")
    r = load(PROG / "requirements.json")
    bl = load(PROG / "research_backlog.json")
    print("PROGRAM:", r["program_id"], "|", r["status"])
    print("BASELINE:", b["baseline_id"], "| commit", b["frozen_commit"], "| created", b["created"])
    print("TARGETS (%s):" % ("confirmed" if str(r.get("status", "")).startswith("confirmed") else "draft"))
    for o in r["objectives"]:
        print("  %-12s target: %-18s baseline: %s" % (o["id"], o["target"], o["baseline"]))
    counts = {}
    for c in bl["cards"]:
        counts[c["status"]] = counts.get(c["status"], 0) + 1
    print("BACKLOG:", len(bl["cards"]), "cards |", ", ".join("%s=%d" % (k, counts[k]) for k in sorted(counts)))
    print("VARIANTS:")
    for d, v in load_variants():
        if v:
            print("  %s | parent=%s | status=%s | decision=%s" %
                  (d.name, v.get("parent"), v.get("status"), v.get("decision")))
        else:
            print("  %s | MISSING variant.json" % d.name)
    return 0


def cmd_show_backlog(args):
    bl = load(PROG / "research_backlog.json")
    cat_names = {c["code"]: c["name_fa"] for c in bl["categories"]}
    for c in bl["cards"]:
        if args.status and c["status"] != args.status:
            continue
        if args.category and c["category"] != args.category:
            continue
        print("%-9s %-5s %-6s %-11s %s" % (c["id"], c["category"], c["priority"], c["status"], c["title_fa"]))
    return 0


def cmd_new_variant(args):
    slug = args.name.strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", slug).strip("-")
    if not slug or not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", slug):
        print("ERROR: --name must be an ASCII slug (a-z, 0-9, dashes)")
        return 1
    existing = variant_dirs()
    nums = [int(d.name[:3]) for d in existing]
    nxt = (max(nums) + 1) if nums else 1
    vid = "%03d-%s" % (nxt, slug)
    target = VARIANTS / vid
    if target.exists():
        print("ERROR: already exists:", target.relative_to(ROOT).as_posix())
        return 1

    parent = args.parent
    if parent is None:
        parent = existing[-1].name if existing else "baseline"
    if parent != "baseline":
        if parent not in [d.name for d in existing]:
            print("ERROR: unknown parent:", parent)
            return 1

    if parent == "baseline":
        hyp_default = "کپی دقیق مبنای COZY Mark IV؛ بدون تغییر."
    else:
        hyp_default = ""
    hyp = args.hypothesis if args.hypothesis is not None else hyp_default

    target.mkdir(parents=True)
    tv = json.loads((TEMPLATE / "variant.json").read_text(encoding="utf-8"))
    tv["id"] = vid
    tv["title_fa"] = args.title_fa or slug
    tv["parent"] = parent
    tv["created"] = date.today().isoformat()
    tv["hypothesis_fa"] = hyp
    tv["research_cards"] = list(args.card or [])
    tv.setdefault("metrics", {})
    tv["metrics"]["compare_to"] = parent
    raw = json.dumps(tv, ensure_ascii=False, indent=2) + "\n"
    if "{{" in raw:
        print("ERROR: unresolved template placeholder in variant.json")
        return 1
    (target / "variant.json").write_text(raw, encoding="utf-8")

    rd = (TEMPLATE / "README.md").read_text(encoding="utf-8")
    rd = (rd.replace("{{ID}}", vid).replace("{{TITLE_FA}}", tv["title_fa"])
            .replace("{{PARENT}}", parent).replace("{{DATE}}", tv["created"])
            .replace("{{HYPOTHESIS_FA}}", hyp or "(پر شود)"))
    (target / "README.md").write_text(rd, encoding="utf-8")

    print("created", target.relative_to(ROOT).as_posix())
    print("next: fill changes/metrics, register it in new_aircraft/variants/README.md, then run program.py check")
    return 0


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="Next-aircraft program tool")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").set_defaults(func=cmd_check)
    sub.add_parser("status").set_defaults(func=cmd_status)
    sb = sub.add_parser("show-backlog")
    sb.add_argument("--status", choices=["open", "in_progress", "done", "rejected"])
    sb.add_argument("--category")
    sb.set_defaults(func=cmd_show_backlog)
    nv = sub.add_parser("new-variant")
    nv.add_argument("--name", required=True)
    nv.add_argument("--title-fa", dest="title_fa")
    nv.add_argument("--parent")
    nv.add_argument("--hypothesis")
    nv.add_argument("--card", action="append", help="research card id (repeatable)")
    nv.set_defaults(func=cmd_new_variant)
    args = ap.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
