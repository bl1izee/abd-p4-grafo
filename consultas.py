"""EnVivo · fase 4 · consultas sobre el grafo.

Cada consulta es una cadena de Cypher con sus parámetros aparte. **Nunca se
interpola nada en el texto**: los valores van en `params` y el driver los envía
por separado, que es lo que evita la inyección y lo que permite que Neo4j
reutilice el plan de la consulta.

    from consultas import CONSULTAS
    c = CONSULTAS["G1"]
    with driver.session() as s:
        filas = [dict(r) for r in s.run(c["cypher"], **c["params"])]

El diccionario `CONSULTAS` del final ya está escrito y **no debe modificarse**:
es el contrato de corrección.
"""

# ── G1 · Con quién ha coincidido ────────────────────────────────────────────
# Dos personas coinciden si han asistido al mismo evento.
# Devuelve: persona, ciudad, eventos_juntos
# Orden: eventos_juntos descendente y, a igualdad, persona ascendente.
G1 = """
MATCH (a1:Asistente {email: $email})-[:ASISTENCIA]->(e:Evento)<-[:ASISTENCIA]-(a2:Asistente)
WHERE a1 <> a2
WITH a2, 
       COUNT(DISTINCT e) AS eventos_juntos
RETURN
       a2.nombre AS persona,
       split(a2.direccion, ',')[0] AS ciudad,
       eventos_juntos
ORDER BY eventos_juntos DESC, persona ASC
"""

# ── G2 · Artistas que han compartido cartel ─────────────────────────────────
# Devuelve: artista_a, artista_b, eventos_juntos, un_ejemplo (un título)
# Cada pareja debe salir UNA sola vez, no una por sentido.
# Orden: eventos_juntos descendente, luego artista_a y artista_b ascendentes.
G2 = """
MATCH (a:Artista)-[:ACTUADO]->(e:Evento)<-[:ACTUADO]-(b:Artista) // Parejas de artistas que hayan actuado en un mismo evento
WHERE a.nombre < b.nombre // Evitamos que la misma pareja aparezca en ambos sentidos
WITH a, b, count(DISTINCT e) AS eventos_juntos, collect(DISTINCT e.titulo) AS titulos // Agrupa cada pareja, cuenta los eventos distintos que comparten y guarda sus titulos en una lista
RETURN
    a.nombre AS artista_a, // Nombre primer artista
    b.nombre AS artista_b, // Nombre segundo artista
    eventos_juntos, // Numero de eventos compartidos
    head(titulos) AS un_ejemplo // head obtiene el primer titulo de la lista
ORDER BY eventos_juntos DESC, artista_a, artista_b // Ordena de mayor a menor numero de eventos y, en caso de empate, alfabeticamente por los nombres
"""

# ── G3 · Eventos que se perdió pero vieron sus co-asistentes ────────────────
# Eventos a los que la persona NO asistió pero sí alguien con quien ha
# coincidido. Devuelve: evento, coasistentes_que_fueron. Los diez primeros.
# Orden: coasistentes_que_fueron descendente y, a igualdad, evento ascendente.
G3 = """
MATCH (a1:Asistente {email: $email})-[:ASISTENCIA]->(e1:Evento)<-[:ASISTENCIA]-(a2:Asistente)
MATCH (a2)-[:ASISTENCIA]->(e2:Evento)
WHERE NOT (a1)-[:ASISTENCIA]->(e2)
WITH e2, 
       COUNT(DISTINCT a2) AS coasistentes_que_fueron
RETURN
    e2.titulo AS evento,
    coasistentes_que_fueron
ORDER BY coasistentes_que_fueron DESC, evento ASC
LIMIT 10
"""

