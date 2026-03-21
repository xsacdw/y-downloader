"""Secure credential storage using OS keychain via keyring."""
import json
from typing import Optional, Any

SERVICE_NAME = "youtube-downloader"

def _get_keyring():
    """Get keyring module with fallback."""
    try:
        import keyring
        # Test if keyring backend is available
        keyring.get_keyring()
        return keyring
    except Exception:
        return None


def store_credential(key: str, data: dict) -> bool:
    """Store credential data securely."""
    kr = _get_keyring()
    if kr:
        try:
            kr.set_password(SERVICE_NAME, key, json.dumps(data))
            return True
        except Exception:
            pass
    # Fallback: store in JSON file (legacy behavior)
    return _store_json_fallback(key, data)


def load_credential(key: str) -> Optional[dict]:
    """Load credential data."""
    kr = _get_keyring()
    if kr:
        try:
            value = kr.get_password(SERVICE_NAME, key)
            if value:
                return json.loads(value)
        except Exception:
            pass
    # Fallback: try JSON file
    return _load_json_fallback(key)


def delete_credential(key: str) -> bool:
    """Delete stored credential."""
    kr = _get_keyring()
    if kr:
        try:
            kr.delete_password(SERVICE_NAME, key)
        except Exception:
            pass
    # Also clean up JSON fallback
    _delete_json_fallback(key)
    return True


def _get_fallback_path(key: str):
    """Get JSON fallback file path."""
    from pathlib import Path
    return Path.home() / f".youtube_downloader_{key}.json"


def _store_json_fallback(key: str, data: dict) -> bool:
    """Fallback: store in JSON file."""
    import os
    path = _get_fallback_path(key)
    try:
        with open(path, 'w') as f:
            json.dump(data, f)
        # Set restrictive permissions (owner only)
        os.chmod(path, 0o600)
        return True
    except Exception:
        return False


def _load_json_fallback(key: str) -> Optional[dict]:
    """Fallback: load from JSON file."""
    path = _get_fallback_path(key)
    if path.exists():
        try:
            with open(path, 'r') as f:
                return json.load(f)
        except Exception:
            pass
    return None


def _delete_json_fallback(key: str):
    """Fallback: delete JSON file."""
    path = _get_fallback_path(key)
    if path.exists():
        try:
            path.unlink()
        except Exception:
            pass
