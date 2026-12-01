# Contributing Guide

Thank you for considering contributing to this project!

## Development Setup

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Run the full offline test suite before submitting a PR:
   ```bash
   python -m unittest discover -s 03_tests -v
   ```

## Guidelines

- Keep PRs focused and include unit tests for any new logic or bug fixes.
- Do not commit real proxy configurations, subscription URLs, or personal test reports.
- Preserve subprocess isolation and localhost-only security boundaries.
