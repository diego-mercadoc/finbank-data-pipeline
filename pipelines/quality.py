"""Persist observed quality results before deciding whether to publish success."""

CHECKS = (
    ("movimientos_unicos", """
        SELECT count(*)-count(DISTINCT id_mov) FROM gold.fact_transacciones
    """, 0),
    ("obligaciones_unicas_por_fecha", """
        SELECT count(*)-count(DISTINCT (fecha,id_oblig)) FROM gold.fact_cartera
    """, 0),
    ("movimientos_referencias_validas", """
        SELECT count(*) FROM gold.fact_transacciones t
        LEFT JOIN gold.dim_clientes c USING(id_cli) LEFT JOIN gold.dim_productos p USING(cod_prod)
        WHERE c.id_cli IS NULL OR p.cod_prod IS NULL
    """, 0),
    ("montos_positivos", "SELECT count(*) FROM gold.fact_transacciones WHERE monto_cop<=0", 0),
    ("mora_rango", """
        SELECT count(*) FROM gold.kpis_diarios_cartera WHERE tasa_mora_pct NOT BETWEEN 0 AND 100
    """, 0),
    ("cuarentena_casos_semilla", """
        SELECT count(*) FROM operacion.rechazos WHERE ejecucion=%s AND (clave,motivo) IN (
            (10,'fecha_fuera_de_rango'),(11,'monto_no_positivo'),(12,'canal_desconocido'))
    """, 3),
    ("fraude_caso_semilla", """
        SELECT count(*) FROM gold.fact_transacciones WHERE id_mov=9 AND ind_sospechoso AND NOT horario_habil
    """, 1),
    ("gold_sin_pii_directa", """
        SELECT count(*) FROM information_schema.columns WHERE table_schema='gold'
        AND column_name IN ('nomb_cli','apell_cli','num_doc','fec_nac','num_cuenta','id_dispositivo')
    """, 0),
    ("cltv_cliente_1_concilia_doceanual", """
        SELECT count(*) FROM gold.fact_rentabilidad_cliente f WHERE id_cli=1 AND cltv_12m_cop <>
          (SELECT sum(i.ingreso_total_cop) FROM gold.fact_rentabilidad_cliente i
           WHERE i.id_cli=f.id_cli AND i.periodo BETWEEN f.periodo-interval '11 months' AND f.periodo)
    """, 0),
)


def verify(conn, journal, run_id):
    results = []
    with conn.transaction():
        for label, statement, expected in CHECKS:
            params = (run_id,) if label == "cuarentena_casos_semilla" else None
            observed = conn.execute(statement, params).fetchone()[0]
            results.append((run_id, label, f"observado={observed}, esperado={expected}", observed == expected))
    # The journal survives a rollback of the Gold transaction.
    with journal.transaction(), journal.cursor() as cursor:
        cursor.executemany("""
            INSERT INTO operacion.pruebas VALUES (%s,%s,%s,%s)
            ON CONFLICT (ejecucion,prueba) DO UPDATE SET observado=excluded.observado, exito=excluded.exito
        """, results)
    failed = [f"{label}: {detail}" for _, label, detail, passed in results if not passed]
    if failed:
        raise RuntimeError("; ".join(failed))
    return len(CHECKS)
