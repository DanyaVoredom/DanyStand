"use strict";
// Embedded Frida gadget script for the DanyStand custom Standoff 2 0.11.0 client.
// Shows a nickname/password dialog on first login, saves credentials after a
// successful authentication, and injects TokenCredential("nickname:password")
// into the game's normal credential-provider sign-in flow by replacing
// GoogleCredentialProvider.SignIn and triggering the game's Google button handler
// on the Unity main thread.

const LOG_PATH = "/data/data/com.danystand.standoff2/files/so2g.log";
const CRED_PATH =
  "/data/data/com.danystand.standoff2/files/danystand_credentials.txt";
const SERVER_HOST = "185.105.117.230";

// BEGIN VERSION_CFG
// Per-version values from analysis/dump-<version>/script.json and dump.cs.
// Replaced by the client build script; offsets are RVAs in libil2cpp.so.
const VERSION_CFG = {
  version: "0.11.0",
  ptrSize: 8,
  bots: true,
  tokenCtor: 0xed20dc,
  resultSuccess: 0xd081b8,
  providerBaseSignIn: 0xd07d64,
  providerCallback: 0xd07dfc,
  boltManagerInstance: 0xd0a01c,
  boltPlayerApiInstance: 0xec3d0c,
  accountClick: 0xd07820,
  unityFrameAddr: 0x1d5d6e0,
  boltUnityInit: 0x1d5c414,
  googleSignIn: 0xd09168,
  accountManagerOffset: 0x40,
  ticketOffset: 0xa8,
  ipOffset: 0x10,
  dnsOffset: 0x18,
};
// END VERSION_CFG

let logFd = null;
try {
  logFd = new File(LOG_PATH, "w");
  logFd.flush();
} catch (e) {
  logFd = null;
}

function log(msg) {
  try {
    console.log("[so2g] " + msg);
  } catch (e) {}
  try {
    if (logFd === null) return;
    logFd.write("[" + new Date().toISOString() + "] " + msg + "\n");
    logFd.flush();
  } catch (e) {}
}

function loadSavedToken() {
  try {
    const f = new File(CRED_PATH, "r");
    let text = "";
    try {
      text = String(f.readText()).trim();
    } catch (e) {
      text = "";
    }
    try {
      f.close();
    } catch (e) {}
    if (text && text.indexOf(":") > 0) {
      log("loaded saved credentials, nick length=" + text.split(":")[0].length);
      return text;
    }
  } catch (e) {
    log("no saved credentials yet");
  }
  return null;
}

function saveToken(token) {
  try {
    const f = new File(CRED_PATH, "w");
    f.write(token + "\n");
    f.flush();
    f.close();
    log("credentials saved");
    return true;
  } catch (e) {
    log("save credentials error: " + e);
    return false;
  }
}

const NATIVE = {
  ready: false,
  tokenCls: null,
  objectNew: null,
  stringNew: null,
  tokenCtor: null,
  resultSuccess: null,
  providerBaseSignIn: null,
  providerCallback: null,
  boltManagerInstance: null,
  boltPlayerApiInstance: null,
  accountClick: null,
  unityFrameAddr: null,
  base: null,
  frameHook: null,
  googleReplacement: null,
  getLastSignInReplacement: null,
};

const BOTS = {
  active: false,
  spawned: false,
  gameStartAt: 0,
  playerManager: null,
  lastController: null,
  spawnCtx: null,
  gameController: null,
  netPeer: null,
  clsPhotonPlayer: null,
  clsPlayerInputs: null,
  clsAimControlCmd: null,
  hooksInstalled: false,
  bots: [],
  nextFakeId: 31001,
  logCount: 0,
};

function botsLog(msg) {
  if (BOTS.logCount < 200) {
    BOTS.logCount++;
    log("[bots] " + msg);
  }
}

let obbReadyHookInstalled = false;

function installObbReadyHook(base) {
  if (VERSION_CFG.obbReadyCheck == null || obbReadyHookInstalled) return;
  try {
    obbReadyHookInstalled = true;
    const pathOff =
      VERSION_CFG.obbReadyPathOffset != null
        ? VERSION_CFG.obbReadyPathOffset
        : 0x50;
    const nameOff =
      VERSION_CFG.obbReadyNameOffset != null
        ? VERSION_CFG.obbReadyNameOffset
        : 0x58;
    Interceptor.attach(base.add(VERSION_CFG.obbReadyCheck), {
      onEnter: function (args) {
        this.obbDesc = "?";
        try {
          const p = readIl2CppString(args[0].add(pathOff).readPointer());
          const n = readIl2CppString(args[0].add(nameOff).readPointer());
          this.obbDesc = "path=" + p + " name=" + n;
        } catch (e) {
          this.obbDesc = "read error " + e;
        }
      },
      onLeave: function (retval) {
        let orig = -1;
        try {
          orig = retval.toInt32();
        } catch (e) {
          try {
            orig = retval.toUInt32();
          } catch (e2) {}
        }
        log("obbReady " + this.obbDesc + " orig=" + orig + " -> 1");
        try {
          retval.replace(ptr(1));
        } catch (e) {
          log("obbReady replace error " + e);
        }
      },
    });
    log("obbReady hook installed");
  } catch (e) {
    log("obbReady hook error " + e);
  }
}

let currentToken = loadSavedToken();
let savedToken = currentToken !== null;
let triggerPending = false;
let triggering = false;
let pendingProvider = null;
let providerHookCalled = false;
let credentialDelivered = false;
let tokenCapturedAt = 0;
let waitingProviderLogged = false;
let boltUnityInitSeen = false;
let authWatchActive = false;
let authWatchStartedAt = 0;
let authSaved = false;
let frameHookFired = false;
let fallbackTimer = null;
let currentActivity = null;

