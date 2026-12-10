"""Vercel entrypoint for the ``api`` service (vercel.json): the dashboard FastAPI app as a module-level ``app``.

Locally the app is still started with ``python -m src.dashboard``.  All routes already live under ``/api``,
and Vercel passes the original request path through, so no prefix handling is needed here.
"""

from src.dashboard.app import create_app

app = create_app()
