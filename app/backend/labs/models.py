"""Estructura de un laboratorio.

Es la misma estructura que se exige al modelo (salida JSON con esquema),
así que se mantiene plana y con pocos campos para que un modelo local
pequeño la pueda rellenar sin perderse.
"""

from typing import Literal

from pydantic import BaseModel, Field

Platform = Literal["packet_tracer", "iol"]
Difficulty = Literal["basico", "intermedio", "avanzado"]
DeviceRole = Literal["router", "switch", "l3switch", "pc", "server"]

PLATFORM_LABELS = {
    "packet_tracer": "Cisco Packet Tracer",
    "iol": "Containerlab / CML (imágenes Cisco IOL)",
}


class Device(BaseModel):
    name: str = Field(description="Nombre corto sin espacios, p. ej. R1, SW1, PC1")
    role: DeviceRole
    model: str = Field(default="", description="Modelo de equipo, p. ej. ISR4331, 2960")


class Link(BaseModel):
    a: str
    a_if: str
    b: str
    b_if: str


class Vlan(BaseModel):
    id: int
    name: str


class Address(BaseModel):
    device: str
    interface: str
    ipv4: str | None = Field(default=None, description="Formato A.B.C.D/prefijo")
    ipv6: str | None = Field(default=None, description="Formato 2001:db8::1/64")
    gateway: str | None = None
    vlan: int | None = None


class Task(BaseModel):
    id: str
    title: str
    detail: str
    topic_id: str


class DeviceConfig(BaseModel):
    device: str
    config: str


class Check(BaseModel):
    id: str
    task_id: str
    device: str
    command: str = Field(description="Comando show/ping que verifica la tarea")
    expect: list[str] = Field(default_factory=list, description="Textos que deben aparecer en la salida")
    expect_absent: list[str] = Field(default_factory=list, description="Textos que NO deben aparecer")
    description: str = ""


class Fault(BaseModel):
    device: str
    description: str
    hint: str = ""


class Lab(BaseModel):
    title: str
    scenario: str
    topic_ids: list[str]
    difficulty: Difficulty
    platform: Platform
    objectives: list[str]
    devices: list[Device]
    links: list[Link]
    vlans: list[Vlan] = Field(default_factory=list)
    addressing: list[Address]
    tasks: list[Task]
    initial_configs: list[DeviceConfig] = Field(default_factory=list)
    solution_configs: list[DeviceConfig]
    checks: list[Check] = Field(default_factory=list)
    faults: list[Fault] = Field(default_factory=list)


class Issue(BaseModel):
    level: Literal["error", "warning"]
    where: str
    message: str


class GenerateRequest(BaseModel):
    prompt: str = Field(default="", max_length=4000)
    topic_ids: list[str] = Field(default_factory=list, max_length=4)
    difficulty: Difficulty | None = None
    platform: Platform | None = None
    troubleshooting: bool | None = Field(
        default=None,
        description="Si es True, la configuración inicial trae averías que hay que encontrar.",
    )
    notes: str = Field(default="", max_length=1000)
    scale: Literal["auto", "small", "large"] | None = Field(
        default=None,
        description="large: la IA diseña la intención y el código construye la red (infraestructuras grandes).",
    )


class PasteGradeRequest(BaseModel):
    outputs: dict[str, str] = Field(
        description="Clave 'DISPOSITIVO|comando', valor: salida pegada desde el equipo."
    )


class DeviceAccess(BaseModel):
    host: str
    port: int = Field(default=22, ge=1, le=65535)
    device_type: str = "cisco_ios"
    username: str = "admin"
    password: str = "admin"
    secret: str = ""


class LiveRequest(BaseModel):
    devices: dict[str, DeviceAccess]


class DeployRequest(LiveRequest):
    which: Literal["initial", "solution"] = "initial"
    confirm: bool = False


class ClabInspectRequest(BaseModel):
    inspect_json: str = Field(max_length=200_000)
    username: str = "admin"
    password: str = "admin"
