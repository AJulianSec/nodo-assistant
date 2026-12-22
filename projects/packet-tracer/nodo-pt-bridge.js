var nodoBridgeView = null;
var nodoSaveContext = null;
// Equipos que creó el puente para el último laboratorio (ya guardado en su .pkt).
var nodoLastBuilt = [];

// Deja el área de trabajo vacía sin diálogos de "¿guardar cambios?": quita solo lo
// que creó Nodo. Si hay algo más, es trabajo del usuario y no se toca.
function nodoClearPreviousLab(workspace, network) {
    for (var index = nodoLastBuilt.length - 1; index >= 0; index -= 1) {
        if (network.getDevice(nodoLastBuilt[index])) {
            workspace.removeDevice(nodoLastBuilt[index]);
        }
    }
    nodoLastBuilt = [];
    if (network.getDeviceCount() !== 0) {
        throw new Error("El archivo abierto en Packet Tracer tiene equipos que no creó Nodo. " +
            "Abre un archivo nuevo (Archivo > Nuevo) y Nodo seguirá solo con los siguientes laboratorios.");
    }
}

function nodoReport(webViewId, result) {
    try {
        var view = webViewManager.getWebView(webViewId);
        if (!view) {
            dprint("NODO_BRIDGE_ERROR=Packet Tracer web view is no longer available.");
            return;
        }
        view.evaluateJavaScriptAsync(
            "window.nodoJobComplete(" + JSON.stringify(result) + ");"
        );
    } catch (error) {
        dprint("NODO_BRIDGE_CALLBACK_ERROR=" + String(error));
    }
}

function nodoSaveDone(src, args) {
    if (!nodoSaveContext) {
        return;
    }
    var context = nodoSaveContext;
    nodoSaveContext = null;
    var notes = nodoRejected.length ?
        "Creado. Packet Tracer no aceptó " + nodoRejected.length + " línea(s): " +
        nodoRejected.slice(0, 15).join(" | ") : "";
    nodoReport(context.webViewId, {
        id: context.job.id,
        status: args.success ? "succeeded" : "failed",
        error: args.success ? notes : "Packet Tracer notificó un error al guardar el archivo."
    });
    dprint("NODO_BRIDGE_SAVE=" + (args.success ? "ok" : "failed") +
        " path=" + context.job.output_path);
}

function nodoCanonicalInterface(name) {
    return String(name)
        .replace(/^gi(?=\d)/i, "GigabitEthernet")
        .replace(/^fa(?=\d)/i, "FastEthernet")
        .replace(/^eth(?=\d)/i, "Ethernet")
        .replace(/^se(?=\d)/i, "Serial");
}

function nodoAvailableModel(deviceFactory, type, requested, role) {
    var aliases = [String(requested || "").replace(/^ISR/i, "")];
    if (role === "router") {
        aliases.push("4331", "2911");
    } else if (role === "switch") {
        aliases.push("2960");
    } else if (role === "l3switch") {
        aliases.push("3650");
    } else if (role === "pc") {
        aliases.push("PC-PT");
    } else if (role === "server") {
        aliases.push("Server-PT");
    }

    var available = [];
    var count = deviceFactory.getAvailableDeviceForTypeCount(type);
    for (var index = 0; index < count; index += 1) {
        available.push(deviceFactory.getAvailableDeviceForTypeAt(type, index).getModel());
    }
    for (var aliasIndex = 0; aliasIndex < aliases.length; aliasIndex += 1) {
        for (var modelIndex = 0; modelIndex < available.length; modelIndex += 1) {
            var availableName = String(available[modelIndex]).replace(/^ISR/i, "").toLowerCase();
            var wantedName = aliases[aliasIndex].toLowerCase();
            if (availableName === wantedName ||
                availableName.indexOf(wantedName + "-") === 0) {
                return available[modelIndex];
            }
        }
    }
    throw new Error("Packet Tracer no tiene un modelo disponible para " +
        role + " (" + (requested || "sin modelo") + ").");
}

