# tools/bench.py - time the BranLang benchmark programs (benchmarks/*.bl) on both engines.
# Standard library only. Results and analysis: docs/BENCHMARKS.md.
#
#   python tools/bench.py                 every benchmark, both engines, 5 runs each (median)
#   python tools/bench.py --quick         small sizes, 1 run: a fast smoke test (seconds)
#   python tools/bench.py --repeat 9 loops calls     only these benchmarks, 9 runs each
#   python tools/bench.py --engine vm     only the VM
#   python tools/bench.py --profile loops     cProfile the VM on one benchmark (top functions)
#   python tools/bench.py --markdown      print the table as Markdown (for docs/BENCHMARKS.md)
#
# Each benchmark has one line `mem N = <number>  // bench-size: ... (quick: <number>)`; this tool
# replaces the number (the full size, or the quick size with --quick). Each program prints one
# `checksum:` line, which must be the same on both engines. A comment line `// quick checksum: ...`
# holds the expected checksum at the quick size (tests/check_bench.py checks it on both engines).
#
# Every run is a fresh Python process, so no run warms up another. The time measured is
# branlang.run() (lex, parse, compile, run), not the start-up of Python itself.
import argparse
import contextlib
import io
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = ROOT / "benchmarks"
SIZE_LINE = re.compile(r"^mem N = (\d+)(?=[ \t]*//[ \t]*bench-size)", re.MULTILINE)
QUICK_SIZE = re.compile(r"bench-size.*\(quick: (\d+)\)")
QUICK_CHECKSUM = re.compile(r"^// quick checksum: (.*)$", re.MULTILINE)


def benchmark_files(names=()):
    files = sorted(BENCH_DIR.glob("*.bl"))
    if names:
        wanted = set(names)
        files = [f for f in files if f.stem in wanted]
        missing = wanted - {f.stem for f in files}
        if missing:
            sys.exit(f"Unknown benchmark(s): {', '.join(sorted(missing))}. "
                     f"Available: {', '.join(f.stem for f in sorted(BENCH_DIR.glob('*.bl')))}")
    return files


def is_vm_only(source):
    return "vm-only" in source.split("\n", 1)[0]


def sizes(source):
    """(full size, quick size) from the program's bench-size line."""
    full = SIZE_LINE.search(source)
    quick = QUICK_SIZE.search(source)
    if not full or not quick:
        raise ValueError("missing a 'mem N = <number>  // bench-size: ... (quick: <number>)' line")
    return int(full.group(1)), int(quick.group(1))


def with_size(source, n):
    return SIZE_LINE.sub(f"mem N = {n}", source, count=1)


def expected_quick_checksum(source):
    m = QUICK_CHECKSUM.search(source)
    return m.group(1).strip() if m else None


def checksum_of(output):
    for line in output.splitlines():
        if line.startswith("checksum:"):
            return line[len("checksum:"):].strip()
    return None


def run_in_process(source, engine):
    """Run a program here; returns (seconds, output, error text or None)."""
    sys.path.insert(0, str(ROOT))
    import branlang
    from branlang.common import BranError
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 1000))
    out, err = io.StringIO(), io.StringIO()
    error = None
    start = time.perf_counter()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            branlang.run(source, stdin_text="", engine=engine)
        except BranError:
            error = err.getvalue().strip() or "BranLang error"
        except RecursionError:
            error = err.getvalue().strip() or "RecursionError"
    return time.perf_counter() - start, out.getvalue(), error


def run_in_subprocess(path, engine, n):
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--worker", str(path), engine, str(n)],
        capture_output=True, text=True, encoding="utf-8", cwd=ROOT, input="",
        env=dict(os.environ, PYTHONIOENCODING="utf-8"),
    )
    if result.returncode != 0:
        return None, "", (result.stderr.strip().splitlines() or ["worker failed"])[-1]
    data = json.loads(result.stdout)
    return data["seconds"], data["output"], data["error"]


def worker(path, engine, n):
    source = with_size(Path(path).read_text(encoding="utf-8"), int(n))
    seconds, output, error = run_in_process(source, engine)
    print(json.dumps({"seconds": seconds, "output": output, "error": error}))


