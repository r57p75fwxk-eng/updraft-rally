/* Updraft Rally, Sim Look: the realistic-graphics toolkit used by sim.html.
   Everything here only changes how things look. Positions, sizes and hitboxes all come from sim.html.
   - haze that turns distant things blue, the way real air does
   - ground that blends photo-scanned meadow, rock, forest floor and snow by height and slope
   - forests drawn from Blender photographs of scanned fir trees (see blender/build_forest.py)
   - drifting cloud shadows, a film-style glow on bright things, and a quality setting that adjusts itself */
import * as THREE from 'three';
import { EffectComposer } from './lib/postprocessing/EffectComposer.js';
import { RenderPass } from './lib/postprocessing/RenderPass.js';
import { UnrealBloomPass } from './lib/postprocessing/UnrealBloomPass.js';
import { OutputPass } from './lib/postprocessing/OutputPass.js';

export const SKY_SCALE = 4;                       // sky-day.webp stores light / 4
const EL = 38*Math.PI/180;
export const SUN_DIR = new THREE.Vector3(.59*Math.cos(EL), Math.sin(EL), .807*Math.cos(EL)).normalize();   // behind the pilots' right shoulder; the Blender renders use the same one
export const HAZE = new THREE.Color(.40, .50, .62);

// Real air scatters blue light the most, so far-away things turn blue as well as pale. This replaces three.js's one-colour fog everywhere.
THREE.ShaderChunk.fog_fragment = `#ifdef USE_FOG
  vec3 hazeAmt = 1.0 - exp( - fogDensity*fogDensity*vFogDepth*vFogDepth*vec3(.72, 1.0, 1.45) );
  gl_FragColor.rgb = mix( gl_FragColor.rgb, fogColor, hazeAmt );
#endif`;

export const shared = { uNoise: { value: null }, uTime: { value: 0 }, uAnchor: { value: new THREE.Vector3() } };
const CLOUD_SHADOW = `uniform sampler2D uNoise; uniform float uTime;
float cloudShade(vec2 p){ float c = texture2D(uNoise, (p + vec2(uTime*9.0, uTime*5.0))/3400.0).r; return mix(1.0, .42, smoothstep(.54, .66, c)); }
`;

/* seamless noise picture (four different patterns in R, G, B, A), made once at start-up */
export function makeNoise(hash){
  const N = 256, d = new Uint8Array(N*N*4);
  const vn = (x, y, per, sd) => { const xi = Math.floor(x), yi = Math.floor(y), f = x - xi, g = y - yi, u = f*f*(3 - 2*f), v = g*g*(3 - 2*g), h = (i, j) => hash(((xi + i) % per) + sd*131, ((yi + j) % per) + sd*57); return h(0,0)*(1-u)*(1-v) + h(1,0)*u*(1-v) + h(0,1)*(1-u)*v + h(1,1)*u*v; };
  for (let c = 0; c < 4; c++) for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) { let s = 0, a = 1, n = 0, p = [4, 5, 8, 16][c]; for (let o = 0; o < 5; o++) { s += a*vn(x/N*p, y/N*p, p, c*7 + o); n += a; a *= .52; p *= 2; } d[(y*N + x)*4 + c] = 255*s/n; }
  const t = new THREE.DataTexture(d, N, N); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.magFilter = THREE.LinearFilter; t.minFilter = THREE.LinearMipmapLinearFilter; t.generateMipmaps = true; t.needsUpdate = true; shared.uNoise.value = t; return t;
}

const loader = new THREE.TextureLoader();
const flat = (r, g, b) => { const t = new THREE.DataTexture(new Uint8Array([r, g, b, 255]), 1, 1); t.needsUpdate = true; return t; };
function tile(uniform, url, srgb, aniso){ loader.load(url, t => { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = aniso; if (srgb) t.colorSpace = THREE.SRGBColorSpace; uniform.value = t; }, undefined, e => console.warn('ground picture failed to load', url, e)); }

/* Ground. The mesh's vertex colour carries masks, not colours: R = how thick the forest is here, G = patchiness.
   opts.rock = the same rock for the hill obstacles (always rock, mossy on top). */
