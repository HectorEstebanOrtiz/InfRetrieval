"""
SemanticGenerator.py
Convierte la colección de registros Dublin Core de Zaguán (XML) en un grafo
RDF-Turtle conforme al esquema definido en esquema.ttl.

Uso:
    python SemanticGenerator.py -rdf <rdfPath> -docs <docsPath>

    -rdf  <rdfPath>   fichero RDF-Turtle donde se escribe la colección
    -docs <docsPath>  directorio con los documentos XML a transformar

Correspondencia XML -> RDF (ver esquema.ttl):
    dc:identifier  -> URI del documento y zaguan:identificador
    dc:type        -> rdf:type (zaguan:TFG / TFM / PFC / Tesis)
    dc:title       -> zaguan:titulo
    dc:description -> zaguan:descripcion
    dc:date        -> zaguan:fecha (xsd:gYear)
    dc:creator     -> zaguan:tieneAutor   (zaguan:Persona)
    dc:contributor -> zaguan:tieneDirector (zaguan:Persona)
    dc:subject     -> zaguan:trataSobre   (zaguan:Tema)
    dc:language    -> zaguan:idioma       (xsd:language, p. ej. "es")
    dc:publisher   -> zaguan:publicadoPor (zaguan:Organizacion, con jerarquía
                      Área -> Departamento -> Universidad vía zaguan:esParteDe)
    dc:relation    -> zaguan:tieneFichero (zaguan:Fichero)
    dc:rights      -> zaguan:licencia     (zaguan:Licencia)

Conceptos generados a partir de texto (personas, temas, organizaciones):
si dos cadenas son exactamente iguales (tras quitar espacios sobrantes)
se consideran el mismo concepto y comparten URI.
"""

import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS, XSD

# Espacio de nombres del esquema y de los recursos generados
ZAGUAN = Namespace("http://zaguan.unizar.es/esquema#")
RECURSO = "http://zaguan.unizar.es/recurso/"

DC = "{http://purl.org/dc/elements/1.1/}"

# dc:type -> clase del esquema
TIPOS = {
    "TAZ-TFG": ZAGUAN.TFG,
    "TAZ-TFM": ZAGUAN.TFM,
    "TAZ-PFC": ZAGUAN.PFC,
    "TESIS": ZAGUAN.Tesis,
}

# dc:language (ISO 639-2, como aparece en Zaguán) -> etiqueta de idioma
# BCP 47 de dos letras, que es lo que espera el tipo xsd:language.
# Un código que no esté aquí se guarda tal cual.
IDIOMAS = {
    "spa": "es",
    "eng": "en",
    "fre": "fr",
    "fra": "fr",
    "por": "pt",
    "ita": "it",
    "ger": "de",
    "deu": "de",
    "cat": "ca",
}


def normalizar(texto):
    """Quita espacios al principio/final y colapsa espacios internos."""
    return re.sub(r"\s+", " ", texto or "").strip()


def uri_concepto(tipo, texto):
    """URI de un concepto creado a partir de un texto (mismo texto -> misma URI)."""
    return URIRef(RECURSO + tipo + "/" + quote(texto, safe=""))


