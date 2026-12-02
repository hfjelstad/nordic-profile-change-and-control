# Architecture decision records (ADR)

This folder holds the *system* decisions of the Nordic Profile CCB: how proposals become decisions, how decisions are generated, published and presented, and what the tooling may do. *Specification* decisions, the rules the profile sets for NeTEx, SIRI and data packages, live in [`decisions/`](../../decisions) as YAML. [ADR 0001](0001-record-system-and-specification-decisions.adoc) explains the split. Only specification decisions are shown on the Pages site; ADRs are read here.

The layout follows [Kompass](https://github.com/entur/kompass/tree/main/docs/adr) and [Gangleri](https://github.com/entur/gangleri/tree/main/docs/adr), so decisions across the three repositories can be read and linked the same way.

## Index

| ADR | Status | Read it when |
|---|---|---|
| [0001-record-system-and-specification-decisions.adoc](0001-record-system-and-specification-decisions.adoc) | proposed | you are unsure whether something is a specification decision or an ADR, or you are changing how the register shows decisions |
| [0002-version-the-profile-and-release-from-decisions.adoc](0002-version-the-profile-and-release-from-decisions.adoc) | proposed | you need to know which profile version a decision ships in, whether a change is major or minor, or how a release is cut |

## Is it an ADR?

Could the decision make a dataset valid or invalid, or change what a consumer may rely on in the data? Then it is a specification decision under `decisions/`. Otherwise, if it changes how we propose, decide, generate, publish, validate or present, it is an ADR.

## Conventions

- **File name:** `NNNN-short-slug.adoc`, sequential four-digit number. Numbers are never reused, not even for rejected proposals. Referred to as `ADR-NNNN` elsewhere.
- **Format:** AsciiDoc, as in Kompass and Gangleri. Diagrams as plain text in `----` blocks.
- **Language:** English, like all documentation.
- **Status:** `Proposed`, `Accepted`, `Accepted and implemented`, `Rejected` or `Superseded by ADR NNNN`. Give the date and owner in the Status section.
- **Changes:** An accepted ADR is not rewritten. Small clarifications are added as a dated amendment (`[[amendment-YYYY-MM-DD]]`) at the end, and the Status section points to it. If the decision changes materially, write a new ADR and mark the old one as superseded.
- **Evidence:** Refer to code as `path/to/file:line` and to commits by short SHA. Refer to specification decisions by ID (`NP-0001`) and to change requests by issue number (`#123`).
- **Index:** Add every new ADR to the table above in the same PR.

## Template

```asciidoc
== NNNN. Title that states what was decided

Date: YYYY-MM-DD

== Status

Proposed. Owner: <team or person>.

== Context

The problem, the forces and constraints, and what holds today.

== Decision

What we will do, concrete enough that someone can check whether the code follows it.

== Consequences

=== Positive

=== Negative

== Risks

== Alternatives

What was considered and why it was rejected.
```
