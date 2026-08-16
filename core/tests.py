from django.test import TestCase
from django.utils import timezone
from unittest.mock import patch, MagicMock, call
from django.core.management import call_command
from io import StringIO
from datetime import timedelta
from requests.exceptions import ConnectionError, Timeout, HTTPError

from core.models import Requests, Attempts, StatusChoices


# ─────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────

def make_request(**kwargs) -> Requests:
    """Create and persist a Requests instance with sensible defaults."""
    defaults = dict(
        url="https://example.com/webhook",
        method="POST",
        body={"key": "value"},
        max_retries=3,
        backoff_ms=100,
        status=StatusChoices.PENDING,
        attempt_count=1,
    )
    defaults.update(kwargs)
    return Requests.objects.create(**defaults)


def mock_http_response(status_code: int, json_body: dict | None = None) -> MagicMock:
    """Build a mock requests.Response."""
    response = MagicMock()
    response.status_code = status_code
    response.json.return_value = json_body or {"ok": True}
    # raise_for_status only raises for 4xx/5xx
    if status_code >= 400:
        response.raise_for_status.side_effect = HTTPError(
            response=response
        )
    else:
        response.raise_for_status.return_value = None
    return response


# ─────────────────────────────────────────────
# Worker logic — make_single_request
# ─────────────────────────────────────────────

class MakeSingleRequestSuccessTests(TestCase):

    @patch("core.workers.requests.request")
    def test_successful_request_marks_completed(self, mock_req):
        mock_req.return_value = mock_http_response(200, {"result": "ok"})
        req = make_request()

        from core.workers import make_single_request
        make_single_request(req)

        req.refresh_from_db()
        self.assertEqual(req.status, StatusChoices.COMPLETED)
        self.assertEqual(req.result, {"result": "ok"})

    @patch("core.workers.requests.request")
    def test_successful_request_creates_completed_attempt(self, mock_req):
        mock_req.return_value = mock_http_response(200)
        req = make_request()

        from core.workers import make_single_request
        make_single_request(req)

        attempt = Attempts.objects.get(request_id=req)
        self.assertEqual(attempt.status, StatusChoices.COMPLETED)
        self.assertEqual(attempt.attempt_number, 1)

    @patch("core.workers.requests.request")
    def test_request_called_with_correct_args(self, mock_req):
        mock_req.return_value = mock_http_response(200)
        req = make_request(method="POST", url="https://example.com/hook", body={"a": 1})

        from core.workers import make_single_request
        make_single_request(req)

        mock_req.assert_called_once_with(
            method="POST",
            url="https://example.com/hook",
            json={"a": 1},
            timeout=30,
        )


class MakeSingleRequestClientErrorTests(TestCase):
    """4xx responses are terminal — mark failed immediately, no retry."""

    @patch("core.workers.requests.request")
    def test_4xx_marks_failed(self, mock_req):
        mock_req.return_value = mock_http_response(400)
        req = make_request()

        from core.workers import make_single_request
        make_single_request(req)

        req.refresh_from_db()
        self.assertEqual(req.status, StatusChoices.FAILED)

    @patch("core.workers.requests.request")
    def test_4xx_does_not_increment_attempt_count(self, mock_req):
        mock_req.return_value = mock_http_response(422)
        req = make_request(attempt_count=1)

        from core.workers import make_single_request
        make_single_request(req)

        req.refresh_from_db()
        # attempt_count should stay at 1 — no retry increments
        self.assertEqual(req.attempt_count, 1)

    @patch("core.workers.requests.request")
    def test_4xx_creates_failed_attempt(self, mock_req):
        mock_req.return_value = mock_http_response(404)
        req = make_request()

        from core.workers import make_single_request
        make_single_request(req)

        attempt = Attempts.objects.get(request_id=req)
        self.assertEqual(attempt.status, StatusChoices.FAILED)


