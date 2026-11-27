"""
JWT + sesiones registradas en la base de datos.

Piezas:
  - crear_sesion()          crea la fila de Sesion y emite access + refresh (con el campo 'sid')
  - validar_access()        valida firma, vencimiento, tipo y que la Sesion siga activa
  - renovar_access()        usa el refresh token para entregar un access nuevo
  - sesion_desde_cookies()  lo mismo para la web: lee las cookies, renueva el access si venció
  - SesionJWTAuthentication autenticación de la API (encabezado Authorization: Bearer <access>)

Los tokens se generan con djangorestframework-simplejwt; las validaciones se hacen aquí para
poder distinguir token ausente, inválido, vencido, de tipo incorrecto o de sesión revocada.
"""
from datetime import datetime, timezone as dt_timezone

import jwt
from django.conf import settings
from django.utils import timezone
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Sesion

COOKIE_ACCESS = 'flowery_access'
COOKIE_REFRESH = 'flowery_refresh'

MENSAJES = {
    'token_ausente': 'Falta el access token. Envíalo en el encabezado Authorization: Bearer <access>.',
    'token_invalido': 'Token inválido. Inicia sesión nuevamente en /api/token/.',
    'token_vencido': 'El token venció. Si es un access token, renuévalo en /api/token/refresh/ con tu refresh token.',
    'token_tipo_incorrecto': 'Tipo de token incorrecto (no uses el refresh token como access token, ni al revés).',
    'sesion_invalida': 'La sesión de este token no existe.',
    'sesion_revocada': 'La sesión fue cerrada o revocada. Inicia sesión nuevamente.',
    'sesion_expirada': 'La sesión expiró. Inicia sesión nuevamente.',
    'usuario_inactivo': 'La cuenta está desactivada.',
    'formato_invalido': 'Formato de encabezado inválido. Usa: Authorization: Bearer <access>.',
}


class ErrorJWT(AuthenticationFailed):
    """Error de autenticación con un código para saber exactamente qué falló."""

    def __init__(self, codigo):
        self.codigo = codigo
        self.mensaje = MENSAJES[codigo]
        super().__init__(self.mensaje)


# ---------------------------------------------------------------------------
# Emisión de tokens
# ---------------------------------------------------------------------------
def _ip(request):
    return request.META.get('REMOTE_ADDR') or None


def emitir_tokens(sesion):
    """Genera access y refresh para la sesión y guarda sus identificadores (jti)."""
    refresh = RefreshToken.for_user(sesion.usuario)
    refresh['sid'] = str(sesion.sid)
    access = refresh.access_token                      # hereda el claim 'sid'
    sesion.refresh_jti = refresh['jti']
    sesion.access_jti = access['jti']
    sesion.expira = datetime.fromtimestamp(refresh['exp'], tz=dt_timezone.utc)
    sesion.save(update_fields=['refresh_jti', 'access_jti', 'expira'])
    return str(access), str(refresh)


def crear_sesion(usuario, request, origen):
    """Crea la Sesion en la base de datos y devuelve (sesion, access, refresh)."""
    sesion = Sesion.objects.create(
        usuario=usuario,
        origen=origen,
        ip=_ip(request),
        navegador=(request.META.get('HTTP_USER_AGENT') or '')[:200],
        expira=timezone.now() + api_settings.REFRESH_TOKEN_LIFETIME,
        ultimo_acceso=timezone.now(),
    )
    access, refresh = emitir_tokens(sesion)
    return sesion, access, refresh


# ---------------------------------------------------------------------------
# Validación
# ---------------------------------------------------------------------------
def _decodificar(crudo, tipo_esperado):
    if not crudo:
        raise ErrorJWT('token_ausente')
    try:
        datos = jwt.decode(
            crudo, api_settings.SIGNING_KEY, algorithms=[api_settings.ALGORITHM],
            options={'require': ['exp', 'jti']},
        )
    except jwt.ExpiredSignatureError:
        raise ErrorJWT('token_vencido')
    except jwt.InvalidTokenError:
        raise ErrorJWT('token_invalido')
    if datos.get('token_type') != tipo_esperado:
        raise ErrorJWT('token_tipo_incorrecto')
    return datos


def _sesion_activa(datos):
    """Busca la Sesion del token y comprueba que siga vigente."""
    try:
        sesion = Sesion.objects.select_related('usuario').filter(sid=datos.get('sid')).first()
    except (ValueError, TypeError):
        sesion = None
    if sesion is None:
        raise ErrorJWT('sesion_invalida')
    if sesion.revocada:
        raise ErrorJWT('sesion_revocada')
    if sesion.expira <= timezone.now():
        raise ErrorJWT('sesion_expirada')
    if not sesion.usuario.is_active:
        raise ErrorJWT('usuario_inactivo')
    return sesion


