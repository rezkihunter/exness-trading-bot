#!/usr/bin/env python3
import base64, hashlib, json, os, time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import requests
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

EMPTY_BODY_HASH = "47DEQpj8HBSa-_TImW-5JCeuQeRkm5NMpJWZG3hSuFU"  # sha256("") base64url no pad


def b64url_nopad(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def body_hash(body: bytes | None) -> str:
    if not body:
        return EMPTY_BODY_HASH
    return b64url_nopad(hashlib.sha256(body).digest())


def load_private_key(value: str) -> Ed25519PrivateKey:
    if os.path.exists(value):
        data = open(value, "rb").read()
    else:
        data = value.encode()
    if b"-----BEGIN" in data:
        key = serialization.load_pem_private_key(data, password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise TypeError("private key must be Ed25519")
        return key
    s = data.strip()
    for dec in (
        lambda x: base64.urlsafe_b64decode(x + b"=" * (-len(x) % 4)),
        lambda x: base64.b64decode(x),
        lambda x: bytes.fromhex(x.decode()),
    ):
        try:
            raw = dec(s)
            if len(raw) == 32:
                return Ed25519PrivateKey.from_private_bytes(raw)
        except Exception:
            pass
    raise ValueError("unsupported EXNESS_PRIVATE_KEY format (use Ed25519 PEM or 32-byte seed)")


@dataclass
class ExnessClient:
    api_key: str
    private_key: Ed25519PrivateKey
    account_id: str
    gateway_host: str
    timeout: int = 20

    def _headers(self, method: str, path: str, body: bytes | None, idempotency_key: str = "") -> dict[str, str]:
        ts = int(time.time() * 1000)
        payload = {
            "api_key": self.api_key,
            "idempotency_key": idempotency_key,
            "timestamp": ts,
            "sign_version": 1,
            "method": method.upper(),
            "path": path,  # path + query, exactly as sent
            "body_hash": body_hash(body),
        }
        exn_data = b64url_nopad(json.dumps(payload, separators=(",", ":")).encode())
        sig = b64url_nopad(self.private_key.sign(exn_data.encode()))
        return {
            "EXN-API-KEY": self.api_key,
            "EXN-IDEMPOTENCY-KEY": idempotency_key,  # required; empty for signed GET
            "EXN-TIMESTAMP": str(ts),
            "EXN-SIGN-VERSION": "1",
            "EXN-DATA": exn_data,
            "EXN-SIGN": sig,
        }

    def request(self, base: str, method: str, path: str, *, params: dict[str, Any] | None = None,
                json_body: dict[str, Any] | None = None, idempotency_key: str = "") -> requests.Response:
        qs = f"?{urlencode(params)}" if params else ""
        full_path = path + qs
        body = json.dumps(json_body, separators=(",", ":")).encode() if json_body is not None else None
        headers = self._headers(method, full_path, body, idempotency_key)
        if body is not None:
            headers["Content-Type"] = "application/json"
        url = base.rstrip("/") + full_path
        return requests.request(method, url, headers=headers, data=body, timeout=self.timeout)

    def _get(self, base: str, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        r = self.request(base, "GET", path, params=params, idempotency_key="")
        if not r.ok:
            raise RuntimeError(f"HTTP {r.status_code} {r.text}")
        return r.json()

    def discover_access_point(self) -> str:
        data = self._get(self.gateway_host, "/v1/trading/access-point", {"account_id": self.account_id})
        ap = data.get("access_point")
        if not ap:
            raise RuntimeError(f"no access_point in response: {data}")
        return ap

    def get_account(self, access_point: str) -> dict[str, Any]:
        return self._get(access_point, f"/v1/configuration/accounts/{self.account_id}/account")

    def get_snapshot(self, access_point: str) -> dict[str, Any]:
        return self._get(access_point, f"/v1/trading/accounts/{self.account_id}/snapshot")

    def get_candles(self, access_point: str, instrument: str, timeframe: str, *,
                    count: int = 100, price_type: str = "bid", from_ms: int | None = None) -> list[dict[str, Any]]:
        # from is required; use from+count. Default: count candles ending near now.
        # We request a window going back from now based on timeframe seconds heuristic.
        tf_sec = _tf_seconds(timeframe)
        now_ms = int(time.time() * 1000)
        if from_ms is None:
            from_ms = now_ms - (abs(count) + 5) * tf_sec * 1000
        params = {
            "instrument": instrument,
            "timeframe": timeframe,
            "from": str(from_ms),
            "count": str(count),
            "price_type": price_type,
        }
        data = self._get(access_point, f"/v1/market-data/accounts/{self.account_id}/candles", params)
        # response shape may be {"candles":[...]} or list; handle both
        if isinstance(data, list):
            return data
        for k in ("candles", "data", "items"):
            if isinstance(data.get(k), list):
                return data[k]
        return [data]

    def open_position(self, access_point: str, instrument: str, side: str, volume: str, *, idempotency_key: str) -> dict[str, Any]:
        if not idempotency_key:
            raise ValueError("idempotency_key required for mutating request")
        body = {"instrument": instrument, "side": side, "volume": str(volume)}
        r = self.request(access_point, "POST", f"/v1/trading/accounts/{self.account_id}/positions",
                         json_body=body, idempotency_key=idempotency_key)
        if not r.ok:
            raise RuntimeError(f"HTTP {r.status_code} {r.text}")
        return r.json()


def _tf_seconds(tf: str) -> int:
    tf = tf.upper().strip()
    units = {"S": 1, "M": 60, "H": 3600, "D": 86400, "W": 604800, "MN": 2592000}
    # handle MN1
    if tf.startswith("MN"):
        n = int(tf[2:] or "1")
        return n * units["MN"]
    unit = tf[0]
    n = int(tf[1:] or "1")
    return n * units.get(unit, 60)
