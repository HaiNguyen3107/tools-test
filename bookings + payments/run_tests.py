"""
Agoda API Test Runner
Chạy tự động toàn bộ testcases cho module Payment & Booking
và generate báo cáo HTML.

Usage:
    python run_tests.py

Yêu cầu:
    pip install requests beautifulsoup4 tabulate

Hoặc:
    pip install -r requirements_test.txt
"""

import requests
import MySQLdb
import time
import json
import sys
import os
from datetime import datetime
from typing import Any

# UTF-8 output for Windows
if sys.platform == "win32":
    import codecs
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.buffer, "strict")
    sys.stderr = codecs.getwriter("utf-8")(sys.stderr.buffer, "strict")

# ─── CẤU HÌNH ────────────────────────────────────────────────────────────────

BASE_URL = "http://localhost:8000"
API_BASE = f"{BASE_URL}/api"

DB_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "01249383640az",
    "database": "agoda",
}

TEST_ACCOUNTS = {
    "customer":   {"username": "haikeke",         "password": "123456"},
    "staff":      {"username": "hotelstaff1",      "password": "123456"},
    "admin":      {"username": "admin",             "password": "123456"},
    "airstaff":   {"username": "airstaff1",       "password": "123456"},
}

# ─── KẾT NỐI DATABASE ────────────────────────────────────────────────────────

def get_db_connection():
    import MySQLdb
    return MySQLdb.connect(**DB_CONFIG)


def db_query(query: str, params: tuple = (), fetch_one: bool = False, fetch_all: bool = False):
    conn = get_db_connection()
    cursor = conn.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute(query, params)
    if fetch_one:
        result = cursor.fetchone()
    elif fetch_all:
        result = cursor.fetchall()
    else:
        conn.commit()
        result = cursor.lastrowid
    cursor.close()
    conn.close()
    return result


def db_execute_script(script: str):
    import MySQLdb
    conn = MySQLdb.connect(**DB_CONFIG)
    cursor = conn.cursor()
    statements = [s.strip() for s in script.split(";") if s.strip() and not s.strip().startswith("--")]
    for stmt in statements:
        try:
            cursor.execute(stmt)
        except Exception:
            pass
    conn.commit()
    cursor.close()
    conn.close()


def db_get_value(query: str, params: tuple = ()) -> Any:
    result = db_query(query, params, fetch_one=True)
    return list(result.values())[0] if result else None


# ─── ROLLBACK ────────────────────────────────────────────────────────────────

ROLLBACK_SQL = """
SET FOREIGN_KEY_CHECKS = 0;
UPDATE bookings_booking SET
    status = CASE id
        WHEN 3 THEN 2 WHEN 4 THEN 4 WHEN 5 THEN 3
        WHEN 6 THEN 2 WHEN 7 THEN 4 WHEN 8 THEN 3
    END,
    payment_status = CASE id
        WHEN 3 THEN 2 WHEN 4 THEN 2 WHEN 5 THEN 7
        WHEN 6 THEN 2 WHEN 7 THEN 2 WHEN 8 THEN 7
    END,
    refund_amount = CASE WHEN id IN (5,8) THEN CASE WHEN id=5 THEN 950000 WHEN id=8 THEN 767000 END ELSE NULL END
WHERE id IN (3,4,5,6,7,8);
UPDATE bookings_booking SET status = 3, payment_status = 7 WHERE status = 5;
DELETE FROM payments_payment WHERE id IN (3,6);
INSERT INTO payments_payment (id, booking_id, amount, method, status, transaction_id, created_at)
VALUES (3, 4, 1387000, 1, '2', NULL, '2026-01-31 08:05:00');
INSERT INTO payments_payment (id, booking_id, amount, method, status, transaction_id, created_at)
VALUES (6, 7, 767000,  1, '2', NULL, '2026-01-09 14:05:00');
UPDATE payments_payment SET status = '2' WHERE id IN (2,5);
SET FOREIGN_KEY_CHECKS = 1;
"""


def rollback_data():
    print("[ROLLBACK] Restoring database to original test state...")
    try:
        db_execute_script(ROLLBACK_SQL)
        print("[ROLLBACK] OK - Done")
    except Exception as e:
        print(f"[ROLLBACK] FAIL: {e}")


# ─── AUTH ─────────────────────────────────────────────────────────────────────

class AuthManager:
    def __init__(self):
        self.tokens = {}

    def login(self, role: str) -> str:
        if role in self.tokens:
            return self.tokens[role]
        account = TEST_ACCOUNTS.get(role)
        if not account:
            raise ValueError(f"Unknown role: {role}")
        resp = requests.post(
            f"{API_BASE}/accounts/login/",
            json={"username": account["username"], "password": account["password"]},
            timeout=10,
        )
        if resp.status_code != 200 or not resp.json().get("isSuccess"):
            raise RuntimeError(f"Login failed for {role}: {resp.text}")
        token = resp.json()["data"]["access"]
        self.tokens[role] = token
        print(f"[AUTH] OK - {role} logged in")
        return token

    def get_headers(self, role: str) -> dict:
        token = self.login(role)
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def logout(self, role: str):
        if role in self.tokens:
            del self.tokens[role]


auth = AuthManager()


# ─── HTTP HELPERS ─────────────────────────────────────────────────────────────

def api_get(role: str, path: str, params: dict = None, expected_status: int = 200):
    url = f"{API_BASE}{path}"
    headers = auth.get_headers(role)
    resp = requests.get(url, headers=headers, params=params, timeout=15)
    if resp.status_code == 401:
        auth.logout(role)
        headers = auth.get_headers(role)
        resp = requests.get(url, headers=headers, params=params, timeout=15)
    return _check_response(resp, expected_status)


def api_post(role: str, path: str, json_data: dict = None, expected_status: int = 200):
    url = f"{API_BASE}{path}"
    headers = auth.get_headers(role)
    resp = requests.post(url, headers=headers, json=json_data, timeout=15)
    if resp.status_code == 401:
        auth.logout(role)
        headers = auth.get_headers(role)
        resp = requests.post(url, headers=headers, json=json_data, timeout=15)
    return _check_response(resp, expected_status)


