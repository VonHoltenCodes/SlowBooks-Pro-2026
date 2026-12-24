"""Published US federal ordinary-income planning tables (not filing tables).

Historical brackets are also needed for Schedule J. Never silently substitute
one year's rules for another. Add new years with their primary-source URLs.
"""

from dataclasses import dataclass
from decimal import Decimal as D

RATES = tuple(map(D, (".10", ".12", ".22", ".24", ".32", ".35", ".37")))

# Upper limits of the first six brackets, in filing-status order.
BRACKETS = {
    2023: {
        "single": (11000, 44725, 95375, 182100, 231250, 578125),
        "joint": (22000, 89450, 190750, 364200, 462500, 693750),
        "separate": (11000, 44725, 95375, 182100, 231250, 346875),
        "head": (15700, 59850, 95350, 182100, 231250, 578100),
    },
    2024: {
        "single": (11600, 47150, 100525, 191950, 243725, 609350),
        "joint": (23200, 94300, 201050, 383900, 487450, 731200),
        "separate": (11600, 47150, 100525, 191950, 243725, 365600),
        "head": (16550, 63100, 100500, 191950, 243700, 609350),
    },
    2025: {
        "single": (11925, 48475, 103350, 197300, 250525, 626350),
        "joint": (23850, 96950, 206700, 394600, 501050, 751600),
        "separate": (11925, 48475, 103350, 197300, 250525, 375800),
        "head": (17000, 64850, 103350, 197300, 250500, 626350),
    },
    2026: {
        "single": (12400, 50400, 105700, 201775, 256225, 640600),
        "joint": (24800, 100800, 211400, 403550, 512450, 768700),
        "separate": (12400, 50400, 105700, 201775, 256225, 384350),
        "head": (17700, 67450, 105700, 201750, 256200, 640600),
    },
    2027: {
        "single": (12800, 52025, 109125, 208325, 264550, 661375),
        "joint": (25600, 104050, 218250, 416650, 529100, 793650),
        "separate": (12800, 52025, 109125, 208325, 264550, 396825),
        "head": (18250, 69650, 109100, 208300, 264550, 661350),
    },
}
BRACKET_SOURCES = {
    2023: "https://www.irs.gov/pub/irs-drop/rp-22-38.pdf",
    2024: "https://www.irs.gov/pub/irs-drop/rp-23-34.pdf",
    2025: "https://www.irs.gov/pub/irs-drop/rp-24-40.pdf",
    2026: "https://www.irs.gov/pub/irs-drop/rp-25-32.pdf",
    2027: "https://www.irs.gov/pub/irs-drop/rp-26-35.pdf",
}


@dataclass(frozen=True)
class Rules:
    version: str
    standard: dict[str, int]
    ss_base: int
    qbi_threshold: dict[str, int]
    active_qbi_minimum: int
    qbi_minimum_deduction: int
    section179_limit: int
    section179_phaseout: int


RULES = {
    2026: Rules(
        "US-federal-2026.1",
        dict(single=16100, joint=32200, separate=16100, head=24150),
        184500,
        dict(single=201750, joint=403500, separate=201775, head=201750),
        1000,
        400,
        2560000,
        4090000,
    ),
    2027: Rules(
        "US-federal-2027.2",
        dict(single=16600, joint=33200, separate=16600, head=24925),
        192300,
        dict(single=208300, joint=416600, separate=208325, head=208300),
        1030,
        415,
        2640000,
        4230000,
    ),
}
SOURCES = {
    "farm": "https://www.irs.gov/publications/p225",
    "schedule_f": "https://www.irs.gov/forms-pubs/about-schedule-f-form-1040",
    "schedule_j": "https://www.irs.gov/instructions/i1040sj",
    "self_employment": "https://www.irs.gov/businesses/small-businesses-self-employed/self-employment-tax-social-security-and-medicare-taxes",
    "wage_base": "https://www.ssa.gov/oact/COLA/cbb.html",
    "qbi": "https://www.irs.gov/forms-pubs/about-form-8995",
    "qbi_complex": "https://www.irs.gov/forms-pubs/about-form-8995-a",
    "depreciation": "https://www.irs.gov/publications/p946",
    "bonus": "https://www.irs.gov/irb/2026-06_IRB",
}
