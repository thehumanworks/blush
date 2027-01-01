'use strict';

(() => {
  if (!window.Worker || !window.WebAssembly || !window.TextEncoder) return;
  const get = id => document.getElementById('play-' + id);
  const tool = get('tool');
  const line = get('line');
  const data = get('data');
  const expand = get('expand');
  const run = get('run');
  const inspect = get('inspect');
  const status = get('status');
  const note = get('note');
  const result = get('result');
  const copy = get('copy-result');
  const encoder = new TextEncoder();
  const warning = document.createElement('div');
  warning.id = 'play-warning';
  let worker;
  let timeout;
  let source;

  function stop() {
    clearTimeout(timeout);
    worker?.terminate();
    worker = null;
    run.querySelector('span').textContent = 'Run filters';
    inspect.removeAttribute('aria-disabled');
  }

  function show(title, text, state = 'idle') {
    stop();
    warning.remove();
    status.textContent = title;
    note.textContent = title === 'Output' ? '' : [title, (state === 'error' || text.length < 240) && text].filter(Boolean).join('. ');
    result.dataset.state = state;
    result.textContent = text;
    result.scrollTop = 0;
    copy.hidden = true;
    source = null;
  }

  function idle() {
    show('Output', 'Run the filters to see the matching rows.');
  }

  function hint(error, advice) {
    if (error === 'unsupported_syntax' && line.value.includes('\n')) return 'Keep the pipeline on one line.';
    if (advice?.hint) return advice.hint;
    if (error === 'trailing_pipe') return 'Add a stage after | or remove the pipe.';
    return '';
  }

  function failure({error, stage, line, advice}) {
    const hints = {
      engine_failure: 'Blush stopped processing this input. Try a smaller example.',
      engine_unavailable: 'Couldn’t load Blush. Retry or use the terminal example below.',
      unsupported_pipeline: 'Run only records filters here. Paste job data into JSON Lines instead of running jobs. Try Inspect syntax for other commands.',
      too_many_stages: 'Use at most 8 filter stages.',
      output_too_large: 'Try fewer rows or a shorter pipeline.',
      invalid_json: line ? 'Each line entering this stage must be a single JSON value.' : 'Check the JSON value in the command arguments.',
      missing_field: 'Check the key or JSON Pointer on this row.',
      expected_array: 'Each input row to records each must be an array.',
      usage: 'Check the command and its arguments with Inspect syntax.'
    };
    const location = [stage && 'Stage ' + stage, line && 'Row ' + line].filter(Boolean);
    if (advice?.byte != null) location.push('UTF-8 byte ' + advice.byte);
    show(location.join(' · ') || 'Error', error + '\n' + (hint(error, advice) || hints[error] || 'Check the pipeline and try again.'), 'error');
  }

  function syntax(text, advice) {
    const report = JSON.parse(text);
    const {line, following, diagnostic} = report;
    if (diagnostic) {
      const {error, start, end, incomplete} = diagnostic;
      // A parser span can include a trailing comment. Prefer the precise
      // insertion point, and leave a command-wide error unpositioned.
      let message = error;
      if (!advice) message += ' · UTF-8 byte range [' + start + ', ' + end + ')';
      else if (advice.byte != null) message += ' · UTF-8 byte ' + advice.byte;
      show(incomplete ? 'Incomplete syntax' : 'Syntax error', [message, hint(error, advice)].filter(Boolean).join('\n'), 'error');
    } else {
      show('Parsed only · Nothing ran', '', 'syntax');
    }
    const stages = document.createElement('ol');
    const labels = {
      And: '&& On success', Or: '|| On failure', Pipe: '| Pipe into',
      Read: '< Read from', Write: '> Write to', Append: '>> Append to', Background: '& Background'
    };
    function label(kind) {
      const span = document.createElement('span');
      span.textContent = labels[kind] || kind;
      return span;
    }
    for (const {line: pipeline, operator} of [{line}, ...following]) {
      for (const [index, args] of pipeline.stages.entries()) {
        const item = document.createElement('li');
        const before = index ? pipeline.operators[index - 1] : operator;
        if (before) item.append(label(before.kind), ' ');
        item.append(JSON.stringify(args));
        for (const target of pipeline.targets) {
          if (target.stage !== index) continue;
          const kind = target.operator.kind;
          const path = kind === 'Read' ? pipeline.files.input : pipeline.files.output;
          item.append(' ', label(kind), ' ', JSON.stringify(path));
        }
        if (pipeline.background && index === pipeline.stages.length - 1) item.append(' ', label('Background'));
        stages.append(item);
      }
    }
    if (stages.childElementCount) result.append(stages);
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    const raw = document.createElement('div');
    summary.textContent = 'Parser JSON';
    raw.textContent = JSON.stringify(report, null, 2);
    details.append(summary, raw);
    details.ontoggle = () => { if (details.open) result.scrollIntoView({block: 'nearest'}); };
    result.append(details);
    return raw;
  }

  function receive(response, parse) {
    if (response.error) return failure(response);
    const text = response.result;
    if (parse) {
      source = syntax(text, response.advice);
    } else {
      if (!text) return show('0 rows', 'The filters produced no output.');
      const rows = text.split('\n').length - 1;
      show(rows + (rows === 1 ? ' row' : ' rows'), text, 'output');
      source = result;
    }
    copy.querySelector('span').textContent = parse ? 'Copy JSON' : 'Copy output';
    copy.hidden = false;
  }

  // A textarea with thousands of short lines can stall layout before a worker
  // ever starts. Check the entire edit before insertion and again before use.
  function fits(field, text) {
    const [bytes, rows] = field === data ? [65536, 2048] : [4096, 8];
    if (text.length > bytes || encoder.encode(text).length > bytes) return false;
    // A terminating newline belongs to the last row.
    return text.split('\n', rows + 2).length <= rows + Number(text.endsWith('\n'));
  }

  function tooLarge(field, blocked = false) {
    const hint = field === data ? 'Use up to 2,048 JSON rows and 64 KiB.'
      : 'Use up to 8 lines of syntax and 4 KiB.';
    show('Input too large', 'input_too_large\n' + hint, 'error');
    if (blocked) {
      // On narrow screens the output can be below both editors.
      warning.textContent = 'Edit blocked. ' + hint;
      field.before(warning);
      warning.scrollIntoView({block: 'nearest'});
    }
  }

  function guardEdit(event, text) {
    const field = event.target;
    if (field !== line && field !== data) return;
    // Normalize CRLF as the textarea will. Limit work even for huge pastes.
    if (text.length <= 2 * 65536) {
      const insert = text.replace(/\r\n?/g, '\n');
      const value = field.value;
      if (event.type === 'drop') {
        // Drops need not replace the selection. Check both possible endings
        // because inserting after a final newline can add another row.
        if (fits(field, value + insert) && fits(field, insert + value)) return;
      } else {
        const edit = value.slice(0, field.selectionStart) + insert + value.slice(field.selectionEnd);
        if (fits(field, edit)) return;
      }
    }
    event.preventDefault();
    tooLarge(field, true);
  }

  // Keep focus on the initiating control. Reveal the answer on short screens
  // only if the user is still looking at the playground.
  function reveal(withExample = false) {
    const field = document.activeElement;
    const controls = field === data || field === line ? [field, run] : [run];
    if (controls.some(control => {
      const {top, bottom} = control.getBoundingClientRect();
      return bottom > 0 && top < innerHeight;
    })) (withExample ? get('fallback') : result).scrollIntoView({block: 'nearest'});
  }

  function start(parse) {
    if (worker) return show('Cancelled', 'Run again when ready.');
    const input = parse ? '' : data.value;
    if (!fits(line, line.value)) return tooLarge(line);
    if (!fits(data, input)) return tooLarge(data);
    if (!line.value.trim()) return show('Empty pipeline', 'Enter a Blush line.', 'error');
    const request = {inspect: parse, line: encoder.encode(line.value), input: encoder.encode(input)};

    show('Working…', 'Loading Blush in this tab.');
    try {
      const task = new Worker('playground-worker.js');
      worker = task;
      run.querySelector('span').textContent = 'Cancel';
      inspect.setAttribute('aria-disabled', 'true');
      timeout = setTimeout(() => {
        show('Timed out', 'Stopped after 10 seconds. Try a smaller input or use the terminal example below.', 'error');
        reveal(true);
      }, 10000);
      task.onmessage = event => {
        if (task !== worker) return;
        receive(event.data, parse);
        reveal(event.data.error?.startsWith('engine_'));
      };
      task.onerror = () => {
        if (task !== worker) return;
        failure({error: 'engine_unavailable'});
        reveal(true);
      };
      task.postMessage(request);
    } catch {
      failure({error: 'engine_unavailable'});
      reveal(true);
    }
  }

  async function copyText(button, node) {
    const label = button.querySelector('span');
    const original = node === line ? 'Copy' : node === result ? 'Copy output' : 'Copy JSON';
    clearTimeout(button.reset);
    try {
      await navigator.clipboard.writeText(node === line ? line.value : node.textContent);
      label.textContent = 'Copied';
      note.textContent = node === line ? 'Pipeline copied' : 'Result copied';
    } catch {
      if (node === line) line.select();
      else {
        if (node.closest('details')) node.closest('details').open = true;
        getSelection().selectAllChildren(node);
      }
      label.textContent = 'Selected';
      note.textContent = 'Selected. Copy manually.';
    }
    button.reset = setTimeout(() => { if (node === line || node === source) label.textContent = original; }, 1800);
  }

  expand.onclick = () => {
    const open = expand.getAttribute('aria-expanded') !== 'true';
    expand.setAttribute('aria-expanded', open);
    expand.textContent = open ? 'Shrink' : 'Expand';
  };
  run.onclick = () => start(false);
  inspect.onclick = () => { if (!worker) start(true); };
  get('copy').onclick = event => copyText(event.currentTarget, line);
  copy.onclick = () => copyText(copy, source);
  get('reset').onclick = () => {
    line.value = line.defaultValue;
    data.value = data.defaultValue;
    idle();
  };
  tool.onpaste = event => guardEdit(event, event.clipboardData.getData('text/plain'));
  tool.ondrop = event => guardEdit(event, event.dataTransfer.getData('text/plain'));
  tool.onbeforeinput = event => {
    if (!event.cancelable || !event.inputType.startsWith('insert')) return;
    if (event.inputType === 'insertLineBreak') guardEdit(event, '\n');
    else if (event.data) guardEdit(event, event.data);
  };
  tool.oninput = () => { if (status.textContent !== 'Output') idle(); };
  tool.onkeydown = event => {
    // A JSON Pointer starts with the documentation search shortcut.
    if (event.key === '/' && event.target.matches('textarea')) event.stopPropagation();
    if (worker && event.key === 'Escape') show('Cancelled', 'Run again when ready.');
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && !event.isComposing) {
      event.preventDefault();
      if (!worker) start(false);
    }
  };
  if (/Mac|iPad|iPhone/.test(navigator.platform)) tool.querySelector('kbd').textContent = '⌘ Enter';
  idle();
  get('requirements').hidden = true;
  tool.hidden = false;
})();
