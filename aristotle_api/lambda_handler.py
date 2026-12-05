"""AWS Lambda entry (SAM). Uses Mangum to adapt the FastAPI app.

ARISTOTLE_MODE still defaults to mock. Live submit uses the same gates as the
local server. Run records go to DynamoDB when ARISTOTLE_RUNS_TABLE is set.
This module does not read or log API key values.
"""

from __future__ import annotations

from mangum import Mangum

from .main import create_app

app = create_app()
handler = Mangum(app, lifespan="auto")
