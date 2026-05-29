from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Q, Count, Sum
from django.core.paginator import Paginator
from django.contrib import messages
from django.contrib.auth import login, authenticate, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.utils import timezone
from .models import Producto, Carrito, ItemCarrito, Interaccion, Orden, DetalleOrden, Categoria, Movimiento, Proveedor
from .recommender import recomendaciones_hibridas
from .clustering import ejecutar_clustering_productos, generar_grafica_clusters, generar_reporte_usuario
import os
from datetime import timedelta
from django.conf import settings
from .forms import RegistroForm

def landing(request):
    # 1. Carrusel: 2 productos por cada categoría
    categorias = Categoria.objects.all()
    productos_carrusel = []
    for cat in categorias:
        prods = Producto.objects.filter(categoria=cat).order_by('?')[:2]
        productos_carrusel.extend(prods)

    # 2. Destacados IA: Los 4 más comprados globalmente
    destacados_ia = Producto.objects.annotate(
        num_compras=Count('interaccion', filter=Q(interaccion__tipo='COMPRA'))
    ).order_by('-num_compras')[:4]

    return render(request, 'landing.html', {
        'carrusel': productos_carrusel,
        'destacados_ia': destacados_ia
    })


def dashboard(request):
    # 1. EJECUTAR CLUSTERING GLOBAL
    df_global = ejecutar_clustering_productos(n_clusters=4)
    
    static_path = os.path.join(settings.BASE_DIR, 'static')
    if not os.path.exists(static_path):
        os.makedirs(static_path)

    if not isinstance(df_global, str):
        generar_grafica_clusters(df_global, os.path.join(static_path, 'cluster_productos.png'))

    # 2. LÓGICA DE FILTROS Y ORDENAMIENTO
    categoria_slug = request.GET.get('categoria', 'todas')
    orden = request.GET.get('orden', 'nuevo')
    
    productos_list = Producto.objects.all()

    # Filtro por Categoría
    if categoria_slug != 'todas':
        productos_list = productos_list.filter(categoria__nombre=categoria_slug)

    # Ordenamiento
    if orden == 'precio_asc':
        criterio = 'precio'
    elif orden == 'precio_desc':
        criterio = '-precio'
    elif orden == 'nombre':
        criterio = 'nombre'
    else:
        criterio = '-id'

    productos_list = productos_list.order_by(criterio)
    
    # 3. PAGINACIÓN
    paginator = Paginator(productos_list, 12)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    # 4. RECOMENDACIONES
    recomendaciones = []
    if request.user.is_authenticated:
        recomendaciones = recomendaciones_hibridas(request.user.id)

    return render(request, 'dashboard.html', {
        'productos': page_obj,
        'recomendaciones': recomendaciones,
        'page_obj': page_obj,
        'cluster_url': '/static/cluster_productos.png',
        'orden_actual': orden,
        'categoria_actual': categoria_slug,
        'categorias': Categoria.objects.all()
    })


def detalle_producto(request, producto_id):
    producto = get_object_or_404(Producto, id=producto_id)
    
    # REGISTRO DE VISTA PARA LA IA
    if request.user.is_authenticated:
        Interaccion.objects.get_or_create(
            usuario=request.user,
            producto=producto,
            tipo='VISTA'
        )
    
    return render(request, 'detalle.html', {'producto': producto})


@login_required
def agregar_carrito(request, producto_id):
    producto = get_object_or_404(Producto, id=producto_id)
    
    # Validación de Stock
    if producto.stock <= 0:
        messages.error(request, f"Lo sentimos, {producto.nombre} está agotado.")
        return redirect(request.META.get('HTTP_REFERER', 'dashboard'))

    carrito, _ = Carrito.objects.get_or_create(usuario=request.user)

    item, created = ItemCarrito.objects.get_or_create(
        carrito=carrito,
        producto=producto
    )

    if not created:
        item.cantidad += 1
        item.save()
    
    # REGISTRO DE INTERÉS POR CARRITO
    if request.user.is_authenticated:
        Interaccion.objects.get_or_create(
            usuario=request.user,
            producto=producto,
            tipo='VISTA'
        )

    messages.success(request, f"¡{producto.nombre} añadido al carrito!")
    
    # Redirigir a la página anterior para no romper el flujo de compra
    return redirect(request.META.get('HTTP_REFERER', 'dashboard'))