def profile(path, n, top):
    import cProfile
    import pstats
    source = with_size(Path(path).read_text(encoding="utf-8"), n)
    profiler = cProfile.Profile()
    profiler.enable()
    seconds, output, error = run_in_process(source, "vm")
    profiler.disable()
    print(f"== {Path(path).stem} (N = {n}) on the VM: {seconds:.3f} s under the profiler"
          + (f", ERROR: {error}" if error else ""))
    stream = io.StringIO()
    stats = pstats.Stats(profiler, stream=stream)
    stats.strip_dirs().sort_stats("tottime").print_stats(top)
    print(stream.getvalue())


def fmt(seconds):
    return "-" if seconds is None else f"{seconds:.3f}"


def main():
    parser = argparse.ArgumentParser(description="Time BranLang benchmarks on the VM and the AST interpreter.")
    parser.add_argument("names", nargs="*", help="benchmark names (default: all in benchmarks/)")
    parser.add_argument("--quick", action="store_true", help="small sizes and 1 run (a smoke test)")
    parser.add_argument("--repeat", type=int, help="runs per benchmark and engine (default 5, or 1 with --quick)")
    parser.add_argument("--engine", choices=("vm", "ast", "both"), default="both")
    parser.add_argument("--profile", action="store_true", help="cProfile the VM instead of timing")
    parser.add_argument("--top", type=int, default=15, help="functions shown by --profile (default 15)")
    parser.add_argument("--markdown", action="store_true", help="print the table as Markdown")
    parser.add_argument("--worker", nargs=3, metavar=("FILE", "ENGINE", "N"), help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.worker:
        worker(*args.worker)
        return 0

    files = benchmark_files(args.names)
    if args.profile:
        for path in files:
            full, quick = sizes(path.read_text(encoding="utf-8"))
            profile(path, quick if args.quick else full, args.top)
        return 0

    repeat = args.repeat or (1 if args.quick else 5)
    engines = ("vm", "ast") if args.engine == "both" else (args.engine,)
    print(f"Python {platform.python_version()} ({platform.python_implementation()}), "
          f"{platform.system()} {platform.machine()}; {repeat} run(s) each, median wall time of branlang.run()"
          + (", quick sizes" if args.quick else ""))

    rows, problems = [], []
    for path in files:
        source = path.read_text(encoding="utf-8")
        full, quick = sizes(source)
        n = quick if args.quick else full
        medians, checksums = {}, {}
        for engine in engines:
            if engine == "ast" and is_vm_only(source):
                medians[engine] = None
                continue
            times = []
            for _ in range(repeat):
                seconds, output, error = run_in_subprocess(path, engine, n)
                if error:
                    problems.append(f"{path.stem} ({engine}): {error}")
                    break
                times.append(seconds)
                checksums[engine] = checksum_of(output)
            medians[engine] = statistics.median(times) if times else None
        if len(set(checksums.values())) > 1:
            problems.append(f"{path.stem}: checksums differ: " +
                            ", ".join(f"{e} {c}" for e, c in checksums.items()))
        if args.quick and checksums:
            expected = expected_quick_checksum(source)
            for engine, value in checksums.items():
                if expected is not None and value != expected:
                    problems.append(f"{path.stem} ({engine}): checksum {value}, expected {expected}")
        vm, ast = medians.get("vm"), medians.get("ast")
        ratio = f"{vm / ast:.2f}" if vm and ast else "-"
        speedup = f"{ast / vm:.2f}x" if vm and ast else ("vm-only" if "ast" in engines and is_vm_only(source) else "-")
        rows.append((path.stem, str(n), fmt(vm), fmt(ast), ratio, speedup))
        if not args.markdown:
            print(f"  {path.stem:<12} N={n:<8} vm {fmt(vm):>8} s   ast {fmt(ast):>8} s   VM/AST {ratio:>5}   ({speedup})",
                  flush=True)

    header = ("benchmark", "N", "VM (s)", "AST (s)", "VM/AST", "VM speed-up")
    if args.markdown:
        print("| " + " | ".join(header) + " |")
        print("|" + "|".join("---" if i == 0 else "---:" for i in range(len(header))) + "|")
        for row in rows:
            print("| " + " | ".join(row) + " |")
    if problems:
        print("\nProblems:")
        for p in problems:
            print("  " + p)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
