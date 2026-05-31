import random
import requests
from django.utils import timezone
from http import HTTPStatus as Status
from datetime import timedelta
from django.forms.models import model_to_dict
from core.models import Requests, StatusChoices, Attempts
from requests.exceptions import HTTPError, ConnectionError, Timeout

JITTER_START_RANGE=0.8
JITTER_END_RANGE=1.2
REQUEST_TIMEOUT=30

def make_single_request(req):
    try:
        response = requests.request(
            method=req.method.upper(),
            url=req.url,
            json=req.body,
            timeout=REQUEST_TIMEOUT
        )
        updated_request = Requests.objects.get(id=req.id)
        # save request attempt
        if Status.BAD_REQUEST <= response.status_code < Status.INTERNAL_SERVER_ERROR:
            updated_request.status = StatusChoices.FAILED
            updated_request.save()
            Attempts.objects.create(request_id=req, attempt_number = req.attempt_count, status=StatusChoices.FAILED)
            return
        
        response.raise_for_status()
        updated_request.status = StatusChoices.COMPLETED
        updated_request.result = response.json()
        updated_request.save()
        Attempts.objects.create(request_id=req, attempt_number = req.attempt_count, status=StatusChoices.COMPLETED)
    except (HTTPError, ConnectionError, Timeout) as exc:
        updated_request = Requests.objects.get(id=req.id)        
        # check if current attempt > max retries
        if req.attempt_count >= req.max_retries:
            # save as failed
            updated_request.status = StatusChoices.FAILED
            updated_request.save()
            Attempts.objects.create(request_id=req, attempt_number = req.attempt_count, status=StatusChoices.FAILED)
            return
        
        # retry with exponential time * jitters 
        exponential_backoff = req.backoff_ms  # interval between task retries
        delay = exponential_backoff * (2 ** (req.attempt_count-1)) # Since backoffs are not fixed, we add delays to make them run at exponential time
        jitter = random.uniform(JITTER_START_RANGE, JITTER_END_RANGE)
        total_wait = (delay * jitter) / 1000
        # update request fields
        updated_request.status = StatusChoices.RETRYING
        updated_request.attempt_count = req.attempt_count + 1
        updated_request.next_retry_at = timezone.now() + timedelta(seconds=total_wait)
        updated_request.last_error = str(exc)
        updated_request.save()
        Attempts.objects.create(request_id=req, attempt_number = req.attempt_count, status=StatusChoices.RETRYING)
    except Exception as e:
        updated_request = Requests.objects.get(id=req.id)
        updated_request.status = StatusChoices.FAILED
        updated_request.save()
        Attempts.objects.create(request_id=req, attempt_number = req.attempt_count, status=StatusChoices.FAILED)
        print(e)
        return