@login_required
def carrito(request):
    carrito, _ = Carrito.objects.get_or_create(usuario=request.user)
    items = ItemCarrito.objects.filter(carrito=carrito)

    total = sum(i.producto.precio * i.cantidad for i in items)

    return render(request, 'carrito.html', {
        'items': items,
        'total': total
    })


@login_required
def eliminar_item(request, item_id):
    item = get_object_or_404(ItemCarrito, id=item_id, carrito__usuario=request.user)
    nombre = item.producto.nombre
    item.delete()
    messages.info(request, f"{nombre} eliminado del carrito.")
    return redirect('carrito')


@login_required
def actualizar_cantidad(request, item_id):
    item = get_object_or_404(ItemCarrito, id=item_id, carrito__usuario=request.user)
    accion = request.GET.get('accion')

    if accion == 'sumar':
        if item.cantidad < item.producto.stock:
            item.cantidad += 1
            item.save()
        else:
            messages.warning(request, "No hay más stock disponible.")
    elif accion == 'restar':
        if item.cantidad > 1:
            item.cantidad -= 1
            item.save()
        else:
            item.delete()
            messages.info(request, f"{item.producto.nombre} eliminado del carrito.")

    return redirect('carrito')

def registro(request):
    if request.method == 'POST':
        form = RegistroForm(request.POST)
        if form.is_valid():
            user = form.save(commit=False)
            user.set_password(form.cleaned_data['password'])
            user.save()
            login(request, user)
            return redirect('dashboard')
    else:
        form = RegistroForm()

    return render(request, 'registro.html', {'form': form})


def login_view(request):
    if request.method == 'POST':
        user = authenticate(
            username=request.POST['username'],
            password=request.POST['password']
        )
        if user:
            login(request, user)
            return redirect('dashboard')

    return render(request, 'login.html')


def logout_view(request):
    logout(request)
    return redirect('landing')

def buscar(request):
    query = request.GET.get('q', '').strip()

    if not query:
        return redirect('dashboard')

    # Búsqueda ampliada: Nombre, Descripción o Categoría
    resultados_list = Producto.objects.filter(
        Q(nombre__icontains=query) |
        Q(descripcion__icontains=query) |
        Q(categoria__nombre__icontains=query)
    ).distinct()

    # REGISTRO DE INTERÉS POR BÚSQUEDA (Top 5 resultados)
    if request.user.is_authenticated:
        for p in resultados_list[:5]:
            Interaccion.objects.get_or_create(
                usuario=request.user,
                producto=p,
                tipo='VISTA'
            )

    # Paginación: 20 productos por página
    paginator = Paginator(resultados_list, 20)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)

    return render(request, 'busqueda.html', {
        'resultados': page_obj,
        'query': query,
        'page_obj': page_obj
    })

@login_required
def checkout(request):
    try:
        carrito = Carrito.objects.get(usuario=request.user)
        items = ItemCarrito.objects.filter(carrito=carrito)

        if not items.exists():
            messages.warning(request, "Tu carrito está vacío.")
            return redirect('dashboard')

        total = sum(i.producto.precio * i.cantidad for i in items)
        orden = Orden.objects.create(usuario=request.user, total=total)

        for item in items:
            DetalleOrden.objects.create(
                orden=orden,
                producto=item.producto,
                cantidad=item.cantidad
            )

            # Registrar interacción de COMPRA para la IA
            Interaccion.objects.create(
                usuario=request.user,
                producto=item.producto,
                tipo='COMPRA'
            )

            # Registrar MOVIMIENTO de salida
            Movimiento.objects.create(
                producto=item.producto,
                tipo='SALIDA',
                cantidad=item.cantidad,
                notas=f"Venta Orden #{orden.id}"
            )

            # Descontar stock
            item.producto.stock -= item.cantidad
            item.producto.save()

        items.delete()

        # Redirigir al recibo de la orden creada
        return redirect('recibo', orden_id=orden.id)

    except Carrito.DoesNotExist:
        return redirect('dashboard')


