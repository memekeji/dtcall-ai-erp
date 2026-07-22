from dataclasses import dataclass
from urllib.parse import quote, unquote, urlsplit

from django.core import signing


UNSUBSCRIBE_SALT = "marketing.unsubscribe.v1"
DEFAULT_UNSUBSCRIBE_MAX_AGE = 365 * 24 * 60 * 60
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


@dataclass(frozen=True)
class UnsubscribeIdentity:
    campaign_id: int
    audience_member_id: int


def _positive_integer(value, field_name):
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a positive integer")
    try:
        rendered = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_name} must be a positive integer") from exc
    if rendered <= 0:
        raise ValueError(f"{field_name} must be a positive integer")
    return rendered


def build_unsubscribe_token(*, campaign_id, audience_member_id):
    payload = {
        "campaign_id": _positive_integer(campaign_id, "campaign_id"),
        "audience_member_id": _positive_integer(
            audience_member_id,
            "audience_member_id",
        ),
    }
    return signing.dumps(payload, salt=UNSUBSCRIBE_SALT, compress=True)


def parse_unsubscribe_token(token, *, max_age=DEFAULT_UNSUBSCRIBE_MAX_AGE):
    payload = signing.loads(
        unquote(str(token or "").strip()),
        salt=UNSUBSCRIBE_SALT,
        max_age=max_age,
    )
    if not isinstance(payload, dict):
        raise signing.BadSignature("Invalid unsubscribe payload")
    try:
        return UnsubscribeIdentity(
            campaign_id=_positive_integer(payload["campaign_id"], "campaign_id"),
            audience_member_id=_positive_integer(
                payload["audience_member_id"],
                "audience_member_id",
            ),
        )
    except (KeyError, ValueError) as exc:
        raise signing.BadSignature("Invalid unsubscribe payload") from exc


def build_unsubscribe_url(base_url, *, campaign_id, audience_member_id):
    rendered_base = str(base_url or "").strip()
    parsed = urlsplit(rendered_base)
    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("unsubscribe_base_url must be an absolute URL")
    if parsed.query or parsed.fragment:
        raise ValueError("unsubscribe_base_url cannot include query or fragment")
    if parsed.scheme != "https" and not (
        parsed.scheme == "http" and parsed.hostname in LOCAL_HOSTS
    ):
        raise ValueError("unsubscribe_base_url must use HTTPS")
    token = build_unsubscribe_token(
        campaign_id=campaign_id,
        audience_member_id=audience_member_id,
    )
    return f"{rendered_base.rstrip('/')}/{quote(token, safe='')}"
