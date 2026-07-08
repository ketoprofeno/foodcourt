# Arquitectura global - Gestion de Aforo Food Court

Documento objetivo para llevar la solucion desde un piloto local a una plataforma global, operable en multiples malls, paises y regiones cloud.

## Objetivo

Desplegar una solucion escalable para contar personas en food courts usando CCTV existente, analitica de video en servidor local, almacenamiento historico centralizado, reporterias ejecutivas y un agente LLM para responder preguntas operativas.

La arquitectura separa claramente:

- Edge / servidor local del mall: procesa video cerca de las camaras, reduce latencia y evita enviar video completo a la nube.
- Nube central: consolida metricas, dashboards, reportes, gobierno, entrenamiento y monitoreo global.
- Portal operativo: permite a administradores consultar aforo, alertas, tendencias y recomendaciones.

## Diagrama de arquitectura

```mermaid
flowchart TB
  subgraph WORLD["Operacion global multi-region"]
    subgraph MALL_A["Mall A - Edge local"]
      CCTV_A["Camaras CCTV / RTSP"]
      NVR_A["NVR / VMS existente"]
      EDGE_A["Servidor Edge GPU/CPU"]
      DET_A["YOLO + OpenCV<br/>Deteccion personas"]
      ZONE_A["Analisis por zona<br/>aforo, permanencia, atencion"]
      CACHE_A["Buffer local<br/>SQLite/Parquet/CSV"]
      AGENT_A["Agente Edge<br/>healthcheck, sync, config"]

      CCTV_A --> NVR_A --> EDGE_A
      EDGE_A --> DET_A --> ZONE_A --> CACHE_A
      AGENT_A --> EDGE_A
    end

    subgraph MALL_N["Mall N - Edge local"]
      CCTV_N["Camaras CCTV / RTSP"]
      NVR_N["NVR / VMS existente"]
      EDGE_N["Servidor Edge GPU/CPU"]
      DET_N["YOLO + OpenCV"]
      ZONE_N["Metricas por zona"]
      CACHE_N["Buffer local"]
      AGENT_N["Agente Edge"]

      CCTV_N --> NVR_N --> EDGE_N
      EDGE_N --> DET_N --> ZONE_N --> CACHE_N
      AGENT_N --> EDGE_N
    end
  end

  subgraph CLOUD["Nube central multi-tenant"]
    IOT["Ingestion segura<br/>MQTT/HTTPS"]
    STREAM["Bus de eventos<br/>Kafka/Event Hubs/PubSub"]
    TSDB["Base series temporales<br/>aforo por zona"]
    LAKE["Data Lake<br/>frames muestreados, auditoria, historicos"]
    WH["Data Warehouse<br/>KPIs, BI, comparativos"]
    API["API Backend<br/>malls, zonas, usuarios, alertas"]
    RULES["Motor de reglas<br/>umbrales, SLA, alertas"]
    LLM["Agente LLM<br/>reportes y Q&A operativo"]
    BI["Dashboard web<br/>operacion y ejecutivos"]
    MLOPS["MLOps<br/>model registry, versionado, evaluacion"]
    IAM["IAM / RBAC<br/>tenant, pais, mall, rol"]
    OBS["Observabilidad<br/>logs, metricas, trazas"]
  end

  CACHE_A --> IOT
  CACHE_N --> IOT
  AGENT_A <--> API
  AGENT_N <--> API
  IOT --> STREAM
  STREAM --> TSDB
  STREAM --> RULES
  STREAM --> LAKE
  TSDB --> WH
  LAKE --> WH
  WH --> LLM
  TSDB --> API
  RULES --> API
  API --> BI
  API --> LLM
  MLOPS --> AGENT_A
  MLOPS --> AGENT_N
  IAM --> API
  OBS --> API
  OBS --> AGENT_A
  OBS --> AGENT_N
```

## Arquitectura por capas

| Capa | Responsabilidad | Componentes |
|---|---|---|
| CCTV / VMS | Captura de video existente | Camaras IP, RTSP, NVR, VMS del mall |
| Edge local | Inferencia y analitica cercana al video | Servidor GPU/CPU, Docker, YOLO, OpenCV, tracking, zonas, line crossing |
| Buffer local | Continuidad operacional sin internet | SQLite, Parquet, CSV, cola local, store-and-forward |
| Ingestion cloud | Recepcion segura de eventos | HTTPS/MQTT, certificados, API Gateway, validacion de esquema |
| Streaming | Procesamiento near real-time | Kafka, Event Hubs, Pub/Sub o equivalente |
| Datos | Historico y analitica | Time-series DB, Data Lake, Data Warehouse |
| IA / LLM | Reportes y preguntas dinamicas | Agente con contexto de aforo, reglas, historicos, politicas |
| Aplicaciones | Uso por administracion | Dashboard, alertas, reportes HTML/PDF, API |
| Gobierno | Seguridad y operacion global | IAM, RBAC, auditoria, observabilidad, MLOps |

