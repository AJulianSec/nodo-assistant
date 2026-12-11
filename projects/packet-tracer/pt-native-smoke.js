var adriaSmokePath = "";

function adriaSmokeSaved(src, args) {
    dprint("ADRIA_SMOKE_SAVE=" + (args.success ? "ok" : "failed") + " path=" + adriaSmokePath);
}

function main() {
    var appWindow = ipc.appWindow();
    var network = ipc.network();

    if (!appWindow.isLogicalMode()) {
        dprint("ADRIA_SMOKE_ERROR=Packet Tracer is not in Logical mode.");
        return;
    }

    if (network.getDeviceCount() !== 0) {
        dprint("ADRIA_SMOKE_ERROR=The Logical workspace is not empty; no changes made.");
        return;
    }

    var workspace = appWindow.getActiveWorkspace().getLogicalWorkspace();
    var routerName = workspace.addDevice(0, "2911", 420, 360);
    var pcName = workspace.addDevice(8, "PC-PT", 720, 360);
    if (!routerName || !pcName) {
        dprint("ADRIA_SMOKE_ERROR=Packet Tracer could not add the test devices.");
        return;
    }

    var router = network.getDevice(routerName);
    var pc = network.getDevice(pcName);
    if (!router || !pc) {
        dprint("ADRIA_SMOKE_ERROR=Packet Tracer could not retrieve the test devices.");
        return;
    }

    router.setName("ADRIA-R1");
    pc.setName("ADRIA-PC1");

    if (!workspace.createLink(
        "ADRIA-R1",
        "GigabitEthernet0/0",
        "ADRIA-PC1",
        "FastEthernet0",
        8100
    )) {
        dprint("ADRIA_SMOKE_ERROR=Packet Tracer could not create the test link.");
        return;
    }

    router.enterCommand("enable", "user");
    router.enterCommand("configure terminal", "enable");
    router.enterCommand("hostname ADRIA-R1", "global");
    router.enterCommand("interface GigabitEthernet0/0", "global");
    router.enterCommand("ip address 192.0.2.1 255.255.255.0", "");
    router.enterCommand("no shutdown", "");
    router.enterCommand("end", "");

    adriaSmokePath =
        "D:\\ADRIA-AI\\projects\\packet-tracer\\adria-smoke-" +
        new Date().getTime() +
        ".pkt";
    appWindow.registerEvent("fileSaveDone", null, adriaSmokeSaved);
    appWindow.fileSaveAsAsync(adriaSmokePath);
    dprint("ADRIA_SMOKE_SAVE_STARTED path=" + adriaSmokePath);
}
