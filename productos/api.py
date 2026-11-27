"""
API REST de la florería (Django REST Framework + JWT).

Autenticación (JWT):
    POST   /api/token/            usuario + contraseña  -> access token + refresh token (público)
    POST   /api/token/refresh/    refresh token         -> access token nuevo (público)
    POST   /api/token/verify/     token                 -> indica si es válido (público)
    POST   /api/logout/           revoca la sesión del access token (requiere access token)
    GET    /api/mi-cuenta/        datos del dueño del token (cualquier usuario con access token)

Productos (solo administradores):
    GET    /api/productos/          lista productos
    POST   /api/productos/          crea un producto
    GET    /api/productos/<id>/     consulta un producto
    PUT    /api/productos/<id>/     actualiza un producto
    DELETE /api/productos/<id>/     elimina un producto

El access token se envía en cada petición protegida con el encabezado:
    Authorization: Bearer <access>
"""
from django.contrib.auth import authenticate
from drf_spectacular.utils import OpenApiExample, extend_schema
from rest_framework import status
from rest_framework.exceptions import (
    AuthenticationFailed, MethodNotAllowed, NotAuthenticated, ParseError, PermissionDenied,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView, exception_handler
from rest_framework_simplejwt.settings import api_settings

from .autenticacion import (
    MENSAJES, ErrorJWT, crear_sesion, renovar_access, validar_cualquiera,
)
from .documentacion import (
    AccessSerializer, ErrorSerializer, ErrorValidacionSerializer, MensajeSerializer,
    MiCuentaSerializer, ProductoEntradaSerializer, ProductoRespuestaSerializer,
    ProductoSalidaSerializer, RefreshSolicitudSerializer, TokenParSerializer,
    TokenSolicitudSerializer, VerificarRespuestaSerializer, VerificarSolicitudSerializer,
)
from .forms import ProductoForm
from .models import Producto


# ---------------------------------------------------------------------------
# Errores en español (token ausente, inválido, vencido, sin permiso, etc.)
# ---------------------------------------------------------------------------
def manejar_errores(exc, context):
    respuesta = exception_handler(exc, context)
    if respuesta is None:
        return None

    if isinstance(exc, ErrorJWT):
        respuesta.data = {'error': exc.mensaje, 'codigo': exc.codigo}
    elif isinstance(exc, NotAuthenticated):
        respuesta.data = {'error': MENSAJES['token_ausente'], 'codigo': 'token_ausente'}
    elif isinstance(exc, AuthenticationFailed):
        respuesta.data = {'error': MENSAJES['token_invalido'], 'codigo': 'token_invalido'}
    elif isinstance(exc, PermissionDenied):
        respuesta.data = {'error': 'No tienes permiso para usar este recurso (solo administradores).',
                          'codigo': 'sin_permiso'}
    elif isinstance(exc, ParseError):
        respuesta.data = {'error': 'El cuerpo de la solicitud no es un JSON válido.'}
    elif isinstance(exc, MethodNotAllowed):
        respuesta.data = {'error': 'Método no permitido en este endpoint.'}
    elif respuesta.status_code == status.HTTP_404_NOT_FOUND:
        respuesta.data = {'error': 'El recurso solicitado no existe.'}
    return respuesta


# ---------------------------------------------------------------------------
# Ayudas
# ---------------------------------------------------------------------------
def producto_a_dict(producto, request):
    return {
        'id': producto.id,
        'nombre': producto.nombre,
        'descripcion': producto.descripcion,
        'tipo_flor': producto.tipo_flor,
        'precio': float(producto.precio),
        'stock': producto.stock,
        'imagen': request.build_absolute_uri(producto.imagen.url) if producto.imagen else None,
        'disponible': producto.disponible,
        'creado': producto.creado.isoformat(),
    }


def error_respuesta(mensaje, estado, **extra):
    return Response({'error': mensaje, **extra}, status=estado)


def no_existe(producto_id):
    return error_respuesta(f'No existe un producto con ID {producto_id}.', status.HTTP_404_NOT_FOUND)


def errores_del_form(form):
    return {campo: [str(e) for e in lista] for campo, lista in form.errors.items()}


def obtener_datos(request):
    """Devuelve una copia editable de los datos recibidos, o None si no es un objeto JSON."""
    if not isinstance(request.data, dict):
        return None
    return request.data.copy()


BOOLEANOS = (True, False, 'true', 'false', 'True', 'False')


def validar_json(datos):
    """Valida el tipo de 'disponible' (el resto lo valida ProductoForm)."""
    valor = datos.get('disponible')
    if 'disponible' in datos and valor not in BOOLEANOS:
        return {'disponible': ['Debe ser true o false.']}
    return {}


def _segundos_restantes(sesion):
    from django.utils import timezone
    return max(int((sesion.expira - timezone.now()).total_seconds()), 0)


ERR_401 = ErrorSerializer
RESP_AUTH = {
    401: OpenApiExample(
        'Token ausente, inválido, vencido o sesión revocada', value={'error': MENSAJES['token_vencido'], 'codigo': 'token_vencido'},
        response_only=True, status_codes=['401']),
}


# ---------------------------------------------------------------------------
# JWT: obtener, renovar, verificar y cerrar sesión
# ---------------------------------------------------------------------------
class TokenObtenerApiView(APIView):
    authentication_classes = []        # el login no exige token
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Autenticación'], summary='Iniciar sesión: obtener access y refresh token',
        description='Valida usuario y contraseña, **registra la sesión en la base de datos** y entrega un '
                    '*access token* (corto, para autorizar solicitudes) y un *refresh token* (largo, para renovar el access).',
        request=TokenSolicitudSerializer,
        responses={200: TokenParSerializer, 400: ErrorSerializer, 401: ErrorSerializer},
        examples=[
            OpenApiExample('Solicitud', value={'username': 'admin', 'password': 'tu_clave'}, request_only=True),
            OpenApiExample('Usuario o contraseña incorrectos', value={'error': 'Usuario o contraseña incorrectos.'},
                           response_only=True, status_codes=['401']),
        ],
    )
    def post(self, request):
        if not isinstance(request.data, dict):
            return error_respuesta('Envía un objeto JSON con username y password.', 400)

        username = str(request.data.get('username', '')).strip()
        password = request.data.get('password', '')
        if not username or not password:
            return error_respuesta('Debes ingresar usuario y contraseña.', 400)

        usuario = authenticate(username=username, password=password)
        if usuario is None:
            return error_respuesta('Usuario o contraseña incorrectos.', 401)

        sesion, access, refresh = crear_sesion(usuario, request, 'api')
        return Response({
            'access': access,
            'refresh': refresh,
            'tipo': 'Bearer',
            'access_expira_en': int(api_settings.ACCESS_TOKEN_LIFETIME.total_seconds()),
            'refresh_expira_en': _segundos_restantes(sesion),
            'usuario': usuario.username,
            'es_admin': usuario.is_staff,
        })


