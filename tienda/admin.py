from django.contrib import admin
from .models import Categoria, Producto, Carrito, ItemCarrito, Orden, DetalleOrden, Interaccion, Proveedor, Movimiento

admin.site.register(Categoria)
admin.site.register(Producto)
admin.site.register(Carrito)
admin.site.register(ItemCarrito)
admin.site.register(Orden)
admin.site.register(DetalleOrden)
admin.site.register(Interaccion)
admin.site.register(Proveedor)
admin.site.register(Movimiento)
