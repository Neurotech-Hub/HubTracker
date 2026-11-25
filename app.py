from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, send_file, abort, make_response
from flask_migrate import Migrate
from datetime import datetime, timedelta, date
import pytz
import os
import markdown
from sqlalchemy import func, desc, text, or_, and_, case
import re
from markupsafe import Markup, escape
import json
import secrets
import hashlib
import time
from urllib.parse import urlparse
from decimal import Decimal, InvalidOperation
from icalendar import Calendar, Event
from io import BytesIO
from flask_mail import Mail, Message
from sqlalchemy.exc import IntegrityError

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # dotenv not installed, continue without it

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')

# Configure session to last for a very long time (1 year)
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=365)
app.config['SESSION_COOKIE_SECURE'] = False  # Set to True in production with HTTPS
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

# Configure database URI - use instance directory for SQLite
DATABASE_URL = os.environ.get('DATABASE_URL')
if DATABASE_URL:
    # Convert postgres:// to postgresql:// for newer SQLAlchemy versions
    if DATABASE_URL.startswith('postgres://'):
        DATABASE_URL = DATABASE_URL.replace('postgres://', 'postgresql://', 1)
    # Convert to use psycopg driver for psycopg3
    if DATABASE_URL.startswith('postgresql://'):
        DATABASE_URL = DATABASE_URL.replace('postgresql://', 'postgresql+psycopg://', 1)
    app.config['SQLALCHEMY_DATABASE_URI'] = DATABASE_URL
else:
    # For local development and Render with SQLite
    instance_path = os.path.join(app.instance_path, 'hubtracker.db')
    app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{instance_path}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Email configuration (optional - will be set from environment variables)
app.config['MAIL_SERVER'] = os.environ.get('MAIL_SERVER', 'smtp.gmail.com')
app.config['MAIL_PORT'] = int(os.environ.get('MAIL_PORT', 587))
app.config['MAIL_USE_TLS'] = os.environ.get('MAIL_USE_TLS', 'True').lower() == 'true'
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME')
app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD')
app.config['MAIL_DEFAULT_SENDER'] = os.environ.get('MAIL_DEFAULT_SENDER')

# Import models and db
from models import db, User, Client, Affiliation, Membership, MembershipFunding, Project, Task, Log, UserProjectPin, UserTaskFlag, TIMEZONE, get_current_time, Equipment, UserPreferences, ActivityLog, SchedulingSettings, EquipmentOperatingHours, EquipmentBlockedDate, EquipmentAppointment, GENERAL_PROJECT_NAME, Quote, QuoteLineItem, Checklist, ChecklistItem, FinanceSettings, Site, SitePageview, SiteDaily, SiteDailyPage, SiteDailyReferrer
from analytics_api import analytics_public_bp

# Initialize extensions
db.init_app(app)
app.register_blueprint(analytics_public_bp)
migrate = Migrate(app, db)

# Initialize Flask-Mail
mail = Mail(app)

def send_appointment_notification(appointment):
    """Send email notification for new appointment using Flask-Mail"""
    try:
        # Check if email is configured
        if not app.config.get('MAIL_SERVER'):
            print("Warning: Email not configured, skipping notification")
            return
        
        # Create email content
        appointment_url = f"https://hubtracker.onrender.com/schedule/{appointment.id}"  # Update with your domain
        equipment_name = appointment.equipment.name
        user_name = appointment.user.full_name
        user_email = appointment.user.email
        
        # Convert times to Central Time for email display
        central = pytz.timezone('America/Chicago')
        start_time_central = appointment.start_time.astimezone(central)
        end_time_central = appointment.end_time.astimezone(central)
        
        start_time = start_time_central.strftime('%B %d, %Y at %I:%M %p')
        end_time = end_time_central.strftime('%I:%M %p')
        
        # Calculate duration in Central Time
        duration_hours = (end_time_central - start_time_central).total_seconds() / 3600
        duration = f"{duration_hours:.1f} hours"
        purpose = appointment.purpose or "Not specified"
        
        # Email subject (more personal, less automated)
        subject = f"Equipment Booking Confirmation - {equipment_name}"
        
        # Email body (HTML) - more personal, less automated
        html_content = f"""
        <html>
        <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                <h2 style="color: #2c3e50; border-bottom: 2px solid #3498db; padding-bottom: 10px;">
                    Equipment Booking Confirmation
                </h2>
                
                <p>Hello,</p>
                
                <p>A new equipment booking has been scheduled for the Neurotech Hub:</p>
                
                <div style="background-color: #f8f9fa; padding: 20px; border-radius: 8px; margin: 20px 0;">
                    <table style="width: 100%; border-collapse: collapse;">
                        <tr>
                            <td style="padding: 8px 0; font-weight: bold; width: 120px;">Equipment:</td>
                            <td style="padding: 8px 0;">{equipment_name}</td>
                        </tr>
                        <tr>
                            <td style="padding: 8px 0; font-weight: bold;">User:</td>
                            <td style="padding: 8px 0;">{user_name} ({user_email})</td>
                        </tr>
                        <tr>
                            <td style="padding: 8px 0; font-weight: bold;">Date & Time:</td>
                            <td style="padding: 8px 0;">{start_time} - {end_time}</td>
                        </tr>
                        <tr>
                            <td style="padding: 8px 0; font-weight: bold;">Duration:</td>
                            <td style="padding: 8px 0;">{duration}</td>
                        </tr>
                        <tr>
                            <td style="padding: 8px 0; font-weight: bold;">Purpose:</td>
                            <td style="padding: 8px 0;">{purpose}</td>
                        </tr>
                    </table>
                </div>
                
                <p><strong>View Details:</strong> <a href="{appointment_url}" style="color: #3498db;">{appointment_url}</a></p>
                
                <p>Best regards,<br>
                Neurotech Hub Team</p>
                
                <hr style="border: none; border-top: 1px solid #eee; margin: 30px 0;">
                <p style="color: #7f8c8d; font-size: 12px; text-align: center;">
                    This is an automated notification from the Hub Tracker scheduling system.<br>
                    Washington University in St. Louis
                </p>
            </div>
        </body>
        </html>
        """
        
        # Plain text version
        text_content = f"""
New Equipment Booking

Equipment: {equipment_name}
User: {user_name} ({user_email})
Date & Time: {start_time} - {end_time}
Duration: {duration}
Purpose: {purpose}

View Details: {appointment_url}

This is an automated notification from the Hub Tracker scheduling system.
        """
        
        # Create and send email
        msg = Message(
            subject=subject,
            recipients=[os.environ.get('CONTACT_EMAIL', 'neurotechhub@wustl.edu')],
            html=html_content,
            body=text_content,
            sender=app.config.get('MAIL_DEFAULT_SENDER', 'neurotechhub.notifications@gmail.com'),
            extra_headers={
                'X-Mailer': 'Hub Tracker Scheduling System',
                'X-Priority': '3',
                'X-MSMail-Priority': 'Normal',
                'Importance': 'Normal'
            }
        )
        
        mail.send(msg)
        print("Email notification sent successfully")
        
    except Exception as e:
        print(f"Error sending email notification: {e}")
        # Don't raise the exception - don't break appointment creation

# Template context processors
@app.context_processor
def inject_pinned_projects():
    def get_pinned_projects():
        if 'user_id' not in session:
            return []
        
        # Get pinned projects for current user
        pinned_project_ids = UserProjectPin.query.filter_by(
            user_id=session['user_id']
        ).all()
        
        project_ids = [pin.project_id for pin in pinned_project_ids]
        
        if not project_ids:
            return []
        
        # Get the actual projects with client info
        pinned_projects = Project.query.join(Client).filter(
            Project.id.in_(project_ids)
        ).order_by(Project.name.asc()).all()
        
        # Add open tasks count to each pinned project
        for project in pinned_projects:
            project.open_tasks_count = project.tasks.filter_by(is_complete=False).count()
        
        return pinned_projects
    
    def has_logged_today():
        if 'user_id' not in session:
            return True  # Don't show animation if not logged in
        
        today_start = get_current_time().replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = get_current_time().replace(hour=23, minute=59, second=59, microsecond=999999)
        
        has_logs = Log.query.filter(
            Log.user_id == session['user_id'],
            Log.created_at.between(today_start, today_end)
        ).first() is not None
        
        return has_logs
    
    def should_show_log_reminder():
        if 'user_id' not in session:
            return False  # Don't show reminder if not logged in
        
        current_time = get_current_time()
        
        # Only show reminder after 12PM (noon) Chicago time
        if current_time.hour < 12:
            return False
        
        # Check if user has logged today
        today_start = current_time.replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = current_time.replace(hour=23, minute=59, second=59, microsecond=999999)
        
        has_logs = Log.query.filter(
            Log.user_id == session['user_id'],
            Log.created_at.between(today_start, today_end)
        ).first() is not None
        
        return not has_logs
    
    return dict(
        get_pinned_projects=get_pinned_projects,
        has_logged_today=has_logged_today(),
        should_show_log_reminder=should_show_log_reminder()
    )

# Template filters
@app.template_filter('markdown')
def markdown_filter(text):
    """Convert markdown text to HTML"""
    if not text:
        return ''
    return markdown.markdown(text, extensions=['nl2br', 'fenced_code'])

@app.template_filter('render_tags')
def render_tags(value):
    value = re.sub(r'@\[(.*?)\]', r'<span class="task-tag task-tag-user">@\1</span>', value)
    value = re.sub(r'#\[(.*?)\]', r'<span class="task-tag task-tag-project">#\1</span>', value)
    return Markup(value)

@app.template_filter('autolink')
def autolink_filter(value):
    """Auto-link plain URLs in text and open in new tab."""
    if not value:
        return ''

    text = str(value)
    url_pattern = re.compile(r'(?P<url>(?:https?://|www\.)[^\s<]+)')
    parts = []
    last_idx = 0

    for match in url_pattern.finditer(text):
        start, end = match.span('url')
        url = match.group('url')
        trailing = ''
        while url and url[-1] in '.,;:!?)]}':
            trailing = url[-1] + trailing
            url = url[:-1]
            end -= 1

        if not url:
            continue

        parts.append(escape(text[last_idx:start]))
        href = url if url.startswith(('http://', 'https://')) else f'https://{url}'
        parts.append(
            Markup(
                f'<a href="{escape(href)}" target="_blank" rel="noopener noreferrer">{escape(url)}</a>'
            )
        )
        if trailing:
            parts.append(escape(trailing))
        last_idx = end + len(trailing)

    parts.append(escape(text[last_idx:]))
    return Markup('').join(parts)

@app.template_filter('time_ago')
def time_ago(datetime_obj):
    """Convert datetime to 'time ago' format"""
    if not datetime_obj:
        return ''
    
    from datetime import datetime
    now = get_current_time()
    diff = now - datetime_obj
    
    if diff.days > 0:
        if diff.days == 1:
            return '1 day ago'
        else:
            return f'{diff.days} days ago'
    elif diff.seconds >= 3600:
        hours = diff.seconds // 3600
        if hours == 1:
            return '1 hour ago'
        else:
            return f'{hours} hours ago'
    elif diff.seconds >= 60:
        minutes = diff.seconds // 60
        if minutes == 1:
            return '1 minute ago'
        else:
            return f'{minutes} minutes ago'
    else:
        return 'just now'

@app.template_filter('currency')
def currency_filter(value):
    """Format number as currency with commas and 2 decimal places"""
    if value is None:
        return '$0.00'
    
    try:
        # Convert to float and format with commas and 2 decimal places
        formatted = "${:,.2f}".format(float(value))
        return formatted
    except (ValueError, TypeError):
        return '$0.00'

@app.template_filter('time_until')
def time_until(dt):
    """Calculate time until a datetime in Chicago timezone"""
    if not dt:
        return ''
    
    import pytz
    from datetime import datetime
    
    # Ensure both datetimes are timezone-aware and in Chicago time
    chicago_tz = pytz.timezone('America/Chicago')
    now = datetime.now(chicago_tz)
    
    # If dt is naive, assume it's in Chicago time
    if dt.tzinfo is None:
        dt = chicago_tz.localize(dt)
    # If dt is in a different timezone, convert to Chicago time
    elif dt.tzinfo != chicago_tz:
        dt = dt.astimezone(chicago_tz)
    
    time_diff = dt - now
    hours_until = time_diff.total_seconds() / 3600
    
    if hours_until < 0:
        hours = int(-hours_until)
        if hours < 1:
            minutes = int(-time_diff.total_seconds() / 60)
            return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
        elif hours < 24:
            return f"{hours} hour{'s' if hours != 1 else ''} ago"
        else:
            days = int(hours / 24)
            return f"{days} day{'s' if days != 1 else ''} ago"
    elif hours_until < 1:
        minutes = int(hours_until * 60)
        return f"In {minutes} minute{'s' if minutes != 1 else ''}"
    elif hours_until < 24:
        hours = int(hours_until)
        return f"In {hours} hour{'s' if hours != 1 else ''}"
    elif hours_until < 48:
        return "Tomorrow"
    else:
        days = int(hours_until / 24)
        return f"In {days} day{'s' if days != 1 else ''}"

@app.template_filter('central_time')
def central_time(dt):
    """Convert a datetime to Central Time for display"""
    if not dt:
        return ''
    
    import pytz
    
    # If dt is naive, assume it's in UTC (from database)
    if dt.tzinfo is None:
        utc_tz = pytz.timezone('UTC')
        dt = utc_tz.localize(dt)
    
    # Convert to Central Time
    central_tz = pytz.timezone('America/Chicago')
    central_dt = dt.astimezone(central_tz)
    
    return central_dt

@app.template_filter('duration_hours_central')
def duration_hours_central(appointment):
    """Calculate duration in hours using Central Time"""
    if not appointment.start_time or not appointment.end_time:
        return 0
    
    import pytz
    
    # Convert both times to Central Time for calculation
    central_tz = pytz.timezone('America/Chicago')
    
    # If times are naive, assume they're in UTC
    start_time = appointment.start_time
    end_time = appointment.end_time
    
    if start_time.tzinfo is None:
        utc_tz = pytz.timezone('UTC')
        start_time = utc_tz.localize(start_time)
    if end_time.tzinfo is None:
        utc_tz = pytz.timezone('UTC')
        end_time = utc_tz.localize(end_time)
    
    # Convert to Central Time
    start_central = start_time.astimezone(central_tz)
    end_central = end_time.astimezone(central_tz)
    
    # Calculate duration
    delta = end_central - start_central
    hours = delta.total_seconds() / 3600
    
    # Debug output
    print(f"DEBUG duration_hours_central:")
    print(f"  Original start: {appointment.start_time}")
    print(f"  Original end: {appointment.end_time}")
    print(f"  Start Central: {start_central}")
    print(f"  End Central: {end_central}")
    print(f"  Duration hours: {hours}")
    
    return hours

# Add global functions to Jinja2 environment
app.jinja_env.globals.update(min=min)
app.jinja_env.filters['markdown'] = markdown_filter
app.jinja_env.filters['render_tags'] = render_tags
app.jinja_env.filters['time_ago'] = time_ago
app.jinja_env.filters['currency'] = currency_filter
app.jinja_env.filters['time_until'] = time_until
app.jinja_env.filters['central_time'] = central_time
app.jinja_env.filters['duration_hours_central'] = duration_hours_central

BILL_TYPE_OPTIONS = ('quote', 'invoice', 'planned')
BILL_TYPE_LIST_ORDER = {'invoice': 0, 'quote': 1, 'planned': 2}
FINANCE_MODE_OPTIONS = ('payback', 'profiting')


def parse_quote_finance_mode_form(raw, fallback='payback'):
    value = (raw or '').strip().lower()
    if value in FINANCE_MODE_OPTIONS:
        return value
    return fallback if fallback in FINANCE_MODE_OPTIONS else 'payback'


def parse_quote_profit_percent_form(raw, fallback=50):
    """Integer 0–100; invalid/empty uses fallback (default 50)."""
    value = (raw or '').strip()
    if not value:
        return fallback
    try:
        pct = int(value)
    except (TypeError, ValueError):
        return fallback
    return max(0, min(100, pct))


def quote_is_client_locked(quote):
    """True when the bill has client approval metadata (public view stays read-only for clients)."""
    if not quote:
        return False
    return bool(quote.approved_by_name or quote.approved_at)


def quote_admin_form_locked(quote):
    """Admin billing form is read-only for most fields when client-approved unless admin enabled editing."""
    if not quote:
        return False
    return quote_is_client_locked(quote) and not bool(getattr(quote, 'admin_edit_unlocked', False))


def parse_quote_paid_at_form(raw):
    """Parse Billing Settings Paid Date (YYYY-MM-DD) as Chicago midnight. Empty clears paid_at."""
    from datetime import time as time_cls

    value = (raw or '').strip()
    if not value:
        return None, None
    try:
        day = datetime.strptime(value, '%Y-%m-%d').date()
    except ValueError:
        return None, 'Paid Date must be a valid date.'
    return TIMEZONE.localize(datetime.combine(day, time_cls.min)), None


def quote_finance_profit_amount(quote):
    """Bill subtotal × profit% for Finances; None if not a profiting bill.

    P&L uses product subtotal only — shipping and external overhead are excluded.
    """
    if not quote or (quote.finance_mode or 'payback') != 'profiting':
        return None
    pct = quote.profit_percent if quote.profit_percent is not None else 50
    base = float(quote.subtotal or 0)
    if base < 0:
        base = 0.0
    return base * (pct / 100.0)

TIME_GRID_HOUR_START = 4
TIME_GRID_HOUR_END = 17
TIME_MACHINE_RANGES = {
    '30d': ('Last 30 Days', 30),
    '90d': ('Last 90 Days', 90),
    '1y': ('Last Year', 365),
}


def normalize_week_start(week_param=None):
    """Return Monday (date) for the week containing week_param or today (Chicago)."""
    if week_param:
        try:
            anchor = datetime.strptime(week_param.strip(), '%Y-%m-%d').date()
        except ValueError:
            anchor = get_current_time().date()
    else:
        anchor = get_current_time().date()
    return anchor - timedelta(days=anchor.weekday())


def log_created_at_chicago(log):
    if not log.created_at:
        return None
    dt = log.created_at
    if dt.tzinfo is None:
        return TIMEZONE.localize(dt)
    return dt.astimezone(TIMEZONE)


def _log_project_names(log):
    if not log.project:
        return '', 'No project'
    client_name = log.project.client.name if log.project.client else ''
    return client_name, log.project.name


def _log_project_label(log):
    client_name, project_name = _log_project_names(log)
    if client_name:
        return f"{client_name} - {project_name}"
    return project_name


def merge_slots_into_ranges(slots):
    """Collapse same-day adjacent hour slots into contiguous ranges."""
    from collections import defaultdict

    by_date = defaultdict(set)
    for slot in slots:
        date_str = slot.get('date')
        hour = slot.get('hour')
        if not date_str or hour is None:
            continue
        hour = int(hour)
        if hour < TIME_GRID_HOUR_START or hour > TIME_GRID_HOUR_END:
            continue
        by_date[date_str].add(hour)

    ranges = []
    for date_str in sorted(by_date.keys()):
        hours = sorted(by_date[date_str])
        if not hours:
            continue
        range_start = hours[0]
        prev = hours[0]
        count = 1
        for hour in hours[1:]:
            if hour == prev + 1:
                count += 1
                prev = hour
            else:
                ranges.append({'date': date_str, 'start_hour': range_start, 'hours': count})
                range_start = hour
                prev = hour
                count = 1
        ranges.append({'date': date_str, 'start_hour': range_start, 'hours': count})
    return ranges


def slot_datetime_chicago(date_str, hour):
    from datetime import time as time_cls

    day = datetime.strptime(date_str, '%Y-%m-%d').date()
    naive = datetime.combine(day, time_cls(hour=hour, minute=0))
    return TIMEZONE.localize(naive)


def build_week_grid_state(logs, week_start_date):
    """Map user logs into locked grid cells and per-day other-hours entries."""
    week_end_date = week_start_date + timedelta(days=6)
    locked_cells = []
    occupied = set()
    other_by_day = {i: [] for i in range(7)}

    for log in logs:
        label = _log_project_label(log)
        client_name, project_name = _log_project_names(log)

        if log.is_touch:
            dt = log_created_at_chicago(log)
            if dt and week_start_date <= dt.date() <= week_end_date:
                day_index = (dt.date() - week_start_date).days
                other_by_day[day_index].append({
                    'label': label,
                    'hours': round(float(log.hours or 0), 2),
                    'log_id': log.id,
                    'notes': log.notes or '',
                })
            continue

        hours_val = float(log.hours or 0)
        if hours_val <= 0:
            continue

        dt = log_created_at_chicago(log)
        if not dt:
            continue

        start_dt = dt.replace(minute=0, second=0, microsecond=0)
        full_hours = int(hours_val)
        fractional = hours_val - full_hours

        for i in range(full_hours):
            chunk_dt = start_dt + timedelta(hours=i)
            chunk_date = chunk_dt.date()
            if chunk_date < week_start_date or chunk_date > week_end_date:
                continue
            day_index = (chunk_date - week_start_date).days
            hour = chunk_dt.hour

            if TIME_GRID_HOUR_START <= hour <= TIME_GRID_HOUR_END:
                key = (chunk_date.isoformat(), hour)
                if key not in occupied:
                    occupied.add(key)
                    locked_cells.append({
                        'day_index': day_index,
                        'hour': hour,
                        'log_id': log.id,
                        'project_id': log.project_id,
                        'client_name': client_name,
                        'project_name': project_name,
                        'notes': log.notes or '',
                        'status': 'locked',
                    })
            else:
                other_by_day[day_index].append({
                    'label': label,
                    'hours': 1.0,
                    'log_id': log.id,
                    'notes': log.notes or '',
                })

        if fractional > 0.001:
            last_dt = start_dt + timedelta(hours=full_hours)
            chunk_date = last_dt.date()
            if week_start_date <= chunk_date <= week_end_date:
                day_index = (chunk_date - week_start_date).days
                other_by_day[day_index].append({
                    'label': label,
                    'hours': round(fractional, 2),
                    'log_id': log.id,
                    'notes': log.notes or '',
                })

    return locked_cells, other_by_day, occupied


def compute_day_totals_for_week(logs, week_start_date):
    totals = [0.0] * 7
    week_end_date = week_start_date + timedelta(days=6)
    for log in logs:
        dt = log_created_at_chicago(log)
        if not dt:
            continue
        log_date = dt.date()
        if week_start_date <= log_date <= week_end_date:
            day_index = (log_date - week_start_date).days
            totals[day_index] += float(log.hours or 0)
    return [round(t, 1) for t in totals]


def _week_logs_for_user(user_id, week_start_date):
    from datetime import time as time_cls
    from sqlalchemy.orm import joinedload

    week_end_date = week_start_date + timedelta(days=6)
    week_start_dt = TIMEZONE.localize(datetime.combine(week_start_date, time_cls.min))
    week_end_exclusive = TIMEZONE.localize(
        datetime.combine(week_end_date + timedelta(days=1), time_cls.min)
    )
    return (
        Log.query.options(joinedload(Log.project).joinedload(Project.client))
        .filter(
            Log.user_id == user_id,
            Log.created_at >= week_start_dt,
            Log.created_at < week_end_exclusive,
        )
        .all()
    )


def compute_week_project_breakdown(logs, user_id, week_start_date):
    """Per-project this-week hours/%, last-week hours, and all-time hours for the user."""
    from collections import defaultdict
    from datetime import time as time_cls

    weekly_by_project = defaultdict(float)
    meta_by_project = {}
    for log in logs:
        hours_val = float(log.hours or 0)
        if hours_val <= 0:
            continue
        project_id = log.project_id
        weekly_by_project[project_id] += hours_val
        if project_id not in meta_by_project:
            client_name, project_name = _log_project_names(log)
            meta_by_project[project_id] = {
                'client_name': client_name,
                'project_name': project_name,
            }

    week_total = sum(weekly_by_project.values())
    project_ids = [pid for pid in weekly_by_project.keys() if pid is not None]

    last_week_start = week_start_date - timedelta(days=7)
    last_week_end = week_start_date - timedelta(days=1)
    last_week_start_dt = TIMEZONE.localize(datetime.combine(last_week_start, time_cls.min))
    last_week_end_exclusive = TIMEZONE.localize(
        datetime.combine(last_week_end + timedelta(days=1), time_cls.min)
    )

    last_week_by_project = {}
    all_time_by_project = {}
    last_week_total = float(
        db.session.query(func.coalesce(func.sum(Log.hours), 0))
        .filter(
            Log.user_id == user_id,
            Log.created_at >= last_week_start_dt,
            Log.created_at < last_week_end_exclusive,
        )
        .scalar()
        or 0
    )
    if project_ids:
        last_week_rows = (
            db.session.query(Log.project_id, func.coalesce(func.sum(Log.hours), 0))
            .filter(
                Log.user_id == user_id,
                Log.project_id.in_(project_ids),
                Log.created_at >= last_week_start_dt,
                Log.created_at < last_week_end_exclusive,
            )
            .group_by(Log.project_id)
            .all()
        )
        last_week_by_project = {pid: float(total or 0) for pid, total in last_week_rows}

        all_time_rows = (
            db.session.query(Log.project_id, func.coalesce(func.sum(Log.hours), 0))
            .filter(Log.user_id == user_id, Log.project_id.in_(project_ids))
            .group_by(Log.project_id)
            .all()
        )
        all_time_by_project = {pid: float(total or 0) for pid, total in all_time_rows}

    if None in weekly_by_project:
        last_week_by_project[None] = float(
            db.session.query(func.coalesce(func.sum(Log.hours), 0))
            .filter(
                Log.user_id == user_id,
                Log.project_id.is_(None),
                Log.created_at >= last_week_start_dt,
                Log.created_at < last_week_end_exclusive,
            )
            .scalar()
            or 0
        )
        all_time_by_project[None] = float(
            db.session.query(func.coalesce(func.sum(Log.hours), 0))
            .filter(Log.user_id == user_id, Log.project_id.is_(None))
            .scalar()
            or 0
        )

    breakdown = []
    for project_id, weekly_hours in weekly_by_project.items():
        meta = meta_by_project.get(project_id) or {'client_name': '', 'project_name': 'No project'}
        weekly_hours = round(weekly_hours, 1)
        percent = round((weekly_hours / week_total) * 100, 1) if week_total > 0 else 0.0
        last_week_hours = round(last_week_by_project.get(project_id, 0.0), 1)
        last_week_percent = (
            round((last_week_hours / last_week_total) * 100, 1) if last_week_total > 0 else 0.0
        )
        breakdown.append({
            'project_id': project_id,
            'client_name': meta['client_name'],
            'project_name': meta['project_name'],
            'weekly_hours': weekly_hours,
            'weekly_percent': percent,
            'last_week_hours': last_week_hours,
            'last_week_percent': last_week_percent,
            'all_time_hours': round(all_time_by_project.get(project_id, 0.0), 1),
        })
    breakdown.sort(key=lambda row: (-row['weekly_hours'], row['project_name'].lower()))
    return breakdown, round(last_week_total, 1)


def require_admin():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    if session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('dashboard'))
    return None


def parse_decimal(value, default='0'):
    raw = value if value is not None and value != '' else default
    try:
        return Decimal(str(raw)).quantize(Decimal('0.01'))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal(default).quantize(Decimal('0.01'))


def parse_discount_percent(value):
    discount = parse_decimal(value, default='0')
    if discount < Decimal('0'):
        return Decimal('0.00')
    if discount > Decimal('100'):
        return Decimal('100.00')
    return discount


def parse_units_multiplier(value):
    try:
        units = int(str(value).strip()) if value is not None and str(value).strip() != '' else 1
    except (ValueError, TypeError):
        return 1
    if units <= 0:
        return 1
    return units


def generate_quote_id(issue_date):
    if isinstance(issue_date, datetime):
        issue_date = issue_date.date()

    prefix = issue_date.strftime('%Y%m%d')
    max_attempts = 5

    for _ in range(max_attempts):
        with db.session.no_autoflush:
            latest_quote = Quote.query.filter(Quote.quote_id.like(f'{prefix}-%')).order_by(Quote.quote_id.desc()).first()
        next_seq = 1
        if latest_quote and '-' in latest_quote.quote_id:
            try:
                next_seq = int(latest_quote.quote_id.split('-')[1]) + 1
            except (ValueError, IndexError):
                next_seq = 1
        return f'{prefix}-{next_seq:02d}'

    raise RuntimeError('Unable to generate quote id')


def parse_quote_line_items(form):
    items = []
    names = form.getlist('line_item_name[]')
    descriptions = form.getlist('line_item_description[]')
    quantities = form.getlist('line_item_quantity[]')
    unit_prices = form.getlist('line_item_unit_price[]')

    max_count = max(len(names), len(descriptions), len(quantities), len(unit_prices), 0)
    for idx in range(max_count):
        name = (names[idx] if idx < len(names) else '').strip()
        description = (descriptions[idx] if idx < len(descriptions) else '').strip()
        quantity = parse_decimal(quantities[idx] if idx < len(quantities) else '0')
        unit_price = parse_decimal(unit_prices[idx] if idx < len(unit_prices) else '0')

        if not name and quantity == 0 and unit_price == 0 and not description:
            continue
        if not name:
            continue

        line_total = (quantity * unit_price).quantize(Decimal('0.01'))
        items.append({
            'sort_order': idx,
            'item_name': name,
            'description': description or None,
            'quantity': quantity,
            'unit_price': unit_price,
            'line_total': line_total,
        })
    return items


