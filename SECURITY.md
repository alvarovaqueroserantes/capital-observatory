# Security policy

## Reporting a vulnerability

Please report suspected vulnerabilities privately using GitHub's
[private vulnerability reporting](https://docs.github.com/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)
("Report a vulnerability" under the repository's **Security** tab). Do not open a
public issue for security problems.

## Design notes

- The MCP surface is **read-only**: no tool collects data, changes state, places
  orders, or connects to a brokerage.
- The collector API and the MCP endpoint are bound to the internal Docker network
  and publish no host port; the only outbound component is the optional MCP tunnel
  sidecar.
- Secrets live in a git-ignored `.env` (and, for the optional tunnel, in a
  restricted file outside the repository). Never commit credentials, account
  exports, private communications, or downloaded personal data.
- Downloaded documents and model outputs are treated as **untrusted data**.
