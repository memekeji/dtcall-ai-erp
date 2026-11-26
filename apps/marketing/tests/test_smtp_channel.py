import smtplib
from email.message import EmailMessage

from cryptography.fernet import Fernet
from django.test import SimpleTestCase, TestCase

from apps.customer.models import Contact, Customer
from apps.marketing.channels.base import (
    DeliveryStatus,
    PermanentChannelError,
    RetryableChannelError,
    SendRequest,
)
from apps.marketing.channels.smtp import SMTPChannel
from apps.marketing.models import (
    AudienceMember,
    AudienceSnapshot,
    ChannelCredential,
    DeliveryAttempt,
    MarketingCampaign,
    MarketingJourneyStep,
    OutreachTask,
)
from apps.marketing.services.credentials import CredentialVault
from apps.marketing.services.rendering import (
    build_unsubscribe_url,
    parse_unsubscribe_token,
)
from apps.user.models import Admin


class RecordingSMTP:
    instances = []

    def __init__(self, host, port, *, timeout):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.calls = []
        self.messages = []
        type(self).instances.append(self)

    def ehlo(self):
        self.calls.append(("ehlo",))
        return 250, b"smtp ready"

    def starttls(self, *, context):
        self.calls.append(("starttls", context))
        return 220, b"tls ready"

    def login(self, username, password):
        self.calls.append(("login", username, password))
        return 235, b"authenticated"

    def noop(self):
        self.calls.append(("noop",))
        return 250, b"ok"

    def send_message(self, message, *, from_addr, to_addrs):
        self.calls.append(("send_message", from_addr, tuple(to_addrs)))
        self.messages.append(message)
        return {}

    def quit(self):
        self.calls.append(("quit",))
        return 221, b"bye"

    def close(self):
        self.calls.append(("close",))


class RecordingSMTPSSL(RecordingSMTP):
    def __init__(self, host, port, *, timeout, context):
        self.ssl_context = context
        super().__init__(host, port, timeout=timeout)


class AuthenticationFailureSMTP(RecordingSMTP):
    def login(self, username, password):
        raise smtplib.SMTPAuthenticationError(535, b"secret rejected")


class TimeoutSMTP(RecordingSMTP):
    def send_message(self, message, *, from_addr, to_addrs):
        raise TimeoutError("private-recipient@example.com timed out")


