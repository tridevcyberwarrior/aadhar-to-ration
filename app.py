# app.py — Mera Ration Card Lookup API
# Credit: Tridev Cyber Warrior
# Built for Vercel + Flask

import re
import json
import base64
import logging
from functools import wraps
from flask import Flask, request, jsonify
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from werkzeug.exceptions import BadRequest

# ============================================================
# CONFIG
# ============================================================
MERATION_AES_KEY = bytes.fromhex("64ca098b0a8481987615e69b0f8d43ef")
MERATION_AES_IV = bytes.fromhex("6e696340696d70647323646564757030")
MERATION_API_KEY = "1a7a78f970a7a6d0a5042aebc0fbf4a67c999a87c9fde871b17017c82b477396"
MERATION_BASE_URL = "https://meraration.nic.in/onorc/v1"

CREDIT = "Tridev Cyber Warrior"
APP_VERSION = "1.0.0"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("ration_api")

app = Flask(__name__)

# ============================================================
# HTTP SESSION
# ============================================================
def build_session() -> requests.Session:
    s = requests.Session()
    retry = Retry(total=3, backoff_factor=0.6, status_forcelist=(429, 500, 502, 503, 504), allowed_methods=frozenset(["POST", "GET"]))
    adapter = HTTPAdapter(max_retries=retry, pool_connections=20, pool_maxsize=20)
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    s.headers.update({
        "User-Agent": "Dart/3.5 (dart:io)",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Authorization": "Bearer",
        "Language": "en",
        "Key": MERATION_API_KEY,
    })
    return s

SESSION = build_session()

# ============================================================
# CRYPTO & HELPERS
# ============================================================
def meration_encrypt_aadhar(aadhar: str) -> str:
    cipher = AES.new(MERATION_AES_KEY, AES.MODE_CBC, MERATION_AES_IV)
    ct = cipher.encrypt(pad(aadhar.encode("utf-8"), AES.block_size))
    return base64.b64encode(base64.b64encode(ct)).decode("utf-8")

def normalize_aadhar(raw: str) -> str:
    return re.sub(r"\s+", "", str(raw or ""))

def valid_aadhar(a: str) -> bool:
    return a.isdigit() and len(a) == 12

def fetch_ration_card(aadhar: str) -> dict:
    encrypted = meration_encrypt_aadhar(aadhar)
    resp = SESSION.post(f"{MERATION_BASE_URL}/verifyAadharNumber", json={"aadharNumber": encrypted, "forceUpdate": ""}, timeout=20)
    resp.raise_for_status()
    data = resp.json()

    if data.get("success"):
        d = data.get("data", {}) or {}
        return {
            "success": True,
            "credit": CREDIT,
            "rationCardNumber": d.get("rationCardNumber"),
            "txnId": d.get("txnId"),
            "imeiNo": d.get("imeiNo", "N/A"),
            "message": d.get("message", "Success"),
        }
    return {
        "success": False,
        "credit": CREDIT,
        "error": data.get("message", "Unknown error"),
        "raw_response": data,
    }

# ============================================================
# DECORATORS
# ============================================================
def require_json(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not request.is_json:
            return jsonify({"success": False, "credit": CREDIT, "error": "Content-Type must be application/json"}), 415
        return f(*args, **kwargs)
    return wrapper

def error_handler(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        try:
            return f(*args, **kwargs)
        except BadRequest as e:
            return jsonify({"success": False, "credit": CREDIT, "error": str(e)}), 400
        except requests.exceptions.Timeout:
            return jsonify({"success": False, "credit": CREDIT, "error": "Upstream timeout"}), 504
        except requests.exceptions.HTTPError as e:
            code = e.response.status_code if e.response is not None else 502
            return jsonify({"success": False, "credit": CREDIT, "error": f"Upstream HTTP error: {code}"}), 502
        except requests.exceptions.RequestException as e:
            return jsonify({"success": False, "credit": CREDIT, "error": f"Network error: {e}"}), 502
        except Exception as e:
            log.exception("Unhandled error")
            return jsonify({"success": False, "credit": CREDIT, "error": f"Internal error: {e}"}), 500
    return wrapper

# ============================================================
# ROUTES
# ============================================================
@app.get("/")
def index():
    return jsonify({
        "service": "Mera Ration Card Lookup API",
        "credit": CREDIT,
        "version": APP_VERSION,
        "endpoints": {
            "GET /": "service info",
            "GET /health": "health check",
            "GET /credit": "attribution",
            "GET /api/ration/lookup/<aadhar>": "GET method for browser testing",
            "POST /api/ration/lookup": "body {\"aadhar\": \"12 digits\"}"
        },
    })

@app.get("/health")
def health():
    return jsonify({"status": "ok", "credit": CREDIT, "version": APP_VERSION})

@app.get("/credit")
def credit():
    return jsonify({"credit": CREDIT, "note": "Original logic: Tridev Cyber Warrior"})

# NAYA ROUTE: Browser testing ke liye (GET)
@app.get("/api/ration/lookup/<aadhar>")
@error_handler
def api_lookup_get(aadhar):
    clean_aadhar = normalize_aadhar(aadhar)
    if not valid_aadhar(clean_aadhar):
        return jsonify({"success": False, "credit": CREDIT, "error": "Invalid Aadhar (must be 12 digits)"}), 400
    
    log.info("GET Lookup request received")
    result = fetch_ration_card(clean_aadhar)
    status = 200 if result.get("success") else 422
    return jsonify(result), status

# PURANA ROUTE: POST method
@app.post("/api/ration/lookup")
@require_json
@error_handler
def api_lookup():
    payload = request.get_json(silent=True) or {}
    aadhar = normalize_aadhar(payload.get("aadhar") or payload.get("aadharNumber") or "")

    if not valid_aadhar(aadhar):
        return jsonify({"success": False, "credit": CREDIT, "error": "Invalid Aadhar (must be 12 digits)"}), 400

    log.info("POST Lookup request received")
    result = fetch_ration_card(aadhar)
    status = 200 if result.get("success") else 422
    return jsonify(result), status

# ============================================================
# ERROR HANDLERS
# ============================================================
@app.errorhandler(404)
def not_found(e):
    return jsonify({"success": False, "credit": CREDIT, "error": "Endpoint not found. Check your URL."}), 404

@app.errorhandler(405)
def method_not_allowed(e):
    return jsonify({"success": False, "credit": CREDIT, "error": "Method not allowed. Check if you should use GET or POST."}), 405

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
