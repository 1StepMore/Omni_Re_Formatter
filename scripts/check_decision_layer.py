#!/usr/bin/env python3
"""Check that docs/rules/*.md is a *live* contract, not decoration.

A rule card is only worth the paper it is written on if every claim in it can be
falsified by a machine. This script fails when a rule:

  * is missing its H1-H5 classification (so nobody knows why it exists),
  * points at a file that does not exist,
  * points at a `path:line` past the end of that file (the line moved and the
    card was not updated - the most common way a card rots),
  * has no test evidence (a rule nobody tests is a wish), or
  * appears under "已删除 / 明确不做" without regression evidence.

Exit 0 = the card matches the tree. Run it in CI next to the tests it cites.

Usage:
    python scripts/check_decision_layer.py            # check
    python scripts/check_decision_layer.py --list     # print parsed rules
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RULES_DIR = REPO_ROOT / "docs" / "rules"

H_MARKER = re.compile(r"（(H[1-5])）")
RULE_HEADING = re.compile(r"^### (R\d+)\s*(.*)$")
DELETED_HEADING = re.compile(r"^##\s*已删除|^##\s*明确不做")
BACKTICK = re.compile(r"`([^`]+)`")
PATH_TOKEN = re.compile(
    r"^((?:src|tests|scripts|docs|\.agents|99-Tools)/[A-Za-z0-9_./-]+?)"
    r"(?::(\d+))?(?:::[A-Za-z0-9_.\[\]-]+)?$"
)


@dataclass
class Rule:
    rule_id: str
    title: str
    h_class: str | None = None
    code_refs: list[str] = field(default_factory=list)
    test_refs: list[str] = field(default_factory=list)
    deleted: bool = False
    line: int = 0


def parse_card(path: Path) -> list[Rule]:
    rules: list[Rule] = []
    current: Rule | None = None
    in_deleted = False

    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.rstrip()

        if DELETED_HEADING.search(line):
            in_deleted = True
            current = None
            continue

        heading = RULE_HEADING.match(line)
        if heading:
            current = Rule(
                rule_id=heading.group(1),
                title=heading.group(2).strip(),
                line=lineno,
                deleted=in_deleted,
            )
            marker = H_MARKER.search(heading.group(2))
            if marker:
                current.h_class = marker.group(1)
            rules.append(current)
            continue

        if current is None:
            continue

        lowered = line.lower()
        for token in BACKTICK.findall(line):
            token = token.strip()
            if not PATH_TOKEN.match(token):
                continue
            bucket = (
                current.test_refs
                if token.startswith(("tests/", "docs/")) or "::" in token
                else current.code_refs
            )
            if token not in bucket:
                bucket.append(token)

        # A bullet that names the field but shows no backticked path is a claim
        # with nothing behind it; record the intent so it can be reported.
        if "**测试**" in lowered and not current.test_refs:
            current.test_refs.append("")

    return rules


def check_ref(ref: str, errors: list[str], where: str) -> None:
    file_part, _, line_part = ref.partition("::")
    match = PATH_TOKEN.match(file_part)
    if not match:
        return
    rel, lineno = match.group(1), match.group(2)
    target = REPO_ROOT / rel
    if not target.exists():
        errors.append(f"{where}: missing file {rel}")
        return
    if lineno:
        total = len(target.read_text(encoding="utf-8", errors="ignore").splitlines())
        if int(lineno) > total:
            errors.append(
                f"{where}: {rel}:{lineno} is past end of file ({total} lines) - "
                f"the code moved and the card did not follow"
            )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true", help="print parsed rules")
    args = parser.parse_args()

    cards = sorted(RULES_DIR.glob("*.md"))
    if not cards:
        print(f"no rule cards under {RULES_DIR.relative_to(REPO_ROOT)}", file=sys.stderr)
        return 1

    errors: list[str] = []
    total_rules = 0

    for card in cards:
        rel_card = card.relative_to(REPO_ROOT)
        rules = parse_card(card)
        if not rules:
            errors.append(f"{rel_card}: no '### Rn' rule sections found")

        for rule in rules:
            total_rules += 1
            where = f"{rel_card}:{rule.line} {rule.rule_id}"

            if rule.h_class is None:
                errors.append(f"{where}: no H1-H5 marker - a rule without a class is a preference")

            for ref in rule.code_refs:
                check_ref(ref, errors, where)
            for ref in rule.test_refs:
                if not ref:
                    errors.append(f"{where}: has 测试 field but names no test file")
                    continue
                check_ref(ref, errors, where)

            if rule.deleted:
                if not rule.test_refs:
                    errors.append(
                        f"{where}: listed as deleted but carries no regression evidence"
                    )
            else:
                if not rule.code_refs:
                    errors.append(f"{where}: no 代码 location - where does this rule live?")
                if not rule.test_refs:
                    errors.append(f"{where}: no 测试 evidence - an untested rule is a wish")

            if args.list:
                print(
                    f"{rule.rule_id} [{rule.h_class or '??'}] {rule.title} "
                    f"code={len(rule.code_refs)} tests={len(rule.test_refs)}"
                )

    if errors:
        print(f"check FAILED ({len(errors)} problem(s), {total_rules} rule(s)):", file=sys.stderr)
        for problem in errors:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    print(f"check passed: {total_rules} rule(s) in {len(cards)} card(s), every claim resolves")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
