# reference.py - the cheat sheet: one entry per function, in plain English.
# The web IDE's Quick Reference drawer shows this (GET /reference), and
# tests/check_reference.py checks every module member is listed here.
#
# Each section: {"title", "import" (or None for built-ins), "items": [entry, ...]}
# Each entry:   {"call": how to call it, "about": what it does (one short line),
#                "aka": [other names that also work] (optional)}

REFERENCE = [
    {"title": "Built-ins", "import": None, "items": [
        {"call": "show(a, b, ...)", "about": "Print values.", "aka": ["vibe(...)"]},
        {"call": "len(x)", "about": "Length of an array, string or object."},
        # ... (to be completed)
    ]},
    {"title": "solve", "import": 'import "solve"', "items": [
        {"call": "solve.roots(a, b, c)", "about": "Roots of a·x² + b·x + c = 0 (real or complex).", "aka": ["solve.quadratic"]},
        # ... (to be completed)
    ]},
]
