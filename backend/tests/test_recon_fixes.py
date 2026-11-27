import datetime
import ssl

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def _self_signed_der():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1234)
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False
        )
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.DER)


def test_tls_probe_reports_certificate_when_unverified(monkeypatch):
    from tools.recon import TlsProbeTool

    der = _self_signed_der()

    class FakeTLS:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def getpeercert(self, binary_form=False):
            return der if binary_form else {}

        def version(self):
            return "TLSv1.3"

    class FakeContext:
        def __init__(self, fail=False):
            self.fail = fail
            self.check_hostname = True
            self.verify_mode = ssl.CERT_REQUIRED

        def wrap_socket(self, raw, server_hostname=None):
            if self.fail:
                raise ssl.SSLCertVerificationError("self signed certificate")
            return FakeTLS()

    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(ssl, "create_default_context", lambda: FakeContext(fail=True))
    monkeypatch.setattr(ssl, "SSLContext", lambda *a, **k: FakeContext(fail=False))
    monkeypatch.setattr("socket.create_connection", lambda *a, **k: FakeSocket())

    result = TlsProbeTool().execute(host="localhost", port=443)
    assert result["success"] is True
    assert result["verified"] is False
    assert result["certificate"]["subject"]["commonName"] == "localhost"
    assert "DNS:localhost" in result["certificate"]["san"]


class _FakeResponse:
    def __init__(self, headers, body=b"", url="https://example.com"):
        self.headers = headers
        self._body = body
        self.url = url
        self.status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, n=-1):
        return self._body[:n]


def test_http_fingerprint_uses_header_names(monkeypatch):
    from tools.recon import HttpFingerprintTool

    class Headers(dict):
        def items(self):
            return [(k, v) for k, v in dict.items(self)]

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=None: _FakeResponse(
            Headers({"X-Powered-By": "PHP/8.2", "Server": "nginx"})
        ),
    )
    result = HttpFingerprintTool().execute(url="https://example.com")
    assert result["success"] is True
    assert "php" in result["technologies"]
    assert "nginx" in result["technologies"]


def test_http_fingerprint_no_false_positives_from_body(monkeypatch):
    from tools.recon import HttpFingerprintTool

    body = b"<html>laravel apache wordpress wp-content</html>"

    class Headers(dict):
        def items(self):
            return [(k, v) for k, v in dict.items(self)]

    monkeypatch.setattr(
        "urllib.request.urlopen",
        lambda req, timeout=None: _FakeResponse(Headers({"Server": "unknown"}), body=body),
    )
    result = HttpFingerprintTool().execute(url="https://example.com")
    assert "laravel" not in result["technologies"]
    assert "apache" not in result["technologies"]
    assert "wordpress" not in result["technologies"]
