
import os
import sqlite3
import csv
import io
from datetime import date, datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, make_response
from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# Use DATABASE_PATH if configured; otherwise use local payroll.db.
DB_PATH = os.environ.get(
    "DATABASE_PATH",
    os.path.join(BASE_DIR, "payroll.db")
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-demo-secret-key")

ROLES = ("HR_Admin", "Approver", "Employee")


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def audit(actor, action, entity, detail=""):
    with db() as con:
        con.execute(
            """INSERT INTO audit_logs(actor, role, action, entity, detail, created_at)
               VALUES(?,?,?,?,?,?)""",
            (
                actor["name"],
                actor["role"],
                action,
                entity,
                detail,
                datetime.now().isoformat(timespec="seconds")
            )
        )


def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL,
          email TEXT UNIQUE NOT NULL,
          password_hash TEXT NOT NULL,
          role TEXT NOT NULL,
          employee_id INTEGER,
          active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS employees(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          employee_code TEXT UNIQUE NOT NULL,
          name TEXT NOT NULL,
          email TEXT UNIQUE NOT NULL,
          department TEXT NOT NULL,
          designation TEXT NOT NULL,
          joining_date TEXT NOT NULL,
          status TEXT DEFAULT 'Active'
        );

        CREATE TABLE IF NOT EXISTS salaries(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          employee_id INTEGER NOT NULL,
          effective_date TEXT NOT NULL,
          basic REAL NOT NULL,
          hra REAL DEFAULT 0,
          allowances REAL DEFAULT 0,
          bonus REAL DEFAULT 0,
          overtime_rate REAL DEFAULT 0,
          pf_rate REAL DEFAULT 0,
          tds_rate REAL DEFAULT 0,
          FOREIGN KEY(employee_id) REFERENCES employees(id)
        );

        CREATE TABLE IF NOT EXISTS attendance(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          employee_id INTEGER NOT NULL,
          work_date TEXT NOT NULL,
          status TEXT NOT NULL,
          overtime_hours REAL DEFAULT 0,
          UNIQUE(employee_id, work_date),
          FOREIGN KEY(employee_id) REFERENCES employees(id)
        );

        CREATE TABLE IF NOT EXISTS payroll_runs(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          period_start TEXT NOT NULL,
          period_end TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'Draft',
          created_by TEXT NOT NULL,
          reviewed_by TEXT,
          remarks TEXT,
          created_at TEXT NOT NULL,
          reviewed_at TEXT
        );

        CREATE TABLE IF NOT EXISTS payroll_items(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          run_id INTEGER NOT NULL,
          employee_id INTEGER NOT NULL,
          payable_days REAL NOT NULL,
          total_days INTEGER NOT NULL,
          basic REAL NOT NULL,
          hra REAL NOT NULL,
          allowances REAL NOT NULL,
          bonus REAL NOT NULL,
          overtime REAL NOT NULL,
          gross REAL NOT NULL,
          pf REAL NOT NULL,
          tds REAL NOT NULL,
          net REAL NOT NULL,
          FOREIGN KEY(run_id) REFERENCES payroll_runs(id),
          FOREIGN KEY(employee_id) REFERENCES employees(id)
        );

        CREATE TABLE IF NOT EXISTS audit_logs(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          actor TEXT,
          role TEXT,
          action TEXT,
          entity TEXT,
          detail TEXT,
          created_at TEXT
        );
        """)

        if con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:

            con.execute(
                "INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
                (
                    "HR Administrator",
                    "admin@payroll.demo",
                    generate_password_hash("Admin@123"),
                    "HR_Admin"
                )
            )

            con.execute(
                "INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
                (
                    "Payroll Approver",
                    "approver@payroll.demo",
                    generate_password_hash("Approve@123"),
                    "Approver"
                )
            )

            cur = con.execute(
                """INSERT INTO employees(
                    employee_code,name,email,department,designation,joining_date
                ) VALUES(?,?,?,?,?,?)""",
                (
                    "EMP001",
                    "Aarav Sharma",
                    "employee@payroll.demo",
                    "Engineering",
                    "Software Engineer",
                    "2025-04-01"
                )
            )

            eid = cur.lastrowid

            con.execute(
                "INSERT INTO users(name,email,password_hash,role,employee_id) VALUES(?,?,?,?,?)",
                (
                    "Aarav Sharma",
                    "employee@payroll.demo",
                    generate_password_hash("Employee@123"),
                    "Employee",
                    eid
                )
            )

            con.execute(
                """INSERT INTO salaries(
                    employee_id,effective_date,basic,hra,allowances,
                    bonus,overtime_rate,pf_rate,tds_rate
                ) VALUES(?,?,?,?,?,?,?,?,?)""",
                (eid, "2026-01-01", 30000, 12000, 5000, 2000, 250, 12, 5)
            )

            for day, status in [
                ("2026-12-01", "Present"),
                ("2026-12-02", "Present"),
                ("2026-12-03", "Paid Leave"),
                ("2026-12-04", "Present"),
                ("2026-12-05", "Half-Day")
            ]:
                con.execute(
                    """INSERT INTO attendance(
                        employee_id,work_date,status,overtime_hours
                    ) VALUES(?,?,?,?)""",
                    (eid, day, status, 1 if day == "2026-12-04" else 0)
                )


# IMPORTANT: Run database initialization when Gunicorn imports this module.
init_db()


def current_user():
    return session.get("user")


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login"))
        return fn(*args, **kwargs)
    return wrapper


def roles_required(*roles):
    def deco(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not current_user():
                return redirect(url_for("login"))
            if current_user()["role"] not in roles:
                flash("You do not have permission to access that page.", "error")
                return redirect(url_for("dashboard"))
            return fn(*args, **kwargs)
        return wrapper
    return deco


@app.context_processor
def inject_globals():
    return {
        "current_user": current_user(),
        "today": date.today().isoformat()
    }


@app.route("/")
def index():
    return redirect(
        url_for("dashboard") if current_user() else url_for("login")
    )


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        with db() as con:
            user = con.execute(
                "SELECT * FROM users WHERE lower(email)=? AND active=1",
                (email,)
            ).fetchone()

        if user and check_password_hash(user["password_hash"], password):
            session["user"] = {
                "id": user["id"],
                "name": user["name"],
                "email": user["email"],
                "role": user["role"],
                "employee_id": user["employee_id"]
            }

            audit(session["user"], "LOGIN", "User", email)
            return redirect(url_for("dashboard"))

        flash("Invalid email or password, or account is inactive.", "error")

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    audit(current_user(), "LOGOUT", "User", current_user()["email"])
    session.clear()
    return redirect(url_for("login"))


@app.route("/forgot", methods=["GET", "POST"])
def forgot():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        new = request.form.get("new_password", "")

        if len(new) < 8:
            flash("New password must contain at least 8 characters.", "error")
        else:
            with db() as con:
                cur = con.execute(
                    "UPDATE users SET password_hash=? WHERE lower(email)=?",
                    (generate_password_hash(new), email)
                )

            if cur.rowcount:
                flash("Password updated. Please sign in.", "success")
                return redirect(url_for("login"))

            flash("No account found for that email.", "error")

    return render_template("forgot.html")


@app.route("/dashboard")
@login_required
def dashboard():
    u = current_user()

    with db() as con:
        if u["role"] == "Employee":
            emp = con.execute(
                "SELECT * FROM employees WHERE id=?",
                (u["employee_id"],)
            ).fetchone()

            runs = con.execute(
                """SELECT pr.*,pi.net,pi.gross,pi.id item_id
                   FROM payroll_items pi
                   JOIN payroll_runs pr ON pr.id=pi.run_id
                   WHERE pi.employee_id=? AND pr.status='Approved'
                   ORDER BY pr.id DESC LIMIT 5""",
                (u["employee_id"],)
            ).fetchall()

            att = con.execute(
                """SELECT COUNT(*) n FROM attendance
                   WHERE employee_id=? AND substr(work_date,1,7)=?""",
                (u["employee_id"], date.today().strftime("%Y-%m"))
            ).fetchone()["n"]

            return render_template(
                "dashboard.html",
                employee=emp,
                recent=runs,
                attendance_count=att
            )

        employees = con.execute(
            "SELECT COUNT(*) n FROM employees WHERE status='Active'"
        ).fetchone()["n"]

        pending = con.execute(
            "SELECT COUNT(*) n FROM payroll_runs WHERE status='Draft'"
        ).fetchone()["n"]

        latest = con.execute(
            "SELECT * FROM payroll_runs ORDER BY id DESC LIMIT 5"
        ).fetchall()

        total = con.execute(
            """SELECT COALESCE(SUM(net),0) n
               FROM payroll_items pi
               JOIN payroll_runs pr ON pr.id=pi.run_id
               WHERE pr.status='Approved'"""
        ).fetchone()["n"]

    return render_template(
        "dashboard.html",
        employee_count=employees,
        pending=pending,
        latest=latest,
        total=total
    )


@app.route("/employees", methods=["GET", "POST"])
@roles_required("HR_Admin")
def employees():
    if request.method == "POST":
        f = request.form

        try:
            with db() as con:
                cur = con.execute(
                    """INSERT INTO employees(
                        employee_code,name,email,department,designation,joining_date,status
                    ) VALUES(?,?,?,?,?,?,?)""",
                    (
                        f["employee_code"].strip(),
                        f["name"].strip(),
                        f["email"].strip().lower(),
                        f["department"].strip(),
                        f["designation"].strip(),
                        f["joining_date"],
                        f.get("status", "Active")
                    )
                )

                eid = cur.lastrowid

                con.execute(
                    """INSERT INTO users(
                        name,email,password_hash,role,employee_id
                    ) VALUES(?,?,?,?,?)""",
                    (
                        f["name"].strip(),
                        f["email"].strip().lower(),
                        generate_password_hash("Welcome@123"),
                        "Employee",
                        eid
                    )
                )

            audit(current_user(), "CREATE", "Employee", f["employee_code"])
            flash(
                "Employee saved. Initial employee login password: Welcome@123",
                "success"
            )

        except sqlite3.IntegrityError:
            flash(
                "Employee code or email already exists, or the details are invalid.",
                "error"
            )

        return redirect(url_for("employees"))

    with db() as con:
        rows = con.execute(
            """SELECT e.*,s.basic,s.hra,s.allowances
               FROM employees e
               LEFT JOIN salaries s ON s.id=(
                   SELECT MAX(id) FROM salaries WHERE employee_id=e.id
               )
               ORDER BY e.id DESC"""
        ).fetchall()

    return render_template("employees.html", employees=rows)


@app.route("/salary", methods=["GET", "POST"])
@roles_required("HR_Admin")
def salary():
    with db() as con:
        emps = con.execute(
            """SELECT id,employee_code,name FROM employees
               WHERE status='Active' ORDER BY name"""
        ).fetchall()

    if request.method == "POST":
        f = request.form

        try:
            vals = (
                int(f["employee_id"]),
                f["effective_date"],
                float(f["basic"]),
                float(f["hra"] or 0),
                float(f["allowances"] or 0),
                float(f["bonus"] or 0),
                float(f["overtime_rate"] or 0),
                float(f["pf_rate"] or 0),
                float(f["tds_rate"] or 0)
            )

            if min(vals[2:]) < 0 or vals[7] > 100 or vals[8] > 100:
                raise ValueError()

            with db() as con:
                con.execute(
                    """INSERT INTO salaries(
                        employee_id,effective_date,basic,hra,allowances,
                        bonus,overtime_rate,pf_rate,tds_rate
                    ) VALUES(?,?,?,?,?,?,?,?,?)""",
                    vals
                )

            audit(
                current_user(),
                "CONFIGURE",
                "Salary Structure",
                f"Employee ID {vals[0]}"
            )

            flash("Salary structure saved.", "success")

        except (ValueError, KeyError, sqlite3.Error):
            flash(
                "Check the employee, date and numeric salary fields. Rates must be between 0 and 100.",
                "error"
            )

        return redirect(url_for("salary"))

    with db() as con:
        rows = con.execute(
            """SELECT s.*,e.name,e.employee_code
               FROM salaries s
               JOIN employees e ON e.id=s.employee_id
               ORDER BY s.id DESC"""
        ).fetchall()

    return render_template("salary.html", employees=emps, salaries=rows)


@app.route("/attendance", methods=["GET", "POST"])
@roles_required("HR_Admin")
def attendance():
    with db() as con:
        emps = con.execute(
            """SELECT id,employee_code,name FROM employees
               WHERE status='Active' ORDER BY name"""
        ).fetchall()

    if request.method == "POST":
        f = request.form

        try:
            hours = float(f.get("overtime_hours") or 0)

            if hours < 0 or hours > 24:
                raise ValueError()

            with db() as con:
                con.execute(
                    """INSERT INTO attendance(
                        employee_id,work_date,status,overtime_hours
                    ) VALUES(?,?,?,?)""",
                    (
                        int(f["employee_id"]),
                        f["work_date"],
                        f["status"],
                        hours
                    )
                )

            audit(
                current_user(),
                "RECORD",
                "Attendance",
                f"Employee ID {f['employee_id']} on {f['work_date']}"
            )

            flash("Attendance saved.", "success")

        except (ValueError, sqlite3.IntegrityError):
            flash(
                "Invalid entry. Check the date, employee, hours, or duplicate attendance record.",
                "error"
            )

        return redirect(url_for("attendance"))

    with db() as con:
        rows = con.execute(
            """SELECT a.*,e.name,e.employee_code
               FROM attendance a
               JOIN employees e ON e.id=a.employee_id
               ORDER BY a.work_date DESC,a.id DESC LIMIT 100"""
        ).fetchall()

    return render_template(
        "attendance.html",
        employees=emps,
        records=rows
    )


def money(x):
    return round(float(x or 0), 2)


@app.route("/payroll", methods=["GET", "POST"])
@roles_required("HR_Admin")
def payroll():
    if request.method == "POST":
        start = request.form.get("period_start", "")
        end = request.form.get("period_end", "")

        try:
            ds = date.fromisoformat(start)
            de = date.fromisoformat(end)

            if de < ds:
                raise ValueError()

            days = (de - ds).days + 1

            with db() as con:
                if con.execute(
                    """SELECT COUNT(*) FROM payroll_runs
                       WHERE period_start=? AND period_end=?
                       AND status IN ('Draft','Approved')""",
                    (start, end)
                ).fetchone()[0]:
                    raise RuntimeError(
                        "An active or approved payroll run already exists for this period."
                    )

                emps = con.execute(
                    """SELECT e.*,s.* FROM employees e
                       JOIN salaries s ON s.id=(
                           SELECT id FROM salaries
                           WHERE employee_id=e.id AND effective_date<=?
                           ORDER BY effective_date DESC,id DESC LIMIT 1
                       )
                       WHERE e.status='Active'""",
                    (end,)
                ).fetchall()

                if not emps:
                    raise RuntimeError(
                        "No active employees with an effective salary structure were found."
                    )

                cur = con.execute(
                    """INSERT INTO payroll_runs(
                        period_start,period_end,status,created_by,created_at
                    ) VALUES(?,?,?,?,?)""",
                    (
                        start,
                        end,
                        "Draft",
                        current_user()["name"],
                        datetime.now().isoformat(timespec="seconds")
                    )
                )

                run_id = cur.lastrowid

                for e in emps:
                    att = con.execute(
                        """SELECT status, SUM(overtime_hours) ot
                           FROM attendance
                           WHERE employee_id=? AND work_date BETWEEN ? AND ?
                           GROUP BY status""",
                        (e["id"], start, end)
                    ).fetchall()

                    counts = {
                        "Present": 0,
                        "Paid Leave": 0,
                        "Half-Day": 0,
                        "Absent": 0
                    }

                    overtime = 0

                    for a in att:
                        counts[a["status"]] = counts.get(a["status"], 0) + 1
                        overtime += float(a["ot"] or 0)

                    payable = (
                        counts["Present"]
                        + counts["Paid Leave"]
                        + 0.5 * counts["Half-Day"]
                    )

                    factor = min(1.0, payable / days)

                    basic = money(e["basic"] * factor)
                    hra = money(e["hra"] * factor)
                    allowances = money(e["allowances"] * factor)
                    bonus = money(e["bonus"] * factor)
                    otpay = money(overtime * e["overtime_rate"])

                    gross = money(
                        basic + hra + allowances + bonus + otpay
                    )

                    pf = money(basic * e["pf_rate"] / 100)
                    tds = money(gross * e["tds_rate"] / 100)
                    net = money(gross - pf - tds)

                    con.execute(
                        """INSERT INTO payroll_items(
                            run_id,employee_id,payable_days,total_days,
                            basic,hra,allowances,bonus,overtime,gross,pf,tds,net
                        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            run_id,
                            e["id"],
                            payable,
                            days,
                            basic,
                            hra,
                            allowances,
                            bonus,
                            otpay,
                            gross,
                            pf,
                            tds,
                            net
                        )
                    )

            audit(
                current_user(),
                "CREATE",
                "Payroll Run",
                f"Run #{run_id}: {start} to {end}"
            )

            flash(
                f"Draft payroll run #{run_id} created for {len(emps)} employee(s).",
                "success"
            )

        except RuntimeError as ex:
            flash(str(ex), "error")

        except Exception:
            flash(
                "Could not create payroll run. Check the period and salary/attendance data.",
                "error"
            )

        return redirect(url_for("payroll"))

    with db() as con:
        runs = con.execute(
            """SELECT r.*,COUNT(i.id) employees,
                      COALESCE(SUM(i.net),0) net_total
               FROM payroll_runs r
               LEFT JOIN payroll_items i ON i.run_id=r.id
               GROUP BY r.id
               ORDER BY r.id DESC"""
        ).fetchall()

    return render_template("payroll.html", runs=runs)


