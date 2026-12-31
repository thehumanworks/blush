// Each row is a strand in the stream. The vertex shader projects its depth,
// moving sparks and a light pulse toward the output side of the prompt.
(() => {
  const hero = document.querySelector('#overview');
  const search = document.querySelector('dialog');
  const canvas = document.querySelector('#hero-art canvas');
  const drop = document.querySelector('#hero-art img');
  const button = document.querySelector('#motion');
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  if (reduce.matches || navigator.connection?.saveData || matchMedia('(forced-colors: active)').matches) return;

  const vertex = `
    attribute vec4 point;
    uniform vec2 size;
    uniform vec2 pointer;
    uniform float center, scale, time;
    varying vec3 tint;

    void main() {
      float t = time * 0.43;
      float seed = point.z;
      bool spark = point.w > 0.0;
      float u = fract(point.x + time * (spark ? 0.05 + seed * 0.08 : 0.012));
      float x = (u - center) * size.x / size.y;
      float row = point.y;
      float depth = cos(row * 3.8 + x * 3.9 - t * 0.68);
      float twist = x * 4.1 - t * 0.53 + row * 1.85;
      float spread = smoothstep(0.04, 0.96, abs(x));
      float y = (0.066 + spread * 0.14) * sin(twist)
              + 0.066 * cos(x * 5.6 + t + row * 0.75)
              + row * spread * 0.152 + x * 0.075 - 0.04;
      y += (seed - 0.5) * (spark ? point.w * 0.58 : 0.003);
      y = y / (1.14 - depth * 0.19);
      vec2 delta = vec2(x, y) - pointer;
      float influence = exp(-dot(delta, delta) * 9.0);
      y -= delta.y * influence * 0.64;
      gl_Position = vec4(u * 2.0 - 1.0, y * 2.0, 0.0, 1.0);

      float pulse = pow(0.5 + 0.5 * cos(x * 6.0 - t * 4.0 + row), 6.0);
      float focus = 0.5 + depth * 0.5;
      float open = smoothstep(0.19, 0.41, abs(x) * size.y / scale);
      float light = open * (0.58 + pulse * 0.65 + influence + focus * 0.58);
      vec3 ruby = mix(vec3(0.68, 0.014, 0.075), vec3(1.0, 0.26, 0.30), focus);
      if (spark) {
        gl_PointSize = (1.5 + 4.5 * point.w * point.w) * size.y / 500.0;
        tint = mix(ruby, vec3(1.0, 0.53, 0.47), point.w * point.w) * point.w * light * 0.82;
      } else {
        gl_PointSize = (1.7 + focus * 1.6) * size.y / 500.0;
        tint = ruby * (0.12 + 0.3 * seed * seed) * light;
      }
    }
  `;
  const fragment = `
    precision mediump float;
    varying vec3 tint;
    void main() {
      vec2 d = gl_PointCoord * 2.0 - 1.0;
      float weight = max(0.0, 1.0 - dot(d, d));
      gl_FragColor = vec4(tint * weight * weight, 1.0);
    }
  `;

  let gl, program, frame, count, clock, cursor;
  let visible = false, paused = false, elapsed = 0, last = 0;
  let manualPause = false;
  let x = -10, y = 0;
  const pointer = {x, y};

  function initialize() {
    gl = canvas.getContext('webgl', {alpha: false, antialias: false, depth: false});
    if (!gl) return;
    program = gl.createProgram();
    for (const [type, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
      const shader = gl.createShader(type);
      gl.shaderSource(shader, text);
      gl.compileShader(shader);
      gl.attachShader(program, shader);
      gl.deleteShader(shader);
    }
    gl.linkProgram(program);
    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return;
    gl.useProgram(program);
    clock = gl.getUniformLocation(program, 'time');
    cursor = gl.getUniformLocation(program, 'pointer');
    const data = [];
    for (let row = -25; row <= 25; row++) {
      for (let i = 0; i < 720; i++) data.push(i / 720, row / 25, Math.random(), 0);
    }
    for (let i = 0; i < 1500; i++) {
      data.push(Math.random(), Math.random() * 2 - 1, Math.random(), Math.random());
    }
    count = data.length / 4;
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.STATIC_DRAW);
    const point = gl.getAttribLocation(program, 'point');
    gl.enableVertexAttribArray(point);
    gl.vertexAttribPointer(point, 4, gl.FLOAT, false, 0, 0);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);
    button.hidden = false;
    resize();
  }

  function resize() {
    const area = canvas.getBoundingClientRect();
    if (!area.height || !count) return;
    const art = drop.getBoundingClientRect();
    const ratio = Math.min(devicePixelRatio, 1.5, 1700 / area.width);
    canvas.width = Math.round(area.width * ratio);
    canvas.height = Math.round(area.height * ratio);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.uniform2f(gl.getUniformLocation(program, 'size'), canvas.width, canvas.height);
    gl.uniform1f(gl.getUniformLocation(program, 'center'), (art.left + art.width / 2 - area.left) / area.width);
    gl.uniform1f(gl.getUniformLocation(program, 'scale'), art.width * ratio);
    draw();
  }
  function draw() {
    gl.uniform1f(clock, elapsed);
    gl.uniform2f(cursor, x, y);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.drawArrays(gl.POINTS, 0, count);
  }
  function tick(now) {
    frame = requestAnimationFrame(tick);
    if (now - last < 32) return;
    elapsed += Math.min(now - last, 64) / 1000;
    last = now;
    x += (pointer.x - x) * 0.12;
    y += (pointer.y - y) * 0.12;
    draw();
  }
  function schedule() {
    cancelAnimationFrame(frame);
    if (visible && count && !paused && !document.hidden && !hero.inert && !search.open) {
      frame = requestAnimationFrame(tick);
    }
  }
  function pause(value) {
    paused = value;
    button.title = paused ? 'Play animation' : 'Pause animation';
    button.setAttribute('aria-label', button.title);
    button.querySelector('use').setAttribute('href', paused ? '#play' : '#pause');
    schedule();
  }

  button.onclick = () => {
    manualPause = !paused;
    pause(manualPause);
  };
  hero.addEventListener('pointermove', event => {
    if (paused || !visible || event.pointerType === 'touch') return;
    const box = drop.getBoundingClientRect();
    pointer.x = (event.clientX - box.left - box.width / 2) / canvas.clientHeight;
    pointer.y = (box.top + box.height / 2 - event.clientY) / canvas.clientHeight;
  });
  hero.addEventListener('pointerleave', () => { pointer.y = 1.5; });
  // Stop drawing under the mobile menu and search dialog without changing
  // the user's pause setting.
  const overlays = new MutationObserver(schedule);
  overlays.observe(hero, {attributeFilter: ['inert']});
  overlays.observe(search, {attributeFilter: ['open']});
  document.addEventListener('visibilitychange', schedule);
  reduce.addEventListener('change', () => pause(manualPause || reduce.matches));
  canvas.addEventListener('webglcontextlost', event => {
    event.preventDefault();
    count = 0;
    button.hidden = true;
    schedule();
  });
  canvas.addEventListener('webglcontextrestored', () => { initialize(); schedule(); });
  new ResizeObserver(resize).observe(canvas);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (visible && !program && gl !== null) initialize();
    schedule();
  }, {rootMargin: "-72px 0px 0px"}).observe(canvas);
})();
