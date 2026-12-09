"""
Pruebas automáticas: JWT, sesiones, decorador, API REST, Swagger, validaciones y cuentas.
Se ejecutan con:  python manage.py test
"""
import json
import time
import uuid
from datetime import timedelta

import jwt
from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.settings import api_settings

from .autenticacion import COOKIE_ACCESS, COOKIE_REFRESH, validar_access
from .models import Cliente, Producto, Sesion

CLAVE = 'clave-segura-123'
VALIDO = {
    'nombre': 'Rosas rojas',
    'descripcion': 'Ramo de 12 rosas',
    'tipo_flor': 'Rosa',
    'precio': 15000,
    'stock': 10,
    'disponible': True,
}


class BaseApiTest(TestCase):
    """Crea un administrador y le entrega un access/refresh token por la API."""

    def setUp(self):
        self.usuario = User.objects.create_user('admin', password=CLAVE, is_staff=True)
        self.anonimo = APIClient()
        r = self.anonimo.post('/api/token/', {'username': 'admin', 'password': CLAVE}, format='json')
        self.access, self.refresh = r.json()['access'], r.json()['refresh']
        self.sesion_api = Sesion.objects.get(usuario=self.usuario, origen='api')
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION=f'Bearer {self.access}')

    # ---- ayudas
    def entrar_web(self, cliente=None, usuario='admin', clave=CLAVE):
        c = cliente or self.client
        return c.post('/login/', {'username': usuario, 'password': clave})

    def jwt_manual(self, tipo='access', vence_en=300, sid=None, clave=None, usuario=None):
        """Fabrica un JWT a mano para probar casos límite (vencido, firma falsa, etc.)."""
        ahora = int(time.time())
        carga = {'token_type': tipo, 'exp': ahora + vence_en, 'iat': ahora, 'jti': uuid.uuid4().hex,
                 'user_id': (usuario or self.usuario).id, 'sid': str(sid or self.sesion_api.sid)}
        return jwt.encode(carga, clave or api_settings.SIGNING_KEY, algorithm='HS256')

    def bearer(self, token):
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        return c


