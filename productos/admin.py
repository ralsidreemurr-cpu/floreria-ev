from django.contrib import admin

from .models import Cliente, Producto


@admin.register(Producto)
class ProductoAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'precio', 'stock', 'disponible')


@admin.register(Cliente)
class ClienteAdmin(admin.ModelAdmin):
    # Nunca hay número completo de tarjeta en la base: solo los últimos 4 dígitos
    list_display = ('usuario', 'telefono', 'comuna', 'tarjeta_marca', 'tarjeta_ultimos4')
