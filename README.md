# Florería Flowery — Django + MySQL + API REST con JWT (EVA04)

## 1. Despliegue paso a paso (Windows)

1. **Python 3.12** (en CMD): `winget install Python.Python.3.12`. Cerrar CMD y abrir uno nuevo.
2. **Clonar el proyecto** en una carpeta: `git clone <URL_DEL_REPOSITORIO>`
3. **Entrar a la carpeta del proyecto** (donde está `manage.py`): `cd ruta\del\proyecto\floreria`
4. **Crear el entorno virtual** (afuera o al lado del proyecto): `py -3.12 -m venv venv`
5. **Activarlo**: `venv\Scripts\activate`  (debe aparecer `(venv)`)
6. **Instalar las dependencias**: `pip install -r requirements.txt`
7. **MySQL en XAMPP**: botón Start en MySQL, y crear la base de datos (phpMyAdmin → SQL):
   `CREATE DATABASE IF NOT EXISTS floreria_db CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;`
   (usuario `root`, sin contraseña, `localhost:3306`; se cambia en `floreria/settings.py`)
8. **Crear las tablas**: `python manage.py migrate`  (aplica la `0004_sesion`: tabla `productos_sesion`)
9. **Crear el administrador**: `python manage.py createsuperuser`
10. **Levantar la app**: `python manage.py runserver`

| Qué | Dirección |
| --- | --- |
| Tienda | http://127.0.0.1:8000/ |
| Administrador (botón Admin) | http://127.0.0.1:8000/login/ → panel `/panel/` |
| Sesiones activas (administrador) | http://127.0.0.1:8000/panel/sesiones/ |
| Cliente | `/cliente/login/`, `/registro/`, `/cuenta/` |
| **Swagger** | http://127.0.0.1:8000/api/docs/ |
| Redoc / esquema OpenAPI | `/api/redoc/` · `/api/schema/` |

Pruebas automáticas (127): `python manage.py test`
Pruebas de la API en Postman: ver la sección 6.

---

## 2. Autenticación con JWT

Se usan **dos tokens**, ambos JWT firmados (librería `djangorestframework-simplejwt`):

| Token | Duración | Para qué sirve |
| --- | --- | --- |
| **Access token** | 15 minutos | Autoriza cada solicitud. Se envía como `Authorization: Bearer <access>` |
| **Refresh token** | 7 días (lo que dura la sesión) | Solo sirve para pedir un access token nuevo |

Cada token lleva dentro el campo `sid`: el identificador de su **sesión** en la base de datos.
Si la sesión se revoca o vence, **todos sus tokens dejan de servir** (web y API).

### Endpoints de autenticación

| Método | URL | Qué hace |
| --- | --- | --- |
| POST | `/api/token/` | Usuario + contraseña → access + refresh. Registra la sesión |
| POST | `/api/token/refresh/` | Refresh token → access token nuevo |
| POST | `/api/token/verify/` | Indica si un token es válido (firma, vencimiento, tipo, sesión activa) |
| POST | `/api/logout/` | **Revoca** la sesión del access token enviado |
| GET | `/api/mi-cuenta/` | Datos del dueño del token (administrador o cliente) |

### Errores de token (siempre 401, con un código)

| Código | Cuándo ocurre |
| --- | --- |
| `token_ausente` | No se envió el encabezado Authorization |
| `formato_invalido` | El encabezado no es `Bearer <token>` |
| `token_invalido` | Token mal formado, alterado o con firma falsa |
| `token_vencido` | El token expiró (si es un access: renovar con el refresh) |
| `token_tipo_incorrecto` | Se usó un refresh como access, o al revés |
| `sesion_invalida` / `sesion_revocada` / `sesion_expirada` | La sesión del token no existe, fue cerrada/revocada o venció |
| `usuario_inactivo` | La cuenta fue desactivada |

Un token válido de una cuenta que **no es administrador** recibe `403 sin_permiso` en los endpoints de productos.

