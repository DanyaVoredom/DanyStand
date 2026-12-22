"use strict";
// Frida hook for Standoff 2 0.11.0: bypass Google Play sign-in by returning
// CredentialResult.Success(TokenCredential(TOKEN)) from GoogleCredentialProvider.SignIn.
// TOKEN is read from globalThis.SO2_TOKEN (set by the Python runner).
const TOKEN =
  typeof globalThis.SO2_TOKEN !== "undefined" ? String(globalThis.SO2_TOKEN) : "";

function log(msg) {
  send({ kind: "log", msg: String(msg) });
}

let mainDone = false;

function main(lib) {
  const base = lib.base;
  const exps = {};
  for (const e of lib.enumerateExports()) {
    if (e.name.startsWith("il2cpp_")) exps[e.name] = e.address;
  }
  const needed = [
    "il2cpp_domain_get",
    "il2cpp_domain_get_assemblies",
    "il2cpp_assembly_get_image",
    "il2cpp_class_from_name",
    "il2cpp_object_new",
    "il2cpp_string_new",
  ];
  for (const n of needed) {
    if (!exps[n]) {
      log("missing export " + n);
      return;
    }
  }
  const domain_get = new NativeFunction(
    exps["il2cpp_domain_get"],
    "pointer",
    [],
  );
  const get_assemblies = new NativeFunction(
    exps["il2cpp_domain_get_assemblies"],
    "pointer",
    ["pointer", "pointer"],
  );
  const assembly_get_image = new NativeFunction(
    exps["il2cpp_assembly_get_image"],
    "pointer",
    ["pointer"],
  );
  const class_from_name = new NativeFunction(
    exps["il2cpp_class_from_name"],
    "pointer",
    ["pointer", "pointer", "pointer"],
  );
  const object_new = new NativeFunction(exps["il2cpp_object_new"], "pointer", [
    "pointer",
  ]);
  const string_new = new NativeFunction(exps["il2cpp_string_new"], "pointer", [
    "pointer",
  ]);

  function findClass(ns, name) {
    const domain = domain_get();
    const sizePtr = Memory.alloc(8);
    const asms = get_assemblies(domain, sizePtr);
    const n = sizePtr.readULong().toNumber();
    const nsPtr = Memory.allocUtf8String(ns);
    const namePtr = Memory.allocUtf8String(name);
    for (let i = 0; i < n; i++) {
      const asm = asms.add(i * 8).readPointer();
      const img = assembly_get_image(asm);
      const k = class_from_name(img, nsPtr, namePtr);
      if (!k.isNull()) return k;
    }
    return null;
  }

  const tokenCls = findClass("Axlebolt.Bolt.Auth", "TokenCredential");
  if (!tokenCls) {
    log("TokenCredential class not found");
    return;
  }
  log("TokenCredential class: " + tokenCls);

  const tokenCtor = new NativeFunction(base.add(0xed20dc), "void", [
    "pointer",
    "pointer",
  ]);
  const resultSuccess = new NativeFunction(base.add(0xd081b8), "pointer", [
    "pointer",
  ]);
  const providerCallback = new NativeFunction(base.add(0xd07dfc), "void", [
    "pointer",
    "pointer",
  ]);

  function makeTokenCredential(token) {
    const obj = object_new(tokenCls);
    const str = string_new(Memory.allocUtf8String(token));
    tokenCtor(obj, str);
    return obj;
  }

  let hooked = 0;
  const signInAddr = base.add(0xd09168); // GoogleCredentialProvider.SignIn(Action<CredentialResult>)
  try {
    Interceptor.replace(
      signInAddr,
      new NativeCallback(
        function (self, callback) {
          hooked++;
          log("GoogleCredentialProvider.SignIn hooked, call #" + hooked);
          try {
            const cred = makeTokenCredential(TOKEN);
            const res = resultSuccess(cred);
            providerCallback(self, res);
            log("CredentialResult.Success(TokenCredential) delivered");
          } catch (e) {
            log("hook error: " + e.stack);
          }
        },
        "void",
        ["pointer", "pointer"],
      ),
    );
    log("hooked GoogleCredentialProvider.SignIn at " + signInAddr);
  } catch (e) {
    log("Interceptor.replace failed: " + e.stack);
  }
}

function tryMain() {
  if (mainDone) return;
  const lib = Process.enumerateModules().find(function (m) {
    return m.name === "libil2cpp.so";
  });
  if (!lib) return;
  mainDone = true;
  try {
    main(lib);
  } catch (e) {
    log("main error: " + e.stack);
  }
}

setInterval(tryMain, 150);
tryMain();
