from io import BytesIO

from PIL import Image
from test_cases import send
from test_graph import run

from app.modules import media


def test_private_attachment(portal, monkeypatch):
    c = portal()
    image = BytesIO()
    Image.new("RGB", (3, 3)).save(image, "PNG")
    content = image.getvalue()
    path = "/api/v1/uploads/"
    aid = c.post(path + "sign", json={"mime": "image/png", "size": len(content)}).json()["id"]
    assert send(c, attachment_ids=[aid]).status_code == 422
    monkeypatch.setattr(media, "storage", lambda *a, **kw: None)
    assert (
        portal("other")
        .put(path + aid, content=content, headers={"Content-Type": "application/octet-stream"})
        .status_code
        == 404
    )
    assert (
        portal()
        .put(path + aid, content=content, headers={"Content-Type": "application/octet-stream"})
        .status_code
        == 200
    )
    assert send(portal("other"), attachment_ids=[aid]).status_code == 422
    assert send(portal(), attachment_ids=[aid]).status_code == 201
    assert portal("other").get(path + aid).status_code == 404


def test_transcript(portal, monkeypatch):
    from types import SimpleNamespace

    from app.ai import providers

    c = portal()
    blob = b"OggS" + b"OpusHead"
    path = "/api/v1/uploads/"
    aid = c.post(
        path + "sign", json={"mime": "audio/ogg", "size": len(blob), "consent": True}
    ).json()["id"]
    monkeypatch.setattr(
        media,
        "storage",
        lambda *a, **kw: SimpleNamespace(
            content=blob, json=lambda: {"signedURL": "/object/sign/test"}
        ),
    )
    monkeypatch.setattr(providers, "transcribe", lambda *a: "synthetic transcript")
    assert (
        c.put(
            path + aid, content=blob, headers={"Content-Type": "application/octet-stream"}
        ).status_code
        == 200
    )
    run("speech")
    assert c.get(path + aid).json()["transcript"] == "synthetic transcript"
    assert send(c, attachment_ids=[aid]).status_code == 422
    assert send(c, attachment_ids=[aid], transcript_confirmed=True).status_code == 201
