export function createFramebufferPresenter(canvas: HTMLCanvasElement | OffscreenCanvas, palette: Uint32Array) {
  if (palette.length !== 64 || palette.some(color => color > 0xfff)) {
    throw new Error("Expected 64 RGB444 palette entries");
  }
  const gl = canvas.getContext("webgl2", {
    alpha: false,
    antialias: false,
    depth: false,
    stencil: false,
  });
  if (!gl) throw new Error("WebGL 2 is unavailable");

  const { width, height } = canvas;

  const compile = (type: number, source: string): WebGLShader => {
    const shader = gl.createShader(type);
    if (!shader) throw new Error("Unable to allocate shader");
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
      throw new Error(gl.getShaderInfoLog(shader) ?? "Shader compilation failed");
    }
    return shader;
  };

  const vertex = compile(gl.VERTEX_SHADER, `#version 300 es
    layout(location = 0) in vec2 position;
    void main() {
      gl_Position = vec4(position, 0.0, 1.0);
    }
  `);

  const fragment = compile(gl.FRAGMENT_SHADER, `#version 300 es
    precision highp float;
    precision highp int;
    uniform highp usampler2D framebuffer;
    uniform highp uint palette[64];
    out vec4 color;
    void main() {
      ivec2 pixel = ivec2(gl_FragCoord.xy);
      // CPU rows run top-to-bottom; WebGL's window origin is bottom-left.
      pixel.y = textureSize(framebuffer, 0).y - 1 - pixel.y;
      uint index = texelFetch(framebuffer, pixel, 0).r;
      uint rgb444 = palette[int(index)];
      uvec3 channels = uvec3((rgb444 >> 8u) & 15u,
                             (rgb444 >> 4u) & 15u,
                             rgb444 & 15u);
      color = vec4(vec3(channels) / 15.0, 1.0);
    }
  `);

  const program = gl.createProgram();
  if (!program) throw new Error("Unable to allocate program");
  gl.attachShader(program, vertex);
  gl.attachShader(program, fragment);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    throw new Error(gl.getProgramInfoLog(program) ?? "Shader linking failed");
  }
  gl.deleteShader(vertex);
  gl.deleteShader(fragment);
  gl.useProgram(program);

  const vao = gl.createVertexArray();
  const vertexBuffer = gl.createBuffer();
  const texture = gl.createTexture();
  if (!vao || !vertexBuffer || !texture) throw new Error("Unable to allocate framebuffer resources");
  gl.bindVertexArray(vao);
  // Keep attribute zero enabled to avoid desktop OpenGL emulation in Firefox.
  gl.bindBuffer(gl.ARRAY_BUFFER, vertexBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  gl.enableVertexAttribArray(0);
  gl.activeTexture(gl.TEXTURE0);
  gl.bindTexture(gl.TEXTURE_2D, texture);
  gl.texStorage2D(gl.TEXTURE_2D, 1, gl.R8UI, width, height);
  gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.uniform1i(gl.getUniformLocation(program, "framebuffer"), 0);
  gl.uniform1uiv(gl.getUniformLocation(program, "palette[0]"), palette);
  gl.viewport(0, 0, width, height);
  gl.disable(gl.DITHER);

  return {
    upload(indices: Uint8Array) {
      gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, width, height, gl.RED_INTEGER, gl.UNSIGNED_BYTE, indices);
    },
    draw() {
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },
  };
}
