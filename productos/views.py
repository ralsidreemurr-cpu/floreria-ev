from django.contrib import messages
from django.contrib.auth import authenticate
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from .autenticacion import borrar_cookies, crear_sesion, poner_cookies, sesion_desde_cookies
from .decoradores import sesion_requerida
from .forms import CompraForm, PerfilForm, ProductoForm, RegistroForm, TarjetaForm
from .models import Cliente, Producto, Sesion


def inicio(request):
    productos = Producto.objects.filter(disponible=True)
    return render(request, 'productos/inicio.html', {'productos': productos})


@sesion_requerida(solo_admin=True)
def panel_admin(request):
    productos = Producto.objects.all().order_by('-creado')
    return render(request, 'productos/panel_admin.html', {'productos': productos})


@sesion_requerida(solo_admin=True)
def crear_producto(request):
    if request.method == 'POST':
        form = ProductoForm(request.POST, request.FILES)
        if form.is_valid():
            producto = form.save()
            messages.success(request, f'Producto "{producto.nombre}" creado correctamente.')
            return redirect('panel_admin')
    else:
        form = ProductoForm(initial={'disponible': True})

    return render(request, 'productos/crear_producto.html', {'form': form})


@sesion_requerida(solo_admin=True)
def editar_producto(request, producto_id):
    producto = get_object_or_404(Producto, id=producto_id)

    if request.method == 'POST':
        form = ProductoForm(request.POST, request.FILES, instance=producto)
        if form.is_valid():
            producto = form.save()
            messages.success(request, f'Producto "{producto.nombre}" actualizado correctamente.')
            return redirect('panel_admin')
    else:
        form = ProductoForm(instance=producto)

    return render(request, 'productos/editar_producto.html', {'form': form, 'producto': producto})


@sesion_requerida(solo_admin=True)
def eliminar_producto(request, producto_id):
    producto = get_object_or_404(Producto, id=producto_id)

    if request.method == 'POST':
        nombre = producto.nombre
        producto.delete()
        messages.success(request, f'Producto "{nombre}" eliminado.')
        return redirect('panel_admin')

    return render(request, 'productos/eliminar_producto.html', {'producto': producto})

@sesion_requerida(login_url='login_cliente')
def comprar_producto(request, producto_id):
    if request.method != 'POST':
        return redirect('inicio')
    if request.user.is_staff:
        messages.error(request, 'Los administradores no pueden comprar. Entra con una cuenta de cliente.')
        return redirect('inicio')
    with transaction.atomic():
        producto = get_object_or_404(
            Producto.objects.select_for_update(),
            id=producto_id,
            disponible=True
        )
        form = CompraForm(request.POST, producto=producto)
        if form.is_valid():
            cantidad = form.cleaned_data['cantidad']
            if cantidad > 90:
                messages.error(
                    request,
                    'No puedes comprar más de 90 unidades por orden.'
                )
                return redirect('inicio')
            if cantidad > producto.stock:
                messages.error(
                    request,
                    f'No hay suficiente stock. Solo quedan {producto.stock} unidades.'
                )
                return redirect('inicio')
            producto.stock -= cantidad
            producto.save(update_fields=['stock'])
            total = f'{producto.precio * cantidad:,.0f}'.replace(',', '.')
            cliente, _ = Cliente.objects.get_or_create(usuario=request.user)
            despacho = f' Despacho a: {cliente.direccion}, {cliente.comuna}.' if cliente.direccion else ''
            messages.success(
                request,
                f'Compra realizada: {cantidad} x {producto.nombre} (total ${total}).{despacho}'
            )
        else:
            for error in form.errors['cantidad']:
                messages.error(request, error)

    return redirect('inicio')


def _siguiente_seguro(request):
    """"next": página a la que quería entrar antes de que le pidiéramos iniciar sesión."""
    siguiente = request.POST.get('next') or request.GET.get('next', '')
    if not url_has_allowed_host_and_scheme(siguiente, allowed_hosts={request.get_host()}):
        return ''
    return siguiente


def _procesar_login(request, plantilla, para_admin, destino_por_defecto):
    """
    Login compartido por dos entradas SEPARADAS:
      - /login/          -> solo administradores (panel y API)
      - /cliente/login/  -> solo clientes (comprar y Mi cuenta)
    Una cuenta no puede entrar por la puerta que no le corresponde.
    """
    siguiente = _siguiente_seguro(request)
    error = ''
    username = ''

    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        if not username or not password:
            error = 'Debes ingresar usuario y contraseña.'
        else:
            usuario = authenticate(request, username=username, password=password)
            if usuario is None:
                error = 'Usuario o contraseña incorrectos.'
            elif para_admin and not usuario.is_staff:
                error = 'Esta entrada es solo para administradores. Si eres cliente, usa el acceso de clientes.'
            elif not para_admin and usuario.is_staff:
                error = 'Las cuentas de administrador entran por el acceso de administrador.'
            else:
                # Se registra la sesión en la BD y se entregan access + refresh en cookies persistentes
                sesion, access, refresh = crear_sesion(usuario, request, 'web')
                respuesta = redirect(siguiente or destino_por_defecto)
                poner_cookies(respuesta, access, refresh, sesion)
                return respuesta

    return render(request, plantilla, {'siguiente': siguiente, 'error': error, 'username': username})