class SemanticGenerator:

    def __init__(self):
        self.g = Graph()
        self.g.bind("zaguan", ZAGUAN)
        self.g.bind("owl", OWL)
        # Conceptos ya creados, para no repetir sus tripletas descriptivas
        self.vistos = set()

    # ------------------------------------------------------------------
    # Creación de conceptos compartidos
    # ------------------------------------------------------------------

    def _concepto(self, tipo, clase, prop_nombre, texto):
        """Devuelve la URI del concepto y lo declara la primera vez."""
        uri = uri_concepto(tipo, texto)
        if uri not in self.vistos:
            self.vistos.add(uri)
            self.g.add((uri, RDF.type, clase))
            self.g.add((uri, prop_nombre, Literal(texto)))
        return uri

    def persona(self, nombre):
        return self._concepto("persona", ZAGUAN.Persona, ZAGUAN.nombrePersona, nombre)

    def tema(self, nombre):
        return self._concepto("tema", ZAGUAN.Tema, ZAGUAN.nombreTema, nombre)

    def organizacion(self, publisher):
        """
        Procesa un dc:publisher del tipo
            "Universidad de Zaragoza; Departamento de X; Área de Y"
        Crea cada organización, enlaza cada parte con la anterior mediante
        zaguan:esParteDe y devuelve la más específica (la última).
        """
        partes = [normalizar(p) for p in publisher.split(";") if normalizar(p)]
        anterior = None
        for parte in partes:
            minus = parte.lower()
            if minus.startswith("universidad"):
                clase, tipo = ZAGUAN.Universidad, "universidad"
            elif minus.startswith("departamento"):
                clase, tipo = ZAGUAN.Departamento, "departamento"
            elif minus.startswith("área") or minus.startswith("area"):
                clase, tipo = ZAGUAN.Area, "area"
            else:
                clase, tipo = ZAGUAN.Organizacion, "organizacion"
            actual = self._concepto(tipo, clase, ZAGUAN.nombreOrganizacion, parte)
            if anterior is not None:
                self.g.add((actual, ZAGUAN.esParteDe, anterior))
            anterior = actual
        return anterior

    def fichero(self, url):
        uri = URIRef(url)
        if uri not in self.vistos:
            self.vistos.add(uri)
            self.g.add((uri, RDF.type, ZAGUAN.Fichero))
            self.g.add((uri, ZAGUAN.urlFichero, Literal(url, datatype=XSD.anyURI)))
        return uri

    def licencia(self, url):
        uri = URIRef(url)
        if uri not in self.vistos:
            self.vistos.add(uri)
            self.g.add((uri, RDF.type, ZAGUAN.Licencia))
            self.g.add((uri, ZAGUAN.urlLicencia, Literal(url, datatype=XSD.anyURI)))
        return uri

    # ------------------------------------------------------------------
    # Transformación de un documento
    # ------------------------------------------------------------------

    def procesar_documento(self, ruta):
        raiz = ET.parse(ruta).getroot()

        def valores(campo):
            return [normalizar(e.text) for e in raiz.iter(DC + campo) if normalizar(e.text)]

        identificadores = valores("identifier")
        if not identificadores:
            print("Aviso: documento sin dc:identifier, se ignora:", ruta)
            return
        ident = identificadores[0]
        doc = URIRef(ident)
        g = self.g

        # Tipo de documento
        tipos = valores("type")
        clases = [TIPOS[t] for t in tipos if t in TIPOS]
        for clase in clases or [ZAGUAN.Documento]:
            g.add((doc, RDF.type, clase))

        g.add((doc, ZAGUAN.identificador, Literal(ident, datatype=XSD.anyURI)))

        for t in valores("title"):
            g.add((doc, ZAGUAN.titulo, Literal(t)))

        for d in valores("description"):
            g.add((doc, ZAGUAN.descripcion, Literal(d)))

        for f in valores("date"):
            if re.fullmatch(r"\d{4}", f):
                g.add((doc, ZAGUAN.fecha, Literal(f, datatype=XSD.gYear)))
            else:
                g.add((doc, ZAGUAN.fecha, Literal(f)))

        # Solo se guarda la relación Documento -> Persona; el sentido inverso
        # se consulta en SPARQL recorriendo la propiedad al revés
        # (p. ej. ?persona ^zaguan:tieneAutor ?doc).
        for nombre in valores("creator"):
            g.add((doc, ZAGUAN.tieneAutor, self.persona(nombre)))

        for nombre in valores("contributor"):
            g.add((doc, ZAGUAN.tieneDirector, self.persona(nombre)))

        for s in valores("subject"):
            g.add((doc, ZAGUAN.trataSobre, self.tema(s)))

        for lang in valores("language"):
            codigo = IDIOMAS.get(lang.lower(), lang.lower())
            g.add((doc, ZAGUAN.idioma, Literal(codigo, datatype=XSD.language)))

        for pub in valores("publisher"):
            org = self.organizacion(pub)
            if org is not None:
                g.add((doc, ZAGUAN.publicadoPor, org))

        for rel in valores("relation"):
            g.add((doc, ZAGUAN.tieneFichero, self.fichero(rel)))

        for r in valores("rights"):
            g.add((doc, ZAGUAN.licencia, self.licencia(r)))

    # ------------------------------------------------------------------

    def generar(self, docs_path, rdf_path):
        inicio = time.time()
        n = 0
        for raiz, _, ficheros in os.walk(docs_path):
            for fichero in sorted(ficheros):
                if fichero.lower().endswith(".xml"):
                    ruta = os.path.join(raiz, fichero)
                    try:
                        self.procesar_documento(ruta)
                        n += 1
                    except ET.ParseError as e:
                        print("Aviso: XML mal formado, se ignora:", ruta, e)
                    if n and n % 2000 == 0:
                        print(n, "documentos procesados...", flush=True)
        print(n, "documentos procesados,", len(self.g), "tripletas.", flush=True)
        # Guardado en RDF-Turtle con el serializador de rdflib
        # (con la colección completa puede tardar varios minutos)
        self.g.serialize(destination=rdf_path, format="turtle", encoding="utf-8")
        print("Colección guardada en", rdf_path, "(%.1f s)" % (time.time() - inicio))


def uso():
    print("Uso: python SemanticGenerator.py -rdf <rdfPath> -docs <docsPath>")
    sys.exit(1)


if __name__ == "__main__":
    rdf_path = None
    docs_path = None
    i = 1
    while i < len(sys.argv):
        if sys.argv[i] == "-rdf" and i + 1 < len(sys.argv):
            rdf_path = sys.argv[i + 1]
            i += 1
        elif sys.argv[i] == "-docs" and i + 1 < len(sys.argv):
            docs_path = sys.argv[i + 1]
            i += 1
        else:
            uso()
        i += 1

    if rdf_path is None or docs_path is None:
        uso()
    if not os.path.isdir(docs_path):
        print("Error: no existe el directorio", docs_path)
        sys.exit(1)

    SemanticGenerator().generar(docs_path, rdf_path)
