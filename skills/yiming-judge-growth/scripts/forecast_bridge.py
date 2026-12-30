#!/usr/bin/env python3
"""Sum prepared business scenarios; validate missing numbers and overlapping impacts.

Usage: forecast_bridge.py input.json
Required: target, unit, scenarios.{name}.{actual_to_date, baseline_remaining}.
Optional lists: improvement_groups, new_business, risks.
Improvement: id, impact_keys (disjoint, nonempty strings), delta, action_ids.
New business: id, amount, included_in_baseline (bool).
Risk: id, loss (nonnegative), included_in_baseline (bool).
This validates arithmetic, not evidence, demand, seasonality or capacity.
"""

import argparse
import json
import math
import sys
from pathlib import Path


def number(value, path, nonnegative=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{path}: missing or nonnumeric value; do not replace with zero")
    if not math.isfinite(value) or (nonnegative and value < 0):
        raise ValueError(f"{path}: must be finite" + (" and nonnegative" if nonnegative else ""))
    return value


def records(obj, key, path):
    value = obj.get(key, [])
    if not isinstance(value, list) or any(not isinstance(x, dict) for x in value):
        raise ValueError(f"{path}.{key}: expected a list of objects")
    return value


def bridge(data):
    if not isinstance(data, dict):
        raise ValueError("input: expected an object")
    target = number(data.get("target"), "target")
    unit = data.get("unit")
    if not isinstance(unit, str) or not unit.strip():
        raise ValueError("unit: specify the shared unit")
    scenarios = data.get("scenarios")
    if not isinstance(scenarios, dict) or not scenarios:
        raise ValueError("scenarios: expected one or more named scenarios")
    output = {"target": target, "unit": unit, "scenarios": {},
              "scope": "仅核算已输入项目；不证明假设或未输入项目为零"}
    for name, source in scenarios.items():
        path = f"scenarios.{name}"
        if not isinstance(source, dict):
            raise ValueError(f"{path}: expected an object")
        actual = number(source.get("actual_to_date"), f"{path}.actual_to_date")
        baseline = number(source.get("baseline_remaining"), f"{path}.baseline_remaining")
        ids, impacts, improvements, new_amounts, losses, notes = set(), set(), [], [], [], []

        def register(row):
            rid = row.get("id")
            if not isinstance(rid, str) or not rid.strip() or rid in ids:
                raise ValueError(f"{path}: missing or duplicate item id {rid!r}")
            ids.add(rid)
            return rid

        for row in records(source, "improvement_groups", path):
            rid = register(row)
            keys = row.get("impact_keys")
            if (not isinstance(keys, list) or not keys or
                    any(not isinstance(k, str) or not k.strip() for k in keys)):
                raise ValueError(f"{path}.{rid}: nonempty impact_keys required")
            if len(keys) != len(set(keys)) or impacts.intersection(keys):
                raise ValueError(f"{path}.{rid}: overlapping impact groups; combine their effects")
            impacts.update(keys)
            improvements.append(number(row.get("delta"), f"{path}.{rid}.delta"))
        for key, value_key, destination in (("new_business", "amount", new_amounts),
                                            ("risks", "loss", losses)):
            for row in records(source, key, path):
                rid = register(row)
                included = row.get("included_in_baseline")
                if not isinstance(included, bool):
                    raise ValueError(f"{path}.{rid}: included_in_baseline must be explicitly true/false")
                if included:
                    notes.append(f"{rid}: 已含于基准，不重复加减")
                    continue
                destination.append(number(row.get(value_key), f"{path}.{rid}.{value_key}",
                                          nonnegative=(key == "risks")))
        improvement, new, risk = map(math.fsum, (improvements, new_amounts, losses))
        total = math.fsum((actual, baseline, improvement, new, -risk))
        output["scenarios"][name] = {
            "actual_to_date": actual, "baseline_remaining": baseline,
            "improvement_delta": improvement, "new_business": new, "risk_loss": risk,
            "forecast_total": total, "target_gap": target - total, "notes": notes,
        }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        result = bridge(json.loads(args.input.read_text(encoding="utf-8")))
    except (ValueError, OSError) as error:
        print(f"Cannot calculate: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
