from ninja import NinjaAPI
from core.schema import CreateRequestSchema, RequestResponseSchema, Response,InitialResponse, RequestAttemptOut, AttemptsOut
from core.models import Requests, Attempts
from django.shortcuts import get_object_or_404
import uuid
from typing import List

api = NinjaAPI()

@api.post('/request', response={ 201: InitialResponse, 400: Response })
def create_request(request, payload: CreateRequestSchema):
    try:
        data = Requests(
            url=payload.url, 
            method=payload.method, 
            body=payload.body,
            max_retries=payload.max_retries,
            backoff_ms=payload.backoff_ms
        )
        data.save()
        return 201, InitialResponse(id=data.id)
    except Exception as e:
        return 400, Response(
            status="error",
            message="failed to create request",
            error=str(e),
            data=None
        )
    
@api.get('/requests/{id}', response={200: RequestAttemptOut, 404: Response})
def get_request_attempts(request, id: uuid.UUID):
    try:
        try:
            req = Requests.objects.get(id=id)
        except Requests.DoesNotExist:
            return 404, Response(
                status="error",
                message=f"unable to find request with id: {id}"
            ) 
        attempts = Attempts.objects.filter(request_id=req)
        return RequestAttemptOut(
                id= req.id,
                url=req.url,
                method=req.method,
                body=req.body,
                max_retries=req.max_retries,
                backoff_ms=req.backoff_ms,
                status=req.status,
                attempt_count=req.attempt_count,
                attempts= [
                    AttemptsOut(
                        id=a.id,
                        attempt_number=a.attempt_number,
                        status=a.status,
                        created_at=a.created_at
                    ) for a in attempts
                ],
                next_retry_at= req.next_retry_at,
                last_error=req.last_error,
                result=req.result,
                created_at=req.created_at,
                updated_at=req.updated_at
            )
    except Exception as e:
        print(e)
        return 500, Response(
            status="error",
            message="Internal server error",
        )
    
@api.get('/requests', response={200: List[RequestResponseSchema], 500: Response})
def filter_request_by_status(request, status: str | None=None):
    try:
        if status is None:
            reqs = Requests.objects.all()
            return 200, [
                RequestResponseSchema(
                    id= req.id,
                    url=req.url,
                    method=req.method,
                    body=req.body,
                    max_retries=req.max_retries,
                    backoff_ms=req.backoff_ms,
                    status=req.status,
                    attempt_count=req.attempt_count,
                    next_retry_at= req.next_retry_at,
                    last_error=req.last_error,
                    result=req.result,
                    created_at=req.created_at,
                    updated_at=req.updated_at
                ) for req in reqs
            ]
        reqs = Requests.objects.filter(status=status.upper())
        return 200, [
                RequestResponseSchema(
                    id= req.id,
                    url=req.url,
                    method=req.method,
                    body=req.body,
                    max_retries=req.max_retries,
                    backoff_ms=req.backoff_ms,
                    status=req.status,
                    attempt_count=req.attempt_count,
                    next_retry_at= req.next_retry_at,
                    last_error=req.last_error,
                    result=req.result,
                    created_at=req.created_at,
                    updated_at=req.updated_at
                ) for req in reqs
            ]
    except Exception as e:
        return 500, Response(
            status="error",
            message="internal server error"
        )