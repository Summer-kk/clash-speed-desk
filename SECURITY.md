# Security Policy

## Local data and network boundary

- The desktop HTTP service binds to `127.0.0.1`. It checks the origin on state-changing requests that supply an Origin header.
- Subscription URLs and uploaded YAML are parsed in memory. A test core receives the selected node fields in a temporary configuration that the runner removes during cleanup.
- Treat real proxy configurations, subscription URLs, test reports, and temporary core files as private data.

## Reporting a vulnerability

Please open a private security advisory on GitHub.
