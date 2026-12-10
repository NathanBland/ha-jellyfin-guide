#!/usr/bin/env python3
"""Fail if tracked files contain values from a real setup or a secret.

Generic rules, for every contributor:
- networks: private, CGNAT/Tailscale, link-local and public IPv4 addresses
  (documentation ranges and loopback are fine), IPv6 ULA and link-local
  addresses, MAC addresses
- hostnames: home network names (.lan, .home.arpa, .local, ...), dynamic DNS
  and remote-access names, and any other host outside an allowlist of example
  and documentation hosts
- secrets: JWTs (Home Assistant tokens), GitHub, AWS and Slack tokens, private
  keys, Authorization headers and key/token/password assignments that hold a
  real-looking value, and long token-like strings
- personal: email addresses outside example domains, home directories,
  latitude/longitude pairs

Personal rules: terms from a denylist that is never committed, read from
$SANITIZE_DENYLIST (newline-separated) and from the file at
$SANITIZE_DENYLIST_FILE or ~/.config/sanitize/denylist.txt. A denylist match
is reported by file and line only, never with the term.

Only the lint's own test may silence a line, with a trailing
`sanitize: ignore <reason>` comment.

Usage: check_sanitized.py [FILE ...]  (default: all files tracked by git)
"""

from __future__ import annotations

import ipaddress
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# The public team map is built from public sources and may name real places.
# This script holds the patterns themselves.
EXCLUDED = {
    "custom_components/jellyfin_guide/data/teams.json",
    "scripts/check_sanitized.py",
}
EXCLUDED_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg")
IGNORE_ALLOWED_IN = {"tests/test_sanitized.py"}
IGNORE = re.compile(r"(?<![`\w])#\s*sanitize:\s*ignore\b\s*(.*)")

# --- networks ---------------------------------------------------------------

DOC_NETWORKS = [
    ipaddress.ip_network(n)
    for n in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32")
]
ALLOWED_IPS = {"127.0.0.1", "0.0.0.0", "255.255.255.255", "::1", "::"}
IPV4 = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d{1,3}){3})(?![\w.]*\d)")
IPV6_LOCAL = re.compile(r"(?<![\w:])((?:f[cd][0-9a-f]{2}|fe[89ab][0-9a-f]):[0-9a-f:]*)", re.I)
MAC = re.compile(r"(?<![\w:-])((?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2})(?![\w:-])", re.I)
ALLOWED_MACS = {"00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff", "aa:bb:cc:dd:ee:ff", "00:11:22:33:44:55"}
DOC_MAC_PREFIX = "00:00:5e:00:53:"  # RFC 7042 documentation range

# --- hostnames --------------------------------------------------------------

ALLOWED_HOSTS = (
    "example.com",
    "example.org",
    "example.net",
    "localhost",
    "homeassistant.local",
    "jellyfin.local",
    "github.com",
    "githubusercontent.com",
    "home-assistant.io",
    "hacs.xyz",
    "jellyfin.org",
    "python.org",
    "pypi.org",
    "anthropic.com",
    "claude.com",
    "shields.io",
)
ALLOWED_HOST_SUFFIXES = (".example", ".test", ".invalid", ".localhost")
HOME_SUFFIXES = (
    ".lan",
    ".home",
    ".home.arpa",
    ".internal",
    ".localdomain",
    ".intranet",
    ".corp",
    ".local",
)
REMOTE_SUFFIXES = (
    ".ts.net",
    ".nabu.casa",
    ".duckdns.org",
    ".dyndns.org",
    ".dynu.net",
    ".ddns.net",
    ".no-ip.org",
    ".no-ip.biz",
    ".noip.me",
    ".hopto.org",
    ".zapto.org",
    ".sytes.net",
    ".myddns.me",
    ".freedns.afraid.org",
    ".synology.me",
    ".myqnapcloud.com",
)
TLDS = (
    "com|net|org|io|dev|app|network|xyz|me|co|us|tv|cloud|site|info|biz|online|tech|"
    "lan|home|arpa|internal|localdomain|intranet|corp|local|casa"
)
URL_HOST = re.compile(r"[a-z][a-z0-9+.-]*://(?:[^/\s@]+@)?([^/\s:?#\"'`<>)\]]+)", re.I)
BARE_HOST = re.compile(rf"(?<![\w@./-])((?:[a-z0-9-]+\.)+(?:{TLDS}))(?![\w-])", re.I)