def recalculate_quote_totals(quote, parsed_line_items=None):
    base_subtotal = Decimal('0.00')
    if parsed_line_items is not None:
        for item_data in parsed_line_items:
            base_subtotal += Decimal(item_data.get('line_total', 0) or 0)
    else:
        active_items = [item for item in list(quote.line_items) if item not in db.session.deleted]
        line_items_sorted = sorted(active_items, key=lambda x: x.sort_order or 0)
        for item in line_items_sorted:
            item.line_total = (Decimal(item.quantity or 0) * Decimal(item.unit_price or 0)).quantize(Decimal('0.01'))
            base_subtotal += Decimal(item.line_total or 0)

    quote.units_multiplier = parse_units_multiplier(getattr(quote, 'units_multiplier', 1))
    quote.subtotal = (base_subtotal * Decimal(quote.units_multiplier or 1)).quantize(Decimal('0.01'))
    quote.shipping_amount = Decimal(quote.shipping_amount or 0).quantize(Decimal('0.01'))
    quote.discount_percent = parse_discount_percent(quote.discount_percent)
    discount_amount = (quote.subtotal * (quote.discount_percent / Decimal('100'))).quantize(Decimal('0.01'))
    shipping_component = Decimal('0.00') if quote.shipping_tbd else quote.shipping_amount
    # Overhead applies to post-discount product total and shipping.
    taxable_total = (quote.subtotal - discount_amount + shipping_component).quantize(Decimal('0.01'))
    if bool(getattr(quote, 'external_customer_tax', False)):
        quote.tax_amount = (taxable_total * Decimal('0.20')).quantize(Decimal('0.01'))
    else:
        quote.tax_amount = Decimal('0.00')
    quote.total_amount = (taxable_total + quote.tax_amount).quantize(Decimal('0.01'))


def refresh_quote_totals_for_display(quote, persist=True):
    """Recompute bill totals for client/preview views.

    When persist is True and tax/total changed, write the corrected values so
    Billing/Finances stay aligned without requiring a manual re-save.
    """
    if not quote:
        return
    before_tax = Decimal(quote.tax_amount or 0).quantize(Decimal('0.01'))
    before_total = Decimal(quote.total_amount or 0).quantize(Decimal('0.01'))
    recalculate_quote_totals(quote)
    if not persist:
        return
    if quote.tax_amount != before_tax or quote.total_amount != before_total:
        db.session.commit()


@app.route('/')
def index():
    # Public landing page - show general metrics without sensitive data
    from datetime import timedelta
    from sqlalchemy import func
    
    # Get public-friendly metrics
    total_projects = Project.query.filter_by(status='Active').count()  # Only active projects
    total_clients = Client.query.count()
    total_active_projects = Project.query.filter_by(status='Active').count()
    total_users = User.query.count()
    now = get_current_time()
    total_memberships = db.session.query(Membership.id).join(
        MembershipFunding, MembershipFunding.membership_id == Membership.id
    ).filter(
        MembershipFunding.start_date <= now,
        MembershipFunding.end_date >= now
    ).distinct().count()
    open_tasks = Task.query.filter_by(is_complete=False).count()
    total_equipment = Equipment.query.count()
    
    # Last 30 days activity (including today)
    thirty_days_ago = get_current_time() - timedelta(days=29)  # Changed from 30 to 29
    
    # Tasks completed in last 30 days (general count)
    tasks_completed_recently = Task.query.filter(
        Task.completed_on >= thirty_days_ago,
        Task.is_complete == True
    ).count()
    
    # Get daily task completion for chart (last 30 days, including today)
    activity_data = []
    for i in range(30):  # Back to 30 days
        date = thirty_days_ago + timedelta(days=i)
        date_start = date.replace(hour=0, minute=0, second=0, microsecond=0)
        date_end = date_start + timedelta(days=1)
        
        daily_tasks = Task.query.filter(
            Task.completed_on >= date_start,
            Task.completed_on < date_end,
            Task.is_complete == True
        ).count()
        
        activity_data.append({
            'date': date.strftime('%Y-%m-%d'),
            'tasks': daily_tasks
        })
    
    # Get trends data for chart (last 30 days) - Hours Logged and Projects Touched
    trends_data = []
    for i in range(30):
        date = thirty_days_ago + timedelta(days=i)
        date_start = date.replace(hour=0, minute=0, second=0, microsecond=0)
        date_end = date_start + timedelta(days=1)
        
        # Calculate total hours logged for this day (including touch logs as 0.5 hours each)
        detailed_hours = db.session.query(func.sum(Log.hours)).filter(
            Log.created_at >= date_start,
            Log.created_at < date_end,
            Log.is_touch.is_(False),
            Log.hours.isnot(None)
        ).scalar() or 0
        
        # Get actual hours from touch logs
        touch_hours = db.session.query(func.sum(Log.hours)).filter(
            Log.created_at >= date_start,
            Log.created_at < date_end,
            Log.is_touch.is_(True),
            Log.hours.isnot(None)
        ).scalar() or 0
        
        total_hours = detailed_hours + touch_hours
        
        # Calculate projects touched based on activity logs
        projects_touched = set()
        
        try:
            # Get activity logs for this day
            daily_activities = ActivityLog.query.filter(
                ActivityLog.created_at >= date_start,
                ActivityLog.created_at < date_end
            ).all()
            
            for activity in daily_activities:
                project_id = None
                
                if activity.activity_type == 'task_completed':
                    # Get project from task
                    if activity.new_value and 'project_id' in activity.new_value:
                        project_id = activity.new_value['project_id']
                
                elif activity.activity_type == 'project_status_change':
                    # Entity_id is the project_id
                    project_id = activity.entity_id
                
                elif activity.activity_type in ['time_logged', 'touch_logged']:
                    # Get project from log entry
                    if activity.entity_type == 'log':
                        log_entry = db.session.get(Log, activity.entity_id)
                        if log_entry:
                            project_id = log_entry.project_id
                
                if project_id:
                    projects_touched.add(project_id)
        
        except Exception as e:
            # If ActivityLog table doesn't exist or there's an error, default to 0
            projects_touched = set()
        
        trends_data.append({
            'date': date.strftime('%Y-%m-%d'),
            'hours': round(total_hours, 1),
            'projects_touched': len(projects_touched)
        })
    
    # Get task velocity data (tasks completed per day, last 30 days)
    task_velocity_data = []
    for i in range(30):
        date = thirty_days_ago + timedelta(days=i)
        date_start = date.replace(hour=0, minute=0, second=0, microsecond=0)
        date_end = date_start + timedelta(days=1)
        
        daily_tasks = Task.query.filter(
            Task.completed_on >= date_start,
            Task.completed_on < date_end,
            Task.is_complete == True
        ).count()
        
        task_velocity_data.append({
            'date': date.strftime('%Y-%m-%d'),
            'tasks_completed': daily_tasks
        })
    
    # Project Status Data for pie chart (exclude default project)
    project_status_data = {
        'Active': Project.query.filter(Project.status == 'Active', Project.is_default == False).count(),
        'Awaiting': Project.query.filter(Project.status == 'Awaiting', Project.is_default == False).count(),
        'Paused': Project.query.filter(Project.status == 'Paused', Project.is_default == False).count(),
        'Archived': Project.query.filter(Project.status == 'Archived', Project.is_default == False).count()
    }
    
    # Recent Activity for public display (limit 10 items, sanitized)
    public_activities = []
    try:
        recent_activities = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(10).all()
        
        for activity in recent_activities:
            activity_item = None
            
            if activity.activity_type == 'task_completed':
                activity_item = {
                    'type': 'task_completed',
                    'description': 'Task completed for a project',
                    'created_at': activity.created_at
                }
            elif activity.activity_type == 'project_status_change':
                old_status = activity.old_value.get('status') if activity.old_value else 'Unknown'
                new_status = activity.new_value.get('status') if activity.new_value else 'Unknown'
                activity_item = {
                    'type': 'project_status_change',
                    'description': f'A project status changed from {old_status} to {new_status}',
                    'created_at': activity.created_at
                }
            elif activity.activity_type == 'time_logged':
                activity_item = {
                    'type': 'time_logged',
                    'description': 'Time logged for a project',
                    'created_at': activity.created_at
                }
            elif activity.activity_type == 'touch_logged':
                activity_item = {
                    'type': 'touch_logged',
                    'description': 'Quick touch logged for a project',
                    'created_at': activity.created_at
                }
            elif activity.activity_type == 'project_created':
                activity_item = {
                    'type': 'project_created',
                    'description': 'New project created',
                    'created_at': activity.created_at
                }
            elif activity.activity_type == 'client_created':
                activity_item = {
                    'type': 'client_created',
                    'description': 'New client added',
                    'created_at': activity.created_at
                }
            elif activity.activity_type == 'membership_created':
                activity_item = {
                    'type': 'membership_created',
                    'description': 'New membership created',
                    'created_at': activity.created_at
                }
            elif activity.activity_type == 'user_created':
                activity_item = {
                    'type': 'user_created',
                    'description': 'New team member added',
                    'created_at': activity.created_at
                }
            
            if activity_item:
                public_activities.append(activity_item)
    
    except Exception as e:
        print(f"Warning: Error processing activities for landing page: {e}")
        public_activities = []
    
    # Update variable names for metrics partial compatibility
    total_members = total_memberships  # Rename for partial compatibility
    
    return render_template('landing.html',
                         total_members=total_members,
                         total_projects=total_projects,
                         total_clients=total_clients,
                         open_tasks=open_tasks,
                         activity_data=activity_data,
                         trends_data=trends_data,
                         task_velocity_data=task_velocity_data,
                         project_status_data=project_status_data,
                         public_activities=public_activities)

@app.route('/login', methods=['GET', 'POST'])
def login():
    # If user is already logged in, redirect to dashboard
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    
    # Check if this is first-time setup (no users exist)
    user_count = User.query.count()
    
    if user_count == 0:
        if request.method == 'POST':
            # Create first admin user
            first_name = request.form.get('first_name', '').strip()
            last_name = request.form.get('last_name', '').strip()
            email = request.form.get('email', '').strip()
            password = request.form.get('password', '').strip()
            
            if not first_name or not email or not password:
                flash('First name, email, and password are required', 'error')
                return render_template('login.html', first_time_setup=True)
            
            # Check if email already exists (shouldn't happen in first-time setup)
            existing_user = User.query.filter_by(email=email).first()
            if existing_user:
                flash('Email already exists', 'error')
                return render_template('login.html', first_time_setup=True)
            
            # Create admin user
            user = User(
                first_name=first_name,
                email=email,
                role='admin'
            )
            user.set_last_name(last_name)
            user.set_password(password)
            
            db.session.add(user)
            db.session.commit()
            
            # Log them in
            session['user_id'] = user.id
            session['user_name'] = user.full_name
            session['role'] = user.role
            session.permanent = True  # Make session permanent for extended lifetime
            flash('Welcome! Your admin account has been created.', 'success')
            return redirect(url_for('dashboard'))
        
        # Show first-time setup form
        return render_template('login.html', first_time_setup=True)
    
    # Normal login flow
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '').strip()
        
        if not email:
            flash('Email is required', 'error')
            return render_template('login.html')
        
        user = User.query.filter_by(email=email).first()
        if not user:
            flash('Invalid email or password', 'error')
            return render_template('login.html')
        
        # Only check password for admin users
        if user.role == 'admin':
            if not password:
                flash('Password is required for admin users', 'error')
                return render_template('login.html')
            if not user.check_password(password):
                flash('Invalid email or password', 'error')
                return render_template('login.html')
        
        # Only allow admin users to login for now
        if user.role != 'admin':
            flash('Only administrators can login at this time', 'error')
            return render_template('login.html')
        
        session['user_id'] = user.id
        session['user_name'] = user.full_name
        session['role'] = user.role
        session.permanent = True  # Make session permanent for extended lifetime
        return redirect(url_for('dashboard'))
    
    return render_template('login.html')

@app.route('/login/<int:user_id>')
def login_user(user_id):
    # This route is deprecated but kept for backward compatibility
    # Redirect to main login page
    return redirect(url_for('login'))

@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user = db.session.get(User, session['user_id'])
    
    # Get tasks assigned to current user - filter out completed (for dashboard widget)
    tasks_for_me_query = Task.query.filter(
        (Task.assigned_to == session['user_id']) &
        (Task.is_complete == False)
    ).order_by(Task.created_at.desc()).all()
    
    # Get tasks created by current user - filter out completed (for dashboard widget)
    tasks_i_created_query = Task.query.filter(
        (Task.created_by == session['user_id']) &
        (Task.is_complete == False)
    ).order_by(Task.created_at.desc()).all()
    
    # Serialize tasks for JSON
    tasks_for_me = [serialize_task(task) for task in tasks_for_me_query]
    tasks_i_created = [serialize_task(task) for task in tasks_i_created_query]
    
    # Get upcoming equipment appointments
    from datetime import datetime, timedelta
    import pytz
    
    # Use Central Time for display, but UTC for database queries
    central = pytz.timezone('America/Chicago')
    now_central = datetime.now(central)
    
    # Convert to UTC for database query (since database stores in UTC)
    utc = pytz.timezone('UTC')
    now_utc = now_central.astimezone(utc)
    today_start_utc = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    
    # Debug: Print query parameters
    print(f"\nDEBUG Dashboard Appointments Query:")
    print(f"Current time (Central): {now_central}")
    print(f"Current time (UTC): {now_utc}")
    print(f"Today start (UTC): {today_start_utc}")
    
    # First get all appointments to check what exists
    all_appointments = EquipmentAppointment.query.all()
    print(f"\nDEBUG All Appointments ({len(all_appointments)}):")
    for appt in all_appointments:
        print(f"ID: {appt.id}, Equipment: {appt.equipment_id}, "
              f"Start: {appt.start_time}, Status: {appt.status}")
    
    # Now run the filtered query - for admins, show all appointments including cancelled for today
    upcoming_appointments_query = EquipmentAppointment.query.filter(
        EquipmentAppointment.start_time >= today_start_utc  # Show all of today's appointments
    )
    
    # Only filter by user if not an admin
    if session.get('role') != 'admin':
        upcoming_appointments_query = upcoming_appointments_query.filter(
            EquipmentAppointment.user_id == session['user_id']
        )
    
    upcoming_appointments = upcoming_appointments_query.order_by(
        EquipmentAppointment.start_time.asc()
    ).limit(5).all()
    
    print(f"\nDEBUG Filtered Appointments ({len(upcoming_appointments)}):")
    for appt in upcoming_appointments:
        print(f"ID: {appt.id}, Start: {appt.start_time}, Status: {appt.status}")
    
    # Recent Activity (limit 10 items)
    recent_activities = []
    try:
        # Check if ActivityLog table exists by trying to query it
        recent_activities = ActivityLog.query.order_by(ActivityLog.created_at.desc()).limit(10).all()
    except Exception as e:
        print(f"Warning: ActivityLog table not available: {e}")
        # Set empty list to prevent further errors
        recent_activities = []
    
    # Process activities for display - combine all into single list for proper ordering
    all_activities = []
    
    try:
        for activity in recent_activities:
            if activity.activity_type == 'task_completed':
                # Get the task details
                task = db.session.get(Task, activity.entity_id)
                if task:
                    all_activities.append({
                        'type': 'task_completed',
                        'data': serialize_task(task),
                        'created_at': activity.created_at
                    })
            elif activity.activity_type == 'task_created' and activity.entity_id:
                # Get the task details for assignments
                task = db.session.get(Task, activity.entity_id)
                if task:
                    all_activities.append({
                        'type': 'task_created',
                        'data': serialize_task(task),
                        'created_at': activity.created_at
                    })
            elif activity.activity_type == 'time_logged':
                # Get the log details
                log = db.session.get(Log, activity.entity_id)
                if log:
                    all_activities.append({
                        'type': 'time_logged',
                        'data': log,
                        'created_at': activity.created_at
                    })
            elif activity.activity_type == 'project_status_change':
                all_activities.append({
                    'type': 'project_status_change',
                    'data': activity,
                    'created_at': activity.created_at
                })
            elif activity.activity_type == 'client_created':
                all_activities.append({
                    'type': 'client_created',
                    'data': activity,
                    'created_at': activity.created_at
                })
            elif activity.activity_type in ['membership_supplement_added', 'membership_funding_added']:
                all_activities.append({
                    'type': 'membership_funding_added',
                    'data': activity,
                    'created_at': activity.created_at
                })
            elif activity.activity_type == 'user_created':
                all_activities.append({
                    'type': 'user_created',
                    'data': activity,
                    'created_at': activity.created_at
                })
            elif activity.activity_type == 'project_created':
                all_activities.append({
                    'type': 'project_created',
                    'data': activity,
                    'created_at': activity.created_at
                })
            elif activity.activity_type == 'membership_created':
                all_activities.append({
                    'type': 'membership_created',
                    'data': activity,
                    'created_at': activity.created_at
                })
    except Exception as e:
        print(f"Warning: Error processing activities: {e}")
    
    # Get active projects for kanban board (exclude default project)
    active_projects = Project.query.filter(Project.status == 'Active', Project.is_default == False).order_by(Project.name.asc()).all()
    awaiting_projects = Project.query.filter(Project.status == 'Awaiting', Project.is_default == False).order_by(Project.name.asc()).all()
    paused_projects = Project.query.filter(Project.status == 'Paused', Project.is_default == False).order_by(Project.name.asc()).all()
    
    # Get clients and users for project/client forms
    clients = Client.query.order_by(Client.name.asc()).all()
    users = User.query.filter_by(role='admin').order_by(User.first_name.asc()).all()
    memberships = Membership.query.order_by(Membership.title.asc()).all()
    affiliations = Affiliation.query.order_by(Affiliation.name.asc()).all()
    
    # Get current day of week for greeting
    day_of_week = now_central.strftime('%A')
    
    return render_template('dashboard.html',
                         user=user,
                         tasks_for_me=tasks_for_me,
                         tasks_i_created=tasks_i_created,
                         all_activities=all_activities,
                         day_of_week=day_of_week,
                         upcoming_appointments=upcoming_appointments,
                         now=now_central,  # Pass the localized current time
                         # Kanban data
                         active_projects=active_projects,
                         awaiting_projects=awaiting_projects,
                         paused_projects=paused_projects,
                         # Form data
                         clients=clients,
                         users=users,
                         memberships=memberships,
                         affiliations=affiliations)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/api/projects')
def get_projects():
    if 'user_id' not in session:
        return {'projects': []}, 401
    
    # Order projects: default project first, then by most recently updated
    projects = Project.query.join(Client).filter(
        Project.status != 'Archived'
    ).order_by(
        Project.is_default.desc(),  # Default project first
        Project.updated_at.desc()   # Then most recently updated
    ).all()
    
    return {
        'projects': [
            {
                'id': p.id,
                'name': p.name,
                'client_name': p.client.name,
                'display_name': f"{p.name} ({p.client.name})",
                'is_default': p.is_default
            }
            for p in projects
        ]
    }

@app.route('/api/users')
def get_users():
    if 'user_id' not in session:
        return {'users': []}, 401
    
    users = User.query.all()
    return {
        'users': [
            {
                'id': u.id,
                'name': u.full_name,
                'first_name': u.first_name
            }
            for u in users
        ]
    }

@app.route('/api/memberships')
def get_memberships():
    if 'user_id' not in session:
        return {'memberships': []}, 401
    
    memberships = Membership.query.all()
    return {
        'memberships': [
            {
                'id': m.id,
                'title': m.title
            }
            for m in memberships
        ]
    }

@app.route('/api/clients')
def get_clients():
    if 'user_id' not in session:
        return {'clients': []}, 401
    
    clients = Client.query.all()
    return {
        'clients': [
            {
                'id': c.id,
                'name': c.name
            }
            for c in clients
        ]
    }

