"""Fixes from the codebase review: escaped suggestions, blank submits, archive age and the unused query."""
import os

from tests.conftest import login_as

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _workspace_template():
    with open(os.path.join(ROOT, 'templates', 'tech_workspace.html'), encoding='utf-8') as f:
        return f.read()


def test_suggestion_text_is_escaped():
    html = _workspace_template()
    assert '${escapeHtml(ps.subject)}' in html
    assert '${escapeHtml(ps.solution)}' in html
    assert '${ps.subject}' not in html
    assert '${ps.solution}' not in html


def test_use_this_fix_copies_by_position_not_inline_text():
    html = _workspace_template()
    assert 'onclick="applySolution(currentSuggestions[${i}].solution)"' in html
    assert "ps.solution.replace" not in html


def test_blank_ticket_is_not_saved(client, fake_db):
    login_as(client, 'Employee', user_id=5)
    response = client.post('/submit', data={
        'ticket_type': 'Issue', 'assigned_group': 'ERP support',
        'subject': '   ', 'description': 'The sales report shows no rows.',
    })
    assert response.headers['Location'].endswith('/submit')
    assert fake_db.executed == []


def test_missing_field_is_not_saved(client, fake_db):
    login_as(client, 'Employee', user_id=5)
    response = client.post('/submit', data={'ticket_type': 'Issue', 'subject': 'Printer offline'})
    assert response.headers['Location'].endswith('/submit')
    assert fake_db.executed == []


def test_submitted_text_is_trimmed(client, fake_db):
    login_as(client, 'Employee', user_id=5)
    client.post('/submit', data={
        'ticket_type': 'Issue', 'assigned_group': 'ERP support',
        'subject': '  Monthly report blank ', 'description': 'No rows. ',
    })
    _, params = next((s, p) for s, p in fake_db.executed if 'INSERT' in s)
    assert params[2:] == ('Monthly report blank', 'No rows.', 'ERP support')


def test_bulk_archive_counts_age_from_closed_date(admin_client, fake_db):
    admin_client.post('/admin/tickets/purge-bulk', data={'days': '90'})
    sql = next(s for s, _ in fake_db.executed if 'is_archived = 1' in s)
    assert 'COALESCE(closed_date, report_date) < %s' in sql


def test_workspace_no_longer_loads_every_closed_ticket(client, fake_db):
    login_as(client, 'Technician', user_id=14)
    client.get('/tech/workspace')
    assert not any("status = 'Closed'" in sql for sql, _ in fake_db.executed)
