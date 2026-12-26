"""Connections to a language model, and the rule on where data may go.

One adapter covers any server that speaks the OpenAI chat format, which
includes llama.cpp and Ollama on this machine as well as most hosted services.
Swapping a model is a config change.
"""

from __future__ import annotations

import ipaddress
import json
import os
import urllib.request
from http.client import HTTPException
from typing import Protocol
from urllib.parse import urlsplit

from insights.config import ModelConfig

API_KEY_ENV = "INSIGHTS_MODEL_API_KEY"


class ModelError(RuntimeError):
    """The model could not be reached or gave an unusable reply."""


class PrivacyError(RuntimeError):
    """Refused to send personal data off this machine."""


class ModelClient(Protocol):
    name: str
    on_device: bool

    def complete(self, system: str, user: str) -> str:
        """Return the model's reply text. Raises ``ModelError``."""
        ...


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    # A local server must not be able to forward the request somewhere else.
    def redirect_request(self, *args, **kwargs):
        return None


class ChatClient:
    """OpenAI-compatible chat client using only the standard library."""

    def __init__(self, cfg: ModelConfig):
        parts = urlsplit(cfg.base_url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("insights.model.base_url: expected an http(s) address")
        if not cfg.name:
            raise ValueError("insights.model.name: required when base_url is set")
        self.name = cfg.name
        # Ollama serves some models from its cloud through the local port and
        # marks them with "cloud" in the name.
        self.on_device = _is_loopback(parts.hostname) and "cloud" not in cfg.name.lower()
        if parts.scheme == "http" and not _is_loopback(parts.hostname):
            raise ValueError("insights.model.base_url: use https for another machine")
        self._url = cfg.base_url.rstrip("/") + "/chat/completions"
        self._timeout = cfg.timeout_seconds
        handlers: list = [_NoRedirect]
        if _is_loopback(parts.hostname):
            # Never route a local call through a configured web proxy.
            handlers.append(urllib.request.ProxyHandler({}))
        self._open = urllib.request.build_opener(*handlers).open

    def complete(self, system: str, user: str) -> str:
        body = json.dumps({
            "model": self.name,
            "messages": [
                {"role": "system", "content": system}, {"role": "user", "content": user},
            ],
            "temperature": 0,
            "max_tokens": 400,
        }).encode()
        headers = {"Content-Type": "application/json"}
        key = os.environ.get(API_KEY_ENV)
        if key:
            headers["Authorization"] = f"Bearer {key}"
        request = urllib.request.Request(self._url, data=body, headers=headers)
        try:
            with self._open(request, timeout=self._timeout) as response:
                reply = json.load(response)
            return str(reply["choices"][0]["message"]["content"] or "")
        except (OSError, HTTPException, ValueError, KeyError, IndexError, TypeError) as exc:
            # The type only: a server's error text can echo the prompt.
            raise ModelError(f"model call failed ({type(exc).__name__})") from None


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def require_allowed(client: ModelClient, *, origin: str, cfg: ModelConfig) -> None:
    """Raise unless this data may be sent to this model."""
    if origin == "synthetic" or client.on_device or cfg.allow_personal_data_off_device:
        return
    raise PrivacyError(
        "Personal data can only be sent to a model on this machine. "
        "See insights.model in config/user_config.yaml."
    )
