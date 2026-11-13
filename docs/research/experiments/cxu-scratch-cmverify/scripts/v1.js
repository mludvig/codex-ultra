text("TOOLS=" + JSON.stringify(ALL_TOOLS.map(t => t.name)));
text(" GLOBALS=" + JSON.stringify(Object.getOwnPropertyNames(globalThis).filter(k => !/^[A-Z]/.test(k) || k==='ALL_TOOLS')));
text(" now=" + typeof Date.now() + " rnd=" + typeof Math.random() + " console=" + typeof console + " sc=" + typeof structuredClone + " te=" + typeof TextEncoder + " url=" + typeof URL + " fetch=" + typeof fetch + " process=" + typeof process + " require=" + typeof require + " Deno=" + typeof Deno);
