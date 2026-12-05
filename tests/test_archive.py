"""Bulk maintenance purge archives tickets (is_archived = 1); the single-ticket purge still deletes."""
import os

from tests.conftest import login_as

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _write_sql(fake_db):
    return [sql for sql, _ in fake_db.executed if 'SELECT' not in sql.upper()]


def test_bulk_purge_archives_instead_of_deleting(admin_client, fake_db):
    admin_client.post('/admin/tickets/purge-bulk', data={'days': '365'})
    (sql,) = _write_sql(fake_db)
    assert 'DELETE' not in sql.upper()
    assert 'is_archived = 1' in sql
    assert fake_db.commits == 1


def test_bulk_purge_only_touches_finished_unarchived_tickets(admin_client, fake_db):
    admin_client.post('/admin/tickets/purge-bulk', data={'days': '365'})
    (sql,) = _write_sql(fake_db)
    assert "status IN ('Closed', 'Cancel')" in sql
    assert 'is_archived = 0' in sql


def test_bulk_purge_rejects_short_retention(admin_client, fake_db):
    admin_client.post('/admin/tickets/purge-bulk', data={'days': '7'})
    assert fake_db.executed == []


def test_single_purge_still_deletes_finished_ticket(admin_client, fake_db):
    admin_client.post('/admin/tickets/12/purge')
    (sql,) = _write_sql(fake_db)
    assert 'DELETE FROM tickets' in sql
    assert "status IN ('Closed', 'Cancel')" in sql


def test_purge_requires_admin(client, fake_db):
    login_as(client, 'Technician')
    client.post('/admin/tickets/purge-bulk', data={'days': '365'})
    client.post('/admin/tickets/12/purge')
    assert fake_db.executed == []


def _history_ticket(id, archived):
    return {'id': id, 'subject': f'Ticket {id}', 'ticket_type': 'Issue', 'status': 'Closed',
            'solution': None, 'assigned_group': None, 'report_date': None, 'closed_date': None,
            'requester_name': None, 'requester_email': None, 'tech_name': None, 'is_archived': archived}


def test_history_page_hides_archived_tickets(admin_client, fake_db):
    fake_db.rows = [_history_ticket(1, 0), _history_ticket(2, 1)]
    html = admin_client.get('/admin/ticket-history').get_data(as_text=True)
    assert '#1</td>' in html
    assert '#2</td>' not in html


def test_archived_view_lists_only_archived_tickets(admin_client, fake_db):
    fake_db.rows = [_history_ticket(1, 0), _history_ticket(2, 1)]
    html = admin_client.get('/admin/ticket-history?view=archived').get_data(as_text=True)
    assert '#2</td>' in html
    assert '#1</td>' not in html
    assert '/admin/tickets/2/restore' in html


def test_active_view_has_no_restore_button(admin_client, fake_db):
    fake_db.rows = [_history_ticket(1, 0)]
    html = admin_client.get('/admin/ticket-history').get_data(as_text=True)
    assert '/restore' not in html


def test_archived_toggle_shows_count(admin_client, fake_db):
    fake_db.rows = [_history_ticket(1, 0), _history_ticket(2, 1), _history_ticket(3, 1)]
    html = admin_client.get('/admin/ticket-history').get_data(as_text=True)
    assert 'Archived (2)' in html


def test_restore_unarchives_ticket(admin_client, fake_db):
    response = admin_client.post('/admin/tickets/2/restore')
    (sql,) = _write_sql(fake_db)
    _, params = fake_db.executed[0]
    assert 'is_archived = 0' in sql.split('WHERE')[0]
    assert 'is_archived = 1' in sql.split('WHERE')[1]
    assert params == (2,)
    assert fake_db.commits == 1
    assert response.headers['Location'].endswith('/admin/ticket-history?view=archived')


def test_restore_requires_admin(client, fake_db):
    login_as(client, 'Technician')
    client.post('/admin/tickets/2/restore')
    assert fake_db.executed == []


def test_restore_reports_missing_ticket(admin_client, fake_db):
    fake_db.rowcount = 0
    admin_client.post('/admin/tickets/99/restore')
    with admin_client.session_transaction() as s:
        assert s['_flashes'][0][0] == 'warning'


def test_single_purge_returns_to_archived_view(admin_client, fake_db):
    response = admin_client.post('/admin/tickets/2/purge', data={'view': 'archived'})
    assert response.headers['Location'].endswith('/admin/ticket-history?view=archived')


def test_single_purge_ignores_unknown_view(admin_client, fake_db):
    response = admin_client.post('/admin/tickets/2/purge', data={'view': 'evil'})
    assert response.headers['Location'].endswith('/admin/ticket-history')


def test_bulk_modal_says_tickets_are_kept(admin_client, fake_db):
    html = admin_client.get('/admin/ticket-history').get_data(as_text=True)
    bulk_modal = html[html.index('id="bulkPurgeModal"'):]
    assert 'permanently deleted' not in bulk_modal
    assert 'stay in the database' in bulk_modal


def test_reports_still_include_archived_tickets(admin_client, fake_db):
    admin_client.get('/admin/reports')
    sql, _ = fake_db.executed[0]
    assert 'is_archived' not in sql


def test_schema_has_is_archived_column():
    with open(os.path.join(ROOT, 'schema.sql'), encoding='utf-8') as fh:
        assert 'is_archived' in fh.read()

