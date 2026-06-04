import heapq
import pandas as pd
import random
import re


def parse_time(time_value):
    """Normaliza tiempos de entrada al eje temporal interno de la simulacion."""
    if time_value is None or time_value == "":
        return None
    if isinstance(time_value, (int, float)):
        return float(time_value)

    parts = str(time_value).strip().split(":")
    if len(parts) != 3:
        return float(time_value)

    horas, minutos, segundos = parts
    return int(horas) * 3600 + int(minutos) * 60 + float(segundos)


def format_time(segundos):
    """Presenta el reloj absoluto de simulacion en una escala legible."""
    if segundos is None or segundos == "":
        return ""
    ts = int(round(segundos))
    hh = ts // 3600
    mm = (ts % 3600) // 60
    ss = ts % 60
    return f"{hh:02d}:{mm:02d}:{ss:02d}"


class GeneradorTiempo:
    """
    Representa el mecanismo de generacion de intervalos entre eventos.

    En terminos de simulacion, cada instancia materializa una fuente
    estocastica o deterministica de Delta t. El motor no conoce si el tiempo
    proviene de una constante, de una distribucion uniforme o de una lista
    empirica: solo solicita el proximo intervalo temporal del proceso.
    """

    def __init__(self, configuracion):
        self.tipo = configuracion.get("tipo", "constante")
        self.valor = configuracion.get("valor")
        self.min = configuracion.get("min")
        self.max = configuracion.get("max")
        self.lista = configuracion.get("lista", [])
        self.posicion = 0

    def generar(self):
        """Devuelve el proximo Delta t asociado al fenomeno modelado."""
        if self.tipo == "constante":
            return self.valor
        elif self.tipo == "uniforme":
            if self.min is None or self.max is None:
                return None
            return random.uniform(self.min, self.max)
        elif self.tipo == "lista":
            if self.posicion < len(self.lista):
                val = self.lista[self.posicion]
                self.posicion += 1
                return val
            return None
        return None


class Evento:
    """
    Unidad logica de cambio de estado dentro del modelo de eventos discretos.

    Cada evento contiene el instante absoluto en el que debera ocurrir, el tipo
    de transicion que representa y, cuando corresponde, la entidad y el recurso
    involucrados en esa transicion. El atributo recurso_id permite auditar
    explicitamente a que PS pertenece un FIN_SERVICIO, ABANDONO o INGRESO_PS.
    """

    def __init__(self, tiempo, tipo, entidad=None, recurso=None):
        self.tiempo = tiempo
        self.tipo = tipo
        self.entidad = entidad
        self.recurso = recurso
        self.recurso_id = getattr(recurso, "id", recurso)

    def __lt__(self, otro):
        """
        Define la prioridad cronologica dentro de la FEL.

        La comparacion por tiempo permite que heapq mantenga siempre como
        inminente al evento con menor instante de ocurrencia.
        """
        return self.tiempo < otro.tiempo


class Entidad:
    """
    Elemento dinamico que circula por el sistema simulado.

    La entidad conserva atributos necesarios para reglas de decision del
    modelo: tiempo de llegada, tolerancia al abandono, tipo, prioridad y fase
    de proceso.
    """

    def __init__(self, id_entidad, tiempo_llegada, tipo="DEFAULT", prioridad=99):
        self.id = id_entidad
        self.tiempo_llegada = tiempo_llegada
        self.tiempo_abandono = None
        self.tipo = tipo
        self.prioridad = prioridad
        self.etapa = 0
        self.recurso_destino = None
        self.ruta_indice = 0


class Recurso:
    """
    Recurso servidor del sistema: Puesto de Servicio (PS).

    Sus atributos son Variables de Estado del Sistema. En una simulacion de
    eventos discretos, estas variables resumen la condicion actual del modelo
    y solo cambian cuando ocurre un evento.
    """

    def __init__(self, id_recurso="PS1"):
        self.id = id_recurso
        self.estado = "LIBRE"
        self.cola = []
        self.entidad_en_pausa = None
        self.tiempo_servicio_restante = 0.0
        self.zona_seguridad_ocupada = False