# --- secrets ----------------------------------------------------------------

SECRET_PATTERNS = [
    ("JWT (Home Assistant or other token)", r"\beyJ[\w-]{8,}\.eyJ[\w-]{8,}\.[\w-]{8,}"),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})"),
    ("AWS access key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("Slack token", r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    ("private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]
SECRET_PATTERNS = [(name, re.compile(pattern)) for name, pattern in SECRET_PATTERNS]
SECRET_VALUES = [
    re.compile(r"Authorization\b[\"']?\s*[:=]\s*[\"']?(?:Bearer|Basic|Token)\s+([^\s\"',]+)", re.I),
    re.compile(r"\bToken=\\?\"?([^\s\"',\\]+)", re.I),
    re.compile(r"X-(?:Emby|MediaBrowser)-Token[\"']?\s*[:=]\s*[\"']?([^\s\"',]+)", re.I),
    re.compile(
        r"\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|token|password|passwd|secret)"
        r"[\"']?\s*[:=]\s*[\"']([^\"'\s]+)[\"']",
        re.I,
    ),
]
PLACEHOLDER = re.compile(
    r"example|test|fake|dummy|placeholder|sample|redacted|changeme|your|my[_-]|xxx|\*\*\*|"
    r"<|>|\{|\}|\$|%|\.\.\.",
    re.I,
)
HEX_TOKEN = re.compile(r"(?<![0-9a-f])[0-9a-f]{32,}(?![0-9a-f])", re.I)
B64_TOKEN = re.compile(r"(?<![\w+/-])[\w+/-]{40,}={0,2}(?![\w+/-])")

# --- personal ---------------------------------------------------------------

EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@((?:[\w-]+\.)+[a-z]{2,})\b", re.I)
HOME_DIR = re.compile(r"(?:/Users/|/home/|[A-Z]:\\{1,2}Users\\{1,2})([^/\\\s\"'`<>)]+)")
GENERIC_USERS = {"user", "username", "me", "you", "runner", "example", "shared", "public", "~"}
LAT_LON = re.compile(r"(?<![\d.])(-?\d{1,2}\.\d{4,})\s*,\s*(-?\d{1,3}\.\d{4,})(?![\d.])")
# A bare pair of decimals is a place only next to a geo word or inside [ ] / ( ).
GEO_CONTEXT = re.compile(r"\b(?:lat|lon|lng|latitude|longitude|coord\w*|location|gps|geo)\b", re.I)


def host_allowed(host: str) -> bool:
    host = host.lower().rstrip(".")
    if host in ALLOWED_HOSTS or host.endswith(ALLOWED_HOST_SUFFIXES):
        return True
    return any(host.endswith("." + allowed) for allowed in ALLOWED_HOSTS)


def host_problem(host: str) -> str | None:
    lowered = host.lower().rstrip(".")
    if any(c in lowered for c in "{}$%") or IPV4.fullmatch(lowered) or host_allowed(lowered):
        return None
    if lowered.endswith(REMOTE_SUFFIXES):
        return f"remote-access hostname {host}"
    if lowered.endswith(HOME_SUFFIXES):
        return f"home network hostname {host} (use a .test name)"
    return f"hostname {host} (use example.com or a .test name)"


def ip_problem(text: str) -> str | None:
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return None
    if text in ALLOWED_IPS or any(address in net for net in DOC_NETWORKS):
        return None
    if address.version == 4 and address in ipaddress.ip_network("100.64.0.0/10"):
        return f"CGNAT/Tailscale IP address {text}"
    if address.is_link_local:
        return f"link-local IP address {text}"
    if address.is_private:
        return f"private IP address {text}"
    if address.is_multicast or address.is_reserved or address.is_unspecified:
        return None
    return f"public IP address {text} (use 192.0.2.x, 198.51.100.x or 203.0.113.x)"


def mac_problem(text: str) -> str | None:
    lowered = text.lower().replace("-", ":")
    if lowered in ALLOWED_MACS or lowered.startswith(DOC_MAC_PREFIX):
        return None
    return f"MAC address {text} (use 00:00:5E:00:53:xx)"


def real_value(value: str) -> bool:
    if len(value) < 8 or PLACEHOLDER.search(value) or len(set(value)) < 4:
        return False
    # Constant names and labels such as "access_token" are not secrets.
    return not re.fullmatch(r"[a-z_]+|[A-Z_]+|[a-z]+(?:-[a-z]+)+", value)


