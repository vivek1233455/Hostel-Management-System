import sys
from datetime import date
import mysql.connector
from mysql.connector import Error

# ---------------------------------------------------------------- CONFIG
DB_NAME = "hostel_db"
DB_CONFIG = {
    "host": "localhost",
    "user": "root",
    "password": "vicky@29",
}

# ---------------------------------------------------------------- DB SETUP
SCHEMA = [
    """CREATE TABLE IF NOT EXISTS students (
        student_id     INT AUTO_INCREMENT PRIMARY KEY,
        name           VARCHAR(100) NOT NULL,
        gender         ENUM('Male','Female','Other') NOT NULL,
        phone          VARCHAR(15),
        email          VARCHAR(100),
        course         VARCHAR(100),
        address        VARCHAR(255),
        admission_date DATE NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS rooms (
        room_id     INT AUTO_INCREMENT PRIMARY KEY,
        room_no     VARCHAR(10) NOT NULL UNIQUE,
        block       VARCHAR(20),
        capacity    INT NOT NULL CHECK (capacity > 0),
        monthly_fee DECIMAL(10,2) NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS allocations (
        allocation_id INT AUTO_INCREMENT PRIMARY KEY,
        student_id    INT NOT NULL,
        room_id       INT NOT NULL,
        allocated_on  DATE NOT NULL,
        vacated_on    DATE NULL,
        status        ENUM('Active','Vacated') NOT NULL DEFAULT 'Active',
        FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE,
        FOREIGN KEY (room_id)    REFERENCES rooms(room_id)       ON DELETE CASCADE
    )""",
    """CREATE TABLE IF NOT EXISTS payments (
        payment_id   INT AUTO_INCREMENT PRIMARY KEY,
        student_id   INT NOT NULL,
        amount       DECIMAL(10,2) NOT NULL,
        payment_date DATE NOT NULL,
        month_for    VARCHAR(20),
        mode         ENUM('Cash','UPI','Card','Bank Transfer') DEFAULT 'Cash',
        remarks      VARCHAR(255),
        FOREIGN KEY (student_id) REFERENCES students(student_id) ON DELETE CASCADE
    )""",
]


def connect():
    """Create the database if needed and return a connection to it."""
    conn = mysql.connector.connect(**DB_CONFIG)
    cur = conn.cursor()
    cur.execute(f"CREATE DATABASE IF NOT EXISTS {DB_NAME}")
    cur.execute(f"USE {DB_NAME}")
    for stmt in SCHEMA:
        cur.execute(stmt)
    conn.commit()
    cur.close()
    return conn


# ---------------------------------------------------------------- HELPERS
def run(conn, sql, params=None, fetch=False, many=False):
    cur = conn.cursor()
    try:
        cur.execute(sql, params or ())
        if fetch:
            return cur.fetchall()
        conn.commit()
        return cur.lastrowid
    finally:
        cur.close()


