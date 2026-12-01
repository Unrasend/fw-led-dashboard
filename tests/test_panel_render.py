from __future__ import annotations

from pathlib import Path

import pytest

from framework_led_dashboard.alerts import AlertState
from framework_led_dashboard.frame import FRAME_WIDTH, FramePixels
from framework_led_dashboard.layout import (
    DEFAULT_LAYOUT,
    bars,
    clock,
    equalizer,
    line,
    space,
    temperature,
)
from framework_led_dashboard.panel_render import (
    UNKNOWN_INTENSITY,
    VALUE_INTENSITY,
    PanelData,
    colon_on,
    format_clock,
    format_temperature,
    meridiem,
    render_panel,
)
from framework_led_dashboard.system_metrics import SystemMetrics
from framework_led_dashboard.thermal import GpuTemperatureProvider
from framework_led_dashboard.weather import WeatherReading

METRICS = SystemMetrics(battery_percent=80, cpu_percent=35, ram_used_percent=60)


def rows(frame: FramePixels, first: int, last: int) -> list[str]:
    symbols = {0: ".", UNKNOWN_INTENSITY: "?", VALUE_INTENSITY: "#"}
    return ["".join(symbols.get(value, "+") for value in frame[y]) for y in range(first, last + 1)]


@pytest.mark.parametrize(
    ("hour", "minute", "style", "expected"),
    [
        (9, 5, "24h", ("09", "05")),
        (0, 0, "24h", ("00", "00")),
        (23, 59, "24h", ("23", "59")),
        (9, 5, "12h", ("9", "05")),
        (0, 30, "12h", ("12", "30")),  # midnight
        (12, 0, "12h", ("12", "00")),  # noon
        (13, 7, "12h", ("1", "07")),
        (23, 59, "12h", ("11", "59")),
    ],
)
def test_format_clock(hour: int, minute: int, style: str, expected: tuple[str, str]) -> None:
    assert format_clock(hour, minute, style) == expected


def test_clock_draws_the_hours_over_the_minutes_with_a_colon_lying_between() -> None:
    frame = render_panel((space(1), clock()), PanelData(time_of_day=(19, 42, 10))).snapshot()

    assert rows(frame, 0, 14) == [
        ".........",
        "..#..###.",
        ".##..#.#.",
        "..#..###.",
        "..#....#.",
        ".###.###.",
        ".........",
        "...#.#...",
        ".........",
        ".#.#.###.",
        ".#.#...#.",
        ".###.###.",
        "...#.#...",
        "...#.###.",
        ".........",
    ]


def test_the_colon_is_lit_for_a_second_and_dark_for_a_second() -> None:
    assert [colon_on(second) for second in (0, 1, 2, 3, 58, 59)] == [
        True, False, True, False, True, False,
    ]
    lit = render_panel((clock(),), PanelData(time_of_day=(19, 42, 10))).snapshot()
    dark = render_panel((clock(),), PanelData(time_of_day=(19, 42, 11))).snapshot()

    assert rows(lit, 5, 7) == [".........", "...#.#...", "........."]
    assert rows(dark, 5, 7) == [".........", ".........", "........."]
    # Nothing else moves with the seconds.
    assert lit[:5] == dark[:5] and lit[8:] == dark[8:]


@pytest.mark.parametrize(
    ("colon_space", "between"),
    [
        ("both", [".........", "...#.#...", "........."]),
        ("above", [".........", "...#.#..."]),
        ("below", ["...#.#...", "........."]),
        ("none", ["...#.#..."]),
    ],
)
def test_the_colon_keeps_only_the_empty_rows_it_is_given(
    colon_space: str, between: list[str]
) -> None:
    widget = clock("24h", colon_space)
    frame = render_panel((widget,), PanelData(time_of_day=(19, 42, 10))).snapshot()
    spaced = render_panel((clock(),), PanelData(time_of_day=(19, 42, 10))).snapshot()

    assert rows(frame, 5, 5 + len(between) - 1) == between
    # The hours do not move; the minutes follow right after.
    assert frame[:5] == spaced[:5]
    assert frame[5 + len(between) : widget.height] == spaced[8:13]
    assert rows(frame, widget.height, widget.height) == ["........."]


