'use strict';
/* Run the actual request controller with a small DOM fixture and in-memory
 * sessionStorage/fetch. No browser, server, external requests or real data.
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '..');
const requestSource = fs.readFileSync(path.join(root, 'solicitud.js'), 'utf8');
const receiptSource = fs.readFileSync(path.join(root, 'receipt.js'), 'utf8');
const catalogueSource = fs.readFileSync(path.join(root, 'data/catalogo-v2.js'), 'utf8');
const questionsSource = fs.readFileSync(path.join(root, 'data/preguntas-pieza.js'), 'utf8');
const decode = value => String(value || '').replace(/&quot;/g,'"').replace(/&#39;/g,"'").replace(/&lt;/g,'<').replace(/&gt;/g,'>').replace(/&amp;/g,'&');
const draftKey = search => 'menigar-request-v2:' + new URLSearchParams(search).toString();

function fixture(search = '', storage = new Map(), browser = {}) {
  const nodes = new Map(), posted = [], finished=[];
  let active = null, counter = 0;
  class Element {
    constructor(id = '') {
      this.id=id; this.value=''; this.checked=false; this.required=false;
      this.disabled=false; this.hidden=false; this.type='text'; this.files=[];
      this.dataset={}; this.attributes={}; this.events=new Map(); this.descendants=[];
      this._html=''; this.textContent=''; this.validity={valid:true};
    }
    addEventListener(name, callback) {
      if (!this.events.has(name)) this.events.set(name, []);
      this.events.get(name).push(callback);
    }
    async emit(name) {
      for (const callback of this.events.get(name) || []) await callback({target:this,preventDefault(){}});
    }
    focus() { active=this.id; }
    scrollIntoView() { this.broughtIntoView=true; }
    setAttribute(name,value) { this.attributes[name]=value; }
    removeAttribute(name) { delete this.attributes[name]; }
    getClientRects() { return this.hidden ? [] : [{}]; }
    closest(selector) { return selector === '.unit-card' ? this.card : null; }
    querySelectorAll(selector) {
      if (selector === 'a') return this.descendants.filter(item => item.tag === 'a');
      const name = selector.match(/^\[data-([a-z-]+)\]$/)?.[1]?.replace(/-([a-z])/g,(_m,c)=>c.toUpperCase());
      return name ? this.descendants.filter(item => Object.hasOwn(item.dataset,name)) : [];
    }
    querySelector(selector) {
      const match = selector.match(/^\[data-unit-field="([^"]+)"\]$/);
      return match ? this.descendants.find(item => item.dataset.unitField === match[1]) : null;
    }
    set innerHTML(html) {
      this._html=html; this.descendants=parse(html);
      for (const card of html.matchAll(/<article class="unit-card" id="([^"]+)">([\s\S]*?)<\/article>/g)) {
        const article=element(card[1]);
        article.descendants=this.descendants.filter(item => item.offset > card.index && item.offset < card.index+card[0].length);
        article.descendants.forEach(item => item.card=article);
        this.descendants.push(article);
      }
    }
    get innerHTML() { return this._html; }
  }
  const element = id => {
    if (!nodes.has(id)) nodes.set(id,new Element(id));
    return nodes.get(id);
  };
  function parse(html) {
    const found=[];
    for (const match of html.matchAll(/<(input|select|textarea|button|div|h[123]|a|section)\b([^>]*)>/g)) {
      const attrs={};
      for (const attr of match[2].matchAll(/([\w-]+)(?:="([^"]*)")?/g)) attrs[attr[1]]=decode(attr[2] ?? '');
      const item=attrs.id ? new Element(attrs.id) : new Element();
      if (item.id) nodes.set(item.id,item);
      item.tag=match[1]; item.offset=match.index; item.type=attrs.type || 'text'; item.value=attrs.value || '';
      item.checked=Object.hasOwn(attrs,'checked'); item.required=Object.hasOwn(attrs,'required');
      item.disabled=Object.hasOwn(attrs,'disabled'); item.hidden=Object.hasOwn(attrs,'hidden');
      for (const [key,value] of Object.entries(attrs)) {
        if (key.startsWith('data-')) item.dataset[key.slice(5).replace(/-([a-z])/g,(_m,c)=>c.toUpperCase())]=value;
      }
      if (['select','textarea'].includes(item.tag)) {
        const content=html.slice(match.index+match[0].length).split('</'+item.tag+'>')[0];
        if (item.tag === 'textarea') item.value=decode(content);
        else {
          const options=[...content.matchAll(/<option\b([^>]*)>/g)];
          const selected=options.find(option => /\bselected\b/.test(option[1])) || options[0];
          item.value=decode(selected?.[1].match(/value="([^"]*)"/)?.[1] || '');
        }
      }
      if (attrs.href) { item.href=attrs.href; item.hash=attrs.href.startsWith('#') ? attrs.href : ''; }
      found.push(item);
    }
    return found;
  }
  const form=element('requestForm');
  form.elements={intent:{value:'consultation'}};
  form.reset=()=>{};
  const next=[new Element(),new Element()], back=[new Element(),new Element()];
  const contactIds=['customerName','customerContact','customerEmail','customerPhone','vehicleBrand','vehicleModel','taxId','address','city','postalCode','country','returnAddress','returnCity','returnPostalCode','returnCountry'];
  ['customerName','customerEmail','customerPhone','vehicleBrand','vehicleModel'].forEach(id=>element(id).required=true);
  element('customerEmail').type='email';
  form.querySelectorAll=selector => selector === '[data-next]' ? next : selector === '[data-back]' ? back : selector === '[data-step="0"] input' ? contactIds.map(element) : [];
  form.querySelector=selector => {
    const step=selector.match(/data-step="(\d+)"/);
    return step ? element(['contactTitle','piecesTitle','reviewTitle'][Number(step[1])]) : null;
  };
  const sections=[0,1,2].map(step => Object.assign(new Element(),{dataset:{step:String(step)}}));
  const progress=[0,1,2].map(step => Object.assign(new Element(),{dataset:{stepLabel:String(step)}}));
  const document={
    getElementById:element,
    querySelectorAll(selector) { return selector === '.request-step' ? sections : selector === '[data-step-label]' ? progress : []; }
  };
  if (browser.canvas) document.createElement=browser.canvas;
  const context={window:{},document,location:{search},URLSearchParams,Map,Set,Uint8Array,console,...browser.globals,
    crypto:{randomUUID:()=>`test-unit-${++counter}-0123456789`},
    sessionStorage:{getItem:key=>storage.get(key)||null,setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key)},
    fetch:async (url,options) => {
      if (url === '/api/config') return {ok:true,json:async()=>({mode:'review',submissions:true,transport:'json'})};
      if (url === '/api/terminar') { finished.push({options,shown:!element('confirmation').hidden}); return {ok:true,json:async()=>({unfinished:false})}; }
      assert.equal(url,'/api/solicitudes'); posted.push(JSON.parse(options.body));
      return {ok:true,status:201,json:async()=>({reference:'SOL-20261017-FAKE0001',mode:'review',requestId:'a'.repeat(43),unfinished:Boolean(browser.unfinished),summaryUrl:'/resumen.html#'+'a'.repeat(43),downloadUrl:'/resumen.html#'+'a'.repeat(43)+'&descargar=datos'})};
    }
  };
  vm.createContext(context);
  vm.runInContext(catalogueSource,context,{filename:'data/catalogo-v2.js'});
  vm.runInContext(questionsSource,context,{filename:'data/preguntas-pieza.js'});
  vm.runInContext(requestSource,context,{filename:'solicitud.js'});
  return {element,nodes,storage,posted,finished,next,back,form,sections,window:context.window,active:()=>active,
    draft:()=>JSON.parse(storage.get(draftKey(search))),
    // Promise callbacks from the mocked configuration endpoint, never a timer.
    ready:async()=>{await Promise.resolve();await Promise.resolve();await Promise.resolve();}
  };
}

function savedDraft(names = ['etiqueta.jpg','diagnosis.pdf']) {
  return {key:'test-request-0123456789',step:2,contextQuery:'La pantalla no enciende',values:{
    clientType:'particular',customerName:'Persona de prueba',customerEmail:'prueba@example.invalid',customerPhone:'600000000',
    vehicleBrand:'Honda',vehicleModel:'Civic',intent:'consultation'
  },units:[{id:'pieza-prueba',catalogUid:'',componentKey:'abs',componentName:'ABS y ESP',manufacturer:'',reference:'1K0 907 379',unknownReference:false,dtc:'',symptoms:'No funciona el componente',accessories:'',vehicleBrand:'',vehicleModel:'',
    answers:{abs_testigo:'si',abs_frena:'si',abs_fuga:'no'},files:[],missingFiles:names}]};
}
function withDraft(draft = savedDraft()) { return new Map([[draftKey(''),JSON.stringify(draft)]]); }
async function receiptMarkup(data) {
  const node={innerHTML:'',addEventListener(){},querySelectorAll(){return [];}};
  const context={document:{getElementById:()=>node},location:{hash:'#'+'a'.repeat(43)},
    fetch:async()=>({ok:true,json:async()=>data}),window:{},console};
  vm.createContext(context);vm.runInContext(receiptSource,context,{filename:'receipt.js'});
  for(let turn=0;turn<5;turn++)await Promise.resolve();
  return node.innerHTML;
}
/** A browser that can redraw photos: `size` gives the pixels of each file, `weigh` the bytes of the new JPEG. */
function photoBrowser({size, weigh=()=>300*1024, open=async()=>{}}) {
  const drawn=[], options=[], qualities=[];
  return {drawn,options,qualities,
    canvas:tag=>{ assert.equal(tag,'canvas');
      const canvas={getContext:()=>({fillRect(){},drawImage(_photo,_x,_y,width,height){drawn.push([width,height]);}}),
        toBlob(done,type,quality){ qualities.push(quality); done({type,size:weigh(canvas)}); }};
      return canvas; },
    globals:{
      createImageBitmap:async(file,option)=>{ options.push(option); await open(file,option); const [width,height]=size(file); return {width,height,close(){}}; },
      File:class { constructor([blob],name,{type}) { this.name=name; this.type=type; this.size=blob.size; } }
    }};
}
let passed=0;
async function test(name, run) { await run();passed++;console.log('✓ '+name); }

