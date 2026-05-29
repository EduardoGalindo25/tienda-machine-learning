import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import os
from django.conf import settings
from django.db.models import Sum, Count, Max
from django.utils import timezone
from .models import Orden, DetalleOrden, Producto, Categoria
from django.contrib.auth.models import User
from sklearn.cluster import KMeans
from sklearn.linear_model import LinearRegression
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter

def obtener_metricas_clientes():
    """
    Paso 1.1 y 1.2: Extrae métricas RFM de los clientes.
    Retorna un DataFrame con: usuario_id, total_gastado, frecuencia, dias_ultima_compra.
    """
    ahora = timezone.now()
    
    # Agregamos datos por usuario
    metricas = Orden.objects.values('usuario_id', 'usuario__username').annotate(
        total_gastado=Sum('total'),
        frecuencia=Count('id'),
        ultima_compra=Max('fecha')
    )
    
    if not metricas.exists():
        return pd.DataFrame()
    
    df = pd.DataFrame(list(metricas))
    
    # Calcular Recencia (días desde la última compra)
    df['dias_ultima_compra'] = df['ultima_compra'].apply(lambda x: (ahora - x).days)
    
    return df

def obtener_categoria_favorita(usuario_id):
    """
    Paso 1.3: Identifica la categoría en la que el usuario ha gastado más dinero.
    """
    favorita = DetalleOrden.objects.filter(orden__usuario_id=usuario_id) \
        .values('producto__categoria__nombre') \
        .annotate(gasto=Sum('orden__total')) \
        .order_by('-gasto').first()
    
    return favorita['producto__categoria__nombre'] if favorita else "Sin compras"

def segmentacion_clientes():
    """
    Paso 2.1 y 2.2: Aplica K-Means y asigna etiquetas (Premium, Ocasional, Inactivo).
    Incluye una regla estricta para los 90 días de inactividad.
    """
    df = obtener_metricas_clientes()
    
    if df.empty or len(df) < 3:
        return []

    # Características para el modelo: Total, Frecuencia y Recencia
    X = df[['total_gastado', 'frecuencia', 'dias_ultima_compra']]
    
    # Aplicar K-Means
    kmeans = KMeans(n_clusters=3, random_state=42)
    df['cluster'] = kmeans.fit_predict(X)
    
    # Etiquetado inteligente basado en el gasto medio de cada cluster
    centroides = df.groupby('cluster')['total_gastado'].mean().sort_values(ascending=False)
    
    mapa_etiquetas = {
        centroides.index[0]: 'Premium',
        centroides.index[1]: 'Ocasional',
        centroides.index[2]: 'Inactivo'
    }
    
    df['tipo_cliente'] = df['cluster'].map(mapa_etiquetas)
    
    # REGLA ESTRICTA (Requerimiento del profesor):
    # Si tiene más de 90 días sin comprar, forzamos la etiqueta 'Inactivo'
    df.loc[df['dias_ultima_compra'] > 90, 'tipo_cliente'] = 'Inactivo'
    
    # Agregar categoría favorita a cada fila
    df['categoria_favorita'] = df['usuario_id'].apply(obtener_categoria_favorita)
    
    return df.to_dict('records')

def grafica_ventas_categoria():
    """
    Genera gráfica de barras de ventas por categoría.
    """
    ventas = DetalleOrden.objects.values('producto__categoria__nombre') \
        .annotate(total=Sum('orden__total'))
    
    df = pd.DataFrame(list(ventas))
    
    if df.empty:
        return None
    
    plt.figure(figsize=(10, 6))
    sns.barplot(data=df, x='producto__categoria__nombre', y='total', palette='magma')
    plt.title('Ventas Totales por Categoría', fontweight='bold')
    plt.xlabel('Categoría')
    plt.ylabel('Ventas ($)')
    plt.xticks(rotation=45)
    
    static_path = os.path.join(settings.BASE_DIR, 'static')
    ruta = os.path.join(static_path, 'ventas_categoria.png')
    plt.savefig(ruta, bbox_inches='tight')
    plt.close()
    
    return 'ventas_categoria.png'