def test_a_12_hour_clock_has_a_p_next_to_a_one_digit_hour_in_the_middle() -> None:
    frame = render_panel((clock("12h"),), PanelData(time_of_day=(19, 42, 10))).snapshot()

    assert rows(frame, 0, 12) == [
        ".###.###.",
        ".#.#...#.",
        ".###..#..",
        ".#....#..",
        ".#....#..",
        ".........",
        "...#.#...",
        ".........",
        ".#.#.###.",
        ".#.#...#.",
        ".###.###.",
        "...#.#...",
        "...#.###.",
    ]


def test_from_ten_on_the_hours_take_all_nine_columns_and_the_1_only_one() -> None:
    frame = render_panel((clock("12h"),), PanelData(time_of_day=(10, 5, 1))).snapshot()

    assert rows(frame, 0, 4) == [
        ".#..#.###",
        "#.#.#.#.#",
        "###.#.#.#",
        "#.#.#.#.#",
        "#.#.#.###",
    ]
    assert rows(frame, 8, 12)[0] == ".###.###."  # the minutes stay in the middle


@pytest.mark.parametrize("style", ["24h", "12h"])
@pytest.mark.parametrize("letter", [True, False])
@pytest.mark.parametrize("hour", [0, 7, 9, 10, 12, 19, 23])
def test_every_line_of_the_clock_is_centred(style: str, letter: bool, hour: int) -> None:
    widget = clock(style, meridiem=letter)
    frame = render_panel((widget,), PanelData(time_of_day=(hour, 48, 0))).snapshot()

    for first, last in ((0, 4), (8, 12)):  # the hours, the minutes
        used = [x for x in range(FRAME_WIDTH) if any(frame[y][x] for y in range(first, last + 1))]
        assert used[0] == FRAME_WIDTH - 1 - used[-1], (first, used)


@pytest.mark.parametrize(
    ("hour", "letter"), [(0, "A"), (1, "A"), (11, "A"), (12, "P"), (13, "P"), (23, "P")]
)
def test_meridiem_is_a_until_noon_and_p_from_noon_on(hour: int, letter: str) -> None:
    assert meridiem(hour) == letter


def test_a_12_hour_clock_without_the_letter_is_laid_out_like_the_24_hour_one() -> None:
    plain = clock("12h", meridiem=False)
    evening = render_panel((plain,), PanelData(time_of_day=(19, 42, 10))).snapshot()
    late = render_panel((plain,), PanelData(time_of_day=(22, 42, 10))).snapshot()
    twenty_four = render_panel((clock("24h"),), PanelData(time_of_day=(10, 42, 10))).snapshot()

    # A one-digit hour stands alone in the middle.
    assert rows(evening, 0, 4) == [
        "...###...",
        ".....#...",
        "....#....",
        "....#....",
        "....#....",
    ]
    assert late == twenty_four  # 10 o'clock: the same digits in the same columns
    assert evening[5:] == twenty_four[5:]  # the colon and the minutes do not move


def test_the_letter_setting_means_nothing_to_a_24_hour_clock() -> None:
    data = PanelData(time_of_day=(19, 42, 10))

    assert render_panel((clock("24h", meridiem=False),), data).snapshot() == (
        render_panel((clock("24h", meridiem=True),), data).snapshot()
    )


def test_the_letter_is_as_bright_as_the_digits_and_a_24_hour_clock_has_none() -> None:
    twelve = render_panel((clock("12h"),), PanelData(time_of_day=(19, 42, 10))).snapshot()
    twenty_four = render_panel((clock("24h"),), PanelData(time_of_day=(19, 42, 10))).snapshot()

    assert {value for row in twelve for value in row} == {0, VALUE_INTENSITY}
    assert rows(twenty_four, 0, 4) == [
        "..#..###.",
        ".##..#.#.",
        "..#..###.",
        "..#....#.",
        ".###.###.",
    ]


