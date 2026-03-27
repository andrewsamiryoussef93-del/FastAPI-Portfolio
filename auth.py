import logging
import os
import secrets
from functools import wraps

from fastapi import Request
from fastapi.responses import RedirectResponse

log = logging.getLogger(__name__)

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "changeme")


def check_credentials(username: str, password: str) -> bool:
    """Controleert of de inloggegevens kloppen (timing-safe)."""
    u_ok = secrets.compare_digest(
        username.encode("utf-8"), ADMIN_USERNAME.encode("utf-8")
    )
    p_ok = secrets.compare_digest(
        password.encode("utf-8"), ADMIN_PASSWORD.encode("utf-8")
    )
    ok = u_ok and p_ok
    if not ok:
        log.warning("Mislukte admin-loginpoging (username=%s)", username)
    return ok


def is_logged_in(request: Request) -> bool:
    """Controleert of de gebruiker is ingelogd via de sessie."""
    return request.session.get("admin_logged_in") is True


def require_login(func):
    """Decorator die een route beveiligt. Redirect naar /admin/login als niet ingelogd."""
    @wraps(func)
    async def wrapper(*args, **kwargs):
        # Haal het request-object op uit de kwargs
        request = kwargs.get("request")
        if not request or not is_logged_in(request):
            path = getattr(request, "url", None)
            path_s = path.path if path else "?"
            log.debug("Beveiligde admin-route zonder geldige sessie: %s", path_s)
            return RedirectResponse(url="/admin/login", status_code=302)
        return await func(*args, **kwargs)
    return wrapper