@app.route("/payroll/<int:run_id>")
@login_required
def payroll_detail(run_id):
    with db() as con:
        run = con.execute(
            "SELECT * FROM payroll_runs WHERE id=?",
            (run_id,)
        ).fetchone()

        if not run:
            return "Payroll run not found", 404

        if current_user()["role"] == "Employee":
            return "Forbidden", 403

        items = con.execute(
            """SELECT pi.*,e.name,e.employee_code,e.department
               FROM payroll_items pi
               JOIN employees e ON e.id=pi.employee_id
               WHERE pi.run_id=? ORDER BY e.name""",
            (run_id,)
        ).fetchall()

    return render_template(
        "payroll_detail.html",
        run=run,
        items=items
    )


@app.route("/payroll/<int:run_id>/decision", methods=["POST"])
@roles_required("Approver")
def decision(run_id):
    status = request.form.get("status")
    remarks = request.form.get("remarks", "").strip()

    if status not in ("Approved", "Rejected") or (
        status == "Rejected" and not remarks
    ):
        flash(
            "Choose a valid decision. A rejection requires remarks.",
            "error"
        )
        return redirect(url_for("payroll_detail", run_id=run_id))

    with db() as con:
        run = con.execute(
            "SELECT * FROM payroll_runs WHERE id=?",
            (run_id,)
        ).fetchone()

        if not run or run["status"] != "Draft":
            flash("Only Draft payroll runs can be reviewed.", "error")

        else:
            con.execute(
                """UPDATE payroll_runs
                   SET status=?,reviewed_by=?,remarks=?,reviewed_at=?
                   WHERE id=?""",
                (
                    status,
                    current_user()["name"],
                    remarks,
                    datetime.now().isoformat(timespec="seconds"),
                    run_id
                )
            )

            audit(
                current_user(),
                status.upper(),
                "Payroll Run",
                f"Run #{run_id}: {remarks}"
            )

            flash(
                f"Payroll run #{run_id} {status.lower()}.",
                "success"
            )

    return redirect(url_for("payroll_detail", run_id=run_id))