class MakeSingleRequestRetryTests(TestCase):
    """Network errors within max_retries should schedule a retry."""

    @patch("core.workers.requests.request")
    def test_connection_error_marks_retrying(self, mock_req):
        mock_req.side_effect = ConnectionError("refused")
        req = make_request(max_retries=3, attempt_count=1)

        from core.workers import make_single_request
        make_single_request(req)

        req.refresh_from_db()
        self.assertEqual(req.status, StatusChoices.RETRYING)

    @patch("core.workers.requests.request")
    def test_timeout_marks_retrying(self, mock_req):
        mock_req.side_effect = Timeout("timed out")
        req = make_request(max_retries=3, attempt_count=1)

        from core.workers import make_single_request
        make_single_request(req)

        req.refresh_from_db()
        self.assertEqual(req.status, StatusChoices.RETRYING)

    @patch("core.workers.requests.request")
    def test_retry_increments_attempt_count(self, mock_req):
        mock_req.side_effect = ConnectionError("refused")
        req = make_request(max_retries=3, attempt_count=1)

        from core.workers import make_single_request
        make_single_request(req)

        req.refresh_from_db()
        self.assertEqual(req.attempt_count, 2)

    @patch("core.workers.requests.request")
    def test_retry_sets_next_retry_at_in_future(self, mock_req):
        mock_req.side_effect = ConnectionError("refused")
        req = make_request(max_retries=3, attempt_count=1)
        before = timezone.now()

        from core.workers import make_single_request
        make_single_request(req)

        req.refresh_from_db()
        self.assertIsNotNone(req.next_retry_at)
        self.assertGreater(req.next_retry_at, before)

    @patch("core.workers.requests.request")
    def test_retry_records_last_error(self, mock_req):
        mock_req.side_effect = ConnectionError("connection refused")
        req = make_request(max_retries=3, attempt_count=1)

        from core.workers import make_single_request
        make_single_request(req)

        req.refresh_from_db()
        self.assertIn("connection refused", req.last_error)

    @patch("core.workers.requests.request")
    def test_retry_creates_retrying_attempt(self, mock_req):
        mock_req.side_effect = ConnectionError("refused")
        req = make_request(max_retries=3, attempt_count=1)

        from core.workers import make_single_request
        make_single_request(req)

        attempt = Attempts.objects.get(request_id=req)
        self.assertEqual(attempt.status, StatusChoices.RETRYING)

    @patch("core.workers.requests.request")
    def test_exponential_backoff_grows_with_attempt_count(self, mock_req):
        """next_retry_at for attempt 2 should be further in the future than attempt 1."""
        mock_req.side_effect = ConnectionError("refused")

        req_early = make_request(max_retries=5, attempt_count=1, backoff_ms=100)
        req_late = make_request(max_retries=5, attempt_count=3, backoff_ms=100)

        from core.workers import make_single_request
        make_single_request(req_early)
        make_single_request(req_late)

        req_early.refresh_from_db()
        req_late.refresh_from_db()
        self.assertGreater(req_late.next_retry_at, req_early.next_retry_at)


class MakeSingleRequestExhaustedRetriesTests(TestCase):
    """When attempt_count >= max_retries the request must be marked failed."""

    @patch("core.workers.requests.request")
    def test_exhausted_retries_marks_failed(self, mock_req):
        mock_req.side_effect = ConnectionError("refused")
        req = make_request(max_retries=3, attempt_count=3)

        from core.workers import make_single_request
        make_single_request(req)

        req.refresh_from_db()
        self.assertEqual(req.status, StatusChoices.FAILED)

    @patch("core.workers.requests.request")
    def test_exhausted_retries_creates_failed_attempt(self, mock_req):
        mock_req.side_effect = ConnectionError("refused")
        req = make_request(max_retries=3, attempt_count=3)

        from core.workers import make_single_request
        make_single_request(req)

        attempt = Attempts.objects.get(request_id=req)
        self.assertEqual(attempt.status, StatusChoices.FAILED)

    @patch("core.workers.requests.request")
    def test_exhausted_retries_does_not_set_next_retry_at(self, mock_req):
        mock_req.side_effect = ConnectionError("refused")
        req = make_request(max_retries=3, attempt_count=3)

        from core.workers import make_single_request
        make_single_request(req)

        req.refresh_from_db()
        self.assertIsNone(req.next_retry_at)


class MakeSingleRequestUnexpectedErrorTests(TestCase):

    @patch("core.workers.requests.request")
    def test_unexpected_exception_marks_failed(self, mock_req):
        mock_req.side_effect = RuntimeError("something blew up")
        req = make_request()

        from core.workers import make_single_request
        make_single_request(req)

        req.refresh_from_db()
        self.assertEqual(req.status, StatusChoices.FAILED)


# ─────────────────────────────────────────────
# Management command — run_worker
# ─────────────────────────────────────────────

