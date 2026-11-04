from django.urls import path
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

    # API REST
    path('api/login/', api.LoginApiView.as_view(), name='api_login'),
    path('api/logout/', api.LogoutApiView.as_view(), name='api_logout'),
    path('api/productos/', api.ProductosApiView.as_view(), name='api_productos'),
    path('api/productos/<int:producto_id>/', api.ProductoDetalleApiView.as_view(), name='api_producto_detalle'),
]