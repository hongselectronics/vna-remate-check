"""Compare repeated cable insertion-loss measurements at common frequencies."""

import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path
from typing import Iterable, Union


@dataclass(frozen=True)
class Point:
    frequency_hz: Decimal
    losses_db: tuple[Decimal, ...]
    lower_db: Decimal
    upper_db: Decimal
    spread_db: Decimal
    verdict: str


@dataclass(frozen=True)
class Study:
    limit_db: Decimal
    allowance_db: Decimal
    runs: tuple[str, ...]
    points: tuple[Point, ...]
    verdict: str


def _number(raw: object, label: str) -> Decimal:
    try:
        value = Decimal(str(raw).strip())
    except InvalidOperation:
        raise ValueError(f"{label} must be a finite decimal number, got {raw!r}") from None
    if not value.is_finite():
        raise ValueError(f"{label} must be finite, got {raw!r}")
    return value


def _read_sweep(path: Path) -> dict[Decimal, Decimal]:
    losses = {}
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream, strict=True)
            header = next((row for row in reader if row), [])
            header = [name.strip() for name in header]
            for required in ("frequency_hz", "s21_db"):
                if header.count(required) != 1:
                    raise ValueError(f"{path}: header must contain exactly one {required} column")
            frequency_col = header.index("frequency_hz")
            s21_col = header.index("s21_db")
            for row in reader:
                if not row:
                    continue
                where = f"{path}:{reader.line_num}"
                if len(row) != len(header):
                    raise ValueError(f"{where}: expected {len(header)} CSV fields, got {len(row)}")
                frequency = _number(row[frequency_col], f"{where}: frequency_hz")
                if frequency <= 0:
                    raise ValueError(f"{where}: frequency_hz must be positive")
                if frequency in losses:
                    raise ValueError(f"{where}: duplicate frequency {frequency} Hz")
                s21 = _number(row[s21_col], f"{where}: s21_db")
                losses[frequency] = s21.copy_negate() if s21 else Decimal(0)
    except csv.Error as error:
        raise ValueError(f"{path}:{reader.line_num}: malformed CSV: {error}") from error
    except UnicodeError as error:
        raise ValueError(f"{path}: expected a UTF-8 encoded CSV: {error}") from error
    except OSError as error:
        raise ValueError(f"Cannot read {path}: {error}") from error
    if not losses:
        raise ValueError(f"{path}: sweep has no measurement rows")
    return losses


def _point(frequency: Decimal, losses: tuple[Decimal, ...], limit: Decimal, allowance: Decimal) -> Point:
    best, worst = min(losses), max(losses)
    # Keep the envelope exact even when decimal inputs exceed the default
    # context precision. A sum or difference can require one carry digit.
    values = [value for value in (best, worst, allowance) if value]
    with localcontext() as ctx:
        if values:
            highest_place = max(value.adjusted() for value in values)
            lowest_place = min(value.as_tuple().exponent for value in values)
            digits = highest_place - lowest_place + 2
            if digits > 4096 or max(abs(highest_place), abs(lowest_place)) > ctx.Emax - 2:
                raise ValueError(f"{frequency} Hz: dB values exceed the supported decimal range")
            ctx.prec = max(ctx.prec, digits)
        lower = best - allowance
        upper = worst + allowance
        spread = worst - best
    if upper <= limit:
        verdict = "PASS"
    elif lower > limit:
        verdict = "FAIL"
    else:
        verdict = "REVIEW"
    return Point(frequency, losses, lower, upper, spread, verdict)


def analyze(paths: Iterable[Union[str, Path]], *, limit_db: object, allowance_db: object) -> Study:
    """Analyze one CSV per remate. Every file must use the same frequency grid."""
    limit = _number(limit_db, "limit_db")
    allowance = _number(allowance_db, "allowance_db")
    if limit < 0 or allowance < 0:
        raise ValueError("limit_db and allowance_db must both be nonnegative")

    paths = tuple(Path(path) for path in paths)
    if len(paths) < 2:
        raise ValueError("At least two distinct remate CSV files are required")

    file_ids = set()
    run_names = set()
    sweeps = []
    for path in paths:
        try:
            stat = path.stat()
        except OSError as error:
            raise ValueError(f"Cannot read {path}: {error}") from error
        file_id = (stat.st_dev, stat.st_ino)
        if file_id in file_ids:
            raise ValueError(f"{path}: the same file was supplied twice; use a distinct sweep per remate")
        if path.name.casefold() in run_names:
            raise ValueError(f"{path}: duplicate run name {path.name!r}; give each CSV a unique basename")
        file_ids.add(file_id)
        run_names.add(path.name.casefold())
        sweep = _read_sweep(path)
        if sweeps and sweep.keys() != sweeps[0].keys():
            missing = sweeps[0].keys() - sweep.keys()
            extra = sweep.keys() - sweeps[0].keys()
            differences = []
            if missing:
                differences.append(f"missing {min(missing)} Hz")
            if extra:
                differences.append(f"unexpected {min(extra)} Hz")
            raise ValueError(f"{path}: frequency grid differs from {paths[0].name} ({', '.join(differences)})")
        sweeps.append(sweep)

    points = tuple(
        _point(frequency, tuple(sweep[frequency] for sweep in sweeps), limit, allowance)
        for frequency in sorted(sweeps[0])
    )
    verdicts = {point.verdict for point in points}
    overall = "FAIL" if "FAIL" in verdicts else "REVIEW" if "REVIEW" in verdicts else "PASS"
    return Study(limit, allowance, tuple(path.name for path in paths), points, overall)