function findClass(
  classFromName,
  getAssemblies,
  assemblyGetImage,
  domainGet,
  ns,
  name,
) {
  try {
    const domain = domainGet();
    if (domain.isNull()) return null;
    const sizePtr = Memory.alloc(8);
    const asms = getAssemblies(domain, sizePtr);
    const n = sizePtr.readULong().toNumber();
    if (!n || asms.isNull()) return null;
    const nsPtr = Memory.allocUtf8String(ns);
    const namePtr = Memory.allocUtf8String(name);
    for (let i = 0; i < n; i++) {
      const asm = asms.add(i * VERSION_CFG.ptrSize).readPointer();
      if (asm.isNull()) continue;
      const img = assemblyGetImage(asm);
      if (img.isNull()) continue;
      const k = classFromName(img, nsPtr, namePtr);
      if (!k.isNull()) return k;
    }
  } catch (e) {
    log("findClass error " + e);
  }
  return null;
}

function makeTokenCredential(token) {
  const obj = NATIVE.objectNew(NATIVE.tokenCls);
  const str = NATIVE.stringNew(Memory.allocUtf8String(token));
  NATIVE.tokenCtor(obj, str, ptr(0));
  return obj;
}

function readIl2CppString(p) {
  try {
    if (p === null || p.isNull()) return null;
    const hdr = 2 * VERSION_CFG.ptrSize;
    const len = p.add(hdr).readS32();
    if (len < 0 || len > 256) return null;
    if (len === 0) return "";
    return p.add(hdr + 4).readUtf16String(len);
  } catch (e) {
    return null;
  }
}

let lastLoggedDns = null;

function forceServerHost(reason) {
  try {
    if (VERSION_CFG.version === "0.26.0" && !boltUnityInitSeen) return false;
    if (!NATIVE.boltPlayerApiInstance || !NATIVE.stringNew) return false;
    if (VERSION_CFG.dnsOffset == null || VERSION_CFG.ipOffset == null)
      return false;
    const inst = callStaticGetter(NATIVE.boltPlayerApiInstance);
    if (inst === null || inst.isNull()) return false;
    let target = inst;
    if (VERSION_CFG.endpointConfigOffset != null) {
      target = inst.add(VERSION_CFG.endpointConfigOffset).readPointer();
      if (target === null || target.isNull()) return false;
    }
    let changed = false;
    const dnsPtr = target.add(VERSION_CFG.dnsOffset).readPointer();
    const ipPtr = target.add(VERSION_CFG.ipOffset).readPointer();
    const curDns = readIl2CppString(dnsPtr);
    const curIp = readIl2CppString(ipPtr);
    if (curDns !== SERVER_HOST || curIp !== SERVER_HOST) {
      const hostPtr = NATIVE.stringNew(Memory.allocUtf8String(SERVER_HOST));
      target.add(VERSION_CFG.dnsOffset).writePointer(hostPtr);
      target.add(VERSION_CFG.ipOffset).writePointer(hostPtr);
      if (lastLoggedDns !== curDns + "|" + curIp) {
        lastLoggedDns = curDns + "|" + curIp;
        log(
          "server host override (" +
            reason +
            "): oldDns=" +
            curDns +
            " oldIp=" +
            curIp +
            " -> " +
            SERVER_HOST,
        );
      }
      changed = true;
    }
    if (VERSION_CFG.portSelectOffset != null) {
      const sel = target.add(VERSION_CFG.portSelectOffset).readU8() & 1;
      if (sel !== 0) {
        target.add(VERSION_CFG.portSelectOffset).writeU8(0);
        log("server port override (" + reason + "): cleared alt port flag");
        changed = true;
      }
    }
    return changed;
  } catch (e) {
    log("forceServerHost error " + e);
    return false;
  }
}

function logLoadedModules() {
  const names = [
    "libil2cpp.so",
    "libunity.so",
    "libfrida-gadget.so",
    "libfrida-gadget.script.so",
    "libart.so",
    "libc.so",
  ];
  for (let i = 0; i < names.length; i++) {
    try {
      const m = Process.findModuleByName(names[i]);
      if (m) log("module " + names[i] + " base=" + m.base + " size=" + m.size);
    } catch (e) {}
  }
}

// Some 32-bit builds emit a hidden dummy `this` argument for static methods;
// explicit arguments (and MethodInfo) shift right by one. 0.10.11 is such a
// build: CredentialResult.Success(this=null, credential, method).
function callStaticGetter(fn) {
  if (VERSION_CFG.staticDummyThis) return fn(ptr(0), ptr(0));
  return fn(ptr(0));
}

function deliverCredential(providerSelf) {
  const token = currentToken;
  credentialDelivered = true;
  pendingProvider = null;
  triggerPending = false;
  waitingProviderLogged = false;
  authWatchActive = true;
  authWatchStartedAt = Date.now();
  log("deliverCredential token len=" + (token ? token.length : -1));
  const cred = makeTokenCredential(token);
  const res = VERSION_CFG.staticDummyThis
    ? NATIVE.resultSuccess(ptr(0), cred, ptr(0))
    : NATIVE.resultSuccess(cred, ptr(0));
  log("cred=" + cred + " result=" + res);
  NATIVE.providerCallback(providerSelf, res, ptr(0));
  log("CredentialProvider.Callback invoked");
}

function checkAuthSaved() {
  if (!authWatchActive || authSaved) return;
  if (Date.now() - authWatchStartedAt > 60000) {
    log("auth watch timeout");
    authWatchActive = false;
    return;
  }
  try {
    const inst = callStaticGetter(NATIVE.boltPlayerApiInstance);
    if (!inst.isNull()) {
      const ticket = inst.add(VERSION_CFG.ticketOffset).readPointer();
      if (!ticket.isNull()) {
        const len = ticket.add(2 * VERSION_CFG.ptrSize).readS32();
        if (len > 0) {
          log("auth confirmed, ticket len=" + len);
          authSaved = true;
          authWatchActive = false;
          if (currentToken) saveToken(currentToken);
        }
      }
    }
  } catch (e) {
    // BoltPlayerApi instance is not ready yet; keep waiting for the next frame.
  }
}

