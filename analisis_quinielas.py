import pandas as pd
from collections import Counter, defaultdict
import requests
import re
from datetime import date, timedelta, datetime, timezone
import os

# Bypass CCProxy (192.172.0.213:808) - blocks social media, allows enloteria.com
os.environ["NO_PROXY"] = "*"
os.environ["no_proxy"] = "*"

_script_dir = os.path.dirname(os.path.abspath(__file__))
RUTA = os.path.join(_script_dir, "Resultados quinielas completo.xlsx")

def _sesion():
    import requests
    s = requests.Session()
    s.trust_env = False
    s.proxies = {"http": "", "https": ""}
    return s

def hoy_dr():
    """Fecha actual en Republica Dominicana (UTC-4, sin horario de verano)."""
    return (datetime.now(timezone.utc) - timedelta(hours=4)).date()

LOTTERY_MAP = {
    "La Primera": "La Primera Dia",
    "La Primera Medio D\u00eda": "La Primera Dia",
    "La Primera Noche": "La Primera Noche",
    "Anguilla 1 PM": "Anguilla 1PM",
    "Anguilla 10 AM": "Anguilla 10AM",
    "Anguilla 6 PM": "Anguilla 6PM",
    "Anguilla 9 PM": "Anguilla 9PM",
    "La Suerte": "La Suerte Dia",
    "La Suerte D\u00eda": "La Suerte Dia",
    "La Suerte 6PM": "La Suerte Tarde",
    "La Suerte Tarde": "La Suerte Tarde",
    "LoteDom": "Quiniela Lotedom",
    "Loteka": "Quiniela Loteka",
    "Real": "Quiniela Real",
    "Quiniela Pal\u00e9": "Leidsa",
    "Georgia D\u00eda": "Georgia Dia",
    "King Lottery D\u00eda": "King Lottery Dia",
    "King Lottery Medio D\u00eda": "King Lottery Dia",
    "Nacional Gana M\u00e1s": "Gana Mas",
    "Gana M\u00e1s": "Gana Mas",
}

QUEMAITO = "El Quemaito Mayor"

# ==========================================================================
# PRUEBA TEMPORAL (22 oct 2026): loterias excluidas de TODOS los metodos.
# No borra nada del Excel: solo se filtran los datos al cargarlos/usarlos.
# Para volver a incluirlas, dejar la tupla vacia:  LOTERIAS_EXCLUIDAS = ()
# ==========================================================================
LOTERIAS_EXCLUIDAS = ("Haiti", "Georgia", "New Jersey")

def loteria_excluida(nombre):
    """True si la loteria cae en la lista temporal de exclusion."""
    if not LOTERIAS_EXCLUIDAS:
        return False
    n = str(nombre).lower()
    return any(x.lower() in n for x in LOTERIAS_EXCLUIDAS)

def filtrar_excluidas(df):
    """Quita del DataFrame las loterias de la prueba temporal (no toca el Excel)."""
    if not LOTERIAS_EXCLUIDAS or df is None or df.empty:
        return df
    return df[~df["loteria"].map(loteria_excluida)]

def filtrar_scrape(scrape):
    """Quita las loterias excluidas de un dict {loteria: b1}."""
    if not LOTERIAS_EXCLUIDAS or not scrape:
        return scrape
    return {k: v for k, v in scrape.items() if not loteria_excluida(k)}


def inverso(n):
    return int(str(n).zfill(2)[::-1])

def cargar_datos():
    df = pd.read_excel(RUTA)
    df.columns = ["loteria", "fecha", "b1", "b2", "b3"]
    df["loteria"] = df["loteria"].map(lambda x: LOTTERY_MAP.get(x, x))
    df["fecha"] = df["fecha"].dt.date
    df["b1"] = df["b1"].astype("Int64")
    df["b2"] = df["b2"].astype("Int64")
    df["b3"] = df["b3"].astype("Int64")
    df = df.dropna()
    df = filtrar_excluidas(df)
    return df

def construir_indices(df):
    b1_a_fechas = defaultdict(set)
    for _, row in df.iterrows():
        b1_a_fechas[row["b1"]].add(row["fecha"])
    return b1_a_fechas

def analizar(numeros_buscar, b1_a_fechas, df):
    numeros_con_inversos = set()
    for n in numeros_buscar:
        numeros_con_inversos.add(n)
        numeros_con_inversos.add(inverso(n))
    fechas_por_num = {}
    for n in numeros_buscar:
        fechas = b1_a_fechas.get(n, set()) | b1_a_fechas.get(inverso(n), set())
        fechas_por_num[n] = fechas
    numeros_validos = {n for n, f in fechas_por_num.items() if f}
    numeros_invalidos = {n for n, f in fechas_por_num.items() if not f}
    if not numeros_validos:
        problemas = [(n, "nunca ha salido en B1 (ni su inverso)") for n in numeros_invalidos]
        return {}, set(), problemas, {}, 0, set()
    fecha_count = Counter()
    for n, fechas in fechas_por_num.items():
        if fechas:
            for f in fechas:
                fecha_count[f] += 1
    max_count = max(fecha_count.values())
    mejores_fechas = {f for f, c in fecha_count.items() if c == max_count}
    numeros_activos = {n for n in numeros_validos if fechas_por_num[n] & mejores_fechas}
    numeros_inactivos = numeros_validos - numeros_activos
    problemas = ([(n, "nunca ha salido en B1 (ni su inverso)") for n in numeros_invalidos] +
                 [(n, "no coincide el mismo dia con el grupo maximo") for n in numeros_inactivos])
    rows = df[df["fecha"].isin(mejores_fechas) & df["b1"].isin(numeros_con_inversos)]
    contador = Counter()
    pares = defaultdict(Counter)
    for _, row in rows.iterrows():
        b1, b2, b3 = row["b1"], row["b2"], row["b3"]
        for companion, other in [(b2, b3), (b3, b2)]:
            if companion not in numeros_con_inversos:
                contador[companion] += 1
                pares[companion][other] += 1
    mejores_pares = {}
    for comp, pair_counter in pares.items():
        if pair_counter:
            mejor_num, mejor_count = pair_counter.most_common(1)[0]
            mejores_pares[comp] = (mejor_num, mejor_count)
    return contador, mejores_fechas, problemas, mejores_pares, max_count, numeros_activos

def predecir_b1(pool, b1_a_fechas, df):
    pool_con_inv = set(pool)
    for n in pool:
        pool_con_inv.add(inverso(n))
    fecha_count = Counter()
    for _, row in df.iterrows():
        if row["b1"] in pool_con_inv:
            fecha_count[row["fecha"]] += 1
    if not fecha_count:
        return {}, set(), 0, {}
    max_count = max(fecha_count.values())
    mejores_fechas = {f for f, c in fecha_count.items() if c == max_count}
    rows = df[df["fecha"].isin(mejores_fechas)]
    contador = Counter()
    pale = defaultdict(Counter)
    for _, row in rows.iterrows():
        b1 = row["b1"]
        contador[b1] += 1
        pale[b1][row["b2"]] += 1
        pale[b1][row["b3"]] += 1
    mejores_pales = {}
    for b1, pc in pale.items():
        if pc:
            mejores_pales[b1] = pc.most_common(1)[0]
    return contador, mejores_fechas, max_count, mejores_pales

