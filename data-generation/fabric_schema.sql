IF SCHEMA_ID(N'origen') IS NULL EXEC(N'CREATE SCHEMA origen');

IF OBJECT_ID(N'origen.TB_CLIENTES_CORE', N'U') IS NULL
CREATE TABLE origen.TB_CLIENTES_CORE (
    id_cli int NOT NULL PRIMARY KEY, nomb_cli nvarchar(100) NOT NULL, apell_cli nvarchar(100) NOT NULL,
    tip_doc nvarchar(16) NOT NULL, num_doc nvarchar(32) NOT NULL, fec_nac date NOT NULL, fec_alta date NOT NULL,
    cod_segmento nvarchar(16) NOT NULL, score_buro int NULL, ciudad_res nvarchar(32) NOT NULL,
    depto_res nvarchar(80) NOT NULL, estado_cli nvarchar(16) NOT NULL, canal_adquis nvarchar(24) NULL
);

IF OBJECT_ID(N'origen.TB_PRODUCTOS_CAT', N'U') IS NULL
CREATE TABLE origen.TB_PRODUCTOS_CAT (
    cod_prod int NOT NULL PRIMARY KEY, desc_prod nvarchar(100) NOT NULL, tip_prod nvarchar(24) NOT NULL,
    tasa_ea decimal(8,4) NOT NULL, plazo_max_meses int NULL, cuota_min decimal(16,2) NOT NULL,
    comision_admin decimal(16,2) NOT NULL, estado_prod nvarchar(16) NOT NULL
);

IF OBJECT_ID(N'origen.TB_SUCURSALES_RED', N'U') IS NULL
CREATE TABLE origen.TB_SUCURSALES_RED (
    cod_suc int NOT NULL PRIMARY KEY, nom_suc nvarchar(100) NOT NULL, tip_punto nvarchar(24) NOT NULL,
    ciudad nvarchar(32) NOT NULL, depto nvarchar(80) NOT NULL, latitud decimal(9,6) NULL,
    longitud decimal(9,6) NULL, activo bit NOT NULL
);

IF OBJECT_ID(N'origen.TB_MOV_FINANCIEROS', N'U') IS NULL
CREATE TABLE origen.TB_MOV_FINANCIEROS (
    id_mov bigint NOT NULL PRIMARY KEY,
    id_cli int NOT NULL REFERENCES origen.TB_CLIENTES_CORE(id_cli),
    cod_prod int NOT NULL REFERENCES origen.TB_PRODUCTOS_CAT(cod_prod),
    num_cuenta nvarchar(32) NOT NULL, fec_mov date NOT NULL, hra_mov time(0) NOT NULL,
    vr_mov decimal(16,2) NOT NULL, tip_mov nvarchar(24) NOT NULL, cod_canal nvarchar(24) NOT NULL,
    cod_ciudad nvarchar(32) NOT NULL, cod_estado_mov nvarchar(16) NOT NULL, id_dispositivo nvarchar(32) NULL
);

IF OBJECT_ID(N'origen.TB_OBLIGACIONES', N'U') IS NULL
CREATE TABLE origen.TB_OBLIGACIONES (
    id_oblig int NOT NULL PRIMARY KEY,
    id_cli int NOT NULL REFERENCES origen.TB_CLIENTES_CORE(id_cli),
    cod_prod int NOT NULL REFERENCES origen.TB_PRODUCTOS_CAT(cod_prod),
    vr_aprobado decimal(16,2) NOT NULL, vr_desembolsado decimal(16,2) NOT NULL,
    sdo_capital decimal(16,2) NOT NULL, vr_cuota decimal(16,2) NOT NULL,
    fec_desembolso date NOT NULL, fec_venc date NOT NULL, dias_mora_act int NOT NULL,
    num_cuotas_pend int NOT NULL, calif_riesgo nvarchar(8) NULL
);

IF OBJECT_ID(N'origen.TB_COMISIONES_LOG', N'U') IS NULL
CREATE TABLE origen.TB_COMISIONES_LOG (
    id_comision int NOT NULL PRIMARY KEY,
    id_cli int NOT NULL REFERENCES origen.TB_CLIENTES_CORE(id_cli),
    cod_prod int NOT NULL REFERENCES origen.TB_PRODUCTOS_CAT(cod_prod),
    fec_cobro date NOT NULL, vr_comision decimal(16,2) NOT NULL,
    tip_comision nvarchar(24) NOT NULL, estado_cobro nvarchar(16) NOT NULL
);