function onUnityFrame() {
  if (!NATIVE.ready) return;
  if ((triggerPending || authWatchActive) && !frameHookFired) {
    frameHookFired = true;
    log("unity frame hook fired");
  }
  if (triggerPending && !triggering) {
    forceServerHost("frame");
    triggerLogin();
  }
  if (authWatchActive) {
    forceServerHost("authwatch");
    checkAuthSaved();
  }
  try {
    tickBots();
  } catch (e) {
    if (BOTS.logCount < 200) botsLog("tickBots outer error " + e);
  }
}

function triggerLogin() {
  if (triggering) return;
  triggering = true;
  try {
    if (pendingProvider !== null) {
      log("delivering credentials to pending provider");
      const p = pendingProvider;
      pendingProvider = null;
      triggerPending = false;
      deliverCredential(p);
      triggering = false;
      return;
    }
    if (
      currentToken &&
      tokenCapturedAt > 0 &&
      Date.now() - tokenCapturedAt < 5000
    ) {
      if (!waitingProviderLogged) {
        waitingProviderLogged = true;
        log("waiting for game Auto SignIn to call GoogleCredentialProvider");
      }
      triggering = false;
      return;
    }
    if (VERSION_CFG.version === "0.26.0") {
      // 0.26 AccountManager is initialized later in the welcome flow; the
      // GetLastSignInAccount hook makes the game call the provider itself.
      triggering = false;
      return;
    }
    forceServerHost("triggerLogin");
    const bm = callStaticGetter(NATIVE.boltManagerInstance);
    log("BoltManager.Instance=" + bm);
    if (bm.isNull()) {
      triggering = false;
      return;
    }
    const am = bm.add(VERSION_CFG.accountManagerOffset).readPointer();
    log("AccountManager=" + am);
    if (am.isNull()) {
      triggering = false;
      return;
    }
    triggerPending = false;
    log("invoking AccountManager Google click handler");
    NATIVE.accountClick(am, 1, ptr(0));
    log("AccountManager click handler returned");
  } catch (e) {
    log("triggerLogin error: " + (e.stack || e));
    triggerPending = false;
  }
  triggering = false;
}

