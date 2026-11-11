"""The 'Resolved' ticket status was retired: closing a ticket sets 'Closed' directly."""
import glob
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE_FILES = ['app.py', 'reports.py', 'schema.sql'] + sorted(
    os.path.relpath(p, ROOT) for p in glob.glob(os.path.join(ROOT, 'templates', '*.html')))

# The status as a value: 'Resolved', "Resolved" or >Resolved< (an option or badge label)
STATUS_PATTERN = re.compile(r"""['">]Resolved['"<]""")


@pytest.mark.parametrize('path', SOURCE_FILES)
def test_resolved_status_not_used(path):
    with open(os.path.join(ROOT, path), encoding='utf-8') as fh:
        matches = [line.strip() for line in fh if STATUS_PATTERN.search(line)]
    assert matches == []


def test_only_closed_counts_as_closed():
    from reports import CLOSED_STATUSES
    assert CLOSED_STATUSES == ('Closed',)


@pytest.mark.parametrize('role, url', [
    ('Admin', '/admin/ticket-history'),
    ('Admin', '/admin/tickets/1'),
    ('Technician', '/tech/history'),
    ('Employee', '/dashboard'),
])
def test_status_pages_render(client, fake_db, role, url):
    from datetime import datetime
    from tests.conftest import login_as
    from tests.test_reports_metrics import make_ticket
    login_as(client, role)
    fake_db.rows = [
        make_ticket(id=1, status='Closed', solution='Replaced toner', remarks='',
                    assigned_date=datetime(2026, 11, 3, 10), closed_date=datetime(2026, 11, 3, 12)),
        make_ticket(id=2, status='Cancel', closed_date=datetime(2026, 11, 4)),
    ]
    response = client.get(url)
    assert response.status_code == 200
    assert 'Resolved' not in response.get_data(as_text=True)


@pytest.mark.parametrize('path', SOURCE_FILES)
def test_resolved_date_column_not_used(path):
    with open(os.path.join(ROOT, path), encoding='utf-8') as fh:
        assert 'resolved_date' not in fh.read()


def test_tech_history_work_duration_uses_closed_date(client, fake_db):
    from datetime import datetime
    from tests.conftest import login_as
    from tests.test_reports_metrics import make_ticket
    login_as(client, 'Technician')
    fake_db.rows = [make_ticket(id=1, status='Closed', solution='Replaced toner', remarks='',
                                assigned_date=datetime(2026, 11, 3, 10), closed_date=datetime(2026, 11, 3, 12))]
    html = client.get('/tech/history').get_data(as_text=True)
    assert '2 <span class="fs-6 text-muted fw-normal">Hours</span>' in html
    assert 'Solution Logged' not in html
    assert '3. Final Status (Closed / Canceled)' in html


def test_tech_history_cancelled_ticket_has_no_work_duration(client, fake_db):
    from datetime import datetime
    from tests.conftest import login_as
    from tests.test_reports_metrics import make_ticket
    login_as(client, 'Technician')
    fake_db.rows = [make_ticket(id=1, status='Cancel', assigned_date=datetime(2026, 11, 3, 10),
                                closed_date=datetime(2026, 11, 3, 12))]
    html = client.get('/tech/history').get_data(as_text=True)
    assert 'Hours</span>' not in html.split('Total Lifecycle')[0]