function nodoDeviceType(role) {
    var types = {
        router: 0,
        switch: 1,
        pc: 8,
        server: 9,
        l3switch: 17
    };
    if (types[role] === undefined) {
        throw new Error("Rol de dispositivo no compatible: " + role);
    }
    return types[role];
}

function nodoFindPort(device, requestedName) {
    var wanted = nodoCanonicalInterface(requestedName).toLowerCase();
    var ports = device.getPorts();
    for (var index = 0; index < ports.length; index += 1) {
        if (nodoCanonicalInterface(ports[index]).toLowerCase() === wanted) {
            return ports[index];
        }
    }
    return null;
}

function nodoCheckCommand(device, command, mode) {
    var result = device.enterCommand(command, mode || "");
    if (!result || result[0] !== 0) {
        throw new Error("Packet Tracer rechazó el comando \"" + command +
            "\" en " + device.getName() + ".");
    }
}

// Comandos que Packet Tracer no acepta: se anotan y se sigue con el resto, para que un
// laboratorio de 100 equipos no se pierda por una línea.
var nodoRejected = [];

function nodoTryCommand(device, command, mode) {
    try {
        nodoCheckCommand(device, command, mode);
    } catch (error) {
        nodoRejected.push(device.getName() + ": " + command);
    }
}

function nodoCall(target, names, args) {
    for (var index = 0; index < names.length; index += 1) {
        if (target && typeof target[names[index]] === "function") {
            target[names[index]].apply(target, args);
            return true;
        }
    }
    return false;
}

function nodoPrefixMask(prefix) {
    var bits = parseInt(prefix, 10);
    var parts = [];
    for (var octet = 0; octet < 4; octet += 1) {
        var take = Math.max(0, Math.min(8, bits - octet * 8));
        parts.push(256 - Math.pow(2, 8 - take));
    }
    return parts.join(".");
}

// IP y puerta de enlace de PCs y servidores (la API varía entre versiones: se prueba lo disponible).
function nodoConfigureHosts(lab, devices, roles) {
    var entries = lab.addressing || [];
    for (var index = 0; index < entries.length; index += 1) {
        var entry = entries[index];
        if (!entry.ipv4 || (roles[entry.device] !== "pc" && roles[entry.device] !== "server")) {
            continue;
        }
        var device = devices[entry.device];
        var parts = String(entry.ipv4).split("/");
        var port = device && typeof device.getPort === "function" ?
            device.getPort(nodoCanonicalInterface(entry.interface || "FastEthernet0")) : null;
        var ipDone = nodoCall(port, ["setIpSubnetMask"], [parts[0], nodoPrefixMask(parts[1] || "24")]);
        var gwDone = !entry.gateway || nodoCall(device, ["setDefaultGateway", "setGateway"], [entry.gateway]) ||
            nodoCall(port, ["setDefaultGateway", "setGateway"], [entry.gateway]);
        if (!ipDone || !gwDone) {
            nodoRejected.push(entry.device + ": IP " + entry.ipv4 + " (configúrala en Desktop > IP Configuration)");
        }
    }
}

function nodoApplyInitialConfigs(lab, devices) {
    var configs = lab.initial_configs || [];
    for (var configIndex = 0; configIndex < configs.length; configIndex += 1) {
        var config = configs[configIndex];
        var device = devices[config.device];
        if (!device) {
            throw new Error("La configuración inicial hace referencia al equipo inexistente " +
                config.device + ".");
        }
        if (typeof device.enterCommand !== "function") {
            throw new Error("El equipo " + config.device +
                " no admite configuración IOS desde el módulo.");
        }
        nodoCheckCommand(device, "enable", "user");
        nodoCheckCommand(device, "configure terminal", "enable");
        var lines = String(config.config || "").split(/\r?\n/);
        for (var lineIndex = 0; lineIndex < lines.length; lineIndex += 1) {
            var line = lines[lineIndex].trim();
            if (line) {
                nodoTryCommand(device, line, "");
            }
        }
        nodoTryCommand(device, "end", "");
    }
}