@app.route("/payslips")
@login_required
def payslips():
    u = current_user()

    with db() as con:
        if u["role"] == "Employee":
            rows = con.execute(
                """SELECT pi.*,e.name,e.employee_code,
                          r.period_start,r.period_end,r.id run_id
                   FROM payroll_items pi
                   JOIN payroll_runs r ON r.id=pi.run_id
                   JOIN employees e ON e.id=pi.employee_id
                   WHERE pi.employee_id=? AND r.status='Approved'
                   ORDER BY r.id DESC""",
                (u["employee_id"],)
            ).fetchall()

        else:
            rows = con.execute(
                """SELECT pi.*,e.name,e.employee_code,
                          r.period_start,r.period_end,r.id run_id
                   FROM payroll_items pi
                   JOIN payroll_runs r ON r.id=pi.run_id
                   JOIN employees e ON e.id=pi.employee_id
                   WHERE r.status='Approved'
                   ORDER BY r.id DESC"""
            ).fetchall()

    return render_template("payslips.html", payslips=rows)


@app.route("/payslip/<int:item_id>")
@login_required
def payslip(item_id):
    with db() as con:
        item = con.execute(
            """SELECT pi.*,e.name,e.employee_code,e.department,
                      e.designation,e.email,r.period_start,r.period_end,r.status
               FROM payroll_items pi
               JOIN employees e ON e.id=pi.employee_id
               JOIN payroll_runs r ON r.id=pi.run_id
               WHERE pi.id=?""",
            (item_id,)
        ).fetchone()

    if not item or item["status"] != "Approved":
        return "Payslip not available until payroll is approved.", 403

    if (
        current_user()["role"] == "Employee"
        and item["employee_id"] != current_user()["employee_id"]
    ):
        return "You cannot view another employee's payslip.", 403

    return render_template("payslip.html", p=item)