function initBotsNative(
  base,
  exps,
  classFromName,
  getAssemblies,
  assemblyGetImage,
  domainGet,
) {
  if (BOTS.hooksInstalled) return;
  try {
    if (
      !exps["il2cpp_class_get_field_from_name"] ||
      !exps["il2cpp_field_static_get_value"]
    ) {
      botsLog("missing il2cpp field APIs");
      return;
    }
    const fieldFromName = new NativeFunction(
      exps["il2cpp_class_get_field_from_name"],
      "pointer",
      ["pointer", "pointer", "pointer"],
    );
    const fieldStaticGetValue = new NativeFunction(
      exps["il2cpp_field_static_get_value"],
      "void",
      ["pointer", "pointer"],
    );
    const clsPhotonNetwork = findClass(
      classFromName,
      getAssemblies,
      assemblyGetImage,
      domainGet,
      "",
      "PhotonNetwork",
    );
    BOTS.clsPhotonPlayer = findClass(
      classFromName,
      getAssemblies,
      assemblyGetImage,
      domainGet,
      "",
      "PhotonPlayer",
    );
    BOTS.clsPlayerInputs = findClass(
      classFromName,
      getAssemblies,
      assemblyGetImage,
      domainGet,
      "Axlebolt.Standoff.Player",
      "PlayerInputs",
    );
    BOTS.clsAimControlCmd = findClass(
      classFromName,
      getAssemblies,
      assemblyGetImage,
      domainGet,
      "Axlebolt.Standoff.Player.Aim",
      "AimControlCmd",
    );
    if (
      !clsPhotonNetwork ||
      !BOTS.clsPhotonPlayer ||
      !BOTS.clsPlayerInputs ||
      !BOTS.clsAimControlCmd
    ) {
      botsLog("class lookup failed");
      return;
    }
    const peerField = fieldFromName(
      clsPhotonNetwork,
      Memory.allocUtf8String("networkingPeer"),
      ptr(0),
    );
    if (!peerField || peerField.isNull()) {
      botsLog("networkingPeer field not found");
      return;
    }
    BOTS.netPeerField = peerField;
    BOTS.fieldStaticGetValue = fieldStaticGetValue;
    const tmp = Memory.alloc(8);
    fieldStaticGetValue(peerField, tmp);
    BOTS.netPeer = tmp.readPointer();

    const F = {};
    F.playerCtor = new NativeFunction(base.add(0x125e078), "void", [
      "pointer",
      "int",
      "int",
      "pointer",
      "pointer",
    ]);
    F.setHealth = new NativeFunction(base.add(0xdf5f14), "void", [
      "pointer",
      "int",
      "pointer",
    ]);
    F.setArmor = new NativeFunction(base.add(0xdf634c), "void", [
      "pointer",
      "int",
      "pointer",
    ]);
    F.setHelmet = new NativeFunction(base.add(0xdf66e0), "void", [
      "pointer",
      "int",
      "pointer",
    ]);
    F.setUntouchable = new NativeFunction(base.add(0xdf67f8), "void", [
      "pointer",
      "int",
      "pointer",
    ]);
    F.setTeam = new NativeFunction(base.add(0xc6ebe4), "void", [
      "pointer",
      "int",
      "pointer",
    ]);
    F.setUid = new NativeFunction(base.add(0xc6ecc4), "void", [
      "pointer",
      "pointer",
      "pointer",
    ]);
    F.setClanTag = new NativeFunction(base.add(0xc6ee40), "void", [
      "pointer",
      "pointer",
      "pointer",
    ]);
    F.setIsBot = new NativeFunction(base.add(0xc6eef0), "void", [
      "pointer",
      "int",
      "pointer",
    ]);
    F.setIsFromLobby = new NativeFunction(base.add(0xc6efbc), "void", [
      "pointer",
      "int",
      "pointer",
    ]);
    F.addNewPlayer = new NativeFunction(base.add(0xeafbf4), "void", [
      "pointer",
      "int",
      "pointer",
      "pointer",
    ]);
    F.registerPhotonView = new NativeFunction(base.add(0xebed10), "void", [
      "pointer",
      "pointer",
      "pointer",
    ]);
    F.getFreeId = new NativeFunction(base.add(0xdfc0b8), "pointer", [
      "pointer",
      "int",
      "pointer",
    ]);
    F.getFromPool = new NativeFunction(base.add(0xdfc900), "pointer", [
      "pointer",
      "pointer",
      "float",
      "float",
      "float",
      "float",
      "float",
      "float",
      "float",
      "pointer",
    ]);
    F.inputsCtor = new NativeFunction(base.add(0xdfa988), "void", [
      "pointer",
      "pointer",
    ]);
    F.aimCmdCtor = new NativeFunction(base.add(0xe1fe84), "void", [
      "pointer",
      "pointer",
    ]);
    F.setInputs = new NativeFunction(base.add(0xdf909c), "void", [
      "pointer",
      "pointer",
      "float",
      "pointer",
    ]);
    F.isDead = new NativeFunction(base.add(0xdfa590), "bool", [
      "pointer",
      "pointer",
    ]);
    F.getPlayerList = new NativeFunction(base.add(0x1251338), "pointer", [
      "pointer",
    ]);
    F.getPos = new NativeFunction(base.add(0x1c9fbe4), "void", [
      "pointer",
      "pointer",
      "pointer",
    ]);
    F.getRot = new NativeFunction(base.add(0x1ca0520), "void", [
      "pointer",
      "pointer",
      "pointer",
    ]);
    F.lookAt = new NativeFunction(base.add(0x1ca0f84), "void", [
      "pointer",
      "pointer",
      "float",
      "float",
      "float",
      "pointer",
    ]);
    F.getTransform = new NativeFunction(base.add(0xdf817c), "pointer", [
      "pointer",
      "pointer",
    ]);
    F.weaponSet = new NativeFunction(base.add(0xcd3864), "void", [
      "pointer",
      "int",
      "int",
      "pointer",
    ]);
    F.stringNew = NATIVE.stringNew;
    BOTS.F = F;

    Interceptor.attach(base.add(0xdfc900), {
      onEnter: function (args) {
        BOTS.playerManager = args[0];
      },
    });
    Interceptor.attach(base.add(0xdf75f4), {
      onEnter: function (args) {
        const ctrl = args[0];
        if (BOTS.spawnCtx && !ctrl.isNull()) {
          BOTS.lastController = ctrl;
          const ctx = BOTS.spawnCtx;
          try {
            ctrl.add(0x100).writeS32(ctx.fakeId);
            ctrl.add(0x104).writeS32(ctx.viewId);
            ctrl.add(0x108).writePointer(ctx.fakePlayer);
            const pv = ctrl.add(0xf8).readPointer();
            if (!pv.isNull()) {
              pv.add(0x20).writeS32(ctx.fakeId);
              pv.add(0x68).writeS32(ctx.viewId);
              pv.add(0x6c).writeS32(ctx.viewId);
            }
          } catch (e) {
            botsLog("pre-init fields error " + e);
          }
        }
      },
    });
    Interceptor.attach(base.add(0xc9c220), {
      onEnter: function (args) {
        BOTS.gameController = args[0];
        BOTS.active = true;
        BOTS.gameStartAt = Date.now();
        BOTS.spawned = false;
        BOTS.bots = [];
        botsLog("game started");
      },
    });
    const stopGame = function () {
      if (BOTS.active) botsLog("game stopped");
      BOTS.active = false;
      BOTS.bots = [];
      BOTS.spawned = false;
    };
    Interceptor.attach(base.add(0xc9ddb8), { onEnter: stopGame });
    Interceptor.attach(base.add(0xc6e180), { onEnter: stopGame });

    BOTS.hooksInstalled = true;
    botsLog("hooks installed");
  } catch (e) {
    botsLog("init error " + (e.stack || e));
  }
}

function readVec3(addr) {
  return {
    x: addr.readFloat(),
    y: addr.add(4).readFloat(),
    z: addr.add(8).readFloat(),
  };
}

function getTransformPos(F, tr) {
  const out = Memory.alloc(16);
  F.getPos(tr, out, ptr(0));
  return readVec3(out);
}

function getTransformQuat(F, tr) {
  const out = Memory.alloc(16);
  F.getRot(tr, out, ptr(0));
  return {
    x: out.readFloat(),
    y: out.add(4).readFloat(),
    z: out.add(8).readFloat(),
    w: out.add(12).readFloat(),
  };
}

function getTransformRot(F, ctrl) {
  const tr = F.getTransform(ctrl, ptr(0));
  if (!tr || tr.isNull()) return null;
  const q = getTransformQuat(F, tr);
  return (
    (Math.atan2(2 * (q.w * q.y + q.x * q.z), 1 - 2 * (q.y * q.y + q.z * q.z)) *
      180) /
    Math.PI
  );
}

function refreshNetPeer() {
  try {
    if (BOTS.netPeerField && BOTS.fieldStaticGetValue) {
      const tmp = Memory.alloc(8);
      BOTS.fieldStaticGetValue(BOTS.netPeerField, tmp);
      const p = tmp.readPointer();
      if (p && !p.isNull()) BOTS.netPeer = p;
    }
  } catch (e) {
    botsLog("refreshNetPeer error " + e);
  }
  return BOTS.netPeer;
}

