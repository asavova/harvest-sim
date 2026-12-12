// Orthographic workbench. Positions are model units; telemetry uses the engine's units.
type Point = [number, number, number];
const parts = ["case", "panel", "board", "battery", "radio"] as const;
type Part = (typeof parts)[number];
const vertices: number[] = [];
function face(part: Part, color: number, a: Point, b: Point, c: Point) {
  const u = b.map((v, i) => v - a[i]),
    v = c.map((n, i) => n - a[i]);
  const normal = [
    u[1] * v[2] - u[2] * v[1],
    u[2] * v[0] - u[0] * v[2],
    u[0] * v[1] - u[1] * v[0],
  ];
  const length = Math.hypot(...normal);
  for (const point of [a, b, c]) {
    vertices.push(
      ...point,
      ...normal.map((n) => n / length),
      (color >> 16) / 255,
      ((color >> 8) & 255) / 255,
      (color & 255) / 255,
      parts.indexOf(part),
    );
  }
}
function quad(
  part: Part,
  color: number,
  a: Point,
  b: Point,
  c: Point,
  d: Point,
) {
  face(part, color, a, b, c);
  face(part, color, a, c, d);
}
function box(
  part: Part,
  color: number,
  x: number,
  y: number,
  z: number,
  w: number,
  h: number,
  d: number,
) {
  const p: Point[] = [];
  for (const dz of [-1, 1])
    for (const dy of [-1, 1])
      for (const dx of [-1, 1])
        p.push([x + (dx * w) / 2, y + (dy * h) / 2, z + (dz * d) / 2]);
  for (const [a, b, c, e] of [
    [0, 2, 3, 1],
    [4, 5, 7, 6],
    [2, 6, 7, 3],
    [0, 1, 5, 4],
    [0, 4, 6, 2],
    [1, 3, 7, 5],
  ])
    quad(part, color, p[a], p[b], p[c], p[e]);
}
function cylinder(
  part: Part,
  color: number,
  x: number,
  y: number,
  z: number,
  r: number,
  h: number,
  horizontal = false,
) {
  const point = (angle: number, offset: number): Point =>
    horizontal
      ? [x + offset, y + r * Math.cos(angle), z + r * Math.sin(angle)]
      : [x + r * Math.cos(angle), y + offset, z + r * Math.sin(angle)];
  for (let i = 0; i < 32; i++) {
    const a = (2 * Math.PI * i) / 32,
      b = (2 * Math.PI * (i + 1)) / 32;
    const ring = [
      point(a, -h / 2),
      point(b, -h / 2),
      point(b, h / 2),
      point(a, h / 2),
    ];
    quad(part, color, ring[0], ring[3], ring[2], ring[1]);
    face(
      part,
      color,
      ring[0],
      ring[1],
      horizontal ? [x - h / 2, y, z] : [x, y - h / 2, z],
    );
    face(
      part,
      color,
      ring[2],
      ring[3],
      horizontal ? [x + h / 2, y, z] : [x, y + h / 2, z],
    );
  }
}
function buildAssembly() {
  const metal = 0xa9b8b2,
    ink = 0x293834,
    brass = 0xc39c56;
  box("case", 0x66766e, 1, -0.28, 0, 4.4, 0.34, 4.1);
  for (const z of [-2, 2]) box("case", metal, 1, -0.04, z, 4.4, 0.42, 0.12);
  for (const x of [-1.14, 3.14])
    box("case", metal, x, -0.04, 0, 0.12, 0.42, 4.1);
  for (const x of [-0.87, 2.88])
    for (const z of [-1.7, 1.7]) {
      cylinder("case", brass, x, 0.02, z, 0.11, 0.26);
      cylinder("case", metal, x, 0.16, z, 0.09, 0.04);
      box("case", ink, x, 0.183, z, 0.11, 0.012, 0.02);
    }
  box("panel", metal, -2.62, 0.12, 0, 2.45, 0.17, 3.9);
  box("panel", 0x112337, -2.62, 0.22, 0, 2.32, 0.04, 3.76);
  for (let i = 0; i < 3; i++)
    for (let j = 0; j < 6; j++) {
      const x = -3.37 + i * 0.75,
        z = -1.52 + j * 0.61;
      box(
        "panel",
        (i + j) % 3 === 0 ? 0x304f70 : 0x274663,
        x,
        0.255,
        z,
        0.71,
        0.025,
        0.57,
      );
      for (const dx of [-0.19, 0, 0.19])
        box("panel", 0x748c9e, x + dx, 0.271, z, 0.009, 0.006, 0.56);
    }
  box("board", 0x28684c, 0.99, 0.14, -0.69, 3.12, 0.12, 1.87);
  box("board", ink, 0.8, 0.29, -0.71, 0.76, 0.19, 0.74);
  for (let i = 0; i < 9; i++)
    for (const side of [-1, 1]) {
      box(
        "board",
        metal,
        0.48 + i * 0.08,
        0.22,
        -0.71 + side * 0.43,
        0.035,
        0.04,
        0.16,
      );
      box(
        "board",
        metal,
        0.8 + side * 0.43,
        0.22,
        -1.03 + i * 0.08,
        0.16,
        0.04,
        0.035,
      );
    }
  for (let i = 0; i < 8; i++) {
    box("board", 0x68a979, -0.43 + i * 0.15, 0.207, -1.31, 0.025, 0.009, 0.42);
    box("board", brass, -0.39 + i * 0.37, 0.24, -1.49, 0.1, 0.07, 0.1);
  }
  for (let i = 0; i < 4; i++)
    for (let j = 0; j < 2; j++)
      box(
        "board",
        j ? 0xbba477 : ink,
        1.62 + i * 0.18,
        0.26,
        -0.95 + j * 0.36,
        0.12,
        0.1,
        0.18,
      );
  box("board", metal, 2.42, 0.31, -0.42, 0.43, 0.22, 0.52);
  box("board", ink, 2.64, 0.32, -0.42, 0.025, 0.11, 0.35);
  box("battery", ink, 1, 0.085, 1.01, 3.35, 0.2, 1.43);
  for (const z of [0.66, 1.36]) {
    cylinder("battery", 0xd57532, 1, 0.48, z, 0.32, 2.8, true);
    for (const x of [-0.43, 2.43])
      cylinder("battery", metal, x, 0.48, z, 0.305, 0.07, true);
    cylinder("battery", brass, 2.49, 0.48, z, 0.13, 0.06, true);
    cylinder("battery", 0xb95425, -0.22, 0.48, z, 0.325, 0.13, true);
  }
  cylinder("radio", brass, 2.68, 0.22, -1.52, 0.23, 0.55);
  cylinder("radio", ink, 2.68, 0.72, -1.52, 0.16, 0.57);
  cylinder("radio", 0x39463f, 2.68, 1.66, -1.52, 0.085, 1.48);
  cylinder("radio", ink, 2.68, 2.42, -1.52, 0.1, 0.13);
}

