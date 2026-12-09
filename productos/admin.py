from django.contrib import admin

from .models import Cliente, Producto, Sesion


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'precio', 'stock', 'disponible')


@admin.register(Cliente)
class ClienteAdmin(admin.ModelAdmin):
    # Nunca hay número completo de tarjeta en la base: solo los últimos 4 dígitos
    list_display = ('usuario', 'telefono', 'comuna', 'tarjeta_marca', 'tarjeta_ultimos4')


@admin.register(Sesion)
class SesionAdmin(admin.ModelAdmin):
    list_display = ('usuario', 'origen', 'creada', 'expira', 'revocada')
    readonly_fields = ('sid', 'refresh_jti', 'access_jti')
