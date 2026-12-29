# Security policy

## Report a concern privately

For the current main branch, use **Security → Report a vulnerability** on the [repository security page](https://github.com/Echo-Scorpion/manufacturing-benchmarks/security) when the option is available.

If the button is unavailable, use an established private channel to the repository owner. If you have no such channel, open an issue titled **Request for a private security contact** with only a request for a reporting channel. Keep the details private until the maintainer supplies that channel. See [GitHub’s private reporting guide](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately).

In the private report, include the affected revision, operating system and runtime versions, a minimal fictional reproduction, the observed behavior and impact. Omit personal information, credentials, private datasets and raw machine reports. Allow time for investigation and coordinate any disclosure with the maintainer. There is no guaranteed response time or backport schedule.

## Use the suite safely

- Run trusted source and adapters. An executable, Python wheel, native extension or local plugin can run code with your permissions. The standard JSON checks require none of these external adapters.
- Inspect provenance before opening generated HTML, importing a module or processing a large artifact. Run unfamiliar workloads with resource limits and use a fresh output directory.
- Keep the demonstration server on loopback. It is a disposable teaching service with fictional records and a deliberate connection interruption.
- Checksum files detect accidental changes. Verify the origin independently before relying on an archive. Review reports before sharing them because environment information, input values and measured responses may be embedded.
