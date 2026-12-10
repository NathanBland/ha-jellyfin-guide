# Notes for contributors and coding agents

## Keep the repository free of real setups

Tests, fixtures, README and other docs, translations and code use **made-up
values only**: teams, venues, channel names, call signs, hosts, IP addresses,
entity IDs and Jellyfin channel IDs. Never use the maintainer's or anyone
else's real setup, even when the names are public (for example a real team's
regional channel). Good examples: "Summit Peaks", "USA: SUMMIT SPORTS [720p]",
`KXAA-HD`, `sensor.peaks`, `http://jellyfin.test:8096`.

The only exception is the public team map,
`custom_components/jellyfin_guide/data/teams.json`, which is built from public
sources. Its tests use a made-up map in `tests/fixtures.py`.

This is enforced by `scripts/check_sanitized.py`, which runs in CI, in
`tests/test_sanitized.py` and as a pre-commit hook. It fails with `file:line`
for:

- **Networks:** private, CGNAT/Tailscale (100.64.0.0/10), link-local and public
  IPv4 addresses, IPv6 ULA and link-local addresses, and MAC addresses. Use
  192.0.2.x, 198.51.100.x or 203.0.113.x, 2001:db8::, and 00:00:5E:00:53:xx.
- **Hostnames:** home network names (`.lan`, `.home`, `.home.arpa`,
  `.internal`, `.localdomain`, `.intranet`, `.corp`, `.local`), remote-access
  and dynamic DNS names (`*.ts.net`, `*.nabu.casa`, `*.duckdns.org`, no-ip and
  similar) and any other host outside example.com/.org/.net, `*.example`,
  `*.test`, `*.invalid`, `localhost`, `homeassistant.local`,
  `jellyfin.local` and documentation sites.
- **Secrets:** JWTs (such as Home Assistant tokens), GitHub, AWS and Slack
  tokens, private keys, `Authorization` headers and `api_key`, `token` or
  `password` values that look real, and long token-like strings. Use values
  like `test-key` or `your-api-key`.
- **Personal details:** email addresses outside example domains, home
  directories (`/Users/<name>`, `/home/<name>`, `C:\Users\<name>`; use `~` or
  `<user>`) and latitude/longitude pairs.
- **Private denylist:** terms in a file that is never committed,
  `~/.config/sanitize/denylist.txt` (or the file in `$SANITIZE_DENYLIST_FILE`)
  locally and the `SANITIZE_DENYLIST` secret in CI. A match is reported as
  "denylisted term" with the file and line, never the term.

Only the lint's own test may silence a line, with a trailing
`# sanitize: ignore <reason>` comment. CI also scans the whole git history
with gitleaks (`.gitleaks.toml`).

## Checks

```bash
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest -q
.venv/bin/python scripts/check_sanitized.py
```
