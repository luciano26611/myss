from __future__ import annotations

from collections import OrderedDict
from typing import Any

from flask import Flask, jsonify, render_template, request

from core_simulacion import Entidad, Evento, MotorSimulacion, parse_time


app = Flask(__name__)
app.json.sort_keys = False


# Catalogo de procesos temporales configurables desde la interfaz. Cada clave
# se corresponde con un tipo de evento que el motor puede insertar en la FEL.
EVENT_FIELDS = OrderedDict(
    [
        ("LLEGADA", "Llegada General"),
        ("LLEGADA_A", "Llegada A"),
        ("LLEGADA_B", "Llegada B"),
        ("SERVICIO", "Servicio"),
        ("SERVICIO_1", "Servicio Fase 1"),
        ("SERVICIO_2", "Servicio Fase 2"),
        ("SERVICIO_3", "Servicio Fase 3"),
        ("TOLERANCIA", "Tolerancia"),
        ("TRANSITO", "Transito"),
        ("TRABAJO", "Trabajo"),
        ("DESCANSO", "Descanso"),
    ]
)

# Regla de clasificacion de llegadas. En terminos de disciplina de cola, el
# atributo prioridad permite que el motor seleccione entidades por jerarquia y
# no solo por orden de arribo.
ARRIVAL_PRIORITIES = {
    "LLEGADA": ("DEFAULT", 99),
    "LLEGADA_A": ("A", 1),
    "LLEGADA_B": ("B", 2),
}

# Columnas del vector de estado observable. Esta estructura define que variables
# de estado y acumuladores se exponen para auditar la corrida de simulacion.
STATE_COLUMNS = [
    "Reloj",
    "Evento",
    "Prox. Llegada",
    "Prox. Fin Servicio",
    "Hora comienzo descanso",
    "Hora comienzo trabajar",
    "Hora abandono de cola",
    "Estado Servidor",
    "Zona Segura",
    "Cola",
    "Procesados",
    "Abandonos",
    "Desviadas",
]


class PayloadError(ValueError):
    """Error de validacion del experimento solicitado desde la interfaz."""

    pass


def empty_to_none(value: Any) -> Any:
    """Normaliza campos vacios para distinguir ausencia de dato y valor valido."""
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else None
    return value


def parse_float(value: Any, field_name: str, *, default: float | None = None) -> float | None:
    """Valida magnitudes numericas usadas como parametros del modelo."""
    value = empty_to_none(value)
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise PayloadError(f"'{field_name}' debe ser numerico.") from exc


def parse_clock_value(value: Any, field_name: str, *, default: float | None = None) -> float | None:
    """Valida instantes absolutos del reloj de simulacion."""
    value = empty_to_none(value)
    if value is None:
        return default
    try:
        return parse_time(value)
    except (TypeError, ValueError) as exc:
        raise PayloadError(f"'{field_name}' debe tener formato HH:MM:SS o ser segundos.") from exc


def parse_int(value: Any, field_name: str, *, default: int = 0) -> int:
    """Valida conteos enteros asociados a condiciones iniciales o capacidades."""
    value = empty_to_none(value)
    if value is None:
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise PayloadError(f"'{field_name}' debe ser un entero.") from exc
    if parsed < 0:
        raise PayloadError(f"'{field_name}' no puede ser negativo.")
    return parsed


def parse_capacity(value: Any) -> float:
    """
    Traduce la capacidad de cola al parametro operativo del modelo.

    Si no se informa capacidad, el sistema asume espera ilimitada. Si la
    capacidad es cero, se obtiene el escenario teorico de desvio inmediato.
    """
    value = empty_to_none(value)
    if value is None:
        return float("inf")
    capacity = parse_int(value, "capacidad_cola", default=0)
    return float(capacity)


