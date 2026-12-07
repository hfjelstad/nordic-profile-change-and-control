"""Compare element names used in a submitted XML example against the
current Nordic SIRI or NeTEx ontology sources.

This is a purely mechanical, structural comparison: it lists which element
names are already accepted, which are declared but out of scope, which are
not found at all, and (NeTEx) which code values are used that a member's
profile:allowedValues does not list. It does NOT decide whether an unmatched element should
be accepted; that remains a CCB decision.

The NeTEx profile (netex-nordic.ttl) uses Nordic-owned profile nodes
(nordic:X a profile:ProfileClass ; profile:onClass netex:X ; profile:scope
profile:NP, with fields as profile:ProfileMember / profile:memberOf nordic:X);
downstream profiles such as Entur's use the same vocabulary with their own
nodes. The SIRI baseline still uses the older siri:X nordic:inProfile
profile:X convention with nordic:onClass field blocks. Which parser is used
is selected per standard by standards.STANDARDS[...]["baseline_format"].
"""
import re
import urllib.request
import xml.etree.ElementTree as ET

from standards import STANDARDS, detect_standard

# Generic NeTEx/SIRI envelope attributes every versioned entity or Ref
# element carries (id/version/ref/lifecycle bookkeeping), plus `lang`, which
# is baked into the base MultilingualString type used by every free-text
# element (Name, Description, ShortName, Text, ...), and `schemaLocation`,
# the standard xsi:schemaLocation hint on the PublicationDelivery/Siri root
# element (XML Schema instance boilerplate, not part of either type system's
# own content model). None of these are a Nordic-specific choice, which is
# why the baseline never bothers documenting them per class either (confirmed
# empirically: id/ref/version/order are the only attributes the baseline
# documents at all, ~50-57 times each).
GENERIC_ATTRIBUTES = {
    "id", "version", "ref", "created", "changed", "modification",
    "order", "status", "lang", "schemaLocation",
}


def fetch(url: str) -> str:
    with urllib.request.urlopen(url, timeout=15) as response:
        return response.read().decode("utf-8", errors="replace")


def local_element_names(root) -> set:
    names = set()
    for element in root.iter():
        tag = element.tag
        local = tag.split("}")[-1] if "}" in tag else tag
        names.add(local)
    return names


def baseline_profile_map(baseline_text: str, prefix: str, in_scope_profile: str) -> dict:
    """Legacy format (SIRI): maps a local element/class name to the profile
    scope it is declared under, e.g. "NordicSIRI". Prefers the in-scope
    profile if a name is declared more than once under different scopes."""
    mapping = {}
    pattern = re.compile(rf"{prefix}:([A-Za-z][\w-]*)\s+nordic:inProfile\s+profile:([A-Za-z][\w-]*)")
    for match in pattern.finditer(baseline_text):
        name, profile = match.group(1), match.group(2)
        if name not in mapping or profile == in_scope_profile:
            mapping[name] = profile
    return mapping


def _field_element_names(raw_element_value: str):
    """A nordic:element value can be a bare name ("Name"), an attribute
    ("@id"), or a slash-separated path ("Foo/Bar/@id"). Only the plain
    element name segments are relevant here, since they are what is
    compared against XML tag names, not attributes or full paths."""
    names = set()
    for segment in raw_element_value.split("/"):
        segment = segment.strip()
        if segment and not segment.startswith("@"):
            names.add(segment)
    return names


def field_profile_map(baseline_text: str, prefix: str, in_scope_profile: str, class_profiles: dict) -> dict:
    """Legacy format (SIRI): maps element names that only appear nested
    inside a class's nordic:ProfileMember block (e.g. "AccessibilityAssessment" as a field of
    Quay) to that owning class's profile scope. Most of the baseline's
    content lives at this nested level, not as its own top-level class
    declaration, so this is needed in addition to baseline_profile_map."""
    mapping = {}
    pattern = re.compile(
        rf"nordic:onClass\s+{prefix}:([A-Za-z][\w-]*)\s*;[\s\S]*?nordic:element\s+\"([^\"]*)\""
    )
    for match in pattern.finditer(baseline_text):
        class_name, raw_element = match.group(1), match.group(2)
        profile = class_profiles.get(class_name)
        if profile is None:
            continue
        for name in _field_element_names(raw_element):
            if name not in mapping or profile == in_scope_profile:
                mapping[name] = profile
    return mapping