def jugar_b2b3(b1_a_fechas, df):
    print("=== METODO 1: ACOMPANANTES B2/B3 ===")
    print("Cada numero incluye automaticamente su inverso (ej: 30 <-> 03)\n")
    while True:
        entrada = input("Numeros B1 (0-99, ej: 12 45 83) o 'salir': ").strip()
        if entrada.lower() in ("salir", "exit", "q"):
            break
        entrada = entrada.replace(",", " ").replace("-", " ")
        try:
            numeros = sorted({int(x) for x in entrada.split()})
            if not all(0 <= n <= 99 for n in numeros):
                print("Solo numeros entre 0 y 99\n"); continue
        except ValueError:
            print("Entrada invalida.\n"); continue
        contador, fechas, problemas, mejores_pares, max_count, _ = analizar(numeros, b1_a_fechas, df)
        print(f"\n--- Resultados B1={numeros} ---")
        if problemas:
            print(f"Maximo que coincide el mismo dia: {max_count}/{len(numeros)}")
            for num, motivo in problemas:
                print(f"  - {num}: {motivo}")
        print(f"Analizando {len(fechas)} fechas\n")
        if contador:
            print(f"{'#':<5}{'Frec':<8}{'%':<8}{'Mejor par':<14}")
            print("-" * 35)
            for num, count in contador.most_common(10):
                pct = count / len(fechas) * 100
                par_str = ""
                if num in mejores_pares:
                    pn, pc = mejores_pares[num]
                    par_str = f"+{pn} ({pc})"
                print(f"{num:<5}{count:<8}{pct:.1f}%{par_str:<14}")
        else:
            print("Sin acompanantes en B2/B3.")
        print()

def jugar_b1(b1_a_fechas, df):
    print("=== METODO 2: B1 DE FECHA SIMILAR (MANUAL) ===")
    print("Busca fecha historica con mas B1s del pool y predice los que faltan\n")
    while True:
        entrada = input("Pool de B1s del dia (0-99, ej: 12 45 83) o 'salir': ").strip()
        if entrada.lower() in ("salir", "exit", "q"):
            break
        entrada = entrada.replace(",", " ").replace("-", " ")
        try:
            numeros = sorted({int(x) for x in entrada.split()})
            if not all(0 <= n <= 99 for n in numeros):
                print("Solo numeros entre 0 y 99\n"); continue
        except ValueError:
            print("Entrada invalida.\n"); continue
        mostrar_prediccion(numeros, b1_a_fechas, df)

def jugar_auto(b1_a_fechas, df):
    print("=== METODO 1: AUTOMATICO DEL DIA ===")
    print("Scrapea resultados de hoy y predice los B1s que faltan\n")
    pool = scrapear_hoy()
    if not pool:
        print("No se pudieron obtener resultados.")
        return
    print(f"B1s encontrados hoy ({len(pool)}): {pool}\n")
    mostrar_prediccion(pool, b1_a_fechas, df)

def scrapear_fecha(fecha):
    import json
    fecha_str = fecha.strftime("%Y-%m-%d")
    url = f"https://enloteria.com/resultados-loterias-{fecha_str}"
    print(f"Scrapeando {url} ...")
    try:
        session = requests.Session()
        session.trust_env = False  # Ignore environment proxy settings
        resp = session.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        resp.encoding = "utf-8"
    except Exception as e:
        print(f"Error de conexion: {e}")
        return []
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', resp.text, re.DOTALL)
    if not m:
        print("No se encontro JSON-LD en la pagina.")
        return []
    try:
        data = json.loads(m.group(1))
    except Exception as e:
        print(f"Error parseando JSON: {e}")
        return []
    eventos = data.get("@graph", []) if isinstance(data, dict) and "@graph" in data else (data if isinstance(data, list) else [])
    loterias = []
    for ev in eventos:
        if not isinstance(ev, dict) or ev.get("@type") != "Event":
            continue
        props = ev.get("additionalProperty")
        if not props:
            continue
        b1 = None
        for p in props:
            if isinstance(p, dict) and p.get("name") == "Primer Premio":
                b1 = int(p["value"])
                break
        if b1 is None:
            continue
        nombre = ev.get("name", "")
        inicio = ev.get("startDate", "")
        if loteria_excluida(nombre):
            continue
        loterias.append((nombre, inicio, b1))
    if not loterias:
        print(f"No se encontraron sorteos en {fecha_str}.")
        return []
    loterias.sort(key=lambda x: x[1])
    print(f"Encontrados {len(loterias)} sorteos: {[b1 for _, _, b1 in loterias]}")
    return [b1 for _, _, b1 in loterias]

def scrapear_hoy():
    return filtrar_scrape(scrapear_fecha(hoy_dr()))

def scrapear_fecha_dict(fecha):
    import json
    if fecha == hoy_dr():
        url = "https://enloteria.com/resultados-loterias-hoy"
    else:
        fecha_str = fecha.strftime("%Y-%m-%d")
        url = f"https://enloteria.com/resultados-loterias-{fecha_str}"
    try:
        session = requests.Session()
        session.trust_env = False  # Ignore environment proxy settings
        resp = session.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        resp.encoding = "utf-8"
    except Exception:
        return {}
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', resp.text, re.DOTALL)
    if not m:
        return {}
    try:
        data = json.loads(m.group(1))
    except Exception:
        return {}
    eventos = data.get("@graph", []) if isinstance(data, dict) and "@graph" in data else (data if isinstance(data, list) else [])
    resultado = {}
    for ev in eventos:
        if not isinstance(ev, dict) or ev.get("@type") != "Event":
            continue
        props = ev.get("additionalProperty")
        if not props:
            continue
        b1 = None
        for p in props:
            if isinstance(p, dict) and p.get("name") == "Primer Premio":
                b1 = int(p["value"])
                break
        if b1 is None:
            continue
        nombre = ev.get("name", "")
        nombre_norm = LOTTERY_MAP.get(nombre, nombre)
        resultado[nombre_norm] = b1
    return filtrar_scrape(resultado)

def analizar_decenas(numeros):
    decenas = {}
    conjunto = set(numeros)
    for d in range(10):
        inicio = d * 10
        fin = inicio + 9
        salieron = sorted([n for n in numeros if inicio <= n <= fin])
        faltaron = sorted([n for n in range(inicio, fin + 1) if n not in conjunto])
        inversos = {}
        for n in faltaron:
            inv = inverso(n)
            if inv in conjunto:
                inversos[n] = inv
        if salieron or inversos:
            decenas[d] = {"rango": f"{inicio:02d}-{fin}", "salieron": salieron, "faltaron": faltaron, "inversos": inversos}
    return decenas

def jugar_anguila(df):
    print("=== METODO ANGUILA ===")
    print("Muestra los B1 que mas salen el mismo dia en Anguilla\n")
    ang = df[df["loteria"].str.contains("Anguilla", case=False, na=False)].copy()
    if ang.empty:
        print("No hay datos de Anguilla.")
        return
    ang["horario"] = ang["loteria"].str.replace("Anguilla", "", case=False).str.strip()
    while True:
        entrada = input("Numeros B1 de Anguilla (0-99, ej: 12 45 83) o 'salir': ").strip()
        if entrada.lower() in ("salir", "exit", "q"):
            break
        entrada = entrada.replace(",", " ").replace("-", " ")
        try:
            numeros = sorted({int(x) for x in entrada.split()})
            if not all(0 <= n <= 99 for n in numeros):
                print("Solo numeros entre 0 y 99\n"); continue
        except ValueError:
            print("Entrada invalida.\n"); continue
        pool = set(numeros)
        for n in numeros:
            pool.add(inverso(n))
        match = ang[ang["b1"].isin(pool)]
        if match.empty:
            print("Ninguno de esos numeros ha salido en B1 de Anguilla.\n")
            continue
        fechas = set(match["fecha"])
        rows = ang[ang["fecha"].isin(fechas)]
        contador = Counter()
        horarios_por_num = defaultdict(set)
        for _, row in rows.iterrows():
            b1 = int(row["b1"])
            contador[b1] += 1
            horarios_por_num[b1].add(row["horario"])
        print(f"\n--- Anguila B1={numeros} ---")
        print(f"{len(match)} coincidencias en {len(fechas)} dias")
        print(f"Total sorteos Anguilla en esos dias: {len(rows)}")
        print(f"\n{'#':<5}{'Frec':<8}{'%':<8}Horarios")
        print("-" * 40)
        for num, count in contador.most_common(10):
            pct = count / len(fechas) * 100
            hrs = ", ".join(sorted(horarios_por_num[num])[:3])
            if len(horarios_por_num[num]) > 3:
                hrs += "..."
            print(f"{num:<5}{count:<8}{pct:.1f}%{hrs:<20}")
        print()

