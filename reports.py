"""Report calculations for the admin Reports page.

Everything here works on ticket rows (dicts, as returned by a dictionary cursor)
and never touches the database, so it can be tested without MySQL.
"""
import csv
import io
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

OPEN_STATUSES = ('Pending Assignment', 'In Progress')
CLOSED_STATUSES = ('Closed',)
SUPPORT_GROUPS = ['Software support', 'Hardware support', 'Infrastructure support', 'ERP support']
TICKET_TYPES = ['Issue', 'Request']
PERIODS = ('week', 'month', 'year', 'all', 'custom')

# Keywords used to work out a ticket's problem category from its subject and description.
# Each matching keyword scores one point per word, so a phrase like "blue screen" (2) beats a
# single word like "screen" (1). The category with the highest score wins; on a tie, the one
# listed first wins, so specific systems (VPN, Outlook, ERP) come before general ones.
# Edit these lists to suit your own tickets.
PROBLEM_KEYWORDS = {
    'VPN / Remote access': ['vpn', 'remote access', 'remote desktop', 'forticlient', 'anydesk', 'teamviewer'],
    'Email / Outlook': ['email', 'e-mail', 'outlook', 'mailbox', 'inbox', 'outbox', 'gmail'],
    'ERP system': ['erp', 'sap', 'oracle', 'payroll', 'invoice', 'purchase order', 'posting'],
    'Shared drive / File server': ['shared drive', 'shared folder', 'file server', 'network drive', 'mapped drive', 'folder permission'],
    'Microsoft Office': ['excel', 'powerpoint', 'microsoft word', 'ms word', 'microsoft office', 'ms office', 'office 365', 'teams', 'onedrive', 'sharepoint'],
    'Software installation': ['install', 'installed', 'installation', 'uninstall', 'software', 'license', 'licence'],
    'Printer / Scanner': ['printer', 'print', 'printing', 'scanner', 'scan', 'paper jam', 'toner', 'cartridge'],
    'Monitor / Display': ['monitor', 'screen', 'display', 'projector', 'hdmi', 'vga'],
    'Keyboard / Mouse / Peripherals': ['keyboard', 'mouse', 'headset', 'webcam', 'camera', 'usb', 'speaker', 'microphone'],
    'Phone / Telephony': ['phone', 'desk phone', 'telephone', 'extension', 'voip', 'dial tone'],
    'Login / Password': ['password', 'forgot password', 'reset password', 'login', 'log in', 'sign in', 'locked', 'lockout', 'username', 'otp', 'mfa'],
    'Network / Wi-Fi': ['wifi', 'wi-fi', 'wireless', 'network', 'internet', 'connection', 'connect', 'ethernet', 'lan', 'router', 'offline'],
    'Laptop / Desktop': ['laptop', 'computer', 'pc', 'desktop', 'slow', 'freeze', 'hang', 'crash', 'blue screen', 'bsod', 'boot', 'battery', 'charger'],
}
PROBLEM_CATEGORIES = list(PROBLEM_KEYWORDS) + ['Other']

# One whole-word pattern per keyword ("password" doesn't match "word"); a trailing "s" is allowed for plurals
_KEYWORD_PATTERNS = {
    category: [(re.compile(r'\b' + re.escape(kw) + r's?\b'), len(kw.split())) for kw in keywords]
    for category, keywords in PROBLEM_KEYWORDS.items()
}


def detect_category(subject, description):
    """Works out a ticket's problem category from its text, or 'Other' if no keyword matches."""
    text = f"{subject or ''} {description or ''}".lower()
    best, best_score = 'Other', 0
    for category, patterns in _KEYWORD_PATTERNS.items():
        score = sum(words for pattern, words in patterns if pattern.search(text))
        if score > best_score:
            best, best_score = category, score
    return best


def tag_categories(tickets):
    """Adds a detected 'category' to each ticket row."""
    for t in tickets:
        t['category'] = detect_category(t.get('subject'), t.get('description'))
    return tickets

