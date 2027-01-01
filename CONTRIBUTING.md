# Contributing

Start with the [six project guides](docs/PROJECTS.md) or pick a task from the [roadmap](docs/ROADMAP.md). Small fixes are welcome. For changes to API contracts, storage schemas, or AWS infrastructure, open an issue so maintainers can discuss the design with you.

## Run the lab

Fork the repository, clone your fork, and create a branch. From the repository root, run these checks with Python 3.11 or newer.

```bash
python -m compileall -q bedrock_lab voice integrations scripts tests
python -m unittest discover -s tests -v
python scripts/smoke.py
```

The offline checks use synthetic data and the Python standard library. Add a regression test when changing behavior and update the matching [API contract](docs/API.md) or [project guide](docs/PROJECTS.md). For cloud changes, include the SDK version and distinguish between mocked checks and live verification. Use synthetic fixtures in examples and test reports.

## Open a pull request

Describe the affected workflow, the behavior users can expect, and the checks you ran. Link any related issue. Include exact steps to reproduce failures, with sensitive data removed. Use the [security policy](SECURITY.md) for suspected vulnerabilities.
