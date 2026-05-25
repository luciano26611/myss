import heapq
import pandas as pd
import random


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
        self.valor = configuracion.get("valor", 0)
        self.min = configuracion.get("min", 0)
        self.max = configuracion.get("max", 0)
        self.lista = configuracion.get("lista", [])
        self.posicion = 0

    def generar(self):
        """Devuelve el proximo Delta t asociado al fenomeno modelado."""
        if self.tipo == "constante":
            return self.valor
        elif self.tipo == "uniforme":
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
    involucrados en esa transicion.
    """

    def __init__(self, tiempo, tipo, entidad=None, recurso=None):
        self.tiempo = tiempo
        self.tipo = tipo
        self.entidad = entidad
        self.recurso = recurso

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


class Recurso:
    """
    Recurso servidor del sistema: Puesto de Servicio (PS).

    Sus atributos son Variables de Estado del Sistema. En una simulacion de
    eventos discretos, estas variables resumen la condicion actual del modelo
    y solo cambian cuando ocurre un evento.
    """

    def __init__(self, id_recurso):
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

    @staticmethod
    def _config_tiempo_activa(configuracion):
        """Determina si una fuente de tiempos esta definida para una fase."""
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

        self.servidor = Recurso(id_recurso="PS_1")

        # Banco de generadores estocasticos/deterministicos de Delta t. Cada
        # clave representa un proceso temporal del sistema: llegadas, servicios,
        # tolerancia, transito, trabajo y descanso.
        self.generadores = {
            "LLEGADA": GeneradorTiempo(config_tiempos.get("LLEGADA", {})),
            "LLEGADA_A": GeneradorTiempo(config_tiempos.get("LLEGADA_A", {})),
            "LLEGADA_B": GeneradorTiempo(config_tiempos.get("LLEGADA_B", {})),
            "SERVICIO": GeneradorTiempo(config_tiempos.get("SERVICIO", {})),
            "SERVICIO_1": GeneradorTiempo(config_tiempos.get("SERVICIO_1", {})),
            "SERVICIO_2": GeneradorTiempo(config_tiempos.get("SERVICIO_2", {})),
            "SERVICIO_3": GeneradorTiempo(config_tiempos.get("SERVICIO_3", {})),
            "TOLERANCIA": GeneradorTiempo(config_tiempos.get("TOLERANCIA", {})),
            "TRANSITO": GeneradorTiempo(config_tiempos.get("TRANSITO", {})),
            "TRABAJO": GeneradorTiempo(config_tiempos.get("TRABAJO", {})),
            "DESCANSO": GeneradorTiempo(config_tiempos.get("DESCANSO", {})),
        }

        # Permite modelar procesos de multiples etapas sin crear motores
        # separados: la entidad vuelve a la cola con una fase incrementada.
        self.fases_servicio = [
            tipo for tipo in ("SERVICIO_1", "SERVICIO_2", "SERVICIO_3")
            if self._config_tiempo_activa(config_tiempos.get(tipo, {}))
        ]

        # Vector inicial V(0): condicion de arranque del sistema antes de que
        # el motor comience a extraer eventos de la FEL.
        self.servidor.estado = v0.get("ps", "LIBRE")
        self.ultimo_id = 0

        llegadas_cola_inicial = v0.get("llegadas_cola_inicial") or []
        if llegadas_cola_inicial:
            for llegada in llegadas_cola_inicial:
                t_llegada = parse_time(llegada)
                if t_llegada is not None:
                    self._agregar_entidad_inicial_a_cola(t_llegada)
        else:
            q_inicial = v0.get("q", 0)
            espera_previa = v0.get("espera_previa", 0.0)
            for _ in range(q_inicial):
                self._agregar_entidad_inicial_a_cola(self.reloj - espera_previa)

        self._programar_primera_llegada(v0)

        # Si V(0) declara al PS ocupado, la simulacion debe conservar esa
        # condicion inicial programando el fin de servicio pendiente.
        if self.servidor.estado == "OCUPADO":
            tiempo_fin = parse_time(v0.get("primer_fin_servicio"))
            if tiempo_fin is None:
                entidad_fantasma = Entidad(id_entidad=0, tiempo_llegada=self.reloj)
                delta_servicio = self._generar_tiempo_servicio(entidad_fantasma)
                tiempo_fin = self.reloj + delta_servicio if delta_servicio is not None else None

            if tiempo_fin is not None:
                entidad_fantasma = Entidad(id_entidad=0, tiempo_llegada=self.reloj)
                evento_salida = Evento(
                    tiempo=tiempo_fin,
                    tipo="FIN_SERVICIO",
                    entidad=entidad_fantasma,
                    recurso=self.servidor,
                )
                self.programar_evento(evento_salida)

        # Los descansos tambien pueden formar parte del vector inicial: el
        # servidor puede empezar descansando o tener ya determinado su proximo
        # inicio de descanso.
        if self.servidor.estado == "DESCANSANDO":
            tiempo_fin_descanso = parse_time(v0.get("primer_fin_descanso"))
            if tiempo_fin_descanso is None:
                delta_descanso = self._generar_tiempo("DESCANSO")
                tiempo_fin_descanso = self.reloj + delta_descanso if delta_descanso is not None else None

            if tiempo_fin_descanso is not None:
                evento_fin_descanso = Evento(
                    tiempo=tiempo_fin_descanso,
                    tipo="FIN_DESCANSO",
                    recurso=self.servidor,
                )
                self.programar_evento(evento_fin_descanso)
        else:
            tiempo_inicio_descanso = parse_time(v0.get("prox_inicio_descanso"))
            if tiempo_inicio_descanso is not None:
                evento_inicio_descanso = Evento(
                    tiempo=tiempo_inicio_descanso,
                    tipo="INICIA_DESCANSO",
                    recurso=self.servidor,
                )
                self.programar_evento(evento_inicio_descanso)

        # Si V(0) contiene cola y el PS esta disponible, se evalua la primera
        # transicion posible hacia servicio antes de comenzar el ciclo principal.
        self._intentar_iniciar_servicio_desde_cola()

    def _agregar_entidad_inicial_a_cola(self, tiempo_llegada):
        """Carga entidades preexistentes y programa su posible abandono."""
        self.ultimo_id += 1
        entidad_v0 = Entidad(id_entidad=self.ultimo_id, tiempo_llegada=tiempo_llegada)
        self.servidor.cola.append(entidad_v0)

        # La tolerancia es un Delta t asociado a la permanencia maxima en cola.
        # El abandono se agenda en la FEL y luego se valida contra el estado real.
        delta_tolerancia = self._generar_tiempo("TOLERANCIA")
        if delta_tolerancia is not None and delta_tolerancia > 0:
            entidad_v0.tiempo_abandono = tiempo_llegada + delta_tolerancia
            evento_abandono = Evento(
                tiempo=entidad_v0.tiempo_abandono,
                tipo="ABANDONO",
                entidad=entidad_v0,
                recurso=self.servidor,
            )
            self.programar_evento(evento_abandono)

    def _programar_primera_llegada(self, v0):
        """Inicializa el proceso de arribos como evento exogeno del sistema."""
        tiempo_llegada = parse_time(v0.get("primera_llegada"))
        if tiempo_llegada is None:
            delta_llegada = self._generar_tiempo("LLEGADA")
            tiempo_llegada = self.reloj + delta_llegada if delta_llegada is not None else None

        if tiempo_llegada is None:
            return

        self.ultimo_id += 1
        entidad_inicial = Entidad(id_entidad=self.ultimo_id, tiempo_llegada=tiempo_llegada)
        primer_llegada = Evento(
            tiempo=tiempo_llegada,
            tipo="LLEGADA",
            entidad=entidad_inicial,
            recurso=self.servidor,
        )
        self.programar_evento(primer_llegada)

    def _tipo_servicio_para_entidad(self, entidad):
        """Determina que distribucion de servicio corresponde a la fase actual."""
        if self.fases_servicio:
            tipo_fase = f"SERVICIO_{entidad.etapa + 1}"
            if tipo_fase in self.fases_servicio:
                return tipo_fase
        return "SERVICIO"

    def _generar_tiempo_servicio(self, entidad):
        """Solicita al generador correspondiente el Delta t de atencion."""
        return self._generar_tiempo(self._tipo_servicio_para_entidad(entidad))

    def _entidad_tiene_siguiente_fase(self, entidad):
        """Evalua si el proceso de la entidad requiere otra etapa de servicio."""
        return f"SERVICIO_{entidad.etapa + 2}" in self.fases_servicio

    def _registrar_fin_de_fase_o_proceso(self, entidad, recurso):
        """
        Actualiza el flujo de la entidad al terminar una fase.

        Si quedan fases pendientes, la entidad reingresa al sistema de espera.
        Si no quedan fases, se contabiliza como salida terminada del sistema.
        """
        if entidad is not None and entidad.id != 0 and self._entidad_tiene_siguiente_fase(entidad):
            entidad.etapa += 1
            entidad.prioridad = -entidad.etapa
            recurso.cola.append(entidad)
            return
        self.entidades_procesadas += 1

    def _elegir_siguiente_entidad(self, recurso):
        """
        Aplica la disciplina de cola vigente.

        Aunque exista una unica cola fisica, la seleccion no es necesariamente
        FIFO: se busca la mejor prioridad. Un menor valor numerico representa
        mayor prioridad academica de atencion.
        """
        indice_elegido = 0
        mejor_prioridad = recurso.cola[0].prioridad
        for i in range(1, len(recurso.cola)):
            if recurso.cola[i].prioridad < mejor_prioridad:
                mejor_prioridad = recurso.cola[i].prioridad
                indice_elegido = i
        return recurso.cola.pop(indice_elegido)

    def _programar_servicio_para_entidad(self, entidad, recurso):
        """Cambia el PS a ocupado y agenda el fin de servicio correspondiente."""
        recurso.estado = "OCUPADO"

        # Generador estocastico/deterministico de Delta t de servicio.
        delta_servicio = self._generar_tiempo_servicio(entidad)
        if delta_servicio is not None:
            evento_salida = Evento(
                tiempo=self.reloj + delta_servicio,
                tipo="FIN_SERVICIO",
                entidad=entidad,
                recurso=recurso,
            )
            self.programar_evento(evento_salida)

    def _intentar_iniciar_servicio_desde_cola(self):
        """Evalua si las condiciones de estado permiten pasar de cola a PS."""
        recurso = self.servidor

        # Condiciones logicas del sistema: el PS debe estar libre, la zona de
        # seguridad debe estar desocupada y debe existir una entidad esperando.
        if recurso.estado != "LIBRE" or recurso.zona_seguridad_ocupada or not recurso.cola:
            return

        siguiente_entidad = self._elegir_siguiente_entidad(recurso)

        # Generador estocastico/deterministico de Delta t de transito hacia PS.
        delta_transito = self._generar_tiempo("TRANSITO")
        if delta_transito is not None and delta_transito > 0:
            recurso.zona_seguridad_ocupada = True
            evento_ingreso = Evento(
                tiempo=self.reloj + delta_transito,
                tipo="INGRESO_PS",
                entidad=siguiente_entidad,
                recurso=recurso,
            )
            self.programar_evento(evento_ingreso)
        else:
            self._programar_servicio_para_entidad(siguiente_entidad, recurso)

    def programar_evento(self, evento):
        """Inserta un evento en la Lista de Eventos Futuros (FEL)."""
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
            self._registrar_estado(evento_actual.tipo)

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

    def _procesar_llegada(self, evento):
        """
        Regla de transicion ante una llegada.

        Se agenda la siguiente llegada del mismo proceso y luego se evaluan las
        condiciones logicas para derivar la entidad al PS, a la cola o al desvio.
        """
        tipo_llegada = evento.tipo

        # Generador estocastico/deterministico de Delta t entre arribos.
        delta_tiempo = self._generar_tiempo(tipo_llegada)

        if delta_tiempo is not None:
            self.ultimo_id += 1
            siguiente_id = self.ultimo_id
            siguiente_entidad = Entidad(
                id_entidad=siguiente_id,
                tiempo_llegada=self.reloj + delta_tiempo,
                tipo=evento.entidad.tipo,
                prioridad=evento.entidad.prioridad,
            )
            siguiente_llegada = Evento(
                tiempo=self.reloj + delta_tiempo,
                tipo=tipo_llegada,
                entidad=siguiente_entidad,
                recurso=evento.recurso,
            )
            self.programar_evento(siguiente_llegada)

        recurso = evento.recurso

        # Condicion de acceso directo al Puesto de Servicio (PS). El sistema
        # solo permite el ingreso si el servidor esta libre y la zona de
        # seguridad tambien esta libre.
        if recurso.estado == "LIBRE" and not recurso.zona_seguridad_ocupada:
            delta_transito = self._generar_tiempo("TRANSITO")

            if delta_transito is not None and delta_transito > 0:
                recurso.zona_seguridad_ocupada = True
                evento_ingreso = Evento(
                    tiempo=self.reloj + delta_transito,
                    tipo="INGRESO_PS",
                    entidad=evento.entidad,
                    recurso=recurso,
                )
                self.programar_evento(evento_ingreso)
            else:
                self._programar_servicio_para_entidad(evento.entidad, recurso)
        else:
            # Si alguna condicion de acceso al PS falla, se evalua la capacidad
            # de espera. Con capacidad cero, el modelo implementa desvio
            # inmediato sin cola.
            if len(recurso.cola) >= self.capacidad_cola:
                self.entidades_desviadas += 1
                return

            recurso.cola.append(evento.entidad)

            # La tolerancia en cola se modela como un evento futuro de abandono.
            # Su efecto real se validara cuando el evento ocurra.
            delta_tolerancia = self._generar_tiempo("TOLERANCIA")
            if delta_tolerancia is not None and delta_tolerancia > 0:
                evento.entidad.tiempo_abandono = self.reloj + delta_tolerancia
                evento_abandono = Evento(
                    tiempo=evento.entidad.tiempo_abandono,
                    tipo="ABANDONO",
                    entidad=evento.entidad,
                    recurso=recurso,
                )
                self.programar_evento(evento_abandono)

    def _procesar_ingreso_ps(self, evento):
        """Finaliza el transito y habilita el comienzo efectivo del servicio."""
        recurso = evento.recurso
        recurso.zona_seguridad_ocupada = False
        self._programar_servicio_para_entidad(evento.entidad, recurso)

    def _procesar_fin_servicio(self, evento):
        """Regla de transicion cuando finaliza una atencion en el PS."""
        recurso = evento.recurso
        self._registrar_fin_de_fase_o_proceso(evento.entidad, recurso)

        # Si existe una entidad pausada por descanso, la reanudacion queda
        # delegada al FIN_DESCANSO para respetar el remanente de servicio.
        if hasattr(recurso, "entidad_en_pausa") and recurso.entidad_en_pausa is not None:
            pass

        elif len(recurso.cola) > 0:
            siguiente_entidad = self._elegir_siguiente_entidad(recurso)

            # Generador estocastico/deterministico de Delta t de transito.
            delta_transito = self._generar_tiempo("TRANSITO")
            if delta_transito is not None and delta_transito > 0:
                recurso.zona_seguridad_ocupada = True
                recurso.estado = "LIBRE"
                evento_ingreso = Evento(
                    tiempo=self.reloj + delta_transito,
                    tipo="INGRESO_PS",
                    entidad=siguiente_entidad,
                    recurso=recurso,
                )
                self.programar_evento(evento_ingreso)
            else:
                self._programar_servicio_para_entidad(siguiente_entidad, recurso)
        else:
            recurso.estado = "LIBRE"

    def _procesar_inicio_descanso(self, evento):
        """Preempta el servicio si el descanso comienza con el PS ocupado."""
        recurso = evento.recurso

        if recurso.estado == "OCUPADO":
            # Se identifica el FIN_SERVICIO pendiente para transformar una
            # atencion en curso en una atencion pausada con tiempo remanente.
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

        # Generador estocastico/deterministico de Delta t de descanso.
        delta_descanso = self._generar_tiempo("DESCANSO")
        if delta_descanso is not None:
            evento_fin_descanso = Evento(
                tiempo=self.reloj + delta_descanso,
                tipo="FIN_DESCANSO",
                recurso=recurso,
            )
            self.programar_evento(evento_fin_descanso)

    def _procesar_fin_descanso(self, evento):
        """Reincorpora el recurso y decide si reanuda o toma una nueva entidad."""
        recurso = evento.recurso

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

        elif len(recurso.cola) > 0:
            siguiente_entidad = self._elegir_siguiente_entidad(recurso)
            self._programar_servicio_para_entidad(siguiente_entidad, recurso)
        else:
            recurso.estado = "LIBRE"

        # Generador estocastico/deterministico de Delta t de trabajo hasta el
        # proximo descanso.
        delta_trabajo = self._generar_tiempo("TRABAJO")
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
        recurso = evento.recurso
        if evento.entidad in recurso.cola:
            recurso.cola.remove(evento.entidad)
            self.entidades_perdidas += 1

    def _generar_tiempo(self, tipo_evento):
        """Invoca el generador estocastico/deterministico de Delta t indicado."""
        if tipo_evento in self.generadores:
            return self.generadores[tipo_evento].generar()
        return None

    def _registrar_estado(self, nombre_evento):
        """
        Construye una fila del vector de estado observable.

        La matriz resultante permite auditar la evolucion del sistema evento por
        evento: reloj, proximos eventos, estado del PS, cola y acumuladores.
        """
        prox_llegada = min((ev.tiempo for ev in self.fel if ev.tipo.startswith("LLEGADA")), default=None)
        prox_fin = min((ev.tiempo for ev in self.fel if ev.tipo == "FIN_SERVICIO"), default=None)
        prox_inicio_descanso = min((ev.tiempo for ev in self.fel if ev.tipo == "INICIA_DESCANSO"), default=None)
        prox_fin_descanso = min((ev.tiempo for ev in self.fel if ev.tipo == "FIN_DESCANSO"), default=None)
        prox_abandono = min((ev.tiempo for ev in self.fel if ev.tipo == "ABANDONO"), default=None)

        fila = {
            "Reloj": format_time(self.reloj),
            "Evento": nombre_evento,
            "Prox. Llegada": format_time(prox_llegada),
            "Prox. Fin Servicio": format_time(prox_fin),
            "Hora comienzo descanso": format_time(prox_inicio_descanso),
            "Hora comienzo trabajar": format_time(prox_fin_descanso),
            "Hora abandono de cola": format_time(prox_abandono),
            "Estado Servidor": self.servidor.estado,
            "Zona Segura": "SI" if self.servidor.zona_seguridad_ocupada else "NO",
            "Cola": len(self.servidor.cola),
            "Procesados": self.entidades_procesadas,
            "Abandonos": self.entidades_perdidas,
            "Desviadas": self.entidades_desviadas,
        }
        if self.fases_servicio:
            fila["Q_Fase1"] = sum(1 for entidad in self.servidor.cola if entidad.etapa == 0)
            fila["Q_Fase2"] = sum(1 for entidad in self.servidor.cola if entidad.etapa == 1)
            fila["Q_Fase3"] = sum(1 for entidad in self.servidor.cola if entidad.etapa == 2)

        for indice, entidad in enumerate(self.servidor.cola, start=1):
            fila[str(indice)] = format_time(entidad.tiempo_llegada)

        self.matriz_estado.append(fila)


if __name__ == "__main__":
    import pandas as pd

    # Configuracion experimental de procesos temporales del sistema.
    configuracion = {
        "LLEGADA": {"tipo": "uniforme", "min": 50, "max": 70},
        "SERVICIO": {"tipo": "uniforme", "min": 50, "max": 70},
        "TRABAJO": {"tipo": "uniforme", "min": 50, "max": 70},
        "DESCANSO": {"tipo": "uniforme", "min": 50, "max": 70},
        "TOLERANCIA": {"tipo": "constante", "valor": 600},
    }

    # Vector inicial V(0): estado del sistema al comenzar el experimento.
    vector_inicial = {
        "q": 100,
        "ps": "LIBRE",
        "espera_previa": 10,
        "reloj_inicial": "08:00:00",
        "primera_llegada": "08:01:00",
    }

    motor = MotorSimulacion(
        t_max=parse_time("09:00:00"),
        config_tiempos=configuracion,
        v0=vector_inicial,
    )

    # Primer descanso exogeno del recurso, incorporado a la FEL.
    delta_trabajo = motor._generar_tiempo("TRABAJO")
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