(async()=>{
  await test('Un correo con el dominio mal escrito propone el bueno, sin corregirlo solo ni parar el formulario.', async()=>{
    const view=fixture(); await view.ready();
    const email=view.element('customerEmail'), hint=view.element('emailHint');
    const write=async value=>{email.value=value;await view.form.emit('change');return hint.innerHTML;};
    for(const [wrong,right] of [['ana@gmial.com','ana@gmail.com'],['ana@gmail.con','ana@gmail.com'],['ana@gmail.es','ana@gmail.com'],['ana@hotmai.com','ana@hotmail.com'],['ana@outloo.es','ana@outlook.es']]){
      assert.ok((await write(wrong)).includes(`<strong>${right}</strong>`),wrong);
      assert.equal(email.value,wrong);
    }
    await hint.descendants.find(item=>'useEmail' in item.dataset).emit('click');
    assert.equal(email.value,'ana@outlook.es'); assert.equal(hint.innerHTML,''); assert.equal(view.draft().values.customerEmail,'ana@outlook.es');
    for(const good of ['ana@gmail.com','ana@hotmail.es','ana@hotmail.fr','ana@yahoo.com.mx','ana@mail.com','ana@ymail.com','ana@live.com','taller@menigar.com','ana@','ana']) assert.equal(await write(good),'',good);
    assert.doesNotMatch(await write('<img src=x>@gmial.com'),/<img/);
  });
  await test('Varias recargas y guardados conservan los nombres de todos los archivos pendientes.', async()=>{
    const storage=withDraft();
    for(let reload=0;reload<3;reload++) {
      const view=fixture('',storage); await view.ready();
      assert.deepEqual(view.draft().units[0].missingFiles,['etiqueta.jpg','diagnosis.pdf']);
      assert.equal(view.sections[2].hidden,false);
      assert.match(view.element('reviewContent').innerHTML,/Faltan archivos de la pieza 1/);
      assert.match(view.element('reviewContent').innerHTML,/etiqueta\.jpg/);
      assert.match(view.element('reviewContent').innerHTML,/diagnosis\.pdf/);
      await view.form.emit('input'); await view.form.emit('change');
      assert.deepEqual(view.draft().units[0].missingFiles,['etiqueta.jpg','diagnosis.pdf']);
      assert.equal(view.draft().values.customerName,'Persona de prueba');
    }
  });

  await test('Enviar desde Revisión no pierde los adjuntos sin una decisión explícita.', async()=>{
    const view=fixture('',withDraft()); await view.ready();
    view.element('privacyRead').checked=true; view.element('conditionsRead').checked=true;
    await view.form.emit('submit');
    assert.equal(view.posted.length,0);
    assert.match(view.element('formErrors').innerHTML,/archivos pendientes/);
    assert.equal(view.element('review-missing-pieza-prueba').attributes['aria-invalid'],'true');
  });

  await test('Reponer un archivo no descarta los demás y una nueva recarga conserva ambos.', async()=>{
    const view=fixture('',withDraft()); await view.ready();
    const input=view.element('files-pieza-prueba');
    input.files=[{name:'etiqueta.jpg',type:'image/jpeg',size:150}]; await input.emit('change');
    const pendingHtml=view.element('unitsContainer').innerHTML.split('class="missing-files-notice"')[1];
    assert.ok(pendingHtml); assert.match(pendingHtml,/diagnosis\.pdf/);
    assert.equal(pendingHtml.includes('<li>etiqueta.jpg</li>'),false);
    assert.deepEqual(view.draft().units[0].missingFiles,['diagnosis.pdf','etiqueta.jpg']);
    const reloaded=fixture('',view.storage); await reloaded.ready();
    assert.deepEqual(reloaded.draft().units[0].missingFiles,['diagnosis.pdf','etiqueta.jpg']);
  });

  await test('Los archivos nuevos también se recuerdan como pendientes al recargar.', async()=>{
    const view=fixture('',withDraft(savedDraft([]))); await view.ready();
    const input=view.element('files-pieza-prueba');
    input.files=[{name:'pieza-nueva.jpg',type:'image/jpeg',size:200}]; await input.emit('change');
    assert.match(view.element('unitsContainer').innerHTML,/pieza-nueva\.jpg/);
    const reloaded=fixture('',view.storage); await reloaded.ready();
    assert.deepEqual(reloaded.draft().units[0].missingFiles,['pieza-nueva.jpg']);
    assert.match(reloaded.element('reviewContent').innerHTML,/Faltan archivos de la pieza 1/);
  });

  await test('Un archivo rechazado no se considera una reposición de un adjunto perdido.', async()=>{
    const view=fixture('',withDraft()); await view.ready();
    const input=view.element('files-pieza-prueba');
    input.files=[{name:'etiqueta.jpg',type:'image/jpeg',size:6*1024*1024}]; await input.emit('change');
    assert.deepEqual(view.draft().units[0].missingFiles,['etiqueta.jpg','diagnosis.pdf']);
    assert.match(view.element('formErrors').innerHTML,/cada archivo/);
  });

  await test('Descartar expresamente los pendientes permite enviar y no inventa adjuntos.', async()=>{
    const view=fixture('',withDraft()); await view.ready();
    const discard=view.element('reviewContent').querySelectorAll('[data-discard-missing]')[0];
    assert.ok(discard); await discard.emit('click');
    assert.deepEqual(view.draft().units[0].missingFiles,[]);
    assert.equal(view.element('reviewContent').innerHTML.includes('missing-files-notice'),false);
    view.element('privacyRead').checked=true; view.element('conditionsRead').checked=true;
    await view.form.emit('submit');
    assert.equal(view.posted.length,1);
    assert.deepEqual(view.posted[0].units[0].attachments,[]);
    assert.equal(view.element('confirmation').hidden,false);
    assert.equal(view.element('confirmation').broughtIntoView,true,'el cliente ve la confirmación al enviar, también en el iPhone');
    assert.equal(view.posted[0].contextQuery,'La pantalla no enciende');
    assert.equal(view.window.g_ECObj.email,'prueba@example.invalid');
    assert.deepEqual(Array.from(view.window.dataLayer, e => e.event), ['menigar_solicitud_enviada', 'formulario']);
  });

  await test('Volver a adjuntar desde Revisión lleva al selector de la pieza correcta.', async()=>{
    const view=fixture('',withDraft()); await view.ready();
    const replace=view.element('reviewContent').querySelectorAll('[data-replace-missing]')[0];
    await replace.emit('click');
    assert.equal(view.sections[1].hidden,false);
    assert.equal(view.active(),'files-pieza-prueba');
  });

  await test('Los nombres se muestran como texto, sin insertar etiquetas HTML.', async()=>{
    const view=fixture('',withDraft(savedDraft(['<img src=x onerror=alert(1)>.jpg']))); await view.ready();
    assert.match(view.element('reviewContent').innerHTML,/&lt;img src=x onerror=alert\(1\)&gt;\.jpg/);
    assert.equal(view.element('reviewContent').innerHTML.includes('<img src=x'),false);
  });

  await test('La referencia de búsqueda se precarga editable y conserva su contexto para revisión.', async()=>{
    const query='?pieza=main-13285&consulta=94003-07010&referencia=94003-07010';
    const view=fixture(query); await view.ready();
    const draft=view.draft(),id=draft.units[0].id;
    assert.equal(draft.units[0].reference,'94003-07010');
    assert.equal(view.element('reference-'+id).disabled,false);
    assert.equal(draft.contextQuery,'94003-07010');
    view.element('reference-'+id).value='94003-07011';
    await view.element('reference-'+id).emit('input');
    const restored=fixture(query,view.storage); await restored.ready();
    assert.equal(restored.draft().units[0].reference,'94003-07011','El borrador corregido prevalece sobre el enlace inicial.');
    assert.equal(restored.draft().contextQuery,'94003-07010');
  });

  await test('Un código exacto va al campo de avería; una consulta libre no se convierte en referencia.', async()=>{
    const exact=fixture('?pieza=abs-3543&consulta=C2200&codigo=C2200'); await exact.ready();
    assert.equal(exact.draft().units[0].dtc,'C2200');
    assert.equal(exact.draft().units[0].reference,'');
    const free=fixture('?pieza=abs-3543&consulta=No+se+enciende'); await free.ready();
    assert.equal(free.draft().units[0].reference,''); assert.equal(free.draft().units[0].dtc,'');
    assert.equal(free.draft().contextQuery,'No se enciende');
  });

  await test('Modelo desconocido es una decisión explícita: envía blanco y un estado estructurado, conservando el texto del borrador.', async()=>{
    const draft=savedDraft([]);draft.step=0;
    const view=fixture('',withDraft(draft));await view.ready();
    view.element('vehicleModelUnknown').checked=true;await view.form.emit('change');
    assert.equal(view.element('vehicleModel').disabled,true);
    assert.equal(view.element('vehicleModel').value,'Civic');
    assert.equal(view.draft().values.vehicleModelUnknown,true);
    await view.next[0].emit('click');await view.next[1].emit('click');
    assert.equal(view.sections[2].hidden,false);
    assert.match(view.element('reviewContent').innerHTML,/Desconocido · necesitas ayuda para identificarlo/);
    view.element('privacyRead').checked=true;view.element('conditionsRead').checked=true;
    await view.form.emit('submit');
    assert.equal(view.posted.length,1);
    assert.equal(view.posted[0].vehicle.model,'');
    assert.equal(view.posted[0].vehicle.modelUnknown,true);
  });

  await test('Al restaurar y desmarcar modelo desconocido se recupera el nombre introducido sin sustituirlo por el catálogo.', async()=>{
    const draft=savedDraft([]);draft.step=0;draft.values.vehicleModelUnknown=true;draft.values.vehicleModel='Civic corregido';
    const view=fixture('',withDraft(draft));await view.ready();
    assert.equal(view.element('vehicleModel').disabled,true);
    view.element('vehicleModelUnknown').checked=false;await view.form.emit('change');
    assert.equal(view.element('vehicleModel').disabled,false);
    assert.equal(view.element('vehicleModel').value,'Civic corregido');
    const reloaded=fixture('',view.storage);await reloaded.ready();
    assert.equal(reloaded.element('vehicleModel').value,'Civic corregido');
    assert.equal(reloaded.element('vehicleModelUnknown').checked,false);
  });

  await test('Cambiar a envío no pierde datos ni permite saltarse el modelo pendiente desde un borrador en Revisión.', async()=>{
    const draft=savedDraft([]);draft.values.vehicleModelUnknown=true;
    Object.assign(draft.values,{taxId:'TEST-123',address:'Calle de prueba 1',city:'Madrid',postalCode:'28000',country:'España'});
    const view=fixture('',withDraft(draft));await view.ready();
    view.element('conditionsRead').checked=true;
    view.form.elements.intent.value='repair';await view.form.emit('change');
    assert.equal(view.element('conditionsRead').checked,false,'leer las condiciones de una consulta no acepta las de una reparación');
    assert.deepEqual(['repairTerms','repairTermsLabel','consultationTermsLabel'].map(id=>view.element(id).hidden),[false,false,true]);
    view.element('conditionsRead').checked=true;await view.form.emit('change');
    assert.equal(view.element('conditionsRead').checked,true,'tocar otro campo no desmarca lo aceptado');
    view.element('privacyRead').checked=true;view.element('conditionsRead').checked=true;
    await view.form.emit('submit');
    assert.equal(view.posted.length,0);
    assert.equal(view.sections[0].hidden,false);
    assert.match(view.element('formErrors').innerHTML,/Para preparar el envío, indica el modelo/);
    assert.equal(view.element('vehicleModel').value,'Civic');
    assert.equal(view.element('customerEmail').value,'prueba@example.invalid');
    view.form.elements.intent.value='consultation';await view.form.emit('change');
    await view.next[0].emit('click');assert.equal(view.sections[1].hidden,false);
  });

  await test('El enlace de preparación de envío presenta su intención y consecuencia; el borrador conserva la elección posterior.', async()=>{
    const view=fixture('?intencion=envio');await view.ready();
    assert.equal(view.form.elements.intent.value,'repair');
    assert.equal(view.element('requestTitle').textContent,'Prepara la solicitud de envío.');
    assert.match(view.element('intentHelp').textContent,/no reserva una recogida/);
    view.form.elements.intent.value='consultation';await view.form.emit('change');
    const reload=fixture('?intencion=envio',view.storage);await reload.ready();
    assert.equal(reload.form.elements.intent.value,'consultation');
    assert.equal(reload.element('requestTitle').textContent,'Consulta tu pieza.');
  });

  await test('Los borradores anteriores con «Por identificar» se recuperan como modelo desconocido.', async()=>{
    const draft=savedDraft([]);draft.values.vehicleModel='Por identificar';
    const view=fixture('',withDraft(draft));await view.ready();
    assert.equal(view.element('vehicleModel').value,'');
    assert.equal(view.element('vehicleModelUnknown').checked,true);
    assert.equal(view.draft().values.vehicleModelUnknown,true);
  });

  await test('ABS y centralita piden sus preguntas, y cada pieza necesita referencia o foto de la etiqueta (24-11-2026).', async()=>{
    const draft=savedDraft([]);Object.assign(draft.units[0],{reference:'',unknownReference:true,answers:{abs_testigo:'si'}});
    const view=fixture('',withDraft(draft)); await view.ready();
    view.element('privacyRead').checked=true; view.element('conditionsRead').checked=true;
    await view.form.emit('submit');
    assert.equal(view.posted.length,0);
    const errors=view.element('formErrors').innerHTML;
    assert.match(errors,/responde «¿Frena el coche correctamente\?»/);
    assert.equal(errors.includes('¿Está el testigo'),false);
    assert.match(errors,/escribe la referencia o adjunta una foto de la etiqueta/);
    assert.match(view.element('unitsContainer').innerHTML,/Preguntas sobre el ABS \/ ESP/);
    // Another kind of piece has no extra questions.
    const other=savedDraft([]);Object.assign(other.units[0],{componentKey:'cuadro',componentName:'Cuadros de instrumentos',answers:{}});
    const plain=fixture('',withDraft(other)); await plain.ready();
    plain.element('privacyRead').checked=true; plain.element('conditionsRead').checked=true;
    await plain.form.emit('submit');
    assert.equal(plain.posted.length,1);
    assert.deepEqual(plain.posted[0].units[0].answers,{});
    assert.equal('year' in plain.posted[0].vehicle,false);
  });

  await test('Las preguntas de ABS solo admiten Sí o No, también en un borrador antiguo con «No lo sé» (23-12-2026).', async()=>{
    const abs=savedDraft([]);Object.assign(abs.units[0],{answers:{abs_testigo:'nose',abs_frena:'si',abs_fuga:'no'}});
    const view=fixture('',withDraft(abs)); await view.ready();
    const markup=view.element('unitsContainer').innerHTML;
    assert.equal(markup.includes('No lo sé'),false);
    const selects=markup.split('data-unit-answer="').slice(1).map(part=>[...part.split('</select>')[0].matchAll(/<option value="([^"]*)"/g)].map(option=>option[1]));
    assert.deepEqual(selects,[['','si','no'],['','si','no'],['','si','no']]);
    view.element('privacyRead').checked=true; view.element('conditionsRead').checked=true;
    await view.form.emit('submit');
    assert.equal(view.posted.length,0);
    assert.match(view.element('formErrors').innerHTML,/responde «¿Está el testigo de ABS encendido en el cuadro\?»/);
  });

  await test('Odoo y el correo se piden con la confirmación ya a la vista, y solo si quedan pendientes (23-12-2026).', async()=>{
    for (const unfinished of [true,false]) {
      const view=fixture('',withDraft(savedDraft([])),{unfinished}); await view.ready();
      view.element('privacyRead').checked=true; view.element('conditionsRead').checked=true;
      await view.form.emit('submit');
      assert.equal(view.element('confirmation').hidden,false);
      assert.deepEqual(view.finished.map(request=>[request.shown,request.options.method,request.options.keepalive,request.options.headers['X-Receipt-Token']]),
        unfinished?[[true,'POST',true,'a'.repeat(43)]]:[]);
    }
  });

  await test('El resguardo nombra los archivos que ya solo tiene el laboratorio, sin un enlace roto (23-12-2026).', async()=>{
    const markup=await receiptMarkup({reference:'SOL-TEST',mode:'production',intent:'consultation',customer:{name:'Prueba'},vehicle:{},filesAtLaboratory:['a'.repeat(48)],
      units:[{componentName:'ABS y ESP',attachments:[{id:'a'.repeat(48),name:'etiqueta.jpg'},{id:'b'.repeat(48),name:'informe.pdf'}]}]});
    assert.match(markup,/<li>etiqueta\.jpg · en el laboratorio<\/li>/);
    assert.match(markup,/data-file="b{48}"[^>]*>informe\.pdf<\/a>/);
    assert.equal(markup.includes('data-file="'+'a'.repeat(48)),false);
  });

  await test('El resumen no presenta España por defecto como dirección de una consulta; conserva los datos de envío reales.', async()=>{
    const data={reference:'SOL-TEST',mode:'review',intent:'consultation',customer:{name:'Prueba',email:'test@example.invalid',phone:'600000000',country:'España',returnCountry:'España'},vehicle:{brand:'Honda',model:'',modelUnknown:true},units:[]};
    const consultation=await receiptMarkup(data);
    assert.match(consultation,/Modelo desconocido/);
    for(const label of ['DNI / NIF','Dirección','Localidad / provincia','Código postal','Devolución'])assert.equal(consultation.includes('<dt>'+label+'</dt>'),false);
    assert.equal(consultation.includes('<dd class="pre">España</dd>'),false);
    Object.assign(data.customer,{taxId:'TEST-123',address:'Calle de prueba 1',city:'Madrid',postalCode:'28000'});
    const informed=await receiptMarkup(data);
    assert.match(informed,/<dt>DNI \/ NIF<\/dt>/);assert.match(informed,/<dt>Dirección<\/dt><dd class="pre">Calle de prueba 1<\/dd>/);
    assert.match(informed,/<dt>Localidad \/ provincia<\/dt><dd class="pre">Madrid<\/dd>/);assert.match(informed,/<dt>Código postal<\/dt><dd class="pre">28000<\/dd>/);
    assert.equal(informed.includes('Nota legal'),false);
    data.intent='repair';data.customer={...data.customer,address:'',city:'',postalCode:'',taxId:''};
    data.units=[{componentName:'ABS y ESP',manufacturer:'ATE',reference:'R-1',symptoms:'Testigo encendido',vehicleBrand:'',vehicleModel:'',attachments:[]}];
    const shipping=await receiptMarkup(data);
    for(const label of ['DNI / NIF','Dirección','Localidad / provincia','Código postal','Devolución'])assert.ok(shipping.includes('<dt>'+label+'</dt>'));
    // The data of the paper «Petición de reparación», but nothing to sign: the conditions were accepted in the form (1-1-2027).
    for(const text of ['PETICIÓN DE REPARACIÓN','Contacto (Sr./Sra.)','Nº de chasis (bastidor)','Marca de la pieza','Descripción de defectos',
      'Escribe tu referencia en la caja','no es obligatorio','ETIQUETA OPCIONAL','28100 Alcobendas (Madrid)'])assert.ok(shipping.includes(text),text);
    assert.equal(/Sello|<span>Firma<\/span>|petición firmada|recepción de MENIGAR/.test(shipping),false);
    // A request from before the acceptance does not claim it was given.
    assert.equal(shipping.includes('Aceptadas en la web'),false);
    data.createdAt='2027-01-01T23:05:00Z';data.acceptance={privacyRead:true,conditionsRead:true,version:'v-prueba',text:['Condición <uno>.','Condición dos.']};
    const accepted=await receiptMarkup(data);
    assert.match(accepted,/<p>Condición &lt;uno&gt;\.<\/p><p>Condición dos\.<\/p>/);
    assert.match(accepted,/Aceptadas en la web por Prueba<\/strong> el 02\/01\/2027 a las 00:05 \(versión v-prueba\)/);
    assert.match(accepted,/Fecha: <strong>02\/01\/2027<\/strong>/,'la fecha es la de Madrid, también de madrugada');
    assert.equal(shipping.includes('Año de matriculación'),false);
    data.customer.type='taller';data.units[0].answers=[{key:'abs_fuga',question:'¿Hay fuga de líquido hidráulico?',value:'no',answer:'No'}];
    const workshop=await receiptMarkup(data);
    assert.equal(workshop.includes('Sello'),false);
    assert.match(workshop,/<dt>¿Hay fuga de líquido hidráulico\?<\/dt><dd>No<\/dd>/);
    assert.equal(shipping.includes('<dd class="pre">España</dd>'),false);
  });

  await test('Al recargar tras enviar, la confirmación de un envío sigue diciendo envío (12-11-2026).', async()=>{
    const receiptKey=draftKey('')+':receipt';
    const result={reference:'SOL-20261112-FAKE0002',mode:'review',summaryUrl:'/resumen.html#'+'b'.repeat(43),downloadUrl:'/resumen.html#'+'b'.repeat(43)+'&descargar=datos'};
    const view=fixture('',new Map([[receiptKey,JSON.stringify({result,intent:'repair',units:[{componentName:'ABS y ESP',reference:'R-1'}]})]]));
    await view.ready();
    assert.equal(view.element('confirmation').hidden,false);
    assert.equal(view.element('confirmation').broughtIntoView,undefined,'al recargar, la página no salta');
    assert.match(view.element('confirmationTitle').textContent,/Ya puedes enviarnos la pieza/);
    assert.match(view.element('confirmationNext').textContent,/Escribe la referencia SOL-20261112-FAKE0002 por fuera de la caja/);
    assert.equal(/imprime|firma la|hoja de envío/i.test(view.element('confirmationMessage').textContent+view.element('confirmationNext').textContent),false);
    assert.match(view.element('confirmationKicker').textContent,/^Prueba · Solicitud de envío/);
    assert.equal(view.element('confirmationUnits').innerHTML.includes('equipo'),false);
  });

  await test('El resguardo de prueba lo dice en pantalla y en papel, y no enlaza a la zona del equipo.', async()=>{
    const data={reference:'SOL-TEST',mode:'review',intent:'repair',customer:{name:'Prueba',email:'test@example.invalid',phone:'600000000'},vehicle:{brand:'Honda',model:'Civic'},units:[],staffUrl:'/equipo/solicitudes/SOL-TEST'};
    const markup=await receiptMarkup(data);
    assert.match(markup,/class="doc-test-banner"/);
    assert.match(markup,/PRUEBA · REFERENCIA/);
    assert.equal(markup.includes('/equipo/'),false);
    assert.equal(/taller esta orden|Odoo/.test(markup),false);
    data.mode='production';
    assert.equal((await receiptMarkup(data)).includes('doc-test-banner'),false);
  });

  await test('El DNI / NIF / CIF se pide el primero de los datos del cliente y solo es obligatorio al enviar la pieza (9-12-2026).', async()=>{
    // The team: the NIF is what finds and organises a customer, so it is always asked, before the name.
    const html=fs.readFileSync(path.join(root,'solicitud.html'),'utf8');
    const shippingBlock=html.slice(html.indexOf('id="shippingFields"'),html.indexOf('</fieldset>',html.indexOf('id="shippingFields"')));
    assert.equal(shippingBlock.includes('id="taxId"'),false);
    assert.ok(html.indexOf('id="taxId"')<html.indexOf('id="customerName"'));
    assert.ok(html.indexOf('id="clientType"')<html.indexOf('id="taxId"'));
    assert.match(html,/<label for="taxId">DNI \/ NIF \/ CIF<\/label>/);
    const view=fixture('?tipo=consulta');
    await view.ready();
    assert.equal(view.element('taxId').required,false);
  });

  await test('Una foto del móvil se reduce a 1.920 px antes de adjuntarse; el PDF se queda como está (23-12-2026).', async()=>{
    const browser=photoBrowser({size:()=>[4032,3024]});
    const view=fixture('',withDraft(savedDraft([])),browser); await view.ready();
    const input=view.element('files-pieza-prueba');
    // Over the 5 MB limit as it left the camera: it fits once reduced.
    input.files=[{name:'IMG_0001.jpeg',type:'image/jpeg',size:8*1024*1024},{name:'captura.png',type:'image/png',size:2*1024*1024},{name:'diagnosis.pdf',type:'application/pdf',size:900*1024}];
    await input.emit('change');
    assert.deepEqual(browser.drawn,[[1920,1440],[1920,1440]]);
    assert.equal(browser.options[0].imageOrientation,'from-image');
    assert.equal(view.element('formErrors').innerHTML,'');
    const markup=view.element('unitsContainer').innerHTML;
    assert.match(markup,/IMG_0001\.jpeg · 0\.29 MB/); assert.match(markup,/captura\.jpg · 0\.29 MB/); assert.match(markup,/diagnosis\.pdf · 0\.88 MB/);
    assert.match(view.element('attachmentNotice').textContent,/^3 archivo\(s\) listo\(s\)\. .*Las fotos se reducen solas\.$/);
  });

  await test('El iPhone y Safari usan la calidad de Apple que comprime igual que la de los demás (23-12-2026).', async()=>{
    for (const [vendor,quality] of [['Apple Computer, Inc.',0.6],['Google Inc.',0.85],['',0.85]]) {
      const browser=photoBrowser({size:()=>[4032,3024]}); browser.globals.window={navigator:{vendor}};
      const view=fixture('',withDraft(savedDraft([])),browser); await view.ready();
      const input=view.element('files-pieza-prueba'); input.files=[{name:'IMG_0001.jpeg',type:'image/jpeg',size:3*1024*1024}];
      await input.emit('change');
      assert.deepEqual(browser.qualities,[quality]);
    }
  });

  await test('Una foto ya ligera, o que saldría más pesada, se envía tal cual.', async()=>{
    const browser=photoBrowser({size:file=>file.name==='ligera.jpg'?[1600,1200]:[2048,1536],weigh:()=>700*1024});
    const view=fixture('',withDraft(savedDraft([])),browser); await view.ready();
    const input=view.element('files-pieza-prueba');
    input.files=[{name:'ligera.jpg',type:'image/jpeg',size:250*1024},{name:'whatsapp.jpg',type:'image/jpeg',size:500*1024}];
    await input.emit('change');
    assert.equal(browser.drawn.length,1);
    assert.match(view.element('unitsContainer').innerHTML,/ligera\.jpg · 0\.24 MB/);
    assert.match(view.element('unitsContainer').innerHTML,/whatsapp\.jpg · 0\.49 MB/);
  });

  await test('Un navegador antiguo que no conoce la opción de giro la reduce igual; si no puede abrirla, va la original.', async()=>{
    const old=photoBrowser({size:()=>[4000,3000],open:async(_file,option)=>{ if(option) throw new TypeError('imageOrientation'); }});
    const view=fixture('',withDraft(savedDraft([])),old); await view.ready();
    const input=view.element('files-pieza-prueba');
    input.files=[{name:'etiqueta.jpg',type:'image/jpeg',size:3*1024*1024}]; await input.emit('change');
    assert.match(view.element('unitsContainer').innerHTML,/etiqueta\.jpg · 0\.29 MB/);
    const broken=photoBrowser({size:()=>[1,1],open:async()=>{ throw new Error('no se puede abrir'); }});
    const other=fixture('',withDraft(savedDraft([])),broken); await other.ready();
    const field=other.element('files-pieza-prueba');
    field.files=[{name:'etiqueta.jpg',type:'image/jpeg',size:3*1024*1024}]; await field.emit('change');
    assert.match(other.element('unitsContainer').innerHTML,/etiqueta\.jpg · 3\.00 MB/);
  });

  await test('«Continuar» espera a las fotos y no se pierde lo que se escribe mientras tanto.', async()=>{
    let ready; const waiting=new Promise(resolve=>{ready=resolve;});
    const browser=photoBrowser({size:()=>[4000,3000],open:()=>waiting});
    const draft=savedDraft([]); draft.step=1;
    const view=fixture('',withDraft(draft),browser); await view.ready();
    const input=view.element('files-pieza-prueba');
    input.files=[{name:'etiqueta.jpg',type:'image/jpeg',size:3*1024*1024}];
    const adding=input.emit('change');
    assert.equal(input.disabled,true);
    assert.equal(view.element('attachmentNotice').textContent,'Preparando los archivos…');
    view.element('symptoms-pieza-prueba').value='Escrito mientras se preparaba la foto';
    const going=view.next[1].emit('click'); await view.ready();
    assert.equal(view.sections[1].hidden,false,'no pasa a la revisión sin la foto');
    assert.equal(view.next[1].disabled,true);
    ready(); await adding; await going;
    assert.equal(view.sections[2].hidden,false);
    assert.equal(view.next[1].disabled,false);
    assert.match(view.element('reviewContent').innerHTML,/Escrito mientras se preparaba la foto/);
    assert.match(view.element('reviewContent').innerHTML,/<dt>Archivos adjuntos<\/dt><dd>etiqueta\.jpg<\/dd>/);
  });

  console.log('\n'+passed+' pruebas del controlador real de solicitud superadas.');
})().catch(error=>{console.error(error);process.exitCode=1;});
