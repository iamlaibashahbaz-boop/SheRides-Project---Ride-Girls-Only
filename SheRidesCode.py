#===============Libraries Used In My Project===============

import hashlib
import json
import math
import os
import random
import sqlite3
import threading
import tkinter as tk
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from tkinter import ttk, messagebox, filedialog
from urllib.parse import quote, urlparse, parse_qs

# ==========================================================
# SHERIDES - CROSS-NETWORK RIDE BOOKING SYSTEM
# Works across different networks 
# Persistent Login + Online Payments
# ==========================================================

DB_NAME = os.environ.get("SHERIDES_DB_NAME", "sherides_merged.db")
BIND_HOST = os.environ.get("SHERIDES_BIND_HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", os.environ.get("SHERIDES_PORT", "8000")))

# Set RUN_EMBEDDED_SERVER = False on client laptops when pointing
# SERVER_URL to a shared public/cloud server URL (works on any network).
RUN_EMBEDDED_SERVER = os.environ.get("SHERIDES_RUN_SERVER", "true").lower() in ("1", "true", "yes")

# Replace with your shared/public server URL so Jazz, Telenor, and any
# other network can reach the exact same database (e.g., https://your-app.onrender.com)
SERVER_URL = os.environ.get("SHERIDES_SERVER_URL", f"http://127.0.0.1:{PORT}").rstrip("/")

ICON_PATH = r"C:\Users\hp\Downloads\Project_logo.ico"

ACCOUNT_TYPES = ["JazzCash", "EasyPaisa", "Bank Account"]

#===============COLOR THEME===============

BG = "#F8F0FC"          # very light lavender background
PANEL = "#F1E4F7"       # pale pink-purple panels
PURPLE = "#9B4B9F"      # logo-like purple
DARK_PURPLE = "#68427F" # deep purple for headings
INDIGO = "#5D68AE"      # blue-purple
TEAL = "#35B5AD"        # teal accent from logo
WHITE = "#FFFFFF"
TEXT = "#40334B"
LIGHT_TEAL = "#E2F5F2"
DANGER = "#B94C78"

#===============SERVER & DATABASE===============


def current_time():
    """Return the current date and time."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def record_server_event_on_cursor(cursor, event_type, actor_role, actor_name, details, synced_status="STORED_ON_SERVER"):
    """Append an audit record with a SHA-256 hash to server_trust_store."""
    ts = current_time()
    raw_payload = f"{event_type}|{actor_role}|{actor_name}|{details}|{ts}"
    digest = hashlib.sha256(raw_payload.encode("utf-8")).hexdigest()[:16]
    cursor.execute("""
        INSERT INTO server_trust_store
        (event_type, actor_role, actor_name, details, record_hash, synced_status, event_time)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (event_type, actor_role, actor_name, details, digest, synced_status, ts))
    return ts


