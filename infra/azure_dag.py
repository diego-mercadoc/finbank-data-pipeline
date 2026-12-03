"""Publish a development Data Factory DAG with SQL watermark, staged loads and quality."""

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import time

import mssql_python

from azure_bronze import FIELDS, PIPELINE, TRANSPORT, Factory, expr, monitor
from azure_medallion import CHECKS, LAYERS
from azure_sql_auth import CliCredential
from azure_stage import ROOT, SQL, activity, prepare_sql


MAIN = "FinBankMedallonDev"
STAGE = "FinBankStageDinamicoDev"
TRIGGER = "FinBankDev0200CDMX"
VOLUME = "FinBankAvisoVolumen"
MI = "adf-finbank-dev-dmc2026"
CURSOR = f"origen_dev_{TRANSPORT}"


def literal(value):
    return "N'" + value.replace("'", "''") + "'"


VOLUME_FUNCTION = """CREATE OR ALTER FUNCTION operacion.finbank_volumen_anomalo
    (@historial nvarchar(max), @actual bigint) RETURNS bit AS
    BEGIN
        DECLARE @n int, @total decimal(38,0);
        SELECT @n=COUNT(*),@total=SUM(CONVERT(decimal(38,0),value)) FROM OPENJSON(@historial);
        RETURN CASE WHEN @n=7 AND 10*ABS(CONVERT(decimal(38,0),@actual)*7-@total)>3*@total
            THEN 1 ELSE 0 END;
    END;"""


def prepare():
    queries = []
    for table, fields in FIELDS.items():
        projection = [
            f"CONVERT(char(10),{name},23) AS {name}" if name.startswith("fec_")
            else f"CONVERT(char(8),{name},108) AS {name}" if name.startswith("hra_")
            else name for name in fields.split()
        ]
        base = f"SELECT {','.join(projection)},CONVERT(varchar(18),revision_ingesta,1) AS revision_ingesta"
        metadata = " AS ingestado_en, 'azure_sql' AS sistema_origen, "
        queries.append(f"""SELECT N'{table}' AS name, {literal(base)}+N', CONVERT(datetime2(0),'
            +QUOTENAME(CONVERT(varchar(19),@started,126),CHAR(39))+N')'+{literal(metadata)}
            +QUOTENAME(@run,CHAR(39))+N' AS lote FROM origen_dev.{table} WHERE revision_ingesta >= '
            +CONVERT(varchar(18),@low,1)+N' AND revision_ingesta < '+CONVERT(varchar(18),@high,1) AS query,
            COUNT_BIG(*) AS filas FROM origen_dev.{table} WHERE revision_ingesta>=@low AND revision_ingesta<@high
            HAVING COUNT_BIG(*)>0""")
    return f"""CREATE OR ALTER PROCEDURE operacion.finbank_adf_preparar @run varchar(36)
    WITH EXECUTE AS OWNER AS
    BEGIN
        SET NOCOUNT ON;
        DECLARE @started datetime2(0)=SYSUTCDATETIME(),
            @low binary(8)=COALESCE((SELECT siguiente FROM operacion.bronze_cursor WHERE esquema='{CURSOR}'),0x0000000000000000),
            @high binary(8)=MIN_ACTIVE_ROWVERSION();
        DECLARE @tables nvarchar(max)=(SELECT name,query,filas FROM ({ ' UNION ALL '.join(queries) }) payload FOR JSON PATH);
        DECLARE @filas bigint=COALESCE((SELECT SUM(filas) FROM OPENJSON(@tables) WITH(filas bigint '$.filas')),0);
        DECLARE @baseline nvarchar(max)=COALESCE((SELECT CONCAT('[',STRING_AGG(CONVERT(varchar(max),filas),','),']')
            FROM (SELECT TOP(7) filas FROM operacion.adf_lotes ORDER BY terminado_utc DESC,run_id DESC) AS recent),'[]');
        SELECT @tables AS tables_json,@filas AS filas, @baseline AS baseline,
            CONVERT(int,operacion.finbank_volumen_anomalo(@baseline,@filas)) AS volume_anomaly,
            CONVERT(varchar(18),@high,1) AS high_watermark,
            CONVERT(varchar(18),@low,1) AS low_watermark,
            CONCAT('origen_dev/{TRANSPORT}/',REPLACE(CONVERT(varchar(10),@started,23),'-','/'),'/',@run) AS directory,
            CONCAT('dev/',REPLACE(CONVERT(varchar(10),@started,23),'-','/'),'/',@run) AS publication_directory;
    END;"""


