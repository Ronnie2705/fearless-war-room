from fastapi.middleware.cors import CORSMiddleware

from api.main import app


def test_cors_allows_the_local_vite_frontend():
    cors = next(
        middleware
        for middleware in app.user_middleware
        if middleware.cls is CORSMiddleware
    )

    assert cors.kwargs["allow_origins"] == ["http://localhost:5173"]
    assert "GET" in cors.kwargs["allow_methods"]
    assert "POST" in cors.kwargs["allow_methods"]