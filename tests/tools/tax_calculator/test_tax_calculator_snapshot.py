from playwright.sync_api import expect


def test_snapshot(page, test_screenshot):
    page.goto("/tests/tools/tax-calculator")
    calculator = page.get_by_role("group", name="German tax calculator")
    test_screenshot(page, calculator, multiple_screen_sizes=True)
    page.get_by_role("button", name="Refine calculation").click()
    test_screenshot(page, calculator, multiple_screen_sizes=True)


def test_snapshot_unemployed(page, test_screenshot):
    page.goto("/tests/tools/tax-calculator")
    calculator = page.get_by_role("group", name="German tax calculator")
    calculator.get_by_role("button", name="Refine calculation").click()
    calculator.get_by_label("Occupation").select_option("unemployed")
    calculator.get_by_role("button", name="Hide settings").click()
    test_screenshot(page, calculator, multiple_screen_sizes=True)


def test_income_change_switches_occupation(page):
    page.goto("/tests/tools/tax-calculator")
    calculator = page.get_by_role("group", name="German tax calculator")
    calculator.get_by_role("button", name="Refine calculation").click()

    income_slider = calculator.locator(".range-input input[type='range']")
    income_text = calculator.locator("input.income-input").first
    occupation = calculator.get_by_label("Occupation")

    occupation.select_option("unemployed")
    expect(income_slider).to_have_value("0")
    expect(income_text).to_have_value("0")
    income_text.fill("30000")
    expect(occupation).to_have_value("employee")

    occupation.select_option("studentUnemployed")
    expect(income_text).to_have_value("0")
    income_text.fill("10000")
    expect(occupation).to_have_value("studentEmployee")


def test_income_preserved_across_reload_when_unemployed(page):
    page.goto("/tests/tools/tax-calculator")
    calculator = page.get_by_role("group", name="German tax calculator")
    calculator.get_by_role("button", name="Refine calculation").click()

    income_text = calculator.locator("input.income-input").first
    initial_text_value = income_text.input_value()
    assert initial_text_value != "0"

    calculator.get_by_label("Occupation").select_option("unemployed")
    page.reload()
    calculator.get_by_role("button", name="Refine calculation").click()
    calculator.get_by_label("Occupation").select_option("employee")
    expect(income_text).to_have_value(initial_text_value)