def token_like(text: str) -> bool:
    return (
        any(c.isdigit() for c in text)
        and any(c.isupper() for c in text)
        and any(c.islower() for c in text)
    )


def load_denylist() -> list[str]:
    terms = os.environ.get("SANITIZE_DENYLIST", "").splitlines()
    path = Path(
        os.environ.get("SANITIZE_DENYLIST_FILE", "~/.config/sanitize/denylist.txt")
    ).expanduser()
    if path.is_file():
        terms += path.read_text(encoding="utf-8").splitlines()
    return sorted({t.strip().casefold() for t in terms if t.strip() and not t.startswith("#")})


def check_line(line: str, denylist: list[str]) -> list[str]:
    problems = []
    for match in IPV4.finditer(line):
        # CIDR ranges such as 10.0.0.0/8 describe a rule, not a host.
        if re.match(r"/\d{1,2}\b", line[match.end() :]):
            continue
        if problem := ip_problem(match.group(1)):
            problems.append(problem)
    for match in IPV6_LOCAL.finditer(line):
        if problem := ip_problem(match.group(1).rstrip(":")):
            problems.append(problem)
    for match in MAC.finditer(line):
        if problem := mac_problem(match.group(1)):
            problems.append(problem)
    emails = list(EMAIL.finditer(line))
    email_spans = [m.span() for m in emails]
    for match in emails:
        if not host_allowed(match.group(1)):
            problems.append(f"email address at {match.group(1)} (use someone@example.com)")
    hosts = [m.group(1) for m in URL_HOST.finditer(line)]
    hosts += [
        m.group(1)
        for m in BARE_HOST.finditer(line)
        if not any(start <= m.start() < end for start, end in email_spans)
    ]
    for host in dict.fromkeys(hosts):
        if problem := host_problem(host):
            problems.append(problem)
    for name, pattern in SECRET_PATTERNS:
        if pattern.search(line):
            problems.append(name)
    for pattern in SECRET_VALUES:
        for match in pattern.finditer(line):
            if real_value(match.group(1)):
                problems.append("hard-coded credential value")
    for match in HEX_TOKEN.finditer(line):
        problems.append(f"hex token {match.group(0)[:6]}...")
    for match in B64_TOKEN.finditer(line):
        if token_like(match.group(0)) and not match.group(0).startswith("eyJ"):
            problems.append(f"token-like string {match.group(0)[:6]}...")
    for match in HOME_DIR.finditer(line):
        if match.group(1).casefold() not in GENERIC_USERS:
            problems.append("home directory path (use ~ or /Users/<user>)")
    for match in LAT_LON.finditer(line):
        lat, lon = float(match.group(1)), float(match.group(2))
        bracketed = re.search(r"[\[(]\s*$", line[: match.start()]) is not None
        if abs(lat) <= 90 and abs(lon) <= 180 and (bracketed or GEO_CONTEXT.search(line)):
            problems.append("latitude/longitude pair")
    folded = line.casefold()
    if any(term in folded for term in denylist):
        problems.append("denylisted term")
    return problems


def check_text(rel: str, text: str, denylist: list[str]) -> list[str]:
    findings = []
    for number, line in enumerate(text.splitlines(), 1):
        ignore = IGNORE.search(line)
        if ignore and rel in IGNORE_ALLOWED_IN:
            if not ignore.group(1).strip():
                findings.append(f"{rel}:{number}: 'sanitize: ignore' needs a reason")
            continue
        if ignore:
            findings.append(f"{rel}:{number}: 'sanitize: ignore' is only allowed in the lint test")
        findings += [f"{rel}:{number}: {problem}" for problem in check_line(line, denylist)]
    return findings


def tracked_files() -> list[str]:
    output = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    return output.splitlines()


def main(argv: list[str]) -> int:
    denylist = load_denylist()
    findings = []
    for name in argv or tracked_files():
        path = Path(name)
        rel = path.resolve().relative_to(ROOT).as_posix() if path.is_absolute() else name
        if rel in EXCLUDED or rel.lower().endswith(EXCLUDED_SUFFIXES):
            continue
        if not (ROOT / rel).is_file():
            continue
        try:
            text = (ROOT / rel).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        findings += check_text(rel, text, denylist)
    for finding in findings:
        print(finding)
    if findings:
        print(f"{len(findings)} problem(s) found. Use made-up values; see AGENTS.md.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