def prediccion_ventas_futuras():
    """
    Usa Regresión Lineal para predecir la venta del próximo día.
    """
    ventas_diarias = Orden.objects.values('fecha__date').annotate(total=Sum('total')).order_by('fecha__date')
    
    df = pd.DataFrame(list(ventas_diarias))
    
    if df.empty or len(df) < 2:
        return 0
    
    # Crear eje X (número de día secuencial)
    df['dia_num'] = range(len(df))
    X = df[['dia_num']]
    y = df['total']
    
    modelo = LinearRegression()
    modelo.fit(X, y)
    
    # Predecir el siguiente día
    proximo_dia = [[len(df)]]
    prediccion = modelo.predict(proximo_dia)
    
    return round(float(prediccion[0]), 2)

def obtener_top_productos(limite=5):
    """
    Identifica los productos con mayor volumen de ventas (cantidad).
    """
    top = DetalleOrden.objects.values('producto__nombre', 'producto__categoria__nombre') \
        .annotate(total_vendido=Sum('cantidad')) \
        .order_by('-total_vendido')[:limite]
    return list(top)

def obtener_productos_baja_rotacion(limite=5):
    """
    Identifica productos que tienen stock pero no se han vendido o se han vendido muy poco.
    """
    # Buscamos productos con stock > 10 que tengan menos ventas registradas
    baja = Producto.objects.filter(stock__gt=10).annotate(
        total_vendido=Sum('detalleorden__cantidad')
    ).order_by('total_vendido', '-stock')[:limite]
    
    # Formateamos para el reporte
    resultado = []
    for p in baja:
        resultado.append({
            'nombre': p.nombre,
            'stock': p.stock,
            'ventas': p.total_vendido or 0
        })
    return resultado

def generar_graficas_inventario():
    """
    Paso 3.1 y 3.2: Genera Gráfica de Líneas (Tendencia) y Pastel (Distribución).
    """
    static_path = os.path.join(settings.BASE_DIR, 'static')
    
    # --- 1. GRÁFICA DE LÍNEAS (TENDENCIA MENSUAL/DIARIA) ---
    ventas_tiempo = Orden.objects.values('fecha__date').annotate(total=Sum('total')).order_by('fecha__date')
    df_linea = pd.DataFrame(list(ventas_tiempo))
    
    if not df_linea.empty:
        plt.figure(figsize=(10, 5))
        sns.lineplot(data=df_linea, x='fecha__date', y='total', marker='o', color='blue', linewidth=2.5)
        plt.title('Tendencia de Ventas en el Tiempo', fontweight='bold')
        plt.xlabel('Fecha')
        plt.ylabel('Ventas ($)')
        plt.grid(True, alpha=0.3)
        plt.savefig(os.path.join(static_path, 'tendencia_ventas.png'), bbox_inches='tight')
        plt.close()

    # --- 2. GRÁFICA DE PASTEL (DISTRIBUCIÓN POR CATEGORÍA) ---
    ventas_cat = DetalleOrden.objects.values('producto__categoria__nombre').annotate(total=Sum('orden__total'))
    df_pastel = pd.DataFrame(list(ventas_cat))
    
    if not df_pastel.empty:
        plt.figure(figsize=(8, 8))
        plt.pie(df_pastel['total'], labels=df_pastel['producto__categoria__nombre'], 
                autopct='%1.1f%%', startangle=140, colors=sns.color_palette('pastel'))
        plt.title('Distribución de Ventas por Categoría', fontweight='bold')
        plt.savefig(os.path.join(static_path, 'distribucion_categorias.png'), bbox_inches='tight')
        plt.close()

    return ['tendencia_ventas.png', 'distribucion_categorias.png']

def calcular_kpis_almacen():
    """
    Calcula indicadores clave (KPIs) para el almacén.
    """
    total_productos = Producto.objects.count()
    criticos = Producto.objects.filter(stock__lt=10).count()
    sin_movimiento = Producto.objects.filter(detalleorden__isnull=True).count()
    
    # % Salud: Productos que NO están críticos
    salud_porcentaje = round(((total_productos - criticos) / total_productos) * 100, 1) if total_productos > 0 else 0
    
    return {
        'criticos': criticos,
        'salud': salud_porcentaje,
        'sin_movimiento': sin_movimiento,
        'total': total_productos
    }

