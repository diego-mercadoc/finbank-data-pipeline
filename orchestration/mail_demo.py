"""Deliver synthetic notifications to an in-process SMTP receiver on loopback."""

import json
import smtplib
from contextlib import contextmanager
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser

from aiosmtpd.controller import Controller


class Receiver:
    def __init__(self):
        self.receipts = []

    async def handle_DATA(self, server, session, envelope):
        message = BytesParser(policy=policy.default).parsebytes(envelope.original_content)
        self.receipts.append({
            "recibido_utc": datetime.now(timezone.utc).isoformat(),
            "asunto": message["Subject"],
            "id_mensaje": message["Message-ID"],
            "cuerpo": json.loads(message.get_content()),
        })
        return "250 Received by local demo"


@contextmanager
def local_mail(port):
    receiver = Receiver()
    server = Controller(receiver, hostname="127.0.0.1", port=port)
    server.start()
    try:
        def deliver(run_id, kind, body):
            message = EmailMessage()
            message["From"] = "[correo-omitido]"
            message["To"] = "[correo-omitido]"
            message["Subject"] = f"FinBank {kind}"
            message["Message-ID"] = f"<[correo-omitido]>"
            message.set_content(json.dumps({"ejecucion": str(run_id), "tipo": kind, **body},
                                           ensure_ascii=False), charset="utf-8")
            with smtplib.SMTP("127.0.0.1", port, timeout=5) as smtp:
                smtp.send_message(message)

        yield deliver, receiver.receipts
    finally:
        server.stop()
