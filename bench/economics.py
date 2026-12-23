"""Сценарные границы для семейной подписки, денежные единицы — рубли."""

from math import ceil
from .audit import OUT, write_csv


def scenario(
    price, fixed, families, fee=0, tax=0, calls=0, unit_cost=0, cac=0, lifetime=6
):
    margin = price * (1 - fee - tax) - calls * unit_cost
    net = margin - cac / lifetime
    return {
        "price": price,
        "families": families,
        "server": fixed,
        "fee": fee,
        "tax": tax,
        "calls": calls,
        "call_cost": unit_cost,
        "paid_months": lifetime,
        "cac": cac,
        "monthly_revenue": price * families,
        "contribution": round(margin, 2),
        "break_even": ceil(fixed / net) if net > 0 else None,
        "monthly_balance": round(families * net - fixed, 2),
        "ltv_margin": round(margin * lifetime, 2),
        "ltv_to_cac": round(margin * lifetime / cac, 2) if cac else None,
        "payback_paid_months": round(cac / margin, 2) if cac and margin > 0 else None,
    }


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True, parents=True)
    rows = []
    for price in (390, 490):
        for fixed in (3000, 4000, 5000):
            for families in (10, 50, 100):
                rows.append(scenario(price, fixed, families))
                for lifetime in (3, 6, 12):
                    rows.append(
                        scenario(
                            price, fixed, families, 0.03, 0.06, 10, 0.273, 600, lifetime
                        )
                    )
    write_csv(OUT / "economics.csv", rows)
    for r in rows:
        if r["server"] == 4000 and r["families"] == 100 and r["paid_months"] == 6:
            print(r)