def show_table(headers, rows):
    if not rows:
        print("  (no records)")
        return
    rows = [["" if v is None else str(v) for v in r] for r in rows]
    widths = [max(len(str(h)), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    line = "+-" + "-+-".join("-" * w for w in widths) + "-+"
    print(line)
    print("| " + " | ".join(str(h).ljust(w) for h, w in zip(headers, widths)) + " |")
    print(line)
    for r in rows:
        print("| " + " | ".join(v.ljust(w) for v, w in zip(r, widths)) + " |")
    print(line)


def ask(prompt, required=True, cast=str, default=None):
    while True:
        val = input(prompt).strip()
        if not val:
            if default is not None:
                return default
            if not required:
                return None
            print("  This field is required.")
            continue
        try:
            return cast(val)
        except ValueError:
            print("  Invalid input, try again.")


def ask_date(prompt):
    while True:
        val = input(f"{prompt} (YYYY-MM-DD, Enter = today): ").strip()
        if not val:
            return date.today()
        try:
            return date.fromisoformat(val)
        except ValueError:
            print("  Invalid date format.")


# ---------------------------------------------------------------- STUDENTS
def add_student(conn):
    print("\n--- Student Admission ---")
    name = ask("Name: ")
    gender = ""
    while gender not in ("Male", "Female", "Other"):
        gender = ask("Gender (Male/Female/Other): ").capitalize()
    phone = ask("Phone: ", required=False)
    email = ask("Email: ", required=False)
    course = ask("Course: ", required=False)
    address = ask("Address: ", required=False)
    adm = ask_date("Admission date")
    sid = run(conn,
              "INSERT INTO students (name, gender, phone, email, course, address, admission_date) "
              "VALUES (%s,%s,%s,%s,%s,%s,%s)",
              (name, gender, phone, email, course, address, adm))
    print(f"Student admitted successfully. Student ID = {sid}")


def view_students(conn):
    rows = run(conn,
               "SELECT student_id, name, gender, phone, course, admission_date "
               "FROM students ORDER BY student_id", fetch=True)
    print("\n--- All Students ---")
    show_table(["ID", "Name", "Gender", "Phone", "Course", "Admitted"], rows)


def search_student(conn):
    key = ask("Search by name or ID: ")
    rows = run(conn,
               "SELECT student_id, name, gender, phone, email, course, admission_date "
               "FROM students WHERE name LIKE %s OR student_id = %s",
               (f"%{key}%", key if key.isdigit() else -1), fetch=True)
    show_table(["ID", "Name", "Gender", "Phone", "Email", "Course", "Admitted"], rows)


def delete_student(conn):
    sid = ask("Student ID to remove: ", cast=int)
    active = run(conn, "SELECT COUNT(*) FROM allocations WHERE student_id=%s AND status='Active'",
                 (sid,), fetch=True)[0][0]
    if active:
        print("Student still has an active room. Vacate the room first.")
        return
    if input("This also deletes their payment history. Confirm (y/n)? ").lower() == "y":
        run(conn, "DELETE FROM students WHERE student_id=%s", (sid,))
        print("Student removed.")


# ---------------------------------------------------------------- ROOMS
def add_room(conn):
    print("\n--- Add Room ---")
    room_no = ask("Room number: ")
    block = ask("Block: ", required=False)
    capacity = ask("Capacity (beds): ", cast=int)
    fee = ask("Monthly fee: ", cast=float)
    try:
        run(conn, "INSERT INTO rooms (room_no, block, capacity, monthly_fee) VALUES (%s,%s,%s,%s)",
            (room_no, block, capacity, fee))
        print("Room added.")
    except Error as e:
        print("Could not add room:", e.msg)


def view_rooms(conn):
    rows = run(conn, """
        SELECT r.room_id, r.room_no, r.block, r.capacity, r.monthly_fee,
               COUNT(a.allocation_id) AS occupied,
               r.capacity - COUNT(a.allocation_id) AS vacant
        FROM rooms r
        LEFT JOIN allocations a ON a.room_id = r.room_id AND a.status = 'Active'
        GROUP BY r.room_id ORDER BY r.room_no""", fetch=True)
    print("\n--- All Rooms ---")
    show_table(["ID", "Room", "Block", "Capacity", "Fee/Month", "Occupied", "Vacant"], rows)


# ---------------------------------------------------------------- ALLOCATION
def allocate_room(conn):
    print("\n--- Room Allocation ---")
    sid = ask("Student ID: ", cast=int)
    if not run(conn, "SELECT 1 FROM students WHERE student_id=%s", (sid,), fetch=True):
        print("Student not found.")
        return
    if run(conn, "SELECT 1 FROM allocations WHERE student_id=%s AND status='Active'", (sid,), fetch=True):
        print("Student already has an active room allocation.")
        return

    vacant = run(conn, """
        SELECT r.room_id, r.room_no, r.block, r.monthly_fee,
               r.capacity - COUNT(a.allocation_id) AS vacant
        FROM rooms r
        LEFT JOIN allocations a ON a.room_id = r.room_id AND a.status = 'Active'
        GROUP BY r.room_id HAVING vacant > 0 ORDER BY r.room_no""", fetch=True)
    if not vacant:
        print("No vacant rooms available.")
        return
    print("Rooms with vacancy:")
    show_table(["ID", "Room", "Block", "Fee/Month", "Vacant Beds"], vacant)

    rid = ask("Room ID to allocate: ", cast=int)
    if rid not in [v[0] for v in vacant]:
        print("Invalid choice or room is full.")
        return
    run(conn, "INSERT INTO allocations (student_id, room_id, allocated_on) VALUES (%s,%s,%s)",
        (sid, rid, ask_date("Allocation date")))
    print("Room allocated successfully.")


def vacate_room(conn):
    print("\n--- Vacate Room ---")
    sid = ask("Student ID: ", cast=int)
    row = run(conn, "SELECT allocation_id FROM allocations WHERE student_id=%s AND status='Active'",
              (sid,), fetch=True)
    if not row:
        print("This student has no active allocation.")
        return
    run(conn, "UPDATE allocations SET status='Vacated', vacated_on=%s WHERE allocation_id=%s",
        (ask_date("Vacating date"), row[0][0]))
    print("Room vacated.")


def view_allocations(conn):
    rows = run(conn, """
        SELECT a.allocation_id, s.student_id, s.name, r.room_no, r.block,
               a.allocated_on, a.vacated_on, a.status
        FROM allocations a
        JOIN students s ON s.student_id = a.student_id
        JOIN rooms r ON r.room_id = a.room_id
        ORDER BY a.status, a.allocation_id""", fetch=True)
    print("\n--- Allocations ---")
    show_table(["Alloc", "Stu ID", "Student", "Room", "Block", "From", "To", "Status"], rows)


# ---------------------------------------------------------------- FEES
def record_payment(conn):
    print("\n--- Record Fee Payment ---")
    sid = ask("Student ID: ", cast=int)
    if not run(conn, "SELECT 1 FROM students WHERE student_id=%s", (sid,), fetch=True):
        print("Student not found.")
        return
    amount = ask("Amount: ", cast=float)
    month_for = ask("Month for (e.g. Jan 2026): ", required=False)
    mode = ""
    while mode not in ("Cash", "UPI", "Card", "Bank Transfer"):
        mode = ask("Mode (Cash/UPI/Card/Bank Transfer): ", default="Cash").title()
        if mode == "Upi":
            mode = "UPI"
    remarks = ask("Remarks: ", required=False)
    pid = run(conn,
              "INSERT INTO payments (student_id, amount, payment_date, month_for, mode, remarks) "
              "VALUES (%s,%s,%s,%s,%s,%s)",
              (sid, amount, ask_date("Payment date"), month_for, mode, remarks))
    print(f"Payment recorded. Receipt No = {pid}")


def payment_history(conn):
    sid = ask("Student ID: ", cast=int)
    rows = run(conn, "SELECT payment_id, amount, payment_date, month_for, mode, remarks "
                     "FROM payments WHERE student_id=%s ORDER BY payment_date", (sid,), fetch=True)
    print("\n--- Payment History ---")
    show_table(["Receipt", "Amount", "Date", "Month", "Mode", "Remarks"], rows)
    total = sum(float(r[1]) for r in rows)
    print(f"Total paid: {total:.2f}")


def fee_dues(conn):
    """Fee due = monthly room fee x months stayed (incl. current month) - total paid."""
    rows = run(conn, """
        SELECT s.student_id, s.name, f.total_fee,
               IFNULL(p.paid, 0) AS paid,
               f.total_fee - IFNULL(p.paid, 0) AS due
        FROM students s
        JOIN (SELECT a.student_id,
                     SUM(r.monthly_fee *
                         (TIMESTAMPDIFF(MONTH, a.allocated_on, IFNULL(a.vacated_on, CURDATE())) + 1)) AS total_fee
              FROM allocations a JOIN rooms r ON r.room_id = a.room_id
              GROUP BY a.student_id) f ON f.student_id = s.student_id
        LEFT JOIN (SELECT student_id, SUM(amount) AS paid FROM payments GROUP BY student_id) p
               ON p.student_id = s.student_id
        WHERE f.total_fee - IFNULL(p.paid, 0) > 0
        ORDER BY due DESC""", fetch=True)
    print("\n--- Pending Fee Report ---")
    show_table(["ID", "Name", "Total Fee", "Paid", "Due"], rows)
    if rows:
        print(f"Total outstanding: {sum(float(r[4]) for r in rows):.2f}")


# ---------------------------------------------------------------- REPORTS
def vacancy_report(conn):
    rows = run(conn, """
        SELECT r.room_no, r.block, r.capacity,
               COUNT(a.allocation_id) AS occupied,
               r.capacity - COUNT(a.allocation_id) AS vacant
        FROM rooms r
        LEFT JOIN allocations a ON a.room_id = r.room_id AND a.status = 'Active'
        GROUP BY r.room_id ORDER BY r.block, r.room_no""", fetch=True)
    print("\n--- Vacancy Report ---")
    show_table(["Room", "Block", "Capacity", "Occupied", "Vacant"], rows)
    cap = sum(r[2] for r in rows)
    occ = sum(r[3] for r in rows)
    print(f"Total beds: {cap} | Occupied: {occ} | Vacant: {cap - occ}")
    if cap:
        print(f"Occupancy: {occ / cap * 100:.1f}%")


def room_occupants(conn):
    rno = ask("Room number: ")
    rows = run(conn, """
        SELECT s.student_id, s.name, s.phone, a.allocated_on
        FROM allocations a
        JOIN students s ON s.student_id = a.student_id
        JOIN rooms r ON r.room_id = a.room_id
        WHERE r.room_no = %s AND a.status = 'Active'""", (rno,), fetch=True)
    print(f"\n--- Occupants of Room {rno} ---")
    show_table(["ID", "Name", "Phone", "Since"], rows)


# ---------------------------------------------------------------- MENUS
def menu(title, options):
    while True:
        print(f"\n=== {title} ===")
        for i, (label, _) in enumerate(options, 1):
            print(f" {i}. {label}")
        print(" 0. Back")
        choice = input("Choose: ").strip()
        if choice == "0":
            return
        if choice.isdigit() and 1 <= int(choice) <= len(options):
            options[int(choice) - 1][1]()
        else:
            print("Invalid choice.")


def main():
    try:
        conn = connect()
    except Error as e:
        print("Could not connect to MySQL:", e)
        print("Check DB_CONFIG (user/password) at the top of this file.")
        sys.exit(1)

    while True:
        print("\n" + "=" * 36)
        print("      HOSTEL MANAGEMENT SYSTEM")
        print("=" * 36)
        print(" 1. Student Admission")
        print(" 2. Room Management & Allocation")
        print(" 3. Hostel Fee Management")
        print(" 4. Reports (Vacancy)")
        print(" 0. Exit")
        choice = input("Choose: ").strip()
        try:
            if choice == "1":
                menu("Students", [
                    ("Admit new student", lambda: add_student(conn)),
                    ("View all students", lambda: view_students(conn)),
                    ("Search student", lambda: search_student(conn)),
                    ("Remove student", lambda: delete_student(conn)),
                ])
            elif choice == "2":
                menu("Rooms & Allocation", [
                    ("Add room", lambda: add_room(conn)),
                    ("View rooms", lambda: view_rooms(conn)),
                    ("Allocate room to student", lambda: allocate_room(conn)),
                    ("Vacate room", lambda: vacate_room(conn)),
                    ("View all allocations", lambda: view_allocations(conn)),
                ])
            elif choice == "3":
                menu("Fee Management", [
                    ("Record payment", lambda: record_payment(conn)),
                    ("Student payment history", lambda: payment_history(conn)),
                    ("Pending fee / dues report", lambda: fee_dues(conn)),
                ])
            elif choice == "4":
                menu("Reports", [
                    ("Vacancy report", lambda: vacancy_report(conn)),
                    ("Room occupants", lambda: room_occupants(conn)),
                ])
            elif choice == "0":
                print("Goodbye!")
                break
            else:
                print("Invalid choice.")
        except Error as e:
            print("Database error:", e.msg)
        except KeyboardInterrupt:
            print("\nCancelled.")

    conn.close()


if __name__ == "__main__":
    main()
