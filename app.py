from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify, Response
import mysql.connector
from werkzeug.security import generate_password_hash, check_password_hash
import re
from datetime import datetime, timedelta
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import os
import secrets
from dotenv import load_dotenv
import reports
from smart_solutions import rank_similar_tickets

# Load environment variables from .env file
load_dotenv()

app = Flask(__name__)
# Secure Flask secret key from environment variable. Without one, use a random key so a
# published default can never be used to forge sessions (everyone is logged out on restart).
app.secret_key = os.getenv('FLASK_SECRET_KEY') or secrets.token_hex(32)
if not os.getenv('FLASK_SECRET_KEY'):
    print("[DeskLogix Warning] FLASK_SECRET_KEY is not set in .env; using a temporary random key.")
app.jinja_env.filters['hours'] = reports.format_hours

# Database connection configuration
db_config = {
    'host': os.getenv('DB_HOST', 'localhost'),
    'user': os.getenv('DB_USER', 'root'),       
    'password': os.getenv('DB_PASSWORD', ''),       
    'database': os.getenv('DB_NAME', 'ticketing')
}

def get_db_connection():
    return mysql.connector.connect(**db_config)

def is_strong_password(password):
    """
    Validates password complexity:
    - Min 8 characters
    - At least 1 uppercase letter
    - At least 1 lowercase letter
    - At least 1 number
    - At least 1 special character / symbol
    """
    pattern = r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[\W_]).{8,}$"
    return bool(re.match(pattern, password))

def format_time_open(report_date):
    """Calculates human-readable duration a ticket has been open."""
    if not report_date:
        return "N/A"
    delta = datetime.now() - report_date
    days = delta.days
    hours, remainder = divmod(delta.seconds, 3600)
    minutes, _ = divmod(remainder, 60)
    
    if days > 0:
        return f"{days}d {hours}h open"
    elif hours > 0:
        return f"{hours}h {minutes}m open"
    else:
        return f"{minutes}m open"

@app.template_filter('duration')
def format_duration(start, end):
    """Time between two dates as "2 hr 10 min", or "1 day 3 hr" from one day up. None if a date is missing."""
    if not start or not end or end < start:
        return None
    delta = end - start
    hours, remainder = divmod(delta.seconds, 3600)
    minutes = remainder // 60
    if delta.days > 0:
        return f"{delta.days} day{'s' if delta.days != 1 else ''} {hours} hr"
    return f"{hours} hr {minutes} min"

# Open tickets older than this are flagged on the admin Overview page
OVERDUE_DAYS = 7

def is_overdue(report_date, now=None):
    """True when a ticket has been waiting longer than OVERDUE_DAYS."""
    if not report_date:
        return False
    return ((now or datetime.now()) - report_date) > timedelta(days=OVERDUE_DAYS)

# SMTP Server Configuration loaded securely from .env
SMTP_SERVER = os.getenv('SMTP_SERVER', 'smtp.gmail.com')
SMTP_PORT = int(os.getenv('SMTP_PORT', 587))
SENDER_EMAIL = os.getenv('SENDER_EMAIL')
SENDER_PASSWORD = os.getenv('SENDER_PASSWORD')

def send_ticket_closed_email(to_email, requester_name, ticket_id, subject):
    """Sends an automated email notification to the employee when their ticket is closed (omitting resolution details)."""
    if not to_email or not SENDER_EMAIL or not SENDER_PASSWORD:
        return

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"[DeskLogix] Ticket #{ticket_id} Closed: {subject}"
        msg["From"] = SENDER_EMAIL
        msg["To"] = to_email

        body = f"""Hi {requester_name},

Your IT request Ticket #{ticket_id} ("{subject}") has been officially closed.

If you continue to experience issues related to this request, please log a new ticket via the DeskLogix Portal.

Best regards,
DeskLogix IT Support Team
"""
        msg.attach(MIMEText(body, "plain"))

        # Timeout so an unreachable mail server can't hang the close-ticket request
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=10) as server:
            server.starttls()
            server.login(SENDER_EMAIL, SENDER_PASSWORD)
            server.sendmail(SENDER_EMAIL, to_email, msg.as_string())
            
    except Exception as e:
        # Prevents email network issues from failing the database transaction
        print(f"[DeskLogix Email Error] Failed to send email to {to_email}: {e}")