def parse_list(value: Any, field_name: str) -> list[float]:
    """
    Valida secuencias empiricas de Delta t.

    Estas listas permiten reproducir una corrida deterministica con valores
    predefinidos, util para defensa, trazabilidad y comparacion manual.
    """
    value = empty_to_none(value)
    if value is None:
        return []
    if isinstance(value, list):
        raw_items = value
    else:
        raw_items = str(value).replace("\n", ",").split(",")

    parsed: list[float] = []
    for index, item in enumerate(raw_items, start=1):
        item = empty_to_none(item)
        if item is None:
            continue
        try:
            parsed.append(float(item))
        except (TypeError, ValueError) as exc:
            raise PayloadError(
                f"'{field_name}' contiene un valor no numerico en la posicion {index}."
            ) from exc
    return parsed


def parse_time_list(value: Any, field_name: str) -> list[str]:
    """Valida instantes absolutos para entidades que ya existen en V(0)."""
    value = empty_to_none(value)
    if value is None:
        return []
    raw_items = value if isinstance(value, list) else str(value).replace("\n", ",").split(",")

    parsed: list[str] = []
    for index, item in enumerate(raw_items, start=1):
        item = empty_to_none(item)
        if item is None:
            continue
        parse_clock_value(item, f"{field_name} #{index}")
        parsed.append(str(item))
    return parsed


def build_time_config(payload: dict[str, Any]) -> OrderedDict[str, dict[str, Any]]:
    """
    Construye el banco de generadores de tiempos del experimento.

    La interfaz acepta parametros de procesos constantes, uniformes o empiricos;
    esta funcion los normaliza para que el motor pueda pedir Delta t sin
    depender del formato original del formulario.
    """
    raw_times = payload.get("tiempos") or payload.get("config_tiempos") or {}
    config: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def normalize_entry(event_key: str, raw_config: dict[str, Any]) -> dict[str, Any]:
        label = EVENT_FIELDS.get(event_key, event_key)
        time_type = empty_to_none(raw_config.get("tipo")) or "constante"
        if time_type not in {"constante", "uniforme", "lista"}:
            raise PayloadError(f"Tipo invalido para {label}: {time_type}")

        normalized: dict[str, Any] = {"tipo": time_type}
        if time_type == "constante":
            normalized["valor"] = parse_float(
                raw_config.get("valor"), f"{label} valor"
            )
        elif time_type == "uniforme":
            minimum = parse_float(raw_config.get("min"), f"{label} min")
            maximum = parse_float(raw_config.get("max"), f"{label} max")
            if minimum is None or maximum is None:
                raise PayloadError(
                    f"En {label}, min y max son obligatorios para tipo uniforme."
                )
            if minimum is not None and maximum is not None and minimum > maximum:
                raise PayloadError(f"En {label}, min no puede superar a max.")
            normalized["min"] = minimum
            normalized["max"] = maximum
        else:
            normalized["lista"] = parse_list(raw_config.get("lista"), label)

        return normalized

    # Primero conserva el catalogo historico; luego agrega claves dinamicas que
    # manda la UI para +1 PS, por ejemplo SERVICIO_PS1, SERVICIO_PS2, etc.
    for event_key in EVENT_FIELDS:
        raw_config = raw_times.get(event_key) or raw_times.get(event_key.lower()) or {}
        config[event_key] = normalize_entry(event_key, raw_config)

    for raw_key, raw_config in raw_times.items():
        event_key = str(raw_key).upper()
        if event_key in config:
            continue
        if not isinstance(raw_config, dict):
            continue
        config[event_key] = normalize_entry(event_key, raw_config)

    return config


