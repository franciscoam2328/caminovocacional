"""
Auditoría de Software Verde: Perfilado de CPU (cProfile), Memoria (tracemalloc)
y Medición de Consumo Energético / Emisiones de CO2 (CodeCarbon) sobre 200 inferencias RIASEC.

Uso:
    python backend/10_auditoria_energia_y_perfilado.py
"""

import cProfile
import io
import os
import pstats
import sys
import time
import tracemalloc

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from backend.infra.api.routes import (
    cosine_similarity,
    get_predict_catalog,
    invalidate_catalog_cache,
    warm_up_catalog_cache,
    DEFAULT_CENTROID,
)

SAMPLE_RESPONSES = [5, 4, 3, 2, 1] * 12  # 60 respuestas válidas Likert (1-5)
ITERACIONES = 200


def ejecutar_inferencia_en_memoria(respuestas):
    """Ejecuta el núcleo de inferencia K-NN con Similitud de Cosenos usando el catálogo en RAM."""
    estudiante_vector = [
        sum(respuestas[0:10]),
        sum(respuestas[10:20]),
        sum(respuestas[20:30]),
        sum(respuestas[30:40]),
        sum(respuestas[40:50]),
        sum(respuestas[50:60]),
    ]
    catalogo = get_predict_catalog()
    distancias = []
    for carrera in catalogo:
        vec = carrera.get("vector_ideal_riasec", DEFAULT_CENTROID)
        sim = cosine_similarity(estudiante_vector, vec)
        distancias.append((1.0 - sim, carrera["nombre_mostrar"], round(sim * 100, 1)))
    distancias.sort(key=lambda x: x[0])
    return distancias[:3]


def main():
    print("=" * 72)
    print("AUDITORIA DE SOFTWARE VERDE: cProfile + tracemalloc + CodeCarbon")
    print("=" * 72)

    # 1. Pre-calentar caché en RAM (simula arranque del servidor FastAPI)
    invalidate_catalog_cache()
    t_warm_start = time.perf_counter()
    warm_up_catalog_cache()
    t_warm_ms = (time.perf_counter() - t_warm_start) * 1000
    print(f"[1] Carga inicial del catalogo en RAM (una sola vez): {t_warm_ms:.2f} ms")

    # 2. Medición con CodeCarbon (si está instalado) + cProfile + tracemalloc
    tracker = None
    try:
        from codecarbon import OfflineEmissionsTracker
        tracker = OfflineEmissionsTracker(
            country_iso_code="PER",
            project_name="CaminoVocacional_XAI_KNN",
            output_dir=os.path.join(ROOT_DIR, "backend"),
            log_level="error",
        )
        tracker.start()
        codecarbon_ok = True
    except ImportError:
        codecarbon_ok = False
        print("[AVISO] 'codecarbon' no esta instalado. Instala con: pip install codecarbon")

    tracemalloc.start()
    profiler = cProfile.Profile()

    tiempos_ms = []
    profiler.enable()
    t_global_start = time.perf_counter()

    for _ in range(ITERACIONES):
        t0 = time.perf_counter()
        top3 = ejecutar_inferencia_en_memoria(SAMPLE_RESPONSES)
        tiempos_ms.append((time.perf_counter() - t0) * 1000)

    t_global_s = time.perf_counter() - t_global_start
    profiler.disable()
    mem_actual, mem_pico = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    emissions_kg = None
    if tracker is not None:
        emissions_kg = tracker.stop()

    tiempos_ms.sort()
    p50 = tiempos_ms[int(len(tiempos_ms) * 0.50)]
    p95 = tiempos_ms[int(len(tiempos_ms) * 0.95)]
    prom = sum(tiempos_ms) / len(tiempos_ms)

    print(f"\n[2] Rendimiento de {ITERACIONES} inferencias usando cache en RAM:")
    print(f"    - Tiempo total: {t_global_s * 1000:.2f} ms ({t_global_s:.4f} s)")
    print(f"    - Promedio por inferencia: {prom:.4f} ms")
    print(f"    - Mediana (P50): {p50:.4f} ms | Percentil 95 (P95): {p95:.4f} ms")
    print(f"    - Memoria RAM pico trazada: {mem_pico / 1024:.2f} KB")
    print(f"    - Muestra Top 1 predicho: {top3[0][1]} ({top3[0][2]}%)")

    if codecarbon_ok and emissions_kg is not None:
        emissions_g = emissions_kg * 1000.0
        emissions_mg = emissions_g * 1000.0
        print(f"\n[3] Consumo Energetico y Huella de Carbono (CodeCarbon - Peru / PER):")
        print(f"    - Emisiones estimadas ({ITERACIONES} tests): {emissions_kg:.9f} kg CO2e ({emissions_mg:.6f} mg CO2e)")
        print(f"    - Reporte CSV generado en: backend/emissions.csv")

    print("\n[4] Top 8 funciones por tiempo acumulado (cProfile):")
    s = io.StringIO()
    ps = pstats.Stats(profiler, stream=s).sort_stats("cumtime")
    ps.print_stats(8)
    print(s.getvalue())
    print("=" * 72)


if __name__ == "__main__":
    main()