class RunWorkerCommandTests(TestCase):

    @patch("core.management.commands.run_worker.time.sleep")
    @patch("core.management.commands.run_worker.make_single_request")
    def test_processes_pending_requests(self, mock_make, mock_sleep):
        """Worker picks up PENDING requests and calls make_single_request."""
        req = make_request(status=StatusChoices.PENDING, next_retry_at=None)
        # Let the loop run once then break via sleep side effect
        mock_sleep.side_effect = StopIteration

        out = StringIO()
        try:
            call_command("run_worker", stdout=out)
        except StopIteration:
            pass

        mock_make.assert_called_once_with(req)

    @patch("core.management.commands.run_worker.time.sleep")
    @patch("core.management.commands.run_worker.make_single_request")
    def test_processes_retrying_requests_past_next_retry_at(self, mock_make, mock_sleep):
        """Worker picks up RETRYING requests whose next_retry_at is in the past."""
        past = timezone.now() - timedelta(seconds=10)
        req = make_request(status=StatusChoices.RETRYING, next_retry_at=past)
        mock_sleep.side_effect = StopIteration

        out = StringIO()
        try:
            call_command("run_worker", stdout=out)
        except StopIteration:
            pass

        mock_make.assert_called_once_with(req)

    @patch("core.management.commands.run_worker.time.sleep")
    @patch("core.management.commands.run_worker.make_single_request")
    def test_skips_retrying_requests_not_yet_due(self, mock_make, mock_sleep):
        """Worker does NOT pick up RETRYING requests whose next_retry_at is in the future."""
        future = timezone.now() + timedelta(seconds=60)
        make_request(status=StatusChoices.RETRYING, next_retry_at=future)
        mock_sleep.side_effect = StopIteration

        out = StringIO()
        try:
            call_command("run_worker", stdout=out)
        except StopIteration:
            pass

        mock_make.assert_not_called()

    @patch("core.management.commands.run_worker.time.sleep")
    @patch("core.management.commands.run_worker.make_single_request")
    def test_skips_completed_requests(self, mock_make, mock_sleep):
        make_request(status=StatusChoices.COMPLETED, next_retry_at=None)
        mock_sleep.side_effect = StopIteration

        out = StringIO()
        try:
            call_command("run_worker", stdout=out)
        except StopIteration:
            pass

        mock_make.assert_not_called()

    @patch("core.management.commands.run_worker.time.sleep")
    @patch("core.management.commands.run_worker.make_single_request")
    def test_skips_failed_requests(self, mock_make, mock_sleep):
        make_request(status=StatusChoices.FAILED, next_retry_at=None)
        mock_sleep.side_effect = StopIteration

        out = StringIO()
        try:
            call_command("run_worker", stdout=out)
        except StopIteration:
            pass

        mock_make.assert_not_called()

    @patch("core.management.commands.run_worker.time.sleep")
    @patch("core.management.commands.run_worker.make_single_request")
    def test_worker_continues_after_make_single_request_raises(self, mock_make, mock_sleep):
        """An exception inside make_single_request should not crash the worker loop."""
        make_request(status=StatusChoices.PENDING, next_retry_at=None)
        mock_make.side_effect = Exception("unexpected crash")
        mock_sleep.side_effect = StopIteration

        out = StringIO()
        try:
            call_command("run_worker", stdout=out)
        except StopIteration:
            pass

        self.assertIn("failed to process request", out.getvalue())

    @patch("core.management.commands.run_worker.time.sleep")
    @patch("core.management.commands.run_worker.make_single_request")
    def test_sleep_called_with_correct_interval(self, mock_make, mock_sleep):
        mock_sleep.side_effect = StopIteration

        out = StringIO()
        try:
            call_command("run_worker", stdout=out)
        except StopIteration:
            pass

        mock_sleep.assert_called_with(0.5)


# ─────────────────────────────────────────────
# API — POST /request
# ─────────────────────────────────────────────