def test_a_clock_without_the_time_shows_dim_dashes_and_no_colon() -> None:
    unknown = render_panel((clock(),), PanelData()).snapshot()

    assert rows(unknown, 0, 12)[2] == ".???.???."
    assert rows(unknown, 0, 12)[6] == "........."
    assert rows(unknown, 0, 12)[10] == ".???.???."


def test_the_clock_does_not_blink_with_the_alerts() -> None:
    data = PanelData(time_of_day=(8, 15, 0), alerts=AlertState(cpu_temperature=True))
    lit = render_panel((clock(),), data, blink_on=True).snapshot()

    assert render_panel((clock(),), data, blink_on=False).snapshot() == lit


def test_widgets_stack_from_the_top_and_a_line_lights_a_full_row() -> None:
    data = PanelData(cpu_temperature_c=63)
    frame = render_panel((space(2), line(), temperature("cpu")), data).snapshot()
    alone = render_panel((temperature("cpu"),), data).snapshot()

    assert rows(frame, 0, 2) == [".........", ".........", "#########"]
    assert frame[3:8] == alone[0:5]
    assert rows(frame, 3, 3) == [".###.###."]  # "63", centred with a gap
    assert all(value == 0 for row in frame[8:] for value in row)


def test_outside_temperature_keeps_its_dot_and_shows_a_dim_dash_without_weather() -> None:
    widget = (temperature("outside"),)

    warm = render_panel(widget, PanelData(weather=WeatherReading(7.4, 0, True))).snapshot()
    unknown = render_panel(widget, PanelData()).snapshot()

    assert rows(warm, 0, 0) == ["..###...#"]
    assert rows(unknown, 2, 2) == [".???.???."]


def test_gpu_temperature_is_dim_while_the_gpu_sleeps_and_never_blinks() -> None:
    widget = (temperature("gpu"),)
    asleep = render_panel(widget, PanelData(gpu_temperature_c=None)).snapshot()
    hot = PanelData(gpu_temperature_c=99, alerts=AlertState(cpu_temperature=True))

    assert rows(asleep, 2, 2) == [".???.???."]
    assert (
        render_panel(widget, hot, blink_on=False).snapshot()
        == render_panel(widget, hot, blink_on=True).snapshot()
    )


def test_cpu_temperature_blinks_while_its_alert_is_on() -> None:
    widget = (space(3), temperature("cpu"))
    data = PanelData(cpu_temperature_c=121, alerts=AlertState(cpu_temperature=True))

    hidden = render_panel(widget, data, blink_on=False).snapshot()

    assert all(value == 0 for row in hidden for value in row)
    assert render_panel(widget, data, blink_on=True).snapshot() != hidden


@pytest.mark.parametrize(("value", "text"), [(None, "--"), (float("nan"), "--"), (63.4, "63"), (104.6, "105"), (-3, "0"), (1500, "999")])
def test_format_temperature(value: float | None, text: str) -> None:
    assert format_temperature(value) == text


def test_bars_scale_to_their_own_height() -> None:
    widget = (bars(("battery", "cpu", "ram"), 10),)

    frame = render_panel(widget, PanelData(metrics=METRICS)).snapshot()

    battery = sum(1 for y in range(10) if frame[y][0])
    cpu = sum(1 for y in range(10) if frame[y][4])
    assert (battery, cpu) == (8, 4)  # 80 % and 35 % of 10 rows
    assert all(value == 0 for row in frame[10:] for value in row)