def mostrar_prediccion(numeros, b1_a_fechas, df):
    contador, fechas, max_count, mejores_pales = predecir_b1(numeros, b1_a_fechas, df)
    print(f"\n--- Pool B1={numeros} ---")
    print(f"Fecha(s) con max coincidencias: {len(fechas)} | {max_count}/{len(numeros)}")
    if fechas:
        print(f"Fechas: {sorted(fechas)[:5]}")
    print()
    if contador:
        print(f"{'#':<5}{'Frec':<8}{'%':<8}{'Mejor pale':<14}")
        print("-" * 35)
        for num, count in contador.most_common(10):
            pct = count / len(fechas) * 100
            pal_str = ""
            if num in mejores_pales:
                pn, pc = mejores_pales[num]
                pal_str = f"+{pn} ({pc})"
            print(f"{num:<5}{count:<8}{pct:.1f}%{pal_str:<14}")
    else:
        print("Sin candidatos.")
    print()

def obtener_calientes(df, top_n=10):
    b1_counts = df["b1"].value_counts()
    total = b1_counts.sum()
    hot = [(int(num), int(count), count / total * 100) for num, count in b1_counts.head(top_n).items()]
    cold = [(int(num), int(count), count / total * 100) for num, count in b1_counts.tail(top_n).items()]
    return hot, cold, total

def pares_frecuentes(df, top_n=10):
    b1_b2 = df.groupby(["b1", "b2"]).size().reset_index(name="freq").sort_values("freq", ascending=False).head(top_n)
    b1_b3 = df.groupby(["b1", "b3"]).size().reset_index(name="freq").sort_values("freq", ascending=False).head(top_n)
    b1_b2_pairs = [(int(r["b1"]), int(r["b2"]), int(r["freq"])) for _, r in b1_b2.iterrows()]
    b1_b3_pairs = [(int(r["b1"]), int(r["b3"]), int(r["freq"])) for _, r in b1_b3.iterrows()]
    return b1_b2_pairs, b1_b3_pairs

def cargar_secuencias(ruta):
    secuencias = []
    with open(ruta, encoding="utf-8") as f:
        for linea in f:
            linea = linea.strip()
            if not linea:
                continue
            nums = []
            for tok in linea.split("-"):
                tok = tok.strip()
                if tok == "" or not tok.isdigit():
                    continue
                nums.append(int(tok))
            if nums:
                secuencias.append(nums)
    return secuencias

def analizar_secuencias(secuencias, resultados):
    res_set = set(resultados)
    for n in resultados:
        res_set.add(inverso(n))
    resultados_por_secuencia = []
    for idx, seq in enumerate(secuencias):
        acertados = []
        faltantes = []
        for n in seq:
            if n in res_set or inverso(n) in res_set:
                acertados.append(n)
            else:
                faltantes.append(n)
        resultados_por_secuencia.append({
            "id": idx,
            "secuencia": seq,
            "num_acertados": len(acertados),
            "total": len(seq),
            "acertados": acertados,
            "faltantes": faltantes,
        })
    resultados_por_secuencia.sort(key=lambda x: (-x["num_acertados"], x["total"]))
    return resultados_por_secuencia

def transformar_reverso(n):
    """Convierte cada digito d -> (d+5)%10 (1=6, 2=7, 3=8, 4=9, 5=0, y viceversa)."""
    return int("".join(str((int(d) + 5) % 10) for d in f"{n:02d}"))

def b1_ayer_loteria(loteria, df):
    """Ultimo B1 de la loteria dado anterior a hoy (idealmente el de ayer)."""
    ayer = hoy_dr() - timedelta(days=1)
    if loteria == QUEMAITO:
        ldf = cargar_datos_quemaito()
    else:
        ldf = df[df["loteria"] == loteria]
    if ldf.empty:
        return None
    ldf = ldf.sort_values("fecha")
    prev = ldf[ldf["fecha"] <= ayer]
    if prev.empty:
        return None
    return int(prev.iloc[-1]["b1"])

def cruzar_secuencias_lotseq(secuencias, b1s_hoy, prediccion):
    """Secuencias con mas de un B1 salido hoy, cruzadas con el pool LOTSEQ.
    Todo se compara con sus inversos (01=10)."""
    b1_set = set(b1s_hoy)
    pool = {n for n, _ in prediccion}
    cruzados = set()
    for seq in secuencias:
        aciertos = [n for n in seq if n in b1_set or inverso(n) in b1_set]
        if len(aciertos) > 1:
            for n in seq:
                if n in pool or inverso(n) in pool:
                    cruzados.add(min(n, inverso(n)))
    return sorted(cruzados)


def cruzar_secuencias_loteria(loteria, df, b1_a_fechas):
    """Cruza SUPER PALE HOY/MAÑANA, PREDICCION MANUAL (ultimo B1), B2/B3 AYER y LOTSEQ.
    Devuelve top 10 numeros que mas se repiten entre fuentes (por inverso)."""
    fuentes = []  # lista de [(num, peso), ...]

    # SUPER PALE HOY (numeros de los 10 pares)
    contador, _, _ = super_pale_dia_como_hoy(df)
    if contador:
        pares = super_pale_pares(contador, 10)
        nums = {}
        for a, b in pares:
            for n in (a, b):
                nums[n] = max(nums.get(n, 0), int(contador.get(n, 0)))
        fuentes.append(list(nums.items()))

    # SUPER PALE MAÑANA (numeros de los 10 pares)
    manana = hoy_dr() + timedelta(days=1)
    contador2, _, _ = super_pale_dia(df, manana)
    if contador2:
        pares2 = super_pale_pares(contador2, 10)
        nums2 = {}
        for a, b in pares2:
            for n in (a, b):
                nums2[n] = max(nums2.get(n, 0), int(contador2.get(n, 0)))
        fuentes.append(list(nums2.items()))

    # LOTSEQ
    prediccion, ultimo, ultima_fecha, total = predecir_loteria_secuencia(loteria, df)
    if prediccion:
        fuentes.append([(int(n), int(c)) for n, c in prediccion])

    # PREDICCION MANUAL (solo B1s) usando ultimo B1 de la loteria
    if ultimo is not None:
        contador_b1, _, _, _ = predecir_b1([int(ultimo)], b1_a_fechas, df)
        if contador_b1:
            top_b1 = contador_b1.most_common(10)
            fuentes.append([(int(n), int(c)) for n, c in top_b1])

    # B2/B3 DE AYER
    top10_b2b3, _ayer = repeticiones_2da_3ra_ayer(df)
    if top10_b2b3:
        fuentes.append([(int(n), int(c)) for n, c in top10_b2b3])

    # Cruzar por inverso (clave = min(n, inverso(n)))
    score = {}
    for items in fuentes:
        vistos = set()
        for n, peso in items:
            k = min(int(n), inverso(int(n)))
            if k in vistos:
                continue
            vistos.add(k)
            if k not in score:
                score[k] = {"sources": 0, "peso": 0}
            score[k]["sources"] += 1
            score[k]["peso"] += int(peso)

    ranking = sorted(score.items(), key=lambda x: (-x[1]["sources"], -x[1]["peso"], x[0]))
    top10 = [n for n, _ in ranking[:10]]
    return top10, ultimo, ultima_fecha