# --- SHARED ROUTES ---
@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        try:
            cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
            user = cursor.fetchone()
        finally:
            cursor.close()
            conn.close()

        # Check if user exists, account is active, and the password matches the hash
        if user and user['is_active'] and check_password_hash(user['password_hash'], password):
            session['user_id'] = user['id']
            session['role'] = user['role']
            session['name'] = user['name']
            session['position'] = user['position']
            session['division'] = user['division']
            session['department'] = user['department']  # Holds standard dept or IT Support Group
            session['company'] = user['company']
            
            # Role-based redirection
            if user['role'] == 'Employee':
                return redirect(url_for('dashboard'))
            elif user['role'] == 'Technician':
                return redirect(url_for('tech_dashboard'))
            elif user['role'] == 'Admin':
                return redirect(url_for('admin_dashboard'))
                
        else:
            flash('Invalid credentials or inactive account.', 'danger')
            return redirect(url_for('login'))
            
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/profile')
def profile():
    if 'user_id' not in session:
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT id, name, email, role, position, division, department, company, created_at 
            FROM users 
            WHERE id = %s
        """, (session['user_id'],))
        user = cursor.fetchone()
    finally:
        cursor.close()
        conn.close()
    
    return render_template('profile.html', user=user)

# --- EMPLOYEE ROUTES ---
@app.route('/dashboard')
def dashboard():
    if 'user_id' not in session or session.get('role') != 'Employee': 
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT t.*, u.name AS technician_name 
            FROM tickets t 
            LEFT JOIN users u ON t.technician_id = u.id 
            WHERE t.requester_id = %s AND t.status NOT IN ('Closed', 'Cancel')
            ORDER BY t.report_date DESC
        """, (session['user_id'],))
        active_tickets = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()

    return render_template('employee_dashboard.html', tickets=active_tickets)

@app.route('/cancel_ticket/<int:ticket_id>', methods=['POST'])
def cancel_ticket(ticket_id):
    if 'user_id' not in session or session.get('role') != 'Employee': 
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            UPDATE tickets 
            SET status = 'Cancel', closed_date = CURRENT_TIMESTAMP 
            WHERE id = %s AND requester_id = %s AND status IN ('Pending Assignment', 'In Progress')
        """, (ticket_id, session['user_id']))
        conn.commit()
    finally:
        cursor.close()
        conn.close()
    
    return redirect(url_for('dashboard'))

@app.route('/history')
def history():
    if 'user_id' not in session or session.get('role') != 'Employee': 
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT t.*, u.name AS technician_name 
            FROM tickets t 
            LEFT JOIN users u ON t.technician_id = u.id 
            WHERE t.requester_id = %s AND t.status IN ('Closed', 'Cancel')
            ORDER BY t.report_date DESC
        """, (session['user_id'],))
        history_tickets = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()

    return render_template('employee_history.html', tickets=history_tickets)

@app.route('/submit', methods=['GET', 'POST'])
def submit_ticket():
    if 'user_id' not in session or session.get('role') != 'Employee': 
        return redirect(url_for('login'))
        
    if request.method == 'POST':
        ticket_type = request.form['ticket_type']
        assigned_group = request.form['assigned_group']
        subject = request.form['subject']
        description = request.form['description']

        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("""
                INSERT INTO tickets (requester_id, ticket_type, subject, description, assigned_group)
                VALUES (%s, %s, %s, %s, %s)
            """, (session['user_id'], ticket_type, subject, description, assigned_group))
            conn.commit()
        finally:
            cursor.close()
            conn.close()
        
        return redirect(url_for('dashboard'))
        
    return render_template('submit_ticket.html')

# --- TECHNICIAN ROUTES ---

@app.route('/tech/dashboard')
def tech_dashboard():
    if 'user_id' not in session or session.get('role') != 'Technician':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("SELECT * FROM users WHERE id = %s", (session['user_id'],))
        current_user = cursor.fetchone()
        
        query = """
            SELECT t.*, req.name AS requester_name, req.email AS requester_email
            FROM tickets t
            LEFT JOIN users req ON t.requester_id = req.id
            WHERE t.assigned_group = %s AND t.status = 'Pending Assignment' AND t.technician_id IS NULL
            ORDER BY t.report_date DESC
        """
        cursor.execute(query, (current_user['department'],))
        tickets = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()
    
    return render_template('tech_dashboard.html', tickets=tickets, current_user=current_user)

