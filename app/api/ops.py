"""Process and queue numbers for a monitoring tool, in the Prometheus text format."""
import hmac
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select

from app.core import config
from app.db.models import Run
from app.db.session import get_db

router = APIRouter()
requests: Counter[int] = Counter()  # replies by status code, since this process started


@router.get("/ops/metrics", include_in_schema=False)
def metrics(request: Request, db=Depends(get_db)):
    token = config.metrics_token()
    if not token:
        raise HTTPException(404, "Not Found")
    sent = request.headers.get("authorization", "")
    if not hmac.compare_digest(sent.encode(), f"Bearer {token}".encode()):
        raise HTTPException(401, "Wrong metrics token")
    lines = ["# TYPE bi_http_requests_total counter"]
    lines += [f'bi_http_requests_total{{status="{code}"}} {n}'
              for code, n in sorted(requests.items())]
    lines.append("# TYPE bi_runs gauge")
    lines += [f'bi_runs{{status="{status}"}} {n}' for status, n in db.execute(
        select(Run.status, func.count(Run.id)).group_by(Run.status))]
    return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")