## Flujo de datos

```mermaid
sequenceDiagram
  participant Cam as Camara CCTV
  participant Edge as Servidor Edge Mall
  participant CV as YOLO/OpenCV
  participant Local as Buffer Local
  participant Cloud as Ingestion Cloud
  participant Data as TSDB/Warehouse
  participant LLM as Agente LLM
  participant Admin as Administrador

  Cam->>Edge: Stream RTSP
  Edge->>CV: Frame procesado por FPS objetivo
  CV->>CV: Deteccion, tracking, zonas, lineas
  CV->>Local: Evento de aforo por zona
  Local->>Cloud: Sync seguro de metricas
  Cloud->>Data: Persistencia historica
  Data->>LLM: Contexto, KPIs, alertas
  Admin->>LLM: Pregunta operacional
  LLM->>Admin: Respuesta con evidencia y recomendacion
  Data->>Admin: Dashboard y reporte ejecutivo
```

## Servidor Edge por mall

Cada mall debe tener al menos un servidor Edge local. En malls grandes se recomienda un cluster pequeno por sector o por grupo de camaras.

```mermaid
flowchart LR
  subgraph EDGE["Servidor Edge"]
    DOCKER["Docker / Runtime"]
    CAPTURE["Servicio captura RTSP"]
    INFER["Servicio inferencia<br/>YOLO"]
    ANALYTICS["Servicio analitica<br/>zonas, permanencia, atencion"]
    EXPORT["Servicio exportacion<br/>metricas y snapshots"]
    CONFIG["Config remota<br/>zonas, umbrales, camaras"]
    LOCALDB["DB local<br/>store-and-forward"]
    HEALTH["Health agent<br/>logs y metricas"]
  end

  DOCKER --> CAPTURE --> INFER --> ANALYTICS --> EXPORT --> LOCALDB
  CONFIG --> CAPTURE
  CONFIG --> ANALYTICS
  HEALTH --> DOCKER
```

### Funciones del Edge

- Leer streams RTSP desde camaras o NVR.
- Procesar frames con FPS configurable para controlar costo.
- Ejecutar YOLO para deteccion de personas.
- Aplicar tracking y anchors por zona.
- Calcular aforo, ocupacion, estado, permanencia, atencion, entradas y salidas.
- Guardar metricas localmente si cae internet.
- Enviar solo metadata a nube: timestamps, zona, personas, ocupacion, estado, alertas y snapshots opcionales.
- Recibir configuraciones desde nube: nuevas zonas, umbrales, versiones de modelo y parametros.

## Nube central

La nube debe ser multi-tenant y multi-region. Un tenant puede representar una cadena de malls, un pais o una unidad de negocio.

```mermaid
flowchart TB
  subgraph REGION_1["Region cloud America"]
    ING1["Ingestion"]
    DATA1["Datos regionales"]
    APP1["Apps regionales"]
  end

  subgraph REGION_2["Region cloud Europa"]
    ING2["Ingestion"]
    DATA2["Datos regionales"]
    APP2["Apps regionales"]
  end

  subgraph GLOBAL["Servicios globales"]
    CATALOG["Catalogo global<br/>tenants, malls, camaras"]
    MODEL["Model registry<br/>YOLO, parametros"]
    GOV["Gobierno, IAM, auditoria"]
    DR["Backup y disaster recovery"]
  end

  ING1 --> DATA1 --> APP1
  ING2 --> DATA2 --> APP2
  CATALOG --> APP1
  CATALOG --> APP2
  MODEL --> ING1
  MODEL --> ING2
  GOV --> APP1
  GOV --> APP2
  DATA1 --> DR
  DATA2 --> DR
```

## Modelo de datos recomendado

### Evento de aforo por zona

```json
{
  "event_id": "uuid",
  "tenant_id": "global-malls",
  "country": "CL",
  "mall_id": "mall-santiago-001",
  "camera_id": "foodcourt-bk-01",
  "zone_id": "mesa-1",
  "timestamp": "2026-07-08T12:00:00-04:00",
  "people_count": 4,
  "capacity_max": 8,
  "occupancy_pct": 50.0,
  "status": "NORMAL",
  "entries": 2,
  "exits": 1,
  "dwell_seconds": 300,
  "attention_seconds": null,
  "unattended_seconds": null,
  "model_version": "yolov8n-foodcourt-v1",
  "confidence_avg": 0.86
}
```

### Entidades maestras

- Tenant: cadena, operador o holding.
- Pais / region.
- Mall.
- Zona operativa: food court, terraza, pasillo, mostrador, mesa, acceso.
- Camara.
- Linea virtual.
- Regla de alerta.
- Usuario / rol.
- Version de modelo.

## Seguridad y privacidad

