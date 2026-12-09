import re
from datetime import date

from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from .models import Cliente, Producto

# 3 o más letras iguales seguidas (ej: "rrrosa", "Roooosas")
REPETIDAS = re.compile(r'([A-Za-zÁÉÍÓÚÜÑáéíóúüñ])\1{2,}', re.IGNORECASE)
# Caracteres NO permitidos en un nombre
NO_PERMITIDOS_NOMBRE = re.compile(r"[^\w\s\-.,'&()/]|_")
SOLO_LETRAS = re.compile(r"^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ\s\-]+$")

TAMANO_MAX_IMAGEN = 2 * 1024 * 1024  # 2 MB

# Límites de largo (cámbialos aquí y se aplican en todo el formulario)
NOMBRE_MIN, NOMBRE_MAX = 3, 60
DESCRIPCION_MAX = 300
TIPO_MIN, TIPO_MAX = 3, 30


def limpiar_espacios(texto):
    """Quita espacios al inicio/final y deja un solo espacio entre palabras."""
    return re.sub(r'\s+', ' ', texto or '').strip()


def validar_repetidas(texto, campo):
    m = REPETIDAS.search(texto)
    if m:
        raise forms.ValidationError(
            f'{campo}: hay una letra repetida demasiadas veces seguidas ("{m.group(0)}"). '
            'Revisa que no se haya quedado una tecla apretada.'
        )


