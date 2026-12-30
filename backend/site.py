"""Same-origin web client. The page receives only the environment label."""
from pathlib import Path

from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .main import create_app

ROOT = Path(__file__).resolve().parents[1]


def attach_site(app, *, demo_mode=False):
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )
    app.mount("/assets", StaticFiles(directory=ROOT / "frontend"), name="assets")

    @app.get("/", include_in_schema=False)
    def home():
        template = (ROOT / "frontend/index.html").read_text("utf8")
        return HTMLResponse(
            template.replace("__SITE_KIND__", "demo" if demo_mode else "project"),
            headers={
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": (
                    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                    "img-src 'self' data:; object-src 'none'; base-uri 'none'; "
                    "form-action 'none'; frame-ancestors 'none'"
                ),
            },
        )

    @app.get("/relations", include_in_schema=False)
    def diagram():
        return FileResponse(ROOT / "design/database.html")

    return app


app = attach_site(create_app())