def build_initial_vector(payload: dict[str, Any]) -> dict[str, Any]:
    """
    Construye el vector inicial V(0) del sistema.

    V(0) concentra las Variables de Estado del Sistema antes del primer salto
    discreto: reloj inicial, estado del PS, longitud de cola, eventos pendientes
    y capacidad de espera.
    """
    raw_v0 = payload.get("v0") or {}
    cantidad_recursos = parse_int(raw_v0.get("cantidad_recursos"), "cantidad_recursos", default=1)
    if cantidad_recursos < 1:
        raise PayloadError("'cantidad_recursos' debe ser mayor o igual a 1.")

    topologia = (empty_to_none(raw_v0.get("topologia")) or "PARALELO_INDEPENDIENTE").upper()
    topologias_validas = {
        "PARALELO_INDEPENDIENTE",
        "COLA_COMPARTIDA",
        "SERIE",
        "TANDEM",
        "1",
        "2",
        "3",
    }
    if topologia not in topologias_validas:
        raise PayloadError("La topologia debe ser PARALELO_INDEPENDIENTE, COLA_COMPARTIDA o SERIE.")

    ps = (empty_to_none(raw_v0.get("ps")) or "LIBRE").upper()
    if ps not in {"LIBRE", "OCUPADO", "DESCANSANDO"}:
        raise PayloadError("El estado inicial ps debe ser LIBRE, OCUPADO o DESCANSANDO.")

    espera_previa = parse_float(
        raw_v0.get("espera_previa", payload.get("esperaPrevia")),
        "espera_previa",
        default=0.0,
    ) or 0.0

    recursos = [f"PS{i}" for i in range(1, cantidad_recursos + 1)]
    rutas_llegada = raw_v0.get("rutas_llegada") if isinstance(raw_v0.get("rutas_llegada"), dict) else {}

    return {
        "q": parse_int(raw_v0.get("q"), "q", default=0),
        "ps": ps,
        "espera_previa": espera_previa,
        "cantidad_recursos": cantidad_recursos,
        "recursos": recursos,
        "topologia": topologia,
        "rutas_llegada": rutas_llegada,
        "reloj_inicial": empty_to_none(raw_v0.get("hora_actual")) or 28800,
        "primera_llegada": empty_to_none(raw_v0.get("prox_llegada")),
        "primer_fin_servicio": empty_to_none(raw_v0.get("prox_fin_servicio")),
        "primer_fin_descanso": empty_to_none(raw_v0.get("prox_fin_descanso")),
        "prox_inicio_descanso": empty_to_none(raw_v0.get("prox_inicio_descanso")),
        "capacidad_cola": parse_capacity(raw_v0.get("capacidad_cola")),
        "llegadas_cola_inicial": parse_time_list(
            raw_v0.get("llegadas_cola_inicial"), "llegadas_cola_inicial"
        ),
    }


def schedule_initial_arrivals(motor: MotorSimulacion) -> None:
    """
    Agenda procesos de llegada diferenciados por prioridad.

    Las llegadas A y B se incorporan a la misma FEL que los demas eventos. Esa
    decision mantiene una unica linea de tiempo cronologica para todo el modelo.
    """
    for event_type, (entity_type, priority) in ARRIVAL_PRIORITIES.items():
        if event_type == "LLEGADA":
            continue
        # Generador estocastico/deterministico de Delta t para el primer arribo
        # de cada clase de entidad.
        delta = motor._generar_tiempo(event_type)
        if delta is None:
            continue
        if delta < 0:
            raise PayloadError(f"El tiempo inicial de {event_type} no puede ser negativo.")

        motor.ultimo_id += 1
        entity = Entidad(
            id_entidad=motor.ultimo_id,
            tiempo_llegada=motor.reloj + delta,
            tipo=entity_type,
            prioridad=priority,
        )
        motor.programar_evento(
            Evento(
                tiempo=motor.reloj + delta,
                tipo=event_type,
                entidad=entity,
                recurso=motor.servidor,
            )
        )


def schedule_initial_rest(motor: MotorSimulacion, v0: dict[str, Any]) -> None:
    """
    Agenda el primer descanso cuando no fue fijado explicitamente en V(0).

    El descanso se modela como otro evento futuro, por lo tanto compite
    cronologicamente con llegadas, abandonos e ingresos al PS.
    """
    if motor.servidor.estado == "DESCANSANDO":
        return
    if v0.get("prox_inicio_descanso"):
        return

    # Generador estocastico/deterministico de Delta t de trabajo hasta descanso.
    delta_trabajo = motor._generar_tiempo("TRABAJO")
    if delta_trabajo is not None:
        motor.programar_evento(
            Evento(
                tiempo=motor.reloj + max(delta_trabajo, 0.0),
                tipo="INICIA_DESCANSO",
                recurso=motor.servidor,
            )
        )