# One "subject a profile:ProfileClass|ProfileMember ; ... ." statement; a
# statement ends with " ." at the end of a line (literals like "0..1" never do).
_PROFILE_STATEMENT = re.compile(
    r"^(\[\]|[A-Za-z][\w-]*:[A-Za-z][\w-]*)\s+a\s+profile:(ProfileClass|ProfileMember)\s*;([\s\S]*?)\s\.[ \t]*\r?$",
    re.MULTILINE,
)


def profile_node_maps(baseline_text: str, prefix: str, in_scope_profile: str):
    """Profile-node format (NeTEx): returns (class_profiles, field_profiles),
    the same two maps baseline_profile_map/field_profile_map produce for the
    legacy format. Classes are read from profile-owned nodes
    (nordic:X profile:onClass netex:X ; profile:scope profile:S), fields from
    profile:ProfileMember blocks via profile:memberOf, each field taking the
    scope of the node it belongs to."""
    node_class, node_scope, class_profiles, members = {}, {}, {}, []
    for match in _PROFILE_STATEMENT.finditer(baseline_text):
        subject, kind, body = match.groups()
        if kind == "ProfileClass":
            on_class = re.search(rf"profile:onClass\s+{prefix}:([A-Za-z][\w-]*)", body)
            scope = re.search(r"profile:scope\s+profile:([A-Za-z][\w-]*)", body)
            if not (on_class and scope):
                continue
            name, profile = on_class.group(1), scope.group(1)
            node_class[subject], node_scope[subject] = name, profile
            if name not in class_profiles or profile == in_scope_profile:
                class_profiles[name] = profile
        else:
            owner = re.search(r"profile:memberOf\s+([A-Za-z][\w-]*:[A-Za-z][\w-]*)", body)
            element = re.search(r'profile:element\s+"([^"]*)"', body)
            if owner and element:
                members.append((owner.group(1), element.group(1)))

    field_profiles = {}
    for owner, raw_element in members:
        profile = node_scope.get(owner)
        if profile is None:
            continue
        for name in _field_element_names(raw_element):
            if name not in field_profiles or profile == in_scope_profile:
                field_profiles[name] = profile
    return class_profiles, field_profiles


def baseline_profile_maps(baseline_text: str, config: dict):
    """(class_profiles, field_profiles) for a standard, using the parser
    matching its baseline_format."""
    prefix, in_scope_profile = config["ontology_prefix"], config["in_scope_profile"]
    if config.get("baseline_format") == "profile-nodes":
        return profile_node_maps(baseline_text, prefix, in_scope_profile)
    class_profiles = baseline_profile_map(baseline_text, prefix, in_scope_profile)
    return class_profiles, field_profile_map(baseline_text, prefix, in_scope_profile, class_profiles)


def downstream_profile_maps(config: dict) -> dict:
    """Class and field names declared only by downstream profiles (e.g.
    Entur), mapped to their scope. Best effort: an unreachable downstream
    source is skipped rather than failing the whole comparison."""
    mapping = {}
    for url in config.get("downstream_urls", []):
        try:
            text = fetch(url)
        except Exception:
            continue
        class_profiles, field_profiles = profile_node_maps(text, config["ontology_prefix"], config["in_scope_profile"])
        for name, profile in {**field_profiles, **class_profiles}.items():
            mapping.setdefault(name, profile)
    return mapping