@app.route('/api/export-report', methods=['POST'])
def export_report():
    if 'user_id' not in session:
        return {'error': 'Not logged in'}, 401
    
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
        from datetime import datetime, timedelta
        import io
        
        # Get form data (support JSON or form-encoded)
        data = request.get_json(silent=True) or request.form
        start_date_str = data.get('start_date')
        end_date_str = data.get('end_date')
        filter_type = data.get('filter_type', 'all')
        filter_value = data.get('filter_value', '')
        
        # Parse dates
        start_date = datetime.strptime(start_date_str, '%Y-%m-%d')
        end_date = datetime.strptime(end_date_str, '%Y-%m-%d')
        
        # Create workbook
        wb = Workbook()
        
        # Remove default sheet
        wb.remove(wb.active)
        
        # Create header sheet
        header_ws = wb.create_sheet("Report Info")
        
        # Add header information
        header_ws['A1'] = "Hub Tracker Report"
        header_ws['A1'].font = Font(size=16, bold=True)
        
        header_ws['A3'] = "Date Range:"
        header_ws['B3'] = f"{start_date.strftime('%B %d, %Y')} - {end_date.strftime('%B %d, %Y')}"
        
        header_ws['A4'] = "Filter:"
        if filter_type == 'all':
            header_ws['B4'] = "All Memberships and Clients"
        elif filter_type == 'membership':
            membership = db.session.get(Membership, filter_value)
            header_ws['B4'] = f"Membership: {membership.title if membership else 'Unknown'}"
        elif filter_type == 'client':
            client = db.session.get(Client, filter_value)
            header_ws['B4'] = f"Client: {client.name if client else 'Unknown'}"
        
        header_ws['A6'] = "Generated:"
        header_ws['B6'] = datetime.now().strftime('%B %d, %Y at %I:%M %p')
        
        # Auto-adjust column widths
        for column in header_ws.columns:
            max_length = 0
            column_letter = get_column_letter(column[0].column)
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            header_ws.column_dimensions[column_letter].width = adjusted_width
        
        # Create data sheet
        data_ws = wb.create_sheet("Project Data")
        
        # Define styles
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
        membership_font = Font(bold=True, size=12)
        membership_fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
        client_font = Font(bold=True)
        client_fill = PatternFill(start_color="E7E6E6", end_color="E7E6E6", fill_type="solid")
        border = Border(
            left=Side(style='thin'),
            right=Side(style='thin'),
            top=Side(style='thin'),
            bottom=Side(style='thin')
        )
        
        # Add headers
        headers = [
            "Membership", "Client", "Project", "Log Type", "User", "Date/Time", "Hours", "Cost", "Notes", "Status"
        ]
        for col, header in enumerate(headers, 1):
            cell = data_ws.cell(row=1, column=col, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.border = border
            cell.alignment = Alignment(horizontal="center")
        
        # Helper function to calculate project totals
        def calculate_project_totals(project_id, start_date, end_date):
            """Calculate total hours and cost for a project within date range"""
            from sqlalchemy import func
            from datetime import timedelta
            
            # Get detailed logs with actual hours and costs
            detailed_logs = db.session.query(
                func.sum(Log.hours).label('total_hours'),
                func.sum(Log.fixed_cost).label('total_cost')
            ).filter(
                Log.project_id == project_id,
                Log.created_at >= start_date,
                Log.created_at < end_date + timedelta(days=1),
                Log.is_touch.is_(False)
            ).first()
            
            # Get actual hours from touch logs
            touch_hours = db.session.query(func.sum(Log.hours)).filter(
                Log.project_id == project_id,
                Log.created_at >= start_date,
                Log.created_at < end_date + timedelta(days=1),
                Log.is_touch.is_(True),
                Log.hours.isnot(None)
            ).scalar() or 0
            
            total_hours = float(detailed_logs.total_hours or 0) + touch_hours
            total_cost = float(detailed_logs.total_cost or 0)
            
            return total_hours, total_cost
        
        # Helper function to calculate membership remaining
        def calculate_membership_remaining(membership_id):
            """Calculate remaining budget and time for a membership, using funding-aware totals"""
            membership = db.session.get(Membership, membership_id)
            if not membership:
                return 0, 0
            # Use active funding-aware properties directly
            total_budget = float(membership.total_budget or 0)
            total_time = float(membership.total_time or 0)
            earliest_funding_start = membership.funding_entries.order_by(MembershipFunding.start_date.asc()).first()
            start_anchor = earliest_funding_start.start_date if earliest_funding_start else datetime(2020, 1, 1)
            # Calculate used cost and time for this membership (all clients/projects)
            clients = Client.query.filter_by(membership_id=membership_id).all()
            client_ids = [c.id for c in clients]
            projects = Project.query.filter(Project.client_id.in_(client_ids)).all()
            used_cost = 0
            used_time = 0
            for project in projects:
                hours, cost = calculate_project_totals(project.id, start_anchor, datetime.now())
                used_time += hours
                used_cost += cost
            remaining_budget = total_budget - used_cost
            remaining_time = total_time - used_time
            return remaining_budget, remaining_time
        
        # Get memberships based on filter
        if filter_type == 'membership':
            memberships = [db.session.get(Membership, filter_value)] if filter_value else []
        elif filter_type == 'client':
            client = db.session.get(Client, filter_value)
            memberships = [client.membership] if client and client.membership else []
        else:  # all
            memberships = Membership.query.all()
        
        # Build report data
        row = 2
        membership_summaries = []
        
        for membership in memberships:
            if not membership:
                continue
                
            # Add membership header (merged row for clarity)
            membership_cell = data_ws.cell(row=row, column=1, value=membership.title)
            membership_cell.font = membership_font
            membership_cell.fill = membership_fill
            membership_cell.border = border
            row += 1

            clients = Client.query.filter_by(membership_id=membership.id).all()
            membership_total_hours = 0
            membership_total_cost = 0

            for client in clients:
                projects = Project.query.filter_by(client_id=client.id).all()
                
                # Check if this client has any projects with activity in the date range
                client_has_activity = False
                for project in projects:
                    logs = Log.query.filter(
                        Log.project_id == project.id,
                        Log.created_at >= start_date,
                        Log.created_at < end_date + timedelta(days=1)
                    ).first()
                    if logs:
                        client_has_activity = True
                        break
                
                # Skip clients with no activity in the date range
                if not client_has_activity:
                    continue

                # Add client header (merged row for clarity)
                client_cell = data_ws.cell(row=row, column=2, value=client.name)
                client_cell.font = client_font
                client_cell.fill = client_fill
                client_cell.border = border
                row += 1

                client_total_hours = 0
                client_total_cost = 0

                for project in projects:
                    # Fetch all logs for this project in the date range first
                    logs = Log.query.filter(
                        Log.project_id == project.id,
                        Log.created_at >= start_date,
                        Log.created_at < end_date + timedelta(days=1)
                    ).order_by(Log.created_at).all()

                    # Skip projects with no activity in the date range
                    if not logs:
                        continue

                    # Add project header (merged row for clarity)
                    project_cell = data_ws.cell(row=row, column=3, value=project.name)
                    project_cell.font = Font(italic=True)
                    project_cell.border = border
                    row += 1

                    project_hours = 0
                    project_cost = 0

                    for log in logs:
                        log_type = "Project Touched" if log.is_touch else "Time/Cost Log"
                        user_name = log.user.full_name if log.user else "Unknown"
                        dt_str = log.created_at.strftime('%Y-%m-%d %I:%M %p') if log.created_at else ""
                        hours = float(log.hours or 0)
                        cost = float(log.fixed_cost or 0)
                        notes = log.notes or ""
                        status = project.status

                        # Write log row
                        data_ws.cell(row=row, column=1, value=membership.title).border = border
                        data_ws.cell(row=row, column=2, value=client.name).border = border
                        data_ws.cell(row=row, column=3, value=project.name).border = border
                        data_ws.cell(row=row, column=4, value=log_type).border = border
                        data_ws.cell(row=row, column=5, value=user_name).border = border
                        data_ws.cell(row=row, column=6, value=dt_str).border = border
                        data_ws.cell(row=row, column=7, value=hours).border = border
                        data_ws.cell(row=row, column=8, value=cost).border = border
                        data_ws.cell(row=row, column=9, value=notes).border = border
                        data_ws.cell(row=row, column=10, value=status).border = border

                        project_hours += hours if not log.is_touch else 0.5
                        project_cost += cost
                        client_total_hours += hours if not log.is_touch else 0.5
                        client_total_cost += cost
                        membership_total_hours += hours if not log.is_touch else 0.5
                        membership_total_cost += cost
                        row += 1

                    # Project summary row
                    if logs:
                        data_ws.cell(row=row, column=3, value=f"{project.name} - TOTAL")
                        data_ws.cell(row=row, column=7, value=round(project_hours, 2))
                        data_ws.cell(row=row, column=8, value=round(project_cost, 2))
                        data_ws.cell(row=row, column=10, value="PROJECT TOTAL")
                        for col in range(1, 11):
                            cell = data_ws.cell(row=row, column=col)
                            cell.font = Font(bold=True)
                            cell.fill = PatternFill(start_color="F2F2F2", end_color="F2F2F2", fill_type="solid")
                            cell.border = border
                        row += 1

                # Client summary row
                if projects:
                    data_ws.cell(row=row, column=2, value=f"{client.name} - TOTAL")
                    data_ws.cell(row=row, column=7, value=round(client_total_hours, 2))
                    data_ws.cell(row=row, column=8, value=round(client_total_cost, 2))
                    data_ws.cell(row=row, column=10, value="CLIENT TOTAL")
                    for col in range(1, 11):
                        cell = data_ws.cell(row=row, column=col)
                        cell.font = Font(bold=True)
                        cell.fill = PatternFill(start_color="F2F2F2", end_color="F2F2F2", fill_type="solid")
                        cell.border = border
                    row += 1

            # Membership summary row
            if clients:
                data_ws.cell(row=row, column=1, value=f"{membership.title} - TOTAL")
                data_ws.cell(row=row, column=7, value=round(membership_total_hours, 2))
                data_ws.cell(row=row, column=8, value=round(membership_total_cost, 2))
                data_ws.cell(row=row, column=10, value="MEMBERSHIP TOTAL")
                for col in range(1, 11):
                    cell = data_ws.cell(row=row, column=col)
                    cell.font = Font(bold=True, size=12)
                    cell.fill = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
                    cell.border = border
                row += 1
                
                # Calculate and store membership remaining
                remaining_budget, remaining_time = calculate_membership_remaining(membership.id)
                membership_summaries.append({
                    'name': membership.title,
                    'total_hours': membership_total_hours,
                    'total_cost': membership_total_cost,
                    'remaining_budget': remaining_budget,
                    'remaining_time': remaining_time
                })
        
        # Unassociated Projects Section - only include when not filtering by specific membership or client
        if filter_type == 'all':
            unassoc_clients = Client.query.filter(Client.membership_id.is_(None)).all()
            if unassoc_clients:
                # Section header
                data_ws.cell(row=row, column=1, value="Unassociated Projects").font = Font(bold=True, size=12)
                data_ws.cell(row=row, column=1).fill = PatternFill(start_color="FCE4D6", end_color="FCE4D6", fill_type="solid")
                row += 1
            
            for client in unassoc_clients:
                projects = Project.query.filter_by(client_id=client.id).all()
                
                # Check if this client has any projects with activity in the date range
                client_has_activity = False
                for project in projects:
                    logs = Log.query.filter(
                        Log.project_id == project.id,
                        Log.created_at >= start_date,
                        Log.created_at < end_date + timedelta(days=1)
                    ).first()
                    if logs:
                        client_has_activity = True
                        break
                
                # Skip clients with no activity in the date range
                if not client_has_activity:
                    continue
                
                # Client header
                client_cell = data_ws.cell(row=row, column=2, value=client.name)
                client_cell.font = client_font
                client_cell.fill = client_fill
                client_cell.border = border
                row += 1
                
                client_total_hours = 0
                client_total_cost = 0
                
                for project in projects:
                    # Fetch all logs for this project in the date range first
                    logs = Log.query.filter(
                        Log.project_id == project.id,
                        Log.created_at >= start_date,
                        Log.created_at < end_date + timedelta(days=1)
                    ).order_by(Log.created_at).all()
                    
                    # Skip projects with no activity in the date range
                    if not logs:
                        continue
                    
                    # Project header
                    project_cell = data_ws.cell(row=row, column=3, value=project.name)
                    project_cell.font = Font(italic=True)
                    project_cell.border = border
                    row += 1
                    
                    project_hours = 0
                    project_cost = 0
                    
                    for log in logs:
                        log_type = "Project Touched" if log.is_touch else "Time/Cost Log"
                        user_name = log.user.full_name if log.user else "Unknown"
                        dt_str = log.created_at.strftime('%Y-%m-%d %I:%M %p') if log.created_at else ""
                        hours = float(log.hours or 0)
                        cost = float(log.fixed_cost or 0)
                        notes = log.notes or ""
                        status = project.status
                        
                        # Write log row
                        data_ws.cell(row=row, column=1, value="Unassociated").border = border
                        data_ws.cell(row=row, column=2, value=client.name).border = border
                        data_ws.cell(row=row, column=3, value=project.name).border = border
                        data_ws.cell(row=row, column=4, value=log_type).border = border
                        data_ws.cell(row=row, column=5, value=user_name).border = border
                        data_ws.cell(row=row, column=6, value=dt_str).border = border
                        data_ws.cell(row=row, column=7, value=hours).border = border
                        data_ws.cell(row=row, column=8, value=cost).border = border
                        data_ws.cell(row=row, column=9, value=notes).border = border
                        data_ws.cell(row=row, column=10, value=status).border = border
                        
                        project_hours += hours if not log.is_touch else 0.5
                        project_cost += cost
                        client_total_hours += hours if not log.is_touch else 0.5
                        client_total_cost += cost
                        row += 1
                    
                    # Project summary row
                    if logs:
                        data_ws.cell(row=row, column=3, value=f"{project.name} - TOTAL")
                        data_ws.cell(row=row, column=7, value=round(project_hours, 2))
                        data_ws.cell(row=row, column=8, value=round(project_cost, 2))
                        data_ws.cell(row=row, column=10, value="PROJECT TOTAL")
                        for col in range(1, 11):
                            cell = data_ws.cell(row=row, column=col)
                            cell.font = Font(bold=True)
                            cell.fill = PatternFill(start_color="F2F2F2", end_color="F2F2F2", fill_type="solid")
                            cell.border = border
                        row += 1
                
                # Client summary row
                if projects:
                    data_ws.cell(row=row, column=2, value=f"{client.name} - TOTAL")
                    data_ws.cell(row=row, column=7, value=round(client_total_hours, 2))
                    data_ws.cell(row=row, column=8, value=round(client_total_cost, 2))
                    data_ws.cell(row=row, column=10, value="CLIENT TOTAL")
                    for col in range(1, 11):
                        cell = data_ws.cell(row=row, column=col)
                        cell.font = Font(bold=True)
                        cell.fill = PatternFill(start_color="F2F2F2", end_color="F2F2F2", fill_type="solid")
                        cell.border = border
                    row += 1
        
        # Create summary sheet
        summary_ws = wb.create_sheet("Membership Summary")
        
        # Add summary headers
        summary_headers = ["Membership", "Total Hours (Period)", "Total Cost (Period)", "Remaining Budget", "Remaining Time"]
        for col, header in enumerate(summary_headers, 1):
            cell = summary_ws.cell(row=1, column=col, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.border = border
            cell.alignment = Alignment(horizontal="center")
        
        # Add summary data
        for i, summary in enumerate(membership_summaries, 2):
            summary_ws.cell(row=i, column=1, value=summary['name']).border = border
            summary_ws.cell(row=i, column=2, value=round(summary['total_hours'], 2)).border = border
            summary_ws.cell(row=i, column=3, value=round(summary['total_cost'], 2)).border = border
            summary_ws.cell(row=i, column=4, value=round(summary['remaining_budget'], 2)).border = border
            summary_ws.cell(row=i, column=5, value=round(summary['remaining_time'], 2)).border = border
        
        # Auto-adjust column widths for data sheet
        for column in data_ws.columns:
            max_length = 0
            column_letter = get_column_letter(column[0].column)
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            data_ws.column_dimensions[column_letter].width = adjusted_width
        
        # Auto-adjust column widths for summary sheet
        for column in summary_ws.columns:
            max_length = 0
            column_letter = get_column_letter(column[0].column)
            for cell in column:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = min(max_length + 2, 50)
            summary_ws.column_dimensions[column_letter].width = adjusted_width
        
        # Save to bytes
        output = io.BytesIO()
        wb.save(output)
        output.seek(0)
        
        # Generate filename
        filename = f"hub_tracker_report_{start_date.strftime('%Y%m%d')}_{end_date.strftime('%Y%m%d')}.xlsx"
        
        return send_file(
            output,
            as_attachment=True,
            download_name=filename,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        
    except Exception as e:
        print(f"Export error: {str(e)}")
        return {'error': f'Export failed: {str(e)}'}, 500

@app.route('/api/tasks')
def get_tasks():
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401
    
    # Get all tasks with their related data
    tasks = Task.query.filter(
        Task.is_complete == False  # Only get incomplete tasks for main list
    ).join(
        User, User.id == Task.created_by, aliased=True
    ).outerjoin(
        Project, Project.id == Task.project_id
    ).outerjoin(
        Client, Client.id == Project.client_id
    ).outerjoin(
        User, User.id == Task.assigned_to, aliased=True
    ).outerjoin(
        User, User.id == Task.completed_by_user_id, aliased=True
    ).all()
    
    # Convert tasks to dictionary
    tasks_data = []
    for task in tasks:
        task_dict = {
            'id': task.id,
            'description': task.description,
            'is_complete': task.is_complete,
            'completed_on': task.completed_on.isoformat() if task.completed_on else None,
            'created_at': task.created_at.isoformat(),
            'project_id': task.project_id,
            'project_name': task.project.name if task.project else None,
            'client_name': task.project.client.name if task.project and task.project.client else None,
            'assigned_to_id': task.assigned_to,
            'assigned_to_name': task.assignee.full_name if task.assignee else None,
            'created_by_id': task.created_by,
            'created_by_name': task.creator.full_name if task.creator else None,
            'completed_by_id': task.completed_by_user_id,
            'completed_by_name': task.completer.full_name if task.completer else None,
            'is_flagged': bool(task.flags.filter_by(user_id=session['user_id']).first())
        }
        tasks_data.append(task_dict)
    
    return jsonify({'tasks': tasks_data})

@app.route('/api/completed-tasks')
def get_completed_tasks():
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401
    
    # Get the 10 most recently completed tasks
    tasks = Task.query.filter(
        Task.is_complete == True
    ).outerjoin(
        Project, Project.id == Task.project_id
    ).outerjoin(
        Client, Client.id == Project.client_id
    ).order_by(Task.completed_on.desc()).limit(10).all()
    
    # Convert tasks to dictionary
    tasks_data = []
    for task in tasks:
        task_dict = {
            'id': task.id,
            'description': task.description,
            'is_complete': task.is_complete,
            'completed_on': task.completed_on.isoformat() if task.completed_on else None,
            'created_at': task.created_at.isoformat(),
            'project_id': task.project_id,
            'project_name': task.project.name if task.project else None,
            'client_name': task.project.client.name if task.project and task.project.client else None,
            'assigned_to_id': task.assigned_to,
            'assigned_to_name': task.assignee.full_name if task.assignee else None,
            'created_by_id': task.created_by,
            'created_by_name': task.creator.full_name if task.creator else None,
            'completed_by_id': task.completed_by_user_id,
            'completed_by_name': task.completer.full_name if task.completer else None,
            'is_flagged': bool(task.flags.filter_by(user_id=session['user_id']).first())
        }
        tasks_data.append(task_dict)
    
    return jsonify({'tasks': tasks_data})

@app.route('/add_task', methods=['POST'])
def add_task():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    description = request.form.get('description', '').strip()  # This contains the full text with tags
    project_id = request.form.get('project_id')
    assigned_to = request.form.get('assigned_to')
    
    # Debug: Print form data
    print(f"DEBUG add_task: description='{description}', project_id='{project_id}', assigned_to='{assigned_to}'")
    print(f"DEBUG add_task: All form data: {dict(request.form)}")
    
    if description:
        # If no project specified, use the most recently updated project
        if not project_id:
            default_project = Project.query.filter(
                Project.status != 'Archived'
            ).order_by(Project.updated_at.desc()).first()
            project_id = default_project.id if default_project else None
        
        task = Task(
            description=description,  # Store the full text with tags
            created_by=session['user_id'],
            project_id=int(project_id) if project_id else None,
            assigned_to=int(assigned_to) if assigned_to else None
        )
        db.session.add(task)
        db.session.commit()
        
        # Log task creation activity
        ActivityLog.log_activity(
            user_id=session['user_id'],
            activity_type='task_created',
            entity_type='task',
            entity_id=task.id,
            new_value={
                'description': task.description,
                'project_id': task.project_id,
                'assigned_to': task.assigned_to
            }
        )
    
    # Redirect back to the referring page or dashboard
    return redirect(request.referrer or url_for('dashboard'))

@app.route('/task/<int:task_id>/complete', methods=['POST'])
def complete_task(task_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    task = Task.query.get_or_404(task_id)
    was_complete = task.is_complete
    task.toggle_complete(session['user_id'])
    db.session.commit()
    
    # Log task completion activity (only if it was completed, not uncompleted)
    if not was_complete and task.is_complete:
        ActivityLog.log_activity(
            user_id=session['user_id'],
            activity_type='task_completed',
            entity_type='task',
            entity_id=task.id,
            new_value={
                'description': task.description,
                'project_id': task.project_id,
                'assigned_to': task.assigned_to
            }
        )
    
    return redirect(request.referrer or url_for('tasks'))

@app.route('/task/<int:task_id>/delete', methods=['POST'])
def delete_task(task_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    task = Task.query.get_or_404(task_id)
    db.session.delete(task)
    db.session.commit()
    
    return redirect(request.referrer or url_for('tasks'))

@app.route('/task/<int:task_id>/edit', methods=['POST'])
def edit_task(task_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    task = Task.query.get_or_404(task_id)
    description = request.form.get('description', '').strip()
    project_id = request.form.get('project_id')
    assigned_to = request.form.get('assigned_to')
    
    if description:
        task.description = description  # Store the full text with tags
        task.project_id = int(project_id) if project_id else None
        task.assigned_to = int(assigned_to) if assigned_to else None
        db.session.commit()
    
    return redirect(request.referrer or url_for('tasks'))

@app.route('/task/<int:task_id>')
def task_detail(task_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    task = Task.query.get_or_404(task_id)
    
    # Get logs for this task's project
    project_logs = []
    if task.project:
        project_logs = task.project.logs.order_by(Log.created_at.desc()).limit(5).all()
    
    # Check if current user has flagged this task
    is_flagged = UserTaskFlag.query.filter_by(
        user_id=session['user_id'], 
        task_id=task_id
    ).first() is not None
    
    # Get projects and users for edit form
    projects = Project.query.join(Client).order_by(Project.name.asc()).all()
    users = User.query.order_by(User.first_name.asc()).all()
    
    return render_template('task_detail.html', 
                         task=task,
                         project_logs=project_logs,
                         is_flagged=is_flagged,
                         projects=projects,
                         users=users)

@app.route('/debug/tasks')
def debug_tasks():
    """Debug route to check all tasks in database"""
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    tasks = Task.query.all()
    result = f"<h2>Debug: All Tasks in Database</h2>"
    result += f"<p>Total tasks: {len(tasks)}</p>"
    result += f"<p>Current user_id: {session['user_id']}</p>"
    
    for task in tasks:
        result += f"<div style='border: 1px solid #ccc; margin: 10px; padding: 10px;'>"
        result += f"<strong>Task {task.id}:</strong> {task.description}<br>"
        result += f"Created by: {task.created_by}<br>"
        result += f"Assigned to: {task.assigned_to}<br>"
        result += f"Project ID: {task.project_id}<br>"
        result += f"Complete: {task.is_complete}<br>"
        result += f"Created: {task.created_at}<br>"
        if task.creator:
            result += f"Creator name: {task.creator.full_name}<br>"
        if task.assignee:
            result += f"Assignee name: {task.assignee.full_name}<br>"
        result += f"</div>"
    
    return result

# Placeholder routes for navigation
def serialize_task(task):
    """Convert task object to dictionary with related data"""
    try:
        # Safely access project and client info
        project_name = None
        client_name = None
        if task.project:
            project_name = task.project.name
            if task.project.client:
                client_name = task.project.client.name
        
        # Safely access user relationships
        assigned_to_name = None
        if task.assignee:
            assigned_to_name = task.assignee.full_name
            
        creator_name = None
        if task.creator:
            creator_name = task.creator.full_name
            
        completed_by_name = None
        if task.completer:
            completed_by_name = task.completer.full_name
        
        # Check if task is flagged by current user
        is_flagged = False
        if 'user_id' in session:
            is_flagged = UserTaskFlag.query.filter_by(
                user_id=session['user_id'], 
                task_id=task.id
            ).first() is not None
        
        # Apply tag formatting to description for frontend display
        formatted_description = render_tags(task.description)
        
        return {
            'id': task.id,
            'description': task.description,
            'formatted_description': formatted_description,
            'original_input': task.description,  # Use description as original_input since it contains the full tagged text
            'is_complete': task.is_complete,
            'completed_on': task.completed_on.isoformat() if task.completed_on else None,
            'created_at': task.created_at.isoformat(),
            'project_id': task.project_id,
            'project_name': project_name,
            'client_name': client_name,
            'assigned_to_name': assigned_to_name,
            'assigned_to_id': task.assigned_to,
            'creator_name': creator_name,
            'completed_by_name': completed_by_name,
            'is_flagged': is_flagged,
        }
    except Exception as e:
        print(f"Error serializing task {task.id}: {e}")
        return {
            'id': task.id,
            'description': task.description,
            'formatted_description': task.description,
            'original_input': task.description,
            'is_complete': task.is_complete,
            'completed_on': None,
            'created_at': task.created_at.isoformat() if task.created_at else '',
            'project_id': task.project_id,
            'project_name': None,
            'client_name': None,
            'assigned_to_name': None,
            'assigned_to_id': None,
            'creator_name': None,
            'completed_by_name': None,
            'is_flagged': False,
        }

@app.route('/tasks')
def tasks():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    print(f"DEBUG: Current user_id: {session['user_id']}")
    
    # Get tasks assigned to current user - filter out completed
    tasks_for_me_query = Task.query.filter(
        (Task.assigned_to == session['user_id']) &
        (Task.is_complete == False)
    ).order_by(Task.created_at.desc()).all()
    
    # Get tasks created by current user - filter out completed
    tasks_i_created_query = Task.query.filter(
        (Task.created_by == session['user_id']) &
        (Task.is_complete == False)
    ).order_by(Task.created_at.desc()).all()
    
    print(f"DEBUG: Found {len(tasks_for_me_query)} tasks for me, {len(tasks_i_created_query)} tasks I created")
    
    # Get all active tasks ordered by project name
    all_tasks_query = Task.query.join(Project, Task.project_id == Project.id, isouter=True).filter(
        Task.is_complete == False
    ).order_by(Project.name.asc(), Task.created_at.desc()).all()
    print(f"DEBUG: Found {len(all_tasks_query)} total active tasks")
    
    # Get all completed tasks
    completed_tasks_query = Task.query.filter(
        Task.is_complete == True
    ).order_by(Task.completed_on.desc()).all()
    print(f"DEBUG: Found {len(completed_tasks_query)} completed tasks")
    
    # Serialize tasks with related data
    tasks_for_me = [serialize_task(task) for task in tasks_for_me_query]
    tasks_i_created = [serialize_task(task) for task in tasks_i_created_query]
    all_tasks = [serialize_task(task) for task in all_tasks_query]
    completed_tasks = [serialize_task(task) for task in completed_tasks_query]
    
    print(f"DEBUG: Serialized {len(tasks_for_me)} tasks for me, {len(tasks_i_created)} tasks I created, {len(all_tasks)} all_tasks, {len(completed_tasks)} completed_tasks")
    
    return render_template('tasks.html', 
                         tasks_for_me=tasks_for_me, 
                         tasks_i_created=tasks_i_created, 
                         all_tasks=all_tasks, 
                         completed_tasks=completed_tasks)

# CHECKLISTS ROUTES

def reset_due_checklist_items(items):
    """Lazily reset weekly/monthly items, and delete completed one-time items
    once the weekly period has rolled over (Monday morning).

    Runs wherever checklist items are loaded, since there is no cron job.
    Commits only if something changed.
    """
    now = get_current_time()
    changed = False
    for item in list(items):
        if item.should_expire(now):
            parent = item.checklist
            db.session.delete(item)
            if parent is not None:
                try:
                    parent.items.remove(item)
                except ValueError:
                    pass
            changed = True
        elif item.reset_if_due(now):
            changed = True
    if changed:
        db.session.commit()

def get_checklist_form_data():
    """Admin users and clients for checklist item forms."""
    admin_users = User.query.filter_by(role='admin').order_by(User.first_name.asc()).all()
    clients = Client.query.order_by(Client.name.asc()).all()
    return admin_users, clients

@app.route('/checklists')
def checklists():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    all_checklists = Checklist.query.order_by(Checklist.name.asc()).all()
    all_items = [item for checklist in all_checklists for item in checklist.items]
    reset_due_checklist_items(all_items)

    return render_template('checklists.html', checklists=all_checklists)

@app.route('/checklists/add', methods=['POST'])
def add_checklist():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    name = request.form.get('name', '').strip()
    if not name:
        flash('Checklist name is required', 'error')
        return redirect(url_for('checklists'))

    checklist = Checklist(name=name)
    db.session.add(checklist)
    db.session.commit()

    return redirect(url_for('edit_checklist', checklist_id=checklist.id))

@app.route('/checklists/<int:checklist_id>/edit')
def edit_checklist(checklist_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    checklist = Checklist.query.get_or_404(checklist_id)
    reset_due_checklist_items(checklist.items)
    admin_users, clients = get_checklist_form_data()

    return render_template('checklist_edit.html',
                         checklist=checklist,
                         admin_users=admin_users,
                         clients=clients)

@app.route('/checklists/<int:checklist_id>/update', methods=['POST'])
def update_checklist(checklist_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    checklist = Checklist.query.get_or_404(checklist_id)
    name = request.form.get('name', '').strip()
    if not name:
        flash('Checklist name is required', 'error')
    else:
        checklist.name = name
        db.session.commit()
        flash('Checklist renamed', 'success')

    return redirect(url_for('edit_checklist', checklist_id=checklist.id))

@app.route('/checklists/<int:checklist_id>/delete', methods=['POST'])
def delete_checklist(checklist_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    checklist = Checklist.query.get_or_404(checklist_id)
    db.session.delete(checklist)
    db.session.commit()
    flash('Checklist deleted', 'success')

    return redirect(url_for('checklists'))

@app.route('/checklists/<int:checklist_id>/items/add', methods=['POST'])
def add_checklist_item(checklist_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    checklist = Checklist.query.get_or_404(checklist_id)
    name = request.form.get('name', '').strip()
    if not name:
        flash('Item name is required', 'error')
        return redirect(url_for('edit_checklist', checklist_id=checklist.id))

    repeats = request.form.get('repeats', 'weekly')
    if repeats not in ('weekly', 'monthly', 'never'):
        repeats = 'weekly'
    assigned_to = request.form.get('assigned_to') or None
    assigned_client_id = request.form.get('assigned_client_id') or None

    max_sort = db.session.query(func.max(ChecklistItem.sort_order)).filter_by(checklist_id=checklist.id).scalar()
    item = ChecklistItem(
        checklist_id=checklist.id,
        name=name,
        repeats=repeats,
        assigned_to=int(assigned_to) if assigned_to else None,
        assigned_client_id=int(assigned_client_id) if assigned_client_id else None,
        sort_order=(max_sort + 1) if max_sort is not None else 0,
        reset_at=ChecklistItem.period_start(repeats)
    )
    db.session.add(item)
    db.session.commit()

    return redirect(url_for('edit_checklist', checklist_id=checklist.id))

@app.route('/checklist-item/<int:item_id>/edit', methods=['POST'])
def edit_checklist_item(item_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    item = ChecklistItem.query.get_or_404(item_id)
    name = request.form.get('name', '').strip()
    if not name:
        flash('Item name is required', 'error')
        return redirect(url_for('edit_checklist', checklist_id=item.checklist_id))

    repeats = request.form.get('repeats', item.repeats)
    if repeats not in ('weekly', 'monthly', 'never'):
        repeats = item.repeats
    assigned_to = request.form.get('assigned_to') or None
    assigned_client_id = request.form.get('assigned_client_id') or None

    checklist_id = item.checklist_id

    item.name = name
    if repeats != item.repeats:
        # Re-anchor the reset cycle to the new interval's current period
        item.repeats = repeats
        item.reset_at = ChecklistItem.period_start(repeats)
    item.assigned_to = int(assigned_to) if assigned_to else None
    item.assigned_client_id = int(assigned_client_id) if assigned_client_id else None
    db.session.commit()

    return redirect(url_for('edit_checklist', checklist_id=checklist_id))

@app.route('/checklist-item/<int:item_id>/delete', methods=['POST'])
def delete_checklist_item(item_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    item = ChecklistItem.query.get_or_404(item_id)
    checklist_id = item.checklist_id
    db.session.delete(item)
    db.session.commit()

    return redirect(url_for('edit_checklist', checklist_id=checklist_id))

@app.route('/checklist-item/<int:item_id>/toggle', methods=['POST'])
def toggle_checklist_item(item_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    item = ChecklistItem.query.get_or_404(item_id)
    # Apply any pending period reset / one-time expiry before toggling so a
    # stale page can't uncomplete an item that already rolled over
    reset_due_checklist_items([item])
    item = db.session.get(ChecklistItem, item_id)
    if item is None:
        return redirect(request.referrer or url_for('checklists'))

    if item.completed:
        item.completed = False
        item.completed_user_id = None
        item.completed_at = None
    else:
        item.completed = True
        item.completed_user_id = session['user_id']
        item.completed_at = get_current_time()
    db.session.commit()

    return redirect(request.referrer or url_for('checklists'))

@app.route('/api/checklist/<int:checklist_id>/reorder', methods=['POST'])
def reorder_checklist_items(checklist_id):
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'}), 401

    checklist = Checklist.query.get_or_404(checklist_id)
    data = request.get_json() or {}
    item_ids = data.get('item_ids')
    if not isinstance(item_ids, list):
        return jsonify({'success': False, 'error': 'item_ids list required'}), 400

    items_by_id = {item.id: item for item in checklist.items}
    for position, item_id in enumerate(item_ids):
        item = items_by_id.get(int(item_id))
        if item:
            item.sort_order = position
    db.session.commit()

    return jsonify({'success': True})

# PROJECTS ROUTES
@app.route('/projects')
def projects():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    from sqlalchemy import func
    
    # Get all projects and separate by status
    all_projects = Project.query.join(Client).order_by(Project.name.asc()).all()
    
    # Separate active/prospective from archived projects
    active_projects = []
    archived_projects = []
    
    for project in all_projects:
        # Add open tasks count and pinned status to each project
        project.open_tasks_count = project.tasks.filter_by(is_complete=False).count()
        project.is_pinned = UserProjectPin.query.filter_by(
            user_id=session['user_id'], 
            project_id=project.id
        ).first() is not None
        
        # Calculate used hours and budget from logs
        logs_summary = db.session.query(
            func.sum(Log.hours).label('total_hours'),
            func.sum(Log.fixed_cost).label('total_cost')
        ).filter_by(project_id=project.id).first()
        
        project.used_hours = float(logs_summary.total_hours) if logs_summary.total_hours else 0
        project.used_budget = float(logs_summary.total_cost) if logs_summary.total_cost else 0
        
        # Get membership budget info through client
        project.membership_time = None
        project.membership_budget = None
        project.hours_remaining = None
        project.budget_remaining = None
        
        if project.client and project.client.membership:
            membership = project.client.membership
            if membership.total_time:
                project.membership_time = membership.total_time
                project.hours_remaining = max(0, membership.total_time - project.used_hours)
            if membership.total_budget:
                project.membership_budget = membership.total_budget
                project.budget_remaining = max(0, membership.total_budget - project.used_budget)
        
        if project.status == 'Archived':
            archived_projects.append(project)
        else:
            active_projects.append(project)
    
    clients = Client.query.order_by(Client.name.asc()).all()
    users = User.query.filter_by(role='admin').order_by(User.first_name.asc()).all()
    
    return render_template('projects.html', 
                         active_projects=active_projects,
                         archived_projects=archived_projects,
                         clients=clients, 
                         users=users)

@app.route('/project/<int:project_id>')
def project_detail(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    from sqlalchemy import func
    
    project = Project.query.get_or_404(project_id)
    
    # Calculate used hours and budget from logs
    logs_summary = db.session.query(
        func.sum(Log.hours).label('total_hours'),
        func.sum(Log.fixed_cost).label('total_cost')
    ).filter_by(project_id=project.id).first()
    
    project.used_hours = float(logs_summary.total_hours) if logs_summary.total_hours else 0
    project.used_budget = float(logs_summary.total_cost) if logs_summary.total_cost else 0
    
    # Get membership budget info through client
    project.membership_time = None
    project.membership_budget = None
    project.hours_remaining = None
    project.budget_remaining = None
    
    if project.client and project.client.membership:
        membership = project.client.membership
        if membership.total_time:
            project.membership_time = membership.total_time
            project.hours_remaining = max(0, membership.total_time - project.used_hours)
        if membership.total_budget:
            project.membership_budget = membership.total_budget
            project.budget_remaining = max(0, membership.total_budget - project.used_budget)
    
    # Get open tasks for this project
    open_tasks = project.tasks.filter_by(is_complete=False).order_by(Task.created_at.desc()).all()
    
    # Get completed tasks for this project
    completed_tasks = project.tasks.filter_by(is_complete=True).order_by(Task.completed_on.desc()).all()
    
    # Get all logs for this project
    logs = project.logs.order_by(Log.created_at.desc()).all()

    effort_rows = db.session.query(
        User.first_name,
        User.last_name,
        func.coalesce(func.sum(Log.hours), 0).label('hours'),
        func.count(Log.id).label('log_count'),
    ).join(Log, Log.user_id == User.id).filter(
        Log.project_id == project.id
    ).group_by(User.id, User.first_name, User.last_name).order_by(
        desc(func.coalesce(func.sum(Log.hours), 0)),
        User.first_name.asc(),
    ).all()

    effort_by_user = []
    for row in effort_rows:
        effort_by_user.append({
            'name': f"{row.first_name} {row.last_name or ''}".strip(),
            'hours': float(row.hours or 0),
            'log_count': row.log_count,
        })
    
    # Check if current user has pinned this project
    is_pinned = UserProjectPin.query.filter_by(
        user_id=session['user_id'], 
        project_id=project_id
    ).first() is not None
    
    # Serialize tasks
    serialized_open_tasks = [serialize_task(task) for task in open_tasks]
    serialized_completed_tasks = [serialize_task(task) for task in completed_tasks]
    
    # Get clients and users for dropdowns
    clients = Client.query.order_by(Client.name.asc()).all()
    users = User.query.filter_by(role='admin').order_by(User.first_name.asc()).all()
    
    return render_template('project_detail.html', 
                         project=project, 
                         tasks=serialized_open_tasks,
                         completed_tasks=serialized_completed_tasks,
                         logs=logs,
                         effort_by_user=effort_by_user,
                         is_pinned=is_pinned,
                         clients=clients,
                         users=users)

@app.route('/add_project', methods=['POST'])
def add_project():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    name = request.form.get('name', '').strip()
    client_id = request.form.get('client_id')
    project_lead_id = request.form.get('project_lead_id')
    notes = request.form.get('notes', '').strip()
    status = request.form.get('status', 'Active')
    is_default = request.form.get('is_default') == 'on'
    
    if not name:
        flash('Project name is required', 'error')
        return redirect(url_for('projects'))
    
    if not client_id:
        flash('Client is required', 'error')
        return redirect(url_for('projects'))
    
    # If setting as default, remove default from other projects
    if is_default:
        Project.query.filter_by(is_default=True).update({'is_default': False})
    
    project = Project(
        name=name,
        client_id=int(client_id),
        project_lead_id=int(project_lead_id) if project_lead_id else None,
        notes=notes,
        status=status,
        is_default=is_default
    )
    
    db.session.add(project)
    db.session.commit()
    
    # Log project creation activity
    ActivityLog.log_activity(
        user_id=session['user_id'],
        activity_type='project_created',
        entity_type='project',
        entity_id=project.id,
        new_value={
            'name': project.name,
            'client_id': project.client_id,
            'status': project.status,
            'project_lead_id': project.project_lead_id
        }
    )
    
    flash('Project created successfully', 'success')
    return redirect(url_for('projects'))

@app.route('/edit_project/<int:project_id>', methods=['POST'])
def edit_project(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    project = Project.query.get_or_404(project_id)
    
    name = request.form.get('name', '').strip()
    client_id = request.form.get('client_id')
    project_lead_id = request.form.get('project_lead_id')
    notes = request.form.get('notes', '').strip()
    status = request.form.get('status', 'Active')
    is_default = request.form.get('is_default') == 'on'
    
    if not name:
        flash('Project name is required', 'error')
        return redirect(url_for('projects'))
    
    if not client_id:
        flash('Client is required', 'error')
        return redirect(url_for('projects'))
    
    # If setting as default, remove default from other projects
    if is_default and not project.is_default:
        Project.query.filter_by(is_default=True).update({'is_default': False})
    
    project.name = name
    project.client_id = int(client_id)
    project.project_lead_id = int(project_lead_id) if project_lead_id else None
    project.notes = notes
    project.status = status
    project.is_default = is_default
    
    db.session.commit()
    flash('Project updated successfully', 'success')
    return redirect(url_for('projects'))

@app.route('/delete_project/<int:project_id>', methods=['POST'])
def delete_project(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Check if project exists
    project = db.session.get(Project, project_id)
    if not project:
        flash(f'Project with ID {project_id} not found', 'error')
        return redirect(url_for('projects'))
    
    # Check if project has tasks
    if project.tasks.count() > 0:
        flash('Cannot delete project with existing tasks', 'error')
        return redirect(url_for('projects'))
    
    db.session.delete(project)
    db.session.commit()
    flash('Project deleted successfully', 'success')
    return redirect(url_for('projects'))

# CLIENTS ROUTES
@app.route('/clients')
def clients():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    clients = Client.query.order_by(Client.name.asc()).all()
    memberships = Membership.query.order_by(Membership.title.asc()).all()
    affiliations = Affiliation.query.order_by(Affiliation.name.asc()).all()
    users = User.query.filter_by(role='admin').order_by(User.first_name.asc()).all()
    
    return render_template(
        'clients.html',
        clients=clients,
        memberships=memberships,
        affiliations=affiliations,
        users=users,
    )

@app.route('/client/<int:client_id>')
def client_detail(client_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    client = Client.query.get_or_404(client_id)
    
    # Get all projects for this client
    projects = client.projects.order_by(Project.name.asc()).all()
    
    # Get all tasks for this client's projects
    tasks = Task.query.join(Project).filter(
        Project.client_id == client_id
    ).order_by(Task.created_at.desc()).all()
    
    # Serialize tasks
    serialized_tasks = [serialize_task(task) for task in tasks]

    # Get all logs for this client across all projects
    logs = Log.query.join(
        Project, Project.id == Log.project_id
    ).filter(
        Project.client_id == client_id
    ).order_by(Log.created_at.desc()).all()
    
    # Get memberships/affiliations for dropdown
    memberships = Membership.query.order_by(Membership.title.asc()).all()
    affiliations = Affiliation.query.order_by(Affiliation.name.asc()).all()
    users = User.query.filter_by(role='admin').order_by(User.first_name.asc()).all()
    clients = Client.query.order_by(Client.name.asc()).all()
    
    return render_template('client_detail.html', 
                         client=client, 
                         projects=projects, 
                         tasks=serialized_tasks,
                         logs=logs,
                         memberships=memberships,
                         affiliations=affiliations,
                         users=users,
                         clients=clients)

@app.route('/add_client', methods=['POST'])
def add_client():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    name = request.form.get('name', '').strip()
    membership_id = request.form.get('membership_id')
    affiliation_id = request.form.get('affiliation_id')
    notes = request.form.get('notes', '').strip()
    contact_name = request.form.get('contact_name', '').strip() or None
    contact_email = request.form.get('contact_email', '').strip() or None
    contact_phone = request.form.get('contact_phone', '').strip() or None
    bill_to_org = request.form.get('bill_to_org', '').strip() or None
    bill_to_address1 = request.form.get('bill_to_address1', '').strip() or None
    bill_to_address2 = request.form.get('bill_to_address2', '').strip() or None
    bill_to_city = request.form.get('bill_to_city', '').strip() or None
    bill_to_state = request.form.get('bill_to_state', '').strip() or None
    bill_to_postal_code = request.form.get('bill_to_postal_code', '').strip() or None
    bill_to_country = request.form.get('bill_to_country', '').strip() or None
    
    if not name:
        flash('Client name is required', 'error')
        return redirect(url_for('clients'))
    
    client = Client(
        name=name,
        membership_id=int(membership_id) if membership_id else None,
        affiliation_id=int(affiliation_id) if affiliation_id else None,
        notes=notes,
        contact_name=contact_name,
        contact_email=contact_email,
        contact_phone=contact_phone,
        bill_to_org=bill_to_org,
        bill_to_address1=bill_to_address1,
        bill_to_address2=bill_to_address2,
        bill_to_city=bill_to_city,
        bill_to_state=bill_to_state,
        bill_to_postal_code=bill_to_postal_code,
        bill_to_country=bill_to_country,
    )
    
    db.session.add(client)
    db.session.flush()
    general = Project(
        name=GENERAL_PROJECT_NAME,
        client_id=client.id,
        project_lead_id=None,
        status='Archived',
        is_default=False,
    )
    db.session.add(general)
    ActivityLog.log_activity(
        user_id=session['user_id'],
        activity_type='client_created',
        entity_type='client',
        entity_id=client.id,
        new_value={
            'name': client.name,
            'membership_id': client.membership_id,
            'affiliation_id': client.affiliation_id,
        }
    )
    db.session.commit()
    
    flash('Client created successfully', 'success')
    return redirect(url_for('clients'))

@app.route('/edit_client/<int:client_id>', methods=['POST'])
def edit_client(client_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    client = Client.query.get_or_404(client_id)
    
    name = request.form.get('name', '').strip()
    membership_id = request.form.get('membership_id')
    affiliation_id = request.form.get('affiliation_id')
    notes = request.form.get('notes', '').strip()
    contact_name = request.form.get('contact_name', '').strip() or None
    contact_email = request.form.get('contact_email', '').strip() or None
    contact_phone = request.form.get('contact_phone', '').strip() or None
    bill_to_org = request.form.get('bill_to_org', '').strip() or None
    bill_to_address1 = request.form.get('bill_to_address1', '').strip() or None
    bill_to_address2 = request.form.get('bill_to_address2', '').strip() or None
    bill_to_city = request.form.get('bill_to_city', '').strip() or None
    bill_to_state = request.form.get('bill_to_state', '').strip() or None
    bill_to_postal_code = request.form.get('bill_to_postal_code', '').strip() or None
    bill_to_country = request.form.get('bill_to_country', '').strip() or None
    
    if not name:
        flash('Client name is required', 'error')
        return redirect(url_for('clients'))
    
    client.name = name
    client.membership_id = int(membership_id) if membership_id else None
    client.affiliation_id = int(affiliation_id) if affiliation_id else None
    client.notes = notes
    client.contact_name = contact_name
    client.contact_email = contact_email
    client.contact_phone = contact_phone
    client.bill_to_org = bill_to_org
    client.bill_to_address1 = bill_to_address1
    client.bill_to_address2 = bill_to_address2
    client.bill_to_city = bill_to_city
    client.bill_to_state = bill_to_state
    client.bill_to_postal_code = bill_to_postal_code
    client.bill_to_country = bill_to_country
    
    db.session.commit()
    flash('Client updated successfully', 'success')
    return redirect(url_for('clients'))

@app.route('/delete_client/<int:client_id>', methods=['POST'])
def delete_client(client_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    client = Client.query.get_or_404(client_id)

    if client.projects.filter(Project.status == 'Active').count() > 0:
        flash(
            'Cannot delete a client that still has active projects. Archive or change their status first.',
            'error',
        )
        return redirect(url_for('clients'))

    project_ids = [
        r[0]
        for r in db.session.query(Project.id).filter(Project.client_id == client.id).all()
    ]
    task_ids = (
        [r[0] for r in db.session.query(Task.id).filter(Task.project_id.in_(project_ids)).all()]
        if project_ids
        else []
    )
    log_ids = (
        [r[0] for r in db.session.query(Log.id).filter(Log.project_id.in_(project_ids)).all()]
        if project_ids
        else []
    )

    activity_conds = [and_(ActivityLog.entity_type == 'client', ActivityLog.entity_id == client_id)]
    if project_ids:
        activity_conds.append(
            and_(ActivityLog.entity_type == 'project', ActivityLog.entity_id.in_(project_ids))
        )
    if task_ids:
        activity_conds.append(
            and_(ActivityLog.entity_type == 'task', ActivityLog.entity_id.in_(task_ids))
        )
    if log_ids:
        activity_conds.append(
            and_(ActivityLog.entity_type == 'log', ActivityLog.entity_id.in_(log_ids))
        )
    if activity_conds:
        ActivityLog.query.filter(or_(*activity_conds)).delete(synchronize_session=False)

    db.session.delete(client)
    db.session.commit()
    flash('Client deleted successfully', 'success')
    return redirect(url_for('clients'))

# BILLING ROUTES
@app.route('/billing')
def billing():
    auth_error = require_admin()
    if auth_error:
        return auth_error

    bills = Quote.query.order_by(Quote.created_at.desc()).all()
    quotes_active = [b for b in bills if b.status not in ('archived', 'paid')]
    quotes_active.sort(key=lambda b: (
        BILL_TYPE_LIST_ORDER.get((b.bill_type or 'quote').lower(), 9),
        -(b.issue_date.toordinal() if b.issue_date else 0),
    ))
    quotes_paid = [b for b in bills if b.status == 'paid']
    quotes_archived = [b for b in bills if b.status == 'archived']
    active_total = sum((Decimal(b.total_amount or 0) for b in quotes_active), Decimal('0'))
    paid_total = sum((Decimal(b.total_amount or 0) for b in quotes_paid), Decimal('0'))
    archived_total = sum((Decimal(b.total_amount or 0) for b in quotes_archived), Decimal('0'))
    return render_template(
        'quotes.html',
        quotes=quotes_active,
        paid_quotes=quotes_paid,
        archived_quotes=quotes_archived,
        active_total=active_total,
        paid_total=paid_total,
        archived_total=archived_total,
    )


@app.route('/billing/new', methods=['GET', 'POST'])
def billing_new():
    auth_error = require_admin()
    if auth_error:
        return auth_error

    clients = Client.query.order_by(Client.name.asc()).all()
    projects = Project.query.order_by(Project.name.asc()).all()

    if request.method == 'GET':
        selected_client_id = request.args.get('client_id', type=int)
        selected_project_id = request.args.get('project_id', type=int)
        today = get_current_time().date()
        valid_until_default = today + timedelta(days=90)
        return render_template(
            'quote_form.html',
            quote=None,
            clients=clients,
            projects=projects,
            selected_client_id=selected_client_id,
            selected_project_id=selected_project_id,
            line_items=[],
            issue_date_default=today.strftime('%Y-%m-%d'),
            valid_until_default=valid_until_default.strftime('%Y-%m-%d'),
        )

    client_id = request.form.get('client_id', type=int)
    project_id = request.form.get('project_id', type=int)
    title = request.form.get('title', '').strip()
    issue_date_str = request.form.get('issue_date', '').strip()
    valid_until_str = request.form.get('valid_until', '').strip()

    if not client_id:
        flash('Client is required.', 'error')
        return render_template('quote_form.html', quote=None, clients=clients, projects=projects, line_items=[])
    if not title:
        flash('Title is required.', 'error')
        return render_template('quote_form.html', quote=None, clients=clients, projects=projects, line_items=[])

    client = db.session.get(Client, client_id)
    if not client:
        flash('Selected client was not found.', 'error')
        return render_template('quote_form.html', quote=None, clients=clients, projects=projects, line_items=[])

    try:
        issue_date = datetime.strptime(issue_date_str, '%Y-%m-%d').date() if issue_date_str else get_current_time().date()
    except ValueError:
        flash('Issue date must be valid.', 'error')
        return render_template('quote_form.html', quote=None, clients=clients, projects=projects, line_items=[])

    valid_until = None
    if valid_until_str:
        try:
            valid_until = datetime.strptime(valid_until_str, '%Y-%m-%d').date()
        except ValueError:
            flash('Valid until date must be valid.', 'error')
            return render_template('quote_form.html', quote=None, clients=clients, projects=projects, line_items=[])

    bill_type = request.form.get('bill_type', 'quote').strip().lower()
    if bill_type not in BILL_TYPE_OPTIONS:
        bill_type = 'quote'
    finance_mode = parse_quote_finance_mode_form(request.form.get('finance_mode'), 'payback')
    profit_percent = parse_quote_profit_percent_form(request.form.get('profit_percent'), 50)

    quote = Quote(
        client_id=client_id,
        project_id=project_id or None,
        prepared_by_user_id=session.get('user_id'),
        title=title,
        scope_summary=request.form.get('scope_summary', '').strip() or None,
        bill_type=bill_type,
        finance_mode=finance_mode,
        profit_percent=profit_percent,
        issue_date=issue_date,
        valid_until=valid_until,
        status='published',
        shipping_amount=parse_decimal(request.form.get('shipping_amount')),
        shipping_tbd=request.form.get('shipping_tbd') == 'on',
        units_multiplier=parse_units_multiplier(request.form.get('units_multiplier')),
        discount_percent=parse_discount_percent(request.form.get('discount_percent')),
        external_customer_tax=request.form.get('external_customer_tax') == 'on',
        tax_amount=Decimal('0.00'),
        notes=request.form.get('notes', '').strip() or None,
        terms=request.form.get('terms', '').strip() or None,
        approved_by_name=request.form.get('approved_by_name', '').strip() or None,
        approved_cost_center=request.form.get('approved_cost_center', '').strip() or None,
        is_public=True,
        public_token=secrets.token_urlsafe(24),
        published_at=get_current_time(),
    )
    approved_at_raw = request.form.get('approved_at', '').strip()
    if approved_at_raw:
        try:
            quote.approved_at = datetime.strptime(approved_at_raw, '%Y-%m-%dT%H:%M')
        except ValueError:
            flash('Approved At must be a valid date/time.', 'error')
            return render_template('quote_form.html', quote=None, clients=clients, projects=projects, line_items=[])

    line_items = parse_quote_line_items(request.form)
    for item in line_items:
        quote.line_items.append(QuoteLineItem(**item))

    quote.quote_id = generate_quote_id(issue_date)
    db.session.add(quote)
    recalculate_quote_totals(quote, parsed_line_items=line_items)

    try:
        for _ in range(5):
            try:
                db.session.commit()
                flash(f'Bill {quote.quote_id} created.', 'success')
                return redirect(url_for('billing_edit', bill_db_id=quote.id))
            except IntegrityError as err:
                db.session.rollback()
                quote.quote_id = generate_quote_id(issue_date)
                db.session.add(quote)
                app.logger.warning(f"Quote create IntegrityError for {quote.quote_id}: {err}")
        flash('Could not generate a unique quote ID. Please try again.', 'error')
    except Exception as err:
        db.session.rollback()
        app.logger.exception("Quote creation failed")
        flash(f'Failed to create quote: {err}', 'error')

    return render_template(
        'quote_form.html',
        quote=None,
        clients=clients,
        projects=projects,
        line_items=line_items,
        issue_date_default=issue_date.strftime('%Y-%m-%d'),
        valid_until_default=(valid_until.strftime('%Y-%m-%d') if valid_until else ''),
    )


@app.route('/billing/<int:bill_db_id>/edit', methods=['GET', 'POST'])
def billing_edit(bill_db_id):
    auth_error = require_admin()
    if auth_error:
        return auth_error

    quote = Quote.query.get_or_404(bill_db_id)
    clients = Client.query.order_by(Client.name.asc()).all()
    projects = Project.query.order_by(Project.name.asc()).all()

    if request.method == 'GET':
        return render_template(
            'quote_form.html',
            quote=quote,
            clients=clients,
            projects=projects,
            selected_client_id=quote.client_id,
            selected_project_id=quote.project_id,
            line_items=sorted(list(quote.line_items), key=lambda x: x.sort_order or 0),
            quote_edit_locked=quote_admin_form_locked(quote),
        )

    # Locked approved quotes: allow bill_type, finance fields, and paid_at without altering approval or body.
    if quote_admin_form_locked(quote):
        bill_type = request.form.get('bill_type', quote.bill_type or 'quote').strip().lower()
        if bill_type not in BILL_TYPE_OPTIONS:
            bill_type = quote.bill_type or 'quote'
        finance_mode = parse_quote_finance_mode_form(
            request.form.get('finance_mode'), quote.finance_mode or 'payback'
        )
        profit_percent = parse_quote_profit_percent_form(
            request.form.get('profit_percent'),
            quote.profit_percent if quote.profit_percent is not None else 50,
        )
        paid_at, paid_at_error = parse_quote_paid_at_form(request.form.get('paid_at'))
        if paid_at_error:
            flash(paid_at_error, 'error')
            return redirect(url_for('billing_edit', bill_db_id=quote.id))
        changed = False
        if quote.bill_type != bill_type:
            quote.bill_type = bill_type
            changed = True
        if quote.finance_mode != finance_mode:
            quote.finance_mode = finance_mode
            changed = True
        if quote.profit_percent != profit_percent:
            quote.profit_percent = profit_percent
            changed = True
        if quote.paid_at != paid_at:
            quote.paid_at = paid_at
            changed = True
        if changed:
            db.session.commit()
            flash(f'Bill {quote.quote_id} updated.', 'success')
        else:
            flash('No changes to save.', 'info')
        return redirect(url_for('billing_edit', bill_db_id=quote.id))

    client_id = request.form.get('client_id', type=int)
    if not client_id:
        flash('Client is required.', 'error')
        return redirect(url_for('billing_edit', bill_db_id=quote.id))

    issue_date_str = request.form.get('issue_date', '').strip()
    valid_until_str = request.form.get('valid_until', '').strip()
    try:
        issue_date = datetime.strptime(issue_date_str, '%Y-%m-%d').date() if issue_date_str else quote.issue_date
    except ValueError:
        flash('Issue date must be valid.', 'error')
        return redirect(url_for('billing_edit', bill_db_id=quote.id))

    valid_until = None
    if valid_until_str:
        try:
            valid_until = datetime.strptime(valid_until_str, '%Y-%m-%d').date()
        except ValueError:
            flash('Valid until date must be valid.', 'error')
            return redirect(url_for('billing_edit', bill_db_id=quote.id))

    quote.client_id = client_id
    quote.project_id = request.form.get('project_id', type=int) or None
    quote.prepared_by_user_id = session.get('user_id')
    bill_type = request.form.get('bill_type', quote.bill_type or 'quote').strip().lower()
    if bill_type not in BILL_TYPE_OPTIONS:
        bill_type = quote.bill_type or 'quote'
    quote.bill_type = bill_type
    quote.finance_mode = parse_quote_finance_mode_form(
        request.form.get('finance_mode'), quote.finance_mode or 'payback'
    )
    quote.profit_percent = parse_quote_profit_percent_form(
        request.form.get('profit_percent'),
        quote.profit_percent if quote.profit_percent is not None else 50,
    )
    quote.is_public = True
    if not quote.public_token:
        quote.public_token = secrets.token_urlsafe(24)
    if not quote.published_at:
        quote.published_at = get_current_time()

    title = request.form.get('title', '').strip()
    if not title:
        flash('Title is required.', 'error')
        return redirect(url_for('billing_edit', bill_db_id=quote.id))
    quote.title = title
    quote.scope_summary = request.form.get('scope_summary', '').strip() or None
    quote.issue_date = issue_date
    quote.valid_until = valid_until
    quote.shipping_amount = parse_decimal(request.form.get('shipping_amount'))
    quote.shipping_tbd = request.form.get('shipping_tbd') == 'on'
    quote.units_multiplier = parse_units_multiplier(request.form.get('units_multiplier'))
    quote.discount_percent = parse_discount_percent(request.form.get('discount_percent'))
    quote.external_customer_tax = request.form.get('external_customer_tax') == 'on'
    quote.tax_amount = Decimal('0.00')
    quote.notes = request.form.get('notes', '').strip() or None
    quote.terms = request.form.get('terms', '').strip() or None
    quote.approved_by_name = request.form.get('approved_by_name', '').strip() or None
    quote.approved_cost_center = request.form.get('approved_cost_center', '').strip() or None

    approved_at_raw = request.form.get('approved_at', '').strip()
    if approved_at_raw:
        try:
            quote.approved_at = datetime.strptime(approved_at_raw, '%Y-%m-%dT%H:%M')
        except ValueError:
            flash('Approved At must be a valid date/time.', 'error')
            return redirect(url_for('billing_edit', bill_db_id=quote.id))
    else:
        quote.approved_at = None

    paid_at, paid_at_error = parse_quote_paid_at_form(request.form.get('paid_at'))
    if paid_at_error:
        flash(paid_at_error, 'error')
        return redirect(url_for('billing_edit', bill_db_id=quote.id))
    quote.paid_at = paid_at

    # Full replace keeps ordering and deletions simple.
    for existing in list(quote.line_items):
        db.session.delete(existing)
    parsed_line_items = parse_quote_line_items(request.form)
    for item in parsed_line_items:
        quote.line_items.append(QuoteLineItem(**item))

    # Flush ensures deleted items are excluded before recomputing totals.
    db.session.flush()
    recalculate_quote_totals(quote, parsed_line_items=parsed_line_items)
    if not quote_is_client_locked(quote):
        quote.admin_edit_unlocked = False
    db.session.commit()
    flash(f'Bill {quote.quote_id} updated.', 'success')
    return redirect(url_for('billing_edit', bill_db_id=quote.id))


@app.route('/billing/<int:bill_db_id>/unlock_edit', methods=['POST'])
def billing_unlock_quote_edit(bill_db_id):
    auth_error = require_admin()
    if auth_error:
        return auth_error

    quote = Quote.query.get_or_404(bill_db_id)
    if not quote_is_client_locked(quote):
        flash('This bill is not locked for editing.', 'info')
        return redirect(url_for('billing_edit', bill_db_id=quote.id))

    if quote.admin_edit_unlocked:
        flash('Editing is already enabled for this bill.', 'info')
        return redirect(url_for('billing_edit', bill_db_id=quote.id))

    quote.admin_edit_unlocked = True
    db.session.commit()
    flash(
        'Editing enabled. Approver details were kept; the client view stays read-only while approval is on record.',
        'success',
    )
    return redirect(url_for('billing_edit', bill_db_id=quote.id))


@app.route('/billing/<int:bill_db_id>/lock_edit', methods=['POST'])
def billing_lock_quote_edit(bill_db_id):
    auth_error = require_admin()
    if auth_error:
        return auth_error

    quote = Quote.query.get_or_404(bill_db_id)
    if not quote_is_client_locked(quote):
        flash('Lock applies to bills with client approval on record.', 'info')
        return redirect(url_for('billing_edit', bill_db_id=quote.id))

    if not quote.admin_edit_unlocked:
        flash('This bill is already in locked editing mode.', 'info')
        return redirect(url_for('billing_edit', bill_db_id=quote.id))

    quote.admin_edit_unlocked = False
    db.session.commit()
    flash('Bill locked. Most fields are read-only again until you enable editing.', 'success')
    return redirect(url_for('billing_edit', bill_db_id=quote.id))


@app.route('/billing/<int:bill_db_id>/delete', methods=['POST'])
def billing_delete(bill_db_id):
    auth_error = require_admin()
    if auth_error:
        return auth_error

    quote = Quote.query.get_or_404(bill_db_id)
    quote_id_value = quote.quote_id
    db.session.delete(quote)
    db.session.commit()
    flash(f'Bill {quote_id_value} deleted.', 'success')
    return redirect(url_for('billing'))


@app.route('/billing/<int:bill_db_id>/archive', methods=['POST'])
def billing_archive(bill_db_id):
    auth_error = require_admin()
    if auth_error:
        return auth_error

    quote = Quote.query.get_or_404(bill_db_id)
    if quote.status == 'archived':
        flash('This bill is already archived.', 'info')
        return redirect(url_for('billing'))

    quote.status = 'archived'
    quote.paid_at = None
    db.session.commit()
    flash(f'Bill {quote.quote_id} archived.', 'success')
    return redirect(url_for('billing'))


@app.route('/billing/<int:bill_db_id>/unarchive', methods=['POST'])
def billing_unarchive(bill_db_id):
    auth_error = require_admin()
    if auth_error:
        return auth_error

    quote = Quote.query.get_or_404(bill_db_id)
    if quote.status != 'archived':
        flash('This bill is not archived.', 'info')
        return redirect(url_for('billing'))

    quote.status = 'published'
    db.session.commit()
    flash(f'Bill {quote.quote_id} restored to the active list.', 'success')
    return redirect(url_for('billing'))


@app.route('/billing/<int:bill_db_id>/mark_paid', methods=['POST'])
def billing_mark_paid(bill_db_id):
    auth_error = require_admin()
    if auth_error:
        return auth_error

    quote = Quote.query.get_or_404(bill_db_id)
    if quote.status == 'paid':
        flash('This bill is already marked as paid.', 'info')
        return redirect(url_for('billing'))

    quote.status = 'paid'
    quote.paid_at = get_current_time()
    db.session.commit()
    flash(f'Bill {quote.quote_id} marked as paid.', 'success')
    return redirect(url_for('billing'))


@app.route('/billing/<int:bill_db_id>/unpay', methods=['POST'])
def billing_unpay(bill_db_id):
    auth_error = require_admin()
    if auth_error:
        return auth_error

    quote = Quote.query.get_or_404(bill_db_id)
    if quote.status != 'paid':
        flash('This bill is not marked as paid.', 'info')
        return redirect(url_for('billing'))

    quote.status = 'published'
    quote.paid_at = None
    db.session.commit()
    flash(f'Bill {quote.quote_id} moved back to the open list.', 'success')
    return redirect(url_for('billing'))


@app.route('/billing/<int:bill_db_id>/preview')
def billing_preview(bill_db_id):
    auth_error = require_admin()
    if auth_error:
        return auth_error

    quote = Quote.query.get_or_404(bill_db_id)
    refresh_quote_totals_for_display(quote)
    preview_url = None
    if quote.public_token and quote.is_public:
        preview_url = url_for('public_quote', public_token=quote.public_token, _external=True)
    brand_logo_path = os.path.join(app.static_folder, 'img', 'neurotechhub-logo.png')
    has_brand_logo = os.path.exists(brand_logo_path)

    return render_template(
        'public_quote.html',
        quote=quote,
        public_url=preview_url,
        is_preview=True,
        has_brand_logo=has_brand_logo
    )


@app.route('/q/<public_token>')
def public_quote(public_token):
    quote = Quote.query.filter_by(public_token=public_token).first()
    if not quote or not quote.is_public:
        abort(404)

    refresh_quote_totals_for_display(quote)
    brand_logo_path = os.path.join(app.static_folder, 'img', 'neurotechhub-logo.png')
    has_brand_logo = os.path.exists(brand_logo_path)
    return render_template(
        'public_quote.html',
        quote=quote,
        public_url=request.url,
        has_brand_logo=has_brand_logo
    )


@app.route('/q/<public_token>/approve', methods=['POST'])
def public_quote_approve(public_token):
    quote = Quote.query.filter_by(public_token=public_token).first()
    if not quote or not quote.is_public:
        abort(404)

    if quote.approved_by_name or quote.approved_at:
        flash('This bill has already been approved and locked.', 'info')
        return redirect(url_for('public_quote', public_token=public_token))

    approver_name = request.form.get('approved_by_name', '').strip()
    if not approver_name:
        flash('Approver Name is required to approve this bill.', 'error')
        return redirect(url_for('public_quote', public_token=public_token))

    quote.approved_by_name = approver_name
    quote.approved_cost_center = request.form.get('approved_cost_center', '').strip() or None
    quote.approved_at = get_current_time()
    quote.admin_edit_unlocked = False
    db.session.commit()
    flash('Bill approved successfully.', 'success')
    return redirect(url_for('public_quote', public_token=public_token))


@app.route('/quotes')
def quotes():
    return redirect(url_for('billing'))


@app.route('/quotes/new', methods=['GET', 'POST'])
def quote_new():
    if request.method == 'POST':
        return redirect(url_for('billing_new'), code=307)
    return redirect(url_for('billing_new', **request.args))


@app.route('/quotes/<int:quote_db_id>/edit', methods=['GET', 'POST'])
def quote_edit(quote_db_id):
    return redirect(url_for('billing_edit', bill_db_id=quote_db_id), code=307 if request.method == 'POST' else 302)


@app.route('/quotes/<int:quote_db_id>/delete', methods=['POST'])
def quote_delete(quote_db_id):
    return redirect(url_for('billing_delete', bill_db_id=quote_db_id), code=307)


@app.route('/quotes/<int:quote_db_id>/preview')
def quote_preview(quote_db_id):
    return redirect(url_for('billing_preview', bill_db_id=quote_db_id))


# FINANCES ROUTES
FY_MONTH_LABELS = ['Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec', 'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun']


def calendar_fy_start_year(now=None):
    """FY runs Jul 1 - Jun 30. Returns the calendar year the current FY started in."""
    now = now or get_current_time()
    return now.year if now.month >= 7 else now.year - 1


def get_or_create_finance_settings():
    settings = FinanceSettings.query.first()
    if settings is None:
        settings = FinanceSettings(
            fy_start_year=calendar_fy_start_year(),
            fixed_costs=[0] * 12,
        )
        db.session.add(settings)
        db.session.commit()
    return settings


def fy_month_index(year, month, fy_start_year):
    """0-11 position of (year, month) within the FY starting Jul of fy_start_year, else None."""
    index = (year - fy_start_year) * 12 + (month - 7)
    return index if 0 <= index < 12 else None


def months_between(start, end):
    """Inclusive count of calendar months from start month through end month."""
    return max(1, (end.year - start.year) * 12 + (end.month - start.month) + 1)


@app.route('/finances')
def finances_redirect():
    return redirect(url_for('finances'))


def _affiliation_inflow_bucket(client):
    """Map a client to internal/external/unassigned for projection inflow breakdown."""
    affiliation = getattr(client, 'affiliation', None) if client else None
    if affiliation is None:
        return 'unassigned'
    return 'internal' if affiliation.is_internal else 'external'


def _add_inflow_affiliation(buckets, amount, client=None, membership=None):
    """Attribute inflow dollars to affiliation buckets."""
    if not amount:
        return
    if client is not None:
        buckets[_affiliation_inflow_bucket(client)] += float(amount)
        return
    if membership is not None:
        clients = membership.clients.all()
        if not clients:
            buckets['unassigned'] += float(amount)
            return
        share = float(amount) / len(clients)
        for membership_client in clients:
            buckets[_affiliation_inflow_bucket(membership_client)] += share
        return
    buckets['unassigned'] += float(amount)


@app.route('/projection')
def finances():
    auth_error = require_admin()
    if auth_error:
        return auth_error

    settings = get_or_create_finance_settings()
    fy_start_year = calendar_fy_start_year()
    needs_restart = settings.fy_start_year < fy_start_year

    fixed_costs = list(settings.fixed_costs or [])
    fixed_costs = [float(v or 0) for v in fixed_costs[:12]] + [0.0] * max(0, 12 - len(fixed_costs))

    funding_monthly = [0.0] * 12
    paid_monthly = [0.0] * 12
    projected_monthly = [0.0] * 12
    funding_items = [[] for _ in range(12)]
    paid_items = [[] for _ in range(12)]
    projected_items = [[] for _ in range(12)]
    inflow_affiliation = {'internal': 0.0, 'external': 0.0, 'unassigned': 0.0}

    # Membership funding: upfront lands in the start month; monthly splits evenly
    # across calendar months from start through end (inclusive).
    for funding in MembershipFunding.query.all():
        if (funding.payout or 'monthly') == 'exclude':
            continue
        amount = float(funding.amount or 0)
        if amount == 0 or not funding.start_date:
            continue
        membership_title = funding.membership.title if funding.membership else f'Funding #{funding.id}'
        payout = funding.payout or 'monthly'
        start_local = funding.start_date.astimezone(TIMEZONE)
        if payout == 'upfront':
            idx = fy_month_index(start_local.year, start_local.month, fy_start_year)
            if idx is not None:
                funding_monthly[idx] += amount
                funding_items[idx].append({
                    'label': membership_title,
                    'detail': 'Upfront',
                    'amount': amount,
                })
                _add_inflow_affiliation(
                    inflow_affiliation, amount, membership=funding.membership
                )
        else:
            end_local = (funding.end_date or funding.start_date).astimezone(TIMEZONE)
            n_months = months_between(start_local, end_local)
            share = amount / n_months
            for i in range(n_months):
                total_month = start_local.month - 1 + i
                year = start_local.year + total_month // 12
                month = total_month % 12 + 1
                idx = fy_month_index(year, month, fy_start_year)
                if idx is not None:
                    funding_monthly[idx] += share
                    funding_items[idx].append({
                        'label': membership_title,
                        'detail': f'Monthly ({n_months} mo)',
                        'amount': share,
                    })
                    _add_inflow_affiliation(
                        inflow_affiliation, share, membership=funding.membership
                    )

    # Profiting paid bills land in the month they were marked paid (fallback: issue date).
    # Amount counted is bill total × profit_percent / 100.
    for quote in Quote.query.filter(Quote.status == 'paid').all():
        amount = quote_finance_profit_amount(quote)
        if amount is None:
            continue
        if quote.paid_at:
            paid_local = quote.paid_at.astimezone(TIMEZONE)
            year, month = paid_local.year, paid_local.month
        elif quote.issue_date:
            year, month = quote.issue_date.year, quote.issue_date.month
        else:
            continue
        idx = fy_month_index(year, month, fy_start_year)
        if idx is not None:
            pct = quote.profit_percent if quote.profit_percent is not None else 50
            client_name = quote.client.name if quote.client else ''
            detail = f'{client_name} · {pct}%' if client_name else f'{pct}%'
            paid_monthly[idx] += amount
            paid_items[idx].append({
                'label': quote.title or quote.quote_id,
                'detail': detail,
                'amount': amount,
            })
            _add_inflow_affiliation(inflow_affiliation, amount, client=quote.client)

    # Open Profiting bills only (Payback excluded from Finances and Projected Bills UI).
    open_bills = Quote.query.filter(
        Quote.status.notin_(('paid', 'archived')),
        Quote.finance_mode == 'profiting',
    ).order_by(Quote.issue_date.desc(), Quote.id.desc()).all()
    for quote in open_bills:
        idx = quote.projected_fy_month
        if idx is None or not (0 <= idx < 12):
            continue
        amount = quote_finance_profit_amount(quote)
        if amount is None:
            continue
        pct = quote.profit_percent if quote.profit_percent is not None else 50
        client_name = quote.client.name if quote.client else ''
        detail = f'{client_name} · {pct}%' if client_name else f'{pct}%'
        projected_monthly[idx] += amount
        projected_items[idx].append({
            'label': quote.title or quote.quote_id,
            'detail': detail,
            'amount': amount,
        })
        _add_inflow_affiliation(inflow_affiliation, amount, client=quote.client)

    salaried_admins = User.query.filter(
        User.role == 'admin',
        User.annual_salary.isnot(None),
        User.annual_salary > 0,
    ).order_by(User.first_name.asc()).all()
    salary_people = [
        {
            'name': u.full_name,
            'annual': float(u.annual_salary),
            'monthly': float(u.annual_salary) / 12,
            'notes': u.notes or '',
        }
        for u in salaried_admins
    ]
    salary_monthly_total = sum(p['monthly'] for p in salary_people)
    salary_items = [
        {
            'label': p['name'],
            'detail': p['notes'] or 'Salary / 12',
            'amount': p['monthly'],
        }
        for p in salary_people
    ]

    month_options = []
    for i in range(12):
        month_number = (6 + i) % 12 + 1
        year = fy_start_year + (1 if month_number < 7 else 0)
        month_options.append({'index': i, 'label': f'{FY_MONTH_LABELS[i]} {year}'})

    months = []
    for i in range(12):
        month_number = (6 + i) % 12 + 1
        year = fy_start_year + (1 if month_number < 7 else 0)
        net = (
            funding_monthly[i]
            + paid_monthly[i]
            + projected_monthly[i]
            - salary_monthly_total
            - fixed_costs[i]
        )
        months.append({
            'index': i,
            'label': f'{FY_MONTH_LABELS[i]} {year}',
            'funding': funding_monthly[i],
            'paid_bills': paid_monthly[i],
            'projected': projected_monthly[i],
            'salaries': salary_monthly_total,
            'fixed_cost': fixed_costs[i],
            'net': net,
            'funding_items': funding_items[i],
            'paid_items': paid_items[i],
            'projected_items': projected_items[i],
            'salary_items': salary_items,
        })

    totals = {
        'funding': sum(m['funding'] for m in months),
        'paid_bills': sum(m['paid_bills'] for m in months),
        'projected': sum(m['projected'] for m in months),
        'salaries': salary_monthly_total * 12,
        'fixed_costs': sum(fixed_costs),
    }
    totals['inflow'] = totals['funding'] + totals['paid_bills'] + totals['projected']
    totals['outflow'] = totals['salaries'] + totals['fixed_costs']
    totals['net'] = totals['inflow'] - totals['outflow']

    inflow_total = float(totals['inflow'] or 0)
    inflow_affiliation_rows = []
    for key, label in (
        ('internal', 'Internal'),
        ('external', 'External'),
        ('unassigned', 'Unassigned'),
    ):
        amount = float(inflow_affiliation.get(key) or 0)
        if key == 'unassigned' and amount <= 0:
            continue
        pct = (amount / inflow_total * 100.0) if inflow_total else 0.0
        inflow_affiliation_rows.append({
            'label': label,
            'amount': amount,
            'pct': pct,
        })

    return render_template(
        'finances.html',
        fy_label=f'FY{(fy_start_year + 1) % 100}',
        fy_start_year=fy_start_year,
        needs_restart=needs_restart,
        settings_fy_label=f'FY{(settings.fy_start_year + 1) % 100}',
        months=months,
        month_options=month_options,
        totals=totals,
        open_bills=open_bills,
        salary_people=salary_people,
        salary_monthly_total=salary_monthly_total,
        inflow_affiliation_rows=inflow_affiliation_rows,
    )


@app.route('/projection/fixed-costs', methods=['POST'])
def finances_fixed_costs(): 
    auth_error = require_admin()
    if auth_error:
        return auth_error

    settings = get_or_create_finance_settings()
    fixed_costs = []
    for i in range(12):
        value = request.form.get(f'fixed_cost_{i}', type=float)
        fixed_costs.append(round(value, 2) if value and value > 0 else 0)
    settings.fixed_costs = fixed_costs
    db.session.commit()
    flash('Fixed costs saved.', 'success')
    return redirect(url_for('finances'))


@app.route('/projection/bill-months', methods=['POST'])
def finances_bill_months():
    auth_error = require_admin()
    if auth_error:
        return auth_error

    open_bills = Quote.query.filter(
        Quote.status.notin_(('paid', 'archived')),
        Quote.finance_mode == 'profiting',
    ).all()
    for quote in open_bills:
        raw = request.form.get(f'projected_month_{quote.id}', '').strip()
        if raw == '':
            quote.projected_fy_month = None
            continue
        try:
            idx = int(raw)
        except (TypeError, ValueError):
            quote.projected_fy_month = None
            continue
        quote.projected_fy_month = idx if 0 <= idx < 12 else None
    db.session.commit()
    flash('Bill month associations saved.', 'success')
    return redirect(url_for('finances'))


@app.route('/projection/restart-fy', methods=['POST'])
def finances_restart_fy():
    auth_error = require_admin()
    if auth_error:
        return auth_error

    settings = get_or_create_finance_settings()
    fy_start_year = calendar_fy_start_year()
    settings.fy_start_year = fy_start_year
    settings.fixed_costs = [0] * 12
    db.session.commit()
    flash(f'Fiscal year restarted for FY{(fy_start_year + 1) % 100}. Fixed costs were cleared.', 'success')
    return redirect(url_for('finances'))


# AFFILIATIONS ROUTES
@app.route('/affiliations')
def affiliations():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    affiliations_list = Affiliation.query.order_by(Affiliation.name.asc()).all()
    clients_list = Client.query.order_by(Client.name.asc()).all()
    return render_template(
        'affiliations.html',
        affiliations=affiliations_list,
        clients=clients_list,
    )


@app.route('/add_affiliation', methods=['POST'])
def add_affiliation():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    name = request.form.get('name', '').strip()
    is_internal = request.form.get('is_internal') == 'on'

    if not name:
        flash('Affiliation name is required', 'error')
        return redirect(url_for('affiliations'))

    affiliation = Affiliation(name=name, is_internal=is_internal)
    db.session.add(affiliation)
    db.session.commit()
    flash('Affiliation created successfully', 'success')
    return redirect(url_for('affiliations'))


@app.route('/edit_affiliation/<int:affiliation_id>', methods=['POST'])
def edit_affiliation(affiliation_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    affiliation = Affiliation.query.get_or_404(affiliation_id)
    name = request.form.get('name', '').strip()
    is_internal = request.form.get('is_internal') == 'on'

    if not name:
        flash('Affiliation name is required', 'error')
        return redirect(url_for('affiliations'))

    affiliation.name = name
    affiliation.is_internal = is_internal
    db.session.commit()
    flash('Affiliation updated successfully', 'success')
    return redirect(url_for('affiliations'))


@app.route('/delete_affiliation/<int:affiliation_id>', methods=['POST'])
def delete_affiliation(affiliation_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    affiliation = Affiliation.query.get_or_404(affiliation_id)
    # Clients keep working via ON DELETE SET NULL
    for client in affiliation.clients.all():
        client.affiliation_id = None
    db.session.delete(affiliation)
    db.session.commit()
    flash('Affiliation deleted successfully', 'success')
    return redirect(url_for('affiliations'))


@app.route('/affiliations/assign_clients', methods=['POST'])
def assign_client_affiliations():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    clients_list = Client.query.all()
    for client in clients_list:
        field = f'affiliation_id_{client.id}'
        if field not in request.form:
            continue
        raw = request.form.get(field, '').strip()
        client.affiliation_id = int(raw) if raw else None

    db.session.commit()
    flash('Client affiliations saved', 'success')
    return redirect(url_for('affiliations'))


# MEMBERSHIPS ROUTES
@app.route('/memberships')
def memberships():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    memberships = Membership.query.order_by(Membership.title.asc()).all()
    active_memberships = [membership for membership in memberships if membership.is_active]
    inactive_memberships = [membership for membership in memberships if not membership.is_active]
    
    return render_template(
        'memberships.html',
        memberships=memberships,
        active_memberships=active_memberships,
        inactive_memberships=inactive_memberships
    )

@app.route('/membership/<int:membership_id>')
def membership_detail(membership_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    membership = Membership.query.get_or_404(membership_id)
    
    # Get all clients for this membership
    associated_clients = membership.clients.order_by(Client.name.asc()).all()
    
    # Get all available clients for the form
    all_clients = Client.query.order_by(Client.name.asc()).all()
    
    # Get all projects through associated clients
    projects = []
    for client in associated_clients:
        projects.extend(client.projects.all())
    
    # Sort projects by name
    projects.sort(key=lambda p: p.name)

    # Membership logs: all logs for associated clients/projects, newest first
    membership_logs = Log.query.join(
        User, User.id == Log.user_id
    ).outerjoin(
        Project, Project.id == Log.project_id
    ).outerjoin(
        Client, Client.id == Project.client_id
    ).filter(
        Client.membership_id == membership.id
    ).order_by(Log.created_at.desc()).all()

    # Funding entries ordered newest start date first
    funding_entries = membership.funding_entries.order_by(MembershipFunding.start_date.desc()).all()
    membership_client_ids = [client.id for client in associated_clients]
    for funding in funding_entries:
        if membership_client_ids:
            logs_summary = db.session.query(
                db.func.sum(Log.hours).label('used_time'),
                db.func.sum(Log.fixed_cost).label('used_budget')
            ).join(
                Project, Project.id == Log.project_id
            ).filter(
                Project.client_id.in_(membership_client_ids),
                Log.created_at >= funding.start_date,
                Log.created_at <= funding.end_date
            ).first()
            funding.used_time = float(logs_summary.used_time or 0)
            funding.used_budget = float(logs_summary.used_budget or 0)
        else:
            funding.used_time = 0.0
            funding.used_budget = 0.0
    
    return render_template('membership_detail.html', 
                         membership=membership,
                         clients=associated_clients,
                         all_clients=all_clients,
                         projects=projects,
                         funding_entries=funding_entries,
                         logs=membership_logs)

@app.route('/add_membership', methods=['POST'])
def add_membership():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    title = request.form.get('title', '').strip()
    notes = request.form.get('notes', '').strip()
    
    if not title:
        flash('Title is required', 'error')
        return redirect(url_for('memberships'))
    
    membership = Membership(
        title=title,
        notes=notes
    )
    
    db.session.add(membership)
    db.session.commit()
    
    # Log membership creation activity
    ActivityLog.log_activity(
        user_id=session['user_id'],
        activity_type='membership_created',
        entity_type='membership',
        entity_id=membership.id,
        new_value={
            'title': membership.title,
            'notes': membership.notes
        }
    )
    
    flash('Membership created successfully', 'success')
    return redirect(url_for('memberships'))

@app.route('/edit_membership/<int:membership_id>', methods=['POST'])
def edit_membership(membership_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    membership = Membership.query.get_or_404(membership_id)
    
    title = request.form.get('title', '').strip()
    notes = request.form.get('notes', '').strip()
    
    if not title:
        flash('Title is required', 'error')
        return redirect(url_for('memberships'))
    
    membership.title = title
    membership.notes = notes
    
    db.session.commit()
    flash('Membership updated successfully', 'success')
    
    # Redirect back to the membership detail page if we came from there
    referrer = request.headers.get('Referer', '')
    if f'/membership/{membership_id}' in referrer:
        return redirect(url_for('membership_detail', membership_id=membership_id))
    else:
        return redirect(url_for('memberships'))

@app.route('/membership/<int:membership_id>/update_clients', methods=['POST'])
def update_membership_clients(membership_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    membership = Membership.query.get_or_404(membership_id)
    
    # Get the list of client IDs that should be associated
    selected_client_ids = request.form.getlist('client_ids')
    
    # Convert to integers
    try:
        selected_client_ids = [int(cid) for cid in selected_client_ids]
    except ValueError:
        flash('Invalid client ID format', 'error')
        return redirect(url_for('membership_detail', membership_id=membership_id))
    
    # Get all clients that should be associated
    clients_to_associate = Client.query.filter(Client.id.in_(selected_client_ids)).all()
    
    # Get current associated clients
    current_clients = membership.clients.all()
    
    # Remove clients that are no longer selected
    for client in current_clients:
        if client.id not in selected_client_ids:
            client.membership_id = None
    
    # Add newly selected clients
    for client in clients_to_associate:
        if client not in current_clients:
            client.membership_id = membership.id
    
    db.session.commit()
    flash('Client associations updated successfully', 'success')
    return redirect(url_for('membership_detail', membership_id=membership_id))

@app.route('/delete_membership/<int:membership_id>', methods=['POST'])
def delete_membership(membership_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    membership = Membership.query.get_or_404(membership_id)
    
    # Check if membership has clients
    if membership.clients.count() > 0:
        flash('Cannot delete membership with existing clients', 'error')
        return redirect(url_for('memberships'))
    
    db.session.delete(membership)
    db.session.commit()
    flash('Membership deleted successfully', 'success')
    return redirect(url_for('memberships'))

@app.route('/kanban')
def kanban():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Get all projects grouped by status
    active_projects = Project.query.filter_by(status='Active').order_by(Project.updated_at.desc()).all()
    awaiting_projects = Project.query.filter_by(status='Awaiting').order_by(Project.updated_at.desc()).all()
    paused_projects = Project.query.filter_by(status='Paused').order_by(Project.updated_at.desc()).all()
    archived_projects = Project.query.filter_by(status='Archived').order_by(Project.updated_at.desc()).all()
    
    # If no Awaiting/Paused projects exist yet, also check Prospective projects for Awaiting column
    if not awaiting_projects:
        awaiting_projects = Project.query.filter_by(status='Prospective').order_by(Project.updated_at.desc()).all()
    
    # Get clients and users for the add project modal
    clients = Client.query.order_by(Client.name.asc()).all()
    users = User.query.filter_by(role='admin').order_by(User.first_name.asc()).all()
    
    return render_template('kanban.html',
                         active_projects=active_projects,
                         awaiting_projects=awaiting_projects,
                         paused_projects=paused_projects,
                         archived_projects=archived_projects,
                         clients=clients,
                         users=users)

@app.route('/api/project/<int:project_id>/status', methods=['POST'])
def update_project_status(project_id):
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'Not authenticated'}), 401
    
    project = Project.query.get_or_404(project_id)
    data = request.get_json()
    new_status = data.get('status')
    
    # Validate status
    valid_statuses = ['Active', 'Awaiting', 'Paused', 'Archived']
    if new_status not in valid_statuses:
        return jsonify({'success': False, 'error': 'Invalid status'}), 400
    
    # Use the new update_status method that logs activity
    print(f"DEBUG: Updating project {project_id} status to {new_status}")
    project.update_status(new_status, session['user_id'])
    
    try:
        db.session.commit()
        return jsonify({'success': True, 'message': f'Project moved to {new_status}'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/analytics')
def analytics():
    """Analytics page (formerly reports)"""
    if 'user_id' not in session:
        return redirect(url_for('login'))

    from datetime import timedelta
    import pytz

    utc_tz = pytz.timezone('UTC')
    current_time_chicago = get_current_time()
    current_time_utc = current_time_chicago.astimezone(utc_tz)
    thirty_days_ago_utc = current_time_utc - timedelta(days=30)
    now = get_current_time()

    def log_hours_expr():
        detailed = func.coalesce(
            func.sum(case((Log.is_touch.is_(False), Log.hours), else_=0)),
            0,
        )
        touch = func.coalesce(
            func.sum(
                case(
                    (and_(Log.is_touch.is_(True), Log.hours.isnot(None)), Log.hours),
                    else_=0,
                )
            ),
            0,
        )
        return detailed + touch

    # Top summary metrics
    total_members = db.session.query(Membership.id).join(
        MembershipFunding, MembershipFunding.membership_id == Membership.id
    ).filter(
        MembershipFunding.start_date <= now,
        MembershipFunding.end_date >= now
    ).distinct().count()
    total_projects = Project.query.filter_by(status='Active').count()
    total_clients = Client.query.count()
    open_tasks = Task.query.filter_by(is_complete=False).count()

    # Time & logs
    total_logs = Log.query.count()
    total_hours_all_time = db.session.query(func.sum(Log.hours)).scalar() or 0
    total_hours_last_30 = db.session.query(func.sum(Log.hours)).filter(
        Log.created_at >= thirty_days_ago_utc
    ).scalar() or 0

    from datetime import time as time_cls

    def hours_by_user(start_utc=None, end_utc=None):
        query = db.session.query(
            Log.user_id,
            func.coalesce(func.sum(Log.hours), 0).label('hours'),
        ).filter(Log.hours.isnot(None))
        if start_utc is not None:
            query = query.filter(Log.created_at >= start_utc)
        if end_utc is not None:
            query = query.filter(Log.created_at < end_utc)
        return {row.user_id: round(float(row.hours), 1) for row in query.group_by(Log.user_id).all()}

    def chicago_date_range_to_utc(start_date, end_date):
        start_chicago = TIMEZONE.localize(datetime.combine(start_date, time_cls.min))
        end_chicago = TIMEZONE.localize(datetime.combine(end_date, time_cls.min))
        return start_chicago.astimezone(utc_tz), end_chicago.astimezone(utc_tz)

    this_week_start = normalize_week_start()
    last_week_start = this_week_start - timedelta(days=7)
    this_week_start_utc, this_week_end_utc = chicago_date_range_to_utc(
        this_week_start, this_week_start + timedelta(days=7)
    )
    last_week_start_utc, last_week_end_utc = chicago_date_range_to_utc(
        last_week_start, this_week_start
    )

    all_time_hours_by_user = hours_by_user()
    this_week_hours_by_user = hours_by_user(this_week_start_utc, this_week_end_utc)
    last_week_hours_by_user = hours_by_user(last_week_start_utc, last_week_end_utc)

    admin_users = User.query.filter_by(role='admin').order_by(
        User.first_name.asc(), User.last_name.asc()
    ).all()
    user_hours_breakdown = []
    for user in admin_users:
        user_hours_breakdown.append({
            'name': user.full_name,
            'periods': [
                {'label': 'Last Week', 'hours': last_week_hours_by_user.get(user.id, 0)},
                {'label': 'This Week', 'hours': this_week_hours_by_user.get(user.id, 0)},
                {'label': 'All Time', 'hours': all_time_hours_by_user.get(user.id, 0)},
            ],
        })

    top_projects_by_hours = db.session.query(
        Project.name,
        Client.name.label('client_name'),
        log_hours_expr().label('hours'),
    ).join(
        Client, Client.id == Project.client_id
    ).join(
        Log, Log.project_id == Project.id
    ).filter(
        Log.created_at >= thirty_days_ago_utc,
        Project.name != GENERAL_PROJECT_NAME,
    ).group_by(
        Project.id, Project.name, Client.name
    ).order_by(desc('hours')).limit(5).all()

    # Projects
    project_status_rows = db.session.query(
        Project.status, func.count(Project.id)
    ).group_by(Project.status).all()
    project_status_counts = {status or 'Unknown': count for status, count in project_status_rows}
    total_projects_all = Project.query.count()

    projects_with_time = db.session.query(
        func.count(func.distinct(Log.project_id))
    ).filter(
        Log.project_id.isnot(None),
    ).scalar() or 0

    # Clients (internal/external via Affiliation.is_internal)
    internal_clients = Client.query.join(
        Affiliation, Affiliation.id == Client.affiliation_id
    ).filter(
        Affiliation.is_internal.is_(True)
    ).count()
    external_clients = Client.query.join(
        Affiliation, Affiliation.id == Client.affiliation_id
    ).filter(
        Affiliation.is_internal.is_(False)
    ).count()
    internal_affiliations = Affiliation.query.filter(
        Affiliation.is_internal.is_(True)
    ).count()
    external_affiliations = Affiliation.query.filter(
        Affiliation.is_internal.is_(False)
    ).count()

    top_clients_by_hours = db.session.query(
        Client.name,
        log_hours_expr().label('hours'),
    ).join(
        Project, Project.client_id == Client.id
    ).join(
        Log, Log.project_id == Project.id
    ).group_by(
        Client.id, Client.name
    ).order_by(desc('hours')).limit(5).all()

    # Billing
    def quote_totals_filtered(bill_type=None, paid=None, active=None, affiliation_internal=None):
        query = db.session.query(
            func.count(Quote.id),
            func.coalesce(func.sum(Quote.total_amount), 0),
        )
        if bill_type:
            query = query.filter(Quote.bill_type == bill_type)
        if paid is True:
            query = query.filter(Quote.status == 'paid')
        if active is True:
            query = query.filter(Quote.status.notin_(('paid', 'archived')))
        if affiliation_internal is not None:
            query = query.join(Client, Client.id == Quote.client_id).join(
                Affiliation, Affiliation.id == Client.affiliation_id
            ).filter(Affiliation.is_internal.is_(bool(affiliation_internal)))
        return query.one()

    total_bills_count, total_bills_amount = quote_totals_filtered(paid=True)
    active_quotes_count, active_quotes_amount = quote_totals_filtered('quote', active=True)
    active_invoices_count, active_invoices_amount = quote_totals_filtered('invoice', active=True)
    internal_invoices_count, internal_invoices_amount = quote_totals_filtered(
        'invoice', affiliation_internal=True
    )
    external_invoices_count, external_invoices_amount = quote_totals_filtered(
        'invoice', affiliation_internal=False
    )

    top_clients_invoiced = db.session.query(
        Client.name,
        func.coalesce(func.sum(Quote.total_amount), 0).label('billed'),
    ).join(
        Quote, Quote.client_id == Client.id
    ).filter(
        Quote.bill_type == 'invoice',
    ).group_by(
        Client.id, Client.name
    ).order_by(desc('billed')).limit(5).all()

    # Memberships
    total_memberships = Membership.query.count()
    active_funding_totals = db.session.query(
        func.coalesce(func.sum(MembershipFunding.dollar_budget), 0),
        func.coalesce(func.sum(MembershipFunding.time_budget), 0),
    ).filter(
        MembershipFunding.start_date <= now,
        MembershipFunding.end_date >= now,
    ).one()

    active_membership_ids = db.session.query(MembershipFunding.membership_id).filter(
        MembershipFunding.start_date <= now,
        MembershipFunding.end_date >= now,
    ).distinct()

    upcoming_renewals = db.session.query(
        Membership.title,
        func.max(MembershipFunding.end_date).label('funding_end_date'),
    ).join(
        MembershipFunding, MembershipFunding.membership_id == Membership.id
    ).filter(
        Membership.id.in_(active_membership_ids)
    ).group_by(
        Membership.id, Membership.title
    ).order_by('funding_end_date').limit(5).all()

    # Appointments (exclude admin users)
    non_admin_user_filter = User.role != 'admin'
    total_equipment = Equipment.query.count()
    total_trainees = User.query.filter_by(role='trainee').count()
    total_appointments = EquipmentAppointment.query.join(User).filter(
        non_admin_user_filter
    ).count()

    top_scheduled_trainees = db.session.query(
        User.first_name,
        User.last_name,
        func.count(EquipmentAppointment.id).label('appointment_count'),
    ).join(
        EquipmentAppointment, EquipmentAppointment.user_id == User.id
    ).filter(
        User.role == 'trainee',
    ).group_by(
        User.id, User.first_name, User.last_name
    ).order_by(desc('appointment_count')).limit(5).all()

    def fmt_currency(value):
        return currency_filter(value)

    entity_panels = [
        {
            'title': 'Time & Logs',
            'icon': 'bi-clock-history',
            'link_url': url_for('logs'),
            'top_style': 'user_hours',
            'metrics': [
                {'label': 'Total hours (all time)', 'value': f'{round(float(total_hours_all_time), 1):.1f}'},
                {'label': 'Total hours (last 30d)', 'value': f'{round(float(total_hours_last_30), 1):.1f}'},
                {'label': 'Total logs', 'value': total_logs},
            ],
            'top_label': 'Hours by user',
            'user_hours_items': user_hours_breakdown,
        },
        {
            'title': 'Projects',
            'icon': 'bi-hash',
            'link_url': url_for('projects'),
            'metrics': [
                {'label': 'Total projects', 'value': total_projects_all},
                {'label': 'Active', 'value': project_status_counts.get('Active', 0)},
                {'label': 'Prospective', 'value': project_status_counts.get('Prospective', 0)},
                {'label': 'Archived', 'value': project_status_counts.get('Archived', 0)},
                {'label': 'With time logged (all time)', 'value': projects_with_time},
            ],
            'top_label': 'Top projects by hours (30d)',
            'top_columns': ['Project', 'Client', 'Hours'],
            'top_items': [
                {
                    'col1': row.name,
                    'col2': row.client_name,
                    'col3': f'{float(row.hours):.1f}h',
                }
                for row in top_projects_by_hours
            ],
        },
        {
            'title': 'Clients',
            'icon': 'bi-person-lines-fill',
            'link_url': url_for('clients'),
            'metrics': [
                {'label': 'Total', 'value': total_clients},
                {'label': 'Affiliations', 'value': internal_affiliations + external_affiliations, 'indent': True},
                {'label': 'Internal Clients', 'value': internal_clients},
                {'label': 'Affiliations', 'value': internal_affiliations, 'indent': True},
                {'label': 'External Clients', 'value': external_clients},
                {'label': 'Affiliations', 'value': external_affiliations, 'indent': True},
            ],
            'top_label': 'Top all time hours',
            'top_columns': ['Client', 'Hours'],
            'top_items': [
                {
                    'col1': row.name,
                    'col2': f'{float(row.hours):.1f}h',
                    'col3': None,
                }
                for row in top_clients_by_hours
            ],
        },
        {
            'title': 'Billing',
            'icon': 'bi-receipt',
            'link_url': url_for('billing'),
            'metrics': [
                {'label': 'Total bills', 'value': f'{total_bills_count} ({fmt_currency(total_bills_amount)})'},
                {'label': 'Active quotes', 'value': f'{active_quotes_count} ({fmt_currency(active_quotes_amount)})'},
                {'label': 'Active invoices', 'value': f'{active_invoices_count} ({fmt_currency(active_invoices_amount)})'},
                {'label': 'Internal invoices', 'value': f'{internal_invoices_count} ({fmt_currency(internal_invoices_amount)})'},
                {'label': 'External invoices', 'value': f'{external_invoices_count} ({fmt_currency(external_invoices_amount)})'},
            ],
            'top_label': 'Top clients by billed amount (invoices)',
            'top_columns': ['Client', 'Billed'],
            'top_items': [
                {
                    'col1': row.name,
                    'col2': fmt_currency(row.billed),
                    'col3': None,
                }
                for row in top_clients_invoiced
            ],
        },
        {
            'title': 'Memberships',
            'icon': 'bi-people',
            'link_url': url_for('memberships'),
            'metrics': [
                {'label': 'Total', 'value': total_memberships},
                {'label': 'Currently active', 'value': total_members},
                {'label': 'Active dollar budget', 'value': fmt_currency(active_funding_totals[0])},
                {'label': 'Active hour budget', 'value': f'{int(active_funding_totals[1] or 0)} hrs'},
            ],
            'top_label': 'Ending soonest (top 5)',
            'top_columns': ['Membership', 'End of funding'],
            'top_items': [
                {
                    'col1': row.title,
                    'col2': row.funding_end_date.astimezone(TIMEZONE).strftime('%Y-%m-%d') if row.funding_end_date else '—',
                    'col3': None,
                }
                for row in upcoming_renewals
            ],
        },
        {
            'title': 'Appointments',
            'icon': 'bi-calendar-check',
            'link_url': url_for('admin'),
            'metrics': [
                {'label': 'Total equipment', 'value': total_equipment},
                {'label': 'Total trainees', 'value': total_trainees},
                {'label': 'Total appointments', 'value': total_appointments},
            ],
            'top_label': 'Most scheduled trainees (top 5)',
            'top_columns': ['Trainee', 'Appointments'],
            'top_items': [
                {
                    'col1': f"{row.first_name} {row.last_name or ''}".strip(),
                    'col2': row.appointment_count,
                    'col3': None,
                }
                for row in top_scheduled_trainees
            ],
        },
    ]

    return render_template(
        'analytics.html',
        total_members=total_members,
        total_projects=total_projects,
        total_clients=total_clients,
        open_tasks=open_tasks,
        entity_panels=entity_panels,
    )

# LOGS ROUTES
@app.route('/logs')
def logs():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Get all logs with their related data, ordered by most recent first
    logs = Log.query.join(
        User, User.id == Log.user_id
    ).outerjoin(
        Project, Project.id == Log.project_id
    ).outerjoin(
        Client, Client.id == Project.client_id
    ).order_by(Log.created_at.desc()).all()
    
    # Get projects and users for the edit form
    projects = Project.query.join(Client).filter(
        Project.status != 'Archived'
    ).order_by(Project.name.asc()).all()
    
    users = User.query.filter_by(role='admin').order_by(User.first_name.asc()).all()
    
    return render_template('logs.html', 
                         logs=logs,
                         projects=projects,
                         users=users)

@app.route('/edit_log/<int:log_id>', methods=['POST'])
def edit_log(log_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    log = Log.query.get_or_404(log_id)
    
    notes = request.form.get('notes', '').strip()
    hours = request.form.get('hours')
    fixed_cost = request.form.get('fixed_cost')
    project_id = request.form.get('project_id')
    log_datetime_str = request.form.get('log_datetime', '').strip()
    
    # Update log fields
    log.notes = notes if notes else None
    log.hours = float(hours) if hours else None
    log.fixed_cost = float(fixed_cost) if fixed_cost else None
    log.project_id = int(project_id) if project_id else None
    
    # Parse custom datetime if provided
    if log_datetime_str:
        try:
            from datetime import datetime
            log_datetime = datetime.strptime(log_datetime_str, '%Y-%m-%dT%H:%M')
            log_datetime = TIMEZONE.localize(log_datetime)
            log.created_at = log_datetime
        except ValueError:
            flash('Invalid date/time format', 'error')
            return redirect(url_for('logs'))
    
    db.session.commit()
    flash('Log entry updated successfully', 'success')
    return redirect(url_for('logs'))

@app.route('/delete_log/<int:log_id>', methods=['POST'])
def delete_log(log_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    log = Log.query.get_or_404(log_id)
    
    db.session.delete(log)
    db.session.commit()
    flash('Log entry deleted successfully', 'success')
    return redirect(url_for('logs'))


@app.route('/time-grid')
def time_grid_redirect():
    return redirect(url_for('time_grid', **request.args.to_dict()))


@app.route('/effort')
def time_grid():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    week_start = normalize_week_start(request.args.get('week'))
    week_end = week_start + timedelta(days=6)
    current_week_start = normalize_week_start()
    current_user_id = session['user_id']
    admin_users = _time_view_admin_users(current_user_id)
    selected_user_id = request.args.get('user', type=int) or current_user_id
    if not any(u.id == selected_user_id for u in admin_users):
        selected_user_id = current_user_id

    return render_template(
        'time_grid.html',
        week_start=week_start,
        week_end=week_end,
        prev_week=week_start - timedelta(days=7),
        next_week=week_start + timedelta(days=7),
        is_current_week=week_start >= current_week_start,
        admin_users=admin_users,
        current_user_id=current_user_id,
        selected_user_id=selected_user_id,
    )


def _resolve_time_grid_view_user_id():
    """Return the user whose grid to show; only self or an admin is allowed."""
    current_user_id = session['user_id']
    requested_id = request.args.get('user', type=int)
    if not requested_id or requested_id == current_user_id:
        return current_user_id
    view_user = db.session.get(User, requested_id)
    if not view_user or view_user.role != 'admin':
        return current_user_id
    return view_user.id


def _time_view_admin_users(current_user_id):
    """Admins, plus the logged-in user if they are not an admin."""
    admin_users = (
        User.query.filter(User.role == 'admin')
        .order_by(User.first_name.asc(), User.last_name.asc())
        .all()
    )
    if not any(u.id == current_user_id for u in admin_users):
        current_user = db.session.get(User, current_user_id)
        if current_user:
            admin_users = [current_user] + admin_users
    return admin_users


def compute_time_machine(user_id, range_key, user_ids=None):
    """Weekly per-project hours for a lookback range (Chicago weeks, zeros included)."""
    from collections import defaultdict
    from datetime import time as time_cls
    from sqlalchemy.orm import joinedload

    if range_key not in TIME_MACHINE_RANGES:
        range_key = '30d'
    label, days = TIME_MACHINE_RANGES[range_key]
    today = get_current_time().date()
    range_start = today - timedelta(days=days)
    first_week = range_start - timedelta(days=range_start.weekday())
    last_week = today - timedelta(days=today.weekday())

    weeks = []
    cursor = first_week
    while cursor <= last_week:
        weeks.append(cursor)
        cursor += timedelta(days=7)

    range_start_dt = TIMEZONE.localize(datetime.combine(range_start, time_cls.min))
    range_end_exclusive = TIMEZONE.localize(
        datetime.combine(today + timedelta(days=1), time_cls.min)
    )
    logs_query = (
        Log.query.options(joinedload(Log.project).joinedload(Project.client))
        .filter(
            Log.created_at >= range_start_dt,
            Log.created_at < range_end_exclusive,
        )
    )
    if user_ids is None:
        logs_query = logs_query.filter(Log.user_id == user_id)
    else:
        logs_query = logs_query.filter(Log.user_id.in_(user_ids))
    logs = logs_query.all()

    week_index = {week: i for i, week in enumerate(weeks)}
    hours_by_project = defaultdict(lambda: [0.0] * len(weeks))
    meta = {}
    for log in logs:
        hours_val = float(log.hours or 0)
        if hours_val <= 0:
            continue
        dt = log_created_at_chicago(log)
        if not dt:
            continue
        log_date = dt.date()
        week_start = log_date - timedelta(days=log_date.weekday())
        idx = week_index.get(week_start)
        if idx is None:
            continue
        project_id = log.project_id
        hours_by_project[project_id][idx] += hours_val
        if project_id not in meta:
            client_name, project_name = _log_project_names(log)
            meta[project_id] = {'client_name': client_name, 'project_name': project_name}

    week_totals = [0.0] * len(weeks)
    for weekly in hours_by_project.values():
        for i, hours in enumerate(weekly):
            week_totals[i] += hours

    range_total = sum(week_totals)
    projects = []
    for project_id, weekly in hours_by_project.items():
        rounded = [round(hours, 1) for hours in weekly]
        range_hours = round(sum(weekly), 1)
        projects.append({
            'project_id': project_id,
            'client_name': meta[project_id]['client_name'],
            'project_name': meta[project_id]['project_name'],
            'range_hours': range_hours,
            'range_percent': round((range_hours / range_total) * 100, 1) if range_total > 0 else 0.0,
            'weekly_hours': rounded,
            'weekly_avg': round(sum(rounded) / len(rounded), 1) if rounded else 0.0,
        })
    projects.sort(key=lambda row: (-row['range_hours'], row['project_name'].lower()))
    return {
        'range': range_key,
        'range_label': label,
        'weeks': [week.isoformat() for week in weeks],
        'week_totals': [round(total, 1) for total in week_totals],
        'range_total_hours': round(range_total, 1),
        'projects': projects,
    }


@app.route('/api/time_grid/week')
def api_time_grid_week():
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401

    week_start = normalize_week_start(request.args.get('week'))
    week_end = week_start + timedelta(days=6)
    view_user_id = _resolve_time_grid_view_user_id()
    logs = _week_logs_for_user(view_user_id, week_start)

    locked_cells, other_by_day, _occupied = build_week_grid_state(logs, week_start)
    week_total_hours = round(sum(float(log.hours or 0) for log in logs), 1)
    project_breakdown, _last_week_total_hours = compute_week_project_breakdown(
        logs, view_user_id, week_start
    )

    return jsonify({
        'week_start': week_start.isoformat(),
        'week_end': week_end.isoformat(),
        'week_total_hours': week_total_hours,
        'day_totals': compute_day_totals_for_week(logs, week_start),
        'cells': locked_cells,
        'other_by_day': [other_by_day[i] for i in range(7)],
        'project_breakdown': project_breakdown,
        'user_id': view_user_id,
    })


@app.route('/time-machine')
def time_machine_redirect():
    return redirect(url_for('weekly_trends'))


@app.route('/weekly-trends')
def weekly_trends():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    current_user_id = session['user_id']
    admin_users = _time_view_admin_users(current_user_id)
    raw_user = request.args.get('user', '')
    if raw_user == 'all':
        selected_user_id = 'all'
    else:
        selected_user_id = request.args.get('user', type=int) or current_user_id
        if not any(user.id == selected_user_id for user in admin_users):
            selected_user_id = current_user_id

    range_key = request.args.get('range', '30d')
    if range_key not in TIME_MACHINE_RANGES:
        range_key = '30d'

    return render_template(
        'weekly_trends.html',
        admin_users=admin_users,
        current_user_id=current_user_id,
        selected_user_id=selected_user_id,
        range_key=range_key,
        range_options=[
            {'key': key, 'label': label}
            for key, (label, _days) in TIME_MACHINE_RANGES.items()
        ],
    )


SITE_PAGEVIEW_RETENTION_DAYS = 90
SITE_SLUG_RE = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
SITE_SESSION_RE = re.compile(r'^[A-Za-z0-9_-]{8,64}$')
SITE_BOT_RE = re.compile(
    r'bot|crawl|spider|slurp|preview|wget|curl|python-requests|headless|scrapy|httpclient',
    re.I,
)
_site_rate_hits = {}
_site_prune_at = 0


def _normalize_origin(value):
    parsed = urlparse((value or '').strip())
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        return ''
    host = parsed.hostname.lower()
    if parsed.port and not (
        (parsed.scheme == 'https' and parsed.port == 443)
        or (parsed.scheme == 'http' and parsed.port == 80)
    ):
        host = f'{host}:{parsed.port}'
    return f'{parsed.scheme}://{host}'


def _normalize_path_prefix(value):
    raw = (value or '/').strip()
    if not raw.startswith('/'):
        raw = '/' + raw
    raw = raw.split('?', 1)[0].split('#', 1)[0]
    if len(raw) > 1:
        raw = raw.rstrip('/')
    if not raw.startswith('/') or '//' in raw or len(raw) > 255:
        return ''
    return raw


def _path_has_prefix(path, prefix):
    prefix = prefix or '/'
    if prefix == '/':
        return path.startswith('/')
    return path == prefix or path.startswith(prefix + '/')


def _clean_collect_path(raw):
    text = (raw or '').strip()
    if '://' in text:
        text = urlparse(text).path or '/'
    text = text.split('?', 1)[0].split('#', 1)[0]
    if not text.startswith('/'):
        text = '/' + text
    return text[:500]


def _referrer_host(raw, site_origin):
    host = (urlparse(raw or '').hostname or '').lower()
    site_host = (urlparse(site_origin).hostname or '').lower()
    if not host or host == site_host:
        return ''
    return host[:255]


def _slugify_site_name(name):
    slug = re.sub(r'[^a-z0-9]+', '-', (name or '').lower()).strip('-')
    return slug[:80]


def _collect_request_origin():
    origin = _normalize_origin(request.headers.get('Origin'))
    if origin:
        return origin
    return _normalize_origin(request.headers.get('Referer'))


def _collect_response(status, allow_origin=None):
    response = make_response('', status)
    response.headers['Cache-Control'] = 'no-store'
    if allow_origin:
        response.headers['Access-Control-Allow-Origin'] = allow_origin
        response.headers['Access-Control-Allow-Methods'] = 'POST, OPTIONS'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
        response.headers['Vary'] = 'Origin'
    return response


def _client_rate_key():
    raw = (request.remote_addr or 'unknown').encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def _rate_allow(key, limit, window=60):
    now = time.time()
    hits = [stamp for stamp in _site_rate_hits.get(key, []) if now - stamp < window]
    if len(hits) >= limit:
        _site_rate_hits[key] = hits
        return False
    hits.append(now)
    _site_rate_hits[key] = hits
    if len(_site_rate_hits) > 5000:
        stale = [name for name, stamps in _site_rate_hits.items() if not stamps or now - stamps[-1] >= window]
        for name in stale:
            _site_rate_hits.pop(name, None)
    return True


def _prune_site_pageviews():
    global _site_prune_at
    now = time.time()
    if now - _site_prune_at < 3600:
        return
    _site_prune_at = now
    cutoff = get_current_time() - timedelta(days=SITE_PAGEVIEW_RETENTION_DAYS)
    SitePageview.query.filter(SitePageview.created_at < cutoff).delete(synchronize_session=False)
    db.session.commit()


def _site_owns_path(site, path):
    if not _path_has_prefix(path, site.path_prefix):
        return False
    site_len = len(site.path_prefix or '/')
    siblings = Site.query.filter(
        Site.origin == site.origin,
        Site.id != site.id,
        Site.is_active.is_(True),
    ).all()
    for other in siblings:
        other_prefix = other.path_prefix or '/'
        if _path_has_prefix(path, other_prefix) and len(other_prefix) > site_len:
            return False
    return True


def _increment_counter(model, filters, field):
    row = model.query.filter_by(**filters).first()
    if row is None:
        row = model(**filters)
        setattr(row, field, 1)
        db.session.add(row)
        return row
    setattr(row, field, (getattr(row, field) or 0) + 1)
    return row


def _record_site_pageview(site, path, referrer_host, session_id):
    day = get_current_time().date()
    start = TIMEZONE.localize(datetime.combine(day, datetime.min.time()))
    seen = SitePageview.query.filter(
        SitePageview.site_id == site.id,
        SitePageview.session_id == session_id,
        SitePageview.created_at >= start,
        SitePageview.created_at < start + timedelta(days=1),
    ).first() is not None

    db.session.add(SitePageview(
        site_id=site.id,
        path=path,
        referrer_host=referrer_host,
        session_id=session_id,
    ))
    daily = SiteDaily.query.filter_by(site_id=site.id, day=day).first()
    if daily is None:
        daily = SiteDaily(site_id=site.id, day=day, views=0, sessions=0)
        db.session.add(daily)
    daily.views += 1
    if not seen:
        daily.sessions += 1
    _increment_counter(SiteDailyPage, {'site_id': site.id, 'day': day, 'path': path}, 'views')
    if referrer_host:
        _increment_counter(
            SiteDailyReferrer,
            {'site_id': site.id, 'day': day, 'referrer_host': referrer_host},
            'views',
        )
    db.session.commit()


@app.route('/track.js')
def track_js():
    response = send_file(
        os.path.join(app.root_path, 'static', 'js', 'track.js'),
        mimetype='application/javascript',
        max_age=3600,
    )
    return response


@app.route('/api/collect', methods=['POST', 'OPTIONS'])
def api_collect():
    origin = _collect_request_origin()
    if request.method == 'OPTIONS':
        if origin and Site.query.filter_by(origin=origin, is_active=True).first():
            return _collect_response(204, origin)
        return _collect_response(204)

    if request.content_length and request.content_length > 4096:
        return _collect_response(413)

    payload = request.get_json(force=True, silent=True) or {}
    if not isinstance(payload, dict):
        return _collect_response(400)

    slug = (payload.get('site') or '').strip().lower()
    site = Site.query.filter_by(slug=slug, is_active=True).first()
    if not site:
        return _collect_response(404)
    if origin != site.origin:
        return _collect_response(403)

    user_agent = request.headers.get('User-Agent', '')
    if not user_agent or SITE_BOT_RE.search(user_agent):
        return _collect_response(204, site.origin)

    path = _clean_collect_path(payload.get('path'))
    session_id = (payload.get('session') or '').strip()
    if not SITE_SESSION_RE.match(session_id) or not _site_owns_path(site, path):
        return _collect_response(400, site.origin)

    client_key = _client_rate_key()
    if (
        not _rate_allow(f'site-session:{site.id}:{session_id}', 30)
        or not _rate_allow(f'site-client:{site.id}:{client_key}', 120)
        or not _rate_allow(f'site:{site.id}', 300)
    ):
        return _collect_response(429, site.origin)

    try:
        _prune_site_pageviews()
        _record_site_pageview(site, path, _referrer_host(payload.get('referrer'), site.origin), session_id)
    except IntegrityError:
        db.session.rollback()
        try:
            _record_site_pageview(site, path, _referrer_host(payload.get('referrer'), site.origin), session_id)
        except IntegrityError:
            db.session.rollback()
            return _collect_response(204, site.origin)
    return _collect_response(204, site.origin)


def _require_user():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    return None


def _shift_month(year, month, delta):
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


def _site_window(range_key):
    today = get_current_time().date()
    if range_key == 'week':
        this_monday = today - timedelta(days=today.weekday())
        start = this_monday - timedelta(weeks=11)
        points = [start + timedelta(days=7 * i) for i in range(12)]
        return start, today, points, 'week'
    if range_key == 'month':
        year, month = _shift_month(today.year, today.month, -11)
        start = date(year, month, 1)
        points = []
        cursor_year, cursor_month = year, month
        for _ in range(12):
            points.append(date(cursor_year, cursor_month, 1))
            cursor_year, cursor_month = _shift_month(cursor_year, cursor_month, 1)
        return start, today, points, 'month'
    start = today - timedelta(days=29)
    points = [start + timedelta(days=i) for i in range(30)]
    return start, today, points, 'day'


def _bucket_day(day, grain):
    if grain == 'week':
        return day - timedelta(days=day.weekday())
    if grain == 'month':
        return date(day.year, day.month, 1)
    return day


def _bucket_label(day, grain):
    if grain == 'month':
        return day.strftime('%b %Y')
    return f'{day.month}/{day.day}'


DEFAULT_SITE_ORIGIN = 'https://neurotech-hub.github.io'


def _site_form_values(form, site=None):
    name = (form.get('name') or '').strip()
    slug = (form.get('slug') or '').strip().lower() or _slugify_site_name(name)
    origin_raw = (form.get('origin') or '').strip()
    if not origin_raw and site is None and request.method != 'POST':
        origin_raw = DEFAULT_SITE_ORIGIN
    origin = _normalize_origin(origin_raw)
    path_prefix = _normalize_path_prefix(form.get('path_prefix') or '/')
    is_active = form.get('is_active') == 'on' if form else True
    if site is None and 'is_active' not in form and request.method == 'GET':
        is_active = True
    return {
        'name': name,
        'slug': slug,
        'origin': origin_raw,
        'normalized_origin': origin,
        'path_prefix': path_prefix,
        'is_active': is_active if request.method == 'POST' else (site.is_active if site else True),
    }


def _validate_site_form(values, site=None):
    if not values['name']:
        return 'Name is required.'
    if not values['slug'] or not SITE_SLUG_RE.match(values['slug']):
        return 'Slug must use lowercase letters, numbers, and hyphens.'
    if not values['normalized_origin']:
        return 'Origin must be a scheme and host, such as https://example.github.io.'
    if not values['path_prefix']:
        return 'Path prefix must start with /.'
    existing = Site.query.filter_by(slug=values['slug']).first()
    if existing and (site is None or existing.id != site.id):
        return 'That slug is already in use.'
    return None


def _apply_site_form(site, values):
    site.name = values['name']
    site.slug = values['slug']
    site.origin = values['normalized_origin']
    site.path_prefix = values['path_prefix']
    site.is_active = values['is_active']


@app.route('/sites')
def sites():
    auth_error = _require_user()
    if auth_error:
        return auth_error

    today = get_current_time().date()
    list_start = today - timedelta(days=29)
    site_rows = Site.query.order_by(Site.name.asc()).all()
    totals = {
        site_id: {'views': int(views or 0), 'sessions': int(sessions or 0)}
        for site_id, views, sessions in db.session.query(
            SiteDaily.site_id,
            func.sum(SiteDaily.views),
            func.sum(SiteDaily.sessions),
        ).filter(SiteDaily.day >= list_start).group_by(SiteDaily.site_id)
    }
    last_seen = dict(
        db.session.query(SitePageview.site_id, func.max(SitePageview.created_at)).group_by(SitePageview.site_id)
    )
    rows = []
    for site in site_rows:
        stats = totals.get(site.id, {'views': 0, 'sessions': 0})
        rows.append({
            'site': site,
            'views': stats['views'],
            'sessions': stats['sessions'],
            'last_seen': last_seen.get(site.id),
        })

    range_key = request.args.get('range', 'day')
    if range_key not in ('day', 'week', 'month'):
        range_key = 'day'
    start, today, points, grain = _site_window(range_key)
    views_by_site = {
        site.id: {point: 0 for point in points}
        for site in site_rows
    }
    sessions_in_range = 0
    for row in SiteDaily.query.filter(SiteDaily.day >= start, SiteDaily.day <= today):
        bucket = _bucket_day(row.day, grain)
        sessions_in_range += row.sessions
        site_buckets = views_by_site.get(row.site_id)
        if site_buckets is not None and bucket in site_buckets:
            site_buckets[bucket] += row.views
    views_today = db.session.query(func.coalesce(func.sum(SiteDaily.views), 0)).filter(
        SiteDaily.day == today
    ).scalar() or 0
    last_activity = db.session.query(func.max(SitePageview.created_at)).scalar()
    chart_series = [
        {
            'name': site.name,
            'data': [views_by_site[site.id][point] for point in points],
        }
        for site in site_rows
    ]
    return render_template(
        'sites.html',
        rows=rows,
        range_key=range_key,
        range_labels={'day': 'Daily', 'week': 'Weekly', 'month': 'Monthly'},
        views_today=int(views_today),
        views_in_range=sum(sum(buckets.values()) for buckets in views_by_site.values()),
        sessions_in_range=sessions_in_range,
        last_seen=last_activity,
        chart_labels=[_bucket_label(point, grain) for point in points],
        chart_series=chart_series,
    )


@app.route('/sites/new', methods=['GET', 'POST'])
def site_new():
    auth_error = _require_user()
    if auth_error:
        return auth_error

    values = _site_form_values(request.form)
    if request.method == 'POST':
        error = _validate_site_form(values)
        if error:
            flash(error, 'error')
        else:
            site = Site(is_active=True)
            _apply_site_form(site, values)
            db.session.add(site)
            db.session.commit()
            flash('Site added.', 'success')
            return redirect(url_for('site_detail', slug=site.slug))
    return render_template('site_form.html', site=None, values=values)


@app.route('/sites/<slug>/edit', methods=['GET', 'POST'])
def site_edit(slug):
    auth_error = _require_user()
    if auth_error:
        return auth_error

    site = Site.query.filter_by(slug=slug).first_or_404()
    values = _site_form_values(request.form, site) if request.method == 'POST' else {
        'name': site.name,
        'slug': site.slug,
        'origin': site.origin,
        'path_prefix': site.path_prefix,
        'is_active': site.is_active,
        'normalized_origin': site.origin,
    }
    if request.method == 'POST':
        error = _validate_site_form(values, site)
        if error:
            flash(error, 'error')
        else:
            _apply_site_form(site, values)
            db.session.commit()
            flash('Site updated.', 'success')
            return redirect(url_for('site_detail', slug=site.slug))
    has_history = site.pageviews.first() is not None or site.daily_stats.first() is not None
    return render_template('site_form.html', site=site, values=values, has_history=has_history)


@app.route('/sites/<slug>/delete', methods=['POST'])
def site_delete(slug):
    auth_error = _require_user()
    if auth_error:
        return auth_error

    site = Site.query.filter_by(slug=slug).first_or_404()
    if site.pageviews.first() is not None or site.daily_stats.first() is not None:
        site.is_active = False
        db.session.commit()
        flash('This site has analytics history, so it was deactivated.', 'success')
        return redirect(url_for('site_detail', slug=site.slug))
    db.session.delete(site)
    db.session.commit()
    flash('Site deleted.', 'success')
    return redirect(url_for('sites'))


@app.route('/sites/<slug>')
def site_detail(slug):
    auth_error = _require_user()
    if auth_error:
        return auth_error

    site = Site.query.filter_by(slug=slug).first_or_404()
    range_key = request.args.get('range', 'day')
    if range_key not in ('day', 'week', 'month'):
        range_key = 'day'
    start, today, points, grain = _site_window(range_key)
    daily_rows = SiteDaily.query.filter(
        SiteDaily.site_id == site.id,
        SiteDaily.day >= start,
        SiteDaily.day <= today,
    ).all()
    views_by_bucket = {point: 0 for point in points}
    sessions_by_bucket = {point: 0 for point in points}
    for row in daily_rows:
        bucket = _bucket_day(row.day, grain)
        if bucket in views_by_bucket:
            views_by_bucket[bucket] += row.views
            sessions_by_bucket[bucket] += row.sessions

    today_row = SiteDaily.query.filter_by(site_id=site.id, day=today).first()
    top_pages = db.session.query(
        SiteDailyPage.path,
        func.sum(SiteDailyPage.views),
    ).filter(
        SiteDailyPage.site_id == site.id,
        SiteDailyPage.day >= start,
        SiteDailyPage.day <= today,
    ).group_by(SiteDailyPage.path).order_by(func.sum(SiteDailyPage.views).desc()).limit(15).all()
    top_referrers = db.session.query(
        SiteDailyReferrer.referrer_host,
        func.sum(SiteDailyReferrer.views),
    ).filter(
        SiteDailyReferrer.site_id == site.id,
        SiteDailyReferrer.day >= start,
        SiteDailyReferrer.day <= today,
        SiteDailyReferrer.referrer_host != '',
    ).group_by(SiteDailyReferrer.referrer_host).order_by(func.sum(SiteDailyReferrer.views).desc()).limit(15).all()

    start_dt = TIMEZONE.localize(datetime.combine(start, datetime.min.time()))
    history = SitePageview.query.filter(
        SitePageview.site_id == site.id,
        SitePageview.created_at >= start_dt,
    ).order_by(SitePageview.created_at.desc()).limit(100).all()
    last_seen = db.session.query(func.max(SitePageview.created_at)).filter(
        SitePageview.site_id == site.id
    ).scalar()
    track_src = request.url_root.rstrip('/') + url_for('track_js')
    embed_snippet = f'<script async src="{track_src}" data-site="{site.slug}"></script>'
    range_labels = {'day': 'Daily', 'week': 'Weekly', 'month': 'Monthly'}
    return render_template(
        'site_detail.html',
        site=site,
        range_key=range_key,
        range_labels=range_labels,
        views_today=today_row.views if today_row else 0,
        views_in_range=sum(views_by_bucket.values()),
        sessions_in_range=sum(sessions_by_bucket.values()),
        last_seen=last_seen,
        chart_labels=[_bucket_label(point, grain) for point in points],
        chart_views=[views_by_bucket[point] for point in points],
        chart_sessions=[sessions_by_bucket[point] for point in points],
        top_pages=top_pages,
        top_referrers=top_referrers,
        history=history,
        embed_snippet=embed_snippet,
    )


@app.route('/api/time_machine')
def api_time_machine():
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401

    requested = request.args.get('user', '')
    if requested == 'all':
        user_ids = [user.id for user in _time_view_admin_users(session['user_id'])]
        payload = compute_time_machine(None, request.args.get('range', '30d'), user_ids=user_ids)
        payload['user_id'] = 'all'
        return jsonify(payload)

    view_user_id = _resolve_time_grid_view_user_id()
    payload = compute_time_machine(view_user_id, request.args.get('range', '30d'))
    payload['user_id'] = view_user_id
    return jsonify(payload)


@app.route('/api/time_grid/submit', methods=['POST'])
def api_time_grid_submit():
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401

    data = request.get_json(silent=True) or {}
    project_id = data.get('project_id')
    slots = data.get('slots') or []
    notes = (data.get('notes') or '').strip()

    if not project_id:
        return jsonify({'error': 'Project is required'}), 400
    if not notes:
        return jsonify({'error': 'Notes are required'}), 400
    if not slots:
        return jsonify({'error': 'Select at least one hour block'}), 400

    project = db.session.get(Project, int(project_id))
    if not project:
        return jsonify({'error': 'Project not found'}), 404

    try:
        first_date = datetime.strptime(slots[0]['date'], '%Y-%m-%d').date()
    except (ValueError, KeyError, TypeError):
        return jsonify({'error': 'Invalid slot date'}), 400

    week_start = first_date - timedelta(days=first_date.weekday())
    week_end = week_start + timedelta(days=6)

    seen_slots = set()
    for slot in slots:
        try:
            date_str = slot['date']
            hour = int(slot['hour'])
            slot_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except (ValueError, KeyError, TypeError):
            return jsonify({'error': 'Invalid slot'}), 400
        if slot_date < week_start or slot_date > week_end:
            return jsonify({'error': 'All slots must fall within the displayed week'}), 400
        if hour < TIME_GRID_HOUR_START or hour > TIME_GRID_HOUR_END:
            return jsonify({'error': 'Invalid hour slot'}), 400
        key = (date_str, hour)
        if key in seen_slots:
            continue
        seen_slots.add(key)

    if not seen_slots:
        return jsonify({'error': 'Select at least one hour block'}), 400

    existing_logs = _week_logs_for_user(session['user_id'], week_start)
    _locked, _other, occupied = build_week_grid_state(existing_logs, week_start)
    for date_str, hour in seen_slots:
        if (date_str, hour) in occupied:
            return jsonify({'error': f'Hour already logged: {date_str} {hour}:00'}), 409

    ranges = merge_slots_into_ranges([{'date': d, 'hour': h} for d, h in seen_slots])
    created_count = 0
    hours_logged = 0.0

    for slot_range in ranges:
        log_datetime = slot_datetime_chicago(slot_range['date'], slot_range['start_hour'])
        log = Log(
            is_touch=False,
            hours=float(slot_range['hours']),
            notes=notes,
            user_id=session['user_id'],
            project_id=int(project_id),
            created_at=log_datetime,
        )
        db.session.add(log)
        db.session.flush()

        activity_log = ActivityLog.log_activity(
            user_id=session['user_id'],
            activity_type='time_logged',
            entity_type='log',
            entity_id=log.id,
            new_value={
                'is_touch': False,
                'hours': log.hours,
                'fixed_cost': None,
                'project_id': log.project_id,
            },
        )
        activity_log.created_at = log_datetime
        created_count += 1
        hours_logged += float(slot_range['hours'])

    db.session.commit()

    refreshed_logs = _week_logs_for_user(session['user_id'], week_start)
    week_total_hours = round(sum(float(log.hours or 0) for log in refreshed_logs), 1)

    return jsonify({
        'success': True,
        'created_count': created_count,
        'hours_logged': round(hours_logged, 1),
        'week_total_hours': week_total_hours,
    })


# LOGGING ROUTES
@app.route('/add_touch_log', methods=['POST'])
def add_touch_log():
    if 'user_id' not in session:
        return {'success': False, 'error': 'Not logged in'}, 401
    
    project_id = request.json.get('project_id')
    
    if not project_id:
        return {'success': False, 'error': 'Project ID required'}, 400
    
    # Verify project exists (allow any project including archived)
    project = Project.query.filter(Project.id == int(project_id)).first()
    if not project:
        return {'success': False, 'error': 'Project not found'}, 404
    
    # Create touch log with 20 minutes (0.333 hours)
    log = Log(
        is_touch=True,
        hours=0.333,  # 20 minutes
        user_id=session['user_id'],
        project_id=int(project_id)
    )
    
    db.session.add(log)
    db.session.commit()
    
    # Log touch activity
    ActivityLog.log_activity(
        user_id=session['user_id'],
        activity_type='time_logged',
        entity_type='log',
        entity_id=log.id,
        new_value={
            'is_touch': log.is_touch,
            'hours': log.hours,
            'project_id': log.project_id
        }
    )
    
    db.session.commit()
    
    return {'success': True, 'message': f'Touch logged for {project.name}'}

@app.route('/add_time_log', methods=['POST'])
def add_time_log():
    if 'user_id' not in session:
        return {'success': False, 'error': 'Not logged in'}, 401
    
    project_id = request.form.get('project_id')
    hours = request.form.get('hours')
    fixed_cost = request.form.get('fixed_cost')
    notes = request.form.get('notes', '').strip()
    log_datetime_str = request.form.get('log_datetime', '').strip()
    
    if not project_id:
        flash('Project is required', 'error')
        return redirect(request.referrer or url_for('dashboard'))
    
    if not notes:
        flash('Notes are required for time logs', 'error')
        return redirect(request.referrer or url_for('dashboard'))
    
    # Verify project exists (allow any project including archived)
    project = Project.query.filter(Project.id == int(project_id)).first()
    if not project:
        flash('Project not found', 'error')
        return redirect(request.referrer or url_for('dashboard'))
    
    # Parse custom datetime if provided
    log_datetime = None
    if log_datetime_str:
        try:
            # Parse the datetime-local format (YYYY-MM-DDTHH:MM)
            from datetime import datetime
            log_datetime = datetime.strptime(log_datetime_str, '%Y-%m-%dT%H:%M')
            # Localize to the application timezone
            log_datetime = TIMEZONE.localize(log_datetime)
        except ValueError:
            flash('Invalid date/time format', 'error')
            return redirect(request.referrer or url_for('dashboard'))
    
    # Create time log
    log = Log(
        is_touch=False,
        hours=float(hours) if hours else None,
        fixed_cost=float(fixed_cost) if fixed_cost else None,
        notes=notes,
        user_id=session['user_id'],
        project_id=int(project_id)
    )
    
    # Override created_at if custom datetime provided
    if log_datetime:
        log.created_at = log_datetime
    
    db.session.add(log)
    db.session.commit()
    
    # Log time logging activity with the same datetime
    activity_log = ActivityLog.log_activity(
        user_id=session['user_id'],
        activity_type='time_logged',
        entity_type='log',
        entity_id=log.id,
        new_value={
            'is_touch': log.is_touch,
            'hours': log.hours,
            'fixed_cost': float(log.fixed_cost) if log.fixed_cost else None,
            'project_id': log.project_id
        }
    )
    
    # Override ActivityLog created_at to match the log entry
    if log_datetime:
        activity_log.created_at = log_datetime
    
    db.session.commit()
    
    flash(f'Time logged for {project.name}', 'success')
    return redirect(request.referrer or url_for('dashboard'))

# PINNING AND FLAGGING ROUTES
@app.route('/project/<int:project_id>/pin', methods=['POST'])
def pin_project(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Check if already pinned
    existing_pin = UserProjectPin.query.filter_by(
        user_id=session['user_id'], 
        project_id=project_id
    ).first()
    
    if not existing_pin:
        pin = UserProjectPin(user_id=session['user_id'], project_id=project_id)
        db.session.add(pin)
        db.session.commit()
    
    return redirect(request.referrer or url_for('project_detail', project_id=project_id))

@app.route('/project/<int:project_id>/unpin', methods=['POST'])
def unpin_project(project_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    pin = UserProjectPin.query.filter_by(
        user_id=session['user_id'], 
        project_id=project_id
    ).first()
    
    if pin:
        db.session.delete(pin)
        db.session.commit()
    
    return redirect(request.referrer or url_for('project_detail', project_id=project_id))

@app.route('/task/<int:task_id>/flag', methods=['POST'])
def flag_task(task_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Check if already flagged
    existing_flag = UserTaskFlag.query.filter_by(
        user_id=session['user_id'], 
        task_id=task_id
    ).first()
    
    if not existing_flag:
        flag = UserTaskFlag(user_id=session['user_id'], task_id=task_id)
        db.session.add(flag)
        db.session.commit()
    
    return redirect(request.referrer or url_for('task_detail', task_id=task_id))

@app.route('/task/<int:task_id>/unflag', methods=['POST'])
def unflag_task(task_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    flag = UserTaskFlag.query.filter_by(
        user_id=session['user_id'], 
        task_id=task_id
    ).first()
    
    if flag:
        db.session.delete(flag)
        db.session.commit()
    
    return redirect(request.referrer or url_for('task_detail', task_id=task_id))

@app.route('/profile')
def profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user = User.query.get_or_404(session['user_id'])
    
    # Get current date and time periods
    from datetime import datetime, timedelta
    import pytz
    
    central = pytz.timezone('America/Chicago')
    now = datetime.now(central)
    
    # Calculate time periods
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today_end = today_start + timedelta(days=1)
    
    # This week: Monday to Sunday
    days_since_monday = now.weekday()
    week_start = today_start - timedelta(days=days_since_monday)
    week_end = week_start + timedelta(days=7)
    
    # Last 30 days: 30 days ago to now
    thirty_days_ago = now - timedelta(days=30)
    thirty_days_start = thirty_days_ago.replace(hour=0, minute=0, second=0, microsecond=0)
    
    # Convert to UTC for database queries
    today_start_utc = today_start.astimezone(pytz.UTC)
    today_end_utc = today_end.astimezone(pytz.UTC)
    week_start_utc = week_start.astimezone(pytz.UTC)
    week_end_utc = week_end.astimezone(pytz.UTC)
    thirty_days_start_utc = thirty_days_start.astimezone(pytz.UTC)
    now_utc = now.astimezone(pytz.UTC)
    
    # Calculate analytics for each time period
    analytics_data = {}
    
    for period_name, start_utc, end_utc in [
        ('today', today_start_utc, today_end_utc),
        ('this_week', week_start_utc, week_end_utc),
        ('last_30_days', thirty_days_start_utc, now_utc)
    ]:
        # Hours logged
        hours_logged = db.session.query(db.func.coalesce(db.func.sum(Log.hours), 0)).filter(
            Log.user_id == user.id,
            Log.created_at >= start_utc,
            Log.created_at < end_utc,
            Log.hours.isnot(None)
        ).scalar() or 0
        
        # Tasks created
        tasks_created = Task.query.filter(
            Task.created_by == user.id,
            Task.created_at >= start_utc,
            Task.created_at < end_utc
        ).count()
        
        # Tasks completed
        tasks_completed = Task.query.filter(
            Task.completed_by_user_id == user.id,
            Task.completed_on >= start_utc,
            Task.completed_on < end_utc
        ).count()
        
        # Projects worked on (unique projects from logs and tasks)
        # Get project IDs from logs
        log_project_ids = db.session.query(Log.project_id).filter(
            Log.user_id == user.id,
            Log.created_at >= start_utc,
            Log.created_at < end_utc,
            Log.project_id.isnot(None)
        ).distinct().all()
        
        # Get project IDs from tasks
        task_project_ids = db.session.query(Task.project_id).filter(
            db.or_(
                db.and_(Task.created_by == user.id, Task.created_at >= start_utc, Task.created_at < end_utc),
                db.and_(Task.completed_by_user_id == user.id, Task.completed_on >= start_utc, Task.completed_on < end_utc)
            ),
            Task.project_id.isnot(None)
        ).distinct().all()
        
        # Combine and count unique project IDs
        all_project_ids = set()
        for row in log_project_ids:
            if row[0] is not None:
                all_project_ids.add(row[0])
        for row in task_project_ids:
            if row[0] is not None:
                all_project_ids.add(row[0])
        
        projects_worked_on = len(all_project_ids)
        
        analytics_data[period_name] = {
            'hours_logged': hours_logged,
            'tasks_created': tasks_created,
            'tasks_completed': tasks_completed,
            'projects_worked_on': projects_worked_on
        }
    
    # Calculate statistical averages for business days and weekends (last 30 days only)
    # Get logs from the last 30 days only
    thirty_days_ago_utc = thirty_days_start_utc
    
    # Calculate total hours for last 30 days
    total_hours = db.session.query(db.func.coalesce(db.func.sum(Log.hours), 0)).filter(
        Log.user_id == user.id,
        Log.hours.isnot(None),
        Log.created_at >= thirty_days_ago_utc
    ).scalar() or 0
    
    # Get all log entries for the user from last 30 days
    all_logs = Log.query.filter(
        Log.user_id == user.id,
        Log.hours.isnot(None),
        Log.created_at >= thirty_days_ago_utc
    ).all()
    
    # Group by date and separate business days from weekends
    business_daily_hours = {}
    weekend_daily_hours = {}
    business_days_count = 0
    weekend_days_count = 0
    
    for log in all_logs:
        # Convert UTC to Central time
        log_date_central = log.created_at.astimezone(central)
        log_date = log_date_central.date()
        weekday = log_date_central.weekday()  # Monday=0, Sunday=6
        
        if weekday < 5:  # Monday-Friday (business days)
            if log_date not in business_daily_hours:
                business_daily_hours[log_date] = 0
                business_days_count += 1
            business_daily_hours[log_date] += log.hours or 0
        else:  # Saturday-Sunday (weekends)
            if log_date not in weekend_daily_hours:
                weekend_daily_hours[log_date] = 0
                weekend_days_count += 1
            weekend_daily_hours[log_date] += log.hours or 0
    
    # Calculate business day averages
    business_hours_total = sum(business_daily_hours.values())
    avg_hours_per_day = business_hours_total / max(1, business_days_count)
    
    # Calculate weekend day averages
    weekend_hours_total = sum(weekend_daily_hours.values())
    avg_hours_weekend_day = weekend_hours_total / max(1, weekend_days_count)
    
    # Calculate weekly averages (for last 30 days = ~4.3 weeks)
    weeks_in_30_days = 30 / 7
    avg_hours_per_week = total_hours / max(1, weeks_in_30_days)
    
    # Calculate weekend weekly average (weekends only)
    avg_hours_weekend_week = weekend_hours_total / max(1, weeks_in_30_days)
    
    # Calculate standard deviations
    business_hours_list = [hours for hours in business_daily_hours.values() if hours > 0]
    weekend_hours_list = [hours for hours in weekend_daily_hours.values() if hours > 0]
    
    import statistics
    std_dev_daily = statistics.stdev(business_hours_list) if len(business_hours_list) > 1 else 0
    std_dev_weekly = std_dev_daily * 5  # 5 business days per week
    
    stats = {
        'avg_hours_per_day': avg_hours_per_day,
        'avg_hours_weekend_day': avg_hours_weekend_day,
        'avg_hours_per_week': avg_hours_per_week,
        'avg_hours_weekend_week': avg_hours_weekend_week,
        'std_dev_daily': std_dev_daily,
        'std_dev_weekly': std_dev_weekly
    }
    
    return render_template('profile.html', user=user, analytics=analytics_data, stats=stats)

@app.route('/edit_profile', methods=['POST'])
def edit_profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user = User.query.get_or_404(session['user_id'])
    
    first_name = request.form.get('first_name', '').strip()
    last_name = request.form.get('last_name', '').strip()
    
    # Validation: first name is required
    if not first_name:
        flash('First name is required', 'error')
        return redirect(url_for('profile'))
    
    user.first_name = first_name
    user.set_last_name(last_name)
    
    db.session.commit()
    
    # Update session with new full name
    session['user_name'] = user.full_name
    
    flash('Profile updated successfully', 'success')
    return redirect(url_for('profile'))

@app.route('/funding/<int:membership_id>/add', methods=['POST'])
def add_funding(membership_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    membership = Membership.query.get_or_404(membership_id)
    
    amount = request.form.get('amount', type=float)
    start_date_str = request.form.get('start_date', '').strip()
    end_date_str = request.form.get('end_date', '').strip()
    scope = request.form.get('scope', '').strip()
    payout = request.form.get('payout', 'monthly')
    if payout not in ('monthly', 'upfront', 'exclude'):
        payout = 'monthly'
    time_budget = request.form.get('time_budget', type=int)
    dollar_budget = request.form.get('dollar_budget', type=float)
    
    if amount is None:
        flash('Amount is required (0 is allowed).', 'warning')
        return redirect(url_for('membership_detail', membership_id=membership_id))
    if not start_date_str or not end_date_str:
        flash('Start date and end date are required.', 'warning')
        return redirect(url_for('membership_detail', membership_id=membership_id))

    try:
        start_date = TIMEZONE.localize(datetime.strptime(start_date_str, '%Y-%m-%d'))
        end_date = TIMEZONE.localize(datetime.strptime(end_date_str, '%Y-%m-%d'))
    except ValueError:
        flash('Invalid date format for funding entry.', 'warning')
        return redirect(url_for('membership_detail', membership_id=membership_id))

    if end_date < start_date:
        flash('End date must be on or after start date.', 'warning')
        return redirect(url_for('membership_detail', membership_id=membership_id))
    
    funding = MembershipFunding(
        membership_id=membership_id,
        amount=amount,
        start_date=start_date,
        end_date=end_date,
        scope=scope,
        payout=payout,
        time_budget=time_budget,
        dollar_budget=dollar_budget
    )
    db.session.add(funding)
    db.session.commit()
    
    # Log membership funding activity
    ActivityLog.log_activity(
        user_id=session['user_id'],
        activity_type='membership_funding_added',
        entity_type='membership_funding',
        entity_id=funding.id,
        new_value={
            'membership_id': funding.membership_id,
            'amount': funding.amount,
            'time_budget': funding.time_budget,
            'dollar_budget': funding.dollar_budget
        }
    )
    
    db.session.commit()
    
    flash('Funding entry added successfully.', 'success')
    return redirect(url_for('membership_detail', membership_id=membership_id))

@app.route('/funding/<int:funding_id>/edit', methods=['POST'])
def edit_funding(funding_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    funding = MembershipFunding.query.get_or_404(funding_id)
    
    amount = request.form.get('amount', type=float)
    start_date_str = request.form.get('start_date', '').strip()
    end_date_str = request.form.get('end_date', '').strip()
    scope = request.form.get('scope', '').strip()
    payout = request.form.get('payout', 'monthly')
    if payout not in ('monthly', 'upfront', 'exclude'):
        payout = 'monthly'
    time_budget = request.form.get('time_budget', type=int)
    dollar_budget = request.form.get('dollar_budget', type=float)
    
    if amount is None:
        flash('Amount is required (0 is allowed).', 'warning')
        return redirect(url_for('membership_detail', membership_id=funding.membership_id))
    if not start_date_str or not end_date_str:
        flash('Start date and end date are required.', 'warning')
        return redirect(url_for('membership_detail', membership_id=funding.membership_id))

    try:
        start_date = TIMEZONE.localize(datetime.strptime(start_date_str, '%Y-%m-%d'))
        end_date = TIMEZONE.localize(datetime.strptime(end_date_str, '%Y-%m-%d'))
    except ValueError:
        flash('Invalid date format for funding entry.', 'warning')
        return redirect(url_for('membership_detail', membership_id=funding.membership_id))

    if end_date < start_date:
        flash('End date must be on or after start date.', 'warning')
        return redirect(url_for('membership_detail', membership_id=funding.membership_id))
    
    funding.amount = amount
    funding.start_date = start_date
    funding.end_date = end_date
    funding.scope = scope
    funding.payout = payout
    funding.time_budget = time_budget
    funding.dollar_budget = dollar_budget
    db.session.commit()
    
    flash('Funding entry updated successfully.', 'success')
    return redirect(url_for('membership_detail', membership_id=funding.membership_id))

@app.route('/funding/<int:funding_id>/delete', methods=['POST'])
def delete_funding(funding_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    funding = MembershipFunding.query.get_or_404(funding_id)
    membership_id = funding.membership_id
    
    db.session.delete(funding)
    db.session.commit()
    
    flash('Funding entry deleted successfully.', 'success')
    return redirect(url_for('membership_detail', membership_id=membership_id))

@app.route('/api/funding/<int:funding_id>')
def get_funding(funding_id):
    if 'user_id' not in session:
        return {'error': 'Not authenticated'}, 401
    
    funding = MembershipFunding.query.get_or_404(funding_id)
    return {
        'id': funding.id,
        'amount': funding.amount,
        'start_date': funding.start_date.strftime('%Y-%m-%d') if funding.start_date else '',
        'end_date': funding.end_date.strftime('%Y-%m-%d') if funding.end_date else '',
        'scope': funding.scope,
        'payout': funding.payout or 'monthly',
        'time_budget': funding.time_budget,
        'dollar_budget': funding.dollar_budget
    }

# ADMIN ROUTES (Admin only)
@app.route('/admin')
def admin():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Check if user is admin
    if session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    users = User.query.order_by(User.first_name.asc()).all()
    equipment_list = Equipment.query.order_by(Equipment.name.asc()).all()
    project_count = Project.query.count()
    
    # Get scheduling settings (create default if doesn't exist)
    scheduling_settings = SchedulingSettings.query.first()
    if not scheduling_settings:
        scheduling_settings = SchedulingSettings()
        db.session.add(scheduling_settings)
        db.session.commit()
    
    # Get all upcoming appointments (no time limit)
    from datetime import datetime
    import pytz
    
    # Use Central Time for display, but UTC for database queries
    central = pytz.timezone('America/Chicago')
    now_central = datetime.now(central)
    
    # Convert to UTC for database query (since database stores in UTC)
    utc = pytz.timezone('UTC')
    now_utc = now_central.astimezone(utc)
    start_date_utc = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
    
    # Debug: Print query parameters
    print(f"\nDEBUG Admin Appointments Query:")
    print(f"Start date (Central): {now_central.replace(hour=0, minute=0, second=0, microsecond=0)}")
    print(f"Start date (UTC): {start_date_utc}")
    print(f"No end date limit - showing all future appointments")
    
    # First get all appointments to check what exists
    all_appointments = EquipmentAppointment.query.all()
    print(f"\nDEBUG All Appointments ({len(all_appointments)}):")
    for appt in all_appointments:
        print(f"ID: {appt.id}, User: {appt.user_id}, Equipment: {appt.equipment_id}, "
              f"Start: {appt.start_time}, Status: {appt.status}")
    
    # Now run the filtered query - show all future appointments including cancelled
    upcoming_appointments = EquipmentAppointment.query.filter(
        EquipmentAppointment.start_time >= start_date_utc
    ).order_by(EquipmentAppointment.start_time.asc()).all()
    
    print(f"\nDEBUG Filtered Appointments ({len(upcoming_appointments)}):")
    for appt in upcoming_appointments:
        print(f"ID: {appt.id}, Start: {appt.start_time}, Status: {appt.status}")
    
    # Get global blocked dates (future only)
    from datetime import date
    today = date.today()
    blocked_dates = EquipmentBlockedDate.query.filter(
        EquipmentBlockedDate.blocked_date >= today
    ).order_by(EquipmentBlockedDate.blocked_date.asc()).all()
    
    # Get global operating hours
    operating_hours = EquipmentOperatingHours.query.order_by(EquipmentOperatingHours.day_of_week.asc()).all()
    
    # Convert operating hours to JavaScript-friendly format
    operating_hours_js = {}
    for hours in operating_hours:
        operating_hours_js[hours.day_of_week] = {
            'start_time': hours.start_time.strftime('%H:%M'),
            'end_time': hours.end_time.strftime('%H:%M')
        }
    
    return render_template('admin.html', 
                         users=users, 
                         equipment_list=equipment_list, 
                         project_count=project_count,
                         scheduling_settings=scheduling_settings,
                         upcoming_appointments=upcoming_appointments,
                         blocked_dates=blocked_dates,
                         operating_hours=operating_hours,
                         operating_hours_js=operating_hours_js)

@app.route('/import_labs_projects', methods=['POST'])
def import_labs_projects():
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    if 'import_file' not in request.files:
        flash('No file uploaded', 'error')
        return redirect(url_for('admin'))
    
    file = request.files['import_file']
    if file.filename == '':
        flash('No file selected', 'error')
        return redirect(url_for('admin'))
    
    if not file.filename.endswith(('.json', '.txt')):
        flash('Invalid file type. Please upload a JSON or TXT file.', 'error')
        return redirect(url_for('admin'))
    
    try:
        content = file.read()
        data = json.loads(content)
        
        for client_data in data.get('Clients', []):
            # Check if client already exists
            client = Client.query.filter_by(name=client_data['Name']).first()
            if not client:
                client = Client(name=client_data['Name'])
                db.session.add(client)
                db.session.commit()
            
            # Add projects
            for project_name in client_data.get('Projects', []):
                # Check if project already exists for this client
                project = Project.query.filter_by(name=project_name, client_id=client.id).first()
                if not project:
                    project = Project(
                        name=project_name,
                        client_id=client.id,
                        status='Archived',
                        project_lead_id=None
                    )
                    db.session.add(project)
            
        db.session.commit()
        flash('Import completed successfully', 'success')
        
    except json.JSONDecodeError:
        flash('Invalid JSON format in uploaded file', 'error')
    except Exception as e:
        flash(f'Error during import: {str(e)}', 'error')
    
    return redirect(url_for('admin'))

@app.route('/run_import_script', methods=['POST'])
def run_import_script():
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    try:
        import import_labs
        flash('Import script executed successfully', 'success')
    except Exception as e:
        flash(f'Error running import script: {str(e)}', 'error')
    
    return redirect(url_for('admin'))

@app.route('/add_equipment', methods=['POST'])
def add_equipment():
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    name = request.form.get('name', '').strip()
    description = request.form.get('description', '').strip()
    manual = request.form.get('manual', '').strip()
    
    if not name:
        flash('Equipment name is required', 'error')
        return redirect(url_for('admin'))
    
    equipment = Equipment(
        name=name,
        description=description if description else None,
        manual=manual if manual else None,
        is_schedulable=request.form.get('is_schedulable') == 'on'
    )
    
    db.session.add(equipment)
    try:
        db.session.commit()
    except Exception as err:
        db.session.rollback()
        app.logger.exception('Failed to add equipment')
        flash(f'Could not add equipment: {err}', 'error')
        return redirect(url_for('admin'))
    flash('Equipment added successfully', 'success')
    return redirect(url_for('admin'))

@app.route('/edit_equipment/<int:equipment_id>', methods=['POST'])
def edit_equipment(equipment_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    equipment = Equipment.query.get_or_404(equipment_id)
    
    name = request.form.get('name', '').strip()
    description = request.form.get('description', '').strip()
    manual = request.form.get('manual', '').strip()
    
    if not name:
        flash('Equipment name is required', 'error')
        return redirect(url_for('admin'))
    
    equipment.name = name
    equipment.description = description if description else None
    equipment.manual = manual if manual else None
    equipment.is_schedulable = request.form.get('is_schedulable') == 'on'
    
    try:
        db.session.commit()
    except Exception as err:
        db.session.rollback()
        app.logger.exception('Failed to update equipment')
        flash(f'Could not update equipment: {err}', 'error')
        return redirect(url_for('admin'))
    flash('Equipment updated successfully', 'success')
    return redirect(url_for('admin'))

@app.route('/delete_equipment/<int:equipment_id>', methods=['POST'])
def delete_equipment(equipment_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    equipment = Equipment.query.get_or_404(equipment_id)
    
    db.session.delete(equipment)
    db.session.commit()
    flash('Equipment deleted successfully', 'success')
    return redirect(url_for('admin'))

@app.route('/add_user', methods=['POST'])
def add_user():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Check if user is admin
    if session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    first_name = request.form.get('first_name', '').strip()
    last_name = request.form.get('last_name', '').strip()
    email = request.form.get('email', '').strip()
    password = request.form.get('password', '').strip()
    role = request.form.get('role', 'trainee')  # Default to trainee if not specified
    annual_salary = request.form.get('annual_salary', type=float)
    notes = request.form.get('notes', '').strip() or None
    equipment_ids = request.form.getlist('equipment[]')
    
    if not first_name or not email:
        flash('First name and email are required', 'error')
        return redirect(url_for('admin'))
    
    # Check if email already exists
    existing_user = User.query.filter_by(email=email).first()
    if existing_user:
        flash('Email already exists', 'error')
        return redirect(url_for('admin'))
    
    # Validate role
    if role not in ['admin', 'trainee', 'finance']:
        flash('Invalid role specified', 'error')
        return redirect(url_for('admin'))
    
    # Only require password for admin users
    if role == 'admin' and not password:
        flash('Password is required for admin users', 'error')
        return redirect(url_for('admin'))
    
    user = User(
        first_name=first_name,
        email=email,
        role=role,
        annual_salary=annual_salary,
        notes=notes
    )
    user.set_last_name(last_name)
    if password:  # Only set password if provided
        user.set_password(password)
    
    # Add equipment associations
    if equipment_ids:
        # Convert string IDs to integers
        equipment_int_ids = [int(id) for id in equipment_ids if id.isdigit()]
        equipment_list = Equipment.query.filter(Equipment.id.in_(equipment_int_ids)).all()
        user.equipment.extend(equipment_list)
    
    db.session.add(user)
    db.session.commit()
    
    # Log user creation activity
    ActivityLog.log_activity(
        user_id=session['user_id'],
        activity_type='user_created',
        entity_type='user',
        entity_id=user.id,
        new_value={
            'first_name': user.first_name,
            'last_name': user.last_name,
            'email': user.email,
            'role': user.role
        }
    )
    
    flash('User created successfully', 'success')
    return redirect(url_for('admin'))

@app.route('/edit_user/<int:user_id>', methods=['POST'])
def edit_user(user_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Check if user is admin
    if session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    user = User.query.get_or_404(user_id)
    
    first_name = request.form.get('first_name', '').strip()
    last_name = request.form.get('last_name', '').strip()
    email = request.form.get('email', '').strip()
    password = request.form.get('password', '').strip()
    role = request.form.get('role', 'trainee')  # Default to trainee if not specified
    annual_salary = request.form.get('annual_salary', type=float)
    notes = request.form.get('notes', '').strip() or None
    equipment_ids = request.form.getlist('equipment[]')
    
    if not first_name or not email:
        flash('First name and email are required', 'error')
        return redirect(url_for('admin'))
    
    # Check if email already exists (excluding current user)
    existing_user = User.query.filter(User.email == email, User.id != user_id).first()
    if existing_user:
        flash('Email already exists', 'error')
        return redirect(url_for('admin'))
    
    # Validate role
    if role not in ['admin', 'trainee', 'finance']:
        flash('Invalid role specified', 'error')
        return redirect(url_for('admin'))
    
    # Only require password for admin users if changing to admin role
    if role == 'admin' and user.role != 'admin' and not password:
        flash('Password is required when promoting to admin', 'error')
        return redirect(url_for('admin'))
    
    user.first_name = first_name
    user.set_last_name(last_name)
    user.email = email
    user.role = role
    user.annual_salary = annual_salary
    user.notes = notes
    
    # Only update password if provided
    if password:
        user.set_password(password)
    
    # Update equipment associations
    user.equipment = []  # Clear existing associations
    if equipment_ids:
        # Convert string IDs to integers
        equipment_int_ids = [int(id) for id in equipment_ids if id.isdigit()]
        equipment_list = Equipment.query.filter(Equipment.id.in_(equipment_int_ids)).all()
        user.equipment.extend(equipment_list)
    
    db.session.commit()
    
    # Update session if editing own account
    if user_id == session['user_id']:
        session['user_name'] = user.full_name
        session['role'] = user.role
    
    flash('User updated successfully', 'success')
    return redirect(url_for('admin'))

@app.route('/delete_user/<int:user_id>', methods=['POST'])
def delete_user(user_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Check if user is admin
    if session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    # Prevent deleting yourself
    if user_id == session['user_id']:
        flash('Cannot delete your own account', 'error')
        return redirect(url_for('admin'))
    
    user = User.query.get_or_404(user_id)
    
    # Check if user has created tasks, logs, or leads projects
    has_data = (
        user.created_tasks.count() > 0 or
        user.assigned_tasks.count() > 0 or
        user.completed_tasks.count() > 0 or
        user.logs.count() > 0 or
        user.led_projects.count() > 0
    )
    
    if has_data:
        flash('Cannot delete user with existing data (tasks, logs, or led projects)', 'error')
        return redirect(url_for('admin'))
    
    db.session.delete(user)
    db.session.commit()
    flash('User deleted successfully', 'success')
    return redirect(url_for('admin'))



@app.route('/test-tasks')
def test_tasks():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    # Get just a few tasks for testing
    test_tasks = Task.query.limit(3).all()
    
    # Serialize with minimal data
    tasks_data = []
    for task in test_tasks:
        tasks_data.append({
            'id': task.id,
            'description': task.description,
            'is_complete': task.is_complete,
            'project_name': task.project.name if task.project else None,
            'client_name': task.project.client.name if task.project and task.project.client else None,
            'creator_name': task.creator.full_name if task.creator else None,
            'assigned_to_id': task.assigned_to,
            'created_at': task.created_at.isoformat() if task.created_at else None
        })
    
    return render_template('test_tasks.html', tasks=tasks_data, current_user_id=session['user_id'])

@app.route('/api/preferences', methods=['GET'])
def get_preferences():
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401
    
    preferences = UserPreferences.query.filter_by(user_id=session['user_id']).all()
    prefs_dict = {pref.key: pref.value for pref in preferences}
    
    return jsonify(prefs_dict)

@app.route('/api/preferences', methods=['POST'])
def save_preferences():
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401
    
    data = request.get_json()
    if not data or not isinstance(data, dict):
        return jsonify({'error': 'Invalid data'}), 400
    
    # Update or create each preference
    for key, value in data.items():
        # Find existing preference
        pref = UserPreferences.query.filter_by(
            user_id=session['user_id'],
            key=key
        ).first()
        
        if pref:
            # Update existing
            pref.value = value
        else:
            # Create new
            pref = UserPreferences(
                user_id=session['user_id'],
                key=key,
                value=value
            )
            db.session.add(pref)
    
    db.session.commit()
    return jsonify({'status': 'success'})

@app.route('/api/task-form-data')
def get_task_form_data():
    if 'user_id' not in session:
        return jsonify({'error': 'Not logged in'}), 401
    
    # Get all active projects
    projects = Project.query.join(
        Client, Client.id == Project.client_id
    ).filter(
        Project.status == 'Active'
    ).order_by(Project.name).all()
    
    # Get all users
    users = User.query.filter_by(role='admin').order_by(User.first_name).all()
    
    # Convert to dictionaries
    projects_data = [{
        'id': p.id,
        'name': p.name,
        'display_name': f"{p.name} ({p.client.name})" if p.client else p.name,
        'client_name': p.client.name if p.client else None,
        'is_default': p.is_default
    } for p in projects]
    
    users_data = [{
        'id': u.id,
        'name': u.full_name
    } for u in users]
    
    return jsonify({
        'projects': projects_data,
        'users': users_data
    })

@app.route('/api/projects_for_logging')
def get_projects_for_logging():
    if 'user_id' not in session:
        return {'projects': []}, 401
    
    # 1. Get the default project (if any)
    default_project = Project.query.filter(Project.is_default==True, Project.status!='Archived').first()
    default_project_id = default_project.id if default_project else None

    # 2. Get projects with most recent log entries (excluding default project)
    from sqlalchemy import desc
    recent_log_projects = db.session.query(
        Project, Client.name.label('client_name'), db.func.max(Log.created_at).label('last_log')
    ).join(Client).join(Log).filter(
        Project.status != 'Archived'
    )
    if default_project_id:
        recent_log_projects = recent_log_projects.filter(Project.id != default_project_id)
    recent_log_projects = recent_log_projects.group_by(Project.id, Client.name).order_by(desc('last_log')).all()

    # 3. Get the rest of the projects (excluding those already included)
    recent_log_project_ids = {p.id for p, _, _ in recent_log_projects}
    if default_project_id:
        recent_log_project_ids.add(default_project_id)
    other_projects = db.session.query(Project, Client.name.label('client_name')).join(Client).filter(
        Project.status != 'Archived',
        ~Project.id.in_(recent_log_project_ids)
    ).order_by(Project.updated_at.desc()).all()

    # 4. Get archived projects (not included above)
    all_nonarchived_ids = set(recent_log_project_ids)
    all_nonarchived_ids.update([p.id for p, _ in other_projects])
    archived_projects = db.session.query(Project, Client.name.label('client_name')).join(Client).filter(
        Project.status == 'Archived',
        ~Project.id.in_(all_nonarchived_ids)
    ).order_by(Project.name.asc()).all()

    # Build the ordered list
    projects = []
    if default_project:
        projects.append({
            'id': default_project.id,
            'name': default_project.name,
            'client_name': default_project.client.name if default_project.client else '',
            'display_name': f"{default_project.name} ({default_project.client.name})" if default_project.client else default_project.name,
            'status': default_project.status
        })
    for project, client_name, _ in recent_log_projects:
        projects.append({
            'id': project.id,
            'name': project.name,
            'client_name': client_name,
            'display_name': f"{project.name} ({client_name})",
            'status': project.status
        })
    for project, client_name in other_projects:
        projects.append({
            'id': project.id,
            'name': project.name,
            'client_name': client_name,
            'display_name': f"{project.name} ({client_name})",
            'status': project.status
        })
    for project, client_name in archived_projects:
        projects.append({
            'id': project.id,
            'name': project.name,
            'client_name': client_name,
            'display_name': f"{project.name} ({client_name})",
            'status': project.status
        })
    return {'projects': projects}

# Equipment Scheduling Routes

@app.route('/admin/scheduling_settings', methods=['POST'])
def update_scheduling_settings():
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    try:
        max_duration = float(request.form.get('max_booking_duration_hours', 4.0))
        min_notice = float(request.form.get('min_booking_notice_hours', 4.0))
        advance_limit = int(request.form.get('booking_advance_limit_days', 7))
        
        settings = SchedulingSettings.query.first()
        if not settings:
            settings = SchedulingSettings()
            db.session.add(settings)
        
        settings.max_booking_duration_hours = max_duration
        settings.min_booking_notice_hours = min_notice
        settings.booking_advance_limit_days = advance_limit
        
        db.session.commit()
        flash('Scheduling settings updated successfully', 'success')
        
    except ValueError:
        flash('Invalid input values', 'error')
    except Exception as e:
        flash(f'Error updating settings: {str(e)}', 'error')
    
    return redirect(url_for('admin'))

@app.route('/admin/operating_hours', methods=['POST'])
def update_operating_hours():
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('admin'))
    
    try:
        # Clear existing operating hours
        EquipmentOperatingHours.query.delete()
        
        # Add new operating hours
        for day in range(7):  # 0=Monday, 6=Sunday
            start_time_str = request.form.get(f'start_time_{day}')
            end_time_str = request.form.get(f'end_time_{day}')
            
            if start_time_str and end_time_str:
                from datetime import time
                start_time = time.fromisoformat(start_time_str)
                end_time = time.fromisoformat(end_time_str)
                
                operating_hours = EquipmentOperatingHours(
                    day_of_week=day,
                    start_time=start_time,
                    end_time=end_time
                )
                db.session.add(operating_hours)
        
        db.session.commit()
        flash('Operating hours updated successfully', 'success')
        
    except Exception as e:
        flash(f'Error updating operating hours: {str(e)}', 'error')
    
    return redirect(url_for('admin'))

@app.route('/admin/blocked_dates', methods=['POST'])
def add_blocked_date():
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('admin'))
    
    try:
        blocked_date_str = request.form.get('blocked_date')
        reason = request.form.get('reason', '').strip()
        is_annual_recurring = request.form.get('is_annual_recurring') == 'on'
        
        if not blocked_date_str:
            flash('Blocked date is required', 'error')
            return redirect(url_for('admin'))
        
        from datetime import datetime
        blocked_date = datetime.strptime(blocked_date_str, '%Y-%m-%d').date()
        
        # Check if date already exists
        existing = EquipmentBlockedDate.query.filter_by(blocked_date=blocked_date).first()
        
        if existing:
            flash('This date is already blocked', 'error')
            return redirect(url_for('admin'))
        
        blocked_date_record = EquipmentBlockedDate(
            blocked_date=blocked_date,
            reason=reason,
            is_annual_recurring=is_annual_recurring
        )
        
        db.session.add(blocked_date_record)
        db.session.commit()
        
        flash('Blocked date added successfully', 'success')
        
    except ValueError:
        flash('Invalid date format', 'error')
    except Exception as e:
        flash(f'Error adding blocked date: {str(e)}', 'error')
    
    return redirect(url_for('admin'))

@app.route('/admin/blocked_date/<int:blocked_date_id>/delete', methods=['POST'])
def delete_blocked_date(blocked_date_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('admin'))
    
    blocked_date = EquipmentBlockedDate.query.get_or_404(blocked_date_id)
    
    try:
        db.session.delete(blocked_date)
        db.session.commit()
        flash('Blocked date removed successfully', 'success')
        
    except Exception as e:
        flash(f'Error removing blocked date: {str(e)}', 'error')
    
    return redirect(url_for('admin'))

@app.route('/admin/appointments/add', methods=['POST'])
def add_appointment():
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('admin'))
    
    try:
        equipment_id = request.form.get('equipment_id')
        user_id = request.form.get('user_id')
        appointment_date = request.form.get('appointment_date')
        start_time_str = request.form.get('start_time')
        end_time_str = request.form.get('end_time')
        purpose = request.form.get('purpose', '').strip()
        notes = request.form.get('notes', '').strip()
        
        if not all([equipment_id, user_id, appointment_date, start_time_str, end_time_str]):
            flash('All required fields must be filled', 'error')
            return redirect(url_for('admin'))
        
        # Convert string IDs to integers
        try:
            equipment_id = int(equipment_id)
            user_id = int(user_id)
        except ValueError:
            flash('Invalid equipment or user ID', 'error')
            return redirect(url_for('admin'))
        
        from datetime import datetime
        # Combine date and time strings and localize to Chicago timezone
        central = pytz.timezone('America/Chicago')
        start_datetime_str = f"{appointment_date}T{start_time_str}:00"
        end_datetime_str = f"{appointment_date}T{end_time_str}:00"
        
        start_time = central.localize(datetime.fromisoformat(start_datetime_str))
        end_time = central.localize(datetime.fromisoformat(end_datetime_str))
        
        # Check if equipment is schedulable
        equipment = Equipment.query.get_or_404(equipment_id)
        if not equipment.is_schedulable:
            flash('This equipment is not available for scheduling', 'error')
            return redirect(url_for('admin'))
        
        # Check for conflicts
        conflicting_appointment = EquipmentAppointment.query.filter(
            EquipmentAppointment.equipment_id == equipment_id,
            EquipmentAppointment.status.in_(['approved', 'pending']),
            db.or_(
                db.and_(EquipmentAppointment.start_time <= start_time, EquipmentAppointment.end_time > start_time),
                db.and_(EquipmentAppointment.start_time < end_time, EquipmentAppointment.end_time >= end_time),
                db.and_(EquipmentAppointment.start_time >= start_time, EquipmentAppointment.end_time <= end_time)
            )
        ).first()
        
        if conflicting_appointment:
            flash('This time slot conflicts with an existing appointment', 'error')
            return redirect(url_for('admin'))
        
        # For admins, only check operating hours (no duration limits)
        # Get operating hours for the day of the week
        day_of_week = start_time.weekday()  # 0=Monday, 6=Sunday
        operating_hours = EquipmentOperatingHours.query.filter_by(day_of_week=day_of_week).first()
        
        if operating_hours:
            # Check if appointment is within operating hours
            start_time_only = start_time.time()
            end_time_only = end_time.time()
            
            if start_time_only < operating_hours.start_time or end_time_only > operating_hours.end_time:
                flash(f'Appointment must be within operating hours ({operating_hours.start_time.strftime("%H:%M")} - {operating_hours.end_time.strftime("%H:%M")})', 'error')
                return redirect(url_for('admin'))
        else:
            # No operating hours set for this day
            flash('No operating hours set for this day', 'error')
            return redirect(url_for('admin'))
        
        appointment = EquipmentAppointment(
            equipment_id=equipment_id,
            user_id=user_id,
            start_time=start_time,
            end_time=end_time,
            purpose=purpose,
            notes=notes,
            status='approved'  # Admin-created appointments start as approved
        )
        
        db.session.add(appointment)
        db.session.commit()
        
        flash('Appointment created successfully', 'success')
        
    except ValueError:
        flash('Invalid date/time format', 'error')
    except Exception as e:
        flash(f'Error creating appointment: {str(e)}', 'error')
    
    return redirect(url_for('admin'))

@app.route('/admin/appointment/<int:appointment_id>/status', methods=['POST'])
def update_appointment_status(appointment_id):
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('admin'))
    
    appointment = EquipmentAppointment.query.get_or_404(appointment_id)
    new_status = request.form.get('status')
    
    if new_status not in ['pending', 'approved', 'cancelled']:
        flash('Invalid status', 'error')
        return redirect(url_for('admin'))
    
    try:
        old_status = appointment.status
        appointment.status = new_status
        db.session.commit()
        
        # Log the activity
        ActivityLog.log_activity(
            user_id=session['user_id'],
            activity_type='appointment_status_changed',
            entity_type='equipment_appointment',
            entity_id=appointment_id,
            old_value={'status': old_status},
            new_value={'status': new_status}
        )
        
        flash(f'Appointment status updated to {new_status}', 'success')
        
    except Exception as e:
        flash(f'Error updating appointment status: {str(e)}', 'error')
    
    return redirect(url_for('admin'))

@app.route('/schedule')
def schedule():
    """Public scheduling interface - step-by-step appointment booking"""
    return render_template('schedule.html')

@app.route('/schedule/<int:appointment_id>')
def appointment_detail(appointment_id):
    """Show appointment details and allow cancellation"""
    appointment = EquipmentAppointment.query.get_or_404(appointment_id)
    return render_template('appointment_detail.html', appointment=appointment)

@app.route('/schedule/<int:appointment_id>/calendar')
def appointment_calendar(appointment_id):
    """Generate and return an iCal file for the appointment"""
    appointment = EquipmentAppointment.query.get_or_404(appointment_id)
    
    # Create calendar
    cal = Calendar()
    cal.add('prodid', '-//Hub Tracker//Equipment Booking//EN')
    cal.add('version', '2.0')
    
    # Create event
    event = Event()
    event.add('summary', f'Equipment Booking: {appointment.equipment.name}')
    event.add('dtstart', appointment.start_time)
    event.add('dtend', appointment.end_time)
    event.add('dtstamp', appointment.created_at)
    
    # Add description with equipment details and purpose
    description = f"Equipment: {appointment.equipment.name}\n"
    if appointment.equipment.description:
        description += f"Details: {appointment.equipment.description}\n"
    if appointment.purpose:
        description += f"\nPurpose: {appointment.purpose}"
    event.add('description', description)
    
    # Add location if equipment has a manual URL (could be used to link to manual)
    if appointment.equipment.manual:
        event.add('url', appointment.equipment.manual)
    
    cal.add_component(event)
    
    # Save to bytes
    ical_data = cal.to_ical()
    
    # Create response
    response = send_file(
        BytesIO(ical_data),
        mimetype='text/calendar',
        as_attachment=True,
        download_name=f'equipment-booking-{appointment.id}.ics'
    )
    
    return response

@app.route('/api/validate_email', methods=['POST'])
def validate_email():
    """Validate user email and return user info if found"""
    data = request.get_json()
    email = data.get('email', '').strip().lower()
    
    if not email:
        return jsonify({'valid': False, 'message': 'Email is required'})
    
    user = User.query.filter_by(email=email).first()
    
    if not user:
        return jsonify({'valid': False, 'message': 'Email not found. Please contact an administrator.'})

    
    # Get all user's equipment regardless of schedulable status
    equipment_list = []
    for equipment in user.equipment.all():
        equipment_data = {
            'id': equipment.id,
            'name': equipment.name,
            'description': equipment.description or '',
            'manual': equipment.manual or '',
            'is_schedulable': equipment.is_schedulable,
            'contact_email': os.environ.get('CONTACT_EMAIL', 'neurotechhub@wustl.edu')  # Added contact email from env var
        }
        equipment_list.append(equipment_data)
    
    response_data = {
        'valid': True,
        'user': {
            'id': user.id,
            'name': user.full_name,
            'email': user.email
        },
        'equipment': equipment_list
    }
    
    return jsonify(response_data)

@app.route('/api/available_slots', methods=['POST'])
def get_available_slots():
    """Get available time slots for a specific equipment and date"""
    data = request.get_json()
    equipment_id = data.get('equipment_id')
    date_str = data.get('date')
    start_time = data.get('start_time')  # If provided, return possible end times
    
    if not equipment_id or not date_str:
        return jsonify({'error': 'Equipment ID and date are required'})
    
    try:
        # Get current time in America/Chicago timezone
        central = pytz.timezone('America/Chicago')
        now = datetime.now(central)
        
        # Parse date
        selected_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        
        # Get equipment
        equipment = Equipment.query.get_or_404(equipment_id)
        
        # Get scheduling settings
        settings = SchedulingSettings.query.first()
        if not settings:
            return jsonify({'error': 'Scheduling settings not configured'})
        
        # Get operating hours for this day
        day_of_week = selected_date.weekday()  # Monday=0, Sunday=6
        operating_hours = EquipmentOperatingHours.query.filter_by(day_of_week=day_of_week).first()
        
        if not operating_hours:
            return jsonify({'slots': [], 'message': 'Closed on this day'})
        
        # Get existing appointments for this equipment and date
        start_of_day = datetime.combine(selected_date, datetime.min.time())
        end_of_day = datetime.combine(selected_date, datetime.max.time())
        
        existing_appointments = EquipmentAppointment.query.filter(
            EquipmentAppointment.equipment_id == equipment_id,
            EquipmentAppointment.start_time >= start_of_day,
            EquipmentAppointment.start_time < end_of_day,
            EquipmentAppointment.status != 'cancelled'
        ).all()

        # If start_time is provided, return possible end times
        if start_time:
            start_dt = datetime.strptime(f"{date_str} {start_time}", '%Y-%m-%d %H:%M')
            start_dt = central.localize(start_dt)
            end_dt = datetime.combine(selected_date, operating_hours.end_time)
            end_dt = central.localize(end_dt)
            max_end_dt = start_dt + timedelta(hours=settings.max_booking_duration_hours)
            
            # Use the earlier of max duration or operating hours end
            end_dt = min(end_dt, max_end_dt)
            
            slots = []
            current_dt = start_dt + timedelta(minutes=30)  # Start with minimum duration (30 min)
            
            while current_dt <= end_dt:
                # Check if slot conflicts with existing appointments
                is_available = True
                for appointment in existing_appointments:
                    if (start_dt < appointment.end_time and current_dt > appointment.start_time):
                        is_available = False
                        break
                
                if is_available:
                    slots.append({
                        'end_time': current_dt.strftime('%H:%M'),
                        'formatted': f"Until {current_dt.strftime('%I:%M %p')}"
                    })
                
                current_dt += timedelta(minutes=30)
            
            return jsonify({
                'slots': slots,
                'type': 'end_times'
            })
        
        # Otherwise, return available start times
        slots = []
        current_dt = datetime.combine(selected_date, operating_hours.start_time)
        current_dt = central.localize(current_dt)
        end_dt = datetime.combine(selected_date, operating_hours.end_time)
        end_dt = central.localize(end_dt)
        
        # If today, start from current time rounded up to next 30-minute increment
        if selected_date == now.date() and now > current_dt:
            current_dt = now.replace(second=0, microsecond=0)
            minutes = current_dt.minute
            if minutes % 30 != 0:
                minutes = ((minutes // 30) + 1) * 30
                if minutes == 60:
                    current_dt = current_dt + timedelta(hours=1)
                    current_dt = current_dt.replace(minute=0)
                else:
                    current_dt = current_dt.replace(minute=minutes)
        
        # Don't allow start times that would exceed max duration before end of operating hours
        latest_start = end_dt - timedelta(minutes=30)  # Minimum 30 min duration
        
        while current_dt <= latest_start:
            # Check if slot conflicts with existing appointments
            is_available = True
            for appointment in existing_appointments:
                if (current_dt < appointment.end_time and 
                    current_dt + timedelta(minutes=30) > appointment.start_time):
                    is_available = False
                    break
            
            if is_available:
                slots.append({
                    'start_time': current_dt.strftime('%H:%M'),
                    'formatted': current_dt.strftime('%I:%M %p')
                })
            
            current_dt += timedelta(minutes=30)
        
        return jsonify({
            'slots': slots,
            'type': 'start_times'
        })
        
    except Exception as e:
        return jsonify({'error': str(e)})

@app.route('/api/available_dates', methods=['POST'])
def get_available_dates():
    """Get available dates for a specific equipment"""
    data = request.get_json()
    equipment_id = data.get('equipment_id')
    
    if not equipment_id:
        return jsonify({'error': 'Equipment ID is required'})
    
    try:
        # Get scheduling settings
        settings = SchedulingSettings.query.first()
        if not settings:
            return jsonify({'error': 'Scheduling settings not configured'})
        
        # Get equipment
        equipment = Equipment.query.get_or_404(equipment_id)
        
        # Get blocked dates
        today = date.today()
        blocked_dates = EquipmentBlockedDate.query.filter(
            EquipmentBlockedDate.blocked_date >= today
        ).all()
        blocked_date_set = {bd.blocked_date for bd in blocked_dates}
        
        # Get current time in America/Chicago timezone
        central = pytz.timezone('America/Chicago')
        now = datetime.now(central)
        current_date = now.date()
        
        # Generate available dates
        available_dates = []
        check_date = current_date
        
        for i in range(settings.booking_advance_limit_days + 1):
            # Check if date is blocked
            if check_date in blocked_date_set:
                check_date += timedelta(days=1)
                continue
            
            # Check if we have operating hours for this day
            day_of_week = check_date.weekday()
            operating_hours = EquipmentOperatingHours.query.filter_by(day_of_week=day_of_week).first()
            
            if operating_hours:
                # For today, check if there's still enough time left in operating hours
                if check_date == current_date:
                    # Convert operating hours end time to datetime
                    end_time = datetime.combine(check_date, operating_hours.end_time)
                    end_time = central.localize(end_time)
                    
                    # Need at least 30 minutes before end of operating hours
                    if (end_time - now).total_seconds() < 1800:  # 30 minutes in seconds
                        check_date += timedelta(days=1)
                        continue
                    
                    # If current time is past operating hours start time,
                    # check if there's at least one 30-minute slot available
                    start_time = datetime.combine(check_date, operating_hours.start_time)
                    start_time = central.localize(start_time)
                    if now > start_time:
                        # Round up to next 30-minute increment
                        minutes = now.minute
                        if minutes % 30 != 0:
                            minutes = ((minutes // 30) + 1) * 30
                            if minutes == 60:
                                now = now + timedelta(hours=1)
                                now = now.replace(minute=0)
                            else:
                                now = now.replace(minute=minutes)
                        
                        # If rounded time is past end time minus 30 minutes, skip this day
                        if (end_time - now).total_seconds() < 1800:
                            check_date += timedelta(days=1)
                            continue
                
                available_dates.append({
                    'date': check_date.strftime('%Y-%m-%d'),
                    'day_name': check_date.strftime('%A'),
                    'formatted': check_date.strftime('%A, %B %d, %Y')
                })
            
            check_date += timedelta(days=1)
        
        return jsonify({'dates': available_dates})
        
    except Exception as e:
        return jsonify({'error': str(e)})

@app.route('/api/create_appointment', methods=['POST'])
def create_public_appointment():
    """Create appointment from public interface"""
    data = request.get_json()
    
    try:
        # Validate required fields
        required_fields = ['user_id', 'equipment_id', 'date', 'start_time', 'end_time']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'error': f'{field} is required'}), 400
        
        # Parse date and times
        appointment_date = datetime.strptime(data['date'], '%Y-%m-%d').date()
        start_time = datetime.strptime(data['start_time'], '%H:%M').time()
        end_time = datetime.strptime(data['end_time'], '%H:%M').time()
        
        # Create appointment datetime with Chicago timezone
        central = pytz.timezone('America/Chicago')
        start_datetime = central.localize(datetime.combine(appointment_date, start_time))
        end_datetime = central.localize(datetime.combine(appointment_date, end_time))
        
        # Create appointment
        appointment = EquipmentAppointment(
            equipment_id=data['equipment_id'],
            user_id=data['user_id'],
            start_time=start_datetime,
            end_time=end_datetime,
            purpose=data.get('purpose', ''),
            notes=data.get('notes', ''),
            status='approved'  # Auto-approve for public bookings
        )
        
        db.session.add(appointment)
        db.session.commit()
        
        # Send email notification only for public appointments (not admin-created)
        try:
            send_appointment_notification(appointment)
        except Exception as e:
            print(f"Warning: Failed to send email notification: {e}")
            # Don't fail the appointment creation if email fails
        
        return jsonify({
            'success': True,
            'appointment_id': appointment.id,
            'redirect_url': url_for('appointment_detail', appointment_id=appointment.id)
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@app.route('/api/cancel_appointment/<int:appointment_id>', methods=['POST'])
def cancel_public_appointment(appointment_id):
    """Cancel appointment from public interface"""
    appointment = EquipmentAppointment.query.get_or_404(appointment_id)
    
    if appointment.status == 'cancelled':
        return jsonify({'error': 'Appointment is already cancelled'}), 400
    
    appointment.status = 'cancelled'
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Appointment cancelled successfully'})

@app.route('/admin/appointment/<int:appointment_id>/delete', methods=['POST'])
def delete_appointment(appointment_id):
    """Delete an appointment"""
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('admin'))
    
    appointment = EquipmentAppointment.query.get_or_404(appointment_id)
    
    try:
        db.session.delete(appointment)
        db.session.commit()
        flash('Appointment deleted successfully.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting appointment: {str(e)}', 'error')
    
    return redirect(url_for('admin'))

@app.route('/admin/appointment/<int:appointment_id>/edit', methods=['POST'])
def edit_appointment(appointment_id):
    """Edit an existing appointment"""
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Access denied. Administrator privileges required.', 'error')
        return redirect(url_for('dashboard'))
    
    appointment = EquipmentAppointment.query.get_or_404(appointment_id)
    
    # Get form data
    equipment_id = request.form.get('equipment_id')
    user_id = request.form.get('user_id')
    appointment_date = request.form.get('appointment_date')
    start_time = request.form.get('start_time')
    end_time = request.form.get('end_time')
    purpose = request.form.get('purpose')
    notes = request.form.get('notes')
    status = request.form.get('status')
    
    if not all([equipment_id, user_id, appointment_date, start_time, end_time, status]):
        flash('All required fields must be filled out.', 'error')
        return redirect(url_for('admin'))
    
    try:
        # Parse date and times
        date_obj = datetime.strptime(appointment_date, '%Y-%m-%d').date()
        start_dt = datetime.combine(date_obj, datetime.strptime(start_time, '%H:%M').time())
        end_dt = datetime.combine(date_obj, datetime.strptime(end_time, '%H:%M').time())
        
        # Add timezone info (Central Time)
        central = pytz.timezone('America/Chicago')
        start_dt = central.localize(start_dt)
        end_dt = central.localize(end_dt)
        
        # Update appointment
        appointment.equipment_id = equipment_id
        appointment.user_id = user_id
        appointment.start_time = start_dt
        appointment.end_time = end_dt
        appointment.purpose = purpose
        appointment.notes = notes
        appointment.status = status
        
        db.session.commit()
        flash('Appointment updated successfully.', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error updating appointment: {str(e)}', 'error')
    
    return redirect(url_for('admin'))

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True, host='0.0.0.0', port=int(os.environ.get('PORT', 5001))) 