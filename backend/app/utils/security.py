import base64
import logging
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.fernet import Fernet

from app.core.config import settings

logger = logging.getLogger(__name__)

_fernet_instance = None

def get_fernet() -> Fernet:
    global _fernet_instance
    if _fernet_instance is None:
        try:
            # If ENCRYPTION_KEY is configured, use it directly.
            # Fernet key must be 32 url-safe base64-encoded bytes (44 chars).
            # If it's a plain string, we derive a key from it.
            if hasattr(settings, "ENCRYPTION_KEY") and settings.ENCRYPTION_KEY:
                enc_key = settings.ENCRYPTION_KEY
                try:
                    # Validate if it is already a valid 32-byte url-safe base64 key
                    key_bytes = enc_key.encode()
                    _fernet_instance = Fernet(key_bytes)
                except Exception:
                    # Fallback: derive key using PBKDF2HMAC from the configured string
                    kdf = PBKDF2HMAC(
                        algorithm=hashes.SHA256(),
                        length=32,
                        salt=b"ntalk_salt_for_db_urls_constant",
                        iterations=100000,
                    )
                    derived_key = kdf.derive(enc_key.encode())
                    url_safe_key = base64.urlsafe_b64encode(derived_key)
                    _fernet_instance = Fernet(url_safe_key)
            else:
                # Fallback to deriving from settings.JWT_SECRET (backward compatibility)
                kdf = PBKDF2HMAC(
                    algorithm=hashes.SHA256(),
                    length=32,
                    salt=b"ntalk_salt_for_db_urls_constant",
                    iterations=100000,
                )
                derived_key = kdf.derive(settings.JWT_SECRET.encode())
                url_safe_key = base64.urlsafe_b64encode(derived_key)
                _fernet_instance = Fernet(url_safe_key)
        except Exception as e:
            logger.error(f"Failed to initialize Fernet encryption: {e}")
            raise
    return _fernet_instance

def encrypt_url(url: str) -> str:
    if not url:
        return url
    try:
        # Check if already encrypted
        if url.startswith("gAAAAA"):
            return url
        fernet = get_fernet()
        return fernet.encrypt(url.encode()).decode()
    except Exception as e:
        logger.error(f"Encryption failed: {e}")
        return url

def decrypt_url(encrypted_url: str) -> str:
    if not encrypted_url:
        return encrypted_url
    if encrypted_url.startswith("gAAAAA"):
        try:
            fernet = get_fernet()
            return fernet.decrypt(encrypted_url.encode()).decode()
        except Exception as e:
            logger.warning(f"Decryption failed, returning ciphertext: {e}")
            return encrypted_url
    return encrypted_url


import socket
import ipaddress
from urllib.parse import urlparse

BLOCKED_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "169.254.169.254"}
ALLOWED_SCHEMES = {"postgresql", "postgresql+asyncpg", "mysql", "mysql+aiomysql", "sqlite", "sqlite+aiosqlite"}

def validate_database_url(url: str):
    """Validate database URL scheme and protect against loopback and metadata SSRF."""
    if not url:
        raise ValueError("Database URL cannot be empty")

    # Handle sqlite memory database and absolute/relative local file paths
    if url.startswith("sqlite:///:memory:") or url == "sqlite://" or url.startswith("sqlite+aiosqlite:///:memory:"):
        return

    try:
        parsed = urlparse(url)
    except Exception as e:
        raise ValueError(f"Invalid URL structure: {e}")

    scheme = parsed.scheme.lower() if parsed.scheme else ""

    base_scheme = scheme.split("+")[0]
    if base_scheme not in ALLOWED_SCHEMES and scheme not in ALLOWED_SCHEMES:
        raise ValueError(f"Unsupported database scheme: {scheme}")

    # SQLite local DBs don't have hostnames, which is allowed
    if base_scheme == "sqlite":
        return

    hostname = parsed.hostname
    if not hostname:
        raise ValueError("Invalid database URL: missing hostname")

    hostname_lower = hostname.lower()

    # Allow localhost and loopback hosts in non-production environments to ease local development
    if settings.ENVIRONMENT.lower() != "production":
        return

    if hostname_lower in BLOCKED_HOSTS:
        raise ValueError(f"Database URL points to a blocked host: {hostname}")

    # Resolve hostname to verify IP range (SSRF protection against loopback/metadata)
    try:
        ip_addresses = socket.getaddrinfo(hostname, None)
        for addr in ip_addresses:
            ip_str = addr[4][0]
            # Handle IPv6 brackets if present in address
            ip_clean = ip_str.split('%')[0].strip("[]")
            ip = ipaddress.ip_address(ip_clean)
            if ip.is_loopback or ip_str in BLOCKED_HOSTS:
                raise ValueError(f"Database URL hostname '{hostname}' resolves to blocked IP: {ip_str}")
    except socket.gaierror:
        # Hostname cannot be resolved right now (e.g. DNS not ready yet, or a
        # Docker service name that only resolves inside the compose network).
        # We let it pass here because it will fail safely on connection
        # attempt anyway -- but this used to fail *silently*, which meant an
        # SSRF attempt against an unresolvable-at-validation-time hostname
        # left no audit trail. Log it so it's visible to anyone reviewing
        # security logs.
        logger.warning(
            f"Could not resolve hostname '{hostname}' during SSRF validation; "
            "allowing through to connection attempt, but flagging for visibility."
        )