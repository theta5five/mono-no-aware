"""How much the law lets you put into each kind of retirement account in a year.

All read from the IRS's own papers on 2026-12-27: Notice 2026-66 and news release IR-2025-111 (workplace plans, IRAs, Roth), Rev. Proc. 2025-19
and 2026-24 (HSA). A year that isn't here has no limit the app knows; the pages say so instead of guessing.
"""
# {year: (everybody, added from 50 on, added from 60 to 63 instead)}
SIMPLE = {2024: (1600000, 350000, 350000), 2025: (1650000, 350000, 525000), 2026: (1700000, 400000, 525000), 2027: (1750000, 400000, 525000)}
SIMPLE_SMALL = {2026: (1810000, 385000, 525000), 2027: (1910000, 385000, 525000)}            # certain employers, mostly those with 25 people or fewer
PLAN401 = {2024: (2300000, 750000, 750000), 2025: (2350000, 750000, 1125000), 2026: (2450000, 800000, 1125000), 2027: (2550000, 850000, 1175000)}
HSA = {2026: (440000, 875000), 2027: (450000, 900000)}                                      # for one person, for a family; 1,000 more from 55 on
ROTH = {2026: (15300000, 16800000, 24200000, 25200000), 2027: (15800000, 17300000, 25000000, 26000000)}       # income where it shrinks and ends: single, then married and filing together
PLANS = {"simple": ("SIMPLE IRA", SIMPLE), "small": ("SIMPLE IRA, small employer", SIMPLE_SMALL), "401k": ("401(k) or 403(b)", PLAN401)}


def own(plan, year, age=None):
    """The most of your own pay for a workplace plan, or None. age: the one reached in that year."""
    row = PLANS[plan][1].get(year) if plan in PLANS else None
    return row and row[0] + (0 if not age or age < 50 else row[2] if 60 <= age <= 63 else row[1])


def hsa(year, family, age=None):
    return HSA[year][bool(family)] + (100000 if age and age >= 55 else 0) if year in HSA else None