def medallion(config):
    fields = {"__STAGE__": "stage_dev", "__SILVER__": "silver_dev", "__GOLD__": "gold_dev",
              "__START__": config["start"].replace("-", ""), "__CUT__": config["as_of"].replace("-", ""),
              "__COP_USD__": str(config["synthetic_cop_per_usd"]),
              "__RATES__": ",".join(str(rate) for rate in config["provision_rates"])}
    def render(statement):
        for token, value in fields.items():
            statement = statement.replace(token, value)
        return statement
    batches = render((ROOT / "pipelines/azure-silver-gold.sql").read_text(encoding="utf-8")).split("\nGO\n")
    transformations = "\n".join(f"EXEC sys.sp_executesql {literal(batch)};" for batch in batches)
    checks = "\n".join(
        f"IF ({render(statement)}) <> {expected} THROW 51001, 'Quality failed: {name}',1;"
        for name, statement, expected in CHECKS
    )
    return f"""CREATE OR ALTER PROCEDURE operacion.finbank_adf_medallon WITH EXECUTE AS OWNER AS
    BEGIN
        SET NOCOUNT ON; SET XACT_ABORT ON;
        BEGIN TRANSACTION;
        BEGIN TRY
            {transformations}
            {checks}
            COMMIT TRANSACTION;
        END TRY
        BEGIN CATCH
            IF @@TRANCOUNT>0 ROLLBACK TRANSACTION;
            THROW;
        END CATCH;
    END;"""


def finish():
    return f"""CREATE OR ALTER PROCEDURE operacion.finbank_adf_confirmar
        @run varchar(36), @low varchar(18), @high varchar(18), @filas bigint
    WITH EXECUTE AS OWNER AS
    BEGIN
        SET XACT_ABORT ON; SET NOCOUNT ON;
        BEGIN TRANSACTION;
        IF NOT EXISTS (SELECT 1 FROM operacion.adf_lotes WHERE run_id=@run)
        BEGIN
            UPDATE operacion.bronze_cursor WITH(UPDLOCK,HOLDLOCK) SET siguiente=CONVERT(binary(8),@high,1)
            WHERE esquema='{CURSOR}' AND siguiente=CONVERT(binary(8),@low,1);
            IF @@ROWCOUNT<>1 THROW 51003, 'Bronze cursor changed concurrently.',1;
            INSERT operacion.adf_lotes(run_id,filas,terminado_utc) VALUES(@run,@filas,SYSUTCDATETIME());
        END;
        COMMIT TRANSACTION;
    END;"""


def depends(*names):
    return [{"activity": name, "dependencyConditions": ["Succeeded"]} for name in names]


def script(name, text, mode, params, *after):
    return {"name": name, "type": "Script", "dependsOn": depends(*after),
            "linkedServiceName": {"type": "LinkedServiceReference", "referenceName": "OrigenSqlPrueba"},
            "policy": {"timeout": "0.00:15:00", "retry": 2, "retryIntervalInSeconds": 30},
            "typeProperties": {"scripts": [{"type": mode, "text": text, "parameters": [
                {"name": key, "type": kind, "direction": "Input", "value": expr(value)}
                for key, (kind, value) in params.items()]}], "scriptBlockExecutionTimeout": "00:12:00"}}


def child(name, pipeline, params, *after):
    return {"name": name, "type": "ExecutePipeline", "dependsOn": depends(*after), "typeProperties": {
        "pipeline": {"type": "PipelineReference", "referenceName": pipeline},
        "waitOnCompletion": True, "parameters": {key: expr(value) for key, value in params.items()}}}