def api_put(role: str, path: str, json_data: dict, expected_status: int = 200):
    url = f"{API_BASE}{path}"
    headers = auth.get_headers(role)
    resp = requests.put(url, headers=headers, json=json_data, timeout=15)
    if resp.status_code == 401:
        auth.logout(role)
        headers = auth.get_headers(role)
        resp = requests.put(url, headers=headers, json=json_data, timeout=15)
    return _check_response(resp, expected_status)


def api_delete(role: str, path: str, expected_status: int = 200):
    url = f"{API_BASE}{path}"
    headers = auth.get_headers(role)
    resp = requests.delete(url, headers=headers, timeout=15)
    if resp.status_code == 401:
        auth.logout(role)
        headers = auth.get_headers(role)
        resp = requests.delete(url, headers=headers, timeout=15)
    return _check_response(resp, expected_status)


def _check_response(resp: requests.Response, expected_status: int):
    return {
        "status_code": resp.status_code,
        "expected": expected_status,
        "passed": resp.status_code == expected_status,
        "json": resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {},
        "text": resp.text[:500],
    }


# ─── DB VERIFY ───────────────────────────────────────────────────────────────

def db_verify_payment(payment_id: int) -> dict:
    row = db_query(
        "SELECT id, booking_id, amount, method, status, transaction_id, created_at "
        "FROM payments_payment WHERE id = %s", (payment_id,), fetch_one=True)
    return row or {}


def db_verify_booking(booking_id: int) -> dict:
    row = db_query(
        "SELECT id, booking_code, service_type, user_id, status, payment_status, "
        "total_price, discount_amount, final_price, refund_amount "
        "FROM bookings_booking WHERE id = %s", (booking_id,), fetch_one=True)
    return row or {}


# ─── TEST RESULT ─────────────────────────────────────────────────────────────

class TestResult:
    def __init__(self, tc_id: str, name: str, priority: str = "P1"):
        self.tc_id = tc_id
        self.name = name
        self.priority = priority
        self.passed: bool | None = None
        self.actual_status: int | None = None
        self.expected_status: int = 200
        self.response: dict = {}
        self.error: str = ""
        self.notes: str = ""
        self.start_time: float = 0
        self.end_time: float = 0

    def finish(self, passed: bool, response: dict = None, error: str = ""):
        self.passed = passed
        if response:
            self.response = response
            self.actual_status = response.get("status_code")
        if error:
            self.error = error

    @property
    def duration_ms(self) -> int:
        return round((self.end_time - self.start_time) * 1000)

    def to_row(self) -> list:
        icon = "[PASS]" if self.passed else ("[FAIL]" if self.passed is False else "[SKIP]")
        return [
            self.tc_id, self.name, self.priority,
            str(self.expected_status), str(self.actual_status or "-"),
            icon, self.notes or self.error[:60],
        ]


# ─── TEST RUNNER ─────────────────────────────────────────────────────────────

results: list[TestResult] = []


def run_test(tc_id: str, name: str, test_fn, priority: str = "P1"):
    result = TestResult(tc_id, name, priority)
    result.start_time = time.time()
    notes = ""
    try:
        passed, notes, result = test_fn(result)
        result.finish(passed, result.response, notes if isinstance(notes, str) else "")
    except Exception as e:
        result.finish(False, error=str(e))
    result.end_time = time.time()
    results.append(result)
    icon = "[PASS]" if result.passed else ("[FAIL]" if result.passed is False else "[SKIP]")
    print(f"  {icon} {tc_id:12s}  {notes or ''}")
    return result


# ══════════════════════════════════════════════════════════════════════════════
# MODULE 1: PAYMENT TESTS  (TC-PAY-001 → TC-PAY-015)
# ══════════════════════════════════════════════════════════════════════════════

# TC-PAY-001: Xem tất cả payment (admin)
#   API    : GET /api/payments/payments/
#   Auth   : admin token
#   Expect : HTTP 200, data array, meta pagination
def test_payment_list_admin(result):
    rollback_data()
    r = api_get("admin", "/payments/payments/", expected_status=200)
    result.response = r
    passed = r["passed"] and r["json"].get("isSuccess") == True
    passed = passed and isinstance(r["json"].get("data"), (list, dict))
    return passed, f"HTTP {r.get('status_code')}", result


# TC-PAY-002: Xem payment của booking cụ thể
#   API    : GET /api/payments/payments/?booking__id=3
#   Auth   : customer token
#   Expect : HTTP 200, payment cho booking_id=3
#   NOTE   : backend filter param là "booking__id" (double-underscore lookup)
def test_payment_list_by_booking(result):
    rollback_data()
    r = api_get("customer", "/payments/payments/", params={"booking__id": 3}, expected_status=200)
    result.response = r
    passed = r["passed"] and r["json"].get("isSuccess") == True
    return passed, f"HTTP {r.get('status_code')}", result


# TC-PAY-003: Xem payment đã hoàn tiền
#   API    : GET /api/payments/payments/?status=7
#   Auth   : customer token
#   Expect : HTTP 200, trả về payments có status='7'
def test_payment_list_refunded(result):
    r = api_get("customer", "/payments/payments/", params={"status": "7"}, expected_status=200)
    result.response = r
    passed = r["passed"]
    return passed, f"HTTP {r.get('status_code')}", result


# TC-PAY-004: Filter payment theo status=2 (SUCCESS)
#   API    : GET /api/payments/payments/?status=2
#   Auth   : customer token
#   Expect : HTTP 200, chỉ payments status='2'
def test_payment_filter_by_status(result):
    rollback_data()
    r = api_get("customer", "/payments/payments/", params={"status": "2"}, expected_status=200)
    result.response = r
    passed = r["passed"] and r["json"].get("isSuccess") == True
    data = r["json"].get("data", [])
    if isinstance(data, dict):
        data = data.get("results", [])
    all_success = all(str(p.get("status")) == "2" for p in data) if data else True
    passed = passed and all_success
    return passed, f"HTTP {r.get('status_code')}, all_success={all_success}", result