**Para demostrar un token vencido**, arrancar el servidor con un access de 20 segundos:
```
set FLOWERY_ACCESS_SEGUNDOS=20
python manage.py runserver
```
Hacer login, esperar 20 s, y la API responde `401 token_vencido`; con `/api/token/refresh/` se obtiene uno nuevo.

---

## 3. Sesiones y cookies persistentes (web)

Al iniciar sesión en la web (administrador o cliente):
1. Se **registra una fila en la tabla `productos_sesion`** (usuario, origen web/API, IP, navegador, inicio,
   expiración, último acceso, identificadores `jti` del refresh y del access, estado de revocación).
2. Se entregan el access y el refresh token en **cookies persistentes** (`flowery_access` 15 min,
   `flowery_refresh` 7 días), marcadas **HttpOnly** (JavaScript no puede leerlas), `SameSite=Lax`.
   No se usa `sessionStorage` ni `localStorage`.

**La sesión sobrevive al cerrar la pestaña o el navegador** mientras no expire ni sea revocada: si al volver
el access ya venció, el servidor usa el refresh token para renovarlo solo (sin pedir login otra vez).

**Cerrar y revocar**
- *Cerrar sesión* (botón del panel o de Mi cuenta): marca la sesión como revocada en la BD y borra las cookies.
  Aunque alguien hubiera copiado las cookies, ya no sirven.
- *Revocar* (panel → **Sesiones**): el administrador ve todas las sesiones (web y API) y puede revocar cualquiera;
  los tokens de esa sesión mueren al instante.

## 4. Decorador personalizado `@sesion_requerida`

Está en `productos/decoradores.py`. Protege las vistas HTML y **comprueba la sesión antes de ejecutar la vista**:
cookies JWT válidas **y** fila activa en `productos_sesion` (no revocada ni vencida). Si no hay sesión válida,
no deja pasar: muestra un aviso y redirige al login recordando la página pedida (`?next=`).

```python
@sesion_requerida(solo_admin=True)                  # panel, CRUD y sesiones: solo administradores
@sesion_requerida(login_url='login_cliente')        # Mi cuenta y comprar: clientes
```

Usa `functools.wraps`, por lo que conserva el nombre de la vista. `middleware.py` además deja al usuario en
`request.user` para que las plantillas muestren los accesos correctos.

---

## 5. API REST de productos

Todas las respuestas son JSON. Requieren `Authorization: Bearer <access>` de un **administrador**.

| Método | URL | Función | Códigos |
| --- | --- | --- | --- |
| GET | `/api/productos/` | Listar productos | 200, 401, 403 |
| GET | `/api/productos/<id>/` | Consultar por ID | 200, 401, 403, 404 |
| POST | `/api/productos/` | Crear | 201, 400, 401, 403 |
| PUT | `/api/productos/<id>/` | Actualizar | 200, 400, 401, 403, 404 |
| DELETE | `/api/productos/<id>/` | Eliminar | 204, 401, 403, 404 |

Los datos se validan con las mismas reglas del formulario web (`ProductoForm`): nombre único de 3 a 60 caracteres sin letras
repetidas en exceso, tipo de flor solo letras (3 a 30), precio mayor que 0, stock entero de 0 a 10.000, descripción hasta 300.
Errores de datos: `400 {"error": "Datos inválidos.", "errores": {"campo": ["..."]}}`.

## 6. Swagger y Postman

**Swagger** (`/api/docs/`, generado con `drf-spectacular`; funciona sin internet): documenta cada endpoint con método, ruta,
parámetros, cuerpo de la solicitud, respuestas y códigos HTTP. Para probar los endpoints protegidos:
1. En `POST /api/token/` → *Try it out* → *Execute* y copiar el `access`.
2. Botón **Authorize** → pegar el access (solo el código, sin la palabra Bearer).
3. Probar los endpoints; cuando venza, renovar con `/api/token/refresh/`.

**Postman** (carpeta `postman/`):
1. Importar `Floreria_EVA04.postman_collection.json` y `Floreria_EVA04.postman_environment.json`.
2. Elegir el entorno *Florería Flowery (local)* y escribir en él `username` y `password` del administrador
   (y `cliente_user` / `cliente_pass` de un cliente creado en `/registro/`, para el caso 403).
