/* Request intake: runtime limits and transport, separate from workshop integration. */
'use strict';
(() => {
  const form = document.getElementById('requestForm');
  if (!form) return;
  const $ = id => document.getElementById(id);
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const uuid = () => crypto.randomUUID ? crypto.randomUUID() : [...crypto.getRandomValues(new Uint8Array(16))].map(value=>value.toString(16).padStart(2,'0')).join('');
  const families = window.MENIGAR_FAMILIES || [];
  const unitQuestions = window.MENIGAR_UNIT_QUESTIONS || {};
  const questionsFor = unit => unitQuestions[unit.componentKey]?.questions || [];
  // A photo still waiting to be re-attached after a reload counts: the review step asks for it again.
  const hasPhoto = unit => unit.files.some(file => String(file.type || '').startsWith('image/'))
    || (unit.missingFiles || []).some(name => /\.(jpe?g|png|webp)$/i.test(name));
  const catalogue = window.MENIGAR_CATALOG || [];
  const params = new URLSearchParams(location.search);
  // Folder this script is served from ('' at the site root, '/pruebas' in the test install),
  // so the same file works wherever it is installed.
  const apiBase = (() => { try { const src = document.currentScript && document.currentScript.src; return src ? new URL('.', src).pathname.replace(/\/$/, '') : ''; } catch (_) { return ''; } })();
  const testMode = () => !!config && config.mode !== 'production';
  // Each entry keeps its own draft so another service cannot replace its context.
  const draftKey = 'menigar-request-v2:' + params.toString();
  const receiptKey = draftKey + ':receipt';
  const customerFields = ['clientType','customerName','customerContact','customerEmail','customerPhone','deliveryMethod','returnMethod','taxId','address','city','province','postalCode','country','returnAddress','returnCity','returnPostalCode','returnCountry'];
  const vehicleFields = ['vehicleBrand','vehicleModel','vehiclePlate','vehicleVin','vehicleKm'];
  let state = {key:uuid(),step:0,units:[],contextQuery:params.get('q') || params.get('consulta') || ''};
  let config = null;
  let submitting = false;
  let removed = null;
  const limits = () => ({maxFileBytes:config?.maxFileBytes || 5*1024*1024,maxFilesPerUnit:config?.maxFilesPerUnit || 5,maxTotalBytes:config?.maxTotalBytes || 15*1024*1024,maxTotalFiles:config?.maxTotalFiles || 50});
  const mb = bytes => Number((bytes/1024/1024).toFixed(2)).toLocaleString('es-ES');
  const vehicleLabel = vehicle => [vehicle.brand, vehicle.modelUnknown ? 'Modelo desconocido' : vehicle.model].filter(Boolean).join(' · ');
  const submitLabel = () => form.elements.intent.value === 'repair' ? 'Enviar solicitud al laboratorio →' : 'Enviar consulta al laboratorio →';
  const attachmentNotice = () => {
    const value=limits(),count=state.units.reduce((sum,item)=>sum+item.files.length,0);
    $('attachmentNotice').textContent=(count ? `${count} archivo(s) listo(s). ` : '') + `Hasta ${value.maxFilesPerUnit} archivos por pieza: JPG, PNG, WebP o PDF (máximo ${mb(value.maxFileBytes)} MB cada PDF). Las fotos se reducen solas.`;
  };
  /* Phone photos weigh several MB. They are redrawn smaller here, on the customer's own device: they upload
   * sooner, the server holds many more requests, and the place where they were taken is left out.
   * 1920 px is the largest size Odoo keeps untouched, so the server can check that Odoo has this same file.
   * Measured on 23 Dec 2026 with 34 real customer photos: at this size and quality all keep a readable number.
   * Apple counts quality on another scale: its 0.6 compresses like 0.85 elsewhere, and its 0.85 weighs twice as much.
   * Whatever the browser cannot redraw is sent as it came. */
  const photoSide = 1920, photoQuality = /^Apple/.test(window.navigator?.vendor) ? 0.6 : 0.85, lightPhoto = 400*1024;
  let photosReady = Promise.resolve();
  const openPhoto = file => createImageBitmap(file,{imageOrientation:'from-image'}).catch(() => createImageBitmap(file));
  async function reducePhoto(file) {
    if (!['image/jpeg','image/png','image/webp'].includes(file.type) || typeof createImageBitmap !== 'function') return file;
    try {
      const photo = await openPhoto(file), scale = Math.min(1, photoSide/Math.max(photo.width,photo.height));
      if (scale === 1 && file.size <= lightPhoto) { photo.close(); return file; }
      const canvas = document.createElement('canvas'), paint = canvas.getContext('2d');
      canvas.width = Math.max(1,Math.round(photo.width*scale)); canvas.height = Math.max(1,Math.round(photo.height*scale));
      paint.imageSmoothingQuality = 'high';
      paint.fillStyle = '#fff'; paint.fillRect(0,0,canvas.width,canvas.height);
      paint.drawImage(photo,0,0,canvas.width,canvas.height); photo.close();
      const small = await new Promise(resolve => canvas.toBlob(resolve,'image/jpeg',photoQuality));
      if (small?.type !== 'image/jpeg' || small.size >= file.size) return file;
      return new File([small], /\.jpe?g$/i.test(file.name) ? file.name : file.name.replace(/\.[^.]*$/,'')+'.jpg', {type:'image/jpeg'});
    } catch (_) { return file; }
  }
  function fileErrors(units=state.units) {
    const value=limits(),errors=[],files=units.flatMap(unit=>unit.files);
    if(units.some(unit=>unit.files.length>value.maxFilesPerUnit))errors.push({message:`Puedes añadir hasta ${value.maxFilesPerUnit} archivos por pieza.`});
    files.forEach(file=>{
      if(!['image/jpeg','image/png','image/webp','application/pdf'].includes(file.type))errors.push({message:`${file.name}: utiliza JPG, PNG, WebP o PDF.`});
      if(file.size>value.maxFileBytes||!file.size)errors.push({message:`${file.name}: cada archivo debe ocupar entre 1 byte y ${mb(value.maxFileBytes)} MB.`});
    });
    if(files.length>value.maxTotalFiles)errors.push({message:`La solicitud admite hasta ${value.maxTotalFiles} archivos en total.`});
    if(files.reduce((sum,file)=>sum+file.size,0)>value.maxTotalBytes)errors.push({message:`El conjunto de archivos no puede superar ${mb(value.maxTotalBytes)} MB.`});
    return errors;
  }

  function blankUnit() {
    return {id:uuid(),catalogUid:'',componentKey:'',componentName:'',manufacturer:'',reference:'',unknownReference:false,dtc:'',symptoms:'',accessories:'',vehicleBrand:'',vehicleModel:'',answers:{},files:[]};
  }

  function pendingFileNames(unit) {
    return [...new Set((Array.isArray(unit.missingFiles) ? unit.missingFiles : []).filter(name => typeof name === 'string' && name))];
  }

  function missingFilesMarkup(unit, index, review = false) {
    const names = pendingFileNames(unit);
    if (!names.length) return '';
    return `<div class="missing-files-notice" id="${review ? 'review-missing-' : 'missing-'}${escape(unit.id)}" tabindex="-1"><p><strong>Faltan archivos de la pieza ${index+1}</strong></p><p>Al recargar se han conservado los datos, pero estos archivos no están adjuntos:</p><ul>${names.map(name => `<li>${escape(name)}</li>`).join('')}</ul><p>Vuelve a adjuntarlos o elige continuar sin ellos.</p><div class="missing-file-actions">${review ? `<button type="button" class="review-edit" data-replace-missing="${escape(unit.id)}">Volver a adjuntar</button>` : ''}<button type="button" class="review-edit" data-discard-missing="${escape(unit.id)}">Continuar sin estos archivos</button></div></div>`;
  }

  function bindMissingFileActions(root) {
    root.querySelectorAll('[data-replace-missing]').forEach(button => button.addEventListener('click', () => {
      goStep(1);
      $('files-' + button.dataset.replaceMissing)?.focus();
    }));
    root.querySelectorAll('[data-discard-missing]').forEach(button => button.addEventListener('click', () => {
      captureUnits();
      const unit = state.units.find(item => item.id === button.dataset.discardMissing);
      if (!unit) return;
      unit.missingFiles = [];
      renderUnits();
      if (state.step === 2) renderReview();
      saveDraft(); attachmentNotice();
      (state.step === 2 ? $('reviewTitle') : $('files-' + unit.id))?.focus();
    }));
  }

  function showErrors(errors) {
    const box = $('formErrors');
    if (!errors.length) { box.hidden = true; box.innerHTML = ''; return; }
    box.innerHTML = '<p><strong>Revisa estos datos para continuar:</strong></p><ul>' + errors.map(item => `<li>${item.id ? `<a href="#${escape(item.id)}">${escape(item.message)}</a>` : escape(item.message)}</li>`).join('') + '</ul>';
    box.hidden = false;
    box.focus();
    box.querySelectorAll('a').forEach(link => link.addEventListener('click', event => {
      event.preventDefault();
      $(link.hash.slice(1))?.focus();
    }));
  }

  /* About one customer in a hundred writes the address wrong (gmial.com): no email would ever reach them and nobody
   * would know. The form asks, never corrects on its own and never stops the customer. */
  const mailProviders = {gmail:['com'],icloud:['com'],hotmail:['com','es'],outlook:['com','es'],yahoo:['es','com'],telefonica:['net']};
  const otherMail = new Set(['mail','email','ymail','gmx']); // Real ones that only look like a slip.
  const wrongEnding = /^(?:c|co|cm|om|con|cmo|ocm|comm|coom|vom|xom|cim|cpm|e|s|ed|ea|ess)$/;
  /** Whether a word is another with one letter missing, extra or changed, or two swapped. */
  const oneSlip = (word, right) => {
    if (word === right || Math.abs(word.length-right.length) > 1) return false;
    let from = 0, end = 0;
    while (from < word.length && word[from] === right[from]) from++;
    while (end < Math.min(word.length,right.length)-from && word.at(-1-end) === right.at(-1-end)) end++;
    const a = word.slice(from,word.length-end), b = right.slice(from,right.length-end);
    return Math.max(a.length,b.length) <= 1 || (a.length === 2 && b.length === 2 && a[0] === b[1] && a[1] === b[0]);
  };
  function suggestedEmail(value) {
    const [,user,name,ending] = /^([^@\s]+)@([a-z\d-]+)\.([a-z\d.-]+)$/.exec(value.trim().toLowerCase()) || [];
    if (!user || otherMail.has(name)) return '';
    const provider = mailProviders[name] ? name : Object.keys(mailProviders).find(right => oneSlip(name,right));
    if (!provider) return '';
    const endings = mailProviders[provider];
    const right = endings.includes(ending) ? ending : endings.length === 1 || wrongEnding.test(ending) ? endings[0] : ending;
    return name === provider && ending === right ? '' : `${user}@${provider}.${right}`;
  }
  function renderEmailHint() {
    const suggestion = suggestedEmail($('customerEmail').value), hint = $('emailHint');
    if (hint.dataset.for === suggestion) return;
    hint.dataset.for = suggestion;
    hint.innerHTML = suggestion ? `¿Querías decir <strong>${escape(suggestion)}</strong>? <button type="button" data-use-email>Sí, corregirlo</button>` : '';
    hint.querySelectorAll('[data-use-email]').forEach(button => button.addEventListener('click', () => {
      $('customerEmail').value = suggestion; $('customerEmail').removeAttribute('aria-invalid');
      renderEmailHint(); saveDraft(); $('customerPhone').focus();
    }));
  }

  function updateConditionalFields() {
    const business = $('clientType').value === 'taller';
    $('contactField').hidden = !business;
    $('customerContact').required = business;
    const shipping = form.elements.intent.value === 'repair';
    const modelUnknown = $('vehicleModelUnknown').checked;
    if ($('unknownModelWrap')) $('unknownModelWrap').hidden = shipping && !modelUnknown;
    $('vehicleModel').disabled = modelUnknown;
    $('vehicleModel').required = !modelUnknown;
    $('vehicleModelRequired').hidden = modelUnknown;
    const modelHelpText = shipping
      ? 'Necesitamos el modelo para el envío. Si no lo sabes, cambia a «Consultar mi pieza».'
      : modelUnknown ? 'Puedes subir una foto de la pieza o etiqueta en el paso siguiente.' : '';
    $('vehicleModelHelp').textContent = modelHelpText;
    $('vehicleModelHelp').hidden = !modelHelpText;
    $('requestEyebrow').textContent = shipping ? 'Envío al laboratorio' : 'Solicitud online';
    $('requestTitle').textContent = shipping ? 'Prepara la solicitud de envío.' : 'Consulta tu pieza.';
    $('requestIntro').textContent = shipping
      ? 'Rellena tus datos, acepta las condiciones y envíanos la pieza con tu referencia. No hay que imprimir ni firmar nada.'
      : 'Cuéntanos qué falla y añade una foto si no tienes la referencia.';
    const intentHelpText = shipping
      ? 'El registro no reserva una recogida: envía por tu agencia (recomendamos MRW) o en Alcobendas.'
      : '';
    $('intentHelp').textContent = intentHelpText;
    $('intentHelp').hidden = !intentHelpText;
    document.title = (shipping ? 'Preparar solicitud de envío' : 'Consultar mi pieza') + ' · MENIGAR';
    $('submitRequest').textContent = submitLabel();
    $('shippingFields').hidden = !shipping;
    // Each kind of request has its own conditions: an acceptance given for one is not valid for the other.
    if ($('repairTerms').hidden === shipping) $('conditionsRead').checked = false;
    $('repairTerms').hidden = $('repairTermsLabel').hidden = !shipping;
    $('consultationTermsLabel').hidden = shipping;
    ['taxId','address','city','postalCode','country'].forEach(id => $(id).required = shipping);
    const pickupReturn = $('returnMethod')?.value === 'recogida_mano';
    if ($('returnDifferentWrap')) $('returnDifferentWrap').hidden = pickupReturn;
    const different = shipping && !pickupReturn && $('returnDifferent').checked;
    $('returnFields').hidden = !different;
    ['returnAddress','returnCity','returnPostalCode','returnCountry'].forEach(id => $(id).required = different);
  }

  function captureUnits() {
    state.units.forEach(unit => {
      const card = $('unit-' + unit.id);
      if (!card) return;
      card.querySelectorAll('[data-unit-field]').forEach(input => {
        unit[input.dataset.unitField] = input.type === 'checkbox' ? input.checked : input.value;
      });
      // Only the answers to the questions of the piece now chosen.
      const answers = {};
      card.querySelectorAll('[data-unit-answer]').forEach(select => { if (select.value) answers[select.dataset.unitAnswer] = select.value; });
      unit.answers = answers;
      const family = families.find(item => item.key === unit.componentKey);
      unit.componentName = family?.name || unit.customComponent || (unit.componentKey === 'otro' ? '' : unit.componentName);
    });
  }

  function saveDraft() {
    captureUnits();
    const values = {};
    [...customerFields,...vehicleFields].forEach(id => values[id] = $(id).value);
    values.intent = form.elements.intent.value;
    values.returnDifferent = $('returnDifferent').checked;
    values.vehicleModelUnknown = $('vehicleModelUnknown').checked;
    // File bytes cannot survive a reload. Keep both already-missing names and
    // names of current attachments until they are reattached or discarded.
    const draft = {...state,values,units:state.units.map(unit => ({...unit,files:[],missingFiles:[...new Set([...pendingFileNames(unit),...unit.files.map(file => file.name)])]}))};
    try { sessionStorage.setItem(draftKey, JSON.stringify(draft)); } catch (_) { /* Input remains in memory if storage is unavailable. */ }
  }

  function questionsMarkup(unit) {
    const group = unitQuestions[unit.componentKey];
    if (!group) return '';
    const answers = unit.answers || {};
    const uid = escape(unit.id);
    return `<fieldset class="unit-questions"><legend>${escape(group.title)} *</legend><p class="input-help">Nos ayudan a preparar la reparación. Hay que responder a todas.</p><div class="form-grid">${group.questions.map(question => `<div class="field"><label for="q-${uid}-${escape(question.key)}">${escape(question.label)}</label><select id="q-${uid}-${escape(question.key)}" data-unit-answer="${escape(question.key)}"><option value="">Elige una respuesta</option>${question.options.map(([value,label]) => `<option value="${escape(value)}" ${answers[question.key]===value?'selected':''}>${escape(label)}</option>`).join('')}</select></div>`).join('')}</div></fieldset>`;
  }

  function bindQuestions(card) {
    card.querySelectorAll('[data-unit-answer]').forEach(select => select.addEventListener('change', () => { select.removeAttribute('aria-invalid'); saveDraft(); }));
  }

  function renderUnits() {
    const base = escape(apiBase);
    $('unitsContainer').innerHTML = state.units.map((unit,index) => {
      const uid = escape(unit.id);
      const options = families.map(family => `<option value="${escape(family.key)}" ${unit.componentKey===family.key?'selected':''}>${escape(family.name)}</option>`).join('');
      const hasExtras = Boolean(unit.manufacturer || unit.accessories || unit.vehicleBrand || unit.vehicleModel);
      return `<article class="unit-card" id="unit-${uid}"><div class="unit-heading"><h3>Pieza ${index+1}</h3>${state.units.length>1?`<button class="unit-remove" type="button" data-remove-unit="${uid}">Quitar</button>`:''}</div><div class="unit-body">
      ${unit.catalogUid?'<p class="unit-origin">Precargada desde el catálogo. Puedes corregir cualquier dato.</p>':''}
      <div class="form-grid"><div class="field"><label for="family-${uid}">Identificación: ¿qué pieza es? *</label><select id="family-${uid}" data-unit-field="componentKey"><option value="">Selecciona una pieza</option>${options}<option value="otro" ${unit.componentKey==='otro'?'selected':''}>Otra pieza / por identificar</option></select></div><div class="field"><label for="dtc-${uid}">Código de avería (opcional)</label><input id="dtc-${uid}" data-unit-field="dtc" maxlength="180" value="${escape(unit.dtc)}" placeholder="Ej. C2200, B2000"></div></div>
      <div class="field custom-component" ${unit.componentKey==='otro'?'':'hidden'}><label for="custom-${uid}">¿De qué pieza se trata? *</label><input id="custom-${uid}" data-unit-field="customComponent" maxlength="180" value="${escape(unit.customComponent || '')}"></div>
      <div class="unit-questions-slot">${questionsMarkup(unit)}</div>
      <div class="field"><label for="reference-${uid}">Referencia de la pieza o foto de su etiqueta *</label><input id="reference-${uid}" data-unit-field="reference" maxlength="180" value="${escape(unit.reference)}" ${unit.unknownReference?'disabled':''} placeholder="Tal como aparece en su etiqueta"><label class="checkbox-field"><input type="checkbox" data-unit-field="unknownReference" ${unit.unknownReference?'checked':''}>No sé la referencia (subiré foto de la etiqueta)</label></div>
      <details class="reference-help"><summary>¿Dónde encuentro la referencia?</summary><figure class="reference-illustration"><img src="${base}/assets/ayuda-referencia.svg" alt="Ejemplo ilustrativo: la referencia está en la etiqueta de la pieza; el código de avería se obtiene de un informe de diagnosis. Son datos diferentes." width="680" height="830" loading="lazy"><figcaption>La referencia está en la etiqueta del componente. <a href="${base}/assets/ayuda-referencia.svg" target="_blank" rel="noopener">Ampliar ↗</a></figcaption></figure><p>Cópiala tal como figura en la etiqueta o adjunta una foto nítida abajo. No es la matrícula ni el bastidor.</p></details>
      <div class="field"><label for="symptoms-${uid}">¿Qué ocurre y cuándo? *</label><textarea id="symptoms-${uid}" data-unit-field="symptoms" rows="3" maxlength="2000" placeholder="Ej. Se apaga en caliente, pantalla con líneas, fallo intermitente…"${unit.symptomFromCatalog ? ` aria-describedby="symptom-help-${uid}"` : ''}>${escape(unit.symptoms)}</textarea>${unit.symptomFromCatalog ? `<p class="input-help" id="symptom-help-${uid}">Fallo precargado del catálogo. Ajústalo a tu caso si es distinto.</p>` : ''}</div>
      <div class="upload-zone"><label for="files-${uid}">Fotos o informe de diagnosis${unit.unknownReference?' *':''}</label><p class="input-help">Etiqueta de la pieza y foto frontal. Si no escribes la referencia, la foto de la etiqueta es obligatoria.</p><input id="files-${uid}" type="file" accept="image/jpeg,image/png,image/webp,application/pdf" multiple data-unit-files="${uid}"><ul class="file-list" id="files-list-${uid}">${unit.files.map((file,i)=>`<li><span>${escape(file.name)} · ${(file.size/1024/1024).toFixed(2)} MB</span><button type="button" class="file-remove" data-remove-file="${uid}" data-file-index="${i}" aria-label="Quitar ${escape(file.name)}">Quitar</button></li>`).join('')}</ul>${missingFilesMarkup(unit,index)}</div>
      <details class="optional-details" ${hasExtras?'open':''}><summary>Añadir fabricante, accesorios${state.units.length>1?' u otro vehículo':''} (opcional)</summary><div class="form-grid"><div class="field"><label for="manufacturer-${uid}">Fabricante de la pieza</label><input id="manufacturer-${uid}" data-unit-field="manufacturer" maxlength="120" value="${escape(unit.manufacturer)}" placeholder="Ej. Bosch, ATE, VDO, Magneti Marelli"></div><div class="field"><label for="accessories-${uid}">Accesorios incluidos</label><input id="accessories-${uid}" data-unit-field="accessories" maxlength="2000" value="${escape(unit.accessories)}" placeholder="Llaves, cables, carcasas…"></div>${state.units.length>1||unit.vehicleBrand||unit.vehicleModel?`<div class="field"><label for="ubrand-${uid}">Marca (si es otro vehículo)</label><input id="ubrand-${uid}" data-unit-field="vehicleBrand" maxlength="120" value="${escape(unit.vehicleBrand)}"></div><div class="field"><label for="umodel-${uid}">Modelo (si es otro vehículo)</label><input id="umodel-${uid}" data-unit-field="vehicleModel" maxlength="120" value="${escape(unit.vehicleModel)}"></div>`:''}</div></details>
      </div></article>`;
    }).join('');
    $('unitsContainer').querySelectorAll('[data-unit-field]').forEach(input => {
      input.addEventListener('input', () => {
        if (input.dataset.unitField === 'unknownReference') {
          const card = input.closest('.unit-card');
          card.querySelector('[data-unit-field="reference"]').disabled = input.checked;
        }
        if (input.dataset.unitField === 'componentKey') {
          const card = input.closest('.unit-card');
          card.querySelector('.custom-component').hidden = input.value !== 'otro';
          const unit = state.units.find(item => 'unit-' + item.id === card.id), slot = card.querySelector('.unit-questions-slot');
          if (unit && slot) { unit.componentKey = input.value; slot.innerHTML = questionsMarkup(unit); bindQuestions(card); }
        }
        input.removeAttribute('aria-invalid');
        saveDraft();
      });
    });
    $('unitsContainer').querySelectorAll('[data-remove-unit]').forEach(button => button.addEventListener('click', () => {
      captureUnits();
      const index = state.units.findIndex(unit => unit.id === button.dataset.removeUnit);
      removed = {unit:state.units[index],index};
      state.units.splice(index,1);
      renderUnits();
      const undo = document.createElement('div');
      undo.className = 'undo-notice'; undo.setAttribute('role','status');
      undo.innerHTML = 'Se ha quitado la pieza. <button class="review-edit" type="button">Deshacer</button>';
      undo.querySelector('button').addEventListener('click', () => {captureUnits(); state.units.splice(removed.index,0,removed.unit); removed=null; renderUnits(); saveDraft();});
      $('unitsContainer').prepend(undo);
      saveDraft();
    }));
    $('unitsContainer').querySelectorAll('[data-unit-files]').forEach(input => input.addEventListener('change', () => {
      const unit = state.units.find(item => item.id === input.dataset.unitFiles), chosen = Array.from(input.files);
      input.disabled = true;
      $('attachmentNotice').textContent = 'Preparando los archivos…';
      // One photo at a time, so a phone never holds several full-size photos in memory.
      photosReady = photosReady.catch(() => {}).then(async () => {
        const incoming = [];
        for (const file of chosen) incoming.push(await reducePhoto(file));
        addFiles(unit, incoming, input);
      });
      return photosReady;
    }));
    $('unitsContainer').querySelectorAll('[data-remove-file]').forEach(button => button.addEventListener('click', () => {
      captureUnits();
      state.units.find(unit=>unit.id===button.dataset.removeFile).files.splice(Number(button.dataset.fileIndex),1);
      renderUnits(); saveDraft(); attachmentNotice();
    }));
    $('addUnit').disabled = state.units.length >= 10;
    $('unitsContainer').querySelectorAll('.unit-card').forEach(bindQuestions);
    bindMissingFileActions($('unitsContainer'));
  }

  function addFiles(unit, incoming, input) {
    captureUnits();
    const errors = fileErrors(state.units.map(item=>item===unit ? {...item,files:[...item.files,...incoming]} : item));
    if (errors.length) {input.value=''; input.disabled=false; attachmentNotice(); showErrors(errors); return;}
    unit.files.push(...incoming);
    // Selecting one replacement must not silently discard other missing files.
    unit.missingFiles=pendingFileNames(unit).filter(name => !incoming.some(file => file.name === name));
    // The customer may be writing in another field meanwhile: the cursor stays where it was.
    const typing = document.activeElement, from = typing?.selectionStart, to = typing?.selectionEnd;
    renderUnits(); saveDraft(); attachmentNotice();
    const field = typing?.id ? $(typing.id) : null;
    if (field && field !== typing) { field.focus({preventScroll:true}); if (typeof from === 'number') field.setSelectionRange(from,to); }
  }

  function validateStep(step) {
    const errors=[];
    if(step>0)errors.push(...fileErrors());
    if (step===0) {
      form.querySelectorAll('[data-step="0"] input').forEach(input => {
        if (input.disabled || input.type === 'radio' || input.type === 'checkbox') return;
        const label = form.querySelector(`label[for="${input.id}"]`)?.textContent.replace('*','').trim() || 'este dato';
        if (input.required && !input.value.trim()) errors.push({id:input.id,message:'Completa ' + label + '.'});
        else if (input.type==='email' && !input.validity.valid) errors.push({id:input.id,message:'Indica un correo electrónico válido.'});
      });
      if ($('customerPhone').value && $('customerPhone').value.replace(/\D/g,'').length<7) errors.push({id:'customerPhone',message:'Revisa el teléfono de contacto.'});
      if (form.elements.intent.value === 'repair' && $('vehicleModelUnknown').checked) errors.push({id:'vehicleModelUnknown',message:'Para preparar el envío, indica el modelo. Si no lo conoces, elige «Consultar mi pieza» para que te ayudemos.'});
    }
    if (step===1) {
      captureUnits();
      state.units.forEach((unit,index)=>{
        if (!unit.reference.trim() && !unit.unknownReference && hasPhoto(unit)) {
          unit.unknownReference = true;
        }
        if (!unit.componentKey) errors.push({id:'family-'+unit.id,message:`Indica qué pieza es la pieza ${index+1}.`});
        if (unit.componentKey==='otro' && !unit.customComponent?.trim()) errors.push({id:'custom-'+unit.id,message:`Describe qué es la pieza ${index+1}.`});
        questionsFor(unit).forEach(question => { if (!unit.answers?.[question.key]) errors.push({id:`q-${unit.id}-${question.key}`,message:`Pieza ${index+1}: responde «${question.label}».`}); });
        if ((unit.unknownReference || !unit.reference.trim()) && !hasPhoto(unit)) errors.push({id:unit.unknownReference?'files-'+unit.id:'reference-'+unit.id,message:`Pieza ${index+1}: escribe la referencia o adjunta una foto de la etiqueta.`});
        if (unit.symptoms.trim().length<8) errors.push({id:'symptoms-'+unit.id,message:`Describe con algo más de detalle qué ocurre en la pieza ${index+1}.`});
      });
    }
    if (step===2) {
      state.units.forEach((unit,index) => {
        if (pendingFileNames(unit).length) errors.push({id:'review-missing-'+unit.id,message:`Pieza ${index+1}: vuelve a adjuntar los archivos pendientes o elige continuar sin ellos.`});
      });
      if (!$('privacyRead').checked) errors.push({id:'privacyRead',message:'Revisa la información de privacidad.'});
      if (!$('conditionsRead').checked) errors.push({id:'conditionsRead',message:form.elements.intent.value==='repair'?'Lee y acepta las condiciones de envío y reparación.':'Revisa las condiciones de la solicitud.'});
    }
    errors.forEach(error=>$(error.id)?.setAttribute('aria-invalid','true'));
    showErrors(errors);
    return !errors.length;
  }

  const deliveryLabel = value => value === 'entrega_mano' ? 'Entrega en mano en mostrador de Alcobendas' : 'Envío por mensajería del cliente (recomendado MRW)';
  const returnLabel = value => value === 'recogida_mano' ? 'Recogida en mano en mostrador de Alcobendas' : 'Envío gestionado por MENIGAR (vía MRW) a dirección indicada';

  function getData() {
    captureUnits();
    return {
      idempotencyKey:state.key,intent:form.elements.intent.value,contextQuery:state.contextQuery,website:$('requestWebsite')?.value || '',
      customer:{type:$('clientType').value,name:$('customerName').value,contact:$('customerContact').value,email:$('customerEmail').value,phone:$('customerPhone').value,deliveryMethod:$('deliveryMethod')?.value||'agencia_cliente',returnMethod:$('returnMethod')?.value||'mrw_menigar',taxId:$('taxId').value,address:$('address').value,city:$('city').value,province:$('province').value,postalCode:$('postalCode').value,country:$('country').value,returnDifferent:$('returnMethod')?.value!=='recogida_mano'&&$('returnDifferent').checked,returnAddress:$('returnAddress').value,returnCity:$('returnCity').value,returnPostalCode:$('returnPostalCode').value,returnCountry:$('returnCountry').value},
      vehicle:{brand:$('vehicleBrand').value,model:$('vehicleModelUnknown').checked?'':$('vehicleModel').value,modelUnknown:$('vehicleModelUnknown').checked,plate:$('vehiclePlate').value,vin:$('vehicleVin').value,km:$('vehicleKm').value},
      units:state.units.map(({id,files,missingFiles,customComponent,...unit})=>({...unit,reference:unit.unknownReference?'':unit.reference,attachments:[]})),
      acceptance:{privacyRead:$('privacyRead').checked,conditionsRead:$('conditionsRead').checked,version:config?.termsVersion || 'review-2027-01-01'}
    };
  }

  function renderReview() {
    const data=getData();
    const block=(title,rows,step)=>`<section class="review-block"><h3>${escape(title)}</h3><dl>${rows.map(([key,value])=>`<dt>${escape(key)}</dt><dd>${escape(value||'No indicado')}</dd>`).join('')}</dl><button type="button" class="review-edit" data-edit-step="${step}">Editar ${escape(title.toLowerCase())} →</button></section>`;
    let markup='';
    if(data.intent==='repair'){
      markup+=`<div class="review-box-preview"><strong>Al enviar te damos una referencia: escríbela por fuera de la caja. No hay que imprimir ni firmar nada.</strong><p>Destino del envío inicial (por tu cuenta, recomendamos MRW o entrega en mano): <strong>MENIGAR · C/ José Echegaray 16, Edificio A1, Planta 2.ª, Nave 4 · 28100 Alcobendas (Madrid)</strong> · Devolución final: <strong>${escape(returnLabel(data.customer.returnMethod))}</strong>.</p></div>`;
    }
    markup+='<div class="review-grid">'+block('Contacto',[['Solicitante',data.customer.name],['DNI / NIF / CIF',data.customer.taxId],['Contacto',data.customer.contact||data.customer.name],['Email',data.customer.email],['Teléfono',data.customer.phone],['Tipo',data.intent==='repair'?'Preparar solicitud de envío':'Consultar mi pieza']],0);
    markup+=block('Vehículo',[['Marca',data.vehicle.brand],['Modelo',data.vehicle.modelUnknown?'Desconocido · necesitas ayuda para identificarlo':data.vehicle.model],['Matrícula',data.vehicle.plate],['Bastidor (VIN)',data.vehicle.vin],['Kilómetros',data.vehicle.km]],0)+'</div>';
    if(data.contextQuery)markup+=`<section class="review-block"><h3>Tu búsqueda</h3><p>${escape(data.contextQuery)}</p><p class="input-help">Es el texto que escribiste al buscar. Comprueba los datos de la pieza antes de enviar.</p></section>`;
    if(data.intent==='repair')markup+=block('Modalidad de envío y devolución final',[['Llegada inicial a MENIGAR',deliveryLabel(data.customer.deliveryMethod)],['Devolución pieza reparada',returnLabel(data.customer.returnMethod)],['Dirección',[data.customer.address,data.customer.postalCode,data.customer.city,data.customer.province,data.customer.country].filter(Boolean).join(', ')],...(data.customer.returnDifferent?[['Devolución a',[data.customer.returnAddress,data.customer.returnPostalCode,data.customer.returnCity,data.customer.returnCountry].filter(Boolean).join(', ')]]:[])],0);
    data.units.forEach((unit,index)=>markup+=block('Pieza '+(index+1),[['Componente',unit.componentName],['Fabricante',unit.manufacturer],['Referencia que indicas',unit.reference||'No identificada (se revisará por etiqueta/foto)'],['Vehículo de esta pieza',(unit.vehicleBrand+' '+unit.vehicleModel).trim()||vehicleLabel(data.vehicle)],['Código de avería que indicas',unit.dtc],['Qué ocurre',unit.symptoms],...questionsFor(unit).map(question=>[question.label,question.options.find(([value])=>value===unit.answers?.[question.key])?.[1]||'Sin responder']),['Accesorios',unit.accessories],['Archivos adjuntos',state.units[index].files.map(file=>file.name).join(', ')||'Sin archivos']],1)+missingFilesMarkup(state.units[index],index,true));
    $('reviewContent').innerHTML=markup;
    $('reviewContent').querySelectorAll('[data-edit-step]').forEach(button=>button.addEventListener('click',()=>goStep(Number(button.dataset.editStep))));
    bindMissingFileActions($('reviewContent'));
  }

  function goStep(step,focus=true) {
    state.step=step;
    document.querySelectorAll('.request-step').forEach(section=>section.hidden=Number(section.dataset.step)!==step);
    document.querySelectorAll('[data-step-label]').forEach(label=>{
      if(Number(label.dataset.stepLabel)===step)label.setAttribute('aria-current','step');else label.removeAttribute('aria-current');
    });
    document.querySelectorAll('[data-step-jump]').forEach(button=>{
      button.disabled=Number(button.dataset.stepJump)>=step;
    });
    $('formErrors').hidden=true;
    if(step===2)renderReview();
    if(focus)form.querySelector(`[data-step="${step}"] h2`).focus({preventScroll:false});
    saveDraft();
  }

  document.querySelectorAll('[data-step-jump]').forEach(button=>button.addEventListener('click',()=>{
    const target=Number(button.dataset.stepJump);
    if(target<state.step){captureUnits();goStep(target);}
  }));
  form.querySelectorAll('[data-next]').forEach(button=>button.addEventListener('click',async()=>{
    // Photos still being prepared are part of the request: wait for them instead of leaving them out.
    button.disabled=true; await photosReady.catch(()=>{}); button.disabled=false;
    if(validateStep(state.step))goStep(state.step+1);
  }));
  form.querySelectorAll('[data-back]').forEach(button=>button.addEventListener('click',()=>{captureUnits();goStep(state.step-1);}));
  form.addEventListener('input',event=>{state.pending=false;event.target.removeAttribute('aria-invalid');updateConditionalFields();saveDraft();});
  form.addEventListener('change',()=>{updateConditionalFields();renderEmailHint();saveDraft();});
  $('addUnit').addEventListener('click',()=>{captureUnits();state.units.push(blankUnit());renderUnits();saveDraft();$('family-'+state.units.at(-1).id)?.focus();});

  const readFile = file => new Promise((resolve,reject)=>{
    const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(new Error('No se ha podido leer '+file.name));reader.readAsDataURL(file);
  });

  // The wording follows what was sent, not what the form shows after a reload.
  function showConfirmation(result, units, focus = true, intent = form.elements.intent.value) {
    $('confirmationReference').textContent=result.reference;
    $('confirmationUnits').innerHTML='<ul>'+units.map((unit,i)=>`<li>Pieza ${i+1}: ${escape(unit.componentName)} · ${escape(unit.reference||'por identificar')}</li>`).join('')+'</ul>';
    const shipping=intent==='repair';
    // The saved result says whether it was a test, even before the configuration loads again.
    const test=result.mode ? result.mode!=='production' : testMode();
    $('summaryLink').href=result.summaryUrl;
    $('downloadLink').href=result.summaryUrl.includes('#') ? (result.summaryUrl + '&imprimir=1') : result.summaryUrl;
    $('downloadLink').removeAttribute('download');$('downloadLink').target='_blank';$('downloadLink').rel='noopener';
    $('downloadLink').textContent='Guardar el resguardo en PDF';
    $('confirmationKicker').textContent=(test?'Prueba · ':'')+(shipping?'Solicitud de envío registrada':'Consulta registrada');
    $('confirmationTitle').textContent=shipping?'Solicitud registrada. Ya puedes enviarnos la pieza.':'Tu consulta ha quedado registrada.';
    $('confirmationMessage').textContent=(test?'Esto es una prueba: no envíes ninguna pieza ni uses datos reales de clientes. ':'')+(shipping
      ?'Tenemos tus datos y has aceptado las condiciones en la web: no hay que imprimir ni firmar nada, ni esperar a que te escribamos.'
      :'Hemos recibido los datos y las fotos de tu pieza. El laboratorio revisará el caso y te responderá por correo o por teléfono.');
    if($('confirmationNoticeTitle'))$('confirmationNoticeTitle').textContent=shipping?'Cómo hacer llegar tu paquete a MENIGAR':'Próximo paso de tu consulta';
    $('confirmationNext').textContent=shipping
      ?'Escribe la referencia '+result.reference+' por fuera de la caja, bien visible. Si tienes impresora, en tu resguardo hay una etiqueta lista para pegar. Envíanos el paquete por tu cuenta (te recomendamos MRW) o tráelo a MENIGAR · C/ José Echegaray 16, Edificio A1 · Planta 2.ª · Nave 4, 28100 Alcobendas (Madrid). Cuando la pieza esté reparada, MENIGAR te la devuelve por MRW.'
      :'El laboratorio revisará los datos y las fotos y te dirá si tiene reparación y un precio orientativo antes de que desmontes o envíes la pieza.';
    $('summaryLink').textContent=shipping?'Ver mi resguardo y la etiqueta':'Ver el resguardo de la consulta';
    $('requestWorkspace').hidden=true;$('confirmation').hidden=false;
    // The iPhone moves the focus but not the page: without this, the customer stays at the footer and never sees it.
    if(focus){$('confirmation').focus({preventScroll:true});$('confirmation').scrollIntoView({block:'start'});}
  }

  // The request is already saved: Odoo and the confirmation email take some ten seconds, and nobody waits for them.
  // «keepalive» lets it go on if the customer closes the page; if it fails, the server's scheduled task does it.
  function finishInBackground(result) {
    if(!result.unfinished||!result.requestId)return;
    fetch(apiBase+'/api/terminar',{method:'POST',keepalive:true,headers:{'X-CSRF-Token':config.csrfToken,'X-Receipt-Token':result.requestId}}).catch(()=>{});
  }

  form.addEventListener('submit',async event=>{
    event.preventDefault();
    if(submitting)return;
    // Changing intention or restoring a draft must never bypass earlier requirements.
    for(const step of [0,1,2]) if(!validateStep(step)){goStep(step);validateStep(step);return;}
    if(!config?.submissions){showErrors([{message:'El guardado no está disponible en esta vista. Los datos siguen en el formulario.'}]);return;}
    submitting=true;state.pending=true;saveDraft();$('submitRequest').disabled=true;$('submitRequest').textContent=config.mode==='production'?'Enviando solicitud…':'Guardando solicitud…';
    try{
      const data=getData();
      let body,headers={};
      if(config.transport==='multipart'){
        body=new FormData();
        data.units.forEach((unit,i)=>{unit.attachments=state.units[i].files.map((file,j)=>{const uploadKey=`u${i}a${j}`;body.append(`files[${uploadKey}]`,file,file.name);return {uploadKey,name:file.name,mime:file.type,size:file.size};});});
        body.append('payload',JSON.stringify(data));headers['X-CSRF-Token']=config.csrfToken;
      }else{
        for(let i=0;i<data.units.length;i++)data.units[i].attachments=await Promise.all(state.units[i].files.map(async file=>({name:file.name,mime:file.type,size:file.size,data:await readFile(file)})));
        body=JSON.stringify(data);headers['Content-Type']='application/json';
      }
      let response=await fetch(apiBase+'/api/solicitudes',{method:'POST',headers,body});
      if(response.status===419&&config.transport==='multipart'){
        const refresh=await fetch(apiBase+'/api/config',{cache:'no-store'});if(refresh.ok){config=await refresh.json();headers['X-CSRF-Token']=config.csrfToken;response=await fetch(apiBase+'/api/solicitudes',{method:'POST',headers,body});}
      }
      let result;try{result=await response.json();}catch(_){throw new Error('No se pudo completar el envío. Conserva los datos y vuelve a intentarlo.');}
      if(!response.ok)throw new Error(result.error||'No se pudo guardar la solicitud.');
      showConfirmation(result,data.units);finishInBackground(result);
      try{
        if(data.customer?.email)window.g_ECObj={email:data.customer.email};
        window.dataLayer=window.dataLayer||[];
        window.dataLayer.push({event:'menigar_solicitud_enviada',intent:data.intent,client_type:data.clientType,unit_count:data.units.length});
        window.dataLayer.push({event:'formulario',form_intent:data.intent,client_type:data.clientType,unit_count:data.units.length});
      }catch(_){}
      try{
        sessionStorage.removeItem(draftKey);
        sessionStorage.setItem(receiptKey,JSON.stringify({result,intent:data.intent,units:data.units.map(unit=>({componentName:unit.componentName,reference:unit.reference}))}));
      }catch(_){}
    }catch(error){showErrors([{message:error.message||'No se pudo guardar. Conserva los datos y vuelve a intentarlo.'}]);}
    finally{submitting=false;$('submitRequest').disabled=!config?.submissions;$('submitRequest').textContent=submitLabel();}
  });

  $('newRequest').addEventListener('click',()=>{
    try{sessionStorage.removeItem(receiptKey);}catch(_){}
    form.reset();state={key:uuid(),step:0,units:[blankUnit()],contextQuery:''};removed=null;
    $('confirmation').hidden=true;$('requestWorkspace').hidden=false;updateConditionalFields();renderUnits();goStep(0);
  });

  let restored=false;
  try{
    const draft=JSON.parse(sessionStorage.getItem(draftKey)||'null');
    if(draft?.units?.length&&draft.values){
      state={...draft,units:draft.units.slice(0,10).map(unit=>({...unit,id:/^[A-Za-z0-9_-]{4,64}$/.test(String(unit.id||''))?String(unit.id):uuid(),files:[]}))};
      [...customerFields,...vehicleFields].forEach(id=>{if(draft.values[id]!==undefined)$(id).value=draft.values[id];});
      form.elements.intent.value=draft.values.intent||'consultation';$('returnDifferent').checked=!!draft.values.returnDifferent;
      $('vehicleModelUnknown').checked=draft.values.vehicleModelUnknown === true;
      // Older drafts used a filler string; recover it as an explicit unknown value.
      if (/^por identificar$/i.test($('vehicleModel').value.trim())) {$('vehicleModel').value='';$('vehicleModelUnknown').checked=true;}
      if ($('vehicleOptionalDetails') && ['vehiclePlate','vehicleVin','vehicleKm'].some(id => $(id).value)) $('vehicleOptionalDetails').open = true;
      restored=true;
    }
  }catch(_){}
  if(!restored){
    const unit=blankUnit();const selected=catalogue.find(item=>item.uid===params.get('pieza'));
    if(selected){unit.catalogUid=selected.uid;unit.componentKey=selected.componentKey;unit.componentName=selected.componentName;$('vehicleBrand').value=selected.brand||'';$('vehicleModel').value=selected.model||'';}
    if(params.get('marca'))$('vehicleBrand').value=params.get('marca');if(params.get('modelo'))$('vehicleModel').value=params.get('modelo');
    if(params.get('intencion')==='envio'||params.get('intent')==='repair')form.elements.intent.value='repair';
    if(params.get('tipo')==='taller'||params.get('cliente')==='empresa')$('clientType').value='taller';
    if(!selected&&params.get('familia')){const family=families.find(item=>item.key===params.get('familia'));if(family){unit.componentKey=family.key;unit.componentName=family.name;}}
    if(params.get('referencia'))unit.reference=params.get('referencia');if(params.get('codigo'))unit.dtc=params.get('codigo');
    if(params.get('sintoma')){unit.symptoms=params.get('sintoma').slice(0,2000);unit.symptomFromCatalog=true;}
    state.units=[unit];
  }
  $('vehicleBrands').innerHTML=[...new Set(catalogue.map(item=>item.brand).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'es')).map(brand=>`<option value="${escape(brand)}"></option>`).join('');
  updateConditionalFields();renderUnits();goStep(Math.min(Number(state.step)||0,2),false);
  try{
    const receipt=JSON.parse(sessionStorage.getItem(receiptKey)||'null');
    const local = url => typeof url === 'string' && apiBase && url.startsWith(apiBase + '/') ? url.slice(apiBase.length) : url;
    if(receipt?.result?.reference&&Array.isArray(receipt.units)&&
       (/^\/api\/solicitudes\/[A-Za-z0-9_-]+\/resumen$/.test(local(receipt.result.summaryUrl))||/^\/resumen\.html#[A-Za-z0-9_-]{43}$/.test(local(receipt.result.summaryUrl)))&&
       (/^\/api\/solicitudes\/[A-Za-z0-9_-]+\/datos$/.test(local(receipt.result.downloadUrl))||/^\/resumen\.html#[A-Za-z0-9_-]{43}&descargar=datos$/.test(local(receipt.result.downloadUrl)))){
      showConfirmation(receipt.result,receipt.units,false,receipt.intent);sessionStorage.removeItem(draftKey);
    }
  }catch(_){}
  fetch(apiBase+'/api/config').then(response=>{if(!response.ok)throw new Error();return response.json();}).then(value=>{
    config=value;
    $('reviewNotice').hidden=!!value.submissions&&value.mode==='production';
    if(value.submissions&&value.mode!=='production')$('reviewNotice').textContent='Formulario de prueba: no envíes piezas ni datos reales de clientes.';
    if(!value.submissions){
      $('reviewNotice').textContent='El registro digital no está disponible temporalmente. Puedes contactar con el laboratorio en el 91 662 27 81.';
      $('saveNote').textContent='El envío no está disponible. Conserva los datos y contacta con el laboratorio.';
    }else{
      $('saveNote').textContent='Al enviar verás tu referencia (SOL-…) y tu resguardo, que puedes guardar en PDF.';
    }
    $('submitRequest').disabled=!value.submissions;$('submitRequest').textContent=submitLabel();attachmentNotice();
    if(restored&&state.pending&&value.recovery){
      fetch(apiBase+'/api/recuperar',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':value.csrfToken},body:JSON.stringify({idempotencyKey:state.key})}).then(async response=>{if(!response.ok)return;const result=await response.json();showConfirmation(result,result.units||[]);finishInBackground(result);try{sessionStorage.setItem(receiptKey,JSON.stringify({result,units:result.units||[]}));sessionStorage.removeItem(draftKey);}catch(_){} }).catch(()=>{});
    }
  }).catch(()=>{
    $('reviewNotice').hidden=false;
    $('reviewNotice').textContent='Vista previa de diseño · El envío no está disponible en esta versión. Puedes completar y revisar los datos, o llamarnos al 91 662 27 81.';
    $('saveNote').textContent='Esta vista permite revisar el formulario, pero no enviar solicitudes.';$('submitRequest').disabled=true;
  });
})();
