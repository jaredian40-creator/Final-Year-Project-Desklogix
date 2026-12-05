"""Technicians can release an In Progress ticket back to the unassigned pool."""
from datetime import datetime

from tests.conftest import login_as


def release(client, ticket_id=12, **form):
    return client.post(f'/tech/tickets/release/{ticket_id}', data=form)


def update_call(fake_db):
    return next((s, p) for s, p in fake_db.executed if 'UPDATE' in s)


def test_release_returns_ticket_to_pool(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    response = release(client, release_reason='Too many tickets', solution='Checked cable', remarks='')
    sql, params = update_call(fake_db)
    assert 'technician_id = NULL' in sql
    assert "status = 'Pending Assignment'" in sql
    assert 'assigned_date = NULL' in sql
    assert fake_db.commits == 1
    assert response.headers['Location'].endswith('/tech/workspace')
    with client.session_transaction() as s:
        assert s['_flashes'][0][0] == 'success'


def test_release_only_own_in_progress_ticket(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    release(client, release_reason='Unable to solve')
    sql, params = update_call(fake_db)
    assert "technician_id = %s AND status = 'In Progress'" in sql
    assert params[-2:] == (12, 7)


def test_release_requires_reason(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    release(client, release_reason='   ')
    assert fake_db.executed == []
    with client.session_transaction() as s:
        assert s['_flashes'][0][0] == 'warning'


def test_release_note_is_added_to_remarks(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    release(client, release_reason='Needs ERP specialist', remarks='Tried reinstall')
    _, params = update_call(fake_db)
    remarks = params[1]
    assert remarks.startswith('Tried reinstall\n[Released by Technician on ')
    assert remarks.endswith('] Needs ERP specialist')


def test_release_keeps_existing_solution_when_none_sent(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    release(client, release_reason='On leave')
    sql, params = update_call(fake_db)
    assert 'COALESCE(%s, solution)' in sql
    assert params[0] is None


def test_release_of_ticket_not_owned_shows_error(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    fake_db.rowcount = 0
    release(client, release_reason='Too many tickets')
    with client.session_transaction() as s:
        assert s['_flashes'][0][0] == 'danger'


def test_only_technicians_can_release(client, fake_db):
    for role in ('Employee', 'Admin'):
        login_as(client, role)
        response = release(client, release_reason='x')
        assert response.headers['Location'].endswith('/login')
    assert fake_db.executed == []


def test_workspace_has_release_button_and_modal(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    fake_db.rows = [{
        'id': 12, 'subject': 'Printer jam', 'ticket_type': 'Issue', 'description': 'Jammed',
        'assigned_group': 'Hardware support', 'report_date': datetime.now(), 'assigned_date': None,
        'solution': None, 'remarks': None, 'requester_name': 'Emp', 'requester_email': 'e@x.com',
        'department': 'Hardware support',
    }]
    html = client.get('/tech/workspace').get_data(as_text=True)
    assert 'data-bs-target="#releaseModal-12"' in html
    assert 'formaction="/tech/tickets/release/12"' in html
    assert 'name="release_reason"' in html and 'form="ticketForm-12"' in html


def test_pool_shows_release_note(client, fake_db):
    login_as(client, 'Technician', user_id=7)
    fake_db.rows = [{
        'id': 12, 'subject': 'Printer jam', 'ticket_type': 'Issue', 'description': 'Jammed',
        'report_date': datetime.now(), 'department': 'Hardware support',
        'remarks': 'Tried reinstall\n[Released by Ali on 2026-12-06 10:00] Needs ERP specialist',
    }]
    html = client.get('/tech/dashboard').get_data(as_text=True)
    assert 'Released by Ali on 2026-12-06 10:00: Needs ERP specialist' in html
    assert 'Tried reinstall' not in html