@login_required
def recibo(request, orden_id):
    orden = get_object_or_404(Orden, id=orden_id, usuario=request.user)
    detalles = DetalleOrden.objects.filter(orden=orden)

    return render(request, 'recibo.html', {
        'orden': orden,
        'detalles': detalles
    })


@login_required
def historial(request):
    ordenes = Orden.objects.filter(usuario=request.user).order_by('-fecha')
    
    # --- ESTADÍSTICAS DEL PERFIL ---
    total_invertido = ordenes.aggregate(Sum('total'))['total__sum'] or 0
    total_items = DetalleOrden.objects.filter(orden__usuario=request.user).aggregate(Sum('cantidad'))['cantidad__sum'] or 0
    
    # --- GENERAR REPORTE DE IA ---
    static_path = os.path.join(settings.BASE_DIR, 'static')
    if not os.path.exists(static_path): os.makedirs(static_path)
    
    reporte_path = os.path.join(static_path, f'reporte_{request.user.id}.png')
    tiene_reporte = generar_reporte_usuario(request.user.id, reporte_path)

    return render(request, 'historial.html', {
        'ordenes': ordenes,
        'total_invertido': total_invertido,
        'total_items': total_items,
        'tiene_reporte': tiene_reporte,
        'reporte_url': f'/static/reporte_{request.user.id}.png' if tiene_reporte else None,
        'cluster_url': '/static/cluster_productos.png'
    })


from .analytics import segmentacion_clientes, grafica_ventas_categoria, prediccion_ventas_futuras, \
    obtener_top_productos, obtener_productos_baja_rotacion, generar_graficas_inventario, \
    calcular_kpis_almacen, grafica_top_productos_horizontal, generar_reporte_almacen_pdf, \
    obtener_datos_graficas_json
import json

@login_required
def admin_analitica(request):
    # Solo permitir a superusuarios o staff si quieres proteger la vista
    if not request.user.is_staff:
        messages.error(request, "No tienes permisos para ver esta sección.")
        return redirect('dashboard')

    # Ejecutar lógica de IA
    clientes_segmentados = segmentacion_clientes()
    imagen_ventas = grafica_ventas_categoria()
    prediccion = prediccion_ventas_futuras()

    # Cálculos rápidos para el resumen
    total_clientes = len(clientes_segmentados)
    premium = len([c for c in clientes_segmentados if c['tipo_cliente'] == 'Premium'])
    
    return render(request, 'analitica_clientes.html', {
        'clientes': clientes_segmentados,
        'grafica_ventas': '/static/ventas_categoria.png',
        'prediccion_manana': prediccion,
        'total_clientes': total_clientes,
        'premium_count': premium
    })

@login_required
def admin_inventario(request):
    if not request.user.is_staff:
        messages.error(request, "No tienes permisos para ver esta sección.")
        return redirect('dashboard')

    # Ejecutar lógica de IA y Análisis
    top_productos = obtener_top_productos()
    peores_productos = obtener_productos_baja_rotacion()
    generar_graficas_inventario() # Aún genera las estáticas para el PDF
    prediccion = prediccion_ventas_futuras()
    
    # Datos JSON para Chart.js
    datos_graficas = obtener_datos_graficas_json()

    return render(request, 'analitica_inventario.html', {
        'top': top_productos,
        'peores': peores_productos,
        'prediccion': prediccion,
        'datos_graficas_json': datos_graficas,
        'grafica_barras': '/static/ventas_categoria.png',
        'grafica_linea': '/static/tendencia_ventas.png',
        'grafica_pastel': '/static/distribucion_categorias.png'
    })

