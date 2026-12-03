"""Generate the six source tables as CSV and JSON Lines with deterministic IDs."""

import argparse
import csv
import hashlib
import json
import random
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIELDS = {
    "TB_CLIENTES_CORE": "id_cli nomb_cli apell_cli tip_doc num_doc fec_nac fec_alta cod_segmento score_buro ciudad_res depto_res estado_cli canal_adquis",
    "TB_PRODUCTOS_CAT": "cod_prod desc_prod tip_prod tasa_ea plazo_max_meses cuota_min comision_admin estado_prod",
    "TB_MOV_FINANCIEROS": "id_mov id_cli cod_prod num_cuenta fec_mov hra_mov vr_mov tip_mov cod_canal cod_ciudad cod_estado_mov id_dispositivo",
    "TB_OBLIGACIONES": "id_oblig id_cli cod_prod vr_aprobado vr_desembolsado sdo_capital vr_cuota fec_desembolso fec_venc dias_mora_act num_cuotas_pend calif_riesgo",
    "TB_SUCURSALES_RED": "cod_suc nom_suc tip_punto ciudad depto latitud longitud activo",
    "TB_COMISIONES_LOG": "id_comision id_cli cod_prod fec_cobro vr_comision tip_comision estado_cobro",
}
CITIES = (
    ("BOG", "Cundinamarca", 4.71, -74.07),
    ("MED", "Antioquia", 6.25, -75.56),
    ("CAL", "Valle del Cauca", 3.45, -76.53),
    ("BAQ", "Atlántico", 10.96, -74.78),
    ("CTG", "Bolívar", 10.39, -75.48),
)
CHANNELS = ("APP", "WEB", "CORRESPONSAL")
LOAD_ORDER = (
    "TB_CLIENTES_CORE", "TB_PRODUCTOS_CAT", "TB_SUCURSALES_RED",
    "TB_MOV_FINANCIEROS", "TB_OBLIGACIONES", "TB_COMISIONES_LOG",
)


