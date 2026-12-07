"""Offline tests for decisions that add code values to existing members
(decision.type: values), using #68 (BusSubmode schoolAndPublicServiceBus)
as the reference case.

Run from the repository root:
  python -m unittest discover -s .github/scripts/tests
"""
import os
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(os.path.dirname(SCRIPTS))
sys.path.insert(0, SCRIPTS)

import yaml  # noqa: E402

import draft_decision  # noqa: E402
import extend_allowed_values  # noqa: E402
import ontology_diff  # noqa: E402
import releases  # noqa: E402

PROFILE_TTL = '''nordic:Line a profile:ProfileClass ;
    profile:onClass netex:Line ;
    profile:scope profile:NP .
nordic:ServiceJourney a profile:ProfileClass ;
    profile:onClass netex:ServiceJourney ;
    profile:scope profile:NP .
entur:Line a profile:ProfileClass ;
    profile:onClass netex:Line ;
    profile:scope profile:Entur .
[] a profile:ProfileMember ;
    profile:memberOf nordic:Line ;
    profile:element "BusSubmode" ;
    profile:path "Line/TransportSubmode/BusSubmode" ;
    profile:cardinality "0..1" ;
    profile:allowedValues ( "localBus" "schoolBus" "unknown" ) ;
    nordic:provenance nordic:Baseline .
[] a profile:ProfileMember ;
    profile:memberOf nordic:ServiceJourney ;
    profile:element "BusSubmode" ;
    profile:path "ServiceJourney/TransportSubmode/BusSubmode" ;
    profile:cardinality "0..1" ;
    profile:allowedValues ( "localBus" "schoolBus" "unknown" ) ;
    profile:severity sh:Warning ;
    skos:definition "Transport submode"@en .
[] a profile:ProfileMember ;
    profile:memberOf nordic:ServiceJourney ;
    profile:element "PublicCode" ;
    profile:path "ServiceJourney/PublicCode" ;
    profile:cardinality "0..1" .
[] a profile:ProfileMember ;
    profile:memberOf entur:Line ;
    profile:element "BusSubmode" ;
    profile:path "Line/TransportSubmode/BusSubmode" ;
    profile:allowedValues ( "localBus" ) .
'''

SCHOOLBUS_PATHS = ["Line/TransportSubmode/BusSubmode", "ServiceJourney/TransportSubmode/BusSubmode"]


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as handle:
        return handle.read()


class ValueChangeDetection(unittest.TestCase):
    def setUp(self):
        self.members = ontology_diff.member_value_lists(PROFILE_TTL, "NP")
        xml = read(REPO, "proposals", "fixtures", "BusSubmode-schoolAndPublicServiceBus-example.xml")
        self.changes = ontology_diff.value_changes(ET.fromstring(xml), self.members)

    def test_reads_only_in_scope_members_with_a_list(self):
        self.assertEqual(sorted(m["path"] for m in self.members), SCHOOLBUS_PATHS)

    def test_schoolbus_example_gives_one_change_on_both_paths(self):
        # The ServiceJourney in the example uses schoolBus (already allowed),
        # but it shows the field in use, so the decision covers it too.
        self.assertEqual(len(self.changes), 1)
        change = self.changes[0]
        self.assertEqual(change["element"], "BusSubmode")
        self.assertEqual(change["values"], ["schoolAndPublicServiceBus"])
        self.assertEqual(change["paths"], SCHOOLBUS_PATHS)
        self.assertEqual(change["other_paths"], [])
        self.assertIn("schoolBus", change["existing"])
        self.assertEqual(sorted(change["allowed_by_path"]), SCHOOLBUS_PATHS)

    def test_paths_not_in_the_example_are_reported_not_covered(self):
        xml = (
            '<PublicationDelivery xmlns="http://www.netex.org.uk/netex"><Line>'
            "<TransportSubmode><BusSubmode>schoolAndPublicServiceBus</BusSubmode></TransportSubmode>"
            "</Line></PublicationDelivery>"
        )
        change = ontology_diff.value_changes(ET.fromstring(xml), self.members)[0]
        self.assertEqual(change["paths"], ["Line/TransportSubmode/BusSubmode"])
        self.assertEqual(change["other_paths"], ["ServiceJourney/TransportSubmode/BusSubmode"])

    def test_allowed_values_give_no_change(self):
        xml = (
            '<PublicationDelivery xmlns="http://www.netex.org.uk/netex"><Line>'
            "<TransportSubmode><BusSubmode>localBus</BusSubmode></TransportSubmode>"
            "</Line></PublicationDelivery>"
        )
        self.assertEqual(ontology_diff.value_changes(ET.fromstring(xml), self.members), [])


