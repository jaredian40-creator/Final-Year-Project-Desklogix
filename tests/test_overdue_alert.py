"""Admin Overview alerts on open tickets that have waited more than 7 days."""
from datetime import datetime, timedelta

import app as desklogix


def open_ticket(id, days_open, status='Pending Assignment'):
    return {
        'id': id, 'subject': f'Ticket {id}', 'ticket_type': 'Hardware', 'status': status,
        'target_department': 'Desktop Support', 'report_date': datetime.now() - timedelta(days=days_open),
        'requester_name': 'Emp', 'requester_email': 'emp@example.com', 'tech_name': None,
    }


def test_is_overdue_boundary():
    now = datetime(2026, 12, 6, 12, 0)
    assert not desklogix.is_overdue(now - timedelta(days=7), now)
    assert desklogix.is_overdue(now - timedelta(days=7, minutes=1), now)
    assert not desklogix.is_overdue(None, now)


def test_alert_lists_only_overdue_tickets(admin_client, fake_db):
    fake_db.rows = [open_ticket(1, 10), open_ticket(2, 2), open_ticket(3, 8, 'In Progress')]
    html = admin_client.get('/admin/dashboard').get_data(as_text=True)
    assert 'id="overdueAlert"' in html
    assert '2 tickets have been open for more than 7 days' in html
    alert = html.split('id="overdueAlert"')[1].split('Show only these')[0]
    assert '#1' in alert and '#3' in alert
    assert '#2' not in alert


def test_singular_wording(admin_client, fake_db):
    fake_db.rows = [open_ticket(1, 9)]
    html = admin_client.get('/admin/dashboard').get_data(as_text=True)
    assert '1 ticket has been open for more than 7 days' in html


def test_no_alert_when_nothing_is_overdue(admin_client, fake_db):
    fake_db.rows = [open_ticket(1, 1), open_ticket(2, 6)]
    html = admin_client.get('/admin/dashboard').get_data(as_text=True)
    assert 'id="overdueAlert"' not in html
    assert 'table-danger' not in html


def test_overdue_rows_are_highlighted_and_filterable(admin_client, fake_db):
    fake_db.rows = [open_ticket(1, 10), open_ticket(2, 2)]
    html = admin_client.get('/admin/dashboard').get_data(as_text=True)
    assert html.count('data-overdue="1"') == 1
    assert html.count('data-overdue="0"') == 1
    assert html.count('>Overdue</span>') == 1
    assert 'value="OVERDUE"' in html


def test_dashboard_only_reads_open_tickets(admin_client, fake_db):
    admin_client.get('/admin/dashboard')
    sql, _ = fake_db.executed[0]
    assert "NOT IN ('Closed', 'Cancel')" in sql