# ===========================================================================
# JWT: access token, refresh token, verificación y revocación (API)
# ===========================================================================
class JWTTests(BaseApiTest):
    # ---- obtener tokens
    def test_obtener_tokens_entrega_access_y_refresh_y_registra_la_sesion(self):
        r = self.anonimo.post('/api/token/', {'username': 'admin', 'password': CLAVE}, format='json')
        d = r.json()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(d['tipo'], 'Bearer')
        self.assertTrue(d['access'] and d['refresh'] and d['es_admin'])
        self.assertEqual(Sesion.objects.filter(usuario=self.usuario, origen='api').count(), 2)

    def test_la_sesion_guarda_los_identificadores_de_los_tokens(self):
        refresh = jwt.decode(self.refresh, options={'verify_signature': False})
        access = jwt.decode(self.access, options={'verify_signature': False})
        self.sesion_api.refresh_from_db()
        self.assertEqual(self.sesion_api.refresh_jti, refresh['jti'])
        self.assertEqual(self.sesion_api.access_jti, access['jti'])
        self.assertEqual(refresh['sid'], str(self.sesion_api.sid))
        self.assertEqual(access['sid'], str(self.sesion_api.sid))
        self.assertEqual((access['token_type'], refresh['token_type']), ('access', 'refresh'))

    def test_el_access_es_corto_y_el_refresh_largo(self):
        access = jwt.decode(self.access, options={'verify_signature': False})
        refresh = jwt.decode(self.refresh, options={'verify_signature': False})
        self.assertLess(access['exp'] - access['iat'], refresh['exp'] - refresh['iat'])
        self.assertGreater(refresh['exp'] - refresh['iat'], 6 * 24 * 3600)      # unos 7 días

    def test_credenciales_incorrectas_401(self):
        r = self.anonimo.post('/api/token/', {'username': 'admin', 'password': 'mala'}, format='json')
        self.assertEqual(r.status_code, 401)
        self.assertIn('incorrectos', r.json()['error'])

    def test_campos_vacios_400(self):
        r = self.anonimo.post('/api/token/', {'username': '', 'password': ''}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_cuenta_desactivada_no_obtiene_tokens(self):
        User.objects.filter(pk=self.usuario.pk).update(is_active=False)
        r = self.anonimo.post('/api/token/', {'username': 'admin', 'password': CLAVE}, format='json')
        self.assertEqual(r.status_code, 401)

    # ---- usar el access token
    def test_access_valido_autoriza_la_api(self):
        self.assertEqual(self.api.get('/api/productos/').status_code, 200)

    def test_sin_token_401(self):
        r = self.anonimo.get('/api/productos/')
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()['codigo'], 'token_ausente')
        self.assertIn('Bearer', r['WWW-Authenticate'])

    def test_formato_de_encabezado_invalido_401(self):
        c = APIClient(); c.credentials(HTTP_AUTHORIZATION=f'Token {self.access}')
        r = c.get('/api/productos/')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'formato_invalido'))

    def test_token_basura_401(self):
        r = self.bearer('esto.no.es.un.jwt').get('/api/productos/')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'token_invalido'))

    def test_token_firmado_con_otra_clave_401(self):
        r = self.bearer(self.jwt_manual(clave='otra-clave-secreta-de-32-caracteres!!')).get('/api/productos/')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'token_invalido'))

    def test_access_vencido_401(self):
        r = self.bearer(self.jwt_manual(vence_en=-10)).get('/api/productos/')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'token_vencido'))
        self.assertIn('refresh', r.json()['error'])

    def test_refresh_no_sirve_como_access_401(self):
        r = self.bearer(self.refresh).get('/api/productos/')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'token_tipo_incorrecto'))

    def test_token_de_una_sesion_inexistente_401(self):
        r = self.bearer(self.jwt_manual(sid=uuid.uuid4())).get('/api/productos/')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'sesion_invalida'))

    def test_todos_los_metodos_exigen_token(self):
        p = Producto.objects.create(nombre='Lirios', precio=100, stock=1)
        for metodo, url in [('get', '/api/productos/'), ('post', '/api/productos/'),
                            ('get', f'/api/productos/{p.id}/'), ('put', f'/api/productos/{p.id}/'),
                            ('delete', f'/api/productos/{p.id}/'), ('get', '/api/mi-cuenta/'),
                            ('post', '/api/logout/')]:
            r = getattr(self.anonimo, metodo)(url, format='json')
            self.assertEqual(r.status_code, 401, f'{metodo.upper()} {url}')
        self.assertTrue(Producto.objects.filter(id=p.id).exists())

    # ---- renovar con el refresh token
    def test_refresh_entrega_un_access_nuevo_que_funciona(self):
        r = self.anonimo.post('/api/token/refresh/', {'refresh': self.refresh}, format='json')
        self.assertEqual(r.status_code, 200)
        nuevo = r.json()['access']
        self.assertNotEqual(nuevo, self.access)
        self.assertEqual(self.bearer(nuevo).get('/api/productos/').status_code, 200)
        self.sesion_api.refresh_from_db()
        self.assertEqual(self.sesion_api.access_jti, jwt.decode(nuevo, options={'verify_signature': False})['jti'])

    def test_refresh_con_access_token_es_tipo_incorrecto(self):
        r = self.anonimo.post('/api/token/refresh/', {'refresh': self.access}, format='json')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'token_tipo_incorrecto'))

    def test_refresh_invalido_o_vencido_401(self):
        for crudo, codigo in [('basura', 'token_invalido'), (self.jwt_manual('refresh', vence_en=-10), 'token_vencido')]:
            r = self.anonimo.post('/api/token/refresh/', {'refresh': crudo}, format='json')
            self.assertEqual((r.status_code, r.json()['codigo']), (401, codigo))

    def test_refresh_vacio_400(self):
        self.assertEqual(self.anonimo.post('/api/token/refresh/', {}, format='json').status_code, 400)

    def test_refresh_que_no_es_el_de_la_sesion_se_rechaza(self):
        otro = self.jwt_manual('refresh')                     # firma válida, pero no es el que se entregó
        r = self.anonimo.post('/api/token/refresh/', {'refresh': otro}, format='json')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'token_invalido'))

    # ---- verificar
    def test_verify_access_y_refresh(self):
        r = self.anonimo.post('/api/token/verify/', {'token': self.access}, format='json')
        self.assertEqual((r.status_code, r.json()['valido'], r.json()['tipo']), (200, True, 'access'))
        r = self.anonimo.post('/api/token/verify/', {'token': self.refresh}, format='json')
        self.assertEqual((r.status_code, r.json()['tipo'], r.json()['usuario']), (200, 'refresh', 'admin'))

    def test_verify_rechaza_tokens_malos(self):
        for crudo, codigo in [('basura', 'token_invalido'), (self.jwt_manual(vence_en=-5), 'token_vencido')]:
            r = self.anonimo.post('/api/token/verify/', {'token': crudo}, format='json')
            self.assertEqual((r.status_code, r.json()['codigo']), (401, codigo))
        self.assertEqual(self.anonimo.post('/api/token/verify/', {}, format='json').status_code, 400)

    # ---- sesión: revocación y vencimiento
    def test_logout_revoca_la_sesion_y_mueren_access_y_refresh(self):
        r = self.api.post('/api/logout/')
        self.assertEqual(r.status_code, 200)
        self.sesion_api.refresh_from_db()
        self.assertTrue(self.sesion_api.revocada)
        r = self.api.get('/api/productos/')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'sesion_revocada'))
        r = self.anonimo.post('/api/token/refresh/', {'refresh': self.refresh}, format='json')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'sesion_revocada'))
        r = self.anonimo.post('/api/token/verify/', {'token': self.access}, format='json')
        self.assertEqual(r.status_code, 401)

    def test_revocar_una_sesion_no_afecta_a_las_otras(self):
        r2 = self.anonimo.post('/api/token/', {'username': 'admin', 'password': CLAVE}, format='json').json()
        self.api.post('/api/logout/')
        self.assertEqual(self.bearer(r2['access']).get('/api/productos/').status_code, 200)

    def test_sesion_expirada_401(self):
        Sesion.objects.filter(pk=self.sesion_api.pk).update(expira=timezone.now() - timedelta(minutes=1))
        r = self.api.get('/api/productos/')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'sesion_expirada'))
        r = self.anonimo.post('/api/token/refresh/', {'refresh': self.refresh}, format='json')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'sesion_expirada'))

    def test_usuario_desactivado_pierde_acceso(self):
        User.objects.filter(pk=self.usuario.pk).update(is_active=False)
        r = self.api.get('/api/productos/')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'usuario_inactivo'))

    def test_el_ultimo_acceso_se_actualiza(self):
        Sesion.objects.filter(pk=self.sesion_api.pk).update(ultimo_acceso=timezone.now() - timedelta(hours=1))
        self.api.get('/api/productos/')
        self.sesion_api.refresh_from_db()
        self.assertGreater(self.sesion_api.ultimo_acceso, timezone.now() - timedelta(minutes=1))

    def test_estados_de_la_sesion(self):
        s = self.sesion_api
        self.assertEqual(s.estado, 'activa')
        s.expira = timezone.now() - timedelta(seconds=1)
        self.assertEqual(s.estado, 'expirada')
        s.expira = timezone.now() + timedelta(days=1)
        s.revocar('prueba')
        self.assertEqual((s.estado, s.motivo_revocacion), ('revocada', 'prueba'))

    # ---- clientes con JWT
    def test_cliente_obtiene_tokens_pero_no_usa_los_productos(self):
        self.client.post('/registro/', REGISTRO)
        r = APIClient().post('/api/token/', {'username': 'maria.flores', 'password': 'Rosa-Azul-2026'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()['es_admin'])
        c = self.bearer(r.json()['access'])
        for metodo, url in [('get', '/api/productos/'), ('post', '/api/productos/'), ('delete', '/api/productos/1/')]:
            resp = getattr(c, metodo)(url, format='json')
            self.assertEqual(resp.status_code, 403, url)
            self.assertEqual(resp.json()['codigo'], 'sin_permiso')

    def test_mi_cuenta_de_cliente_no_expone_el_numero_de_tarjeta(self):
        self.client.post('/registro/', {**REGISTRO, **TARJETA})
        r = APIClient().post('/api/token/', {'username': 'maria.flores', 'password': 'Rosa-Azul-2026'}, format='json')
        d = self.bearer(r.json()['access']).get('/api/mi-cuenta/').json()
        self.assertEqual((d['usuario'], d['es_admin']), ('maria.flores', False))
        self.assertEqual(d['tarjeta'], '**** **** **** 1111')
        self.assertNotIn('4111', str(d))

    def test_mi_cuenta_de_administrador(self):
        d = self.api.get('/api/mi-cuenta/').json()
        self.assertEqual((d['usuario'], d['es_admin']), ('admin', True))


# ===========================================================================
# WEB: sesión con cookies persistentes + decorador personalizado
# ===========================================================================
class SesionWebTests(BaseApiTest):
    def test_login_web_registra_la_sesion_y_entrega_cookies_persistentes(self):
        r = self.entrar_web()
        self.assertRedirects(r, '/panel/')
        sesion = Sesion.objects.get(usuario=self.usuario, origen='web')
        self.assertTrue(sesion.activa)
        acceso, refresco = self.client.cookies[COOKIE_ACCESS], self.client.cookies[COOKIE_REFRESH]
        for ck in (acceso, refresco):
            self.assertTrue(ck['httponly'])
            self.assertEqual(ck['samesite'], 'Lax')
        self.assertEqual(int(acceso['max-age']), int(api_settings.ACCESS_TOKEN_LIFETIME.total_seconds()))
        self.assertGreater(int(refresco['max-age']), 6 * 24 * 3600)            # persiste unos 7 días

    def test_login_web_con_clave_incorrecta_no_crea_sesion_ni_cookies(self):
        r = self.client.post('/login/', {'username': 'admin', 'password': 'mala'})
        self.assertContains(r, 'Usuario o contraseña incorrectos.')
        self.assertFalse(Sesion.objects.filter(origen='web').exists())
        self.assertNotIn(COOKIE_ACCESS, self.client.cookies)

    def test_login_web_campos_vacios(self):
        r = self.client.post('/login/', {'username': '', 'password': ''})
        self.assertContains(r, 'Debes ingresar usuario y contraseña.')

    def test_login_web_respeta_next_y_no_acepta_sitios_externos(self):
        r = self.client.post('/login/', {'username': 'admin', 'password': CLAVE, 'next': '/crear/'})
        self.assertRedirects(r, '/crear/')
        self.client.post('/logout/')
        r = self.client.post('/login/', {'username': 'admin', 'password': CLAVE, 'next': 'https://malo.com/'})
        self.assertRedirects(r, '/panel/')

    def test_los_tokens_nunca_aparecen_en_el_html(self):
        self.entrar_web()
        acceso = self.client.cookies[COOKIE_ACCESS].value
        refresco = self.client.cookies[COOKIE_REFRESH].value
        for url in ['/', '/panel/', '/panel/sesiones/', '/login/']:
            r = self.client.get(url, follow=True)
            self.assertNotContains(r, acceso)
            self.assertNotContains(r, refresco)
            self.assertNotContains(r, 'sessionStorage')
            self.assertNotContains(r, 'localStorage')

    # ---- decorador personalizado
    def test_el_decorador_conserva_el_nombre_de_la_vista(self):
        from . import views
        self.assertEqual(views.panel_admin.__name__, 'panel_admin')

    def test_vistas_protegidas_sin_sesion_redirigen_al_login_con_next(self):
        p = Producto.objects.create(nombre='Lirios', precio=100, stock=1)
        for url in ['/panel/', '/crear/', f'/editar/{p.id}/', f'/eliminar/{p.id}/', '/panel/sesiones/']:
            r = self.client.get(url)
            self.assertRedirects(r, f'/login/?next={url}', fetch_redirect_response=False, msg_prefix=url)
        self.assertRedirects(self.client.get('/cuenta/'), '/cliente/login/?next=/cuenta/', fetch_redirect_response=False)

    def test_con_sesion_valida_se_accede(self):
        self.entrar_web()
        for url in ['/panel/', '/crear/', '/panel/sesiones/']:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_cookie_falsa_no_da_acceso_y_se_limpia(self):
        c = Client()
        c.cookies[COOKIE_ACCESS] = 'cookie.falsa.xxx'
        r = c.get('/panel/')
        self.assertRedirects(r, '/login/?next=/panel/', fetch_redirect_response=False)
        self.assertEqual(r.cookies[COOKIE_ACCESS]['max-age'], 0)

    def test_el_refresh_no_sirve_como_cookie_de_access(self):
        self.entrar_web()
        c = Client()
        c.cookies[COOKIE_ACCESS] = self.client.cookies[COOKIE_REFRESH].value
        self.assertEqual(c.get('/panel/').status_code, 302)

    # ---- persistencia: cerrar y volver a abrir el navegador
    def test_la_sesion_sigue_viva_al_cerrar_y_abrir_el_navegador(self):
        self.entrar_web()
        navegador_nuevo = Client()                              # "cerró y abrió el navegador": solo quedan las cookies persistentes
        for nombre in (COOKIE_ACCESS, COOKIE_REFRESH):
            navegador_nuevo.cookies[nombre] = self.client.cookies[nombre].value
        self.assertEqual(navegador_nuevo.get('/panel/').status_code, 200)

    def test_si_el_access_vencio_se_renueva_solo_con_el_refresh(self):
        self.entrar_web()
        refresh = self.client.cookies[COOKIE_REFRESH].value
        sesion = Sesion.objects.get(usuario=self.usuario, origen='web')
        casos = {'sin cookie de access (ya expiró en el navegador)': None,
                 'access vencido': self.jwt_manual(vence_en=-30, sid=sesion.sid)}
        for nombre, access in casos.items():
            c = Client()
            c.cookies[COOKIE_REFRESH] = refresh
            if access:
                c.cookies[COOKIE_ACCESS] = access
            r = c.get('/panel/')
            self.assertEqual(r.status_code, 200, nombre)
            nuevo = r.cookies[COOKIE_ACCESS].value
            self.assertEqual(validar_access(nuevo).sid, sesion.sid, nombre)      # el access nuevo es válido

    def test_refresh_falso_no_renueva(self):
        c = Client()
        c.cookies[COOKIE_REFRESH] = 'refresh.falso.xxx'
        self.assertEqual(c.get('/panel/').status_code, 302)

    # ---- cerrar y revocar
    def test_cerrar_sesion_revoca_la_sesion_y_borra_las_cookies(self):
        self.entrar_web()
        r = self.client.post('/logout/')
        self.assertRedirects(r, '/login/')
        sesion = Sesion.objects.get(usuario=self.usuario, origen='web')
        self.assertEqual((sesion.revocada, sesion.motivo_revocacion), (True, 'logout'))
        self.assertEqual(r.cookies[COOKIE_ACCESS]['max-age'], 0)
        self.assertEqual(r.cookies[COOKIE_REFRESH]['max-age'], 0)
        self.assertEqual(self.client.get('/panel/').status_code, 302)

    def test_cerrar_sesion_con_las_cookies_copiadas_tampoco_sirve(self):
        self.entrar_web()
        copia = Client()
        for nombre in (COOKIE_ACCESS, COOKIE_REFRESH):
            copia.cookies[nombre] = self.client.cookies[nombre].value
        self.client.post('/logout/')
        self.assertEqual(copia.get('/panel/').status_code, 302)               # la sesión quedó revocada en la BD

    def test_sesion_revocada_se_detecta_y_avisa(self):
        self.entrar_web()
        Sesion.objects.get(usuario=self.usuario, origen='web').revocar('prueba')
        r = self.client.get('/panel/', follow=True)
        self.assertRedirects(r, '/login/?next=/panel/')
        self.assertContains(r, 'revocada')

    def test_sesion_expirada_se_detecta_y_avisa(self):
        self.entrar_web()
        Sesion.objects.filter(usuario=self.usuario, origen='web').update(expira=timezone.now() - timedelta(minutes=1))
        r = self.client.get('/panel/', follow=True)
        self.assertRedirects(r, '/login/?next=/panel/')
        self.assertContains(r, 'expiró')

    def test_logout_exige_post(self):
        self.entrar_web()
        self.assertEqual(self.client.get('/logout/').status_code, 405)

    # ---- administración de sesiones (panel)
    def test_el_panel_de_sesiones_lista_y_marca_la_actual(self):
        self.entrar_web()
        r = self.client.get('/panel/sesiones/')
        self.assertContains(r, 'admin')
        self.assertContains(r, 'esta sesión')
        self.assertContains(r, 'Revocar')

    def test_admin_revoca_la_sesion_de_otro_usuario(self):
        self.client.post('/registro/', REGISTRO)                               # cliente con sesión
        cliente_web = Client()
        cliente_web.post('/cliente/login/', {'username': 'maria.flores', 'password': 'Rosa-Azul-2026'})
        self.assertEqual(cliente_web.get('/cuenta/').status_code, 200)
        sesion = Sesion.objects.filter(usuario__username='maria.flores', origen='web').latest('creada')

        admin_web = Client()
        self.entrar_web(admin_web)
        r = admin_web.post(f'/panel/sesiones/{sesion.sid}/revocar/')
        self.assertRedirects(r, '/panel/sesiones/')
        sesion.refresh_from_db()
        self.assertTrue(sesion.revocada)
        self.assertIn('revocada por admin', sesion.motivo_revocacion)
        self.assertEqual(cliente_web.get('/cuenta/').status_code, 302)        # esa sesión murió

    def test_admin_revoca_una_sesion_de_la_api(self):
        self.entrar_web()
        r = self.client.post(f'/panel/sesiones/{self.sesion_api.sid}/revocar/')
        self.assertRedirects(r, '/panel/sesiones/')
        self.assertEqual(self.api.get('/api/productos/').json()['codigo'], 'sesion_revocada')

    def test_admin_revoca_su_propia_sesion_y_sale(self):
        self.entrar_web()
        sesion = Sesion.objects.get(usuario=self.usuario, origen='web')
        r = self.client.post(f'/panel/sesiones/{sesion.sid}/revocar/')
        self.assertRedirects(r, '/login/')
        self.assertEqual(self.client.get('/panel/').status_code, 302)

    def test_revocar_exige_post(self):
        self.entrar_web()
        self.assertEqual(self.client.get(f'/panel/sesiones/{self.sesion_api.sid}/revocar/').status_code, 405)

    def test_cliente_no_ve_ni_revoca_sesiones(self):
        self.client.post('/registro/', REGISTRO)
        self.assertRedirects(self.client.get('/panel/sesiones/'), '/', fetch_redirect_response=False)
        r = self.client.post(f'/panel/sesiones/{self.sesion_api.sid}/revocar/')
        self.assertRedirects(r, '/', fetch_redirect_response=False)
        self.sesion_api.refresh_from_db()
        self.assertFalse(self.sesion_api.revocada)



# ===========================================================================
# SEGURIDAD: sin autorización, datos incompletos e inyecciones
# ===========================================================================
class SeguridadTests(BaseApiTest):
    def total_productos(self):
        return Producto.objects.count()

    # ---- inyección SQL
    def test_inyeccion_sql_en_el_login_de_la_api_no_entrega_tokens(self):
        intentos = [("admin' OR '1'='1", "x' OR '1'='1"), ("admin'--", 'x'), ("' OR 1=1 --", "' OR 1=1 --"),
                    ('admin"; DROP TABLE auth_user; --', 'x')]
        sesiones = Sesion.objects.count()
        for usuario, clave in intentos:
            r = self.anonimo.post('/api/token/', {'username': usuario, 'password': clave}, format='json')
            self.assertEqual(r.status_code, 401, usuario)
            self.assertNotIn('access', r.json())
        self.assertEqual(Sesion.objects.count(), sesiones)
        self.assertTrue(User.objects.filter(username='admin').exists())

    def test_inyeccion_sql_en_el_login_web_no_inicia_sesion(self):
        for usuario in ["admin' OR '1'='1", "admin'--", "' OR 1=1 --"]:
            r = self.client.post('/login/', {'username': usuario, 'password': "' OR '1'='1"})
            self.assertContains(r, 'Usuario o contraseña incorrectos.')
        self.assertNotIn(COOKIE_ACCESS, self.client.cookies)
        self.assertEqual(self.client.get('/panel/').status_code, 302)

    def test_inyeccion_sql_en_los_campos_del_producto_se_rechaza_y_la_tabla_sigue_intacta(self):
        Producto.objects.create(nombre='Lirios', precio=100, stock=1)
        antes = self.total_productos()
        maliciosos = {
            'nombre': "Rosas'; DROP TABLE productos_producto; --",
            'tipo_flor': "' UNION SELECT * FROM auth_user --",
        }
        for campo, valor in maliciosos.items():
            r = self.api.post('/api/productos/', {**VALIDO, campo: valor}, format='json')
            self.assertEqual(r.status_code, 400, campo)
            self.assertIn(campo, r.json()['errores'])
        self.assertEqual(self.total_productos(), antes)
        self.assertEqual(self.api.get('/api/productos/').status_code, 200)          # la tabla existe y responde

    def test_inyeccion_sql_en_la_url_da_404(self):
        for ruta in ['/api/productos/1%20OR%201=1/', "/api/productos/1;DROP%20TABLE%20x/", '/api/productos/abc/']:
            self.assertEqual(self.api.get(ruta).status_code, 404, ruta)

    # ---- XSS
    def test_xss_en_los_campos_del_producto_se_rechaza(self):
        for campo, valor in [('nombre', "<script>alert('XSS')</script>"),
                             ('descripcion', "<script>alert(1)</script>"),
                             ('descripcion', '<img src=x onerror=alert(1)>'),
                             ('tipo_flor', '<b>Rosa</b>')]:
            r = self.api.post('/api/productos/', {**VALIDO, campo: valor}, format='json')
            self.assertEqual(r.status_code, 400, f'{campo}: {valor}')
        self.assertEqual(self.total_productos(), 0)

    def test_xss_en_el_formulario_web_tambien_se_rechaza(self):
        self.entrar_web()
        r = self.client.post('/crear/', {'nombre': 'Rosas', 'descripcion': '<script>alert(1)</script>',
                                         'tipo_flor': 'Rosa', 'precio': '100', 'stock': '1', 'disponible': 'on'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.total_productos(), 0)

    def test_si_un_texto_con_html_llegara_a_la_base_se_muestra_escapado(self):
        Producto.objects.create(nombre='Rosas', descripcion='<script>alert(1)</script>', precio=100, stock=1)
        r = self.client.get('/')
        self.assertNotContains(r, '<script>alert(1)</script>')
        self.assertContains(r, '&lt;script&gt;alert(1)&lt;/script&gt;')

    def test_inyeccion_en_el_registro_de_clientes(self):
        r = self.client.post('/registro/', {**REGISTRO, 'first_name': '<script>x</script>', 'direccion': "Calle 1'; DROP TABLE x;--"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(User.objects.filter(username='maria.flores').count(), 0)

    # ---- JWT manipulado
    def test_token_con_algoritmo_none_se_rechaza(self):
        import base64
        b64 = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b'=').decode()
        falso = '.'.join([b64({'alg': 'none', 'typ': 'JWT'}),
                          b64({'token_type': 'access', 'user_id': self.usuario.id, 'exp': 9999999999,
                               'jti': 'x', 'sid': str(self.sesion_api.sid)}), ''])
        r = self.bearer(falso).get('/api/productos/')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'token_invalido'))

    def test_token_con_el_payload_modificado_se_rechaza(self):
        encabezado, carga, firma = self.access.split('.')
        import base64
        datos = json.loads(base64.urlsafe_b64decode(carga + '=' * (-len(carga) % 4)))
        datos['user_id'] = 999
        nueva = base64.urlsafe_b64encode(json.dumps(datos).encode()).rstrip(b'=').decode()
        r = self.bearer(f'{encabezado}.{nueva}.{firma}').get('/api/productos/')
        self.assertEqual((r.status_code, r.json()['codigo']), (401, 'token_invalido'))

    def test_encabezado_authorization_con_inyeccion_se_rechaza(self):
        for valor in ["' OR '1'='1' --", '"; DROP TABLE productos_sesion; --', '<script>alert(1)</script>']:
            r = self.bearer(valor).get('/api/productos/')
            self.assertEqual(r.status_code, 401, valor)
        self.assertTrue(Sesion.objects.exists())

    # ---- inyección de campos (mass assignment) y escalada de privilegios
    def test_campos_extra_no_se_pueden_inyectar(self):
        r = self.api.post('/api/productos/', {**VALIDO, 'id': 999999, 'creado': '2000-01-01T00:00:00',
                                              'is_staff': True, 'is_superuser': True}, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertNotEqual(r.json()['producto']['id'], 999999)
        self.assertFalse(Producto.objects.filter(id=999999).exists())
        self.assertFalse(User.objects.filter(is_superuser=True).exists())

    def test_registro_no_permite_crear_administradores(self):
        self.client.post('/registro/', {**REGISTRO, 'is_staff': 'on', 'is_superuser': 'on'})
        u = User.objects.get(username='maria.flores')
        self.assertFalse(u.is_staff or u.is_superuser)

    # ---- sin autorización: todos los métodos
    def test_ningun_metodo_funciona_sin_autorizacion_y_no_cambia_nada(self):
        p = Producto.objects.create(nombre='Lirios', precio=100, stock=1)
        casos = [('post', '/api/productos/', VALIDO), ('put', f'/api/productos/{p.id}/', VALIDO),
                 ('delete', f'/api/productos/{p.id}/', None), ('get', '/api/productos/', None),
                 ('get', f'/api/productos/{p.id}/', None), ('get', '/api/mi-cuenta/', None),
                 ('post', '/api/logout/', None)]
        for metodo, url, cuerpo in casos:
            r = getattr(self.anonimo, metodo)(url, cuerpo, format='json') if cuerpo else getattr(self.anonimo, metodo)(url)
            self.assertEqual(r.status_code, 401, f'{metodo.upper()} {url}')
        p.refresh_from_db()
        self.assertEqual((p.nombre, self.total_productos()), ('Lirios', 1))

    # ---- datos incompletos
    def test_post_con_datos_incompletos_responde_400_con_el_detalle(self):
        casos = {
            'cuerpo vacío': ({}, {'nombre', 'precio', 'stock'}),
            'sin nombre': ({k: v for k, v in VALIDO.items() if k != 'nombre'}, {'nombre'}),
            'sin precio': ({k: v for k, v in VALIDO.items() if k != 'precio'}, {'precio'}),
            'sin stock': ({k: v for k, v in VALIDO.items() if k != 'stock'}, {'stock'}),
            'campos en blanco': ({**VALIDO, 'nombre': '   ', 'precio': '', 'stock': ''}, {'nombre', 'precio', 'stock'}),
            'valores nulos': ({**VALIDO, 'nombre': None, 'precio': None, 'stock': None}, {'nombre', 'precio', 'stock'}),
        }
        for nombre, (cuerpo, esperados) in casos.items():
            r = self.api.post('/api/productos/', cuerpo, format='json')
            self.assertEqual(r.status_code, 400, nombre)
            self.assertTrue(esperados <= set(r.json()['errores']), f'{nombre}: {r.json()}')
        self.assertEqual(self.total_productos(), 0)

    def test_put_incompleto_responde_400_y_no_modifica(self):
        p = Producto.objects.create(nombre='Lirios', precio=100, stock=1)
        r = self.api.put(f'/api/productos/{p.id}/', {'nombre': 'Solo nombre'}, format='json')
        self.assertEqual(r.status_code, 400)
        p.refresh_from_db()
        self.assertEqual((p.nombre, p.stock), ('Lirios', 1))

    def test_endpoints_de_token_con_datos_incompletos(self):
        self.assertEqual(self.anonimo.post('/api/token/', {'username': 'admin'}, format='json').status_code, 400)
        self.assertEqual(self.anonimo.post('/api/token/', {'password': CLAVE}, format='json').status_code, 400)
        self.assertEqual(self.anonimo.post('/api/token/refresh/', {}, format='json').status_code, 400)
        self.assertEqual(self.anonimo.post('/api/token/verify/', {}, format='json').status_code, 400)

    def test_json_mal_formado_responde_400(self):
        r = self.api.post('/api/productos/', '{ "nombre": ', content_type='application/json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('JSON', r.json()['error'])


# ===========================================================================
# SWAGGER / OpenAPI
# ===========================================================================
class SwaggerTests(BaseApiTest):
    def esquema(self):
        return self.anonimo.get('/api/schema/?format=json').json()

    def test_la_documentacion_es_publica(self):
        for url in ['/api/schema/', '/api/docs/', '/api/redoc/']:
            self.assertEqual(self.anonimo.get(url).status_code, 200, url)

    def test_swagger_ui_carga_desde_el_propio_proyecto(self):
        r = self.client.get('/api/docs/')
        self.assertContains(r, 'swagger-ui')
        self.assertContains(r, 'drf_spectacular_sidecar')                    # sin depender de internet

    def test_documenta_todos_los_endpoints_y_metodos(self):
        rutas = self.esquema()['paths']
        esperado = {
            '/api/token/': ['post'], '/api/token/refresh/': ['post'], '/api/token/verify/': ['post'],
            '/api/logout/': ['post'], '/api/mi-cuenta/': ['get'],
            '/api/productos/': ['get', 'post'],
            '/api/productos/{producto_id}/': ['get', 'put', 'delete'],
        }
        for ruta, metodos in esperado.items():
            self.assertIn(ruta, rutas)
            for m in metodos:
                self.assertIn(m, rutas[ruta], f'{m.upper()} {ruta}')

    def test_documenta_el_esquema_jwt_bearer(self):
        esquemas = self.esquema()['components']['securitySchemes']
        self.assertEqual(esquemas['jwtAuth']['scheme'], 'bearer')
        self.assertEqual(esquemas['jwtAuth']['bearerFormat'], 'JWT')

    def test_los_endpoints_protegidos_exigen_jwt_y_el_login_no(self):
        rutas = self.esquema()['paths']
        self.assertIn({'jwtAuth': []}, rutas['/api/productos/']['get']['security'])
        self.assertIn({'jwtAuth': []}, rutas['/api/logout/']['post']['security'])
        self.assertNotIn({'jwtAuth': []}, rutas['/api/token/']['post'].get('security', []))
        self.assertNotIn({'jwtAuth': []}, rutas['/api/token/refresh/']['post'].get('security', []))

    def test_documenta_cuerpos_y_codigos_de_respuesta(self):
        rutas = self.esquema()['paths']
        post = rutas['/api/productos/']['post']
        self.assertIn('requestBody', post)
        self.assertTrue({'201', '400', '401', '403'} <= set(post['responses']))
        self.assertTrue({'200', '400', '401', '404'} <= set(rutas['/api/productos/{producto_id}/']['put']['responses']))
        self.assertIn('204', rutas['/api/productos/{producto_id}/']['delete']['responses'])
        self.assertIn('requestBody', rutas['/api/token/']['post'])

    def test_los_endpoints_estan_agrupados_por_etiquetas(self):
        rutas = self.esquema()['paths']
        self.assertEqual(rutas['/api/productos/']['get']['tags'], ['Productos'])
        self.assertEqual(rutas['/api/token/']['post']['tags'], ['Autenticación'])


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
        self.entrar_web()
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
        self.entrar_web()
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