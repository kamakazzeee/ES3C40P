"""Build the batteryPercent() table in src/hardware/battery.cpp from Battery Test runs.

Usage:
  python battery_table.py run_12.csv run_13.csv ...

  Give the run files from the /battery folder on the SD card. Runs ended with STOP are skipped:
  only a run that ran until the board shut off shows where empty is.

For each run, percent remaining is taken as the share of its runtime still to come, so the load
must match normal use (the Battery Test screen keeps the display on). The voltage at each 5% is
the median of the samples within 1.5% of the run's length around that point, averaged across runs.
Check the spread column: a cell far from the others is probably worn and better left out.
"""

import argparse
import re
import statistics
from pathlib import Path


def read_run(path):
    cell = None
    stopped = False
    samples = []
    for line in Path(path).read_text().splitlines():
        header = re.match(r"# ES3C40P battery run \d+, cell (\d+)", line)
        if header:
            cell = int(header.group(1))
        elif line.startswith("# stopped"):
            stopped = True
        else:
            sample = re.match(r"^(\d+),([\d.]+)$", line.strip())
            if sample:
                samples.append((int(sample.group(1)), float(sample.group(2))))
    return cell, stopped, samples


def voltage_at(samples, fraction_elapsed):
    length = samples[-1][0]
    centre = fraction_elapsed * length
    window = 0.015 * length
    return statistics.median(v for t, v in samples if abs(t - centre) <= window)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("runs", nargs="+", help="run_<n>.csv files")
    args = parser.parse_args()

    runs = []
    for path in args.runs:
        cell, stopped, samples = read_run(path)
        name = Path(path).stem
        if stopped or len(samples) < 20:
            print(f"{name}: skipped ({'stopped early' if stopped else 'too few samples'})")
            continue
        print(f"{name}: cell {cell}, {samples[-1][0] / 3600:.2f} h, {samples[0][1]:.3f} V to {samples[-1][1]:.3f} V")
        runs.append((name, samples))
    if not runs:
        raise SystemExit("No complete runs to use")

    print("\nremaining  " + "  ".join(f"{name:>7}" for name, _ in runs) + "     mean  spread")
    table = []
    for percent in range(0, 101, 5):
        voltages = [voltage_at(samples, 1 - percent / 100) for _, samples in runs]
        table.append(statistics.mean(voltages))
        print(f"{percent:8}%  " + "  ".join(f"{v:7.3f}" for v in voltages) +
              f"  {table[-1]:7.3f}  {max(voltages) - min(voltages):6.3f}")

    # Each point must be above the one before or batteryPercent() could step backwards
    table = [round(v, 2) for v in table]
    for i in range(1, len(table)):
        table[i] = max(table[i], round(table[i - 1] + 0.01, 2))
    values = [f"{v:.2f}f" for v in table]
    print("\nconstexpr float curve[] = {" + ", ".join(values[:11]) + ",")
    print("                           " + ", ".join(values[11:]) + "};")


if __name__ == "__main__":
    main()
