"""Run real SMTP with STARTTLS on loopback only, using disposable TLS and member data."""
from email.parser import BytesParser
from email.policy import default
import re
import shutil
import socketserver
import ssl
import subprocess
import threading
import pytest
from app import main, auth_flow
from test_flows import REG


@pytest.mark.skipif(not shutil.which("openssl"), reason="Local TLS certificate requires OpenSSL")
def test_loopback_verification_and_recovery(client, monkeypatch, tmp_path):
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
                    "-days", "1", "-keyout", str(key), "-out", str(cert)],
                   check=True, capture_output=True)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    received = []

    class Sink(socketserver.BaseRequestHandler):
        def handle(self):
            conn = self.request
            conn.settimeout(5)
            conn.sendall(b"220 localhost ready\r\n")
            def read():
                line = bytearray()
                while not line.endswith(b"\n"):
                    byte = conn.recv(1)
                    if not byte:
                        return b""
                    line.extend(byte)
                return bytes(line)
            secure = False
            try:
                while line := read():
                    command = line.split()[0].upper()
                    if command == b"EHLO":
                        conn.sendall(b"250 localhost\r\n" if secure else b"250-localhost\r\n250 STARTTLS\r\n")
                    elif command == b"STARTTLS":
                        conn.sendall(b"220 start\r\n")
                        conn = ctx.wrap_socket(conn, server_side=True)
                        secure = True
                    elif secure and command in (b"MAIL", b"RCPT"):
                        conn.sendall(b"250 OK\r\n")
                    elif secure and command == b"DATA":
                        conn.sendall(b"354 go\r\n")
                        data = bytearray()
                        while chunk := read():
                            if chunk == b".\r\n":
                                break
                            data.extend(chunk)
                        received.append(BytesParser(policy=default).parsebytes(data))
                        conn.sendall(b"250 OK\r\n")
                    elif command == b"QUIT":
                        conn.sendall(b"221 bye\r\n")
                        return
                    else:
                        raise AssertionError("Unexpected SMTP operation")
            finally:
                conn.close()

    with socketserver.TCPServer(("127.0.0.1", 0), Sink) as smtp:
        for name, value in {"SMTP_HOST": "127.0.0.1", "SMTP_PORT": str(smtp.server_address[1]),
                            "SMTP_FROM": "local@example.test", "SMTP_USERNAME": "",
                            "SSL_CERT_FILE": str(cert)}.items():
            monkeypatch.setenv(name, value)
        monkeypatch.setattr(main, "mail_ready", auth_flow.mail_ready)
        monkeypatch.setattr(main, "send_auth_email", auth_flow.send_auth_email)
        thread = threading.Thread(target=smtp.serve_forever, daemon=True)
        thread.start()
        try:
            assert client.post("/api/auth/register", json=REG).status_code == 200
            for purpose, endpoint in [("verify", "verify-email"), ("reset", "reset-password")]:
                if purpose == "reset":
                    assert client.post("/api/auth/request-reset", json={"email": REG["email"]}).is_success
                message = received.pop(0)
                assert str(message["To"]) == REG["email"]
                token = re.search(r"#"+purpose+r"=([\w-]+)", message.get_content())[1]
                payload = {"token": token}
                if purpose == "reset":
                    payload["password"] = "fixture-changed-only-712"
                url = "/api/auth/"+endpoint
                assert client.post(url, json=payload).is_success
                # A reset works once. Opening a verification link again only says yes again.
                assert client.post(url, json=payload).status_code == (400 if purpose == "reset" else 200)
            assert client.get("/api/me").status_code == 401
        finally:
            smtp.shutdown()
            thread.join()
