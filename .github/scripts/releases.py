"""Profile release manifests under releases/<profile>/<version>.yaml
(docs/adr/0002): find the latest released version and the open planned
release of a profile line, and add an accepted decision to that release.

The accept workflow uses this to fill in a decision's version fields
mechanically: profileVersion (the released version it changes),
scope.profileLines, ccb.decisionVersion and ccb.effectiveFrom (from the
planned release it ships in).
"""
import glob
import os
import re

import yaml

RELEASES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "releases")


def version_key(version: str) -> tuple:
    return tuple(int(part) for part in str(version).split("."))


def load_manifests(profile: str, releases_dir: str = RELEASES_DIR) -> list:
    manifests = []
    for path in glob.glob(os.path.join(releases_dir, profile, "*.yaml")):
        with open(path, encoding="utf-8") as handle:
            manifests.append((path, yaml.safe_load(handle)))
    return sorted(manifests, key=lambda item: version_key(item[1]["version"]))


def current_line(manifests: list):
    """The highest major version with a manifest, released or planned."""
    return max((version_key(m["version"])[0] for _, m in manifests), default=None)


def latest_released(manifests: list):
    released = [m for _, m in manifests if m.get("status") == "released"]
    return released[-1] if released else None


def open_planned(manifests: list, line: int):
    """The lowest planned release on a major line: the next one to ship."""
    for path, manifest in manifests:
        if manifest.get("status") == "planned" and version_key(manifest["version"])[0] == line:
            return path, manifest
    return None, None


def assign_release(decision: dict, profile: str, releases_dir: str = RELEASES_DIR):
    """Fills the decision's version fields from the release manifests and
    returns the path of the planned manifest it ships in (None if there is no
    planned release on the line, which the caller reports instead of
    guessing a version)."""
    manifests = load_manifests(profile, releases_dir)
    line = current_line(manifests)
    if line is None:
        return None
    released = latest_released(manifests)
    decision["profileVersion"] = released["version"] if released else None
    decision.setdefault("scope", {})["profileLines"] = [line]
    path, planned = open_planned(manifests, line)
    if planned is None:
        return None
    decision["ccb"]["decisionVersion"] = planned["version"]
    effective = planned.get("effectiveFrom")
    decision["ccb"]["effectiveFrom"] = str(effective) if effective else None
    return path


def add_decision_to_manifest(path: str, decision_id: str) -> None:
    """Appends the decision ID to the manifest's decisions list. Edits the
    text rather than re-dumping the YAML, so the comments in the manifest
    stay."""
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    manifest = yaml.safe_load(text)
    ids = list(manifest.get("decisions") or [])
    if decision_id in ids:
        return
    ids.append(decision_id)
    block = "decisions:\n" + "".join(f"  - {item}\n" for item in ids)
    pattern = re.compile(r"^decisions:.*(?:\n|\Z)(?:[ \t]+-.*(?:\n|\Z))*", re.MULTILINE)
    if not pattern.search(text):
        raise ValueError(f"{path} has no decisions: key")
    text = pattern.sub(lambda _: block, text, count=1)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
