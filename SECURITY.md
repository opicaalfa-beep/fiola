# Security policy

Report security issues privately to the repository maintainer before public disclosure. This repository currently has no published security contact; do not send sensitive reports through public issue trackers.

Fiola stores project context locally in `.fiola/`. The CLI does not call external services. Memory redaction covers common token/key patterns only and is not a guarantee; do not enter secrets. Treat task briefs and imported memory files as untrusted input. Review generated instructions before enabling them in an agent with filesystem, shell, or network access.

The included security skill is a review procedure, not a certification or substitute for a qualified application security assessment.

Managed writes are opt-in with `--write`, restricted to one explicitly named agent, and run under the provider CLI's workspace/permission mode. Only `read_only` currently blocks writes through Fiola configuration; the `assisted` and `autonomous` labels are stored but do not add autonomous policy behavior. Review the underlying provider's sandbox and project tools before enabling writes.
