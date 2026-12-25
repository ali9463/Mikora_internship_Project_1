import os
import sqlite3
from datetime import datetime
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, flash, session, abort
from werkzeug.security import generate_password_hash, check_password_hash

try:
    from ml.predict import predict_score
    ML_IMPORT_ERROR = None
except Exception as exc:
    predict_score = None
    ML_IMPORT_ERROR = str(exc)

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, 'instance')
os.makedirs(INSTANCE_DIR, exist_ok=True)
DB_PATH = os.path.join(INSTANCE_DIR, 'student_performance.db')

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'change-this-secret-key-before-deployment')
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

ADMIN_EMAIL = 'admin@portal.com'
ADMIN_PASSWORD = 'admin'


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def init_db():
    with get_db() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('student','teacher','admin')),
            approved INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS submissions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            hours_studied REAL NOT NULL,
            attendance REAL NOT NULL,
            previous_scores REAL NOT NULL,
            tutoring_sessions INTEGER NOT NULL,
            notes TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
            rejection_reason TEXT DEFAULT '',
            predicted_score REAL,
            reviewed_by INTEGER,
            created_at TEXT NOT NULL,
            reviewed_at TEXT,
            FOREIGN KEY(student_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(reviewed_by) REFERENCES users(id) ON DELETE SET NULL
        );
        ''')
        admin = db.execute('SELECT id FROM users WHERE email=?', (ADMIN_EMAIL,)).fetchone()
        if not admin:
            db.execute('INSERT INTO users(name,email,password_hash,role,approved,created_at) VALUES(?,?,?,?,?,?)',
                       ('System Administrator', ADMIN_EMAIL, generate_password_hash(ADMIN_PASSWORD), 'admin', 1, datetime.now().isoformat(timespec='seconds')))


def login_required(role=None):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not session.get('user_id'):
                return redirect(url_for('login'))
            if role and session.get('role') != role:
                abort(403)
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def current_user():
    if not session.get('user_id'):
        return None
    with get_db() as db:
        return db.execute('SELECT id,name,email,role,approved FROM users WHERE id=?', (session['user_id'],)).fetchone()


@app.context_processor
def inject_user():
    return {'current_user': current_user()}


@app.route('/')
def index():
    if session.get('user_id'):
        role = session.get('role')
        return redirect(url_for({'student':'student_dashboard','teacher':'teacher_dashboard','admin':'admin_dashboard'}.get(role, 'login')))
    return render_template('landing.html')


@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        name = request.form.get('name','').strip()
        email = request.form.get('email','').strip().lower()
        password = request.form.get('password','')
        role = request.form.get('role','student')
        if not name or not email or len(password) < 8 or role not in ('student','teacher'):
            flash('Please complete all required fields. Password must be at least 8 characters.', 'error')
            return render_template('register.html')
        approved = 1 if role == 'student' else 0
        try:
            with get_db() as db:
                db.execute('INSERT INTO users(name,email,password_hash,role,approved,created_at) VALUES(?,?,?,?,?,?)',
                           (name,email,generate_password_hash(password),role,approved,datetime.now().isoformat(timespec='seconds')))
            if role == 'teacher':
                flash('Teacher registration submitted. Admin approval is required before login.', 'success')
            else:
                flash('Account created successfully. You can now log in.', 'success')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('This email is already registered.', 'error')
    return render_template('register.html')


@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email','').strip().lower()
        password = request.form.get('password','')
        with get_db() as db:
            user = db.execute('SELECT * FROM users WHERE email=?', (email,)).fetchone()
        if not user or not check_password_hash(user['password_hash'], password):
            flash('Incorrect email or password.', 'error')
        elif not user['approved']:
            flash('Your teacher account is awaiting admin approval.', 'warning')
        else:
            session.clear()
            session['user_id'] = user['id']
            session['role'] = user['role']
            session['name'] = user['name']
            return redirect(url_for({'student':'student_dashboard','teacher':'teacher_dashboard','admin':'admin_dashboard'}[user['role']]))
    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out.', 'success')
    return redirect(url_for('login'))


def refresh_missing_predictions():
    """Repair approved legacy submissions whose prediction was never saved."""
    if predict_score is None:
        return ML_IMPORT_ERROR or 'ML prediction module could not be imported.'
    try:
        with get_db() as db:
            missing = db.execute("SELECT id,hours_studied,attendance,previous_scores,tutoring_sessions FROM submissions WHERE status='approved' AND predicted_score IS NULL").fetchall()
            for row in missing:
                score = predict_score(row['hours_studied'], row['attendance'], row['previous_scores'], row['tutoring_sessions'])
                db.execute('UPDATE submissions SET predicted_score=? WHERE id=?', (score, row['id']))
        return None
    except Exception as exc:
        app.logger.exception('Could not generate or repair ML predictions')
        return str(exc)


@app.route('/student/dashboard')
@login_required('student')
def student_dashboard():
    ml_error = refresh_missing_predictions()
    with get_db() as db:
        submissions = db.execute('SELECT * FROM submissions WHERE student_id=? ORDER BY id DESC', (session['user_id'],)).fetchall()
        latest_approved = db.execute("SELECT * FROM submissions WHERE student_id=? AND status='approved' AND predicted_score IS NOT NULL ORDER BY reviewed_at DESC LIMIT 1", (session['user_id'],)).fetchone()
        pending_count = db.execute("SELECT COUNT(*) AS n FROM submissions WHERE student_id=? AND status='pending'", (session['user_id'],)).fetchone()['n']
    return render_template('student_dashboard.html', submissions=submissions, latest=latest_approved, pending_count=pending_count, ml_error=ml_error)


@app.route('/student/submit', methods=['GET','POST'])
@login_required('student')
def submit_performance():
    if request.method == 'POST':
        try:
            hours = float(request.form.get('hours_studied',''))
            attendance = float(request.form.get('attendance',''))
            previous = float(request.form.get('previous_scores',''))
            tutoring = int(request.form.get('tutoring_sessions',''))
            notes = request.form.get('notes','').strip()
            if not (0 <= hours <= 24 and 0 <= attendance <= 100 and 0 <= previous <= 100 and 0 <= tutoring <= 50):
                raise ValueError
        except (TypeError, ValueError):
            flash('Enter valid values: study hours 0–24, attendance and previous score 0–100, tutoring 0–50.', 'error')
            return render_template('submit_performance.html')
        with get_db() as db:
            db.execute('''INSERT INTO submissions(student_id,hours_studied,attendance,previous_scores,tutoring_sessions,notes,status,created_at)
                          VALUES(?,?,?,?,?,?,?,?)''',
                       (session['user_id'],hours,attendance,previous,tutoring,notes,'pending',datetime.now().isoformat(timespec='seconds')))
        flash('Your performance data has been submitted for teacher review.', 'success')
        return redirect(url_for('student_dashboard'))
    return render_template('submit_performance.html')


@app.route('/student/submission/<int:submission_id>')
@login_required('student')
def student_submission(submission_id):
    with get_db() as db:
        item = db.execute('SELECT * FROM submissions WHERE id=? AND student_id=?', (submission_id,session['user_id'])).fetchone()
    if not item:
        abort(404)
    return render_template('student_submission.html', item=item)


@app.route('/teacher/dashboard')
@login_required('teacher')
def teacher_dashboard():
    ml_error = refresh_missing_predictions()
    with get_db() as db:
        submissions = db.execute('''SELECT s.*,u.name AS student_name,u.email AS student_email
            FROM submissions s JOIN users u ON u.id=s.student_id ORDER BY
            CASE s.status WHEN 'pending' THEN 0 ELSE 1 END, s.id DESC''').fetchall()
        counts = {r['status']:r['n'] for r in db.execute('SELECT status,COUNT(*) AS n FROM submissions GROUP BY status').fetchall()}
        counts.setdefault('pending',0); counts.setdefault('approved',0); counts.setdefault('rejected',0)
    return render_template('teacher_dashboard.html', submissions=submissions, counts=counts, ml_error=ml_error)


@app.route('/teacher/review/<int:submission_id>', methods=['GET','POST'])
@login_required('teacher')
def review_submission(submission_id):
    with get_db() as db:
        item = db.execute('SELECT s.*,u.name AS student_name,u.email AS student_email FROM submissions s JOIN users u ON u.id=s.student_id WHERE s.id=?', (submission_id,)).fetchone()
    if not item:
        abort(404)
    if request.method == 'POST':
        action = request.form.get('action')
        reason = request.form.get('rejection_reason','').strip()
        if item['status'] != 'pending':
            flash('This submission has already been reviewed.', 'warning')
            return redirect(url_for('teacher_dashboard'))
        if action == 'reject' and not reason:
            flash('A rejection reason is required.', 'error')
            return render_template('review_submission.html', item=item)
        if action == 'approve':
            if predict_score is None:
                flash(f'ML module is unavailable: {ML_IMPORT_ERROR or "check NumPy, scikit-learn and joblib installation"}', 'error')
                return redirect(url_for('review_submission', submission_id=submission_id))
            try:
                prediction = predict_score(item['hours_studied'], item['attendance'], item['previous_scores'], item['tutoring_sessions'])
            except Exception as exc:
                app.logger.exception('ML prediction failed during teacher approval')
                flash(f'ML prediction failed, so this submission was NOT approved. Error: {exc}', 'error')
                return redirect(url_for('review_submission', submission_id=submission_id))
            with get_db() as db:
                db.execute("UPDATE submissions SET status='approved',predicted_score=?,reviewed_by=?,reviewed_at=?,rejection_reason='' WHERE id=? AND status='pending'",
                           (prediction,session['user_id'],datetime.now().isoformat(timespec='seconds'),submission_id))
            flash('Submission approved. ML prediction is now available to the student.', 'success')
        elif action == 'reject':
            with get_db() as db:
                db.execute("UPDATE submissions SET status='rejected',rejection_reason=?,reviewed_by=?,reviewed_at=? WHERE id=? AND status='pending'",
                           (reason,session['user_id'],datetime.now().isoformat(timespec='seconds'),submission_id))
            flash('Submission rejected. The student can see your reason and submit corrected data.', 'success')
        else:
            flash('Choose approve or reject.', 'error')
        return redirect(url_for('teacher_dashboard'))
    return render_template('review_submission.html', item=item)


@app.route('/admin/dashboard')
@login_required('admin')
def admin_dashboard():
    with get_db() as db:
        stats = {}
        for role in ('student','teacher'):
            stats[role] = db.execute('SELECT COUNT(*) AS n FROM users WHERE role=?', (role,)).fetchone()['n']
        stats['pending_teachers'] = db.execute("SELECT COUNT(*) AS n FROM users WHERE role='teacher' AND approved=0").fetchone()['n']
        stats['submissions'] = db.execute('SELECT COUNT(*) AS n FROM submissions').fetchone()['n']
        stats['approved'] = db.execute("SELECT COUNT(*) AS n FROM submissions WHERE status='approved'").fetchone()['n']
        users = db.execute("SELECT id,name,email,role,approved,created_at FROM users WHERE role!='admin' ORDER BY id DESC").fetchall()
    return render_template('admin_dashboard.html', stats=stats, users=users)


@app.route('/admin/teacher/<int:user_id>/approve', methods=['POST'])
@login_required('admin')
def approve_teacher(user_id):
    with get_db() as db:
        db.execute("UPDATE users SET approved=1 WHERE id=? AND role='teacher'", (user_id,))
    flash('Teacher account approved.', 'success')
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/user/<int:user_id>/delete', methods=['POST'])
@login_required('admin')
def delete_user(user_id):
    with get_db() as db:
        db.execute("DELETE FROM users WHERE id=? AND role IN ('student','teacher')", (user_id,))
    flash('Account deleted.', 'success')
    return redirect(url_for('admin_dashboard'))


@app.errorhandler(403)
def forbidden(_):
    return render_template('error.html', code=403, message='You do not have permission to access this page.'), 403


@app.errorhandler(404)
def not_found(_):
    return render_template('error.html', code=404, message='The requested page was not found.'), 404


if __name__ == '__main__':
    init_db()
    app.run(debug=True)