function startWorkbench(canvas: HTMLCanvasElement, gl: WebGLRenderingContext) {
  const vertex = `attribute vec3 pos, normal, color;
  attribute float part;
  uniform vec4 view;
  uniform vec2 scale;
  varying vec3 paint;
  varying float id;
  void main(){
    float x=pos.x*view.x-pos.z*view.y, z=pos.x*view.y+pos.z*view.x;
    float y=(pos.y-.55)*view.z-z*view.w, depth=(pos.y-.55)*view.w+z*view.z;
    gl_Position=vec4(x*scale.x,y*scale.y,-depth*.08,1.);
    float light=.66+.34*abs(dot(normal,normalize(vec3(-.4,.85,.35))));
    paint=color*light; id=part;
  }`;
  const fragment = `precision mediump float;
  varying vec3 paint; varying float id; uniform float pick,selected;
  void main(){ vec3 tint=abs(selected-id)<.1?vec3(.035,.045,.009):vec3(0.);
    gl_FragColor=vec4(pick>.5?vec3((id+1.)/255.,0.,0.):paint+tint,1.); }`;
  function shader(kind: number, source: string) {
    const s = gl.createShader(kind)!;
    gl.shaderSource(s, source);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS))
      throw Error("Shader compilation failed");
    return s;
  }
  const program = gl.createProgram()!;
  gl.attachShader(program, shader(gl.VERTEX_SHADER, vertex));
  gl.attachShader(program, shader(gl.FRAGMENT_SHADER, fragment));
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS))
    throw Error("Renderer setup failed");
  gl.useProgram(program);
  buildAssembly();
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(vertices), gl.STATIC_DRAW);
  for (const [name, size, offset] of [
    ["pos", 3, 0],
    ["normal", 3, 3],
    ["color", 3, 6],
    ["part", 1, 9],
  ] as const) {
    const i = gl.getAttribLocation(program, name);
    gl.enableVertexAttribArray(i);
    gl.vertexAttribPointer(i, size, gl.FLOAT, false, 40, offset * 4);
  }
  const uniform = (name: string) => gl.getUniformLocation(program, name);
  const view = uniform("view"),
    scale = uniform("scale"),
    pick = uniform("pick"),
    selected = uniform("selected");
  let yaw = 0.22,
    pitch = 0.93,
    zoom = 1,
    part: Part = "battery";
  function draw(picking = false) {
    const ratio = Math.min(devicePixelRatio, 2);
    const w = Math.max(1, Math.round(canvas.clientWidth * ratio)),
      h = Math.max(1, Math.round(canvas.clientHeight * ratio));
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    gl.viewport(0, 0, w, h);
    gl.enable(gl.DEPTH_TEST);
    gl.disable(gl.DITHER);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const units = Math.min(w / 8.9, h / 6.2) * zoom;
    gl.uniform4f(
      view,
      Math.cos(yaw),
      Math.sin(yaw),
      Math.cos(pitch),
      Math.sin(pitch),
    );
    gl.uniform2f(scale, (2 * units) / w, (2 * units) / h);
    gl.uniform1f(pick, Number(picking));
    gl.uniform1f(selected, parts.indexOf(part));
    gl.drawArrays(gl.TRIANGLES, 0, vertices.length / 10);
  }
  function changeZoom(factor: number) {
    zoom = Math.min(2.2, Math.max(0.65, zoom * factor));
    draw();
  }
  function inspect(x: number, y: number) {
    const bounds = canvas.getBoundingClientRect(),
      pixel = new Uint8Array(4);
    draw(true);
    gl.readPixels(
      Math.floor(((x - bounds.left) * canvas.width) / bounds.width),
      canvas.height -
        1 -
        Math.floor(((y - bounds.top) * canvas.height) / bounds.height),
      1,
      1,
      gl.RGBA,
      gl.UNSIGNED_BYTE,
      pixel,
    );
    const hit = parts[pixel[0] - 1];
    if (hit && hit !== "case")
      document
        .querySelector<HTMLButtonElement>(`[data-part="${hit}"]`)
        ?.click();
    draw();
  }
  let drag: {
    id: number;
    x: number;
    y: number;
    yaw: number;
    pitch: number;
    moved: boolean;
  } | null = null;
  canvas.onpointerdown = (e) => {
    if (drag) return;
    canvas.setPointerCapture(e.pointerId);
    drag = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      yaw,
      pitch,
      moved: false,
    };
  };
  canvas.onpointermove = (e) => {
    if (!drag || drag.id !== e.pointerId) return;
    const dx = e.clientX - drag.x,
      dy = e.clientY - drag.y;
    if (Math.hypot(dx, dy) > 4) drag.moved = true;
    if (drag.moved) {
      yaw = drag.yaw - dx * 0.009;
      pitch = Math.max(-1.45, Math.min(1.48, drag.pitch + dy * 0.009));
      draw();
    }
  };
  canvas.onpointerup = (e) => {
    if (drag?.id !== e.pointerId) return;
    if (!drag.moved) inspect(e.clientX, e.clientY);
    drag = null;
  };
  canvas.onlostpointercapture = () => {
    drag = null;
  };
  canvas.onwheel = (e) => {
    e.preventDefault();
    changeZoom(e.deltaY < 0 ? 1.09 : 1 / 1.09);
  };
  document.getElementById("zoom-in")!.onclick = () => changeZoom(1.2);
  document.getElementById("zoom-out")!.onclick = () => changeZoom(1 / 1.2);
  document.getElementById("home-view")!.onclick = () => {
    yaw = 0.22;
    pitch = 0.93;
    zoom = 1;
    draw();
  };
  canvas.onkeydown = (e) => {
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(e.key))
      return;
    e.preventDefault();
    yaw += e.key === "ArrowLeft" ? -0.15 : e.key === "ArrowRight" ? 0.15 : 0;
    pitch = Math.max(
      -1.45,
      Math.min(
        1.48,
        pitch +
          (e.key === "ArrowUp" ? 0.15 : e.key === "ArrowDown" ? -0.15 : 0),
      ),
    );
    draw();
  };
  document
    .querySelectorAll<HTMLButtonElement>("[data-part]")
    .forEach((button) => {
      button.addEventListener("click", () => {
        part = button.dataset.part as Part;
        draw();
      });
    });
  new ResizeObserver(() => draw()).observe(canvas);
  draw();
}

const canvas = document.querySelector<HTMLCanvasElement>("#assembly")!;
try {
  const gl = canvas.getContext("webgl", { alpha: true, antialias: true });
  if (!gl) throw Error("WebGL unavailable");
  startWorkbench(canvas, gl);
} catch {
  document.getElementById("view-help")!.textContent =
    "3D rendering is unavailable. Use the component buttons to inspect the station.";
  document.getElementById("camera-controls")!.hidden = true;
  canvas.hidden = true;
}