@login_required
def admin_almacen(request):
    if not request.user.is_staff:
        messages.error(request, "No tienes permisos para ver esta sección.")
        return redirect('dashboard')

    # Ejecutar Análisis de Almacén
    kpis = calcular_kpis_almacen()
    grafica_top = grafica_top_productos_horizontal()
    alertas = Producto.objects.filter(stock__lt=10).order_by('stock')[:10]
    
    # 1. Obtener los últimos 10 movimientos registrados
    from .models import Movimiento
    ultimos_movimientos = Movimiento.objects.select_related('producto', 'proveedor').order_by('-fecha')[:10]

    # 2. Resumen de Entradas vs Salidas (Para cumplir el escenario de la actividad)
    resumen_almacen = []
    productos_con_movimiento = Producto.objects.annotate(
        total_entradas=Sum('movimiento__cantidad', filter=Q(movimiento__tipo='ENTRADA')),
        total_salidas=Sum('movimiento__cantidad', filter=Q(movimiento__tipo='SALIDA'))
    ).filter(Q(total_entradas__gt=0) | Q(total_salidas__gt=0))[:10]

    for p in productos_con_movimiento:
        resumen_almacen.append({
            'nombre': p.nombre,
            'entradas': p.total_entradas or 0,
            'salidas': p.total_salidas or 0,
            'stock': p.stock
        })

    return render(request, 'analitica_almacen.html', {
        'kpis': kpis,
        'grafica_top': '/static/top_horizontal.png',
        'alertas': alertas,
        'ultimos_movimientos': ultimos_movimientos,
        'resumen_almacen': resumen_almacen
    })

from django.http import FileResponse

@login_required
def descargar_reporte_pdf(request):
    if not request.user.is_staff:
        return redirect('dashboard')

    static_path = os.path.join(settings.BASE_DIR, 'static')
    report_path = os.path.join(static_path, 'reporte_almacen.pdf')
    
    # Generar el PDF físicamente
    generar_reporte_almacen_pdf(report_path)
    
    # Retornar el archivo para descarga
    return FileResponse(open(report_path, 'rb'), content_type='application/pdf')


from .forms import MovimientoForm

@login_required
def registrar_movimiento(request):
    if not request.user.is_staff:
        messages.error(request, "No tienes permisos para ver esta sección.")
        return redirect('dashboard')

    if request.method == 'POST':
        form = MovimientoForm(request.POST)
        if form.is_valid():
            movimiento = form.save(commit=False)
            producto = movimiento.producto
            
            if movimiento.tipo in ['ENTRADA', 'DEVOLUCION']:
                producto.stock += movimiento.cantidad
            elif movimiento.tipo in ['SALIDA', 'AJUSTE']:
                producto.stock -= movimiento.cantidad
                if producto.stock < 0:
                    producto.stock = 0
            
            producto.save()
            movimiento.save()
            messages.success(request, f"Movimiento registrado con éxito. Nuevo stock de {producto.nombre}: {producto.stock}")
            return redirect('admin_almacen')
    else:
        form = MovimientoForm()

    return render(request, 'captura_movimiento.html', {'form': form})