def init_db():
    """Initialize SQLite tables and run safe migrations on the server."""
    conn = sqlite3.connect(DB_NAME, check_same_thread=False)
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        role TEXT,
        name TEXT,
        father_name TEXT,
        phone TEXT,
        email TEXT,
        dob TEXT,
        cnic TEXT,
        account_type TEXT,
        account_number TEXT,
        license_number TEXT,
        bike_reg_number TEXT,
        department TEXT,
        university TEXT,
        photo TEXT,
        registered_at TEXT,
        updated_at TEXT
    )
    """)

    cursor.execute("PRAGMA table_info(users)")
    existing_user_cols = [col[1] for col in cursor.fetchall()]
    for col_name, col_type in [
        ("father_name", "TEXT"),
        ("cnic", "TEXT"),
        ("account_type", "TEXT"),
        ("account_number", "TEXT"),
        ("license_number", "TEXT"),
        ("bike_reg_number", "TEXT"),
        ("updated_at", "TEXT")
    ]:
        if col_name not in existing_user_cols:
            cursor.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_type}")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS rides (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        customer TEXT,
        rider TEXT,
        pickup TEXT,
        destination TEXT,
        distance REAL,
        fare REAL,
        admin_commission REAL,
        rider_earning REAL,
        ride_status TEXT,
        customer_confirmed TEXT,
        payment_status TEXT DEFAULT 'Unpaid',
        payment_ref TEXT,
        ride_time TEXT
    )
    """)

    cursor.execute("PRAGMA table_info(rides)")
    existing_ride_cols = [col[1] for col in cursor.fetchall()]
    for col_name, col_type in [
        ("admin_commission", "REAL DEFAULT 0.0"),
        ("rider_earning", "REAL DEFAULT 0.0"),
        ("customer_confirmed", "TEXT DEFAULT 'Pending'"),
        ("payment_status", "TEXT DEFAULT 'Unpaid'"),
        ("payment_ref", "TEXT")
    ]:
        if col_name not in existing_ride_cols:
            cursor.execute(f"ALTER TABLE rides ADD COLUMN {col_name} {col_type}")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        txn_ref TEXT,
        ride_id INTEGER,
        customer_name TEXT,
        payer_account_type TEXT,
        payer_account_number TEXT,
        rider_name TEXT,
        rider_account_type TEXT,
        rider_account_number TEXT,
        admin_name TEXT,
        admin_account_type TEXT,
        admin_account_number TEXT,
        total_amount REAL,
        rider_amount REAL,
        admin_amount REAL,
        payment_method TEXT,
        payment_status TEXT,
        paid_at TEXT
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS alerts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        message TEXT,
        alert_time TEXT
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS support_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender_name TEXT,
        sender_role TEXT,
        contact_info TEXT,
        subject TEXT,
        message TEXT,
        status TEXT DEFAULT 'Open',
        created_at TEXT
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS server_trust_store (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_type TEXT,
        actor_role TEXT,
        actor_name TEXT,
        details TEXT,
        record_hash TEXT,
        synced_status TEXT,
        event_time TEXT
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS app_session (
        session_key TEXT PRIMARY KEY,
        user_id INTEGER,
        role TEXT,
        email TEXT,
        cnic TEXT,
        updated_at TEXT
    )
    """)

    conn.commit()
    conn.close()


def session_key_for_role(role):
    role_clean = (role or "").strip().lower()
    if role_clean == "admin":
        return "active_admin"
    if role_clean == "customer":
        return "active_customer"
    if role_clean == "rider":
        return "active_rider"
    return f"active_{role_clean}"


class SheRidesMergedHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _send_json(self, status_code, payload):
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode("utf-8"))

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        conn = sqlite3.connect(DB_NAME, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        try:
            if path == "/health":
                self._send_json(200, {"status": "online", "time": current_time()})
            elif path == "/users":
                role = params.get("role", [None])[0]
                if role:
                    cursor.execute("SELECT * FROM users WHERE role=? ORDER BY id DESC", (role,))
                else:
                    cursor.execute("SELECT * FROM users ORDER BY id DESC")
                self._send_json(200, {"users": [dict(r) for r in cursor.fetchall()]})
            elif path == "/user":
                uid = params.get("id", [None])[0]
                cursor.execute("SELECT * FROM users WHERE id=?", (uid,))
                row = cursor.fetchone()
                if row:
                    self._send_json(200, {"user": dict(row)})
                else:
                    self._send_json(404, {"error": "User not found"})
            elif path == "/rides":
                cursor.execute("SELECT * FROM rides ORDER BY id DESC")
                self._send_json(200, {"rides": [dict(r) for r in cursor.fetchall()]})
            elif path == "/payments":
                cursor.execute("SELECT * FROM payments ORDER BY id DESC")
                self._send_json(200, {"payments": [dict(r) for r in cursor.fetchall()]})
            elif path == "/alerts":
                cursor.execute("SELECT * FROM alerts ORDER BY id DESC")
                self._send_json(200, {"alerts": [dict(r) for r in cursor.fetchall()]})
            elif path == "/support_messages":
                cursor.execute("SELECT * FROM support_messages ORDER BY id DESC")
                self._send_json(200, {"messages": [dict(r) for r in cursor.fetchall()]})
            elif path == "/trust_store":
                cursor.execute("SELECT * FROM server_trust_store ORDER BY id DESC")
                self._send_json(200, {"records": [dict(r) for r in cursor.fetchall()]})
            elif path == "/admin_session":
                cursor.execute("SELECT * FROM app_session WHERE session_key='active_admin'")
                sess = cursor.fetchone()
                if sess and sess["user_id"]:
                    cursor.execute("SELECT * FROM users WHERE id=? AND role='Admin'", (sess["user_id"],))
                    admin_user = cursor.fetchone()
                    if admin_user:
                        self._send_json(200, {
                            "authenticated": True,
                            "admin": dict(admin_user),
                            "logged_in_at": sess["updated_at"]
                        })
                        return
                self._send_json(200, {"authenticated": False, "admin": None})
            elif path == "/role_session":
                role = (params.get("role", [""])[0] or "").strip()
                s_key = session_key_for_role(role)
                cursor.execute("SELECT * FROM app_session WHERE session_key=?", (s_key,))
                sess = cursor.fetchone()
                if sess and sess["user_id"]:
                    cursor.execute("SELECT * FROM users WHERE id=? AND role=?", (sess["user_id"], role))
                    u_row = cursor.fetchone()
                    if u_row:
                        self._send_json(200, {
                            "authenticated": True,
                            "user": dict(u_row),
                            "logged_in_at": sess["updated_at"]
                        })
                        return
                self._send_json(200, {"authenticated": False, "user": None})
            else:
                self._send_json(404, {"error": "Endpoint not found"})
        finally:
            conn.close()

    def do_POST(self):
        content_length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(content_length).decode("utf-8")
        data = json.loads(raw_body) if raw_body else {}

        conn = sqlite3.connect(DB_NAME, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()

        try:
            if self.path == "/register":
                reg_time = current_time()
                role = data["role"].strip()
                name = data["name"].strip()
                father = data.get("father_name", "").strip()
                phone = data["phone"].strip()
                email = data["email"].strip()
                dob = data["dob"].strip()
                cnic = data["cnic"].strip()
                account_type = data.get("account_type", "").strip()
                account_number = data.get("account_number", "").strip()
                lic = data.get("license_number", "").strip()
                bike = data.get("bike_reg_number", "").strip().upper()
                dept = data.get("department", "").strip()
                uni = data.get("university", "").strip()
                photo = data.get("photo", "").strip()

                if not account_type or not account_number:
                    self._send_json(400, {"error": "Payment account type and account number are required."})
                    return

                cursor.execute("""
                    INSERT INTO users
                    (role, name, father_name, phone, email, dob, cnic,
                     account_type, account_number, license_number, bike_reg_number,
                     department, university, photo, registered_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    role, name, father, phone, email, dob, cnic,
                    account_type, account_number, lic, bike,
                    dept, uni, photo, reg_time, reg_time
                ))
                new_user_id = cursor.lastrowid

                detail_str = (
                    f"Registered at {reg_time} (User ID: {new_user_id}) | Name: {name} | "
                    f"Father Name: {father or 'N/A'} | Phone: {phone} | Email: {email} | "
                    f"DOB: {dob} | CNIC: {cnic} | Account: {account_type} ({account_number}) | "
                    f"Dept: {dept or 'N/A'} | Uni: {uni or 'N/A'}"
                    + (f" | License: {lic or 'N/A'} | Bike Reg: {bike or 'N/A'}" if role == "Rider" else "")
                )
                record_server_event_on_cursor(
                    cursor,
                    event_type=f"{role.upper()}_REGISTRATION",
                    actor_role=role,
                    actor_name=name,
                    details=detail_str
                )
                conn.commit()
                self._send_json(201, {
                    "message": "Registered",
                    "user_id": new_user_id,
                    "registered_at": reg_time
                })

            elif self.path == "/login":
                role = data.get("role", "").strip()
                email = data.get("email", "").strip()
                cnic = data.get("cnic", "").strip()

                cursor.execute(
                    "SELECT * FROM users WHERE role=? AND LOWER(email)=LOWER(?) AND cnic=?",
                    (role, email, cnic)
                )
                user = cursor.fetchone()
                if user:
                    login_ts = current_time()
                    s_key = session_key_for_role(role)
                    cursor.execute("""
                        INSERT OR REPLACE INTO app_session
                        (session_key, user_id, role, email, cnic, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (s_key, user["id"], role, user["email"], user["cnic"], login_ts))

                    rider_extra = ""
                    if role == "Rider":
                        rider_extra = (
                            f" | License: {user['license_number'] or 'N/A'}"
                            f" | Bike Reg: {user['bike_reg_number'] or 'N/A'}"
                        )

                    detail_str = (
                        f"Logged in at {login_ts} (User ID: {user['id']}) | Name: {user['name']} | "
                        f"Father Name: {user['father_name'] or 'N/A'} | Phone: {user['phone']} | "
                        f"Email: {user['email']} | DOB: {user['dob'] or 'N/A'} | CNIC: {user['cnic']} | "
                        f"Account: {user['account_type'] or 'N/A'} ({user['account_number'] or 'N/A'}) | "
                        f"Dept: {user['department'] or 'N/A'} | Uni: {user['university'] or 'N/A'}{rider_extra}"
                    )
                    record_server_event_on_cursor(
                        cursor,
                        event_type=f"{role.upper()}_LOGIN",
                        actor_role=role,
                        actor_name=user["name"],
                        details=detail_str
                    )
                    conn.commit()
                    self._send_json(200, {
                        "authenticated": True,
                        "user": dict(user),
                        "logged_in_at": login_ts
                    })
                else:
                    self._send_json(401, {"authenticated": False, "error": "Invalid Role, Email, or 13-digit CNIC"})

            elif self.path == "/logout_log":
                role = data.get("role", "User").strip()
                name = data.get("name", "Unknown").strip()
                logout_ts = current_time()
                s_key = session_key_for_role(role)
                cursor.execute("DELETE FROM app_session WHERE session_key=?", (s_key,))
                record_server_event_on_cursor(
                    cursor,
                    event_type=f"{role.upper()}_LOGOUT",
                    actor_role=role,
                    actor_name=name,
                    details=f"Logged out manually at {logout_ts}"
                )
                conn.commit()
                self._send_json(200, {"logged_out": True, "logged_out_at": logout_ts})

            elif self.path == "/update_profile":
                uid = data.get("id")
                cursor.execute("SELECT * FROM users WHERE id=?", (uid,))
                existing = cursor.fetchone()
                if not existing:
                    self._send_json(404, {"error": "User record not found"})
                    return

                upd_time = current_time()
                role = existing["role"]
                name = data.get("name", existing["name"]).strip()
                father = data.get("father_name", existing["father_name"] or "").strip()
                phone = data.get("phone", existing["phone"]).strip()
                email = data.get("email", existing["email"]).strip()
                dob = data.get("dob", existing["dob"]).strip()
                cnic = data.get("cnic", existing["cnic"]).strip()
                account_type = data.get("account_type", existing["account_type"] or "").strip()
                account_number = data.get("account_number", existing["account_number"] or "").strip()
                lic = data.get("license_number", existing["license_number"] or "").strip()
                bike = data.get("bike_reg_number", existing["bike_reg_number"] or "").strip().upper()
                dept = data.get("department", existing["department"] or "").strip()
                uni = data.get("university", existing["university"] or "").strip()
                photo = data.get("photo", existing["photo"] or "").strip()

                if not account_type or not account_number:
                    self._send_json(400, {"error": "Payment account type and account number are required."})
                    return

                cursor.execute("""
                    UPDATE users
                    SET name=?, father_name=?, phone=?, email=?, dob=?, cnic=?,
                        account_type=?, account_number=?, license_number=?, bike_reg_number=?,
                        department=?, university=?, photo=?, updated_at=?
                    WHERE id=?
                """, (
                    name, father, phone, email, dob, cnic,
                    account_type, account_number, lic, bike,
                    dept, uni, photo, upd_time, uid
                ))

                detail_str = (
                    f"Updated Profile (ID: {uid}) | Name: {name} | Father Name: {father or 'N/A'} | "
                    f"Phone: {phone} | Email: {email} | DOB: {dob} | CNIC: {cnic} | "
                    f"Account: {account_type} ({account_number}) | "
                    f"Dept: {dept or 'N/A'} | Uni: {uni or 'N/A'}"
                    + (f" | License: {lic or 'N/A'} | Bike Reg: {bike or 'N/A'}" if role == "Rider" else "")
                )
                record_server_event_on_cursor(
                    cursor,
                    event_type="PROFILE_UPDATED",
                    actor_role=role,
                    actor_name=name,
                    details=detail_str
                )

                cursor.execute("SELECT * FROM users WHERE id=?", (uid,))
                updated_user = dict(cursor.fetchone())
                conn.commit()
                self._send_json(200, {"message": "Profile updated", "updated_at": upd_time, "user": updated_user})

            elif self.path == "/contact_admin":
                created_at = current_time()
                sender_name = data.get("sender_name", "Anonymous").strip()
                sender_role = data.get("sender_role", "Guest").strip()
                contact_info = data.get("contact_info", "").strip()
                subject = data.get("subject", "General Inquiry").strip()
                message = data.get("message", "").strip()

                cursor.execute("""
                    INSERT INTO support_messages
                    (sender_name, sender_role, contact_info, subject, message, status, created_at)
                    VALUES (?, ?, ?, ?, ?, 'Open', ?)
                """, (sender_name, sender_role, contact_info, subject, message, created_at))

                record_server_event_on_cursor(
                    cursor,
                    event_type="CONTACT_ADMIN_MESSAGE",
                    actor_role=sender_role,
                    actor_name=sender_name,
                    details=f"Contact ({contact_info}) | Subject: {subject} | Msg: {message}"
                )
                conn.commit()
                self._send_json(201, {"message": "Message sent to Admin", "created_at": created_at})

            elif self.path == "/admin_login":
                email = data.get("email", "").strip()
                cnic = data.get("cnic", "").strip()
                cursor.execute(
                    "SELECT * FROM users WHERE role='Admin' AND LOWER(email)=LOWER(?) AND cnic=?",
                    (email, cnic)
                )
                admin = cursor.fetchone()
                if admin:
                    login_ts = current_time()
                    cursor.execute("""
                        INSERT OR REPLACE INTO app_session
                        (session_key, user_id, role, email, cnic, updated_at)
                        VALUES ('active_admin', ?, 'Admin', ?, ?, ?)
                    """, (admin["id"], admin["email"], admin["cnic"], login_ts))
                    record_server_event_on_cursor(
                        cursor,
                        event_type="ADMIN_LOGIN",
                        actor_role="Admin",
                        actor_name=admin["name"],
                        details=(
                            f"Admin unlocked control & history dashboard at {login_ts} | "
                            f"Email: {admin['email']} | CNIC: {admin['cnic']} | "
                            f"Account: {admin['account_type'] or 'N/A'} ({admin['account_number'] or 'N/A'})"
                        )
                    )
                    conn.commit()
                    self._send_json(200, {
                        "authenticated": True,
                        "admin": dict(admin),
                        "logged_in_at": login_ts
                    })
                else:
                    self._send_json(401, {"authenticated": False, "error": "Invalid Admin Email or CNIC"})

            elif self.path == "/book_ride":
                ride_time = current_time()
                cursor.execute("""
                    INSERT INTO rides
                    (customer, rider, pickup, destination, distance, fare,
                     admin_commission, rider_earning, ride_status, customer_confirmed,
                     payment_status, payment_ref, ride_time)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    data["customer"], data["rider"], data["pickup"], data["destination"],
                    data["distance"], data["fare"], data["admin_commission"], data["rider_earning"],
                    "Confirmed", "Pending Customer Confirmation", "Unpaid", None, ride_time
                ))
                ride_id = cursor.lastrowid

                record_server_event_on_cursor(
                    cursor,
                    event_type="RIDE_CONFIRMED",
                    actor_role="System/Rider",
                    actor_name=f"{data['customer']} -> {data['rider']}",
                    details=(
                        f"Ride #{ride_id} | {data['pickup']} -> {data['destination']} ({data['distance']} KM) | "
                        f"Fare: Rs. {data['fare']:.2f} | Admin (5%): Rs. {data['admin_commission']:.2f} | "
                        f"Bike: {data.get('bike_reg_number', 'N/A')}"
                    )
                )
                conn.commit()
                self._send_json(201, {"message": "Ride confirmed", "ride_id": ride_id, "ride_time": ride_time})

            elif self.path == "/pay_ride":
                customer = (data.get("customer") or "").strip()
                rider = (data.get("rider") or "").strip()
                payment_method = (data.get("payment_method") or "").strip()
                amount = float(data.get("amount") or 0.0)

                if not customer or not rider or amount <= 0:
                    self._send_json(400, {"error": "Valid customer, rider, and positive payment amount are required."})
                    return

                cursor.execute("SELECT * FROM users WHERE role='Customer' AND name=?", (customer,))
                cust_row = cursor.fetchone()
                cursor.execute("SELECT * FROM users WHERE role='Rider' AND name=?", (rider,))
                rider_row = cursor.fetchone()
                cursor.execute("SELECT * FROM users WHERE role='Admin' ORDER BY id ASC LIMIT 1")
                admin_row = cursor.fetchone()

                if not cust_row or not cust_row["account_type"] or not cust_row["account_number"]:
                    self._send_json(400, {"error": "Customer payment account details are missing."})
                    return

                if not rider_row or not rider_row["account_type"] or not rider_row["account_number"]:
                    self._send_json(400, {"error": "Rider payment account details are missing."})
                    return

                admin_name = admin_row["name"] if admin_row else "Platform Admin"
                admin_acct_type = (admin_row["account_type"] or "Bank Account") if admin_row else "Bank Account"
                admin_acct_num = (admin_row["account_number"] or "N/A") if admin_row else "N/A"

                admin_amt = round(amount * ADMIN_SHARE_RATE, 2)
                rider_amt = round(amount - admin_amt, 2)
                paid_at = current_time()
                txn_ref = f"TXN-{random.randint(100000, 999999)}"
                chosen_method = payment_method or cust_row["account_type"]

                cursor.execute("""
                    SELECT id, pickup, destination, distance
                    FROM rides
                    WHERE customer=? AND rider=?
                    ORDER BY id DESC LIMIT 1
                """, (customer, rider))
                ride_row = cursor.fetchone()
                ride_id = ride_row["id"] if ride_row else None
                pickup_loc = ride_row["pickup"] if ride_row else (data.get("pickup") or "N/A")
                dest_loc = ride_row["destination"] if ride_row else (data.get("destination") or "N/A")
                dist_km = ride_row["distance"] if ride_row else (data.get("distance") or 0.0)

                cursor.execute("""
                    INSERT INTO payments
                    (txn_ref, ride_id, customer_name, payer_account_type, payer_account_number,
                     rider_name, rider_account_type, rider_account_number,
                     admin_name, admin_account_type, admin_account_number,
                     total_amount, rider_amount, admin_amount, payment_method, payment_status, paid_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Paid Online', ?)
                """, (
                    txn_ref, ride_id, customer, cust_row["account_type"], cust_row["account_number"],
                    rider, rider_row["account_type"], rider_row["account_number"],
                    admin_name, admin_acct_type, admin_acct_num,
                    round(amount, 2), rider_amt, admin_amt,
                    chosen_method, paid_at
                ))
                payment_id = cursor.lastrowid

                if ride_id is not None:
                    cursor.execute(
                        "UPDATE rides SET payment_status='Paid Online', payment_ref=? WHERE id=?",
                        (txn_ref, ride_id)
                    )

                record_server_event_on_cursor(
                    cursor,
                    event_type="ONLINE_PAYMENT_COMPLETED",
                    actor_role="Customer",
                    actor_name=customer,
                    details=(
                        f"Txn {txn_ref} | Ride #{ride_id or 'N/A'} | Rs. {amount:.2f} via {chosen_method} "
                        f"from {cust_row['account_type']} ({cust_row['account_number']}) -> "
                        f"Rider {rider} [{rider_row['account_type']} ({rider_row['account_number']})]: Rs. {rider_amt:.2f} | "
                        f"Admin [{admin_acct_type} ({admin_acct_num})]: Rs. {admin_amt:.2f}"
                    )
                )
                conn.commit()
                self._send_json(201, {
                    "payment_id": payment_id,
                    "txn_ref": txn_ref,
                    "ride_id": ride_id,
                    "customer_name": customer,
                    "rider_name": rider,
                    "admin_name": admin_name,
                    "pickup": pickup_loc,
                    "destination": dest_loc,
                    "distance": dist_km,
                    "payment_method": chosen_method,
                    "payment_status": "Paid Online",
                    "total_amount": round(amount, 2),
                    "rider_amount": rider_amt,
                    "admin_amount": admin_amt,
                    "payer_account_type": cust_row["account_type"],
                    "payer_account_number": cust_row["account_number"],
                    "rider_account_type": rider_row["account_type"],
                    "rider_account_number": rider_row["account_number"],
                    "admin_account_type": admin_acct_type,
                    "admin_account_number": admin_acct_num,
                    "payer_account": f"{cust_row['account_type']} ({cust_row['account_number']})",
                    "rider_account": f"{rider_row['account_type']} ({rider_row['account_number']})",
                    "admin_account": f"{admin_acct_type} ({admin_acct_num})",
                    "paid_at": paid_at
                })

            elif self.path == "/customer_confirm_ride":
                customer = data.get("customer", "").strip()
                cursor.execute("""
                    SELECT id, rider, pickup, destination, fare
                    FROM rides
                    WHERE customer=?
                    ORDER BY id DESC LIMIT 1
                """, (customer,))
                latest = cursor.fetchone()
                if not latest:
                    self._send_json(404, {"error": f"No booked ride found for {customer}"})
                    return

                confirm_ts = current_time()
                status_text = f"Confirmed by {customer} at {confirm_ts}"
                cursor.execute(
                    "UPDATE rides SET customer_confirmed=? WHERE id=?",
                    (status_text, latest["id"])
                )
                record_server_event_on_cursor(
                    cursor,
                    event_type="CUSTOMER_RIDE_CONFIRMED",
                    actor_role="Customer",
                    actor_name=customer,
                    details=(
                        f"Customer confirmed Ride #{latest['id']} with rider {latest['rider']} "
                        f"({latest['pickup']} -> {latest['destination']}, Rs. {latest['fare']:.2f})"
                    )
                )
                conn.commit()
                self._send_json(200, {
                    "ride_id": latest["id"],
                    "rider": latest["rider"],
                    "confirmed_at": confirm_ts
                })

            elif self.path == "/alert":
                alert_time = current_time()
                msg = data["message"]
                customer = data.get("customer", "Unknown")
                rider = data.get("rider", "Unassigned Rider")
                cursor.execute(
                    "INSERT INTO alerts (message, alert_time) VALUES (?, ?)",
                    (msg, alert_time)
                )
                record_server_event_on_cursor(
                    cursor,
                    event_type="SAFETY_ALERT",
                    actor_role="Customer",
                    actor_name=customer,
                    details=f"Route deviation reported during trip with {rider}"
                )
                conn.commit()
                self._send_json(201, {"message": "Alert logged", "alert_time": alert_time})

            elif self.path == "/sync_trust_store":
                cursor.execute("UPDATE server_trust_store SET synced_status='VERIFIED_SYNCED'")
                conn.commit()
                self._send_json(200, {"synced": True})

            elif self.path == "/delete_user":
                uid = data.get("id")
                cursor.execute("SELECT id, role, name FROM users WHERE id=?", (uid,))
                u = cursor.fetchone()
                if u:
                    cursor.execute("DELETE FROM users WHERE id=?", (uid,))
                    cursor.execute("DELETE FROM app_session WHERE user_id=?", (uid,))
                    record_server_event_on_cursor(
                        cursor,
                        event_type="ADMIN_DELETE",
                        actor_role="Admin",
                        actor_name=u["name"],
                        details=f"Removed {u['role']} (User ID: {u['id']})"
                    )
                    conn.commit()
                    self._send_json(200, {"deleted": True})
                else:
                    self._send_json(404, {"deleted": False, "error": "User not found"})

            else:
                self._send_json(404, {"error": "Endpoint not found"})
        finally:
            conn.close()


