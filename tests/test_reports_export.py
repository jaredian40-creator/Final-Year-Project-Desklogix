import csv
import io
from datetime import datetime

from reports import parse_filters, tickets_to_csv
from tests.test_reports_metrics import NOV, make_ticket
from tests.test_reports_route import this_month

HEADER = ['ID', 'Subject', 'Type', 'Category', 'Support Group', 'Status', 'Requester', 'Department',
          'Technician', 'Reported', 'Assigned', 'Closed', 'Resolution (hours)']


def read_csv(text):
    return list(csv.reader(io.StringIO(text)))


def test_csv_header_and_row():
    t = make_ticket(id=42, status='Closed', category='Printer / Scanner', tech_name='Tech A',
                    assigned_date=datetime(2026, 11, 3, 10, 0), closed_date=datetime(2026, 11, 3, 15, 30))
    rows = read_csv(tickets_to_csv([t], NOV))
    assert rows[0] == HEADER
    assert rows[1] == ['42', 'Printer jam', 'Issue', 'Printer / Scanner', 'Hardware support', 'Closed', 'Employee',
                       'Finance', 'Tech A', '2026-11-03 09:00', '2026-11-03 10:00', '2026-11-03 15:30', '6.5']


def test_csv_only_created_in_period_and_sorted():
    tickets = [
        make_ticket(id=2, report_date=datetime(2026, 11, 9)),
        make_ticket(id=1, report_date=datetime(2026, 11, 2)),
        make_ticket(id=3, report_date=datetime(2026, 10, 2)),
    ]
    rows = read_csv(tickets_to_csv(tickets, NOV))
    assert [r[0] for r in rows[1:]] == ['1', '2']


def test_csv_blank_for_missing_values():
    rows = read_csv(tickets_to_csv([make_ticket(category=None, tech_name=None)], NOV))
    assert rows[1][3] == ''
    assert rows[1][8] == ''
    assert rows[1][10:] == ['', '', '']


def test_csv_escapes_formula():
    t = make_ticket(subject='=HYPERLINK("http://evil.example","click")', requester_name='+Bob')
    row = read_csv(tickets_to_csv([t], NOV))[1]
    assert row[1] == '\'=HYPERLINK("http://evil.example","click")'
    assert row[6] == "'+Bob"


def test_export_requires_admin(client):
    response = client.get('/admin/reports/export.csv')
    assert response.status_code == 302


def test_export_route_content_type(admin_client, fake_db):
    fake_db.rows = [make_ticket(id=7, report_date=this_month(1))]
    response = admin_client.get('/admin/reports/export.csv?period=month&group=Hardware+support')
    assert response.status_code == 200
    assert response.mimetype == 'text/csv'
    assert response.headers['Content-Disposition'].startswith('attachment; filename=desklogix-report-month-')
    rows = read_csv(response.get_data(as_text=True))
    assert rows[1][0] == '7'


def test_export_link_keeps_filters(admin_client, fake_db):
    html = admin_client.get('/admin/reports?period=year&group=ERP+support').get_data(as_text=True)
    assert '/admin/reports/export.csv?period=year&amp;group=ERP+support' in html