def numeros_atrasados(df, dias=7):
    desde = hoy_dr() - timedelta(days=dias)
    df_filtrado = df[df["fecha"] >= desde]
    salidos = set(df_filtrado["b1"].dropna().astype(int))
    atrasados = [n for n in range(100) if n not in salidos]
    return atrasados, len(salidos), len(df_filtrado)

def normalizar_loteria(nombre):
    return re.sub(r"(\d)\s+(AM|PM)", r"\1\2", nombre, flags=re.IGNORECASE)

def anguila_horarios_ordenados():
    return ["8AM", "9AM", "10AM", "11AM", "12PM", "1PM", "2PM", "3PM", "4PM", "5PM", "6PM", "7PM", "8PM", "9PM", "10PM"]

def _hora_a_24h(tag):
    m = re.match(r"(\d+)(AM|PM)", tag.strip(), re.IGNORECASE)
    if not m:
        return None
    h = int(m.group(1))
    if m.group(2).upper() == "PM" and h != 12:
        h += 12
    if m.group(2).upper() == "AM" and h == 12:
        h = 0
    return h

def precomputar_cache_anguila(df):
    ang = df[df["loteria"].str.contains("Anguilla", case=False, na=False)].copy()
    if ang.empty:
        return {}, {}
    ang["norm"] = ang["loteria"].apply(normalizar_loteria)

    horarios = anguila_horarios_ordenados()
    tag_fecha_b1 = defaultdict(dict)
    for _, row in ang.iterrows():
        for t in horarios:
            if row["norm"].endswith(t):
                tag_fecha_b1[t][row["fecha"]] = int(row["b1"])
                break

    cache = {}
    dias_cache = {}
    for tag in horarios[:-1]:
        sig_tag = horarios[horarios.index(tag) + 1]
        sig_fecha_b1 = tag_fecha_b1.get(sig_tag, {})

        for n in range(100):
            pool = {n, inverso(n)}
            fechas = {f for f, b in tag_fecha_b1[tag].items() if b in pool}
            if not fechas:
                continue

            counter = Counter()
            for f in fechas:
                if f in sig_fecha_b1:
                    counter[sig_fecha_b1[f]] += 1
                sig_dia = f + timedelta(days=1)
                if sig_dia in sig_fecha_b1:
                    counter[sig_fecha_b1[sig_dia]] += 1

            if counter:
                cache[(tag, n)] = counter
                dias_cache[(tag, n)] = sum(counter.values())

    # Caso especial: 10PM -> 8AM del dia siguiente
    tag_10pm = "10PM"
    sig_tag_8am = "8AM"
    sig_fb_8am = tag_fecha_b1.get(sig_tag_8am, {})
    if tag_10pm in tag_fecha_b1:
        for n in range(100):
            pool = {n, inverso(n)}
            fechas = {f for f, b in tag_fecha_b1[tag_10pm].items() if b in pool}
            if not fechas:
                continue
            counter = Counter()
            for f in fechas:
                sig_dia = f + timedelta(days=1)
                if sig_dia in sig_fb_8am:
                    counter[sig_fb_8am[sig_dia]] += 1
            if counter:
                cache[(tag_10pm, n)] = counter
                dias_cache[(tag_10pm, n)] = sum(counter.values())

    return cache, dias_cache

def predecir_anguila_siguiente(b1_actual, horario_tag, df, cache=None, dias_cache=None):
    h_actual = _hora_a_24h(horario_tag)
    if h_actual is None:
        return None, None, 0
    horarios = anguila_horarios_ordenados()
    if h_actual >= 22:
        sig_tag = "8AM"
    else:
        h_sig = h_actual + 1
        sig_tag_list = [t for t in horarios if _hora_a_24h(t) == h_sig]
        if not sig_tag_list:
            return None, None, 0
        sig_tag = sig_tag_list[0]

    if cache is not None:
        key = (horario_tag, b1_actual)
        if key not in cache:
            key = (horario_tag, inverso(b1_actual))
            if key not in cache:
                return None, sig_tag, 0
        total_dias = dias_cache.get(key, max(sum(cache[key].values()), 1)) if dias_cache else max(sum(cache[key].values()), 1)
        return cache[key], sig_tag, total_dias

    ang_norm = df[df["loteria"].str.contains("Anguilla", case=False, na=False)].copy()
    if ang_norm.empty:
        return None, None, 0
    ang_norm["norm"] = ang_norm["loteria"].apply(normalizar_loteria)

    pool = {b1_actual, inverso(b1_actual)}
    curr = ang_norm[ang_norm["norm"].str.endswith(horario_tag, na=False) & ang_norm["b1"].isin(pool)]
    if curr.empty:
        return None, None, 0

    fechas = set(curr["fecha"])
    fechas_y_sig = fechas | {f + timedelta(days=1) for f in fechas}
    sig = ang_norm[ang_norm["norm"].str.endswith(sig_tag, na=False) & ang_norm["fecha"].isin(fechas_y_sig)]
    if sig.empty:
        return None, sig_tag, 0

    contador = Counter(int(b1) for b1 in sig["b1"])
    return contador, sig_tag, sum(contador.values())

def predecir_anguila_auto(df):
    """
    ANGUILA SIGUIENTE HORA automatico.
    Toma el ultimo sorteo de Anguilla de hoy y predice la siguiente hora.
    Parte A: 5 numeros que salieron en la siguiente hora (mismo dia) tras ese B1.
    Parte B: 10 B1 de TODOS los sorteos de Anguilla en los dias historicos donde
             salio al menos 1 de los B1 de hoy hasta la hora actual (incluye
             inversos y excluye los numeros que ya salieron hoy).
    Devuelve: (counter_a, counter_b, b1_actual, tag_actual, tag_sig, total_a, total_b)
    """
    from collections import Counter, defaultdict
    from datetime import date

    ang = df[df["loteria"].str.contains("Anguilla", case=False, na=False)].copy()
    if ang.empty:
        return None
    ang["norm"] = ang["loteria"].apply(normalizar_loteria)
    horarios = anguila_horarios_ordenados()

    tag_fecha_b1 = defaultdict(dict)
    ang_draws = defaultdict(list)
    for _, row in ang.iterrows():
        for t in horarios:
            if row["norm"].endswith(t):
                tag_fecha_b1[t][row["fecha"]] = int(row["b1"])
                break
        ang_draws[row["fecha"]].append((int(row["b1"]), int(row["b2"]), int(row["b3"])))

    fecha_b1s = defaultdict(set)
    for t in horarios:
        for f, b in tag_fecha_b1[t].items():
            fecha_b1s[f].add(int(b))

    hoy_b1 = {}
    try:
        scrape = scrapear_fecha_dict(hoy_dr())
        scrape = filtrar_scrape(scrape)
    except Exception:
        scrape = obtener_scrape_hoy()
    for nombre, b1 in scrape.items():
        if "Anguilla" in nombre:
            norm = normalizar_loteria(nombre)
            for t in horarios:
                if norm.endswith(t):
                    hoy_b1[t] = int(b1)
                    break
    hoy = hoy_dr()
    for t in horarios:
        if hoy in tag_fecha_b1[t]:
            hoy_b1[t] = tag_fecha_b1[t][hoy]

    tags_hoy = [t for t in horarios if t in hoy_b1]
    if not tags_hoy:
        return None

    tag_actual = tags_hoy[-1]
    idx = horarios.index(tag_actual)
    if idx + 1 >= len(horarios):
        tag_sig = "8AM"
    else:
        tag_sig = horarios[idx + 1]
    b1_actual = hoy_b1[tag_actual]

    sig_fb = tag_fecha_b1.get(tag_sig, {})

    # PARTE A: siguiente hora tras el B1 actual (top 5 en el formateo)
    pool_a = {b1_actual, inverso(b1_actual)}
    counter_a = Counter()
    es_wrap_noche = (tag_actual == "10PM")
    for f, b in tag_fecha_b1[tag_actual].items():
        if b in pool_a:
            if es_wrap_noche:
                f_sig = f + timedelta(days=1)
            else:
                f_sig = f
            if f_sig in sig_fb:
                counter_a[sig_fb[f_sig]] += 1

    # PARTE B: cualquier dia historico (excepto hoy) donde salio al menos 1 de
    # los B1 de hoy; en esos dias cuenta los B1 de TODOS los sorteos de Anguilla,
    # excluyendo los numeros que ya salieron hoy (numero e inverso).
    pool_b = set()
    for t in tags_hoy:
        pool_b.add(hoy_b1[t])
        pool_b.add(inverso(hoy_b1[t]))
    counter_b = Counter()
    if pool_b:
        ya_salieron = set(pool_b)
        for f, bs in fecha_b1s.items():
            if f == hoy or not (pool_b & bs):
                continue
            for b1, _b2, _b3 in ang_draws.get(f, []):
                if b1 not in ya_salieron:
                    counter_b[b1] += 1

    total_a = sum(counter_a.values())
    total_b = sum(counter_b.values())
    return counter_a, counter_b, b1_actual, tag_actual, tag_sig, total_a, total_b