class SMTPChannelTests(SimpleTestCase):
    def setUp(self):
        RecordingSMTP.instances = []
        RecordingSMTPSSL.instances = []
        self.vault = CredentialVault(
            keys={1: Fernet.generate_key().decode("ascii")},
            current_version=1,
        )
        self.payload = {
            "host": "smtp.example.com",
            "port": 587,
            "tls_mode": "starttls",
            "timeout": 12,
            "username": "mailer@example.com",
            "password": "smtp-secret-password",
            "sender_email": "mailer@example.com",
            "sender_name": "鼎拓营销",
            "reply_to": "sales@example.com",
            "unsubscribe_base_url": "https://erp.example.com/marketing/unsubscribe/",
        }

    def build_channel(
        self,
        *,
        payload=None,
        status=ChannelCredential.Status.LIVE_VERIFIED,
        smtp_factory=RecordingSMTP,
        smtp_ssl_factory=RecordingSMTPSSL,
    ):
        encrypted_payload = self.vault.encrypt(payload or self.payload)
        credential = ChannelCredential(
            name="邮件主通道",
            channel=MarketingJourneyStep.Channel.EMAIL,
            provider="smtp",
            status=status,
            encrypted_payload=encrypted_payload,
            key_version=1,
        )
        return SMTPChannel(
            credential=credential,
            vault=self.vault,
            smtp_factory=smtp_factory,
            smtp_ssl_factory=smtp_ssl_factory,
        )

    def build_request(self, **overrides):
        values = {
            "recipient": "private-recipient@example.com",
            "idempotency_key": "campaign-7:member-11:intro-email",
            "subject": "关于贵司自动化项目",
            "text_body": "张经理您好，这是纯文本正文。",
            "html_body": "<p>张经理您好，这是 <strong>HTML</strong> 正文。</p>",
            "headers": {"X-Campaign-Key": "campaign-7"},
            "metadata": {
                "campaign_id": 7,
                "audience_member_id": 11,
            },
        }
        values.update(overrides)
        return SendRequest(**values)

    def test_health_check_performs_authenticated_starttls_connection(self):
        channel = self.build_channel(
            status=ChannelCredential.Status.CONFIGURATION_VALID,
        )

        result = channel.health_check()

        smtp = RecordingSMTP.instances[-1]
        self.assertEqual(result.status.value, "live_verified")
        self.assertEqual((smtp.host, smtp.port, smtp.timeout), ("smtp.example.com", 587, 12))
        self.assertEqual(
            [call[0] for call in smtp.calls],
            ["ehlo", "starttls", "ehlo", "login", "noop", "quit"],
        )
        self.assertNotIn("smtp-secret-password", repr(result.safe_details))

    def test_ssl_mode_uses_smtp_ssl_without_starttls(self):
        payload = {**self.payload, "tls_mode": "ssl", "port": 465}
        channel = self.build_channel(payload=payload)

        channel.send(self.build_request())

        smtp = RecordingSMTPSSL.instances[-1]
        self.assertEqual(smtp.port, 465)
        self.assertNotIn("starttls", [call[0] for call in smtp.calls])

    def test_send_constructs_headers_text_html_and_signed_unsubscribe(self):
        channel = self.build_channel()

        result = channel.send(self.build_request())

        smtp = RecordingSMTP.instances[-1]
        message = smtp.messages[-1]
        self.assertIsInstance(message, EmailMessage)
        self.assertEqual(result.status, DeliveryStatus.ACCEPTED)
        self.assertEqual(result.provider_message_id, message["Message-ID"])
        self.assertEqual(message["To"], "private-recipient@example.com")
        self.assertEqual(message["Reply-To"], "sales@example.com")
        self.assertEqual(message["X-Campaign-Key"], "campaign-7")
        self.assertEqual(message["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")
        self.assertTrue(message.is_multipart())
        self.assertEqual(
            {part.get_content_type() for part in message.iter_parts()},
            {"text/plain", "text/html"},
        )

        unsubscribe_url = message["List-Unsubscribe"].strip("<>")
        token = unsubscribe_url.rsplit("/", 1)[-1]
        identity = parse_unsubscribe_token(token)
        self.assertEqual(identity.campaign_id, 7)
        self.assertEqual(identity.audience_member_id, 11)

    def test_message_id_is_deterministic_for_idempotency_key(self):
        channel = self.build_channel()
        request = self.build_request()

        first = channel.send(request)
        second = channel.send(request)

        self.assertEqual(first.provider_message_id, second.provider_message_id)
        self.assertRegex(
            first.provider_message_id,
            r"^<[0-9a-f]{64}@example\.com>$",
        )

    def test_unsubscribe_url_rejects_non_https_public_base_url(self):
        with self.assertRaises(ValueError):
            build_unsubscribe_url(
                "http://erp.example.com/marketing/unsubscribe/",
                campaign_id=7,
                audience_member_id=11,
            )

        local_url = build_unsubscribe_url(
            "http://localhost:8000/marketing/unsubscribe/",
            campaign_id=7,
            audience_member_id=11,
        )
        self.assertTrue(local_url.startswith("http://localhost:8000/"))

    def test_timeout_is_retryable_and_does_not_leak_recipient(self):
        channel = self.build_channel(smtp_factory=TimeoutSMTP)

        with self.assertRaises(RetryableChannelError) as raised:
            channel.send(self.build_request())

        self.assertEqual(raised.exception.code, "smtp_timeout")
        self.assertNotIn("private-recipient@example.com", str(raised.exception))

    def test_authentication_failure_is_permanent_and_redacted(self):
        channel = self.build_channel(smtp_factory=AuthenticationFailureSMTP)

        with self.assertRaises(PermanentChannelError) as raised:
            channel.send(self.build_request())

        self.assertEqual(raised.exception.code, "smtp_authentication_failed")
        rendered = f"{raised.exception} {raised.exception.safe_details!r}"
        self.assertNotIn("smtp-secret-password", rendered)
        self.assertNotIn("secret rejected", rendered)

    def test_test_send_allows_configuration_valid_credential(self):
        channel = self.build_channel(
            status=ChannelCredential.Status.CONFIGURATION_VALID,
        )

        result = channel.send(self.build_request(), test_send=True)

        self.assertEqual(result.status, DeliveryStatus.ACCEPTED)


class SMTPAcceptedPersistenceTests(TestCase):
    def setUp(self):
        RecordingSMTP.instances = []
        self.user = Admin.objects.create_user(
            username="smtp-owner",
            password="test-only-password",
        )
        self.customer = Customer.objects.create(name="上海示例科技有限公司")
        self.contact = Contact.objects.create(
            customer=self.customer,
            contact_person="张经理",
            email="recipient@example.com",
        )
        self.campaign = MarketingCampaign.objects.create(
            name="SMTP 实发验证",
            objective="验证真实邮件投递",
            owner=self.user,
        )
        self.snapshot = AudienceSnapshot.objects.create(campaign=self.campaign)
        self.member = AudienceMember.objects.create(
            snapshot=self.snapshot,
            customer=self.customer,
            contact=self.contact,
            channel=MarketingJourneyStep.Channel.EMAIL,
            destination="recipient@example.com",
        )
        self.snapshot.freeze(actor=self.user)
        self.step = MarketingJourneyStep.objects.create(
            campaign=self.campaign,
            key="smtp-intro",
            position=1,
            channel=MarketingJourneyStep.Channel.EMAIL,
            template_subject="业务沟通",
            template_body="您好",
        )
        self.task = OutreachTask.objects.create(
            campaign=self.campaign,
            audience_member=self.member,
            journey_step=self.step,
            idempotency_key="smtp-persistence-task",
            status=OutreachTask.Status.SENDING,
        )
        self.vault = CredentialVault(
            keys={1: Fernet.generate_key().decode("ascii")},
            current_version=1,
        )
        self.credential = ChannelCredential.objects.create(
            name="SMTP 持久化通道",
            channel=MarketingJourneyStep.Channel.EMAIL,
            provider="smtp",
            status=ChannelCredential.Status.LIVE_VERIFIED,
            encrypted_payload=self.vault.encrypt(
                {
                    "host": "smtp.example.com",
                    "port": 587,
                    "tls_mode": "starttls",
                    "username": "mailer@example.com",
                    "password": "smtp-secret-password",
                    "sender_email": "mailer@example.com",
                    "unsubscribe_base_url": "https://erp.example.com/unsubscribe/",
                }
            ),
        )

    def test_accepted_result_has_identity_required_by_delivery_records(self):
        channel = SMTPChannel(
            credential=self.credential,
            vault=self.vault,
            smtp_factory=RecordingSMTP,
            smtp_ssl_factory=RecordingSMTPSSL,
        )
        request = SendRequest(
            recipient=self.member.destination,
            idempotency_key=self.task.idempotency_key,
            subject="业务沟通",
            text_body="您好",
            metadata={
                "campaign_id": self.campaign.pk,
                "audience_member_id": self.member.pk,
            },
        )

        result = channel.send(request)
        attempt = DeliveryAttempt.objects.create(
            outreach_task=self.task,
            credential=self.credential,
            attempt_number=1,
            status=result.status.value,
            provider_message_id=result.provider_message_id,
            response_summary=result.safe_response,
        )
        self.task.transition_to(
            OutreachTask.Status.ACCEPTED,
            provider_message_id=result.provider_message_id,
        )

        attempt.refresh_from_db()
        self.task.refresh_from_db()
        self.assertEqual(attempt.status, DeliveryAttempt.Status.ACCEPTED)
        self.assertEqual(self.task.status, OutreachTask.Status.ACCEPTED)
        self.assertEqual(attempt.provider_message_id, self.task.provider_message_id)
