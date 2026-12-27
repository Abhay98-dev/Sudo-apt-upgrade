"""Optional, opt-in email. No complaint, location or account details in body."""

import smtplib
import ssl
from email.message import EmailMessage

from app.core.database import db, settings


def mail(event):
    with db() as s:
        user = s.one(
            """select email from users u join organization_memberships m on m.uid=u.id
        join grievances g on g.org=m.org and g.id=:g
        where m.org=:o and u.id=:uid and email_opt_in and active and not g.restricted and not g.identity_hidden and
        (g.citizen=m.uid or ((not g.restricted or m.restricted) and (m.role='reviewer' or g.officer=m.uid)))""",
            o=event["org"],
            uid=event["payload"]["uid"],
            g=event["gid"],
        )
    if not user or not user["email"] or not settings.smtp_host:
        return
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = user["email"]
    msg["Subject"] = "CivicAI update"
    msg["Message-ID"] = f"<{event['id']}@{settings.smtp_from.split('@')[-1]}>"
    msg.set_content("You have an update. Sign in to CivicAI to view it.")
    with smtplib.SMTP_SSL(
        settings.smtp_host, settings.smtp_port, timeout=10, context=ssl.create_default_context()
    ) as transport:
        if settings.smtp_username:
            transport.login(settings.smtp_username, settings.smtp_password)
        transport.send_message(msg)
