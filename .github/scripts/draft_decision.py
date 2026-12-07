"""Mechanically turn ontology_diff.candidate_subjects() into decision YAML
files under decisions/, with no free-text interpretation: every field either
comes straight off the XML DOM (class/property/path/cardinality/codes) or is
copied verbatim from the issue form fields (title/rationale/issue number).
This replaces an assistant reading the discussion and hand-writing YAML with
a repeatable, script-driven step.

Three kinds of candidate:
- new-element / new-attribute: a field added to a class (decision.type
  required/optional, one decision per field);
- new-value: code values added to fields that already exist (decision.type
  values, one decision per value domain such as BusSubmode, covering every
  path the example uses it on).

Version fields come from the release manifests (releases.py, docs/adr/0002):
the decision is added to the open planned release of the current profile
line, and the version bump is derived from what the decision changes.
"""
import datetime
import glob
import os
import re
import sys

import yaml

from ontology_diff import candidate_subjects
from extend_allowed_values import extended_values
from releases import add_decision_to_manifest, assign_release

DECISIONS_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "decisions")
PROFILE = "nordic-netex-profile"


def next_decision_id(prefix: str = "NP") -> str:
    numbers = [0]
    for path in glob.glob(os.path.join(DECISIONS_DIR, f"{prefix}-*.yaml")):
        match = re.match(rf"{prefix}-(\d+)", os.path.basename(path))
        if match:
            numbers.append(int(match.group(1)))
    return f"{prefix}-{max(numbers) + 1:04d}"


def cardinality_to_rule(cardinality: str) -> dict:
    lower, upper = cardinality.split("..")
    return {"minCount": int(lower), "maxCount": None if upper == "n" else int(upper)}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


# "**New definition for schoolBus:** "A local bus ..."" in the issue's
# Description. Matched only for values of the decision's own value domain, so
# a stray "definition for" elsewhere in the text cannot leak in.
_DEFINITION = re.compile(r'definition for\s+`?([A-Za-z][\w-]*)`?\s*\**\s*:\s*\**\s*["“]([^"”]+)["”]')


def value_definitions(description: str, allowed: set) -> dict:
    definitions = {}
    for value, text in _DEFINITION.findall(description or ""):
        if value in allowed:
            definitions[value] = text.replace("`", "").strip()
    return definitions


def empty_rule() -> dict:
    return {
        "minCount": None, "maxCount": None, "class": None, "datatype": None, "in": [],
        "condition": None, "codes": [], "timing": None, "reference": None,
        "addValues": [], "valueDefinitions": {},
    }


def base_decision(*, decision_id: str, issue_number: int, issue_title: str, issue_rationale: str, standard: str) -> dict:
    return {
        "id": decision_id,
        "title": issue_title,
        "status": "accepted",
        "standard": standard,
        "profile": PROFILE,
        "profileVersion": None,
        "subject": {
            "class": None, "property": None, "service": None, "message": None, "qname": None,
            "request": None, "delivery": None, "referenceTarget": None, "path": None,
        },
        "decision": {"type": None, "rule": empty_rule()},
        "rationale": issue_rationale or f"See issue #{issue_number} for the full discussion.",
        "scope": {"countries": ["NO", "SE", "FI", "DK"], "organisations": [], "profileLines": []},
        "evidence": [f"issue #{issue_number}"],
        "impact": {"breakingChange": False, "versionBump": None, "semanticChange": False, "affectedSystems": []},
        "ccb": {
            "proposedBy": None,
            "reviewers": [],
            # The accept label is the CCB's acceptance, so the day it is set is
            # the decision date. A reviewer can correct it in the PR.
            "decisionDate": datetime.date.today().isoformat(),
            "decisionVersion": None,
            "effectiveFrom": None,
            "issue": issue_number,
        },
        "links": {"issues": [issue_number], "relatedDecisions": [], "implementations": []},
    }


def build_decision(candidate: dict, **common) -> dict:
    decision = base_decision(**common)
    if candidate["kind"] == "new-value":
        return fill_value_decision(decision, candidate, common["issue_rationale"])
    rule = cardinality_to_rule(candidate["cardinality"])
    decision_type = "required" if rule["minCount"] >= 1 else "optional"
    decision["subject"].update({
        "class": f"netex:{candidate['class']}",
        "property": f"netex:{candidate['property']}",
        "qname": f"netex:{candidate['property']}/@{candidate['attribute']}" if candidate["kind"] == "new-attribute" else None,
        # Extends the template's subject shape with the structural path the
        # ttl generator needs; see the note in EX-0001 about this being a
        # first-generation / evolving part of the schema.
        "path": candidate["path"],
    })
    decision["decision"]["type"] = decision_type
    decision["decision"]["rule"].update({
        "minCount": rule["minCount"], "maxCount": rule["maxCount"], "codes": candidate.get("values", []),
    })
    # A new required member makes data without it invalid (docs/adr/0002).
    breaking = decision_type == "required"
    decision["impact"].update({"breakingChange": breaking, "versionBump": "major" if breaking else "minor"})
    return decision


