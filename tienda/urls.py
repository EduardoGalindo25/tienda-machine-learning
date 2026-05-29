from django.urls import path
from . import views
from rest_framework.decorators import api_view
from rest_framework.response import Response
from .models import Producto
from .views import *
from .api import productos_api

urlpatterns = [
    path('', views.landing, name='landing'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('carrito/', views.carrito, name='carrito'),
    path('agregar/<int:producto_id>/', views.agregar_carrito, name='agregar_carrito'),
    path('eliminar_item/<int:item_id>/', views.eliminar_item, name='eliminar_item'),
    path('actualizar_cantidad/<int:item_id>/', views.actualizar_cantidad, name='actualizar_cantidad'),
    path('login/', views.login_view),
    path('logout/', views.logout_view),
    path('registro/', views.registro),
    path('buscar/', views.buscar),
    path('producto/<int:producto_id>/', views.detalle_producto, name='detalle_producto'),
    path('api/productos/', productos_api, name='api_productos'),
    path('checkout/', views.checkout),
    path('recibo/<int:orden_id>/', views.recibo, name='recibo'),
    path('historial/', views.historial, name='historial'),
    path('analitica/clientes/', views.admin_analitica, name='admin_analitica'),
    path('analitica/inventario/', views.admin_inventario, name='admin_inventario'),
    path('analitica/almacen/', views.admin_almacen, name='admin_almacen'),
    path('analitica/pdf/', views.descargar_reporte_pdf, name='reporte_pdf'),
    path('analitica/movimiento/', views.registrar_movimiento, name='registrar_movimiento'),
    path('dashboard/ejecutivo/', views.dashboard_ejecutivo, name='dashboard_ejecutivo'),
]