function createFakePlayer(F, name, team) {
  const id = BOTS.nextFakeId++;
  const p = NATIVE.objectNew(BOTS.clsPhotonPlayer);
  const nameObj = F.stringNew(Memory.allocUtf8String(name));
  F.playerCtor(p, 0, id, nameObj, ptr(0));
  const actorPtr = p.add(0x10);
  const origActor = actorPtr.readS32();
  actorPtr.writeS32(0);
  try {
    F.setHealth(p, 120, ptr(0));
    F.setArmor(p, 100, ptr(0));
    F.setHelmet(p, 1, ptr(0));
    F.setUntouchable(p, 0, ptr(0));
    F.setTeam(p, team, ptr(0));
    F.setUid(p, F.stringNew(Memory.allocUtf8String("bot_" + id)), ptr(0));
    F.setClanTag(p, F.stringNew(Memory.allocUtf8String("BOT")), ptr(0));
    F.setIsBot(p, 1, ptr(0));
    F.setIsFromLobby(p, 0, ptr(0));
  } catch (e) {
    botsLog("fake player props error " + e);
  }
  actorPtr.writeS32(origActor || id);
  if (BOTS.netPeer && !BOTS.netPeer.isNull()) {
    F.addNewPlayer(BOTS.netPeer, id, p, ptr(0));
  }
  return { id: id, player: p, name: name };
}

function makePlayerInputs(F) {
  const inp = NATIVE.objectNew(BOTS.clsPlayerInputs);
  F.inputsCtor(inp, ptr(0));
  inp.add(0x10).writeFloat(0);
  inp.add(0x14).writeFloat(0);
  inp.add(0x18).writeU8(0);
  inp.add(0x19).writeU8(0);
  inp.add(0x1c).writeS32(-1);
  inp.add(0x20).writeU8(0);
  inp.add(0x21).writeU8(0);
  inp.add(0x22).writeU8(0);
  inp.add(0x23).writeU8(0);
  inp.add(0x24).writeU8(0);
  inp.add(0x25).writeU8(0);
  inp.add(0x26).writeU8(0);
  inp.add(0x28).writeFloat(0);
  inp.add(0x2c).writeFloat(0);
  inp.add(0x30).writeFloat(0);
  inp.add(0x34).writeFloat(0);
  inp.add(0x38).writeFloat(0);
  return inp;
}

function spawnBot(team, pos, active, name, weaponId) {
  const F = BOTS.F;
  if (!F || !BOTS.playerManager || !BOTS.clsAimControlCmd) return null;
  refreshNetPeer();
  if (!BOTS.netPeer || BOTS.netPeer.isNull()) {
    botsLog("networkingPeer not ready");
    return null;
  }
  try {
    const fake = createFakePlayer(F, name, team);
    const viewId = fake.id * 1000 + 1;
    const idPtr = F.getFreeId(BOTS.playerManager, team, ptr(0));
    if (!idPtr || idPtr.isNull()) {
      botsLog("GetFreeId failed");
      return null;
    }
    BOTS.spawnCtx = {
      fakeId: fake.id,
      fakePlayer: fake.player,
      viewId: viewId,
    };
    BOTS.lastController = null;
    const go = F.getFromPool(
      BOTS.playerManager,
      idPtr,
      pos.x,
      pos.y,
      pos.z,
      0,
      0,
      0,
      1,
      ptr(0),
    );
    BOTS.spawnCtx = null;
    const ctrl = BOTS.lastController;
    if (!ctrl || ctrl.isNull()) {
      botsLog("no controller captured for " + name);
      return null;
    }
    const pv = ctrl.add(0xf8).readPointer();
    if (!pv.isNull()) {
      F.registerPhotonView(BOTS.netPeer, pv, ptr(0));
    }
    if (weaponId) {
      const weaponry = ctrl.add(0x58).readPointer();
      if (!weaponry.isNull()) {
        try {
          F.weaponSet(weaponry, weaponId, 0, ptr(0));
        } catch (e) {
          botsLog("set weapon error " + e);
        }
      }
    }
    const bot = {
      ctrl: ctrl,
      fake: fake,
      inputs: active ? makePlayerInputs(F) : null,
      active: active,
      lastDirChange: 0,
      dirX: 0,
      dirZ: 0,
      fireUntil: 0,
    };
    BOTS.bots.push(bot);
    botsLog("spawned " + name + " active=" + active + " id=" + fake.id);
    return bot;
  } catch (e) {
    BOTS.spawnCtx = null;
    botsLog("spawn error " + (e.stack || e));
    return null;
  }
}

function countRealPlayers() {
  try {
    const F = BOTS.F;
    if (!F) return 99;
    const arr = F.getPlayerList(ptr(0));
    if (!arr || arr.isNull()) return 0;
    const n = arr.add(0x18).readS32();
    let real = 0;
    for (let i = 0; i < n; i++) {
      const p = arr.add(0x20 + i * 8).readPointer();
      if (!p || p.isNull()) continue;
      const name = readIl2CppString(p.add(0x18).readPointer());
      if (name === "DanyaStand") continue;
      real++;
    }
    return real;
  } catch (e) {
    return 99;
  }
}

