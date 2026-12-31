"""Standalone synthetic work-order and notification receiver. Run on loopback only."""

import os
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException
from pydantic import Field

from app.modules.dispatch import Delivery, Receipt
from app.modules.schemas import Input

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
Authorization = Annotated[str, Header()]
Key = Annotated[UUID, Header(alias="Idempotency-Key")]


class Message(Input):
    channel: Literal["email", "whatsapp"]
    mailbox: str = Field(pattern=r"^[a-f0-9]{32}$")
    body: str = Field(min_length=1, max_length=400)


def record(authorization, key, channel, data):
    secret = os.getenv("MOCK_TOKEN", "")
    if len(secret) < 24 or not secrets.compare_digest(
        authorization.encode(), ("Bearer " + secret).encode()
    ):
        raise HTTPException(403)
    directory = Path.home() / ".local" / "state" / "civicai-demo"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    body = data.model_dump_json()
    with closing(sqlite3.connect(directory / "deliveries.sqlite3")) as conn, conn:
        conn.execute(
            "create table if not exists deliveries(id text primary key,channel text,body text,received text default current_timestamp)"
        )
        conn.execute(
            "insert into deliveries(id,channel,body) values(?,?,?) on conflict do nothing",
            (str(key), channel, body),
        )
        if conn.execute(
            "select channel,body from deliveries where id=?", (str(key),)
        ).fetchone() != (channel, body):
            raise HTTPException(409)
    return Receipt(id=key, accepted=True)


@app.post("/work-orders/{channel}")
def order(channel: str, body: Delivery, authorization: Authorization, key: Key):
    if channel != body.channel:
        raise HTTPException(409)
    return record(authorization, key, channel, body)


@app.post("/notifications/{channel}")
def send(channel: str, body: Message, authorization: Authorization, key: Key):
    if channel != body.channel:
        raise HTTPException(409)
    return record(authorization, key, channel, body)