class ThreadedHTTPServer(HTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def start_background_server():
    init_db()
    httpd = ThreadedHTTPServer((BIND_HOST, PORT), SheRidesMergedHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd


#===============CLIENT API HELPERS===============


def api_get(endpoint, show_error=True):
    try:
        req = urllib.request.Request(
            SERVER_URL + endpoint,
            headers={"ngrok-skip-browser-warning": "true", "User-Agent": "SheRidesClient/1.0"}
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        if show_error:
            messagebox.showerror(
                "Server Error",
                f"Cannot reach server at {SERVER_URL}:\n{e}\n\n"
                "Ensure SERVER_URL points to your active shared/cloud server URL."
            )
        return None


def api_post(endpoint, payload, show_error=True):
    try:
        req = urllib.request.Request(
            SERVER_URL + endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "ngrok-skip-browser-warning": "true",
                "User-Agent": "SheRidesClient/1.0"
            },
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        return e.code, json.loads(body) if body else {"error": str(e)}
    except Exception as e:
        if show_error:
            messagebox.showerror(
                "Server Error",
                f"Cannot reach server at {SERVER_URL}:\n{e}\n\n"
                "Ensure SERVER_URL points to your active shared/cloud server URL."
            )
        return 500, None


#===============LOGO/ICON HELPER===============

_cached_photo_image = None


def apply_window_icon(win):
    """Apply Project_logo.ico to main or registration windows, replacing default Tk icon."""
    global _cached_photo_image
    if not os.path.exists(ICON_PATH):
        return
    try:
        win.iconbitmap(default=ICON_PATH)
    except Exception:
        pass
    try:
        win.iconbitmap(ICON_PATH)
    except Exception:
        pass
    try:
        from PIL import Image, ImageTk
        img = Image.open(ICON_PATH)
        _cached_photo_image = ImageTk.PhotoImage(img)
        win.iconphoto(True, _cached_photo_image)
    except Exception:
        try:
            photo_img = tk.PhotoImage(file=ICON_PATH)
            _cached_photo_image = photo_img
            win.iconphoto(True, photo_img)
        except Exception:
            pass


#===============MAIN WINDOW===============

win = tk.Tk()
win.title("SheRides - Ride Girls Only")
win.geometry("1080x900")
win.minsize(920, 700)
win.configure(bg=BG)
apply_window_icon(win)

style = ttk.Style()
style.theme_use("clam")

style.configure("TNotebook", background=BG, borderwidth=0)
style.configure(
    "TNotebook.Tab",
    background=PANEL,
    foreground=DARK_PURPLE,
    padding=(14, 9),
    font=("Arial", 10, "bold")
)
style.map(
    "TNotebook.Tab",
    background=[("selected", PURPLE)],
    foreground=[("selected", WHITE)]
)
style.configure(
    "TCombobox",
    fieldbackground=WHITE,
    background=WHITE,
    foreground=TEXT,
    padding=5
)

photo_path = tk.StringVar()
profile_photo_path = tk.StringVar()
auto_refresh_var = tk.BooleanVar(value=True)
current_otp = None
photo_label = None
logged_in_admin = None
logged_in_user = None  # Active logged-in Customer or Rider
last_payment_receipt = None

KNOWN_LOCATIONS = {
    "khurrianwala": (31.4944, 73.2667),
    "faisalabad": (31.4504, 73.1350),
    "clock tower": (31.4187, 73.0791),
    "d ground": (31.4046, 73.1066),
    "kohinoor": (31.4119, 73.1114),
    "gc university": (31.4161, 73.0700),
    "university of agriculture": (31.4303, 73.0695),
    "uaf": (31.4303, 73.0695),
    "ntu": (31.4622, 73.1485),
    "canal road": (31.4350, 73.1200),
    "sargodha road": (31.4650, 73.0950),
    "jhumra": (31.5680, 73.1840),
    "lahore": (31.5204, 74.3587),
    "islamabad": (33.6844, 73.0479),
    "rawalpindi": (33.5651, 73.0169),
    "multan": (30.1575, 71.5249),
    "karachi": (24.8607, 67.0011),
}

#===============HELPER FUNCTIONS===============


def show_time():
    """Update the clock shown on the main page every second."""
    time_label.config(text="Date & Time: " + current_time())
    win.after(1000, show_time)


def choose_photo(target_var=None, target_lbl=None):
    """Choose an optional profile picture and remember its file path."""
    var = target_var if target_var is not None else photo_path
    lbl = target_lbl if target_lbl is not None else photo_label
    filename = filedialog.askopenfilename(
        title="Select Profile Picture (Optional)",
        filetypes=[("Image Files", "*.png *.jpg *.jpeg")]
    )
    if filename:
        var.set(filename)
        if lbl is not None:
            lbl.config(text="Picture Selected: " + filename.split("/")[-1])


def get_users_by_role(role):
    """Return user dicts with the requested role from the server."""
    res = api_get(f"/users?role={quote(role)}")
    return res["users"] if res else []


def get_user_names(role):
    return [u["name"] for u in get_users_by_role(role)]


def update_payment_accounts_summary(event=None):
    """Show the registered payment accounts for the selected customer, rider, and admin."""
    cust_name = customer_combo.get().strip()
    rider_name = rider_combo.get().strip()

    customers = get_users_by_role("Customer") if cust_name else []
    riders = get_users_by_role("Rider") if rider_name else []
    admins = get_users_by_role("Admin")

    cust_obj = next((u for u in customers if u["name"] == cust_name), None)
    rider_obj = next((u for u in riders if u["name"] == rider_name), None)
    admin_obj = admins[0] if admins else None

    cust_acct = (
        f"{cust_obj.get('account_type') or 'N/A'} ({cust_obj.get('account_number') or 'N/A'})"
        if cust_obj else "Not selected"
    )
    rider_acct = (
        f"{rider_obj.get('account_type') or 'N/A'} ({rider_obj.get('account_number') or 'N/A'})"
        if rider_obj else "Not selected"
    )
    admin_acct = (
        f"{admin_obj.get('account_type') or 'N/A'} ({admin_obj.get('account_number') or 'N/A'})"
        if admin_obj else "No Admin registered yet"
    )

    payment_accounts_label.config(
        text=(
            f"Customer Account: {cust_acct}  |  "
            f"Rider Account (95%): {rider_acct}  |  "
            f"Admin Account (5%): {admin_acct}"
        )
    )
    if cust_obj and cust_obj.get("account_type") in ACCOUNT_TYPES:
        payment_method_combo.set(cust_obj["account_type"])


def update_session_banner():
    """Update top session status and prefill logged-in Customer/Rider in booking & support."""
    parts = []
    if logged_in_user:
        parts.append(f"Persistent User: {logged_in_user['name']} ({logged_in_user['role']})")
    if logged_in_admin:
        parts.append(f"Persistent Admin: {logged_in_admin['name']} (Admin)")

    if parts:
        session_status_label.config(
            text=" | ".join(parts) + f"  [Server: {SERVER_URL}]",
            fg=TEAL
        )
        logout_top_btn.pack(side="right", padx=5)
    else:
        session_status_label.config(
            text=f"Session: Guest (Please Login or Register)  [Server: {SERVER_URL}]",
            fg=DANGER
        )
        logout_top_btn.pack_forget()

    if logged_in_user:
        if logged_in_user["role"] == "Customer":
            customer_combo.set(logged_in_user["name"])
        elif logged_in_user["role"] == "Rider":
            rider_combo.set(logged_in_user["name"])
        contact_name_entry.delete(0, tk.END)
        contact_name_entry.insert(0, logged_in_user["name"])
        contact_role_combo.set(logged_in_user["role"])
        contact_info_entry.delete(0, tk.END)
        contact_info_entry.insert(0, f"{logged_in_user['phone']} | {logged_in_user['email']}")
    update_payment_accounts_summary()


def logout_active_session():
    """Log out active Customer/Rider (or Admin if only Admin is active)."""
    global logged_in_user
    if logged_in_user:
        u = logged_in_user
        api_post("/logout_log", {"role": u["role"], "name": u["name"]}, show_error=False)
        logged_in_user = None
        load_profile_fields(None)
        update_session_banner()
        if logged_in_admin:
            refresh_admin_all()
        messagebox.showinfo(
            "Logged Out",
            f"{u['name']} ({u['role']}) has been logged out. You will need to login again next time."
        )
    elif logged_in_admin:
        admin_logout()


#===============LOGIN & PROFILE SYSTEM===============


def unlock_admin_dashboard(admin_data, logged_in_at=None):
    """Show the unlocked Admin dashboard and load all history panels."""
    admin_login_email.delete(0, tk.END)
    admin_login_email.insert(0, admin_data.get("email", ""))
    admin_login_cnic.delete(0, tk.END)
    admin_login_cnic.insert(0, admin_data.get("cnic", ""))

    ts_suffix = f" (Since {logged_in_at})" if logged_in_at else ""
    admin_access_label.config(
        text=f"Admin Authenticated: {admin_data['name']}{ts_suffix} - Persistent Session Active Until Logout",
        fg=TEAL
    )
    admin_login_box.pack_forget()
    admin_dashboard_body.pack(fill="both", expand=True, padx=4, pady=4)
    refresh_admin_all()


def perform_user_login():
    """Authenticate a Customer, Rider, or Admin and persist their session until manual logout."""
    global logged_in_user, logged_in_admin
    role = login_role_combo.get().strip()
    email = login_email_entry.get().strip()
    cnic = login_cnic_entry.get().strip()

    if not role or not email or not cnic:
        messagebox.showerror("Login Error", "Please select Role and enter Email and 13-digit CNIC.")
        return

    status, res = api_post("/login", {"role": role, "email": email, "cnic": cnic})
    if status == 200 and res and res.get("authenticated"):
        user_data = res["user"]
        login_ts = res.get("logged_in_at")
        if role == "Admin":
            logged_in_admin = user_data
            unlock_admin_dashboard(logged_in_admin, login_ts)
            notebook.select(admin_tab)
        else:
            logged_in_user = user_data
            load_profile_fields(logged_in_user)
            notebook.select(profile_tab)

        login_email_entry.delete(0, tk.END)
        login_cnic_entry.delete(0, tk.END)
        update_session_banner()
        if logged_in_admin:
            refresh_admin_all()
        messagebox.showinfo(
            "Login Successful",
            f"Welcome back, {user_data['name']} ({role})!\n"
            f"Your session will stay active until you manually click Logout."
        )
    else:
        messagebox.showerror("Login Failed", (res or {}).get("error", "Invalid login credentials."))


def load_profile_fields(user_obj):
    """Populate My Profile form with the registered data of the logged-in user."""
    if not user_obj:
        profile_locked_label.config(
            text="Please login as a Customer or Rider from the 'Login / My Profile' tab to view and update your profile.",
            fg=DANGER
        )
        profile_form_frame.pack_forget()
        profile_logout_btn.pack_forget()
        return

    profile_locked_label.config(
        text=f"Active Persistent Profile: {user_obj['name']} | Role: {user_obj['role']} | User ID: {user_obj['id']}",
        fg=DARK_PURPLE
    )
    profile_form_frame.pack(fill="both", expand=True, pady=6)
    profile_logout_btn.pack(side="right", padx=5)

    profile_meta_label.config(
        text=(
            f"Registered At: {user_obj.get('registered_at') or 'N/A'}  |  "
            f"Last Updated: {user_obj.get('updated_at') or user_obj.get('registered_at') or 'N/A'}"
        )
    )

    values_map = {
        "Name": user_obj.get("name") or "",
        "Father Name": user_obj.get("father_name") or "",
        "Phone Number": user_obj.get("phone") or "",
        "Email": user_obj.get("email") or "",
        "Date of Birth": user_obj.get("dob") or "",
        "CNIC (13 Digits)": user_obj.get("cnic") or "",
        "Account Number": user_obj.get("account_number") or "",
        "Driving License Number": user_obj.get("license_number") or "",
        "Bike Registration Number": user_obj.get("bike_reg_number") or "",
        "Department": user_obj.get("department") or "",
        "University Name": user_obj.get("university") or "",
    }

    acct_type = user_obj.get("account_type") or "JazzCash"
    profile_account_type_combo.set(acct_type if acct_type in ACCOUNT_TYPES else "JazzCash")

    for key, widget in profile_entries.items():
        widget.delete(0, tk.END)
        widget.insert(0, values_map.get(key, ""))

    p_photo = user_obj.get("photo") or ""
    profile_photo_path.set(p_photo)
    profile_photo_label.config(
        text=("Picture File: " + p_photo.split("/")[-1].split("\\")[-1]) if p_photo else "No picture uploaded"
    )

    if user_obj["role"] == "Rider":
        rider_profile_extra_frame.pack(fill="x", pady=(4, 0))
    else:
        rider_profile_extra_frame.pack_forget()


def save_profile_changes():
    """Validate and save updated Customer or Rider profile to server & notify admin."""
    global logged_in_user
    if not logged_in_user:
        messagebox.showerror("Error", "Login required first.")
        return

    name = profile_entries["Name"].get().strip()
    father = profile_entries["Father Name"].get().strip()
    phone = profile_entries["Phone Number"].get().strip()
    email = profile_entries["Email"].get().strip()
    dob = profile_entries["Date of Birth"].get().strip()
    cnic = profile_entries["CNIC (13 Digits)"].get().strip()
    account_type = profile_account_type_combo.get().strip()
    account_number = profile_entries["Account Number"].get().strip()
    lic = profile_entries["Driving License Number"].get().strip()
    bike = profile_entries["Bike Registration Number"].get().strip().upper()
    dept = profile_entries["Department"].get().strip()
    uni = profile_entries["University Name"].get().strip()

    if not name or not father or not phone or not email or not dob or not cnic:
        messagebox.showerror("Error", "Name, Father Name, Phone, Email, DOB, and CNIC are required.")
        return

    if not phone.isdigit() or len(phone) < 10:
        messagebox.showerror("Error", "Enter a valid phone number.")
        return

    if "@" not in email:
        messagebox.showerror("Error", "Enter a valid email address.")
        return

    if len(cnic) != 13 or not cnic.isdigit():
        messagebox.showerror("CNIC Error", "CNIC must be exactly 13 digits.")
        return

    if not account_type or not account_number:
        messagebox.showerror(
            "Payment Account Required",
            "Please select an account type (JazzCash, EasyPaisa, or Bank Account) and enter your account number."
        )
        return

    if logged_in_user["role"] == "Rider":
        if not lic or not bike:
            messagebox.showerror("Error", "Driving License Number and Bike Registration Number are required for Riders.")
            return

    payload = {
        "id": logged_in_user["id"],
        "name": name,
        "father_name": father,
        "phone": phone,
        "email": email,
        "dob": dob,
        "cnic": cnic,
        "account_type": account_type,
        "account_number": account_number,
        "license_number": lic,
        "bike_reg_number": bike,
        "department": dept,
        "university": uni,
        "photo": profile_photo_path.get()
    }

    status, res = api_post("/update_profile", payload)
    if status == 200 and res and res.get("user"):
        logged_in_user = res["user"]
        load_profile_fields(logged_in_user)
        refresh_users()
        update_session_banner()
        if logged_in_admin:
            refresh_admin_all()
        messagebox.showinfo(
            "Profile Updated",
            f"Your profile has been updated and sent to Admin!\nUpdated At: {res['updated_at']}"
        )
    else:
        messagebox.showerror("Update Failed", (res or {}).get("error", "Could not update profile."))


#===============REGISTRATION SYSTEM===============


def register_user(role, entries, account_type_var, department, university, window):
    """Validate and save a Customer, Rider or Admin registration to server."""
    name = entries["Name"].get().strip()
    father = entries["Father Name"].get().strip() if "Father Name" in entries else ""
    phone = entries["Phone Number"].get().strip()
    email = entries["Email"].get().strip()
    dob = entries["Date of Birth"].get().strip()
    cnic = entries["CNIC (13 Digits)"].get().strip()
    account_type = account_type_var.get().strip()
    account_number = entries["Account Number"].get().strip() if "Account Number" in entries else ""

    license_no = entries["Driving License Number"].get().strip() if "Driving License Number" in entries else ""
    bike_reg = entries["Bike Registration Number"].get().strip() if "Bike Registration Number" in entries else ""

    if not name or not father or not phone or not email or not dob or not cnic:
        messagebox.showerror("Error", "Please fill all required fields (including Father Name).", parent=window)
        return

    if not phone.isdigit() or len(phone) < 10:
        messagebox.showerror("Error", "Enter a valid phone number.", parent=window)
        return

    if "@" not in email:
        messagebox.showerror("Error", "Enter a valid email address.", parent=window)
        return

    if len(cnic) != 13 or not cnic.isdigit():
        messagebox.showerror(
            "CNIC Error",
            "Enter the complete CNIC number using exactly 13 digits.",
            parent=window
        )
        return

    if not account_type or not account_number:
        messagebox.showerror(
            "Payment Account Required",
            "Adding a payment account (JazzCash, EasyPaisa, or Bank Account) and account number is compulsory for registration.",
            parent=window
        )
        return

    if role == "Rider":
        if not license_no:
            messagebox.showerror("Error", "Driving license number is required for riders.", parent=window)
            return
        if not bike_reg:
            messagebox.showerror("Error", "Bike registration number is required for riders.", parent=window)
            return

    payload = {
        "role": role,
        "name": name,
        "father_name": father,
        "phone": phone,
        "email": email,
        "dob": dob,
        "cnic": cnic,
        "account_type": account_type,
        "account_number": account_number,
        "license_number": license_no,
        "bike_reg_number": bike_reg.upper(),
        "department": department.get().strip(),
        "university": university.get().strip(),
        "photo": photo_path.get()
    }

    status, res = api_post("/register", payload)
    if status == 201 and res:
        messagebox.showinfo(
            "Registration Successful",
            role + " registered successfully and logged to server trust store!\n"
            "Payment Account: " + account_type + " (" + account_number + ")\n"
            "Registration Time: " + res["registered_at"] +
            "\n\nYou can now Login with your Email & CNIC to view/update your profile.",
            parent=window
        )
        window.destroy()
        refresh_users()
        if logged_in_admin:
            refresh_admin_all()


def open_registration(role):
    """Open a separate registration form for Customer, Rider, or Admin with custom logo icon."""
    global photo_label
    photo_path.set("")

    window = tk.Toplevel(win)
    window.title(role + " Registration - SheRides")
    window.geometry("540x920")
    window.configure(bg=BG)
    apply_window_icon(window)
    window.after(10, lambda: apply_window_icon(window))

    canvas = tk.Canvas(window, bg=BG, highlightthickness=0)
    scrollbar = ttk.Scrollbar(window, orient="vertical", command=canvas.yview)
    form = tk.Frame(canvas, bg=PANEL, padx=18, pady=12)

    form.bind(
        "<Configure>",
        lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
    )
    canvas.create_window((0, 0), window=form, anchor="nw", width=495)
    canvas.configure(yscrollcommand=scrollbar.set)

    tk.Label(
        window,
        text=role + " Registration",
        font=("Arial", 21, "bold"),
        bg=BG,
        fg=DARK_PURPLE
    ).pack(pady=10)

    canvas.pack(side="left", fill="both", expand=True, padx=(16, 0), pady=(0, 12))
    scrollbar.pack(side="right", fill="y", pady=(0, 12))

    entries = {}
    fields = [
        "Name",
        "Father Name",
        "Phone Number",
        "Email",
        "Date of Birth",
        "CNIC (13 Digits)"
    ]

    if role == "Rider":
        fields.append("Driving License Number")
        fields.append("Bike Registration Number")

    for field in fields:
        tk.Label(
            form,
            text=field,
            bg=PANEL,
            fg=TEXT,
            font=("Arial", 10, "bold")
        ).pack(anchor="w", pady=(5, 0))

        entry = tk.Entry(form, width=42, relief="solid", bd=1, bg=WHITE, fg=TEXT)
        entry.pack(fill="x", pady=2)
        entries[field] = entry

    # Compulsory payment account section for Customer, Rider, and Admin
    tk.Label(
        form,
        text="Payment Account Type (Required: JazzCash, EasyPaisa, or Bank Account)",
        bg=PANEL,
        fg=DARK_PURPLE,
        font=("Arial", 10, "bold")
    ).pack(anchor="w", pady=(7, 0))

    account_type_var = tk.StringVar(value=ACCOUNT_TYPES[0])
    account_type_combo = ttk.Combobox(
        form,
        textvariable=account_type_var,
        values=ACCOUNT_TYPES,
        state="readonly"
    )
    account_type_combo.pack(fill="x", pady=2)

    tk.Label(
        form,
        text="Account Number (Required for Money Transfer)",
        bg=PANEL,
        fg=DARK_PURPLE,
        font=("Arial", 10, "bold")
    ).pack(anchor="w", pady=(5, 0))

    account_num_entry = tk.Entry(form, width=42, relief="solid", bd=1, bg=WHITE, fg=TEXT)
    account_num_entry.pack(fill="x", pady=2)
    entries["Account Number"] = account_num_entry

    department = tk.StringVar()
    university = tk.StringVar()

    tk.Label(form, text="Department (Optional)", bg=PANEL, fg=TEXT).pack(anchor="w", pady=(6, 0))
    tk.Entry(form, textvariable=department, bg=WHITE, fg=TEXT).pack(fill="x")

    tk.Label(form, text="University Name (Optional)", bg=PANEL, fg=TEXT).pack(anchor="w", pady=(6, 0))
    tk.Entry(form, textvariable=university, bg=WHITE, fg=TEXT).pack(fill="x")

    tk.Button(
        form,
        text="Upload Picture (Optional)",
        command=choose_photo,
        bg=INDIGO,
        fg=WHITE,
        activebackground=PURPLE,
        activeforeground=WHITE,
        relief="flat",
        padx=12,
        pady=5
    ).pack(pady=8)

    photo_label = tk.Label(form, text="No picture selected (Optional)", bg=PANEL, fg=DARK_PURPLE)
    photo_label.pack()

    tk.Label(
        form,
        text="Fingerprint verification: Demonstration only",
        fg=DANGER,
        bg=PANEL
    ).pack(pady=5)

    tk.Button(
        form,
        text="Register",
        bg=PURPLE,
        fg=WHITE,
        activebackground=TEAL,
        activeforeground=WHITE,
        width=25,
        relief="flat",
        command=lambda: register_user(role, entries, account_type_var, department, university, window)
    ).pack(pady=12)


#===============CONTACT ADMIN SYSTEM===============


def clear_contact_admin_form():
    """Clear subject, message text, and status note in the Contact Admin tab."""
    contact_subject_entry.delete(0, tk.END)
    contact_msg_text.delete("1.0", tk.END)
    contact_status_label.config(text="Status: Ready to send message to Admin", fg=DARK_PURPLE)


def submit_contact_admin():
    """Send user issue / support message to Admin and save in SQLite + trust store."""
    sender_name = contact_name_entry.get().strip()
    sender_role = contact_role_combo.get().strip() or "Customer"
    contact_info = contact_info_entry.get().strip()
    subject = contact_subject_entry.get().strip()
    message = contact_msg_text.get("1.0", tk.END).strip()

    if not sender_name or not contact_info or not subject or not message:
        contact_status_label.config(
            text="Status: Please complete Name, Phone/Email, Subject, and Message before sending.",
            fg=DANGER
        )
        messagebox.showerror("Error", "Please fill Your Name, Phone/Email, Subject, and Message.")
        return

    payload = {
        "sender_name": sender_name,
        "sender_role": sender_role,
        "contact_info": contact_info,
        "subject": subject,
        "message": message
    }

    status, res = api_post("/contact_admin", payload)
    if status == 201 and res:
        sent_time = res["created_at"]
        contact_subject_entry.delete(0, tk.END)
        contact_msg_text.delete("1.0", tk.END)
        contact_status_label.config(
            text=f"Status: Message sent to Admin at {sent_time}",
            fg=TEAL
        )
        if logged_in_admin:
            refresh_admin_all()
        messagebox.showinfo(
            "Sent to Admin",
            f"Your message has been delivered to the Administrator!\nTime: {sent_time}"
        )


#===============OTP VERIFICATION===============


def generate_otp():
    """Generate a six-digit demonstration OTP."""
    global current_otp
    current_otp = str(random.randint(100000, 999999))
    messagebox.showinfo(
        "Demo OTP",
        "Your demonstration OTP is: " + current_otp +
        "\n\nA real application must send OTP through an SMS service."
    )


def verify_otp():
    """Compare the entered OTP with the generated demo OTP."""
    if current_otp is None:
        messagebox.showerror("OTP Error", "Generate OTP first.")
        return False

    entered = otp_entry.get().strip()
    if entered == current_otp:
        messagebox.showinfo("Success", "OTP verified successfully!")
        return True

    messagebox.showerror("Error", "Incorrect OTP.")
    return False


#===============DISTANCE & FARE CALCULATION===============

RATE_PER_KM = 50
BASE_FARE = 50
ADMIN_SHARE_RATE = 0.05  # 5% admin earning


def haversine_km(lat1, lon1, lat2, lon2):
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return radius * (2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)))


def lookup_coords(place_text):
    key = place_text.lower().strip()
    for name, coords in KNOWN_LOCATIONS.items():
        if name in key or key in name:
            return coords
    return None


def estimate_distance_km(pickup, destination):
    """Automatically compute distance in KM from pickup and drop-off locations."""
    c1 = lookup_coords(pickup)
    c2 = lookup_coords(destination)
    if c1 and c2:
        return round(max(1.5, haversine_km(c1[0], c1[1], c2[0], c2[1]) * 1.25), 1)
    normalized = f"{pickup.strip().lower()}->{destination.strip().lower()}"
    digest = hashlib.md5(normalized.encode("utf-8")).hexdigest()
    raw_steps = int(digest[:4], 16) % 47
    return round(2.0 + raw_steps * 0.5, 1)


def auto_calculate_distance_and_fare(show_popup=False):
    """Compute distance automatically from pickup & drop-off, then calculate fare & 5% admin share."""
    pickup = pickup_entry.get().strip()
    destination = destination_entry.get().strip()

    if not pickup or not destination:
        if show_popup:
            messagebox.showerror("Error", "Enter both pickup and destination locations first.")
        return None

    est_km = estimate_distance_km(pickup, destination)
    distance_entry.delete(0, tk.END)
    distance_entry.insert(0, str(est_km))
    return calculate_fare()


def calculate_fare():
    """Calculate fare using distance and show the 5% admin share and 95% rider share."""
    try:
        distance = float(distance_entry.get())
        if distance <= 0:
            raise ValueError

        fare = BASE_FARE + (distance * RATE_PER_KM)
        admin_share = round(fare * ADMIN_SHARE_RATE, 2)
        rider_share = round(fare - admin_share, 2)

        fare_label.config(
            text=(
                f"Distance: {distance:.1f} KM | Estimated Fare: Rs. {fare:.2f} "
                f"(Admin 5%: Rs. {admin_share:.2f} | Rider 95%: Rs. {rider_share:.2f})"
            )
        )
        return fare

    except ValueError:
        messagebox.showerror(
            "Error",
            "Enter a valid positive distance or use Auto Distance from Pickup & Drop."
        )
        return None


#===============GOOGLE MAPS===============


def open_maps():
    """Open Google Maps directions for the entered locations."""
    pickup = pickup_entry.get().strip()
    destination = destination_entry.get().strip()

    if not pickup or not destination:
        messagebox.showerror("Error", "Enter pickup and destination.")
        return

    auto_calculate_distance_and_fare(show_popup=False)

    url = (
        "https://www.google.com/maps/dir/?api=1"
        "&origin=" + quote(pickup) +
        "&destination=" + quote(destination) +
        "&travelmode=driving"
    )
    webbrowser.open(url)


#===============RIDE BOOKING, PAYMENT & CONFIRMATION===============


def format_payment_receipt_text(payment_data):
    """Return a clean, printable/savable payment receipt string."""
    txn_ref = payment_data.get("txn_ref") or "N/A"
    paid_at = payment_data.get("paid_at") or current_time()
    ride_id = payment_data.get("ride_id")
    ride_str = f"#{ride_id}" if ride_id is not None else "Pending / Unlinked"

    cust_name = payment_data.get("customer_name") or customer_combo.get().strip() or "N/A"
    rider_name = payment_data.get("rider_name") or rider_combo.get().strip() or "N/A"
    admin_name = payment_data.get("admin_name") or "Platform Admin"

    payer_acct = payment_data.get("payer_account") or (
        f"{payment_data.get('payer_account_type') or 'N/A'} ({payment_data.get('payer_account_number') or 'N/A'})"
    )
    rider_acct = payment_data.get("rider_account") or (
        f"{payment_data.get('rider_account_type') or 'N/A'} ({payment_data.get('rider_account_number') or 'N/A'})"
    )
    admin_acct = payment_data.get("admin_account") or (
        f"{payment_data.get('admin_account_type') or 'N/A'} ({payment_data.get('admin_account_number') or 'N/A'})"
    )

    total_amt = float(payment_data.get("total_amount") or 0.0)
    rider_amt = float(payment_data.get("rider_amount") or 0.0)
    admin_amt = float(payment_data.get("admin_amount") or 0.0)
    method = payment_data.get("payment_method") or "JazzCash"
    status_txt = payment_data.get("payment_status") or "Paid Online"

    lines = [
        "=" * 56,
        "            SHERIDES ONLINE PAYMENT RECEIPT",
        "=" * 56,
        f"Transaction ID : {txn_ref}",
        f"Payment Status : {status_txt}",
        f"Payment Channel: {method}",
        f"Paid Date/Time : {paid_at}",
        f"Ride Reference : {ride_str}",
        "-" * 56,
        f"Customer Name  : {cust_name}",
        f"Payer Account  : {payer_acct}",
        f"Rider Name     : {rider_name}",
        f"Rider Account  : {rider_acct}",
        f"Admin Name     : {admin_name}",
        f"Admin Account  : {admin_acct}",
        "-" * 56,
        f"Total Fare Paid: Rs. {total_amt:.2f}",
        f"Rider Share (95%): Rs. {rider_amt:.2f}",
        f"Admin Share (5%) : Rs. {admin_amt:.2f}",
        "=" * 56,
        "Thank you for riding safely with SheRides.",
        "=" * 56,
    ]
    return "\n".join(lines)


def save_receipt_to_file(receipt_text, txn_ref, parent_win=None):
    """Save formatted receipt text to a user-selected .txt file."""
    default_name = f"SheRides_Receipt_{txn_ref}.txt"
    filepath = filedialog.asksaveasfilename(
        parent=parent_win or win,
        title="Save Payment Receipt",
        initialfile=default_name,
        defaultextension=".txt",
        filetypes=[("Text Files", "*.txt"), ("All Files", "*.*")]
    )
    if filepath:
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(receipt_text)
        messagebox.showinfo("Receipt Saved", f"Payment receipt saved to:\n{filepath}", parent=parent_win or win)


def view_or_save_payment_receipt(payment_data=None):
    """Open a window displaying the formatted payment receipt with a Save (.txt) button."""
    global last_payment_receipt
    selected_payment = payment_data

    if selected_payment is None:
        res = api_get("/payments", show_error=True)
        payments_list = res["payments"] if res and res.get("payments") else []
        cust_filter = customer_combo.get().strip()
        rider_filter = rider_combo.get().strip()

        if cust_filter and rider_filter:
            selected_payment = next(
                (p for p in payments_list if p.get("customer_name") == cust_filter and p.get("rider_name") == rider_filter),
                None
            )
        if selected_payment is None and cust_filter:
            selected_payment = next(
                (p for p in payments_list if p.get("customer_name") == cust_filter),
                None
            )
        if selected_payment is None and payments_list:
            selected_payment = payments_list[0]
        if selected_payment is None:
            selected_payment = last_payment_receipt

    if not selected_payment:
        messagebox.showerror("No Receipt Found", "Complete an online payment first to view or save a receipt.")
        return

    receipt_text = format_payment_receipt_text(selected_payment)
    txn_ref = selected_payment.get("txn_ref") or "RECEIPT"

    rec_win = tk.Toplevel(win)
    rec_win.title(f"Payment Receipt - {txn_ref}")
    rec_win.geometry("560x520")
    rec_win.configure(bg=BG)
    apply_window_icon(rec_win)

    tk.Label(
        rec_win,
        text="Online Payment Receipt",
        font=("Arial", 16, "bold"),
        bg=BG,
        fg=DARK_PURPLE
    ).pack(pady=(12, 6))

    txt_box = tk.Text(
        rec_win,
        height=20,
        width=62,
        bg=WHITE,
        fg=TEXT,
        font=("Courier New", 10),
        relief="solid",
        bd=1,
        padx=10,
        pady=10
    )
    txt_box.pack(fill="both", expand=True, padx=16, pady=6)
    txt_box.insert("1.0", receipt_text)
    txt_box.config(state="disabled")

    btn_row = tk.Frame(rec_win, bg=BG)
    btn_row.pack(fill="x", padx=16, pady=(4, 14))

    make_main_button(
        btn_row,
        "Save Receipt (.txt)",
        lambda: save_receipt_to_file(receipt_text, txn_ref, rec_win),
        TEAL
    ).pack(side="left", expand=True, fill="x", padx=(0, 6))

    make_main_button(
        btn_row,
        "Close",
        rec_win.destroy,
        INDIGO
    ).pack(side="left", fill="x", padx=(6, 0))


def book_ride():
    """Verify booking details, compute 5% admin share, and save confirmed ride to server."""
    customer = customer_combo.get()
    rider = rider_combo.get()
    pickup = pickup_entry.get().strip()
    destination = destination_entry.get().strip()

    if not customer or not rider:
        messagebox.showerror("Error", "Register a customer and rider first.")
        return

    if not pickup or not destination:
        messagebox.showerror("Error", "Enter pickup and destination.")
        return

    if not distance_entry.get().strip():
        est_km = estimate_distance_km(pickup, destination)
        distance_entry.insert(0, str(est_km))

    fare = calculate_fare()
    if fare is None:
        return

    customer_cnic_last4 = customer_cnic_entry.get().strip()
    rider_cnic_last4 = rider_cnic_entry.get().strip()

    if len(customer_cnic_last4) != 4 or not customer_cnic_last4.isdigit():
        messagebox.showerror("Verification Error", "Enter the customer's last four CNIC digits.")
        return

    if len(rider_cnic_last4) != 4 or not rider_cnic_last4.isdigit():
        messagebox.showerror("Verification Error", "Enter the rider's last four CNIC digits.")
        return

    if not customer_fingerprint.get() or not rider_fingerprint.get():
        messagebox.showerror("Verification Error", "Both demonstration fingerprint confirmations are required.")
        return

    if not verify_otp():
        return

    customers = get_users_by_role("Customer")
    riders = get_users_by_role("Rider")

    customer_record = next((u for u in customers if u["name"] == customer), None)
    rider_record = next((u for u in riders if u["name"] == rider), None)

    if not customer_record or not rider_record:
        messagebox.showerror("Error", "Registration record not found.")
        return

    if customer_cnic_last4 != customer_record["cnic"][-4:]:
        messagebox.showerror("Error", "Customer CNIC verification failed.")
        return

    if rider_cnic_last4 != rider_record["cnic"][-4:]:
        messagebox.showerror("Error", "Rider CNIC verification failed.")
        return

    distance_val = float(distance_entry.get())
    admin_commission = round(fare * ADMIN_SHARE_RATE, 2)
    rider_earning = round(fare - admin_commission, 2)
    bike_num = rider_record.get("bike_reg_number") or "N/A"

    payload = {
        "customer": customer,
        "rider": rider,
        "pickup": pickup,
        "destination": destination,
        "distance": distance_val,
        "fare": fare,
        "admin_commission": admin_commission,
        "rider_earning": rider_earning,
        "bike_reg_number": bike_num
    }

    status, res = api_post("/book_ride", payload)
    if status == 201 and res:
        messagebox.showinfo(
            "Ride Confirmed",
            f"Ride ID: {res['ride_id']}\n"
            f"Customer: {customer}\n"
            f"Rider: {rider} (Bike: {bike_num})\n"
            f"Distance: {distance_val:.1f} KM\n"
            f"Total Fare: Rs. {fare:.2f}\n"
            f"Admin Share (5%): Rs. {admin_commission:.2f}\n"
            f"Rider Share (95%): Rs. {rider_earning:.2f}\n"
            f"Ride Status: Confirmed\n"
            f"Date & Time: {res['ride_time']}"
        )
        refresh_users()
        if logged_in_admin:
            refresh_admin_all()


def pay_ride_online():
    """Process an online ride payment using the customer, rider, and admin registered accounts."""
    global last_payment_receipt
    customer = customer_combo.get().strip()
    rider = rider_combo.get().strip()
    method = payment_method_combo.get().strip()
    pin_or_ref = payment_pin_entry.get().strip()

    if not customer or not rider:
        messagebox.showerror("Online Payment Error", "Select both a Customer and a Rider first.")
        return

    if not pin_or_ref or len(pin_or_ref) < 4:
        messagebox.showerror("Online Payment Error", "Enter a payment PIN or reference code (at least 4 characters).")
        return

    fare = calculate_fare()
    if fare is None:
        return

    payload = {
        "customer": customer,
        "rider": rider,
        "pickup": pickup_entry.get().strip(),
        "destination": destination_entry.get().strip(),
        "distance": distance_entry.get().strip(),
        "amount": fare,
        "payment_method": method or "JazzCash"
    }

    status, res = api_post("/pay_ride", payload)
    if status == 201 and res:
        last_payment_receipt = res
        payment_pin_entry.delete(0, tk.END)
        messagebox.showinfo(
            "Online Payment Successful",
            f"Transaction Ref: {res['txn_ref']}\n"
            f"Paid Amount: Rs. {res['total_amount']:.2f} ({method})\n"
            f"From Customer Account: {res['payer_account']}\n"
            f"To Rider Account (95%): {res['rider_account']} -> Rs. {res['rider_amount']:.2f}\n"
            f"To Admin Account (5%): {res['admin_account']} -> Rs. {res['admin_amount']:.2f}\n"
            f"Paid At: {res['paid_at']}\n\n"
            "Click 'View / Save Receipt' to inspect or download a .txt receipt."
        )
        if logged_in_admin:
            refresh_admin_all()
    else:
        messagebox.showerror("Payment Failed", (res or {}).get("error", "Could not complete online payment."))


def confirm_ride_by_customer():
    """Record explicit customer ride confirmation on the server."""
    customer = customer_combo.get()
    if not customer:
        messagebox.showerror("Error", "Select a customer first.")
        return

    status, res = api_post("/customer_confirm_ride", {"customer": customer})
    if status == 200 and res:
        messagebox.showinfo(
            "Customer Confirmation Recorded",
            f"Customer {customer} confirmed Ride #{res['ride_id']}!\n"
            f"Rider: {res['rider']}\n"
            f"Timestamp: {res['confirmed_at']}"
        )
        if logged_in_admin:
            refresh_admin_all()
    else:
        messagebox.showerror("Error", (res or {}).get("error", "Could not confirm ride."))


#===============SAFETY ALERT SYSTEM===============


def route_deviation_alert():
    """Manually record a route-deviation warning on the server."""
    customer = customer_combo.get()
    rider = rider_combo.get() or "Unassigned Rider"

    if not customer:
        messagebox.showerror("Error", "Select a customer first.")
        return

    message = (
        f"SAFETY ALERT [{customer} / {rider}]: The rider's route may have changed. "
        "Please check the route and contact the administrator."
    )

    status, _ = api_post("/alert", {
        "customer": customer,
        "rider": rider,
        "message": message
    })
    if status == 201:
        messagebox.showwarning("Customer Safety Alert", message)
        messagebox.showwarning(
            "Administrator Alert",
            "A route deviation warning was recorded for " + customer + "."
        )
        if logged_in_admin:
            refresh_admin_all()


#===============ADMIN DASHBOARD & AUTHORITY===============


def admin_login():
    global logged_in_admin
    email = admin_login_email.get().strip()
    cnic = admin_login_cnic.get().strip()

    if not email or not cnic:
        messagebox.showerror("Admin Login Error", "Enter registered Admin Email and 13-digit CNIC.")
        return

    status, res = api_post("/admin_login", {"email": email, "cnic": cnic})
    if status == 200 and res and res.get("authenticated"):
        logged_in_admin = res["admin"]
        unlock_admin_dashboard(logged_in_admin, res.get("logged_in_at"))
        update_session_banner()
    else:
        messagebox.showerror("Access Denied", "Invalid Admin credentials. Register an Admin first if none exists.")


def admin_logout():
    global logged_in_admin
    if logged_in_admin:
        api_post("/logout_log", {"role": "Admin", "name": logged_in_admin["name"]}, show_error=False)
    logged_in_admin = None
    admin_dashboard_body.pack_forget()
    admin_login_box.pack(pady=20, padx=70, fill="x")
    admin_access_label.config(text="Admin Dashboard Locked - Admin Login Required", fg=DANGER)
    update_session_banner()


def restore_persisted_sessions():
    """Restore Admin, Customer, and Rider logins automatically until manually logged out."""
    global logged_in_admin, logged_in_user

    admin_res = api_get("/admin_session", show_error=False)
    if admin_res and admin_res.get("authenticated") and admin_res.get("admin"):
        logged_in_admin = admin_res["admin"]
        unlock_admin_dashboard(logged_in_admin, admin_res.get("logged_in_at"))

    for role_name in ("Customer", "Rider"):
        r_res = api_get(f"/role_session?role={quote(role_name)}", show_error=False)
        if r_res and r_res.get("authenticated") and r_res.get("user"):
            logged_in_user = r_res["user"]
            load_profile_fields(logged_in_user)
            break


def delete_user_by_id():
    if not logged_in_admin:
        return
    uid_text = admin_delete_id.get().strip()
    if not uid_text.isdigit():
        messagebox.showerror("Error", "Enter a numeric User ID.")
        return
    status, res = api_post("/delete_user", {"id": int(uid_text)})
    if status == 200:
        admin_delete_id.delete(0, tk.END)
        messagebox.showinfo("Admin Action", f"User ID {uid_text} removed from server.")
        refresh_users()
        refresh_admin_all()
    else:
        messagebox.showerror("Error", (res or {}).get("error", "Could not remove user."))


def sync_server_store():
    """Verify and mark server trust store records as synced."""
    status, _ = api_post("/sync_trust_store", {})
    if status == 200:
        refresh_admin_all()
        messagebox.showinfo(
            "Server Trust Store",
            "All registration, login, profile update, payment, ride confirmation, support, and safety history records are verified."
        )


def render_users(users):
    user_box.delete("1.0", tk.END)
    for user in users:
        father_str = f"Father Name: {user.get('father_name') or 'N/A'}"
        acct_str = f"Account: {user.get('account_type') or 'N/A'} ({user.get('account_number') or 'N/A'})"
        extra_rider = ""
        if user["role"] == "Rider":
            extra_rider = (
                f" | License: {user.get('license_number') or 'N/A'}"
                f" | Bike Reg: {user.get('bike_reg_number') or 'N/A'}"
            )
        user_box.insert(
            tk.END,
            f"ID: {user['id']} | Role: {user['role']} | Name: {user['name']} | {father_str}\n"
            f"Phone: {user['phone']} | Email: {user['email']} | DOB: {user.get('dob') or 'N/A'} | CNIC: {user.get('cnic') or 'N/A'}{extra_rider}\n"
            f"{acct_str} | Dept: {user.get('department') or 'N/A'} | Uni: {user.get('university') or 'N/A'}\n"
            f"Registered At: {user['registered_at']} | Last Updated: {user.get('updated_at') or user['registered_at']}\n"
            f"{'-' * 75}\n"

        )

def render_customer_rider_reg_login(users, records):
    reg_login_box.delete("1.0", tk.END)
    all_users = users
    all_events = [
        r for r in records
        if r.get("event_type") in (
            "CUSTOMER_REGISTRATION",
            "RIDER_REGISTRATION",
            "ADMIN_REGISTRATION",
            "CUSTOMER_LOGIN",
            "RIDER_LOGIN",
            "ADMIN_LOGIN"
        )
    ]
    reg_login_box.insert(
        tk.END,
        "=== ALL USERS REGISTRATION DETAILS ===\n\n"
    )
    if not all_users:
        reg_login_box.insert(tk.END, "No registrations found.\n")
    for u in all_users:
        reg_login_box.insert(
            tk.END,
            f"ID: {u.get('id')} | Role: {u.get('role')} | "
            f"Name: {u.get('name')}\n"
            f"Father Name: {u.get('father_name') or 'N/A'} | "
            f"Phone: {u.get('phone')} | Email: {u.get('email')}\n"
            f"CNIC: {u.get('cnic')} | DOB: {u.get('dob')}\n"
            f"Registered At: {u.get('registered_at')}\n"
            f"{'-' * 60}\n"
        )
    reg_login_box.insert(
        tk.END,
        "\n=== ALL USERS REGISTRATION & LOGIN HISTORY ===\n\n"
    )
    if not all_events:
        reg_login_box.insert(tk.END, "No activity recorded yet.\n")
    for ev in all_events:
        reg_login_box.insert(
            tk.END,
            f"[{ev.get('event_time')}] "
            f"{ev.get('event_type')} | "
            f"{ev.get('actor_role')}: "
            f"{ev.get('actor_name')}\n"
            f"{ev.get('details')}\n\n"
        )

def render_rides(rides):
    ride_box.delete("1.0", tk.END)
    total_admin_earned = 0.0
    for ride in rides:
        fare_val = ride.get("fare") or 0.0
        admin_comm = ride.get("admin_commission")
        if admin_comm is None:
            admin_comm = round(fare_val * ADMIN_SHARE_RATE, 2)
        rider_earn = ride.get("rider_earning")
        if rider_earn is None:
            rider_earn = round(fare_val - admin_comm, 2)
        total_admin_earned += admin_comm
        pay_status = ride.get("payment_status") or "Unpaid"
        pay_ref = ride.get("payment_ref") or "N/A"

        ride_box.insert(
            tk.END,
            f"Ride ID: {ride['id']} | Status: {ride['ride_status']} | Payment: {pay_status} ({pay_ref}) | Customer Confirm: {ride.get('customer_confirmed') or 'Pending'}\n"
            f"Customer: {ride['customer']}  -->  Rider: {ride['rider']}\n"
            f"Route: {ride['pickup']}  -->  {ride['destination']}  ({ride['distance']} KM)\n"
            f"Fare: Rs. {fare_val:.2f} | Admin (5%): Rs. {admin_comm:.2f} | Rider (95%): Rs. {rider_earn:.2f}\n"
            f"Booked At: {ride['ride_time']}\n"
            f"{'-' * 75}\n"
        )

    admin_earnings_label.config(
        text=f"Total Admin Earnings (5% Share): Rs. {total_admin_earned:.2f}"
    )


def render_payments(payments):
    payment_box.delete("1.0", tk.END)
    if not payments:
        payment_box.insert(tk.END, "No online payments recorded yet.\n")
        return
    for p in payments:
        payment_box.insert(
            tk.END,
            f"[{p['paid_at']}] Txn: {p['txn_ref']} | Ride #{p.get('ride_id') or 'N/A'} | Method: {p['payment_method']} | Status: {p['payment_status']}\n"
            f"From Customer ({p['customer_name']}): {p['payer_account_type']} ({p['payer_account_number']}) -> Total: Rs. {p['total_amount']:.2f}\n"
            f"To Rider ({p['rider_name']}): {p['rider_account_type']} ({p['rider_account_number']}) -> Rs. {p['rider_amount']:.2f}\n"
            f"To Admin ({p['admin_name']}): {p['admin_account_type']} ({p['admin_account_number']}) -> Rs. {p['admin_amount']:.2f}\n"
            f"{'-' * 75}\n"
        )


def render_trust_store(records):
    server_box.delete("1.0", tk.END)
    for row in records:
        server_box.insert(
            tk.END,
            f"[{row['event_time']}] #{row['id']} | {row['event_type']} | "
            f"{row['actor_role']}: {row['actor_name']} | Hash: {row['record_hash']} ({row['synced_status']})\n"
            f"   {row['details']}\n"
        )


def render_alerts(alerts):
    alert_box.delete("1.0", tk.END)
    for item in alerts:
        alert_box.insert(tk.END, f"{item['alert_time']}\n{item['message']}\n\n")


def render_support_messages(messages):
    support_admin_box.delete("1.0", tk.END)
    for m in messages:
        support_admin_box.insert(
            tk.END,
            f"[{m['created_at']}] Msg #{m['id']} | From: {m['sender_name']} ({m['sender_role']}) | Contact: {m['contact_info']}\n"
            f"Subject: {m['subject']}\n"
            f"Message: {m['message']}\n"
            f"{'-' * 75}\n"
        )


def refresh_admin_all():
    if not logged_in_admin:
        return
    u_res = api_get("/users", show_error=False)
    r_res = api_get("/rides", show_error=False)
    t_res = api_get("/trust_store", show_error=False)
    a_res = api_get("/alerts", show_error=False)
    s_res = api_get("/support_messages", show_error=False)
    if u_res is None:
        user_box.delete("1.0", tk.END)
        user_box.insert(
            tk.END,
            "Server connection failed. Please check SERVER_URL."
        )
        return
    users_list = u_res.get("users", [])
    records_list = t_res.get("records", []) if t_res else []
    render_users(users_list)
    render_customer_rider_reg_login(
        users_list,
        records_list
    )
    render_rides(r_res.get("rides", []) if r_res else [])
    render_trust_store(records_list)
    render_alerts(
        a_res.get("alerts", []) if a_res else []
    )
    render_support_messages(
        s_res.get("messages", []) if s_res else []
    )




def poll_admin_updates():
    """Periodically pull new registrations/logins from remote server across any network."""
    if logged_in_admin and auto_refresh_var.get():
        refresh_admin_all()
    win.after(5000, poll_admin_updates)


def refresh_users():
    customer_combo["values"] = get_user_names("Customer")
    rider_combo["values"] = get_user_names("Rider")
    update_payment_accounts_summary()


#===============MAIN PAGE HEADER===============

header = tk.Frame(win, bg=DARK_PURPLE, height=105)
header.pack(fill="x")

tk.Label(
    header,
    text="SheRides",
    font=("Arial", 28, "bold"),
    fg=WHITE,
    bg=DARK_PURPLE
).pack(pady=(10, 0))

tk.Label(
    header,
    text="RIDING  •  FOR GIRLS",
    font=("Arial", 11, "bold"),
    fg="#75D3CB",
    bg=DARK_PURPLE
).pack()

# Top session bar (shows persistent logged-in user + quick Logout button)
session_bar = tk.Frame(win, bg=PANEL, padx=12, pady=5)
session_bar.pack(fill="x", padx=15, pady=(6, 2))

session_status_label = tk.Label(
    session_bar,
    text="Session: Guest (Please Login or Register)",
    bg=PANEL,
    fg=DANGER,
    font=("Arial", 10, "bold")
)
session_status_label.pack(side="left")

logout_top_btn = tk.Button(
    session_bar,
    text="Logout",
    command=logout_active_session,
    bg=DANGER,
    fg=WHITE,
    activebackground=PURPLE,
    activeforeground=WHITE,
    font=("Arial", 9, "bold"),
    relief="flat",
    padx=10,
    pady=3,
    cursor="hand2"
)

time_label = tk.Label(
    win,
    text="",
    bg=BG,
    fg=DARK_PURPLE,
    font=("Arial", 10, "bold")
)
time_label.pack(pady=2)
show_time()


#===============REGISTRATION PANEL===============

registration_frame = tk.LabelFrame(
    win,
    text="Registration Panel (Customer, Rider & Admin)",
    font=("Arial", 11, "bold"),
    bg=PANEL,
    fg=DARK_PURPLE,
    padx=10,
    pady=8,
    relief="groove",
    bd=2
)
registration_frame.pack(fill="x", padx=15, pady=4)


def make_main_button(parent, text, command, colour=PURPLE):
    return tk.Button(
        parent,
        text=text,
        command=command,
        bg=colour,
        fg=WHITE,
        activebackground=TEAL,
        activeforeground=WHITE,
        font=("Arial", 10, "bold"),
        relief="flat",
        padx=10,
        pady=7,
        cursor="hand2"
    )


make_main_button(
    registration_frame,
    "Customer Registration",
    lambda: open_registration("Customer"),
    PURPLE
).pack(side="left", expand=True, fill="x", padx=5)

make_main_button(
    registration_frame,
    "Rider Registration (License & Bike)",
    lambda: open_registration("Rider"),
    INDIGO
).pack(side="left", expand=True, fill="x", padx=5)

make_main_button(
    registration_frame,
    "Admin Registration",
    lambda: open_registration("Admin"),
    TEAL
).pack(side="left", expand=True, fill="x", padx=5)


#===============APPLICATION TABS===============

notebook = ttk.Notebook(win)
notebook.pack(fill="both", expand=True, padx=15, pady=6)

# TAB 1: RIDE BOOK & CONFIRM PAGE
booking_tab = tk.Frame(notebook, bg=BG)
notebook.add(booking_tab, text="Ride Book & Confirm")

booking_canvas = tk.Canvas(booking_tab, bg=BG, highlightthickness=0)
booking_scrollbar = ttk.Scrollbar(booking_tab, orient="vertical", command=booking_canvas.yview)
booking_form = tk.Frame(booking_canvas, bg=PANEL, padx=18, pady=12)

booking_form.bind(
    "<Configure>",
    lambda e: booking_canvas.configure(scrollregion=booking_canvas.bbox("all"))
)
booking_canvas.create_window((0, 0), window=booking_form, anchor="nw", width=1060)
booking_canvas.configure(yscrollcommand=booking_scrollbar.set)

booking_canvas.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=8)
booking_scrollbar.pack(side="right", fill="y", pady=8)


