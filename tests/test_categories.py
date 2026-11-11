import pytest

from reports import PROBLEM_CATEGORIES, detect_category, tag_categories
from tests.conftest import login_as
from tests.test_reports_metrics import make_ticket


@pytest.mark.parametrize('subject, description, expected', [
    ('Printer jam', '', 'Printer / Scanner'),
    ("Can't print my invoice", 'The office printer shows an error', 'Printer / Scanner'),
    ('WiFi keeps dropping', 'No internet connection since morning', 'Network / Wi-Fi'),
    ('Forgot password', 'My account is locked', 'Login / Password'),
    ('Cannot connect to VPN', 'Remote access fails from home', 'VPN / Remote access'),
    ('Outlook not syncing', 'Emails stuck in outbox', 'Email / Outlook'),
    ('Second monitor black', 'HDMI cable plugged in but no display', 'Monitor / Display'),
    ('Laptop very slow', 'It freezes when I open apps', 'Laptop / Desktop'),
    ('Mouse not working', 'The USB mouse stopped responding', 'Keyboard / Mouse / Peripherals'),
    ('Excel crashes', 'Excel closes when opening a big file', 'Microsoft Office'),
    ('Please install Zoom', 'Need the software installed for meetings', 'Software installation'),
    ('No access to shared drive', 'The mapped drive S: is missing', 'Shared drive / File server'),
    ('Desk phone dead', 'Extension 204 has no dial tone', 'Phone / Telephony'),
    ('SAP error on payroll', 'ERP shows an error when posting', 'ERP system'),
    ('Need new chair', 'My chair is broken', 'Other'),
])
def test_detect_category(subject, description, expected):
    assert detect_category(subject, description) == expected


def test_detect_category_whole_words_only():
    # "password" must not count as the Office keyword "word"
    assert detect_category('Reset password', '') == 'Login / Password'


def test_detect_category_handles_missing_text():
    assert detect_category(None, None) == 'Other'


def test_detect_category_is_case_insensitive():
    assert detect_category('PRINTER BROKEN!!', '') == 'Printer / Scanner'


def test_categories_list_ends_with_other():
    assert PROBLEM_CATEGORIES[-1] == 'Other'
    assert len(PROBLEM_CATEGORIES) == len(set(PROBLEM_CATEGORIES))


def test_tag_categories_sets_category_on_each_ticket():
    tickets = [make_ticket(id=1, subject='VPN down', description=''), make_ticket(id=2, subject='Chair', description='')]
    tag_categories(tickets)
    assert [t['category'] for t in tickets] == ['VPN / Remote access', 'Other']


def test_submit_has_no_category_field(client, fake_db):
    login_as(client, 'Employee', user_id=5)
    html = client.get('/submit').get_data(as_text=True)
    assert 'name="category"' not in html


def test_submit_saves_without_category(client, fake_db):
    login_as(client, 'Employee', user_id=5)
    response = client.post('/submit', data={
        'ticket_type': 'Issue', 'assigned_group': 'ERP support',
        'subject': 'Monthly report blank', 'description': 'The sales report shows no rows.',
    })
    assert response.headers['Location'].endswith('/dashboard')
    sql, params = next((s, p) for s, p in fake_db.executed if 'INSERT' in s)
    assert 'category' not in sql
    assert fake_db.commits == 1


def test_report_query_selects_description_not_category(admin_client, fake_db):
    admin_client.get('/admin/reports')
    sql, _ = fake_db.executed[-1]
    assert 't.description' in sql
    assert 't.category' not in sql
