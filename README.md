# Florería Flowery — Django + MySQL + API REST con token (EVA03)

## 1. Despliegue paso a paso (Windows)

1. **Instalar Python 3.12** (en CMD): `winget install Python.Python.3.12`. Al terminar, cerrar CMD y abrir uno nuevo.
2. **Clonar el proyecto** dentro de una carpeta que tú crees: `git clone <URL_DE_TU_REPOSITORIO>`
3. **Entrar a la carpeta del proyecto** (donde está `manage.py`): `cd ruta\del\proyecto\floreria`
4. **Crear el entorno virtual con Python 3.12**: `py -3.12 -m venv venv`
5. **Activarlo**: `venv\Scripts\activate`  (debe aparecer `(venv)` al inicio de la línea)
6. **Instalar las dependencias**: `pip install -r requirements.txt`
7. **Asegurar las versiones** (ya vienen en requirements, solo si algo falla):
   `python -m pip install Django==5.0.14 djangorestframework==3.15.2`
8. **Levantar MySQL en XAMPP** (botón Start en MySQL) y **crear la base de datos** en phpMyAdmin o Workbench:
   `CREATE DATABASE IF NOT EXISTS floreria_db CHARACTER SET utf8mb4 COLLATE utf8mb4_general_ci;`
   (usuario `root`, sin contraseña, `localhost:3306`; se cambia en `floreria/settings.py` si es distinto)
9. **Migrar las tablas**: `python manage.py migrate`
   Crea las tablas de la app, la de usuarios y la de tokens (`authtoken_token`). Se ven con `SHOW TABLES;`
10. **Crear el usuario para iniciar sesión**: `python manage.py createsuperuser`
11. **Levantar la app**: `python manage.py runserver`

- Tienda pública: http://127.0.0.1:8000/
- **Administrador** (botón Admin): http://127.0.0.1:8000/login/  →  panel http://127.0.0.1:8000/panel/
- **Cliente**: http://127.0.0.1:8000/cliente/login/, crear cuenta http://127.0.0.1:8000/registro/, mi cuenta http://127.0.0.1:8000/cuenta/

Pruebas automáticas (login, token, validaciones y los 4 métodos de la API): `python manage.py test`

## 2. Cómo funciona el login y el token

**El token se guarda en la base de datos y nunca se guarda en el navegador.**

1. En `/login/` el usuario escribe su usuario y contraseña en un formulario normal (con protección CSRF).
2. El servidor revisa las credenciales. Si son incorrectas, muestra el error en la misma página.
3. Si son correctas, Django abre la **sesión** (cookie `sessionid`, marcada `HttpOnly`: JavaScript no puede leerla)
   y **genera el token, que queda guardado en la tabla `authtoken_token` de MySQL**. El token no se envía a la página:
   en F12 → Application, *Session Storage* y *Local Storage* quedan vacíos y no aparece en el HTML.
4. Las vistas del panel (`/panel/`, `/crear/`, `/editar/..`, `/eliminar/..`) usan `@login_required`:
   sin sesión redirigen a `/login/`.
5. **Cerrar sesión** (`/logout/`) cierra la sesión y **elimina el token** de la base de datos.

**La API (Postman, curl u otra aplicación)** no usa la sesión: obtiene el token con `POST /api/login/`
(usuario y contraseña en JSON) y lo envía en cada petición con el encabezado

```
Authorization: Token <tu_token>
```

- Sin encabezado → `401` "Falta el token..."
- Token falso o eliminado → `401` "Token inválido..."

Para mostrar que el token está en la base de datos: `SELECT * FROM authtoken_token;`

## 2.1 Dos entradas separadas: administrador y cliente

| | Administrador | Cliente |
| --- | --- | --- |
| **Entrada** | Botón **Admin** → `/login/` | **Iniciar sesión** / **Crear cuenta** → `/cliente/login/`, `/registro/` |
| **Cómo se crea** | `python manage.py createsuperuser` | Formulario de `/registro/` |
| **Qué puede hacer** | Panel: crear, editar y eliminar productos. API con token | **Comprar** y editar su cuenta en `/cuenta/` |
| **No puede** | Comprar | Entrar al panel, modificar productos ni usar la API (403) |

Cada cuenta solo entra por su puerta: un cliente que intenta entrar por `/login/` recibe "solo para administradores",
y un administrador que entra por `/cliente/login/` recibe un aviso. Se revisa `is_staff` en el servidor
(`@solo_staff` en el panel y `IsAdminUser` en la API).

**Comprar exige sesión de cliente.** Sin sesión, el producto muestra "Inicia sesión para comprar". Al comprar se
descuenta el stock y el mensaje de confirmación incluye la dirección de despacho de la cuenta.

**Datos de la cuenta:** usuario, nombre, apellido, correo, contraseña, teléfono, dirección, comuna y, de forma
opcional, una tarjeta. Cada dato se valida (largo, formato, letras repetidas, correo y usuario únicos,
contraseña segura con los validadores de Django). Las contraseñas se guardan con hash, nunca en texto plano.