# ── G4 · Terceros alcanzables en 1..N saltos de co-asistencia ───────────────
# Personas que NO han coincidido con la persona dada, pero sí están a entre 1 y
# N saltos de co-asistencia de alguien con quien ella sí ha coincidido.
# Devuelve: intermedio, tercero, saltos (el mínimo).
# Orden: saltos ascendente, luego intermedio y tercero ascendentes.
#
# N es el parámetro $saltos, de 3 como máximo. Con N = 3 la consulta tiene que
# responder en menos de 5 segundos.
G4 = """
MATCH (persona:Asistente {email: $email})-[:ASISTENCIA]->(:Evento)<-[:ASISTENCIA]-(intermedio:Asistente) // Asistentes que han coincidido con la persona identificada mediante su email
WHERE persona <> intermedio // Que no sea el mismo

MATCH p = (intermedio)-[:ASISTENCIA*2..6]-(tercero:Asistente) // Busca caminos entre el intermedio y otros asistentes, recorriendo entre 2 y 6 relaciones (1 a 3 saltos)
WHERE tercero <> persona // Quita a la persona inicial de los posibles terceros
AND NOT EXISTS { // Comprueba que no exista una coincidencia entre la persona inicial y el tercero
    MATCH (persona)-[:ASISTENCIA]->(:Evento)<-[:ASISTENCIA]-(tercero) // Han acudido al mismo evento
}

WITH intermedio, tercero, min(length(p) / 2) AS saltos // Agrupa cada pareja y utiliza min para quedarse con el camino que tenga menos relaciones, dividiendo entre 2 para obtener los saltos de co-asistencia
WHERE saltos <= $saltos // No superen el numero maximo de saltos

RETURN
    intermedio.nombre AS intermedio, // Nombre
    tercero.nombre AS tercero, // Nombre del tercero
    saltos // Numero minimo de saltos
ORDER BY saltos, intermedio, tercero // Ordena primero por numero de saltos ascendente y despues alfabeticamente por intermedio y tercero
"""

# ── G5 · Camino de influencia entre dos géneros ─────────────────────────────
# Camino más corto entre dos géneros, pasando por artistas que pertenecen a
# ambos. Devuelve: generos (lista), artistas_puente (lista), saltos_de_genero.
#
# Hay varios caminos igual de cortos: devuelve UNA sola fila, la del camino que
# va primero al ordenar por artistas_puente.
#
# Si los dos géneros no están conectados, la consulta no devuelve filas. Eso es
# correcto: hay dos géneros aislados en el grafo.
G5 = """
MATCH (desde:Genero {nombre: $desde}), (hasta:Genero {nombre: $hasta}) // Dos generos indicados mediante sus nombres
MATCH p = allShortestPaths((desde)-[:PERTENECE_A*]-(hasta)) // Caminos mas cortos entre ambos generos recorriendo las relaciones con artistas
WITH
    [n IN nodes(p) WHERE n:Genero | n.nombre] AS generos, // Recorre los nodos del camino, filtra los que son Genero y guarda sus nombres en una lista
    [n IN nodes(p) WHERE n:Artista | n.nombre] AS artistas_puente, // Lo mismo con Artista
    length(p) / 2 AS saltos_de_genero // Numero de relaciones entre dos para obtener los saltos entre generos
ORDER BY artistas_puente // Ordena los caminos por la lista de artistas puente para resolver los empates
LIMIT 1 // Solamente con el primer camino
RETURN
    generos, // Lista de generos del camino
    artistas_puente, // Lista de artistas que conectan los generos
    saltos_de_genero // Numero de saltos entre generos
"""

# ── G6 · Camino más corto entre dos asistentes ──────────────────────────────
# Por relaciones de co-asistencia. Devuelve: personas (lista de nombres),
# eventos_puente (lista de títulos), saltos.
#
# Hay varios caminos igual de cortos: devuelve UNA sola fila, la del camino que
# va primero al ordenar por eventos_puente.
#
# allShortestPaths encouentra todos los caminos mínimos
# [:ASISTENCIA*] permite repetir relaciones  tantas veces como sea necesario para conectar los dos asistentes.
# saltos: Como cada salto entre dos asistentes necesita dos relaciones ASISTENCIA, dividimos entre dos.
G6 = """
MATCH p = allShortestPaths((a1:Asistente {email: $desde})-[:ASISTENCIA*]-(a2:Asistente {email: $hasta}))
WITH
    [n IN nodes(p) WHERE n:Asistente | n.nombre] AS personas,
    [n IN nodes(p) WHERE n:Evento | n.titulo] AS eventos_puente,
    length(p) / 2 AS saltos
RETURN
    personas,
    eventos_puente,
    saltos
ORDER BY eventos_puente ASC
LIMIT 1
"""