def deploy(api):
    config = json.loads((ROOT / "data-generation/config.json").read_text(encoding="utf-8"))
    with closing(mssql_python.connect(SQL, autocommit=True, token_provider=CliCredential())) as conn:
        with closing(conn.cursor()) as cursor:
            prepare_sql(cursor, "stage_dev")
            cursor.execute("""IF OBJECT_ID(N'operacion.adf_lotes',N'U') IS NULL
                 CREATE TABLE operacion.adf_lotes(run_id varchar(36) NOT NULL PRIMARY KEY,
                      filas bigint NOT NULL, terminado_utc datetime2(0) NOT NULL);""")
            for procedure in (VOLUME_FUNCTION, prepare(), medallion(config), finish()):
                cursor.execute(procedure)
            for procedure in ("preparar", "medallon", "confirmar"):
                cursor.execute(f"GRANT EXECUTE ON OBJECT::operacion.finbank_adf_{procedure} TO [{MI}];")
            cursor.execute("SELECT COUNT(*) FROM operacion.bronze_cursor WHERE esquema=?", (CURSOR,))
            if cursor.fetchone()[0] != 1:
                raise RuntimeError("Native scheduler requires the verified development baseline.")

    stages = []
    for table, fields in FIELDS.items():
        copy = activity(api, "stage_dev", table, fields.split(), expr("@pipeline().parameters.directory"))
        stages.append({"name": f"Si_{table}", "type": "IfCondition", "typeProperties": {
            "expression": expr(f"@contains(pipeline().parameters.tables, '{table}')"), "ifTrueActivities": [copy]}})
    api.request("PUT", f"pipelines/{STAGE}", {"properties": {
        "concurrency": 1, "parameters": {key: {"type": "String"} for key in ("directory", "tables")},
        "activities": stages,
    }})
    values = "activity('Preparar').output.resultSets[0].rows[0]"
    run = ("String", "@pipeline().RunId")
    open_batch = script("Preparar", "EXEC operacion.finbank_adf_preparar @run", "Query", {"run": run})
    export_items = json.dumps([
        {"name": table, "layer": layer, "query": f"SELECT * FROM {layer}_dev.{table}"}
        for layer, tables in LAYERS.items() for table in tables
    ])
    chain = [
        child("Bronze", PIPELINE, {"directory": f"@{values}.directory", "tables": f"@json({values}.tables_json)"}),
        child("Staging", STAGE, {"directory": f"@{values}.directory", "tables": f"@{values}.tables_json"}, "Bronze"),
        script("SilverGoldCalidad", "EXEC operacion.finbank_adf_medallon", "NonQuery", {}, "Staging"),
        child("Publicar", "FinBankPublicarSilverGold", {"directory": f"@{values}.publication_directory",
              "tables": f"@json('{export_items}')"}, "SilverGoldCalidad"),
    ]
    confirm_params = {"run": run, "low": ("String", f"@{values}.low_watermark"),
                      "high": ("String", f"@{values}.high_watermark"), "filas": ("Int64", f"@{values}.filas")}
    confirm_sql = "EXEC operacion.finbank_adf_confirmar @run,@low,@high,@filas"
    chain.append(script("Confirmar", confirm_sql, "NonQuery", confirm_params, "Publicar"))
    publish_marker(api)
    evaluate = {
        "name": "EvaluarVolumen", "type": "IfCondition", "dependsOn": depends("Preparar"),
        "typeProperties": {"expression": expr(f"@equals({values}.volume_anomaly, 1)"),
            "ifTrueActivities": [child("RegistrarAnomalia", VOLUME, {
                "rows": f"@{values}.filas", "baseline": f"@{values}.baseline", "parent": "@pipeline().RunId"})]},
    }
    api.request("PUT", f"pipelines/{MAIN}", {"properties": {"concurrency": 1, "activities": [
        open_batch, evaluate, {"name": "SiHayCambios", "type": "IfCondition", "dependsOn": depends("EvaluarVolumen"),
                     "typeProperties": {"expression": expr(f"@greater({values}.filas, 0)"),
                                        "ifTrueActivities": chain,
                                       "ifFalseActivities": [script("ConfirmarVacio", confirm_sql, "NonQuery", confirm_params)]}},
    ]}})


def publish_marker(api):
    api.request("PUT", f"pipelines/{VOLUME}", {"properties": {
        "parameters": {"rows": {"type": "Int"}, "baseline": {"type": "String"}, "parent": {"type": "String"}},
        "activities": [{"name": "AnomaliaDetectada", "type": "Wait", "typeProperties": {"waitTimeInSeconds": 1}}],
    }})


