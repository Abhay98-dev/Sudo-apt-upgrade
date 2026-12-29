import json
import ssl
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO
from ipaddress import ip_address
from uuid import uuid4

import httpx
import pytest
from celery.exceptions import SoftTimeLimitExceeded
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from PIL import Image
from pydantic import ValidationError
from structlog.testing import capture_logs
from test_agents import confirm, draft, master, run  # noqa: F401
from test_cases import base

from app.ai import monitor
from app.ai.agents import PredictiveIntelligence
from app.ai.retrieval import ingest
from app.core.config import Settings
from app.core.database import db, settings
from app.modules import dispatch, sla
from app.modules.common import sensitive
from app.modules.media import sanitize
from app.modules.sla import ScanFailed, scan


def assigned(c):
    g = confirm(c, draft(c)).json()["id"]
    run("analyze")
    with db() as s:
        row = s.one("select status,scanned from grievances where id=:i", i=g)
    assert row["status"] == "ASSIGNED"
    return g


def count_calls(monkeypatch):
    calls = []
    real = monitor.monitor
    monkeypatch.setattr(monitor, "monitor", lambda s, g: calls.append(str(g["id"])) or real(s, g))
    return calls


@pytest.mark.parametrize(
    "text",
    [
        "The minor canal is leaking.",
        "minor road damage",
        "Minor irrigation channel blocked",
        "Minor canals and minor distributaries are dry",
        "Minor canal near girls school is blocked",
        "The minor canal near Loha Town needs inspection.",
        "Minor bridges are damaged",
        "A minor road has potholes",
    ],
)
def test_minor_infrastructure_is_not_sensitive(text):
    assert not sensitive(text)


@pytest.mark.parametrize(
    "text",
    [
        "a minor girl was hurt",
        "a minor was hurt",
        "children abused",
        "A MINOR.",
        "A minor repairing a water main was injured.",
        "We saw a minor repair the pump.",
        "A minor bridged the live terminals.",
        "A minor road worker was injured.",
        "A minor canal cleaning labourer was injured.",
        "The minor canal is leaking and a minor was injured.",
        "A minor road sweeper was injured",
        "A minor road and canal labourer was hurt",
        "A minor canal swimmer drowned",
        "A minor road crash injured a boy",
        "A minor canal cleaning and desilting labourer was injured",
        "The minor bridges the terminals with a wire",
        "The minor bridges broken wires",
        "A minor road repair worker was hurt",
        "A minor road damage inspector was hurt",
        "A minor canal near Loha swimmer drowned",
        "A minor canal-cleaning labourer was injured",
    ],
)
def test_minor_person_stays_sensitive(text):
    assert sensitive(text)


def test_citizen_cannot_read_internal_estimate(master):  # noqa: F811
    g = assigned(master())
    with db() as s:
        row = s.one("select estimate,incident from grievances where id=:i", i=g)
    assert row["estimate"] and row["incident"]
    seen = master().get(base + "/" + g).json()
    assert seen["estimate"] is None and seen["incident"] is None
    seen = master("admin").get(base + "/" + g).json()
    assert seen["estimate"] and seen["incident"]


def test_only_real_cases_get_denied_audit(master):  # noqa: F811
    unknown = str(uuid4())
    g = confirm(master(), draft(master())).json()["id"]
    body = {"action": "assign", "version": 1}
    r = master().post(f"{base}/{unknown}/actions", json=body)
    assert r.status_code == 404, r.text
    r = master("other").post(f"{base}/{g}/actions", json=body)
    assert r.is_client_error, r.text
    with db() as s:
        denied = s.rows("select target from audit_logs where event='denied'")
    assert [str(r["target"]) for r in denied] == [g]


def test_one_failed_monitor_does_not_stop_the_scan(master, monkeypatch):  # noqa: F811
    c = master()
    bad = assigned(c)
    good = confirm(c, draft(c)).json()["id"]
    with db.begin() as s:
        s.run(
            """update grievances g set officer=b.officer,status='ASSIGNED',priority=b.priority,
            category=b.category,policy_version=b.policy_version from grievances b
            where b.id=:b and g.id=:g""",
            b=bad,
            g=good,
        )
        s.run("update grievances set scanned=null,due=now()+interval '10 minutes'")
    real = monitor.monitor

    def flaky(s, g):
        if str(g["id"]) == bad:
            s.run("select 1/0")
        return real(s, g)

    monkeypatch.setattr(monitor, "monitor", flaky)
    with pytest.raises(ScanFailed, match="1 monitoring and 0 escalation failures"):
        scan()
    with db() as s:
        warned = s.rows("select gid from escalations where level=0")
        waiting = s.one("select count(*) n from grievances where scanned is null")["n"]
    assert [str(r["gid"]) for r in warned] == [good]
    assert waiting == 0


