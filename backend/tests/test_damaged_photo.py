from io import BytesIO

from PIL import Image

from app.modules import media


def test_photo_with_damaged_details_is_accepted(portal, monkeypatch):
    exif = Image.Exif()
    exif[274], exif[271] = 6, "Phone"
    out = BytesIO()
    Image.new("RGB", (64, 48), "gray").save(out, "JPEG", exif=exif.tobytes())
    content = bytearray(out.getvalue())
    content[41] = 0  # damages one EXIF entry; the picture itself is fine
    c = portal()
    path = "/api/v1/uploads/"
    aid = c.post(path + "sign", json={"mime": "image/jpeg", "size": len(content)}).json()["id"]
    monkeypatch.setattr(media, "storage", lambda *a, **kw: None)
    r = c.put(
        path + aid,
        content=bytes(content),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert r.status_code == 200, r.text
