"""
Serializadores usados SOLO para documentar la API en Swagger/OpenAPI
(describen los cuerpos de solicitud y las respuestas; la validación real la hace ProductoForm).
"""
from decimal import Decimal

from rest_framework import serializers


class ProductoEntradaSerializer(serializers.Serializer):
    nombre = serializers.CharField(min_length=3, max_length=60, help_text='3 a 60 caracteres, único, sin letras repetidas en exceso.')
    descripcion = serializers.CharField(max_length=300, required=False, allow_blank=True)
    tipo_flor = serializers.CharField(min_length=3, max_length=30, required=False, allow_blank=True, help_text='Solo letras.')
    precio = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal('0.01'), help_text='Mayor que 0 y hasta 9.999.999.')
    stock = serializers.IntegerField(min_value=0, max_value=10000)
    disponible = serializers.BooleanField(required=False, default=True)


class ProductoSalidaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    descripcion = serializers.CharField()
    tipo_flor = serializers.CharField()
    precio = serializers.FloatField()
    stock = serializers.IntegerField()
    imagen = serializers.URLField(allow_null=True)
    disponible = serializers.BooleanField()
    creado = serializers.DateTimeField()


class ProductoRespuestaSerializer(serializers.Serializer):
    mensaje = serializers.CharField()
    producto = ProductoSalidaSerializer()


class ErrorSerializer(serializers.Serializer):
    error = serializers.CharField()
    codigo = serializers.CharField(required=False, help_text='token_ausente, token_invalido, token_vencido, sesion_revocada, ...')


class ErrorValidacionSerializer(serializers.Serializer):
    error = serializers.CharField()
    errores = serializers.DictField(child=serializers.ListField(child=serializers.CharField()))


class MensajeSerializer(serializers.Serializer):
    mensaje = serializers.CharField()


class TokenSolicitudSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(style={'input_type': 'password'})


class TokenParSerializer(serializers.Serializer):
    access = serializers.CharField(help_text='Access token (corto). Se envía en Authorization: Bearer <access>.')
    refresh = serializers.CharField(help_text='Refresh token (largo). Solo sirve para pedir un access nuevo.')
    tipo = serializers.CharField(help_text='Siempre Bearer.')
    access_expira_en = serializers.IntegerField(help_text='Segundos de vida del access token.')
    refresh_expira_en = serializers.IntegerField(help_text='Segundos que le quedan a la sesión.')
    usuario = serializers.CharField()
    es_admin = serializers.BooleanField()


class RefreshSolicitudSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class AccessSerializer(serializers.Serializer):
    access = serializers.CharField()
    access_expira_en = serializers.IntegerField()


class VerificarSolicitudSerializer(serializers.Serializer):
    token = serializers.CharField(help_text='Un access token o un refresh token.')


class VerificarRespuestaSerializer(serializers.Serializer):
    valido = serializers.BooleanField()
    tipo = serializers.CharField(help_text='access o refresh')
    usuario = serializers.CharField()
    expira = serializers.DateTimeField()


class MiCuentaSerializer(serializers.Serializer):
    usuario = serializers.CharField()
    nombre = serializers.CharField()
    apellido = serializers.CharField()
    correo = serializers.CharField()
    es_admin = serializers.BooleanField()
    telefono = serializers.CharField(required=False)
    direccion = serializers.CharField(required=False)
    comuna = serializers.CharField(required=False)
    tarjeta = serializers.CharField(required=False, help_text='Siempre enmascarada: solo los últimos 4 dígitos.')
