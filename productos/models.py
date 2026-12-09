import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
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


class Sesion(models.Model):
    """
    Una sesión de usuario (web o API). Es la tabla que administra las sesiones y los JWT:

      - Cada token (access y refresh) lleva dentro el campo 'sid' = esta sesión.
      - Si la sesión se revoca o vence, TODOS sus tokens dejan de servir (web y API).
      - Se guarda el identificador (jti) del refresh vigente y del último access emitido.
    """
    ORIGENES = [('web', 'Web'), ('api', 'API')]

    sid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='sesiones')
    origen = models.CharField(max_length=3, choices=ORIGENES, default='web')

    refresh_jti = models.CharField(max_length=64, blank=True)     # identificador del refresh token vigente
    access_jti = models.CharField(max_length=64, blank=True)      # identificador del último access emitido

    ip = models.GenericIPAddressField(null=True, blank=True)
    navegador = models.CharField(max_length=200, blank=True)

    creada = models.DateTimeField(auto_now_add=True)
    expira = models.DateTimeField()
    ultimo_acceso = models.DateTimeField(null=True, blank=True)

    revocada = models.BooleanField(default=False)
    revocada_en = models.DateTimeField(null=True, blank=True)
    motivo_revocacion = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ['-creada']
        verbose_name_plural = 'sesiones'

    def __str__(self):
        return f'Sesión {self.origen} de {self.usuario.username} ({self.estado})'

    @property
    def estado(self):
        if self.revocada:
            return 'revocada'
        if self.expira <= timezone.now():
            return 'expirada'
        return 'activa'

    @property
    def activa(self):
        return self.estado == 'activa'

    def revocar(self, motivo='logout'):
        if not self.revocada:
            self.revocada = True
            self.revocada_en = timezone.now()
            self.motivo_revocacion = motivo[:60]
            self.save(update_fields=['revocada', 'revocada_en', 'motivo_revocacion'])
