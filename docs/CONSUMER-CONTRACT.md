# Consumer contract

This document defines the minimum information an accepted CCB decision must provide before a technical repository can consume it automatically.

The issue form is for discussion. The decision file is the normative input. Free-text discussion must not be required to generate a rule.

## Required decision fields

| Field | Purpose |
|---|---|
| `id` | Stable identifier, for example `NP-0001` or `SIRI-0001` |
| `standard` | `netex`, `siri`, `both` or `package` |
| `profile` | Target profile identifier |
| `profileVersion` | Released profile version the decision changes, e.g. `1.6.0` |
| `status` | Only `accepted` or `implemented` is consumable as a normative rule |
| `subject` | Exact target in the source standard |
| `decision.type` | `required`, `optional`, `excluded`, `conditional`, `national` or `informative` |
| `decision.rule` | Machine-readable constraint or structural rule |
| `scope` | Countries, services, messages, frames or package context |
| `ccb.decisionVersion` | Profile release the decision ships in, e.g. `2.0.0` (listed in `releases/`) |
| `ccb.effectiveFrom` | Date (ISO) from which data may follow the decision |
| `impact.breakingChange` | `true` when data that was valid can become invalid (exactly when `impact.versionBump` is `major`). A change of meaning without a change of validity is `impact.semanticChange`, not breaking |
| `impact.versionBump` | `major`, `minor` or `patch`: the bump this decision would cause on its own within its profile line, by the rules in [ADR-0002](adr/0002-version-the-profile-and-release-from-decisions.adoc). It is not the step from `profileVersion` to `ccb.decisionVersion`: a release takes the largest bump among its decisions, or major when the NeTEx XSD baseline changes (1.6.0 → 2.0.0 is major because of NeTEx 2.0, while #68 on its own is minor) |

## NeTEx target

The target must use the generated ontology names, not display labels:

```yaml
subject:
  class: netex:StopPlace
  property: netex:parentSiteRef
```

The consumer needs the exact generated property URI or a stable QName. A human label such as `ParentSiteRef` is not sufficient.

`subject.class` always names the CEN class (`netex:X`). The consumer never writes profile statements onto that class: a statement may only sit on a `netex:` class if it is true of NeTEx regardless of any profile. Instead, the decision is projected onto the Nordic-owned profile node for that class (`nordic:X a profile:ProfileClass ; profile:onClass netex:X`) in the membership allowlist in `netex-nordic.ttl`. For example, a new field becomes:

```turtle
[] a profile:ProfileMember ;
    profile:memberOf nordic:StopPlace ;
    profile:element "PrivateCode" ;
    profile:path "StopPlace/privateCodes/PrivateCode" ;
    profile:cardinality "0..n" ;
    nordic:decision "NP-0001" .
```

Adding a class that has no `nordic:X` node yet is a scope decision in its own right and is not generated automatically.

For cross-standard decisions, `subject` should also identify the request and delivery message, and the reference target used to resolve identifiers such as a SIRI `FacilityRef` against a NeTEx facility registry.

Supported first-generation rule fields should include:

```yaml
decision:
  type: excluded
  rule:
    minCount: 0
    maxCount: 0
    class: null
    datatype: null
    in: []
    condition: null
    codes: []
    timing: null
    reference: null
```

The same shape can express a required property:

```yaml
decision:
  type: required
  rule:
    minCount: 1
    maxCount: 1
    class: netex:Route
```

A decision that changes the allowed code values of fields already in the profile has `decision.type: values`. It names the value domain in `subject.property`, the members in `subject.paths`, the values added in `decision.rule.addValues`, and the complete list after the change in `decision.rule.in`, with optional `decision.rule.valueDefinitions`:

```yaml
subject:
  property: netex:BusSubmode
  paths:
    - Line/TransportSubmode/BusSubmode
    - ServiceJourney/TransportSubmode/BusSubmode
decision:
  type: values
  rule:
    in: [airportLinkBus, expressBus, ..., shuttleBus, schoolAndPublicServiceBus, unknown]
    addValues: [schoolAndPublicServiceBus]
    valueDefinitions:
      schoolAndPublicServiceBus: A local bus transporting pupils ..., which is also open to the general public.
```

It is projected by adding the values to `profile:allowedValues` on each member and marking the member with `nordic:decision`. The generated `sh:in` follows. Publishing stops if the result differs from `decision.rule.in`, which happens when the profile changed after the decision was accepted. A member without `profile:allowedValues` is never given a list this way, since that would narrow it. The value definitions are not projected yet; they stay in the decision until the ontology has a place for them.

Separate decision types are needed for rules that do not become a property shape, such as:

- `element-order`: projected as `profile:elementOrder` (`profile:position`, `profile:element`) on the `nordic:X` node
- `frame-containment`: projected as `nordic:contains` / `nordic:containedIn` between `nordic:X` nodes
- `domain-chain`
- `mapping`

These must identify the exact source and target terms and should not be encoded only in `rationale`.

Specialisation between classes (for example DatedServiceJourney and ServiceJourney) is not part of the Nordic layer; downstream profiles declare it on their own nodes.

## SIRI target

SIRI decisions need a service and message target in addition to a property:

```yaml
subject:
  service: siri:EstimatedTimetable
  message: siri:EstimatedVehicleJourney
  property: siri:FramedVehicleJourneyRef
```

The rule must be able to express cardinality, reference target, conditional requirements, timing constraints and links to NeTEx identifiers.

## Data package target

Package decisions need an explicit package contract rather than a prose description:

```yaml
subject:
  package: nordic:StaticTimetablePackage
decision:
  type: required
  rule:
    manifest: true
    files:
      - path: data/service-frame.xml
        mediaType: application/xml
        required: true
    profileVersion: required
    checksum: required
```

## Versions and compatibility

Profile releases follow [ADR-0002](adr/0002-version-the-profile-and-release-from-decisions.adoc). Each release has a manifest under `releases/<profile>/<version>.yaml` (for example `releases/nordic-netex-profile/2.0.0.yaml`) that lists its decision IDs. Releases use `MAJOR.MINOR.PATCH`; data declares only `MAJOR.MINOR` in `PublicationDelivery/@version`, for example `2.0:NO-NeTEx-networktimetable:2.0`.

From 2.0.0 on, a MINOR release never makes valid data invalid, but it can add optional elements and allowed code values. Within one major version, consumers must therefore accept code values and optional elements they do not know, and must not reject data because of them. A decision with `impact.semanticChange: true` changes what valid data means; consumers that act on the affected value should read its release note.

## What is generated downstream

An accepted release from this repository should be consumable by:

1. The Nordic NeTEx repository, which generates or updates SHACL, profile metadata, element ordering and structural overlays.
2. A SIRI profile repository, which generates or updates SIRI validation and cross-standard reference rules.
3. Documentation tooling, which produces the human-readable decision matrix.

The CCB repository should not require downstream repositories to infer whether a statement is normative from Markdown wording.

## Current gap

The initial template is intentionally human-friendly, but it is not yet a complete consumer contract. Before the first technical release, decisions need exact QName/URI targets, typed rule fields, explicit scopes and a versioned release manifest.
