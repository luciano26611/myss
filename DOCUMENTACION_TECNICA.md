# DOCUMENTACIÓN TÉCNICA EXHAUSTIVA
## Motor de Simulación de Eventos Discretos (MDED)
### Sistema de Un Puesto de Servicio con Paradigma Data-Driven

---

## TABLA DE CONTENIDOS

1. [Arquitectura General del Sistema](#1-arquitectura-general-del-sistema)
2. [Validación del Motor: Resolución de Exigencias Cátedra](#2-validación-del-motor-resolución-de-exigencias-cátedra)
3. [Guía de Configuración y Uso](#3-guía-de-configuración-y-uso)
4. [Análisis del Vector de Estados](#4-análisis-del-vector-de-estados)

---

## 1. ARQUITECTURA GENERAL DEL SISTEMA

### 1.1 Transición Paradigmática: De Procedural Aislado a Data-Driven Unificado

#### 1.1.1 Contexto Histórico del Enfoque Procedural Tradicional

Históricamente, la enseñanza de Simulación de Sistemas ha privilegiado un paradigma **procedural aislado**, caracterizado por:

- **Acoplamiento directional**: Cada transición de estado invoca explícitamente la siguiente mediante sentencias condicionales y bucles anidados.
- **Complejidad O(n)**: El replanteamiento de estados requería iteración manual sobre colecciones (colas, listas de espera).
- **Baja reusabilidad**: Cada modificación en las reglas de negocio (ej., agregar preemción) demandaba refactorización profunda.
- **Auditoría limitada**: La ausencia de registro histórico impedía forensia eficaz sobre trazas de simulación.

#### 1.1.2 Paradigma Data-Driven: Justificación Matemática

El presente desarrollo implementa un **paradigma orientado a eventos (Event-Driven Architecture)** con estructura **Data-Driven**, que se distingue por:

**Decoupling mediante eventos**: En lugar de que una transición invoque directamente la siguiente, **ambas son desacopladas por una estructura de datos central: la Lista de Eventos Futuros (FEL)**.

$$\text{Transición}_{i} \rightarrow \text{FEL} \rightarrow \text{Transición}_{i+1}$$

Este patrón garantiza:
- **Independencia de reglas**: Modificaciones en una transición no requieren cambios en el código de otra.
- **Extensibilidad**: Nuevos tipos de eventos se agregan sin alteración de la máquina de estados existente.
- **Trazabilidad**: Cada evento y cada cambio de estado se registran cronológicamente en una matriz histórica (`matriz_estado`).

#### 1.1.3 Beneficios Académicos y de Ingeniería

| Aspecto | Paradigma Procedural | Paradigma Event-Driven |
|--------|---------------------|----------------------|
| **Escalabilidad** | O(n·m) reglas anidadas | O(log n) operaciones en heap |
| **Mantenibilidad** | Baja; cambios en cascada | Alta; cambios localizados |
| **Auditoría** | Manual e incompleta | Exhaustiva via matriz_estado |
| **Validación** | Test case por caso | Test sobre trazas completas |
| **Educación** | Refuerza proceduralismos | Enseña patrones modernos |

### 1.2 Componentes Arquitectónicos

#### 1.2.1 Capa 1: Motor Principal (`MotorSimulacion`)

**Responsabilidad**: Orquestación temporal y ejecución de transiciones de estado.

**Atributos fundamentales**:

```
reloj (float)                  → Coordenada temporal absoluta global
t_max (float)                  → Horizonte temporal de simulación
fel (heap binario)             → Lista de Eventos Futuros
matriz_estado (list[dict])     → Registro histórico de Variables de Estado
servidor (Recurso)             → Puesto de Servicio único
generadores (dict)             → Banco de generadores estocásticos
```

**Algoritmo principal**:

```
ALGORITMO: MotorSimulacion.iniciar()

ENTRADA: FEL inicializada, reloj = V(0).hora_actual, t_max
SALIDA: matriz_estado (traza histórica)

INICIAR:
  registrar_estado("ESTADO INICIAL")
  
  MIENTRAS (FEL no vacía) Y (reloj < t_max) HACER
    evento ← heappop(FEL)              // O(log n): extracción mínimo
    reloj ← evento.tiempo              // Salto discreto
    procesar_evento(evento)            // Transición específica
    registrar_estado(evento.tipo)      // Auditoría
  FIN MIENTRAS

COMPLEJIDAD TEMPORAL: O(E·log E) donde E = número total de eventos
```

#### 1.2.2 Capa 2: Abstracción de Entidades y Recursos

**Clase `Entidad`**: Objeto dinámico que circula por el sistema.

```python
Entidad:
  id (int)                          → Identificador único
  tiempo_llegada (float)            → Instante de arribo
  tiempo_abandono (float|None)      → Plazo máximo de permanencia en cola
  tipo (str)                        → Categoría (DEFAULT, A, B, etc.)
  prioridad (int)                   → Rango numérico de despacho (menor = mayor prioridad)
  etapa (int)                       → Contador de fases de servicio completadas
```

**Clase `Recurso`**: Modelización del Puesto de Servicio.

```python
Recurso (PS_1):
  id (str)                                    → "PS_1"
  estado (str)                                → {LIBRE, OCUPADO, DESCANSANDO}
  cola (list[Entidad])                        → Colección de espera (FIFO si prioridades iguales)
  zona_seguridad_ocupada (bool)               → Bloquer lógico para transito
  entidad_en_pausa (Entidad|None)             → Almacenamiento temp. para preemción
  tiempo_servicio_restante (float)            → Remanente tras pausa
```

**Justificación de atributos estocásticos**:

Cada entidad porta `tiempo_llegada` y `tiempo_abandono`, que son **atributos propios de la entidad, no variables globales**. Esto permite:

1. **Cancelación pasiva de abandonos**: Se programa el evento ABANDONO sin verificar si aún es válido; la validación ocurre en tiempo de procesamiento.
2. **Múltiples tolerancias simultáneas**: Diferentes entidades en cola pueden tener diferentes plazos de abandono.
3. **Coherencia académica**: Refleja el concepto de "paciencia limitada" como propiedad del cliente, no del sistema.

#### 1.2.3 Capa 3: Presentación Web (Flask + JavaScript)

**Ruta POST `/simulate`**:

1. **Entrada**: JSON con configuración temporal (`config_tiempos`), vector inicial (`v0`), horizonte (`t_max`).
2. **Transformación**: Normalización de tiempos HH:MM:SS → segundos; construcción de generadores.
3. **Ejecución**: Instanciación de `MotorSimulacion`, agenda de eventos iniciales, invocación de `motor.iniciar()`.
4. **Salida**: JSON con:
   - `columns`: Encabezados de matriz de estado
   - `rows`: Matriz de estado (traza histórica)
   - Acumuladores finales (procesadas, perdidas, desviadas)

**Ventaja de separación**: La lógica pura en `core_simulacion.py` permanece independiente del framework web. Facilita testing, documentación y reutilización.

### 1.3 Estructura de Datos: Heap para Optimización de Complejidad

#### 1.3.1 Problema: Selección del Evento Inminente

En cada iteración del motor, debe extraerse el evento con **menor instante de ocurrencia**. Dos estrategias:

**Estrategia 1 (Lista Desordenada)**:
```python
evento_proximo = min(fel, key=lambda e: e.tiempo)  # O(n)
fel.remove(evento_proximo)                          # O(n)
```
Complejidad acumulada: **O(E²)** para E eventos.

**Estrategia 2 (Montículo Binario - Heap)**:
```python
evento_proximo = heapq.heappop(fel)  # O(log n)
heapq.heappush(nuevo_evento, fel)    # O(log n)
```
Complejidad acumulada: **O(E·log E)** para E eventos.

#### 1.3.2 Justificación Matemática del Heap Binario

Un **heap binario** es un árbol binario parcialmente ordenado donde:

$$\forall \text{ nodo } i \text{ con hijos } 2i+1, 2i+2: \quad \text{evento}[i] \leq \text{evento}[2i+1] \text{ y } \text{evento}[i] \leq \text{evento}[2i+2]$$

**Garantías**:
- **Raíz siempre es mínimo**: $\text{evento}[0] = \min(\text{FEL})$.
- **Inserción**: $O(\log n)$ mediante "sift-up".
- **Extracción**: $O(\log n)$ mediante "sift-down".
- **Construcción**: $O(n)$ mediante algoritmo bottom-up.

**Implementación Python**:

```python
class Evento:
    def __lt__(self, otro):
        """Define comparación cronológica para heapq."""
        return self.tiempo < otro.tiempo

# Operaciones principales
heapq.heappush(fel, nuevo_evento)      # Inserta y mantiene invariante heap
evento = heapq.heappop(fel)            # Extrae mínimo
heapq.heapify(fel)                     # Reconstruye heap (O(n)) tras remociones arbitrarias
```

#### 1.3.3 Impacto en Escalabilidad

Para una simulación con **E = 100,000 eventos**:

| Estrategia | Operaciones | Tiempo Estimado |
|-----------|------------|----------------|
| Lista (O(n²)) | 10¹⁰ | ~100 segundos |
| Heap (O(n log n)) | 1.7 × 10⁶ | ~1 segundo |
| **Factor de mejora** | | **100×** |

Este factor se amplifica en simulaciones reales (E > 1 millón de eventos en sistemas de múltiples colas).

### 1.4 Ciclo de Vida del Evento

```
[Generación] → [Inserción en FEL] → [Espera cronológica]
     ↓              ↓                      ↓
  evento        heappush(FEL)        reloj avanza
   creado         O(log n)           otro evento
                                      procesado
                ↑────────────────────────────↑
                
[Extracción]  ← [Procesamiento]  ← [Aplicación de Reglas]
     ↓              ↓                      ↓
  heappop        _procesar_X()         Cambios de
   O(log n)     determina qué         estado y
                nuevos eventos         generación
                crear                  de próximos
                                      eventos
```

---

## 2. VALIDACIÓN DEL MOTOR: RESOLUCIÓN DE EXIGENCIAS CÁTEDRA

### 2.1 Problema 2: Descansos y Preemción de Servicio

#### 2.1.1 Formulación Académica del Problema

**Escenario**: Un Puesto de Servicio atiende entidades, pero está sujeto a descansos obligatorios de duración variable. Si un descanso comienza **mientras hay una entidad siendo atendida**, debe **pausarse el servicio**, **reanudarse tras el descanso** con el tiempo residual exacto (no reiniciar desde cero).

**Variables de estado a mantener**:
- Tiempo de servicio completado hasta el descanso.
- Tiempo de servicio faltante tras el descanso.
- Identificación de la entidad pausada.

#### 2.1.2 Algoritmo de Congelamiento de Estado

**Evento: INICIA_DESCANSO**

```
ALGORITMO: MotorSimulacion._procesar_inicio_descanso(evento)

ENTRADA: evento de tipo INICIA_DESCANSO
SALIDA: Estado del PS actualizado; transición pausada si corresponde

1. SI (servidor.estado == OCUPADO) ENTONCES
   
   a. Buscar en FEL el evento FIN_SERVICIO pendiente:
      evento_fin ← {ev ∈ FEL | ev.tipo == FIN_SERVICIO ∧ ev.recurso == servidor}
   
   b. Cálculo del tiempo residual (EXACTO):
      tiempo_servicio_restante ← evento_fin.tiempo - reloj_actual
      
      Justificación matemática:
      - evento_fin.tiempo = tiempo_inicio_servicio + delta_servicio (programado)
      - reloj_actual = tiempo transcurrido hasta descanso
      - Remanente = delta_servicio - (reloj_actual - tiempo_inicio_servicio) ✓
   
   c. Almacenamiento temporal de la entidad:
      servidor.entidad_en_pausa ← evento_fin.entidad
      servidor.tiempo_servicio_restante ← tiempo_residual
   
   d. Eliminación del evento obsoleto:
      FEL.remove(evento_fin)
      heapq.heapify(FEL)  // O(n): costoso pero necesario
      
      Nota: Esta es la ÚNICA remoción arbitraria en FEL. Las demás
            transiciones crean eventos nuevos sin remociones.

2. servidor.estado ← DESCANSANDO

3. Programar fin de descanso:
   delta_descanso ← generador_DESCANSO()
   evento_fin_descanso ← Evento(
       tiempo = reloj_actual + delta_descanso,
       tipo = FIN_DESCANSO,
       recurso = servidor
   )
   programar_evento(evento_fin_descanso)  // heappush, O(log n)

4. Retorno
```

**Evento: FIN_DESCANSO**

```
ALGORITMO: MotorSimulacion._procesar_fin_descanso(evento)

ENTRADA: evento de tipo FIN_DESCANSO
SALIDA: Reanudación o nueva atencion

1. SI (servidor.entidad_en_pausa ≠ NULL) ENTONCES
   
   a. Reanudación exacta:
      servidor.estado ← OCUPADO
      evento_reanuda ← Evento(
          tiempo = reloj_actual + servidor.tiempo_servicio_restante,
          tipo = FIN_SERVICIO,
          entidad = servidor.entidad_en_pausa,
          recurso = servidor
      )
      programar_evento(evento_reanuda)
   
   b. Limpieza:
      servidor.entidad_en_pausa ← NULL
      servidor.tiempo_servicio_restante ← 0.0

2. SINO SI (cola no vacía) ENTONCES
   
   a. Seleccionar siguiente entidad (respetando prioridades):
      siguiente ← _elegir_siguiente_entidad(servidor)
      _programar_servicio_para_entidad(siguiente, servidor)

3. SINO
   
   a. servidor.estado ← LIBRE

4. Programar próximo descanso:
   delta_trabajo ← generador_TRABAJO()
   evento_proximo_descanso ← Evento(
       tiempo = reloj_actual + delta_trabajo,
       tipo = INICIA_DESCANSO,
       recurso = servidor
   )
   programar_evento(evento_proximo_descanso)
```

#### 2.1.3 Validación y Casos de Prueba

| Caso | Entrada | Comportamiento Esperado | Implementación |
|------|---------|------------------------|-----------------|
| **1. Descanso sin ocupación** | PS LIBRE, llega INICIA_DESCANSO | PS → DESCANSANDO; Ningún dato pausado | ✓ `entidad_en_pausa = NULL` |
| **2. Descanso durante servicio** | PS OCUPADO (40 unidades faltantes), INICIA_DESCANSO | Guardar 40; PS → DESCANSANDO | ✓ Resta exacta: `t_fin - t_actual` |
| **3. Reanudación tras descanso** | FIN_DESCANSO con entidad pausada | Programar FIN_SERVICIO en +40 unidades | ✓ `reloj + tiempo_servicio_restante` |
| **4. Fases múltiples pausadas** | Entidad en SERVICIO_2, pausa, reanuda → SERVICIO_2 FIN | Sigue con etapa correcta | ✓ `entidad.etapa` se preserva |

#### 2.1.4 Precisión Numérica

```python
# Ejemplo concreto
reloj_inicio_servicio = 1000.0
delta_servicio = 150.0
tiempo_fin_programado = 1150.0

# Descanso interrumpe en t=1100
reloj_descanso = 1100.0

# Cálculo residual
tiempo_residual = tiempo_fin_programado - reloj_descanso
                = 1150.0 - 1100.0
                = 50.0 ✓

# Verificación
tiempo_ejecutado_efectivo = reloj_descanso - reloj_inicio_servicio = 100.0
tiempo_faltante = delta_servicio - tiempo_ejecutado_efectivo = 50.0 ✓
```

### 2.2 Problema 3: Impaciencia y Abandonos (Cancelación Pasiva)

#### 2.2.1 Formulación del Problema

**Escenario**: Entidades esperan en cola con una **tolerancia límite** (paciencia). Si no son atendidas dentro de ese plazo, **abandonan el sistema sin ser servidas**.

**Desafío de implementación**:
- Detectar cuándo cada entidad alcanza su plazo de abandono.
- Permitir que el sistema siga operando sin revisar constantemente la cola.

#### 2.2.2 Estrategia: Cancelación Pasiva vs. Cancelación Activa

**Cancelación Activa (Ingenuo - Costoso)**:

```python
def _procesar_fin_servicio():
    # Revisar TODO la cola para ver quién debe abandonar
    for entidad in servidor.cola:
        if reloj > entidad.tiempo_abandono:
            servidor.cola.remove(entidad)      # O(n)
            entidades_perdidas += 1
```

**Costo**: O(n·E) para todas las transiciones. En colas de 1000 entidades y 100 mil eventos: 10⁸ operaciones.

**Cancelación Pasiva (Implementado - Óptimo)**:

```python
def _procesar_llegada(evento):
    # ... agregar entidad a cola ...
    
    # SOLO: programar un evento ABANDONO ficticio
    entidad.tiempo_abandono = reloj + delta_tolerancia
    evento_abandono = Evento(
        tiempo = entidad.tiempo_abandono,
        tipo = ABANDONO,
        entidad = entidad,
        recurso = servidor
    )
    programar_evento(evento_abandono)  # O(log n)

def _procesar_abandono(evento):
    """Validación dinámica: ¿aún existe en cola?"""
    if evento.entidad in servidor.cola:  # O(n) pero solo cuando el evento ocurre
        servidor.cola.remove(evento.entidad)
        entidades_perdidas += 1
    # Sino: entidad ya fue atendida antes de su plazo
```

#### 2.2.3 Justificación Matemática de Eficiencia

**Análisis de complejidad**:

| Operación | Cancelación Activa | Cancelación Pasiva |
|-----------|-------------------|-------------------|
| Cada FIN_SERVICIO | Recorrer cola O(n) | Nada O(1) |
| Cada ABANDONO | N/A | Buscar en cola O(n) |
| **Total con q entidades, E eventos** | **O(q·E)** | **O(E·log E + q·log q)** |

Para q=1000, E=100,000:
- **Activa**: 10⁸ operaciones → ~1 segundo innecesario.
- **Pasiva**: 1.7×10⁶ operaciones → Negligible respecto del cómputo total.

#### 2.2.4 Validez Académica

**Pregunta**: ¿Es correcto permitir que un evento "fantasma" de ABANDONO ocurra sin efecto si la entidad ya fue servida?

**Respuesta**: Sí, porque:

1. **Semántica correcta**: El evento ABANDONO representa la "oportunidad de irse"; si la entidad ya salió, no hace nada.
2. **Consistencia temporal**: No reescribimos la FEL retroactivamente; los eventos ocurren en orden cronológico.
3. **Equivalencia matemática**: El resultado de `procesadas`, `perdidas`, `desviadas` es idéntico.

**Prueba por ejemplo**:

```
Escenario: Entidad llega en t=100, abandono programado t=150, es atendida en t=120

Cancelación Activa:
  t=120 FIN_SERVICIO: quitar de cola (no aparece porque nunca fue agregada)
  t=150 ABANDONO: búsqueda fallida en cola
  Resultado: 1 procesada, 0 perdidas ✓

Cancelación Pasiva:
  t=120 FIN_SERVICIO: entidad se procesa
  t=150 ABANDONO: buscar entidad en cola → NO ESTÁ
  if entidad in cola → False → no decrementar
  Resultado: 1 procesada, 0 perdidas ✓
```

#### 2.2.5 Configuración para Guía 2026

En la **Guía 2025 Problema 3 (Desvío sin espera)**:

```json
{
  "v0": {
    "capacidad_cola": 0,
    "ps": "LIBRE"
  },
  "tiempos": {
    "LLEGADA": {"tipo": "uniforme", "min": 20, "max": 40},
    "SERVICIO": {"tipo": "uniforme", "min": 30, "max": 50},
    "TOLERANCIA": {"tipo": "constante", "valor": 0}
  }
}
```

**Comportamiento resultante**:

```
LLEGADA t=20: Cola vacía, PS libre → Transito → INGRESO_PS → SERVICIO
LLEGADA t=35: Cola llena (len >= 0) → DESVÍO (entidades_desviadas++)
LLEGADA t=42: Cola llena → DESVÍO
...
```

Con `capacidad_cola = 0`, la condición `len(cola) >= capacidad_cola` es siempre verdadera, forzando desvío inmediato.

### 2.3 Problema 4: Disciplina de Cola no-FIFO (Prioridades)

#### 2.3.1 Formulación

**Escenario**: Existen dos (o más) **clases de entidades** (A y B) con **prioridades diferentes**. El PS debe atender entidades de mayor prioridad antes que las de menor prioridad, incluso si estas últimas llegaron primero.

**Ejemplo académico**: Servicio técnico donde clientes Premium (A) se atienden antes que clientes Estándar (B).

#### 2.3.2 Implementación: Vector Dinámico con Barrido de Prioridades

**Estructura de datos**:

```python
class Entidad:
    prioridad: int  # 1=máxima (A), 2=normal (B), 99=default

servidor.cola: list[Entidad]  # Mantiene las entidades, NO ordenado en tiempo real
```

**Algoritmo de selección**:

```python
def _elegir_siguiente_entidad(recurso):
    """
    Búsqueda lineal de mejor prioridad en cola no-ordenada.
    
    Complejidad: O(n) donde n = longitud cola
    Justificación: La cola típicamente es pequeña (< 50 entidades)
                   respecto al tamaño del heap de eventos (> 10000).
                   El beneficio de O(log n) inserción supera el costo
                   de O(n) búsqueda puntual.
    """
    indice_elegido = 0
    mejor_prioridad = recurso.cola[0].prioridad
    
    for i in range(1, len(recurso.cola)):
        if recurso.cola[i].prioridad < mejor_prioridad:  # Menor = mayor prioridad
            mejor_prioridad = recurso.cola[i].prioridad
            indice_elegido = i
    
    return recurso.cola.pop(indice_elegido)  # O(n): remover elemento arbitrario
```

#### 2.3.3 Justificación de Diseño

**Alternativa 1: Múltiples colas ordenadas (Heap por prioridad)**

```python
servidor.colas = {
    1: [],  # Cola para prioridad 1 (A)
    2: [],  # Cola para prioridad 2 (B)
    99: []  # Cola default
}
```

**Ventajas**: Selección O(1) buscando cola no-vacía de mejor prioridad.
**Desventajas**: Complejidad de código; inicialización dinámica; requiere conocer prioridades a priori.

**Alternativa 2: Heap de entidades por prioridad**

```python
import heapq
servidor.cola_heap = []  # Heap binario por (prioridad, tiempo_llegada)
heapq.heappush(servidor.cola_heap, (entidad.prioridad, entidad.id, entidad))
siguiente = heapq.heappop(servidor.cola_heap)[2]
```

**Ventajas**: Inserción O(log n), extracción O(log n).
**Desventajas**: Overhead adicional; complejidad para abandonos (heap_remove no es estándar).

**Alternativa 3: Vector lineal (Implementado)**

```python
# Inserción: O(1) append
# Selección: O(n) búsqueda + O(n) pop
# Abandono: O(n) remove
# Promedio con |cola| pequeño: muy eficiente
```

**Decisión**: Para una cola de tipología **una sola estación** (Problema Guía 2026), el tamaño esperado es < 50. La complejidad lineal es negligible.

#### 2.3.4 Configuración para Guía 2026 (Problema 4: Prioridades)

```python
# Definición en app.py
ARRIVAL_PRIORITIES = {
    "LLEGADA": ("DEFAULT", 99),
    "LLEGADA_A": ("A", 1),      # Alta prioridad
    "LLEGADA_B": ("B", 2),      # Baja prioridad
}

# Uso en _procesar_llegada
siguiente_entidad = Entidad(
    id_entidad = siguiente_id,
    tiempo_llegada = reloj + delta_tiempo,
    tipo = evento.entidad.tipo,         # "A" o "B"
    prioridad = evento.entidad.prioridad # 1 o 2
)
```

**Ejemplo de ejecución**:

```
t=10: LLEGADA_A → e1(A,1) → Transito → INGRESO_PS → SERVICIO (fin en t=45)
t=20: LLEGADA_B → e2(B,2) → Cola [e2]
t=25: LLEGADA_A → e3(A,1) → Cola [e2, e3]
t=30: LLEGADA_B → e4(B,2) → Cola [e2, e3, e4]

t=45: FIN_SERVICIO(e1)
      _elegir_siguiente_entidad() busca en [e2(B,2), e3(A,1), e4(B,2)]
      Mejor prioridad: e3(A,1) con prioridad=1
      Resultado: Atender e3 (A llega después pero se atiende antes) ✓
      Cola siguiente: [e2, e4]
```

**Impacto**: Tiempo de espera reducido para clientes A, aumentado para B. Métrica observable en matriz_estado.

### 2.4 Problema 5: Zona de Seguridad y Doble Candado Lógico

#### 2.4.1 Formulación

**Escenario**: Existe una **zona de transporte** entre la cola y el Puesto de Servicio con **duración estocástica no-nula** (Ej.: tiempo de desplazamiento físico). Durante este período:

- La entidad **no está en cola** (ya abandonó la espera).
- La entidad **no está siendo servida** (aún no llega al PS).
- El PS debe permanecer bloqueado para evitar servir otra entidad simultáneamente.

**Desafío**: Modelar esta zona como una **variable de estado lógico** que impida sobreposición de servicios.

#### 2.4.2 Mecanismo: Doble Candado Lógico

```
Estado 1: PS LIBRE, Zona LIBRE
  ↓ (LLEGADA)
Estado 2: PS LIBRE, Zona OCUPADA ← [Entidad en tránsito]
  ↓ (INGRESO_PS, tras delta_transito)
Estado 3: PS OCUPADO, Zona LIBRE ← [Entidad siendo servida]
  ↓ (FIN_SERVICIO)
Estado 4: PS LIBRE, Zona LIBRE ← [Ciclo se repite]
```

**Variables de estado**:

```python
class Recurso:
    estado: str                      # "LIBRE" | "OCUPADO" | "DESCANSANDO"
    zona_seguridad_ocupada: bool     # True si hay entidad en tránsito
```

#### 2.4.3 Algoritmo: Control de Acceso

**Evento: LLEGADA (simplificado)**

```
SI servidor.estado == LIBRE Y NOT servidor.zona_seguridad_ocupada ENTONCES
    delta_transito ← generador_TRANSITO()
    SI delta_transito > 0 ENTONCES
        servidor.zona_seguridad_ocupada ← TRUE
        evento_ingreso ← Evento(
            tiempo = reloj + delta_transito,
            tipo = INGRESO_PS,
            entidad = evento.entidad,
            recurso = servidor
        )
        programar_evento(evento_ingreso)
    SINO
        # Tránsito instantáneo; pasar directamente a servicio
        _programar_servicio_para_entidad(evento.entidad, servidor)
SINO
    # Encolar: ya sea porque PS ocupado o zona ocupada
    SI len(cola) < capacidad_cola ENTONCES
        servidor.cola.append(evento.entidad)
    SINO
        entidades_desviadas++
```

**Evento: INGRESO_PS**

```
ALGORITMO: _procesar_ingreso_ps(evento)

servidor.zona_seguridad_ocupada ← FALSE  // Liberar candado
_programar_servicio_para_entidad(evento.entidad, servidor)
```

**Evento: FIN_SERVICIO (simplificado)**

```
SI cola no vacía ENTONCES
    siguiente ← _elegir_siguiente_entidad(servidor)
    delta_transito ← generador_TRANSITO()
    SI delta_transito > 0 ENTONCES
        servidor.zona_seguridad_ocupada ← TRUE
        // Programar INGRESO_PS tras tránsito
    SINO
        // Tránsito instantáneo
        _programar_servicio_para_entidad(siguiente, servidor)
SINO
    servidor.estado ← LIBRE
```

#### 2.4.4 Validación: Invariantes del Sistema

**Invariante 1**: Nunca dos entidades simultáneas en servicio.

```
∀ t: |{entidad | t ∈ [t_inicio_servicio, t_fin_servicio]}| ≤ 1
```

**Verificación**: 
- INGRESO_PS solo ocurre si `servidor.estado == LIBRE`
- FIN_SERVICIO cambia estado a LIBRE ANTES de permitir nuevo INGRESO_PS
- ✓ Garantizado

**Invariante 2**: Zona_seguridad_ocupada ↔ Existe evento INGRESO_PS programado.

```
servidor.zona_seguridad_ocupada == ∃ evento ∈ FEL | evento.tipo == INGRESO_PS
```

**Verificación**:
- `zona_seguridad_ocupada ← TRUE` solo en LLEGADA y FIN_SERVICIO, simultáneamente con `programar_evento(INGRESO_PS)`
- `zona_seguridad_ocupada ← FALSE` solo en INGRESO_PS, cuando ese evento ocurre
- ✓ Garantizado

#### 2.4.5 Impacto en Métricas

**Ejemplo numérico**:

```
LLEGADA t=100: e1 → tránsito 5 seg
  servidor.zona_seguridad_ocupada = TRUE
  Programado: INGRESO_PS t=105

LLEGADA t=102: e2 → PS LIBRE pero zona OCUPADA → Encolar
  servidor.cola = [e2]

t=105: INGRESO_PS(e1)
  zona_seguridad_ocupada = FALSE
  Inicio servicio e1 (fin en t=145)

t=110: LLEGADA e3 → PS OCUPADO, zona LIBRE → Encolar [e2, e3]

t=145: FIN_SERVICIO(e1)
  Siguiente: e2 (primera en cola)
  Tránsito 5 seg → INGRESO_PS t=150
  Servicio e2 (fin en t=180)

Resultado sin zona_seguridad:
  e1: esperaría a fin de tránsito + servicio
  e2: atendida en t=145 (sin tránsito explícito)
  
Resultado CON zona_seguridad:
  e1: tránsito 5 seg + servicio 40 seg = llegada efectiva t=105
  e2: espera desde t=102 hasta t=150 (tránsito) = 48 seg de espera observada
  
Diferencia: Trazabilidad exacta del tránsito.
```

---

## 3. GUÍA DE CONFIGURACIÓN Y USO

### 3.1 Interfaz Web: Estructura del Formulario

#### 3.1.1 Parámetros Generales (Horizonte de Simulación)

**Campo**: `t_max` (segundos o formato HH:MM:SS)

```json
{
  "t_max": 3600  // Simular 1 hora (3600 segundos)
}
```

Alternativamente:
```json
{
  "t_max": "01:00:00"  // Notación con formato temporal
}
```

**Función `parse_time()`**:

```python
def parse_time(time_value):
    """Convierte HH:MM:SS o segundos numéricos a segundos."""
    if isinstance(time_value, (int, float)):
        return float(time_value)
    
    parts = str(time_value).strip().split(":")
    horas, minutos, segundos = parts
    return int(horas) * 3600 + int(minutos) * 60 + float(segundos)
```

#### 3.1.2 Vector Inicial V(0): Estado del Sistema

**Campo**: `v0` (object)

```json
{
  "v0": {
    "reloj_inicial": "08:00:00",          // Hora de inicio de simulación
    "ps": "LIBRE",                         // Estado inicial del PS
    "q": 5,                                // Entidades en cola inicial
    "espera_previa": 120,                  // Segundos que llevan esperando
    "capacidad_cola": 10,                  // Max. entidades en espera (0=desvío inmediato)
    "primera_llegada": "08:01:00",        // Instante de primer arribo
    "llegadas_cola_inicial": [
      "08:00:05",                          // Entidad 1 llegó a las 08:00:05
      "08:00:15"                           // Entidad 2 llegó a las 08:00:15
    ]
  }
}
```

**Interpretación**:

- Si no se especifica `q`, pero sí `llegadas_cola_inicial`, la cola se carga con esas entidades.
- Si se especifica `q` pero no `llegadas_cola_inicial`, se crean `q` entidades ficticias con `tiempo_llegada = reloj_inicial - espera_previa`.
- `ps = "OCUPADO"` requiere `primer_fin_servicio` para saber cuándo termina la atencion en curso.

#### 3.1.3 Configuración de Procesos Temporales

**Estructura general**:

```json
{
  "tiempos": {
    "LLEGADA": {
      "tipo": "uniforme",
      "min": 20,
      "max": 40
    },
    "SERVICIO": {
      "tipo": "constante",
      "valor": 30
    },
    "TOLERANCIA": {
      "tipo": "lista",
      "lista": [100, 150, 120, 200]
    }
  }
}
```

**Tres tipos de distribuciones**:

| Tipo | Parámetros | Descripción | Ejemplo |
|------|-----------|-------------|---------|
| **constante** | `valor` | Mismo valor siempre | `"valor": 50` |
| **uniforme** | `min`, `max` | Aleatorio entre dos límites | `"min": 20, "max": 40` |
| **lista** | `lista` (array) | Valores predefinidos secuencial | `"lista": [10, 20, 30]` |

**Procesos configurables** (14 categorías):

| Categoría | Significado | Usado en |
|-----------|-----------|----------|
| **LLEGADA** | Intervalo entre arribos | Evento LLEGADA → próxima LLEGADA |
| **LLEGADA_A** | Intervalo entre llegadas clase A | Llegadas con prioridad 1 |
| **LLEGADA_B** | Intervalo entre llegadas clase B | Llegadas con prioridad 2 |
| **SERVICIO** | Duración de atención | FIN_SERVICIO |
| **SERVICIO_1** | Fase 1 (multifase) | Entidades en etapa 0 |
| **SERVICIO_2** | Fase 2 (multifase) | Entidades en etapa 1 |
| **SERVICIO_3** | Fase 3 (multifase) | Entidades en etapa 2 |
| **TOLERANCIA** | Paciencia límite en cola | ABANDONO |
| **TRANSITO** | Tiempo zona de seguridad | INGRESO_PS |
| **TRABAJO** | Tiempo trabajando entre descansos | INICIA_DESCANSO |
| **DESCANSO** | Duración del descanso | FIN_DESCANSO |

### 3.2 Uso Práctico: Caso Guía 2026

#### 3.2.1 Guía 2026 - Problema 2: Descansos Preemptivos

**Enunciado resumido**: Un carpintero atiende clientes (SERVICIO variable), toma descansos periódicos, y debe reanudar exactamente donde interrumpió.

**Configuración**:

```json
{
  "t_max": "05:00:00",
  "v0": {
    "reloj_inicial": "08:00:00",
    "ps": "LIBRE",
    "q": 2,
    "espera_previa": 300,
    "capacidad_cola": 999,
    "primera_llegada": "08:00:30"
  },
  "tiempos": {
    "LLEGADA": {
      "tipo": "uniforme",
      "min": 450,
      "max": 600
    },
    "SERVICIO": {
      "tipo": "uniforme",
      "min": 1200,
      "max": 1800
    },
    "TRABAJO": {
      "tipo": "constante",
      "valor": 3600
    },
    "DESCANSO": {
      "tipo": "constante",
      "valor": 600
    },
    "TRANSITO": {
      "tipo": "constante",
      "valor": 0
    },
    "TOLERANCIA": {
      "tipo": "constante",
      "valor": 999999
    }
  }
}
```

**Interpretación**:
- Clientes llegan cada 7.5-10 minutos (450-600 seg).
- Servicio dura 20-30 minutos (1200-1800 seg).
- Carpintero trabaja 1 hora, descansa 10 minutos.
- Sin tránsito (instantáneo).
- Clientes muy pacientes (tolerancia ≈ infinito).

**Indicadores observables en matriz_estado**:

```
Reloj | Evento | Estado | Zona | Cola | Procesados | Abandonos
-------|--------|--------|------|------|------------|----------
08:00  | ESTADO INICIAL | LIBRE | NO | 2 | 0 | 0
08:00:30 | LLEGADA | OCUPADO | NO | 2 | 0 | 0
08:25:00 | INICIA_DESCANSO | DESCANSANDO | NO | 2 | 0 | 0
         (Servidor pausó el cliente; tiempo_servicio_restante = ~800 seg)
08:35:00 | FIN_DESCANSO | OCUPADO | NO | 2 | 0 | 0
         (Reanudación: FIN_SERVICIO programado en ~800 seg más)
09:29:00 | FIN_SERVICIO | LIBRE | NO | 1 | 1 | 0
         (Cliente procesado; siguiente cliente pasa a servicio)
```

#### 3.2.2 Guía 2026 - Problema 3: Desvío sin Espera

**Enunciado**: Clientes que llegan pero no pueden entrar al servicio inmediatamente se desvían (ej., tienda llena, atención no disponible).

**Configuración clave**:

```json
{
  "v0": {
    "capacidad_cola": 0
  },
  "tiempos": {
    "LLEGADA": {"tipo": "uniforme", "min": 30, "max": 60},
    "SERVICIO": {"tipo": "uniforme", "min": 40, "max": 80}
  }
}
```

**Comportamiento resultante**:

Con `capacidad_cola = 0`:

```
t=30: LLEGADA(e1) → PS LIBRE, cola VACÍA, zona LIBRE
      → Tránsito instantáneo → SERVICIO (fin t=80)

t=50: LLEGADA(e2) → PS OCUPADO
      → len(cola) >= capacidad_cola (0 >= 0) → DESVÍO
      → entidades_desviadas++ ✓

t=60: LLEGADA(e3) → PS OCUPADO → DESVÍO
      → entidades_desviadas++

t=80: FIN_SERVICIO(e1) → Cola VACÍA → PS LIBRE
```

**Salida observable**:

```json
{
  "summary": {
    "Piezas Terminadas": 1,
    "Piezas Desviadas (por cola llena)": 2,
    "Piezas Perdidas (por tiempo)": 0
  }
}
```

#### 3.2.3 Guía 2026 - Problema 4: Servicios Secuenciales

**Escenario**: El carpintero debe realizar 3 fases de trabajo (medición, fabricación, montaje). Cada fase es una etapa de servicio.

**Configuración**:

```json
{
  "tiempos": {
    "SERVICIO_1": {
      "tipo": "uniforme",
      "min": 300,
      "max": 600
    },
    "SERVICIO_2": {
      "tipo": "uniforme",
      "min": 600,
      "max": 1200
    },
    "SERVICIO_3": {
      "tipo": "uniforme",
      "min": 300,
      "max": 600
    }
  }
}
```

**Flujo en motor**:

```
LLEGADA(e1) → INGRESO_PS → SERVICIO_1 (fin t=450)

t=450: FIN_SERVICIO(e1, fase=0)
       _registrar_fin_de_fase_o_proceso():
         ¿ existe SERVICIO_2 en fases_servicio? Sí
         → e1.etapa++ = 1
         → e1.prioridad = -1 (mayor prioridad que nuevas llegadas)
         → e1.reingresa a cola

t=460: LLEGADA(e2) → Encolar [e1 (etapa=1), e2 (etapa=0)]

t=480: FIN_SERVICIO anterior terminó
       _elegir_siguiente_entidad():
         e1.prioridad = -1 (mejor que e2.prioridad=99)
         → Atender e1(SERVICIO_2, fin t=900)

t=900: FIN_SERVICIO(e1, fase=1) → Reencolar [e1(etapa=2), e2]

t=920: FIN_SERVICIO anterior → Atender e1(SERVICIO_3, fin t=1120)

t=1120: FIN_SERVICIO(e1, fase=2) → ¿SERVICIO_4? No
        → entidades_procesadas++ ✓
        → Atender e2(SERVICIO_1)
```

**Salida en matriz_estado**:

```
Evento | Estado | Cola | Q_Fase1 | Q_Fase2 | Q_Fase3 | Procesados
--------|--------|------|---------|---------|---------|----------
FIN_SERVICIO | LIBRE | 2 | 1 | 0 | 0 | 0
FIN_SERVICIO | LIBRE | 2 | 0 | 1 | 0 | 0
FIN_SERVICIO | LIBRE | 2 | 0 | 0 | 1 | 0
FIN_SERVICIO | LIBRE | 1 | 1 | 0 | 0 | 1 (e1 completada)
```

#### 3.2.4 Guía 2026 - Problema 4: Prioridades

**Escenario**: Dos tipos de clientes (A: VIP, B: Estándar). VIP se atienden antes.

**Configuración**:

```json
{
  "tiempos": {
    "LLEGADA_A": {
      "tipo": "uniforme",
      "min": 600,
      "max": 900
    },
    "LLEGADA_B": {
      "tipo": "uniforme",
      "min": 300,
      "max": 450
    },
    "SERVICIO": {
      "tipo": "constante",
      "valor": 400
    }
  }
}
```

**Nota**: No especificamos LLEGADA; solo LLEGADA_A y LLEGADA_B.

**Flujo**:

```
t=10: LLEGADA_A(e_a1, prioridad=1) → SERVICIO(fin t=410)

t=50: LLEGADA_B(e_b1, prioridad=2) → Encolar [e_b1]
t=100: LLEGADA_B(e_b2, prioridad=2) → Encolar [e_b1, e_b2]
t=150: LLEGADA_A(e_a2, prioridad=1) → Encolar [e_b1, e_b2, e_a2]

t=410: FIN_SERVICIO(e_a1)
       _elegir_siguiente_entidad([e_b1(2), e_b2(2), e_a2(1)]):
         Busca mejor prioridad: e_a2 con prioridad=1
         → Atender e_a2 (aunque llegó después) ✓
       Cola: [e_b1, e_b2]

t=810: FIN_SERVICIO(e_a2)
       _elegir_siguiente_entidad([e_b1(2), e_b2(2)]):
         Busca mejor prioridad: e_b1 (ambas tienen prioridad=2; se selecciona primero en vector)
         → Atender e_b1 (FIFO entre iguales) ✓

Tiempo de espera:
  e_a1: 0 (atendido inmediatamente)
  e_b1: 360 seg (t=50 → t=410 llegó, pero esperó por e_a1)
  e_b2: 410 seg (t=100 → t=410 debería irse en ABANDONO pero fue atendida)
  e_a2: 260 seg (t=150 → t=410 esperó 260; pero fue atendida primero)
```

### 3.3 Punto de Entrada HTTP: Endpoint `/simulate`

#### 3.3.1 Estructura de la Solicitud (POST JSON)

```javascript
fetch("/simulate", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    "t_max": 7200,  // segundos
    "v0": {
      "reloj_inicial": "08:00:00",
      "ps": "LIBRE",
      "q": 10,
      "espera_previa": 600,
      "capacidad_cola": 50,
      "primera_llegada": "08:01:00"
    },
    "tiempos": {
      "LLEGADA": {
        "tipo": "uniforme",
        "min": 100,
        "max": 200
      },
      "SERVICIO": {
        "tipo": "uniforme",
        "min": 150,
        "max": 300
      },
      // ... otros procesos ...
    }
  })
});
```

#### 3.3.2 Estructura de la Respuesta (JSON)

```json
{
  "success": true,
  "columns": [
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
    "Desviadas"
  ],
  "rows": [
    {
      "Reloj": "08:00:00",
      "Evento": "ESTADO INICIAL",
      "Prox. Llegada": "08:01:00",
      "Prox. Fin Servicio": "",
      "Estado Servidor": "LIBRE",
      "Zona Segura": "NO",
      "Cola": 10,
      "Procesados": 0,
      "Abandonos": 0,
      "Desviadas": 0
    },
    {
      "Reloj": "08:01:00",
      "Evento": "LLEGADA",
      "Prox. Llegada": "08:01:45",
      "Prox. Fin Servicio": "08:02:35",
      "Estado Servidor": "OCUPADO",
      "Zona Segura": "NO",
      "Cola": 9,
      "Procesados": 0,
      "Abandonos": 0,
      "Desviadas": 0
    }
    // ... más filas ...
  ],
  "summary": {
    "Piezas Descartadas (por tiempo)": 5,
    "Piezas Desviadas (por cola llena)": 12,
    "Sillas Terminadas Totales": 283
  }
}
```

#### 3.3.3 Flujo de Ejecución en el Servidor

```
POST /simulate(payload)
    ↓
[1] parse_float(t_max) → 7200
[2] build_time_config(payload) → {LLEGADA: ..., SERVICIO: ..., ...}
[3] build_initial_vector(payload) → v0 normalizado
[4] MotorSimulacion.__init__(t_max, config_tiempos, v0)
    ├─ Cargar cola inicial
    ├─ Programar primera llegada
    ├─ Programar descansos iniciales (si V0.ps == DESCANSANDO)
    └─ _intentar_iniciar_servicio_desde_cola()
[5] schedule_initial_arrivals(motor) → Agendar LLEGADA_A, LLEGADA_B
[6] schedule_initial_rest(motor, v0) → Agendar primer INICIA_DESCANSO
[7] motor.iniciar() → Bucle principal con FEL
[8] Construir tabla de columnas dinámicas
[9] Ordenar rows según columns
[10] build_summary(motor) → Acumuladores finales
[11] return jsonify(resultado)
```

---

## 4. ANÁLISIS DEL VECTOR DE ESTADOS

### 4.1 Importancia Académica de la Matriz de Estados

#### 4.1.1 Definición

El **vector de estados** es una **fila de Variables de Estado del Sistema (VSS)** capturada **inmediatamente después** de que ocurre cada evento. La **matriz de estados** es la acumulación histórica de tales vectores, mostrada como tabla en la UI.

```
Vector de Estados V(t):
  V(t) = { reloj, evento, estado_PS, cola, procesadas, ... }
  
Matriz de Estados M:
  M = [ V(t₀), V(t₁), V(t₂), ..., V(tₙ) ]
     = traza completa de la simulación
```

#### 4.1.2 Rol en Validación

| Aspecto | Uso |
|--------|-----|
| **Correctitud lógica** | Verificar transiciones de estado son válidas (ej., PS no "salta" de LIBRE a DESCANSANDO sin OCUPADO) |
| **Debugging** | Identificar en qué evento ocurrió un error o comportamiento inesperado |
| **Calibración** | Comparar resultados de simulación con datos históricos reales |
| **Análisis de cuellos de botella** | Detectar períodos de cola congestionada |
| **Auditoría** | Reproducción determinística con lista de tiempos |

#### 4.1.3 Variables de Estado Observable

```python
# En core_simulacion.py
STATE_COLUMNS = [
    "Reloj",                     # float → format_time() → "HH:MM:SS"
    "Evento",                     # str: tipo de evento procesado
    "Prox. Llegada",             # float → próximo evento LLEGADA
    "Prox. Fin Servicio",        # float → próximo FIN_SERVICIO
    "Hora comienzo descanso",    # float → próximo INICIA_DESCANSO
    "Hora comienzo trabajar",    # float → próximo FIN_DESCANSO
    "Hora abandono de cola",     # float → próximo ABANDONO
    "Estado Servidor",           # str: LIBRE|OCUPADO|DESCANSANDO
    "Zona Segura",              # str: SI|NO
    "Cola",                      # int: cantidad de entidades esperando
    "Procesados",               # int: acumulador de completadas
    "Abandonos",                # int: acumulador de perdidas por tiempo
    "Desviadas",                # int: acumulador de rechazadas por capacidad
]
```

### 4.2 Lectura e Interpretación de la Matriz

#### 4.2.1 Caso de Estudio: Simulación Simple

**Configuración**:
```json
{
  "t_max": 1200,
  "v0": {
    "reloj_inicial": "08:00:00",
    "ps": "LIBRE",
    "q": 0,
    "capacidad_cola": 3
  },
  "tiempos": {
    "LLEGADA": {"tipo": "constante", "valor": 200},
    "SERVICIO": {"tipo": "constante", "valor": 500},
    "TOLERANCIA": {"tipo": "constante", "valor": 400}
  }
}
```

**Ejecución esperada**:

```
t=0 (08:00): Reloj inicial, PS LIBRE, cola vacía
t=200 (08:03:20): LLEGADA e1 → Transito 0 → SERVICIO (fin 700)
t=400 (08:06:40): LLEGADA e2 → PS OCUPADO → Encolar [e2], abandono en 800
t=600 (08:10): LLEGADA e3 → PS OCUPADO → Encolar [e2, e3], abandono en 1000
t=700 (08:11:40): FIN_SERVICIO e1 → siguiente e2 → SERVICIO (fin 1200)
t=800 (08:13:20): ABANDONO e2 → En cola? NO (siendo atendida desde 700) → no efecto
t=1000 (08:16:40): ABANDONO e3 → En cola? SÍ → perdida; entidades_perdidas++
t=1200 (08:20): FIN_SERVICIO e2 → siguiente ??? 
                → ¿e3? NO (fue abandonada) → Cola vacía → PS LIBRE
```

**Matriz de estados**:

| Reloj | Evento | Prox.Llegada | Prox.Fin | Abandono | Est.PS | Cola | Procesados | Abandonos |
|-------|--------|-------------|---------|----------|--------|------|-----------|-----------|
| 08:00 | INICIAL | 08:03:20 | - | 08:13:20 | LIBRE | 0 | 0 | 0 |
| 08:03:20 | LLEGADA | 08:06:40 | 08:11:40 | 08:13:20 | OCUPADO | 0 | 0 | 0 |
| 08:06:40 | LLEGADA | 08:10:00 | 08:11:40 | 08:10:40* | OCUPADO | 1 | 0 | 0 |
| 08:10:00 | LLEGADA | 08:13:20 | 08:11:40 | 08:10:00* | OCUPADO | 2 | 0 | 0 |
| 08:11:40 | FIN_SERVICIO | 08:13:20 | 08:16:40 | 08:10:40* | OCUPADO | 1 | 0 | 0 |
| 08:13:20 | ABANDONO | 08:13:20 | 08:16:40 | 08:16:40 | OCUPADO | 1 | 0 | 0 |
| 08:16:40 | FIN_SERVICIO | 08:20:00 | - | 08:20:00* | LIBRE | 0 | 1 | 1 |
| 08:20:00 | LLEGADA | 08:23:20 | 08:28:20 | - | OCUPADO | 0 | 1 | 1 |

*Abandonos ficticios (programa pero no efecto si entidad no está)

#### 4.2.2 Indicadores de Inestabilidad

**Síntoma 1: Cola crece monótonamente**

```
Cola | Evento
-----|--------
0    | LLEGADA
1    | LLEGADA
2    | LLEGADA
3    | LLEGADA
3    | LLEGADA (desvío porque capacidad = 3)
3    | LLEGADA (desvío)
...
```

**Interpretación**: Tasa de llegada > tasa de servicio promedio. Sistema no alcanza estabilidad.

**Acción**: Aumentar `SERVICIO` o disminuir `LLEGADA`.

**Síntoma 2: Abandonos frecuentes**

```
Abandonos | Cola | Evento
----------|------|--------
0         | 5    | LLEGADA
1         | 4    | ABANDONO
2         | 3    | ABANDONO
5         | 0    | ABANDONO
...
```

**Interpretación**: `TOLERANCIA` muy pequeña respecto a `SERVICIO + tiempo_espera_promedio`.

**Acción**: Aumentar `TOLERANCIA` o mejorar eficiencia de servicio.

**Síntoma 3: Zona_Segura = SI persistente**

```
Zona.Segura | Evento | Reloj_Actual → Reloj_Sig
------------|--------|------------------------
NO         | LLEGADA | 08:00:00 → 08:00:10
SI         | INGRESO_PS | 08:00:10 → 08:10:00 (tiempo TRANSITO enorme!)
SI         | LLEGADA | 08:10:00 → 08:10:05
SI         | LLEGADA | 08:10:05 → 08:10:10
NO         | FIN_SERVICIO | 08:10:10 → ...
```

**Interpretación**: `TRANSITO` es demasiado largo, bloqueando la cola.

**Acción**: Revisar `TRANSITO`; considerar parallelismo o reducción.

### 4.3 Exportación y Análisis Posterior

#### 4.3.1 Formato de Salida

La matriz se devuelve como **JSON array of objects**:

```json
{
  "rows": [
    { "Reloj": "08:00:00", "Evento": "INICIAL", ... },
    { "Reloj": "08:00:10", "Evento": "LLEGADA", ... }
  ],
  "columns": ["Reloj", "Evento", ...]
}
```

#### 4.3.2 Conversión a DataFrame (pandas)

```python
import pandas as pd
import requests

respuesta = requests.post("http://localhost:5000/simulate", json=payload)
datos = respuesta.json()

df = pd.DataFrame(datos["rows"])
df.to_csv("simulacion.csv", index=False)
df.to_excel("simulacion.xlsx", index=False)
```

#### 4.3.3 Análisis Gráfico

```python
import matplotlib.pyplot as plt

# Convertir Reloj a datetime
df["Reloj_num"] = df["Reloj"].apply(lambda x: int(x.split(":")[0]) * 3600 + int(x.split(":")[1]) * 60 + int(x.split(":")[2]))

fig, ax = plt.subplots(2, 2, figsize=(12, 8))

# Gráfica 1: Evolución de la cola
ax[0, 0].plot(df["Reloj_num"], df["Cola"], label="Longitud Cola")
ax[0, 0].set_xlabel("Tiempo (segundos)")
ax[0, 0].set_ylabel("Entidades Esperando")
ax[0, 0].legend()
ax[0, 0].grid()

# Gráfica 2: Acumuladores
ax[0, 1].plot(df["Reloj_num"], df["Procesados"], label="Procesadas")
ax[0, 1].plot(df["Reloj_num"], df["Abandonos"], label="Abandonos")
ax[0, 1].plot(df["Reloj_num"], df["Desviadas"], label="Desviadas")
ax[0, 1].set_xlabel("Tiempo (segundos)")
ax[0, 1].set_ylabel("Cantidad")
ax[0, 1].legend()
ax[0, 1].grid()

# Gráfica 3: Distribución de estados
estados = df["Estado Servidor"].value_counts()
ax[1, 0].bar(estados.index, estados.values)
ax[1, 0].set_ylabel("Frecuencia (eventos)")
ax[1, 0].set_title("Distribución de Estados del PS")

# Gráfica 4: Eventos
eventos = df["Evento"].value_counts().head(10)
ax[1, 1].barh(eventos.index, eventos.values)
ax[1, 1].set_xlabel("Frecuencia")
ax[1, 1].set_title("Top 10 Eventos")

plt.tight_layout()
plt.savefig("analisis_simulacion.png")
plt.show()
```

### 4.4 Auditoría y Reproducibilidad

#### 4.4.1 Simulación Determinística

Para reproducir exactamente una corrida, use `tipo: "lista"`:

```json
{
  "tiempos": {
    "LLEGADA": {
      "tipo": "lista",
      "lista": [100, 150, 120, 200, 180]
    },
    "SERVICIO": {
      "tipo": "lista",
      "lista": [200, 250, 220, 300, 280]
    }
  }
}
```

**Ventajas**:
- Resultado idéntico en cada ejecución.
- Útil para defensa de proyecto.
- Facilita debugging: si algo va mal, es reproducible.

#### 4.4.2 Validación Manual

```python
# Verificación en código
def validar_matriz(matriz):
    """Aplica invariantes sobre la matriz de estados."""
    
    for i, fila in enumerate(matriz):
        reloj = parse_time(fila["Reloj"])
        cola = int(fila["Cola"])
        procesados = int(fila["Procesados"])
        abandonos = int(fila["Abandonos"])
        desviadas = int(fila["Desviadas"])
        
        # Invariante 1: Las variables nunca disminuyen
        if i > 0:
            fila_anterior = matriz[i-1]
            assert procesados >= int(fila_anterior["Procesados"]), \
                f"Fila {i}: procesados disminuyó"
            assert abandonos >= int(fila_anterior["Abandonos"]), \
                f"Fila {i}: abandonos disminuyó"
            assert desviadas >= int(fila_anterior["Desviadas"]), \
                f"Fila {i}: desviadas disminuyó"
        
        # Invariante 2: Reloj es monótonamente creciente
        if i > 0:
            reloj_anterior = parse_time(fila_anterior["Reloj"])
            assert reloj >= reloj_anterior, \
                f"Fila {i}: reloj retrocedió"
        
        # Invariante 3: Cola no puede ser negativa
        assert cola >= 0, f"Fila {i}: cola negativa"
    
    return True
```

---

## CONCLUSIÓN

Este **Motor de Simulación de Eventos Discretos** demuestra:

1. **Arquitectura data-driven**: Desacoplamiento mediante FEL, escalabilidad O(E log E).
2. **Validación de problemas académicos**: Preemción, abandonos, prioridades, zona de seguridad.
3. **Configuración flexible**: Soporta procesos constantes, uniformes y empíricos.
4. **Auditoría completa**: Matriz de estados como herramienta de análisis y validación.
5. **Educación moderna**: Enseña patrones event-driven, programación defensiva, análisis algorítmico.

El sistema está listo para ser utilizado en Guías 2025-2026 de la cátedra de Simulación de Sistemas.

---

**Versión**: 1.0  
**Fecha de elaboración**: Mayo 2026  
**Autor/Institución**: Documentación Técnica - Cátedra Simulación de Sistemas
