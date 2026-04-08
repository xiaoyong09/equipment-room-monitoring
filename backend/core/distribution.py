"""Distribution-time helpers for rotating runtime security settings."""

from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Iterable

from ..models.config import SystemConfig
from .security import DEFAULT_PASSWORD_HASH, DEFAULT_SESSION_SECRET, hash_password


def _normalize_values(values: Iterable[str] | None) -> list[str]:
    normalized = []
    for value in values or []:
        text = str(value).strip()
        if text:
            normalized.append(text)
    return normalized


def create_distribution_config_template(config: SystemConfig) -> SystemConfig:
    data = config.to_dict()
    data["auth_password_hash"] = DEFAULT_PASSWORD_HASH
    data["session_secret"] = DEFAULT_SESSION_SECRET
    data["cors_allowed_origins"] = []
    data["trusted_hosts"] = []
    return SystemConfig.from_dict(data)


def bootstrap_runtime_security(
    config_path: str | Path,
    credentials_output_path: str | Path,
    username: str,
    password: str,
    cors_allowed_origins: Iterable[str] | None = None,
    trusted_hosts: Iterable[str] | None = None,
) -> dict:
    config_file = Path(config_path)
    runtime_config = SystemConfig.load(str(config_file))
    runtime_config.auth_enabled = True
    runtime_config.auth_username = username
    runtime_config.auth_password_hash = hash_password(password)
    runtime_config.session_secret = secrets.token_urlsafe(48)
    runtime_config.cors_allowed_origins = _normalize_values(cors_allowed_origins)
    runtime_config.trusted_hosts = _normalize_values(trusted_hosts)
    runtime_config.save(str(config_file))

    credentials_file = Path(credentials_output_path)
    credentials_file.parent.mkdir(parents=True, exist_ok=True)
    credentials_file.write_text(
        json.dumps(
            {
                "username": username,
                "password": password,
                "session_secret": runtime_config.session_secret,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return runtime_config.to_dict()
