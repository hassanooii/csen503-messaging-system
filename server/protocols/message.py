"""Shared message format + validation (encapsulation). Used by BOTH protocols.

Message: {"id": str, "from": str, "to": str, "text": str, "time": number}
         (optional extra field "type": "chat", sent by the web page)
Ack:     {"type": "ack", "id": str}
Error:   {"type": "error", "code": str, "detail": str}   (sent back to the sender)
"""
import json

MAX_TEXT = 5000  # large enough for base64 ciphertext from crypto.js
FIELDS = {"id": str, "from": str, "to": str, "text": str}


class ProtocolError(Exception):
    """Raised when incoming data breaks the protocol rules."""
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code, self.detail = code, detail


def error_payload(err):
    return {"type": "error", "code": err.code, "detail": err.detail}


def _to_dict(data):
    if isinstance(data, (str, bytes)):
        try:
            data = json.loads(data)
        except ValueError:
            raise ProtocolError("bad_json", "Payload is not valid JSON")
    if not isinstance(data, dict):
        raise ProtocolError("not_object", "Payload must be a JSON object")
    return data


def validate_message(data, expected_sender=None):
    """Return a clean message dict or raise ProtocolError."""
    data = _to_dict(data)
    missing = [k for k in (*FIELDS, "time") if k not in data]
    if missing:
        raise ProtocolError("missing_field", f"Missing field(s): {', '.join(missing)}")
    extra = set(data) - set(FIELDS) - {"time", "type"}
    if extra:
        raise ProtocolError("unknown_field", f"Unknown field(s): {', '.join(sorted(extra))}")
    if data.get("type", "chat") != "chat":
        raise ProtocolError("bad_type", "'type' must be 'chat'")
    for key, typ in FIELDS.items():
        if not isinstance(data[key], typ) or not data[key].strip():
            raise ProtocolError("bad_field", f"'{key}' must be a non-empty string")
    for field in ("id", "from", "to"):
        limit = 100 if field == "id" else 32
        if len(data[field]) > limit:
            raise ProtocolError("too_long", f"'{field}' exceeds {limit} characters")
    t = data["time"]
    if isinstance(t, bool) or not isinstance(t, int) or not 0 <= t <= 2**53 - 1:
        raise ProtocolError("bad_field", "'time' must be a nonnegative integer in Unix seconds")
    if len(data["text"]) > MAX_TEXT:
        raise ProtocolError("too_long", f"'text' longer than {MAX_TEXT} characters")
    if expected_sender is not None and data["from"] != expected_sender:
        raise ProtocolError("sender_mismatch", "'from' does not match the connected user")
    clean = {k: data[k] for k in (*FIELDS, "time")}
    if "type" in data:
        clean["type"] = data["type"]  # keep it so the receiver sees the same shape
    return clean


def validate_ack(data):
    data = _to_dict(data)
    if data.get("type") != "ack" or not isinstance(data.get("id"), str) or not data["id"].strip() or len(data["id"]) > 100 or set(data) != {"type", "id"}:
        raise ProtocolError("bad_ack", 'Ack must be {"type":"ack","id":"<id>"}')
    return {"type": "ack", "id": data["id"]}


def parse_incoming(data, expected_sender=None):
    """Return ("ack", ack) or ("message", msg)."""
    d = _to_dict(data)
    if d.get("type") == "ack":
        return "ack", validate_ack(d)
    return "message", validate_message(d, expected_sender)
