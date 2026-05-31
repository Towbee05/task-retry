from django.db import models
from datetime import datetime
import uuid
import enum

# Create your models here.
class StatusChoices(models.TextChoices):
    PENDING = 'PENDING', 'pending'
    RETRYING = 'RETRYING', 'retrying'
    COMPLETED = 'COMPLETED', 'completed'
    FAILED = 'FAILED', 'failed'

class Requests(models.Model):
    id = models.UUIDField(primary_key=True, editable=False, default=uuid.uuid4)
    url = models.TextField(null=False, blank=False)
    method = models.CharField(max_length=20, null=False, blank=False)
    body = models.JSONField(null=True, blank=True)
    max_retries = models.IntegerField(null=False, blank=False, default=5)
    backoff_ms = models.IntegerField(null=False, blank=False, default=1000)
    status = models.CharField(max_length=20, null=False, blank=False, choices=StatusChoices, default=StatusChoices.PENDING)
    attempt_count = models.IntegerField(null=False, blank=False, default=1)
    next_retry_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField()
    result = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at= models.DateTimeField(auto_now=True)
    
class Attempts(models.Model):
    id = models.UUIDField(primary_key=True, editable=False, default=uuid.uuid4)
    request_id = models.ForeignKey(Requests, on_delete=models.CASCADE)
    attempt_number = models.IntegerField(null=False, blank=False)
    status = models.CharField(max_length=20, null=False, blank=False, choices=StatusChoices, default=StatusChoices.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