function spawnSoloCompanions() {
  const F = BOTS.F;
  if (!F || !BOTS.playerManager || !BOTS.gameController) return;
  refreshNetPeer();
  if (countRealPlayers() > 1) {
    botsLog("multiplayer room, local bots skipped");
    return;
  }
  const localCtrl = BOTS.gameController.add(0x1c8).readPointer();
  if (!localCtrl || localCtrl.isNull()) return;
  const localTr = F.getTransform(localCtrl, ptr(0));
  if (!localTr || localTr.isNull()) return;
  const ppos = getTransformPos(F, localTr);
  let localTeam = localCtrl.add(0x49).readByte();
  if (localTeam !== 1 && localTeam !== 2) localTeam = 1;
  const enemyTeam = localTeam === 1 ? 2 : 1;
  // Statues: static character dummies near the player.
  spawnBot(
    enemyTeam,
    { x: ppos.x + 3.0, y: ppos.y, z: ppos.z + 3.0 },
    false,
    "Statue1",
    0,
  );
  spawnBot(
    enemyTeam,
    { x: ppos.x - 3.0, y: ppos.y, z: ppos.z + 3.5 },
    false,
    "Statue2",
    0,
  );
  spawnBot(
    enemyTeam,
    { x: ppos.x + 4.0, y: ppos.y, z: ppos.z - 2.5 },
    false,
    "Statue3",
    0,
  );
  // Active bots: move, aim and fire.
  spawnBot(
    enemyTeam,
    { x: ppos.x + 7.0, y: ppos.y, z: ppos.z + 5.0 },
    true,
    "Bot1",
    11,
  );
  spawnBot(
    enemyTeam,
    { x: ppos.x - 7.0, y: ppos.y, z: ppos.z + 5.0 },
    true,
    "Bot2",
    11,
  );
  for (let i = 0; i < BOTS.bots.length; i++) {
    const b = BOTS.bots[i];
    if (!b.active) continue;
    try {
      const tr = F.getTransform(b.ctrl, ptr(0));
      if (tr && !tr.isNull()) F.lookAt(tr, localTr, 0, 1, 0, ptr(0));
    } catch (e) {}
  }
}

function tickBots() {
  if (!BOTS.active || !BOTS.F) return;
  if (!BOTS.spawned) {
    if (Date.now() - BOTS.gameStartAt < 2200) return;
    const gc0 = BOTS.gameController;
    if (!gc0 || gc0.isNull()) return;
    const lc0 = gc0.add(0x1c8).readPointer();
    if (!lc0 || lc0.isNull()) return;
    BOTS.spawned = true;
    if (BOTS.playerManager) {
      try {
        spawnSoloCompanions();
      } catch (e) {
        botsLog("spawnSoloCompanions error " + (e.stack || e));
      }
    }
    return;
  }
  if (!BOTS.bots.length) return;
  const F = BOTS.F;
  const gc = BOTS.gameController;
  if (!gc || gc.isNull()) return;
  const localCtrl = gc.add(0x1c8).readPointer();
  if (!localCtrl || localCtrl.isNull()) return;
  const localTr = F.getTransform(localCtrl, ptr(0));
  if (!localTr || localTr.isNull()) return;
  const ppos = getTransformPos(F, localTr);
  const now = Date.now();
  const dt = 0.05;
  for (let i = 0; i < BOTS.bots.length; i++) {
    const b = BOTS.bots[i];
    if (!b.active || !b.inputs) continue;
    try {
      if (F.isDead(b.ctrl, ptr(0))) continue;
      const tr = F.getTransform(b.ctrl, ptr(0));
      if (!tr || tr.isNull()) continue;
      const bpos = getTransformPos(F, tr);
      const dx = ppos.x - bpos.x;
      const dy = ppos.y - bpos.y;
      const dz = ppos.z - bpos.z;
      const flat = Math.sqrt(dx * dx + dz * dz);
      if (!isFinite(flat) || flat > 200) continue;
      const desiredYaw = (Math.atan2(dx, dz) * 180) / Math.PI;
      const desiredPitch =
        (-Math.atan2(dy, Math.max(flat, 0.1)) * 180) / Math.PI;
      const curYaw = getTransformRot(F, b.ctrl) || 0;
      let dYaw = desiredYaw - curYaw;
      while (dYaw > 180) dYaw -= 360;
      while (dYaw < -180) dYaw += 360;
      dYaw = Math.max(-12, Math.min(12, dYaw));
      const dPitch = Math.max(-6, Math.min(6, desiredPitch));
      const inp = b.inputs;
      inp.add(0x10).writeFloat(flat < 4 ? Math.sin(now / 900 + i) * 0.8 : 0);
      inp.add(0x14).writeFloat(flat > 5 ? 1.0 : flat < 3 ? -0.4 : 0);
      inp.add(0x20).writeU8(flat < 35 ? 1 : 0);
      const shouldFire =
        flat < 30 && Math.abs(dYaw) < 25 && (now + i * 170) % 900 < 260;
      inp.add(0x21).writeU8(shouldFire ? 1 : 0);
      inp.add(0x28).writeFloat(desiredYaw);
      inp.add(0x2c).writeFloat(desiredPitch);
      inp.add(0x30).writeFloat(0);
      inp.add(0x34).writeFloat(dYaw);
      inp.add(0x38).writeFloat(dPitch);
      F.setInputs(b.ctrl, inp, dt, ptr(0));
    } catch (e) {
      botsLog("tick error " + e);
    }
  }
}

