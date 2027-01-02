/* Receipt access uses the URL fragment and an Authorization header, never a token in server URLs. */
'use strict';
(() => {
  const root = document.getElementById('receipt');
  if (!root) return;
  // Folder this script is served from ('' at the site root, '/pruebas' in the test install).
  const apiBase = (() => { try { const src = document.currentScript && document.currentScript.src; return src ? new URL('.', src).pathname.replace(/\/$/, '') : ''; } catch (_) { return ''; } })();
  const [token, action] = location.hash.slice(1).split('&');
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const headers = {Authorization: 'Bearer ' + token, 'X-Receipt-Token': token};
  const rows = (values, cls = 'doc-dl') => '<dl class="' + cls + '">' + values.map(([label, value]) => '<dt>' + escape(label) + '</dt><dd class="pre">' + escape(value || 'No indicado') + '</dd>').join('') + '</dl>';
  const vehicleLabel = v => [v.brand, v.modelUnknown ? 'Modelo desconocido' : v.model].filter(Boolean).join(' · ');
  // Madrid time: the server saves the hour in UTC, and just after midnight that is still the day before.
  const madrid = (iso, options) => { const date = new Date(iso || ''); return Number.isNaN(date.getTime()) ? '' : date.toLocaleString('es-ES', {timeZone:'Europe/Madrid',day:'2-digit',month:'2-digit',year:'numeric',...options}); };
  const formatDate = iso => madrid(iso) || 'Hoy';
  const formatTime = iso => madrid(iso, {hour:'2-digit',minute:'2-digit'}).replace(',', ' a las');
  const address = (c, prefix = '') => {
    const parts = [c[prefix ? 'returnAddress' : 'address'],c[prefix ? 'returnPostalCode' : 'postalCode'],c[prefix ? 'returnCity' : 'city'],...(!prefix ? [c.province] : [])].filter(Boolean);
    // A default country alone is not a postal or return address.
    return parts.length ? [...parts,c[prefix ? 'returnCountry' : 'country']].filter(Boolean).join(', ') : '';
  };
  const download = (blob, name) => {
    const url = URL.createObjectURL(blob); const link = document.createElement('a');
    link.href = url; link.download = name; link.click(); setTimeout(() => URL.revokeObjectURL(url), 30000);
  };
  const failure = message => { root.innerHTML = '<h1>No se ha podido abrir el resumen</h1><p>' + escape(message) + '</p><p>Si lo necesitas, llama al laboratorio: <a href="tel:+34916622781">91 662 27 81</a>.</p>'; };
  if (!/^[A-Za-z0-9_-]{43}$/.test(token)) { failure('Utiliza el enlace completo que apareció al registrar tu solicitud.'); return; }
  fetch(apiBase + '/api/resumen', {headers, cache:'no-store'}).then(async response => {
    if (!response.ok) throw new Error('El enlace no es válido o el servicio no está disponible.');
    return response.json();
  }).then(data => {
    const c = data.customer, v = data.vehicle;
    const shipping = data.intent === 'repair';
    const unitsCount = Array.isArray(data.units) ? data.units.length : 0;
    const logoSrc = (apiBase || '') + '/assets/marca/menigar-logo-1x.webp';
    const logoSrc2x = (apiBase || '') + '/assets/marca/menigar-logo-2x.webp';

    // Top bar (screen only, never printed in customer PDF)
    let html = '<div class="receipt-tools no-print">'
      + '<a class="receipt-back" href="' + escape(apiBase || '/') + '">← Volver a la web</a>'
      + '<div class="receipt-tools-actions">'
      + '<button type="button" id="printReceipt" class="btn-print-main">' + (shipping ? 'Guardar en PDF o imprimir la etiqueta' : 'Guardar en PDF o imprimir') + '</button>'
      + '</div>'
      + '</div>';

    // A test document must never pass for a real one, on screen or on paper.
    if (data.mode !== 'production') {
      html += '<p class="doc-test-banner" role="note"><strong>PRUEBA.</strong> Documento del formulario de prueba de MENIGAR: no envíes ninguna pieza con él.</p>';
    }

    // Official Printable Document Sheet
    html += '<article class="doc-sheet">'
      + '<header class="doc-header">'
      + '<div class="doc-brand-col">'
      + '<img class="doc-logo" src="' + escape(logoSrc) + '" srcset="' + escape(logoSrc2x) + ' 2x" width="198" height="56" alt="MENIGAR">'
      + '<p class="doc-company"><strong>Desarrollos Digitales Menigar, S.L.</strong> · Laboratorio de Electrónica del Automóvil<br>'
      + 'C/ José Echegaray 16, Edificio A1 · Planta 2.ª · Nave 4 · 28100 Alcobendas (Madrid)<br>'
      + 'Tel.: <strong>91 662 27 81</strong> · informacion@menigar.com · www.menigar.com</p>'
      + '</div>'
      + '<div class="doc-ref-box">'
      + '<span class="doc-ref-type">' + (shipping ? 'PETICIÓN DE REPARACIÓN' : 'RESGUARDO DE CONSULTA TÉCNICA') + '</span>'
      + '<h1>' + escape(data.reference) + '</h1>'
      + '<div class="doc-ref-meta">'
      + '<span>Fecha: <strong>' + escape(formatDate(data.createdAt)) + '</strong></span>'
      + '<span>Unidades: <strong>' + unitsCount + (unitsCount === 1 ? ' pieza' : ' piezas') + '</strong></span>'
      + '</div>'
      + '</div>'
      + '</header>';

    if (!shipping) {
      html += '<section class="doc-banner-consult">'
        + '<strong>Consulta técnica registrada correctamente:</strong> Nuestro equipo de laboratorio revisará los síntomas y fotografías adjuntas y se pondrá en contacto contigo por correo o teléfono para confirmarte viabilidad y presupuesto orientativo antes de enviar la pieza.'
        + '</section>';
    }

    if (shipping) {
      const codes = unitsCount > 1 ? ' Si van varias piezas, marca cada una con su código (' + escape(data.reference) + '-P1, -P2…).' : '';
      html += '<section class="doc-next"><h2 class="doc-section-heading">Qué tienes que hacer ahora</h2>'
        + '<div class="doc-steps" role="list" aria-label="Pasos para enviar tu paquete">'
        + '<div class="doc-step" role="listitem"><span>1</span><div><strong>Escribe tu referencia en la caja</strong><p>Por fuera y bien visible: <strong class="doc-nowrap">' + escape(data.reference) + '</strong>. Si tienes impresora, puedes pegar la etiqueta del final; no es obligatorio.</p></div></div>'
        + '<div class="doc-step" role="listitem"><span>2</span><div><strong>Protege la pieza</strong><p>Conectores cubiertos y sin holgura en la caja. Mete solo los accesorios que has declarado y vacía los líquidos si es un ABS hidráulico o una mecatrónica.' + codes + '</p></div></div>'
        + '<div class="doc-step" role="listitem"><span>3</span><div><strong>Envíanos el paquete</strong><p>Por tu agencia (recomendamos <strong>MRW</strong>) o en mano a C/ José Echegaray 16, Edificio A1, Planta 2.ª, Nave 4, 28100 Alcobendas (Madrid). <strong>La vuelta la gestiona MENIGAR.</strong></p></div></div>'
        + '</div></section>';
    }

    const postalAddress = address(c), returnAddress = c.returnDifferent ? address(c, 'return') : postalAddress;
    const spain = /^(españa|espana|spain|es)?$/i.test(String(c.country || '').trim());
    const locality = [[c.city, c.province].filter(Boolean).join(' / '), ...(c.city || c.province) && !spain ? [c.country] : []].filter(Boolean).join(', ');
    const inboundText = c.deliveryMethod === 'entrega_mano' ? 'Entrega en mano en mostrador de Alcobendas' : 'Envío por mensajería por cuenta del cliente (recomendado MRW)';
    const outboundText = c.returnMethod === 'recogida_mano' ? 'Recogida en mano en mostrador de Alcobendas' : 'Envío final gestionado por MENIGAR (vía MRW)';
    const clientBadge = c.type === 'taller' ? 'Taller o empresa' : 'Particular';

    // Same data, in the same order, as the paper «Petición de reparación» the laboratory has always used.
    const shippingRows = [
      ...(shipping || c.address ? [['Dirección', c.address]] : []),
      ...(shipping || locality ? [['Localidad / provincia', locality]] : []),
      ...(shipping || c.postalCode ? [['Código postal', c.postalCode]] : []),
      ...(shipping ? [['Devolución', c.returnMethod === 'recogida_mano' ? 'La recoge en mano en Alcobendas'
          : c.returnDifferent ? 'Por MRW a: ' + (returnAddress || 'No indicada') : 'Por MRW a la misma dirección']]
        : returnAddress ? [['Devolución', returnAddress]] : [])
    ];

    html += '<div class="doc-grid-2">'
      + '<section class="doc-panel">'
      + '<h2 class="doc-panel-title">1. Datos del solicitante</h2>'
      + rows([
          ['Nombre / empresa', c.name],
          ['Tipo de cliente', clientBadge],
          ...(shipping || c.taxId ? [['DNI / NIF', c.taxId]] : []),
          ['Contacto (Sr./Sra.)', c.contact || c.name],
          ['Teléfono', c.phone],
          ['Correo electrónico', c.email],
          ...shippingRows
        ])
      + '</section>'
      + '<section class="doc-panel">'
      + '<h2 class="doc-panel-title">2. Datos del vehículo</h2>'
      + rows([
          ['Marca y modelo', vehicleLabel(v)],
          ['Matrícula', v.plate || 'No indicada'],
          ['Kilómetros del vehículo', v.km || 'No indicados'],
          ['Nº de chasis (bastidor)', v.vin || 'No indicado']
        ])
      + '</section>'
      + '</div>';

    html += '<section class="doc-units-section">'
      + '<h2 class="doc-section-heading">3. Pieza' + (unitsCount === 1 ? ' enviada' : 's enviadas') + ' (' + unitsCount + ')</h2>';

    data.units.forEach((unit, index) => {
      const unitCode = data.reference + '-P' + (index + 1);
      const filesList = Array.isArray(unit.attachments) && unit.attachments.length
        ? '<div class="doc-unit-files"><strong>Archivos adjuntos (' + unit.attachments.length + '):</strong><ul>' + unit.attachments.map(file => '<li>' + ((data.filesAtLaboratory || []).includes(file.id) ? escape(file.name) + ' · en el laboratorio' : '<a href="#" data-file="' + escape(file.id) + '" data-name="' + escape(file.downloadName || file.name) + '">' + escape(file.name) + '</a>') + '</li>').join('') + '</ul></div>'
        : '';
      html += '<section class="piece doc-unit-card">'
        + '<div class="doc-unit-header">'
        + '<div><span class="doc-unit-num">PIEZA ' + (index + 1) + ' DE ' + unitsCount + ' · IDENTIFICACIÓN</span><h3>' + escape(unit.componentName) + '</h3></div>'
        + '<span class="doc-unit-badge">' + escape(unitCode) + '</span>'
        + '</div>'
        + rows([
            ['Marca de la pieza', unit.manufacturer || 'No indicada'],
            ['Referencia de la pieza', unit.reference || 'Por identificar en laboratorio'],
            ['Código de avería (DTC)', unit.dtc || 'No indicado'],
            ...((unit.vehicleBrand + ' ' + unit.vehicleModel).trim() ? [['Vehículo de esta pieza', (unit.vehicleBrand + ' ' + unit.vehicleModel).trim()]] : []),
            ['Accesorios incluidos en la caja', unit.accessories || 'Ningún accesorio adicional declarado'],
            ['Descripción de defectos', unit.symptoms]
          ])
        // Answers to the questions for this kind of piece, in two compact columns.
        + (Array.isArray(unit.answers) && unit.answers.length
          ? '<div class="doc-answers"><p>Preguntas de la pieza</p><dl>' + unit.answers.map(item => '<div><dt>' + escape(item.question) + '</dt><dd>' + escape(item.answer) + '</dd></div>').join('') + '</dl></div>'
          : '')
        + filesList
        + '</section>';
    });
    html += '</section>';

    let label = '';
    if (shipping) {
      // 1 Jan 2027: the conditions are accepted in the form, so nothing is printed, signed or put in the box.
      const acceptance = data.acceptance || {};
      if (Array.isArray(acceptance.text) && acceptance.text.length) {
        html += '<section class="doc-legal">'
          + '<h2>4. Condiciones de envío y reparación</h2>'
          + acceptance.text.map(text => '<p>' + escape(text) + '</p>').join('')
          + '<p class="doc-legal-accepted"><strong>Aceptadas en la web por ' + escape(c.contact || c.name) + '</strong> el ' + escape(formatTime(data.createdAt)) + ' (versión ' + escape(acceptance.version) + '). No hace falta firmar este documento.</p>'
          + '</section>';
      }

      // After the footer, and on its own page when printed: whoever has a printer prints only this one.
      label = '<section class="box-outer-label" aria-label="Etiqueta recortable para exterior de caja">'
        + '<div class="box-cut-line"><span>✂️ ETIQUETA OPCIONAL: RECORTA Y PÉGALA POR FUERA DE LA CAJA</span></div>'
        + '<div class="box-label-card">'
        + '<div class="box-label-top">'
        + '<div class="box-label-sender">'
        + '<span class="box-label-kicker">REMITENTE</span>'
        + '<strong>' + escape(c.name) + '</strong>'
        + (c.contact ? '<div>Att: ' + escape(c.contact) + '</div>' : '')
        + '<div>Tel.: <strong>' + escape(c.phone) + '</strong> · ' + escape(c.email) + '</div>'
        + '<div>' + escape(returnAddress || postalAddress || '') + '</div>'
        + '</div>'
        + '<div class="box-label-code">'
        + '<span>' + (data.mode !== 'production' ? 'PRUEBA · ' : '') + 'REFERENCIA</span>'
        + '<strong>' + escape(data.reference) + '</strong>'
        + '<small>' + unitsCount + (unitsCount === 1 ? ' UNIDAD' : ' UNIDADES') + (v.plate ? ' · MATRÍCULA ' + escape(v.plate) : '') + '</small>'
        + '<small>' + escape(vehicleLabel(v)) + '</small>'
        + '</div>'
        + '</div>'
        + '<div class="box-label-dest">'
        + '<div class="box-dest-main">'
        + '<span class="box-label-kicker">DESTINATARIO (LABORATORIO DE ELECTRÓNICA DEL AUTOMÓVIL)</span>'
        + '<h2>MENIGAR · Desarrollos Digitales Menigar, S.L.</h2>'
        + '<p class="box-dest-address">C/ José Echegaray 16, Edificio A1 · Planta 2.ª · Nave 4<br><strong>28100 ALCOBENDAS (MADRID)</strong> · Teléfono recepción: <strong>91 662 27 81</strong></p>'
        + '</div>'
        + '<div class="box-fragile-badge">⚠️ FRÁGIL<br><small>MATERIAL ELECTRÓNICO</small></div>'
        + '</div>'
        + '<div class="box-dest-meta">'
        + '<span><strong>Llegada inicial:</strong> ' + escape(inboundText) + '</span>'
        + '<span><strong>Devolución final:</strong> ' + escape(outboundText) + '</span>'
        + '</div>'
        + '</div>'
        + '</section>';
    }

    html += '<footer class="doc-footer">'
      + '<p>Documento generado digitalmente por el sistema de recepción de <strong>MENIGAR</strong> · Referencia <strong>' + escape(data.reference) + '</strong>. La revisión física de la unidad en banco de pruebas determinará el diagnóstico técnico y el presupuesto final antes de intervenir.</p>'
      + '</footer>'
      + label
      + '</article>';

    root.innerHTML = html;
    document.title = data.reference + ' · ' + (shipping ? 'Petición de reparación' : 'Resguardo de consulta') + ' · MENIGAR';
    document.getElementById('printReceipt')?.addEventListener('click', () => window.print());
    root.querySelectorAll('[data-file]').forEach(link => link.addEventListener('click', async event => {
      event.preventDefault();
      try {
        const response = await fetch(apiBase + '/api/archivos/' + encodeURIComponent(link.dataset.file), {headers,cache:'no-store'});
        if (!response.ok) throw new Error();
        download(await response.blob(),link.dataset.name);
      } catch (_) { link.textContent = link.dataset.name + ' · No se ha podido descargar. Vuelve a intentarlo.'; }
    }));
    if (action === 'imprimir=1' || action === 'descargar=pdf') {
      setTimeout(() => { if (typeof window.print === 'function') window.print(); }, 250);
    }
  }).catch(error => failure(error.message));
})();