def super_pale_dia(df, fecha=None):
    """
    SUPER PALE de una fecha de referencia (por defecto hoy).

    Usa los B1s que salieron 'un dia como <fecha>' en anos anteriores:
    mismo mes y dia, con fecha ESTRICTAMENTE anterior a <fecha> (sin
    look-ahead). Considera inversos: 03 y 30 cuentan como el mismo par.
    Devuelve: (contador_pares, fecha, total_sorteos); contador None si no
    hay historial para ese dia.
    """
    from collections import Counter
    fecha = fecha or hoy_dr()
    s = pd.to_datetime(df["fecha"])
    mask = ((s.dt.month == fecha.month) & (s.dt.day == fecha.day)
            & (s.dt.date < fecha))
    filtrado = df[mask]
    if filtrado.empty:
        return None, fecha, 0
    # Contar por par (min(n, inverso(n))) -> 03 y 30 cuentan juntos
    contador = Counter(_par_key(int(b)) for b in filtrado["b1"])
    return contador, fecha, sum(contador.values())

def super_pale_dia_como_hoy(df):
    """SUPER PALE de hoy (wrapper historico de super_pale_dia)."""
    return super_pale_dia(df, hoy_dr())

def _par_key(n):
    return min(n, ((n % 10) * 10 + n // 10))

def super_pale_pares(contador, n_pares=10):
    """
    Genera 'super pale' (pares) con los pares B1 mas repetidos (cada bolo
    incluye su inverso: 03/30 es un solo numero). Cada par aporta tantos
    pares como veces se repite, emparejado con los siguientes mas repetidos
    (sin repetir el mismo par).
    """
    numeros = [k for k, _ in contador.most_common()]
    pares = []
    for i in range(len(numeros)):
        reps = contador[numeros[i]]
        for j in range(i + 1, min(i + 1 + reps, len(numeros))):
            pares.append((numeros[i], numeros[j]))
            if len(pares) >= n_pares:
                return pares
    return pares

def scrapear_quemaito_historial():
    """Scrapea la pagina individual de El Quemaito Mayor (-hoy).
    Devuelve dict {fecha_iso: numero} con los ultimos ~14 sorteos publicados."""
    import json
    url = "https://enloteria.com/resultados-el-quemaito-mayor-hoy"
    try:
        session = requests.Session()
        session.trust_env = False  # Ignore environment proxy settings
        resp = session.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        resp.encoding = "utf-8"
    except Exception:
        return {}
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', resp.text, re.DOTALL)
    if not m:
        return {}
    try:
        data = json.loads(m.group(1))
    except Exception:
        return {}
    eventos = data.get("@graph", []) if isinstance(data, dict) and "@graph" in data else (data if isinstance(data, list) else [])
    out = {}
    for ev in eventos:
        if not isinstance(ev, dict) or ev.get("@type") != "Event":
            continue
        props = ev.get("additionalProperty")
        if not props:
            continue
        fecha_s = None
        num = None
        for p in props:
            if isinstance(p, dict):
                if p.get("name") == "Fecha del Sorteo":
                    fecha_s = p.get("value")
                elif p.get("name") == "N\u00famero 1":
                    num = int(p["value"]) if p.get("value") else None
        if fecha_s and num is not None:
            out[fecha_s] = num
    return out

def cargar_datos_quemaito():
    """Carga el historial de El Quemaito Mayor desde el Excel.
    Este sorteo solo publica un numero (b2/b3 vacios), por eso cargar_datos()
    lo descarta con dropna() y se maneja por separado."""
    df = pd.read_excel(RUTA)
    df.columns = ["loteria", "fecha", "b1", "b2", "b3"]
    df = df[df["loteria"] == QUEMAITO].copy()
    if df.empty:
        return df
    df["fecha"] = pd.to_datetime(df["fecha"]).dt.date
    df["b1"] = df["b1"].astype(int)
    return df.sort_values("fecha").reset_index(drop=True)

def predecir_loteria_secuencia(loteria, df):
    from collections import Counter, defaultdict

    ultimo = None
    ultima_fecha = None
    ldf = None

    if loteria == QUEMAITO:
        # Historial propio (solo B1, del Excel) + top-up con los ~14 ultimos sorteos de su pagina individual
        ldf = cargar_datos_quemaito()
        recientes = scrapear_quemaito_historial()
        if recientes:
            frescos = [{"fecha": date.fromisoformat(f), "b1": n} for f, n in sorted(recientes.items())]
            if ldf.empty:
                ldf = pd.DataFrame(frescos)
            else:
                max_fecha = max(ldf["fecha"])
                faltantes = [r for r in frescos if r["fecha"] > max_fecha]
                if faltantes:
                    ldf = pd.concat([ldf, pd.DataFrame(faltantes)], ignore_index=True).sort_values("fecha").reset_index(drop=True)
        if ldf.empty or len(ldf) < 2:
            return None, None, None, 0
        ultimo = int(ldf.iloc[-1]["b1"])
        ultima_fecha = ldf.iloc[-1]["fecha"]
    else:
        scrape_hoy = obtener_scrape_hoy()
        if scrape_hoy and loteria in scrape_hoy:
            ultimo = scrape_hoy[loteria]
            ultima_fecha = hoy_dr()

        ldf = df[df["loteria"] == loteria].sort_values("fecha")
        if ultimo is None:
            if len(ldf) < 2:
                return None, None, None, 0
            ultimo = int(ldf.iloc[-1]["b1"])
            ultima_fecha = ldf.iloc[-1]["fecha"]

    seq = defaultdict(Counter)
    b1_prev = None
    for _, row in ldf.iterrows():
        if b1_prev is not None:
            siguiente = int(row["b1"])
            seq[b1_prev][min(siguiente, inverso(siguiente))] += 1
        b1_prev = int(row["b1"])

    if ultimo not in seq:
        return [], ultimo, ultima_fecha, 0

    siguientes = seq[ultimo]
    total = sum(siguientes.values())
    n_top = 30 if loteria == QUEMAITO else 10
    return siguientes.most_common(n_top), ultimo, ultima_fecha, total


def buscar_loterias(query, df):
    import re
    q = re.sub(r"[^a-z0-9]", "", query.lower())
    loterias = list(df["loteria"].unique())
    if QUEMAITO not in loterias:
        loterias.append(QUEMAITO)
    matches = []
    for l in sorted(loterias):
        if loteria_excluida(l):
            continue
        l_norm = re.sub(r"[^a-z0-9]", "", l.lower())
        if q in l_norm:
            matches.append(l)
    return matches

LOTTERY_SCHEDULE = {
    "Quiniela Lotedom": 720, "La Primera Dia": 720,
    "Georgia Dia": 750, "King Lottery Dia": 750, "La Suerte Dia": 750,
    "New Jersey Tarde": 779, "Quiniela Real": 780, "Florida Dia": 810,
    "New York Tarde": 870, "Gana Más": 870,
    "La Suerte Tarde": 1080, "La Primera Noche": 1140,
    "King Lottery Noche": 1170, "Quiniela Loteka": 1200,
    "Leidsa": 1260, "Nacional Noche": 1260, "Florida Noche": 1290,
    "New York Noche": 1350, "New Jersey Noche": 1380, "Georgia Noche": 1410,
}

ANGUIILA_MINUTOS = {
    "8AM": 480, "9AM": 540, "10AM": 600, "11AM": 660,
    "12PM": 720, "1PM": 780, "2PM": 840, "3PM": 900,
    "4PM": 960, "5PM": 1020, "6PM": 1080, "7PM": 1140,
    "8PM": 1200, "9PM": 1260, "10PM": 1320
}

def metodo_final(df, anguila_cache=None, anguila_dias_cache=None):
    scrape = obtener_scrape_hoy()
    anguila_horarios = anguila_horarios_ordenados()

    hora_actual = None
    b1_anguila = None
    for i in range(len(anguila_horarios) - 1, -1, -1):
        tag = anguila_horarios[i]
        nombre_ang = f"Anguilla {tag}"
        nombre_norm = LOTTERY_MAP.get(nombre_ang, nombre_ang)
        if nombre_norm in scrape:
            hora_actual = tag
            b1_anguila = scrape[nombre_norm]
            break

    if hora_actual is None or b1_anguila is None:
        ang_hoy = [l for l in scrape if "anguilla" in l.lower()]
        return None, None, None, None, ang_hoy

    pred_acomp = Counter()
    pool = {b1_anguila, inverso(b1_anguila)}
    b1_a_fechas = construir_indices(df)
    fechas_match = set()
    for n in pool:
        fechas_match |= b1_a_fechas.get(n, set())
    if fechas_match:
        df_match = df[df["fecha"].isin(fechas_match) & df["b1"].isin(pool)]
        for _, row in df_match.iterrows():
            b2, b3 = int(row["b2"]), int(row["b3"])
            if b2 not in pool:
                pred_acomp[b2] += 1
            if b3 not in pool:
                pred_acomp[b3] += 1

    pred_ang, sig_tag, total_dias = predecir_anguila_siguiente(
        b1_anguila, hora_actual, df, anguila_cache, anguila_dias_cache
    )
    if pred_ang is None:
        pred_ang = Counter()

    pred_combinada = Counter()
    for n, c in pred_acomp.most_common(10):
        pred_combinada[n] += c * 2
    for n, c in pred_ang.most_common(10):
        pred_combinada[n] += c * 2

    return b1_anguila, hora_actual, sig_tag, pred_combinada.most_common(15), scrape


# Cache para scraping de hoy
_scrape_cache = {}
_scrape_cache_fecha = None

def obtener_scrape_hoy():
    """Devuelve los resultados de hoy. Usa cache si es del mismo dia, si no scrapea y guarda con fecha."""
    global _scrape_cache, _scrape_cache_fecha
    hoy = hoy_dr()
    if _scrape_cache_fecha == hoy and _scrape_cache:
        return _scrape_cache
    try:
        scrape = scrapear_fecha_dict(hoy)
        scrape = filtrar_scrape(scrape)
        scrape = filtrar_scrape(scrape)
        if scrape:
            _scrape_cache = scrape
            _scrape_cache_fecha = hoy
            return scrape
    except Exception as e:
        print("Error scraping hoy: %s" % str(e))
    return {}

def repeticiones_hoy(df):
    """
    Números que se repiten HOY desde 8AM hasta 6:01PM.
    B1+B2+B3 de todas las loterías del día -> cuáles aparecen en múltiples loterías.
    Top 10 más repetidos.
    """
    manana_tarde = ['Anguilla 8AM', 'Anguilla 9AM', 'Anguilla 10AM', 'Anguilla 11AM',
                    'Anguilla 12PM', 'Anguilla 1PM', 'Anguilla 2PM', 'Anguilla 3PM',
                    'Anguilla 4PM', 'Anguilla 5PM',
                    'La Primera Dia', 'King Lottery Dia', 'La Suerte Dia', 'Georgia Dia',
                    'Quiniela Lotedom', 'Florida Dia', 'New Jersey Tarde',
                    'Florida Tarde', 'New York Tarde', 'Gana Mas', 'La Suerte Tarde']

    scrape = obtener_scrape_hoy()

    if not scrape:
        return [], {}
    
    todos_nums = []
    for nombre, b1 in scrape.items():
        if nombre in manana_tarde:
            todos_nums.append(b1)
            # Agregar B2/B3 del historial de hoy
            try:
                ldf = df[df["loteria"] == nombre].sort_values("fecha")
                if len(ldf) > 0:
                    ultimo = ldf.iloc[-1]
                    if int(ultimo["b1"]) == b1:
                        todos_nums.append(int(ultimo["b2"]))
                        todos_nums.append(int(ultimo["b3"]))
            except Exception:
                pass
    
    if not todos_nums:
        return [], scrape
    
    counter = Counter(todos_nums)
    # Top 10 más frecuentes (repiten o no)
    top10 = counter.most_common(10)
    
    return top10, scrape


def repeticiones_ayer(df):
    """
    Top 10 números de AYER (todos B1+B2+B3) que más se repiten.
    Esos números son candidatos a repetirse HOY después de 6PM.
    """
    ayer = hoy_dr() - timedelta(days=1)
    df_ayer = df[df["fecha"] == ayer]
    
    if df_ayer.empty:
        return [], ayer
    
    # Todos los B1+B2+B3 de ayer
    todos_nums = []
    for _, row in df_ayer.iterrows():
        todos_nums.extend([int(row["b1"]), int(row["b2"]), int(row["b3"])])
    
    counter = Counter(todos_nums)
    top10 = counter.most_common(10)
    
    return top10, ayer


def repeticiones_2da_3ra_ayer(df):
    """
    Top 10 números de B2 y B3 de AYER (sin B1).
    Solo la 2da y 3ra bola de ayer -> candidatos a salir hoy.
    """
    ayer = hoy_dr() - timedelta(days=1)
    df_ayer = df[df["fecha"] == ayer]
    
    if df_ayer.empty:
        return [], ayer
    
    # Solo B2 y B3 de ayer (sin B1)
    todos_nums = []
    for _, row in df_ayer.iterrows():
        todos_nums.extend([int(row["b2"]), int(row["b3"])])
    
    counter = Counter(todos_nums)
    top10 = counter.most_common(10)
    
    return top10, ayer


def b2b3_frecuentes(df, top=10):
    """
    Top `top` de B2/B3 (sin B1) más frecuentes en días del mes como HOY
    (mismo día del mes en todo el histórico).
    Agrupa inversos: 03 y 30 cuentan como el mismo par.
    """
    dia = hoy_dr().day
    fechas_dia = {f for f in df["fecha"] if f.day == dia}
    df_dia = df[df["fecha"].isin(fechas_dia)]
    todos_keys = []
    for _, row in df_dia.iterrows():
        todos_keys.append(_par_key(int(row["b2"])))
        todos_keys.append(_par_key(int(row["b3"])))
    counter = Counter(todos_keys)
    return counter.most_common(top)


def b2b3_frecuentes_fecha(df, fecha, top=10, todos=False):
    """
    Frecuencia de B2 y B3 (sin B1) de una fecha concreta.
    Para HOY scrapea la pagina del dia (solo lo que ya salio) y para AYER usa el Excel.
    El 0 se excluye: en la pagina enloteria es el valor de un premio que no salio.
    Los inversos se agrupan con _par_key (03/30, 07/70, 24/42...).
    Devuelve (lista de (numero, veces), sorteos analizados, numeros B2/B3 contados).
    """
    filas = []
    if fecha == hoy_dr():
        try:
            from actualizar_datos import scrapear_fecha_completa
            filas = scrapear_fecha_completa(fecha)
        except Exception:
            filas = []

    if not filas:
        filas = df[df["fecha"] == fecha].to_dict("records")

    if not filas:
        try:
            from actualizar_datos import scrapear_fecha_completa
            filas = scrapear_fecha_completa(fecha)
        except Exception:
            filas = []

    def contar(registros):
        contador = Counter()
        for registro in registros:
            for campo in ("b2", "b3"):
                valor = registro.get(campo)
                if valor is None:
                    continue
                try:
                    if pd.isna(valor):
                        continue
                except (TypeError, ValueError):
                    pass
                try:
                    numero = int(valor)
                except (TypeError, ValueError):
                    continue
                if 1 <= numero <= 99:
                    contador[_par_key(numero)] += 1
        return contador

    contador = contar(filas)
    if not contador and fecha == hoy_dr():
        respaldo = df[df["fecha"] == fecha].to_dict("records")
        if respaldo:
            filas = respaldo
            contador = contar(filas)

    if todos:
        return contador.most_common(), len(filas), sum(contador.values())
    return contador.most_common(top), len(filas), sum(contador.values())


def b1s_de_fecha(df, fecha):
    """
    Conjunto de B1 (enteros) sorteados en una fecha, de todas las loterias.
    Se usa para marcar [salio] en el boton B2/B3 de ayer.
    """
    salidos = set()
    for valor in df.loc[df["fecha"] == fecha, "b1"]:
        try:
            salidos.add(int(valor))
        except (TypeError, ValueError):
            continue
    return salidos


_kino_actualizado_hoy = None

def actualizar_kino():
    """Scrapea los ultimos resultados de Kino TV y actualiza el CSV si faltan. Max 1 vez por dia."""
    global _kino_actualizado_hoy
    hoy = hoy_dr()
    if _kino_actualizado_hoy == hoy:
        return 0

    import csv, re, json, time
    import requests as _req
    _script_dir_local = os.path.dirname(os.path.abspath(__file__))
    csv_path = os.path.join(_script_dir_local, "kino_tv_results.csv")

    existentes = set()
    if os.path.exists(csv_path):
        with open(csv_path, "r", encoding="utf-8") as f:
            for row in csv.reader(f):
                if len(row) == 21 and row[0] != "Fecha":
                    existentes.add(date.fromisoformat(row[0]))

    if existentes:
        ultima = max(existentes)
    else:
        ultima = date(2023, 10, 9)

    hoy = hoy_dr()
    if ultima >= hoy:
        return 0

    _sesion = _req.Session()
    _sesion.trust_env = False

    nuevos = []
    actual = ultima + timedelta(days=1)
    while actual <= hoy:
        url = f"https://enloteria.com/resultados-super-kino-tv-{actual.strftime('%Y-%m-%d')}"
        try:
            resp = _sesion.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        except Exception:
            actual += timedelta(days=1)
            continue
        if resp.status_code != 200:
            actual += timedelta(days=1)
            continue
        try:
            for block in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', resp.text, re.DOTALL):
                obj = json.loads(block)
                for event in obj.get("@graph", []):
                    if event.get("@type") != "Event":
                        continue
                    d_str = event.get("startDate", "")[:10]
                    if not d_str:
                        continue
                    nums = []
                    for prop in event.get("additionalProperty", []):
                        if re.match(r"N.mero \d+", prop.get("name", "")):
                            nums.append(int(prop["value"]))
                    if len(nums) == 20:
                        d = date.fromisoformat(d_str)
                        if d not in existentes and ultima < d <= hoy:
                            nuevos.append((d, nums))
                            existentes.add(d)
        except Exception:
            pass
        actual += timedelta(days=1)
        time.sleep(0.2)

    if nuevos:
        nuevos.sort(key=lambda x: x[0])
        with open(csv_path, "a", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            for d, nums in nuevos:
                w.writerow([d.isoformat()] + nums)

    _kino_actualizado_hoy = hoy
    return len(nuevos)


def metodo_super_kino():
    """
    Genera 3 combinaciones de 10 numeros para Super Kino TV.
    Combo 1 "Balanced": 5 mas frecuentes de 1-40 + 5 de 41-80 (historial completo).
    Combo 2 "Recientes 60": los 10 mas frecuentes de los ultimos 60 sorteos.
    Combo 3 "Random": 10 numeros aleatorios (1-80).
    Devuelve (combo1, combo2, combo3, total_sorteos, primera_fecha, ultima_fecha).
    """
    import csv, random
    _script_dir_local = os.path.dirname(os.path.abspath(__file__))
    csv_path = os.path.join(_script_dir_local, "kino_tv_results.csv")
    if not os.path.exists(csv_path):
        return [], [], [], 0, None, None

    data = {}
    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        next(reader)
        for row in reader:
            d = date.fromisoformat(row[0])
            nums = [int(x) for x in row[1:]]
            data[d] = nums

    if not data:
        return [], [], [], 0, None, None

    sorted_dates = sorted(data.keys())

    freq_all = Counter()
    for nums in data.values():
        freq_all.update(nums)

    recent60 = sorted_dates[-60:]
    freq_rec = Counter()
    for d in recent60:
        freq_rec.update(data[d])

    combo1_lo = Counter({n: c for n, c in freq_all.items() if 1 <= n <= 40})
    combo1_hi = Counter({n: c for n, c in freq_all.items() if 41 <= n <= 80})
    combo1 = sorted([n for n, _ in combo1_lo.most_common(5)] + [n for n, _ in combo1_hi.most_common(5)])
    combo2 = sorted(n for n, _ in freq_rec.most_common(10))
    combo3 = sorted(random.sample(range(1, 81), 10))

    return combo1, combo2, combo3, len(data), sorted_dates[0], sorted_dates[-1]


def guardar_prediccion_kino(combo1, combo2, combo3):
    """Guarda la prediccion del dia en kino_tv_predicciones.csv (solo la primera vez del dia)."""
    import csv
    hoy = hoy_dr()
    _script_dir_local = os.path.dirname(os.path.abspath(__file__))
    pred_path = os.path.join(_script_dir_local, "kino_tv_predicciones.csv")

    guardadas = set()
    if os.path.exists(pred_path):
        with open(pred_path, "r", encoding="utf-8") as f:
            for row in csv.reader(f):
                if row and row[0] != "Fecha":
                    guardadas.add(row[0])
    if hoy.isoformat() in guardadas:
        return False

    nueva = not os.path.exists(pred_path)
    with open(pred_path, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if nueva:
            w.writerow(["Fecha", "Combo", "N1", "N2", "N3", "N4", "N5", "N6", "N7", "N8", "N9", "N10"])
        for nombre, combo in (("C1-Balanced", combo1), ("C2-Recientes60", combo2), ("C3-Random", combo3)):
            if combo:
                w.writerow([hoy.isoformat(), nombre] + list(combo))
    return True


def aciertos_prediccion_ayer():
    """
    Compara la prediccion guardada de ayer contra el sorteo real de ayer de Kino TV.
    Devuelve (fecha, nums_sorteo, [(nombre_combo, aciertos, combo), ...]) o None.
    """
    import csv
    _script_dir_local = os.path.dirname(os.path.abspath(__file__))
    pred_path = os.path.join(_script_dir_local, "kino_tv_predicciones.csv")
    res_path = os.path.join(_script_dir_local, "kino_tv_results.csv")
    ayer = hoy_dr() - timedelta(days=1)
    if not os.path.exists(pred_path) or not os.path.exists(res_path):
        return None

    preds = {}
    with open(pred_path, "r", encoding="utf-8") as f:
        for row in csv.reader(f):
            if len(row) >= 12 and row[0] == ayer.isoformat():
                try:
                    preds[row[1]] = [int(x) for x in row[2:12]]
                except ValueError:
                    pass
    if not preds:
        return None

    sorteo = None
    with open(res_path, "r", encoding="utf-8") as f:
        for row in csv.reader(f):
            if row and row[0] == ayer.isoformat():
                sorteo = [int(x) for x in row[1:21]]
                break
    if not sorteo:
        return None

    detalles = [(nombre, len(set(combo) & set(sorteo)), combo) for nombre, combo in sorted(preds.items())]
    return ayer, sorteo, detalles


POWERBALL_API = "https://data.ny.gov/resource/d6yy-54nr.json"
POWERBALL_WHITE_MAX = 69
POWERBALL_RED_MAX = 26
POWERBALL_WHITE_COUNT = 5

_powerball_actualizado_hoy = None


def _parse_powerball(texto):
    """'05 15 26 29 30 14' -> (fecha, ([5,15,26,29,30], 14)). None si el formato no cuadra."""
    partes = texto.split()
    if len(partes) != POWERBALL_WHITE_COUNT + 1:
        return None
    try:
        numeros = [int(p) for p in partes]
    except ValueError:
        return None
    blancos, rojo = numeros[:POWERBALL_WHITE_COUNT], numeros[POWERBALL_WHITE_COUNT]
    if not all(1 <= n <= POWERBALL_WHITE_MAX for n in blancos) or len(set(blancos)) != POWERBALL_WHITE_COUNT:
        return None
    if not 1 <= rojo <= POWERBALL_RED_MAX:
        return None
    return (sorted(blancos), rojo)


def actualizar_powerball(minimo=1500):
    """
    Descarga el historial de Powerball desde data.ny.gov (New York Open Data) y lo guarda en
    powerball_results.csv. Max 1 descarga por dia; si el CSV ya tiene historial suficiente solo
    refresca el último sorteo. Devuelve cuantos sorteos nuevos se agregaron.
    """
    global _powerball_actualizado_hoy
    hoy = hoy_dr()
    if _powerball_actualizado_hoy == hoy:
        return 0

    import csv
    _script_dir_local = os.path.dirname(os.path.abspath(__file__))
    csv_path = os.path.join(_script_dir_local, "powerball_results.csv")

    sorteos = {}
    if os.path.exists(csv_path):
        with open(csv_path, "r", encoding="utf-8") as f:
            for row in csv.reader(f):
                if len(row) == POWERBALL_WHITE_COUNT + 2 and row[0] != "Fecha":
                    try:
                        d = date.fromisoformat(row[0])
                        blancos = [int(x) for x in row[1:POWERBALL_WHITE_COUNT + 1]]
                        rojo = int(row[POWERBALL_WHITE_COUNT + 1])
                    except ValueError:
                        continue
                    sorteos[d] = (sorted(blancos), rojo)

    if len(sorteos) >= minimo:
        _powerball_actualizado_hoy = hoy
        return 0

    try:
        resp = _sesion().get(
            POWERBALL_API,
            params={"$limit": 5000, "$order": "draw_date ASC"},
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=30,
        )
        if resp.status_code != 200:
            return 0
        registros = resp.json()
    except Exception:
        return 0

    nuevos = 0
    for registro in registros:
        d = date.fromisoformat(registro["draw_date"][:10])
        parseado = _parse_powerball(registro.get("winning_numbers", ""))
        if parseado is None or d in sorteos:
            continue
        sorteos[d] = parseado
        nuevos += 1

    if nuevos:
        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["Fecha", "B1", "B2", "B3", "B4", "B5", "Powerball"])
            for d in sorted(sorteos):
                blancos, rojo = sorteos[d]
                w.writerow([d.isoformat()] + blancos + [rojo])

    _powerball_actualizado_hoy = hoy
    return nuevos


def cargar_powerball():
    """Historial de Powerball como [(fecha, (blancos, rojo)), ...] del mas antiguo al mas reciente."""
    import csv
    _script_dir_local = os.path.dirname(os.path.abspath(__file__))
    csv_path = os.path.join(_script_dir_local, "powerball_results.csv")
    if not os.path.exists(csv_path):
        return []

    sorteos = {}
    with open(csv_path, "r", encoding="utf-8") as f:
        for row in csv.reader(f):
            if len(row) == POWERBALL_WHITE_COUNT + 2 and row[0] != "Fecha":
                try:
                    d = date.fromisoformat(row[0])
                    blancos = [int(x) for x in row[1:POWERBALL_WHITE_COUNT + 1]]
                    rojo = int(row[POWERBALL_WHITE_COUNT + 1])
                except ValueError:
                    continue
                sorteos[d] = (sorted(blancos), rojo)

    return [(d, sorteos[d]) for d in sorted(sorteos)]


def predecir_powerball_desde_ultimo(ventana=5, minimo_muestras=20, historial=None):
    """
    Predice el siguiente sorteo de Powerball usando el ULTIMO sorteo como base.
    Busca en el historial los sorteos que comparten numeros con el ultimo (la combinacion
    exacta es imposible en 69 bolas) y cuenta que numeros salieron en los `ventana` sorteos
    siguientes de cada coincidencia, ponderado por cuantos numeros comparten.
    Devuelve dict con base, blancos, rojo, muestras, ventana, sorteos o None si no hay datos.
    """
    if historial is None:
        historial = cargar_powerball()
    if len(historial) < minimo_muestras + ventana + 1:
        return None

    fechas = [d for d, _ in historial]
    ultimo = historial[-1][1]
    base_set = set(ultimo[0])

    contador_blancos = Counter()
    contador_rojos = Counter()
    muestras = 0
    maximo = len(historial) - ventana - 1

    for indice in range(maximo):
        blancos, _ = historial[indice][1]
        comunes = len(base_set & set(blancos))
        if comunes == 0:
            continue
        muestras += 1
        for _, (siguientes, rojo) in historial[indice + 1:indice + 1 + ventana]:
            for n in siguientes:
                contador_blancos[n] += comunes
            contador_rojos[rojo] += comunes

    if not contador_blancos:
        return None

    blancos = tuple(sorted(n for n, _ in contador_blancos.most_common(POWERBALL_WHITE_COUNT)))
    if len(blancos) < POWERBALL_WHITE_COUNT:
        return None

    if contador_rojos:
        rojo = contador_rojos.most_common(1)[0][0]
    else:
        recientes = [r for _, (_, r) in historial[-60:]]
        rojo = Counter(recientes).most_common(1)[0][0]

    return {
        "base_fecha": fechas[-1],
        "base_blancos": ultimo[0],
        "base_rojo": ultimo[1],
        "blancos": blancos,
        "rojo": rojo,
        "muestras": muestras,
        "ventana": ventana,
        "sorteos": len(historial),
    }


def menu():
    print("\nSelecciona metodo:")
    print("  1 - Automatico del dia (scrapea + predice)")
    print("  2 - Manual (pool de B1s)")
    print("  3 - Acompanantes B2/B3")
    print("  4 - Anguila (B1 mismo dia)")
    print("  0 - Salir")
    return input("Opcion (0/1/2/3/4): ").strip()

if __name__ == "__main__":
    print("Cargando datos...")
    df = cargar_datos()
    b1_a_fechas = construir_indices(df)
    print(f"Registros: {len(df):,}\n")
    while True:
        op = menu()
        if op == "0":
            print("Hasta luego.")
            break
        elif op == "1":
            jugar_auto(b1_a_fechas, df)
        elif op == "2":
            jugar_b1(b1_a_fechas, df)
        elif op == "3":
            jugar_b2b3(b1_a_fechas, df)
        elif op == "4":
            jugar_anguila(df)
        else:
            print("Opcion invalida.")
