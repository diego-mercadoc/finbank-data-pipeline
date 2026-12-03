# Modelo relacional de origen

```mermaid
erDiagram
    TB_CLIENTES_CORE ||--o{ TB_MOV_FINANCIEROS : registra
    TB_CLIENTES_CORE ||--o{ TB_OBLIGACIONES : asume
    TB_CLIENTES_CORE ||--o{ TB_COMISIONES_LOG : paga
    TB_PRODUCTOS_CAT ||--o{ TB_MOV_FINANCIEROS : origina
    TB_PRODUCTOS_CAT ||--o{ TB_OBLIGACIONES : clasifica
    TB_PRODUCTOS_CAT ||--o{ TB_COMISIONES_LOG : tarifica
    TB_CLIENTES_CORE {
        int id_cli PK
        string ciudad_res
    }
    TB_PRODUCTOS_CAT {
        int cod_prod PK
        string tip_prod
    }
    TB_MOV_FINANCIEROS {
        bigint id_mov PK
        int id_cli FK
        int cod_prod FK
    }
    TB_OBLIGACIONES {
        int id_oblig PK
        int id_cli FK
        int cod_prod FK
    }
    TB_COMISIONES_LOG {
        int id_comision PK
        int id_cli FK
        int cod_prod FK
    }
    TB_SUCURSALES_RED {
        int cod_suc PK
        string ciudad
        string depto
    }
```

Sucursales aporta el catálogo de ciudades y tipos de atención. Varias sucursales pueden compartir una ciudad, por lo que ningún campo ciudad apunta directamente a una sucursal única. Las seis claves primarias y las seis referencias están en el DDL. El registro auxiliar de cambios conserva imágenes de altas y cambios sin añadir campos técnicos a las seis tablas origen.
