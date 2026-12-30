"""Rules-based eligibility and EMI calculations.

The result is *indicative only*.  It can never set a loan to approved; only an
authorised officer records a decision through the admin portal.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

TWO_PLACES = Decimal('0.01')


def money(value):
    return Decimal(str(value)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def calculate_emi(principal, annual_rate, months):
    principal = Decimal(str(principal))
    months = int(months)
    if principal <= 0 or months <= 0:
        return Decimal('0.00')
    monthly_rate = Decimal(str(annual_rate)) / Decimal('1200')
    if monthly_rate == 0:
        return money(principal / months)
    factor = (Decimal('1') + monthly_rate) ** months
    emi = principal * monthly_rate * factor / (factor - Decimal('1'))
    return money(emi)


def principal_from_emi(emi, annual_rate, months):
    emi = Decimal(str(emi))
    months = int(months)
    if emi <= 0 or months <= 0:
        return Decimal('0.00')
    monthly_rate = Decimal(str(annual_rate)) / Decimal('1200')
    if monthly_rate == 0:
        return money(emi * months)
    factor = (Decimal('1') + monthly_rate) ** months
    return money(emi * (factor - Decimal('1')) / (monthly_rate * factor))


def age_from_dob(dob):
    if not dob:
        return None
    today = date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


@dataclass
class EligibilityResult:
    eligible: bool
    emi: Decimal
    checks: list = field(default_factory=list)
    reasons: list = field(default_factory=list)
    max_indicative_amount: Decimal = Decimal('0.00')

    def to_dict(self):
        return {
            'eligible': self.eligible,
            'indicative_emi': str(self.emi),
            'checks': self.checks,
            'reasons': self.reasons,
            'max_indicative_amount': str(self.max_indicative_amount),
            'disclaimer': ('This is an indicative assessment only. Final approval is made '
                           'by an authorised bank officer after verification.'),
        }


def assess(product, policy, *, amount, tenure_months, monthly_income, employment_type,
           employment_months, existing_obligations, age=None):
    amount = money(amount)
    monthly_income = money(monthly_income)
    existing_obligations = money(existing_obligations)
    tenure_months = int(tenure_months)
    checks = []

    def add(name, passed, message, blocking=True):
        checks.append({'name': name, 'passed': bool(passed), 'message': message,
                       'blocking': blocking})

    add('amount_min', amount >= product.min_amount,
        f'Minimum amount is ₹{product.min_amount:,.2f}.')
    add('amount_max', amount <= product.max_amount,
        f'Maximum amount is ₹{product.max_amount:,.2f}.')
    add('tenure_range', product.min_tenure_months <= tenure_months <= product.max_tenure_months,
        f'Tenure must be between {product.min_tenure_months} and '
        f'{product.max_tenure_months} months.')
    add('income', monthly_income >= policy.min_monthly_income,
        f'Minimum monthly income is ₹{policy.min_monthly_income:,.2f}.')
    add('employment_duration', employment_months >= policy.min_employment_months,
        f'Minimum employment duration is {policy.min_employment_months} months.')
    add('employment_type', policy.allows_employment_type(employment_type),
        'This employment type is supported for the product.')

    if age is None:
        add('age', True, 'Date of birth is not on file; the officer will verify age.',
            blocking=False)
    else:
        add('age', policy.min_age <= age <= policy.max_age,
            f'Applicant age must be between {policy.min_age} and {policy.max_age} years.')

    emi = calculate_emi(amount, product.annual_interest_rate, tenure_months)
    max_affordable_emi = (monthly_income * Decimal(str(policy.max_dti_ratio))
                          - existing_obligations)
    add('debt_to_income', emi <= max_affordable_emi,
        f'Estimated EMI ₹{emi:,.2f} must fit within the policy debt-to-income limit.')

    multiple_cap = monthly_income * Decimal(str(policy.max_loan_multiple))
    add('loan_to_income', amount <= multiple_cap,
        f'Maximum loan is {policy.max_loan_multiple} times monthly income '
        f'(₹{multiple_cap:,.2f}).')

    reasons = [check['message'] for check in checks
               if not check['passed'] and check['blocking']]
    eligible = not reasons

    affordable_principal = principal_from_emi(
        max(max_affordable_emi, Decimal('0')),
        product.annual_interest_rate, tenure_months,
    )
    max_indicative = min(product.max_amount, multiple_cap, affordable_principal)
    max_indicative = max(max_indicative, Decimal('0.00'))

    return EligibilityResult(
        eligible=eligible,
        emi=emi,
        checks=checks,
        reasons=reasons,
        max_indicative_amount=money(max_indicative),
    )


def _add_months(source, months):
    month = source.month - 1 + months
    year = source.year + month // 12
    month = month % 12 + 1
    day = min(source.day, [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28,
                           31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
    return date(year, month, day)


def build_repayment_schedule(principal, annual_rate, months, start_date=None):
    """Equal-monthly-instalment schedule for the simulated loan."""
    start_date = start_date or date.today()
    principal = Decimal(str(principal))
    months = int(months)
    monthly_rate = Decimal(str(annual_rate)) / Decimal('1200')
    emi = calculate_emi(principal, annual_rate, months)
    balance = principal
    rows = []
    for installment in range(1, months + 1):
        interest = money(balance * monthly_rate)
        principal_component = money(emi - interest)
        if installment == months or principal_component > balance:
            principal_component = money(balance)
        balance = money(balance - principal_component)
        rows.append({
            'installment_number': installment,
            'due_date': _add_months(start_date, installment),
            'principal': principal_component,
            'interest': interest,
            'total': money(principal_component + interest),
        })
        if balance <= 0:
            break
    return rows
