"""Synthetic Indian-style records, valid-format identifiers and per-field value formatting."""
from datetime import date, datetime
import random
import re

import pandas as pd
from faker import Faker

# ---------------------------------------------------------------- Verhoeff (Aadhaar check digit)
_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6], [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4], [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2], [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]
_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def verhoeff_check_digit(digits: str) -> int:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return _INV[c]


def verhoeff_valid(number: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def aadhaar(rng: random.Random) -> str:
    """12-digit Aadhaar-format number (first digit 2-9) with a valid Verhoeff check digit.
    Format-valid test data only; not a real person's number."""
    body = str(rng.randint(2, 9)) + ''.join(str(rng.randint(0, 9)) for _ in range(10))
    n = body + str(verhoeff_check_digit(body))
    return f'{n[:4]} {n[4:8]} {n[8:]}'


def pan(rng: random.Random, surname: str = '') -> str:
    """PAN-format number: AAA + P (individual) + surname initial + 4 digits + check letter."""
    letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    initial = (re.sub(r'[^A-Za-z]', '', surname)[:1] or rng.choice(letters)).upper()
    return (''.join(rng.choice(letters) for _ in range(3)) + 'P' + initial
            + ''.join(str(rng.randint(0, 9)) for _ in range(4)) + rng.choice(letters))


# ---------------------------------------------------------------- synthetic data
def synthetic(n: int, seed=None) -> pd.DataFrame:
    rng = random.Random(seed)
    fake = Faker('en_IN')
    fake.seed_instance(seed if seed is not None else rng.randint(0, 10**9))
    rows = []
    for i in range(1, n + 1):
        gender = rng.choice(['Male', 'Female'])
        first = fake.first_name_male() if gender == 'Male' else fake.first_name_female()
        last = fake.last_name()
        dob = fake.date_of_birth(minimum_age=18, maximum_age=75)
        city, state = fake.city(), fake.state()
        rows.append({
            'ID': f'TEST-{i:05d}',
            'FIRST_NAME': first, 'LAST_NAME': last, 'NAME': f'{first} {last}',
            'FATHER_NAME': f'{fake.first_name_male()} {last}',
            'DOB': dob.strftime('%d-%m-%Y'), 'GENDER': gender,
            'MARITAL_STATUS': rng.choice(['Single', 'Married']),
            'ADDRESS': fake.street_address().replace('\n', ', '),
            'CITY': city, 'STATE': state, 'PINCODE': str(rng.randint(110001, 855999)),
            'PHONE': str(rng.choice([6, 7, 8, 9])) + ''.join(str(rng.randint(0, 9)) for _ in range(9)),
            'EMAIL': f'{first}.{last}{rng.randint(1, 999)}@example.com'.lower(),
            'PAN': pan(rng, last), 'AADHAAR': aadhaar(rng),
            'PHOTO': '', 'SIGNATURE': '',
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- formatting
DATE_FORMATS = {
    'DD-MM-YYYY': '%d-%m-%Y', 'DD/MM/YYYY': '%d/%m/%Y', 'DD.MM.YYYY': '%d.%m.%Y',
    'YYYY-MM-DD': '%Y-%m-%d', 'MM/DD/YYYY': '%m/%d/%Y', 'DDMMYYYY': '%d%m%Y',
    'DD MMM YYYY': '%d %b %Y', 'DD Month YYYY': '%d %B %Y',
}
_PARSE = ['%d-%m-%Y', '%d/%m/%Y', '%d.%m.%Y', '%Y-%m-%d', '%d %b %Y', '%d %B %Y', '%d%m%Y', '%Y/%m/%d']


def parse_date(text: str):
    text = str(text).strip()
    for fmt in _PARSE:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    try:
        return pd.to_datetime(text, dayfirst=True).date()
    except Exception:
        return None


def format_value(value: str, field: dict, today: date = None) -> str:
    """Apply a field's formatting options. Order: derive → date format → case → mask → prefix/suffix."""
    value = str(value or '')
    if not value:
        return value
    derive = field.get('derive') or ''
    if derive == 'age':
        d = parse_date(value)
        if d:
            t = today or date.today()
            value = str(t.year - d.year - ((t.month, t.day) < (d.month, d.day)))
    elif derive == 'initials':
        value = ''.join(w[0] for w in value.split() if w).upper()
    elif derive == 'first_word':
        value = value.split()[0] if value.split() else value
    elif derive == 'last_word':
        value = value.split()[-1] if value.split() else value
    elif derive == 'digits':
        value = re.sub(r'\D', '', value)
    fmt = field.get('date_format') or ''
    if fmt in DATE_FORMATS:
        d = parse_date(value)
        if d:
            value = d.strftime(DATE_FORMATS[fmt])
    case = field.get('case') or ''
    if case == 'upper':
        value = value.upper()
    elif case == 'lower':
        value = value.lower()
    elif case == 'title':
        value = value.title()
    try:
        keep = int(field.get('mask_keep') or 0)
    except (TypeError, ValueError):
        keep = 0
    if keep > 0:
        alnum = [i for i, ch in enumerate(value) if ch.isalnum()]
        hide = set(alnum[:-keep]) if len(alnum) > keep else set()
        value = ''.join('X' if i in hide else ch for i, ch in enumerate(value))
    return f"{field.get('prefix') or ''}{value}{field.get('suffix') or ''}"


TRUTHY = {'y', 'yes', 'true', '1', 'x', '✓', '✔', 'checked', 'on', 't'}


def is_checked(value: str, field: dict) -> bool:
    """Checkbox rule: if 'check_value' is set, tick when the value equals any of its comma-separated
    options (case-insensitive); otherwise tick for yes/true/1/x."""
    value = str(value or '').strip().lower()
    wanted = [w.strip().lower() for w in str(field.get('check_value') or '').split(',') if w.strip()]
    if wanted:
        return value in wanted
    return value in TRUTHY