def build(config, profile):
    rng = random.Random(config["seed"])
    start = date.fromisoformat(config["start"])
    end = date.fromisoformat(config["as_of"])
    customers, products, movements, obligations, branches, fees = config["volumes"][profile]
    cities = {}

    def optional(value):
        return None if rng.random() < config["null_probability"] else value

    def activity_date(index):
        if index <= (end - start).days + 1:
            return start + timedelta(days=index - 1)
        day = start + timedelta(days=rng.randrange((end - start).days + 1))
        if day.month != 12 and rng.random() < 0.12:
            seasonal = date(day.year, 12, rng.randint(1, 28))
            if start <= seasonal <= end:
                return seasonal
        return day

    def client_rows():
        for i in range(1, customers + 1):
            city, region, _, _ = rng.choices(CITIES, (40, 24, 18, 12, 6))[0]
            cities[i] = city
            age = min(87, max(18, round(rng.gauss(39, 13))))
            birth = end - timedelta(days=age * 365 + rng.randrange(365))
            yield (i, f"NombreSintetico{i}", f"ApellidoSintetico{i}", "DEMO",
                   f"SYN-{i:09}", birth, start - timedelta(days=rng.randint(1, 1800)),
                   rng.choices("BSPE", (45, 35, 16, 4))[0],
                   optional(min(950, max(300, round(rng.gauss(680, 95))))),
                   city, region, rng.choices(("ACTIVO", "INACTIVO"), (95, 5))[0],
                   optional(rng.choices(CHANNELS, (70, 24, 6))[0]))

    def product_rows():
        for i in range(1, products + 1):
            family = ("CREDITO", "AHORRO", "TRANSACCIONAL")[(i - 1) % 3]
            rate = {"CREDITO": 0.29, "AHORRO": 0.08, "TRANSACCIONAL": 0.0}[family]
            yield (i, f"Producto {family} {i}", family, rate,
                   optional(36) if family == "CREDITO" else None,
                   65000 if family == "CREDITO" else 0, 3900, "ACTIVO")

    def branch_rows():
        for i in range(1, branches + 1):
            city, region, lat, lon = CITIES[(i - 1) % len(CITIES)]
            yield (i, f"Punto Sintetico {i}", ("CORRESPONSAL", "OFICINA")[(i - 1) % 2],
                   city, region, optional(round(lat + rng.uniform(-0.03, 0.03), 6)),
                   optional(round(lon + rng.uniform(-0.03, 0.03), 6)), True)

    def movement_rows():
        for i in range(1, movements + 1):
            client, product = rng.randint(1, customers), rng.randint(1, products)
            when = activity_date(i)
            hour = rng.choices((8, 9, 12, 13, 18, 19, 23, 2), (9, 12, 23, 18, 18, 14, 5, 1))[0]
            amount = min(8_000_000, round(rng.lognormvariate(11.0, 0.85) * (1 + client % 11 / 10)))
            kind = rng.choices(("PAGO", "TRANSFERENCIA", "INTERES", "INCENTIVO", "RECARGA"),
                               (45, 38, 7, 4, 6))[0]
            status = rng.choices(("APROBADO", "RECHAZADO"), (97, 3))[0]
            channel = rng.choices(CHANNELS, (69, 25, 6))[0]
            if i <= 8:
                client, product, status, kind = 1, 1, "APROBADO", "PAGO"
                when, hour, amount, channel = end - timedelta(days=20 - i), 12, 48_000 + i * 500, "APP"
            if i == 9:
                client, product, status, kind = 1, 1, "APROBADO", "TRANSFERENCIA"
                when, hour, amount, channel = end, 2, 9_500_000, "CORRESPONSAL"
            if i == 10:
                when = end + timedelta(days=45)
            if i == 11:
                amount = -500
            if i == 12:
                channel = "DESCONOCIDO"
            yield (i, client, product, f"CTA-{client:05}-{product:03}", when,
                   f"{hour:02}:{rng.randrange(60):02}:00", amount, kind, channel,
                   cities[client], status, optional(f"DISP-{client:06}"))

    def obligation_rows():
        credit = range(1, products + 1, 3)
        for i in range(1, obligations + 1):
            client, product = rng.randint(1, customers), rng.choice(credit)
            amount = min(85_000_000, round(rng.lognormvariate(15.2, 0.65)))
            when = activity_date(i)
            late = rng.choices((0, 10, 44, 75, 105), (72, 14, 7, 4, 3))[0]
            pending = rng.randint(1, 24)
            balance = round(amount * rng.uniform(0.2, 0.95))
            if i == 1:
                client, product, late, balance = 1, 1, 44, 3_200_000
            yield (i, client, product, round(amount * 1.12), amount, balance,
                   round(amount / 24), when, when + timedelta(days=730), late, pending,
                   optional({0: "A", 10: "B", 44: "C", 75: "D", 105: "E"}[late]))

    def fee_rows():
        for i in range(1, fees + 1):
            yield (i, rng.randint(1, customers), rng.randint(1, products), activity_date(i),
                   rng.choice((1800, 3900, 6500, 12900)), rng.choice(("ADMIN", "TRANSACCION")),
                   rng.choices(("COBRADO", "PENDIENTE"), (91, 9))[0])

    return {
        "TB_CLIENTES_CORE": client_rows(), "TB_PRODUCTOS_CAT": product_rows(),
        "TB_SUCURSALES_RED": branch_rows(), "TB_MOV_FINANCIEROS": movement_rows(),
        "TB_OBLIGACIONES": obligation_rows(), "TB_COMISIONES_LOG": fee_rows(),
    }


def generate(config, profile, output):
    output.mkdir(parents=True, exist_ok=True)
    manifest = {"profile": profile, "seed": config["seed"], "tables": {}}
    for table, rows in build(config, profile).items():
        csv_path = output / f"{table}.csv"
        json_path = output / f"{table}.jsonl"
        fields = FIELDS[table].split()
        count = 0
        with csv_path.open("w", encoding="utf-8", newline="") as csv_file, json_path.open(
            "w", encoding="utf-8", newline="\n"
        ) as json_file:
            writer = csv.writer(csv_file, lineterminator="\n")
            writer.writerow(fields)
            for row in rows:
                writer.writerow(row)
                json_file.write(json.dumps(dict(zip(fields, row, strict=True)), default=str,
                                           ensure_ascii=False) + "\n")
                count += 1
        manifest["tables"][table] = {"rows": count, "sha256": {}}
        for path in (csv_path, json_path):
            with path.open("rb") as stream:
                manifest["tables"][table]["sha256"][path.suffix[1:]] = hashlib.file_digest(
                    stream, "sha256"
                ).hexdigest()
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("dev", "full"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=ROOT / "config.json")
    args = parser.parse_args()
    recipe = json.loads(args.config.read_text(encoding="utf-8"))
    print(json.dumps(generate(recipe, args.profile, args.out), indent=2))