def _marcar_uso(sesion):
    ahora = timezone.now()
    if not sesion.ultimo_acceso or (ahora - sesion.ultimo_acceso).total_seconds() > 60:
        sesion.ultimo_acceso = ahora
        sesion.save(update_fields=['ultimo_acceso'])


def validar_access(crudo):
    """Devuelve la Sesion si el access token es válido. Si no, lanza ErrorJWT."""
    datos = _decodificar(crudo, 'access')
    sesion = _sesion_activa(datos)
    _marcar_uso(sesion)
    return sesion


def validar_cualquiera(crudo):
    """Valida un token de cualquier tipo (para /api/token/verify/). Devuelve (tipo, datos, sesion)."""
    for tipo in ('access', 'refresh'):
        try:
            datos = _decodificar(crudo, tipo)
        except ErrorJWT as e:
            if e.codigo != 'token_tipo_incorrecto':
                raise
            continue
        return tipo, datos, _sesion_activa(datos)
    raise ErrorJWT('token_tipo_incorrecto')


def renovar_access(refresh_crudo):
    """Con un refresh token válido entrega un access nuevo. Devuelve (sesion, access)."""
    datos = _decodificar(refresh_crudo, 'refresh')
    sesion = _sesion_activa(datos)
    if sesion.refresh_jti != datos['jti']:
        raise ErrorJWT('token_invalido')              # no es el refresh que se entregó para esta sesión
    refresh = RefreshToken(refresh_crudo)
    access = refresh.access_token
    sesion.access_jti = access['jti']
    sesion.save(update_fields=['access_jti'])
    _marcar_uso(sesion)
    return sesion, str(access)


# ---------------------------------------------------------------------------
# API: Authorization: Bearer <access>
# ---------------------------------------------------------------------------
class SesionJWTAuthentication(BaseAuthentication):
    keyword = 'Bearer'

    def authenticate(self, request):
        partes = get_authorization_header(request).split()
        if not partes:
            return None                                # sin encabezado: la API responde 401 (token_ausente)
        if partes[0].lower() != b'bearer' or len(partes) != 2:
            raise ErrorJWT('formato_invalido')
        sesion = validar_access(partes[1].decode('utf-8', errors='ignore'))
        return sesion.usuario, sesion                  # request.user y request.auth (la Sesion)

    def authenticate_header(self, request):
        return 'Bearer realm="api"'


# ---------------------------------------------------------------------------
# WEB: cookies persistentes (HttpOnly)
# ---------------------------------------------------------------------------
def _segundos(delta):
    return max(int(delta.total_seconds()), 0)


def poner_cookies(response, access, refresh, sesion):
    """
    Cookies persistentes: siguen ahí aunque se cierre la pestaña o el navegador.
      - access:  vive lo que dura el access token (corto)
      - refresh: vive lo que dura la sesión
    HttpOnly: JavaScript no puede leerlas.
    """
    comunes = dict(httponly=True, samesite='Lax', secure=getattr(settings, 'COOKIE_SECURE', False), path='/')
    response.set_cookie(COOKIE_ACCESS, access, max_age=_segundos(api_settings.ACCESS_TOKEN_LIFETIME), **comunes)
    response.set_cookie(COOKIE_REFRESH, refresh, max_age=_segundos(sesion.expira - timezone.now()), **comunes)


def poner_solo_access(response, access):
    response.set_cookie(
        COOKIE_ACCESS, access, max_age=_segundos(api_settings.ACCESS_TOKEN_LIFETIME),
        httponly=True, samesite='Lax', secure=getattr(settings, 'COOKIE_SECURE', False), path='/',
    )


def borrar_cookies(response):
    response.delete_cookie(COOKIE_ACCESS, path='/')
    response.delete_cookie(COOKIE_REFRESH, path='/')


def sesion_desde_cookies(request):
    """
    Devuelve la Sesion válida del navegador, o None.
    Si el access venció (o la cookie ya expiró) pero hay un refresh válido, renueva el access solo.
    Deja en la request el motivo del fallo y las cookies que el middleware debe actualizar.
    """
    if hasattr(request, '_sesion_web'):
        return request._sesion_web

    access = request.COOKIES.get(COOKIE_ACCESS)
    refresh = request.COOKIES.get(COOKIE_REFRESH)
    sesion = None
    request._motivo_sesion = 'sin_sesion'

    if access or refresh:
        try:
            if not access:
                raise ErrorJWT('token_vencido')
            sesion = validar_access(access)
        except ErrorJWT as e:
            if e.codigo in ('token_vencido', 'token_ausente') and refresh:
                try:
                    sesion, nuevo_access = renovar_access(refresh)
                    request._access_nuevo = nuevo_access          # el middleware lo guarda en la cookie
                except ErrorJWT as e2:
                    request._motivo_sesion = e2.codigo
            else:
                request._motivo_sesion = e.codigo
        if sesion is None:
            request._borrar_cookies = True                        # cookies viejas o inválidas: se limpian

    request._sesion_web = sesion
    return sesion