def member_value_lists(baseline_text: str, in_scope_profile: str) -> list:
    """Profile-node format (NeTEx): every in-scope profile:ProfileMember that
    restricts its values with profile:allowedValues (ADR 0003 in the ontology
    repository), as {"class", "element", "path", "values"}. Only members on
    nodes of the in-scope profile count: a downstream list says nothing about
    what the shared profile allows."""
    node_scope, members = {}, []
    for match in _PROFILE_STATEMENT.finditer(baseline_text):
        subject, kind, body = match.groups()
        if kind == "ProfileClass":
            scope = re.search(r"profile:scope\s+profile:([A-Za-z][\w-]*)", body)
            if scope:
                node_scope[subject] = scope.group(1)
            continue
        owner = re.search(r"profile:memberOf\s+([A-Za-z][\w-]*:[A-Za-z][\w-]*)", body)
        path = re.search(r'profile:path\s+"([^"]*)"', body)
        allowed = re.search(r"profile:allowedValues\s*\(([^)]*)\)", body)
        if owner and path and allowed:
            members.append((owner.group(1), path.group(1), re.findall(r'"([^"]*)"', allowed.group(1))))
    result = []
    for owner, path, values in members:
        if node_scope.get(owner) != in_scope_profile:
            continue
        segments = path.split("/")
        if segments[-1].startswith("@"):
            continue  # attribute values are not compared yet
        result.append({"class": segments[0], "element": segments[-1], "path": path, "values": values})
    return result


def value_changes(root, members: list) -> list:
    """Code values used in the document that an in-scope member's
    profile:allowedValues does not list. A leaf element matches a member when
    the member's path is the tail of the element's ancestor chain, e.g.
    Line/TransportSubmode/BusSubmode. Values are split on whitespace, so
    list-typed fields (BookingMethods) are compared token by token.

    One entry per element name (the value domain, e.g. BusSubmode). It covers
    every path where the example uses that field, also where it carries an
    already allowed value there (a ServiceJourney overriding its Line's
    submode with schoolBus still shows the field in use). Members with the
    same element that lack the value but do not appear in the example are
    listed as "other_paths": the decision covers only what the example shows,
    and a reviewer can see what it leaves out."""
    if not members:
        return []
    parent_map = build_parent_map(root)
    found = {}
    for element in root.iter():
        if len(element) or not (element.text or "").strip():
            continue
        chain, node = [], element
        while node is not None:
            chain.append(local_name(node.tag))
            node = parent_map.get(node)
        chain.reverse()
        tokens = element.text.split()
        for member in members:
            segments = member["path"].split("/")
            if chain[-len(segments):] != segments:
                continue
            entry = found.setdefault(member["element"], {"paths": {}, "values": set()})
            entry["paths"][member["path"]] = member
            entry["values"].update(token for token in tokens if token not in member["values"])
    changes = []
    for element_name, entry in found.items():
        if not entry["values"]:
            continue
        values = sorted(entry["values"])
        used = {path: m for path, m in entry["paths"].items() if any(v not in m["values"] for v in values)}
        other = sorted(
            m["path"] for m in members
            if m["element"] == element_name and m["path"] not in used
            and any(v not in m["values"] for v in values)
        )
        changes.append({
            "element": element_name,
            "values": values,
            "paths": sorted(used),
            "classes": sorted({m["class"] for m in used.values()}),
            # Allowed values today on the paths the example uses, so a
            # definition of an existing value can be told from a new one.
            "existing": sorted(set().union(*(m["values"] for m in used.values()))),
            # The same, per path and in the profile's own order, so the
            # decision can state the resulting list (rule.in).
            "allowed_by_path": {path: list(m["values"]) for path, m in sorted(used.items())},
            "other_paths": other,
        })
    return sorted(changes, key=lambda change: change["element"])


