import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from server import storage
from tests.mamdouh_demo import create_app


class MamdouhFeatures(unittest.TestCase):
    def test_offline_replay_auth_and_history_on_a_second_device(self):
        with TemporaryDirectory() as folder:
            db_path = Path(folder) / "test.db"
            app = create_app(db_path)
            alice = {"username": "alice", "password": "test-password"}
            bob = {"username": "bob", "password": "test-password"}
            # The crypto tests cover real encryption. Here the envelope is an opaque payload.
            message = {
                "type": "chat", "id": "msg-1", "from": "alice", "to": "bob",
                "text": "v1.AAAAAAAAAAAAAAAA.AAAAAAAAAAAAAAAAAAAAAA==", "time": 1234567890,
            }
            ack = {"type": "ack", "id": message["id"]}

            with TestClient(app, base_url="https://testserver") as client:
                self.assertEqual(client.get("/api/history/bob").status_code, 401)
                self.assertTrue(client.post("/api/register", json=alice).json()["ok"])
                self.assertEqual(client.post("/api/register", json=alice).status_code, 409)
                self.assertTrue(client.post("/api/register", json=bob).json()["ok"])
                self.assertEqual(client.post("/api/login", json={**alice, "password": "wrong"}).status_code, 401)
                self.assertIn("HttpOnly", client.post("/api/login", json=alice).headers["set-cookie"])
                self.assertEqual(client.get("/api/history/bob").status_code, 403)
                self.assertEqual(client.post("/http/send", json={**message, "from": "bob"}).status_code, 403)
                self.assertEqual(client.post("/http/send", json={**message, "text": "Hello Bob"}).status_code, 422)
                self.assertTrue(client.post("/http/send", json=message).json()["ok"])
                self.assertTrue(client.post("/http/send", json=message).json()["ok"])
                self.assertTrue(client.post("/http/ack/alice", json=ack).json()["ok"])
                self.assertEqual(storage.get_missed_messages("bob", db_path), [message])

            # Start the app again over the same SQLite file, with Bob on another client.
            with TestClient(create_app(db_path), base_url="https://testserver") as client:
                self.assertTrue(client.post("/api/login", json=bob).json()["ok"])
                self.assertEqual(client.get("/api/session").json(), {"username": "bob"})
                self.assertEqual(client.get("/http/poll/bob").json(), {"messages": [message]})
                self.assertEqual(client.get("/http/poll/bob").json(), {"messages": [message]})
                with client.websocket_connect("wss://testserver/ws/bob") as socket:
                    self.assertEqual(socket.receive_json(), message)
                self.assertTrue(client.post("/http/ack/bob", json=ack).json()["ok"])
                self.assertEqual(client.get("/http/poll/bob").json(), {"messages": []})
                self.assertEqual(client.get("/api/history/bob").json(), [message])
                token = client.cookies.get("chat_session")
                self.assertTrue(client.post("/api/logout").json()["ok"])
                self.assertIsNone(storage.session_user(token, db_path))

            token = storage.login_user("alice", "test-password", db_path)
            with patch.object(storage.time, "time", return_value=storage.time.time() + storage.SESSION_SECONDS + 1):
                self.assertIsNone(storage.session_user(token, db_path))


if __name__ == "__main__":
    unittest.main()
