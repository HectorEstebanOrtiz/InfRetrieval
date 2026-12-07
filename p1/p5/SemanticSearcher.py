"""
SemanticSearcher.py
Ejecuta las consultas SPARQL de un fichero de necesidades de información
sobre el almacén "zaguan" de Fuseki y guarda los documentos recuperados.

Uso:
    python SemanticSearcher.py -infoNeeds <infoNeedsFile> -output <resultsFile>

    -infoNeeds <infoNeedsFile>  XML con las necesidades de información; el
                                elemento <text> de cada una contiene una
                                consulta SPARQL SELECT
    -output    <resultsFile>    fichero de resultados: una línea por
                                documento con "idNecesidad<TAB>dc:identifier"

Convenio de las consultas:
    - Deben devolver el identificador del documento en la variable ?id
      (zaguan:identificador). Si no existe ?id se usa la primera variable.
    - El orden de los resultados es el de la consulta: para ordenar por
      relevancia, usar text:query y ORDER BY DESC(?score).
    - Si un documento aparece varias veces (p. ej. porque coincide en varios
      campos), solo se escribe la primera, que es la de mayor relevancia.
    - Igual que en el sistema tradicional, se guardan como mucho
      MAX_RESULTADOS documentos por necesidad.
"""

import os
import sys
import xml.etree.ElementTree as ET

import requests

# Configuración del servicio Fuseki
FUSEKI_HOST = "http://localhost:3030"
DATASET_NAME = "zaguan"
QUERY_URL = f"{FUSEKI_HOST}/{DATASET_NAME}/query"

MAX_RESULTADOS = 100


def leer_necesidades(info_needs_file):
    """Devuelve una lista (identificador, consulta SPARQL) del fichero XML."""
    raiz = ET.parse(info_needs_file).getroot()
    necesidades = []
    for need in raiz.iter("informationNeed"):
        ident = (need.findtext("identifier") or "").strip()
        consulta = (need.findtext("text") or "").strip()
        if ident and consulta:
            necesidades.append((ident, consulta))
    return necesidades


def ejecutar_consulta(consulta):
    """Lanza una consulta SELECT en Fuseki y devuelve (variables, filas)."""
    r = requests.post(
        QUERY_URL,
        data={"query": consulta},
        headers={"Accept": "application/sparql-results+json"},
    )
    r.raise_for_status()
    datos = r.json()
    return datos["head"]["vars"], datos["results"]["bindings"]


def documentos_recuperados(variables, filas):
    """Extrae los identificadores de documento, sin repetidos y en orden."""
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
            except requests.ConnectionError:
                print(f"Error: no se puede conectar con Fuseki en {FUSEKI_HOST}.")
                sys.exit(1)
            except requests.HTTPError as e:
                print(f"Error en la consulta de {ident}: {e.response.status_code}")
                print(e.response.text[:500])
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