def model_known_names(model_text: str, prefix: str) -> set:
    """Names documented anywhere in the curated Nordic structural model file
    (frame containment via nordic:contains/containedIn between profile nodes,
    and leaf property names via nordic:hasElement/nordic:property blocks for
    SIRI). This is a separate curated overlay, distinct from the
    baseline/profile files, so a name only appearing here is still "known",
    just not a baseline decision. Only PascalCase names count: with the
    nordic: prefix, lowerCamelCase names are vocabulary predicates
    (contains, containedIn), not classes."""
    names = {match.group(1) for match in re.finditer(rf"{prefix}:([A-Z][\w-]*)", model_text)}
    names.update(match.group(1) for match in re.finditer(r'nordic:property\s+"([^"]+)"', model_text))
    return names


def profile_status_map(profile_text: str, prefix: str) -> dict:
    statuses = {}
    pattern = re.compile(
        rf"(?:nordic|{prefix}):([A-Za-z_][\w-]*)\s+a\s+(?:(?:nordic|{prefix}):(?:Service|DataSource)|owl:Class)\s*;"
        r"([\s\S]*?)(?=\n(?:nordic|" + prefix + r"):[A-Za-z_][\w-]*\s+a\s+|\Z)"
    )
    for match in pattern.finditer(profile_text):
        name = match.group(1)
        block = match.group(2)
        status_match = re.search(r'(?:profile|nordic):status\s+"([^"]+)"', block)
        statuses[name] = status_match.group(1) if status_match else "in-scope"
    return statuses


def structural_wrapper_names(root) -> set:
    """Lowercase-first element names that are pure XML structure rather than
    profile content. NeTEx/SIRI consistently use lowerCamelCase only for two
    things: collection wrappers (e.g. "quays", "privateCodes", "stopPlaces")
    that hold nothing but repeated PascalCase object elements, and scalar
    leaf properties (e.g. "isAvailable") that hold text and no children. A
    name only counts as a wrapper here if every occurrence in this document
    has at least one child element, all of those children are PascalCase,
    and the wrapper itself carries no text of its own — this holds regardless
    of whether that particular wrapper/child pairing has ever been seen in
    the baseline before, so a proposal that puts an already-accepted class
    (e.g. StopPlace, PrivateCode) inside a new wrapper doesn't wrongly flag
    the wrapper name itself as unmatched content."""
    info = {}
    for element in root.iter():
        tag = element.tag
        local = tag.split("}")[-1] if "}" in tag else tag
        if not local[:1].islower():
            continue
        children = list(element)
        child_locals = [c.tag.split("}")[-1] if "}" in c.tag else c.tag for c in children]
        entry = info.setdefault(local, {"has_children": False, "all_upper": True, "has_text": False})
        if children:
            entry["has_children"] = True
        if any(not child[:1].isupper() for child in child_locals):
            entry["all_upper"] = False
        if (element.text or "").strip():
            entry["has_text"] = True
    return {
        name for name, entry in info.items()
        if entry["has_children"] and entry["all_upper"] and not entry["has_text"]
    }


def xml_attribute_paths(root) -> set:
    """Non-generic "Element/@attribute" pairs actually used in the submitted
    XML, e.g. "PrivateCode/@type". The baseline only ever documents the
    generic id/ref/version/order attributes, never anything content-specific,
    so there is nothing meaningful to diff attributes against; this is
    reported as-is rather than framed as a baseline comparison. A wrapper
    filtered out of the element comparison can still carry an attribute on
    its content element that is the real substance of a proposal (e.g. a new
    `type` letting PrivateCode repeat with different meanings inside
    "privateCodes"), so this is checked independently of
    structural_wrapper_names."""
    paths = set()
    for element in root.iter():
        tag = element.tag
        local = tag.split("}")[-1] if "}" in tag else tag
        for attr_name in element.attrib:
            attr_local = attr_name.split("}")[-1] if "}" in attr_name else attr_name
            if attr_local not in GENERIC_ATTRIBUTES:
                paths.add(f"{local}/@{attr_local}")
    return paths