def test_equalizer_fills_its_own_rows_and_mirrors_when_asked() -> None:
    widget = (space(4), equalizer(6))
    levels = (1.0,) + (0.0,) * (FRAME_WIDTH - 1)

    plain = render_panel(widget, PanelData(), spectrum=levels).snapshot()
    mirrored = render_panel(widget, PanelData(), spectrum=levels, mirrored=True).snapshot()

    assert [y for y in range(34) if plain[y][0]] == [4, 5, 6, 7, 8, 9]
    assert [y for y in range(34) if mirrored[y][FRAME_WIDTH - 1]] == [4, 5, 6, 7, 8, 9]
    assert render_panel(widget, PanelData(), spectrum=None).snapshot() == render_panel(
        (), PanelData()
    ).snapshot()


def test_the_default_layout_renders_on_both_panels() -> None:
    data = PanelData(
        metrics=METRICS,
        cpu_temperature_c=92,
        gpu_temperature_c=63,
        weather=WeatherReading(-12.0, 61, False),
    )
    left = render_panel(DEFAULT_LAYOUT.left, data, spectrum=(0.5,) * 9, mirrored=True).snapshot()
    right = render_panel(DEFAULT_LAYOUT.right, data, spectrum=(0.5,) * 9).snapshot()

    assert rows(left, 21, 21) == ["#########"]  # the line under the bars
    assert rows(left, 2, 2) == ["#..#..###"]  # -12: a 1-px minus, no degree dot
    assert any(right[y][x] for y in range(10) for x in range(FRAME_WIDTH))  # the icon


def _gpu_card(
    root: Path,
    card: str,
    *,
    boot_vga: str,
    status: str = "active",
    millidegrees: int = 50_000,
    label: str = "edge",
) -> Path:
    device = root / card / "device"
    hwmon = device / "hwmon" / "hwmon3"
    hwmon.mkdir(parents=True)
    (device / "boot_vga").write_text(boot_vga)
    (device / "power").mkdir()
    (device / "power" / "runtime_status").write_text(status)
    (hwmon / "temp1_input").write_text(str(millidegrees))
    (hwmon / "temp1_label").write_text(label)
    return hwmon / "temp1_input"


def test_gpu_temperature_prefers_the_discrete_gpu(tmp_path: Path) -> None:
    _gpu_card(tmp_path, "card1", boot_vga="1", millidegrees=63_000)
    _gpu_card(tmp_path, "card2", boot_vga="0", millidegrees=71_000)
    (tmp_path / "card1-eDP-1").mkdir()  # connectors are not cards

    assert GpuTemperatureProvider(drm_root=tmp_path).read_celsius() == 71.0


def test_gpu_temperature_falls_back_to_the_integrated_gpu(tmp_path: Path) -> None:
    _gpu_card(tmp_path, "card1", boot_vga="1", millidegrees=63_000)

    assert GpuTemperatureProvider(drm_root=tmp_path).read_celsius() == 63.0


def test_gpu_temperature_does_not_read_a_sleeping_gpu(tmp_path: Path) -> None:
    sensor = _gpu_card(tmp_path, "card2", boot_vga="0", status="suspended")
    sensor.unlink()  # reading it would fail loudly; it must not even be tried
    sensor.mkdir()

    assert GpuTemperatureProvider(drm_root=tmp_path).read_celsius() is None


def test_gpu_temperature_prefers_edge_and_looks_again_after_a_failed_read(tmp_path: Path) -> None:
    junction = _gpu_card(tmp_path, "card1", boot_vga="1", millidegrees=80_000, label="junction")
    edge = junction.with_name("temp2_input")
    edge.write_text("61000")
    edge.with_name("temp2_label").write_text("edge")
    now = [0.0]
    provider = GpuTemperatureProvider(drm_root=tmp_path, clock=lambda: now[0])

    assert provider.read_celsius() == 61.0
    edge.unlink()
    assert provider.read_celsius() is None  # gone: rescan next time
    assert provider.read_celsius() == 80.0


def test_gpu_temperature_without_any_gpu_is_unknown(tmp_path: Path) -> None:
    assert GpuTemperatureProvider(drm_root=tmp_path).read_celsius() is None
    assert GpuTemperatureProvider(drm_root=tmp_path / "missing").read_celsius() is None