class MotorSimulacion:
    """
    Motor orquestador dirigido por eventos.

    La clase concentra el reloj de simulacion, la Lista de Eventos Futuros
    (FEL), las variables de estado y las reglas de transicion. El avance del
    tiempo no es continuo: el reloj salta de un evento significativo al
    siguiente.
    """

    CLAVES_TIEMPO_BASE = (
        "LLEGADA",
        "LLEGADA_A",
        "LLEGADA_B",
        "SERVICIO",
        "SERVICIO_1",
        "SERVICIO_2",
        "SERVICIO_3",
        "TOLERANCIA",
        "TRANSITO",
        "TRABAJO",
        "DESCANSO",
    )

    @staticmethod
    def _config_tiempo_activa(configuracion):
        """Determina si una fuente de tiempos esta definida para una fase."""
        if not configuracion:
            return False
        tipo = configuracion.get("tipo", "constante")
        if tipo == "constante":
            return configuracion.get("valor") is not None
        if tipo == "uniforme":
            return configuracion.get("min") is not None and configuracion.get("max") is not None
        if tipo == "lista":
            return bool(configuracion.get("lista"))
        return False

    def __init__(self, t_max, config_tiempos, v0=None):
        if v0 is None:
            v0 = {}

        self.v0 = v0
        self.config_tiempos = config_tiempos or {}

        # Reloj de simulacion absoluto: coordenada temporal global del modelo.
        self.reloj = parse_time(v0.get("reloj_inicial", 28800))
        self.t_max = parse_time(t_max)

        # Lista de Eventos Futuros (FEL). Se implementa como heap para mantener
        # orden cronologico y recuperar siempre el evento mas proximo.
        self.fel = []

        # Matriz de estado: registro historico de las Variables de Estado del
        # Sistema despues de cada transicion discreta.
        self.matriz_estado = []

        # Contadores estadisticos acumulados del experimento de simulacion.
        self.entidades_procesadas = 0
        self.entidades_perdidas = 0
        self.entidades_desviadas = 0
        self.capacidad_cola = v0.get("capacidad_cola", float("inf"))

        # Diccionario de recursos: reemplaza al unico self.servidor. La clave es
        # el nombre logico del Puesto de Servicio, por ejemplo PS1, PS2, PS3.
        self.recursos = self._crear_recursos(v0)
        self.orden_recursos = list(self.recursos.keys())

        # Compatibilidad con app.py y con experimentos previos de 1 PS. La logica
        # nueva usa self.recursos; self.servidor solo apunta al primer recurso.
        self.servidor = self.recursos[self.orden_recursos[0]]

        # La topologia se determina desde V(0). Soporta:
        # - PARALELO_INDEPENDIENTE: Prob 1, colas privadas por PS.
        # - COLA_COMPARTIDA: Prob 2, una cola global para todos los PS.
        # - SERIE: Prob 3, ruta tandem PS1 -> PS2 -> PS3.
        self.topologia = self._normalizar_topologia(v0)
        self.cola_global = []

        self.rutas_llegada = self._normalizar_mapa_recursos(
            v0.get("rutas_llegada")
            or v0.get("recursos_llegada")
            or v0.get("llegadas_por_recurso")
            or {}
        )
        self.recurso_llegada_default = self._normalizar_id_recurso(
            v0.get("recurso_llegada_default") or v0.get("recurso_llegada")
        )

        # Banco de generadores estocasticos/deterministicos de Delta t. Se cargan
        # todas las claves recibidas, incluidas claves dinamicas como
        # SERVICIO_PS1, SERVICIO_PS2 o LLEGADA_PS3.
        self.generadores = {
            clave: GeneradorTiempo(configuracion)
            for clave, configuracion in self.config_tiempos.items()
        }
        for clave in self.CLAVES_TIEMPO_BASE:
            self.generadores.setdefault(clave, GeneradorTiempo({}))
        self._indice_generadores = {clave.upper(): clave for clave in self.generadores}

        # Permite modelar procesos de multiples etapas en el mismo PS cuando no
        # se esta usando la topologia tandem. En SERIE, las etapas son recursos.
        self.fases_servicio = [
            tipo
            for tipo in ("SERVICIO_1", "SERVICIO_2", "SERVICIO_3")
            if self._config_tiempo_activa(self._configuracion_tiempo(tipo))
        ]

        self.ultimo_id = 0
        self._cargar_vector_inicial(v0)
        self._programar_primera_llegada(v0)
        self._programar_eventos_iniciales_de_recursos(v0)

        # Si V(0) contiene cola y algun PS esta disponible, se evalua la primera
        # transicion posible hacia servicio antes del ciclo principal.
        self._intentar_iniciar_servicio_desde_cola()

    def _normalizar_id_recurso(self, valor):
        """Convierte nombres de recurso a una forma estable para indexar."""
        if valor is None or valor == "":
            return None
        return str(valor).strip().replace(" ", "").upper()

    def _normalizar_mapa_recursos(self, mapa):
        """Normaliza mapas tipo {'LLEGADA_A': 'PS2'} sin imponer una UI unica."""
        if not isinstance(mapa, dict):
            return {}
        return {
            str(clave).upper(): self._normalizar_id_recurso(valor)
            for clave, valor in mapa.items()
            if valor is not None and valor != ""
        }

    def _crear_recursos(self, v0):
        """Lee de V(0) la cantidad y nombres de los PS y crea el diccionario."""
        raw_recursos = (
            v0.get("recursos")
            or v0.get("nombres_recursos")
            or v0.get("puestos_servicio")
            or v0.get("puestos")
        )

        nombres = []
        if isinstance(raw_recursos, dict):
            nombres = list(raw_recursos.keys())
        elif isinstance(raw_recursos, (list, tuple)):
            nombres = list(raw_recursos)
        elif isinstance(raw_recursos, str):
            nombres = [item for item in raw_recursos.split(",") if item.strip()]

        if not nombres:
            cantidad = (
                v0.get("cantidad_recursos")
                or v0.get("cantidad_ps")
                or v0.get("n_ps")
                or v0.get("numero_ps")
                or 1
            )
            try:
                cantidad = int(cantidad)
            except (TypeError, ValueError):
                cantidad = 1
            nombres = [f"PS{i}" for i in range(1, max(cantidad, 1) + 1)]

        recursos = {}
        for nombre in nombres:
            id_recurso = self._normalizar_id_recurso(nombre)
            if id_recurso and id_recurso not in recursos:
                recursos[id_recurso] = Recurso(id_recurso=id_recurso)

        if not recursos:
            recursos["PS1"] = Recurso(id_recurso="PS1")
        return recursos

    def _normalizar_topologia(self, v0):
        """
        Determina que topologia gobierna el enrutamiento.

        El comentario queda junto a la decision arquitectonica: Prob 1 es
        paralelo independiente, Prob 2 usa cola compartida y Prob 3 usa serie.
        """
        raw = (
            v0.get("topologia")
            or v0.get("modo_topologia")
            or v0.get("modo")
            or v0.get("tipo_sistema")
            or v0.get("problema")
            or "PARALELO_INDEPENDIENTE"
        )
        valor = str(raw).strip().upper().replace(" ", "_").replace("-", "_")

        if valor in {"1", "PROB_1", "PROB1", "PARALELO", "PARALELO_INDEPENDIENTE", "INDEPENDIENTE"}:
            return "PARALELO_INDEPENDIENTE"
        if valor in {"2", "PROB_2", "PROB2", "COLA_COMPARTIDA", "COMPARTIDA", "PARALELO_COMPARTIDO"}:
            return "COLA_COMPARTIDA"
        if valor in {"3", "PROB_3", "PROB3", "SERIE", "TANDEM", "EN_SERIE"}:
            return "SERIE"
        return "PARALELO_INDEPENDIENTE"

    def _configuracion_tiempo(self, clave):
        """Obtiene una configuracion temporal respetando mayusculas/minusculas."""
        if clave in self.config_tiempos:
            return self.config_tiempos[clave]
        return self.config_tiempos.get(str(clave).upper(), {})

    def _clave_con_recurso(self, clave, recurso):
        """Genera variantes de clave para tasas independientes por PS."""
        recurso_id = self._id_recurso(recurso)
        if not recurso_id:
            return [clave]

        sin_guion = recurso_id.replace("_", "")
        con_guion = recurso_id
        if re.fullmatch(r"PS\d+", sin_guion):
            con_guion = f"PS_{sin_guion[2:]}"

        variantes = [
            f"{clave}_{recurso_id}",
            f"{clave}_{sin_guion}",
            f"{clave}_{con_guion}",
            f"{recurso_id}_{clave}",
            clave,
        ]
        return list(dict.fromkeys(variantes))

    def _id_recurso(self, recurso):
        """Devuelve el id normalizado desde un Recurso, string o None."""
        return self._normalizar_id_recurso(getattr(recurso, "id", recurso))

    def _obtener_recurso(self, recurso):
        """Resuelve un recurso recibido como objeto, id o None."""
        if isinstance(recurso, Recurso):
            return recurso
        recurso_id = self._id_recurso(recurso)
        if recurso_id in self.recursos:
            return self.recursos[recurso_id]
        return None

    def _buscar_valor_recurso_v0(self, v0, recurso_id, claves, default=None):
        """Busca valores iniciales especificos por PS con varias convenciones."""
        raw_recursos = v0.get("recursos")
        if isinstance(raw_recursos, dict):
            datos = raw_recursos.get(recurso_id) or raw_recursos.get(recurso_id.lower())
            if isinstance(datos, dict):
                for clave in claves:
                    if clave in datos:
                        return datos[clave]

        for clave in claves:
            for candidato in (
                f"{clave}_{recurso_id}",
                f"{clave}_{recurso_id.lower()}",
                f"{recurso_id}_{clave}",
                f"{recurso_id.lower()}_{clave}",
            ):
                if candidato in v0:
                    return v0[candidato]
        return default

    def _cargar_vector_inicial(self, v0):
        """Carga estados y colas iniciales para uno o multiples PS."""
        for recurso_id, recurso in self.recursos.items():
            estado = self._buscar_valor_recurso_v0(v0, recurso_id, ("ps", "estado"), v0.get("ps", "LIBRE"))
            recurso.estado = str(estado or "LIBRE").upper()

        llegadas_cola_inicial = v0.get("llegadas_cola_inicial") or []
        q_inicial = v0.get("q", 0)
        espera_previa = v0.get("espera_previa", 0.0)

        if self.topologia == "COLA_COMPARTIDA":
            if llegadas_cola_inicial:
                for llegada in llegadas_cola_inicial:
                    t_llegada = parse_time(llegada)
                    if t_llegada is not None:
                        self._agregar_entidad_inicial_a_cola(t_llegada, self.servidor)
            else:
                for _ in range(int(q_inicial or 0)):
                    self._agregar_entidad_inicial_a_cola(self.reloj - espera_previa, self.servidor)
            return

        for recurso_id, recurso in self.recursos.items():
            llegadas_recurso = self._buscar_valor_recurso_v0(
                v0,
                recurso_id,
                ("llegadas_cola_inicial", "llegadas_cola", "cola_inicial"),
                None,
            )
            q_recurso = self._buscar_valor_recurso_v0(v0, recurso_id, ("q",), q_inicial if recurso is self.servidor else 0)

            if llegadas_recurso:
                valores = llegadas_recurso if isinstance(llegadas_recurso, list) else str(llegadas_recurso).split(",")
                for llegada in valores:
                    t_llegada = parse_time(str(llegada).strip())
                    if t_llegada is not None:
                        self._agregar_entidad_inicial_a_cola(t_llegada, recurso)
            else:
                for _ in range(int(q_recurso or 0)):
                    self._agregar_entidad_inicial_a_cola(self.reloj - espera_previa, recurso)

    def _programar_primera_llegada(self, v0):
        """Inicializa el proceso de arribos como evento exogeno del sistema."""
        if self.topologia == "PARALELO_INDEPENDIENTE" and self._hay_generadores_llegada_por_recurso():
            for recurso in self.recursos.values():
                self._programar_llegada_inicial_para_recurso(v0, recurso)
            return

        self._programar_llegada_inicial_para_recurso(v0, self.servidor)

    def _hay_generadores_llegada_por_recurso(self):
        """Detecta si el modelo define procesos de llegada independientes por PS."""
        for recurso in self.recursos.values():
            for clave in self._clave_con_recurso("LLEGADA", recurso)[:-1]:
                if self._config_tiempo_activa(self._configuracion_tiempo(clave)):
                    return True
        return False

    def _programar_llegada_inicial_para_recurso(self, v0, recurso):
        """Agenda la primera llegada exogena para un recurso o para el sistema."""
        recurso_id = recurso.id
        tiempo_llegada = self._buscar_valor_recurso_v0(
            v0,
            recurso_id,
            ("primera_llegada", "prox_llegada"),
            v0.get("primera_llegada") if recurso is self.servidor else None,
        )
        tiempo_llegada = parse_time(tiempo_llegada)

        if tiempo_llegada is None:
            delta_llegada = self._generar_tiempo("LLEGADA", recurso)
            tiempo_llegada = self.reloj + delta_llegada if delta_llegada is not None else None

        if tiempo_llegada is None:
            return

        self.ultimo_id += 1
        entidad_inicial = Entidad(id_entidad=self.ultimo_id, tiempo_llegada=tiempo_llegada)
        entidad_inicial.recurso_destino = recurso.id
        primera_llegada = Evento(
            tiempo=tiempo_llegada,
            tipo="LLEGADA",
            entidad=entidad_inicial,
            recurso=recurso,
        )
        self.programar_evento(primera_llegada)

    def _programar_eventos_iniciales_de_recursos(self, v0):
        """Programa FIN_SERVICIO o descansos pendientes declarados en V(0)."""
        for recurso_id, recurso in self.recursos.items():
            if recurso.estado == "OCUPADO":
                tiempo_fin = self._buscar_valor_recurso_v0(
                    v0,
                    recurso_id,
                    ("primer_fin_servicio", "prox_fin_servicio"),
                    v0.get("primer_fin_servicio") if recurso is self.servidor else None,
                )
                tiempo_fin = parse_time(tiempo_fin)
                if tiempo_fin is None:
                    entidad_fantasma = Entidad(id_entidad=0, tiempo_llegada=self.reloj)
                    delta_servicio = self._generar_tiempo_servicio(entidad_fantasma, recurso)
                    tiempo_fin = self.reloj + delta_servicio if delta_servicio is not None else None

                if tiempo_fin is not None:
                    entidad_fantasma = Entidad(id_entidad=0, tiempo_llegada=self.reloj)
                    self.programar_evento(
                        Evento(
                            tiempo=tiempo_fin,
                            tipo="FIN_SERVICIO",
                            entidad=entidad_fantasma,
                            recurso=recurso,
                        )
                    )

            if recurso.estado == "DESCANSANDO":
                tiempo_fin_descanso = self._buscar_valor_recurso_v0(
                    v0,
                    recurso_id,
                    ("primer_fin_descanso", "prox_fin_descanso"),
                    v0.get("primer_fin_descanso") if recurso is self.servidor else None,
                )
                tiempo_fin_descanso = parse_time(tiempo_fin_descanso)
                if tiempo_fin_descanso is None:
                    delta_descanso = self._generar_tiempo("DESCANSO", recurso)
                    tiempo_fin_descanso = self.reloj + delta_descanso if delta_descanso is not None else None

                if tiempo_fin_descanso is not None:
                    self.programar_evento(
                        Evento(
                            tiempo=tiempo_fin_descanso,
                            tipo="FIN_DESCANSO",
                            recurso=recurso,
                        )
                    )
            else:
                tiempo_inicio_descanso = self._buscar_valor_recurso_v0(
                    v0,
                    recurso_id,
                    ("prox_inicio_descanso", "inicio_descanso"),
                    v0.get("prox_inicio_descanso") if recurso is self.servidor else None,
                )
                tiempo_inicio_descanso = parse_time(tiempo_inicio_descanso)
                if tiempo_inicio_descanso is not None:
                    self.programar_evento(
                        Evento(
                            tiempo=tiempo_inicio_descanso,
                            tipo="INICIA_DESCANSO",
                            recurso=recurso,
                        )
                    )

    def _agregar_entidad_inicial_a_cola(self, tiempo_llegada, recurso=None):
        """Carga entidades preexistentes y programa su posible abandono."""
        recurso = self._obtener_recurso(recurso) or self.servidor
        self.ultimo_id += 1
        entidad_v0 = Entidad(id_entidad=self.ultimo_id, tiempo_llegada=tiempo_llegada)
        entidad_v0.recurso_destino = recurso.id
        self._encolar_entidad(entidad_v0, recurso)
        self._programar_abandono_si_corresponde(entidad_v0, recurso, tiempo_llegada)

    def _tipo_servicio_para_entidad(self, entidad, recurso=None):
        """Determina que distribucion de servicio corresponde a la fase actual."""
        if self.topologia == "SERIE":
            recurso_id = self._id_recurso(recurso)
            indice = self.orden_recursos.index(recurso_id) + 1 if recurso_id in self.orden_recursos else 1
            tipo_fase = f"SERVICIO_{indice}"
            if self._config_tiempo_activa(self._configuracion_tiempo(tipo_fase)):
                return tipo_fase
            return "SERVICIO"

        if self.fases_servicio:
            tipo_fase = f"SERVICIO_{entidad.etapa + 1}"
            if tipo_fase in self.fases_servicio:
                return tipo_fase
        return "SERVICIO"

    def _generar_tiempo_servicio(self, entidad, recurso=None):
        """Solicita al generador correspondiente el Delta t de atencion."""
        return self._generar_tiempo(self._tipo_servicio_para_entidad(entidad, recurso), recurso)

    def _entidad_tiene_siguiente_fase(self, entidad):
        """Evalua si el proceso de la entidad requiere otra etapa de servicio."""
        return f"SERVICIO_{entidad.etapa + 2}" in self.fases_servicio

    def _siguiente_recurso_serie(self, recurso):
        """Devuelve el siguiente PS de la ruta tandem, si existe."""
        recurso_id = self._id_recurso(recurso)
        if recurso_id not in self.orden_recursos:
            return None
        indice = self.orden_recursos.index(recurso_id)
        if indice + 1 >= len(self.orden_recursos):
            return None
        return self.recursos[self.orden_recursos[indice + 1]]

    def _finalizar_flujo_de_entidad(self, entidad, recurso):
        """
        Actualiza el flujo de la entidad al terminar una atencion.

        En topologia SERIE, el FIN_SERVICIO del PS actual enruta al siguiente
        PS de la red tandem. En paralelo, se conserva la logica anterior de
        multiples fases sobre el mismo recurso o cola compartida.
        """
        if entidad is None:
            return

        if self.topologia == "SERIE":
            siguiente_recurso = self._siguiente_recurso_serie(recurso)
            if siguiente_recurso is not None:
                entidad.ruta_indice += 1
                entidad.recurso_destino = siguiente_recurso.id
                self._aceptar_llegada_en_recurso(entidad, siguiente_recurso)
                return

            self.entidades_procesadas += 1
            return

        if entidad.id != 0 and self._entidad_tiene_siguiente_fase(entidad):
            entidad.etapa += 1
            entidad.prioridad = -entidad.etapa
            self._encolar_entidad(entidad, recurso)
            return

        self.entidades_procesadas += 1

    def _elegir_siguiente_entidad(self, cola_o_recurso):
        """
        Aplica la disciplina de cola vigente.

        Aunque exista una unica cola fisica, la seleccion no es necesariamente
        FIFO: se busca la mejor prioridad. Un menor valor numerico representa
        mayor prioridad academica de atencion.
        """
        cola = cola_o_recurso.cola if isinstance(cola_o_recurso, Recurso) else cola_o_recurso
        indice_elegido = 0
        mejor_prioridad = cola[0].prioridad
        for i in range(1, len(cola)):
            if cola[i].prioridad < mejor_prioridad:
                mejor_prioridad = cola[i].prioridad
                indice_elegido = i
        return cola.pop(indice_elegido)

    def _programar_servicio_para_entidad(self, entidad, recurso):
        """Cambia el PS a ocupado y agenda el fin de servicio correspondiente."""
        recurso = self._obtener_recurso(recurso) or self.servidor
        recurso.estado = "OCUPADO"

        # Generador estocastico/deterministico de Delta t de servicio. Primero
        # se intenta una clave especifica del PS, como SERVICIO_PS2; si no
        # existe, se usa la clave general SERVICIO o SERVICIO_n.
        delta_servicio = self._generar_tiempo_servicio(entidad, recurso)
        if delta_servicio is not None:
            evento_salida = Evento(
                tiempo=self.reloj + delta_servicio,
                tipo="FIN_SERVICIO",
                entidad=entidad,
                recurso=recurso,
            )
            self.programar_evento(evento_salida)

    def _recurso_disponible(self, recurso):
        """Indica si un PS puede iniciar el transito/servicio de una entidad."""
        return recurso.estado == "LIBRE" and not recurso.zona_seguridad_ocupada

    def _cola_para_recurso(self, recurso):
        """Selecciona la cola fisica segun la topologia vigente."""
        if self.topologia == "COLA_COMPARTIDA":
            return self.cola_global
        return recurso.cola

    def _encolar_entidad(self, entidad, recurso):
        """Inserta una entidad en la cola que corresponda a la topologia."""
        cola = self._cola_para_recurso(recurso)
        cola.append(entidad)

    def _programar_abandono_si_corresponde(self, entidad, recurso, tiempo_base=None):
        """Agenda abandono conservando la validacion pasiva existente."""
        delta_tolerancia = self._generar_tiempo("TOLERANCIA", recurso)
        if delta_tolerancia is not None and delta_tolerancia > 0:
            entidad.tiempo_abandono = (tiempo_base if tiempo_base is not None else self.reloj) + delta_tolerancia
            evento_abandono = Evento(
                tiempo=entidad.tiempo_abandono,
                tipo="ABANDONO",
                entidad=entidad,
                recurso=recurso,
            )
            self.programar_evento(evento_abandono)

    def _despachar_a_recurso(self, entidad, recurso):
        """Hace entrar una entidad a transito o directamente a servicio."""
        delta_transito = self._generar_tiempo("TRANSITO", recurso)
        if delta_transito is not None and delta_transito > 0:
            recurso.zona_seguridad_ocupada = True
            evento_ingreso = Evento(
                tiempo=self.reloj + delta_transito,
                tipo="INGRESO_PS",
                entidad=entidad,
                recurso=recurso,
            )
            self.programar_evento(evento_ingreso)
        else:
            self._programar_servicio_para_entidad(entidad, recurso)

    def _aceptar_llegada_en_recurso(self, entidad, recurso):
        """Decide ingreso directo, espera o desvio para un PS concreto."""
        if self._recurso_disponible(recurso):
            self._despachar_a_recurso(entidad, recurso)
            return

        cola = self._cola_para_recurso(recurso)
        if len(cola) >= self.capacidad_cola:
            self.entidades_desviadas += 1
            return

        entidad.recurso_destino = recurso.id
        self._encolar_entidad(entidad, recurso)
        self._programar_abandono_si_corresponde(entidad, recurso)

    def _intentar_iniciar_servicio_desde_cola(self, recurso=None):
        """Evalua si las condiciones de estado permiten pasar de cola a PS."""
        if self.topologia == "COLA_COMPARTIDA":
            # Prob 2: cualquier PS libre consume la cola global.
            for recurso_candidato in self.recursos.values():
                if self.cola_global and self._recurso_disponible(recurso_candidato):
                    siguiente_entidad = self._elegir_siguiente_entidad(self.cola_global)
                    self._despachar_a_recurso(siguiente_entidad, recurso_candidato)
            return

        recursos = [self._obtener_recurso(recurso)] if recurso is not None else list(self.recursos.values())
        for recurso_candidato in recursos:
            if (
                recurso_candidato is not None
                and recurso_candidato.cola
                and self._recurso_disponible(recurso_candidato)
            ):
                siguiente_entidad = self._elegir_siguiente_entidad(recurso_candidato)
                self._despachar_a_recurso(siguiente_entidad, recurso_candidato)

    def programar_evento(self, evento):
        """Inserta un evento en la Lista de Eventos Futuros (FEL)."""
        if evento.recurso is not None and not isinstance(evento.recurso, Recurso):
            evento.recurso = self._obtener_recurso(evento.recurso)
            evento.recurso_id = getattr(evento.recurso, "id", None)
        heapq.heappush(self.fel, evento)

    def iniciar(self):
        """
        Motor orquestador dirigido por eventos.

        En cada iteracion se toma el evento cronologicamente inminente, el reloj
        de simulacion absoluto salta hasta ese instante y se aplican las reglas
        de cambio de estado correspondientes.
        """
        self._registrar_estado("ESTADO INICIAL")

        while self.fel and self.reloj < self.t_max:
            # La FEL se consulta como cola de prioridad cronologica: esto
            # permite saltos discretos en el tiempo entre eventos relevantes,
            # evitando simular instantes donde el estado no cambia.
            evento_actual = heapq.heappop(self.fel)

            if evento_actual.tiempo > self.t_max:
                break

            # El reloj de simulacion absoluto adopta el instante del evento.
            self.reloj = evento_actual.tiempo

            # El evento extraido dispara la transicion de estado del sistema.
            self._procesar_evento(evento_actual)

            # Luego de la transicion se registra el nuevo vector de estado.
            nombre_evento = evento_actual.tipo
            if evento_actual.recurso_id:
                nombre_evento = f"{evento_actual.tipo}_{evento_actual.recurso_id}"
            self._registrar_estado(nombre_evento)

    def _procesar_evento(self, evento):
        """Enrutador de eventos: asocia cada tipo con su regla de transicion."""
        if evento.tipo.startswith("LLEGADA"):
            self._procesar_llegada(evento)
        elif evento.tipo == "FIN_SERVICIO":
            self._procesar_fin_servicio(evento)
        elif evento.tipo == "ABANDONO":
            self._procesar_abandono(evento)
        elif evento.tipo == "INICIA_DESCANSO":
            self._procesar_inicio_descanso(evento)
        elif evento.tipo == "FIN_DESCANSO":
            self._procesar_fin_descanso(evento)
        elif evento.tipo == "INGRESO_PS":
            self._procesar_ingreso_ps(evento)

    def _resolver_recurso_para_llegada(self, evento):
        """Identifica a que PS esta etiquetada una llegada externa."""
        tipo = str(evento.tipo).upper()

        if evento.entidad is not None and evento.entidad.recurso_destino:
            recurso = self._obtener_recurso(evento.entidad.recurso_destino)
            if recurso is not None:
                return recurso

        if tipo in self.rutas_llegada:
            recurso = self._obtener_recurso(self.rutas_llegada[tipo])
            if recurso is not None:
                return recurso

        recurso_evento = self._obtener_recurso(evento.recurso)
        if recurso_evento is not None:
            return recurso_evento

        match = re.search(r"PS_?\d+", tipo)
        if match:
            recurso = self._obtener_recurso(match.group(0))
            if recurso is not None:
                return recurso

        recurso_default = self._obtener_recurso(self.recurso_llegada_default)
        return recurso_default or self.servidor

    def _buscar_recurso_libre_para_cola_compartida(self):
        """Devuelve el primer PS libre cuando la topologia usa cola global."""
        for recurso in self.recursos.values():
            if self._recurso_disponible(recurso):
                return recurso
        return None

    def _programar_siguiente_llegada(self, evento, recurso):
        """Agenda la siguiente llegada del mismo proceso exogeno."""
        tipo_llegada = evento.tipo
        delta_tiempo = self._generar_tiempo(tipo_llegada, recurso)

        if delta_tiempo is None:
            return

        self.ultimo_id += 1
        siguiente_entidad = Entidad(
            id_entidad=self.ultimo_id,
            tiempo_llegada=self.reloj + delta_tiempo,
            tipo=evento.entidad.tipo,
            prioridad=evento.entidad.prioridad,
        )
        siguiente_entidad.recurso_destino = recurso.id if recurso is not None else None
        siguiente_llegada = Evento(
            tiempo=self.reloj + delta_tiempo,
            tipo=tipo_llegada,
            entidad=siguiente_entidad,
            recurso=recurso,
        )
        self.programar_evento(siguiente_llegada)

    def _procesar_llegada(self, evento):
        """
        Regla de transicion ante una llegada.

        La decision de topologia ocurre aqui:
        - Prob 1 / PARALELO_INDEPENDIENTE: llegada etiquetada al PS destino.
        - Prob 2 / COLA_COMPARTIDA: la llegada toma cualquier PS libre o espera
          en self.cola_global.
        - Prob 3 / SERIE: la llegada externa entra por PS1 y las internas son
          enrutadas desde FIN_SERVICIO hacia el siguiente PS.
        """
        llegada_interna = evento.tipo == "LLEGADA_INTERNA"

        if self.topologia == "COLA_COMPARTIDA":
            recurso_llegada = self._buscar_recurso_libre_para_cola_compartida()
            if not llegada_interna:
                self._programar_siguiente_llegada(evento, None)

            if recurso_llegada is not None:
                self._despachar_a_recurso(evento.entidad, recurso_llegada)
                return

            if len(self.cola_global) >= self.capacidad_cola:
                self.entidades_desviadas += 1
                return

            self._encolar_entidad(evento.entidad, self.servidor)
            self._programar_abandono_si_corresponde(evento.entidad, self.servidor)
            return

        if self.topologia == "SERIE":
            recurso = self._obtener_recurso(evento.recurso) or self.recursos[self.orden_recursos[0]]
            if not llegada_interna:
                self._programar_siguiente_llegada(evento, recurso)
            self._aceptar_llegada_en_recurso(evento.entidad, recurso)
            return

        recurso = self._resolver_recurso_para_llegada(evento)
        if not llegada_interna:
            self._programar_siguiente_llegada(evento, recurso)
        self._aceptar_llegada_en_recurso(evento.entidad, recurso)

    def _procesar_ingreso_ps(self, evento):
        """Finaliza el transito y habilita el comienzo efectivo del servicio."""
        recurso = self._obtener_recurso(evento.recurso) or self.servidor
        recurso.zona_seguridad_ocupada = False
        self._programar_servicio_para_entidad(evento.entidad, recurso)

    def _procesar_fin_servicio(self, evento):
        """Regla de transicion cuando finaliza una atencion en el PS."""
        recurso = self._obtener_recurso(evento.recurso) or self.servidor

        self._finalizar_flujo_de_entidad(evento.entidad, recurso)

        # Si existe una entidad pausada por descanso, la reanudacion queda
        # delegada al FIN_DESCANSO para respetar el remanente de servicio.
        if recurso.entidad_en_pausa is not None:
            return

        recurso.estado = "LIBRE"
        self._intentar_iniciar_servicio_desde_cola(recurso)

    def _procesar_inicio_descanso(self, evento):
        """Preempta el servicio si el descanso comienza con el PS ocupado."""
        recurso = self._obtener_recurso(evento.recurso) or self.servidor

        if recurso.estado == "OCUPADO":
            # Se identifica el FIN_SERVICIO pendiente del mismo recurso para
            # transformar una atencion en curso en una atencion pausada.
            evento_fin = next(
                (ev for ev in self.fel if ev.tipo == "FIN_SERVICIO" and ev.recurso == recurso),
                None,
            )

            if evento_fin:
                recurso.tiempo_servicio_restante = evento_fin.tiempo - self.reloj
                recurso.entidad_en_pausa = evento_fin.entidad

                # Al quitar el FIN_SERVICIO original, el modelo evita una salida
                # falsa durante el periodo en que el servidor esta ausente.
                self.fel.remove(evento_fin)
                heapq.heapify(self.fel)

        recurso.estado = "DESCANSANDO"

        # Generador estocastico/deterministico de Delta t de descanso. Tambien
        # admite claves DESCANSO_PS1, DESCANSO_PS2, etc.
        delta_descanso = self._generar_tiempo("DESCANSO", recurso)
        if delta_descanso is not None:
            evento_fin_descanso = Evento(
                tiempo=self.reloj + delta_descanso,
                tipo="FIN_DESCANSO",
                recurso=recurso,
            )
            self.programar_evento(evento_fin_descanso)

    def _procesar_fin_descanso(self, evento):
        """Reincorpora el recurso y decide si reanuda o toma una nueva entidad."""
        recurso = self._obtener_recurso(evento.recurso) or self.servidor

        if recurso.entidad_en_pausa is not None:
            recurso.estado = "OCUPADO"
            evento_reanuda = Evento(
                tiempo=self.reloj + recurso.tiempo_servicio_restante,
                tipo="FIN_SERVICIO",
                entidad=recurso.entidad_en_pausa,
                recurso=recurso,
            )
            self.programar_evento(evento_reanuda)
            recurso.entidad_en_pausa = None
            recurso.tiempo_servicio_restante = 0.0

        else:
            recurso.estado = "LIBRE"
            self._intentar_iniciar_servicio_desde_cola(recurso)

        # Generador estocastico/deterministico de Delta t de trabajo hasta el
        # proximo descanso. Admite TRABAJO_PS1, TRABAJO_PS2, etc.
        delta_trabajo = self._generar_tiempo("TRABAJO", recurso)
        if delta_trabajo is not None:
            evento_proximo_descanso = Evento(
                tiempo=self.reloj + delta_trabajo,
                tipo="INICIA_DESCANSO",
                recurso=recurso,
            )
            self.programar_evento(evento_proximo_descanso)

    def _procesar_abandono(self, evento):
        """
        Valida pasivamente un abandono programado.

        El evento solo modifica el sistema si la entidad aun pertenece a la cola.
        Si ya fue atendida, el evento queda obsoleto y no altera las variables de
        estado.
        """
        if self.topologia == "COLA_COMPARTIDA":
            if evento.entidad in self.cola_global:
                self.cola_global.remove(evento.entidad)
                self.entidades_perdidas += 1
            return

        recurso = self._obtener_recurso(evento.recurso)
        colas = [recurso.cola] if recurso is not None else [rec.cola for rec in self.recursos.values()]
        for cola in colas:
            if evento.entidad in cola:
                cola.remove(evento.entidad)
                self.entidades_perdidas += 1
                return

    def _generar_tiempo(self, tipo_evento, recurso=None):
        """
        Invoca el generador de Delta t indicado.

        Para independencia estocastica por PS, primero busca claves dinamicas
        como SERVICIO_PS1 o TOLERANCIA_PS2. Si no existen o no estan activas,
        cae en la clave general del proceso.
        """
        tipo_evento = str(tipo_evento).upper()
        for clave in self._clave_con_recurso(tipo_evento, recurso):
            clave_real = self._indice_generadores.get(clave.upper())
            if clave_real is None:
                continue
            if not self._config_tiempo_activa(self._configuracion_tiempo(clave_real)):
                continue
            return self.generadores[clave_real].generar()
        return None

    def _proximo_evento(self, tipo, recurso=None):
        """Obtiene el proximo instante de un tipo de evento, opcionalmente por PS."""
        recurso_obj = self._obtener_recurso(recurso)
        return min(
            (
                ev.tiempo
                for ev in self.fel
                if ev.tipo == tipo and (recurso_obj is None or ev.recurso == recurso_obj)
            ),
            default=None,
        )

    def _registrar_estado(self, nombre_evento):
        """
        Construye una fila del vector de estado observable.

        Las columnas de recursos se generan dinamicamente iterando
        self.recursos.keys(): Cola_PS1, Estado_PS1, Cola_PS2, Estado_PS2, etc.
        """
        prox_llegada = min((ev.tiempo for ev in self.fel if ev.tipo.startswith("LLEGADA")), default=None)
        prox_fin = min((ev.tiempo for ev in self.fel if ev.tipo == "FIN_SERVICIO"), default=None)
        prox_inicio_descanso = min((ev.tiempo for ev in self.fel if ev.tipo == "INICIA_DESCANSO"), default=None)
        prox_fin_descanso = min((ev.tiempo for ev in self.fel if ev.tipo == "FIN_DESCANSO"), default=None)
        prox_abandono = min((ev.tiempo for ev in self.fel if ev.tipo == "ABANDONO"), default=None)

        fila = {
            "Reloj": format_time(self.reloj),
            "Evento": nombre_evento,
            "Topologia": self.topologia,
            "Prox. Llegada": format_time(prox_llegada),
            "Prox. Fin Servicio": format_time(prox_fin),
            "Hora comienzo descanso": format_time(prox_inicio_descanso),
            "Hora comienzo trabajar": format_time(prox_fin_descanso),
            "Hora abandono de cola": format_time(prox_abandono),
            "Procesados": self.entidades_procesadas,
            "Abandonos": self.entidades_perdidas,
            "Desviadas": self.entidades_desviadas,
        }

        if self.topologia == "COLA_COMPARTIDA":
            fila["Cola_Global"] = len(self.cola_global)

        for recurso_id, recurso in self.recursos.items():
            cola_recurso = self.cola_global if self.topologia == "COLA_COMPARTIDA" else recurso.cola
            fila[f"Estado_{recurso_id}"] = recurso.estado
            fila[f"Cola_{recurso_id}"] = len(cola_recurso)
            fila[f"Zona_Segura_{recurso_id}"] = "SI" if recurso.zona_seguridad_ocupada else "NO"
            fila[f"Prox_Fin_Servicio_{recurso_id}"] = format_time(
                self._proximo_evento("FIN_SERVICIO", recurso)
            )

            if self.fases_servicio and self.topologia != "SERIE":
                fila[f"Q_Fase1_{recurso_id}"] = sum(1 for entidad in cola_recurso if entidad.etapa == 0)
                fila[f"Q_Fase2_{recurso_id}"] = sum(1 for entidad in cola_recurso if entidad.etapa == 1)
                fila[f"Q_Fase3_{recurso_id}"] = sum(1 for entidad in cola_recurso if entidad.etapa == 2)

        if self.topologia == "COLA_COMPARTIDA":
            for indice, entidad in enumerate(self.cola_global, start=1):
                fila[f"Global_{indice}"] = format_time(entidad.tiempo_llegada)
        else:
            for recurso_id, recurso in self.recursos.items():
                for indice, entidad in enumerate(recurso.cola, start=1):
                    fila[f"{recurso_id}_{indice}"] = format_time(entidad.tiempo_llegada)

        self.matriz_estado.append(fila)


