from datetime import datetime, timedelta

from reports import INVALID_RANGE_WARNING
from tests.test_reports_metrics import make_ticket


def this_month(day, hour=9):
    now = datetime.now()
    return datetime(now.year, now.month, day, hour)


def test_reports_page_empty(admin_client, fake_db):
    response = admin_client.get('/admin/reports')
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'Created' in html
    assert '—' in html


def test_reports_page_counts(admin_client, fake_db):
    fake_db.rows = [
        make_ticket(id=1, status='Closed', report_date=this_month(1), closed_date=this_month(1, 15),
                    technician_id=7, tech_name='Tech A'),
        make_ticket(id=2, status='In Progress', report_date=this_month(1, 10)),
    ]
    html = admin_client.get('/admin/reports').get_data(as_text=True)
    assert 'data-kpi="created">2<' in html
    assert 'data-kpi="closed">1<' in html
    assert 'data-kpi="open_now">1<' in html
    assert 'data-kpi="avg_resolve">6.0 h<' in html
    assert 'const trend = {' in html
    assert '"created"' in html
    assert 'Hardware support' in html


def test_reports_filters_sql_params(admin_client, fake_db):
    admin_client.get('/admin/reports?period=custom&start=2026-10-01&end=2026-10-31')
    sql, params = fake_db.executed[-1]
    assert params[:2] == (datetime(2026, 10, 1), datetime(2026, 11, 1))
    assert 'report_date' in sql


def test_reports_all_period_has_no_date_params(admin_client, fake_db):
    admin_client.get('/admin/reports?period=all')
    sql, params = fake_db.executed[-1]
    assert params == ()


def test_reports_bad_range_warns(admin_client, fake_db):
    response = admin_client.get('/admin/reports?period=custom&start=2026-10-31&end=2026-10-01')
    assert response.status_code == 200
    assert INVALID_RANGE_WARNING in response.get_data(as_text=True)


def test_reports_group_filter_applied(admin_client, fake_db):
    fake_db.rows = [
        make_ticket(id=1, assigned_group='ERP support', report_date=this_month(1)),
        make_ticket(id=2, assigned_group='Hardware support', report_date=this_month(1)),
    ]
    html = admin_client.get('/admin/reports?group=ERP+support').get_data(as_text=True)
    assert 'data-kpi="created">1<' in html


def test_reports_page_top_problems_and_category_filter(admin_client, fake_db):
    fake_db.rows = [
        make_ticket(id=1, subject='WiFi down', description='', report_date=this_month(1)),
        make_ticket(id=2, subject='No internet', description='', report_date=this_month(1)),
        make_ticket(id=3, subject='SAP error', description='', assigned_group='ERP support', report_date=this_month(1)),
    ]
    html = admin_client.get('/admin/reports').get_data(as_text=True)
    assert 'const topCategories = [["Network / Wi-Fi", 2], ["ERP system", 1]]' in html
    assert '<option value="ERP system"' in html
    filtered = admin_client.get('/admin/reports?category=ERP+system').get_data(as_text=True)
    assert 'data-kpi="created">1<' in filtered


def test_reports_page_breakdowns(admin_client, fake_db):
    fake_db.rows = [
        make_ticket(id=1, status='In Progress', technician_id=7, tech_name='Tech A',
                    requester_department='Finance', report_date=this_month(1)),
    ]
    html = admin_client.get('/admin/reports').get_data(as_text=True)
    assert 'Tech A' in html
    assert 'const departments = [["Finance", 1]]' in html
    assert 'const ages = [[' in html


def test_age_chart_keeps_bucket_order(admin_client, fake_db):
    import json
    import re
    html = admin_client.get('/admin/reports').get_data(as_text=True)
    ages = json.loads(re.search(r'const ages = (.*);', html).group(1))
    assert [label for label, _ in ages] == ['< 1 day', '1–3 days', '3–7 days', '> 7 days']
