"""
URL configuration for floreria project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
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
    path('api/mi-token/', api.MiTokenApiView.as_view(), name='api_mi_token'),
    path('api/mi-cuenta/', api.MiCuentaApiView.as_view(), name='api_mi_cuenta'),
    path('api/productos/', api.ProductosApiView.as_view(), name='api_productos'),
    path('api/productos/<int:producto_id>/', api.ProductoDetalleApiView.as_view(), name='api_producto_detalle'),
]