class TokenRefrescarApiView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Autenticación'], summary='Renovar el access token con el refresh token',
        description='Cuando el access token vence, se envía el refresh token y se recibe un access token nuevo. '
                    'Falla si el refresh token es inválido, venció o la sesión fue revocada.',
        request=RefreshSolicitudSerializer,
        responses={200: AccessSerializer, 400: ErrorSerializer, 401: ErrorSerializer},
    )
    def post(self, request):
        if not isinstance(request.data, dict) or not request.data.get('refresh'):
            return error_respuesta('Debes enviar el refresh token en el campo refresh.', 400)
        try:
            sesion, access = renovar_access(str(request.data['refresh']))
        except ErrorJWT as e:
            return error_respuesta(e.mensaje, 401, codigo=e.codigo)
        return Response({
            'access': access,
            'access_expira_en': int(api_settings.ACCESS_TOKEN_LIFETIME.total_seconds()),
        })


class TokenVerificarApiView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        tags=['Autenticación'], summary='Verificar si un token es válido',
        description='Comprueba firma, vencimiento, tipo y que la sesión siga activa (no revocada ni expirada).',
        request=VerificarSolicitudSerializer,
        responses={200: VerificarRespuestaSerializer, 400: ErrorSerializer, 401: ErrorSerializer},
    )
    def post(self, request):
        if not isinstance(request.data, dict) or not request.data.get('token'):
            return error_respuesta('Debes enviar el token en el campo token.', 400)
        try:
            tipo, datos, sesion = validar_cualquiera(str(request.data['token']))
        except ErrorJWT as e:
            return error_respuesta(e.mensaje, 401, codigo=e.codigo)
        from datetime import datetime, timezone as tz
        return Response({
            'valido': True,
            'tipo': tipo,
            'usuario': sesion.usuario.username,
            'expira': datetime.fromtimestamp(datos['exp'], tz=tz.utc).isoformat(),
        })


class LogoutApiView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=['Autenticación'], summary='Cerrar sesión (revocar)',
        description='Revoca la sesión del access token enviado. Desde ese momento el access y el refresh '
                    'de esa sesión dejan de servir.',
        request=None,
        responses={200: MensajeSerializer, 401: ErrorSerializer},
    )
    def post(self, request):
        request.auth.revocar('logout_api')
        return Response({'mensaje': 'Sesión revocada. El access y el refresh token ya no sirven.'})