def login_pagina(request):
    """Acceso de ADMINISTRADORES (el botón Admin de la tienda)."""
    if request.user.is_authenticated and request.user.is_staff:
        return redirect('panel_admin')
    return _procesar_login(request, 'productos/login.html', True, 'panel_admin')


def login_cliente(request):
    """Acceso de CLIENTES (para comprar)."""
    if request.user.is_authenticated and not request.user.is_staff:
        return redirect('inicio')
    return _procesar_login(request, 'productos/login_cliente.html', False, 'inicio')


@require_POST
def cerrar_sesion(request):
    """Cierra la sesión: la REVOCA en la base de datos (sus tokens dejan de servir) y borra las cookies."""
    sesion = sesion_desde_cookies(request)
    era_admin = bool(sesion and sesion.usuario.is_staff)
    if sesion:
        sesion.revocar('logout')
    messages.success(request, 'Sesión cerrada correctamente.')
    respuesta = redirect('login_pagina' if era_admin else 'inicio')
    borrar_cookies(respuesta)
    return respuesta


def registro(request):
    if request.user.is_authenticated:
        return redirect('inicio')

    if request.method == 'POST':
        form = RegistroForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                usuario = form.crear_cliente()
            sesion, access, refresh = crear_sesion(usuario, request, 'web')
            messages.success(request, f'¡Bienvenido/a, {usuario.first_name}! Tu cuenta fue creada. Ya puedes comprar.')
            respuesta = redirect('inicio')
            poner_cookies(respuesta, access, refresh, sesion)
            return respuesta
    else:
        form = RegistroForm()
    return render(request, 'productos/registro.html', {'form': form})


@sesion_requerida(login_url='login_cliente')
def cuenta(request):
    """Mi cuenta: datos personales y tarjeta (solo se muestran los últimos 4 dígitos)."""
    if request.user.is_staff:
        return redirect('panel_admin')

    cliente, _ = Cliente.objects.get_or_create(usuario=request.user)
    usuario = request.user
    perfil_form = PerfilForm(usuario=usuario, initial={
        'first_name': usuario.first_name, 'last_name': usuario.last_name, 'email': usuario.email,
        'telefono': cliente.telefono, 'direccion': cliente.direccion, 'comuna': cliente.comuna,
    })
    tarjeta_form = TarjetaForm()
    tarjeta_form.tarjeta_obligatoria = True

    if request.method == 'POST':
        accion = request.POST.get('accion')

        if accion == 'perfil':
            perfil_form = PerfilForm(request.POST, usuario=usuario)
            if perfil_form.is_valid():
                perfil_form.guardar(usuario, cliente)
                messages.success(request, 'Tus datos fueron actualizados.')
                return redirect('cuenta')

        elif accion == 'tarjeta':
            tarjeta_form = TarjetaForm(request.POST)
            tarjeta_form.tarjeta_obligatoria = True
            if tarjeta_form.is_valid():
                tarjeta_form.aplicar_a(cliente)
                cliente.save()
                messages.success(request, 'Tu tarjeta fue guardada (solo se almacenan los últimos 4 dígitos).')
                return redirect('cuenta')

        elif accion == 'quitar_tarjeta':
            cliente.quitar_tarjeta()
            cliente.save()
            messages.success(request, 'Tu tarjeta fue eliminada.')
            return redirect('cuenta')

    return render(request, 'productos/cuenta.html', {
        'cliente': cliente, 'perfil_form': perfil_form, 'tarjeta_form': tarjeta_form,
    })


@sesion_requerida(solo_admin=True)
def sesiones_admin(request):
    """Administración de sesiones: lista todas las sesiones registradas y permite revocarlas."""
    sesiones = Sesion.objects.select_related('usuario').order_by('-creada')[:100]
    return render(request, 'productos/sesiones.html', {
        'sesiones': sesiones,
        'sid_actual': request.sesion.sid,
        'activas': Sesion.objects.filter(revocada=False, expira__gt=timezone.now()).count(),
    })


@sesion_requerida(solo_admin=True)
@require_POST
def revocar_sesion(request, sid):
    sesion = get_object_or_404(Sesion, sid=sid)
    sesion.revocar(f'revocada por {request.user.username}')
    if sesion.sid == request.sesion.sid:                 # revocó su propia sesión: equivale a cerrar sesión
        messages.success(request, 'Revocaste tu propia sesión.')
        respuesta = redirect('login_pagina')
        borrar_cookies(respuesta)
        return respuesta
    messages.success(request, f'Sesión de {sesion.usuario.username} revocada. Sus tokens ya no sirven.')
    return redirect('sesiones_admin')