# TC-PAY-005: Không có payment nào khi user không có dữ liệu
#   API    : GET /api/payments/payments/?booking__user_id=999
#   Auth   : customer token
#   Expect : HTTP 200, data=[]
#   NOTE   : backend filter param là "booking__user_id" (double-underscore lookup)
def test_payment_list_empty_user(result):
    rollback_data()
    r = api_get("customer", "/payments/payments/", params={"booking__user_id": 999}, expected_status=200)
    result.response = r
    passed = r["passed"]
    return passed, f"HTTP {r.get('status_code')}", result


# TC-PAY-006: Xem chi tiết payment thành công (id=2, AGDB00003)
#   API    : GET /api/payments/2/
#   Auth   : customer token
#   Expect : HTTP 200, amount=1,200,000, status='2'
def test_payment_detail_success(result):
    rollback_data()
    r = api_get("customer", "/payments/2/", expected_status=200)
    result.response = r
    data = r["json"].get("data", r["json"])
    amount_ok = float(data.get("amount", 0)) == 1_200_000
    passed = r["passed"] and amount_ok
    note = f"amount={data.get('amount')} {'OK' if amount_ok else 'FAIL'}"
    if not amount_ok:
        return False, f"Expected amount=1200000, got {data.get('amount')}", result
    return passed, note, result


# TC-PAY-007: Xem chi tiết payment đã hoàn tiền (id=7, REFUNDED booking 8)
#   API    : GET /api/payments/7/
#   Auth   : customer token
#   Expect : HTTP 200, status='7' (REFUNDED), booking_id=8
#   NOTE   : Payment id=4 trong DB có status='8' (REBOOKED), không phải REFUNDED.
#            Payment id=7 (booking 8) mới là payment REFUNDED đúng.
def test_payment_detail_refunded(result):
    rollback_data()
    r = api_get("customer", "/payments/7/", expected_status=200)
    result.response = r
    data = r["json"].get("data", r["json"])
    status_ok = str(data.get("status")) == "7"
    passed = r["passed"] and status_ok
    return passed, f"status={data.get('status')} {'OK' if status_ok else 'FAIL'}", result


# TC-PAY-008: Xem payment không tồn tại
#   API    : GET /api/payments/9999/
#   Auth   : customer token
#   Expect : HTTP 404
def test_payment_detail_not_found(result):
    r = api_get("customer", "/payments/9999/", expected_status=404)
    result.response = r
    passed = r["passed"]
    return passed, f"HTTP {r.get('status_code')}", result


# TC-PAY-009: Update payment status → PAID (6)
#   API    : PUT /api/payments/payments/5/update/
#   Body   : {"status": "6"}
#   Auth   : staff token
#   Expect : HTTP 200, DB: status='6'
def test_payment_update_paid(result):
    rollback_data()
    r = api_put("staff", "/payments/5/update/", {"status": "6"}, expected_status=200)
    result.response = r
    passed = r["passed"] and r["json"].get("isSuccess") == True
    after = db_verify_payment(5)
    db_ok = str(after.get("status")) == "6"
    passed = passed and db_ok
    return passed, f"HTTP {r.get('status_code')}, DB status={after.get('status')} {'OK' if db_ok else 'FAIL'}", result


# TC-PAY-010: Update payment status → REFUNDED (7)
#   API    : PUT /api/payments/payments/2/update/
#   Body   : {"status": "7"}
#   Auth   : staff token
#   Expect : HTTP 200, DB: status='7'
def test_payment_update_refunded(result):
    rollback_data()
    r = api_put("staff", "/payments/2/update/", {"status": "7"}, expected_status=200)
    result.response = r
    passed = r["passed"] and r["json"].get("isSuccess") == True
    after = db_verify_payment(2)
    db_ok = str(after.get("status")) == "7"
    passed = passed and db_ok
    return passed, f"HTTP {r.get('status_code')}, DB status={after.get('status')} {'OK' if db_ok else 'FAIL'}", result


# TC-PAY-011: Update payment không tồn tại
#   API    : PUT /api/payments/payments/9999/update/
#   Body   : {"status": "6"}
#   Auth   : staff token
#   Expect : HTTP 404
def test_payment_update_not_found(result):
    r = api_put("staff", "/payments/9999/update/", {"status": "6"}, expected_status=404)
    result.response = r
    passed = r["passed"]
    return passed, f"HTTP {r.get('status_code')}", result


# TC-PAY-012: Update payment với status không hợp lệ
#   API    : PUT /api/payments/payments/5/update/
#   Body   : {"status": "invalid"}
#   Auth   : staff token
#   Expect : HTTP 400 Bad Request
def test_payment_update_invalid_status(result):
    rollback_data()
    r = api_put("staff", "/payments/5/update/", {"status": "invalid"}, expected_status=400)
    result.response = r
    passed = r["passed"]
    return passed, f"HTTP {r.get('status_code')}", result


# TC-PAY-013: Xóa payment hợp lệ (Hotel, id=6)
#   API    : DELETE /api/payments/payments/6/delete/
#   Auth   : staff token
#   Expect : HTTP 200/204, DB: payment đã xóa
def test_payment_delete(result):
    rollback_data()
    before = db_verify_payment(6)
    if not before:
        return False, "Payment id=6 not found before test", result
    r = api_delete("staff", "/payments/6/delete/", expected_status=200)
    result.response = r
    passed = r["passed"] and r["json"].get("isSuccess") == True
    after = db_verify_payment(6)
    db_ok = after == {} or after is None
    passed = passed and db_ok
    return passed, f"HTTP {r.get('status_code')}, DB deleted={'OK' if db_ok else 'FAIL'}", result


# TC-PAY-014: Xóa payment hợp lệ (Flight, id=3)
#   API    : DELETE /api/payments/payments/3/delete/
#   Auth   : staff token
#   Expect : HTTP 200/204, DB: payment đã xóa
def test_payment_delete_flight(result):
    rollback_data()
    before = db_verify_payment(3)
    if not before:
        return False, "Payment id=3 not found before test", result
    r = api_delete("staff", "/payments/3/delete/", expected_status=200)
    result.response = r
    passed = r["passed"] and r["json"].get("isSuccess") == True
    after = db_verify_payment(3)
    db_ok = after == {} or after is None
    passed = passed and db_ok
    return passed, f"HTTP {r.get('status_code')}, DB deleted={'OK' if db_ok else 'FAIL'}", result


