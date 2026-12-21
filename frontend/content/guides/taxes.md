---
title: How taxes work in Germany
short_title: Taxes in Germany
description: Information about income tax, health insurance and other German taxes, and ways to pay less taxes.
date_created: 2023-10-30
---

This guide explains how taxes work in Germany, and how to pay less taxes.

{% tableOfContents %}

## Tax calculator

This tax calculator shows your salary after taxes. It works for employees, students and freelancers.

{% tool "tax-calculator", static=True %}

## The taxes you pay in Germany

All German residents must pay taxes. These are the taxes to pay:

- [Income and wage tax](#income-and-wage-tax) (*Einkommensteuer*, *Lohnsteuer*)
- [Health insurance](#health-insurance) (*Krankenversicherung*)
- [Long-term care insurance](#long-term-care-insurance) (*Pflegeversicherung*)
- [Public pension insurance](#public-pension-insurance) (*gesetzliche Rentenversicherung*)
- [Unemployment insurance](#unemployment-insurance) (*Arbeitslosenversicherung*)
- [Church tax](#church-tax) (*Kirchensteuer*)
- [Solidarity surcharge](#solidarity-surcharge) (*Solidaritätszuschlag*)

If you are an employee, your employer collects taxes directly from your paycheck. If you are self-employed, you pay taxes by [bank transfer](/glossary/SEPA-%C3%9Cberweisung) or [direct debit](/glossary/SEPA-Lastschriftmandat).

Income from investments is taxed differently.[^3] You pay:

- Capital gains tax (*[[Kapitalertragsteuer]]*)
- [Church tax](#church-tax) (*Kirchensteuer*)
- [Solidarity surcharge](#solidarity-surcharge) (*Solidaritätszuschlag*)

### Income and wage tax

All German residents pay income tax (*[[Einkommensteuer]]*). This tax is a percentage of your income. It's a progressive tax, so if you earn more, you pay a bigger percentage of your income.[^2]

If you earn less than €{{GRUNDFREIBETRAG|cur}} per year, you pay no income tax. If you earn the [median income](/guides/salaries-in-germany#median-income), your income tax is around 18% of your income. The maximum income tax is 45% of your income.[^0] In 2027, it might become {{INCOME_TAX_MAX_RATE}}%.{{ fail_on('2027-02')}}

**If you are an employee**, you pay a wage tax (*[[Lohnsteuer]]*) on every paycheck. This is a prepayment of your *estimated* income tax. If you pay too much wage tax, you can make a [tax declaration](/glossary/Steuererklärung) and get money back.

Usually, tips are not taxed.[^5]

### Health insurance

All German residents must have health insurance (*[[Krankenversicherung]]*). Health insurance pays for your healthcare when you are sick.

There are three types of health insurance:

- [Public health insurance](/glossary/gesetzliche%20Krankenversicherung). It costs a percentage of your income.
- [Private health insurance](/glossary/private%20Krankenversicherung). The cost is set by the health insurer.
- [[Expat health insurance]]. The cost is set by the health insurer.

If you are an employee, your employer pays half of it. If you earn less than €{{GKV_FAMILIENVERSICHERUNG_MAX_INCOME|cur}} per month, you can use your parents' or spouse's health insurance for free. Students get a cheaper tariff.

{% tool "health-insurance-calculator" %}

**[How to choose health insurance ➞](/guides/german-health-insurance)**

### Long-term care insurance

Long-term care insurance (*[[Pflegeversicherung]]*) pays for your healthcare when you are old. It costs {{PFLEGEVERSICHERUNG_MIN_RATE}}% to {{PFLEGEVERSICHERUNG_MAX_RATE}}% of your income. If you have a job, your employer pays {{ PFLEGEVERSICHERUNG_EMPLOYER_RATE }}% and you pay the rest.

Use my [health insurance calculator](/tools/health-insurance-calculator) to calculate your *Pflegeversicherung*.

### Public pension insurance

All employees must pay into the [public pension system](/glossary/gesetzliche%20Rentenversicherung). It costs {{RV_BASE_RATE}}% of your income.

If you are an employee, your employer pays half of it, so you pay {{RV_EMPLOYEE_CONTRIBUTION}}%.

If you are self-employed, public pension insurance is usually optional. If you don't pay public pension insurance, you must make your own retirement plans.

### Unemployment insurance

Unemployment insurance (*[[Arbeitslosenversicherung]]*) pays a percentage of your salary if you [lose your job](/guides/losing-your-job).

It costs {{ARBEITSLOSENVERSICHERUNG_EMPLOYEE_RATE}}% of your income. The maximum cost is €{{(BEITRAGSBEMESSUNGSGRENZE * ARBEITSLOSENVERSICHERUNG_EMPLOYEE_RATE / 100 / 12)|cur}} per month.[^6]

### Church tax

If you are a member of certain churches, you pay a church tax. It's a percentage of your income tax. You also pay church tax on investment income.[^7]

If you live in Baden-Württemberg or Bavaria, it's {{CHURCH_TAX_RATE_BW_BY}}% of your [income tax](/glossary/Einkommensteuer). In other states it's {{CHURCH_TAX_RATE}}% of your income tax.

You stop paying church tax by leaving the church.

### Solidarity surcharge

If you pay more than €{{SOLIDARITY_TAX_MILDERUNGSZONE_MIN_INCOME_TAX|cur}} per year in [income tax](/glossary/Einkommensteuer), you must pay a solidarity surcharge (*[[Solidaritätszuschlag]]*). It's a percentage of your income tax. You also pay a solidarity surcharge on investment income.[^7]

**[German tax calculator ➞](/tools/tax-calculator)**

### Capital gains tax

The capital gains tax (*[[Kapitalertragsteuer]]*) is a {{CAPITAL_GAINS_TAX_RATE}}% tax on profits from investments. It applies to profit, interest and dividends from stocks, ETFs and other investments. It does not apply to cryptocurrencies.[^4] The first €{{CAPITAL_GAINS_FREIBETRAG|cur}} per year are tax-free.[^8]

Most German brokers deduct this tax automatically when you sell stocks or receive dividends.

You must also pay [church tax](/glossary/Kirchensteuer) and a [solidarity surcharge](/glossary/Solidaritätszuschlag) on investments.[^7]

## Other taxes

All German households must pay the [TV tax](/glossary/Rundfunkbeitrag). If you run a business, you might need to pay the [trade tax](/glossary/Gewerbesteuer). Most things you buy have the [value added tax](/glossary/Umsatzsteuer) included in the price. There is also the [vehicle tax](/glossary/Kraftfahrzeugsteuer), the [dog tax](/glossary/Hundesteuer), [property tax](/glossary/Grundsteuer) and a few others.

## Taxes for businesses

If you are self-employed, you must pay...

- [Income tax](#income-and-wage-tax)
- [Health insurance](#health-insurance)
- [Long-term care insurance](#long-term-care-insurance)
- [Church tax](#church-tax)
- [Solidarity surcharge](#solidarity-surcharge)

You can choose to pay...

- [Unemployment insurance](/glossary/Arbeitslosenversicherung). If you don't pay for it, you don't get [unemployment benefits](/glossary/ALG%20I).
- [Public pension insurance](/glossary/gesetzliche%20Rentenversicherung). If you don't pay for it, you don't get a public pension. You must make your own retirement plans.

Your business must also pay...

- [Trade tax](/glossary/Gewerbesteuer) - [More information](/guides/gewerbesteuer)
- [Value Added Tax](/glossary/Umsatzsteuer) (VAT) - [More information](/guides/value-added-tax)
- [[IHK]] membership fee (if you have a *[[Gewerbe]]*) - [Fee calculator](https://www.ihk.de/berlin/ueber-uns/mitgliedschaft-und-beitrag/das-verfahren-der-beitragserhebung/beitragsberechnung-2280534)

**[Cost of running a business ➞](/guides/start-a-business-in-germany#cost-of-running-a-business)**

Since you are self-employed, your employer does not pay half of your health insurance, pension insurance or unemployment insurance. This means that you pay twice as much for social contributions.

## German tax classes

Your tax class affects how your [wage tax](/glossary/Lohnsteuer) is calculated. It does not affect how much [income tax](/glossary/Einkommensteuer) you pay. It only changes how much income tax you pay *in advance*, as wage tax.

You can change your tax class online with [[ELSTER]]. If you are self-employed, you might not have a tax class, because you don't need to calculate your wage tax.[^1]

There are 6 tax classes:

- **Tax class 1**  
    If you are not married, and you are not in any other tax class.
- **Tax class 2**  
    If you are not married, and you raise children alone. You get more tax benefits.
- **Tax class 3**  
    If you are married, and you earn more than your spouse. If you are in tax class 3, your spouse is in tax class 5.
- **Tax class 4**  
    If you are married, and you and your spouse have similar incomes. If you are in tax class 4, your spouse is also in tax class 4.
- **Tax class 5**  
    If you are married, and you earn less than your spouse. If you are in tax class 5, your spouse is in tax class 3.
- **Tax class 6**  
    This is the tax class for a second job. If you don't have a tax ID, your employer might put you in tax class 6. You have no tax benefits, and you pay more wage tax.

## How to pay less taxes

**[How to pay less taxes ➞](/guides/saving-money-germany#taxes-and-social-contributions)**

## Need help?

A tax advisor can answer your questions and help you file your German taxes correctly. You can also call or email your local *[[Finanzamt]]*. For small questions, ask on [our forum](/forum).

**[English-speaking tax advisors in Berlin ➞](/guides/english-speaking-steuerberater-berlin)**

**[Find your Finanzamt ➞](/out/finanzamt-finder)**

[^0]: [§ 32a EStG](https://www.buzer.de/32a_EStG.htm)
[^1]: [selbststaendig.de](https://www.selbststaendig.de/wissen/steuerklasse-fuer-selbststaendige)
[^2]: [§ 32a EStG](https://www.buzer.de/32a_EStG.htm)
[^3]: [§ 32d EStG](https://www.buzer.de/32d_EStG.htm)
[^4]: [pandotax.de](https://pandotax.de/rechtliches/kryptowaehrung-steuererklaerung/#wie-lautet-das-aktuelle-urteil-zur-steuerpflicht) (March 2026), [steuern.de](https://www.steuern.de/bitcoin-steuer) (2025)
[^5]: [orderbird.com](https://www.orderbird.com/blog/trinkgeld-versteuern/#anker2)
[^6]: {{ARBEITSLOSENVERSICHERUNG_EMPLOYEE_RATE}}% of the *[[Beitragsbemessungsgrenze]]*
[^7]: [lexware.de](https://www.lexware.de/wissen/unternehmerlexikon/kapitalertragsteuer/#:~:text=zuzuglich%20solidaritatszuschlag%20von%205%2C5%20prozent%20und%20gegebenenfalls%208%20oder%209%20prozent%20kirchensteuer%20liegt) (March 2026)
[^8]: [lexware.de](https://www.lexware.de/wissen/unternehmerlexikon/kapitalertragsteuer/#:~:text=%20was%20ist%20der%20sparerfreibetrag%3F%20) (March 2026)