if __name__ == "__main__":
    import pandas as pd

    # Configuracion experimental de procesos temporales del sistema.
    configuracion = {
        "LLEGADA": {"tipo": "uniforme", "min": 50, "max": 70},
        "SERVICIO_PS1": {"tipo": "uniforme", "min": 50, "max": 70},
        "SERVICIO_PS2": {"tipo": "uniforme", "min": 45, "max": 65},
        "TRABAJO": {"tipo": "uniforme", "min": 50, "max": 70},
        "DESCANSO": {"tipo": "uniforme", "min": 50, "max": 70},
        "TOLERANCIA": {"tipo": "constante", "valor": 600},
    }

    # Vector inicial V(0): estado del sistema al comenzar el experimento.
    vector_inicial = {
        "q": 3,
        "ps": "LIBRE",
        "espera_previa": 10,
        "reloj_inicial": "08:00:00",
        "primera_llegada": "08:01:00",
        "cantidad_recursos": 2,
        "topologia": "COLA_COMPARTIDA",
    }

    motor = MotorSimulacion(
        t_max=parse_time("09:00:00"),
        config_tiempos=configuracion,
        v0=vector_inicial,
    )

    # Primer descanso exogeno del recurso, incorporado a la FEL.
    delta_trabajo = motor._generar_tiempo("TRABAJO", motor.servidor)
    if delta_trabajo is not None:
        primer_descanso = Evento(
            tiempo=motor.reloj + delta_trabajo,
            tipo="INICIA_DESCANSO",
            recurso=motor.servidor,
        )
        motor.programar_evento(primer_descanso)

    print("Iniciando simulacion con V(0) cargado y tiempos aleatorios...\n")
    motor.iniciar()

    # La matriz de estado permite revisar la traza temporal del experimento.
    df = pd.DataFrame(motor.matriz_estado)
    print(df.head(15).to_string(index=False))
    print("...")
    print(df.tail(5).to_string(index=False))
