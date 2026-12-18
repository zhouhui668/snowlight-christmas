(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  var root = document.documentElement, stage = $('stage'), cover = $('cover'), world = $('world'), village = $('village');
  var frost = $('frost'), frostCtx = frost.getContext('2d');
  var fx = $('fx'), fxCtx = fx.getContext('2d');
  var surface = $('surface'), prompt = $('prompt'), status = $('status'), debugView = $('debug');
  var open = $('open'), soundButton = $('sound'), ice = $('cover-ice'), iceCtx = ice.getContext('2d');
  var clipProperty = window.CSS && ['clip-path','-webkit-clip-path'].find(function (name) {
    return CSS.supports(name, 'polygon(evenodd,0 0,100% 0,0 100%)');
  });
  var trail = $('trail'), letter = $('letter'), closeLetter = $('close-letter');
  var viewport = window.visualViewport, motion = matchMedia('(prefers-reduced-motion: reduce)');
  var debug = /(?:[?&])debug=1(?:&|$)/.test(location.search);
  var landscape = /* Artwork layout */ {};
  var W = 1728, H = 900, TAU = Math.PI * 2, THAW_MS = 2150;
  var paint = { phase: 'cover', gesture: null, last: null, coverage: 0, covered: 0 };
  var v, frameId = 0, resizeId = 0, started = performance.now(), openingAt = 0, litAt = 0;
  var thawOrigin;
  var keyReveal = false, noMouseUntil = 0, lastGesture = 'idle', scrollOrigin = 0;
  // Sample a fixed grid in viewport coordinates. The solid core of the brush
  // counts toward 88%, and each cell can only contribute once.
  var COLS = 152, ROWS = 80, FINISH = .88;
  var explored = new Uint8Array(COLS * ROWS);
  var history = document.createElement('canvas'), historyCtx = history.getContext('2d');
  history.width = 980; history.height = 512;
  var cold = new Image();
  cold.onload = function () { if (v) renderFrost(); };
  cold.src = '@@FROST@@';
  var brush = makeBrush(), flake = makeFlake();
  var snow = [], sparks = [], stars = [];
  var palette = ['#ffdc87', '#fff4bc', '#ffa1a6', '#b7f0ef', '#fff8e7'];
  var musicAllowed = true, score, audioCtx, chimeGain, audioState = 'waiting';

  function phase(name) {
    paint.phase = name;
    stage.dataset.act = name;
    report();
  }
  function clamp(n, low, high) { return Math.min(high, Math.max(low, n)); }
  function smooth(a, b, n) { var t = clamp((n-a)/(b-a),0,1); return t*t*(3-2*t); }
  function scenePoint(p) { return { x: v.left + p[0] * v.artW, y: v.top + p[1] * v.artH }; }
  function localPoint(x, y) {
    var r = v.rect;
    var a = (x - r.left) / r.width, b = (y - r.top) / r.height;
    return { x: clamp(v.portrait ? b : a, 0, 1), y: clamp(v.portrait ? 1 - a : b, 0, 1) };
  }
  function radius() { return clamp(v.h * .096, 21, 73); }
  function report() {
    if (!debug) return;
    var ratio = (100 * paint.coverage).toFixed(2);
    stage.dataset.coverage = ratio;
    debugView.hidden = false;
    debugView.textContent = '雪夜点灯 · ' + paint.phase + ' · ' + ratio + '% / 88%\n' +
      lastGesture + ' · scroll Δ' + Math.round(window.scrollY - scrollOrigin) +
      '\n' + (v ? v.w + '×' + v.h + (v.portrait ? ' ↷' : '') : '…') + ' · audio ' + audioState;
  }
  function resize() {
    // The host can resize or move the visible area without resizing the layout viewport.
    // Leave the stage in place while the browser handles pinch zoom.
    if (v && viewport && viewport.scale > 1.01) return;
    var visible = viewport && viewport.width > 0 && viewport.height > 0 && Math.abs(viewport.scale - 1) < .01;
    var width = visible ? viewport.width : window.innerWidth;
    var height = visible ? viewport.height : window.innerHeight;
    if (!(width && height)) return;
    var x = visible ? viewport.offsetLeft : 0, y = visible ? viewport.offsetTop : 0;
    var portrait = height > width, w = Math.max(width, height), h = Math.min(width, height);
    var dpr = Math.min(window.devicePixelRatio || 1, 1.7, 1950 / w);
    if (v && v.w === w && v.h === h && v.portrait === portrait && v.density === dpr && v.x === x && v.y === y) return;
    if (paint.gesture) { paint.gesture = paint.last = null; noMouseUntil = Date.now() + 400; }
    // Size the root as well so WebKit cannot clip taps to the previous orientation.
    root.style.setProperty('--view-width', width + 'px');
    root.style.setProperty('--view-height', height + 'px');
    root.style.setProperty('--view-x', x + 'px');
    root.style.setProperty('--view-y', y + 'px');
    stage.dataset.orientation = portrait ? 'portrait' : 'landscape';
    var scale = Math.max(w / W, h / H);
    v = { w:w, h:h, x:x, y:y, portrait:portrait, rect:stage.getBoundingClientRect(), artW:W*scale, artH:H*scale,
      left:(w-W*scale)/2, top:(h-H*scale)/2, density:dpr };
    world.style.width = v.artW + 'px';
    world.style.height = v.artH + 'px';
    world.style.left = v.left + 'px';
    world.style.top = v.top + 'px';
    [frost, fx].forEach(function (canvas) {
      canvas.width = Math.ceil(w * dpr); canvas.height = Math.ceil(h * dpr);
    });
    [frostCtx, fxCtx].forEach(function (ctx) { ctx.setTransform(dpr, 0, 0, dpr, 0, 0); });
    var foot = scenePoint(landscape.track);
    trail.style.left = clamp(foot.x, 56, w - 56) + 'px';
    // Keep the prints on visible snow when a wide viewport crops the foreground.
    trail.style.top = clamp(foot.y, h * .68, h - Math.max(38, h * .16)) + 'px';
    if (paint.phase === 'cover' || paint.phase === 'opening') {
      var iceDpr = Math.min(dpr, 1.4);
      ice.width = Math.ceil(w * iceDpr); ice.height = Math.ceil(h * iceDpr);
      iceCtx.setTransform(iceDpr, 0, 0, iceDpr, 0, 0);
      drawCoverIce();
    }
    renderFrost();
    report();
    if (reduced()) drawFrame(performance.now());
  }
  function queueResize() {
    if (resizeId) cancelAnimationFrame(resizeId);
    resizeId = requestAnimationFrame(function () { resizeId = 0; resize(); });
  }
  function reduced() { return motion.matches; }

  // Pre-render a textured brush. Painting is a composition pass only, so
  // WebKit never has to read back a full-size canvas during a finger move.
  function makeBrush() {
    var sprite = document.createElement('canvas');
    var n = sprite.width = sprite.height = 128;
    var ctx = sprite.getContext('2d'), img = ctx.createImageData(n, n), data = img.data;
    for (var y = 0; y < n; y++) for (var x = 0; x < n; x++) {
      var xx = (x + .5) / (n / 2) - 1, yy = (y + .5) / (n / 2) - 1;
      var angle = Math.atan2(yy, xx), r = Math.sqrt(xx * xx + yy * yy);
      var rim = .91 + .042 * Math.sin(9 * angle + 2.2) + .025 * Math.sin(21 * angle);
      var a = clamp((rim - r) / (rim - .72), 0, 1);
      if (a > .02 && a < .98) a = clamp(a + .10*Math.sin(x * 6.23 + y * 13.7),0,1);
      data[(y * n + x) * 4 + 3] = Math.round(255 * a);
    }
    ctx.putImageData(img, 0, 0);
    return sprite;
  }
  function makeFlake() {
    var sprite = document.createElement('canvas');
    sprite.width = sprite.height = 32;
    var ctx = sprite.getContext('2d');
    var g = ctx.createRadialGradient(16, 16, 1, 16, 16, 16);
    g.addColorStop(0, 'rgba(255,251,243,1)');
    g.addColorStop(.27, 'rgba(246,239,252,.93)');
    g.addColorStop(.61, 'rgba(207,221,255,.34)');
    g.addColorStop(1, 'rgba(178,207,255,0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, 32, 32);
    return sprite;
  }
  function renderFrost() {
    if (!v || paint.phase === 'lit') return;
    var ctx = frostCtx;
    ctx.save();
    ctx.globalCompositeOperation = 'source-over';
    ctx.clearRect(0, 0, v.w, v.h);
    var g = ctx.createLinearGradient(0, v.top, 0, v.top + v.artH);
    g.addColorStop(0, '#101b38'); g.addColorStop(.26, '#293f63');
    g.addColorStop(.59, '#7a84a5'); g.addColorStop(1, '#b7c0e0');
    ctx.fillStyle = g; ctx.fillRect(0, 0, v.w, v.h);
    var moon = scenePoint([365/W, 124/H]), unit = v.artH / H;
    halo(ctx, moon.x, moon.y, 133 * unit, '#c8e8ff', .29);
    ctx.fillStyle = '#c5dafa'; ctx.beginPath(); ctx.arc(moon.x, moon.y, 36 * unit, 0, TAU); ctx.fill();
    for (var i = 0; i < stars.length; i++) {
      var p = scenePoint(stars[i]); ctx.globalAlpha = stars[i][3] * .7;
      ctx.fillStyle = '#e1ecff'; ctx.beginPath(); ctx.arc(p.x, p.y, Math.max(.32,stars[i][2]*unit), 0, TAU); ctx.fill();
    }
    ctx.globalAlpha = 1;
    if (cold.complete && cold.naturalWidth) ctx.drawImage(cold, v.left, v.top, v.artW, v.artH);
    var glass = ctx.createLinearGradient(0, 0, v.w * .19, v.h);
    glass.addColorStop(0, '#9bceeb0d'); glass.addColorStop(.50, '#b7d9ff06');
    glass.addColorStop(1, '#91a5d536');
    ctx.fillStyle = glass; ctx.fillRect(0, 0, v.w, v.h);
    drawIce(ctx);
    ctx.globalCompositeOperation = 'destination-out';
    ctx.drawImage(history, 0, 0, v.w, v.h);
    ctx.restore();
  }
  function drawIce(ctx) {
    // Fine frost veins are kept at the edge of the view to leave the town clear.
    var seed = 4813;
    function rand() { seed = (Math.imul(seed,1664525) + 1013904223) >>> 0; return seed / 4294967296; }
    function branch(x, y, a, l, k, weight) {
      var hand = a + (rand() - .5) * .35, u = x + Math.cos(hand)*l, t = y + Math.sin(hand)*l;
      ctx.lineWidth = weight; ctx.beginPath(); ctx.moveTo(x,y);
      ctx.quadraticCurveTo((x + u)*.5 + (rand()-.5)*l*.2, (y + t)*.5, u,t); ctx.stroke();
      if (!k) return;
      for (var j = 1; j < 4; j++) {
        var f = j * .216, side = j % 2 ? -1 : 1;
        branch(x+(u-x)*f, y+(t-y)*f, hand+side*(.44+rand()*.34), l*(.39-f*.24)*(1+rand()*.42), k-1, weight*.54);
      }
      branch(u,t,hand+(rand()-.5)*.42,l*(.30+rand()*.24),k-1,weight*.62);
    }
    ctx.save();
    ctx.lineCap = 'round'; ctx.strokeStyle = '#d9f2ff58';
    for (var n = 0; n < 15; n++) {
      var edge = n % 4, width = v.w, height = v.h, len = height * (.075 + rand()*.105);
      if (edge === 0) branch(width*rand(),-2,1.35+rand(),len,2,.91);
      if (edge === 1) branch(width+2,height*rand(),2.82+rand(),len,2,.91);
      if (edge === 2) branch(width*rand(),height+2,-2.22+rand(),len,2,.86);
      if (edge === 3) branch(-2,height*rand(),-.71+rand(),len,2,.91);
    }
    ctx.fillStyle = '#def2ff';
    for (var i=0; i<150; i++) {
      var x = rand()*v.w, y = rand()*v.h;
      if (Math.min(x, v.w-x, y, v.h-y) > v.h*.18 && rand() > .17) continue;
      ctx.globalAlpha = .12+rand()*.28; ctx.beginPath(); ctx.arc(x,y,.28+rand()*1.16,0,TAU); ctx.fill();
    }
    ctx.restore();
  }
  function drawCoverIce() {
    var ctx = iceCtx, w = v.w, h = v.h, seed = 23087;
    function rand() { seed = (Math.imul(seed,1664525)+1013904223)>>>0; return seed/4294967296; }
    function needle(x,y,angle,len,depth,weight) {
      var bend = (rand()-.5)*.36, dx = Math.cos(angle)*len, dy = Math.sin(angle)*len;
      var bx = -dy*bend, by = dx*bend;
      ctx.lineWidth = weight; ctx.beginPath(); ctx.moveTo(x,y);
      ctx.quadraticCurveTo(x+dx*.47+bx,y+dy*.47+by,x+dx,y+dy); ctx.stroke();
      if (!depth) return;
      for (var j=0; j<(depth===3?12:7); j++) {
        var frac = .14 + j*(depth===3?.065:.112) + rand()*.027, side = j%2?1:-1;
        var sx = x+dx*frac+bx*2*frac*(1-frac), sy = y+dy*frac+by*2*frac*(1-frac);
        var child = len*(.38-frac*.24)*(1+rand()*.7);
        needle(sx,sy,angle+side*(.47+rand()*.49),child,depth-1,weight*.66);
      }
    }
    ctx.lineCap = 'round';
    var plumes = [
      [.012,.02,.70,.53],[-.026,.29,.06,.44],[.155,-.045,1.15,.39],[.26,-.075,1.32,.31],
      [.98,-.04,2.22,.52],[1.03,.23,2.93,.40],[.84,-.047,1.92,.26],
      [-.017,.92,-.46,.56],[.10,1.06,-1.06,.42],[.24,1.04,-1.63,.32],
      [1.015,.93,3.18,.61],[.91,1.034,-2.20,.43],[.76,1.05,-1.89,.38]
    ];
    plumes.forEach(function (p,i) {
      var x = w*p[0], y = h*p[1], len = h*p[3];
      var tint = ctx.createLinearGradient(x,y,x+Math.cos(p[2])*len,y+Math.sin(p[2])*len);
      tint.addColorStop(0, '#d3edff27'); tint.addColorStop(.25, i%3===0?'#b3dfff83':'#a6d5ff6b');
      tint.addColorStop(.66, '#95d3ff45'); tint.addColorStop(1, '#c5f3ff06');
      ctx.strokeStyle = tint;
      needle(x,y,p[2],len,i%3===1?2:3,Math.max(.85,h*.0028));
    });
    // Frost granules collect near the frame and thin out into the glass.
    for (var k=0; k<960; k++) {
      var x=rand()*w, y=rand()*h, edge=Math.min(x,w-x,y,h-y)/h;
      if (edge>.37 || (edge>.12 && rand()>.27)) continue;
      var size=.35+Math.pow(rand(),4)*2.45;
      ctx.globalAlpha=(1-edge*2)*(.04+rand()*.34);
      ctx.fillStyle=k%7===0?'#ffe0b2':'#d4f1ff';
      if (size<1.5) ctx.fillRect(x,y,size,size);
      else { ctx.beginPath(); ctx.arc(x,y,size*.48,0,TAU); ctx.fill(); }
    }
    ctx.globalAlpha=1;
  }
  function erase(x, y, rx, ry) {
    var irx = rx / .72, iry = ry / .72;
    var w = history.width, h = history.height;
    frostCtx.drawImage(brush, (x - irx) * v.w, (y - iry) * v.h, irx * 2 * v.w, iry * 2 * v.h);
    historyCtx.drawImage(brush, (x - irx) * w, (y - iry) * h, irx * 2 * w, iry * 2 * h);
    var c0 = clamp(Math.floor((x-rx)*COLS),0,COLS-1), c1 = clamp(Math.floor((x+rx)*COLS),0,COLS-1);
    var r0 = clamp(Math.floor((y-ry)*ROWS),0,ROWS-1), r1 = clamp(Math.floor((y+ry)*ROWS),0,ROWS-1);
    for (var r=r0; r<=r1; r++) {
      var dy = ((r+.5)/ROWS-y)/ry;
      for (var c=c0; c<=c1; c++) {
        var index = r*COLS+c, dx = ((c+.5)/COLS-x)/rx;
        if (!explored[index] && dx*dx+dy*dy <= 1) { explored[index]=1; paint.covered++; }
      }
    }
  }
  function scratch(x, y) {
    if (paint.phase !== 'scratch') return;
    var from = paint.last, r = radius(), rx = r / v.w, ry = r / v.h;
    var dx = from ? x - from.x : 0, dy = from ? y - from.y : 0;
    var distance = Math.hypot(dx * v.w, dy * v.h);
    if (from && distance < 1.1) return;
    var before = paint.coverage;
    var n = from ? Math.max(1, Math.ceil(distance/(r*.34))) : 1;
    prompt.classList.add('used');
    frostCtx.save(); frostCtx.globalCompositeOperation = 'destination-out';
    for (var i=1; i<=n; i++) erase(from ? from.x+dx*i/n : x, from ? from.y+dy*i/n : y,rx,ry);
    frostCtx.restore();
    paint.last = {x:x,y:y};
    paint.coverage = paint.covered / explored.length;
    if (!reduced() && (paint.coverage > before || !from)) {
      launch(x*v.w, y*v.h, Math.min(9, 3 + n), 'finger', 18);
    }
    if (paint.coverage >= FINISH) reveal(false);
    report();
  }

  function preventTouch(e) {
    if (e.cancelable !== false) e.preventDefault();
    lastGesture = e.type + ' · ' + (e.defaultPrevented ? 'prevented' : e.cancelable ? 'allowed' : 'not cancelable');
    report();
  }
  function begin(kind, id, point, pointerType) {
    if (!v || paint.phase !== 'scratch') return;
    scrollOrigin = window.scrollY;
    paint.gesture = {kind:kind,id:id,pointerType:pointerType}; paint.last = null;
    scratch(point.x, point.y);
  }
  function end(kind, id) {
    var g = paint.gesture;
    if (!g || g.kind !== kind || g.id !== id) return;
    if (kind !== 'mouse') noMouseUntil = Date.now() + 530;
    paint.gesture = paint.last = null;
  }
  var capture = {capture:true,passive:false};
  document.addEventListener('touchstart',function(e){
    var g = paint.gesture;
    if (!(g && g.kind === 'touch') && (paint.phase !== 'scratch' || !surface.contains(e.target))) return;
    preventTouch(e);
    if (!e.changedTouches.length || (g && g.kind === 'touch')) return;
    var t = e.changedTouches[0], p = localPoint(t.clientX,t.clientY);
    if (g && g.kind === 'pointer') { g.kind = 'touch'; g.id = t.identifier; scratch(p.x,p.y); }
    else begin('touch',t.identifier,p);
    startSound();
  },capture);
  document.addEventListener('touchmove',function(e){
    var g = paint.gesture;
    if (!g || g.kind !== 'touch') return;
    preventTouch(e);
    for (var i=0;i<e.changedTouches.length;i++) {
      var t=e.changedTouches[i];
      if(t.identifier === g.id){var p=localPoint(t.clientX,t.clientY); scratch(p.x,p.y);}
    }
  },capture);
  function endTouch(e){
    if (!paint.gesture || paint.gesture.kind !== 'touch') return;
    if (e.type === 'touchend') preventTouch(e);
    for(var i=0;i<e.changedTouches.length;i++) end('touch',e.changedTouches[i].identifier);
  }
  document.addEventListener('touchend',endTouch,capture);
  document.addEventListener('touchcancel',endTouch,capture);
  if (window.PointerEvent) {
    surface.addEventListener('pointerdown',function(e){
      if (e.button !== 0 || paint.gesture || paint.phase !== 'scratch' || (e.pointerType==='mouse' && Date.now()<noMouseUntil)) return;
      lastGesture=e.pointerType + ' pointerdown';
      try { surface.setPointerCapture(e.pointerId); } catch (_) {}
      begin('pointer',e.pointerId,localPoint(e.clientX,e.clientY),e.pointerType);
      startSound();
    });
    surface.addEventListener('pointermove',function(e){
      var g=paint.gesture;
      if(!g || g.kind !== 'pointer' || g.id !== e.pointerId)return;
      lastGesture=e.pointerType + ' pointermove';
      var p=localPoint(e.clientX,e.clientY);scratch(p.x,p.y);
    });
    ['pointerup','pointercancel','lostpointercapture'].forEach(function(name){
      surface.addEventListener(name,function(e){end('pointer',e.pointerId);});
    });
  } else {
    surface.addEventListener('mousedown',function(e){
      if(e.button || paint.gesture || Date.now()<noMouseUntil || paint.phase!=='scratch')return;
      e.preventDefault();lastGesture='mouse';begin('mouse',0,localPoint(e.clientX,e.clientY));startSound();
    });
    window.addEventListener('mousemove',function(e){
      if(paint.gesture && paint.gesture.kind==='mouse'){var p=localPoint(e.clientX,e.clientY);scratch(p.x,p.y);}
    });
    window.addEventListener('mouseup',function(){end('mouse',0);});
  }
  document.addEventListener('contextmenu', function(e){if(paint.phase==='scratch') e.preventDefault();});

  function startCard(e) {
    if (paint.phase !== 'cover') return;
    keyReveal = e.detail === 0;
    openingAt = performance.now();
    thawOrigin = keyReveal ? {x:.5,y:.48} : localPoint(e.clientX,e.clientY);
    phase('opening');
    startSound();
    tune([66,73,78,81],.165,.034,.8);
    open.tabIndex = soundButton.tabIndex = -1;
    setTimeout(function () {
      cover.hidden = true;
      if (clipProperty) cover.style.removeProperty(clipProperty);
      ice.width = ice.height = 1;
      village.removeAttribute('aria-hidden');
      surface.removeAttribute('aria-hidden'); surface.tabIndex = 0;
      phase('scratch');
      status.textContent = '冰面已经化开。用指尖擦亮雪夜。';
      if (keyReveal) surface.focus();
    }, reduced() ? 24 : THAW_MS);
  }
  open.addEventListener('click',startCard);
  surface.addEventListener('keydown',function(e){
    if(e.key==='Enter'||e.key===' '){e.preventDefault();reveal(true);}
  });
  function reveal(keyboard) {
    if (paint.phase !== 'scratch') return;
    if (keyboard) keyReveal = true;
    litAt = performance.now();
    phase('revealing');
    if(document.activeElement===surface)surface.blur();
    surface.setAttribute('aria-hidden','true');surface.tabIndex=-1;
    var star = scenePoint(landscape.star);
    if (!reduced()) launch(star.x,star.y,86,'finale',v.h*.5);
    tune([74,78,81,86,90,93],.104,.075,1.1);
    setTimeout(function () {
      trail.hidden = false; trail.tabIndex = 0;
      phase('lit');
      status.textContent = '小镇已经点亮。圣诞快乐！';
      $('blessing').classList.add('play');
      if (keyReveal) trail.focus();
      if (reduced()) setTimeout(function(){$('blessing').classList.remove('play');},6100);
    }, reduced() ? 24 : 720);
  }
  function showLetter() {
    if (paint.phase !== 'lit' || !letter.hidden) return;
    letter.hidden = false;
    closeLetter.focus();
    village.setAttribute('aria-hidden','true');
    trail.tabIndex = -1;
    status.textContent = '你发现了朱迪的隐藏来信。';
    tune([78,81,86,88,90],.119,.052,.76);
  }
  function hideLetter() {
    if (letter.hidden) return;
    letter.hidden = true;
    village.removeAttribute('aria-hidden');trail.tabIndex = 0;trail.focus();
  }
  trail.addEventListener('click',showLetter);
  closeLetter.addEventListener('click',hideLetter);
  letter.addEventListener('click',function(e){if(e.target===letter)hideLetter();});
  letter.addEventListener('keydown',function(e){
    if(e.key==='Escape'){e.preventDefault();hideLetter();}
    if(e.key==='Tab'){e.preventDefault();closeLetter.focus();}
  });

  function startSound() {
    if (!musicAllowed || document.hidden) return;
    if (!score) {
      score = new Audio();
      score.loop = true;
      score.preload = 'none';
      score.src = 'lantern-waltz.mp3';
    }
    if (score.paused && !score.error) {
      audioState = 'loading';
      // Call play inside the tap handler for WebKit. The media loads independently.
      var request = score.play();
      if (request) request.then(function () {
        if (musicAllowed && !document.hidden && !score.paused) { audioState='playing';report(); }
      }, function (error) {
        if (musicAllowed && !document.hidden && error.name !== 'AbortError') {
          audioState=score.error ? 'unavailable' : 'awaiting tap';report();
        }
      });
      report();
    }
    var Context = window.AudioContext || window.webkitAudioContext;
    if (!Context) return;
    try {
      if (!audioCtx) { audioCtx = new Context(); chimeGain = audioCtx.createGain(); chimeGain.gain.value=.38; chimeGain.connect(audioCtx.destination); }
      if(audioCtx.state!=='running') audioCtx.resume().catch(function(){});
    } catch (_) {}
  }
  function tune(notes, step, volume, decay) {
    if (!musicAllowed || !chimeGain) return;
    var now = audioCtx.currentTime + .035;
    notes.forEach(function(midi,i){
      var at=now+i*step, gain=audioCtx.createGain();
      gain.connect(chimeGain); gain.gain.setValueAtTime(.0001,at);
      gain.gain.exponentialRampToValueAtTime(volume*(1-i*.065),at+.018);
      gain.gain.exponentialRampToValueAtTime(.0001,at+decay+i*.08);
      var hz=440*Math.pow(2,(midi-69)/12);
      [1,2.006,3.98].forEach(function(r,j){
        var osc=audioCtx.createOscillator(), partial=audioCtx.createGain();
        osc.frequency.value=hz*r;partial.gain.value=[1,.26,.11][j];osc.connect(partial).connect(gain);
        osc.start(at);osc.stop(at+decay+i*.08+.02);
      });
    });
  }
  function toggleMusic() {
    musicAllowed = !musicAllowed;
    soundButton.setAttribute('aria-pressed',String(musicAllowed));
    if (!musicAllowed) {
      if (score) score.pause();
      audioState='muted';
      if(chimeGain)chimeGain.gain.setTargetAtTime(.0001,audioCtx.currentTime,.025);
    } else if (paint.phase !== 'cover') {
      if(chimeGain)chimeGain.gain.setTargetAtTime(.38,audioCtx.currentTime,.025);
      startSound();
    } else audioState='waiting';
    report();
  }
  soundButton.addEventListener('click',toggleMusic);
  document.addEventListener('keydown',function(e){if(e.key.toLowerCase()==='m' && !e.repeat)toggleMusic();});

  function buildStars() {
    var seed=24412, g=$('sky-stars');
    function rand(){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296;}
    for (var i=0;i<90;i++) {
      var p=[rand(),.015+rand()*.38,.48+rand()*1.27,.22+rand()*.55];stars.push(p);
      var el=document.createElementNS('http://www.w3.org/2000/svg','circle');
      el.setAttribute('cx',p[0]*W);el.setAttribute('cy',p[1]*H);el.setAttribute('r',p[2]);
      el.setAttribute('opacity',p[3]);el.setAttribute('fill',i%5?'#fff4e8':'#c8edff');g.appendChild(el);
    }
  }
  function halo(ctx,x,y,r,color,alpha) {
    if (r < 1 || alpha <= 0) return;
    ctx.save();ctx.globalAlpha=alpha;
    var g=ctx.createRadialGradient(x,y,0,x,y,r);
    g.addColorStop(0,color);g.addColorStop(1,color+'00');ctx.fillStyle=g;ctx.fillRect(x-r,y-r,2*r,2*r);ctx.restore();
  }
  function glint(ctx,x,y,r,color,alpha,angle){
    if(alpha<=0||r<=0)return;
    ctx.save();ctx.translate(x,y);if(angle)ctx.rotate(angle);ctx.globalAlpha=clamp(alpha,0,1);ctx.fillStyle=color;
    ctx.beginPath();ctx.moveTo(0,-r);ctx.quadraticCurveTo(r*.105,-r*.12,r*.70,0);ctx.quadraticCurveTo(r*.105,r*.12,0,r);
    ctx.quadraticCurveTo(-r*.105,r*.12,-r*.70,0);ctx.quadraticCurveTo(-r*.105,-r*.12,0,-r);ctx.fill();ctx.restore();
  }
  function buildSnow(){
    if(snow.length)return;
    for (var i=0; i<288; i++) {
      var layer = i%13===0 ? 2 : i%3===0 ? 1 : 0;
      var r = Math.random(), scale = Math.random();
      snow.push({x:Math.random()*1.18,y:Math.random()*1.14,layer:layer,phase:Math.random()*TAU,
        size:layer===2 ? 3.8+r*6.2 : layer===1 ? 1.4+r*3.3 : .72+r*1.05,
        vx:layer===2 ? .26+r*.25 : layer===1 ? .12+r*.14 : .063+r*.079,
        vy:layer===2 ? .21+r*.14 : layer===1 ? .10+r*.10 : .035+r*.067,
        alpha:.28+scale*.72});
    }
  }
  function falling(ctx,t,uncovered){
    var count = clamp(Math.round(v.w*v.h/1860),132,snow.length);
    var gust = .11*Math.sin(t*.57)+.025*Math.sin(t*1.4), scale = clamp(v.h/440,.82,1.4);
    var onGlass = count*.58, visible = onGlass+(count-onGlass)*uncovered;
    ctx.fillStyle = '#e5f2ff';
    for (var i=0; i<visible; i++) {
      var p=snow[i], sway=Math.sin(p.phase+t*(.7+.14*p.layer));
      var wind=(t*p.vx+gust*(.44+p.layer*.28)+sway*.020*(1+p.layer))*v.h/v.w;
      var x=(((p.x+wind+1.18)%1.18)-.09)*v.w;
      var y=(((p.y+t*p.vy+.014*sway+1.14)%1.14)-.07)*v.h;
      var size=p.size*scale, fade=clamp((visible-i)/9,0,1);
      ctx.globalAlpha=(p.layer===2?.82:p.layer===1?.75:.68)*p.alpha*fade;
      if(p.layer===0) ctx.fillRect(x,y,size,size);
      else ctx.drawImage(flake,x-size*.63,y-size*.5,size*1.26,size);
    }
    ctx.globalAlpha=1;
  }
  function launch(x,y,n,kind,speed){
    var now=performance.now();
    while(sparks.length+n>200)sparks.shift();
    for(var i=0;i<n;i++){
      var a=Math.random()*TAU,r=speed*(.24+Math.random()*.79),isFinger=kind==='finger';
      sparks.push({x:x+(Math.random()-.5)*(isFinger?22:8),y:y+(Math.random()-.5)*10,
        vx:Math.cos(a)*r,vy:Math.sin(a)*r-(isFinger?22:48),size:.85+Math.pow(Math.random(),2)*(isFinger?3.2:8.3),
        hue:isFinger&&i%4===0?'#d2f2ff':palette[i%palette.length], born:now, life:isFinger?.38+Math.random()*.45:.76+Math.random()*1.20,
        a:a,shape:Math.random()>.54});
    }
  }
  function comet(ctx,a,b,amount,style,bend){
    if(amount<=0||amount>=1.14)return;
    var q=clamp(amount,0,1), fade=amount>.92?1-clamp((amount-.92)/.22,0,1):1;
    function point(t){return{x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t-v.h*Math.sin(Math.PI*t)*(bend === undefined ? .33 : bend)};}
    for(var i=14;i>=0;i--){
      var u=q-i*.011;if(u<0)continue;var p=point(u),f=1-i/15;
      if(i%3===0) halo(ctx,p.x,p.y,17*f+2,style === 'blue'?'#a9e9ff':'#ffc57d',.29*f*fade);
      glint(ctx,p.x,p.y,(4.7*f+1.3),i%4?'#fff0be':'#ffbf84',.78*f*fade,.63);
    }
    var head=point(q);halo(ctx,head.x,head.y,29,style==='blue'?'#b7e7ff':'#ffd077',.39*fade);
    glint(ctx,head.x,head.y,10.6,'#fff5c7',.97*fade,.8);
  }
  function drawOpening(ctx,now){
    var t=clamp((now-openingAt)/THAW_MS,0,1), w=v.w, h=v.h;
    var stretch=smooth(.31,.93,t), ox=thawOrigin.x*w, oy=thawOrigin.y*h;
    var x=ox+(w*.51-ox)*stretch*.48, y=oy+(h*.49-oy)*stretch*.34;
    var far=Math.hypot(Math.max(x,w-x),Math.max(y,h-y));
    var size=h*(.008+.27*smooth(.035,.38,t)+.17*smooth(.25,.59,t))+far*1.14*smooth(.43,.99,t);
    var hot=smooth(0,.12,t)*(1-smooth(.19,.61,t));
    halo(ctx,ox,oy,h*(.09+t*.7),'#ffc18b',hot*.36);
    halo(ctx,ox,oy,h*(.021+t*.26),'#fff3d4',hot*.54);
    if (!clipProperty) return;

    // The same contour reveals the scene and lights the receding ice on its edge.
    var path=[], points=[], steps=103;
    ctx.beginPath();
    for (var i=0;i<steps;i++) {
      var a=i/steps*TAU;
      var fault=.102*Math.cos(3*a+.45)+.052*Math.sin(7*a-1.12)+.038*Math.sin(13*a+.45*t);
      fault+=.019*Math.sin(34*a-.68*t)+.009*Math.sin(57*a+.48*t);
      var r=size*(1+fault), px=x+Math.cos(a)*r*(.84+.39*stretch), py=y+Math.sin(a)*r*(1.17-.16*stretch);
      points.push([px,py,a]);
      path.push((100*px/w).toFixed(3)+'% '+(100*py/h).toFixed(3)+'%');
      if(i)ctx.lineTo(px,py);else ctx.moveTo(px,py);
    }
    ctx.closePath();
    cover.style.setProperty(clipProperty, 'polygon(evenodd,0 0,100% 0,100% 100%,0 100%,0 0,'+path.join(',')+','+path[0]+',0 0)');
    var edge=smooth(.018,.21,t)*(1-smooth(.67,.98,t));
    ctx.lineJoin='round';
    ctx.globalAlpha=edge*.08; ctx.strokeStyle='#b2d6fd'; ctx.lineWidth=h*.038; ctx.stroke();
    ctx.globalAlpha=edge*.19; ctx.strokeStyle='#76bde8'; ctx.lineWidth=h*.016; ctx.stroke();
    ctx.globalAlpha=edge*.33; ctx.strokeStyle='#a4dcf9'; ctx.lineWidth=h*.0048; ctx.stroke();
    ctx.globalAlpha=edge*.55; ctx.strokeStyle='#e4f7ff'; ctx.lineWidth=.78; ctx.stroke();

    // Feathery cracks just ahead of the rim disperse into frost as it thaws.
    var fracture=edge*(1-smooth(.57,.88,t));
    if(fracture>0)for(var j=0;j<17;j++){
      var p=points[(j*23+5)%steps], px=p[0], py=p[1], a=p[2];
      var hand=a+.16*Math.sin(j*3.1), side=j%2?-1:1;
      var span=h*(.048+.11*(.5+.5*Math.sin(j*17.8)))*smooth(.07,.32,t);
      var ax=Math.cos(hand), ay=Math.sin(hand), midX=px+ax*span*.62-ay*span*.11*side, midY=py+ay*span*.62+ax*span*.11*side;
      var shine=.30+.54*Math.pow(.5+.5*Math.sin(t*9+j*2.8),2);
      ctx.globalAlpha=fracture*shine*.7; ctx.strokeStyle='#ccefff'; ctx.lineWidth=.65;
      ctx.beginPath(); ctx.moveTo(px,py); ctx.lineTo(midX,midY); ctx.lineTo(px+ax*span,py+ay*span); ctx.stroke();
      ctx.globalAlpha=fracture*shine*.43;
      ctx.beginPath(); ctx.moveTo(midX,midY); ctx.lineTo(midX+span*Math.cos(hand+side*.70)*.55,midY+span*Math.sin(hand+side*.70)*.55); ctx.stroke();
      glint(ctx,px,py,.8+shine*2.1,j%5?'#dcf6ff':'#fff0cf',fracture*shine,hand);
    }
    ctx.globalAlpha=1;
    ctx.lineJoin='miter';
  }
  var bulbOrder=landscape.bulbs.filter(function(_,i){return i%2===0;});
  var waveWindows=landscape.windows.slice().sort(function(a,b){return Math.abs(a[0]-.51)-Math.abs(b[0]-.51);});
  var windowBursts=0;
  var fireworks = [
    {at:.18,len:1.12,end:[.765,.205],bend:.168,color:'gold',spray:24},
    {at:.36,len:1.03,end:[.249,.244],bend:.156,color:'blue',spray:21},
    {at:.55,len:1.21,end:[.886,.29],bend:.10,color:'gold',spray:26},
    {at:.66,len:1.10,end:[.147,.295],bend:.125,color:'gold',spray:17},
    {at:1.11,len:.87,end:[.664,.167],bend:.095,color:'blue',spray:15}
  ];
  function starsAcrossSky(ctx,star,time){
    fireworks.forEach(function(path){
      var elapsed=(time-path.at)/path.len;
      if(elapsed<=0||elapsed>=1.18)return;
      var end=scenePoint(path.end);
      end.x=clamp(end.x,v.w*.085,v.w*.915);
      end.y=Math.max(v.h*.095,end.y);
      comet(ctx,star,end,elapsed,path.color,path.bend);
      if(elapsed>.91&&!path.burst){
        path.burst=true;launch(end.x,end.y,path.spray,'finale',v.h*.18);
      }
    });
  }
  function brightTown(ctx,t,now){
    var since=(now-litAt)/1000, star=scenePoint(landscape.star);
    var wave=clamp(since/1.25,0,1);
    if(since<2.5)starsAcrossSky(ctx,star,since);
    if(since<2.2){
      var strength=Math.sin(Math.PI*clamp(since/2.2,0,1));
      halo(ctx,star.x,star.y,v.h*(.29+wave*.37),'#ffa46a',strength*.42);
      for(var i=0;i<8;i++){
        var a=i*Math.PI/4+t*.15;
        glint(ctx,star.x,star.y,v.h*(.07+wave*.079),'#ffe6ac',strength*.55,a);
      }
      while(windowBursts<waveWindows.length && windowBursts/Math.max(1,waveWindows.length-1)<=wave){
        var p=scenePoint(waveWindows[windowBursts++]);launch(p.x,p.y,3,'window',v.h*.098);
      }
    }
    halo(ctx,star.x,star.y,v.h*.13,'#ffcd6a',.13+.105*Math.sin(t*2.24));
    glint(ctx,star.x,star.y,v.h*.036,'#fff7ba',.32+.21*Math.sin(t*2.28),.18*Math.sin(t*.34));
    for(var j=0;j<bulbOrder.length;j++){
      var b=bulbOrder[j], pulse=(.5+.5*Math.sin(t*(1.81+(j%7)*.16)+j*2.368))**10;
      if(pulse<.15)continue;
      var at=scenePoint(b), sz=(.55+pulse*2.1)*Math.max(.71,v.h/590);
      if(j%5===0)halo(ctx,at.x,at.y,sz*4.3,palette[b[2]],pulse*.29);
      glint(ctx,at.x,at.y,sz*1.74,palette[b[2]],pulse*.65);
    }
    landscape.smoke.forEach(function(p,i){
      var from=scenePoint(p);
      for(var s=0;s<2;s++){
        var n=(t*.32+i*.37+s*.51)%1;
        var opacity=Math.sin(Math.PI*n)*.105;
        halo(ctx,from.x+v.h*(.040*n+.013*Math.sin(n*7+i)),from.y-v.h*.080*n,
          v.h*(.012+n*.028),'#d8bfda',opacity);
      }
    });
  }
  function drawFrame(now) {
    if (!v) return;
    var ctx=fxCtx,t=(now-started)/1000;
    ctx.clearRect(0,0,v.w,v.h);
    if(reduced())return;
    if (paint.phase === 'opening') drawOpening(ctx,now);
    if (paint.phase === 'revealing' || paint.phase === 'lit') brightTown(ctx,t,now);
    falling(ctx,t,paint.phase === 'cover' ? 0 : paint.phase === 'opening' ? smooth(.14,.85,(now-openingAt)/THAW_MS) : 1);
    for(var i=sparks.length-1;i>=0;i--){
      var p=sparks[i],time=(now-p.born)/1000,q=time/p.life;
      if(q>=1){sparks.splice(i,1);continue;}
      var x=p.x+p.vx*time*(1-q*.22),y=p.y+p.vy*time+44*time*time;
      var alpha=(1-q)**1.45*Math.min(1,time*30),r=p.size*(1-q*.52);
      if(p.shape){glint(ctx,x,y,r,p.hue,alpha,p.a+time);}
      else{ctx.save();ctx.globalAlpha=alpha*.76;ctx.fillStyle=p.hue;ctx.beginPath();ctx.arc(x,y,r*.54,0,TAU);ctx.fill();ctx.restore();}
    }
  }
  var lastFrame=0;
  function loop(now){
    frameId=0;
    if(document.hidden||reduced())return;
    if(now-lastFrame>(paint.phase === 'opening' ? 13 : 21)){drawFrame(now);lastFrame=now;}
    frameId=requestAnimationFrame(loop);
  }
  function refreshMotion(){
    if(frameId){cancelAnimationFrame(frameId);frameId=0;}
    if(document.hidden||reduced()){if(v)fxCtx.clearRect(0,0,v.w,v.h);return;}
    frameId=requestAnimationFrame(loop);
  }
  function resetGesture() { paint.gesture=paint.last=null; }
  document.addEventListener('visibilitychange',function(){
    if(document.hidden){if(score)score.pause();if(audioCtx)audioCtx.suspend().catch(function(){});resetGesture();}
    else if(paint.phase!=='cover'&&score){startSound();}
    refreshMotion();
  });
  window.addEventListener('blur',resetGesture);
  window.addEventListener('resize',queueResize,{passive:true});
  window.addEventListener('orientationchange',queueResize,{passive:true});
  window.addEventListener('pageshow',queueResize,{passive:true});
  if(viewport){
    viewport.addEventListener('resize',queueResize,{passive:true});
    viewport.addEventListener('scroll',queueResize,{passive:true});
  }
  if(motion.addEventListener)motion.addEventListener('change',refreshMotion);
  if(debug)window.addEventListener('scroll',report,{passive:true});
  buildStars();buildSnow();resize();refreshMotion();report();
}());
