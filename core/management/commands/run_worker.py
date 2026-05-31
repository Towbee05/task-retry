from typing import Any
from django.core.management.base import BaseCommand
from core.models import Requests, StatusChoices
from django.utils import timezone
from core.workers import make_single_request
from datetime import datetime
from django.db.models import Q
import time

LOOP_SLEEP_TIME = 0.5

class Command(BaseCommand):
    help = 'Start up a worker that updates the DB every 500ms'

    def handle(self, *args: Any, **options: Any) -> str | None:
        self.stdout.write("Worker starting ...")
        self.stdout.write(f"timezone: {timezone.now()}, datetime: {datetime.now()}")
        while True:
            try:
                request_to_process = Requests.objects.filter(
                    Q(next_retry_at__lte = timezone.now()) | Q(next_retry_at=None),
                    status__in=[StatusChoices.PENDING, StatusChoices.RETRYING]
                )
                for req in request_to_process:
                    self.stdout.write(f"processing request with id: {req.id} on attempt {req.attempt_count}")
                    make_single_request(req)
                    self.stdout.write(f"completed processing for request with id: {req.id}")
            except Exception as e:
                    self.stdout.write(f"failed to process request, got err: {str(e)}")
            time.sleep(LOOP_SLEEP_TIME)