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
  const source = store(line);
  const size = inspect
    ? engine.blush_inspect(source, line.length, out, capacity)
    : engine.blush_filter(source, line.length, store(input), input.length, out, capacity);
  if (size === -1 || Math.abs(size) > capacity) {
    postMessage({error: 'output_too_large'});
    return;
  }

  // Either call can grow memory. Copy the result before reusing its buffer.
  const decoder = new TextDecoder('utf-8', {fatal: true});
  const read = n => decoder.decode(new Uint8Array(engine.memory.buffer, out, n));
  const result = read(Math.abs(size));
  const reply = size < 0 ? JSON.parse(result) : {result};

  // An older cached engine may not have the optional export. Never turn
  // a failed explanation into an engine error or diagnose an input row.
  if (typeof engine.blush_explain === 'function' && !reply.stage && !reply.line) {
    const error = reply.error || (inspect && JSON.parse(result).diagnostic?.error);
    if (error) {
      try {
        const n = engine.blush_explain(source, line.length, out, capacity);
        if (n > 0 && n <= capacity) {
          const advice = JSON.parse(read(n));
          if (advice.error === error) reply.advice = advice;
        }
      } catch { /* The original diagnostic is still usable. */ }
    }
  }
  postMessage(reply);
}
self.onmessage = event => processRequest(event).catch(() => postMessage({error: 'engine_failure'}));
