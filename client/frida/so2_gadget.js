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
  timeScaleSetter: null,
  base: null,
  frameHook: null,
  googleReplacement: null,
};

let currentToken = loadSavedToken();
let savedToken = currentToken !== null;
let triggerPending = false;
let triggering = false;
let pendingProvider = null;
let providerHookCalled = false;
let credentialDelivered = false;
let authWatchActive = false;
let authWatchStartedAt = 0;
let authSaved = false;
let timeHook = null;
let frameHookFired = false;
let fallbackTimer = null;
let currentActivity = null;
let touchHookInstalled = false;
let lastMenuGesture = 0;
let menuDialog = null;
let menuPollTimer = null;
let menuOpening = false;
let pendingTimeScale = null;
const CHEAT_HOOKS = { infinityAmmo: false, noRecoil: false, freezeMatch: false };
const cheat = {
  infinityAmmo: false,
  noRecoil: false,
  fastTime: false,
  freezeMatch: false,
  timeScale: 1.0,
};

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
      const asm = asms.add(i * 8).readPointer();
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
    const len = p.add(0x10).readS32();
    if (len < 0 || len > 256) return null;
    if (len === 0) return "";
    return p.add(0x14).readUtf16String(len);
  } catch (e) {
    return null;
  }
}

let lastLoggedDns = null;

