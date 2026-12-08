from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
import threading

import httpx
from django.test import SimpleTestCase

from apps.spider.connectors.base import (
    ComplianceDeclaration,
    Connector,
    ConnectorCapabilities,
    ConnectorDisabled,
    ConnectorHealth,
    DiscoveredCandidate,
    FetchedDocument,
    FieldCandidate,
    InvalidSourceData,
    RetryableSourceError,
    SourceAccessRestricted,
    SourceRateLimited,
)
from apps.spider.connectors.http import SafeHttpClient
from apps.spider.connectors.registry import ConnectorRegistry


OBSERVED_AT = datetime(2026, 7, 17, 8, 30, tzinfo=timezone.utc)


class ExampleConnector(Connector):
    def __init__(
        self,
        key="public-example",
        *,
        enabled=True,
        automated_access=True,
    ):
        self.key = key
        self.enabled = enabled
        self.compliance = ComplianceDeclaration(
            allows_automated_access=automated_access,
            terms_url="https://example.com/terms",
            note="Public pages may be accessed automatically.",
        )

    def discover(self, spec, cursor=None):
        return (), None

    def fetch(self, candidate):
        return FetchedDocument(
            source_key=self.key,
            source_url=candidate.source_url,
            observed_at=OBSERVED_AT,
            content=b"example",
        )

    def extract(self, document):
        return ()

    def health_check(self):
        return ConnectorHealth(available=True, detail="available")

    def capabilities(self):
        return ConnectorCapabilities(
            fields=("name",),
            regions=("CN",),
            refresh_interval_seconds=3600,
        )


class ConnectorRegistryTests(SimpleTestCase):
    def test_registry_returns_only_enabled_compliant_connectors(self):
        enabled = ExampleConnector("enabled")
        disabled = ExampleConnector("disabled", enabled=False)
        restricted = ExampleConnector("restricted", automated_access=False)
        registry = ConnectorRegistry([enabled, disabled, restricted])

        self.assertEqual(registry.enabled_connectors(), (enabled,))

        with self.assertRaises(ConnectorDisabled):
            registry.get("disabled")
        with self.assertRaises(ConnectorDisabled):
            registry.get("restricted")

        self.assertEqual(registry.all_connectors(), (enabled,))

    def test_duplicate_connector_keys_are_rejected(self):
        registry = ConnectorRegistry([ExampleConnector("duplicate")])

        with self.assertRaisesRegex(ValueError, "duplicate"):
            registry.register(ExampleConnector("duplicate"))


