from datetime import date, datetime

from reports import bucket_label, bucket_start, parse_filters, trend_series
from tests.test_reports_metrics import make_ticket

NOW = datetime(2026, 11, 11, 14, 30)
NOV = parse_filters({}, NOW)


def test_month_has_every_day():
    trend = trend_series([], NOV)
    assert len(trend['labels']) == 30
    assert trend['labels'][0] == "01 Nov"
    assert trend['labels'][-1] == "30 Nov"
    assert set(trend['created']) == {0}
    assert set(trend['closed']) == {0}


def test_created_and_closed_land_in_their_buckets():
    t = make_ticket(status='Closed', report_date=datetime(2026, 11, 3, 9), closed_date=datetime(2026, 11, 5, 16))
    trend = trend_series([t], NOV)
    assert trend['created'][2] == 1
    assert trend['closed'][4] == 1
    assert sum(trend['created']) == 1
    assert sum(trend['closed']) == 1


def test_ticket_outside_period_not_counted():
    t = make_ticket(report_date=datetime(2026, 10, 30))
    assert sum(trend_series([t], NOV)['created']) == 0


def test_year_buckets_by_month():
    trend = trend_series([], parse_filters({'period': 'year'}, NOW))
    assert len(trend['labels']) == 12
    assert trend['labels'][0] == "Jan 2026"
    assert trend['labels'][-1] == "Dec 2026"


def test_custom_week_buckets():
    f = parse_filters({'period': 'custom', 'start': '2026-09-02', 'end': '2026-10-31'}, NOW)
    trend = trend_series([make_ticket(report_date=datetime(2026, 9, 2))], f)
    assert trend['labels'][0] == "31 Aug"
    assert trend['created'][0] == 1


def test_week_bucket_label_is_monday():
    assert bucket_start(datetime(2026, 11, 11), 'week') == date(2026, 11, 9)
    assert bucket_start(datetime(2026, 11, 11), 'month') == date(2026, 11, 1)
    assert bucket_label(date(2026, 11, 9), 'week') == "09 Nov"
    assert bucket_label(date(2026, 11, 1), 'month') == "Nov 2026"


def test_all_period_empty():
    trend = trend_series([], parse_filters({'period': 'all'}, NOW))
    assert trend == {'labels': [], 'created': [], 'closed': []}


def test_all_period_spans_first_ticket_to_last():
    tickets = [
        make_ticket(id=1, report_date=datetime(2026, 9, 15)),
        make_ticket(id=2, status='Closed', report_date=datetime(2026, 10, 1), closed_date=datetime(2026, 11, 2)),
    ]
    trend = trend_series(tickets, parse_filters({'period': 'all'}, NOW))
    assert trend['labels'] == ["Sep 2026", "Oct 2026", "Nov 2026"]
    assert trend['created'] == [1, 1, 0]
    assert trend['closed'] == [0, 0, 1]
