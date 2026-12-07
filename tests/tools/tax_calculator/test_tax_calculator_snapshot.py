def test_snapshot(page, test_screenshot):
    page.goto("/tests/tools/tax-calculator")
    calculator = page.get_by_role("group", name="German tax calculator")
    test_screenshot(page, calculator, multiple_screen_sizes=True)
    page.get_by_role("button", name="Refine calculation").click()
    test_screenshot(page, calculator, multiple_screen_sizes=True)
