from functools import wraps
from urllib.parse import quote

from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse

from .autenticacion import sesion_desde_cookies

AVISOS = {
    'sesion_revocada': 'Tu sesión fue cerrada o revocada. Inicia sesión nuevamente.',
    'sesion_expirada': 'Tu sesión expiró. Inicia sesión nuevamente.',
}


def sesion_requerida(vista=None, *, login_url='login_pagina', solo_admin=False):
    """
    Decorador personalizado que protege las vistas HTML.

    Antes de dejar pasar a la vista comprueba que exista una sesión válida (cookies JWT +
    fila activa en la tabla Sesion: no revocada ni vencida). Si no existe, impide el acceso
    directo y redirige al login, recordando la página pedida (parámetro next).

      @sesion_requerida                                  -> cualquier usuario con sesión
      @sesion_requerida(login_url='login_cliente')       -> redirige al login de clientes
      @sesion_requerida(solo_admin=True)                 -> solo administradores (is_staff)
    """
    def decorador(vista):
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            sesion = sesion_desde_cookies(request)

            if sesion is None:
                motivo = getattr(request, '_motivo_sesion', 'sin_sesion')
                if motivo in AVISOS:
                    messages.warning(request, AVISOS[motivo])
                else:
                    messages.info(request, 'Debes iniciar sesión para continuar.')
                return redirect(f"{reverse(login_url)}?next={quote(request.get_full_path())}")

            request.sesion = sesion
            request.user = sesion.usuario

            if solo_admin and not sesion.usuario.is_staff:
                messages.error(request, 'No tienes permiso para entrar al panel de administración.')
                return redirect('inicio')
            return vista(request, *args, **kwargs)
        return envoltura

    return decorador(vista) if callable(vista) else decorador