function initNative() {
  if (NATIVE.ready) return true;
  const lib = Process.enumerateModules().find(function (m) {
    return m.name === "libil2cpp.so";
  });
  if (!lib) return false;
  const exps = {};
  for (const e of lib.enumerateExports()) {
    if (e.name.indexOf("il2cpp_") === 0) exps[e.name] = e.address;
  }
  const need = [
    "il2cpp_domain_get",
    "il2cpp_domain_get_assemblies",
    "il2cpp_assembly_get_image",
    "il2cpp_class_from_name",
    "il2cpp_object_new",
    "il2cpp_string_new",
  ];
  for (const n of need) {
    if (!exps[n]) {
      log("missing export " + n);
      return false;
    }
  }
  const domainGet = new NativeFunction(
    exps["il2cpp_domain_get"],
    "pointer",
    [],
  );
  const getAssemblies = new NativeFunction(
    exps["il2cpp_domain_get_assemblies"],
    "pointer",
    ["pointer", "pointer"],
  );
  const assemblyGetImage = new NativeFunction(
    exps["il2cpp_assembly_get_image"],
    "pointer",
    ["pointer"],
  );
  const classFromName = new NativeFunction(
    exps["il2cpp_class_from_name"],
    "pointer",
    ["pointer", "pointer", "pointer"],
  );
  NATIVE.objectNew = new NativeFunction(exps["il2cpp_object_new"], "pointer", [
    "pointer",
  ]);
  NATIVE.stringNew = new NativeFunction(exps["il2cpp_string_new"], "pointer", [
    "pointer",
  ]);
  const tokenNs =
    VERSION_CFG.tokenNamespace != null
      ? VERSION_CFG.tokenNamespace
      : "Axlebolt.Bolt.Auth";
  const tokenName =
    VERSION_CFG.tokenClassName != null
      ? VERSION_CFG.tokenClassName
      : "TokenCredential";
  const tokenCls = findClass(
    classFromName,
    getAssemblies,
    assemblyGetImage,
    domainGet,
    tokenNs,
    tokenName,
  );
  log(tokenName + " class=" + tokenCls);
  if (!tokenCls) return false;
  NATIVE.tokenCls = tokenCls;
  const base = lib.base;
  NATIVE.tokenCtor = new NativeFunction(
    base.add(VERSION_CFG.tokenCtor),
    "void",
    ["pointer", "pointer", "pointer"],
  );
  NATIVE.resultSuccess = new NativeFunction(
    base.add(VERSION_CFG.resultSuccess),
    "pointer",
    VERSION_CFG.staticDummyThis
      ? ["pointer", "pointer", "pointer"]
      : ["pointer", "pointer"],
  );
  NATIVE.providerBaseSignIn = new NativeFunction(
    base.add(VERSION_CFG.providerBaseSignIn),
    "void",
    ["pointer", "pointer", "pointer"],
  );
  NATIVE.providerCallback = new NativeFunction(
    base.add(VERSION_CFG.providerCallback),
    "void",
    ["pointer", "pointer", "pointer"],
  );
  NATIVE.boltManagerInstance = new NativeFunction(
    base.add(VERSION_CFG.boltManagerInstance),
    "pointer",
    VERSION_CFG.staticDummyThis ? ["pointer", "pointer"] : ["pointer"],
  );
  NATIVE.boltPlayerApiInstance = new NativeFunction(
    base.add(VERSION_CFG.boltPlayerApiInstance),
    "pointer",
    VERSION_CFG.staticDummyThis ? ["pointer", "pointer"] : ["pointer"],
  );
  NATIVE.accountClick = new NativeFunction(
    base.add(VERSION_CFG.accountClick),
    "void",
    ["pointer", "int", "pointer"],
  );
  NATIVE.unityFrameAddr = base.add(VERSION_CFG.unityFrameAddr);
  NATIVE.base = base;
  installObbReadyHook(base);
  if (NATIVE.frameHook === null) {
    try {
      NATIVE.frameHook = Interceptor.attach(NATIVE.unityFrameAddr, {
        onEnter: function () {
          onUnityFrame();
        },
      });
    } catch (e) {
      log("frame hook error " + e);
    }
  }
  try {
    Interceptor.attach(base.add(VERSION_CFG.boltUnityInit), {
      onLeave: function () {
        boltUnityInitSeen = true;
        forceServerHost("BoltUnityApi.Init");
      },
    });
  } catch (e) {
    log("BoltUnityApi.Init hook error " + e);
  }
  if (VERSION_CFG.boltSetIp != null) {
    try {
      Interceptor.attach(base.add(VERSION_CFG.boltSetIp), {
        onLeave: function () {
          boltUnityInitSeen = true;
          forceServerHost("SetBoltIp");
        },
      });
    } catch (e) {
      log("SetBoltIp hook error " + e);
    }
  }

  NATIVE.googleReplacement = new NativeCallback(
    function (self, callback) {
      providerHookCalled = true;
      boltUnityInitSeen = true;
      if (fallbackTimer !== null) {
        clearTimeout(fallbackTimer);
        fallbackTimer = null;
      }
      log("GoogleCredentialProvider.SignIn hooked");
      try {
        NATIVE.providerBaseSignIn(self, callback, ptr(0));
        if (currentToken) {
          deliverCredential(self);
        } else {
          pendingProvider = self;
          log("waiting for dialog credentials");
        }
      } catch (e) {
        log("provider hook error: " + (e.stack || e));
      }
    },
    "void",
    ["pointer", "pointer"],
  );
  Interceptor.replace(
    base.add(VERSION_CFG.googleSignIn),
    NATIVE.googleReplacement,
  );
  log("GoogleCredentialProvider.SignIn replaced");
  if (VERSION_CFG.getLastSignInAccount != null) {
    try {
      NATIVE.getLastSignInReplacement = new NativeCallback(
        function () {
          return 1;
        },
        "int",
        ["pointer"],
      );
      Interceptor.replace(
        base.add(VERSION_CFG.getLastSignInAccount),
        NATIVE.getLastSignInReplacement,
      );
      log("AccountManager.GetLastSignInAccount replaced -> Google");
    } catch (e) {
      log("GetLastSignInAccount replace error " + e);
    }
  }
  if (VERSION_CFG.bots) {
    try {
      initBotsNative(
        base,
        exps,
        classFromName,
        getAssemblies,
        assemblyGetImage,
        domainGet,
      );
    } catch (e) {
      log("initBotsNative error " + (e.stack || e));
    }
  }
  logLoadedModules();
  NATIVE.ready = true;
  log("native ready, savedToken=" + savedToken);
  return true;
}

