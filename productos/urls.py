from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView
from . import views, api

urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('panel/', views.panel_admin, name='panel_admin'),
    path('crear/', views.crear_producto, name='crear_producto'),
    path('editar/<int:producto_id>/', views.editar_producto, name='editar_producto'),
    path('eliminar/<int:producto_id>/', views.eliminar_producto, name='eliminar_producto'),
    path('comprar/<int:producto_id>/', views.comprar_producto, name='comprar_producto'),

    # Inicio y cierre de sesión (web)
    path('login/', views.login_pagina, name='login_pagina'),                  # administradores
    path('cliente/login/', views.login_cliente, name='login_cliente'),         # clientes
    path('logout/', views.cerrar_sesion, name='cerrar_sesion'),
    path('registro/', views.registro, name='registro'),
    path('cuenta/', views.cuenta, name='cuenta'),

    # Sesiones (solo administradores)
    path('panel/sesiones/', views.sesiones_admin, name='sesiones_admin'),
    path('panel/sesiones/<uuid:sid>/revocar/', views.revocar_sesion, name='revocar_sesion'),

    # API REST: JWT
    path('api/token/', api.TokenObtenerApiView.as_view(), name='api_token'),
    path('api/token/refresh/', api.TokenRefrescarApiView.as_view(), name='api_token_refresh'),
    path('api/token/verify/', api.TokenVerificarApiView.as_view(), name='api_token_verify'),
    path('api/logout/', api.LogoutApiView.as_view(), name='api_logout'),
    path('api/mi-cuenta/', api.MiCuentaApiView.as_view(), name='api_mi_cuenta'),

    # API REST: productos
    path('api/productos/', api.ProductosApiView.as_view(), name='api_productos'),
    path('api/productos/<int:producto_id>/', api.ProductoDetalleApiView.as_view(), name='api_producto_detalle'),

    # Documentación de la API (Swagger / OpenAPI)
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger'),
    path('api/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
]