class ValueDecision(unittest.TestCase):
    def setUp(self):
        body = read(SCRIPTS, "test-fixtures", "schoolbus-values-body.txt").replace("\r\n", "\n")
        from issue_body import extract_section
        self.description = extract_section(body, "Description")
        self.candidate = {
            "kind": "new-value", "property": "BusSubmode", "paths": SCHOOLBUS_PATHS,
            "classes": ["Line", "ServiceJourney"], "values": ["schoolAndPublicServiceBus"],
            "existing": ["localBus", "schoolBus", "unknown"], "other_paths": [],
            "allowed_by_path": {path: ["localBus", "schoolBus", "unknown"] for path in SCHOOLBUS_PATHS},
        }

    def build(self):
        return draft_decision.build_decision(
            self.candidate, decision_id="NP-0001", issue_number=68,
            issue_title="BusSubmode schoolBus and schoolAndPublicServiceBus",
            issue_rationale=self.description, standard="netex",
        )

    def test_rule_in_is_the_resulting_list(self):
        rule = self.build()["decision"]["rule"]
        self.assertEqual(rule["in"], ["localBus", "schoolBus", "schoolAndPublicServiceBus", "unknown"])
        self.assertEqual(rule["addValues"], ["schoolAndPublicServiceBus"])

    def test_rule_in_stays_empty_when_paths_differ(self):
        self.candidate["allowed_by_path"][SCHOOLBUS_PATHS[1]] = ["localBus"]
        self.assertEqual(self.build()["decision"]["rule"]["in"], [])

    def test_decision_shape(self):
        decision = self.build()
        self.assertEqual(decision["profile"], "nordic-netex-profile")
        self.assertEqual(decision["decision"]["type"], "values")
        self.assertEqual(decision["subject"]["property"], "netex:BusSubmode")
        self.assertEqual(decision["subject"]["paths"], SCHOOLBUS_PATHS)
        self.assertEqual(decision["decision"]["rule"]["addValues"], ["schoolAndPublicServiceBus"])
        self.assertEqual(decision["scope"]["countries"], ["NO", "SE", "FI", "DK"])

    def test_definitions_come_from_the_description(self):
        definitions = self.build()["decision"]["rule"]["valueDefinitions"]
        self.assertEqual(sorted(definitions), ["schoolAndPublicServiceBus", "schoolBus"])
        self.assertTrue(definitions["schoolBus"].startswith("A local bus transporting pupils"))
        self.assertIn("not open to the general public", definitions["schoolBus"])
        self.assertNotIn("`", definitions["schoolBus"])

    def test_redefining_an_existing_value_is_a_semantic_minor_change(self):
        impact = self.build()["impact"]
        self.assertEqual(impact["versionBump"], "minor")
        self.assertFalse(impact["breakingChange"])
        self.assertTrue(impact["semanticChange"])

    def test_only_values_of_the_domain_are_defined(self):
        text = '**New definition for railReplacementBus:** "Not this one."'
        self.assertEqual(draft_decision.value_definitions(text, {"schoolBus"}), {})

    def test_yaml_round_trip_keeps_norway(self):
        dumped = yaml.safe_dump(self.build(), sort_keys=False, allow_unicode=True)
        self.assertEqual(yaml.safe_load(dumped)["scope"]["countries"][0], "NO")


