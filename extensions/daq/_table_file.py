# extensions/daq/_table_file.py - reads CSV files the way spreadsheets, loggers and instruments write them.
import csv
import re

NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?|[+-]?(nan|inf|infinity)", re.IGNORECASE)
DECIMAL_COMMA = re.compile(r"[+-]?\d*,\d+([eE][+-]?\d+)?")


class Problem(Exception):
    """What is wrong with the file, in plain English."""


def decode(data):
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        encodings = ["utf-16"]            # Excel's "Unicode Text"
    else:
        encodings = ["utf-8-sig", "cp1252"]  # with or without a mark, and older Windows programs
    for encoding in encodings:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    raise Problem("can't be read as text")


def read(path):
    """(column names, rows, decimal comma?): rows is [(line number, cells), ...] and every row has a cell for each
    name. Values may be separated by commas, semicolons or tabs."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] == b"PK\x03\x04" or data[:4] == b"\xd0\xcf\x11\xe0":
        raise Problem("is a spreadsheet, not a CSV file. Open it in the spreadsheet program and save it as CSV")
    text = decode(data)
    first = next((line for line in text.splitlines() if line.strip()), None)
    if first is None:
        raise Problem("is empty")
    outside_quotes = re.sub(r'"[^"]*"', "", first)
    separator = next((sign for sign in "\t;" if sign in outside_quotes), ",")
    reader = csv.reader(text.splitlines(keepends=True), delimiter=separator, skipinitialspace=separator != "\t")
    rows = []
    try:
        for cells in reader:
            cells = [cell.strip() for cell in cells]
            if any(cells):
                rows.append((reader.line_num, cells))
    except csv.Error:
        raise Problem(f"can't be read as a table near line {reader.line_num}") from None
    (_, names), rows = rows[0], rows[1:]
    while names and not names[-1]:  # a separator at the end of every line
        names.pop()
    decimal_comma = separator != "," and not any(NUMBER.fullmatch(cell) and "." in cell for _, cells in rows for cell in cells)
    if all(as_number(name, decimal_comma) is not None for name in names):
        raise Problem("has no names above its columns. Its first line must name them, like: time,temp,pressure")
    for i, name in enumerate(names):
        if not name:
            raise Problem(f"has no name above column {i + 1}. Its first line must name every column, like: time,temp,pressure")
        if name in names[:i]:
            raise Problem(f"has two columns called '{name}'. Every column needs a name of its own")
    for line, cells in rows:
        while len(cells) > len(names) and not cells[-1]:
            cells.pop()
        if len(cells) != len(names):
            values = "1 value" if len(cells) == 1 else f"{len(cells)} values"
            raise Problem(f"has {values} on line {line}, but {len(names)} column{'' if len(names) == 1 else 's'}")
    return names, rows, decimal_comma


def as_number(cell, decimal_comma):
    """The number in a cell, or None when it is something else."""
    if decimal_comma and DECIMAL_COMMA.fullmatch(cell):
        cell = cell.replace(",", ".")
    if not NUMBER.fullmatch(cell):
        return None
    digits = cell.lstrip("+-")
    return int(cell) if digits.isdigit() and len(digits) <= 300 else float(cell)