def volume_demo(api, evidence):
    with closing(mssql_python.connect(SQL, autocommit=True, token_provider=CliCredential())) as conn:
        with closing(conn.cursor()) as cursor:
            cursor.execute(VOLUME_FUNCTION)
            baseline = "[100,100,100,100,100,100,100]"
            cursor.execute("SELECT operacion.finbank_volumen_anomalo(?,300),operacion.finbank_volumen_anomalo(?,130)",
                           (baseline,baseline))
            anomalous, boundary = cursor.fetchone()
    if not anomalous or boundary:
        raise RuntimeError("Volume detector failed its two boundary checks.")
    publish_marker(api)
    started = datetime.now(timezone.utc)
    run_id = api.request("POST", f"pipelines/{VOLUME}/createRun",
                         {"rows": 300, "baseline": baseline, "parent": "synthetic-detector-test"})["runId"]
    status, _ = monitor(api,run_id,started)
    result = {"runId": run_id, "status": status, "detector": "Azure SQL", "historyType": "synthetic test fixture",
              "history": json.loads(baseline), "current": 300, "relativeChange": 2,
              "exactlyThirtyPercentAlerts": bool(boundary)}
    evidence.write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
    if status != "Succeeded":
        raise RuntimeError(f"Volume marker run {run_id} did not succeed.")


def schedule(api):
    start = (datetime.now(timezone.utc) + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    api.request("PUT", f"triggers/{TRIGGER}", {"properties": {
        "type": "ScheduleTrigger",
        "pipelines": [{"pipelineReference": {"type": "PipelineReference", "referenceName": MAIN}, "parameters": {}}],
        "typeProperties": {"recurrence": {"frequency": "Day", "interval": 1, "startTime": start,
            "timeZone": "UTC", "schedule": {"hours": [8], "minutes": [0]}}},
    }})
    return api.request("GET", f"triggers/{TRIGGER}")["properties"]


def activate(api, evidence):
    path = f"triggers/{TRIGGER}"
    if api.request("GET", path)["properties"]["runtimeState"] != "Started":
        api.request("POST", f"{path}/start")
    for _ in range(12):
        definition = api.request("GET", path)["properties"]
        if definition["runtimeState"] == "Started":
            result = {"trigger": TRIGGER, "pipeline": MAIN, "state": "Started",
                      "observedUtc": datetime.now(timezone.utc).isoformat(),
                      "recurrence": definition["typeProperties"]["recurrence"]}
            evidence.parent.mkdir(parents=True, exist_ok=True)
            evidence.write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
            return
        time.sleep(3)
    raise RuntimeError("ADF did not report the trigger as active.")


def observe(api, run_id, evidence):
    initial = api.request("GET", f"pipelineruns/{run_id}")
    raw_start = initial.get("runStart")
    began = datetime.fromisoformat(raw_start.replace("Z", "+00:00")) if raw_start else datetime.now(timezone.utc)
    status, _ = monitor(api, run_id, began, timeout_seconds=2100)
    window = {"lastUpdatedAfter": (began - timedelta(minutes=5)).isoformat(),
              "lastUpdatedBefore": (datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat()}
    activities = api.request("POST", f"pipelineruns/{run_id}/queryActivityruns", window)["value"]
    result = {"runId": run_id, "status": status, "activities": []}
    for activity_run in activities:
        name = activity_run["activityName"]
        output = activity_run.get("output") or {}
        row = {"name": name, "state": activity_run["status"], "durationMs": activity_run.get("durationInMs")}
        if output.get("pipelineRunId"):
            row["childRunId"] = output["pipelineRunId"]
        if name == "Preparar" and output.get("resultSets"):
            parameters = output["resultSets"][0]["rows"][0]
            row["rows"] = parameters["filas"]
            row["directory"] = parameters["directory"]
        error = (activity_run.get("error") or {}).get("message")
        if error:
            row["error"] = error
        result["activities"].append(row)
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    if status != "Succeeded":
        raise RuntimeError("The native ADF DAG failed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--schedule-stopped", action="store_true")
    parser.add_argument("--start-trigger", type=Path)
    parser.add_argument("--run", type=Path)
    parser.add_argument("--observe", nargs=2, metavar=("RUN_ID", "EVIDENCE"))
    parser.add_argument("--volume-demo", type=Path)
    args = parser.parse_args()
    api = Factory()
    if args.publish:
        deploy(api)
    if args.schedule_stopped:
        print(json.dumps(schedule(api), indent=2))
    if args.start_trigger:
        activate(api, args.start_trigger)
    if args.volume_demo:
        volume_demo(api, args.volume_demo)
    if args.observe:
        observe(api, args.observe[0], Path(args.observe[1]))
    if args.run:
        run_id = api.request("POST", f"pipelines/{MAIN}/createRun", {})["runId"]
        print(run_id, flush=True)
        observe(api, run_id, args.run)
