"""EnVivo · fase 4 · construcción del grafo.

Hay que implementar la carga del grafo a partir de los ficheros NDJSON de
`datos/`, con el modelo que hayáis diseñado. Las firmas **no deben cambiarse**:
son el contrato de corrección.

**Requisito central: la carga debe ser idempotente.** Ejecutarla dos veces tiene
que dejar el grafo igual que ejecutarla una, de modo que un script que falle a
mitad se pueda relanzar sin duplicar nada.
"""

import json
from pathlib import Path
from datetime import datetime
from neo4j import Driver

COLECCIONES = ["recinto", "artista", "evento", "asistente", "asistencia"]


def lee_ndjson(directorio: Path, nombre: str) -> list[dict]:
    """Lee un fichero NDJSON: un documento JSON por línea."""
    ruta = Path(directorio) / f"{nombre}.json"
    return [
        json.loads(linea)
        for linea in ruta.read_text(encoding="utf-8").splitlines()
        if linea.strip()
    ]



def crea_restricciones(driver: Driver) -> None:
    """Crea las restricciones de unicidad del modelo.

    Todo nodo del grafo tiene que tener una etiqueta con restricción de
    unicidad sobre su clave.
    """

    # nombre de Recinto
    driver.execute_query("""
        CREATE CONSTRAINT recinto_nombre IF NOT EXISTS
        FOR (r:Recinto)
        REQUIRE r.nombre IS UNIQUE
    """)

    # email de Asistente
    driver.execute_query("""
        CREATE CONSTRAINT asistente_email IF NOT EXISTS
        FOR (a:Asistente)
        REQUIRE a.email IS UNIQUE
    """)

    # nombre de Artista
    driver.execute_query("""
        CREATE CONSTRAINT artista_nombre IF NOT EXISTS
        FOR (a:Artista)
        REQUIRE a.nombre IS UNIQUE
    """)

    # id_evento de Evento
    driver.execute_query("""
        CREATE CONSTRAINT evento_id IF NOT EXISTS
        FOR (e:Evento)
        REQUIRE e.id_evento IS UNIQUE
    """)

    # nombre de Genero
    driver.execute_query("""
        CREATE CONSTRAINT genero_nombre IF NOT EXISTS
        FOR (g:Genero)
        REQUIRE g.nombre IS UNIQUE
    """)


# MERGE tiene la propiedad de que Si existe, lo reutiliza. Si no existe, lo crea.
def carga_grafo(driver: Driver, directorio: str | Path = "datos") -> dict[str, int]:
    """Construye el grafo completo y devuelve cuántas filas ha procesado.

    El valor de retorno es un diccionario `{"recinto": 6, "artista": 12, ...}`
    con una entrada por colección.

    Las fechas vienen en Extended JSON (`{"$date": "..."}`) y se almacenan
    como tipo temporal, no como texto.
    """
    # TODO
    # convierte el valor de directorio en un objeto de tipo Path
    directorio = Path(directorio)

    # Leemos todos los ficheros NDJSON
    datos = {}

    for nombre in COLECCIONES:
        datos[nombre] = lee_ndjson(directorio, nombre)

    # Creamos las restricciones de unicidad
    crea_restricciones(driver)

    # Cargamos los recintos
    for recinto in datos["recinto"]:

        driver.execute_query("""
            MERGE (r:Recinto {nombre: $nombre})
        """, parameters_={
            "nombre": recinto["nombre"]
        })

    # Cargamos los artistas y sus géneros
    for artista in datos["artista"]:

        # Busca un nodo Artista con el nombre. Si existe, lo reutiliza. Si no existe, lo crea.
        driver.execute_query("""
            MERGE (a:Artista {nombre: $nombre})
        """, parameters_={
            "nombre": artista["nombre"]
        })

        # Iteramos por cada genero y lo convertimos en un nodo independiente. Después lo relacionamos con el Artista
        # Si no existe generos devuelve []
        for nombre_genero in artista.get("generos", []):

            driver.execute_query("""
                MERGE (g:Genero {nombre: $genero})
                WITH g
                MATCH (a:Artista {nombre: $artista})
                MERGE (a)-[:PERTENECE_A]->(g)
            """, parameters_={
                "genero": nombre_genero,
                "artista": artista["nombre"]
            })

    # Cargamos los eventos y los artistas que actúan en ellos
    for evento in datos["evento"]:

        # El MERGE se hace sobe id_evento por que es la clave primaria
        driver.execute_query("""
            MERGE (e:Evento {id_evento: $id_evento})
            SET e.titulo = $titulo
        """, parameters_={
            "id_evento": evento["id_evento"],
            "titulo": evento["titulo"]
        })

        # Relación entre cada artista y el evento
        for nombre_artista in evento.get("artistas", []):

            driver.execute_query("""
                MATCH (a:Artista {nombre: $artista})
                MATCH (e:Evento {id_evento: $id_evento})
                MERGE (a)-[:ACTUADO]->(e)
            """, parameters_={
                "artista": nombre_artista,
                "id_evento": evento["id_evento"]
            })
        
        # Relacionamos el evento con su recinto
        driver.execute_query("""
            MATCH (r:Recinto {nombre: $recinto})
            MATCH (e:Evento {id_evento: $id_evento})
            MERGE (r)-[:CELEBRA]->(e)
        """, parameters_={
            "recinto": evento["recinto"],
            "id_evento": evento["id_evento"]
        })

    # Cargamos los asistentes
    # datetime.fromisoformat() convierte en un objeto datetime.
    for asistente in datos["asistente"]:

        driver.execute_query("""
            MERGE (a:Asistente {email: $email})
            SET a.nombre = $nombre,
                a.direccion = $direccion,
                a.fecha_alta = $fecha_alta
        """, parameters_={
            "email": asistente["email"],
            "nombre": asistente["nombre"],
            "direccion": asistente["direccion"],
            "fecha_alta": datetime.fromisoformat(
                asistente["fecha_alta"]["$date"].replace("Z", "+00:00")
            )
        })

    # Cargamos las asistencias (es una relación) y sus valoraciones
    for asistencia in datos["asistencia"]:

        driver.execute_query("""
            MATCH (a:Asistente {email: $email})
            MATCH (e:Evento {id_evento: $id_evento})
            MERGE (a)-[r:ASISTENCIA]->(e)
            SET r.valoracion = $valoracion
        """, parameters_={
            "email": asistencia["email"],
            "id_evento": asistencia["id_evento"],
            "valoracion": asistencia["valoracion"]
        })

    # Devolvemos el número de documentos procesados
    resultado = {}

    # items devuelve la clave y el valor de cada fila del diccionario datos
    for nombre, documentos in datos.items():
        resultado[nombre] = len(documentos)

    return resultado


# Vacía el grafo entero
# DETACH DELETE elimina el nodo y todas sus relaciones
def vacia_grafo(driver: Driver) -> None:
    """Borra todos los nodos y relaciones del grafo."""
    driver.execute_query("""
        MATCH (n)
        DETACH DELETE n
    """)