def classify(xml_names: set, baseline_profiles: dict, status_map: dict, in_scope_profile: str):
    in_scope, other_profile, other_status, unmatched = [], [], [], []
    for name in sorted(xml_names):
        if name in baseline_profiles:
            profile = baseline_profiles[name]
            (in_scope if profile == in_scope_profile else other_profile).append((name, profile))
        elif name in status_map:
            other_status.append((name, status_map[name]))
        else:
            unmatched.append(name)
    return in_scope, other_profile, other_status, unmatched


def build_parent_map(root) -> dict:
    return {child: parent for parent in root.iter() for child in parent}


def local_name(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def nearest_known_class(element, parent_map: dict, known_names: set):
    """Walks up from an element to the nearest ancestor whose tag is already
    a known class/field name (in the baseline or the structural model), so a
    new attribute or element can be anchored to a concrete subject.class
    without a human having to say which class it belongs to."""
    node = parent_map.get(element)
    while node is not None:
        name = local_name(node.tag)
        if name in known_names:
            return name, node
        node = parent_map.get(node)
    return None, None


def path_from_class(element, class_node, parent_map: dict) -> str:
    segments = [local_name(element.tag)]
    node = parent_map.get(element)
    while node is not None:
        segments.append(local_name(node.tag))
        if node is class_node:
            break
        node = parent_map.get(node)
    return "/".join(reversed(segments))


def cardinality_for(element, parent_map: dict, wrapper_names: set) -> str:
    parent = parent_map.get(element)
    if parent is not None and local_name(parent.tag) in wrapper_names:
        return "0..n"
    return "0..1"


def compute_diff(xml_text: str) -> dict:
    """Everything build_report() needs, factored out so a second consumer
    (candidate_subjects) can derive mechanical decision-file candidates from
    the same parsed data without re-implementing the ontology lookups."""
    standard = detect_standard(xml_text)
    if standard is None:
        return {}
    config = STANDARDS[standard]

    root = ET.fromstring(xml_text)
    names = local_element_names(root)
    wrapper_names = structural_wrapper_names(root)
    baseline_text = fetch(config["baseline_url"])
    class_profiles, field_profiles = baseline_profile_maps(baseline_text, config)
    baseline_profiles = {**downstream_profile_maps(config), **field_profiles, **class_profiles}
    status_map = profile_status_map(fetch(config["profile_url"]), config["ontology_prefix"])
    model_prefix = config.get("model_prefix", config["ontology_prefix"])
    model_names = model_known_names(fetch(config["model_url"]), model_prefix) if config.get("model_url") else set()

    content_names = names - wrapper_names
    attribute_paths = sorted(xml_attribute_paths(root))
    in_scope, other_profile, other_status, unmatched = classify(
        content_names, baseline_profiles, status_map, config["in_scope_profile"]
    )
    documented_elsewhere = sorted(name for name in unmatched if name in model_names)
    unmatched = [name for name in unmatched if name not in model_names]
    members = (
        member_value_lists(baseline_text, config["in_scope_profile"])
        if config.get("baseline_format") == "profile-nodes" else []
    )

    return {
        "config": config, "root": root, "names": names, "wrapper_names": wrapper_names,
        "baseline_profiles": baseline_profiles, "model_names": model_names,
        "attribute_paths": attribute_paths, "in_scope": in_scope, "other_profile": other_profile,
        "other_status": other_status, "unmatched": unmatched, "documented_elsewhere": documented_elsewhere,
        "value_changes": value_changes(root, members),
    }


def candidate_subjects(xml_text: str):
    """Mechanically derived decision-file candidates: one per genuinely new
    element or new attribute, each anchored to the nearest already-known
    ancestor class with a path and cardinality read straight off the XML
    DOM. No free-text interpretation involved - anything that cannot be
    anchored this way (no known ancestor class in the document) is returned
    separately as "needs manual subject" rather than guessed at."""
    try:
        diff = compute_diff(xml_text)
    except Exception as error:  # network failure or unexpected ontology format
        return [], [f"could not compute the ontology diff ({error})"]
    if not diff:
        return [], []

    root = diff["root"]
    parent_map = build_parent_map(root)
    # Anchor only to names the shared profile itself knows: a Nordic decision
    # cannot hang a field on a class that exists only in a downstream profile.
    in_scope_profile = diff["config"]["in_scope_profile"]
    known_names = {
        name for name, profile in diff["baseline_profiles"].items() if profile == in_scope_profile
    } | diff["model_names"]
    # From the shared profile's point of view, a name that only a downstream
    # profile declares is just as new as one nobody declares.
    new_names = set(diff["unmatched"]) | {name for name, _ in diff["other_profile"]}

    candidates, unresolved = [], []

    for element in root.iter():
        name = local_name(element.tag)
        if name in new_names:
            class_name, class_node = nearest_known_class(element, parent_map, known_names)
            if class_node is None:
                unresolved.append(f"element `{name}` has no known ancestor class in this document")
                continue
            candidates.append({
                "kind": "new-element",
                "class": class_name,
                "property": name,
                "path": path_from_class(element, class_node, parent_map),
                "cardinality": cardinality_for(element, parent_map, diff["wrapper_names"]),
            })
        for attr_name in element.attrib:
            path = f"{name}/@{attr_name}"
            if path not in diff["attribute_paths"]:
                continue
            class_name, class_node = nearest_known_class(element, parent_map, known_names)
            if class_node is None:
                unresolved.append(f"attribute `{path}` has no known ancestor class in this document")
                continue
            candidates.append({
                "kind": "new-attribute",
                "class": class_name,
                "property": name,
                "attribute": attr_name,
                "path": path_from_class(element, class_node, parent_map),
                "cardinality": cardinality_for(element, parent_map, diff["wrapper_names"]),
                # The actual values seen for this attribute in the document,
                # e.g. "uicCode" - read off the XML, not guessed at, so
                # decision.rule.codes can be filled in mechanically too.
                "values": {element.attrib[attr_name]},
            })

    # Each attribute is only worth one candidate even if it repeats on several
    # sibling elements (e.g. the same @type on ten PrivateCode instances);
    # merge their observed values instead of just keeping the first one seen.
    merged = {}
    order = []
    for candidate in candidates:
        key = (candidate["kind"], candidate["class"], candidate["property"], candidate.get("attribute"))
        if key not in merged:
            merged[key] = candidate
            order.append(key)
        elif "values" in candidate:
            merged[key]["values"] |= candidate["values"]
    deduped = [merged[key] for key in order]
    for candidate in deduped:
        if "values" in candidate:
            candidate["values"] = sorted(candidate["values"])
    # A new code value on a member that already exists: one candidate per
    # value domain (element name), covering every path the example uses it on.
    for change in diff.get("value_changes", []):
        deduped.append({
            "kind": "new-value",
            "property": change["element"],
            "paths": change["paths"],
            "classes": change["classes"],
            "values": change["values"],
            "existing": change["existing"],
            "allowed_by_path": change["allowed_by_path"],
            "other_paths": change["other_paths"],
        })
    return deduped, unresolved


def build_report(xml_text: str) -> str:
    standard = detect_standard(xml_text)
    if standard is None:
        return ""
    config = STANDARDS[standard]

    try:
        diff = compute_diff(xml_text)
    except Exception as error:  # network failure or unexpected ontology format
        return (
            f"\n## Elements used vs. the current {config['ontology_label']} profile\n\n"
            f"Could not compare against the ontology sources ({error}). "
            "This is best-effort enrichment, not a required check.\n"
        )

    names = diff["names"]
    wrapper_names = diff["wrapper_names"]
    attribute_paths = diff["attribute_paths"]
    in_scope = diff["in_scope"]
    other_profile = diff["other_profile"]
    other_status = diff["other_status"]
    unmatched = diff["unmatched"]
    documented_elsewhere = diff["documented_elsewhere"]

    lines = ["", f"## Elements used vs. the current {config['ontology_label']} profile", ""]
    lines.append(f"Found {len(names)} distinct element names in the example.")

    # What actually needs a human's attention goes first, in full view: new
    # elements, new attributes, and anything declared but out of scope. The
    # much longer "this already matches" lists are pure noise for a reviewer
    # trying to see what's being proposed, so those go in collapsed <details>
    # blocks below instead of competing for the same space.
    if unmatched:
        lines.append("")
        lines.append(
            "Not found as a named object in either ontology source. This is likely a "
            "genuinely new element this proposal introduces:"
        )
        lines.append(", ".join(f"`{name}`" for name in unmatched))

    if attribute_paths:
        lines.append("")
        lines.append(
            "Non-generic attributes used in the example (id/version/ref/order/created/"
            "changed/modification/status/lang/schemaLocation omitted as boilerplate baked "
            "into the base NeTEx/SIRI type system rather than a Nordic profile choice). The "
            "baseline rarely documents attributes beyond those, so this is informational "
            "rather than a baseline comparison — an attribute here can be the actual "
            "substance of a proposal (e.g. a type distinguishing repeated codes):"
        )
        lines.append(", ".join(f"`{path}`" for path in attribute_paths))

    value_changes_found = diff.get("value_changes", [])
    if value_changes_found:
        lines.append("")
        lines.append(
            "New code values: used in the example, but not in the profile's allowed values "
            "(`profile:allowedValues`) for that field:"
        )
        for change in value_changes_found:
            values = ", ".join(f"`{value}`" for value in change["values"])
            paths = ", ".join(f"`{path}`" for path in change["paths"])
            lines.append(f"- {values} for `{change['element']}` on {paths}")
            if change["other_paths"]:
                others = ", ".join(f"`{path}`" for path in change["other_paths"])
                lines.append(
                    f"  - Not in the example, so not covered: {others} also uses `{change['element']}` "
                    "without these values."
                )

    if other_status:
        lines.append("")
        lines.append("Declared in the ontology, but not in-scope (needs a decision either way):")
        lines.append(", ".join(f"`{name}` ({status})" for name, status in other_status))

    if other_profile:
        lines.append("")
        lines.append(
            f"Declared only under a different profile scope, not in the shared {config['ontology_label']} "
            "profile (needs a decision before it can be accepted):"
        )
        lines.append(", ".join(f"`{name}` ({profile})" for name, profile in other_profile))

    if not (unmatched or attribute_paths or other_status or other_profile or value_changes_found):
        lines.append("")
        lines.append(
            "Nothing new: every element name here is already accepted into the baseline, "
            "and every code value is allowed."
        )

    if in_scope:
        lines.append("")
        lines.append(f"<details><summary>{len(in_scope)} elements already accepted into the shared {config['ontology_label']} baseline (click to expand)</summary>")
        lines.append("")
        lines.append(", ".join(f"`{name}`" for name, _ in in_scope))
        lines.append("")
        lines.append("</details>")

    if documented_elsewhere:
        lines.append("")
        lines.append(f"<details><summary>{len(documented_elsewhere)} elements documented in the Nordic structural model, frame containment/navigation only (click to expand)</summary>")
        lines.append("")
        lines.append(", ".join(f"`{name}`" for name in documented_elsewhere))
        lines.append("")
        lines.append("</details>")

    if wrapper_names:
        lines.append("")
        lines.append(f"<details><summary>{len(wrapper_names)} lowercase-first collection wrapper elements excluded as XML structure (click to expand)</summary>")
        lines.append("")
        lines.append(", ".join(f"`{name}`" for name in sorted(wrapper_names)))
        lines.append("")
        lines.append("</details>")

    lines.append("")
    lines.append(
        "This is a mechanical comparison only. It does not decide whether an unmatched or "
        "non-in-scope element should be accepted; that remains a CCB decision."
    )
    return "\n".join(lines)