def grafica_top_productos_horizontal():
    """
    Genera una gráfica de barras horizontales de los productos más vendidos.
    """
    ventas = DetalleOrden.objects.values('producto__nombre').annotate(total=Sum('cantidad')).order_by('-total')[:10]
    df = pd.DataFrame(list(ventas))
    
    if df.empty:
        return None
        
    plt.figure(figsize=(10, 6))
    sns.barplot(data=df, y='producto__nombre', x='total', palette='viridis')
    plt.title('Top 10 Productos más Demandados', fontweight='bold')
    plt.xlabel('Unidades Vendidas')
    plt.ylabel('Producto')
    
    static_path = os.path.join(settings.BASE_DIR, 'static')
    ruta = os.path.join(static_path, 'top_horizontal.png')
    plt.savefig(ruta, bbox_inches='tight')
    plt.close()
    
    return 'top_horizontal.png'

def generar_reporte_almacen_pdf(save_path):
    """
    Paso 3.1: Genera un reporte PDF con la situación actual del almacén.
    """
    kpis = calcular_kpis_almacen()
    prediccion = prediccion_ventas_futuras()
    productos_criticos = Producto.objects.filter(stock__lt=10).order_by('stock')[:15]
    
    c = canvas.Canvas(save_path, pagesize=letter)
    width, height = letter
    
    # --- Encabezado ---
    c.setFont("Helvetica-Bold", 20)
    c.drawString(50, height - 50, "REPORTE INTELIGENTE DE ALMACÉN")
    c.setFont("Helvetica", 10)
    c.drawString(50, height - 70, f"Generado el: {timezone.now().strftime('%Y-%m-%d %H:%M')}")
    c.line(50, height - 80, width - 50, height - 80)
    
    # --- Sección KPIs ---
    c.setFont("Helvetica-Bold", 14)
    c.drawString(50, height - 110, "Indicadores Clave de Inventario (KPIs)")
    
    c.setFont("Helvetica", 12)
    c.drawString(70, height - 135, f"- Salud General del Almacén: {kpis['salud']}%")
    c.drawString(70, height - 155, f"- Productos en Estado Crítico: {kpis['criticos']}")
    c.drawString(70, height - 175, f"- Productos sin Movimiento: {kpis['sin_movimiento']}")
    c.drawString(70, height - 195, f"- Total de SKUs Registrados: {kpis['total']}")
    
    # --- Predicción IA ---
    c.setFont("Helvetica-Bold", 14)
    c.drawString(50, height - 230, "Predicción de Demanda (Machine Learning)")
    c.setFont("Helvetica-Oblique", 12)
    c.drawString(70, height - 250, f"Venta proyectada para el próximo ciclo: ${prediccion}")
    
    # --- Recomendaciones de Compra ---
    c.setFont("Helvetica-Bold", 14)
    c.drawString(50, height - 290, "Recomendaciones Urgentes de Resurtido")
    
    c.setFont("Helvetica-Bold", 10)
    c.drawString(70, height - 315, "Producto")
    c.drawString(400, height - 315, "Stock Actual")
    c.line(70, height - 320, 500, height - 320)
    
    c.setFont("Helvetica", 10)
    y = height - 340
    for p in productos_criticos:
        if y < 50: # Nueva página si no hay espacio
            c.showPage()
            y = height - 50
            c.setFont("Helvetica", 10)
            
        c.drawString(70, y, p.nombre[:50])
        c.drawString(400, y, str(p.stock))
        y -= 20
        
    # --- Pie de Página ---
    c.setFont("Helvetica-Oblique", 8)
    c.drawCentredString(width / 2, 30, "Este reporte fue generado automáticamente por el motor de IA de Ferretería ML.")
    
    c.save()
    return True

def obtener_datos_graficas_json():
    """
    Retorna los datos estructurados para Chart.js
    """
    # 1. Datos para Gráfica de Tendencia (Líneas)
    ventas_tiempo = Orden.objects.values('fecha__date').annotate(total=Sum('total')).order_by('fecha__date')
    fechas_linea = [v['fecha__date'].strftime('%Y-%m-%d') for v in ventas_tiempo] if ventas_tiempo else []
    totales_linea = [float(v['total']) for v in ventas_tiempo] if ventas_tiempo else []

    # 2. Datos para Gráfica de Categorías (Barras y Pastel)
    ventas_cat = DetalleOrden.objects.values('producto__categoria__nombre').annotate(total=Sum('orden__total'))
    labels_cat = [v['producto__categoria__nombre'] for v in ventas_cat] if ventas_cat else []
    totales_cat = [float(v['total']) for v in ventas_cat] if ventas_cat else []

    return {
        'tendencia': {
            'labels': fechas_linea,
            'data': totales_linea
        },
        'categorias': {
            'labels': labels_cat,
            'data': totales_cat
        }
    }