3. Ejecutar por orden (o con *Run collection*):
   1. **Autenticación**: login, verificar, renovar y mi cuenta (guarda access y refresh solos).
   2. **Productos**: GET (lista y por ID), POST, PUT, DELETE.
   3. **Casos de error**: sin token, token inválido, clave incorrecta, datos inválidos, 404 y token de cliente (403).
   4. **Seguridad**: sin autorización (POST, PUT, DELETE, mi-cuenta y logout sin token), token manipulado, datos incompletos
      (cuerpo vacío, sin precio, sin stock, PUT parcial, JSON mal formado) e inyecciones (SQL en login, nombre, tipo de flor,
      URL y encabezado; XSS; campos extra como `id` o `is_staff`).
   5. **Cerrar sesión**: revoca la sesión y comprueba que access y refresh dejan de servir.

   **53 solicitudes con 88 verificaciones automáticas** (`pm.test`).

## Seguridad

- **Inyección SQL:** todas las consultas usan el ORM de Django (consultas parametrizadas); no hay SQL escrito a mano. Además los campos
  de texto se validan: nombre y tipo de flor rechazan símbolos como `'`, `;` o `--`.
- **XSS:** las plantillas escapan el HTML automáticamente y la descripción no acepta `<` ni `>`.
- **JWT manipulado o falsificado:** solo se acepta HS256 con la clave del servidor; un token con otro algoritmo (`none`), con el contenido
  modificado o con firma falsa responde `401 token_invalido`.
- **Inyección de campos:** la API solo toma los campos permitidos; `id`, `creado`, `is_staff` o `is_superuser` enviados en el cuerpo se ignoran.
  El registro tampoco puede crear administradores.
- **Sin autorización:** ningún método de la API (GET, POST, PUT, DELETE) funciona sin access token, y un cliente recibe 403 en productos.
- **Datos incompletos:** responden `400` con el detalle de cada campo faltante y no se guarda nada.

---

## 7. Cuentas de cliente

- **Administrador**: botón Admin → `/login/`. Se crea con `createsuperuser`. Panel, sesiones y API.
- **Cliente**: `/registro/` y `/cliente/login/`. Compra y administra su cuenta en `/cuenta/`. No puede entrar al panel ni modificar productos.
- Comprar exige sesión de cliente (tope de 90 unidades por compra; descuenta el stock de forma segura con `transaction.atomic()`).
- **Tarjeta:** se valida (Luhn, marca, titular, vencimiento) pero **solo se guardan marca, últimos 4 dígitos, titular y vencimiento**.
  El número completo no se guarda y nunca se pide el CVV. Para pruebas: Visa `4111 1111 1111 1111`, vencimiento `12/35`.

## 8. Archivos importantes

| Archivo | Contenido |
| --- | --- |
| `productos/models.py` | `Producto`, `Cliente`, **`Sesion`** |
| `productos/autenticacion.py` | Emisión y validación de JWT, renovación, cookies, autenticación de la API |
| `productos/decoradores.py` | `@sesion_requerida` |
| `productos/middleware.py` | Usuario de la sesión en `request.user` y manejo de cookies |
| `productos/api.py` | Endpoints de la API (JWT y productos) |
| `productos/documentacion.py`, `schema.py` | Serializadores y esquema JWT para Swagger |
| `productos/views.py` | Vistas web: logins, registro, cuenta, panel, sesiones |
| `productos/tests.py` | 127 pruebas automáticas |
| `postman/` | Colección y entorno de Postman |

## 9. Git: ramas, commits y Merge

Cada integrante trabaja en su rama con commits que describan lo que hizo realmente:
```
git checkout -b rama-integrante
git add .
git commit -m "Descripción de lo que se hizo"
git push -u origin rama-integrante

git checkout master
git pull
git merge rama-integrante1
git merge rama-integrante2
git push origin master
```
Si hay conflicto, Git marca el archivo con `<<<<<<<`, `=======` y `>>>>>>>`: se deja el código correcto de ambos lados,
luego `git add archivo` y `git commit`.
