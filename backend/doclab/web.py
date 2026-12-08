from pathlib import PurePosixPath

from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles


class WebApp(StaticFiles):
    """Serve the built SPA while keeping API and asset misses as 404s."""

    async def get_response(self, path, scope):
        try:
            response = await super().get_response(path, scope)
        except HTTPException as error:
            route = PurePosixPath(path)
            if error.status_code != 404 or (route.parts and route.parts[0] in ("api", "assets", "pdfjs")) or route.suffix:
                raise
            response = await super().get_response("index.html", scope)
        asset = PurePosixPath(path).parts[:1] == ("assets",)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if asset else "no-cache"
        return response
