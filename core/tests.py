from django.test import TestCase
from unittest.mock import patch, Mock
from core.models import Attempts, Requests, StatusChoices
from requests.exceptions import HTTPError
from http import HTTPStatus
from django.utils import timezone
from core.workers import make_single_request

# Create your tests here.
class RetryTaskTest(TestCase):
    # ------- test retry function runs 4 times, fails 3 times, and pass 1 time.
    def test_retry(self):
        response = self.client.post("/api/v1/request", {
            "url": "http://localhost:8888",
            "method": "POST",
            "body": {"msg": "hello, world"},
            "max_retries": 5,
            "backoff_ms": 1000
        }, content_type="application/json")
        self.assertEqual(response.status_code, HTTPStatus.CREATED)
        self.assertIn("id", response.json())
        self.assertIn("status", response.json())

        id = response.json()["id"]
        # Mock failure- fails 3 times
        failed_response = Mock(status_code=HTTPStatus.INTERNAL_SERVER_ERROR)
        failed_response.raise_for_status.side_effect = HTTPError("500 Server Error")
        succcess_response = Mock(status_code=HTTPStatus.OK)
        succcess_response.json.return_value = {"status": "ok"}

        print(f"\n{'#':<4} {'Status':<15} {'Exp wait(s)':<15} {'Act wait(s)':<15} {'Jitter[0.8-1.2]':<20} {'Error'}")
        print("-" * 85)

        with patch('core.workers.requests.request', side_effect=[failed_response,failed_response,failed_response, succcess_response ]):
            req = Requests.objects.get(id=id)
            for attempt in range(1, 10):
                time_before = timezone.now()
                attempt_before = req.attempt_count
                make_single_request(req)
                req.refresh_from_db()
                exp_wait_time = (req.backoff_ms / 1000) * (2 ** (attempt_before - 1))
                if req.next_retry_at:
                    actual_wait_time = (req.next_retry_at - time_before).total_seconds()
                    jitter = round(actual_wait_time / exp_wait_time, 4) if exp_wait_time > 0 else 0
                else:
                    actual_wait_time = 0
                    jitter = 0
                last_error = req.last_error or ""
                print(f"{attempt:<4} {req.status:<16} {exp_wait_time:<15.2f} {actual_wait_time:<15.2f} {jitter:<20.3f} {last_error}")

                if req.status in (StatusChoices.COMPLETED, StatusChoices.FAILED):
                    break
                req = Requests.objects.get(id=id)
                
        self.assertEqual(req.status, StatusChoices.COMPLETED)
        self.assertEqual(req.attempt_count, 4)
        self.assertEqual(req.result, {"status": "ok"})

    # ------- test retry function checking for error with status code of 400.
    def test_task_retry_for_400(self):
        response = self.client.post("/api/v1/request", {
            "url": "http://localhost:8888",
            "method": "POST",
            "body": {"msg": "hello, world"},
            "max_retries": 5,
            "backoff_ms": 1000
        }, content_type="application/json")
        self.assertEqual(response.status_code, HTTPStatus.CREATED)
        self.assertIn("id", response.json())
        self.assertIn("status", response.json())

        id = response.json()["id"]
        failed_response=Mock(status_code=HTTPStatus.BAD_REQUEST)
        failed_response.raise_for_status.side_effect = HTTPError("400 Bad Request")
        with patch('core.workers.requests.request', return_value=failed_response):
            req = Requests.objects.get(id=id)
            make_single_request(req)
            req.refresh_from_db()

        self.assertEqual(req.status, StatusChoices.FAILED)
        self.assertEqual(req.attempt_count, 1)

    def test_task_retry_for_404(self):
        response = self.client.post("/api/v1/request", {
            "url": "http://localhost:8888",
            "method": "POST",
            "body": {"msg": "hello, world"},
            "max_retries": 5,
            "backoff_ms": 1000
        }, content_type="application/json")
        self.assertEqual(response.status_code, HTTPStatus.CREATED)
        self.assertIn("id", response.json())
        self.assertIn("status", response.json())

        id = response.json()["id"]
        failed_response=Mock(status_code=HTTPStatus.NOT_FOUND)
        failed_response.raise_for_status.side_effect = HTTPError("404 Not Found")
        with patch('core.workers.requests.request', return_value=failed_response):
            req = Requests.objects.get(id=id)
            make_single_request(req)
            req.refresh_from_db()

        self.assertEqual(req.status, StatusChoices.FAILED)
        self.assertEqual(req.attempt_count, 1)