@app.route("/reports")
@roles_required("HR_Admin", "Approver")
def reports():
    with db() as con:
        rows = con.execute(
            """SELECT e.employee_code,e.name,e.department,
                      r.period_start,r.period_end,
                      pi.gross,pi.pf,pi.tds,pi.net
               FROM payroll_items pi
               JOIN employees e ON e.id=pi.employee_id
               JOIN payroll_runs r ON r.id=pi.run_id
               WHERE r.status='Approved'
               ORDER BY r.id DESC"""
        ).fetchall()

    return render_template("reports.html", rows=rows)


@app.route("/reports.csv")
@roles_required("HR_Admin", "Approver")
def reports_csv():
    with db() as con:
        rows = con.execute(
            """SELECT e.employee_code,e.name,e.department,
                      r.period_start,r.period_end,
                      pi.gross,pi.pf,pi.tds,pi.net
               FROM payroll_items pi
               JOIN employees e ON e.id=pi.employee_id
               JOIN payroll_runs r ON r.id=pi.run_id
               WHERE r.status='Approved'
               ORDER BY r.id DESC"""
        ).fetchall()

    output = io.StringIO()
    w = csv.writer(output)

    w.writerow([
        "Employee ID",
        "Employee",
        "Department",
        "Period Start",
        "Period End",
        "Gross (INR)",
        "PF (INR)",
        "TDS (INR)",
        "Net (INR)"
    ])

    for r in rows:
        w.writerow(list(r))

    response = make_response(output.getvalue())
    response.headers["Content-Type"] = "text/csv"
    response.headers["Content-Disposition"] = (
        "attachment; filename=payroll_report.csv"
    )

    return response


@app.route("/audit")
@roles_required("HR_Admin", "Approver")
def audit_view():
    with db() as con:
        rows = con.execute(
            "SELECT * FROM audit_logs ORDER BY id DESC LIMIT 300"
        ).fetchall()

    return render_template("audit.html", logs=rows)


if __name__ == "__main__":
    app.run(debug=True)
