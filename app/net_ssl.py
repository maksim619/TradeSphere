# ═══════════════════════════════════════════════════════════════
# TradeSphere — создание SSL-контекста с надёжными CA-сертификатами.
# На Android стандартные пути к корневым сертификатам могут
# отсутствовать, поэтому используем certifi и встроенный cacert.pem.
# ═══════════════════════════════════════════════════════════════

from __future__ import annotations

import os
import ssl
from pathlib import Path


def _candidate_ca_files() -> list[str]:
    candidates: list[str] = []
    try:
        import certifi
        candidates.append(certifi.where())
    except Exception:
        pass
    here = Path(__file__).resolve()
    candidates.append(str(here.parent.parent / "assets" / "cacert.pem"))
    private = os.getenv("ANDROID_PRIVATE", "").strip()
    if private:
        candidates.append(str(Path(private) / "app" / "assets" / "cacert.pem"))
        candidates.append(str(Path(private) / "assets" / "cacert.pem"))
    env_ca = os.getenv("SSL_CERT_FILE", "").strip()
    if env_ca:
        candidates.append(env_ca)
    try:
        candidates.append(str(Path.cwd() / "assets" / "cacert.pem"))
    except Exception:
        pass
    return candidates


def create_ssl_context() -> ssl.SSLContext:
    """SSL-контекст с проверкой сертификатов и валидным CA-набором."""
    for ca_file in _candidate_ca_files():
        try:
            if ca_file and os.path.isfile(ca_file) and os.path.getsize(ca_file) > 0:
                ctx = ssl.create_default_context(cafile=ca_file)
                ctx.check_hostname = True
                ctx.verify_mode = ssl.CERT_REQUIRED
                return ctx
        except Exception:
            continue
    # Последняя попытка — системное хранилище
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = True
        ctx.verify_mode = ssl.CERT_REQUIRED
        return ctx
    except Exception:
        return ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