class MiCuentaApiView(APIView):
    permission_classes = [IsAuthenticated]          # administradores y clientes

    @extend_schema(
        tags=['Cuenta'], summary='Datos de la cuenta dueña del access token',
        responses={200: MiCuentaSerializer, 401: ErrorSerializer},
    )
    def get(self, request):
        usuario = request.user
        datos = {
            'usuario': usuario.username,
            'nombre': usuario.first_name,
            'apellido': usuario.last_name,
            'correo': usuario.email,
            'es_admin': usuario.is_staff,
        }
        cliente = getattr(usuario, 'cliente', None)
        if cliente is not None:
            datos.update({
                'telefono': cliente.telefono,
                'direccion': cliente.direccion,
                'comuna': cliente.comuna,
                'tarjeta': cliente.tarjeta_enmascarada,
            })
        return Response(datos)


# ---------------------------------------------------------------------------
# Productos: GET (lista) y POST
# ---------------------------------------------------------------------------
class ProductosApiView(APIView):

    @extend_schema(
        tags=['Productos'], summary='Listar productos',
        responses={200: ProductoSalidaSerializer(many=True), 401: ErrorSerializer, 403: ErrorSerializer},
    )
    def get(self, request):
        productos = Producto.objects.all().order_by('id')
        return Response([producto_a_dict(p, request) for p in productos])

    @extend_schema(
        tags=['Productos'], summary='Crear un producto',
        description='Valida los datos con las mismas reglas del formulario web. Si son válidos, '
                    'el producto se guarda en MySQL.',
        request=ProductoEntradaSerializer,
        responses={201: ProductoRespuestaSerializer, 400: ErrorValidacionSerializer,
                   401: ErrorSerializer, 403: ErrorSerializer},
        examples=[OpenApiExample('Solicitud', value={'nombre': 'Rosas rojas', 'tipo_flor': 'Rosa',
                                                     'precio': 15000, 'stock': 10}, request_only=True)],
    )
    def post(self, request):
        datos = obtener_datos(request)
        if datos is None:
            return error_respuesta('Envía un objeto JSON con los datos del producto.', 400)

        errores = validar_json(datos)
        datos.setdefault('disponible', True)       # por defecto, disponible
        form = ProductoForm(datos, request.FILES)
        if errores or not form.is_valid():
            return error_respuesta('Datos inválidos.', 400,
                                   errores={**errores_del_form(form), **errores})

        producto = form.save()
        return Response(
            {'mensaje': 'Producto creado correctamente.',
             'producto': producto_a_dict(producto, request)},
            status=status.HTTP_201_CREATED,
        )


# ---------------------------------------------------------------------------
# Producto por ID: GET, PUT y DELETE
# ---------------------------------------------------------------------------
class ProductoDetalleApiView(APIView):

    @extend_schema(
        tags=['Productos'], summary='Consultar un producto por ID',
        responses={200: ProductoSalidaSerializer, 401: ErrorSerializer, 403: ErrorSerializer, 404: ErrorSerializer},
    )
    def get(self, request, producto_id):
        producto = Producto.objects.filter(pk=producto_id).first()
        if producto is None:
            return no_existe(producto_id)
        return Response(producto_a_dict(producto, request))

    @extend_schema(
        tags=['Productos'], summary='Actualizar un producto por ID',
        description='Reemplaza los datos del producto (nombre, precio y stock son obligatorios). '
                    'Si no se envía `disponible`, se conserva el valor actual.',
        request=ProductoEntradaSerializer,
        responses={200: ProductoRespuestaSerializer, 400: ErrorValidacionSerializer,
                   401: ErrorSerializer, 403: ErrorSerializer, 404: ErrorSerializer},
    )
    def put(self, request, producto_id):
        producto = Producto.objects.filter(pk=producto_id).first()
        if producto is None:
            return no_existe(producto_id)

        datos = obtener_datos(request)
        if datos is None:
            return error_respuesta('Envía un objeto JSON con los datos del producto.', 400)

        errores = validar_json(datos)
        datos.setdefault('disponible', producto.disponible)   # si no viene, se conserva
        form = ProductoForm(datos, request.FILES, instance=producto)
        if errores or not form.is_valid():
            return error_respuesta('Datos inválidos.', 400,
                                   errores={**errores_del_form(form), **errores})

        producto = form.save()
        return Response({'mensaje': 'Producto actualizado correctamente.',
                         'producto': producto_a_dict(producto, request)})

    @extend_schema(
        tags=['Productos'], summary='Eliminar un producto por ID',
        description='Elimina el producto de MySQL y su imagen del disco.',
        responses={204: None, 401: ErrorSerializer, 403: ErrorSerializer, 404: ErrorSerializer},
    )
    def delete(self, request, producto_id):
        producto = Producto.objects.filter(pk=producto_id).first()
        if producto is None:
            return no_existe(producto_id)
        producto.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
