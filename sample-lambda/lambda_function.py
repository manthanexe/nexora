from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any


def lambda_handler(event: Any, context: Any) -> dict[str, Any]:
    """Sample AWS Lambda handler deployed via Nexora Jenkins pipeline."""
    safe_event = event if isinstance(event, dict) else {"raw_event": str(event)}
    request_id = getattr(context, "aws_request_id", "local-test") if context else "local-test"

    body = {
        "service": os.getenv("APP_NAME", "nexora-demo-function"),
        "status": "ok",
        "version": os.getenv("APP_VERSION", "0.1.0-dev"),
        "environment": os.getenv("DEPLOY_ENV", "lambda"),
        "received_keys": sorted(str(k) for k in safe_event.keys()),
        "request_id": request_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }
