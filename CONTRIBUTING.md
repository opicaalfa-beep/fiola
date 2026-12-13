# Contributing

Thanks for improving Fiola. Keep the CLI local-first and easy to audit.

1. Open an issue or describe the problem and expected behavior.
2. Keep canonical rules in root `AGENTS.md`, skills in `skills/`, and roles in `scripts/build_catalog.py`'s role catalog.
3. Regenerate mirrors with `python scripts/build_catalog.py`.
4. Add or update focused `unittest` coverage for behavior changes.
5. Run `fiola skills validate` and `python -m unittest discover -s tests -v`.
6. Document platform compatibility and limits. Do not add badges or claims without evidence.

Do not commit `.fiola/` project data, secrets, private reference assets, or generated test output.