function forceServerHost(reason) {
  try {
    if (!NATIVE.boltPlayerApiInstance || !NATIVE.stringNew) return false;
    const inst = NATIVE.boltPlayerApiInstance(ptr(0));
    if (inst === null || inst.isNull()) return false;
    const dnsPtr = inst.add(0x18).readPointer();
    const ipPtr = inst.add(0x10).readPointer();
    const curDns = readIl2CppString(dnsPtr);
    const curIp = readIl2CppString(ipPtr);
    if (curDns !== SERVER_HOST || curIp !== SERVER_HOST) {
      const hostPtr = NATIVE.stringNew(Memory.allocUtf8String(SERVER_HOST));
      inst.add(0x18).writePointer(hostPtr);
      inst.add(0x10).writePointer(hostPtr);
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
      return true;
    }
    return false;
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

function applyPendingTimeScale() {
  if (pendingTimeScale === null || NATIVE.timeScaleSetter === null) return;
  const v = pendingTimeScale;
  pendingTimeScale = null;
  try {
    NATIVE.timeScaleSetter(v);
    log("timeScale set to " + v);
  } catch (e) {
    log("timeScale error " + e);
  }
}

function attachCheatHooksForState() {
  const base = NATIVE.base;
  if (!base) return;
  if (cheat.infinityAmmo && !CHEAT_HOOKS.infinityAmmo) {
    try {
      Interceptor.attach(base.add(0xd747a0), {
        onEnter: function (args) {
          try {
            args[0].add(0xf0).writeU8(cheat.infinityAmmo ? 1 : 0);
          } catch (e) {}
        },
      });
      Interceptor.attach(base.add(0xd746f8), {
        onEnter: function (args) {
          this.gun = args[0];
        },
        onLeave: function (retval) {
          try {
            if (
              cheat.infinityAmmo &&
              this.gun !== null &&
              !this.gun.isNull() &&
              this.gun.add(0xf0).readU8() !== 0
            ) {
              retval.replace(ptr(30));
            }
          } catch (e) {}
        },
      });
      CHEAT_HOOKS.infinityAmmo = true;
      log("cheat hook installed: infinity ammo");
    } catch (e) {
      log("infinity ammo hook error " + (e.stack || e));
    }
  }
  if (cheat.noRecoil && !CHEAT_HOOKS.noRecoil) {
    try {
      Interceptor.attach(base.add(0xd7731c), {
        onEnter: function (args) {
          this.recoilRef = args[1];
        },
        onLeave: function () {
          if (!cheat.noRecoil) return;
          try {
            const ref = this.recoilRef;
            if (ref === null || ref.isNull()) return;
            const obj = ref.readPointer();
            if (obj.isNull()) return;
            obj.add(0x10).writeFloat(0);
            obj.add(0x14).writeFloat(0);
            obj.add(0x18).writeFloat(0);
            obj.add(0x1c).writeFloat(0);
            obj.add(0x20).writeFloat(0);
          } catch (e) {}
        },
      });
      CHEAT_HOOKS.noRecoil = true;
      log("cheat hook installed: no recoil");
    } catch (e) {
      log("no recoil hook error " + (e.stack || e));
    }
  }
  if (cheat.freezeMatch && !CHEAT_HOOKS.freezeMatch) {
    try {
      Interceptor.attach(base.add(0xce9c88), {
        onEnter: function (args) {
          this.state = args[0];
        },
        onLeave: function (retval) {
          if (!cheat.freezeMatch) return;
          try {
            const duration = this.state.add(0x10).readDouble();
            if (duration > 30) retval.replace(0);
          } catch (e) {}
        },
      });
      CHEAT_HOOKS.freezeMatch = true;
      log("cheat hook installed: freeze timer");
    } catch (e) {
      log("freeze timer hook error " + (e.stack || e));
    }
  }
}

function showCheatHint() {
  const act = currentActivity;
  if (act === null) return;
  Java.scheduleOnMainThread(function () {
    try {
      const Toast = Java.use("android.widget.Toast");
      const JString = Java.use("java.lang.String");
      Toast.makeText(
        act,
        JString.$new("DanyStand: 3 пальца (удержать) = меню читов"),
        Toast.LENGTH_LONG.value,
      ).show();
    } catch (e) {
      log("cheat hint error " + e);
    }
  });
}

function openCheatMenu(activity) {
  if (menuOpening) return;
  if (menuDialog !== null) {
    try {
      if (menuDialog.isShowing()) return;
    } catch (e) {}
    menuDialog = null;
  }
  menuOpening = true;
  Java.scheduleOnMainThread(function () {
    try {
      const AlertDialogBuilder = Java.use("android.app.AlertDialog$Builder");
      const LinearLayout = Java.use("android.widget.LinearLayout");
      const CheckBox = Java.use("android.widget.CheckBox");
      const JString = Java.use("java.lang.String");
      const jstr = function (v) {
        return JString.$new(String(v));
      };
      const labels = [
        "Бесконечные патроны",
        "Без отдачи и разброса",
        "Ускорение времени x2",
        "Заморозка таймера матча (free roam)",
      ];
      const keys = ["infinityAmmo", "noRecoil", "fastTime", "freezeMatch"];
      const builder = AlertDialogBuilder.$new(activity);
      builder.setTitle(jstr("DanyStand: чит-меню"));
      const layout = LinearLayout.$new(activity);
      layout.setOrientation(1);
      const boxes = [];
      for (let i = 0; i < labels.length; i++) {
        const box = CheckBox.$new(activity);
        box.setText(jstr(labels[i]));
        box.setChecked(!!cheat[keys[i]]);
        layout.addView(box);
        boxes.push({ box: box, key: keys[i] });
      }
      builder.setView(layout);
      builder.setPositiveButton(jstr("Закрыть"), null);
      builder.setCancelable(false);
      const dlg = builder.create();
      dlg.setCanceledOnTouchOutside(false);
      dlg.show();
      menuDialog = dlg;
      log("cheat menu shown");
      if (menuPollTimer !== null) clearInterval(menuPollTimer);
      let busy = false;
      let lastState = JSON.stringify(cheat);
      menuPollTimer = setInterval(function () {
        if (busy) return;
        busy = true;
        Java.perform(function () {
          try {
            if (!dlg.isShowing()) {
              clearInterval(menuPollTimer);
              menuPollTimer = null;
              menuDialog = null;
              menuOpening = false;
              busy = false;
              return;
            }
            for (let i = 0; i < boxes.length; i++) {
              cheat[boxes[i].key] = !!boxes[i].box.isChecked();
            }
            const ts = cheat.fastTime ? 2.0 : 1.0;
            if (Math.abs(ts - cheat.timeScale) > 0.001) {
              cheat.timeScale = ts;
              pendingTimeScale = ts;
            }
            attachCheatHooksForState();
            const state = JSON.stringify(cheat);
            if (state !== lastState) {
              lastState = state;
              log("cheat state " + state);
            }
          } catch (e) {
            log("cheat poll error " + e);
          }
          busy = false;
        });
      }, 200);
    } catch (e) {
      log("openCheatMenu error " + (e.stack || e));
      menuOpening = false;
    }
  });
}

let menuHoldTimer = null;
let menuHoldArmed = false;

function cancelMenuHold() {
  menuHoldArmed = false;
  if (menuHoldTimer !== null) {
    clearTimeout(menuHoldTimer);
    menuHoldTimer = null;
  }
}

function installMenuTouchHook(activity) {
  if (touchHookInstalled) return;
  try {
    const Activity = Java.use(
      "com.google.firebase.MessagingUnityPlayerActivity",
    );
    const orig = Activity.dispatchTouchEvent;
    Activity.dispatchTouchEvent.implementation = function (ev) {
      try {
        const action = ev.getActionMasked();
        const count = ev.getPointerCount();
        if ((action === 0 || action === 5) && count >= 3) {
          if (!menuHoldArmed) {
            menuHoldArmed = true;
            const act = this;
            menuHoldTimer = setTimeout(function () {
              menuHoldTimer = null;
              if (!menuHoldArmed) return;
              menuHoldArmed = false;
              if (Date.now() - lastMenuGesture < 1000) return;
              lastMenuGesture = Date.now();
              log("3-finger hold menu gesture");
              openCheatMenu(act);
            }, 900);
          }
        } else if (
          action === 1 ||
          action === 3 ||
          action === 6 ||
          count < 3
        ) {
          cancelMenuHold();
        }
      } catch (e) {
        log("touch hook error " + e);
      }
      return orig.call(this, ev);
    };
    touchHookInstalled = true;
    log("cheat menu touch hook installed");
  } catch (e) {
    log("installMenuTouchHook error " + e);
  }
}

function deliverCredential(providerSelf) {
  const token = currentToken;
  credentialDelivered = true;
  authWatchActive = true;
  authWatchStartedAt = Date.now();
  log("deliverCredential token len=" + (token ? token.length : -1));
  const cred = makeTokenCredential(token);
  const res = NATIVE.resultSuccess(cred, ptr(0));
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
    const inst = NATIVE.boltPlayerApiInstance(ptr(0));
    if (!inst.isNull()) {
      const ticket = inst.add(0xa8).readPointer();
      if (!ticket.isNull()) {
        const len = ticket.add(0x10).readS32();
        if (len > 0) {
          log("auth confirmed, ticket len=" + len);
          authSaved = true;
          authWatchActive = false;
          if (currentToken) saveToken(currentToken);
          setTimeout(function () {
            showCheatHint();
          }, 1500);
        }
      }
    }
  } catch (e) {
    // BoltPlayerApi instance is not ready yet; keep waiting for the next frame.
  }
}

function onUnityFrame() {
  try {
    applyPendingTimeScale();
  } catch (e) {}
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
    checkAuthSaved();
  }
}

