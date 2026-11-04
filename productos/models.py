from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator


class Producto(models.Model):
    nombre = models.CharField(max_length=100)
    descripcion = models.TextField(blank=True)
    precio = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0.01)]
    )
    stock = models.PositiveIntegerField(default=0)
    tipo_flor = models.CharField(max_length=50, blank=True)
    imagen = models.ImageField(upload_to='productos/', blank=True, null=True)
    disponible = models.BooleanField(default=True)
    creado = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.nombre

    def borrar_imagen(self):
        """Borra el archivo de la imagen del disco (si existe)."""
        if self.imagen:
            self.imagen.delete(save=False)

    def delete(self, *args, **kwargs):
        # Al eliminar el producto también se elimina su foto del disco
        self.borrar_imagen()
        super().delete(*args, **kwargs)


class Cliente(models.Model):
    """
    Datos de la cuenta de un cliente (el nombre, apellido y correo viven en el User de Django).

    IMPORTANTE: de la tarjeta NO se guarda el número completo ni el código de seguridad (CVV).
    Solo se guardan la marca, los últimos 4 dígitos, el titular y el vencimiento, que es lo que
    hace cualquier tienda para poder mostrar "Visa terminada en 1234" sin riesgo si la base se filtra.
    """
    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='cliente')
    telefono = models.CharField(max_length=15, blank=True)
    direccion = models.CharField(max_length=120, blank=True)
    comuna = models.CharField(max_length=50, blank=True)

    tarjeta_marca = models.CharField(max_length=20, blank=True)
    tarjeta_ultimos4 = models.CharField(max_length=4, blank=True)
    tarjeta_titular = models.CharField(max_length=60, blank=True)
    tarjeta_vencimiento = models.CharField(max_length=5, blank=True)   # formato MM/AA

    creado = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'Cliente {self.usuario.username}'

    @property
    def tiene_tarjeta(self):
        return bool(self.tarjeta_ultimos4)

    @property
    def tarjeta_enmascarada(self):
        return f'**** **** **** {self.tarjeta_ultimos4}' if self.tiene_tarjeta else ''

    def guardar_tarjeta(self, marca, ultimos4, titular, vencimiento):
        self.tarjeta_marca = marca
        self.tarjeta_ultimos4 = ultimos4
        self.tarjeta_titular = titular
        self.tarjeta_vencimiento = vencimiento

    def quitar_tarjeta(self):
        self.guardar_tarjeta('', '', '', '')
