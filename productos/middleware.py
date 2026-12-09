from django.contrib.auth.models import AnonymousUser
from django.utils.functional import SimpleLazyObject

from .autenticacion import borrar_cookies, poner_solo_access, sesion_desde_cookies


class SesionWebMiddleware:
    """
    Pone en request.user al usuario de la sesión JWT (cookies), para que las plantillas
    puedan usar {{ user }} en todas las páginas. Guarda las cookies renovadas o las borra.
    No toca /admin/ (el administrador de Django usa su propio sistema) ni /api/ (usa Bearer).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        usa_cookies = not request.path.startswith(('/admin/', '/api/'))
        if usa_cookies:
            def usuario():
                sesion = sesion_desde_cookies(request)
                return sesion.usuario if sesion else AnonymousUser()
            request.user = SimpleLazyObject(usuario)

        response = self.get_response(request)

        if usa_cookies:
            if getattr(request, '_borrar_cookies', False):
                borrar_cookies(response)
            elif getattr(request, '_access_nuevo', None):
                poner_solo_access(response, request._access_nuevo)
        return response