def add_label(text):
    """Create a consistent field label inside the booking form."""
    tk.Label(
        booking_form,
        text=text,
        bg=PANEL,
        fg=TEXT,
        font=("Arial", 10, "bold")
    ).pack(anchor="w", pady=(5, 0))


tk.Label(
    booking_form,
    text="Ride Booking, Online Payment & Confirmation Page",
    font=("Arial", 15, "bold"),
    bg=PANEL,
    fg=DARK_PURPLE
).pack(anchor="w", pady=(0, 6))

add_label("Select Customer")
customer_combo = ttk.Combobox(booking_form, state="readonly")
customer_combo.pack(fill="x")
customer_combo.bind("<<ComboboxSelected>>", update_payment_accounts_summary)

add_label("Select Rider")
rider_combo = ttk.Combobox(booking_form, state="readonly")
rider_combo.pack(fill="x")
rider_combo.bind("<<ComboboxSelected>>", update_payment_accounts_summary)

payment_accounts_label = tk.Label(
    booking_form,
    text="Customer Account: Not selected  |  Rider Account (95%): Not selected  |  Admin Account (5%): Checking...",
    bg=LIGHT_TEAL,
    fg=DARK_PURPLE,
    font=("Arial", 9, "bold"),
    wraplength=1000,
    justify="left",
    padx=8,
    pady=5
)
payment_accounts_label.pack(fill="x", pady=(6, 2))

