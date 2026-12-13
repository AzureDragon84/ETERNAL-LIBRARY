# -*- coding: utf-8 -*-
"""Helpers for the API used by bqg941.xyz."""

from base64 import b64encode
from html import escape
from json import dumps
import re
from urllib.parse import quote

from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

API_URL = "https://apibi.cc"

# These values are sent by the public reader. The token is only an encoded
# request, not a secret.
_TOKEN_KEY = b"a3dc22cf70418a51"
_TOKEN_IV = b"394c2c3202da6270"


def make_token(payload: dict) -> str:
    raw = dumps(payload, separators=(",", ":")).encode("utf-8")
    cipher = AES.new(_TOKEN_KEY, AES.MODE_CBC, _TOKEN_IV)
    return b64encode(cipher.encrypt(pad(raw, AES.block_size))).decode("ascii")


def token_url(path: str, payload: dict) -> str:
    token = quote(make_token(payload), safe="")
    return f"{API_URL}/api/{path}?token={token}"


def clean_synopsis(text: str) -> str:
    text = re.sub(r"^\s*内容简介[:：]\s*", "", text)
    text = re.sub(r"1w0-\d+\s*", "", text)
    text = re.sub(r"\s*展开全部>>?\s*$", "", text)
    return text.strip()


def format_chapter(text: str) -> str:
    lines = []
    for line in str(text).replace("\r\n", "\n").split("\n"):
        line = line.strip()
        if not line:
            continue
        if line.startswith(("请收藏本站", "手机版：", "『点此报错』", "『加入书签』")):
            continue
        lines.append(f"<p>{escape(line)}</p>")
    return "".join(lines)