_RELEASE_NOTE = re.compile(r'\[Released by (.+?) on \d{4}-\d{2}-\d{2} \d{2}:\d{2}\]')

def add_accept_note(remarks, tech_name, now):
    """Remarks with an "Accepted by" line added, or None if the ticket was never released.

    "Accepted again by" is used when the technician takes back a ticket they released themselves.
    """
    releases = _RELEASE_NOTE.findall(remarks or '')
    if not releases:
        return None
    verb = 'Accepted again by' if releases[-1] == tech_name else 'Accepted by'
    return f"{remarks}\n[{verb} {tech_name} on {now:%Y-%m-%d %H:%M}]"


@app.route('/tech/tickets/accept/<int:ticket_id>', methods=['POST'])
def accept_ticket(ticket_id):
    if 'user_id' not in session or session.get('role') != 'Technician':
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        # Only unassigned tickets from the technician's own support group can be accepted
        cursor.execute("""
            UPDATE tickets
            SET technician_id = %s, status = 'In Progress', assigned_date = CURRENT_TIMESTAMP
            WHERE id = %s AND status = 'Pending Assignment'
              AND assigned_group = (SELECT department FROM users WHERE id = %s)
        """, (session['user_id'], ticket_id, session['user_id']))
        accepted = cursor.rowcount > 0

        # A ticket that was released before gets a note saying who took it over
        if accepted:
            cursor.execute("SELECT remarks FROM tickets WHERE id = %s", (ticket_id,))
            row = cursor.fetchone()
            remarks = add_accept_note(row['remarks'] if row else None, session.get('name', 'technician'), datetime.now())
            if remarks:
                cursor.execute("UPDATE tickets SET remarks = %s WHERE id = %s", (remarks, ticket_id))
        conn.commit()
    finally:
        cursor.close()
        conn.close()

    if not accepted:
        flash(f'Ticket #{ticket_id} is no longer available. It may have been taken by another technician.', 'danger')
        return redirect(url_for('tech_dashboard'))

    flash(f'Ticket #{ticket_id} accepted and moved to your Active Workspace.', 'success')
    return redirect(url_for('tech_workspace'))


