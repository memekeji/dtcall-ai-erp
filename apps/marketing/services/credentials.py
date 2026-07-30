import copy
import json
import os
from collections.abc import Mapping

from cryptography.fernet import Fernet, InvalidToken
from django.core.exceptions import ImproperlyConfigured


class CredentialError(Exception):
    pass


class CredentialKeyUnavailable(CredentialError):
    pass


class CredentialDecryptionError(CredentialError):
    pass


class CredentialData(Mapping):
    def __init__(self, data):
        self._data = copy.deepcopy(dict(data))

    def __getitem__(self, key):
        return self._data[key]

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return len(self._data)

    def reveal(self):
        return copy.deepcopy(self._data)

    def __repr__(self):
        return "CredentialData(<redacted>)"


SENSITIVE_KEY_PARTS = {
    "access_key",
    "api_key",
    "authorization",
    "credential",
    "password",
    "private_key",
    "secret",
    "token",
}


def _is_sensitive_key(key):
    normalized = str(key).strip().lower().replace("-", "_")
    return any(part in normalized for part in SENSITIVE_KEY_PARTS)


def _mask_secret(value):
    rendered = str(value or "")
    if not rendered:
        return "****"
    return f"****{rendered[-4:]}" if len(rendered) > 4 else "****"


def mask_credential_payload(value):
    if isinstance(value, Mapping):
        masked = {}
        for key, item in value.items():
            masked[key] = (
                _mask_secret(item)
                if _is_sensitive_key(key)
                else mask_credential_payload(item)
            )
        return masked
    if isinstance(value, (list, tuple)):
        return [mask_credential_payload(item) for item in value]
    return copy.deepcopy(value)


class CredentialVault:
    ALGORITHM = "fernet-v1"

    def __init__(self, *, keys, current_version):
        try:
            current_version = int(current_version)
        except (TypeError, ValueError) as exc:
            raise ImproperlyConfigured(
                "MARKETING_CREDENTIAL_KEY_VERSION must be an integer"
            ) from exc

        fernets = {}
        for raw_version, raw_key in dict(keys).items():
            try:
                version = int(raw_version)
                encoded_key = str(raw_key).strip().encode("ascii")
                fernets[version] = Fernet(encoded_key)
            except (TypeError, ValueError) as exc:
                raise ImproperlyConfigured(
                    f"Invalid marketing credential key for version {raw_version}"
                ) from exc
        if current_version not in fernets:
            raise ImproperlyConfigured(
                "Current marketing credential key version is not configured"
            )
        self._fernets = fernets
        self.current_version = current_version

    @classmethod
    def from_environment(cls, environ=None):
        environ = os.environ if environ is None else environ
        current_key = str(environ.get("MARKETING_CREDENTIAL_KEY", "")).strip()
        if not current_key:
            raise ImproperlyConfigured("MARKETING_CREDENTIAL_KEY is required")
        raw_version = environ.get("MARKETING_CREDENTIAL_KEY_VERSION", "1")
        try:
            current_version = int(raw_version)
        except (TypeError, ValueError) as exc:
            raise ImproperlyConfigured(
                "MARKETING_CREDENTIAL_KEY_VERSION must be an integer"
            ) from exc
        keys = {}

        previous = str(
            environ.get("MARKETING_CREDENTIAL_PREVIOUS_KEYS", "")
        ).strip()
        if previous:
            try:
                parsed_previous = json.loads(previous)
                if not isinstance(parsed_previous, dict):
                    raise ValueError
                keys.update(parsed_previous)
            except (TypeError, ValueError, json.JSONDecodeError) as exc:
                raise ImproperlyConfigured(
                    "MARKETING_CREDENTIAL_PREVIOUS_KEYS must be a JSON object"
                ) from exc
        keys[current_version] = current_key
        return cls(keys=keys, current_version=current_version)

    def encrypt(self, payload):
        if not isinstance(payload, Mapping):
            raise TypeError("credential payload must be a mapping")
        try:
            plaintext = json.dumps(
                dict(payload),
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise TypeError("credential payload must be JSON serializable") from exc
        ciphertext = self._fernets[self.current_version].encrypt(plaintext)
        return json.dumps(
            {
                "algorithm": self.ALGORITHM,
                "key_version": self.current_version,
                "ciphertext": ciphertext.decode("ascii"),
            },
            sort_keys=True,
            separators=(",", ":"),
        )

    def decrypt(self, encrypted_payload):
        try:
            envelope = json.loads(str(encrypted_payload))
            if envelope.get("algorithm") != self.ALGORITHM:
                raise ValueError
            key_version = int(envelope["key_version"])
            ciphertext = str(envelope["ciphertext"]).encode("ascii")
        except (AttributeError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise CredentialDecryptionError("Invalid credential envelope") from exc

        fernet = self._fernets.get(key_version)
        if fernet is None:
            raise CredentialKeyUnavailable(
                f"Credential key version {key_version} is unavailable"
            )
        try:
            plaintext = fernet.decrypt(ciphertext)
            payload = json.loads(plaintext.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError
        except (InvalidToken, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
            raise CredentialDecryptionError(
                "Credential authentication or decoding failed"
            ) from exc
        return CredentialData(payload)

    def __repr__(self):
        versions = sorted(self._fernets)
        return (
            "CredentialVault(keys=<redacted>, "
            f"versions={versions!r}, current_version={self.current_version})"
        )


def store_credential(credential, payload, *, vault=None):
    vault = vault or CredentialVault.from_environment()
    credential.encrypted_payload = vault.encrypt(payload)
    credential.key_version = vault.current_version
    credential.masked_summary = mask_credential_payload(payload)
    if credential.status != credential.Status.DISABLED:
        credential.status = credential.Status.UNCONFIGURED
    credential.last_verified_at = None
    credential.last_live_test_at = None
    credential.last_error = ""
    credential.save(
        update_fields=[
            "encrypted_payload",
            "key_version",
            "masked_summary",
            "status",
            "last_verified_at",
            "last_live_test_at",
            "last_error",
            "updated_at",
        ]
    )
    return credential


def load_credential(credential, *, vault=None):
    if not str(credential.encrypted_payload or "").strip():
        raise CredentialDecryptionError("Credential payload is empty")
    vault = vault or CredentialVault.from_environment()
    return vault.decrypt(credential.encrypted_payload)
