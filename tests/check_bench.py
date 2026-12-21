# tests/check_bench.py - the benchmark programs (benchmarks/*.bl) still give the right answer.
# run_tests.py runs it as one extra test; run it alone with: python tests/check_bench.py
#
# Each benchmark runs at its small "quick" size on both engines (a `// vm-only` benchmark on the
# VM only) and must print exactly the checksum in its `// quick checksum: ...` line. This keeps the
# benchmarks working and checks VM speed-ups against the AST interpreter, in well under a second.
# Timing is not checked here; that is tools/bench.py (docs/BENCHMARKS.md).
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import bench  # noqa: E402

failures = []
files = bench.benchmark_files()
if not files:
    failures.append("no benchmarks found in benchmarks/")
for path in files:
    source = path.read_text(encoding="utf-8")
    try:
        _, quick = bench.sizes(source)
    except ValueError as e:
        failures.append(f"{path.name}: {e}")
        continue
    expected = bench.expected_quick_checksum(source)
    if expected is None:
        failures.append(f"{path.name}: missing a '// quick checksum: ...' line")
        continue
    engines = ("vm",) if bench.is_vm_only(source) else ("vm", "ast")
    for engine in engines:
        _, output, error = bench.run_in_process(bench.with_size(source, quick), engine)
        got = bench.checksum_of(output)
        if error:
            failures.append(f"{path.name} ({engine}): {error}")
        elif got != expected:
            failures.append(f"{path.name} ({engine}): checksum {got!r}, expected {expected!r}")

if failures:
    print("Benchmark check failed:")
    for failure in failures:
        print("  " + failure)
    sys.exit(1)
print(f"All {len(files)} benchmarks give the expected checksum.")