add_label("Pickup Location")
pickup_entry = tk.Entry(booking_form, bg=WHITE, fg=TEXT)
pickup_entry.pack(fill="x")

add_label("Drop-off / Destination")
destination_entry = tk.Entry(booking_form, bg=WHITE, fg=TEXT)
destination_entry.pack(fill="x")

add_label("Distance in KM (Auto-estimated from Pickup & Drop-off, or editable)")
distance_entry = tk.Entry(booking_form, bg=WHITE, fg=TEXT)
distance_entry.pack(fill="x")

fare_label = tk.Label(
    booking_form,
    text="Distance: 0.0 KM | Estimated Fare: Rs. 0.00 (Admin 5%: Rs. 0.00 | Rider 95%: Rs. 0.00)",
    bg=PANEL,
    fg=DARK_PURPLE,
    font=("Arial", 11, "bold"),
    wraplength=1000,
    justify="left"
)
fare_label.pack(anchor="w", pady=8)

action_row_1 = tk.Frame(booking_form, bg=PANEL)
action_row_1.pack(fill="x", pady=3)

make_main_button(
    action_row_1,
    "Auto Distance & Calculate Fare (5% Admin)",
    lambda: auto_calculate_distance_and_fare(show_popup=True),
    INDIGO
).pack(side="left", expand=True, fill="x", padx=(0, 5))