# TC-PAY-015: Xóa payment không tồn tại
#   API    : DELETE /api/payments/payments/9999/delete/
#   Auth   : staff token
#   Expect : HTTP 404
def test_payment_delete_not_found(result):
    r = api_delete("staff", "/payments/9999/delete/", expected_status=404)
    result.response = r
    passed = r["passed"]
    return passed, f"HTTP {r.get('status_code')}", result


# ══════════════════════════════════════════════════════════════════════════════
# MODULE 2: BOOKING TESTS  (TC-BK-001 → TC-BK-020)
# ══════════════════════════════════════════════════════════════════════════════

# TC-BK-001: Xem tất cả booking của haikeke
#   API    : GET /api/bookings/?email=haikeke3107@gmail.com
#   Auth   : customer token
#   Expect : HTTP 200, trả về danh sách bookings
def test_booking_list_all(result):
    r = api_get("customer", "/bookings/", params={"email": "haikeke3107@gmail.com"}, expected_status=200)
    result.response = r
    passed = r["passed"] and r["json"].get("isSuccess") == True
    data = r["json"].get("data", [])
    if isinstance(data, dict):
        data = data.get("results", [])
    passed = passed and len(data) >= 1
    return passed, f"HTTP {r.get('status_code')}, count={len(data)}", result


# TC-BK-002: Filter booking theo service_type=FLIGHT (3)
#   API    : GET /api/bookings/?email=haikeke3107@gmail.com&service_type=3
#   Auth   : customer token
#   Expect : HTTP 200, chỉ FLIGHT bookings
def test_booking_list_flight(result):
    r = api_get("customer", "/bookings/", params={"email": "haikeke3107@gmail.com", "service_type": 3}, expected_status=200)
    result.response = r
    data = r["json"].get("data", [])
    if isinstance(data, dict):
        data = data.get("results", [])
    all_flight = all(str(b.get("service_type")) == "3" for b in data) if data else False
    passed = r["passed"] and all_flight
    return passed, f"HTTP {r.get('status_code')}, all_flight={'OK' if all_flight else 'FAIL'}", result


# TC-BK-003: Filter booking theo service_type=HOTEL (1)
#   API    : GET /api/bookings/?email=haikeke3107@gmail.com&service_type=1
#   Auth   : customer token
#   Expect : HTTP 200, chỉ HOTEL bookings
def test_booking_list_hotel(result):
    r = api_get("customer", "/bookings/", params={"email": "haikeke3107@gmail.com", "service_type": 1}, expected_status=200)
    result.response = r
    data = r["json"].get("data", [])
    if isinstance(data, dict):
        data = data.get("results", [])
    all_hotel = all(str(b.get("service_type")) == "1" for b in data) if data else False
    passed = r["passed"] and all_hotel
    return passed, f"HTTP {r.get('status_code')}, all_hotel={'OK' if all_hotel else 'FAIL'}", result


# TC-BK-004: Xem booking CONFIRMED (id=3, AGDB00003)
#   API    : GET /api/bookings/3/
#   Auth   : customer token
#   Expect : HTTP 200, status=2, payment_status=2, booking_code=AGDB00003
def test_booking_detail_confirmed(result):
    rollback_data()
    r = api_get("customer", "/bookings/3/", expected_status=200)
    result.response = r
    data = r["json"].get("data", r["json"])
    status_ok = data.get("status") == 2
    payment_ok = data.get("payment_status") == 2
    code_ok = data.get("booking_code") == "AGDB00003"
    passed = r["passed"] and status_ok and payment_ok and code_ok
    if not status_ok:
        return False, f"Expected status=2, got {data.get('status')}", result
    return passed, f"status={data.get('status')}, pmt={data.get('payment_status')}, code={data.get('booking_code')}", result


# TC-BK-005: Xem booking COMPLETED (id=4, AGDB00004)
#   API    : GET /api/bookings/4/
#   Auth   : customer token
#   Expect : HTTP 200, status=4 (COMPLETED)
def test_booking_detail_completed(result):
    r = api_get("customer", "/bookings/4/", expected_status=200)
    result.response = r
    data = r["json"].get("data", r["json"])
    status_ok = data.get("status") == 4
    passed = r["passed"] and status_ok
    return passed, f"status={data.get('status')} {'OK' if status_ok else 'FAIL'}", result


# TC-BK-006: Xem booking CANCELLED (id=5, AGDB00005)
#   API    : GET /api/bookings/5/
#   Auth   : customer token
#   Expect : HTTP 200, status=3 (CANCELLED), refund_amount=950,000
def test_booking_detail_cancelled(result):
    r = api_get("customer", "/bookings/5/", expected_status=200)
    result.response = r
    data = r["json"].get("data", r["json"])
    status_ok = data.get("status") == 3
    refund_ok = float(data.get("refund_amount") or 0) == 950_000
    passed = r["passed"] and status_ok and refund_ok
    return passed, f"status={data.get('status')}, refund={data.get('refund_amount')} {'OK' if refund_ok else 'FAIL'}", result


# TC-BK-007: Xem booking HOTEL CONFIRMED (id=6, AGDB00006)
#   API    : GET /api/bookings/6/
#   Auth   : customer token
#   Expect : HTTP 200, service_type=1 (HOTEL), status=2 (CONFIRMED)
def test_booking_detail_hotel(result):
    r = api_get("customer", "/bookings/6/", expected_status=200)
    result.response = r
    data = r["json"].get("data", r["json"])
    service_ok = data.get("service_type") == 1
    status_ok = data.get("status") == 2
    passed = r["passed"] and service_ok and status_ok
    return passed, f"service_type={data.get('service_type')}, status={data.get('status')}", result


# TC-BK-008: Xem booking không tồn tại
#   API    : GET /api/bookings/9999/
#   Auth   : customer token
#   Expect : HTTP 404
def test_booking_detail_not_found(result):
    r = api_get("customer", "/bookings/9999/", expected_status=404)
    result.response = r
    passed = r["passed"]
    return passed, f"HTTP {r.get('status_code')}", result


