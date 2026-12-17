import datetime as dt, itertools, os, random, string, threading

_counter = itertools.count(1)
_lock = threading.Lock()


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def now_iso() -> str:
    return now().isoformat()


def today() -> dt.date:
    return now().date()


def parse_date(s) -> dt.date:
    if isinstance(s, dt.date):
        return s
    return dt.date.fromisoformat(str(s)[:10])


def new_id(prefix: str) -> str:
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=6))
    return f"{prefix}-{suffix}"


def money(x: float) -> float:
    return round(float(x) + 1e-9, 2)


def period_bounds(period: str) -> tuple[dt.date, dt.date]:
    """'2026-12' -> (2026-12-01, 2026-12-31)"""
    y, m = map(int, period.split("-"))
    start = dt.date(y, m, 1)
    nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
    return start, nxt - dt.timedelta(days=1)


def period_of(d) -> str:
    d = parse_date(d)
    return f"{d.year:04d}-{d.month:02d}"