class ConnectorValueObjectTests(SimpleTestCase):
    def test_result_types_require_source_identity_and_observation_time(self):
        result_types = (
            DiscoveredCandidate,
            FetchedDocument,
            FieldCandidate,
        )

        for result_type in result_types:
            with self.subTest(result_type=result_type.__name__):
                with self.assertRaises(TypeError):
                    result_type()
                for values in (
                    {
                        "source_key": "",
                        "source_url": "https://example.com/item",
                        "observed_at": OBSERVED_AT,
                    },
                    {
                        "source_key": "public-example",
                        "source_url": "",
                        "observed_at": OBSERVED_AT,
                    },
                    {
                        "source_key": "public-example",
                        "source_url": "https://example.com/item",
                        "observed_at": None,
                    },
                ):
                    with self.assertRaises((TypeError, ValueError)):
                        result_type(**values)

    def test_result_types_are_immutable_with_isolated_read_only_metadata(self):
        first = DiscoveredCandidate(
            source_key="public-example",
            source_url="https://example.com/one",
            observed_at=OBSERVED_AT,
        )
        second = DiscoveredCandidate(
            source_key="public-example",
            source_url="https://example.com/two",
            observed_at=OBSERVED_AT,
        )

        with self.assertRaises(FrozenInstanceError):
            first.source_key = "changed"
        with self.assertRaises(TypeError):
            first.metadata["unsafe"] = True
        self.assertEqual(dict(first.metadata), {})
        self.assertEqual(dict(second.metadata), {})
        self.assertIsNot(first.metadata, second.metadata)

    def test_metadata_is_copied_before_becoming_read_only(self):
        supplied = {"page": 1}
        candidate = FieldCandidate(
            source_key="public-example",
            source_url="https://example.com/item",
            observed_at=OBSERVED_AT,
            metadata=supplied,
        )

        supplied["page"] = 2

        self.assertEqual(candidate.metadata["page"], 1)

    def test_field_candidate_value_is_recursively_frozen(self):
        supplied = {
            "contacts": [
                {"name": "Public contact", "channels": ["email"]},
            ],
        }
        candidate = FieldCandidate(
            source_key="public-example",
            source_url="https://example.com/item",
            observed_at=OBSERVED_AT,
            value=supplied,
        )

        supplied["contacts"][0]["name"] = "Changed outside"
        supplied["contacts"].append({"name": "Another contact"})

        self.assertEqual(candidate.value["contacts"][0]["name"], "Public contact")
        self.assertEqual(candidate.value["contacts"][0]["channels"], ("email",))
        self.assertEqual(len(candidate.value["contacts"]), 1)
        with self.assertRaises(TypeError):
            candidate.value["contacts"][0]["name"] = "Changed inside"
        with self.assertRaises(AttributeError):
            candidate.value["contacts"].append({"name": "Not allowed"})

    def test_result_values_copy_bytes_and_reject_unknown_mutable_objects(self):
        supplied = bytearray(b"public data")
        document = FetchedDocument(
            source_key="public-example",
            source_url="https://example.com/item",
            observed_at=OBSERVED_AT,
            content=supplied,
        )
        candidate = FieldCandidate(
            source_key="public-example",
            source_url="https://example.com/item",
            observed_at=OBSERVED_AT,
            value=bytearray(b"field value"),
        )

        supplied[0] = 0

        self.assertEqual(document.content, b"public data")
        self.assertEqual(candidate.value, b"field value")
        with self.assertRaises(TypeError):
            FieldCandidate(
                source_key="public-example",
                source_url="https://example.com/item",
                observed_at=OBSERVED_AT,
                value=threading.Event(),
            )

    def test_connector_contract_has_typed_operations(self):
        connector = ExampleConnector()

        self.assertEqual(connector.discover({}, None), ((), None))
        self.assertEqual(connector.extract(connector.fetch(
            DiscoveredCandidate(
                source_key=connector.key,
                source_url="https://example.com/item",
                observed_at=OBSERVED_AT,
            )
        )), ())
        self.assertIsInstance(connector.health_check(), ConnectorHealth)
        self.assertIsInstance(
            connector.capabilities(),
            ConnectorCapabilities,
        )

    def test_standardized_exceptions_expose_retryability(self):
        self.assertTrue(RetryableSourceError("temporary").retryable)
        self.assertTrue(SourceRateLimited("slow down").retryable)
        for error in (
            SourceAccessRestricted("login required"),
            InvalidSourceData("invalid"),
            ConnectorDisabled("disabled"),
        ):
            with self.subTest(error=type(error).__name__):
                self.assertFalse(error.retryable)


class FakeClock:
    def __init__(self, current=100.0):
        self.current = current
        self.sleeps = []

    def __call__(self):
        return self.current

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.current += seconds