function nodoRollback(workspace, createdNames) {
    for (var index = createdNames.length - 1; index >= 0; index -= 1) {
        workspace.removeDevice(createdNames[index]);
    }
}

function buildLab(jobJson, webViewId) {
    var job;
    var createdNames = [];
    var workspace = null;

    try {
        job = JSON.parse(jobJson);
        var lab = job.lab;
        if (!lab || lab.platform !== "packet_tracer" ||
            !Array.isArray(lab.devices) || !lab.devices.length ||
            !Array.isArray(lab.links)) {
            throw new Error("El trabajo no contiene una topología Packet Tracer válida.");
        }

        var appWindow = ipc.appWindow();
        if (!appWindow.isLogicalMode()) {
            throw new Error("Cambia Packet Tracer a Logical Mode antes de generar el laboratorio.");
        }
        workspace = appWindow.getActiveWorkspace().getLogicalWorkspace();
        var network = ipc.network();
        nodoClearPreviousLab(workspace, network);
        var deviceFactory = ipc.hardwareFactory().devices();
        var planned = {};

        for (var deviceIndex = 0; deviceIndex < lab.devices.length; deviceIndex += 1) {
            var spec = lab.devices[deviceIndex];
            if (!spec.name || planned[spec.name] || network.getDevice(spec.name)) {
                throw new Error("El nombre de equipo está vacío o ya existe en Packet Tracer: " +
                    (spec.name || "(vacío)") + ".");
            }
            planned[spec.name] = {
                spec: spec,
                type: nodoDeviceType(spec.role),
                model: nodoAvailableModel(
                    deviceFactory,
                    nodoDeviceType(spec.role),
                    spec.model,
                    spec.role
                )
            };
        }

        var startX = 120;
        var positions = job.positions || {};
        nodoRejected = [];
        for (var addIndex = 0; addIndex < lab.devices.length; addIndex += 1) {
            var item = planned[lab.devices[addIndex].name];
            var placed = positions[item.spec.name];
            var x = placed ? placed[0] : startX + (addIndex % 3) * 220;
            var y = placed ? placed[1] : 160 + Math.floor(addIndex / 3) * 180;
            var createdName = workspace.addDevice(item.type, item.model, x, y);
            if (!createdName) {
                throw new Error("Packet Tracer no pudo crear el equipo " + item.spec.name +
                    " (" + item.model + ").");
            }
            createdNames.push(createdName);
            var device = network.getDevice(createdName);
            if (!device) {
                throw new Error("Packet Tracer creó " + createdName +
                    " pero no permitió recuperarlo por la API.");
            }
            device.setName(item.spec.name);
            item.device = network.getDevice(item.spec.name);
            if (!item.device) {
                throw new Error("No se pudo asignar el nombre " + item.spec.name + ".");
            }
            createdNames[createdNames.length - 1] = item.spec.name;
        }

        for (var linkIndex = 0; linkIndex < lab.links.length; linkIndex += 1) {
            var link = lab.links[linkIndex];
            var left = planned[link.a];
            var right = planned[link.b];
            if (!left || !right) {
                throw new Error("Un enlace hace referencia a un equipo inexistente.");
            }
            var leftPort = nodoFindPort(left.device, link.a_if);
            var rightPort = nodoFindPort(right.device, link.b_if);
            if (!leftPort || !rightPort) {
                throw new Error("La interfaz del enlace " + link.a + ":" + link.a_if +
                    " — " + link.b + ":" + link.b_if +
                    " no existe en el modelo elegido.");
            }
            if (!/^(GigabitEthernet|FastEthernet|Ethernet)/i.test(leftPort) ||
                !/^(GigabitEthernet|FastEthernet|Ethernet)/i.test(rightPort)) {
                throw new Error("El módulo solo crea enlaces Ethernet directos; enlace no compatible: " +
                    link.a + ":" + leftPort + " — " + link.b + ":" + rightPort + ".");
            }
            if (!workspace.createLink(link.a, leftPort, link.b, rightPort, 8100)) {
                throw new Error("Packet Tracer rechazó el enlace " + link.a + ":" + leftPort +
                    " — " + link.b + ":" + rightPort + ".");
            }
        }

        var devices = {};
        var roles = {};
        for (var mapIndex = 0; mapIndex < lab.devices.length; mapIndex += 1) {
            var name = lab.devices[mapIndex].name;
            devices[name] = planned[name].device;
            roles[name] = lab.devices[mapIndex].role;
        }
        nodoApplyInitialConfigs(lab, devices);
        nodoConfigureHosts(lab, devices, roles);

        nodoLastBuilt = createdNames.slice();
        nodoSaveContext = {job: job, webViewId: webViewId};
        appWindow.registerEvent("fileSaveDone", null, nodoSaveDone);
        appWindow.fileSaveAsAsync(job.output_path);
        dprint("NODO_BRIDGE_SAVE_STARTED path=" + job.output_path);
    } catch (error) {
        if (workspace && createdNames.length) {
            nodoRollback(workspace, createdNames);
        }
        dprint("NODO_BRIDGE_ERROR=" + String(error));
        if (job && job.id) {
            nodoReport(webViewId, {
                id: job.id,
                status: "failed",
                error: String(error)
            });
        }
    }
}

