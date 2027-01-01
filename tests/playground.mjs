// Compare the generated module to the native executable from the same sources.
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";

const [, , wasm, native] = process.argv;
const module = new WebAssembly.Module(readFileSync(wasm));
assert.deepEqual(WebAssembly.Module.imports(module), []);

function fresh() {
  const e = new WebAssembly.Instance(module).exports;
  e.__wasm_call_ctors();
  return e;
}

function call(line, data, cap = data === undefined ? 524288 : 262144, inspect = "blush_inspect") {
  const e = fresh();
  const allocate = size => {
    const ptr = e.blood_alloc(Math.max(1, size), 16) >>> 0;
    assert.ok(ptr);
    return ptr;
  };
  const input = value => {
    const bytes = Buffer.from(value);
    const ptr = allocate(bytes.length);
    new Uint8Array(e.memory.buffer, ptr, bytes.length).set(bytes);
    return [ptr, bytes.length];
  };
  const out = allocate(cap);
  const n = data === undefined
    ? e[inspect](...input(line), out, cap)
    : e.blush_filter(...input(line), ...input(data), out, cap);
  if (n === -1) return null;
  assert.ok(Math.abs(n) <= cap);
  const bytes = new Uint8Array(e.memory.buffer, out, Math.abs(n));
  const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  return n < 0 ? JSON.parse(text) : text;
}

function run(args, input = "") {
  const result = spawnSync(native, args, { encoding: "utf8", env: {}, input, timeout: 5000 });
  assert.ifError(result.error);
  assert.ok([0, 1].includes(result.status), result.stderr);
  return result;
}

const failed = "records at /jobs | records each | records where code 1 | records get id";
const history = '{"jobs":[{"id":14,"owner":"local","program":"python3","phase":"Done","code":0,"reason":"finished"},{"id":1,"owner":"local","program":"python3","phase":"Done","code":1,"reason":"finished"}],"next":null,"more":false}';
for (const line of [
  "", failed, "%1.err | @review", "echo 'hello 🌎' | cat", "task verify -- make test",
  "echo \"oops", "wait %", "echo $1", "cd ''", "echo a |", "echo x > ./out",
  "make check && printf ok || echo oops", "echo bad; exit", "b --json tasks",
  "b -c 'printf %s $1' tool value", "blush --native -c 'printf %s $1' tool value",
  "b --id -c run -- bash -c 'echo ok'",
  "task test --wait cell vm work --offline -- make test", "task k cell box lab -- echo --wait",
  "home --scope", "home --expect s1.0123456789abcdef0123456789abcdef && ack ticket",
  "exit '0255'", "exit 256", "exit 0 && true",
  "search", "search \"failed\" %1.err", "output %1.err 24 96", "cell offer review build reviewed",
  "web --json read https://example.org", "web shot", "web --json search \"Blood Browser\"",
  "mcp servers", "mcp tools", "mcp schema notes search", "mcp call notes search --limit 3",
  "printf '{}' | b mcp call notes search -", "mcp call notes search '[]'",
  "echo 3 & %test", "records match /key bad", "records at /~3", "x".repeat(4096),
]) {
  const parsed = JSON.parse(call(line));
  const actual = run(["--json", "parse", line]);
  assert.deepEqual(parsed, JSON.parse(actual.stdout), line);
  assert.equal(actual.status, parsed.diagnostic ? 1 : 0);
}

for (const [line, input] of [
  [failed, history],
  ["records at /results | records each | records get url", '{"results":[{"url":"https://example.org/"}]}'],
  ["records each | records match /code 1 | records count", '[{"code":1},{"code":2}]'],
  ["records get '雪'", '{"雪":"🌎"}'],
  ["records where id 7", '{"id":2}'],
  ["records get x", '{"x":1,"x":2}'],
  ["records each | records get id", '[{"id":1},{}]'],
  ["records", '{}\n{"z":'],
  ["records", '"\\uD800"'],
  ["records each", "{}"],
  ["records count", ""],
  ["records", "0\n".repeat(32768)],
  [Array(8).fill("records").join(" | "), 'true'],
]) {
  const { stages } = JSON.parse(run(["--json", "parse", line]).stdout).line;
  let expected = input;
  for (const [index, args] of stages.entries()) {
    assert.equal(args[0], "records");
    const result = run(args, expected);
    if (result.status) {
      expected = { ...JSON.parse(result.stderr), stage: index + 1 };
      break;
    }
    expected = result.stdout;
  }
  assert.deepEqual(call(line, input), expected, line);
}

// Advice travels separately. The parsed tree, stream errors and copied
// JSON must stay identical to those of a client that never requests it.
const explain = (line, cap = 4096) => call(line, undefined, cap, "blush_explain");
for (const line of [
  "records get | records where code", "records match /state", "wait %41 | tail",
  "inspect --id    # private", "printf 雪 | records where status private",
  "send peer msg invalid || records where code 1", "true || b --id inspect run echo",
  "b --json -c 'echo private'", "blush --id private -lc 'echo private'",
  '"$BLUSH" --json task private', "task private -- $program",
  "task k cell vm work --offline", "task k cell nope secret", "task k cell box lab -- $program",
  "home --expect private && ack ticket", "let bad-name private", "exit 256", "task", "jobs | records paths0", "printf 雪 | | tail", "true && # private",
  "printf 雪 | # private", "printf 'private", 'echo "private', "echo 雪 \\", "true && cat &",
]) {
  const parsed = JSON.parse(call(line));
  const issue = JSON.parse(explain(line));
  const result = run(["--json", "--native", "-c", line]);
  assert.equal(result.status, 1);
  assert.deepEqual(issue, JSON.parse(result.stderr), line);
  assert.equal(parsed.diagnostic.error, issue.error, line);
  assert.ok(issue.hint && !issue.hint.includes("private"));
  assert.deepEqual(call(line, "{"), {error: issue.error});
}
assert.equal(explain("inspect --id", 1), null);
for (const line of ["records where code 1", failed, "records", "", [255], "x".repeat(4097)]) {
  assert.equal(explain(line), "");
}

assert.equal(call(failed, history), "1\n");
assert.equal(call("records where id 7", '{"id":2}'), "");
for (const line of [
  "", "echo hello", "'records'", "records &", "records > file",
  "records < file", "records && records", "records | cat", "cat | records",
  "records paths0", "records git-status", "records | 'records'",
]) {
  // Bad JSON would fail if we ever ran the first stage before preflight.
  assert.equal(call(line, "{").error, "unsupported_pipeline", line);
}
assert.equal(call("records |", "").error, "trailing_pipe");
assert.equal(call(Array(9).fill("records").join(" | "), "").error, "too_many_stages");
assert.equal(call("x".repeat(4097)).error, "input_too_large");
assert.equal(call("records", "雪".repeat(21846)).error, "input_too_large");
assert.equal(call([255]).error, "invalid_utf8");
assert.equal(call("records", [255]).error, "invalid_utf8");
assert.equal(call("records", "42", 1), null);
assert.equal(call("records", "{", 1), null);
assert.equal(call("records", undefined, 1), null);

const limited = fresh();
const pages = limited.memory.buffer.byteLength / 65536;
assert.throws(() => limited.memory.grow(1025 - pages), RangeError);
assert.throws(() => fresh().blush_inspect(0, 1, 0, 1), WebAssembly.RuntimeError);
assert.equal(call("records count", "1\n"), "1\n");
console.log("Playground native parity, import isolation and limits passed.");