# TC-BK-009: Hủy flight booking CONFIRMED — FULL REFUND 100%
#   API    : POST /api/bookings/3/cancel/
#   Auth   : customer token
#   Expect : HTTP 200, refund_amount=1,200,000 (100%)
def test_booking_cancel_flight_full_refund(result):
    rollback_data()
    r = api_post("customer", "/bookings/3/cancel/", expected_status=200)
    result.response = r
    data = r["json"]
    passed = r["passed"] and data.get("isSuccess") == True
    if passed:
        refund_ok = float(data.get("refund_amount") or 0) == 1_200_000
        passed = refund_ok
        if not refund_ok:
            return False, f"Expected refund=1200000, got {data.get('refund_amount')}", result
        return passed, f"refund={data.get('refund_amount')} OK", result
    else:
        return False, f"HTTP {r.get('status_code')}: {data.get('message', '')}", result


# TC-BK-010: Hủy hotel booking CONFIRMED — PARTIAL REFUND 50%
#   API    : POST /api/bookings/6/cancel/
#   Auth   : customer token
#   Expect : HTTP 200, refund_amount=767,000 (50% của 1,534,000)
def test_booking_cancel_hotel_partial_refund(result):
    rollback_data()
    r = api_post("customer", "/bookings/6/cancel/", expected_status=200)
    result.response = r
    data = r["json"]
    passed = r["passed"] and data.get("isSuccess") == True
    if passed:
        refund_ok = float(data.get("refund_amount") or 0) == 767_000
        passed = refund_ok
        if not refund_ok:
            return False, f"Expected refund=767000 (50%), got {data.get('refund_amount')}", result
        return passed, f"refund={data.get('refund_amount')} OK", result
    else:
        return False, f"HTTP {r.get('status_code')}: {data.get('message', '')}", result


# TC-BK-011: Hủy booking đã CANCELLED (id=5)
#   API    : POST /api/bookings/5/cancel/
#   Auth   : customer token
#   Expect : HTTP 400, message "Booking đã bị hủy rồi"
def test_booking_cancel_already_cancelled(result):
    rollback_data()
    r = api_post("customer", "/bookings/5/cancel/", expected_status=400)
    result.response = r
    passed = r["passed"]
    return passed, f"HTTP {r.get('status_code')}", result


# TC-BK-012: Hủy booking đã COMPLETED (id=4)
#   API    : POST /api/bookings/4/cancel/
#   Auth   : customer token
#   Expect : HTTP 400, message "Không thể hủy booking đã hoàn thành"
def test_booking_cancel_completed(result):
    r = api_post("customer", "/bookings/4/cancel/", expected_status=400)
    result.response = r
    passed = r["passed"]
    return passed, f"HTTP {r.get('status_code')}", result


# TC-BK-013: Hủy booking không tồn tại
#   API    : POST /api/bookings/9999/cancel/
#   Auth   : customer token
#   Expect : HTTP 404
def test_booking_cancel_not_found(result):
    r = api_post("customer", "/bookings/9999/cancel/", expected_status=404)
    result.response = r
    passed = r["passed"]
    return passed, f"HTTP {r.get('status_code')}", result


# TC-BK-014: Rebook flight đã hủy (id=5, AGDB00005)
#   API    : POST /api/bookings/5/rebook/
#   Auth   : customer token
#   Expect : HTTP 201, new_booking_id được tạo, old booking status=REBOOKED(5)
def test_booking_rebook_flight(result):
    rollback_data()
    r = api_post("customer", "/bookings/5/rebook/", expected_status=201)
    result.response = r
    data = r["json"]
    passed = r["passed"] and data.get("isSuccess") == True
    passed = passed and data.get("new_booking_id") is not None
    return passed, f"HTTP {r.get('status_code')}, new_id={data.get('new_booking_id')} {'OK' if passed else 'FAIL'}", result


# TC-BK-015: Rebook hotel đã hủy (id=8, AGDB00008)
#   API    : POST /api/bookings/8/rebook/
#   Auth   : customer token
#   Expect : HTTP 201, new_booking_id được tạo, old booking status=REBOOKED(5)
def test_booking_rebook_hotel(result):
    rollback_data()
    r = api_post("customer", "/bookings/8/rebook/", expected_status=201)
    result.response = r
    data = r["json"]
    passed = r["passed"] and data.get("isSuccess") == True
    passed = passed and data.get("new_booking_id") is not None
    return passed, f"HTTP {r.get('status_code')}, new_id={data.get('new_booking_id')} {'OK' if passed else 'FAIL'}", result


# TC-BK-016: Rebook booking chưa hủy — CONFIRMED (id=3)
#   API    : POST /api/bookings/3/rebook/
#   Auth   : customer token
#   Expect : HTTP 400 (backend đúng nghiệp vụ: chỉ rebook được từ booking đã hủy)
def test_booking_rebook_confirmed(result):
    rollback_data()
    r = api_post("customer", "/bookings/3/rebook/", expected_status=400)
    result.response = r
    data = r["json"]
    # Backend đúng nghiệp vụ khi reject rebook booking chưa hủy (trả 400)
    passed = r["passed"]  # expected_status đã = 400, nên r["passed"] sẽ True
    return passed, f"HTTP {r.get('status_code')}: {data.get('message', '')}", result


# TC-BK-017: Rebook booking COMPLETED (id=4)
#   API    : POST /api/bookings/4/rebook/
#   Auth   : customer token
#   Expect : HTTP 400 (không thể rebook booking đã COMPLETED)
def test_booking_rebook_completed(result):
    r = api_post("customer", "/bookings/4/rebook/", expected_status=400)
    result.response = r
    passed = r["passed"]
    return passed, f"HTTP {r.get('status_code')}", result


# TC-BK-018: Xem tất cả refund policies
#   API    : GET /api/bookings/refund-policies/
#   Auth   : admin token
#   Expect : HTTP 200, 2 policies: FLIGHT FULL_REFUND 100%, HOTEL PARTIAL_REFUND 50%
def test_refund_policy_list(result):
    r = api_get("admin", "/bookings/refund-policies/", expected_status=200)
    result.response = r
    data = r["json"].get("data", [])
    if isinstance(data, dict):
        data = data.get("results", [])
    passed = r["passed"] and len(data) >= 2
    flight_pol = next((p for p in data if str(p.get("service_type")) == "3"), None)
    hotel_pol = next((p for p in data if str(p.get("service_type")) == "1"), None)
    flight_ok = flight_pol and flight_pol.get("policy_type") == 1 and flight_pol.get("refund_percentage") == 100
    hotel_ok = hotel_pol and hotel_pol.get("policy_type") == 2 and hotel_pol.get("refund_percentage") == 50
    passed = passed and flight_ok and hotel_ok
    return passed, f"HTTP {r.get('status_code')}, policies={len(data)}, FL:{flight_ok}, HT:{hotel_ok}", result


