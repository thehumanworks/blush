'use strict';

const $ = selector => document.querySelector(selector);
const all = selector => [...document.querySelectorAll(selector)];
function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const use = document.createElementNS(svg.namespaceURI, 'use');
  use.setAttribute('href', '#' + name);
  svg.append(use);
  svg.setAttribute('aria-hidden', 'true');
  return svg;
}

const menu = $('#menu');
const nav = $('nav');
function toggleMenu(open) {
  nav.classList.toggle('open', open);
  menu.setAttribute('aria-expanded', String(open));
  $('#overview').inert = open;
  $('.guide').inert = open;
}
menu.hidden = false;
menu.onclick = () => toggleMenu(!nav.classList.contains('open'));
nav.onclick = event => { if (event.target.closest('a')) toggleMenu(false); };
all('.skip, .brand, .version').forEach(link => link.onclick = () => toggleMenu(false));
matchMedia('(max-width: 910px)').onchange = () => toggleMenu(false);
document.body.classList.add('enhanced');

const sections = all('section');
function trackSection() {
  const atEnd = innerHeight + scrollY >= document.documentElement.scrollHeight - 2;
  const active = atEnd ? sections.at(-1) :
    sections.findLast(section => section.getBoundingClientRect().top <= 108) || sections[0];
  const link = nav.querySelector('[href="#' + active.id + '"]');
  if (link.hasAttribute('aria-current')) return;
  nav.querySelector('[aria-current]').removeAttribute('aria-current');
  link.setAttribute('aria-current', 'location');
  if (link.offsetTop < nav.scrollTop || link.offsetTop + link.offsetHeight > nav.scrollTop + nav.clientHeight) {
    nav.scrollTop = link.offsetTop - nav.clientHeight / 2;
  }
}
addEventListener('scroll', trackSection, {passive: true});
addEventListener('resize', trackSection);
trackSection();

const platforms = all('#platforms > div');
const tabs = element('div', '', 'tabs');
function platform(id) {
  platforms.forEach(panel => {
    panel.hidden = panel.id !== id;
    panel.button.setAttribute('aria-pressed', String(!panel.hidden));
  });
}
for (const panel of platforms) {
  const heading = panel.querySelector('h4');
  const button = element('button', heading.textContent);
  button.setAttribute('aria-controls', panel.id);
  button.onclick = () => platform(panel.id);
  tabs.append(button);
  panel.button = button;
  heading.hidden = true;
}
$('#platforms').prepend(tabs);
platform('linux');

function permalink(heading, id) {
  const a = element('a', '', 'permalink');
  a.href = '#' + id;
  a.setAttribute('aria-label', 'Link to ' + heading.textContent);
  a.append(icon('hash'));
  heading.append(a);
}
all('h2,h3').forEach(h => permalink(h, h.id || h.parentElement.id));

// A snippet's copy button always uses the literal source, without chrome or highlighting.
function copyButton(code, line) {
  const source = code.textContent;
  const copy = element('button');
  if (line) copy.setAttribute('aria-label', 'Copy line ' + line);
  const reset = () => copy.replaceChildren(icon('copy'), line ? '' : 'Copy');
  reset();
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(source);
      copy.replaceChildren(icon('check'), line ? '' : 'Copied');
      $('[role=status]').textContent = 'Copied to clipboard';
    } catch {
      getSelection().selectAllChildren(code);
      if (!line) copy.textContent = 'Selected';
      $('[role=status]').textContent = 'Code selected. Copy with your keyboard.';
    }
    setTimeout(reset, 1800);
  };
  return copy;
}

function highlight(code) {
  const source = code.textContent;
  const tokens = /'[^'\n]*'|"[^"\n]*"|(?:\.\/)?blush\b|(^|(?<=\| ))[\w./-]+|--?[\w-]+|%(?:\d+|[A-Za-z_]\w*)(?:\.(?:out|err))?/gm;
  code.replaceChildren();
  let position = 0;
  for (const {0: word, index} of source.matchAll(tokens)) {
    const type = /^['"]/.test(word) ? 'str' : /^-/.test(word) ? 'arg' : 'cmd';
    code.append(source.slice(position, index), element('span', word, type));
    position = index + word.length;
  }
  code.append(source.slice(position));
}

