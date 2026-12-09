from drf_spectacular.extensions import OpenApiAuthenticationExtension


class SesionJWTScheme(OpenApiAuthenticationExtension):
    """Le dice a Swagger cómo se autentica la API (aparece el botón Authorize)."""
    target_class = 'productos.autenticacion.SesionJWTAuthentication'
    name = 'jwtAuth'

    def get_security_definition(self, auto_schema):
        return {
            'type': 'http',
            'scheme': 'bearer',
            'bearerFormat': 'JWT',
            'description': 'Access token JWT. Se obtiene en POST /api/token/ y se envía en el '
                           'encabezado Authorization: Bearer <access>.',
        }