# TC-BK-019: Filter refund policy theo service_type=FLIGHT (3)
#   API    : GET /api/bookings/refund-policies/?service_type=3
#   Auth   : admin token
#   Expect : HTTP 200, chỉ policy FLIGHT
def test_refund_policy_filter(result):
    r = api_get("admin", "/bookings/refund-policies/", params={"service_type": 3}, expected_status=200)
    result.response = r
    data = r["json"].get("data", [])
    if isinstance(data, dict):
        data = data.get("results", [])
    all_flight = all(str(p.get("service_type")) == "3" for p in data) if data else False
    passed = r["passed"] and all_flight
    return passed, f"HTTP {r.get('status_code')}, all_FLIGHT={'OK' if all_flight else 'FAIL'}", result


# TC-BK-020: Filter refund policy is_active=true
#   API    : GET /api/bookings/refund-policies/?is_active=true
#   Auth   : admin token
#   Expect : HTTP 200, chỉ policies is_active=True
def test_refund_policy_active(result):
    r = api_get("admin", "/bookings/refund-policies/", params={"is_active": "true"}, expected_status=200)
    result.response = r
    passed = r["passed"]
    return passed, f"HTTP {r.get('status_code')}", result


# ─── MAIN RUNNER ─────────────────────────────────────────────────────────────