def fill_value_decision(decision: dict, candidate: dict, description: str) -> dict:
    added = candidate["values"]
    existing = set(candidate.get("existing", []))
    definitions = value_definitions(description, set(added) | existing)
    decision["subject"].update({
        "property": f"netex:{candidate['property']}",
        # The value domain applies on every path the example uses it on.
        "paths": candidate["paths"],
    })
    decision["decision"]["type"] = "values"
    # rule.in is the complete list after the change, so the decision states
    # its outcome and publishing can check the baseline has not moved. Paths
    # whose current lists differ cannot share one rule.in; it stays empty.
    results = [extended_values(current, added) for current in candidate.get("allowed_by_path", {}).values()]
    allowed = results[0] if results and all(result == results[0] for result in results) else []
    decision["decision"]["rule"].update({"in": allowed, "addValues": added, "valueDefinitions": definitions})
    # Adding values keeps all valid data valid: minor. Redefining a value
    # that is already allowed changes what existing data means.
    decision["impact"].update({
        "breakingChange": False,
        "versionBump": "minor",
        "semanticChange": any(value in existing for value in definitions),
    })
    return decision


def decision_filename(decision_id: str, candidate: dict) -> str:
    if candidate["kind"] == "new-value":
        return f"{decision_id}-{slug(candidate['property'])}-values.yaml"
    return f"{decision_id}-{slug(candidate['class'])}-{slug(candidate['property'])}.yaml"


def write_decisions(xml_text: str, *, issue_number: int, issue_title: str, issue_rationale: str, standard: str):
    candidates, unresolved = candidate_subjects(xml_text)
    written = []
    for candidate in candidates:
        decision_id = next_decision_id()
        decision = build_decision(
            candidate, decision_id=decision_id, issue_number=issue_number,
            issue_title=issue_title, issue_rationale=issue_rationale, standard=standard,
        )
        manifest = assign_release(decision, PROFILE)
        if manifest:
            add_decision_to_manifest(manifest, decision_id)
        else:
            unresolved.append(
                f"{decision_id}: no planned release is open for {PROFILE}; "
                "ccb.decisionVersion is left empty (open one under releases/, docs/adr/0002)"
            )
        path = os.path.join(DECISIONS_DIR, decision_filename(decision_id, candidate))
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            yaml.safe_dump(decision, handle, sort_keys=False, allow_unicode=True, width=1000)
        written.append((decision_id, path, candidate, manifest))
    return written, unresolved


def describe(candidate: dict) -> str:
    if candidate["kind"] == "new-value":
        return f"{candidate['property']} += {', '.join(candidate['values'])} on {', '.join(candidate['paths'])}"
    suffix = f"/@{candidate['attribute']}" if candidate["kind"] == "new-attribute" else ""
    return f"{candidate['class']}.{candidate['property']}{suffix}"


if __name__ == "__main__":
    import argparse

    from issue_body import extract_section, get_xml_text

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("issue_number", type=int)
    parser.add_argument("issue_title")
    args = parser.parse_args()

    body = os.environ.get("ISSUE_BODY", "").replace("\r\n", "\n")
    _, xml_text = get_xml_text(body)
    if not xml_text:
        print("No XML file attached to this issue; nothing to derive a decision from.", file=sys.stderr)
        raise SystemExit(1)

    rationale = extract_section(body, "Description")
    from standards import detect_standard
    standard = detect_standard(xml_text) or "netex"

    written, unresolved = write_decisions(
        xml_text, issue_number=args.issue_number, issue_title=args.issue_title,
        issue_rationale=rationale, standard=standard,
    )

    for decision_id, path, candidate, manifest in written:
        release = f" -> release {os.path.splitext(os.path.basename(manifest))[0]}" if manifest else ""
        print(f"Wrote {path} ({decision_id}): {describe(candidate)}{release}")
    for reason in unresolved:
        print(f"Could not auto-derive a decision: {reason}", file=sys.stderr)

    if not written:
        print("No candidates could be mechanically derived from this issue's XML.", file=sys.stderr)
        raise SystemExit(1)
