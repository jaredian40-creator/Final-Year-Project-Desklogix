def test_reports_requires_admin(client):
    response = client.get('/admin/reports')
    assert response.status_code == 302
    assert response.headers['Location'].endswith('/login')