def test_one_failed_escalation_does_not_stop_the_scan(master, monkeypatch):  # noqa: F811
    c = master()
    bad = assigned(c)
    late, healthy = (confirm(c, draft(c)).json()["id"] for _ in range(2))
    with db.begin() as s:
        s.run(
            """update grievances g set officer=b.officer,status='ASSIGNED',priority=b.priority,
            category=b.category,policy_version=b.policy_version from grievances b
            where b.id=:b and g.id<>:b""",
            b=bad,
        )
        # The failing case is the oldest, so the scan reaches it first.
        s.run("update grievances set scanned=null,due=now()-interval '3 hours' where id=:i", i=bad)
        s.run("update grievances set scanned=null,due=now()-interval '2 hours' where id=:i", i=late)
        s.run(
            "update grievances set scanned=null,due=now()+interval '10 minutes' where id=:i",
            i=healthy,
        )
    real = dispatch.schedule

    def flaky(s, g, kind, level=None):
        if str(g["id"]) == bad and kind == "GRIEVANCE_ESCALATED":
            s.run("select 1/0")
        return real(s, g, kind, level)

    monkeypatch.setattr(dispatch, "schedule", flaky)

    def state():
        with db() as s:
            levels = s.rows("select id,level from grievances")
            sent = s.rows("select gid,level from escalations")
        return {str(r["id"]): r["level"] for r in levels}, {
            (str(r["gid"]), r["level"]) for r in sent
        }

    with pytest.raises(ScanFailed, match="0 monitoring and 1 escalation failures, 1 escalated"):
        scan()
    levels, sent = state()
    assert levels == {bad: 0, late: 1, healthy: 0}
    assert sent == {(late, 1), (healthy, 0)}
    # Nothing was recorded for the failed case, so the next scan retries it.
    monkeypatch.setattr(dispatch, "schedule", real)
    assert scan() == 1
    levels, sent = state()
    assert levels[bad] == 1 and (bad, 1) in sent


def overdue(c, count):
    """Return assigned cases that are overdue, in the order the scan takes them."""
    first = assigned(c)
    ids = [first] + [confirm(c, draft(c)).json()["id"] for _ in range(count - 1)]
    with db.begin() as s:
        s.run(
            """update grievances g set officer=b.officer,status='ASSIGNED',priority=b.priority,
            category=b.category,policy_version=b.policy_version from grievances b
            where b.id=:b and g.id<>:b""",
            b=first,
        )
        for n, i in enumerate(ids):
            s.run(
                "update grievances set due=now()-make_interval(hours=>:h) where id=:i",
                h=count + 1 - n,
                i=i,
            )
    return ids


def levels(ids):
    with db() as s:
        rows = {str(r["id"]): r["level"] for r in s.rows("select id,level from grievances")}
    return [rows[i] for i in ids]


def test_scan_where_every_case_fails_is_reported(master, monkeypatch):  # noqa: F811
    ids = overdue(master(), 2)

    def broken(s, g):
        s.run("select cast('private complaint text' as int)")

    monkeypatch.setattr(sla, "escalate", broken)
    with capture_logs() as logs, pytest.raises(ScanFailed, match="2 escalation failures"):
        scan()
    failed = [r for r in logs if r["event"] == "escalation failed"]
    assert [r["gid"] for r in failed] == ids
    assert {r["sqlstate"] for r in failed} == {"22P02"}
    assert all(r["where"].startswith("database.py:") for r in failed)
    assert "private complaint text" not in str(logs)
    assert levels(ids) == [0, 0]


def test_time_limit_stops_the_scan_and_keeps_finished_cases(master, monkeypatch):  # noqa: F811
    ids = overdue(master(), 3)
    real, seen = sla.escalate, []

    def slow(s, g):
        seen.append(str(g["id"]))
        real(s, g)
        if len(seen) == 2:
            raise SoftTimeLimitExceeded

    monkeypatch.setattr(sla, "escalate", slow)
    with pytest.raises(SoftTimeLimitExceeded):
        scan()
    assert seen == ids[:2]
    # The first case was saved, the interrupted one was undone, the last one was never started.
    assert levels(ids) == [1, 0, 0]
    monkeypatch.setattr(sla, "escalate", real)
    assert scan() == 2
    assert levels(ids) == [1, 1, 1]


def test_slow_scan_leaves_the_rest_for_the_next_one(master, monkeypatch):  # noqa: F811
    ids = overdue(master(), 2)
    real = sla.escalate
    clock = [0.0]
    monkeypatch.setattr(sla.time, "monotonic", lambda: clock[0])

    def slow(s, g):
        real(s, g)
        clock[0] += sla.LOOP_SECONDS

    monkeypatch.setattr(sla, "escalate", slow)
    with capture_logs() as logs:
        assert scan() == 1
    assert levels(ids) == [1, 0]
    assert [r["waiting"] for r in logs if r["event"] == "escalation ran out of time"] == [1]
    assert scan() == 1
    assert levels(ids) == [1, 1]


