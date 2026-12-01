from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from framework_led_dashboard.__main__ import main
from framework_led_dashboard.config import ConfigError, parse_config
from framework_led_dashboard.update_check import (
    CHECK_INTERVAL_SECONDS,
    UPDATE_URL,
    UpdateChecker,
    is_newer,
    parse_version,
    update_checks_enabled,
    version_from_release_url,
)
from framework_led_dashboard.version import VERSION

ROOT = Path(__file__).resolve().parents[1]
NOW = 1_800_000_000.0


class Fetch:
    def __init__(self, answer: str | None) -> None:
        self.answer = answer
        self.calls = 0

    def __call__(self) -> str | None:
        self.calls += 1
        return self.answer


def _checker(tmp_path: Path, fetch: Fetch, *, current: str = "1.7.0", now: float = NOW) -> UpdateChecker:
    return UpdateChecker(
        current=current, cache_path=tmp_path / "cache" / "update.json", fetch=fetch, clock=lambda: now
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [("1.7.0", (1, 7, 0)), ("v1.10", (1, 10)), (" 2.0.0 ", (2, 0, 0))],
)
def test_parse_version_reads_plain_versions(text: str, expected: tuple[int, ...]) -> None:
    assert parse_version(text) == expected


@pytest.mark.parametrize("text", ["", "1", "1.7.0-rc1", "latest", "1..2", "1.2.3.4.5", None, 17])
def test_parse_version_rejects_everything_else(text: object) -> None:
    assert parse_version(text) is None


@pytest.mark.parametrize(
    ("latest", "current", "expected"),
    [
        ("1.8.0", "1.7.0", True),
        ("1.10.0", "1.9.3", True),  # numbers, not text
        ("1.7.0", "1.7.0", False),
        ("1.6.1", "1.7.0", False),  # a checkout ahead of the last release
        ("nonsense", "1.7.0", False),
    ],
)
def test_is_newer_compares_versions_as_numbers(latest: str, current: str, expected: bool) -> None:
    assert is_newer(latest, current) is expected


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://github.com/Unrasend/fw-led-dashboard/releases/tag/v1.8.0", "1.8.0"),
        ("https://github.com/Unrasend/fw-led-dashboard/releases", None),  # no release yet
        ("http://github.com/Unrasend/fw-led-dashboard/releases/tag/v1.8.0", None),
        ("https://example.com/Unrasend/fw-led-dashboard/releases/tag/v1.8.0", None),
        ("https://github.com/Unrasend/fw-led-dashboard/releases/tag/v1.8.0/../x", None),
        (None, None),
    ],
)
def test_version_from_release_url_trusts_only_a_github_release_tag(
    url: object, expected: str | None
) -> None:
    assert version_from_release_url(url) == expected


def test_checker_reports_a_newer_release_and_remembers_it_for_a_day(tmp_path: Path) -> None:
    fetch = Fetch("1.8.0")

    assert _checker(tmp_path, fetch).newer_version() == "1.8.0"
    assert _checker(tmp_path, fetch, now=NOW + CHECK_INTERVAL_SECONDS - 1).newer_version() == "1.8.0"
    assert fetch.calls == 1  # the second answer came from the cache

    assert _checker(tmp_path, fetch, now=NOW + CHECK_INTERVAL_SECONDS).newer_version() == "1.8.0"
    assert fetch.calls == 2


@pytest.mark.parametrize("latest", ["1.7.0", "1.6.1"])
def test_checker_says_nothing_when_this_copy_is_current_or_ahead(
    tmp_path: Path, latest: str
) -> None:
    assert _checker(tmp_path, Fetch(latest)).newer_version() is None


def test_cached_release_stops_being_news_once_this_copy_has_it(tmp_path: Path) -> None:
    fetch = Fetch("1.8.0")
    assert _checker(tmp_path, fetch).newer_version() == "1.8.0"

    assert _checker(tmp_path, fetch, current="1.8.0").newer_version() is None  # after updating


def test_checker_without_network_keeps_what_it_knew_and_asks_again(tmp_path: Path) -> None:
    assert _checker(tmp_path, Fetch("1.8.0")).newer_version() == "1.8.0"
    offline = Fetch(None)
    later = NOW + 2 * CHECK_INTERVAL_SECONDS

    assert _checker(tmp_path, offline, now=later).newer_version() == "1.8.0"
    assert _checker(tmp_path, offline, now=later + 60).newer_version() == "1.8.0"
    assert offline.calls == 2  # a failed check is not remembered as a check


def test_checker_without_network_or_cache_says_nothing(tmp_path: Path) -> None:
    assert _checker(tmp_path, Fetch(None)).newer_version() is None
    assert not (tmp_path / "cache").exists()


@pytest.mark.parametrize(
    "body",
    [
        "not json",
        "[]",
        json.dumps({"latest": "9.9.9"}),
        json.dumps({"latest": "<script>", "checked_at": NOW}),
        json.dumps({"latest": "9.9.9", "checked_at": "now"}),
        json.dumps({"latest": "9.9.9", "checked_at": NOW, "padding": "x" * 2000}),
    ],
)
def test_checker_ignores_a_cache_it_cannot_trust(tmp_path: Path, body: str) -> None:
    cache = tmp_path / "cache" / "update.json"
    cache.parent.mkdir()
    cache.write_text(body, encoding="utf-8")
    fetch = Fetch("1.8.0")

    assert _checker(tmp_path, fetch).newer_version() == "1.8.0"
    assert fetch.calls == 1


def test_checker_does_not_trust_an_odd_answer(tmp_path: Path) -> None:
    assert _checker(tmp_path, Fetch("1.8.0; rm -rf ~")).newer_version() is None
    assert not (tmp_path / "cache" / "update.json").exists()


def test_checker_from_the_future_cache_asks_again(tmp_path: Path) -> None:
    assert _checker(tmp_path, Fetch("1.8.0"), now=NOW + 10 * CHECK_INTERVAL_SECONDS).newer_version()
    fetch = Fetch("1.9.0")  # the clock went back: the cached time lies ahead

    assert _checker(tmp_path, fetch).newer_version() == "1.9.0"


def test_update_checks_follow_the_config(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"

    assert update_checks_enabled(config) is True  # no config: the default
    config.write_text("check_for_updates = false\n", encoding="utf-8")
    assert update_checks_enabled(config) is False
    config.write_text("check_for_updates = true\n", encoding="utf-8")
    assert update_checks_enabled(config) is True
    config.write_text("this is not toml", encoding="utf-8")
    assert update_checks_enabled(config) is True


def test_config_takes_only_true_or_false_for_update_checks() -> None:
    assert parse_config({}).check_for_updates is True
    assert parse_config({"check_for_updates": False}).check_for_updates is False
    with pytest.raises(ConfigError, match="check_for_updates"):
        parse_config({"check_for_updates": "no"})


def test_the_example_config_names_the_update_check() -> None:
    example = tomllib.loads((ROOT / "config.example.toml").read_text(encoding="utf-8"))

    assert example["check_for_updates"] is True


def test_the_code_knows_the_package_version() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))

    assert VERSION == project["project"]["version"]


def test_cli_prints_its_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])

    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"framework-led-dashboard {VERSION}"


def test_the_update_button_opens_a_readme_section_with_the_command() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("\n### Update\n", 1)[1].split("\n### ", 1)[0]

    assert UPDATE_URL == "https://github.com/Unrasend/fw-led-dashboard#update"
    assert "releases/latest/download/install.sh | bash" in section
