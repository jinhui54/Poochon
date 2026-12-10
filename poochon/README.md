# Poochon Engineering Quality Skill

Start with [SKILL.md](SKILL.md) and the [Business Acceptance Contract template](templates/acceptance.md). The package directory and Skill name are both `poochon`. The receiving project controls its own profile, pins and approvals. The source repository's root README contains installation and preview instructions.

From the package directory, run:

```sh
python3 -B -m unittest discover -s tests
python3 -B scripts/validate_mission.py RECORD --gate G2 --harness-version 2.0 --ui-impact UI --frozen-digest TRUSTED_DIGEST
```

Choose the gate, Harness version and UI classification from the frozen project contract. Use the previously trusted BAC digest. Printing a digest for review cannot authorize it.

The mission validator checks the declared record and exact references. The execution verifier checks observed artifacts against externally held pins. Only independent execution or trusted readback supports claims about actual outcomes, and only a release mechanism that consumes and enforces the evidence can block a release.
