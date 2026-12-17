"""Synchronous inter-service HTTP client + best-effort event publishing to the hub."""
import httpx
from fastapi import HTTPException
from .config import url

_client = httpx.Client(timeout=30.0)


def call(service: str, method: str, path: str, json=None, params=None):
    r = _client.request(method, url(service) + path, json=json, params=params)
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except Exception:
            detail = r.text
        raise HTTPException(status_code=r.status_code if r.status_code < 500 else 502,
                            detail=f"{service}{path}: {detail}")
    return r.json() if r.content else None


def publish(event_type: str, source: str, payload: dict):
    """TMF-style event notification (Hub). Never blocks the business flow."""
    try:
        _client.post(url("interaction") + "/hub/events",
                     json={"eventType": event_type, "source": source, "event": payload}, timeout=3.0)
    except Exception:
        pass


def notify(customer_id: str, subject: str, message: str, ref_type: str = None, ref_id: str = None, channel: str = "app"):
    """Customer communication via Party Interaction component (CRM inbox / SMS / email)."""
    try:
        _client.post(url("interaction") + "/notification", json={
            "customerId": customer_id, "subject": subject, "message": message,
            "refType": ref_type, "refId": ref_id, "channel": channel}, timeout=3.0)
    except Exception:
        pass