let nativeTimer = null;

function waitNative() {
  if (NATIVE.ready) {
    if (nativeTimer !== null) {
      clearInterval(nativeTimer);
      nativeTimer = null;
    }
    return;
  }
  try {
    initNative();
  } catch (e) {
    log("initNative error: " + (e.stack || e));
  }
}

function buildAndShowDialog(activity) {
  Java.scheduleOnMainThread(function () {
    try {
      const AlertDialogBuilder = Java.use("android.app.AlertDialog$Builder");
      const LinearLayout = Java.use("android.widget.LinearLayout");
      const EditText = Java.use("android.widget.EditText");
      const LayoutParams = Java.use("android.widget.LinearLayout$LayoutParams");
      const InputType = Java.use("android.text.InputType");
      const Toast = Java.use("android.widget.Toast");
      const JString = Java.use("java.lang.String");
      const jstr = function (v) {
        return JString.$new(String(v));
      };

      const builder = AlertDialogBuilder.$new(activity);
      builder.setTitle(jstr("DanyStand"));

      const layout = LinearLayout.$new(activity);
      layout.setOrientation(1);
      const lp = LayoutParams.$new(-1, -2);
      const nickEdit = EditText.$new(activity);
      nickEdit.setHint(jstr("Никнейм"));
      nickEdit.setSingleLine(true);
      nickEdit.setLayoutParams(lp);
      const passEdit = EditText.$new(activity);
      passEdit.setHint(jstr("Пароль"));
      passEdit.setSingleLine(true);
      passEdit.setInputType(
        InputType.TYPE_CLASS_TEXT.value |
          InputType.TYPE_TEXT_VARIATION_PASSWORD.value,
      );
      passEdit.setLayoutParams(lp);
      layout.addView(nickEdit);
      layout.addView(passEdit);
      builder.setView(layout);
      builder.setPositiveButton(jstr("Войти / Регистрация"), null);
      builder.setCancelable(false);

      const dialog = builder.create();
      dialog.setCanceledOnTouchOutside(false);
      dialog.show();
      log("login dialog shown");

      // AlertDialog auto-dismisses when its positive button (with null listener)
      // is pressed. Poll isShowing() instead of using Java.registerClass, which
      // crashes ART on this device with frida-java-bridge 7.1.0.
      let checking = false;
      const timer = setInterval(function () {
        if (checking) return;
        checking = true;
        Java.perform(function () {
          try {
            if (dialog.isShowing()) {
              checking = false;
              return;
            }
            clearInterval(timer);
            const SB = Java.use("java.lang.StringBuilder");
            const sb1 = SB.$new();
            sb1.append(nickEdit.getText());
            const nick = String(sb1.toString()).trim();
            const sb2 = SB.$new();
            sb2.append(passEdit.getText());
            const pass = String(sb2.toString());
            log("dialog closed nick=" + nick + " passLen=" + pass.length);
            if (!nick || !pass) {
              Java.scheduleOnMainThread(function () {
                try {
                  Toast.makeText(
                    activity,
                    jstr("Введите ник и пароль"),
                    Toast.LENGTH_SHORT.value,
                  ).show();
                  dialog.show();
                } catch (e) {
                  log("reshow error " + e);
                }
              });
              checking = false;
              return;
            }
            currentToken = nick + ":" + pass;
            tokenCapturedAt = Date.now();
            waitingProviderLogged = false;
            triggerPending = true;
            log("credentials captured, waiting for Unity main thread");
            Java.scheduleOnMainThread(function () {
              try {
                Toast.makeText(
                  activity,
                  jstr("Вход: " + nick),
                  Toast.LENGTH_SHORT.value,
                ).show();
              } catch (e) {}
            });
          } catch (e) {
            log("poll dialog error " + (e.stack || e));
          }
          checking = false;
        });
      }, 250);
    } catch (e) {
      log("showDialog error: " + (e.stack || e));
    }
  });
}

let dialogShown = false;

function onActivityFound(activity) {
  currentActivity = activity;
  if (savedToken) {
    log("activity found, saved credentials present; skipping login dialog");
    fallbackTimer = setTimeout(function () {
      fallbackTimer = null;
      if (!providerHookCalled && !credentialDelivered && !triggerPending) {
        log("auto-login fallback: starting game sign-in flow");
        triggerPending = true;
      }
    }, 10000);
    return;
  }
  log("activity found, showing dialog in 6s");
  if (VERSION_CFG.version === "0.26.0") {
    let waited = 0;
    const waitTimer = setInterval(function () {
      waited += 500;
      if (boltUnityInitSeen || waited >= 20000) {
        clearInterval(waitTimer);
        log("0.26 dialog timer fired (initSeen=" + boltUnityInitSeen + ")");
        setTimeout(function () {
          log("dialog timer fired");
          Java.perform(function () {
            buildAndShowDialog(activity);
          });
        }, 1000);
      }
    }, 500);
    return;
  }
  setTimeout(function () {
    log("dialog timer fired");
    Java.perform(function () {
      buildAndShowDialog(activity);
    });
  }, 6000);
}

function pollActivity() {
  if (dialogShown) return;
  try {
    if (typeof Java === "undefined" || !Java.available) return;
    Java.perform(function () {
      if (dialogShown) return;
      let activity = null;
      Java.choose("com.google.firebase.MessagingUnityPlayerActivity", {
        onMatch: function (inst) {
          if (activity === null) activity = inst;
        },
        onComplete: function () {},
      });
      if (activity === null) return;
      dialogShown = true;
      onActivityFound(activity);
    });
  } catch (e) {
    log("pollActivity error " + e);
  }
}

setInterval(pollActivity, 1000);
nativeTimer = setInterval(waitNative, 500);
waitNative();
log("so2 gadget script loaded");
