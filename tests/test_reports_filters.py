from datetime import datetime

import pytest

from reports import in_range, parse_filters

NOW = datetime(2026, 11, 11, 14, 30)  # a Wednesday
INVALID_WARNING = "Invalid custom date range, showing this month instead."


def test_default_is_this_month():
    f = parse_filters({}, NOW)
    assert f.period == 'month'
    assert f.start == datetime(2026, 11, 1)
    assert f.end == datetime(2026, 12, 1)
    assert f.bucket == 'day'
    assert f.warning is None


def test_december_month_rolls_into_next_year():
    f = parse_filters({}, datetime(2026, 12, 20))
    assert f.end == datetime(2027, 1, 1)


def test_week_starts_monday():
    f = parse_filters({'period': 'week'}, NOW)
    assert f.start == datetime(2026, 11, 9)
    assert f.end == datetime(2026, 11, 16)
    assert f.bucket == 'day'


def test_year():
    f = parse_filters({'period': 'year'}, NOW)
    assert f.start == datetime(2026, 1, 1)
    assert f.end == datetime(2027, 1, 1)
    assert f.bucket == 'month'


def test_all():
    f = parse_filters({'period': 'all'}, NOW)
    assert f.start is None and f.end is None
    assert f.bucket == 'month'
    assert in_range(datetime(2001, 1, 1), f) is True
    assert in_range(None, f) is False


def test_in_range_bounds():
    f = parse_filters({}, NOW)
    assert in_range(datetime(2026, 11, 1), f) is True
    assert in_range(datetime(2026, 11, 30, 23, 59), f) is True
    assert in_range(datetime(2026, 12, 1), f) is False
    assert in_range(datetime(2026, 10, 31, 23, 59), f) is False


def test_custom_inclusive_end():
    f = parse_filters({'period': 'custom', 'start': '2026-10-01', 'end': '2026-10-15'}, NOW)
    assert f.period == 'custom'
    assert f.start == datetime(2026, 10, 1)
    assert f.end == datetime(2026, 10, 16)
    assert f.bucket == 'day'


def test_custom_bucket_sizes():
    sixty = parse_filters({'period': 'custom', 'start': '2026-01-01', 'end': '2026-03-01'}, NOW)
    assert sixty.bucket == 'week'
    two_hundred = parse_filters({'period': 'custom', 'start': '2026-01-01', 'end': '2026-07-20'}, NOW)
    assert two_hundred.bucket == 'month'


@pytest.mark.parametrize('args', [
    {'period': 'custom', 'start': '2026-10-31', 'end': '2026-10-01'},
    {'period': 'custom', 'start': 'abc', 'end': '2026-10-01'},
    {'period': 'custom', 'start': '2026-10-01'},
])
def test_custom_invalid_falls_back(args):
    f = parse_filters(args, NOW)
    assert f.period == 'month'
    assert f.start == datetime(2026, 11, 1)
    assert f.warning == INVALID_WARNING


def test_unknown_values_ignored():
    f = parse_filters({'period': 'decade', 'group': 'Nope', 'type': 'Bug'}, NOW)
    assert f.period == 'month'
    assert f.warning is None
    assert f.group is None
    assert f.ticket_type is None
    assert f.category is None


def test_valid_filters_kept():
    f = parse_filters({'group': 'ERP support', 'type': 'Issue', 'category': 'ERP reports'}, NOW)
    assert f.group == 'ERP support'
    assert f.ticket_type == 'Issue'
    assert f.category == 'ERP reports'


def test_period_label():
    from reports import period_label
    assert period_label(parse_filters({}, NOW)) == "1 Nov 2026 – 30 Nov 2026"
    assert period_label(parse_filters({'period': 'all'}, NOW)) == "All time"


def test_form_values_for_custom_range():
    f = parse_filters({'period': 'custom', 'start': '2026-10-01', 'end': '2026-10-15'}, NOW)
    assert (f.start_value, f.end_value) == ('2026-10-01', '2026-10-15')
    month = parse_filters({}, NOW)
    assert (month.start_value, month.end_value) == ('', '')
