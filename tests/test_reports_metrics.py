from datetime import datetime

import pytest

from reports import (apply_filters, format_hours, group_breakdown, hours_between,
                     parse_filters, summary_kpis)

NOV = parse_filters({}, datetime(2026, 11, 11, 14, 30))


def make_ticket(**overrides):
    ticket = {
        'id': 1,
        'subject': 'Printer jam',
        'status': 'Pending Assignment',
        'assigned_group': 'Hardware support',
        'ticket_type': 'Issue',
        'category': None,
        'report_date': datetime(2026, 11, 3, 9, 0),
        'assigned_date': None,
        'closed_date': None,
        'technician_id': None,
        'tech_name': None,
        'requester_name': 'Employee',
        'requester_department': 'Finance',
    }
    ticket.update(overrides)
    return ticket


def test_summary_kpis_empty():
    kpis = summary_kpis([], NOV)
    assert kpis['created'] == 0
    assert kpis['closed'] == 0
    assert kpis['open_now'] == 0
    assert kpis['cancelled'] == 0
    assert kpis['cancel_rate'] == 0.0
    assert kpis['avg_assign_hours'] is None
    assert kpis['avg_resolve_hours'] is None


def test_closed_counts_by_close_date():
    reported = datetime(2026, 10, 28, 10, 0)
    closed = datetime(2026, 11, 2, 10, 0)
    t = make_ticket(status='Closed', report_date=reported, closed_date=closed)
    kpis = summary_kpis([t], NOV)
    assert kpis['created'] == 0
    assert kpis['closed'] == 1
    assert kpis['avg_resolve_hours'] == pytest.approx(hours_between(reported, closed))



def test_closed_date_ignored_unless_status_closed():
    t = make_ticket(status='Cancel', closed_date=datetime(2026, 11, 5))
    assert summary_kpis([t], NOV)['closed'] == 0


def test_open_now_ignores_period():
    t = make_ticket(status='In Progress', report_date=datetime(2025, 3, 1))
    assert summary_kpis([t], NOV)['open_now'] == 1


def test_avg_assign_skips_unassigned():
    assigned = make_ticket(id=1, assigned_date=datetime(2026, 11, 3, 11, 0))
    waiting = make_ticket(id=2)
    assert summary_kpis([assigned, waiting], NOV)['avg_assign_hours'] == 2.0


def test_cancel_rate():
    tickets = [make_ticket(id=i) for i in range(3)] + [make_ticket(id=9, status='Cancel')]
    kpis = summary_kpis(tickets, NOV)
    assert kpis['created'] == 4
    assert kpis['cancelled'] == 1
    assert kpis['cancel_rate'] == 25.0


def test_format_hours():
    assert format_hours(None) == "—"
    assert format_hours(5.24) == "5.2 h"
    assert format_hours(50) == "2.1 days"


def test_hours_between_missing_date():
    assert hours_between(None, datetime(2026, 11, 1)) is None


def test_apply_filters():
    tickets = [
        make_ticket(id=1, assigned_group='ERP support', ticket_type='Issue', category='ERP reports'),
        make_ticket(id=2, assigned_group='Hardware support', ticket_type='Request', category='Monitor / Display'),
    ]
    assert len(apply_filters(tickets, NOV)) == 2
    by_group = parse_filters({'group': 'ERP support'}, datetime(2026, 11, 11))
    assert [t['id'] for t in apply_filters(tickets, by_group)] == [1]
    by_type = parse_filters({'type': 'Request'}, datetime(2026, 11, 11))
    assert [t['id'] for t in apply_filters(tickets, by_type)] == [2]
    by_category = parse_filters({'category': 'ERP reports'}, datetime(2026, 11, 11))
    assert [t['id'] for t in apply_filters(tickets, by_category)] == [1]


def test_group_breakdown_null_group():
    tickets = [
        make_ticket(id=1, assigned_group=None),
        make_ticket(id=2),
        make_ticket(id=3),
    ]
    rows = group_breakdown(tickets, NOV)
    assert rows[0]['group'] == 'Hardware support'
    assert rows[0]['total'] == 2
    assert rows[1]['group'] == 'Unassigned'
    assert sum(r['share'] for r in rows) == pytest.approx(100.0, abs=0.1)


def test_group_breakdown_counts_and_resolution():
    reported = datetime(2026, 11, 3, 9, 0)
    tickets = [
        make_ticket(id=1, status='Closed', closed_date=datetime(2026, 11, 3, 13, 0)),
        make_ticket(id=2, status='In Progress'),
    ]
    row = group_breakdown(tickets, NOV)[0]
    assert row['open'] == 1
    assert row['closed'] == 1
    assert row['avg_resolve_hours'] == pytest.approx(hours_between(reported, datetime(2026, 11, 3, 13, 0)))


def test_top_categories_orders_and_limits():
    from reports import top_categories
    tickets = []
    for i in range(12):
        tickets += [make_ticket(id=100 * i + n, category=f'Cat {i:02d}') for n in range(i + 1)]
    rows = top_categories(tickets, NOV)
    assert len(rows) == 10
    assert rows[0] == ('Cat 11', 12)
    assert rows[-1] == ('Cat 02', 3)


def test_top_categories_null_and_period():
    from reports import top_categories
    tickets = [
        make_ticket(id=1, category=None),
        make_ticket(id=2, category=None),
        make_ticket(id=3, category='Old one', report_date=datetime(2026, 10, 1)),
    ]
    assert top_categories(tickets, NOV) == [('Other', 2)]


def test_technician_breakdown():
    from reports import technician_breakdown
    tickets = [
        make_ticket(id=1, status='Closed', technician_id=7, tech_name='Tech A', closed_date=datetime(2026, 11, 3, 11)),
        make_ticket(id=2, status='Closed', technician_id=7, tech_name='Tech A', closed_date=datetime(2026, 11, 3, 13)),
        make_ticket(id=3, status='In Progress', technician_id=7, tech_name='Tech A'),
        make_ticket(id=4, status='In Progress', technician_id=8, tech_name='Tech B'),
        make_ticket(id=5, status='Pending Assignment'),
        make_ticket(id=6, status='Closed', technician_id=9, tech_name='Tech C',
                    report_date=datetime(2026, 9, 1), closed_date=datetime(2026, 9, 2)),
    ]
    rows = technician_breakdown(tickets, NOV)
    assert [r['tech_name'] for r in rows] == ['Tech A', 'Tech B']
    assert rows[0]['closed'] == 2
    assert rows[0]['active_now'] == 1
    assert rows[0]['avg_resolve_hours'] == 3.0
    assert rows[1] == {'tech_name': 'Tech B', 'closed': 0, 'avg_resolve_hours': None, 'active_now': 1}


def test_department_unknown():
    from reports import department_breakdown
    tickets = [make_ticket(id=1, requester_department=None), make_ticket(id=2, requester_department='Finance'),
               make_ticket(id=3, requester_department='Finance')]
    assert department_breakdown(tickets, NOV) == [('Finance', 2), ('Unknown', 1)]


def test_age_bucket_edges():
    from datetime import timedelta
    from reports import age_buckets
    now = datetime(2026, 11, 11, 12, 0)
    tickets = [make_ticket(id=i, report_date=now - timedelta(hours=h)) for i, h in enumerate([23, 24, 72, 168])]
    tickets.append(make_ticket(id=9, status='Closed', report_date=now - timedelta(days=30)))
    ages = age_buckets(tickets, now)
    assert list(ages) == ['< 1 day', '1–3 days', '3–7 days', '> 7 days']
    assert list(ages.values()) == [1, 1, 1, 1]