make_main_button(
    action_row_1,
    "Open Google Maps",
    open_maps,
    TEAL
).pack(side="left", expand=True, fill="x", padx=(5, 0))

# Online payment controls using registered accounts
online_pay_box = tk.LabelFrame(
    booking_form,
    text="Online Payment (JazzCash / EasyPaisa / Bank Account)",
    font=("Arial", 11, "bold"),
    bg=BG,
    fg=DARK_PURPLE,
    padx=12,
    pady=8
)
online_pay_box.pack(fill="x", pady=6)

pay_row = tk.Frame(online_pay_box, bg=BG)
pay_row.pack(fill="x")

tk.Label(pay_row, text="Payment Channel:", bg=BG, fg=TEXT, font=("Arial", 10, "bold")).pack(side="left", padx=(0, 6))
payment_method_combo = ttk.Combobox(pay_row, values=ACCOUNT_TYPES, state="readonly", width=18)
payment_method_combo.set(ACCOUNT_TYPES[0])
payment_method_combo.pack(side="left", padx=(0, 14))

tk.Label(pay_row, text="Payment PIN / Reference (Demo):", bg=BG, fg=TEXT, font=("Arial", 10, "bold")).pack(side="left", padx=(0, 6))
payment_pin_entry = tk.Entry(pay_row, show="*", bg=WHITE, fg=TEXT, width=20)
payment_pin_entry.pack(side="left", padx=(0, 8))

