"""Regression tests for the issues found in the pre-push code review."""
import os
from datetime import datetime, timedelta

import pytest

import app as desklogix
from reports import detect_category
from tests.conftest import login_as
from tests.test_reports_metrics import make_ticket
from tests.test_reports_route import this_month

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# --- Closing a ticket must not override a cancellation ---

def test_close_ticket_only_finds_in_progress_tickets(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    client.post('/tech/tickets/close/12', data={'solution': 'Replaced cable'})
    select_sql, _ = fake_db.executed[0]
    assert "status = 'In Progress'" in select_sql


def test_close_ticket_update_is_guarded(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    fake_db.rows = [{'subject': 'Printer jam', 'requester_email': None, 'requester_name': 'Employee'}]
    client.post('/tech/tickets/close/12', data={'solution': 'Replaced cable'})
    update_sql, _ = next((s, p) for s, p in fake_db.executed if 'UPDATE' in s)
    assert "status = 'In Progress'" in update_sql


def test_close_ticket_surfaces_real_cursor_error(client, monkeypatch):
    class BrokenConnection:
        def cursor(self, **kwargs):
            raise RuntimeError('connection lost')

        def close(self):
            pass

    monkeypatch.setattr(desklogix, 'get_db_connection', lambda: BrokenConnection())
    login_as(client, 'Technician', user_id=7)
    with pytest.raises(RuntimeError, match='connection lost'):
        client.post('/tech/tickets/close/12', data={'solution': 'Replaced cable'})


# --- Accepting a ticket ---

def test_accept_ticket_limited_to_technicians_group(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    client.post('/tech/tickets/accept/8')
    sql, params = fake_db.executed[0]
    assert 'assigned_group' in sql
    assert 7 in params


def test_accept_ticket_reports_failure_when_already_taken(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    fake_db.rowcount = 0
    response = client.post('/tech/tickets/accept/8')
    assert response.headers['Location'].endswith('/tech/dashboard')
    with client.session_transaction() as s:
        assert s['_flashes'][0][0] == 'danger'


def test_accept_ticket_success(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    response = client.post('/tech/tickets/accept/8')
    assert response.headers['Location'].endswith('/tech/workspace')


# --- Editing solutions ---

def test_update_solution_only_on_in_progress(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    client.post('/tech/tickets/update_solution/5', data={'solution': 'x', 'remarks': ''})
    sql, _ = fake_db.executed[0]
    assert "status = 'In Progress'" in sql


# --- Secret key and email ---

def test_no_hardcoded_secret_key():
    with open(os.path.join(ROOT, 'app.py'), encoding='utf-8') as fh:
        assert 'super_secret_desklogix_key' not in fh.read()
    assert desklogix.app.secret_key


def test_smtp_connection_has_timeout(monkeypatch):
    calls = []

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            calls.append(kwargs)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self):
            pass

        def login(self, *a):
            pass

        def sendmail(self, *a):
            pass

    monkeypatch.setattr(desklogix.smtplib, 'SMTP', FakeSMTP)
    monkeypatch.setattr(desklogix, 'SENDER_EMAIL', 'it@example.com')
    monkeypatch.setattr(desklogix, 'SENDER_PASSWORD', 'app-password')
    desklogix.send_ticket_closed_email('emp@example.com', 'Emp', 1, 'Printer jam')
    assert calls and calls[0].get('timeout') == 10


# --- Keyword detection ---

@pytest.mark.parametrize('subject, expected', [
    ('Blue screen after restart', 'Laptop / Desktop'),
    ('Please update my phone extension', 'Phone / Telephony'),
    ('Screen flickering', 'Monitor / Display'),
])
def test_keyword_scoring_edge_cases(subject, expected):
    assert detect_category(subject, '') == expected


# --- Report labels and filters ---

def test_group_table_labels_say_now_open_and_closed(admin_client, fake_db):
    fake_db.rows = [make_ticket(id=1, report_date=this_month(1))]
    html = admin_client.get('/admin/reports').get_data(as_text=True)
    assert 'Now Open' in html
    assert 'Now Closed' in html


def test_admin_dashboard_has_no_pending_option(admin_client, fake_db):
    html = admin_client.get('/admin/dashboard').get_data(as_text=True)
    assert 'value="Pending"' not in html


@pytest.mark.parametrize('template', ['base.html', 'login.html'])
def test_bootstrap_icons_stylesheet_is_loaded(template):
    # Without this stylesheet every "bi bi-..." icon renders as an empty box
    with open(os.path.join(ROOT, 'templates', template), encoding='utf-8') as fh:
        assert 'bootstrap-icons' in fh.read()


def test_admin_ticket_details_has_no_pending_status(admin_client):
    with open(os.path.join(ROOT, 'templates', 'admin_ticket_details.html'), encoding='utf-8') as fh:
        assert "== 'Pending' " not in fh.read()


def test_tech_history_group_filter_uses_real_support_groups(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    html = client.get('/tech/history').get_data(as_text=True)
    for group in ('Software support', 'Hardware support', 'Infrastructure support', 'ERP support'):
        assert f'<option value="{group}">' in html
    for old in ('IT Support', 'Network & Security', 'Software Systems'):
        assert old not in html


# --- Durations in the technician history pop-up (same format as Figure 3.16) ---

@pytest.mark.parametrize('minutes, expected', [
    (25, '0 hr 25 min'),
    (130, '2 hr 10 min'),
    (205, '3 hr 25 min'),
    (60 * 24 + 180, '1 day 3 hr'),
    (60 * 24 * 2 + 5, '2 days 0 hr'),
])
def test_format_duration(minutes, expected):
    start = datetime(2026, 11, 9, 9, 10)
    assert desklogix.format_duration(start, start + timedelta(minutes=minutes)) == expected


def test_format_duration_missing_or_reversed_dates():
    now = datetime(2026, 11, 9, 9, 10)
    assert desklogix.format_duration(None, now) is None
    assert desklogix.format_duration(now, None) is None
    assert desklogix.format_duration(now, now - timedelta(minutes=5)) is None


def test_tech_history_popup_shows_hours_and_minutes(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    reported = datetime(2026, 11, 9, 9, 10)
    fake_db.rows = [{
        'id': 10, 'subject': 'Monitor flickering', 'ticket_type': 'Issue', 'status': 'Closed',
        'assigned_group': 'Hardware support', 'description': 'Flickers', 'solution': 'New HDMI cable',
        'remarks': None, 'report_date': reported, 'assigned_date': reported + timedelta(minutes=75),
        'closed_date': reported + timedelta(minutes=205), 'requester_name': 'Kumar Raj',
        'requester_department': 'Procurement', 'requester_position': 'Officer', 'technician_name': 'Daniel Lee',
    }]
    html = client.get('/tech/history').get_data(as_text=True)
    assert '2 hr 10 min' in html
    assert '3 hr 25 min' in html
    assert 'Hours Total' not in html


def test_tech_history_popup_cancelled_ticket_has_no_work_duration(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    reported = datetime(2026, 11, 9, 9, 10)
    fake_db.rows = [{
        'id': 6, 'subject': 'Request a second monitor', 'ticket_type': 'Request', 'status': 'Cancel',
        'assigned_group': 'Hardware support', 'description': 'x', 'solution': None, 'remarks': None,
        'report_date': reported, 'assigned_date': None, 'closed_date': reported + timedelta(minutes=40),
        'requester_name': 'Emp', 'requester_department': None, 'requester_position': None, 'technician_name': None,
    }]
    html = client.get('/tech/history').get_data(as_text=True)
    assert '0 hr 40 min' in html
    assert 'N/A' in html


def test_tech_history_solution_has_no_extra_spaces(client, fake_db):
    # The solution box keeps line breaks (pre-wrap), so the template must not add its own
    login_as(client, 'Technician', user_id=7)
    fake_db.rows = [make_ticket(id=12, status='Closed', solution='Open Excel in Safe Mode', remarks='')]
    html = client.get('/tech/history').get_data(as_text=True)
    assert 'font-size: 0.95rem;">Open Excel in Safe Mode</div>' in html
