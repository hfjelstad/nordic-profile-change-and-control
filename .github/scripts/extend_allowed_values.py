"""Apply an accepted "values" decision to the profile's membership allowlist
(netex-nordic.ttl): add the decision's values to profile:allowedValues on
each member it names by profile:path, and mark the member with
nordic:decision "<ID>" so the change can be traced back.

The counterpart of insert_ttl_block.py for decisions that change existing
members instead of adding new ones. It never creates a member, and it never
adds profile:allowedValues to a member that has none: a member without a
list allows every value the XSD allows, so giving it a list would narrow it,
which is a different (major) decision.

Values go in before "unknown" when the list has it, so the fallback stays
last; otherwise they are appended. Running it twice changes nothing.

The generated shapes (netex-nordic-shapes.ttl) are not touched here; the
ontology repository's scripts/generate-shapes.py regenerates them from the
updated list, and refuses values the XSD does not allow.
"""
import re

_MEMBER = re.compile(r"\[\] a profile:ProfileMember ;[\s\S]*?\s\.[ \t]*\r?\n")
_ALLOWED = re.compile(r"profile:allowedValues\s*\(([^)]*)\)")


def extend_member(block: str, values: list, decision_id: str) -> str:
    match = _ALLOWED.search(block)
    current = re.findall(r'"([^"]*)"', match.group(1))
    new = [value for value in values if value not in current]
    if new:
        if "unknown" in current:
            at = current.index("unknown")
            updated = current[:at] + new + current[at:]
        else:
            updated = current + new
        listed = " ".join(f'"{value}"' for value in updated)
        block = block[:match.start()] + f"profile:allowedValues ( {listed} )" + block[match.end():]
    marker = f'nordic:decision "{decision_id}"'
    if marker not in block:
        # Add the marker as the statement's last predicate.
        block = re.sub(r"\s\.([ \t]*\r?\n)$", f" ;\n    {marker} .\\1", block, count=1)
    return block


def extend(baseline_text: str, paths: list, values: list, decision_id: str) -> str:
    remaining = list(paths)
    parts, last = [], 0
    for match in _MEMBER.finditer(baseline_text):
        block = match.group(0)
        path = re.search(r'profile:path\s+"([^"]*)"', block)
        if not path or path.group(1) not in remaining:
            continue
        # Only the shared profile's own nodes; a downstream member with the
        # same path is not this decision's to change.
        if not re.search(r"profile:memberOf\s+nordic:", block):
            continue
        if not _ALLOWED.search(block):
            raise ValueError(
                f"Member {path.group(1)} has no profile:allowedValues; adding a list would narrow it "
                "and needs a decision of its own."
            )
        remaining.remove(path.group(1))
        parts.append(baseline_text[last:match.start()])
        parts.append(extend_member(block, values, decision_id))
        last = match.end()
    if remaining:
        raise ValueError(f"No profile:ProfileMember with profile:path {', '.join(remaining)} in the profile.")
    parts.append(baseline_text[last:])
    return "".join(parts)


def extend_from_decision(baseline_text: str, decision: dict) -> str:
    return extend(
        baseline_text,
        decision["subject"]["paths"],
        decision["decision"]["rule"]["addValues"],
        decision["id"],
    )


if __name__ == "__main__":
    import argparse
    import sys

    import yaml

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline_file", help="Path to netex-nordic.ttl (holds the membership allowlist)")
    parser.add_argument("decision_file", help="Path to the accepted decision YAML (decision.type: values)")
    args = parser.parse_args()

    with open(args.baseline_file, encoding="utf-8") as handle:
        baseline_text = handle.read()
    with open(args.decision_file, encoding="utf-8") as handle:
        decision = yaml.safe_load(handle)

    try:
        updated = extend_from_decision(baseline_text, decision)
    except ValueError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)

    with open(args.baseline_file, "w", encoding="utf-8", newline="") as handle:
        handle.write(updated)
