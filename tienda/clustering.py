import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler
from .models import Producto

def ejecutar_clustering_productos(n_clusters=4):
    """
    Agrupa los productos en clusters basados en su precio y categoría y guarda el resultado.
    """
    # 1. Extraer datos de la base de datos
    productos_qs = Producto.objects.all()
    if not productos_qs.exists():
        return "No hay productos para agrupar."

    df = pd.DataFrame(list(productos_qs.values('id', 'precio', 'categoria_id')))

    # 2. Selección de características
    X = df[['precio', 'categoria_id']]

    # 3. Escalado
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    # 4. Aplicar K-Means
    kmeans = KMeans(n_clusters=n_clusters, random_state=42)
    df['cluster'] = kmeans.fit_predict(X_scaled)

    # 5. GUARDAR RESULTADOS EN DB
    # Actualizamos cada producto con su nuevo clúster asignado
    for index, row in df.iterrows():
        Producto.objects.filter(id=row['id']).update(cluster=row['cluster'])

    return df

def generar_grafica_clusters(df, save_path):
    """
    Genera y guarda una gráfica de dispersión de los clusters en la ruta especificada.
    """
    plt.figure(figsize=(10, 6))
    sns.scatterplot(data=df, x='precio', y='categoria_id', hue='cluster', palette='viridis', s=100)
    plt.title('Agrupación de Productos')
    plt.xlabel('Precio ($)')
    plt.ylabel('ID de Categoría')
    plt.legend(title='Cluster')
    
    plt.savefig(save_path)
    plt.close()

from .models import Interaccion

def generar_reporte_usuario(usuario_id, save_path):
    """
    Analiza el historial de un usuario y genera un gráfico de pastel 
    con PUNTUACIÓN PONDERADA (Compra=3, Vista=1).
    """
    interacciones = Interaccion.objects.filter(usuario_id=usuario_id).values('tipo', 'producto__categoria__nombre')
    
    if not interacciones.exists():
        return False

    df = pd.DataFrame(list(interacciones))
    
    # Asignar pesos según el tipo de interacción
    df['puntos'] = df['tipo'].apply(lambda x: 3 if x == 'COMPRA' else 1)
    
    # Agrupar por categoría y sumar los puntos
    conteo_ponderado = df.groupby('producto__categoria__nombre')['puntos'].sum()

    plt.figure(figsize=(8, 8))
    conteo_ponderado.plot.pie(
        autopct='%1.1f%%', 
        startangle=140, 
        colors=sns.color_palette('pastel'),
        textprops={'fontweight': 'bold'}
    )
    plt.title('Tus Intereses', fontweight='bold')
    plt.ylabel('') 
    
    plt.savefig(save_path)
    plt.close()
    return True
