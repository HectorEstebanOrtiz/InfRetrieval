#Autores: Ciro Fustero Zumeta (NIP: 900506) y Héctor Esteban Ortiz (NIP: 898030)
# StorageCreator.py
# Crea un almacén RDF en Fuseki a partir de un fichero de configuración y
# carga en él la colección RDF-Turtle generada por SemanticGenerator.

# Uso:
#    python StorageCreator.py -conf <confPath> -rdf <rdfPath>

#    -conf <confPath>  fichero RDF-Turtle con la definición del almacén
#                      (servicio, dataset TDB2 e índices textuales)
#    -rdf  <rdfPath>   fichero RDF-Turtle con la colección de recursos

# El nombre del almacén se obtiene del propio fichero de configuración
# (propiedad fuseki:name del fuseki:Service).

# Requiere Fuseki en marcha (docker compose up -d) en http://localhost:3030
# con usuario/contraseña admin/admin.

import os
import sys
import time

import requests
from rdflib import Graph, Namespace
from rdflib.namespace import RDF

# Configuración del servicio Fuseki
FUSEKI_HOST = "http://localhost:3030"
ADMIN_USER = "admin"
ADMIN_PASS = "admin"
AUTH = (ADMIN_USER, ADMIN_PASS)

FUSEKI = Namespace("http://jena.apache.org/fuseki#")

#Lee el nombre del almacén (fuseki:name del fuseki:Service) de la configuración.
def nombre_almacen(config_file):
    g = Graph().parse(config_file, format="turtle")
    for servicio in g.subjects(RDF.type, FUSEKI.Service):
        nombre = g.value(servicio, FUSEKI.name)
        if nombre is not None:
            return str(nombre)
    return None

#Indica si ya hay un almacén con ese nombre en Fuseki.
def existe_almacen(dataset_name):
    
    r = requests.get(f"{FUSEKI_HOST}/$/datasets/{dataset_name}", auth=AUTH)
    return r.status_code == 200

#Crea el almacén en Fuseki con la configuración indicada.
def crear_almacen(config_file):
    
    with open(config_file, "rb") as f:
        return requests.post(
            f"{FUSEKI_HOST}/$/datasets",
            files={"config": (os.path.basename(config_file), f, "text/turtle")},
            auth=AUTH,
        )

#Carga el fichero Turtle en el grafo por defecto del almacén.
def cargar_rdf(dataset_name, rdf_file):
    
    with open(rdf_file, "rb") as f:
        return requests.post(
            f"{FUSEKI_HOST}/{dataset_name}/data",
            data=f,
            headers={"Content-Type": "text/turtle; charset=utf-8"},
            auth=AUTH,
        )

#Función que hace uso de las funciones anteriores para crear el almacén si no existe ya.
#Recibe como parámetros 2 ficheros, uno de ellos (config_file) será el .ttl en el que tengamos
#la configuración del almacén y el otro será el ttl donde se tenga la colección
def storage_creator(config_file, rdf_file): 

    dataset_name = nombre_almacen(config_file)
    if dataset_name is None:
        print("Error: no se encuentra fuseki:name en", config_file)
        sys.exit(1)

    try:
        if existe_almacen(dataset_name):
            print(f"Error: el almacén '{dataset_name}' ya existe en Fuseki. "
                  "Bórralo antes de volver a crearlo.")
            sys.exit(1)
    except requests.ConnectionError:
        print(f"Error: no se puede conectar con Fuseki en {FUSEKI_HOST}. "
              "¿Está el contenedor en marcha (docker compose up -d)?")
        sys.exit(1)

    # Creamos el almacén
    r = crear_almacen(config_file)
    if r.status_code != 200:
        print(f"Error creando el almacén: {r.status_code} - {r.text}")
        sys.exit(1)
    print(f"Almacén '{dataset_name}' creado.")
    time.sleep(2)  # Esperamos a que Fuseki termine de registrar el almacén

    # Cargamos la colección (tarda varios minutos)
    tam = os.path.getsize(rdf_file) / (1024 * 1024)
    print(f"Cargando '{rdf_file}' ({tam:.1f} MB)...", flush=True)
    inicio = time.time()
    r = cargar_rdf(dataset_name, rdf_file)
    if r.status_code in (200, 201, 204):
        print(f"Colección cargada en {time.time() - inicio:.1f} s. Respuesta: {r.text.strip()}")
    else:
        print(f"Error cargando la colección: {r.status_code} - {r.text}")
        sys.exit(1)


def uso():
    print("Uso: python StorageCreator.py -conf <confPath> -rdf <rdfPath>")
    sys.exit(1)


if __name__ == "__main__":
    config_path = None
    rdf_path = None
    #Tanto el fichero de configuración como el de la colección son parámetros obligatorios
    i = 1
    while i < len(sys.argv):
        if sys.argv[i] == "-conf" and i + 1 < len(sys.argv):
            config_path = sys.argv[i + 1]
            i += 1
        elif sys.argv[i] == "-rdf" and i + 1 < len(sys.argv):
            rdf_path = sys.argv[i + 1]
            i += 1
        else:
            uso()
        i += 1

    if config_path is None or rdf_path is None:
        uso()
    for ruta in (config_path, rdf_path):
        if not os.path.isfile(ruta):
            print("Error: no existe el fichero", ruta)
            sys.exit(1)

    storage_creator(config_path, rdf_path)
