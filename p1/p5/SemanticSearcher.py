#Autores: Ciro Fustero Zumeta (NIP: 900506) y Héctor Esteban Ortiz (NIP: 898030)
# SemanticSearcher.py
# Ejecuta las consultas SPARQL de un fichero de necesidades de información
# sobre el almacén "zaguan" de Fuseki y guarda los documentos recuperados.

# Uso:
#    python SemanticSearcher.py -infoNeeds <infoNeedsFile> -output <resultsFile>

#    -infoNeeds <infoNeedsFile>  XML con las necesidades de información; el
#                                elemento <text> de cada una contiene una
#                                consulta SPARQL SELECT
#    -output    <resultsFile>    fichero de resultados: una línea por
#                                documento con "idNecesidad<TAB>dc:identifier"

# Convenio de las consultas:
#    - Deben devolver el identificador del documento en la variable ?id
#      (zaguan:identificador). Si no existe ?id se usa la primera variable.
#    - El orden de los resultados es el de la consulta: para ordenar por
#      relevancia, usar text:query y ORDER BY DESC(?score).
#    - Si un documento aparece varias veces (p. ej. porque coincide con varios
#      temas), solo se escribe la primera, que es la de mayor relevancia.
#    - Igual que en el sistema tradicional, se guardan como mucho
#      MAX_RESULTADOS documentos por necesidad.

# Las consultas se lanzan con SPARQLWrapper, igual que en los ejemplos
# D_FusekiStorageQuery.py y F_FusekiStorageTextQuery.py.

import os
import sys
import xml.etree.ElementTree as ET
from urllib.error import HTTPError, URLError

from SPARQLWrapper import JSON, POST, SPARQLWrapper
from SPARQLWrapper.SPARQLExceptions import SPARQLWrapperException

# Configuración del servicio Fuseki
FUSEKI_HOST = "http://localhost:3030"
DATASET_NAME = "zaguan"
ENDPOINT = f"{FUSEKI_HOST}/{DATASET_NAME}/sparql"

MAX_RESULTADOS = 100


#Devuelve una lista (identificador, consulta SPARQL) del fichero XML.
def leer_necesidades(info_needs_file):
    raiz = ET.parse(info_needs_file).getroot()
    necesidades = []
    for need in raiz.iter("informationNeed"):
        ident = (need.findtext("identifier") or "").strip()
        consulta = (need.findtext("text") or "").strip()
        if ident and consulta:
            necesidades.append((ident, consulta))
    return necesidades


#Lanza una consulta SELECT en Fuseki y devuelve (variables, filas):
#  - variables: nombres de las variables del SELECT (p. ej. ["id", "score"])
#  - filas: lista de resultados; cada fila asocia variable -> {"value": ...}
def ejecutar_consulta(consulta):
    sparql = SPARQLWrapper(ENDPOINT)
    sparql.setMethod(POST)  # Las consultas son largas: mejor en el cuerpo que en la URL
    sparql.setQuery(consulta)
    sparql.setReturnFormat(JSON)
    datos = sparql.query().convert()
    return datos["head"]["vars"], datos["results"]["bindings"]


#Extrae los identificadores de documento, sin repetidos y en orden.
def documentos_recuperados(variables, filas):
    var = "id" if "id" in variables else variables[0]
    vistos = set()
    docs = []
    for fila in filas:
        if var not in fila:
            continue
        doc = fila[var]["value"]
        if doc not in vistos:
            vistos.add(doc)
            docs.append(doc)
            if len(docs) == MAX_RESULTADOS:
                break
    return docs


def semantic_searcher(info_needs_file, output_file):
    necesidades = leer_necesidades(info_needs_file)
    if not necesidades:
        print("Error: no hay necesidades de información en", info_needs_file)
        sys.exit(1)

    with open(output_file, "w", encoding="utf-8") as out:
        for ident, consulta in necesidades:
            try:
                variables, filas = ejecutar_consulta(consulta)
            except HTTPError as e:
                # Fuseki responde, pero con error (con POST, SPARQLWrapper
                # devuelve los errores HTTP sin traducir). Si el almacén no
                # existe, Fuseki contesta 404 o 405.
                if e.code in (404, 405):
                    print(f"Error: no existe el almacén '{DATASET_NAME}' en Fuseki "
                          f"({ENDPOINT}). Créalo con StorageCreator.py.")
                    sys.exit(1)
                print(f"Error en la consulta de {ident}: HTTP {e.code}")
                print(e.read().decode("utf-8", "replace")[:500])
                continue
            except URLError:
                print(f"Error: no se puede conectar con Fuseki en {FUSEKI_HOST}. "
                      "¿Está el contenedor en marcha (docker start fuseki)?")
                sys.exit(1)
            except SPARQLWrapperException as e:
                print(f"Error en la consulta de {ident}: {e}"[:600])
                continue
            docs = documentos_recuperados(variables, filas)
            for doc in docs:
                out.write(f"{ident}\t{doc}\n")
            print(f"{ident}: {len(docs)} documentos recuperados")

    print("Resultados guardados en", output_file)


def uso():
    print("Uso: python SemanticSearcher.py -infoNeeds <infoNeedsFile> -output <resultsFile>")
    sys.exit(1)


if __name__ == "__main__":
    info_needs_path = None
    output_path = None
    i = 1
    while i < len(sys.argv):
        if sys.argv[i] == "-infoNeeds" and i + 1 < len(sys.argv):
            info_needs_path = sys.argv[i + 1]
            i += 1
        elif sys.argv[i] == "-output" and i + 1 < len(sys.argv):
            output_path = sys.argv[i + 1]
            i += 1
        else:
            uso()
        i += 1

    if info_needs_path is None or output_path is None:
        uso()
    if not os.path.isfile(info_needs_path):
        print("Error: no existe el fichero", info_needs_path)
        sys.exit(1)

    semantic_searcher(info_needs_path, output_path)
