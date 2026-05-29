import os
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'ferreteria_ml.settings')
django.setup()

from tienda.analytics import obtener_datos_graficas_json
print(obtener_datos_graficas_json())
