#!/usr/bin/env python3
"""Generate synthetic MOT CSV files covering every spec edge case for local/cluster testing."""

from __future__ import annotations

import argparse
import os
import random
from typing import List


HEADER = (
    "test_id,vehicle_id,test_date,test_class_id,test_type,test_result,"
    "test_mileage,postcode_area,make,model,colour,fuel_type,cylinder_capacity,first_use_date"
)


def _format_csv_field(val: str) -> str:
    if "," in val or '"' in val:
        escaped = val.replace('"', '\\"')
        return f'"{escaped}"'
    return val


def generate_dataset(out_dir: str, rows_per_file: int = 2500, num_files: int = 3) -> List[str]:
    os.makedirs(out_dir, exist_ok=True)
    rng = random.Random(42)

    templates = [
        ("BMW", "3   SERIES", "SILVER", "PE", 2996, "2012-05-10", 68000, "P"),
        ("BMW", "3 SERIES", "BLACK", "DI", 1995, "2014-08-21", 82000, "PRS"),
        ("FORD", "FOCUS", "BLUE", "PE", 1596, "2014-03-14", 49500, "P"),
        ("FORD", "FOCUS", "RED", "DI", 1560, "2014-11-02", 71000, "F"),
        ("VOLKSWAGEN", "GOLF", "WHITE", "DI", 1968, "2013-07-19", 112000, "P"),
        ("VOLKSWAGEN", "PASSAT", "GREY", "DI", 1968, "2011-02-28", 118500, "F"),
        ("VAUXHALL", "CORSA", "BLACK", "PE", 1229, "2015-06-15", 1450, "P"),
        ("PEUGEOT", "207", "BLUE", "PE", 1360, "2009-09-01", 64000, "P"),
        ("PEUGEOT", "207", "RED", "DI", 1398, "2011-04-11", 88000, "F"),
        ("KIA", "RIO", "SILVER", "PE", 1248, "2013-10-05", 52000, "P"),
        ("KIA", "RIO", "WHITE", "DI", 1120, "2016-01-20", 39000, "PRS"),
        ("FERRARI", "458", "RED", "PE", 4497, "2013-05-01", 15000, "P"),
        ("FERRARI", "458", "YELLOW", "PE", 4497, "2012-08-17", 42000, "F"),
        # Spec red-warning edge cases: embedded commas & backslash-escaped quotes
        ("ROVER, MG", 'TF "LIMITED"', "GREEN", "PE", 1796, "2005-06-12", 55000, "P"),
        ("CITROEN", 'C4 "PICASSO, EXCLUSIVE"', "GREY", "DI", 1560, "2014-09-03", 77000, "P"),
    ]

    created: List[str] = []
    test_id = 1_000_000_000
    vehicle_id = 500_000_000

    for f_idx in range(num_files):
        path = os.path.join(out_dir, f"test_result_2021_part{f_idx + 1}.csv")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(HEADER + "\n")
            for r_idx in range(rows_per_file):
                test_id += 1
                vehicle_id += 1

                if r_idx == 10 and f_idx == 0:
                    # Dirty negative mileage row
                    make, model, col, fuel, cc, fud, mi, res = (
                        "BMW", "3 SERIES", "BLACK", "PE", 1998, "2016-01-10", -5, "P"
                    )
                elif r_idx == 11 and f_idx == 0:
                    # Dirty future 2055 first_use_date row
                    make, model, col, fuel, cc, fud, mi, res = (
                        "AUDI", "A4", "GREY", "DI", 1968, "2055-05-05", 12000, "P"
                    )
                elif r_idx == 12 and f_idx == 0:
                    # Malformed row (wrong column count) to test cleaner resilience
                    fh.write("bad,row,only,four,cols\n")
                    continue
                else:
                    make, model, col, fuel, cc, fud, base_mi, res = templates[(r_idx + f_idx) % len(templates)]
                    mi = max(100, base_mi + rng.randint(-5000, 15000))
                    if make in {"PEUGEOT", "KIA", "FERRARI"}:
                        res = rng.choices(["P", "PRS", "F"], weights=[65, 10, 25])[0]
                        yr = rng.randint(2005, 2019)
                        fud = f"{yr}-06-15"

                test_date = f"2021-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
                fields = [
                    str(test_id),
                    str(vehicle_id),
                    test_date,
                    "4",
                    "NT",
                    res,
                    str(mi),
                    "SW",
                    _format_csv_field(make),
                    _format_csv_field(model),
                    col,
                    fuel,
                    str(cc),
                    fud,
                ]
                fh.write(",".join(fields) + "\n")
        created.append(path)
    return created


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate synthetic MOT CSV files for testing")
    parser.add_argument("--out-dir", default="./test_sample_data")
    parser.add_argument("--rows-per-file", type=int, default=2500)
    parser.add_argument("--num-files", type=int, default=3)
    args = parser.parse_args()
    files = generate_dataset(args.out_dir, args.rows_per_file, args.num_files)
    print(f"Generated {len(files)} synthetic CSV files in {args.out_dir}: {files}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