make_main_button(
    pay_row,
    "Pay Ride Online",
    pay_ride_online,
    TEAL
).pack(side="left", padx=(0, 6))

make_main_button(
    pay_row,
    "View / Save Receipt",
    lambda: view_or_save_payment_receipt(),
    PURPLE
).pack(side="right")

add_label("Customer CNIC - Last 4 Digits")
customer_cnic_entry = tk.Entry(booking_form, bg=WHITE, fg=TEXT)
customer_cnic_entry.pack(fill="x")

add_label("Rider CNIC - Last 4 Digits")
rider_cnic_entry = tk.Entry(booking_form, bg=WHITE, fg=TEXT)
rider_cnic_entry.pack(fill="x")

customer_fingerprint = tk.BooleanVar(value=False)
rider_fingerprint = tk.BooleanVar(value=False)

tk.Checkbutton(
    booking_form,
    text="Customer fingerprint verification (Demo)",
    variable=customer_fingerprint,
    bg=PANEL,
    fg=TEXT,
    activebackground=PANEL,
    selectcolor=WHITE
).pack(anchor="w")

tk.Checkbutton(
    booking_form,
    text="Rider fingerprint verification (Demo)",
    variable=rider_fingerprint,
    bg=PANEL,
    fg=TEXT,
    activebackground=PANEL,
    selectcolor=WHITE
).pack(anchor="w")

add_label("OTP Verification")
otp_entry = tk.Entry(booking_form, bg=WHITE, fg=TEXT)
otp_entry.pack(fill="x")

make_main_button(
    booking_form, "Generate OTP", generate_otp, INDIGO
).pack(fill="x", pady=5)

confirm_row = tk.Frame(booking_form, bg=PANEL)
confirm_row.pack(fill="x", pady=6)

make_main_button(
    confirm_row, "Confirm Ride", book_ride, TEAL
).pack(side="left", expand=True, fill="x", padx=(0, 5))

make_main_button(
    confirm_row, "Customer Ride Confirm", confirm_ride_by_customer, PURPLE
).pack(side="left", expand=True, fill="x", padx=(5, 0))

make_main_button(
    booking_form, "Report Route Deviation",
    route_deviation_alert, DANGER
).pack(fill="x", pady=5)


# TAB 2: LOGIN & USER PROFILE (CUSTOMER & RIDER)
profile_tab = tk.Frame(notebook, bg=BG)
notebook.add(profile_tab, text="Login / My Profile")

profile_canvas = tk.Canvas(profile_tab, bg=BG, highlightthickness=0)
profile_scrollbar = ttk.Scrollbar(profile_tab, orient="vertical", command=profile_canvas.yview)
profile_container = tk.Frame(profile_canvas, bg=BG, padx=16, pady=10)

profile_container.bind(
    "<Configure>",
    lambda e: profile_canvas.configure(scrollregion=profile_canvas.bbox("all"))
)
profile_canvas.create_window((0, 0), window=profile_container, anchor="nw", width=1060)
profile_canvas.configure(yscrollcommand=profile_scrollbar.set)

profile_canvas.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=6)
profile_scrollbar.pack(side="right", fill="y", pady=6)

login_box = tk.LabelFrame(
    profile_container,
    text="User Login (Customer, Rider or Admin)",
    font=("Arial", 12, "bold"),
    bg=PANEL,
    fg=DARK_PURPLE,
    padx=16,
    pady=12
)
login_box.pack(fill="x", pady=(0, 10))

login_top_row = tk.Frame(login_box, bg=PANEL)
login_top_row.pack(fill="x", pady=4)

tk.Label(login_top_row, text="Select Role:", bg=PANEL, fg=TEXT, font=("Arial", 10, "bold")).pack(side="left", padx=(0, 8))
login_role_combo = ttk.Combobox(login_top_row, values=["Customer", "Rider", "Admin"], state="readonly", width=18)
login_role_combo.set("Customer")
login_role_combo.pack(side="left")

tk.Label(login_box, text="Registered Email", bg=PANEL, fg=TEXT, font=("Arial", 10, "bold")).pack(anchor="w", pady=(6, 0))
login_email_entry = tk.Entry(login_box, bg=WHITE, fg=TEXT)
login_email_entry.pack(fill="x", pady=2)

tk.Label(login_box, text="Registered CNIC (13 Digits)", bg=PANEL, fg=TEXT, font=("Arial", 10, "bold")).pack(anchor="w", pady=(6, 0))
login_cnic_entry = tk.Entry(login_box, show="*", bg=WHITE, fg=TEXT)
login_cnic_entry.pack(fill="x", pady=2)

login_btn_row = tk.Frame(login_box, bg=PANEL)
login_btn_row.pack(fill="x", pady=(10, 2))

make_main_button(login_btn_row, "Login", perform_user_login, PURPLE).pack(side="left", padx=(0, 8))

profile_logout_btn = tk.Button(
    login_btn_row,
    text="Logout",
    command=logout_active_session,
    bg=DANGER,
    fg=WHITE,
    activebackground=INDIGO,
    activeforeground=WHITE,
    font=("Arial", 10, "bold"),
    relief="flat",
    padx=14,
    pady=7,
    cursor="hand2"
)

profile_section = tk.LabelFrame(
    profile_container,
    text="My Profile - View & Update Your Registered Information",
    font=("Arial", 12, "bold"),
    bg=PANEL,
    fg=DARK_PURPLE,
    padx=16,
    pady=12
)
profile_section.pack(fill="both", expand=True)

profile_locked_label = tk.Label(
    profile_section,
    text="Please login as a Customer or Rider from the 'Login / My Profile' tab to view and update your profile.",
    bg=PANEL,
    fg=DANGER,
    font=("Arial", 10, "bold"),
    wraplength=1000,
    justify="left"
)
profile_locked_label.pack(anchor="w")

profile_form_frame = tk.Frame(profile_section, bg=PANEL)

profile_meta_label = tk.Label(
    profile_form_frame,
    text="",
    bg=LIGHT_TEAL,
    fg=DARK_PURPLE,
    font=("Arial", 9, "bold"),
    padx=8,
    pady=4
)
profile_meta_label.pack(fill="x", pady=(0, 8))

profile_entries = {}
profile_fields_common = [
    "Name",
    "Father Name",
    "Phone Number",
    "Email",
    "Date of Birth",
    "CNIC (13 Digits)",
    "Department",
    "University Name"
]

for f_name in profile_fields_common:
    tk.Label(profile_form_frame, text=f_name, bg=PANEL, fg=TEXT, font=("Arial", 10, "bold")).pack(anchor="w", pady=(4, 0))
    ent = tk.Entry(profile_form_frame, bg=WHITE, fg=TEXT)
    ent.pack(fill="x", pady=2)
    profile_entries[f_name] = ent

tk.Label(
    profile_form_frame,
    text="Payment Account Type (Required: JazzCash, EasyPaisa, or Bank Account)",
    bg=PANEL,
    fg=DARK_PURPLE,
    font=("Arial", 10, "bold")
).pack(anchor="w", pady=(6, 0))

profile_account_type_combo = ttk.Combobox(
    profile_form_frame,
    values=ACCOUNT_TYPES,
    state="readonly"
)
profile_account_type_combo.set(ACCOUNT_TYPES[0])
profile_account_type_combo.pack(fill="x", pady=2)

tk.Label(
    profile_form_frame,
    text="Account Number (Required for Money Transfer)",
    bg=PANEL,
    fg=DARK_PURPLE,
    font=("Arial", 10, "bold")
).pack(anchor="w", pady=(4, 0))

acct_num_ent = tk.Entry(profile_form_frame, bg=WHITE, fg=TEXT)
acct_num_ent.pack(fill="x", pady=2)
profile_entries["Account Number"] = acct_num_ent