function ensureTimeHook() {}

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
    forceServerHost("triggerLogin");
    const bm = NATIVE.boltManagerInstance(ptr(0));
    log("BoltManager.Instance=" + bm);
    if (bm.isNull()) {
      triggering = false;
      return;
    }
    const am = bm.add(0x40).readPointer();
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
  const tokenCls = findClass(
    classFromName,
    getAssemblies,
    assemblyGetImage,
    domainGet,
    "Axlebolt.Bolt.Auth",
    "TokenCredential",
  );
  log("TokenCredential class=" + tokenCls);
  if (!tokenCls) return false;
  NATIVE.tokenCls = tokenCls;
  const base = lib.base;
  NATIVE.tokenCtor = new NativeFunction(base.add(0xed20dc), "void", [
    "pointer",
    "pointer",
    "pointer",
  ]);
  NATIVE.resultSuccess = new NativeFunction(base.add(0xd081b8), "pointer", [
    "pointer",
    "pointer",
  ]);
  NATIVE.providerBaseSignIn = new NativeFunction(base.add(0xd07d64), "void", [
    "pointer",
    "pointer",
    "pointer",
  ]);
  NATIVE.providerCallback = new NativeFunction(base.add(0xd07dfc), "void", [
    "pointer",
    "pointer",
    "pointer",
  ]);
  NATIVE.boltManagerInstance = new NativeFunction(
    base.add(0xd0a01c),
    "pointer",
    ["pointer"],
  );
  NATIVE.boltPlayerApiInstance = new NativeFunction(
    base.add(0xec3d0c),
    "pointer",
    ["pointer"],
  );
  NATIVE.accountClick = new NativeFunction(base.add(0xd07820), "void", [
    "pointer",
    "int",
    "pointer",
  ]);
  NATIVE.unityFrameAddr = base.add(0x1d5d6e0);
  NATIVE.timeScaleSetter = new NativeFunction(base.add(0x1c9efd8), "void", [
    "float",
  ]);
  NATIVE.base = base;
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
    Interceptor.attach(base.add(0x1d5c414), {
      onLeave: function () {
        forceServerHost("BoltUnityApi.Init");
      },
    });
  } catch (e) {
    log("BoltUnityApi.Init hook error " + e);
  }

  NATIVE.googleReplacement = new NativeCallback(
    function (self, callback) {
      providerHookCalled = true;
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
  Interceptor.replace(base.add(0xd09168), NATIVE.googleReplacement);
  log("GoogleCredentialProvider.SignIn replaced");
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
  installMenuTouchHook(activity);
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
