import pandas as pd
from django.db.models import Count, Case, When, IntegerField, Q, Sum
from .models import Interaccion, Producto

def recomendaciones_hibridas(usuario_id, limite=10):
    """
    Sistema de recomendación por RELEVANCIA DINÁMICA:
    1. Solo analiza las ÚLTIMAS 30 interacciones (Aprendizaje rápido).
    2. Aplica PESOS (Compra=3, Vista=1).
    3. Identifica Clúster y Categoría dominante en el presente.
    """

    # 1. Obtener las ÚLTIMAS 30 interacciones del usuario
    ultimas_interacciones = Interaccion.objects.filter(usuario_id=usuario_id).order_by('-id')[:30]

    if not ultimas_interacciones.exists():
        return Producto.objects.filter(stock__gt=0).order_by('-stock')[:limite]

    # Lista de IDs de productos interactuados recientemente
    ids_recientes = [i.producto_id for i in ultimas_interacciones]

    # IDs de TODO el historial para excluir de las recomendaciones (no repetir)
    ids_excluir = Interaccion.objects.filter(usuario_id=usuario_id).values_list('producto_id', flat=True)

    # 2. Análisis Ponderado de Preferencias Actuales
    # Creamos un DataFrame con las últimas 30 acciones para calcular pesos
    data = []
    for i in ultimas_interacciones:
        data.append({
            'cluster': i.producto.cluster,
            'categoria_id': i.producto.categoria_id,
            'puntos': 3 if i.tipo == 'COMPRA' else 1
        })

    df = pd.DataFrame(data)

    # Encontrar Clúster Favorito Actual
    cluster_fav = df.groupby('cluster')['puntos'].sum().idxmax()

    # Encontrar Categoría Favorita Actual
    cat_fav = df.groupby('categoria_id')['puntos'].sum().idxmax()

    # 3. Motor de Búsqueda de Candidatos
    candidatos = Producto.objects.filter(stock__gt=0).exclude(id__in=ids_excluir).filter(
        Q(cluster=cluster_fav) | Q(categoria_id=cat_fav)
    )

    # 4. ASIGNACIÓN DE PUNTOS DE RELEVANCIA
    candidatos = candidatos.annotate(
        relevancia=Case(
            When(cluster=cluster_fav, then=10),
            default=0,
            output_field=IntegerField(),
        ) + Case(
            When(categoria_id=cat_fav, then=5),
            default=0,
            output_field=IntegerField(),
        )
    ).order_by('-relevancia', '-precio')

    return candidatos[:limite]