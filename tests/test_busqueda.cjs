'use strict';
/* Ejecutar desde cualquier carpeta: node /ruta/al/proyecto/tests/test_busqueda.cjs.
 * Regresiones funcionales detectadas en la auditoría del prototipo.
 * Se ejecuta el catálogo y el motor reales, sin duplicar su algoritmo.
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '..');
const context = {
  window: {},
  document: {
    querySelector() { return null; },
    querySelectorAll() { return []; },
    getElementById() { return null; }
  },
  location: { hostname: 'tests.example' },
  console, Intl, URLSearchParams, Map, Set, Date,
  Option: function Option() {}
};
vm.createContext(context);
for (const file of ['data/catalogo-v2.js', 'app.js']) {
  vm.runInContext(fs.readFileSync(path.join(root, file), 'utf8'), context, { filename: file });
}
const { MENIGAR_CATALOG: catalog, MENIGAR_SEARCH: engine } = context.window;
assert.ok(Array.isArray(catalog) && catalog.length > 0, 'Debe cargarse el catálogo real.');
assert.equal(typeof engine?.search, 'function', 'Debe cargarse el motor real.');
let passed = 0;
function test(name, run) {
  run();
  passed += 1;
  console.log('✓ ' + name);
}
function ids(results) { return Array.from(results, item => item.record.uid); }

test('Las claves son únicas y recuperan exactamente la misma ficha.', () => {
  assert.equal(new Set(catalog.map(record => record.uid)).size, catalog.length);
  for (const record of catalog) {
    assert.strictEqual(engine.getById(record.uid), record);
    assert.equal(record.localPath, new URL(record.url).pathname, 'Cada ficha conserva la dirección de su página de WordPress.');
  }
});

test('La ficha Jaguar con guion bajo conserva su dirección completa.', () => {
  const record = engine.getById('abs-1786');
  assert.ok(record);
  assert.equal(record.localPath, '/reparacion-abs/jaguar/x-type-2001-2009-bosch_57/');
  assert.ok(fs.existsSync(path.join(root, record.localPath, 'index.html')), 'La ficha se genera en esa dirección.');
});

test('El enlace de cada resultado admite la dirección de WordPress de todas las fichas.', () => {
  // safeLocal() turns any other value into the services page; it must never do that to a real ficha.
  const source = fs.readFileSync(path.join(root, 'app.js'), 'utf8');
  const safeLocal = new RegExp(source.match(/const safeLocal = value => \/(.+?)\/\.test\(/)[1]);
  for (const record of catalog) assert.ok(safeLocal.test(record.localPath), record.localPath);
  for (const value of ['//otro.example/', 'javascript:alert(1)', '/reparacion-abs/../servidor.py', 'https://otro.example/x/']) {
    assert.equal(safeLocal.test(value), false, value);
  }
});

test('Referencia exacta: espacios y guiones conservan resultados y orden.', () => {
  const expected = engine.search('94003-07010');
  assert.ok(expected.length > 0);
  for (const query of ['94003 07010', '9400307010', '94003.07010']) {
    assert.deepEqual(ids(engine.search(query)), ids(expected));
  }
  assert.equal(expected[0].record.uid, 'main-13285');
  assert.equal(expected[0].match, 'Referencia coincidente');
});

test('07010 es una referencia parcial; nunca un código de avería diagnosticado.', () => {
  const results = engine.search('07010');
  assert.ok(results.length > 0);
  assert.ok(results.every(item => !/código de avería|diagn[oó]stic|reparable|garantiz/i.test(item.match)));
  assert.equal(results[0].match, 'Coincidencia parcial de referencia');
  assert.equal(results[0].record.uid, 'main-13285');
});

test('Honda → Civic → ABS conserva la ficha Civic 2016–2022, sin mostrar Mini.', () => {
  const results = engine.search('', { brand: 'Honda', model: 'Civic', component: 'abs' });
  assert.ok(results.length > 0);
  assert.ok(results.some(item => item.record.uid === 'abs-3198'));
  assert.ok(results.every(item => item.record.brand === 'Honda' && item.record.componentKey === 'abs'));
  assert.ok(results.every(item => !/mini|display/i.test(item.record.title)));
  const selected = engine.getById('abs-3198');
  assert.match(selected.title, /Civic 2016-2022/i);
  assert.match(selected.localPath, /civic/);
  assert.equal(selected.brand, 'Honda');
});

test('Una consulta formada solo por símbolos no muestra resultados arbitrarios.', () => {
  for (const query of ['%%%', '---', '?!', '...']) {
    assert.equal(engine.search(query).length, 0);
  }
});

test('Burbujas muestra opciones relacionadas y conserva su ficha individual.', () => {
  const results = engine.search('burbujas');
  assert.ok(results.length > 1, 'Un síntoma genérico debe permitir comparar alternativas.');
  assert.ok(results.every(item => item.match === 'Servicio relacionado'));
  assert.ok(results.every(item => engine.getById(item.record.uid) === item.record));
  assert.equal(context.location.href, undefined, 'El motor no debe seleccionar ni abrir una ficha por sí solo.');
});

test('Cuadro apagado muestra alternativas, sin diagnosticar ni seleccionar Ford Puma.', () => {
  const results = engine.search('cuadro apagado');
  assert.ok(results.length > 1);
  assert.ok(results.every(item => item.match === 'Servicio relacionado'));
  assert.ok(results.every(item => !/confirmad|garantiz|diagnosticad/i.test(item.match)));
  assert.equal(context.location.href, undefined);
});

test('Una referencia exacta se ordena antes de coincidencias parciales y texto.', () => {
  let verified = false;
  for (const record of catalog) {
    if (verified) break;
    for (const reference of record.references || []) {
      if (String(reference).length < 6) continue;
      const results = engine.search(reference);
      const hasExact = results.some(item => item.match === 'Referencia coincidente');
      const hasOther = results.some(item => item.match !== 'Referencia coincidente');
      if (!hasExact || !hasOther) continue;
      assert.equal(results[0].match, 'Referencia coincidente');
      let otherSeen = false;
      for (const item of results) {
        if (item.match !== 'Referencia coincidente') otherSeen = true;
        else assert.equal(otherSeen, false, 'Ninguna referencia exacta debe quedar tras otra coincidencia.');
      }
      verified = true;
      break;
    }
  }
  assert.ok(verified, 'Debe comprobarse una referencia del catálogo que tenga coincidencias exactas y parciales.');
});

test('Hyundai i30 display encuentra el listado que documenta ese modelo.', () => {
  const results = engine.search('i30 display', {brand:'Hyundai',model:'i30',component:'display'});
  assert.ok(results.some(item => item.record.uid === 'main-3915'));
  assert.ok(results.every(item => item.record.componentKey === 'display'));
  assert.equal(results.find(item => item.record.uid === 'main-3915').match, 'Servicio relacionado');
  assert.equal(engine.getById('main-1604').componentKey, 'cuadro');
});

test('Las referencias del cuadro i30 conservan ambas escrituras y el servicio específico.', () => {
  const filters = {brand:'Hyundai',model:'i30',component:'cuadro'};
  const original = engine.search('94003-2L410', filters);
  assert.equal(original[0].record.uid,'main-1604');
  assert.deepEqual(ids(original),ids(engine.search('940032L410', filters)));
  assert.ok(original.every(item=>item.record.uid!=='main-3915'));
});



// Exercise the production controllers with minimal DOM elements, not a copied state machine.
function controllerFixture(mode, search = '', viewport = 1280) {
  class Element {
    constructor() { this.value = ''; this.options = []; this.events = new Map(); this.hidden = false; this.innerHTML = ''; this.textContent = ''; this.attributes = {}; this.focused = false; this.open = false; this.dataset = {}; this.classList = { toggle() {} }; }
    addEventListener(name, action) { this.events.set(name, action); }
    emit(name, target = this) { this.events.get(name)?.({ preventDefault() {}, target }); }
    replaceChildren(...values) { this.options = values; this.value = values[0]?.value || ''; }
    add(option) { this.options.push(option); if (option.selected) this.value = option.value; }
    focus() { this.focused = true; }
    setAttribute(name, value) { this.attributes[name] = value; }
    removeAttribute(name) { delete this.attributes[name]; }
    scrollIntoView() {}
  }
  const nodes = new Map();
  const element = id => { if (!nodes.has(id)) nodes.set(id, new Element()); return nodes.get(id); };
  ['catalog-filter-form','catalog-query','catalog-advanced','catalog-brand','catalog-model','catalog-component','catalog-results','catalog-related-brand','results-count','results-pagination','active-filters','results-title','results-guidance','catalog-filter-panel','catalog-selection','catalog-selection-text','resultados'].forEach(element);
  const document = { events: new Map(), querySelector(selector) { return selector === '[data-catalog-edit]' && mode === 'catalogue' ? element('catalog-edit') : null; }, querySelectorAll() { return []; }, getElementById(id) { return nodes.get(id) || null; }, addEventListener(name, fn) { this.events.set(name, fn); } };
  const location = { hostname: 'tests.example', pathname:'/servicios/', search, assigned:'', assign(url) { this.assigned = url; } };
  const fixtureContext = { window: { events: new Map(), addEventListener(name, fn) { this.events.set(name, fn); } }, document, location, history:{ pushState(_a,_b,url) { location.search = url.includes('?') ? '?' + url.split('?')[1] : ''; }, replaceState(_a,_b,url) { location.search = url.includes('?') ? '?' + url.split('?')[1] : ''; } }, console, Intl, URLSearchParams, Map, Set, Date, matchMedia(query) { return {matches:query.includes('max-width') ? viewport <= 760 : true}; }, Option: function(label,value,_default,selected) { this.label = label; this.value = value; this.selected = selected; } };
  vm.createContext(fixtureContext);
  for (const file of ['data/catalogo-v2.js','app.js']) vm.runInContext(fs.readFileSync(path.join(root,file),'utf8'),fixtureContext,{filename:file});
  return { element, location, document, window:fixtureContext.window };
}

test('Hyundai i30 lleva a su ficha con el vehículo elegido, sin repetir los fallos en la tarjeta.', () => {
  const view = controllerFixture('catalogue','?marca=Hyundai&modelo=i30&pieza=cuadro');
  const html = view.element('catalog-results').innerHTML;
  assert.match(html,/href="\/reparacion-cuadro-instrumentos\/hyundai\/i30\/\?[^"]*modelo=i30/);
  assert.match(html,/familia=cuadro/);
  for (const fault of ['Fallo del display del cuadro de instrumentos','Fallo de vibración y parpadeos','Fallo en las agujas']) assert.equal(html.includes(fault),false,fault);
  assert.equal(view.element('catalog-advanced').open,false);
});

test('La tarjeta enseña foto, vehículo y pieza, en este orden.', () => {
  const html = controllerFixture('catalogue','?marca=Hyundai&modelo=i30&pieza=cuadro').element('catalog-results').innerHTML;
  assert.ok(html.indexOf('class="result-image"') < html.indexOf('class="result-vehicle"'));
  assert.ok(html.indexOf('class="result-vehicle"') < html.indexOf('<h3>'));
});

test('Cada tarjeta es un solo enlace a su ficha: sin fallos, referencias ni botón de consulta repetidos.', () => {
  // 9 Dec 2026, the user: the ficha already holds the faults, references and the consultation; repeating them
  // on the card only adds exits and noise.
  for (const search of ['?marca=Hyundai&pieza=cuadro','?pieza=cuadro','?q=94003-07010','?q=cuadro%20bmw']) {
    const html = controllerFixture('catalogue',search).element('catalog-results').innerHTML;
    const cards = (html.match(/<article\b[^>]*>[\s\S]*?<\/article>/g) || []).filter(value => !value.includes('result-card--variants'));
    assert.ok(cards.length > 0,search);
    for (const card of cards) {
      assert.equal((card.match(/<a\b/g) || []).length,1,'Un único enlace por tarjeta.');
      assert.match(card,/<h3><a href="\/[^"]+">/);
      for (const extra of ['solicitud.html','result-symptoms','result-references','result-models','result-actions','result-more','<details','Revisa esta ficha','Servicio relacionado']) assert.equal(card.includes(extra),false,extra);
    }
  }
  // A matched reference still says why the card is there.
  assert.match(controllerFixture('catalogue','?q=94003-07010').element('catalog-results').innerHTML,/result-match[^>]*><strong>Referencia coincidente<\/strong><br>94003-07010/);
});

test('En móvil se resume la búsqueda y Cambiar recupera los filtros; en escritorio quedan visibles.', () => {
  const search = '?marca=Hyundai&modelo=i30&pieza=cuadro';
  const mobile = controllerFixture('catalogue',search,390);
  assert.equal(mobile.element('catalog-filter-panel').hidden,true);
  assert.equal(mobile.element('catalog-selection').hidden,false);
  assert.equal(mobile.element('catalog-selection-text').textContent,'Hyundai · i30 · Cuadros de instrumentos');
  mobile.element('catalog-edit').emit('click');
  assert.equal(mobile.element('catalog-filter-panel').hidden,false);
  assert.equal(mobile.element('catalog-selection').hidden,true);
  assert.equal(mobile.element('catalog-brand').focused,true);
  mobile.element('catalog-filter-form').emit('submit');
  assert.equal(mobile.element('catalog-filter-panel').hidden,true);
  assert.equal(mobile.element('catalog-selection').hidden,false);
  assert.equal(mobile.element('results-count').focused,true);
  const desktop = controllerFixture('catalogue',search,1280);
  assert.equal(desktop.element('catalog-filter-panel').hidden,false);
  assert.equal(desktop.element('catalog-selection').hidden,true);
});

test('Los servicios genéricos no se cuentan como coincidencias del modelo.', () => {
  const filters = {brand:'BMW', model:'Modelo no documentado', component:'display'};
  assert.equal(engine.search('',filters).length,0);
  const generic = engine.brandOptions('',filters);
  assert.ok(generic.every(item => item.vehicleMatch === 'brand-only' && !item.record.model));
  const view = controllerFixture('catalogue','?marca=BMW&modelo=Modelo%20no%20documentado&pieza=display');
  if (!generic.length) { assert.match(view.element('results-count').textContent,/No tenemos una ficha/); assert.match(view.element('catalog-results').innerHTML,/¿No ves tu pieza/); }
  else { assert.match(view.element('results-guidance').textContent,/No hay una ficha específica/); }
  assert.equal(view.element('catalog-model').value,'Modelo no documentado','La consulta conserva el modelo del cliente.');
  assert.match(view.element('catalog-results').innerHTML,/modelo=Modelo\+no\+documentado/);
  if (generic.length) assert.match(view.element('catalog-results').innerHTML,/Consulta si sirve para tu modelo/);
});

test('Una página general permite consultar variantes sin afirmar una coincidencia de modelo.', () => {
  const record = engine.getById('main-3915');
  assert.equal(engine.vehicleMatch(record,'Hyundai','i30'),'documented');
  assert.equal(engine.vehicleMatch(record,'Hyundai','Otro modelo'),'brand-only');
  assert.equal(engine.search('',{brand:'Hyundai',model:'Otro modelo',component:'display'}).some(item=>item.record.uid==='main-3915'),false);
  assert.equal(engine.brandOptions('',{brand:'Hyundai',model:'Otro modelo',component:'display'}).some(item=>item.record.uid==='main-3915'),true);
});

test('Una referencia opcional abre su filtro y se puede retirar sin perder el vehículo.', () => {
  const view = controllerFixture('catalogue','?marca=Hyundai&modelo=i30&pieza=cuadro&q=94003-2L410');
  assert.equal(view.element('catalog-advanced').open,true);
  assert.match(view.element('catalog-results').innerHTML,/Referencia coincidente/);
  const chip = { dataset:{ removeFilter:'q' } };
  view.document.events.get('click')({target:{closest(selector) { return selector === '[data-remove-filter]' ? chip : null; }}});
  const params = new URLSearchParams(view.location.search);
  assert.equal(params.has('q'),false); assert.equal(params.get('modelo'),'i30'); assert.equal(params.get('pieza'),'cuadro');
  assert.match(view.element('catalog-results').innerHTML,/\/reparacion-cuadro-instrumentos\/hyundai\/i30\//);
  assert.equal(view.element('catalog-results').innerHTML.includes('94003-2L410'),false,'La búsqueda retirada no viaja a la ficha.');
});

test('El historial y la paginación conservan filtros y la página visible.', () => {
  const view = controllerFixture('catalogue','?marca=BMW&pieza=cuadro');
  assert.match(view.element('results-pagination').innerHTML,/pagina=2/);
  const page = {dataset:{resultPage:'2'}};
  view.document.events.get('click')({preventDefault(){},target:{closest(selector) { return selector === '[data-result-page]' ? page : null; }}});
  let params = new URLSearchParams(view.location.search);
  assert.equal(params.get('pagina'),'2'); assert.equal(params.get('marca'),'BMW'); assert.equal(params.get('pieza'),'cuadro');
  assert.match(view.element('results-count').textContent,/Mostrando 19/);
  view.location.search = '?marca=Hyundai&modelo=i30&pieza=display';
  view.window.events.get('popstate')();
  assert.equal(view.element('catalog-model').value,'i30');
  assert.match(view.element('catalog-results').innerHTML,/\/reparacion-displays\/reparacion-display-hyundai\/\?[^"#]*modelo=i30[^"#]*#modelo-i30"/);
});

test('Audi sin ficha específica muestra una consulta como alternativa principal y conserva el modelo.', () => {
  const filters = {brand:'Audi',model:'Mi modelo',component:'display'};
  assert.equal(engine.search('',filters).length,0);
  assert.ok(engine.brandOptions('',filters).some(item=>item.record.uid==='main-2303'));
  const view = controllerFixture('catalogue','?marca=Audi&modelo=Mi%20modelo&pieza=display');
  assert.match(view.element('results-title').textContent,/Servicios de Audi para consultar/);
  assert.match(view.element('results-guidance').textContent,/No hay una ficha específica para Mi modelo/);
  assert.equal(view.element('catalog-related-brand').hidden,true);
  const related = view.element('catalog-results').innerHTML;
  assert.match(related,/main-2303/);
  assert.match(related,/Consulta si sirve para tu modelo/);
  assert.match(related,/modelo=Mi\+modelo/);
  assert.match(related,/familia=display/);
});

test('BMW permite elegir aliases documentados y excluye componentes que no son modelos.', () => {
  const models = Array.from(engine.modelsFor('BMW'));
  for (const expected of ['Serie 1 E81/E87','X1 E84','Serie 5 E60','Serie 6 E63']) assert.ok(models.includes(expected),expected);
  assert.equal(models.includes('BMW Live Cockpit'),false);
  assert.equal(models.includes('BMW pantalla reposacabezas'),false);
  assert.equal(engine.vehicleMatch(engine.getById('main-2321'),'BMW','Serie 1'),'brand-only','El listado de displays permite consultar variantes sin afirmar toda una serie.');
  const filters = {brand:'BMW',model:'X1 E84',component:'display'};
  assert.ok(engine.search('',filters).some(item=>item.record.uid==='main-2321' && item.vehicleMatch==='documented'));
  assert.equal(engine.brandOptions('',filters).some(item=>item.record.uid==='main-2321'),false);
});

test('El alias BMW abre su grupo original y conserva el modelo elegido en la consulta.', () => {
  const view = controllerFixture('catalogue','?marca=BMW&modelo=X1%20E84&pieza=display');
  const html = view.element('catalog-results').innerHTML;
  assert.match(html,/\/reparacion-displays\/reparacion-display-bmw\/\?[^"#]*modelo=X1\+E84[^"#]*#modelo-serie-1-e81-e87-y-x1-e84"/);
  assert.match(html,/modelo=X1\+E84/);
  assert.match(html,/familia=display/);
});

test('Los fallos generales BMW no se atribuyen a un grupo que no los documenta.', () => {
  const record = engine.getById('main-2321');
  assert.ok(record.symptoms.length > 0,'La ficha general sí contiene fallos publicados.');
  const selected = controllerFixture('catalogue','?marca=BMW&modelo=X1%20E84&pieza=display').element('catalog-results').innerHTML;
  const card = selected.match(/<article[^>]*data-uid="main-2321"[^>]*>[\s\S]*?<\/article>/)?.[0];
  assert.ok(card);
  assert.equal(card.includes('result-symptoms'),false);
  for (const symptom of record.symptoms) assert.equal(card.includes(symptom),false,symptom);
  const general = controllerFixture('catalogue','?marca=BMW&pieza=display').element('catalog-results').innerHTML;
  assert.equal(general.includes('sintoma='),false,'Las tarjetas no repiten los fallos; están en la ficha.');
});

test('El catálogo limita piezas por marca, conserva la especialidad al cambiar de marca y solo la limpia si la nueva marca no la tiene.', () => {
  const view = controllerFixture('catalogue','?marca=BMW&modelo=X1%20E84&pieza=display');
  assert.equal(view.element('catalog-component').value,'display');
  assert.deepEqual(view.element('catalog-component').options.map(option=>option.value).filter(Boolean),['cuadro','abs','display','multimedia','cambio'],'Las piezas son las de la marca, sin limitarse al modelo elegido.');
  assert.equal(view.element('catalog-component').options.some(option=>option.value==='bluetooth'),false);
  const brand = view.element('catalog-brand'); brand.value = 'Fiat'; brand.emit('change');
  assert.equal(view.element('catalog-component').value,'display','Cambiar a otra marca que también tiene displays conserva la especialidad.');
  assert.equal(new URLSearchParams(view.location.search).get('pieza'),'display');
  assert.ok(view.element('catalog-component').options.some(option=>option.value==='bluetooth'));
  const comp = view.element('catalog-component'); comp.value = 'bluetooth'; comp.emit('change');
  assert.equal(view.element('catalog-component').value,'bluetooth');
  brand.value = 'BMW'; brand.emit('change');
  assert.equal(view.element('catalog-component').value,'','Si la nueva marca no documenta esa pieza minoritaria, se limpia.');
  const unknown = controllerFixture('catalogue','?marca=Marca%20desconocida&pieza=display');
  assert.equal(unknown.element('catalog-component').value,'display');
  assert.equal(unknown.element('catalog-component').options.length - 1,context.window.MENIGAR_FAMILIES.length);
});

test('Cambiar marca, modelo o quitar el chip de marca conserva ABS o Cuadros sin romper el filtro.', () => {
  const view = controllerFixture('catalogue','?pieza=abs&marca=BMW');
  const brand = view.element('catalog-brand');
  brand.value = 'Audi';
  brand.emit('change');
  let params = new URLSearchParams(view.location.search);
  assert.equal(params.get('marca'),'Audi');
  assert.equal(params.get('pieza'),'abs','Cambiar de marca dentro de ABS nunca borra pieza=abs.');
  const model = view.element('catalog-model');
  const audiAbsModels = Array.from(engine.modelsFor('Audi','abs'));
  assert.ok(audiAbsModels.length > 0);
  model.value = audiAbsModels[0];
  model.emit('change');
  params = new URLSearchParams(view.location.search);
  assert.equal(params.get('pieza'),'abs','Elegir modelo dentro de ABS nunca borra pieza=abs.');
  assert.equal(params.get('modelo'),audiAbsModels[0]);
  const chip = { dataset:{ removeFilter:'brand' } };
  view.document.events.get('click')({target:{closest(selector) { return selector === '[data-remove-filter]' ? chip : null; }}});
  params = new URLSearchParams(view.location.search);
  assert.equal(params.has('marca'),false);
  assert.equal(params.has('modelo'),false);
  assert.equal(params.get('pieza'),'abs','Quitar el chip de marca conserva la especialidad activa.');
});

test('Los modelos combinados BMW se sustituyen por sus aliases al elegir, pero sus enlaces antiguos funcionan.', () => {
  const models = Array.from(engine.modelsFor('BMW'));
  const combined = 'Serie 1 E81/E87 y X1 E84';
  assert.equal(models.includes(combined),false);
  assert.ok(models.includes('Serie 1 E81/E87')); assert.ok(models.includes('X1 E84'));
  assert.equal(engine.vehicleMatch(engine.getById('main-2321'),'BMW',combined),'documented');
  const view = controllerFixture('catalogue','?marca=BMW&modelo=' + encodeURIComponent(combined) + '&pieza=display');
  assert.equal(view.element('catalog-model').value,combined);
  assert.match(view.element('catalog-results').innerHTML,/\/reparacion-displays\/reparacion-display-bmw\/\?[^"#]*#modelo-serie-1-e81-e87-y-x1-e84"/);
  assert.match(view.element('catalog-results').innerHTML,/modelo=Serie\+1\+E81%2FE87\+y\+X1\+E84/);
});

test('El título BMW Serie 5 impide ofrecer esa ficha como consulta general para X1.', () => {
  const record = engine.getById('main-2819');
  assert.equal(record.model,'','La regresión cubre el dato de modelo ausente en la extracción.');
  assert.equal(engine.vehicleMatch(record,'BMW','X1 E84'),'none');
  assert.equal(engine.brandOptions('',{brand:'BMW',model:'X1 E84',component:'display'}).some(item=>item.record.uid==='main-2819'),false);
  assert.equal(engine.vehicleMatch(record,'BMW','Serie 5'),'brand-only','El título permite consultar, sin declarar una coincidencia de compatibilidad.');
  assert.equal(engine.search('',{brand:'BMW',model:'Serie 5',component:'display'}).some(item=>item.record.uid==='main-2819'),false);
  const view = controllerFixture('catalogue','?marca=BMW&modelo=X1%20E84&pieza=display');
  assert.equal(view.element('catalog-related-brand').innerHTML.includes('main-2819'),false);
});

test('La evidencia del título exige palabras completas, sin confundir X10 con X1 ni Serie 50 con Serie 5.', () => {
  const base = {brand:'BMW',model:'',coveredModels:[],modelGroups:[],isAggregator:true};
  assert.equal(engine.vehicleMatch({...base,uid:'test-x10-title',title:'Reparación de display BMW X10'},'BMW','Modelo desconocido'),'brand-only');
  assert.equal(engine.vehicleMatch({...base,uid:'test-serie50-title',title:'Reparación BMW Serie 50'},'BMW','Modelo desconocido'),'brand-only');
  assert.equal(engine.vehicleMatch({...base,uid:'test-serie5-title',title:'Reparación BMW Serie 5'},'BMW','Modelo desconocido'),'none');
});

test('La página general BMW se ofrece para revisar variantes de Serie 1 sin confirmar ese modelo.', () => {
  const filters = {brand:'BMW',model:'Serie 1',component:'display'};
  assert.equal(engine.search('',filters).some(item=>item.record.uid==='main-2321'),false);
  const generic = engine.brandOptions('',filters);
  assert.ok(generic.some(item=>item.record.uid==='main-2321' && item.vehicleMatch==='brand-only'));
  assert.equal(generic.some(item=>item.record.uid==='main-2819'),false);
  const view = controllerFixture('catalogue','?marca=BMW&modelo=Serie%201&pieza=display');
  assert.match(view.element('results-title').textContent,/Servicios de BMW para consultar/);
  assert.match(view.element('results-guidance').textContent,/No hay una ficha específica para Serie 1/);
  const html = view.element('catalog-results').innerHTML;
  assert.match(html,/main-2321/); assert.match(html,/Consulta si sirve para tu modelo/);
  assert.match(html,/modelo=Serie\+1/);
  assert.equal(html.includes('result-image'),false,'No se usa la foto de otro grupo como si fuera Serie 1.');
});

test('La presentación no convierte un título ni un párrafo de marketing en fallos seleccionables.', () => {
  const record = engine.getById('main-2819');
  assert.equal(record.symptoms.length,2,'Se conserva íntegra la extracción original.');
  assert.match(record.symptoms[1],/En Menigar ponemos a tu alcance/);
  const view = controllerFixture('catalogue','?marca=BMW&pieza=display');
  const cards = view.element('catalog-results').innerHTML.match(/<article\b[^>]*>[\s\S]*?<\/article>/g) || [];
  const card = cards.find(value=>value.includes('href="'+record.localPath));
  assert.ok(card,'La ficha sigue visible en el listado de su marca.');
  assert.equal(card.includes('result-symptoms'),false);
  assert.equal(card.includes('Consultar este fallo'),false);
  assert.equal(card.includes('En Menigar ponemos a tu alcance'),false);
});

test('Una página fuera del rango se corrige también en la URL sin perder los filtros.', () => {
  const view = controllerFixture('catalogue','?marca=Hyundai&modelo=i30&pieza=cuadro&pagina=999');
  const params = new URLSearchParams(view.location.search);
  assert.equal(params.has('pagina'),false);
  assert.equal(params.get('modelo'),'i30');
  assert.match(view.element('results-count').textContent,/Mostrando 1/);
});

// The first card's link to its ficha: it carries what the visitor typed, for the ficha's own consultation.
function firstConsultation(query) {
  const html = controllerFixture('catalogue','?q='+encodeURIComponent(query)).element('catalog-results').innerHTML;
  const card = html.match(/<article\b[^>]*data-uid="([^"]+)"[^>]*>[\s\S]*?<h3><a href="([^"]+)"/);
  assert.ok(card, 'Debe existir una ficha para '+query);
  const url = new URL(card[2].replace(/&amp;/g,'&'),'https://tests.example');
  url.uid = card[1];
  return url;
}

test('Una referencia exacta se traslada al formulario sin perder el texto del visitante.', () => {
  for (const query of ['94003-07010','94003 07010','9400307010']) {
    const url = firstConsultation(query);
    assert.equal(url.uid,'main-13285'); assert.equal(url.pathname,engine.getById('main-13285').localPath);
    assert.equal(url.searchParams.get('referencia'),query);
    assert.equal(url.searchParams.get('consulta'),query);
    assert.equal(url.searchParams.has('codigo'),false);
  }
});

test('Un código de avería exacto se copia al campo de diagnosis, nunca al de referencia.', () => {
  const url = firstConsultation('C2200');
  assert.equal(url.uid,'abs-3543');
  assert.equal(url.searchParams.get('codigo'),'C2200');
  assert.equal(url.searchParams.get('consulta'),'C2200');
  assert.equal(url.searchParams.has('referencia'),false);
});

test('Una referencia parcial conserva contexto sin inventar un identificador completo.', () => {
  const url = firstConsultation('07010');
  assert.equal(url.searchParams.get('consulta'),'07010');
  assert.equal(url.searchParams.has('referencia'),false);
  assert.equal(url.searchParams.has('codigo'),false);
});

test('Un código parcial y una descripción libre no rellenan campos técnicos.', () => {
  for (const query of ['C220','burbujas']) {
    const url = firstConsultation(query);
    assert.equal(url.searchParams.get('consulta'),query);
    assert.equal(url.searchParams.has('referencia'),false);
    assert.equal(url.searchParams.has('codigo'),false);
  }
});

test('Mazda 3 muestra sus variantes documentadas de display sin ofrecer Mazda 5 ni 6 como equivalentes.', () => {
  const results = engine.search('', {brand:'Mazda', model:'3', component:'display'});
  const match = results.find(item => item.record.uid === 'main-2942');
  assert.ok(match, 'El nombre común llega a la documentación ya existente.');
  assert.equal(match.vehicleMatch,'model-family','Una familia documentada no es una coincidencia exacta de pieza.');
  const groups = Array.from(engine.familyGroupsFor(match.record,'3'));
  assert.deepEqual(groups.map(group => group.model),['3 BK','3 BM']);
  assert.equal(engine.brandOptions('',{brand:'Mazda',model:'3',component:'display'}).some(item => item.record.uid === 'main-2942'),false);
  const view = controllerFixture('catalogue','?marca=Mazda&modelo=3&pieza=display');
  const html = view.element('catalog-results').innerHTML;
  assert.match(view.element('results-guidance').textContent,/Tenemos información para estas versiones del Mazda 3/);
  assert.equal(view.element('results-guidance').textContent.includes('No hay una ficha'),false);
  assert.match(html,/result-card--variants/);
  assert.equal((html.match(/class="result-variant"/g) || []).length,2);
  assert.match(html,/<h4><a href="[^"]+">Mazda 3 BK<\/a><\/h4>/);
  assert.match(html,/<h4><a href="[^"]+">Mazda 3 BM<\/a><\/h4>/);
  assert.equal(html.includes('Mazda 5'),false);
  assert.equal(html.includes('Mazda 6'),false);
  for (const group of groups) {
    const image = group.blocks.flatMap(block => block.images || [])[0];
    assert.ok(html.includes(image.src),'La foto corresponde al grupo '+group.model);
    const model = new URLSearchParams({modelo:group.model}).toString();
    assert.ok(html.includes('/reparacion-displays/reparacion-display-mazda/?marca=Mazda&amp;'+model+'&amp;familia=display#'+group.anchor),group.model);
  }
});

test('La relación piloto conserva los identificadores y apartados de la extracción, sin generar parentescos por nombre.', () => {
  const full = JSON.parse(fs.readFileSync(path.join(root,'data/catalogo-v2.json'),'utf8'));
  for (const uid of ['main-2942','main-712']) {
    const record = engine.getById(uid);
    const original = full.find(value => value.uid === uid);
    const groups = engine.familyGroupsFor(record,'3');
    assert.ok(groups.length > 0);
    for (const group of groups) {
      const section = original.sourceSections.find(value => value.anchor === group.anchor);
      assert.ok(section,'El ancla tiene un apartado de origen en '+uid);
      assert.equal(section.vehicleModel,group.model,'Se conserva la asociación modelo-apartado.');
      for (const image of group.blocks.flatMap(block => block.images || [])) {
        assert.ok(section.blocks.some(block => block.kind === 'image' && block.src === image.src),'La foto procede del mismo apartado.');
      }
    }
  }
  assert.equal(engine.familyGroupsFor(engine.getById('main-2942'),'30').length,0);
  assert.equal(engine.familyGroupsFor(engine.getById('main-2321'),'Serie 1').length,0,'No se extiende el piloto a relaciones sin revisar.');
  const stale = {...engine.getById('main-2942'),modelGroups:[{model:'3 BK',anchor:'otro-apartado'}]};
  assert.equal(engine.familyGroupsFor(stale,'3').length,0,'Un apartado cambiado exige revisar el mapa; no se adivina.');
});

test('Elegir una variante Mazda lleva a esa versión con su propio modelo y el contexto de la búsqueda.', () => {
  const html = controllerFixture('catalogue','?marca=Mazda&modelo=3&pieza=display').element('catalog-results').innerHTML;
  const href = html.match(/<h4><a href="([^"]+)">Mazda 3 BM<\/a><\/h4>/)?.[1];
  assert.ok(href);
  const url = new URL(href.replace(/&amp;/g,'&'),'https://tests.example');
  assert.equal(url.pathname,engine.getById('main-2942').localPath);
  assert.equal(url.searchParams.get('modelo'),'3 BM','La versión elegida manda sobre el modelo general buscado.');
  assert.equal(url.searchParams.get('familia'),'display');
  assert.equal(html.includes('solicitud.html'),false);
});

test('Cambiar marca, modelo o pieza conserva el texto escrito y no amplía la búsqueda silenciosamente.', () => {
  for (const [field,value] of [['catalog-brand','Honda'],['catalog-model','i20'],['catalog-component','abs']]) {
    const view = controllerFixture('catalogue','?q=94003-2L410&marca=Hyundai&modelo=i30&pieza=cuadro');
    const control = view.element(field); control.value = value; control.emit('change');
    const params = new URLSearchParams(view.location.search);
    assert.equal(params.get('q'),'94003-2L410',field);
    assert.equal(view.element('catalog-query').value,'94003-2L410',field);
    assert.match(view.element('catalog-results').innerHTML,/data-search-without-filters/);
  }
});

test('Sin coincidencias se puede buscar el mismo texto sin filtros mediante una acción explícita.', () => {
  const view = controllerFixture('catalogue','?q=94003-2L410&marca=Honda&modelo=Civic&pieza=abs');
  assert.match(view.element('catalog-results').innerHTML,/Buscar este texto sin filtros de vehículo ni pieza/);
  assert.match(view.element('results-count').textContent,/tu búsqueda/);
  const widen = {};
  view.document.events.get('click')({target:{closest(selector) {return selector === '[data-search-without-filters]' ? widen : null;}}});
  const params = new URLSearchParams(view.location.search);
  assert.equal(params.get('q'),'94003-2L410');
  assert.equal(params.has('marca'),false); assert.equal(params.has('modelo'),false); assert.equal(params.has('pieza'),false);
  assert.match(view.element('catalog-results').innerHTML,/href="\/reparacion-cuadro-instrumentos\/hyundai\/i30\/[?"]/);
  assert.match(view.element('catalog-results').innerHTML,/Referencia coincidente/);
});

test('Un DTC o texto libre se presenta como búsqueda y no se etiqueta como referencia de pieza.', () => {
  for (const query of ['C2200','burbujas']) {
    const view = controllerFixture('catalogue','?q='+encodeURIComponent(query),390);
    assert.match(view.element('results-title').textContent,/Resultados de tu búsqueda/);
    assert.equal(view.element('catalog-selection-text').textContent,query,'La etiqueta «Tu búsqueda» ya está encima; no se repite.');
    assert.match(view.element('active-filters').innerHTML,/Tu búsqueda:/);
    assert.equal(view.element('active-filters').innerHTML.includes('Referencia:'),false);
  }
});

function detailFixture(uid, search) {
  const record = engine.getById(uid);
  class DetailNode {
    constructor(dataset = {}) {this.dataset = dataset; this.hidden = false; this.textContent = ''; this.classes = new Set(); this.classList = {toggle:(key,on) => on ? this.classes.add(key) : this.classes.delete(key)};}
    getAttribute(name) {return name === 'href' ? this.href || '#' + this.dataset.modelAnchor : null;}
  }
  // Use the generated HTML's real hooks, including legacy model anchors which
  // do not exist in the small browser catalogue's modelGroups projection.
  const html = fs.readFileSync(path.join(root,record.localPath,'index.html'),'utf8');
  const decode = value => value.replace(/&quot;/g,'"').replace(/&#39;/g,"'").replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&amp;/g,'&');
  const attr = (tag,name) => decode(tag.match(new RegExp('\\b'+name+'="([^\"]*)"'))?.[1] || '');
  const fromTag = tag => {const node = new DetailNode({modelGroup:attr(tag,'data-model-group'),modelAnchor:attr(tag,'data-model-anchor'),modelAliases:attr(tag,'data-model-aliases')}); node.href = attr(tag,'href'); return node;};
  const sections = (html.match(/<article\b[^>]*class="[^"]*\brepair-variant\b[^"]*"[^>]*>/g) || []).map(fromTag);
  const nav = (html.match(/<nav\b[^>]*>[\s\S]*?<\/nav>/g) || []).join('');
  const index = (nav.match(/<a\b[^>]*data-model-anchor="[^"]+"[^>]*>/g) || []).map(fromTag);
  const source = new DetailNode({repairUid:uid,repairBrand:record.brand});
  source.querySelectorAll = selector => selector.startsWith('.repair-variant') ? sections : index;
  const status = new DetailNode(); status.hidden = true;
  const consultation = {href:'/solicitud.html?pieza='+uid+'&tipo=consulta',getAttribute() {return this.href;}};
  const document = {querySelector(selector) {return selector === '.repair-source[data-repair-uid]' ? source : null;},querySelectorAll(selector) {return selector.startsWith('.contact-card') || selector === 'a[href^="/solicitud.html"]' ? [consultation] : [];},getElementById(id) {return id === 'repair-model-context' ? status : null;}};
  // Deliberately load no catalogue: real detail pages only load app.js.
  const detailContext = {window:{},document,location:{hostname:'tests.example',pathname:record.localPath,search,origin:'https://tests.example'},console,Intl,URL,URLSearchParams,Map,Set,Date};
  vm.createContext(detailContext);
  vm.runInContext(fs.readFileSync(path.join(root,'app.js'),'utf8'),detailContext,{filename:'app.js'});
  return {sections,index,status,consultation};
}

test('La ficha destaca las variantes del Mazda 3 sin ocultar Mazda 5 y 6 ni necesitar cargar todo el catálogo.', () => {
  const view = detailFixture('main-2942','?marca=Mazda&modelo=3');
  assert.equal(view.status.hidden,false);
  assert.match(view.status.textContent,/Tu búsqueda: Mazda 3/);
  const selected = view.sections.filter(section => section.classes.has('is-context-match'));
  assert.deepEqual(selected.map(section => section.dataset.modelGroup),['3 BK','3 BM']);
  assert.ok(view.sections.every(section => !section.hidden),'El resto de contenido sigue disponible.');
  assert.equal(view.sections.filter(section => section.classes.has('is-context-other')).length,2);
  const url = new URL(view.consultation.href,'https://tests.example');
  assert.equal(url.searchParams.get('modelo'),'3');
  assert.equal(url.searchParams.get('marca'),'Mazda');
  assert.equal(url.searchParams.get('tipo'),'consulta');
});

test('La selección precisa destaca solo su variante y una marca ajena no crea contexto falso.', () => {
  const view = detailFixture('main-2942','?marca=Mazda&modelo=3%20BM');
  assert.deepEqual(view.sections.filter(section => section.classes.has('is-context-match')).map(section => section.dataset.modelGroup),['3 BM']);
  assert.match(view.status.textContent,/Tu selección: Mazda 3 BM/);
  const wrong = detailFixture('main-2942','?marca=BMW&modelo=3');
  assert.equal(wrong.status.hidden,true);
  assert.ok(wrong.sections.every(section => !section.classes.has('is-context-match')));
});

test('Cambiar de variante desde el índice sustituye el contexto anterior, también en BMW e Hyundai.', () => {
  for (const [uid,initialModel,targetModel] of [
    ['main-2942','3 BM','3 BK'],
    ['main-2321','Serie 5 E60 y Serie 6 E63','Serie 1 E81/E87 y X1 E84'],
    ['main-3915','i30','Getz']
  ]) {
    const record = engine.getById(uid);
    const initial = detailFixture(uid,'?marca='+encodeURIComponent(record.brand)+'&modelo='+encodeURIComponent(initialModel));
    const link = initial.index.find(value => value.dataset.modelGroup === targetModel);
    assert.ok(link,'El índice contiene '+targetModel);
    const url = new URL(link.href,'https://tests.example');
    assert.equal(url.pathname,record.localPath);
    assert.equal(url.searchParams.get('marca'),record.brand);
    assert.equal(url.searchParams.get('modelo'),targetModel);
    assert.equal(url.hash,'#'+link.dataset.modelAnchor);
    const next = detailFixture(uid,url.search);
    assert.equal(next.sections.filter(section => section.classes.has('is-context-match')).length,1);
    assert.equal(next.sections.find(section => section.classes.has('is-context-match')).dataset.modelGroup,targetModel);
    assert.equal(new URL(next.consultation.href,'https://tests.example').searchParams.get('modelo'),targetModel);
    assert.ok(next.sections.every(section => !section.hidden),'Cambiar selección conserva las demás secciones legibles.');
  }
});

test('La ficha pasa a su botón de consulta lo que el cliente buscó, sin pisar lo que el botón ya indica.', () => {
  const view = detailFixture('main-2942','?marca=Mazda&modelo=Mi%20Mazda&familia=display&consulta=GHP9&referencia=GHP9-66');
  const url = new URL(view.consultation.href,'https://tests.example');
  assert.equal(url.searchParams.get('pieza'),'main-2942');
  assert.equal(url.searchParams.get('tipo'),'consulta');
  assert.equal(url.searchParams.get('marca'),'Mazda');
  assert.equal(url.searchParams.get('modelo'),'Mi Mazda');
  assert.equal(url.searchParams.get('familia'),'display');
  assert.equal(url.searchParams.get('consulta'),'GHP9');
  assert.equal(url.searchParams.get('referencia'),'GHP9-66');
  const chosen = detailFixture('main-2942','?marca=Mazda&modelo=3%20BM&consulta=GHP9');
  assert.equal(new URL(chosen.consultation.href,'https://tests.example').searchParams.get('modelo'),'3 BM');
  const other = new URL(detailFixture('main-2942','?marca=BMW&modelo=3&consulta=GHP9').consultation.href,'https://tests.example');
  assert.equal(other.searchParams.has('marca'),false,'Otra marca no se pasa como si fuera la de esta ficha.');
  assert.equal(other.searchParams.has('modelo'),false);
  assert.equal(other.searchParams.get('consulta'),'GHP9');
  const plain = detailFixture('main-2942','');
  assert.equal(plain.consultation.href,'/solicitud.html?pieza=main-2942&tipo=consulta','Sin búsqueda, el botón queda como está.');
});

test('El índice genera un destino coherente para cada variante aunque se entre sin parámetros.', () => {
  const view = detailFixture('main-2942','');
  assert.equal(view.status.hidden,true,'Sin selección no se inventa un contexto inicial.');
  const link = view.index.find(value => value.dataset.modelGroup === '3 BK');
  const url = new URL(link.href,'https://tests.example');
  assert.equal(url.searchParams.get('marca'),'Mazda');
  assert.equal(url.searchParams.get('modelo'),'3 BK');
  assert.equal(url.hash,'#detalle-6');
  const next = detailFixture('main-2942',url.search);
  assert.match(next.status.textContent,/Tu selección: Mazda 3 BK/);
  assert.equal(next.sections.find(section => section.classes.has('is-context-match')).dataset.modelGroup,'3 BK');
});

// The services page asks for the catalogue only when the visitor touches the search. This page
// fixture runs the real app.js and lets the test decide when the catalogue file arrives.
function catalogueFixture() {
  const ids = ['catalog-filter-form', 'catalog-query', 'catalog-brand', 'catalog-model', 'catalog-component',
    'catalog-advanced', 'catalog-related-brand', 'catalog-results', 'catalog-selection', 'catalog-selection-text',
    'catalog-showcase', 'catalog-filter-panel', 'catalogo', 'family-brands', 'resultados', 'results-count',
    'results-guidance', 'results-pagination', 'results-title', 'active-filters'];
  class Field {
    constructor(id) {
      this.id = id; this.value = ''; this.hidden = false; this.open = false; this.dataset = {};
      this.textContent = ''; this.innerHTML = ''; this.events = {}; this.items = [];
    }
    addEventListener(type, callback) { (this.events[type] ||= []).push(callback); }
    emit(type) { for (const callback of this.events[type] || []) callback({ type, target: this, preventDefault() {} }); }
    replaceChildren(...items) { this.items = items; }
    add(item) { this.items.push(item); if (item.selected) this.value = item.value; }
    get options() { return this.items; }
    querySelector() { return null; }
    querySelectorAll() { return []; }
    closest() { return null; }
    setAttribute() {}
    focus() {}
    scrollIntoView() {}
  }
  const page = new Map(ids.map(id => [id, new Field(id)]));
  page.get('catalog-filter-form').dataset.catalogSrc = '/data/catalogo-v2.js';
  page.get('resultados').hidden = true;
  const scripts = [];
  const address = { pathname: '/servicios/', search: '', hash: '', hostname: 'tests.example' };
  const go = url => {
    const next = new URL(url, 'https://tests.example' + address.pathname);
    Object.assign(address, { pathname: next.pathname, search: next.search, hash: next.hash });
  };
  const page_context = {
    window: { addEventListener() {} },
    document: {
      getElementById: id => page.get(id) || null,
      querySelector() { return null; },
      querySelectorAll() { return []; },
      addEventListener() {},
      createElement: () => ({}),
      head: { appendChild: script => scripts.push(script) }
    },
    location: address,
    history: { replaceState: (_state, _title, url) => go(url), pushState: (_state, _title, url) => go(url) },
    matchMedia: () => ({ matches: false }),
    console, Intl, URLSearchParams, Map, Set, Date,
    Option: function Option(label, value, _defaultSelected, selected) { Object.assign(this, { label, value, selected }); }
  };
  vm.createContext(page_context);
  vm.runInContext(fs.readFileSync(path.join(root, 'app.js'), 'utf8'), page_context, { filename: 'app.js' });
  const arrive = async () => {
    vm.runInContext(fs.readFileSync(path.join(root, 'data/catalogo-v2.js'), 'utf8'), page_context, { filename: 'data/catalogo-v2.js' });
    scripts[0].onload();
    for (let turn = 0; turn < 5; turn += 1) await new Promise(resolve => setImmediate(resolve));
  };
  return { page, scripts, address, arrive };
}

async function testAsync(name, run) {
  await run();
  passed += 1;
  console.log('✓ ' + name);
}

(async () => {
  await testAsync('Lo que el cliente escribe mientras llega el catálogo no se borra (11-11-2026).', async () => {
    const view = catalogueFixture();
    const query = view.page.get('catalog-query');
    query.emit('focusin');
    assert.equal(view.scripts.length, 1, 'Tocar el buscador pide el catálogo una sola vez.');
    query.value = 'ABS'; // Typing fires input events only, never change.
    await view.arrive();
    assert.equal(query.value, 'ABS');
    assert.equal(view.address.search, '', 'No busca por su cuenta: espera a que el cliente pulse buscar.');
    assert.equal(view.page.get('resultados').hidden, true);
  });

  await testAsync('Si pulsa buscar mientras llega el catálogo, ve los resultados de lo que escribió.', async () => {
    const view = catalogueFixture();
    const query = view.page.get('catalog-query');
    query.emit('focusin');
    query.value = 'MK60';
    view.page.get('catalog-filter-form').emit('submit');
    await view.arrive();
    assert.equal(query.value, 'MK60');
    assert.equal(new URLSearchParams(view.address.search).get('q'), 'MK60');
    assert.equal(view.page.get('resultados').hidden, false);
    assert.match(view.page.get('results-count').textContent, /^\d+ opciones/);
  });

  await testAsync('El embudo de 3 pasos (Especialidad -> Marca -> Modelo -> Servicios) no vuelca fichas antes de elegir modelo.', async () => {
    class HubEl {
      constructor(id = '', dataset = {}, classes = []) {
        this.id = id; this.dataset = dataset; this.hidden = false; this.value = ''; this.textContent = '';
        this.innerHTML = ''; this.placeholder = ''; this.href = ''; this.events = {}; this.attrs = {};
        this.items = []; this.parentElement = null;
        this.classes = new Set(classes);
        this.classList = {
          add: k => this.classes.add(k),
          remove: k => this.classes.delete(k),
          contains: k => this.classes.has(k),
          toggle: (k, on) => (on === undefined ? (this.classes.has(k) ? this.classes.delete(k) : this.classes.add(k)) : on ? this.classes.add(k) : this.classes.delete(k))
        };
      }
      addEventListener(type, cb) { (this.events[type] ||= []).push(cb); }
      emit(type, extra = {}) { for (const cb of this.events[type] || []) cb({ type, target: this, preventDefault() {}, ...extra }); }
      getAttribute(k) { return this.attrs[k] ?? null; }
      setAttribute(k, v) { this.attrs[k] = String(v); }
      removeAttribute(k) { delete this.attrs[k]; }
      replaceChildren(...items) { this.items = items; }
      add(item) { this.items.push(item); if (item.selected) this.value = item.value; }
      get options() { return this.items; }
      querySelector() { return null; }
      querySelectorAll() { return []; }
      closest() { return null; }
      focus() {}
      scrollIntoView() {}
    }
    const ids = ['catalog-filter-form', 'catalog-search-box', 'catalog-query', 'catalog-brand', 'catalog-model', 'catalog-component',
      'catalog-related-brand', 'catalog-results', 'catalog-selection', 'catalog-selection-text',
      'catalog-showcase', 'catalog-model-step', 'catalog-filter-panel', 'catalogo', 'family-brands', 'brand-models', 'resultados',
      'results-count', 'results-guidance', 'results-pagination', 'results-title', 'results-back', 'active-filters',
      'catalog-breadcrumbs', 'catalog-eyebrow', 'catalog-heading', 'catalog-lead', 'catalog-intro-links'];
    const page = new Map(ids.map(id => [id, new HubEl(id)]));
    page.get('catalog-filter-form').dataset.catalogSrc = '/data/catalogo-v2.js';
    page.get('resultados').hidden = true;
    page.get('catalog-model-step').hidden = true;
    const bmwItem = new HubEl('', { brandSearch: 'bmw' });
    const skodaItem = new HubEl('', { brandSearch: 'skoda' }, ['s-brand-extra']);
    skodaItem.hidden = true;
    const filterInput = new HubEl('hub-filter-cuadro', { hubBrandFilter: 'cuadro' });
    const moreWrap = new HubEl();
    const expandBtn = new HubEl('', { hubExpand: 'cuadro', totalBrands: '51' });
    expandBtn.setAttribute('aria-expanded', 'false');
    expandBtn.parentElement = moreWrap;
    const emptyNote = new HubEl('', { hubEmpty: 'cuadro' });
    emptyNote.hidden = true;
    const hub = new HubEl('hub-cuadro', {
      hub: 'cuadro', hubTitle: 'Cuadros de instrumentos', hubMeta: '51 marcas',
      hubLead: 'Elige tu marca.', hubPlaceholder: 'Referencia, código o modelo'
    });
    hub.hidden = true;
    hub.querySelector = sel => sel === '[data-hub-brand-filter]' ? filterInput : sel === '[data-hub-expand]' ? expandBtn : sel === '[data-hub-empty]' ? emptyNote : null;
    hub.querySelectorAll = sel => sel === '[data-brand-item]' ? [bmwItem, skodaItem] : [];
    const scripts = [];
    const docEvents = {};
    const address = { pathname: '/servicios/', search: '?pieza=cuadro', hash: '#resultados', hostname: 'tests.example' };
    const go = url => {
      const next = new URL(url, 'https://tests.example' + address.pathname);
      Object.assign(address, { pathname: next.pathname, search: next.search, hash: next.hash });
    };
    const ctx = {
      window: { addEventListener() {}, scrollTo() {} },
      document: {
        title: 'Servicios | MENIGAR',
        getElementById: id => page.get(id) || null,
        querySelector: sel => sel === '.s-help' ? new HubEl() : null,
        querySelectorAll: sel => sel === '.s-hub[data-hub]' ? [hub] : [],
        addEventListener: (t, cb) => { (docEvents[t] ||= []).push(cb); },
        createElement: () => ({}),
        head: { appendChild: s => scripts.push(s) }
      },
      location: address,
      history: { replaceState: (_s, _t, u) => go(u), pushState: (_s, _t, u) => go(u) },
      matchMedia: () => ({ matches: false }),
      console, Intl, URLSearchParams, Map, Set, Date,
      Option: function Option(label, value, _d, selected) { Object.assign(this, { label, value, selected }); }
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(root, 'app.js'), 'utf8'), ctx, { filename: 'app.js' });
    // Step 1: Instant 0ms Specialty Hub without downloading catalogo-v2.js!
    assert.equal(scripts.length, 0, 'Entrar al hub de Cuadros no bloquea ni descarga el catálogo todavía.');
    assert.equal(hub.hidden, false);
    assert.equal(page.get('catalog-showcase').hidden, true);
    assert.equal(page.get('catalog-model-step').hidden, true);
    assert.equal(page.get('catalogo').hidden, true);
    assert.equal(page.get('resultados').hidden, true);
    assert.equal(page.get('catalog-search-box').hidden, false);
    assert.equal(page.get('catalog-heading').textContent, 'Cuadros de instrumentos');
    // Live filter reveals extra hidden brand immediately!
    filterInput.value = 'skod';
    filterInput.emit('input');
    assert.equal(bmwItem.hidden, true);
    assert.equal(skodaItem.hidden, false, 'Filtrar encuentra marcas ocultas tras el botón Ver todas.');
    assert.equal(moreWrap.hidden, true);
    filterInput.value = '';
    filterInput.emit('input');
    assert.equal(bmwItem.hidden, false);
    assert.equal(skodaItem.hidden, true);
    // Expand toggle reveals all brands!
    expandBtn.emit('click');
    assert.equal(skodaItem.hidden, false);
    assert.equal(expandBtn.getAttribute('aria-expanded'), 'true');
    // Step 2: Click BMW logo -> shows ONLY Model Picker (ZERO service cards, ZERO generic search, ZERO Brand/Piece dropdowns)!
    const bmwCard = { dataset: { hubBrand: 'BMW', hubComponent: 'cuadro' } };
    for (const cb of docEvents.click || []) cb({ preventDefault() {}, target: { closest: sel => sel === 'a[data-hub-brand]' ? bmwCard : null } });
    assert.equal(scripts.length, 1);
    vm.runInContext(fs.readFileSync(path.join(root, 'data/catalogo-v2.js'), 'utf8'), ctx, { filename: 'data/catalogo-v2.js' });
    scripts[0].onload();
    for (let i = 0; i < 5; i += 1) await new Promise(r => setImmediate(r));
    assert.equal(hub.hidden, true);
    assert.equal(page.get('catalog-model-step').hidden, false, 'Paso 2 abre el selector exclusivo de modelo de BMW.');
    assert.equal(page.get('catalogo').hidden, true, 'Paso 2 oculta los desplegables de marca/pieza.');
    assert.equal(page.get('resultados').hidden, true, 'Paso 2 NO vuelca tarjetas de servicios antes de elegir modelo.');
    assert.equal(page.get('catalog-search-box').hidden, true, 'Paso 2 oculta el buscador genérico para que solo se busque modelo.');
    assert.match(page.get('catalog-model-step').innerHTML, /data-model-step-pick="Serie 3"/);
    assert.match(page.get('catalog-model-step').innerHTML, /data-model-step-filter/);
    // Step 3: Pick model "Serie 3" -> NOW shows ONLY BMW Serie 3 Cuadro cards (with no dropdowns, no redundant chips)!
    const serie3Btn = { dataset: { modelStepPick: 'Serie 3' } };
    for (const cb of docEvents.click || []) cb({ preventDefault() {}, target: { closest: sel => sel === '[data-model-step-pick]' ? serie3Btn : null } });
    assert.equal(page.get('catalog-model-step').hidden, true);
    assert.equal(page.get('catalogo').hidden, false);
    assert.equal(page.get('catalogo').classes.has('is-guided-results'), true, 'Paso 3 oculta filtros y chips redundantes.');
    assert.equal(page.get('resultados').hidden, false);
    assert.equal(page.get('catalog-search-box').hidden, true);
    assert.equal(page.get('active-filters').innerHTML, '');
    assert.equal(page.get('catalog-related-brand').hidden, true, 'No mezcla servicios generales de otros modelos cuando hay ficha exacta.');
    assert.match(page.get('catalog-results').innerHTML, /Serie 3/);
    assert.equal(new URLSearchParams(address.search).get('pieza'), 'cuadro');
    assert.equal(new URLSearchParams(address.search).get('marca'), 'BMW');
    assert.equal(new URLSearchParams(address.search).get('modelo'), 'Serie 3');
    // Back to brand models returns cleanly to Step 2 (still preserving pieza=cuadro & marca=BMW)!
    const backBrand = { dataset: { backToBrand: 'BMW' } };
    for (const cb of docEvents.click || []) cb({ preventDefault() {}, target: { closest: sel => sel === '[data-back-to-brand]' ? backBrand : null } });
    assert.equal(page.get('catalog-model-step').hidden, false);
    assert.equal(page.get('resultados').hidden, true);
    assert.equal(new URLSearchParams(address.search).get('pieza'), 'cuadro');
    assert.equal(new URLSearchParams(address.search).get('marca'), 'BMW');
    assert.equal(new URLSearchParams(address.search).has('modelo'), false);
  });

  await testAsync('El embudo por Marca (Marca -> Pieza -> Modelo -> Ficha) no vuelca fichas y enlaza 1-ficha directo.', async () => {
    class StepEl {
      constructor(id = '', dataset = {}, classes = []) {
        this.id = id; this.dataset = dataset; this.hidden = false; this.value = ''; this.textContent = '';
        this.innerHTML = ''; this.placeholder = ''; this.href = ''; this.events = {}; this.attrs = {};
        this.items = []; this.classes = new Set(classes);
        this.classList = {
          add: k => this.classes.add(k),
          remove: k => this.classes.delete(k),
          contains: k => this.classes.has(k),
          toggle: (k, on) => (on === undefined ? (this.classes.has(k) ? this.classes.delete(k) : this.classes.add(k)) : on ? this.classes.add(k) : this.classes.delete(k))
        };
      }
      addEventListener(type, cb) { (this.events[type] ||= []).push(cb); }
      emit(type, extra = {}) { for (const cb of this.events[type] || []) cb({ type, target: this, preventDefault() {}, ...extra }); }
      getAttribute(k) { return this.attrs[k] ?? null; }
      setAttribute(k, v) { this.attrs[k] = String(v); }
      removeAttribute(k) { delete this.attrs[k]; }
      replaceChildren(...items) { this.items = items; }
      add(item) { this.items.push(item); if (item.selected) this.value = item.value; }
      get options() { return this.items; }
      querySelector() { return null; }
      querySelectorAll() { return []; }
      closest() { return null; }
      focus() {}
      scrollIntoView() {}
    }
    const ids = ['catalog-filter-form', 'catalog-search-box', 'catalog-query', 'catalog-brand', 'catalog-model', 'catalog-component',
      'catalog-related-brand', 'catalog-results', 'catalog-selection', 'catalog-selection-text',
      'catalog-showcase', 'catalog-brand-step', 'catalog-model-step', 'catalog-filter-panel', 'catalogo', 'family-brands', 'brand-models', 'resultados',
      'results-count', 'results-guidance', 'results-pagination', 'results-title', 'results-back', 'active-filters',
      'catalog-breadcrumbs', 'catalog-eyebrow', 'catalog-heading', 'catalog-lead', 'catalog-intro-links'];
    const page = new Map(ids.map(id => [id, new StepEl(id)]));
    page.get('catalog-filter-form').dataset.catalogSrc = '/data/catalogo-v2.js';
    page.get('resultados').hidden = true;
    page.get('catalog-brand-step').hidden = true;
    page.get('catalog-model-step').hidden = true;
    const hubs = [
      ['cuadro', 'Cuadros de instrumentos'],
      ['abs', 'ABS y ESP'],
      ['multimedia', 'Pantallas y multimedia'],
      ['display', 'Displays y cuentakilómetros'],
      ['cambio', 'Electrónica de cambio'],
      ['palanca', 'Palancas selectoras'],
    ].map(([k, title]) => {
      const h = new StepEl('hub-' + k, { hub: k, hubTitle: title, hubMeta: '', hubLead: '', hubPlaceholder: '' });
      h.hidden = true;
      return h;
    });
    const scripts = [];
    const docEvents = {};
    const address = { pathname: '/servicios/', search: '', hash: '', hostname: 'tests.example' };
    const go = url => {
      const next = new URL(url, 'https://tests.example' + address.pathname);
      Object.assign(address, { pathname: next.pathname, search: next.search, hash: next.hash });
    };
    const ctx = {
      window: { addEventListener() {}, scrollTo() {} },
      document: {
        title: 'Servicios | MENIGAR',
        getElementById: id => page.get(id) || null,
        querySelector: sel => sel === '.s-help' ? new StepEl() : null,
        querySelectorAll: sel => sel === '.s-hub[data-hub]' ? hubs : [],
        addEventListener: (t, cb) => { (docEvents[t] ||= []).push(cb); },
        createElement: () => ({}),
        head: { appendChild: s => scripts.push(s) }
      },
      location: address,
      history: { replaceState: (_s, _t, u) => go(u), pushState: (_s, _t, u) => go(u) },
      matchMedia: () => ({ matches: false }),
      console, Intl, URLSearchParams, Map, Set, Date,
      Option: function Option(label, value, _d, selected) { Object.assign(this, { label, value, selected }); }
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(root, 'app.js'), 'utf8'), ctx, { filename: 'app.js' });
    // Step 1: Click Audi in the brand carousel -> opens Brand Child Step (ZERO catalog dump!).
    const audiCard = { dataset: { carouselBrand: 'Audi' } };
    for (const cb of docEvents.click || []) cb({ preventDefault() {}, target: { closest: sel => sel === 'a[data-carousel-brand]' ? audiCard : null } });
    assert.equal(scripts.length, 1);
    vm.runInContext(fs.readFileSync(path.join(root, 'data/catalogo-v2.js'), 'utf8'), ctx, { filename: 'data/catalogo-v2.js' });
    scripts[0].onload();
    for (let i = 0; i < 5; i += 1) await new Promise(r => setImmediate(r));
    assert.equal(address.href, undefined, 'render() nunca redirige automáticamente por location.href.');
    assert.equal(page.get('catalog-brand-step').hidden, false, 'Elegir Audi abre la vista hija de Marca.');
    assert.equal(page.get('resultados').hidden, true, 'Elegir Audi NO vuelca 89 fichas mezcladas.');
    assert.equal(page.get('catalogo').hidden, true, 'Oculta el selector superior al entrar en la marca.');
    assert.equal(page.get('catalog-search-box').hidden, true);
    const brandHtml = page.get('catalog-brand-step').innerHTML;
    assert.match(brandHtml, /¿Qué pieza falla en tu Audi\?/);
    assert.match(brandHtml, /data-brand-step-pick="abs"/);
    assert.match(brandHtml, /data-brand-step-pick="cuadro"/);
    assert.match(brandHtml, /data-brand-step-pick="multimedia"/);
    assert.doesNotMatch(brandHtml, /Palancas selectoras/, 'No muestra especialidades inexistentes para Audi.');
    // Step 2: Click ABS y ESP inside Audi -> opens Model Picker (Paso 3) preserving Audi + ABS!
    const absBtn = { dataset: { brandStepPick: 'abs' } };
    for (const cb of docEvents.click || []) cb({ preventDefault() {}, target: { closest: sel => sel === '[data-brand-step-pick]' ? absBtn : null } });
    assert.equal(page.get('catalog-brand-step').hidden, true);
    assert.equal(page.get('catalog-model-step').hidden, false, 'Paso 3 abre los modelos de Audi en ABS.');
    assert.equal(page.get('resultados').hidden, true);
    assert.match(page.get('catalog-model-step').innerHTML, /Paso 3 · Elige tu modelo/);
    assert.match(page.get('catalog-model-step').innerHTML, /data-model-step-pick="A3"/);
    assert.equal(new URLSearchParams(address.search).get('marca'), 'Audi');
    assert.equal(new URLSearchParams(address.search).get('pieza'), 'abs');
    // Step 3: Pick A3 -> shows ONLY Audi A3 ABS cards!
    const a3Btn = { dataset: { modelStepPick: 'A3' } };
    for (const cb of docEvents.click || []) cb({ preventDefault() {}, target: { closest: sel => sel === '[data-model-step-pick]' ? a3Btn : null } });
    assert.equal(page.get('catalog-model-step').hidden, true);
    assert.equal(page.get('resultados').hidden, false);
    assert.equal(page.get('catalogo').classes.has('is-guided-results'), true);
    assert.match(page.get('catalog-results').innerHTML, /A3/);
    assert.equal(new URLSearchParams(address.search).get('marca'), 'Audi');
    assert.equal(new URLSearchParams(address.search).get('pieza'), 'abs');
    assert.equal(new URLSearchParams(address.search).get('modelo'), 'A3');
    // Back to Audi pieces returns cleanly to Brand Child Step!
    const backAudiPieces = { dataset: { backToBrandStep: 'Audi' } };
    for (const cb of docEvents.click || []) cb({ preventDefault() {}, target: { closest: sel => sel === '[data-back-to-brand-step]' ? backAudiPieces : null } });
    assert.equal(page.get('catalog-brand-step').hidden, false);
    assert.equal(page.get('resultados').hidden, true);
    assert.equal(new URLSearchParams(address.search).get('marca'), 'Audi');
    assert.equal(new URLSearchParams(address.search).has('pieza'), false);
    // Single-ficha specialty on a brand (BMW -> Pantallas) links straight to its ficha in 1 click!
    const bmwCarousel = { dataset: { carouselBrand: 'BMW' } };
    for (const cb of docEvents.click || []) cb({ preventDefault() {}, target: { closest: sel => sel === 'a[data-carousel-brand]' ? bmwCarousel : null } });
    assert.equal(page.get('catalog-brand-step').hidden, false);
    assert.match(page.get('catalog-brand-step').innerHTML, /href="\/reparacion-pantalla-tactil-multimedia\/bmw-connecteddrive\/\?marca=BMW&amp;familia=multimedia" data-brand-step-direct="1"/, 'Pantallas de BMW (1 ficha) enlaza directo en 1 clic.');
  });

  test('El catálogo y el buscador excluyen por completo marcas y fichas de motocicletas.', () => {
    const motoBrands = ['BMW Motorrad', 'Ducati', 'Yamaha', 'Vespa', 'Piaggio', 'Harley-Davidson', 'Kawasaki', 'KTM', 'Aprilia', 'Triumph', 'Kymco', 'Benelli', 'Moto Guzzi', 'Honda Moto', 'Suzuki Moto'];
    for (const brand of motoBrands) {
      assert.equal(catalog.some(item => item.brand === brand), false, `No debe existir la marca de moto ${brand} en el catálogo.`);
    }
    for (const term of ['ducati', 'motorrad', 'yamaha', 'vespa', 'harley', 'kawasaki', 'r1200gs', 'tmax']) {
      const results = engine.search({ query: term, brand: '', model: '', component: '' });
      assert.equal(results.length, 0, `La búsqueda "${term}" no debe devolver resultados de motos.`);
    }
  });

  test('El filtro de referencias en tablas largas de fichas filtra códigos ignorando guiones y conserva la cabecera.', () => {
    class MiniNode {
      constructor(tag = 'div', text = '') {
        this.tag = tag; this.textContent = text; this.hidden = false; this.value = '';
        this.className = ''; this.id = ''; this.type = ''; this.placeholder = ''; this.autocomplete = '';
        this.attrs = {}; this.children = []; this.events = {}; this.beforeNodes = [];
      }
      setAttribute(k, v) { this.attrs[k] = String(v); }
      getAttribute(k) { return this.attrs[k] ?? null; }
      addEventListener(t, cb) { (this.events[t] ||= []).push(cb); }
      emit(t) { for (const cb of this.events[t] || []) cb(); }
      append(...nodes) { this.children.push(...nodes); }
      before(node) { this.beforeNodes.push(node); }
      querySelector(sel) {
        if (sel === 'th') return this.isHeader ? {} : null;
        if (sel === '.repair-table-scroll') return this.scrollWrap || null;
        if (sel === 'table') return this.table || null;
        return null;
      }
      querySelectorAll(sel) { return sel === 'tr' ? (this.rows || []) : []; }
    }
    const headerRow = new MiniNode('tr', 'Referencia OEM Modelo');
    headerRow.isHeader = true;
    const dataRows = [
      new MiniNode('tr', '1K0-907-379-AD Golf VI'),
      new MiniNode('tr', '1K0-614-517-BD Audi A3'),
      new MiniNode('tr', '5Q0-614-517-CG Seat León'),
      new MiniNode('tr', '8E0-614-517-A Audi A4'),
      new MiniNode('tr', '3C0-614-109-P Passat'),
      new MiniNode('tr', '0265-231-537 BMW Serie 3'),
    ];
    const table = new MiniNode('table');
    table.rows = [headerRow, ...dataRows];
    const scrollWrap = new MiniNode('div');
    scrollWrap.table = table;
    const details = new MiniNode('details');
    details.scrollWrap = scrollWrap;
    const ctx = {
      window: { addEventListener() {} },
      document: {
        getElementById: () => null,
        querySelector: () => null,
        querySelectorAll: sel => sel === '.repair-table-details' ? [details] : [],
        addEventListener() {},
        createElement: tag => new MiniNode(tag),
      },
      location: { pathname: '/reparacion-abs/bmw/serie-3/', search: '', hash: '', hostname: 'tests.example' },
      history: { replaceState() {}, pushState() {} },
      matchMedia: () => ({ matches: false }),
      console, Intl, URLSearchParams, Map, Set, Date,
    };
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync(path.join(root, 'app.js'), 'utf8'), ctx, { filename: 'app.js' });
    assert.equal(scrollWrap.beforeNodes.length, 1, 'Inyecta el buscador de referencia justo encima de la tabla.');
    const [, input, status] = scrollWrap.beforeNodes[0].children;
    input.value = '1K0907379';
    input.emit('input');
    assert.equal(headerRow.hidden, false, 'La cabecera de la tabla nunca se oculta.');
    assert.equal(dataRows[0].hidden, false, 'Encuentra 1K0-907-379-AD escribiendo 1K0907379 sin guiones.');
    assert.equal(dataRows[1].hidden, true);
    assert.equal(status.textContent, '1 de 6 coincidencia');
    input.value = 'ZZZZ9999';
    input.emit('input');
    assert.match(status.textContent, /Sin coincidencias/);
    input.value = '';
    input.emit('input');
    assert.ok(dataRows.every(r => !r.hidden), 'Borrar el filtro vuelve a mostrar todas las filas.');
  });

  console.log('\n' + passed + ' pruebas de búsqueda y recorrido superadas · ' + catalog.length + ' fichas reales.');
})().catch(error => { console.error(error); process.exitCode = 1; });