let groundU = null;
export function groundMaterial(opts = {}){
  if (!groundU) { groundU = { tMeadow: { value: flat(70, 90, 30) }, tWild: { value: flat(110, 100, 45) }, tCliff: { value: flat(95, 85, 60) }, tRock: { value: flat(140, 130, 118) }, tFloor: { value: flat(70, 50, 20) }, nMeadow: { value: flat(128, 128, 255) }, nCliff: { value: flat(128, 128, 255) }, nRock: { value: flat(128, 128, 255) } };
    for (const [u, f, s] of [['tMeadow','meadow',1], ['tWild','wild',1], ['tCliff','cliff',1], ['tRock','rock',1], ['tFloor','floor',1], ['nMeadow','meadow-n',0], ['nCliff','cliff-n',0], ['nRock','rock-n',0]]) tile(groundU[u], 'assets/world/ground-' + f + '.webp', !!s, 8); }
  const m = new THREE.MeshStandardMaterial({ roughness: 1, metalness: 0 });
  m.onBeforeCompile = sh => {
    Object.assign(sh.uniforms, groundU, shared);
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vWP; varying vec3 vWN; varying vec3 vMask;\n' + (opts.rock ? '' : 'attribute vec3 mask;'))
      .replace('#include <worldpos_vertex>', '#include <worldpos_vertex>\nvWP = (modelMatrix*vec4(transformed, 1.0)).xyz; vWN = normalize(mat3(modelMatrix)*(objectNormal/vec3(dot(modelMatrix[0].xyz, modelMatrix[0].xyz), dot(modelMatrix[1].xyz, modelMatrix[1].xyz), dot(modelMatrix[2].xyz, modelMatrix[2].xyz)))); vMask = ' + (opts.rock ? 'vec3(0.0)' : 'mask') + ';');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', `#include <common>
varying vec3 vWP; varying vec3 vWN; varying vec3 vMask;
uniform sampler2D tMeadow, tWild, tCliff, tRock, tFloor, nMeadow, nCliff, nRock;
${CLOUD_SHADOW}
vec3 gWN; float gShade;
vec3 side3(sampler2D t, vec3 p, vec3 w){ return texture2D(t, p.zy).rgb*w.x + texture2D(t, p.xz).rgb*w.y + texture2D(t, p.xy).rgb*w.z; }`)
      .replace('#include <map_fragment>', `{
  vec3 N = normalize(vWN), P = vWP; float far = length(vWP - cameraPosition);
  vec4 nz = texture2D(uNoise, P.xz/1300.0), nf = texture2D(uNoise, P.xz/210.0);
  vec3 w = pow(abs(N), vec3(6.0)); w /= w.x + w.y + w.z;
  float slope = 1.0 - N.y, bump = (nf.g - .5), k = smoothstep(150.0, 900.0, far);
  ${opts.rock ? `
  float cliffy = 1.0, rocky = 1.0 - .75*smoothstep(.55, .85, N.y + bump*.4), snow = 0.0, wood = 0.0, sand = 0.0, high = .5;` : `
  float high = smoothstep(120.0, 230.0, P.y + bump*120.0);                                   // bare rock takes over up high
  float cliffy = smoothstep(.10, .20, slope + bump*.16 + high*.10), rocky = smoothstep(.20, .34, slope + bump*.14 + high*.17);
  float snow = smoothstep(250.0, 310.0, P.y + bump*110.0)*smoothstep(.50, .30, slope), wood = smoothstep(.25, .7, vMask.r + bump*.5)*(1.0 - rocky);
  float sand = smoothstep(7.5, 3.6, P.y + bump*6.0);`}
  vec2 g1 = P.xz/36.0, g2 = mat2(.8, -.6, .6, .8)*P.xz/97.0;                                    // two sizes, turned, so the pattern never lines up
  vec3 meadow = mix(texture2D(tMeadow, g1).rgb, texture2D(tMeadow, g2).rgb, .35 + .4*k)*vec3(1.30, 1.42, 1.05);
  vec3 wild = mix(texture2D(tWild, g1*.8).rgb, texture2D(tWild, g2).rgb, .35 + .4*k)*vec3(.92, 1.0, .8);
  vec3 col = mix(meadow, wild, smoothstep(.42, .60, nz.b + bump*.35)); col *= .72 + .62*nz.a;
  vec3 flr = texture2D(tFloor, P.xz/11.0).rgb*vec3(.75, .95, .8); col = mix(col, flr, wood*.8);
  vec3 cl = side3(tCliff, P/42.0, w); col = mix(col, cl*vec3(1.05, 1.12, 1.1), cliffy);
  vec3 rk = side3(tRock, P/27.0, w)*.5 + side3(tRock, P.yzx/90.0, w)*.42; col = mix(col, rk*vec3(.80, .80, .82)*(.75 + .5*nz.g), rocky${opts.rock ? '*.85' : ''});
  col = mix(col, vec3(.40, .35, .26)*(.8 + .4*nf.a), sand); col *= mix(1.0, .5, smoothstep(3.6, 2.3, P.y)*step(0.0, 3.6 - P.y));   // sandy shore, darker where wet
  col = mix(col, vec3(.80, .84, .90), snow);
  gShade = cloudShade(P.xz); diffuseColor.rgb = col*gShade;
  // relief from the normal pictures, laid on in world space; it fades with distance so far slopes don't shimmer
  vec3 a = texture2D(nMeadow, g1).xyz*2.0 - 1.0, b = texture2D(nRock, P.xz/27.0).xyz*2.0 - 1.0, bx = texture2D(nRock, P.zy/27.0).xyz*2.0 - 1.0, bz = texture2D(nRock, P.xy/27.0).xyz*2.0 - 1.0, c = texture2D(nCliff, P.xz/42.0).xyz*2.0 - 1.0;
  vec3 dN = vec3(a.x, 0.0, a.y)*.9*(1.0 - cliffy) + vec3(c.x, 0.0, c.y)*cliffy*(1.0 - rocky) + (vec3(b.x, 0.0, b.y)*w.y + vec3(0.0, bx.y, bx.x)*w.x + vec3(bz.x, bz.y, 0.0)*w.z)*rocky*1.5;
  vec2 mac = vec2(texture2D(uNoise, (P.xz + vec2(9.0, 0.0))/420.0).g - texture2D(uNoise, (P.xz - vec2(9.0, 0.0))/420.0).g, texture2D(uNoise, (P.xz + vec2(0.0, 9.0))/420.0).g - texture2D(uNoise, (P.xz - vec2(0.0, 9.0))/420.0).g);
  gWN = normalize(N + dN*(1.0 - snow*.8)*mix(1.0, .25, k) - vec3(mac.x, 0.0, mac.y)*(1.1 + 3.0*max(cliffy, rocky)));                  // plus gullies and hummocks bigger than the mesh can show
}`)
      .replace('#include <normal_fragment_maps>', 'normal = normalize((viewMatrix*vec4(gWN, 0.0)).xyz);');
  };
  m.customProgramCacheKey = () => 'ur-ground' + (opts.rock ? 'R' : '');
  return m;
}

/* Trees: cards that turn to face the camera (or, in the shadow pass, the sun). The picture already holds the sunlight. */
const treeTex = {}; const ASPECT = [.5, .5, .5, .5];
function treePic(name){ if (!treeTex[name]) { const u = treeTex[name] = { value: flat(30, 45, 20) }; loader.load('assets/world/' + name + '.webp', t => { t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; u.value = t; u.ready = true; }, undefined, e => console.warn('tree picture failed to load', name, e)); } return treeTex[name]; }
export const treesReady = name => treePic(name).ready;
const CARD_V = (giant, depth) => `
  ${giant ? '' : 'attribute vec4 iPos; attribute vec2 iVar;'}
  uniform vec3 uAnchor; varying vec2 vUv2; varying vec3 vWP; varying float vTint; varying float vUp;
  ${depth ? '' : '#include <common>\n#include <fog_pars_vertex>'}
  uniform vec3 uSun;
  void main(){
    ${giant ? 'vec3 base = modelMatrix[3].xyz; vec2 sz = vec2(length(modelMatrix[1].xyz)*1.25*.25, length(modelMatrix[1].xyz)*1.25); vTint = 1.0; vUv2 = uv;'
            : 'vec3 base = iPos.xyz; vec2 sz = vec2(iPos.w*.5, iPos.w); vTint = iVar.y; float mir = fract(iVar.y*57.0) > .5 ? 1.0 - uv.x : uv.x; vUv2 = vec2((iVar.x + clamp(mir, .004, .996))*.25, uv.y);'}
    vec3 toEye = ${depth ? 'uSun' : 'cameraPosition - base'}; vec3 side = normalize(vec3(toEye.z, 0.0, -toEye.x));
    vec3 wp = base + side*(uv.x - .5)*sz.x + vec3(0.0, uv.y*sz.y, 0.0);
    ${depth && !giant ? 'if (distance(base.xz, uAnchor.xz) > 420.0) wp = vec3(0.0, -9999.0, 0.0);' : ''}
    vWP = wp; vUp = uv.y; vec4 mvPosition = viewMatrix*vec4(wp, 1.0); gl_Position = projectionMatrix*mvPosition;
    ${depth ? '' : '#include <fog_vertex>'}
  }`;
const CARD_F = depth => `
  uniform sampler2D map; varying vec2 vUv2; varying vec3 vWP; varying float vTint; varying float vUp;
  ${depth ? '#include <packing>' : '#include <common>\n#include <fog_pars_fragment>\n' + CLOUD_SHADOW}
  void main(){
    vec4 t = texture2D(map, vUv2);
    ${depth ? 'if (t.a < .35) discard; gl_FragColor = packDepthToRGBA(gl_FragCoord.z);' : `
    vec2 dx = dFdx(vUv2*vec2(2048.0, 1024.0)), dy = dFdy(vUv2*vec2(2048.0, 1024.0)); float lod = max(0.0, .5*log2(max(dot(dx, dx), dot(dy, dy))));
    float a = t.a*(1.0 + lod*.28); a = clamp((a - .42)/max(fwidth(a), .0001) + .5, 0.0, 1.0); if (a < .06) discard;          // crisp needle edges that don't thin out with distance
    vec3 c = t.rgb*(.72 + .56*vTint)*mix(vec3(1.0), vec3(1.16, 1.04, .72), smoothstep(.55, 1.0, fract(vTint*7.3)))*mix(.62, 1.0, smoothstep(0.0, .45, vUp))*cloudShade(vWP.xz)*1.25;
    gl_FragColor = vec4(c, a);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
    #include <fog_fragment>`}
  }`;
function cardMat(pic, giant, depth){
  const U = Object.assign(depth ? {} : THREE.UniformsUtils.clone(THREE.UniformsLib.fog), { map: treePic(pic), uSun: { value: SUN_DIR } }, shared);
  return new THREE.ShaderMaterial({ uniforms: U, vertexShader: CARD_V(giant, depth), fragmentShader: CARD_F(depth), side: THREE.DoubleSide, fog: !depth, alphaToCoverage: !depth });
}
const cardGeo = () => { const g = new THREE.PlaneGeometry(1, 1); g.translate(0, .5, 0); return g; };
let forestM, forestD, giantM, giantD, giantG;
export function makeForest(max){
  forestM ||= cardMat('forest', false, false); forestD ||= cardMat('forest', false, true);
  const src = cardGeo(), g = new THREE.InstancedBufferGeometry(); g.index = src.index; g.setAttribute('position', src.attributes.position); g.setAttribute('uv', src.attributes.uv);
  g.setAttribute('iPos', new THREE.InstancedBufferAttribute(new Float32Array(max*4), 4)); g.setAttribute('iVar', new THREE.InstancedBufferAttribute(new Float32Array(max*2), 2)); g.instanceCount = 0;
  g.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 1e5);
  const m = new THREE.Mesh(g, forestM); m.customDepthMaterial = forestD; m.castShadow = true; m.frustumCulled = false; m.matrixAutoUpdate = false; return m;
}
export function makeGiantTree(){ giantM ||= cardMat('giant-fir', true, false); giantD ||= cardMat('giant-fir', true, true); giantG ||= cardGeo(); const m = new THREE.Mesh(giantG, giantM); m.customDepthMaterial = giantD; m.castShadow = true; m.frustumCulled = false; m.userData.shared = true; return m; }

/* Lake: two layers of ripples drifting across each other, calmer-looking far away, over dark mountain water */
export function waterMaterial(){
  const m = new THREE.MeshStandardMaterial({ color: 0x0b2a30, roughness: .07, metalness: 0, transparent: true, opacity: .93 }), n = { value: flat(128, 128, 255) }; tile(n, 'assets/world/water-normal.jpg', false, 8);
  m.onBeforeCompile = sh => { Object.assign(sh.uniforms, shared, { tRip: n });
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vWP;').replace('#include <worldpos_vertex>', '#include <worldpos_vertex>\nvWP = (modelMatrix*vec4(transformed, 1.0)).xyz;');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\nvarying vec3 vWP; uniform sampler2D tRip;\n' + CLOUD_SHADOW)
      .replace('#include <normal_fragment_maps>', `{ vec2 p = vWP.xz; float far = length(vWP - cameraPosition);
  vec2 r = (texture2D(tRip, p/46.0 + uTime*vec2(.013, .02)).xy + texture2D(tRip, p.yx/19.0 - uTime*vec2(.03, .017)).xy*.7 + texture2D(tRip, p/170.0 + uTime*vec2(-.004, .006)).xy*1.2 - 1.45)*.16*mix(1.0, .25, smoothstep(200.0, 2200.0, far));
  normal = normalize((viewMatrix*vec4(r.x, 1.0, r.y, 0.0)).xyz); }`); };
  return m;
}

/* Picture pipeline: high-range colour, smooth edges, a soft glow on very bright things, then film-style tone mapping */
export const LEVELS = [
  { name: 'Low',    px: .75, post: false, shadow: 1024, trees: .35 },
  { name: 'Medium', px: 1,   post: false, shadow: 2048, trees: .7 },
  { name: 'High',   px: 1,   post: true,  shadow: 2048, trees: 1 },
  { name: 'Ultra',  px: 1.5, post: true,  shadow: 4096, trees: 1 }];
export function makePipeline(renderer, scene, camera){
  const rt = new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: 4 }), comp = new EffectComposer(renderer, rt);
  const bloom = new UnrealBloomPass(new THREE.Vector2(256, 256), .22, .55, 1.6);
  comp.addPass(new RenderPass(scene, camera)); comp.addPass(bloom); comp.addPass(new OutputPass());
  return { post: false, render(){ if (this.post) comp.render(); else renderer.render(scene, camera); }, size(w, h, pr){ comp.setPixelRatio(pr); comp.setSize(w, h); } };
}

/* Aircraft skins: panel joints, rivets, grime and sheet-to-sheet polish made by blender/build_planes.py (<id>-skin.webp, <id>-normal.webp) */
const MATTE = new Set(['f16', 'f20', 'f117', 'v22', 'b2']);
function skinShader(m){
  m.onBeforeCompile = sh => { sh.fragmentShader = sh.fragmentShader.replace('#include <map_fragment>', 'vec4 skn = texture2D(map, vMapUv); diffuseColor.rgb *= skn.r/.92;')
    .replace('#include <roughnessmap_fragment>', 'float roughnessFactor = clamp(roughness*skn.g*2.0, .05, 1.0);'); };
  m.customProgramCacheKey = () => 'ur-skin'; return m;
}
export function dressPlane(id, root, done){
  let left = 2; const got = () => { if (!--left) done(); }, get = f => loader.load('assets/planes/' + id + '-' + f + '.webp', t => { t.flipY = false; t.anisotropy = 8; got(); }, undefined, got), map = get('skin'), nrm = get('normal'), made = new Map();
  root.traverse(o => { if (!o.isMesh) return; const s = o.material, uv = !!o.geometry.attributes.uv && s.name !== 'Glass' && s.name !== 'Disc', key = s.name + uv; let m = made.get(key);
    if (!m) { m = new THREE.MeshPhysicalMaterial(); THREE.MeshStandardMaterial.prototype.copy.call(m, s); m.name = s.name; made.set(key, m);
      if (/^(Paint|Trim|Cream|Helmet)$/.test(s.name) && !MATTE.has(id)) { m.clearcoat = .8; m.clearcoatRoughness = .1; m.metalness = 0; m.roughness = .45; }     // glossy lacquer over the colour
      if (s.name === 'Bare') { m.metalness = 1; m.roughness = .26; m.color.setRGB(.86, .87, .89); }                                            // bright polished aluminium
      if (s.name === 'Metal') m.metalness = 1;
      if (s.name === 'Stealth' || s.name === 'Black') { m.color.multiplyScalar(2); m.roughness = .5; }                                             // stealth coatings catch enough light to show their shape against dark forest
      if (/^Nav/.test(s.name)) m.emissiveIntensity = 12;
      if (s.name === 'Glass') Object.assign(m, { transparent: true, opacity: .42, depthWrite: false, roughness: .03, metalness: 0, clearcoat: 1, clearcoatRoughness: .02 }); m.color.multiplyScalar(s.name === 'Glass' ? .5 : 1);
      if (s.name === 'Disc') Object.assign(m, { transparent: true, opacity: .12, depthWrite: false });
      if (uv) { m.map = map; m.normalMap = nrm; m.normalScale.set(.8, .8); m.userData.skin = true; skinShader(m); } }
    o.material = m; o.castShadow = s.name !== 'Disc'; o.receiveShadow = s.name !== 'Disc' && s.name !== 'Glass'; });
}
export function trimFor(m, color){ const c = m.clone(); c.color.set(color); return m.userData.skin ? skinShader(c) : c; }

/* Dragon hide: overlapping scales. The pattern is laid on from the straight, un-bent model, so it stretches and bends with the body. */
let scaleT = null;
export function dragonSkin(geo, mat, name){
  const M = new THREE.MeshPhysicalMaterial(); THREE.MeshStandardMaterial.prototype.copy.call(M, mat); M.name = mat.name;
  if (!/^(Body|Legs|Head)$/.test(name)) { M.roughness = .6; return M; }
  const p = geo.attributes.position, uv = new Float32Array(p.count*2), k = 1/7;
  for (let i = 0; i < p.count; i++) { const x = p.getX(i), y = p.getY(i), z = p.getZ(i); if (name === 'Legs') { uv[i*2] = (z + Math.abs(x)*.6)*k*1.3; uv[i*2 + 1] = -y*k*1.3; } else { uv[i*2] = Math.abs(Math.atan2(x, y))*(name === 'Head' ? 3 : 4.6)*k; uv[i*2 + 1] = z*k; } }
  geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  if (!scaleT) { scaleT = ['scales', 'scales-n'].map((f, i) => loader.load('assets/world/' + f + '.webp', t => { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.anisotropy = 8; if (!i) t.colorSpace = THREE.SRGBColorSpace; })); for (const t of scaleT) t.wrapS = t.wrapT = THREE.RepeatWrapping; }
  M.map = scaleT[0]; M.normalMap = scaleT[1]; M.normalScale.set(1.1, 1.1); M.roughness = .42; M.metalness = .15; M.clearcoat = .35; M.clearcoatRoughness = .25; M.color.setScalar(1.25);
  return M;
}

/* Fur for KeevQuatch: his own shapes and colours, with fine combed strands instead of flat facets */
export function furMaterial(color, o = {}){
  const m = new THREE.MeshStandardMaterial({ color, roughness: 1, metalness: 0 });
  m.onBeforeCompile = sh => { Object.assign(sh.uniforms, { uNoise: shared.uNoise });
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vOP; varying vec3 vON;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvOP = position*' + (o.scale || 1).toFixed(3) + '; vON = normal;');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', `#include <common>
varying vec3 vOP; varying vec3 vON; uniform sampler2D uNoise;
float strand(vec2 p){ p.x += (texture2D(uNoise, p*vec2(.35, .35)).b - .5)*.22; return texture2D(uNoise, p*vec2(5.5, 1.1)).a*.5 + texture2D(uNoise, p*vec2(13.0, 2.2) + .37).a*.5; }
float fur(){ vec3 w = pow(abs(normalize(vON)), vec3(3.0)); w /= w.x + w.y + w.z; return strand(vOP.zy)*w.x + strand(vOP.xz)*w.y + strand(vOP.xy)*w.z; }`)
      .replace('#include <map_fragment>', 'float fr = fur(); diffuseColor.rgb *= .66 + .72*smoothstep(.28, .72, fr);')
      .replace('#include <normal_fragment_maps>', `{ vec3 e1 = dFdx(-vViewPosition), e2 = dFdy(-vViewPosition); float d1 = dFdx(fr), d2 = dFdy(fr); vec3 r1 = cross(e2, normal), r2 = cross(normal, e1); float det = dot(e1, r1); vec3 g = sign(det)*(d1*r1 + d2*r2); normal = normalize(abs(det)*normal - g*${(o.bump || 1).toFixed(2)}); }`)
      .replace('#include <opaque_fragment>', 'outgoingLight += diffuseColor.rgb*pow(1.0 - abs(dot(normalize(vViewPosition), normal)), 3.0)*.55;\n#include <opaque_fragment>'); };
  m.customProgramCacheKey = () => 'ur-fur' + (o.scale || 1) + (o.bump || 1); return m;
}