rider_profile_extra_frame = tk.Frame(profile_form_frame, bg=PANEL)
for r_field in ["Driving License Number", "Bike Registration Number"]:
    tk.Label(rider_profile_extra_frame, text=r_field, bg=PANEL, fg=TEXT, font=("Arial", 10, "bold")).pack(anchor="w", pady=(4, 0))
    rent = tk.Entry(rider_profile_extra_frame, bg=WHITE, fg=TEXT)
    rent.pack(fill="x", pady=2)
    profile_entries[r_field] = rent

profile_photo_label = tk.Label(profile_form_frame, text="No picture uploaded", bg=PANEL, fg=DARK_PURPLE)
profile_photo_label.pack(anchor="w", pady=(8, 2))

tk.Button(
    profile_form_frame,
    text="Change Profile Picture (Optional)",
    command=lambda: choose_photo(profile_photo_path, profile_photo_label),
    bg=INDIGO,
    fg=WHITE,
    activebackground=PURPLE,
    activeforeground=WHITE,
    relief="flat",
    padx=12,
    pady=5
).pack(anchor="w", pady=4)

make_main_button(
    profile_form_frame,
    "Save & Update Profile (Sends to Admin)",
    save_profile_changes,
    TEAL
).pack(fill="x", pady=10)


# TAB 3: CONTACT ADMIN / SUPPORT PAGE
contact_tab = tk.Frame(notebook, bg=BG)
notebook.add(contact_tab, text="Contact Admin")

contact_canvas = tk.Canvas(contact_tab, bg=BG, highlightthickness=0)
contact_scrollbar = ttk.Scrollbar(contact_tab, orient="vertical", command=contact_canvas.yview)
contact_container = tk.Frame(contact_canvas, bg=BG, padx=16, pady=12)

contact_container.bind(
    "<Configure>",
    lambda e: contact_canvas.configure(scrollregion=contact_canvas.bbox("all"))
)
contact_canvas.create_window((0, 0), window=contact_container, anchor="nw", width=1060)
contact_canvas.configure(yscrollcommand=contact_scrollbar.set)

contact_canvas.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=8)
contact_scrollbar.pack(side="right", fill="y", pady=8)

contact_card = tk.LabelFrame(
    contact_container,
    text="Contact Administrator - Report an Issue or Send a Message",
    font=("Arial", 13, "bold"),
    bg=PANEL,
    fg=DARK_PURPLE,
    padx=20,
    pady=16
)
contact_card.pack(fill="both", expand=True)

tk.Label(
    contact_card,
    text="If you need help with a ride, registration, account, or any other issue, fill in your details and click 'Send Message' below to send it directly to the Administrator.",
    bg=PANEL,
    fg=TEXT,
    font=("Arial", 10),
    wraplength=1000,
    justify="left"
).pack(anchor="w", pady=(0, 10))

tk.Label(contact_card, text="Your Name", bg=PANEL, fg=TEXT, font=("Arial", 10, "bold")).pack(anchor="w")
contact_name_entry = tk.Entry(contact_card, bg=WHITE, fg=TEXT)
contact_name_entry.pack(fill="x", pady=(2, 8))

tk.Label(contact_card, text="Your Role", bg=PANEL, fg=TEXT, font=("Arial", 10, "bold")).pack(anchor="w")
contact_role_combo = ttk.Combobox(contact_card, values=["Customer", "Rider", "Visitor"], state="readonly")
contact_role_combo.set("Customer")
contact_role_combo.pack(fill="x", pady=(2, 8))

tk.Label(contact_card, text="Phone Number or Email", bg=PANEL, fg=TEXT, font=("Arial", 10, "bold")).pack(anchor="w")
contact_info_entry = tk.Entry(contact_card, bg=WHITE, fg=TEXT)
contact_info_entry.pack(fill="x", pady=(2, 8))

tk.Label(contact_card, text="Subject / Issue Title", bg=PANEL, fg=TEXT, font=("Arial", 10, "bold")).pack(anchor="w")
contact_subject_entry = tk.Entry(contact_card, bg=WHITE, fg=TEXT)
contact_subject_entry.pack(fill="x", pady=(2, 8))

tk.Label(contact_card, text="Message Details", bg=PANEL, fg=TEXT, font=("Arial", 10, "bold")).pack(anchor="w")
contact_msg_text = tk.Text(contact_card, height=6, bg=WHITE, fg=TEXT, relief="solid", bd=1)
contact_msg_text.pack(fill="x", pady=(2, 10))

contact_status_label = tk.Label(
    contact_card,
    text="Status: Ready to send message to Admin",
    bg=LIGHT_TEAL,
    fg=DARK_PURPLE,
    font=("Arial", 10, "bold"),
    padx=10,
    pady=6,
    anchor="w"
)
contact_status_label.pack(fill="x", pady=(0, 10))

contact_action_row = tk.Frame(contact_card, bg=PANEL)
contact_action_row.pack(fill="x", pady=(2, 4))

make_main_button(
    contact_action_row,
    "Send Message",
    submit_contact_admin,
    TEAL
).pack(side="left", expand=True, fill="x", padx=(0, 6))

make_main_button(
    contact_action_row,
    "Clear Form",
    clear_contact_admin_form,
    INDIGO
).pack(side="left", fill="x", padx=(6, 0))


# TAB 4: ADMIN AUTHORITY & SERVER HISTORY DASHBOARD
admin_tab = tk.Frame(notebook, bg=BG)
notebook.add(admin_tab, text="Admin Control & Server History")

admin_canvas = tk.Canvas(admin_tab, bg=BG, highlightthickness=0)
admin_scrollbar = ttk.Scrollbar(admin_tab, orient="vertical", command=admin_canvas.yview)
admin_panel = tk.Frame(admin_canvas, bg=BG, padx=10, pady=6)

admin_panel.bind(
    "<Configure>",
    lambda e: admin_canvas.configure(scrollregion=admin_canvas.bbox("all"))
)
admin_canvas.create_window((0, 0), window=admin_panel, anchor="nw", width=1060)
admin_canvas.configure(yscrollcommand=admin_scrollbar.set)

admin_canvas.pack(side="left", fill="both", expand=True, padx=(10, 0), pady=6)
admin_scrollbar.pack(side="right", fill="y", pady=6)

tk.Label(
    admin_panel,
    text="Administrator Authority & Master History Panel",
    font=("Arial", 17, "bold"),
    bg=BG,
    fg=DARK_PURPLE
).pack(pady=(4, 2))

tk.Label(
    admin_panel,
    text=f"Connected Server URL (Cross-Network): {SERVER_URL}  |  Database: {DB_NAME}",
    font=("Arial", 9, "bold"),
    bg=LIGHT_TEAL,
    fg=DARK_PURPLE,
    padx=10,
    pady=3
).pack(pady=(0, 4))

admin_access_label = tk.Label(
    admin_panel,
    text="Admin Dashboard Locked - Admin Login Required",
    font=("Arial", 10, "bold"),
    bg=BG,
    fg=DANGER
)
admin_access_label.pack()

admin_login_box = tk.LabelFrame(
    admin_panel,
    text="Admin Verification Login",
    font=("Arial", 11, "bold"),
    bg=PANEL,
    fg=DARK_PURPLE,
    padx=18,
    pady=12
)
admin_login_box.pack(pady=20, padx=70, fill="x")

tk.Label(admin_login_box, text="Registered Admin Email", bg=PANEL, fg=TEXT, font=("Arial", 10, "bold")).pack(anchor="w")
admin_login_email = tk.Entry(admin_login_box, bg=WHITE, fg=TEXT)
admin_login_email.pack(fill="x", pady=3)

tk.Label(admin_login_box, text="Registered Admin CNIC (13 Digits)", bg=PANEL, fg=TEXT, font=("Arial", 10, "bold")).pack(anchor="w")
admin_login_cnic = tk.Entry(admin_login_box, show="*", bg=WHITE, fg=TEXT)
admin_login_cnic.pack(fill="x", pady=3)

make_main_button(admin_login_box, "Login as Admin", admin_login, PURPLE).pack(pady=8)

admin_dashboard_body = tk.Frame(admin_panel, bg=BG)

admin_earnings_label = tk.Label(
    admin_dashboard_body,
    text="Total Admin Earnings (5% Share): Rs. 0.00",
    font=("Arial", 11, "bold"),
    bg=LIGHT_TEAL,
    fg=DARK_PURPLE,
    padx=10,
    pady=4
)
admin_earnings_label.pack(pady=4)

admin_btn_row = tk.Frame(admin_dashboard_body, bg=BG)
admin_btn_row.pack(fill="x", pady=4)

make_main_button(
    admin_btn_row,
    "Register New Admin",
    lambda: open_registration("Admin"),
    PURPLE
).pack(side="left", expand=True, fill="x", padx=4)

make_main_button(
    admin_btn_row,
    "Sync & Verify Server Store",
    sync_server_store,
    TEAL
).pack(side="left", expand=True, fill="x", padx=4)

make_main_button(
    admin_btn_row,
    "Refresh All History",
    refresh_admin_all,
    INDIGO
).pack(side="left", expand=True, fill="x", padx=4)

tk.Checkbutton(
    admin_btn_row,
    text="Auto-Sync (5s)",
    variable=auto_refresh_var,
    bg=BG,
    fg=DARK_PURPLE,
    font=("Arial", 9, "bold"),
    activebackground=BG,
    selectcolor=WHITE
).pack(side="right", padx=6)

delete_row = tk.Frame(admin_dashboard_body, bg=BG)
delete_row.pack(fill="x", pady=4)

tk.Label(delete_row, text="Remove User by ID:", bg=BG, fg=TEXT, font=("Arial", 10, "bold")).pack(side="left", padx=(4, 6))
admin_delete_id = tk.Entry(delete_row, width=10, bg=WHITE, fg=TEXT)
admin_delete_id.pack(side="left", padx=4)
make_main_button(delete_row, "Delete User", delete_user_by_id, DANGER).pack(side="left", padx=6)
make_main_button(delete_row, "Logout Admin", admin_logout, INDIGO).pack(side="right", padx=4)

tk.Label(
    admin_dashboard_body,
    text="Customer & Rider Registration & Login Details & Timestamps (Admin View)",
    font=("Arial", 11, "bold"),
    bg=BG,
    fg=TEAL
).pack(anchor="w", pady=(6, 2))

reg_login_box = tk.Text(
    admin_dashboard_body, height=9, width=100,
    bg=LIGHT_TEAL, fg=TEXT, relief="solid", bd=1
)
reg_login_box.pack(pady=3, fill="x")

tk.Label(
    admin_dashboard_body,
    text="Admin Visibility: All Registered Customers, Riders (License & Bike) & Admins",
    font=("Arial", 11, "bold"),
    bg=BG,
    fg=PURPLE
).pack(anchor="w", pady=(6, 2))

user_box = tk.Text(
    admin_dashboard_body, height=8, width=100,
    bg=WHITE, fg=TEXT, relief="solid", bd=1
)
user_box.pack(pady=3, fill="x")

tk.Label(
    admin_dashboard_body,
    text="Ride & Confirmation History (Booking Time, Customer Confirmation & 5% Admin Share)",
    font=("Arial", 11, "bold"),
    bg=BG,
    fg=PURPLE
).pack(anchor="w", pady=(6, 2))

ride_box = tk.Text(
    admin_dashboard_body, height=9, width=100,
    bg=WHITE, fg=TEXT, relief="solid", bd=1
)
ride_box.pack(pady=3, fill="x")

tk.Label(
    admin_dashboard_body,
    text="Online Payment & Account Transfer Ledger (Customer -> Rider 95% & Admin 5%)",
    font=("Arial", 11, "bold"),
    bg=BG,
    fg=TEAL
).pack(anchor="w", pady=(6, 2))

payment_box = tk.Text(
    admin_dashboard_body, height=8, width=100,
    bg=LIGHT_TEAL, fg=TEXT, relief="solid", bd=1
)
payment_box.pack(pady=3, fill="x")

tk.Label(
    admin_dashboard_body,
    text="Contact Admin / User Support Messages",
    font=("Arial", 11, "bold"),
    bg=BG,
    fg=INDIGO
).pack(anchor="w", pady=(6, 2))

support_admin_box = tk.Text(
    admin_dashboard_body, height=7, width=100,
    bg=WHITE, fg=TEXT, relief="solid", bd=1
)
support_admin_box.pack(pady=3, fill="x")

tk.Label(
    admin_dashboard_body,
    text="Server Trust Store Audit Log (Registrations, Profile Updates, Payments, Confirmations, Logins/Logouts & Safety Events)",
    font=("Arial", 11, "bold"),
    bg=BG,
    fg=DARK_PURPLE
).pack(anchor="w", pady=(6, 2))

server_box = tk.Text(
    admin_dashboard_body, height=8, width=100,
    bg=WHITE, fg=TEXT, relief="solid", bd=1
)
server_box.pack(pady=3, fill="x")

tk.Label(
    admin_dashboard_body,
    text="Safety Alerts",
    font=("Arial", 11, "bold"),
    bg=BG,
    fg=DANGER
).pack(anchor="w", pady=(6, 2))

alert_box = tk.Text(
    admin_dashboard_body, height=5, width=100,
    bg=LIGHT_TEAL, fg=TEXT, relief="solid", bd=1
)
alert_box.pack(pady=3, fill="x")


#===============START APPLICATION===============

server_instance = start_background_server() if RUN_EMBEDDED_SERVER else None
refresh_users()
restore_persisted_sessions()
update_session_banner()
win.after(5000, poll_admin_updates)
win.mainloop()
if server_instance is not None:
    server_instance.shutdown()

   