class ProductoForm(forms.ModelForm):
    eliminar_imagen = forms.BooleanField(required=False, label='Quitar imagen actual')
    stock = forms.IntegerField(
        label='Stock',
        min_value=0,
        max_value=10000,
        widget=forms.NumberInput(attrs={'min': '0', 'max': '10000'}),
        error_messages={
            'required': 'El stock es obligatorio.',
            'invalid': 'El stock debe ser un número entero.',
            'min_value': 'El stock no puede ser negativo.',
            'max_value': 'El stock no puede superar las 10.000 unidades.',
        },
    )

    class Meta:
        model = Producto
        fields = ['nombre', 'descripcion', 'tipo_flor', 'precio', 'stock', 'imagen', 'disponible']
        widgets = {
            'nombre': forms.TextInput(attrs={'maxlength': NOMBRE_MAX, 'data-sin-repetir': '1', 'data-contador': '1'}),
            'descripcion': forms.Textarea(attrs={'maxlength': DESCRIPCION_MAX, 'data-sin-repetir': '1', 'data-contador': '1'}),
            'tipo_flor': forms.TextInput(attrs={'maxlength': TIPO_MAX, 'data-sin-repetir': '1', 'data-contador': '1'}),
            'precio': forms.NumberInput(attrs={'step': '0.01', 'min': '0.01'}),
            'imagen': forms.FileInput(attrs={'accept': 'image/png,image/jpeg,image/webp'}),
        }
        labels = {
            'nombre': 'Nombre',
            'descripcion': 'Descripción',
            'tipo_flor': 'Tipo de flor',
            'precio': 'Precio',
            'stock': 'Stock',
            'imagen': 'Imagen',
            'disponible': 'Disponible',
        }
        error_messages = {
            'nombre': {'required': 'El nombre es obligatorio.'},
            'precio': {
                'required': 'El precio es obligatorio.',
                'invalid': 'El precio debe ser un número válido.',
            },
            'stock': {
                'required': 'El stock es obligatorio.',
                'invalid': 'El stock debe ser un número entero.',
            },
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # El modelo permite 100/50, pero el formulario usa límites más estrictos
        self.fields['nombre'].max_length = NOMBRE_MAX
        self.fields['nombre'].widget.attrs['maxlength'] = NOMBRE_MAX
        self.fields['tipo_flor'].max_length = TIPO_MAX
        self.fields['tipo_flor'].widget.attrs['maxlength'] = TIPO_MAX

    def clean_nombre(self):
        nombre = limpiar_espacios(self.cleaned_data.get('nombre'))
        if len(nombre) < NOMBRE_MIN:
            raise forms.ValidationError(f'El nombre debe tener al menos {NOMBRE_MIN} caracteres.')
        if len(nombre) > NOMBRE_MAX:
            raise forms.ValidationError(f'El nombre no puede superar los {NOMBRE_MAX} caracteres.')
        if NO_PERMITIDOS_NOMBRE.search(nombre):
            raise forms.ValidationError('El nombre contiene caracteres no permitidos.')
        if not re.search(r'[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]', nombre):
            raise forms.ValidationError('El nombre debe incluir letras, no solo números.')
        validar_repetidas(nombre, 'Nombre')

        # No permitir nombres duplicados (sin importar mayúsculas)
        repetido = Producto.objects.filter(nombre__iexact=nombre)
        if self.instance.pk:
            repetido = repetido.exclude(pk=self.instance.pk)
        if repetido.exists():
            raise forms.ValidationError('Ya existe un producto con ese nombre.')
        return nombre

    def clean_descripcion(self):
        descripcion = limpiar_espacios(self.cleaned_data.get('descripcion'))
        if descripcion:
            if '<' in descripcion or '>' in descripcion:
                raise forms.ValidationError('La descripción no puede contener los caracteres < o > (no se permite HTML).')
            if len(descripcion) > DESCRIPCION_MAX:
                raise forms.ValidationError(f'La descripción no puede superar los {DESCRIPCION_MAX} caracteres.')
            validar_repetidas(descripcion, 'Descripción')
        return descripcion

    def clean_tipo_flor(self):
        tipo = limpiar_espacios(self.cleaned_data.get('tipo_flor'))
        if tipo:
            if len(tipo) < TIPO_MIN:
                raise forms.ValidationError(f'El tipo de flor debe tener al menos {TIPO_MIN} caracteres.')
            if len(tipo) > TIPO_MAX:
                raise forms.ValidationError(f'El tipo de flor no puede superar los {TIPO_MAX} caracteres.')
            if not SOLO_LETRAS.match(tipo):
                raise forms.ValidationError('El tipo de flor solo puede contener letras.')
            validar_repetidas(tipo, 'Tipo de flor')
        return tipo

    def clean_precio(self):
        precio = self.cleaned_data.get('precio')
        if precio is not None:
            if precio <= 0:
                raise forms.ValidationError('El precio debe ser mayor que cero.')
            if precio > 9999999:
                raise forms.ValidationError('El precio no puede superar $9.999.999.')
        return precio

    def clean_stock(self):
        stock = self.cleaned_data.get('stock')
        if stock is not None:
            if stock < 0:
                raise forms.ValidationError('El stock no puede ser negativo.')
            if stock > 10000:
                raise forms.ValidationError('El stock no puede superar las 10.000 unidades.')
        return stock

    def clean_imagen(self):
        imagen = self.cleaned_data.get('imagen')
        # Si no se subió una nueva, imagen puede ser la ya guardada (sin atributo size de upload)
        if imagen and hasattr(imagen, 'content_type'):
            if imagen.size > TAMANO_MAX_IMAGEN:
                raise forms.ValidationError('La imagen no puede pesar más de 2 MB.')
            if imagen.content_type not in ('image/jpeg', 'image/png', 'image/webp'):
                raise forms.ValidationError('Solo se permiten imágenes JPG, PNG o WEBP.')
        return imagen

    def save(self, commit=True):
        producto = self.instance
        imagen_anterior = None
        if producto.pk:
            imagen_anterior = Producto.objects.get(pk=producto.pk).imagen

        nueva = 'imagen' in self.changed_data and self.cleaned_data.get('imagen')
        quitar = self.cleaned_data.get('eliminar_imagen') and not nueva

        producto = super().save(commit=False)
        if quitar:
            producto.imagen = None

        if commit:
            producto.save()
            # Borrar del disco la imagen vieja si fue reemplazada o quitada
            if imagen_anterior and (nueva or quitar):
                imagen_anterior.delete(save=False)
        return producto


class CompraForm(forms.Form):
    """Valida la cantidad de una compra contra el stock disponible."""
    cantidad = forms.IntegerField(
        min_value=1,
        error_messages={
            'required': 'Indica la cantidad a comprar.',
            'invalid': 'La cantidad debe ser un número entero.',
            'min_value': 'La cantidad debe ser al menos 1.',
        },
    )

    def __init__(self, *args, producto=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.producto = producto

    def clean_cantidad(self):
        cantidad = self.cleaned_data['cantidad']
        if self.producto is not None and cantidad > self.producto.stock:
            raise forms.ValidationError(
                f'Solo quedan {self.producto.stock} unidades de "{self.producto.nombre}".'
            )
        return cantidad


# ===========================================================================
# CUENTAS DE CLIENTE: registro, perfil y tarjeta
# ===========================================================================
SOLO_NOMBRE = re.compile(r"^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ '\-]*$")
DIRECCION_OK = re.compile(r"^[\wÁÉÍÓÚÜÑáéíóúüñ .,#°/\-]+$")
USUARIO_OK = re.compile(r"^[\w.@+-]+$")

# Si la pones en True, el registro exige ingresar una tarjeta
TARJETA_OBLIGATORIA = False


def luhn_valido(digitos):
    """Algoritmo de Luhn: detecta números de tarjeta mal escritos."""
    total = 0
    for i, c in enumerate(reversed(digitos)):
        n = int(c)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def marca_tarjeta(digitos):
    if digitos.startswith('4'):
        return 'Visa'
    if re.match(r'^(5[1-5]|222[1-9]|22[3-9]\d|2[3-6]\d\d|27[01]\d|2720)', digitos):
        return 'Mastercard'
    if re.match(r'^3[47]', digitos):
        return 'American Express'
    return 'Tarjeta'


class CampoSinValor(forms.TextInput):
    """Nunca vuelve a escribir en el HTML lo que se tecleó (así el número de tarjeta no rebota a la página)."""
    def format_value(self, value):
        return None


class TarjetaForm(forms.Form):
    """Valida la tarjeta. El número completo solo existe durante la petición: nunca se guarda."""
    numero_tarjeta = forms.CharField(
        required=False, max_length=23, label='Número de tarjeta',
        widget=CampoSinValor(attrs={'inputmode': 'numeric', 'autocomplete': 'off',
                                    'placeholder': '1234 5678 9012 3456', 'maxlength': 23}),
    )
    titular_tarjeta = forms.CharField(
        required=False, max_length=60, label='Nombre del titular',
        widget=forms.TextInput(attrs={'autocomplete': 'off', 'maxlength': 60}),
    )
    vencimiento = forms.CharField(
        required=False, max_length=5, label='Vencimiento (MM/AA)',
        widget=forms.TextInput(attrs={'autocomplete': 'off', 'placeholder': 'MM/AA', 'maxlength': 5}),
    )

    tarjeta_obligatoria = False   # las subclases/vistas pueden exigirla

    def clean_numero_tarjeta(self):
        crudo = (self.cleaned_data.get('numero_tarjeta') or '').strip()
        if not crudo:
            return ''
        if not re.fullmatch(r'[\d \-]+', crudo):
            raise ValidationError('El número de tarjeta solo puede tener dígitos.')
        digitos = re.sub(r'\D', '', crudo)
        if not 13 <= len(digitos) <= 19:
            raise ValidationError('El número de tarjeta debe tener entre 13 y 19 dígitos.')
        if not luhn_valido(digitos):
            raise ValidationError('El número de tarjeta no es válido. Revísalo.')
        return digitos

    def clean_titular_tarjeta(self):
        titular = limpiar_espacios(self.cleaned_data.get('titular_tarjeta'))
        if not titular:
            return ''
        if len(titular) < 3:
            raise ValidationError('El nombre del titular debe tener al menos 3 caracteres.')
        if not SOLO_NOMBRE.match(titular):
            raise ValidationError('El nombre del titular solo puede contener letras.')
        validar_repetidas(titular, 'Titular')
        return titular

    def clean_vencimiento(self):
        texto = (self.cleaned_data.get('vencimiento') or '').strip()
        if not texto:
            return ''
        m = re.fullmatch(r'(0[1-9]|1[0-2])/(\d{2})', texto)
        if not m:
            raise ValidationError('Usa el formato MM/AA, por ejemplo 08/29.')
        mes, anio = int(m.group(1)), 2000 + int(m.group(2))
        hoy = date.today()
        if (anio, mes) < (hoy.year, hoy.month):
            raise ValidationError('La tarjeta está vencida.')
        if anio > hoy.year + 20:
            raise ValidationError('El año de vencimiento no es válido.')
        return texto

    def clean(self):
        datos = super().clean()
        campos = ['numero_tarjeta', 'titular_tarjeta', 'vencimiento']
        ingresados = [c for c in campos if datos.get(c)]
        # Si completó algo de la tarjeta, debe completarla entera
        if ingresados or self.tarjeta_obligatoria:
            for c in campos:
                if not datos.get(c) and c not in self.errors:
                    self.add_error(c, 'Este dato es obligatorio para guardar la tarjeta.')
        if datos.get('numero_tarjeta'):
            datos['tarjeta_marca'] = marca_tarjeta(datos['numero_tarjeta'])
            datos['tarjeta_ultimos4'] = datos['numero_tarjeta'][-4:]
        return datos

    @property
    def hay_tarjeta(self):
        d = self.cleaned_data
        return bool(d.get('numero_tarjeta') and d.get('titular_tarjeta') and d.get('vencimiento'))

    def aplicar_a(self, cliente):
        """Guarda en el cliente SOLO marca, últimos 4, titular y vencimiento."""
        d = self.cleaned_data
        cliente.guardar_tarjeta(d['tarjeta_marca'], d['tarjeta_ultimos4'],
                                d['titular_tarjeta'], d['vencimiento'])


class DatosPersonalesForm(forms.Form):
    """Campos comunes del registro y de 'Mi cuenta'."""
    first_name = forms.CharField(label='Nombre', max_length=40,
                                 widget=forms.TextInput(attrs={'maxlength': 40, 'data-sin-repetir': '1'}))
    last_name = forms.CharField(label='Apellido', max_length=40,
                                widget=forms.TextInput(attrs={'maxlength': 40, 'data-sin-repetir': '1'}))
    email = forms.EmailField(label='Correo electrónico', max_length=100,
                             widget=forms.EmailInput(attrs={'maxlength': 100}))
    telefono = forms.CharField(label='Teléfono', max_length=15,
                               widget=forms.TextInput(attrs={'maxlength': 15, 'inputmode': 'tel',
                                                             'placeholder': '+56 9 1234 5678'}))
    direccion = forms.CharField(label='Dirección', max_length=120,
                                widget=forms.TextInput(attrs={'maxlength': 120,
                                                              'placeholder': 'Calle, número, depto'}))
    comuna = forms.CharField(label='Comuna', max_length=50,
                             widget=forms.TextInput(attrs={'maxlength': 50}))

    usuario_actual = None   # al editar, se excluye para el chequeo de correo repetido

    def _nombre(self, campo, etiqueta):
        valor = limpiar_espacios(self.cleaned_data.get(campo))
        if len(valor) < 2:
            raise ValidationError(f'{etiqueta} debe tener al menos 2 caracteres.')
        if not SOLO_NOMBRE.match(valor):
            raise ValidationError(f'{etiqueta} solo puede contener letras.')
        validar_repetidas(valor, etiqueta)
        return valor

    def clean_first_name(self):
        return self._nombre('first_name', 'El nombre')

    def clean_last_name(self):
        return self._nombre('last_name', 'El apellido')

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        repetido = User.objects.filter(email__iexact=email)
        if self.usuario_actual:
            repetido = repetido.exclude(pk=self.usuario_actual.pk)
        if repetido.exists():
            raise ValidationError('Ya existe una cuenta con ese correo.')
        return email

    def clean_telefono(self):
        tel = limpiar_espacios(self.cleaned_data.get('telefono'))
        if not re.fullmatch(r'\+?[\d ]+', tel):
            raise ValidationError('El teléfono solo puede tener números, espacios y un + al inicio.')
        if not 8 <= len(re.sub(r'\D', '', tel)) <= 12:
            raise ValidationError('El teléfono debe tener entre 8 y 12 dígitos.')
        return tel

    def clean_direccion(self):
        d = limpiar_espacios(self.cleaned_data.get('direccion'))
        if len(d) < 5:
            raise ValidationError('La dirección debe tener al menos 5 caracteres.')
        if not DIRECCION_OK.match(d):
            raise ValidationError('La dirección contiene caracteres no permitidos.')
        if not re.search(r'\d', d):
            raise ValidationError('La dirección debe incluir el número de la casa o departamento.')
        return d

    def clean_comuna(self):
        c = limpiar_espacios(self.cleaned_data.get('comuna'))
        if len(c) < 2:
            raise ValidationError('La comuna debe tener al menos 2 caracteres.')
        if not SOLO_NOMBRE.match(c):
            raise ValidationError('La comuna solo puede contener letras.')
        return c


class RegistroForm(DatosPersonalesForm, TarjetaForm):
    username = forms.CharField(label='Usuario', max_length=30,
                               widget=forms.TextInput(attrs={'maxlength': 30, 'autocomplete': 'username'}))
    password1 = forms.CharField(label='Contraseña', max_length=128,
                                widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))
    password2 = forms.CharField(label='Repite la contraseña', max_length=128,
                                widget=forms.PasswordInput(attrs={'autocomplete': 'new-password'}))

    field_order = ['username', 'first_name', 'last_name', 'email', 'password1', 'password2',
                   'telefono', 'direccion', 'comuna',
                   'numero_tarjeta', 'titular_tarjeta', 'vencimiento']

    @property
    def tarjeta_obligatoria(self):
        return TARJETA_OBLIGATORIA

    def clean_username(self):
        usuario = (self.cleaned_data.get('username') or '').strip()
        if len(usuario) < 4:
            raise ValidationError('El usuario debe tener al menos 4 caracteres.')
        if not USUARIO_OK.match(usuario):
            raise ValidationError('El usuario solo puede tener letras, números y . @ + - _')
        validar_repetidas(usuario, 'Usuario')
        if User.objects.filter(username__iexact=usuario).exists():
            raise ValidationError('Ese nombre de usuario ya está en uso.')
        return usuario

    def clean(self):
        datos = super().clean()
        p1, p2 = datos.get('password1'), datos.get('password2')
        if p1 and p2 and p1 != p2:
            self.add_error('password2', 'Las contraseñas no coinciden.')
        elif p1:
            candidato = User(username=datos.get('username', ''), email=datos.get('email', ''),
                             first_name=datos.get('first_name', ''), last_name=datos.get('last_name', ''))
            try:
                password_validation.validate_password(p1, candidato)
            except ValidationError as e:
                self.add_error('password1', e)
        return datos

    def crear_cliente(self):
        """Crea el usuario (cliente, NO administrador) y su ficha. Devuelve el User."""
        d = self.cleaned_data
        usuario = User.objects.create_user(
            username=d['username'], email=d['email'], password=d['password1'],
            first_name=d['first_name'], last_name=d['last_name'],
        )   # is_staff = False: no puede entrar al panel ni a la API
        cliente = Cliente(usuario=usuario, telefono=d['telefono'], direccion=d['direccion'], comuna=d['comuna'])
        if self.hay_tarjeta:
            self.aplicar_a(cliente)
        cliente.save()
        return usuario


class PerfilForm(DatosPersonalesForm):
    """Edición de 'Mi cuenta' (datos personales)."""

    def __init__(self, *args, usuario=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.usuario_actual = usuario

    def guardar(self, usuario, cliente):
        d = self.cleaned_data
        usuario.first_name, usuario.last_name, usuario.email = d['first_name'], d['last_name'], d['email']
        usuario.save()
        cliente.telefono, cliente.direccion, cliente.comuna = d['telefono'], d['direccion'], d['comuna']
        cliente.save()
