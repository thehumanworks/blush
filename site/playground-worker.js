'use strict';

// One request per worker. The only fetch is a fixed, same-origin module with no imports.
async function processRequest({data: {line, input, inspect}}) {
  let instance;
  try {
    const response = await fetch('engine.wasm', {mode: 'same-origin', credentials: 'omit', redirect: 'error'});
    if (!response.ok) throw Error();
    ({instance} = await WebAssembly.instantiate(await response.arrayBuffer(), {}));
  } catch {
    postMessage({error: 'engine_unavailable'});
    return;
  }

  const engine = instance.exports;
  engine.__wasm_call_ctors();
  function allocate(size) {
    const ptr = engine.blood_alloc(Math.max(1, size), 16) >>> 0;
    if (!ptr) throw Error();
    return ptr;
  }
  function store(bytes) {
    const ptr = allocate(bytes.length);
    new Uint8Array(engine.memory.buffer, ptr, bytes.length).set(bytes);
    return ptr;
  }

  const capacity = inspect ? 524288 : 262144;
  const out = allocate(capacity);
  const size = inspect
    ? engine.blush_inspect(store(line), line.length, out, capacity)
    : engine.blush_filter(store(line), line.length, store(input), input.length, out, capacity);
  if (size === -1 || Math.abs(size) > capacity) {
    postMessage({error: 'output_too_large'});
    return;
  }

  // The call can grow memory. Only borrow the result after it returns.
  const result = new TextDecoder('utf-8', {fatal: true}).decode(
    new Uint8Array(engine.memory.buffer, out, Math.abs(size))
  );
  postMessage(size < 0 ? JSON.parse(result) : {result});
}
self.onmessage = event => processRequest(event).catch(() => postMessage({error: 'engine_failure'}));