def test_scan_skips_a_case_someone_else_is_changing(master):  # noqa: F811
    ids = overdue(master(), 2)
    with db.begin() as s:
        s.run("select id from grievances where id=:i for update", i=ids[0])
        assert scan() == 1
    assert levels(ids) == [0, 1]
    assert scan() == 1
    assert levels(ids) == [1, 1]


def test_scan_loops_fit_in_the_worker_time_limit():
    from app.workers.jobs import app

    assert 2 * sla.LOOP_SECONDS < app.conf.task_soft_time_limit < app.conf.task_time_limit


@pytest.fixture
def private_https(tmp_path):
    """Serve HTTPS on this machine with a certificate that no public authority signed."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "civic test authority")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(hours=1))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]), critical=False
        )
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    ca, secret = tmp_path / "ca.pem", tmp_path / "key.pem"
    ca.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    secret.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(ca, secret)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"https://127.0.0.1:{server.server_port}/", str(ca)
    server.shutdown()
    server.server_close()


def test_department_with_private_certificate(private_https, monkeypatch):
    url, ca = private_https
    # The machine's own variable must not decide whom delivery trusts.
    monkeypatch.setenv("SSL_CERT_FILE", ca)
    monkeypatch.setattr(settings, "dispatch_ca_file", "")
    with dispatch.department_client() as client, pytest.raises(httpx.ConnectError):
        client.get(url)
    monkeypatch.setattr(settings, "dispatch_ca_file", ca)
    with dispatch.department_client() as client:
        assert client.get(url).status_code == 204


def test_unusable_dispatch_certificate_file_is_rejected(tmp_path):
    empty = tmp_path / "empty.pem"
    empty.write_text("not a certificate")
    for path in (empty, tmp_path / "missing.pem"):
        with pytest.raises(ValidationError, match="DISPATCH_CA_FILE"):
            Settings(_env_file=None, dispatch_ca_file=str(path))


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8000/mock-api/work-orders",
        "http://localhost:9000/mock-api/work-orders",
        "http://[::1]:8000/mock-api/work-orders",
        "https://api.example.org/mock-api/work-orders",
    ],
)
def test_trusted_dispatch_url_is_accepted(url):
    hosts = ["api.example.org"]
    assert Settings(_env_file=None, dispatch_url=url, dispatch_allowed_hosts=hosts)


@pytest.mark.parametrize(
    "url",
    [
        "http://api.example.org/mock-api/work-orders",
        "http://10.0.0.5:8000/mock-api/work-orders",
        "https://other.example.org/mock-api/work-orders",
        "https://api.example.org.evil.test/mock-api/work-orders",
        "http://127.0.0.1@evil.test/mock-api/work-orders",
        "https://user:hidden-value@api.example.org/mock-api/work-orders",
        "ftp://127.0.0.1/mock-api/work-orders",
        "/mock-api/work-orders",
        "",
    ],
)
def test_untrusted_dispatch_url_is_rejected(url):
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, dispatch_url=url, dispatch_allowed_hosts=["api.example.org"])
    assert "DISPATCH_URL" in str(error.value) and "hidden-value" not in str(error.value)


def test_unwarned_case_waits_five_minutes(master, monkeypatch):  # noqa: F811
    assigned(master())
    with db.begin() as s:
        s.run("update grievances set scanned=null")
    monkeypatch.setattr(PredictiveIntelligence, "prevent", lambda *a: False)
    calls = count_calls(monkeypatch)
    scan()
    scan()
    assert len(calls) == 1
    with db.begin() as s:
        s.run("update grievances set scanned=now()-interval '6 minutes'")
    scan()
    assert len(calls) == 2


def test_assignment_clears_the_last_scan(master):  # noqa: F811
    c = master()
    g = confirm(c, draft(c)).json()["id"]
    with db.begin() as s:
        s.run("update grievances set scanned=now() where id=:i", i=g)
    run("analyze")
    with db() as s:
        row = s.one("select status,scanned from grievances where id=:i", i=g)
    assert row["status"] == "ASSIGNED" and row["scanned"] is None


def test_transparent_image_gets_white_background():
    f = BytesIO()
    Image.new("RGBA", (4, 4), (0, 0, 0, 0)).save(f, "PNG")
    clean = Image.open(BytesIO(sanitize(f.getvalue(), "image/png")))
    assert clean.format == "PNG" and clean.getpixel((0, 0)) == (255, 255, 255)


def test_history_is_read_as_utf8(portal, tmp_path):
    portal()
    text = "रस्त्यावर मोठा खड्डा"
    case = str(uuid4())
    path = tmp_path / "history.jsonl"
    row = {
        "id": case,
        "category": "ROADS",
        "description": text,
        "outcome": "दुरुस्ती पूर्ण",
        "hours": 4,
        "source": "SYNTHETIC",
    }
    path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    ingest(path, False)
    with db() as s:
        saved = s.one("select description from historical_cases where id=:i", i=case)
    assert saved["description"] == text