class ReleaseAssignment(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        shutil.copytree(os.path.join(REPO, "releases"), os.path.join(self.root, "releases"))
        self.releases_dir = os.path.join(self.root, "releases")

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_decision_ships_in_the_planned_2_0_0(self):
        decision = {"scope": {}, "ccb": {}}
        path = releases.assign_release(decision, "nordic-netex-profile", self.releases_dir)
        self.assertTrue(path.endswith("2.0.0.yaml"))
        self.assertEqual(decision["profileVersion"], "1.6.0")
        self.assertEqual(decision["scope"]["profileLines"], [2])
        self.assertEqual(decision["ccb"]["decisionVersion"], "2.0.0")
        self.assertEqual(decision["ccb"]["effectiveFrom"], "2027-03-01")

    def test_adding_to_manifest_keeps_comments_and_is_idempotent(self):
        path = os.path.join(self.releases_dir, "nordic-netex-profile", "2.0.0.yaml")
        releases.add_decision_to_manifest(path, "NP-0001")
        releases.add_decision_to_manifest(path, "NP-0001")
        releases.add_decision_to_manifest(path, "NP-0002")
        text = read(path)
        self.assertIn("# First Nordic NeTEx Profile release for NeTEx 2.0", text)
        self.assertEqual(yaml.safe_load(text)["decisions"], ["NP-0001", "NP-0002"])

    def test_no_planned_release_leaves_version_empty(self):
        planned = os.path.join(self.releases_dir, "nordic-netex-profile", "2.0.0.yaml")
        os.remove(planned)
        decision = {"scope": {}, "ccb": {}}
        self.assertIsNone(releases.assign_release(decision, "nordic-netex-profile", self.releases_dir))
        self.assertEqual(decision["profileVersion"], "1.6.0")


class ExtendAllowedValues(unittest.TestCase):
    def extend(self, text=PROFILE_TTL, paths=SCHOOLBUS_PATHS):
        return extend_allowed_values.extend(text, paths, ["schoolAndPublicServiceBus"], "NP-0001")

    def test_value_goes_before_unknown_and_member_is_marked(self):
        updated = self.extend()
        self.assertEqual(updated.count('( "localBus" "schoolBus" "schoolAndPublicServiceBus" "unknown" )'), 2)
        self.assertEqual(updated.count('nordic:decision "NP-0001" .'), 2)
        self.assertIn('nordic:provenance nordic:Baseline ;\n    nordic:decision "NP-0001" .', updated)
        # The downstream (Entur) member with the same path is left alone.
        self.assertIn('profile:allowedValues ( "localBus" ) .', updated)

    def test_running_twice_changes_nothing(self):
        once = self.extend()
        self.assertEqual(self.extend(once), once)

    def test_member_without_a_list_is_refused(self):
        with self.assertRaises(ValueError):
            extend_allowed_values.extend(PROFILE_TTL, ["ServiceJourney/PublicCode"], ["x"], "NP-0001")

    def test_unknown_path_is_refused(self):
        with self.assertRaises(ValueError):
            self.extend(paths=["Line/Nope"])

    def test_matching_rule_in_is_accepted(self):
        expected = ["localBus", "schoolBus", "schoolAndPublicServiceBus", "unknown"]
        updated = extend_allowed_values.extend(
            PROFILE_TTL, SCHOOLBUS_PATHS, ["schoolAndPublicServiceBus"], "NP-0001", expected)
        self.assertEqual(updated, self.extend())

    def test_moved_baseline_is_refused(self):
        with self.assertRaises(ValueError):
            extend_allowed_values.extend(
                PROFILE_TTL, SCHOOLBUS_PATHS, ["schoolAndPublicServiceBus"], "NP-0001",
                ["schoolBus", "schoolAndPublicServiceBus", "unknown"])

    def test_resulting_members_are_still_parsed(self):
        members = ontology_diff.member_value_lists(self.extend(), "NP")
        self.assertTrue(all("schoolAndPublicServiceBus" in m["values"] for m in members))


if __name__ == "__main__":
    unittest.main()
