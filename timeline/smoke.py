import os
from threading import Thread
from unittest.mock import patch
from wsgiref.simple_server import make_server

from playwright.sync_api import expect, sync_playwright
from server import application

user = 'smoke-user'
password = 'local-smoke-test-only-not-a-secret'
with patch.dict(os.environ, {'TIMELINE_USER': user, 'TIMELINE_PASSWORD': password}):
    with make_server('127.0.0.1', 0, application) as httpd:
        worker = Thread(target=httpd.serve_forever, daemon=True)
        worker.start()
        try:
            url = f'http://127.0.0.1:{httpd.server_port}/'
            with sync_playwright() as p:
                browser = p.chromium.launch()
                guest = browser.new_page()
                response = guest.request.get(url)
                assert response.status == 401, response.status
                assert response.headers['www-authenticate'].startswith('Basic ')
                assert '<html' not in response.text()
                guest.close()
                page = browser.new_page(http_credentials={'username': user, 'password': password})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                assert page.goto(url, wait_until='load').status == 200
                expect(page.get_by_role('heading', name='Apollyon Timeline')).to_be_visible()
                for kind, note in [('interaction', 'First touch'), ('milestone achieved', 'Smoke milestone')]:
                    page.locator('#project').fill('Smoke project')
                    page.locator('#kind').select_option(kind)
                    page.locator('#note').fill(note)
                    page.get_by_role('button', name='Log event').click()
                page.reload(wait_until='load')
                expect(page.locator('#stats')).to_contain_text('Sessions: 1')
                expect(page.locator('#stats')).to_contain_text('Interactions: 1')
                expect(page.locator('#stats')).to_contain_text('Milestones achieved: 1')
                page.locator('#filter').select_option('Smoke project')
                page.locator('#type').select_option('milestone achieved')
                expect(page.locator('#history li')).to_have_count(1)
                expect(page.locator('#history li')).to_contain_text('Smoke milestone')
                assert not errors, errors
                browser.close()
        finally:
            httpd.shutdown()
            worker.join()
