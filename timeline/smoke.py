from playwright.sync_api import sync_playwright, expect

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto('http://127.0.0.1:8765/', wait_until='load')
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
