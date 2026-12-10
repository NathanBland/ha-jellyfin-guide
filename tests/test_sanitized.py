"""The repository must not contain values from a real setup or secrets.

Every positive example below is made up. The lint only accepts a
`sanitize: ignore` comment in this file.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "check_sanitized.py"
_spec = importlib.util.spec_from_file_location("check_sanitized", SCRIPT)
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)

FAKE_JWT = "eyJhbGciOiJIUzI1NiJ9" + ".eyJzdWIiOiJmYWtlLXVzZXIifQ" + ".c2lnbmF0dXJlLW1hZGUtdXA"


def test_repository_is_sanitized() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "SANITIZE_DENYLIST_FILE": "/nonexistent"},
        check=False,
    )
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("url: http://10.1.2.3:8096", "private IP"),  # sanitize: ignore lint fixture
        ("host 172.20.0.9", "private IP"),  # sanitize: ignore lint fixture
        ("host 192.168.50.4", "private IP"),  # sanitize: ignore lint fixture
        ("tailnet 100.101.102.103", "CGNAT"),  # sanitize: ignore lint fixture
        ("auto 169.254.10.20", "link-local"),  # sanitize: ignore lint fixture
        ("ula fd12:3456:789a::1", "private IP"),  # sanitize: ignore lint fixture
        ("ll fe80::1c2b:3a4d", "link-local"),  # sanitize: ignore lint fixture
        ("wan 8.8.4.4", "public IP"),  # sanitize: ignore lint fixture
        ("mac 3C:22:FB:12:34:56", "MAC address"),  # sanitize: ignore lint fixture
        ("http://nas.lan:5000", "home network hostname"),  # sanitize: ignore lint fixture
        ("router.home.arpa", "home network hostname"),  # sanitize: ignore lint fixture
        ("http://media.local:8096", "home network hostname"),  # sanitize: ignore lint fixture
        ("srv.internal", "home network hostname"),  # sanitize: ignore lint fixture
        ("box.localdomain", "home network hostname"),  # sanitize: ignore lint fixture
        ("https://pi.tail1a2b.ts.net", "remote-access"),  # sanitize: ignore lint fixture
        ("https://abc123.ui.nabu.casa", "remote-access"),  # sanitize: ignore lint fixture
        ("https://somehouse.duckdns.org", "remote-access"),  # sanitize: ignore lint fixture
        ("https://somehouse.ddns.net", "remote-access"),  # sanitize: ignore lint fixture
        ("https://media.my-house.network/", "hostname"),  # sanitize: ignore lint fixture
        ("token: " + FAKE_JWT, "JWT"),
        ("ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8", "GitHub token"),
        ("github_pat_" + "11ABCDEFG0123456789_abcdefghijklmnop", "GitHub token"),
        ("AKIA" + "ABCDEFGHIJKLMNOP", "AWS access key"),
        ("xoxb-" + "1234567890-abcdefghij", "Slack token"),
        ("-----BEGIN RSA " + "PRIVATE KEY-----", "private key"),
        ('"Authorization": "Bearer ' + 'q7Rt2pXz9LmW4kd"', "credential"),
        ("Authorization: MediaBrowser Token=" + '"9fK2mQ7pZ4xT1r"', "credential"),
        ('api_key = "' + 'k3J9xP2mQ8wZ5v"', "credential"),
        ('password: "' + 'Tr0ub4dor&3xyz"', "credential"),
        ("0f" * 16, "hex token"),
        ("Ab12Cd34Ef56Gh78Ij90" + "Kl12Mn34Op56Qr78St90Uv", "token-like"),
        ("contact jo.smith@gmail.com", "email address"),  # sanitize: ignore lint fixture
        ("/Users/jsmith/Projects/x", "home directory"),  # sanitize: ignore lint fixture
        ("/home/jsmith/.config", "home directory"),  # sanitize: ignore lint fixture
        (r"C:\Users\jsmith\Desktop", "home directory"),  # sanitize: ignore lint fixture
        ("location: 12.3456, " + "-98.7654", "latitude/longitude"),
        ("[12.3456, " + "-98.7654]", "latitude/longitude"),
    ],
)
def test_problem_is_caught(line: str, expected: str) -> None:
    problems = check.check_line(line, [])
    assert any(expected in problem for problem in problems), (line, problems)


@pytest.mark.parametrize(
    "line",
    [
        "loopback 127.0.0.1, any 0.0.0.0, docs 192.0.2.10 198.51.100.7 203.0.113.99 2001:db8::1",
        "version 0.13.375 and python 3.14",
        "mac 00:00:5E:00:53:01 or aa:bb:cc:dd:ee:ff",
        "http://jellyfin.test:8096 http://homeassistant.local:8123 http://jellyfin.local:8096",
        "https://jf.example.com/ and https://github.com/home-assistant/core",
        "from homeassistant.helpers import llm",
        "custom_components/jellyfin_guide/manifest.json",
        'f"http://{host}:8096"',
        '"Authorization": f\'MediaBrowser Token="{api_key}"\'',
        'CONF_API_KEY: "test-key"',
        'api_key: "your-api-key"',
        'token = "access_token"',
        'password = "<password>"',
        "someone@example.com and dev@jellyfin.test",
        "~/Projects or /Users/<user>/Projects or /home/runner/work",
        "ratio 3.1415, 2.7182 is not a place",
    ],
)
def test_harmless_line_passes(line: str) -> None:
    assert not check.check_line(line, []), (line, check.check_line(line, []))


def test_denylist_match_does_not_show_the_term() -> None:
    assert check.check_line("my secret place", ["secret place"]) == ["denylisted term"]


def test_ignore_comment_needs_a_reason_and_this_file() -> None:
    line = "host 10.9.8.7  # sanitize: ignore"  # sanitize: ignore lint fixture
    assert check.check_text("tests/test_sanitized.py", line, []) == [
        "tests/test_sanitized.py:1: 'sanitize: ignore' needs a reason"
    ]
    findings = check.check_text("tests/other.py", line + " fixture", [])
    assert "only allowed in the lint test" in findings[0]
    assert "private IP" in findings[1]