// Corrección en directo: ejecuta los "show" del laboratorio en los equipos del archivo abierto
// (por la línea IPC del equipo, sin tocar la consola del alumno) y devuelve lo que imprimen.
function nodoShow(device, command) {
    var result = device.enterCommand(command, "enable");
    if (!result) {
        throw new Error("sin respuesta");
    }
    var output = result.length > 1 ? String(result[1] || "") : "";
    if (result[0] !== 0 && !output) {
        throw new Error("Packet Tracer rechazó \"" + command + "\" (código " + result[0] + ")");
    }
    return output;
}

function runChecks(checkJson, webViewId) {
    var check = null;
    var outputs = {};
    var errors = {};
    try {
        check = JSON.parse(checkJson);
        var network = ipc.network();
        var prepared = {};
        for (var index = 0; index < check.commands.length; index += 1) {
            var item = check.commands[index];
            var device = network.getDevice(item.device);
            if (!device) {
                errors[item.device] = "No está en el archivo abierto. Abre en Packet Tracer el .pkt de este laboratorio.";
                continue;
            }
            if (typeof device.enterCommand !== "function") {
                errors[item.device] = "Este equipo no admite comandos IOS desde el módulo.";
                continue;
            }
            try {
                if (!prepared[item.device]) {
                    try { device.enterCommand("terminal length 0", "enable"); } catch (ignored) { /* opcional */ }
                    prepared[item.device] = true;
                }
                outputs[item.key] = nodoShow(device, item.command);
            } catch (error) {
                errors[item.device] = String(error && error.message ? error.message : error);
            }
        }
    } catch (error) {
        errors["módulo"] = String(error);
    }
    try {
        var view = webViewManager.getWebView(webViewId);
        if (view && check) {
            view.evaluateJavaScriptAsync("window.nodoChecksComplete(" +
                JSON.stringify({id: check.id, outputs: outputs, errors: errors}) + ");");
        }
    } catch (callbackError) {
        dprint("NODO_BRIDGE_CHECK_CALLBACK_ERROR=" + String(callbackError));
    }
}

function main() {
    try {
        nodoBridgeView = webViewManager.createWebView(
            "Nodo — Generador Packet Tracer",
            "http://127.0.0.1:8000/api/labs/packet-tracer/bridge",
            520,
            220
        );
        if (!nodoBridgeView) {
            throw new Error("Packet Tracer no pudo abrir el puente web de Nodo.");
        }
        nodoBridgeView.show();
        dprint("NODO_BRIDGE_READY");
    } catch (error) {
        dprint("NODO_BRIDGE_START_ERROR=" + String(error));
    }
}
