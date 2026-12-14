"""Accepting a released ticket adds a note saying who took it over."""
from datetime import datetime

import app as desklogix
from tests.conftest import login_as

NOW = datetime(2026, 12, 6, 2, 54)
RELEASED = '[Released by Fariz Man on 2026-12-06 02:48] Unable to solve this issue, needs another technician.'


def test_no_note_for_a_ticket_that_was_never_released():
    assert desklogix.add_accept_note(None, 'Fariz Man', NOW) is None
    assert desklogix.add_accept_note('Checked the cable', 'Fariz Man', NOW) is None


def test_another_technician_taking_over():
    remarks = desklogix.add_accept_note(RELEASED, 'Dani Danial', NOW)
    assert remarks == RELEASED + '\n[Accepted by Dani Danial on 2026-12-06 02:54]'


def test_same_technician_taking_it_back():
    remarks = desklogix.add_accept_note(RELEASED, 'Fariz Man', NOW)
    assert remarks.endswith('\n[Accepted again by Fariz Man on 2026-12-06 02:54]')


def test_compares_with_the_latest_release_only():
    twice = RELEASED + '\n[Accepted by Dani Danial on 2026-12-06 03:00]' \
        + '\n[Released by Dani Danial on 2026-12-06 04:00] Too many tickets'
    assert desklogix.add_accept_note(twice, 'Dani Danial', NOW).endswith('[Accepted again by Dani Danial on 2026-12-06 02:54]')
    assert desklogix.add_accept_note(twice, 'Fariz Man', NOW).endswith('[Accepted by Fariz Man on 2026-12-06 02:54]')


def test_existing_notes_are_kept():
    remarks = 'Tried reinstalling the driver\n' + RELEASED
    assert desklogix.add_accept_note(remarks, 'Dani Danial', NOW).startswith(remarks + '\n')


def test_accept_route_adds_note_to_released_ticket(client, fake_db):
    login_as(client, 'Technician', user_id=14)
    with client.session_transaction() as s:
        s['name'] = 'Dani Danial'
    fake_db.rows = [{'remarks': RELEASED}]
    client.post('/tech/tickets/accept/7')
    sql, params = fake_db.executed[-1]
    assert sql == 'UPDATE tickets SET remarks = %s WHERE id = %s'
    assert params[0].startswith(RELEASED + '\n[Accepted by Dani Danial on ')
    assert params[1] == 7
    assert fake_db.commits == 1


def test_accept_route_leaves_normal_ticket_remarks_alone(client, fake_db):
    login_as(client, 'Technician', user_id=14)
    fake_db.rows = [{'remarks': None}]
    client.post('/tech/tickets/accept/7')
    assert not any('SET remarks' in sql for sql, _ in fake_db.executed)


def test_failed_accept_adds_no_note(client, fake_db):
    login_as(client, 'Technician', user_id=14)
    fake_db.rows = [{'remarks': RELEASED}]
    fake_db.rowcount = 0
    client.post('/tech/tickets/accept/7')
    assert len(fake_db.executed) == 1