class SafeHttpClientTests(SimpleTestCase):
    def make_client(self, handler, **overrides):
        clock = overrides.pop("clock", FakeClock())
        sleeper = overrides.pop("sleeper", None)
        if sleeper is None:
            sleeper = clock.sleep
        values = {
            "source_key": "public-example",
            "allowed_hostnames": ("example.com",),
            "connect_timeout": 1.25,
            "read_timeout": 3.5,
            "max_response_bytes": 64,
            "minimum_interval_seconds": 2.0,
            "transport": httpx.MockTransport(handler),
            "clock": clock,
            "sleeper": sleeper,
            "resolver": lambda hostname: ("93.184.216.34",),
        }
        values.update(overrides)
        return SafeHttpClient(**values), clock

    def test_applies_timeouts_descriptive_user_agent_and_rate_limit(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(
                200,
                headers={"content-type": "text/plain"},
                content=b"public data",
            )

        client, clock = self.make_client(handler)

        first = client.get("https://example.com/one")
        second = client.get("https://sub.example.com/two")

        self.assertEqual(first.content, b"public data")
        self.assertEqual(second.status_code, 200)
        self.assertEqual(clock.sleeps, [2.0])
        self.assertEqual(len(requests), 2)
        timeout = requests[0].extensions["timeout"]
        self.assertEqual(timeout["connect"], 1.25)
        self.assertEqual(timeout["read"], 3.5)
        user_agent = requests[0].headers["user-agent"].lower()
        self.assertIn("dtcall", user_agent)
        self.assertIn("public", user_agent)

    def test_request_headers_cannot_replace_or_remove_product_user_agent(self):
        requests = []
        product_user_agent = "dtcall-public-connector/9.9 (compliance contact)"

        def handler(request):
            requests.append(request)
            return httpx.Response(200, content=b"ok")

        client, _ = self.make_client(
            handler,
            minimum_interval_seconds=0,
            user_agent=product_user_agent,
        )

        client.get(
            "https://example.com/replaced",
            headers={
                "User-Agent": "generic-client/1.0",
                "X-Request-Id": "replacement-attempt",
            },
        )
        client.get(
            "https://example.com/removed",
            headers={
                "User-Agent": "",
                "X-Request-Id": "removal-attempt",
            },
        )

        self.assertEqual(
            [request.headers["user-agent"] for request in requests],
            [product_user_agent, product_user_agent],
        )
        self.assertEqual(
            [request.headers["x-request-id"] for request in requests],
            ["replacement-attempt", "removal-attempt"],
        )

    def test_rejects_non_https_credentials_unlisted_and_private_hosts(self):
        def fail_if_called(request):
            self.fail(f"transport must not receive {request.url}")

        client, _ = self.make_client(fail_if_called)

        for url in (
            "http://example.com/item",
            "file:///etc/passwd",
            "https://user:password@example.com/item",
            "https://example.com.evil.test/item",
            "https://127.0.0.1/item",
        ):
            with self.subTest(url=url):
                with self.assertRaises(SourceAccessRestricted):
                    client.get(url)

    def test_rejects_allowlisted_hostname_when_dns_resolves_private(self):
        def fail_if_called(request):
            self.fail(f"transport must not receive {request.url}")

        for address in (
            "127.0.0.1",
            "10.0.0.8",
            "169.254.169.254",
            "::1",
            "fc00::1",
        ):
            with self.subTest(address=address):
                client, _ = self.make_client(
                    fail_if_called,
                    resolver=lambda hostname, address=address: (address,),
                )
                with self.assertRaises(SourceAccessRestricted):
                    client.get("https://example.com/item")

    def test_allowlist_uses_exact_host_or_true_subdomain(self):
        seen = []

        def handler(request):
            seen.append((request.url.host, request.headers["host"]))
            return httpx.Response(200, content=b"ok")

        client, _ = self.make_client(handler, minimum_interval_seconds=0)

        client.get("https://example.com/item")
        client.get("https://a.b.example.com/item")

        self.assertEqual(
            seen,
            [
                ("93.184.216.34", "example.com"),
                ("93.184.216.34", "a.b.example.com"),
            ],
        )

    def test_request_is_pinned_to_validated_address_with_original_tls_name(self):
        seen = []

        def handler(request):
            seen.append(request)
            return httpx.Response(200, content=b"ok")

        client, _ = self.make_client(
            handler,
            minimum_interval_seconds=0,
            resolver=lambda hostname: ("93.184.216.99",),
        )

        client.get("https://sub.example.com/data?q=1")

        request = seen[0]
        self.assertEqual(request.url.host, "93.184.216.99")
        self.assertEqual(request.headers["host"], "sub.example.com")
        self.assertEqual(request.extensions["sni_hostname"], "sub.example.com")

    def test_request_supports_safe_write_verbs_without_following_redirects(self):
        seen = []

        def handler(request):
            seen.append(request)
            return httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})

        client, _ = self.make_client(handler, minimum_interval_seconds=0)
        response = client.request(
            "POST",
            "https://example.com/submit",
            headers={"content-type": "application/json"},
            content=b'{"ok":true}',
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].method, "POST")
        self.assertEqual(seen[0].content, b'{"ok":true}')

    def test_request_rejects_private_dns_results_before_sending(self):
        def fail_if_called(request):
            self.fail(f"transport must not receive {request.url}")

        client, _ = self.make_client(
            fail_if_called,
            minimum_interval_seconds=0,
            resolver=lambda hostname: ("169.254.169.254",),
        )

        with self.assertRaises(SourceAccessRestricted):
            client.request("POST", "https://example.com/submit", content=b"data")

    def test_transport_clock_and_sleeper_are_injected_without_live_network(self):
        clock = FakeClock(5.0)
        sleeps = []
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, content=b"ok")

        client, _ = self.make_client(
            handler,
            clock=clock,
            sleeper=lambda seconds: sleeps.append(seconds),
        )

        client.get("https://example.com/one")
        clock.current = 6.0
        client.get("https://example.com/two")

        self.assertEqual(len(requests), 2)
        self.assertEqual(sleeps, [1.0])

    def test_rate_limit_reservations_are_concurrency_safe(self):
        sleeps = []
        sleep_lock = threading.Lock()

        def record_sleep(seconds):
            with sleep_lock:
                sleeps.append(seconds)

        client, _ = self.make_client(
            lambda request: httpx.Response(200, content=b"ok"),
            minimum_interval_seconds=2,
            clock=lambda: 100.0,
            sleeper=record_sleep,
        )
        errors = []

        def request():
            try:
                client.get("https://example.com/item")
            except Exception as exc:  # pragma: no cover - asserted below
                errors.append(exc)

        threads = [threading.Thread(target=request) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=3)

        self.assertFalse(errors)
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual(sleeps, [2.0])

    def test_classifies_retryable_status_codes(self):
        for status, error_type in (
            (408, RetryableSourceError),
            (429, SourceRateLimited),
            (500, RetryableSourceError),
            (503, RetryableSourceError),
        ):
            with self.subTest(status=status):
                client, _ = self.make_client(
                    lambda request, status=status: httpx.Response(
                        status,
                        headers={"retry-after": "12"},
                    )
                )
                with self.assertRaises(error_type) as raised:
                    client.get("https://example.com/item")
                self.assertTrue(raised.exception.retryable)

    def test_total_deadline_stops_slow_streaming_response(self):
        clock = FakeClock(10.0)

        class SlowStream(httpx.SyncByteStream):
            def __iter__(self):
                for chunk in (b"one", b"two", b"three"):
                    clock.current += 0.6
                    yield chunk

        client, _ = self.make_client(
            lambda request: httpx.Response(200, stream=SlowStream()),
            clock=clock,
            minimum_interval_seconds=0,
            total_timeout=1.0,
        )

        with self.assertRaises(RetryableSourceError):
            client.get("https://example.com/slow")

    def test_total_timeout_caps_blocking_read_timeout(self):
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(200, content=b"ok")

        client, _ = self.make_client(
            handler,
            minimum_interval_seconds=0,
            read_timeout=30.0,
            total_timeout=1.5,
        )

        client.get("https://example.com/timeout")

        self.assertEqual(requests[0].extensions["timeout"]["read"], 1.5)

    def test_classifies_auth_statuses_and_access_pages_as_permanent(self):
        responses = (
            httpx.Response(401),
            httpx.Response(403),
            httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text="<html><title>Login required</title></html>",
            ),
            httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text="<html>请输入验证码后继续访问</html>",
            ),
        )

        for response in responses:
            with self.subTest(status=response.status_code, body=response.text):
                client, _ = self.make_client(lambda request: response)
                with self.assertRaises(SourceAccessRestricted) as raised:
                    client.get("https://example.com/item")
                self.assertFalse(raised.exception.retryable)

    def test_rejects_oversized_or_unexpected_content(self):
        oversized, _ = self.make_client(
            lambda request: httpx.Response(200, content=b"x" * 65)
        )
        unexpected, _ = self.make_client(
            lambda request: httpx.Response(
                200,
                headers={"content-type": "image/png"},
                content=b"png",
            )
        )

        with self.assertRaises(InvalidSourceData):
            oversized.get("https://example.com/large")
        with self.assertRaises(InvalidSourceData):
            unexpected.get(
                "https://example.com/data",
                expected_content_types=("application/json",),
            )