@app.route('/tech/workspace')
def tech_workspace():
    if 'user_id' not in session or session.get('role') != 'Technician':
        return redirect(url_for('login'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("SELECT * FROM users WHERE id = %s", (session['user_id'],))
        current_user = cursor.fetchone()
        
        # Active tickets for logged in technician
        cursor.execute("""
            SELECT t.*, req.name AS requester_name, req.email AS requester_email
            FROM tickets t
            LEFT JOIN users req ON t.requester_id = req.id
            WHERE t.technician_id = %s AND t.status = 'In Progress'
            ORDER BY t.report_date DESC
        """, (session['user_id'],))
        active_tickets = cursor.fetchall()
        
        # Past solutions for Auto-Solution scanning (closed tickets)
        cursor.execute("""
            SELECT id, subject, description, solution, ticket_type
            FROM tickets
            WHERE status = 'Closed' AND solution IS NOT NULL AND solution != ''
            ORDER BY COALESCE(closed_date, report_date) DESC
        """)
        past_solutions = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()
    
    return render_template('tech_workspace.html', active_tickets=active_tickets, past_solutions=past_solutions, current_user=current_user)


@app.route('/tech/tickets/update_solution/<int:ticket_id>', methods=['POST'])
def update_solution(ticket_id):
    if 'user_id' not in session or session.get('role') != 'Technician':
        return redirect(url_for('login'))
        
    solution = request.form.get('solution')
    remarks = request.form.get('remarks')
    
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            UPDATE tickets 
            SET solution = %s, remarks = %s
            WHERE id = %s AND technician_id = %s AND status = 'In Progress'
        """, (solution, remarks, ticket_id, session['user_id']))
        conn.commit()
    finally:
        cursor.close()
        conn.close()
    
    flash(f'Progress for Ticket #{ticket_id} updated successfully.', 'info')
    return redirect(url_for('tech_workspace'))


@app.route('/tech/tickets/release/<int:ticket_id>', methods=['POST'])
def release_ticket(ticket_id):
    """Hands an In Progress ticket back to the group's unassigned pool so another technician can take it."""
    if 'user_id' not in session or session.get('role') != 'Technician':
        return redirect(url_for('login'))

    reason = request.form.get('release_reason', '').strip()
    if not reason:
        flash(f'Please give a reason for releasing Ticket #{ticket_id} so the next technician knows why.', 'warning')
        return redirect(url_for('tech_workspace'))

    # Keep the work done so far and add the release note to the internal remarks
    note = f"[Released by {session.get('name', 'technician')} on {datetime.now():%Y-%m-%d %H:%M}] {reason}"
    remarks = request.form.get('remarks', '').strip()
    remarks = f"{remarks}\n{note}" if remarks else note

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            UPDATE tickets
            SET technician_id = NULL, status = 'Pending Assignment', assigned_date = NULL,
                solution = COALESCE(%s, solution), remarks = %s
            WHERE id = %s AND technician_id = %s AND status = 'In Progress'
        """, (request.form.get('solution'), remarks, ticket_id, session['user_id']))
        conn.commit()
        released = cursor.rowcount > 0
    finally:
        cursor.close()
        conn.close()

    if not released:
        flash(f'Ticket #{ticket_id} could not be released. It may no longer be in your workspace.', 'danger')
    else:
        flash(f'Ticket #{ticket_id} was released back to the unassigned pool for another technician to take.', 'success')
    return redirect(url_for('tech_workspace'))


@app.route('/tech/tickets/close/<int:ticket_id>', methods=['POST'])
def close_ticket(ticket_id):
    if 'user_id' not in session or session.get('role') != 'Technician':
        return redirect(url_for('login'))
        
    solution = request.form.get('solution', '').strip()
    remarks = request.form.get('remarks', '').strip()

    # Backend validation to ensure a solution was provided
    if not solution:
        flash('A solution description is required to close the ticket.', 'danger')
        return redirect(url_for('tech_workspace'))
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        # 1. Fetch requester contact info and ticket subject (only tickets still being worked on,
        #    so a ticket the employee cancelled meanwhile can't be closed)
        cursor.execute("""
            SELECT t.subject, u.email AS requester_email, u.name AS requester_name
            FROM tickets t
            JOIN users u ON t.requester_id = u.id
            WHERE t.id = %s AND t.technician_id = %s AND t.status = 'In Progress'
        """, (ticket_id, session['user_id']))
        ticket_info = cursor.fetchone()

        if not ticket_info:
            flash('Ticket not found, not assigned to you, or no longer in progress (it may have been cancelled).', 'danger')
            return redirect(url_for('tech_workspace'))

        # 2. Update status to 'Closed' and record timestamps
        cursor.execute("""
            UPDATE tickets 
            SET solution = %s, 
                remarks = %s, 
                status = 'Closed', 
                closed_date = CURRENT_TIMESTAMP
            WHERE id = %s AND technician_id = %s AND status = 'In Progress'
        """, (solution, remarks, ticket_id, session['user_id']))
        
        conn.commit()

        # 3. Trigger email notification (No solution details included)
        send_ticket_closed_email(
            to_email=ticket_info['requester_email'],
            requester_name=ticket_info['requester_name'],
            ticket_id=ticket_id,
            subject=ticket_info['subject']
        )

        flash(f'Ticket #{ticket_id} has been closed successfully and notification sent.', 'success')
    finally:
        cursor.close()
        conn.close()
    
    return redirect(url_for('tech_workspace'))


@app.route('/tech/history')
def tech_history():
    if 'user_id' not in session or session.get('role') != 'Technician':
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("""
            SELECT 
                t.*, 
                req.name AS requester_name, 
                req.department AS requester_department, 
                req.position AS requester_position,
                tech.name AS technician_name
            FROM tickets t
            LEFT JOIN users req ON t.requester_id = req.id
            LEFT JOIN users tech ON t.technician_id = tech.id
            WHERE t.status IN ('Closed', 'Cancel')
            ORDER BY COALESCE(t.closed_date, t.report_date) DESC
        """)
        history_tickets = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()
    
    return render_template('tech_history.html', tickets=history_tickets)

@app.route('/api/smart_solutions/<int:ticket_id>')
def get_smart_solutions(ticket_id):
    if 'user_id' not in session or session.get('role') != 'Technician':
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    try:
        # Fetch current active ticket
        cursor.execute("SELECT subject, description FROM tickets WHERE id = %s", (ticket_id,))
        current_ticket = cursor.fetchone()
        
        if not current_ticket:
            return jsonify([])

        subject = current_ticket.get('subject') or ''
        description = current_ticket.get('description') or ''
        query_text = f"{subject} {description}"

        # Fetch all closed tickets with solutions
        cursor.execute("""
            SELECT id, subject, description, solution 
            FROM tickets 
            WHERE status = 'Closed' AND solution IS NOT NULL AND solution != ''
        """)
        past_tickets = cursor.fetchall()
        
        if not past_tickets:
            return jsonify([])

        return jsonify(rank_similar_tickets(query_text, past_tickets))

    finally:
        cursor.close()
        conn.close()

# --- ADMINISTRATOR ROUTES ---
@app.route('/admin/dashboard')
def admin_dashboard():
    if 'user_id' not in session or session.get('role') != 'Admin': 
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        query = """
            SELECT 
                t.id,
                t.subject,
                t.ticket_type,
                t.status,
                t.assigned_group AS target_department,
                t.report_date,
                req.name AS requester_name,
                req.email AS requester_email,
                tech.name AS tech_name
            FROM tickets t
            LEFT JOIN users req ON t.requester_id = req.id
            LEFT JOIN users tech ON t.technician_id = tech.id
            WHERE t.status NOT IN ('Closed', 'Cancel')
            ORDER BY t.report_date ASC
        """
        cursor.execute(query)
        tickets = cursor.fetchall()
        
        for ticket in tickets:
            ticket['time_open'] = format_time_open(ticket['report_date'])
            ticket['overdue'] = is_overdue(ticket['report_date'])
    finally:
        cursor.close()
        conn.close()
    
    overdue = [t for t in tickets if t['overdue']]
    return render_template('admin_dashboard.html', tickets=tickets, overdue=overdue,
                           overdue_days=OVERDUE_DAYS)

@app.route('/admin/tickets/<int:ticket_id>')
def admin_ticket_details(ticket_id):
    if 'user_id' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        query = """
            SELECT 
                t.*,
                req.name AS requester_name,
                req.email AS requester_email,
                tech.name AS tech_name,
                tech.email AS tech_email
            FROM tickets t
            LEFT JOIN users req ON t.requester_id = req.id
            LEFT JOIN users tech ON t.technician_id = tech.id
            WHERE t.id = %s
        """
        cursor.execute(query, (ticket_id,))
        ticket = cursor.fetchone()
    finally:
        cursor.close()
        conn.close()
    
    if not ticket:
        flash("Ticket not found.", "danger")
        return redirect(url_for('admin_dashboard'))
        
    return render_template('admin_ticket_details.html', ticket=ticket)

@app.route('/admin/users', methods=['GET', 'POST'])
def admin_users():
    if 'user_id' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        if request.method == 'POST':
            name = request.form.get('name')
            email = request.form.get('email')
            password = request.form.get('password')
            role = request.form.get('role')
            position = request.form.get('position')
            division = request.form.get('division')
            department = request.form.get('department')
            company = request.form.get('company')
            
            if not is_strong_password(password):
                flash("Password must be at least 8 characters long and contain uppercase, lowercase, numbers, and symbols.", "danger")
                return redirect(url_for('admin_users'))
            
            hashed_pw = generate_password_hash(password)
            
            try:
                cursor.execute("""
                    INSERT INTO users (name, email, password_hash, role, position, division, department, company, is_active)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1)
                """, (name, email, hashed_pw, role, position, division, department, company))
                conn.commit()
                flash(f"User account for {name} created successfully!", "success")
            except Exception:
                flash("Error creating user. Email might already exist.", "danger")
                
            return redirect(url_for('admin_users'))

        cursor.execute("SELECT id, name, email, role, position, division, department, company, is_active FROM users ORDER BY id DESC")
        all_users = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()
    
    return render_template('admin_users.html', users=all_users)

@app.route('/admin/users/toggle/<int:target_id>', methods=['POST'])
def toggle_user_status(target_id):
    if 'user_id' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))
        
    if target_id == session['user_id']:
        flash("You cannot deactivate your own admin account.", "danger")
        return redirect(url_for('admin_users'))

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("UPDATE users SET is_active = NOT is_active WHERE id = %s", (target_id,))
        conn.commit()
    finally:
        cursor.close()
        conn.close()
        
    flash("User status updated.", "success")
    return redirect(url_for('admin_users'))

@app.route('/admin/users/reset_password/<int:target_id>', methods=['POST'])
def reset_user_password(target_id):
    if 'user_id' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))
        
    new_password = request.form.get('new_password')
    
    if not is_strong_password(new_password):
        flash("Password must be at least 8 characters long and contain uppercase, lowercase, numbers, and symbols.", "danger")
        return redirect(url_for('admin_users'))
        
    hashed_pw = generate_password_hash(new_password)
    
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("UPDATE users SET password_hash = %s WHERE id = %s", (hashed_pw, target_id))
        conn.commit()
    finally:
        cursor.close()
        conn.close()
        
    flash("Password successfully reset.", "success")
    return redirect(url_for('admin_users'))

@app.route('/admin/users/edit/<int:target_id>', methods=['POST'])
def edit_user(target_id):
    if 'user_id' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))
        
    position = request.form.get('position')
    division = request.form.get('division')
    department = request.form.get('department')
    company = request.form.get('company')
    
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute("""
            UPDATE users 
            SET position = %s, division = %s, department = %s, company = %s
            WHERE id = %s
        """, (position, division, department, company, target_id))
        conn.commit()
        flash("User profile updated successfully.", "success")
    except Exception:
        flash("Error updating user profile.", "danger")
    finally:
        cursor.close()
        conn.close()
    
    return redirect(url_for('admin_users'))

def history_redirect(view):
    """Back to the history log, or to its archived view."""
    if view == 'archived':
        return redirect(url_for('admin_ticket_history', view='archived'))
    return redirect(url_for('admin_ticket_history'))

@app.route('/admin/ticket-history')
def admin_ticket_history():
    if 'user_id' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))

    view = 'archived' if request.args.get('view') == 'archived' else 'active'

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        query = """
            SELECT 
                t.id,
                t.subject,
                t.ticket_type,
                t.status,
                t.solution,
                t.assigned_group,
                t.report_date,
                t.closed_date,
                t.is_archived,
                req.name AS requester_name,
                req.email AS requester_email,
                tech.name AS tech_name
            FROM tickets t
            LEFT JOIN users req ON t.requester_id = req.id
            LEFT JOIN users tech ON t.technician_id = tech.id
            WHERE t.status IN ('Closed', 'Cancel')
            ORDER BY COALESCE(t.closed_date, t.report_date) DESC
        """
        cursor.execute(query)
        rows = cursor.fetchall()
    finally:
        cursor.close()
        conn.close()

    # The log shows either the normal history or only the archived tickets
    archived = [t for t in rows if t.get('is_archived')]
    tickets = archived if view == 'archived' else [t for t in rows if not t.get('is_archived')]

    return render_template('admin_ticket_history.html', tickets=tickets, view=view,
                           archived_count=len(archived))

@app.route('/admin/tickets/<int:ticket_id>/restore', methods=['POST'])
def admin_restore_ticket(ticket_id):
    if 'user_id' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("UPDATE tickets SET is_archived = 0 WHERE id = %s AND is_archived = 1", (ticket_id,))
        conn.commit()
        restored = cursor.rowcount
    finally:
        cursor.close()
        conn.close()

    if restored > 0:
        flash(f"Ticket #{ticket_id} was restored to the history log.", "success")
    else:
        flash(f"Ticket #{ticket_id} is not archived, so there was nothing to restore.", "warning")

    return history_redirect('archived')

@app.route('/admin/tickets/<int:ticket_id>/purge', methods=['POST'])
def admin_purge_single_ticket(ticket_id):
    if 'user_id' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))
        
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("DELETE FROM tickets WHERE id = %s AND status IN ('Closed', 'Cancel')", (ticket_id,))
        conn.commit()
        deleted = cursor.rowcount
    finally:
        cursor.close()
        conn.close()

    if deleted > 0:
        flash(f"Ticket #{ticket_id} was permanently purged.", "success")
    else:
        flash(f"Unable to purge ticket #{ticket_id}. Active tickets cannot be deleted.", "warning")

    return history_redirect(request.form.get('view'))

@app.route('/admin/tickets/purge-bulk', methods=['POST'])
def admin_purge_bulk_tickets():
    if 'user_id' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))
        
    days = request.form.get('days', type=int)
    if not days or days < 30:
        flash("Please select a valid retention period (minimum 30 days).", "danger")
        return redirect(url_for('admin_ticket_history'))
        
    cutoff_date = datetime.now() - timedelta(days=days)
    
    # Hides old finished tickets from the history log without deleting them
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        query = """
            UPDATE tickets SET is_archived = 1
            WHERE status IN ('Closed', 'Cancel')
              AND is_archived = 0
              AND report_date < %s
        """
        cursor.execute(query, (cutoff_date,))
        conn.commit()
        archived_count = cursor.rowcount
    finally:
        cursor.close()
        conn.close()

    flash(f"Maintenance complete: archived {archived_count} record(s) older than {days} days. They are hidden from the history log but still kept in the database.", "success")
    return redirect(url_for('admin_ticket_history'))

def fetch_report_tickets(cursor, f):
    """Loads the tickets a report period needs: created or closed in the period, plus everything still open."""
    query = """
        SELECT
            t.id, t.subject, t.description, t.ticket_type, t.status, t.assigned_group,
            t.report_date, t.assigned_date, t.closed_date, t.technician_id,
            tech.name AS tech_name,
            req.name AS requester_name,
            req.department AS requester_department
        FROM tickets t
        LEFT JOIN users req ON t.requester_id = req.id
        LEFT JOIN users tech ON t.technician_id = tech.id
    """
    params = ()
    if f.start is not None:
        query += """
        WHERE (t.report_date >= %s AND t.report_date < %s)
           OR (t.closed_date >= %s AND t.closed_date < %s)
           OR t.status IN ('Pending Assignment', 'In Progress')
        """
        params = (f.start, f.end, f.start, f.end)
    cursor.execute(query, params)
    # Problem category is worked out from each ticket's subject and description
    return reports.tag_categories(cursor.fetchall())

@app.route('/admin/reports')
def admin_reports():
    if 'user_id' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))

    f = reports.parse_filters(request.args, datetime.now())

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        tickets = reports.apply_filters(fetch_report_tickets(cursor, f), f)
    finally:
        cursor.close()
        conn.close()

    return render_template('admin_reports.html',
                           f=f,
                           period_label=reports.period_label(f),
                           kpis=reports.summary_kpis(tickets, f),
                           trend=reports.trend_series(tickets, f),
                           groups=reports.group_breakdown(tickets, f),
                           top_cats=reports.top_categories(tickets, f),
                           techs=reports.technician_breakdown(tickets, f),
                           departments=reports.department_breakdown(tickets, f),
                           # A list of pairs, because tojson would sort dict keys and scramble the bucket order
                           ages=list(reports.age_buckets(tickets, datetime.now()).items()),
                           support_groups=reports.SUPPORT_GROUPS,
                           categories=reports.PROBLEM_CATEGORIES,
                           query_string=request.query_string.decode())

@app.route('/admin/reports/export.csv')
def admin_reports_export():
    if 'user_id' not in session or session.get('role') != 'Admin':
        return redirect(url_for('login'))

    f = reports.parse_filters(request.args, datetime.now())

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        tickets = reports.apply_filters(fetch_report_tickets(cursor, f), f)
    finally:
        cursor.close()
        conn.close()

    filename = f"desklogix-report-{f.period}-{datetime.now():%Y%m%d}.csv"
    return Response(reports.tickets_to_csv(tickets, f), mimetype='text/csv',
                    headers={'Content-Disposition': f'attachment; filename={filename}'})

if __name__ == '__main__':
    # Debug mode is off unless FLASK_DEBUG=1 is set in .env
    app.run(debug=os.getenv('FLASK_DEBUG', '0') == '1')