- Procesar video en Edge para evitar transmitir CCTV completo.
- Enviar a nube solo metadata agregada y snapshots opcionales con retencion corta.
- Cifrado TLS en transito y cifrado en reposo.
- Certificados por servidor Edge.
- RBAC por tenant, pais, mall y rol.
- Auditoria de accesos a reportes, configuraciones y snapshots.
- Politicas de retencion por pais segun regulacion local.
- Anonimizacion o descarte de frames salvo excepcion operacional.

## Alta disponibilidad

### En el mall

- Store-and-forward: si no hay internet, el Edge guarda eventos localmente y sincroniza despues.
- Watchdog del servicio de inferencia.
- Reinicio automatico por contenedor.
- Monitoreo de camaras caidas, FPS bajo, drift de modelo y uso GPU/CPU.
- Configuracion cacheada para operar sin nube.

### En la nube

- Ingestion distribuida por region.
- Cola/bus de eventos para absorber peaks.
- Bases replicadas por region.
- Backups y disaster recovery.
- Separacion entre path real-time y path analitico.

## Escalabilidad global

```mermaid
flowchart LR
  ONE["1 camara"] --> MALL["10-200 camaras por mall"]
  MALL --> COUNTRY["10-100 malls por pais"]
  COUNTRY --> GLOBAL["Miles de malls globales"]

  GLOBAL --> SHARD1["Particion por tenant"]
  GLOBAL --> SHARD2["Particion por region"]
  GLOBAL --> SHARD3["Particion por mall_id"]
  GLOBAL --> SHARD4["Particion temporal"]
```

Estrategia:

- Escalar horizontalmente por mall: mas servidores Edge por grupo de camaras.
- Escalar horizontalmente en nube: particion por tenant, region, mall y fecha.
- Mantener video fuera de la nube por defecto.
- Subir snapshots solo para auditoria, entrenamiento o explicabilidad.
- Usar modelos livianos en Edge y modelos mas pesados solo cuando el hardware lo justifique.

## Agente LLM operativo

El agente no debe mirar video directamente en la primera version. Debe operar sobre metricas confiables y trazables.

```mermaid
flowchart TB
  USER["Administrador"] --> CHAT["Chat / Portal"]
  CHAT --> ORCH["Orquestador LLM"]
  ORCH --> TOOLS["Herramientas"]
  TOOLS --> KPI["Consulta KPIs"]
  TOOLS --> ALERTS["Consulta alertas"]
  TOOLS --> REPORT["Generador reportes"]
  TOOLS --> POLICY["Reglas operativas"]
  KPI --> WH["Warehouse / TSDB"]
  ALERTS --> WH
  REPORT --> WH
  POLICY --> CONFIG["Config mall"]
  ORCH --> ANSWER["Respuesta con evidencia<br/>y recomendaciones"]
```

Capacidades:

- Responder preguntas: peak del dia, horarios criticos, zonas con mayor permanencia, necesidad de aseo.
- Redactar resumen ejecutivo diario/semanal.
- Comparar malls, paises, dias y temporadas.
- Recomendar refuerzos de aseo, seguridad y horarios de locatarios.
- Explicar cada respuesta con timestamp, zona y regla aplicada.

## Ambientes

| Ambiente | Uso |
|---|---|
| Local demo | Desarrollo con videos y CSV dummy |
| Edge staging | Prueba en un mall piloto |
| Cloud dev | APIs, dashboards y agente en desarrollo |
| Cloud staging | Validacion regional con datos reales anonimizados |
| Cloud prod | Operacion global |

## Roadmap de implementacion

```mermaid
gantt
  title Roadmap de solucion global
  dateFormat  YYYY-MM-DD
  section Piloto
  Deteccion YOLO + zonas            :a1, 2026-07-08, 14d
  Historico y reporte HTML          :a2, after a1, 7d
  section Edge productivo
  Dockerizacion y watchdog          :b1, after a2, 14d
  Sync cloud store-and-forward      :b2, after b1, 14d
  section Nube
  Ingestion y TSDB                  :c1, after b1, 21d
  Dashboard multi-mall              :c2, after c1, 21d
  Agente LLM                        :c3, after c1, 21d
  section Global
  Multi-region e IAM                :d1, after c2, 28d
  MLOps y monitoreo global          :d2, after c3, 28d
```

## MVP recomendado

Para pasar del hackathon a una solucion vendible:

1. Edge Docker con YOLO/OpenCV y configuracion por camara.
2. Historico local robusto con store-and-forward.
3. API cloud para recibir eventos de aforo.
4. Dashboard web por mall y zona.
5. Reporte HTML/PDF diario.
6. Agente LLM conectado a metricas y reglas, no a datos inventados.
7. Observabilidad minima: salud de camaras, salud del Edge, latencia de sync y cantidad de eventos.

## Decision clave

La decision arquitectonica central es procesar video en el mall y subir metadata a la nube. Esto reduce ancho de banda, mejora privacidad, permite operar aunque falle internet y habilita una plataforma global con costos controlados.
