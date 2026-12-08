"""Test the assembled FastAPI app with both real transports."""

import time
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from server import core, storage


def chat(message_id, sender, recipient):
    return {
        "type": "chat", "id": message_id, "from": sender, "to": recipient,
        "time": 1234567890, "text": "v1.AAAAAAAAAAAAAAAA.AAAAAAAAAAAAAAAAAAAAAA==",
    }


class IntegratedChat(unittest.TestCase):
    def test_chat_across_websocket_and_http(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "integrated.db"
            with patch.object(core.app.state, "db_path", path), patch.object(core, "RESEND_EVERY", 0.1):
                with TestClient(core.app) as alice, closing(TestClient(core.app)) as bob:
                    self.assertIn("Chat key", alice.get("/").text)
                    self.assertEqual(alice.get("/stats/data").status_code, 200)
                    self.assertEqual(alice.get("/http/poll/alice").status_code, 401)
                    for client, name in ((alice, "alice"), (bob, "bob")):
                        credentials = {"username": name, "password": "integration-pass"}
                        self.assertTrue(client.post("/api/register", json=credentials).json()["ok"])
                        self.assertTrue(client.post("/api/login", json=credentials).json()["ok"])
                    self.assertEqual(alice.get("/http/poll/bob").status_code, 403)
                    self.assertEqual(alice.post("/http/send", json={**chat("float", "alice", "bob"), "time": 1.5}).status_code, 400)
                    self.assertEqual(alice.post("/http/ack/bob", json={"type": "ack", "id": "x"}).status_code, 403)
                    with self.assertRaises(WebSocketDisconnect):
                        with alice.websocket_connect("/ws/bob"):
                            pass

                    first = chat("offline-1", "alice", "bob")
                    second = chat("reply-2", "bob", "alice")
                    with alice.websocket_connect("/ws/alice") as ws:
                        ws.send_json({**first, "text": "plaintext"})
                        self.assertEqual(ws.receive_json()["code"], "not_encrypted")
                        for _ in range(2):
                            ws.send_json(first)
                            self.assertEqual(ws.receive_json(), {"type": "ack", "id": first["id"]})
                        ws.send_json({**first, "time": 1234567891})
                        self.assertEqual(ws.receive_json()["code"], "message_conflict")
                        self.assertEqual(bob.get("/http/poll/bob").json(), {"messages": [first]})

                        deadline = time.monotonic() + 2
                        while time.monotonic() < deadline:
                            messages = bob.get("/http/poll/bob").json()["messages"]
                            if messages:
                                break
                            time.sleep(0.05)
                        self.assertEqual(messages, [first])
                        self.assertEqual(bob.post("/http/ack/bob", json={"type": "ack", "id": first["id"]}).status_code, 200)
                        self.assertEqual(bob.post("/http/ack/bob", json={"type": "ack", "id": first["id"]}).status_code, 200)
                        self.assertEqual(storage.get_missed_messages("bob", path), [])
                        self.assertEqual(bob.post("/http/send", json=first).json()["code"], "sender_mismatch")
                        self.assertEqual(bob.post("/http/send", json=second).status_code, 200)
                        self.assertEqual(ws.receive_json(), second)

                    with alice.websocket_connect("/ws/alice") as ws:
                        self.assertEqual(ws.receive_json(), second)
                        ws.send_json({"type": "ack", "id": second["id"]})
                        ws.send_json({"type": "chat", "id": "incomplete"})
                        self.assertEqual(ws.receive_json()["code"], "missing_field")
                    self.assertEqual(storage.get_missed_messages("alice", path), [])
                    self.assertEqual(alice.get("/api/history/alice").json(), [first, second])
                    self.assertEqual(alice.get("/stats/data").json()["total_messages"], 2)

    def test_multiple_sockets_keep_their_own_registration(self):
        with TemporaryDirectory() as directory, patch.object(core.app.state, "db_path", Path(directory) / "chat.db"):
            with TestClient(core.app) as client, closing(TestClient(core.app)) as other_device:
                creds = {"username": "multi", "password": "integration-pass"}
                self.assertEqual(client.post("/api/register", json=creds).status_code, 200)
                self.assertEqual(client.post("/api/login", json=creds).status_code, 200)
                self.assertEqual(other_device.post("/api/login", json=creds).status_code, 200)
                self.assertEqual(other_device.get("/http/poll/multi").json(), {"messages": []})
                with client.websocket_connect("/ws/multi") as first:
                    with client.websocket_connect("/ws/multi") as second:
                        message = chat("fanout-1", "multi", "multi")
                        first.send_json(message)
                        self.assertEqual(first.receive_json(), message)
                        self.assertEqual(first.receive_json()["type"], "ack")
                        self.assertEqual(second.receive_json(), message)
                        self.assertEqual(other_device.get("/http/poll/multi").json(), {"messages": [message]})
                    first.send_json({"type": "ack", "id": "fanout-1"})
                    first.send_json({**message, "id": "x" * 101})
                    self.assertEqual(first.receive_json()["code"], "too_long")
                    self.assertEqual(len(core.clients["multi"]), 2)


if __name__ == "__main__":
    unittest.main()