INVALID_RANGE_WARNING = "Invalid custom date range, showing this month instead."


@dataclass
class ReportFilter:
    period: str             # 'week' | 'month' | 'year' | 'all' | 'custom'
    start: datetime | None  # inclusive; None for 'all'
    end: datetime | None    # exclusive; None for 'all'
    bucket: str             # 'day' | 'week' | 'month'
    group: str | None = None
    ticket_type: str | None = None
    category: str | None = None
    warning: str | None = None

    @property
    def start_value(self):
        """The From date for the custom-range input (blank unless a custom range is active)."""
        return self.start.strftime('%Y-%m-%d') if self.period == 'custom' else ''

    @property
    def end_value(self):
        """The To date for the custom-range input; `end` is exclusive, so show the day before."""
        return (self.end - timedelta(days=1)).strftime('%Y-%m-%d') if self.period == 'custom' else ''


def _month_start(dt):
    return datetime(dt.year, dt.month, 1)


def _next_month(dt):
    return datetime(dt.year + 1, 1, 1) if dt.month == 12 else datetime(dt.year, dt.month + 1, 1)


def _period_range(period, now):
    """Returns (start, end, bucket) for the fixed periods."""
    today = datetime(now.year, now.month, now.day)
    if period == 'week':
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=7), 'day'
    if period == 'year':
        return datetime(now.year, 1, 1), datetime(now.year + 1, 1, 1), 'month'
    if period == 'all':
        return None, None, 'month'
    start = _month_start(now)
    return start, _next_month(start), 'day'


def _parse_custom(args):
    """Returns (start, end) for a custom range, or None if the range is invalid."""
    try:
        start = datetime.strptime(args.get('start') or '', '%Y-%m-%d')
        end = datetime.strptime(args.get('end') or '', '%Y-%m-%d') + timedelta(days=1)
    except ValueError:
        return None
    if start >= end:
        return None
    return start, end


def parse_filters(args, now):
    """Builds a ReportFilter from the Reports page query string."""
    period = args.get('period') or 'month'
    if period not in PERIODS:
        period = 'month'

    warning = None
    if period == 'custom':
        custom = _parse_custom(args)
        if custom:
            start, end = custom
            days = (end - start).days
            bucket = 'day' if days <= 31 else 'week' if days <= 180 else 'month'
        else:
            period, warning = 'month', INVALID_RANGE_WARNING
    if period != 'custom':
        start, end, bucket = _period_range(period, now)

    group = args.get('group') or None
    ticket_type = args.get('type') or None
    return ReportFilter(
        period=period,
        start=start,
        end=end,
        bucket=bucket,
        group=group if group in SUPPORT_GROUPS else None,
        ticket_type=ticket_type if ticket_type in TICKET_TYPES else None,
        category=args.get('category') or None,
        warning=warning,
    )


def in_range(dt, f):
    """True if a date falls inside the report period (always True for 'all', False for no date)."""
    if dt is None:
        return False
    if f.start is None:
        return True
    return f.start <= dt < f.end


# --- Ticket helpers ---

def close_date(t):
    """When a ticket was closed (None for tickets that aren't closed)."""
    if t.get('status') not in CLOSED_STATUSES:
        return None
    return t.get('closed_date')


def hours_between(a, b):
    if a is None or b is None:
        return None
    return (b - a).total_seconds() / 3600


def format_hours(h):
    """Human-readable duration for the Reports page, e.g. '5.2 h' or '2.1 days'."""
    if h is None:
        return "—"
    if h < 24:
        return f"{h:.1f} h"
    return f"{h / 24:.1f} days"