def build_columns(rows: list[dict[str, Any]]) -> list[str]:
    """
    Ordena las columnas de salida de la matriz de estado.

    Las columnas dinamicas de cola representan entidades observables en espera;
    por eso se anexan despues de las variables principales del sistema.
    """
    dynamic_queue_columns = sorted(
        {
            key
            for row in rows
            for key in row
            if isinstance(key, str) and key.isdigit()
        },
        key=lambda key: int(key),
    )
    extra_columns = [
        key
        for row in rows
        for key in row
        if key not in STATE_COLUMNS and not (isinstance(key, str) and key.isdigit())
    ]
    return STATE_COLUMNS + list(dict.fromkeys(extra_columns)) + dynamic_queue_columns


def ordered_rows(rows: list[dict[str, Any]], columns: list[str]) -> list[OrderedDict[str, Any]]:
    """Normaliza cada fila para exponer una matriz de estado rectangular."""
    ordered: list[OrderedDict[str, Any]] = []
    for row in rows:
        ordered.append(OrderedDict((column, row.get(column, "")) for column in columns))
    return ordered


def build_summary(motor: MotorSimulacion) -> OrderedDict[str, Any]:
    """Resume acumuladores estadisticos relevantes al finalizar la corrida."""
    return OrderedDict(
        [
            ("Piezas Descartadas (por tiempo)", motor.entidades_perdidas),
            ("Piezas Desviadas (por cola llena)", motor.entidades_desviadas),
            ("Sillas Terminadas Totales", motor.entidades_procesadas),
        ]
    )


@app.get("/")
def index():
    """Entrega la interfaz de configuracion del experimento de simulacion."""
    return render_template("index.html", event_fields=EVENT_FIELDS)


@app.post("/simulate")
def simulate():
    """
    Punto de entrada para ejecutar una corrida completa de simulacion.

    La capa Flask transforma el pedido web en parametros academicos del modelo:
    horizonte temporal, generadores de Delta t y vector inicial V(0). Luego
    instancia el motor, agenda eventos iniciales, ejecuta la FEL y devuelve la
    matriz de estado resultante.
    """
    try:
        payload = request.get_json(silent=True) or {}
        t_max = parse_float(payload.get("t_max"), "t_max", default=3600.0)
        if t_max is None or t_max <= 0:
            raise PayloadError("'t_max' debe ser mayor que cero.")

        config_tiempos = build_time_config(payload)
        v0 = build_initial_vector(payload)
        reloj_inicial = parse_clock_value(v0["reloj_inicial"], "hora_actual")
        parse_clock_value(v0.get("primera_llegada"), "prox_llegada")
        parse_clock_value(v0.get("primer_fin_servicio"), "prox_fin_servicio")
        parse_clock_value(v0.get("primer_fin_descanso"), "prox_fin_descanso")
        parse_clock_value(v0.get("prox_inicio_descanso"), "prox_inicio_descanso")
        t_fin = reloj_inicial + t_max

        # El motor recibe el reloj final absoluto, los generadores temporales y
        # V(0). A partir de aqui la evolucion queda gobernada por eventos.
        motor = MotorSimulacion(t_max=t_fin, config_tiempos=config_tiempos, v0=v0)
        schedule_initial_arrivals(motor)
        schedule_initial_rest(motor, v0)

        # Motor orquestador dirigido por eventos: consume la FEL en orden
        # cronologico y produce saltos discretos del reloj de simulacion.
        motor.iniciar()

        columns = build_columns(motor.matriz_estado)
        rows = ordered_rows(motor.matriz_estado, columns)
        summary = build_summary(motor)
        return jsonify(
            OrderedDict(
                [
                    ("success", True),
                    ("columns", columns),
                    ("rows", rows),
                    ("matriz_estado", rows),
                    ("summary", summary),
                    ("total_rows", len(rows)),
                ]
            )
        )
    except PayloadError as exc:
        return jsonify(OrderedDict([("success", False), ("error", str(exc))])), 400
    except Exception as exc:
        app.logger.exception("Error ejecutando la simulacion")
        return (
            jsonify(
                OrderedDict(
                    [
                        ("success", False),
                        ("error", "No se pudo ejecutar la simulacion."),
                        ("details", str(exc)),
                    ]
                )
            ),
            500,
        )


if __name__ == "__main__":
    app.run(debug=True)