class CreateRequestAPITests(TestCase):

    def test_create_request_returns_201(self):
        payload = {"url": "https://example.com", "method": "POST"}
        response = self.client.post(
            "/api/v1/request",
            data=payload,
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)

    def test_create_request_returns_id_and_pending_status(self):
        payload = {"url": "https://example.com", "method": "POST"}
        response = self.client.post(
            "/api/v1/request",
            data=payload,
            content_type="application/json",
        )
        body = response.json()
        self.assertIn("id", body)
        self.assertEqual(body["status"], "pending")

    def test_create_request_persists_to_db(self):
        payload = {"url": "https://example.com", "method": "GET"}
        self.client.post("/api/v1/request", data=payload, content_type="application/json")
        self.assertEqual(Requests.objects.count(), 1)
        req = Requests.objects.first()
        self.assertEqual(req.url, "https://example.com")
        self.assertEqual(req.method, "GET")

    def test_create_request_uses_default_max_retries(self):
        payload = {"url": "https://example.com", "method": "POST"}
        self.client.post("/api/v1/request", data=payload, content_type="application/json")
        req = Requests.objects.first()
        self.assertEqual(req.max_retries, 5)

    def test_create_request_uses_default_backoff_ms(self):
        payload = {"url": "https://example.com", "method": "POST"}
        self.client.post("/api/v1/request", data=payload, content_type="application/json")
        req = Requests.objects.first()
        self.assertEqual(req.backoff_ms, 1000)

    def test_create_request_accepts_custom_max_retries(self):
        payload = {"url": "https://example.com", "method": "POST", "max_retries": 10}
        self.client.post("/api/v1/request", data=payload, content_type="application/json")
        req = Requests.objects.first()
        self.assertEqual(req.max_retries, 10)

    def test_create_request_accepts_body(self):
        payload = {
            "url": "https://example.com",
            "method": "POST",
            "body": {"event": "signup"},
        }
        self.client.post("/api/v1/request", data=payload, content_type="application/json")
        req = Requests.objects.first()
        self.assertEqual(req.body, {"event": "signup"})


# ─────────────────────────────────────────────
# API — GET /requests/{id}
# ─────────────────────────────────────────────

class GetRequestAttemptsAPITests(TestCase):

    def test_get_existing_request_returns_200(self):
        req = make_request()
        response = self.client.get(f"/api/v1/requests/{req.id}")
        self.assertEqual(response.status_code, 200)

    def test_get_returns_correct_fields(self):
        req = make_request(url="https://example.com", method="POST")
        response = self.client.get(f"/api/v1/requests/{req.id}")
        body = response.json()
        self.assertEqual(body["url"], "https://example.com")
        self.assertEqual(body["method"], "POST")
        self.assertEqual(str(body["id"]), str(req.id))

    def test_get_returns_attempts_list(self):
        req = make_request()
        Attempts.objects.create(
            request_id=req,
            attempt_number=1,
            status=StatusChoices.RETRYING,
        )
        response = self.client.get(f"/api/v1/requests/{req.id}")
        body = response.json()
        self.assertIn("attempts", body)
        self.assertEqual(len(body["attempts"]), 1)
        self.assertEqual(body["attempts"][0]["attempt_number"], 1)
        self.assertEqual(body["attempts"][0]["status"], StatusChoices.RETRYING)

    def test_get_nonexistent_request_returns_404(self):
        import uuid
        response = self.client.get(f"/api/v1/requests/{uuid.uuid4()}")
        self.assertEqual(response.status_code, 404)

    def test_get_returns_empty_attempts_when_none_exist(self):
        req = make_request()
        response = self.client.get(f"/api/v1/requests/{req.id}")
        body = response.json()
        self.assertEqual(body["attempts"], [])


# ─────────────────────────────────────────────
# API — GET /requests
# ─────────────────────────────────────────────

class FilterRequestsAPITests(TestCase):

    def test_returns_all_requests_when_no_filter(self):
        make_request(status=StatusChoices.PENDING)
        make_request(status=StatusChoices.COMPLETED)
        make_request(status=StatusChoices.FAILED)
        response = self.client.get("/api/v1/requests")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 3)

    def test_filter_by_pending_status(self):
        make_request(status=StatusChoices.PENDING)
        make_request(status=StatusChoices.COMPLETED)
        response = self.client.get("/api/v1/requests?status=pending")
        self.assertEqual(response.status_code, 200)
        results = response.json()
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["status"], StatusChoices.PENDING)

    def test_filter_by_failed_status(self):
        make_request(status=StatusChoices.FAILED)
        make_request(status=StatusChoices.PENDING)
        response = self.client.get("/api/v1/requests?status=failed")
        self.assertEqual(response.status_code, 200)
        results = response.json()
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["status"], StatusChoices.FAILED)

    def test_filter_is_case_insensitive(self):
        """Status filter should work regardless of casing (handled by .upper() in the view)."""
        make_request(status=StatusChoices.COMPLETED)
        response = self.client.get("/api/v1/requests?status=COMPLETED")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)

    def test_filter_returns_empty_list_when_no_match(self):
        make_request(status=StatusChoices.PENDING)
        response = self.client.get("/api/v1/requests?status=completed")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_returns_200_with_empty_db(self):
        response = self.client.get("/api/v1/requests")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])