**La tarjeta y la seguridad.** Guardar el número completo de una tarjeta en la base de datos es una mala práctica
(si la base se filtra, se filtran las tarjetas) y la norma PCI-DSS lo prohíbe. Por eso:
- Se valida el número con el algoritmo de Luhn, la marca (Visa, Mastercard, Amex), el titular y el vencimiento.
- **Solo se guardan** la marca, los **últimos 4 dígitos**, el titular y el vencimiento (ej. `**** **** **** 1111`).
- El número completo **no se guarda**, y **nunca se pide el CVV**.
- El número no vuelve a escribirse en la página aunque el formulario tenga errores.
- Para exigir la tarjeta en el registro: `TARJETA_OBLIGATORIA = True` en `productos/forms.py`.

Para pruebas usa números de prueba oficiales, por ejemplo Visa `4111 1111 1111 1111` o Mastercard
`5555 5555 5555 4444`, con un vencimiento futuro (ej. `12/35`). No uses tarjetas reales.

## 3. API REST de productos (todo en JSON)

| Método | URL | Qué hace | Respuestas |
| --- | --- | --- | --- |
| POST | `/api/login/` | Entrega el token | 200, 400, 401 |
| POST | `/api/logout/` | Elimina el token | 200, 401 |
| GET | `/api/productos/` | Lista los productos | 200 |
| GET | `/api/productos/<id>/` | Consulta uno por ID | 200, 404 |
| POST | `/api/productos/` | Crea un producto | 201, 400 |
| PUT | `/api/productos/<id>/` | Actualiza un producto | 200, 400, 404 |
| DELETE | `/api/productos/<id>/` | Elimina un producto | 204, 404 |

Campos de un producto: `nombre` (obligatorio, 3-60), `descripcion` (hasta 300), `tipo_flor` (3-30, solo letras),
`precio` (obligatorio, mayor que 0), `stock` (obligatorio, entero de 0 a 10.000), `disponible` (true/false).
La API usa **las mismas validaciones** que los formularios de la web (`ProductoForm`), por eso un dato
inválido nunca se guarda. Los errores se devuelven así:

```json
{"error": "Datos inválidos.", "errores": {"precio": ["El precio debe ser mayor que cero."]}}
```

### Ejemplos con curl (Windows, cmd)

```
curl -X POST http://127.0.0.1:8000/api/login/ -H "Content-Type: application/json" -d "{\"username\":\"admin\",\"password\":\"TU_CLAVE\"}"

curl http://127.0.0.1:8000/api/productos/ -H "Authorization: Token TU_TOKEN"

curl http://127.0.0.1:8000/api/productos/1/ -H "Authorization: Token TU_TOKEN"

curl -X POST http://127.0.0.1:8000/api/productos/ -H "Authorization: Token TU_TOKEN" -H "Content-Type: application/json" -d "{\"nombre\":\"Rosas rojas\",\"tipo_flor\":\"Rosa\",\"precio\":15000,\"stock\":10}"

curl -X PUT http://127.0.0.1:8000/api/productos/1/ -H "Authorization: Token TU_TOKEN" -H "Content-Type: application/json" -d "{\"nombre\":\"Rosas rojas\",\"tipo_flor\":\"Rosa\",\"precio\":16000,\"stock\":8}"

curl -X DELETE http://127.0.0.1:8000/api/productos/1/ -H "Authorization: Token TU_TOKEN"
```

Casos de error para mostrar: la misma petición sin el encabezado (401), con un token inventado (401),
un ID que no existe (404), un precio de `-5` o un nombre `"Rrrrosas"` (400).
También sirve Postman o Thunder Client con los mismos datos.

## 4. Archivos nuevos o modificados en esta evaluación

- `productos/models.py` — modelo `Cliente` (datos de la cuenta y últimos 4 dígitos de la tarjeta).
- `productos/forms.py` — validaciones de registro, perfil y tarjeta (`RegistroForm`, `PerfilForm`, `TarjetaForm`).
- `productos/templates/productos/registro.html` y `cuenta.html` — crear cuenta y "Mi cuenta".
- `productos/api.py` — vistas de la API (login, logout, productos) y mensajes de error en español.
- `productos/views.py` — `@login_required` en el panel y el CRUD; vistas `login_pagina` y `cerrar_sesion`.
- `productos/urls.py` — rutas de login, logout y `/api/...`.
- `productos/templates/productos/login.html` — pantalla de inicio de sesión (formulario del servidor, sin JavaScript).
- `productos/templates/productos/panel_admin.html` — botón "Cerrar sesión".
- `floreria/settings.py` — `rest_framework`, `authtoken`, configuración de la API y `LOGIN_URL`.
- `productos/tests.py` — pruebas automáticas.
- `requirements.txt` — se agrega `djangorestframework`.

La página pública y la compra siguen funcionando sin iniciar sesión.

## 5. Git: ramas por integrante y Merge

Cada integrante trabaja en su rama, con commits descriptivos de lo que hizo realmente:

```
git checkout -b rama-integrante1
git add .
git commit -m "Agrega login con token y cierre de sesión"
git push -u origin rama-integrante1
```

Para integrar (en la rama principal):

```
git checkout main
git pull
git merge rama-integrante1
git merge rama-integrante2
git push origin main
```

Si hay conflicto, Git marca el archivo con `<<<<<<<`, `=======` y `>>>>>>>`: se edita dejando
el código correcto de ambos lados, luego `git add archivo` y `git commit`.
