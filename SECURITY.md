# Security Policy

## Scope & Threat Model

- The local backend binds strictly to `127.0.0.1` and enforces `Origin` validation on `POST` endpoints.
- Subscription URLs and uploaded YAML files are parsed in memory and never persisted to disk.

## Reporting a Vulnerability

Please open a private security advisory on GitHub rather than disclosing sensitive issues publicly.