def _average(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def _resolve_hours(t):
    return hours_between(t.get('report_date'), close_date(t))


def apply_filters(tickets, f):
    """Narrows tickets by support group, ticket type and category (dates are handled per metric)."""
    return [
        t for t in tickets
        if (f.group is None or t.get('assigned_group') == f.group)
        and (f.ticket_type is None or t.get('ticket_type') == f.ticket_type)
        and (f.category is None or t.get('category') == f.category)
    ]


def created_in(tickets, f):
    return [t for t in tickets if in_range(t.get('report_date'), f)]


def closed_in(tickets, f):
    return [t for t in tickets if in_range(close_date(t), f)]


# --- Metrics ---

def summary_kpis(tickets, f):
    created = created_in(tickets, f)
    closed = closed_in(tickets, f)
    cancelled = sum(1 for t in created if t.get('status') == 'Cancel')
    return {
        'created': len(created),
        'closed': len(closed),
        'open_now': sum(1 for t in tickets if t.get('status') in OPEN_STATUSES),
        'cancelled': cancelled,
        'cancel_rate': round(cancelled / len(created) * 100, 1) if created else 0.0,
        'avg_assign_hours': _average(hours_between(t.get('report_date'), t.get('assigned_date')) for t in created),
        'avg_resolve_hours': _average(_resolve_hours(t) for t in closed),
    }


def group_breakdown(tickets, f):
    """One row per support group for tickets created in the period, busiest first."""
    created = created_in(tickets, f)
    rows = {}
    for t in created:
        group = t.get('assigned_group') or 'Unassigned'
        row = rows.setdefault(group, {'group': group, 'total': 0, 'open': 0, 'closed': 0, '_hours': []})
        row['total'] += 1
        if t.get('status') in OPEN_STATUSES:
            row['open'] += 1
        elif t.get('status') in CLOSED_STATUSES:
            row['closed'] += 1
            row['_hours'].append(_resolve_hours(t))

    result = []
    for row in sorted(rows.values(), key=lambda r: (-r['total'], r['group'])):
        row['avg_resolve_hours'] = _average(row.pop('_hours'))
        row['share'] = round(row['total'] / len(created) * 100, 1)
        result.append(row)
    return result


# --- Trend ---

def bucket_start(dt, bucket):
    """The first day of the day/week/month bucket a date falls in (weeks start on Monday)."""
    d = dt.date() if isinstance(dt, datetime) else dt
    if bucket == 'week':
        return d - timedelta(days=d.weekday())
    if bucket == 'month':
        return d.replace(day=1)
    return d


def bucket_label(d, bucket):
    return d.strftime('%b %Y') if bucket == 'month' else d.strftime('%d %b')


def _next_bucket(d, bucket):
    if bucket == 'month':
        return _next_month(d).date()
    return d + timedelta(days=7 if bucket == 'week' else 1)


def trend_series(tickets, f):
    """Created vs closed counts per bucket across the period, with empty buckets filled with 0."""
    created_dates = [t['report_date'] for t in created_in(tickets, f)]
    closed_dates = [close_date(t) for t in closed_in(tickets, f)]

    if f.start is not None:
        first, last = f.start, f.end - timedelta(microseconds=1)
    elif created_dates or closed_dates:
        first, last = min(created_dates + closed_dates), max(created_dates + closed_dates)
    else:
        return {'labels': [], 'created': [], 'closed': []}

    keys = []
    d = bucket_start(first, f.bucket)
    while d <= last.date():
        keys.append(d)
        d = _next_bucket(d, f.bucket)

    index = {k: i for i, k in enumerate(keys)}
    created = [0] * len(keys)
    closed = [0] * len(keys)
    for dt in created_dates:
        created[index[bucket_start(dt, f.bucket)]] += 1
    for dt in closed_dates:
        closed[index[bucket_start(dt, f.bucket)]] += 1

    return {'labels': [bucket_label(k, f.bucket) for k in keys], 'created': created, 'closed': closed}


def period_label(f):
    """Readable date range for the report header, e.g. '1 Nov 2026 – 30 Nov 2026'."""
    if f.start is None:
        return "All time"
    last_day = f.end - timedelta(days=1)
    return f"{f.start.day} {f.start:%b %Y} – {last_day.day} {last_day:%b %Y}"


# --- Breakdowns ---

def _top_counts(labels, limit):
    counts = {}
    for label in labels:
        counts[label] = counts.get(label, 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]


def top_categories(tickets, f, limit=10):
    """The most reported problem categories in the period, e.g. [('Network / Wi-Fi', 18), ...]."""
    return _top_counts((t.get('category') or 'Other' for t in created_in(tickets, f)), limit)


def technician_breakdown(tickets, f):
    """Tickets each technician closed in the period and is working on now, busiest first."""
    rows = {}

    def row_for(t):
        return rows.setdefault(t['technician_id'], {
            'tech_name': t.get('tech_name') or 'Unknown', 'closed': 0, '_hours': [], 'active_now': 0,
        })

    for t in closed_in(tickets, f):
        if t.get('technician_id') is not None:
            row = row_for(t)
            row['closed'] += 1
            row['_hours'].append(_resolve_hours(t))
    for t in tickets:
        if t.get('status') == 'In Progress' and t.get('technician_id') is not None:
            row_for(t)['active_now'] += 1

    result = []
    for row in sorted(rows.values(), key=lambda r: (-r['closed'], -r['active_now'], r['tech_name'])):
        hours = row.pop('_hours')
        result.append({'tech_name': row['tech_name'], 'closed': row['closed'],
                       'avg_resolve_hours': _average(hours), 'active_now': row['active_now']})
    return result


def department_breakdown(tickets, f, limit=10):
    """Requester departments that raised the most tickets in the period."""
    return _top_counts((t.get('requester_department') or 'Unknown' for t in created_in(tickets, f)), limit)


def age_buckets(tickets, now):
    """How long currently open tickets have been waiting."""
    buckets = {'< 1 day': 0, '1–3 days': 0, '3–7 days': 0, '> 7 days': 0}
    for t in tickets:
        if t.get('status') not in OPEN_STATUSES or t.get('report_date') is None:
            continue
        hours = hours_between(t['report_date'], now)
        if hours < 24:
            buckets['< 1 day'] += 1
        elif hours < 72:
            buckets['1–3 days'] += 1
        elif hours < 168:
            buckets['3–7 days'] += 1
        else:
            buckets['> 7 days'] += 1
    return buckets


# --- CSV export ---

CSV_HEADER = ['ID', 'Subject', 'Type', 'Category', 'Support Group', 'Status', 'Requester', 'Department',
              'Technician', 'Reported', 'Assigned', 'Closed', 'Resolution (hours)']


def _csv_text(value):
    """Stops spreadsheet apps from running cell text as a formula (e.g. a subject starting with '=')."""
    text = '' if value is None else str(value)
    return "'" + text if text[:1] in ('=', '+', '-', '@') else text


def _csv_date(dt):
    return dt.strftime('%Y-%m-%d %H:%M') if dt else ''


def tickets_to_csv(tickets, f):
    """Tickets created in the period as CSV text, oldest first."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_HEADER)
    for t in sorted(created_in(tickets, f), key=lambda t: t['report_date']):
        hours = _resolve_hours(t)
        writer.writerow([
            t.get('id'),
            _csv_text(t.get('subject')),
            _csv_text(t.get('ticket_type')),
            _csv_text(t.get('category')),
            _csv_text(t.get('assigned_group')),
            _csv_text(t.get('status')),
            _csv_text(t.get('requester_name')),
            _csv_text(t.get('requester_department')),
            _csv_text(t.get('tech_name')),
            _csv_date(t.get('report_date')),
            _csv_date(t.get('assigned_date')),
            _csv_date(close_date(t)),
            '' if hours is None else f"{hours:.1f}",
        ])
    return out.getvalue()