# ── G7 · Artistas recomendados ──────────────────────────────────────────────
# Artistas que la persona NO ha visto nunca, pero sí han visto personas con las
# que ha coincidido. Devuelve: artista, coasistentes (cuántos co-asistentes lo
# han visto), eventos (en cuántos eventos distintos), generos (lista ORDENADA).
# Orden: coasistentes descendente, eventos descendente, artista ascendente.
G7 = """
MATCH (persona:Asistente {email: $email})-[:ASISTENCIA]->(:Evento)<-[:ASISTENCIA]-(coasistente:Asistente) // Personas que han coincidido con el asistente inicial
WHERE persona <> coasistente // Que no sea el mismo

MATCH (coasistente)-[:ASISTENCIA]->(evento:Evento)<-[:ACTUADO]-(artista:Artista) // Srtistas que han actuado en eventos a los que han asistido esos coasistentes
WHERE NOT EXISTS { // Asistente inicial no haya visto ya al artista
    MATCH (persona)-[:ASISTENCIA]->(:Evento)<-[:ACTUADO]-(artista) // Evento al que haya asistido la persona y en el que haya actuado el artista
}

WITH artista, count(DISTINCT coasistente) AS coasistentes, count(DISTINCT evento) AS eventos // Cuenta los coasistentes distintos que han visto al artista y sus eventos distintos
MATCH (artista)-[:PERTENECE_A]->(genero:Genero) // Generos a los que pertenece cada artista
WITH artista, coasistentes, eventos, genero.nombre AS genero //Nombre de cada genero
ORDER BY genero // Ordena los generos alfabeticamente
WITH artista, coasistentes, eventos, collect(genero) AS generos // Agrupa los generos ordenados en una lista por artista

RETURN
    artista.nombre AS artista, // Nombre del artista
    coasistentes, // Numero coasistentes distintos que lo han visto
    eventos, // Numero de eventos distintos que ha actuado para esos coasistentes
    generos // Lista de sus generos.
ORDER BY coasistentes DESC, eventos DESC, artista // Ordena por coasistentes descendente, eventos descendente y artista alfabeticamente
"""


# ── Contrato de entrega · no modificar ──────────────────────────────────────
CONSULTAS = {
    "G1": {"cypher": G1, "params": {"email": "ana.torres@example.com"},
           "descripcion": "Con quién ha coincidido Ana Torres"},
    "G2": {"cypher": G2, "params": {},
           "descripcion": "Artistas que han compartido cartel"},
    "G3": {"cypher": G3, "params": {"email": "ana.torres@example.com"},
           "descripcion": "Eventos que se perdió pero vieron sus co-asistentes"},
    "G4": {"cypher": G4, "params": {"email": "ana.torres@example.com", "saltos": 2},
           "descripcion": "Terceros alcanzables en 1..N saltos de co-asistencia"},
    "G5": {"cypher": G5, "params": {"desde": "jazz", "hasta": "electrónica"},
           "descripcion": "Camino de influencia entre dos géneros"},
    "G6": {"cypher": G6, "params": {"desde": "iker.larranaga@example.com",
                                    "hasta": "andres.vila@example.com"},
           "descripcion": "Camino más corto entre dos asistentes"},
    "G7": {"cypher": G7, "params": {"email": "ana.torres@example.com"},
           "descripcion": "Artistas recomendados a Ana Torres"},
}