function snippet(pre) {
  const block = element('div', '', 'snippet');
  const bar = element('div', pre.dataset.label || 'Shell', 'code-bar');
  bar.prepend(icon('terminal'));
  const code = pre.querySelector('code');
  pre.replaceWith(block);
  block.append(bar, pre);
  // Blush accepts a single pasted command. Shell heredocs must stay intact.
  if (pre.dataset.label === 'Blush prompt' && code.textContent.includes('\n')) {
    pre.replaceChildren();
    code.textContent.split('\n').forEach((text, index) => {
      const row = element('span', '', 'prompt-row');
      const line = element('code', text);
      highlight(line);
      row.append(line, copyButton(line, index + 1));
      pre.append(row);
    });
  } else {
    highlight(code);
    bar.append(copyButton(code));
  }
}
all('pre').forEach(snippet);

function revealAnchor() {
  const target = document.getElementById(location.hash.slice(1));
  if (!target) return;
  if (platforms.includes(target)) platform(target.id);
  for (let panel = target.closest('details'); panel; panel = panel.parentElement.closest('details')) {
    panel.open = true;
  }
  target.scrollIntoView();
  trackSection();
}
addEventListener('hashchange', revealAnchor);
if (location.hash) revealAnchor();

// Index a heading together with its own text and examples, up to the next heading.
const index = all('h1,h2,h3,h4').map(heading => {
  const title = heading.tagName === 'H1' ? 'Overview' : heading.textContent;
  const section = heading.closest('section');
  const context = heading.matches('h3,h4') ? section.querySelector('h2').textContent : 'Guide';
  let body = '';
  for (let node = heading.nextElementSibling; node && node.tagName !== 'H3'; node = node.nextElementSibling) {
    body += ' ' + node.textContent;
  }
  return {id: heading.id || heading.parentElement.id || section.id, title, context, body};
});

function usage(entry) {
  if (entry.forms) return entry.forms.map(form => (entry.kind === 'cli' ? 'blush ' : '') + form).join('\n');
  if (entry.name === 'home') return 'home [--cursor | --since CURSOR | --wait CURSOR TIMEOUT_MS]';
  if (entry.name === 'help' || entry.name === 'describe') return entry.name + ' [NAME]\n' + entry.name + ' records OPERATION';
  function signature(args) {
    let brackets = 0;
    const words = args.map(arg => {
      const choices = arg.choices.length ? arg.choices : [arg.name.toUpperCase()];
      let name = choices.concat(arg.hints).join('|');
      if (arg.variadic) name += '...';
      if (arg.required) return name;
      brackets++;
      return '[' + name;
    });
    return words.join(' ') + ']'.repeat(brackets);
  }
  const operation = op => (op.operation + ' ' + signature(op.arguments)).trim();
  if (entry.operations) return entry.name + ' [' + entry.operations.map(operation).join(' | ') + ']';
  if (entry.operation) return entry.command + ' ' + operation(entry);
  const name = entry.kind === 'cli' ? 'blush ' + entry.name : entry.name;
  const base = (name + ' ' + signature(entry.arguments)).trim();
  if (entry.arguments_with_option.length) {
    const forms = entry.options.map(flag => {
      const form = entry.option_forms?.find(item => item.option === flag);
      const suffix = name === 'let' && flag === '--any' ? ' [--except JOB...]' : '';
      return name + ' ' + flag + ' ' + signature(form?.arguments || entry.arguments_with_option) + suffix;
    });
    return [base, ...forms].join('\n');
  }
  if (entry.options.length) return name + ' [' + entry.options.join('|') + '] ' + signature(entry.arguments);
  return base;
}

