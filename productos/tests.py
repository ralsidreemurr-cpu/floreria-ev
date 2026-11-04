"""
Pruebas automáticas: login, token, validaciones y API REST.
Se ejecutan con:  python manage.py test
"""
from django.contrib.auth.models import User
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from .models import Cliente, Producto

VALIDO = {
    'nombre': 'Rosas rojas',
    'descripcion': 'Ramo de 12 rosas',
    'tipo_flor': 'Rosa',
    'precio': 15000,
    'stock': 10,
    'disponible': True,
}


class BaseApiTest(TestCase):
    def setUp(self):
        self.usuario = User.objects.create_user('admin', password='clave-segura-123', is_staff=True)
        self.token = Token.objects.create(user=self.usuario)
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION=f'Token {self.token.key}')
        self.anonimo = APIClient()


class LoginTests(BaseApiTest):
    def test_login_correcto_entrega_token(self):
        r = self.anonimo.post('/api/login/', {'username': 'admin', 'password': 'clave-segura-123'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['token'], self.token.key)

    def test_login_crea_token_si_no_existe(self):
        Token.objects.all().delete()
        r = self.anonimo.post('/api/login/', {'username': 'admin', 'password': 'clave-segura-123'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(Token.objects.filter(user=self.usuario).exists())

    def test_login_clave_incorrecta(self):
        r = self.anonimo.post('/api/login/', {'username': 'admin', 'password': 'mala'}, format='json')
        self.assertEqual(r.status_code, 401)
        self.assertIn('incorrectos', r.json()['error'])

    def test_login_campos_vacios(self):
        r = self.anonimo.post('/api/login/', {'username': '', 'password': ''}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_api_login_no_abre_sesion_web(self):
        self.anonimo.post('/api/login/', {'username': 'admin', 'password': 'clave-segura-123'}, format='json')
        self.assertEqual(self.anonimo.get('/panel/').status_code, 302)

    # ---- login de la página web (formulario del servidor)
    def test_login_web_correcto_entra_al_panel_y_guarda_token_en_bd(self):
        Token.objects.all().delete()
        r = self.client.post('/login/', {'username': 'admin', 'password': 'clave-segura-123'})
        self.assertRedirects(r, '/panel/')
        self.assertTrue(Token.objects.filter(user=self.usuario).exists())

    def test_login_web_clave_incorrecta_muestra_error(self):
        r = self.client.post('/login/', {'username': 'admin', 'password': 'mala'})
        self.assertContains(r, 'Usuario o contraseña incorrectos.')
        self.assertEqual(self.client.get('/panel/').status_code, 302)

    def test_login_web_campos_vacios(self):
        r = self.client.post('/login/', {'username': '', 'password': ''})
        self.assertContains(r, 'Debes ingresar usuario y contraseña.')

    def test_login_web_respeta_next_y_no_acepta_sitios_externos(self):
        r = self.client.post('/login/', {'username': 'admin', 'password': 'clave-segura-123', 'next': '/crear/'})
        self.assertRedirects(r, '/crear/')
        self.client.logout()
        r = self.client.post('/login/', {'username': 'admin', 'password': 'clave-segura-123', 'next': 'https://malo.com/'})
        self.assertRedirects(r, '/panel/')

    def test_el_token_nunca_llega_al_navegador_en_la_web(self):
        pagina_login = self.client.get('/login/')
        login = self.client.post('/login/', {'username': 'admin', 'password': 'clave-segura-123'}, follow=True)
        panel = self.client.get('/panel/')
        for r in (pagina_login, login, panel):
            self.assertNotContains(r, self.token.key)
            self.assertNotContains(r, 'sessionStorage')
        self.assertTrue(self.client.cookies['sessionid']['httponly'])

    def test_panel_sin_sesion_redirige_al_login(self):
        for url in ['/panel/', '/crear/']:
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302)
            self.assertTrue(r['Location'].startswith('/login/'))

    def test_pagina_publica_y_login_son_accesibles(self):
        self.assertEqual(self.client.get('/').status_code, 200)
        self.assertEqual(self.client.get('/login/').status_code, 200)

    def test_cerrar_sesion_elimina_token(self):
        self.client.login(username='admin', password='clave-segura-123')
        r = self.client.post('/logout/')
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Token.objects.filter(user=self.usuario).exists())
        self.assertEqual(self.client.get('/panel/').status_code, 302)

    def test_logout_api_invalida_el_token(self):
        r = self.api.post('/api/logout/')
        self.assertEqual(r.status_code, 200)
        r = self.api.get('/api/productos/')
        self.assertEqual(r.status_code, 401)


class TokenTests(BaseApiTest):
    def test_sin_token_401(self):
        r = self.anonimo.get('/api/productos/')
        self.assertEqual(r.status_code, 401)
        self.assertIn('Falta el token', r.json()['error'])

    def test_token_invalido_401(self):
        c = APIClient(); c.credentials(HTTP_AUTHORIZATION='Token abc123falso')
        r = c.get('/api/productos/')
        self.assertEqual(r.status_code, 401)
        self.assertIn('inválido', r.json()['error'])

    def test_todos_los_metodos_exigen_token(self):
        p = Producto.objects.create(nombre='Lirios', precio=100, stock=1)
        casos = [('get', '/api/productos/'), ('post', '/api/productos/'),
                 ('get', f'/api/productos/{p.id}/'), ('put', f'/api/productos/{p.id}/'),
                 ('delete', f'/api/productos/{p.id}/')]
        for metodo, url in casos:
            r = getattr(self.anonimo, metodo)(url, format='json')
            self.assertEqual(r.status_code, 401, f'{metodo.upper()} {url}')
        self.assertTrue(Producto.objects.filter(id=p.id).exists())


class ApiProductosTests(BaseApiTest):
    # ---- GET
    def test_listar(self):
        Producto.objects.create(nombre='Lirios', precio=100, stock=1)
        Producto.objects.create(nombre='Tulipanes', precio=200, stock=2)
        r = self.api.get('/api/productos/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual([p['nombre'] for p in r.json()], ['Lirios', 'Tulipanes'])

    def test_consultar_por_id(self):
        p = Producto.objects.create(nombre='Lirios', precio=100, stock=1)
        r = self.api.get(f'/api/productos/{p.id}/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['nombre'], 'Lirios')

    def test_consultar_id_inexistente_404(self):
        r = self.api.get('/api/productos/9999/')
        self.assertEqual(r.status_code, 404)
        self.assertIn('No existe', r.json()['error'])

    # ---- POST
    def test_crear_valido_201_y_persiste(self):
        r = self.api.post('/api/productos/', VALIDO, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertTrue(Producto.objects.filter(nombre='Rosas rojas', stock=10).exists())
        self.assertEqual(r.json()['producto']['id'], Producto.objects.get().id)

    def test_crear_sin_disponible_queda_disponible(self):
        datos = {k: v for k, v in VALIDO.items() if k != 'disponible'}
        self.api.post('/api/productos/', datos, format='json')
        self.assertTrue(Producto.objects.get().disponible)

    def test_crear_invalidos_400_y_no_guardan(self):
        invalidos = {
            'sin nombre': {**VALIDO, 'nombre': ''},
            'nombre muy corto': {**VALIDO, 'nombre': 'Ro'},
            'nombre muy largo': {**VALIDO, 'nombre': 'Rosa ' * 20},
            'letras repetidas': {**VALIDO, 'nombre': 'Rrrrosas'},
            'nombre solo numeros': {**VALIDO, 'nombre': '12345'},
            'precio cero': {**VALIDO, 'precio': 0},
            'precio negativo': {**VALIDO, 'precio': -5},
            'precio texto': {**VALIDO, 'precio': 'abc'},
            'sin precio': {k: v for k, v in VALIDO.items() if k != 'precio'},
            'stock negativo': {**VALIDO, 'stock': -1},
            'stock decimal': {**VALIDO, 'stock': 2.5},
            'stock texto': {**VALIDO, 'stock': 'diez'},
            'disponible invalido': {**VALIDO, 'disponible': 'quizas'},
            'tipo con numeros': {**VALIDO, 'tipo_flor': 'Rosa123'},
            'descripcion larga': {**VALIDO, 'descripcion': 'hola mundo ' * 40},
        }
        for nombre, datos in invalidos.items():
            r = self.api.post('/api/productos/', datos, format='json')
            self.assertEqual(r.status_code, 400, nombre)
            self.assertIn('errores', r.json(), nombre)
        self.assertEqual(Producto.objects.count(), 0)

    def test_crear_nombre_duplicado(self):
        self.api.post('/api/productos/', VALIDO, format='json')
        r = self.api.post('/api/productos/', {**VALIDO, 'nombre': 'ROSAS ROJAS'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Producto.objects.count(), 1)

    def test_json_malformado_400(self):
        r = self.api.post('/api/productos/', '{no es json', content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('JSON', r.json()['error'])

    def test_cuerpo_que_no_es_objeto_400(self):
        r = self.api.post('/api/productos/', [1, 2, 3], format='json')
        self.assertEqual(r.status_code, 400)

    # ---- PUT
    def test_actualizar_valido(self):
        p = Producto.objects.create(nombre='Lirios', precio=100, stock=1)
        r = self.api.put(f'/api/productos/{p.id}/', {**VALIDO, 'nombre': 'Lirios blancos', 'stock': 7}, format='json')
        self.assertEqual(r.status_code, 200)
        p.refresh_from_db()
        self.assertEqual((p.nombre, p.stock), ('Lirios blancos', 7))

    def test_actualizar_con_su_mismo_nombre_no_es_duplicado(self):
        p = Producto.objects.create(nombre='Rosas rojas', precio=100, stock=1)
        r = self.api.put(f'/api/productos/{p.id}/', VALIDO, format='json')
        self.assertEqual(r.status_code, 200)

    def test_actualizar_sin_disponible_lo_conserva(self):
        p = Producto.objects.create(nombre='Lirios', precio=100, stock=1, disponible=False)
        datos = {k: v for k, v in VALIDO.items() if k != 'disponible'}
        self.api.put(f'/api/productos/{p.id}/', datos, format='json')
        p.refresh_from_db()
        self.assertFalse(p.disponible)

    def test_actualizar_invalido_400_no_cambia(self):
        p = Producto.objects.create(nombre='Lirios', precio=100, stock=1)
        r = self.api.put(f'/api/productos/{p.id}/', {**VALIDO, 'precio': -1}, format='json')
        self.assertEqual(r.status_code, 400)
        p.refresh_from_db()
        self.assertEqual(p.nombre, 'Lirios')

    def test_actualizar_inexistente_404(self):
        r = self.api.put('/api/productos/9999/', VALIDO, format='json')
        self.assertEqual(r.status_code, 404)

    # ---- DELETE
    def test_eliminar_204(self):
        p = Producto.objects.create(nombre='Lirios', precio=100, stock=1)
        r = self.api.delete(f'/api/productos/{p.id}/')
        self.assertEqual(r.status_code, 204)
        self.assertFalse(Producto.objects.filter(id=p.id).exists())

    def test_eliminar_inexistente_404(self):
        self.assertEqual(self.api.delete('/api/productos/9999/').status_code, 404)

    def test_metodo_no_permitido_405(self):
        r = self.api.patch('/api/productos/1/', {}, format='json')
        self.assertEqual(r.status_code, 405)


class IntegracionTests(BaseApiTest):
    """La API y el login no deben romper lo que ya existía."""

    def test_producto_creado_por_api_aparece_en_la_web(self):
        self.api.post('/api/productos/', VALIDO, format='json')
        self.assertContains(self.client.get('/'), 'Rosas rojas')

    def test_comprar_con_cuenta_de_cliente_funciona(self):
        p = Producto.objects.create(nombre='Lirios', precio=100, stock=5)
        self.client.post('/registro/', REGISTRO)
        r = self.client.post(f'/comprar/{p.id}/', {'cantidad': 2}, follow=True)
        p.refresh_from_db()
        self.assertEqual(p.stock, 3)
        self.assertContains(r, 'Compra realizada')
        self.assertContains(r, 'Av. Concha y Toro 1234')      # usa la dirección de la cuenta

    def test_comprar_sin_sesion_pide_login_de_cliente(self):
        p = Producto.objects.create(nombre='Lirios', precio=100, stock=5)
        r = self.client.post(f'/comprar/{p.id}/', {'cantidad': 2})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith('/cliente/login/'))
        p.refresh_from_db()
        self.assertEqual(p.stock, 5)

    def test_administrador_no_puede_comprar(self):
        p = Producto.objects.create(nombre='Lirios', precio=100, stock=5)
        self.client.login(username='admin', password='clave-segura-123')
        r = self.client.post(f'/comprar/{p.id}/', {'cantidad': 2}, follow=True)
        p.refresh_from_db()
        self.assertEqual(p.stock, 5)
        self.assertContains(r, 'Los administradores no pueden comprar')

    def test_compra_no_permite_mas_de_90_unidades(self):
        p = Producto.objects.create(nombre='Claveles', precio=100, stock=200)
        self.client.post('/registro/', REGISTRO)
        self.client.post(f'/comprar/{p.id}/', {'cantidad': 91})
        p.refresh_from_db()
        self.assertEqual(p.stock, 200)
        self.client.post(f'/comprar/{p.id}/', {'cantidad': 90})
        p.refresh_from_db()
        self.assertEqual(p.stock, 110)

    def test_crud_web_con_sesion(self):
        self.client.login(username='admin', password='clave-segura-123')
        r = self.client.post('/crear/', {'nombre': 'Girasoles', 'tipo_flor': 'Girasol', 'precio': '500',
                                         'stock': '3', 'disponible': 'on'})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Producto.objects.filter(nombre='Girasoles').exists())



# ===========================================================================
# CUENTAS DE CLIENTE
# ===========================================================================
VISA = '4111 1111 1111 1111'             # número de prueba oficial de Visa (pasa Luhn)
MASTERCARD = '5555 5555 5555 4444'
AMEX = '378282246310005'
REGISTRO = {
    'username': 'maria.flores', 'first_name': 'María', 'last_name': 'Flores',
    'email': 'maria@correo.cl', 'password1': 'Rosa-Azul-2026', 'password2': 'Rosa-Azul-2026',
    'telefono': '+56 9 1234 5678', 'direccion': 'Av. Concha y Toro 1234, depto 5', 'comuna': 'Puente Alto',
}
TARJETA = {'numero_tarjeta': VISA, 'titular_tarjeta': 'Maria Flores', 'vencimiento': '12/45'}


class CuentasTests(TestCase):
    def registrar(self, **extra):
        return self.client.post('/registro/', {**REGISTRO, **extra})

    # ---- registro
    def test_registro_valido_crea_cliente_y_abre_sesion(self):
        r = self.registrar(**TARJETA)
        self.assertRedirects(r, '/')
        u = User.objects.get(username='maria.flores')
        self.assertFalse(u.is_staff)
        self.assertEqual((u.first_name, u.email), ('María', 'maria@correo.cl'))
        self.assertEqual(u.cliente.comuna, 'Puente Alto')
        self.assertEqual(self.client.get('/cuenta/').status_code, 200)

    def test_registro_sin_tarjeta_es_valido(self):
        self.assertRedirects(self.registrar(), '/')
        self.assertFalse(User.objects.get().cliente.tiene_tarjeta)

    def test_registro_invalido_no_crea_nada(self):
        invalidos = {
            'usuario corto': {'username': 'ab'},
            'usuario con espacios': {'username': 'maria flores'},
            'usuario letras repetidas': {'username': 'maaaaria'},
            'nombre con numeros': {'first_name': 'Mar1a'},
            'nombre vacio': {'first_name': ''},
            'correo malo': {'email': 'no-es-correo'},
            'claves distintas': {'password2': 'otra-cosa-123'},
            'clave corta': {'password1': 'abc', 'password2': 'abc'},
            'clave solo numeros': {'password1': '1234567890', 'password2': '1234567890'},
            'telefono con letras': {'telefono': 'abc12345'},
            'telefono corto': {'telefono': '1234'},
            'direccion sin numero': {'direccion': 'Avenida Siempre Viva'},
            'direccion corta': {'direccion': 'a1'},
            'comuna con numeros': {'comuna': 'Puente 5'},
        }
        for nombre, datos in invalidos.items():
            r = self.registrar(**datos)
            self.assertEqual(r.status_code, 200, nombre)
            self.assertTrue(r.context['form'].errors, nombre)
        self.assertEqual(User.objects.count(), 0)

    def test_registro_usuario_y_correo_repetidos(self):
        self.registrar()
        self.client.logout()
        r = self.registrar(email='otro@correo.cl')
        self.assertIn('username', r.context['form'].errors)
        r = self.registrar(username='otra.maria', email='MARIA@correo.cl')
        self.assertIn('email', r.context['form'].errors)
        self.assertEqual(User.objects.count(), 1)

    # ---- tarjeta
    def test_solo_se_guardan_ultimos_4_y_nunca_el_numero_completo(self):
        self.registrar(**TARJETA)
        c = Cliente.objects.get()
        self.assertEqual((c.tarjeta_marca, c.tarjeta_ultimos4), ('Visa', '1111'))
        self.assertEqual(c.tarjeta_enmascarada, '**** **** **** 1111')
        completo = VISA.replace(' ', '')
        for campo in c._meta.get_fields():
            if hasattr(c, campo.name):
                self.assertNotIn(completo, str(getattr(c, campo.name)), campo.name)

    def test_marcas_de_tarjeta(self):
        for numero, marca in [(VISA, 'Visa'), (MASTERCARD, 'Mastercard'), (AMEX, 'American Express')]:
            Cliente.objects.all().delete(); User.objects.all().delete(); self.client.logout()
            self.registrar(numero_tarjeta=numero, titular_tarjeta='Maria Flores', vencimiento='12/45')
            self.assertEqual(Cliente.objects.get().tarjeta_marca, marca)

    def test_tarjetas_invalidas_se_rechazan(self):
        invalidas = {
            'luhn malo': {**TARJETA, 'numero_tarjeta': '4111 1111 1111 1112'},
            'con letras': {**TARJETA, 'numero_tarjeta': '4111-abcd-1111-1111'},
            'muy corto': {**TARJETA, 'numero_tarjeta': '4111 1111'},
            'vencida': {**TARJETA, 'vencimiento': '01/20'},
            'formato de fecha': {**TARJETA, 'vencimiento': '13/30'},
            'fecha sin barra': {**TARJETA, 'vencimiento': '1230'},
            'titular con numeros': {**TARJETA, 'titular_tarjeta': 'Maria 123'},
            'falta titular': {**TARJETA, 'titular_tarjeta': ''},
            'falta vencimiento': {**TARJETA, 'vencimiento': ''},
            'solo titular': {'numero_tarjeta': '', 'titular_tarjeta': 'Maria Flores', 'vencimiento': ''},
        }
        for nombre, datos in invalidas.items():
            r = self.registrar(**datos)
            self.assertEqual(r.status_code, 200, nombre)
            self.assertEqual(User.objects.count(), 0, nombre)

    def test_el_numero_de_tarjeta_no_rebota_en_la_pagina(self):
        r = self.registrar(**{**TARJETA, 'vencimiento': '01/20'})     # falla por vencida
        self.assertNotContains(r, '4111')

    # ---- mi cuenta
    def test_cuenta_requiere_sesion(self):
        r = self.client.get('/cuenta/')
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith('/cliente/login/'))

    def test_actualizar_datos_personales(self):
        self.registrar()
        r = self.client.post('/cuenta/', {'accion': 'perfil', 'first_name': 'Marta', 'last_name': 'Flores',
                                          'email': 'marta@correo.cl', 'telefono': '987654321',
                                          'direccion': 'Los Andes 456', 'comuna': 'La Florida'})
        self.assertRedirects(r, '/cuenta/')
        u = User.objects.get()
        self.assertEqual((u.first_name, u.email, u.cliente.comuna), ('Marta', 'marta@correo.cl', 'La Florida'))

    def test_actualizar_datos_invalidos_no_cambia_nada(self):
        self.registrar()
        r = self.client.post('/cuenta/', {'accion': 'perfil', 'first_name': 'M', 'last_name': 'Flores',
                                          'email': 'x', 'telefono': '1', 'direccion': 'a', 'comuna': ''})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(User.objects.get().first_name, 'María')

    def test_puede_conservar_su_propio_correo(self):
        self.registrar()
        r = self.client.post('/cuenta/', {'accion': 'perfil', 'first_name': 'María', 'last_name': 'Flores',
                                          'email': 'maria@correo.cl', 'telefono': '987654321',
                                          'direccion': 'Los Andes 456', 'comuna': 'La Florida'})
        self.assertRedirects(r, '/cuenta/')

    def test_agregar_reemplazar_y_quitar_tarjeta(self):
        self.registrar()
        self.client.post('/cuenta/', {'accion': 'tarjeta', **TARJETA})
        self.assertEqual(Cliente.objects.get().tarjeta_ultimos4, '1111')
        self.client.post('/cuenta/', {'accion': 'tarjeta', 'numero_tarjeta': MASTERCARD,
                                      'titular_tarjeta': 'Maria Flores', 'vencimiento': '10/40'})
        c = Cliente.objects.get()
        self.assertEqual((c.tarjeta_marca, c.tarjeta_ultimos4), ('Mastercard', '4444'))
        r = self.client.get('/cuenta/')
        self.assertContains(r, '**** **** **** 4444')
        self.assertNotContains(r, '5555 5555')
        self.client.post('/cuenta/', {'accion': 'quitar_tarjeta'})
        self.assertFalse(Cliente.objects.get().tiene_tarjeta)

    def test_guardar_tarjeta_invalida_no_cambia_la_actual(self):
        self.registrar(**TARJETA)
        self.client.post('/cuenta/', {'accion': 'tarjeta', 'numero_tarjeta': '4111 1111 1111 1112',
                                      'titular_tarjeta': 'Maria Flores', 'vencimiento': '12/45'})
        self.assertEqual(Cliente.objects.get().tarjeta_ultimos4, '1111')

    # ---- login y permisos: un cliente NO es administrador
    def test_login_de_cliente_entra_a_la_tienda_y_no_crea_token(self):
        self.registrar(); self.client.logout()
        r = self.client.post('/cliente/login/', {'username': 'maria.flores', 'password': 'Rosa-Azul-2026'})
        self.assertRedirects(r, '/')
        self.assertEqual(Token.objects.count(), 0)

    def test_login_de_cliente_respeta_next(self):
        self.registrar(); self.client.logout()
        r = self.client.post('/cliente/login/', {'username': 'maria.flores', 'password': 'Rosa-Azul-2026',
                                                 'next': '/cuenta/'})
        self.assertRedirects(r, '/cuenta/')

    def test_login_de_cliente_clave_incorrecta(self):
        self.registrar(); self.client.logout()
        r = self.client.post('/cliente/login/', {'username': 'maria.flores', 'password': 'mala'})
        self.assertContains(r, 'Usuario o contraseña incorrectos.')

    # ---- DOS ENTRADAS SEPARADAS
    def test_cliente_no_puede_entrar_por_el_login_de_admin(self):
        self.registrar(); self.client.logout()
        r = self.client.post('/login/', {'username': 'maria.flores', 'password': 'Rosa-Azul-2026'})
        self.assertContains(r, 'solo para administradores')
        self.assertEqual(self.client.get('/cuenta/').status_code, 302)   # sigue sin sesión

    def test_admin_no_puede_entrar_por_el_login_de_cliente(self):
        User.objects.create_user('jefe', password='clave-segura-123', is_staff=True)
        r = self.client.post('/cliente/login/', {'username': 'jefe', 'password': 'clave-segura-123'})
        self.assertContains(r, 'acceso de administrador')
        self.assertEqual(self.client.get('/panel/').status_code, 302)    # sigue sin sesión

    def test_las_dos_paginas_de_login_son_distintas(self):
        self.assertContains(self.client.get('/login/'), 'Acceso administrador')
        r = self.client.get('/cliente/login/')
        self.assertContains(r, 'Créala aquí')       # enlace a crear cuenta
        self.assertNotContains(r, 'Acceso administrador')

    def test_cliente_no_puede_entrar_al_panel_ni_al_crud(self):
        self.registrar()
        p = Producto.objects.create(nombre='Lirios', precio=100, stock=1)
        for url in ['/panel/', '/crear/', f'/editar/{p.id}/', f'/eliminar/{p.id}/']:
            r = self.client.get(url)
            self.assertRedirects(r, '/', fetch_redirect_response=False, msg_prefix=url)
        self.client.post(f'/eliminar/{p.id}/')
        self.assertTrue(Producto.objects.filter(id=p.id).exists())

    def test_cliente_no_puede_usar_la_api(self):
        self.registrar()
        token = Token.objects.create(user=User.objects.get())       # aunque tuviera un token
        c = APIClient(); c.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')
        for metodo, url in [('get', '/api/productos/'), ('post', '/api/productos/'), ('delete', '/api/productos/1/')]:
            r = getattr(c, metodo)(url, format='json')
            self.assertEqual(r.status_code, 403, url)
            self.assertIn('administradores', r.json()['error'])

    def test_cliente_no_obtiene_token_en_el_login_de_la_api(self):
        self.registrar()
        r = APIClient().post('/api/login/', {'username': 'maria.flores', 'password': 'Rosa-Azul-2026'}, format='json')
        self.assertEqual(r.status_code, 403)
        self.assertNotIn('token', r.json())
        self.assertEqual(Token.objects.count(), 0)

    def test_admin_con_sesion_va_al_panel_y_su_cuenta_redirige_al_panel(self):
        User.objects.create_user('jefe', password='clave-segura-123', is_staff=True)
        r = self.client.post('/login/', {'username': 'jefe', 'password': 'clave-segura-123'})
        self.assertRedirects(r, '/panel/')
        self.assertRedirects(self.client.get('/cuenta/'), '/panel/')

    def test_pagina_de_inicio_muestra_los_accesos_correctos(self):
        Producto.objects.create(nombre='Lirios', precio=100, stock=5)
        r = self.client.get('/')
        self.assertContains(r, 'Admin')                          # el botón Admin sigue igual
        self.assertContains(r, 'Crear cuenta')
        self.assertContains(r, 'Inicia sesión para comprar')
        self.assertNotContains(r, 'class="compra"')
        self.registrar()
        r = self.client.get('/')
        self.assertContains(r, 'Admin')
        self.assertContains(r, 'Mi cuenta')
        self.assertNotContains(r, 'Crear cuenta')
        self.assertNotContains(r, 'Inicia sesión para comprar')
        self.assertContains(r, 'class="compra"')                 # ahora sí aparece el formulario de compra

    def test_registro_y_login_ya_logueado_redirigen(self):
        self.registrar()
        self.assertRedirects(self.client.get('/registro/'), '/')
        self.assertRedirects(self.client.get('/cliente/login/'), '/')

    def test_cerrar_sesion_de_cliente(self):
        self.registrar()
        self.assertRedirects(self.client.post('/logout/'), '/')
        self.assertEqual(self.client.get('/cuenta/').status_code, 302)
