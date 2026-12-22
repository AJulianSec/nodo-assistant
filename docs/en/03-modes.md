🌐 [Español](../es/03-modos-de-uso.md) · **English** · 📍 Step 3 of 8 · [🏠 Index](README.md)

# 3. Modes (profiles)

Each profile is the same model with **different instructions** and its own start cards. Switching profile changes how it talks to you and what it asks of you.

<p align="center"><img src="../img/perfiles.png" alt="Profile welcome screens" width="100%"></p>

| Profile | Use it to… | Starter example (in Spanish in the app) |
|---|---|---|
| ◈ **General** | Any question: explanations, code, planning a project | "Explain a technical concept step by step" |
| ⌘ **CyberLab** | Networking, systems, hardening and incidents, with your CCNA notes | "Split 192.168.10.0/24 for 60, 28 and 12 hosts" |
| ✦ **Tutor** | Learn a topic gradually: it asks questions to check you understand | "I want to learn subnetting from scratch" |
| ⚠ **Casos reales** (*Real cases*) | Simulate an incident where **you** are the technician | "Start a phishing case" |
| ❖ **Entrevistas** (*Interviews*) | Practise a technical interview; feedback at the end | "Interview for a tier-1 SOC analyst" |
| ⌕ **Analizar logs** (*Analyse logs*) | Learn to read logs and alerts like a SOC analyst | "Give me an auth.log with a hidden attack" |

> **How does a profile work inside?** It is an instruction text (the *system prompt*) sent to the model before your message. They live in [`app/backend/assistant/profiles.py`](../../app/backend/assistant/profiles.py), and the interface cards in [`app/frontend/app/profiles.ts`](../../app/frontend/app/profiles.ts).

## Real examples

### Subnetting with tools (General / CyberLab)
The model **does not compute in its head**: it calls the `calcular_subred` tool and presents what the code returns. Note the **Subredes** (*Subnets*) and **Calculadora** (*Calculator*) tags above the answer.

<p align="center"><img src="../img/chat-subredes.png" alt="VLSM using the subnet tool" width="100%"></p>

### Reviewing an IOS configuration (CyberLab)
Paste a configuration and the **IOS validator** (code, not AI) finds the faults: here, an ACL that never blocks because `permit any` comes first, a clear-text password and Telnet on the VTY lines.

<p align="center"><img src="../img/validador-ios.png" alt="IOS validator reviewing a configuration" width="100%"></p>

### Tutor
It does not dump the whole lesson at once: first it finds out what you already know.

<p align="center"><img src="../img/chat-tutor.png" alt="The tutor starts with a diagnostic question" width="100%"></p>

### Real cases
Nodo plays the systems, the users and the boss. It does not tell you the cause: you have to investigate. Type **«terminar»** (*finish*) to get the report and your score.

<p align="center"><img src="../img/chat-casos.png" alt="Phishing case with stolen credentials" width="100%"></p>

### Analyse logs
Paste an `auth.log`, a Windows event or an alert: it explains every field, builds the timeline and gives a verdict.

<p align="center"><img src="../img/analisis-logs.png" alt="SSH brute-force analysis" width="100%"></p>

---

| ← [Previous: First look](02-first-look.md) | [🏠 Index](README.md) | [Next: Memory, documents and settings](04-memory-documents-settings.md) → |
|:---|:---:|---:|
