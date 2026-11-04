"""
API REST de la florería (Django REST Framework + token).

Endpoints:
    POST   /api/login/              -> entrega el token (público)
    POST   /api/logout/             -> elimina el token (requiere token)
    GET    /api/productos/          -> lista productos
    POST   /api/productos/          -> crea un producto
    GET    /api/productos/<id>/     -> consulta un producto
    PUT    /api/productos/<id>/     -> actualiza un producto
    DELETE /api/productos/<id>/     -> elimina un producto

El token se envía en cada petición protegida con el encabezado:
    Authorization: Token <token>
"""
from django.contrib.auth import authenticate
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import (
    AuthenticationFailed, MethodNotAllowed, NotAuthenticated, ParseError, PermissionDenied,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView, exception_handler

from .forms import ProductoForm
from .models import Producto


# ---------------------------------------------------------------------------
# Errores en español (token ausente, token inválido, JSON malo, etc.)
# ---------------------------------------------------------------------------
def manejar_errores(exc, context):
    respuesta = exception_handler(exc, context)
    if respuesta is None:
        return None

    if isinstance(exc, NotAuthenticated):
        respuesta.data = {
            'error': 'Falta el token. Envíalo en el encabezado '
                     'Authorization: Token <tu_token>.'
        }
    elif isinstance(exc, AuthenticationFailed):
        respuesta.data = {
            'error': 'Token inválido. Inicia sesión nuevamente para obtener uno nuevo.'
        }
    elif isinstance(exc, PermissionDenied):
        respuesta.data = {'error': 'No tienes permiso para usar la API (solo administradores).'}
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


def error_respuesta(mensaje, codigo, **extra):
    return Response({'error': mensaje, **extra}, status=codigo)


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


# ---------------------------------------------------------------------------
# Login / logout con token
# ---------------------------------------------------------------------------
class LoginApiView(APIView):
    """Para clientes de la API (Postman, curl, otras apps): recibe usuario y contraseña y entrega el token."""
    authentication_classes = []        # el login no exige token
    permission_classes = [AllowAny]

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

        if not usuario.is_staff:
            return error_respuesta('Solo los administradores pueden usar la API.', 403)

        # El token se crea una sola vez y queda guardado en la base de datos (tabla authtoken_token)
        token, _ = Token.objects.get_or_create(user=usuario)
        return Response({
            'mensaje': 'Inicio de sesión correcto.',
            'usuario': usuario.username,
            'token': token.key,
        })


class LogoutApiView(APIView):
    """Elimina el token del usuario (queda inválido)."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        request.auth.delete()
        return Response({'mensaje': 'Sesión cerrada. El token fue eliminado.'})


# ---------------------------------------------------------------------------
# Productos: GET (lista) y POST
# ---------------------------------------------------------------------------
class ProductosApiView(APIView):

    def get(self, request):
        productos = Producto.objects.all().order_by('id')
        return Response([producto_a_dict(p, request) for p in productos])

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

    def get(self, request, producto_id):
        producto = Producto.objects.filter(pk=producto_id).first()
        if producto is None:
            return no_existe(producto_id)
        return Response(producto_a_dict(producto, request))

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

    def delete(self, request, producto_id):
        producto = Producto.objects.filter(pk=producto_id).first()
        if producto is None:
            return no_existe(producto_id)
        producto.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