def run_all_tests():
    print("=" * 70)
    print("  AGODA API TEST RUNNER  —  Payment & Booking Module")
    print("=" * 70)
    print(f"\n[START] {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"[URL]   Base URL: {BASE_URL}")

    print("[CHECK] Testing server connectivity...")
    try:
        resp = requests.get(f"{BASE_URL}/api/docs/", timeout=5)
        print(f"[CHECK] OK - Server is up (HTTP {resp.status_code})")
    except Exception as e:
        print(f"[CHECK] FAIL - Cannot connect to server: {e}")
        print("         Make sure Django server is running on port 8000")
        print("         cd agoda-be && python manage.py runserver")
        sys.exit(1)

    rollback_data()

    print()
    print("-" * 70)
    print("  MODULE 1: PAYMENT APIs  (TC-PAY-001 → TC-PAY-015)")
    print("-" * 70)
    # ── TC-PAY-001: List all payments (admin)
    run_test("TC-PAY-001", "List all payments (admin)", test_payment_list_admin)
    # ── TC-PAY-002: List by booking_id
    run_test("TC-PAY-002", "List by booking_id", test_payment_list_by_booking)
    # ── TC-PAY-003: List REFUNDED payments
    run_test("TC-PAY-003", "List REFUNDED payments", test_payment_list_refunded)
    # ── TC-PAY-004: Filter by status=2
    run_test("TC-PAY-004", "Filter by status=2", test_payment_filter_by_status)
    # ── TC-PAY-005: Empty list for user 999
    run_test("TC-PAY-005", "Empty list for user 999", test_payment_list_empty_user)
    # ── TC-PAY-006: Get detail id=2 (SUCCESS)
    run_test("TC-PAY-006", "Get detail id=2 (SUCCESS)", test_payment_detail_success)
    # ── TC-PAY-007: Get detail id=4 (REFUNDED)
    run_test("TC-PAY-007", "Get detail id=4 (REFUNDED)", test_payment_detail_refunded)
    # ── TC-PAY-008: Get non-existent id=9999
    run_test("TC-PAY-008", "Get non-existent id=9999", test_payment_detail_not_found)
    # ── TC-PAY-009: Update status → PAID(6)
    run_test("TC-PAY-009", "Update status -> PAID(6)", test_payment_update_paid)
    # ── TC-PAY-010: Update status → REFUNDED(7)
    run_test("TC-PAY-010", "Update status -> REFUNDED(7)", test_payment_update_refunded)
    # ── TC-PAY-011: Update non-existent id=9999
    run_test("TC-PAY-011", "Update non-existent id=9999", test_payment_update_not_found)
    # ── TC-PAY-012: Update invalid status
    run_test("TC-PAY-012", "Update invalid status", test_payment_update_invalid_status)
    # ── TC-PAY-013: Delete payment id=6
    run_test("TC-PAY-013", "Delete payment id=6", test_payment_delete)
    # ── TC-PAY-014: Delete payment id=3
    run_test("TC-PAY-014", "Delete payment id=3", test_payment_delete_flight)
    # ── TC-PAY-015: Delete non-existent id=9999
    run_test("TC-PAY-015", "Delete non-existent id=9999", test_payment_delete_not_found)

    print()
    print("-" * 70)
    print("  MODULE 2: BOOKING APIs  (TC-BK-001 → TC-BK-020)")
    print("-" * 70)
    # ── TC-BK-001: List all bookings haikeke
    run_test("TC-BK-001", "List all bookings haikeke", test_booking_list_all)
    # ── TC-BK-002: Filter FLIGHT
    run_test("TC-BK-002", "Filter FLIGHT", test_booking_list_flight)
    # ── TC-BK-003: Filter HOTEL
    run_test("TC-BK-003", "Filter HOTEL", test_booking_list_hotel)
    # ── TC-BK-004: Get id=3 CONFIRMED
    run_test("TC-BK-004", "Get id=3 CONFIRMED", test_booking_detail_confirmed)
    # ── TC-BK-005: Get id=4 COMPLETED
    run_test("TC-BK-005", "Get id=4 COMPLETED", test_booking_detail_completed)
    # ── TC-BK-006: Get id=5 CANCELLED
    run_test("TC-BK-006", "Get id=5 CANCELLED", test_booking_detail_cancelled)
    # ── TC-BK-007: Get id=6 HOTEL CONFIRMED
    run_test("TC-BK-007", "Get id=6 HOTEL CONFIRMED", test_booking_detail_hotel)
    # ── TC-BK-008: Get non-existent id=9999
    run_test("TC-BK-008", "Get non-existent id=9999", test_booking_detail_not_found)
    # ── TC-BK-009: Cancel FLIGHT FULL REFUND
    run_test("TC-BK-009", "Cancel FLIGHT FULL REFUND", test_booking_cancel_flight_full_refund)
    # ── TC-BK-010: Cancel HOTEL PARTIAL 50%
    run_test("TC-BK-010", "Cancel HOTEL PARTIAL 50%", test_booking_cancel_hotel_partial_refund)
    # ── TC-BK-011: Cancel CANCELLED → 400
    run_test("TC-BK-011", "Cancel CANCELLED -> 400", test_booking_cancel_already_cancelled)
    # ── TC-BK-012: Cancel COMPLETED → 400
    run_test("TC-BK-012", "Cancel COMPLETED -> 400", test_booking_cancel_completed)
    # ── TC-BK-013: Cancel non-existent → 404
    run_test("TC-BK-013", "Cancel non-existent -> 404", test_booking_cancel_not_found)
    # ── TC-BK-014: Rebook FLIGHT cancelled
    run_test("TC-BK-014", "Rebook FLIGHT cancelled", test_booking_rebook_flight)
    # ── TC-BK-015: Rebook HOTEL cancelled
    run_test("TC-BK-015", "Rebook HOTEL cancelled", test_booking_rebook_hotel)
    # ── TC-BK-016: Rebook CONFIRMED → 400 (đúng nghiệp vụ)
    run_test("TC-BK-016", "Rebook CONFIRMED", test_booking_rebook_confirmed)
    # ── TC-BK-017: Rebook COMPLETED → 400
    run_test("TC-BK-017", "Rebook COMPLETED -> 400", test_booking_rebook_completed)
    # ── TC-BK-018: List refund policies
    run_test("TC-BK-018", "List refund policies", test_refund_policy_list)
    # ── TC-BK-019: Filter FLIGHT policies
    run_test("TC-BK-019", "Filter FLIGHT policies", test_refund_policy_filter)
    # ── TC-BK-020: Filter active policies
    run_test("TC-BK-020", "Filter active policies", test_refund_policy_active)

    print()
    print("-" * 70)
    print("  ROLLBACK: Restoring data after tests...")
    print("-" * 70)
    rollback_data()

    print()
    generate_summary()
    generate_html_report()


# ─── REPORTING ───────────────────────────────────────────────────────────────

def generate_summary():
    total = len(results)
    passed = sum(1 for r in results if r.passed is True)
    failed = sum(1 for r in results if r.passed is False)
    skipped = sum(1 for r in results if r.passed is None)
    pass_rate = (passed / total * 100) if total > 0 else 0

    print()
    print("=" * 70)
    print("  [SUMMARY] TEST SUMMARY")
    print("=" * 70)
    print(f"  Total:   {total}")
    print(f"  [PASS]:  {passed}")
    print(f"  [FAIL]:  {failed}")
    print(f"  [SKIP]:  {skipped}")
    print(f"  Pass Rate: {pass_rate:.1f}%")
    print("=" * 70)

    headers = ["TC_ID", "Name", "P", "Exp", "Act", "Result", "Notes"]
    rows = [r.to_row() for r in results]

    try:
        from tabulate import tabulate
        print(tabulate(rows, headers=headers, tablefmt="grid", maxcolwidths=30))
    except ImportError:
        col_widths = [12, 38, 4, 6, 6, 10, 38]
        print("  " + "  ".join(h.ljust(col_widths[i]) for i, h in enumerate(headers)))
        print("  " + "-" * (sum(col_widths) + 12))
        for row in rows:
            print("  " + "  ".join(str(cell)[:col_widths[i]].ljust(col_widths[i]) for i, cell in enumerate(row)))

    failed_results = [r for r in results if r.passed is False]
    if failed_results:
        print()
        print(f"  [FAIL] FAILED TESTS ({len(failed_results)}):")
        for r in failed_results:
            print(f"    {r.tc_id}: {r.name}")
            print(f"           Expected HTTP {r.expected_status}, got {r.actual_status}")
            print(f"           Error: {r.error[:100]}")
            print(f"           Response: {str(r.response.get('json', {}))[:200]}")


def generate_html_report():
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    total = len(results)
    passed = sum(1 for r in results if r.passed is True)
    failed = sum(1 for r in results if r.passed is False)
    skipped = sum(1 for r in results if r.passed is None)
    pass_rate = (passed / total * 100) if total > 0 else 0

    rows_html = ""
    for r in results:
        if r.passed is True:
            badge = '<span class="badge pass">PASS</span>'
        elif r.passed is False:
            badge = '<span class="badge fail">FAIL</span>'
        else:
            badge = '<span class="badge skip">SKIP</span>'

        resp_snippet = str(r.response.get("json", {}))[:120].replace("'", "\\'")
        error_snippet = r.error[:120].replace("'", "\\'")

        rows_html += f"""
        <tr class="{'fail-row' if r.passed is False else 'pass-row' if r.passed is True else 'skip-row'}">
            <td><code>{r.tc_id}</code></td>
            <td>{r.name}</td>
            <td><span class="priority">{r.priority}</span></td>
            <td><code>{r.expected_status}</code></td>
            <td><code>{r.actual_status or '-'}</code></td>
            <td>{badge}</td>
            <td class="notes" title="{error_snippet or resp_snippet}">
                {error_snippet[:80] or resp_snippet[:80]}
            </td>
            <td>{r.duration_ms}ms</td>
        </tr>
        """

    failed_rows = [r for r in results if r.passed is False]
    failed_html = ""
    if failed_rows:
        failed_html = "<h2>Failed Test Details</h2>"
        for r in failed_rows:
            failed_html += f"""
            <div class="bug-card">
                <div class="bug-header">{r.tc_id}: {r.name}</div>
                <div class="bug-body">
                    <p><strong>Expected:</strong> HTTP {r.expected_status}</p>
                    <p><strong>Actual:</strong> HTTP {r.actual_status}</p>
                    <p><strong>Error:</strong> {r.error or 'N/A'}</p>
                    <details>
                        <summary>Full Response</summary>
                        <pre>{json.dumps(r.response.get('json', {}), indent=2, ensure_ascii=False)}</pre>
                    </details>
                </div>
            </div>
            """

    html = f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<title>Agoda API Test Report</title>
<style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ font-family: 'Segoe UI', Arial, sans-serif; background: #f0f2f5; color: #1a1a2e; padding: 20px; }}
.container {{ max-width: 1400px; margin: 0 auto; }}
h1 {{ text-align: center; margin-bottom: 10px; color: #0a2463; }}
.header-meta {{ text-align: center; color: #666; margin-bottom: 20px; font-size: 14px; }}
.summary-cards {{ display: flex; gap: 20px; justify-content: center; margin: 20px 0; flex-wrap: wrap; }}
.card {{ background: white; border-radius: 12px; padding: 24px 40px; text-align: center;
    box-shadow: 0 2px 8px rgba(0,0,0,0.1); min-width: 140px; }}
.card .number {{ font-size: 48px; font-weight: 700; }}
.card .label {{ font-size: 14px; color: #888; margin-top: 4px; }}
.card.total {{ border-left: 4px solid #0a2463; }}
.card.passed {{ border-left: 4px solid #00c853; }}
.card.failed {{ border-left: 4px solid #d50000; }}
.card.rate {{ border-left: 4px solid #2979ff; }}
.passed .number {{ color: #00c853; }}
.failed .number {{ color: #d50000; }}
.rate .number {{ color: #2979ff; }}
table {{ width: 100%; border-collapse: collapse; background: white; border-radius: 12px;
    overflow: hidden; box-shadow: 0 2px 8px rgba(0,0,0,0.1); margin-top: 20px; }}
th {{ background: #0a2463; color: white; padding: 12px 10px; text-align: left; font-size: 13px; position: sticky; top: 0; }}
td {{ padding: 10px; border-bottom: 1px solid #eee; font-size: 13px; vertical-align: top; }}
tr:last-child td {{ border-bottom: none; }}
.pass-row {{ background: #f1fff4; }}
.fail-row {{ background: #fff0f0; }}
.skip-row {{ background: #f5f5f5; }}
tr:hover {{ filter: brightness(0.97); }}
code {{ background: #e8eaf6; padding: 2px 6px; border-radius: 4px; font-size: 12px; }}
.badge {{ padding: 4px 10px; border-radius: 20px; font-size: 12px; font-weight: 600; }}
.badge.pass {{ background: #00c853; color: white; }}
.badge.fail {{ background: #d50000; color: white; }}
.badge.skip {{ background: #9e9e9e; color: white; }}
.priority {{ background: #e3f2fd; color: #1565c0; padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: 600; }}
.notes {{ color: #666; font-size: 12px; max-width: 250px; }}
.bug-card {{ background: white; border-left: 4px solid #d50000; border-radius: 8px;
    margin: 12px 0; overflow: hidden; box-shadow: 0 1px 4px rgba(0,0,0,0.1); }}
.bug-header {{ background: #ffebee; padding: 12px 16px; font-weight: 600; color: #b71c1c; }}
.bug-body {{ padding: 16px; font-size: 13px; line-height: 1.6; }}
.bug-body p {{ margin: 4px 0; }}
.bug-body pre {{ background: #263238; color: #aed581; padding: 12px; border-radius: 6px;
    margin-top: 8px; font-size: 12px; overflow-x: auto; max-height: 200px; }}
.bug-body details {{ margin-top: 8px; }}
.bug-body summary {{ cursor: pointer; color: #1565c0; font-weight: 600; }}
.filters {{ text-align: center; margin: 16px 0; }}
.filters button {{ padding: 6px 16px; margin: 4px; border: 1px solid #0a2463;
    background: white; color: #0a2463; border-radius: 20px; cursor: pointer; font-size: 13px; }}
.filters button.active {{ background: #0a2463; color: white; }}
footer {{ text-align: center; margin-top: 30px; color: #999; font-size: 12px; }}
</style>
</head>
<body>
<div class="container">
    <h1>Agoda API Test Report</h1>
    <div class="header-meta">
        Payment &amp; Booking Module &nbsp;|&nbsp; Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
    </div>

    <div class="summary-cards">
        <div class="card total"><div class="number">{total}</div><div class="label">Total Tests</div></div>
        <div class="card passed"><div class="number">{passed}</div><div class="label">Passed</div></div>
        <div class="card failed"><div class="number">{failed}</div><div class="label">Failed</div></div>
        <div class="card rate"><div class="number">{pass_rate:.1f}%</div><div class="label">Pass Rate</div></div>
    </div>

    <div class="filters">
        <button class="active" onclick="filterRows('all')">All</button>
        <button onclick="filterRows('pass')">Passed</button>
        <button onclick="filterRows('fail')">Failed</button>
    </div>

    <table id="testTable">
        <thead>
            <tr><th>TC_ID</th><th>Test Name</th><th>P</th><th>Exp HTTP</th><th>Act HTTP</th><th>Result</th><th>Notes</th><th>Duration</th></tr>
        </thead>
        <tbody>{rows_html}</tbody>
    </table>

    {failed_html}

    <footer>
        Agoda BE Test Runner — Payment &amp; Booking Module<br>
        Database: {DB_CONFIG['database']} | Base URL: {BASE_URL}
    </footer>
</div>
<script>
function filterRows(type) {{
    document.querySelectorAll('.filters button').forEach(b => b.classList.remove('active'));
    event.target.classList.add('active');
    document.querySelectorAll('#testTable tbody tr').forEach(function(row) {{
        if (type === 'all') {{ row.style.display = ''; }}
        else if (type === 'pass') {{ row.style.display = row.classList.contains('pass-row') ? '' : 'none'; }}
        else if (type === 'fail') {{ row.style.display = row.classList.contains('fail-row') ? '' : 'none'; }}
    }});
}}
</script>
</body>
</html>"""

    filename = f"test_report_{timestamp}.html"
    with open(filename, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"\n[REPORT] HTML Report saved: {filename}")


# ─── ENTRY POINT ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    run_all_tests()