function addCommand(parent, entry) {
  const title = entry.operation ? entry.command + ' ' + entry.operation : entry.name;
  const kind = entry.operation ? 'operation' : entry.kind;
  const details = element('details');
  details.id = 'cmd-' + title.replace(' ', '-');
  const summary = element('summary');
  summary.append(element('code', title));
  permalink(summary, details.id);
  summary.append(element('small', kind));
  details.append(summary, element('p', entry.summary));
  const info = element('dl');
  const syntax = element('dd');
  syntax.append(element('code', usage(entry)));
  info.append(element('dt', 'Usage'), syntax);
  for (const [label, value] of [
    ['Input', entry.input], ['Output', entry.output],
    entry.operation ? ['Errors', entry.errors.join(', ')] : ['Effects', entry.effects.join(', ') || 'none']
  ]) info.append(element('dt', label), element('dd', value));
  const example = element('pre');
  example.dataset.label = entry.operation ? 'Blush pipeline' : ['cli','external'].includes(entry.kind) ? 'Shell' : 'Blush prompt';
  example.append(element('code', entry.example));
  details.append(info, example);
  snippet(example);
  if (entry.shell_example) {
    if (entry.shell_note) details.append(element('p', entry.shell_note));
    const shell = element('pre');
    shell.append(element('code', entry.shell_example));
    details.append(shell);
    snippet(shell);
  }
  parent.append(details);
  if (location.hash === '#' + details.id) revealAnchor();
  index.push({id: details.id, title, context: 'Command · ' + kind, body: details.textContent});
  for (const op of entry.operations || []) addCommand(details, op);
}

async function loadCommands() {
  const response = await fetch('catalog.json');
  if (!response.ok) throw Error('Catalog unavailable');
  for (const entry of await response.json()) addCommand($('#catalog'), entry);
  if (location.hash === '#releases' || location.hash === '#trust' || $('#trust').contains($(':target'))) revealAnchor();
  if (dialog.open) results();
}
loadCommands().catch(() => {
  $('#catalog').append(element('p', 'Couldn’t load the catalog here. Open the JSON link above or run ./blush --json describe.'));
});

const dialog = $('dialog');
const input = $('input');
const search = $('#search');
const list = $('#results');
function results() {
  const query = input.value.trim().toLowerCase();
  const terms = query.split(/\s+/);
  list.replaceChildren();
  function rank(item) {
    const title = item.title.toLowerCase();
    if (title === query) return 0;
    if (title.startsWith(query)) return 1;
    if (title.includes(query)) return 2;
    return 3;
  }
  const matches = index.filter(item => {
    const text = [item.title, item.body, item.context].join(' ').toLowerCase();
    return terms.every(word => text.includes(word));
  }).sort((a, b) => rank(a) - rank(b));
  $('#count').textContent = matches.length + (matches.length === 1 ? ' result' : ' results');
  for (const item of matches) {
    const a = element('a', item.title);
    a.href = '#' + item.id;
    a.append(element('span', item.context));
    a.onclick = () => {
      dialog.close();
      if (a.hash === location.hash) revealAnchor();
    };
    list.append(a);
  }
  if (!matches.length) list.append(element('p', 'No matches. Try “jobs”, “stdin” or “mail”.'));
  list.scrollTop = 0;
}
search.hidden = false;
if (/Mac|iPad|iPhone/.test(navigator.platform)) $('#search kbd').textContent = '⌘ K';
search.onclick = () => {
  toggleMenu(false);
  input.value = '';
  results();
  dialog.showModal();
  input.focus({preventScroll: true});
};
dialog.onclick = event => { if (event.target === dialog) dialog.close(); };
input.oninput = results;
input.onkeydown = event => {
  if (event.key === 'Enter') {
    event.preventDefault();
    list.firstElementChild?.click();
  }
};
document.addEventListener('keydown', event => {
  const key = event.key;
  if (dialog.open) {
    if (key === 'Escape') {
      event.preventDefault();
      dialog.close();
    } else if (key === 'ArrowDown' || key === 'ArrowUp') {
      event.preventDefault();
      const current = document.activeElement;
      if (key === 'ArrowDown') (current.nextElementSibling?.matches('a') ? current.nextElementSibling : list.querySelector('a'))?.focus();
      else (current.previousElementSibling?.matches('a') ? current.previousElementSibling : input).focus();
    }
  } else if (key === 'Escape' && nav.classList.contains('open')) {
    toggleMenu(false);
    menu.focus({preventScroll: true});
  } else if (key === '/' || ((event.metaKey || event.ctrlKey) && key.toLowerCase() === 'k')) {
    event.preventDefault();
    search.click();
  }
});
