// Modos de PacketMentor en la interfaz. Las instrucciones de cada modo están en
// app/backend/assistant/profiles.py: los `id` deben coincidir (lo comprueba
// tests/test_profiles.py del backend).

export type ProfileId = "general" | "cyberlab" | "tutor" | "casos" | "entrevista" | "logs";

export type Starter = {
  icon: string;
  title: string;
  hint: string;
  /** Lo que se envía al pulsar la tarjeta. */
  prompt: string;
};

export type ProfileInfo = {
  id: ProfileId;
  name: string;
  icon: string;
  group: "asistente" | "aprender";
  /** Color del modo: tiñe la pantalla de bienvenida y el icono. */
  accent: string;
  eyebrow: string;
  title: string;
  description: string;
  /** Tres pasos cortos que explican cómo se usa el modo. */
  steps: string[];
  starters: Starter[];
};

export const PROFILES: ProfileInfo[] = [
  {
    id: "general",
    name: "General",
    icon: "◈",
    group: "asistente",
    accent: "#50e3cf",
    eyebrow: "TU ASISTENTE PERSONAL LOCAL",
    title: "¿En qué puedo ayudarte?",
    description: "Una IA que funciona en tu equipo. Tus conversaciones y tus modelos, bajo tu control.",
    steps: [],
    starters: [
      { icon: "⌘", title: "Aprender algo nuevo", hint: "Explicaciones técnicas claras", prompt: "Explícame un concepto técnico paso a paso." },
      { icon: "</>", title: "Desarrollar código", hint: "Programación y depuración", prompt: "Ayúdame a revisar y mejorar este código." },
      { icon: "⌕", title: "Analizar un problema", hint: "Ideas y posibles soluciones", prompt: "Ayúdame a analizar este problema y encontrar una solución." },
      { icon: "◫", title: "Crear un proyecto", hint: "Planificación y organización", prompt: "Ayúdame a organizar un proyecto desde cero." },
    ],
  },
  {
    id: "cyberlab",
    name: "CyberLab",
    icon: "⌘",
    group: "asistente",
    accent: "#50e3cf",
    eyebrow: "SISTEMAS · REDES · SEGURIDAD",
    title: "Tu laboratorio técnico",
    description: "Preguntas de administración, redes, hardening y respuesta a incidentes, con tus apuntes del CCNA a mano.",
    steps: [],
    starters: [
      { icon: "⌬", title: "Calcular subredes", hint: "VLSM paso a paso", prompt: "Divide 192.168.10.0/24 en subredes para 60, 28 y 12 hosts y explícame cada paso." },
      { icon: "⛨\uFE0E", title: "Bastionar un servidor", hint: "Checklist de hardening", prompt: "Dame una checklist de hardening para un Windows Server 2022 recién instalado, explicando el porqué de cada punto." },
      { icon: "⇄", title: "Configurar un switch", hint: "VLAN y seguridad", prompt: "¿Cómo configuro dos VLAN con trunk y port-security en un switch Cisco? Explícame cada comando." },
      { icon: "⚠\uFE0E", title: "Responder a un incidente", hint: "Primeros pasos", prompt: "Un equipo de la oficina parece infectado. ¿Cuáles son los primeros pasos que debo dar y por qué?" },
    ],
  },
  {
    id: "tutor",
    name: "Tutor",
    icon: "✦",
    group: "aprender",
    accent: "#f5b544",
    eyebrow: "APRENDE A TU RITMO",
    title: "Tu profesor particular",
    description: "Te explica un tema poco a poco y te hace preguntas para que lo entiendas de verdad, no solo lo leas.",
    steps: [
      "Elige un tema o escribe el tuyo",
      "Responde a sus preguntas: si fallas, te da una pista",
      "Al final, test de 5 preguntas y una chuleta",
    ],
    starters: [
      { icon: "⌬", title: "Subnetting desde cero", hint: "El tema que más cae", prompt: "Quiero aprender subnetting IPv4 desde cero." },
      { icon: "⇄", title: "OSPF", hint: "Cómo eligen ruta los routers", prompt: "Enséñame OSPF de una área para el CCNA." },
      { icon: "⛨\uFE0E", title: "Active Directory", hint: "Dominios, GPO y Kerberos", prompt: "Explícame Active Directory: dominios, unidades organizativas, GPO y Kerberos." },
      { icon: "✓", title: "Ponme a prueba", hint: "Test de repaso CCNA", prompt: "Hazme un test de repaso del CCNA, de una pregunta en una, sobre los temas que peor llevo." },
    ],
  },
  {
    id: "casos",
    name: "Casos reales",
    icon: "⚠\uFE0E",
    group: "aprender",
    accent: "#ff7a6b",
    eyebrow: "SIMULACIÓN DE INCIDENTES",
    title: "Tú eres el técnico",
    description: "Pasa algo en la empresa y tienes que resolverlo. PacketMentor hace de sistemas, usuarios, jefe y atacante. Nadie te dice la causa.",
    steps: [
      "Elige un incidente o deja que te sorprenda",
      "Escribe lo que harías: comandos, preguntas, decisiones",
      "Escribe «terminar» para recibir tu informe y tu nota",
    ],
    starters: [
      { icon: "?", title: "Sorpréndeme", hint: "Incidente al azar", prompt: "Empieza un caso al azar, nivel junior." },
      { icon: "@", title: "Phishing", hint: "Un usuario ha picado", prompt: "Empieza un caso de phishing con robo de credenciales de Microsoft 365." },
      { icon: "⊘", title: "Ransomware", hint: "Viernes, 18:00", prompt: "Empieza un caso de ransomware en el servidor de ficheros un viernes por la tarde." },
      { icon: "◎", title: "Cuenta comprometida", hint: "Algo raro en el dominio", prompt: "Empieza un caso de una cuenta de Active Directory comprometida, nivel intermedio." },
    ],
  },
  {
    id: "entrevista",
    name: "Entrevistas",
    icon: "❖",
    group: "aprender",
    accent: "#a78bfa",
    eyebrow: "PREPÁRATE PARA EL TRABAJO",
    title: "Entrevista de práctica",
    description: "Un entrevistador técnico te hace preguntas reales de una en una y al final te dice qué mejorar.",
    steps: [
      "Elige el puesto o pega una oferta de empleo",
      "Responde como en una entrevista de verdad",
      "Recibe tu informe con respuestas modelo",
    ],
    starters: [
      { icon: "☏\uFE0E", title: "Soporte / Helpdesk", hint: "Tu primer trabajo en IT", prompt: "Hazme una entrevista para técnico de soporte N1." },
      { icon: "▣", title: "Sysadmin junior", hint: "Windows, Linux y redes", prompt: "Hazme una entrevista para administrador de sistemas junior." },
      { icon: "⛨\uFE0E", title: "Analista SOC N1", hint: "Ciberseguridad defensiva", prompt: "Hazme una entrevista para analista SOC de nivel 1." },
      { icon: "⇄", title: "Técnico de redes", hint: "Con preguntas de CCNA", prompt: "Hazme una entrevista para técnico de redes junior con preguntas del CCNA." },
    ],
  },
  {
    id: "logs",
    name: "Analizar logs",
    icon: "⌕",
    group: "aprender",
    accent: "#60a5fa",
    eyebrow: "MODO ANALISTA SOC",
    title: "¿Qué ha pasado aquí?",
    description: "Pega un log, un evento de Windows o una alerta y PacketMentor te enseña a leerlo como un analista de seguridad.",
    steps: [
      "Pega el log, el evento o las cabeceras del correo",
      "Recibe el veredicto, la línea temporal y qué hacer",
      "¿Sin logs? Pide uno de práctica y busca tú lo raro",
    ],
    starters: [
      { icon: "◎", title: "Log de práctica", hint: "Encuentra lo sospechoso", prompt: "Dame un log de eventos de Windows de práctica con algo sospechoso escondido. No me digas qué es: déjame encontrarlo." },
      { icon: "$", title: "auth.log de Linux", hint: "¿Fuerza bruta SSH?", prompt: "Dame un auth.log de práctica de un servidor Linux con un ataque escondido para que lo analice yo." },
      { icon: "#", title: "IDs de evento clave", hint: "Los que hay que saberse", prompt: "Explícame los IDs de evento de Windows más importantes para un analista SOC, con ejemplos." },
      { icon: "@", title: "Cabeceras de correo", hint: "¿Es phishing?", prompt: "Enséñame a analizar las cabeceras de un correo para saber si es phishing, con un ejemplo de práctica." },
    ],
  },
];

export const PROFILE_BY_ID = Object.fromEntries(
  PROFILES.map((profile) => [profile.id, profile]),
) as Record<ProfileId, ProfileInfo>;

export function profileInfo(id: string): ProfileInfo {
  return PROFILE_BY_ID[id as ProfileId] ?? PROFILE_BY_ID.general;
}
