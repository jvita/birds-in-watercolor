// Paints a painting in front of you, one layer at a time in quick small steps: the value plan (a gray
// study of the lights and darks), the first wash in two passes, the mid-tone and dark glazes in two
// passes each, the perch, then the loose washes and spatters around it in two passes.
// Every in-between picture is rebuilt on the GPU from the finished painting (i/{id}.webp) and a small
// map of its layers (a/{id}.webp, made by pipeline/anim.py), as pigment on paper:
// color = paper * exp(-density), with each layer's share of the density laid down as it is painted.
//
//   paintIn(img, mapSrc, {delay})   paints the <img> in, over it, then shows the <img> itself.
//       Give the <img> will-change: opacity in the page's CSS, so hiding it costs no redrawing.
//       Returns a function that skips to the end, or null when the picture just shows (less motion
//       asked for, or no WebGL). If the map is missing or slow, the picture shows as it is.
//   paintAnim(canvas, paintingImg, mapImg)   the animation itself: .play(done), .draw(seconds), .stop()
(function () {
  'use strict';
  const STEP = 0.17, FADE = 0.28, STEPS = 10;   // the fades overlap, so the painting never stalls
  const SETTLE = ((STEPS - 1) * STEP + FADE - 0.05).toFixed(3);
  const VS = 'attribute vec2 p;varying vec2 uv;void main(){uv=vec2(p.x*.5+.5,.5-p.y*.5);gl_Position=vec4(p,0.,1.);}';
  const FS = `precision highp float;
varying vec2 uv;
uniform sampler2D paint, map;
uniform float t;
const vec3 P = vec3(.972,.961,.933);
// gamma 2 in place of the sRGB curve: much cheaper on old phones, and as it goes both ways, the
// finished painting still comes back exactly; only the frames in between are a shade different
vec3 lin(vec3 c){return c*c;}
vec3 srgb(vec3 c){return sqrt(clamp(c,0.,1.));}
// step k of the painting: 0 before it starts, 1 once it is on, with a short fade between
float on(float k){return smoothstep(k*${STEP},k*${STEP}+${FADE},t);}
void main(){
  vec4 f=texture2D(paint,uv);
  vec3 L=texture2D(map,vec2(uv.x*.5,uv.y)).rgb, R=texture2D(map,vec2(.5+uv.x*.5,uv.y)).rgb;
  float g2=L.r,g3=L.g,g1=R.b,sb=L.b,sp=R.r,sa=max(0.,1.-sb-sp),sum=sb+sp+sa;
  sb/=sum;sp/=sum;sa/=sum;                                      // exactly the whole painting at the end
  vec3 im=f.rgb*f.a+(1.-f.a)*P;                                // the finished painting on paper
  vec3 D=-log(max(lin(im)/lin(P),2e-3));                        // ... as pigment density
  // the steps: plan, wash, wash, mid, mid, dark, dark, perch, around, around
  float plan=on(0.)*(1.-.5*(on(1.)+on(2.)));                    // the plan fades as the wash covers it
  float wash=.5*(on(1.)+on(2.)), mid=.5*(on(3.)+on(4.)), dark=.5*(on(5.)+on(6.));
  float perch=on(7.), around=.5*(on(8.)+on(9.));
  float w1=.55,w2=.35*g2,w3=.35*g3;                             // each glaze's share, as watercolor.paint lays them
  float s=sb*(w1*wash+w2*mid+w3*dark)/(w1+w2+w3)+sp*perch+sa*around;
  vec3 Dv=(.12*g1+.28*g2+.42*g3)*vec3(1.,1.,.95)*plan;
  vec3 c=srgb(lin(P)*exp(-(D*s+Dv)));
  // back to color over transparent paper, as watercolor.unpaint does
  vec3 tt=clamp(c/P,0.,1.);
  float a=clamp((1.-min(tt.r,min(tt.g,tt.b)))/.9,0.,1.);
  a=pow(clamp((a-.03)/.97,0.,1.),.9);
  vec3 col=a>1e-3?(c-(1.-a)*P)/a:P;
  // the last moment settles on the painting's own pixels, so the handover to the <img> is invisible
  gl_FragColor=mix(vec4(clamp(col,0.,1.)*a,a),vec4(f.rgb*f.a,f.a),smoothstep(${SETTLE},${SETTLE}+.2,t));
}`;
  const LENGTH = (STEPS - 1) * STEP + FADE + 0.2;

  function tex(gl, unit, img) {
    const t = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    gl.pixelStorei(gl.UNPACK_COLORSPACE_CONVERSION_WEBGL, gl.NONE);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, img);
    for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR],
      [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
    return t;
  }

  window.paintAnim = function (canvas, paintImg, mapImg) {
    const gl = canvas.getContext('webgl', { premultipliedAlpha: true, alpha: true, antialias: false });
    if (!gl) return null;
    const sh = (type, src) => {
      const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
      return s;
    };
    const pr = gl.createProgram();
    gl.attachShader(pr, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, FS));
    gl.linkProgram(pr); gl.useProgram(pr);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(pr, 'p');
    gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    tex(gl, 0, paintImg); tex(gl, 1, mapImg);
    gl.uniform1i(gl.getUniformLocation(pr, 'paint'), 0);
    gl.uniform1i(gl.getUniformLocation(pr, 'map'), 1);
    const ut = gl.getUniformLocation(pr, 't');
    let raf = 0;
    const draw = s => {
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
      gl.uniform1f(ut, s); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    };
    const stop = () => { cancelAnimationFrame(raf); raf = 0; };
    const play = done => {
      stop();
      const t0 = performance.now();
      const step = now => {
        const s = (now - t0) / 1000;
        draw(Math.min(s, LENGTH));
        if (s < LENGTH) raf = requestAnimationFrame(step); else { raf = 0; if (done) done(); }
      };
      raf = requestAnimationFrame(step);
    };
    const free = () => { stop(); const x = gl.getExtension('WEBGL_lose_context'); if (x) x.loseContext(); };
    return { draw, play, stop, free, length: LENGTH };
  };

  const still = matchMedia('(prefers-reduced-motion: reduce)');
  const PATIENCE = 2500;     // ms to wait for the picture and its map before just showing the picture

  window.paintIn = function (img, mapSrc, opts) {
    if (still.matches || !window.WebGLRenderingContext) return null;
    const delay = (opts && opts.delay) || 0;
    let over = false, anim = null, canvas = null, timer = 0;
    // faded all but out rather than hidden: the page gives the picture its own layer (will-change:
    // opacity), so this needs no redrawing. Old phones redraw a big picture shown or hidden late,
    // flashing it or bare paper for a frame as the painting starts and ends
    img.style.opacity = '.002';
    const end = () => {
      if (over) return;
      over = true; clearTimeout(timer);
      // the picture on and the canvas off in the same frame: never both, never neither
      img.style.opacity = '';
      if (canvas) canvas.remove();
      // let go of the canvas's GPU memory only once it is off the screen: done in the same frame,
      // old phones show the dropped canvas as a white box
      const a = anim;
      if (a) setTimeout(a.free, 500);
    };
    timer = setTimeout(end, PATIENCE);
    const map = new Image();
    map.src = mapSrc;
    const loaded = im => im.decode ? im.decode() : new Promise((ok, no) => {
      if (im.complete && im.naturalWidth) ok(); else { im.onload = ok; im.onerror = no; }
    });
    Promise.all([loaded(img), loaded(map)]).then(() => {
      if (over) return;
      clearTimeout(timer);
      // the canvas covers exactly where the picture is drawn (object-fit: contain)
      const w = img.clientWidth, h = img.clientHeight, r = img.naturalWidth / img.naturalHeight;
      const cw = w / h > r ? h * r : w, ch = w / h > r ? h : w / r;
      canvas = document.createElement('canvas');
      // as many pixels as the screen shows, up to the picture's own: no more for the phone to paint
      const k = Math.min(1, cw * (window.devicePixelRatio || 1) / img.naturalWidth);
      canvas.width = Math.round(img.naturalWidth * k); canvas.height = Math.round(img.naturalHeight * k);
      Object.assign(canvas.style, {
        position: 'absolute', pointerEvents: 'none', left: img.offsetLeft + (w - cw) / 2 + 'px',
        top: img.offsetTop + (h - ch) / 2 + 'px', width: cw + 'px', height: ch + 'px',
        mixBlendMode: getComputedStyle(img).mixBlendMode,
        opacity: 0,   // shown once it has drawn: until then old phones show a new canvas as a white box
      });
      img.parentNode.insertBefore(canvas, img.nextSibling);
      try { anim = paintAnim(canvas, img, map); } catch (e) { anim = null; }
      if (!anim) return end();
      anim.draw(0);
      requestAnimationFrame(() => requestAnimationFrame(() => { if (!over) canvas.style.opacity = ''; }));
      setTimeout(() => { if (!over) anim.play(end); }, delay);
    }).catch(end);
    return end;
  };
})();