@login_required
def dashboard_ejecutivo(request):
    if not request.user.is_staff:
        messages.error(request, "Acceso restringido a gerencia.")
        return redirect('dashboard')

    ahora = timezone.now()
    hace_30 = ahora - timedelta(days=30)
    hace_60 = ahora - timedelta(days=60)
    hace_7 = ahora - timedelta(days=7)

    # --- 1. ESTATUS DE LA EMPRESA ---
    ventas_mes = Orden.objects.filter(fecha__gte=hace_30).aggregate(Sum('total'))['total__sum'] or 0
    ventas_mes_ant = Orden.objects.filter(fecha__range=(hace_60, hace_30)).aggregate(Sum('total'))['total__sum'] or 0
    crecimiento = 0
    if ventas_mes_ant > 0:
        crecimiento = round(((ventas_mes - ventas_mes_ant) / ventas_mes_ant) * 100, 1)
    
    total_pedidos = Orden.objects.count()
    vistas = Interaccion.objects.filter(tipo='VISTA').count()
    conversion = round((total_pedidos / vistas * 100), 1) if vistas > 0 else 0

    productos_top = Producto.objects.annotate(volumen=Sum('detalleorden__cantidad')).filter(volumen__gt=0).order_by('-volumen')[:3]
    productos_alerta = Producto.objects.filter(stock__lt=10).order_by('stock')[:2]

    # --- 2. ESTATUS DE CLIENTES ---
    mejores_clientes = User.objects.annotate(total_valor=Sum('orden__total')).filter(total_valor__gt=0).order_by('-total_valor')[:4]
    
    # Datos para pastel de categorías (Suma del valor de los productos vendidos por categoría)
    from django.db.models import F
    ventas_cat = DetalleOrden.objects.values('producto__categoria__nombre').annotate(
        total=Sum(F('cantidad') * F('producto__precio'))
    ).order_by('-total')
    
    categorias_labels = [c['producto__categoria__nombre'] for c in ventas_cat[:5]]
    categorias_data = [float(c['total']) for c in ventas_cat[:5]]

    # --- 3. SUGERENCIAS DE COMPRA ---
    # Cruzamos stock bajo con ventas de las últimas 4 semanas
    sugerencias = Producto.objects.annotate(
        ventas_4s=Sum('detalleorden__cantidad', filter=Q(detalleorden__orden__fecha__gte=ahora - timedelta(weeks=4)))
    ).filter(stock__lt=50).order_by('stock')[:3]

    sugerencias_lista = []
    for s in sugerencias:
        estado_inv = "Bajo" if s.stock < 15 else "Med"
        sugerencias_lista.append({
            'nombre': s.nombre,
            'inv': estado_inv,
            'stock': s.stock,
            'ventas': s.ventas_4s or 0,
            'sugerencia': '[COMPRAR]'
        })

    # --- 4. BALANCE DE LA EMPRESA ---
    venta_hoy = Orden.objects.filter(fecha__date=ahora.date()).aggregate(Sum('total'))['total__sum'] or 0
    venta_semana = Orden.objects.filter(fecha__gte=hace_7).aggregate(Sum('total'))['total__sum'] or 0
    
    # Tendencia mensual (últimos 6 meses)
    from django.db.models.functions import ExtractMonth
    tendencia_query = Orden.objects.filter(fecha__gte=ahora - timedelta(days=180)) \
        .annotate(mes=ExtractMonth('fecha')) \
        .values('mes') \
        .annotate(total=Sum('total')) \
        .order_by('mes')
    
    meses_nombres = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']
    tendencia_labels = [meses_nombres[int(t['mes'])-1] for t in tendencia_query]
    tendencia_data = [float(t['total']) for t in tendencia_query]

    # Asegurar que haya al menos un dato para que la gráfica no desaparezca
    if not tendencia_data:
        tendencia_labels = ['Sin Datos']
        tendencia_data = [0]

    context = {
        'empresa': {
            'ventas_mes': ventas_mes,
            'crecimiento': crecimiento,
            'total_pedidos': total_pedidos,
            'conversion': conversion,
            'productos_top': productos_top,
            'productos_alerta': productos_alerta,
        },
        'clientes': {
            'mejores': mejores_clientes,
            'labels_json': categorias_labels,
            'data_json': categorias_data,
        },
        'sugerencias': sugerencias_lista,
        'balance': {
            'hoy': venta_hoy,
            'semana': venta_semana,
            'mes': ventas_mes,
            'labels_json': tendencia_labels,
            'data_json': tendencia_data,
        }
    }

    return render(request, 'dashboard_ejecutivo.html', context)
